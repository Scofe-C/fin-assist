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
- **Two real websocket providers**, Binance and Finnhub, behind one
  `QuoteProvider` protocol. Their fixtures were *captured* from the live
  endpoints rather than written from the published schema -- which is what
  caught a defect that was rejecting 85% of one provider's trades.

### Alerting

- **The alert state machine** is a pure function over (rule, stored state, one
  reading). Six states, and the sustain test is a timestamp comparison rather
  than a counter, so the evaluation cadence is a performance dial: a test
  replays one price history at 30s, 60s and 120s and asserts identical
  transitions.
- **`INSUFFICIENT_DATA` is absorbing, not an error.** It snapshots the state it
  came from and returns there, so one provider blip cannot discard a sustain
  timer. A cold Redis, a stale quote and a missing reference price all reach it
  the same way and none of them becomes a number.
- **The alert write and the outbox insert share one transaction.** That is the
  entire reason Postgres is the outbox rather than a queue next to it.
- **Exactly one mail per firing**, enforced by `outbox.dedup_key` --
  `sha256(user | rule | version | instrument | trading_day | fire_ordinal)`. A
  replayed evaluation collides; a legitimate second notification past the
  cooldown does not.
- **Sends split two ways.** A refused connection backs off and retries; a
  rejected recipient fails immediately without burning the retry budget.
- **Two of `drawdown_from_ref`'s four references.** `prev_close` reads the last
  `daily_bar` before today; `day_open` reads the first minute bar of the UTC day,
  and refuses any exchange whose day has sessions -- there the first bar is not
  the open, and only `market_clock` can say what is. A first bar arriving more
  than five minutes into the day is refused too: a streamer started at 06:00
  leaves a mid-session price sitting where an opening price belongs, and nothing
  in the row says so.
- **What is unimplemented is decided before anything is read.** Capability does
  not depend on data, so a rule must not come back "unsupported" or
  "INSUFFICIENT_DATA" according to whether a price happened to be in Redis -- the
  second answer sends somebody to fix a feed that was never the problem.

### Engineering gates

`uv run python scripts/check_all.py` runs ten checks in about 20 seconds and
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
| `pytest tests/e2e` | the acceptance against the running stack; `--e2e` only |
| `eslint` | including the frontend money rule |

The unit suite passes with no Postgres, no Redis and no network. The GitHub
Actions workflow exists but is **dormant and has never run** -- there is no
remote yet, and `check_all.py` is the real gate until Block 08 turns CI on.

The three tiers differ in what they are allowed to assume, and the difference is
the point rather than a convenience:

| Tier | Needs | Sees |
|---|---|---|
| `unit` | nothing | pure functions, every branch, in milliseconds |
| `contract` | Postgres + Redis | real SQL and real Lua, but every job boundary is a function call |
| `e2e` | the whole stack | the boundaries themselves -- a different process reading what this one wrote |

Only the third can catch a class of bug Unit 5 shipped twice: the mail send was
logged under the wrong traceparent, which is only wrong once the send happens in
another process. `e2e` is opt-in because it waits on the worker's own scheduler
and takes about three minutes, and a gate that slow stops being run.

## What is not built yet

Designed in full, not yet implemented:

- **REST providers.** Alpaca, AkShare and Frankfurter, and with them
  `ingest_poll`. The websocket half of `providers/` is built; nothing polls yet,
  which is why `fetch_prev_close` does not exist and the reference price a
  drawdown is measured against is seeded by hand (migration 016).
- **Three of the four rule types.** `vol_normalized_drop` needs `risk_model`,
  `cost_basis` needs the ledger, `trailing_high_n` needs daily bars, and
  `metric_threshold` is Block 07. Only `drawdown_from_ref(prev_close)` is
  evaluated today; the others are recognised and skipped with a log line rather
  than silently ignored.
- **The REST API.** `/healthz`, `/readyz` and `/metrics` only. No `/v1/*`
  endpoint exists, so `FIRING -> ACKED` is a transition the state machine
  accepts and nothing can trigger.
- **The agent.** The tool loop, budget, context assembly, replay regime A,
  `numeric_verify` L1-L3, run persistence, compaction layer 1 and a Gemini client
  exist, and `scripts/try_agent_turn.py` runs a real turn end to end. Two tools
  over data that already exists, plus `context_retrieve`, which reads back a
  result compaction cleared. No skills, no summarizing compaction, no evaluation
  harness. **The free tier is a demo surface only**: Google's terms say unpaid
  content is used to improve its products and may be read by human reviewers, so
  the script runs as the seeded user and never a real portfolio.
- **The frontend.** One placeholder page. Real pages wait on `/v1/positions`.
- **`market_clock`.** Deliberately deferred: it has no caller until the daily job
  chain needs a trading day, and pulling in `exchange-calendars` early costs
  198MB of image for zero consumers.

