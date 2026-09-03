# fin-assist

A single-user, self-hosted personal finance assistant: a real position ledger,
event-driven risk alerting, and an LLM analysis agent whose numbers are
verifiable rather than generated.

Not another portfolio tracker (Ghostfolio and Wealthfolio cover that), and not
another multi-agent trading demo (TradingAgents covers that). The thing being
built here is the intersection nobody ships: **a real holdings ledger + frozen,
versioned evaluation + a single agent whose cost is accountable.**

> **Status: walking skeleton passed, in progress.** The ingestion path, job
> runtime, database schema, alerting, the ledger and the agent exist and run:
> `POST /v1/chat` streams a real turn whose numbers are checked before they are
> published, and `GET /v1/positions` feeds a board that says how old every figure
> is. Seven routes are built -- every page either of the project's two six-page
> lists names: the board, `/holdings`, one holding, `/chat`, `/alerts`, `/reports`
> and `/settings`. A weekly or monthly report freezes its own figures, has a
> written summary checked figure by figure against them, and is **delivered**: the
> mail is written in the freeze's own transaction, so a report whose analysis never
> arrives still puts its numbers in an inbox.
> See [ARCHITECTURE.md](ARCHITECTURE.md) for the design with every unbuilt part
> marked, and [docs/technical/status.md](docs/technical/status.md) for what runs
> today and what does not, area by area.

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

**Five independent version numbers.** `prompt_version`, `toolset_version`,
`skillset_version`, `facts_version` and `SUMMARIZER_VERSION` move separately, so an
evaluation result can be attributed to the thing that actually changed.

**Explicitly out of scope, permanently:** direction prediction, buy/sell
signals, return forecasting, sequence models on prices, and any live trading
API. The product answers "what do I hold, what changed, and what is my
exposure", not "what should I buy".

---

## Running it

```bash
cp .env.example .env          # then set INTERNAL_API_TOKEN, or every page 401s
docker compose -f compose.dev.yml up -d --build
curl localhost:8000/readyz    # Postgres, Redis and the migration head
```

The stack is now up and **the board is empty**. No migration seeds `txn` -- the
table is append-only, so a seed migration's `downgrade` would have to be
`DELETE FROM txn`. The ledger is a data file and a loader instead:

```bash
uv run python scripts/seed_demo_portfolio.py            # 15 instruments, 2 accounts
uv run python scripts/backfill_daily_bars.py --years 3  # the prices it is valued against
uv run python scripts/backfill_reports.py --user 1 --months 12   # so /reports is not empty
open http://localhost:3000    # the board (WEB_UI_PORT if 3000 is taken)
```

Two of the three secrets are free and both are optional, in different ways.
Without `FINNHUB_API_KEY` the `streamer-equities` container exits naming it and
restarts in a loop; the other six services are unaffected. Without
`ALPACA_KEY_ID` / `ALPACA_SECRET_KEY` the daily-bar poller skips that source and
says so. With neither, four crypto instruments still price live and keylessly
off Binance, and the twelve equities stay dark.

Offline, with no API key at all, add `--profile replay` to replay recorded ticks
from `fixtures/ticks/dev.jsonl`.

Full setup, the configuration reference, the backup script and the
walking-skeleton acceptance are in
[docs/technical/operations.md](docs/technical/operations.md).

---

## Known risks

- **A-share and HK data depend on AkShare**, a community-maintained scraper whose
  own documentation says it needs frequent updates. There is no fallback.
- **Free tiers get tightened.** Finnhub already moved historical candles from
  free to premium once. A daily provider liveness probe is the only early
  warning, and it is Block 08 work.
- **The frontend image is 285MB against a 200MB budget** and structurally cannot
  meet it -- the Node 22 binary alone is 123MB. Either the budget moves to
  gzipped size (66MB) or it moves to ~300MB.

---

## Documentation

| | |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | The design: topology, layering, the sixteen components, and the invariants that hold across the codebase |
| [docs/technical/status.md](docs/technical/status.md) | What runs today and what does not, per area |
| [docs/technical/operations.md](docs/technical/operations.md) | Running it, configuration, backups, the acceptance runbook |
| [docs/technical/checks.md](docs/technical/checks.md) | The seventeen gates and what each one forbids |
| [docs/technical/layout.md](docs/technical/layout.md) | Annotated directory tree |
| [docs/technical/units.md](docs/technical/units.md) | What each review-gated unit built and what it found |
| [docs/technical/dependencies.md](docs/technical/dependencies.md) | The reasoning behind each row of ARCHITECTURE's cross-block index |
