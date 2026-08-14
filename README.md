# fin-assist

A single-user, self-hosted personal finance assistant: a real position ledger,
event-driven risk alerting, and an LLM analysis agent whose numbers are
verifiable rather than generated.

Not another portfolio tracker (Ghostfolio and Wealthfolio cover that), and not
another multi-agent trading demo (TradingAgents covers that). The thing being
built here is the intersection nobody ships: **a real holdings ledger + frozen,
versioned evaluation + a single agent whose cost is accountable.**

> **Status: walking skeleton, in progress.** The ingestion path, job runtime and
> database schema exist and run. Alerting, the REST API, and the agent are
> designed but not built. See [ARCHITECTURE.md](ARCHITECTURE.md) for the full
> target structure with every unbuilt part marked, and the *What is not built
> yet* section below for the short version.

---

## What makes it different

**LLMs never compute numbers.** Every figure the agent reports is produced by a
pure `domain/` function, returned through a tool, and re-checked against the
tool transcript before it reaches the user. The model reads numbers; it does not
produce them. Agent tools contain no calculation logic at all -- they validate
arguments, call a service, and serialize.

**Missing and zero never share a representation.** This turned out to be needed
three separate times: an alert in `INSUFFICIENT_DATA` is not `OK`,
`portfolio_metric.value = NULL` is not `0`, and a backfilled report with
`alerts.available = false` is not `alerts.fired = 0`. Each has a distinct
representation end to end, including in the UI, and the same rule is applied to
the local check runner's output (`SKIP` is never reported as `PASS`).

**Money is `Decimal` or a string, never a float.** `NUMERIC` in Postgres,
`Decimal` in Python, strings at every JSON boundary, with exactly one
serialization entry point. A CI gate fails the build if `float(` appears outside
the one module allowed to use it, and an eslint rule blocks `parseFloat` /
`Number()` in the frontend outside `lib/money.ts`.

**Four independent version numbers.** `prompt_version`, `toolset_version`,
`skillset_version` and `facts_version` move separately, so an evaluation result
can be attributed to the thing that actually changed.

**Explicitly out of scope, permanently:** direction prediction, buy/sell
signals, return forecasting, sequence models on prices, and any live trading
API. The product answers "what do I hold, what changed, and what is my
exposure", not "what should I buy".

---

## What is built and runs today

Three units are complete. Everything below has been run, not just designed.

### Infrastructure and schema

- **Six-service Docker Compose stack** -- `postgres`, `redis`, `web-api`,
  `web-ui`, `streamer`, `worker`, plus a one-shot `migrate` and MailHog for
  development mail. All base images pinned by digest, not tag. Whole stack comes
  up healthy on Windows and Linux from one command.
- **13 Alembic migrations**: 26 tables, 5 `DOMAIN` types, range partitioning and
  every index, verified `up` / `down` / `up`. Postgres doubles as the job queue
  and the transactional outbox -- no Celery, no separate broker.
- **Liveness and readiness are distinct.** `/healthz` reports only that the
  process is alive and touches no dependency; `/readyz` checks Postgres, Redis
  and the Alembic head, returning 503 with RFC 9457 `application/problem+json`.
  Compose `depends_on` uses the former, so one dependency blip cannot cascade
  into a restart storm.

### Job queue runtime

- **Postgres-backed queue** with idempotent enqueue, `FOR UPDATE SKIP LOCKED`
  dequeue, stale-lease reaping, and `UNIQUE (kind, idempotency_key)` -- a naming
  convention promoted into a structural constraint.
- **The scheduler is stateless.** Every tick enqueues the current time bucket for
  every job kind, and the unique constraint collapses duplicates. A worker that
  was down for an hour resumes at the current bucket and does not replay a
  backlog; there is no "missed run" bookkeeping to get wrong.
- **At-least-once delivery with idempotent handlers.** Failures are sorted into
  two classes: transient failures back off and retry, permanent ones (invalid
  payload, no registered handler) go straight to dead without burning the retry
  budget.
- **`GET /metrics`** in Prometheus text format, hand-written rather than pulling
  in `prometheus_client`: queue depth, oldest queued job age, DEFAULT-partition
  row counts, heartbeat ages, tick age and tick counters.

### Tick ingestion pipeline

- **`streamer`** consumes ticks, writes last price to Redis immediately and
  accumulates OHLCV minute bars for Postgres, flushing the in-progress minute on
  shutdown.
- **Last-price writes go through a Redis Lua CAS** so an out-of-order or
  duplicate tick can never move the price backwards. The ordering rule is
  implemented twice (Python and Lua), so the rule itself is stored as data:
  `tests/ordering_cases.py` drives both implementations from one table.
- **Minute bars merge column-by-column.** A restart across a minute boundary
  produces two disjoint half-bars; `DO NOTHING` and whole-row overwrite each
  lose half, and `high` is exactly the column the alert engine's sustain check
  reads.
- **Timestamps are stored as integer milliseconds**, because lexical order
  equals chronological order only when the text format is byte-identical -- which
  it never is across providers.
- **A replay source** feeds a recorded fixture onto the current clock, so the
  full stack behaves as though something is trading with no provider key and no
  network access at all.

### Engineering gates

`uv run python scripts/check_all.py` runs nine checks in about 15 seconds and
reports `PASS` / `FAIL` / `SKIP` as three distinct outcomes:

| Gate | Enforces |
|---|---|
| `ruff` | lint and import order |
| `check_no_float_money.py` | `float(` appears only in `domain/risk_model.py` |
| `check_ascii_source.py` | source stays ASCII / English-only |
| `lint-imports` | `domain/` imports no `store`, `providers` or driver |
| `check_openapi_drift.py` | committed `openapi.json` matches the code |
| `check_skills.py` | skill frontmatter, token ceilings, tool names exist |
| `pytest tests/unit` | the domain and decoder tests; zero services required |
| `pytest tests/contract` | contract + fixture replay (needs live Postgres) |
| `eslint` | including the frontend money rule |

The unit suite passes with no Postgres, no Redis and no network. The GitHub
Actions workflow exists but is **dormant and has never run** -- there is no
remote yet, and `check_all.py` is the real gate until Block 08 turns CI on.

## What is not built yet

Designed in full, not yet implemented:

- **Providers.** `app/providers/` contains only `__init__.py`. No Finnhub,
  Binance, Alpaca, AkShare or Frankfurter client exists; the streamer runs
  entirely off the replay fixture.
- **Alerting.** No alert FSM, no outbox sender, no mail. `schemas/alert_rule.v1.json`
  is committed but nothing consumes it yet.
- **The REST API.** `/healthz`, `/readyz` and `/metrics` only. No `/v1/*`
  endpoint exists.
- **The agent.** No tool layer, no runtime, no `numeric_verify`, no skills, no
  evaluation harness.
- **The frontend.** One placeholder page. Real pages wait on `/v1/positions`.
- **`market_clock`.** Deliberately deferred: it has no caller until the daily job
  chain needs a trading day, and pulling in `exchange-calendars` early costs
  198MB of image for zero consumers.

The next milestone is the walking-skeleton acceptance test: replay ticks,
trigger three minute-evaluations by hand, and get **exactly one** mail in
MailHog, with a single `X-Trace-Id` grepping out the complete chain across six
processes, then a transition to `RESOLVED` on recovery with no second mail.

---

## Running it

Docker Compose is the only supported way to run the stack, and it behaves
identically on Windows and Linux.

```bash
cp .env.example .env        # fill in what you have; provider keys are not
                            # needed for the replay path
docker compose -f compose.dev.yml up --build
docker compose -f compose.dev.yml down -v
```

| Service | URL |
|---|---|
| API | http://localhost:8000/healthz `/readyz` `/metrics` |
| UI | http://localhost:3000 |
| MailHog | http://localhost:8025 |

Backend development:

```bash
uv sync --frozen
uv run pytest tests/unit -q             # domain layer, zero I/O
uv run pytest tests/contract -q         # contracts + fixture replay
uv run alembic upgrade head             # or downgrade -1
uv run python scripts/check_all.py      # everything, ~15s
uv run python scripts/check_all.py --fast   # skip anything needing services
```

Frontend:

```bash
pnpm install --frozen-lockfile
pnpm dev / build / lint
pnpm gen:api                            # openapi.json -> TypeScript types
```

## Stack

| Layer | Choice |
|---|---|
| Backend | Python 3.12 - FastAPI - Pydantic v2 - `uv` |
| Database | PostgreSQL 17, also the job queue and the transactional outbox |
| Cache | Redis 7 (`--save ""`, no persistence): last price and rate-limit bucket only |
| Frontend | Next.js App Router - TypeScript - Tailwind (shadcn/ui planned), thin BFF with no business logic |
| Charts | `lightweight-charts` for time series, `recharts` for small charts |
| Numerics | `Decimal` everywhere; `numpy` / `arch` confined to `risk_model` |
| Containers | Docker Compose, six services |

Versions are pinned to the patch level with no `^` or `~` ranges, and lockfiles
are committed. Base images are pinned by digest.

Deployment target is a 2GB VPS. Measured idle footprint of the full stack is
245MiB RSS against a 600MB budget; the backend image is 316MB and the frontend
image is 285MB.

## Configuration

`.env.example` is committed and documents where to obtain every value. Anything
required and missing makes the process fail at startup and name the variable.

Required: `DATABASE_URL` `REDIS_URL` `FINNHUB_API_KEY` `ALPACA_KEY_ID`
`ALPACA_SECRET_KEY` `SMTP_*` `LLM_API_KEY` `SESSION_SECRET` `INTERNAL_API_TOKEN`.
Optional: `MARKETAUX_API_KEY` `ALPHAVANTAGE_API_KEY`.

Development uses MailHog as the mail sink, so no real mail is ever sent.

## Known risks

- **A-share and HK data depend on AkShare**, a community-maintained scraper whose
  own documentation says it needs frequent updates. There is no fallback.
- **Free tiers get tightened.** Finnhub already moved historical candles from
  free to premium once. A daily provider liveness probe is the only early
  warning, and it is Block 08 work.
- **The frontend image is 285MB against a 200MB budget** and structurally cannot
  meet it -- the Node 22 binary alone is 123MB. Either the budget moves to
  gzipped size (66MB) or it moves to ~300MB.

## Layout

```
app/
  api/         FastAPI app, health endpoints, /metrics
  domain/      pure functions, zero I/O, import-linter enforced
  health/      liveness, readiness, heartbeat, exec probes
  providers/   external market data adapters (empty)
  services/    streamer, worker, job runtime, ingestion pipeline
  store/       Postgres and Redis access
migrations/    13 Alembic migrations
schemas/       JSON Schema for alert rules
scripts/       CI gates and the local check runner
tests/         unit (no I/O) and contract (needs Postgres)
frontend/      Next.js App Router
fixtures/      recorded data for offline replay
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the planned structure, the
component-by-component build status, and the invariants that hold across the
whole codebase.