The next milestone is the chat endpoint itself. Chat cannot
go in front of a user before `numeric_verify` and replay regime A are both in
place; both now are, in the sense that matters -- the checks run inside the turn,
a failure is fed back once, and an answer that still does not verify is withheld
rather than published. What stands between that and a user is the SSE endpoint
(Block 06) and a provider client, which is unwritten because the provider has
not been chosen.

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
uv run python scripts/check_all.py      # everything, ~20s
uv run python scripts/check_all.py --fast   # skip anything needing services
uv run python scripts/check_all.py --e2e    # plus the acceptance, ~3min
```

Two scripts call out to the network and are therefore never gates, never in
`check_all.py` and never in CI:

```bash
uv run python scripts/capture_llm_fixture.py tools    # re-record a real exchange
uv run python scripts/try_agent_turn.py "what is BTCUSDT trading at?"
```

`try_agent_turn.py` is one real agent turn against the running stack -- context
assembly, tools, budget, compaction, `numeric_verify` and the model, in one call
-- and it is the only place `run_turn` is driven outside tests until the SSE
endpoint lands. It prints the outcome, the verdict and the budget, and it
withholds the prose if verification failed rather than printing an answer the
checks rejected.

### The walking-skeleton acceptance

One drawdown, one mail, one recovery, across all six processes. Nothing is
mocked and no network is used.

It is automated, and that is the version to reach for first:

```bash
docker compose -f compose.dev.yml up -d      # no replay path needed
uv run pytest tests/e2e -q                   # about three minutes
```

The test invents its own user, instrument and recipient address, so it neither
reads nor disturbs the seeded dev rule, and it deletes its own rows afterwards.
It skips -- rather than failing -- when Postgres, Redis, MailHog or the worker is
not up, and says which one.

The manual procedure below is what to read when the automated one fails, since a
timeout tells you delivery stopped but not where. It uses the replay fixture and
the seeded rule instead: 

```bash
STREAM_REPLAY_PATH=/app/fixtures/ticks/alert_drawdown.jsonl \
  docker compose -f compose.dev.yml up -d --build
```

The recording loops every five minutes: 190 seconds at 6% below the reference
price migration 016 seeds, then 100 seconds back at it. Expect, within two
loops:

| Minute | What the worker logs | Why |
|---|---|---|
| 1 | `OK -> INSUFFICIENT_DATA` | only if Redis still holds a price from an earlier session. A CRYPTO quote over 30 seconds old is refused rather than used, which is the guard working |
| 2 | `INSUFFICIENT_DATA -> OK` | recovery returns to the snapshot state; the condition is evaluated on the *next* cycle, not this one |
| 3 | `OK -> PENDING` | the drawdown is past 5% and the sustain clock starts |
| 4 | `PENDING -> FIRING` | 60 seconds held. The `outbox` row is written in this transaction |
| 4 + 20s | `mail sent` | the row waits 20 seconds first -- that window belongs to `enrich_alert_narrative`, which does not exist yet, so **the first 20 seconds look like nothing happened** |
| 5 | `FIRING -> RESOLVED` | recovered past the hysteresis band. No second mail |

Then check the three things that are actually being asserted:

```bash
# 0. Start from an empty inbox. MailHog keeps mail across restarts, so a
#    previous run's message counts as this run's duplicate. Ask how many mails
#    the run produced, not how many exist.
curl -s -X DELETE localhost:8025/api/v1/messages

# 1. Exactly one mail
curl -s localhost:8025/api/v2/messages | python -c "import json,sys; print(json.load(sys.stdin)['total'])"

# 2. One trace id across the chain
docker compose -f compose.dev.yml logs | grep "<trace_id from the mail's event row>"

# 3. The state machine's own account of itself
docker exec fin-assist-postgres-1 psql -U fin -d fin \
  -c "SELECT from_state, to_state, reason, trace_id FROM alert_event ORDER BY id"
```

Two things that will otherwise look like bugs:

- **The second loop does nothing.** After `RESOLVED` the alert stays there until
  the trading day rolls over. That is the transition table, not a stall.
- **The seeded reference price ages.** It is `current_date - 1` at migration
  time, and past `staleness.REFERENCE_MAX_AGE_DAYS` (14) every evaluation
  becomes `INSUFFICIENT_DATA` rather than measuring against a stale number. Re-run
  the seed to reset it:

  ```bash
  docker compose -f compose.dev.yml run --rm migrate alembic downgrade -1
  docker compose -f compose.dev.yml run --rm migrate alembic upgrade head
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
Optional: `MARKETAUX_API_KEY` `ALPHAVANTAGE_API_KEY` `LLM_MODEL`
`LLM_FALLBACK_MODELS`.

`LLM_API_KEY` is a [Google AI Studio](https://aistudio.google.com/apikey) key.
The name matters: settings are read with `extra="ignore"`, so a variable that
does not match a field -- `GEMINI_API_KEY`, say -- is discarded in silence, and
the failure looks like a key that is configured and does nothing.
`LLM_FALLBACK_MODELS` is a comma-separated list tried in order when the model
before it is rate limited or has been withdrawn; every entry needs a price in
`agent/budget.py`, or degrading to it ends the turn it was meant to save.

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