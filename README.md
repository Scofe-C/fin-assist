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
> See [ARCHITECTURE.md](ARCHITECTURE.md) for the full target structure with every
> unbuilt part marked, and the *What is not built yet* section below for the short
> version.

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

Everything below has been run, not just designed.

### Infrastructure and schema

- **Seven-service Docker Compose stack** -- `postgres`, `redis`, `web-api`,
  `web-ui`, `streamer-crypto`, `streamer-equities`, `worker`, plus a one-shot
  `migrate` and three development-only tools: MailHog for mail, `pgweb` for
  browsing the tables, and `streamer-replay` behind `--profile replay`. The
  streamer is two services because one process cannot hold two websockets to two
  providers; each derives its own Redis keys from its own `STREAM_SOURCE`, so the
  service name and the keys it writes cannot disagree. All base images pinned by
  digest, not tag. Comes up on Windows and Linux from one command -- healthy in
  full if `FINNHUB_API_KEY` is set, and see Configuration below for what happens
  when it is not.
- **28 Alembic migrations**: 26 tables, 5 `DOMAIN` types, range partitioning and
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
  `daily_bar` before the trading day; `day_open` reads the first minute bar of the
  day's **first session**, which `market_clock` supplies. Both are refused on a
  venue the captured calendar cannot answer for, and that refusal names which of
  the two it is: no calendar for this exchange, or a capture that has reached its
  horizon. A first bar arriving more
  than five minutes into the day is refused too: a streamer started at 06:00
  leaves a mid-session price sitting where an opening price belongs, and nothing
  in the row says so.
- **What is unimplemented is decided before anything is read.** Capability does
  not depend on data, so a rule must not come back "unsupported" or
  "INSUFFICIENT_DATA" according to whether a price happened to be in Redis -- the
  second answer sends somebody to fix a feed that was never the problem.

### The agent, and the chat endpoint

- **`POST /v1/chat` streams a real turn.** Progress events name the tool that is
  running; one `answer` event carries the whole verified reply. Prose is *not*
  streamed token by token, and that is a consequence rather than a preference:
  `numeric_verify` checks a complete response, so a figure rendered as it arrives
  is a figure a reader has already believed, and striking it through afterwards is
  worse than waiting a few seconds.
- **Every number in the answer is checked against the tool transcript before the
  answer exists.** A failure is fed back to the model once; a second failure
  withholds the prose and keeps the numbers, and the client is told which figure
  was rejected and what the transcript actually held.
- **A disconnect does not cancel the turn.** The run has already been paid for, so
  it finishes and commits with nobody listening, and
  `GET /v1/chat/runs/{run_id}` returns exactly what would have been streamed.
  Verified by killing a client three seconds into a real turn.
- **The provenance markers never reach a reader.** The model writes
  `$61,251[t1:quotes.0.price]` because that is what makes the figure checkable;
  `message.content` keeps it, and one function strips it on the way out.
- **Every provider is a demo surface, structurally.** The endpoint runs as the
  seeded user and takes no user id, and a test asserts it cannot grow one. Which
  provider answers is one environment variable, and both configured today are
  development surfaces -- for unrelated reasons, neither of them the price.

### The board, and the two display rules

`http://localhost:3000` after `seed_demo_portfolio.py`. A server component fetching
`GET /v1/positions` directly -- no BFF route, because only SSE needs to be piped and
the internal token never leaves the server either way.

- **Every figure is framed by its own `as_of`, and an old one degrades in three
  steps.** A fresh price renders normally with its time beside it. Past its
  exchange's display threshold the **whole row** greys, keeps its figures, and puts
  the exact age on hover -- the row rather than the price cell, because market value
  and P&L are that same price times something and are exactly as old. Past an hour
  the price, market value, P&L and weight collapse into one cell reading "data
  unavailable" plus the last known price and its time, because with no usable price
  those four are not missing but uncomputable.
- **An instrument that never had a price says so differently** from one whose feed
  died: there is no last known price to print, and collapsing the two would make a
  dead feed look like an instrument nobody streams.
- **An incomplete total is withheld, not partial.** When any holding cannot be
  priced, the market value and unrealized P&L read as unavailable and a banner names
  the symbols and the share of *cost basis* that is covered. The KPI row leads with
  the three totals the ledger always answers -- cost basis, realized P&L and fees --
  because those need no market at all. The weight column goes with the total, since
  a share of a partial sum reads as a share of the portfolio.
- **The frontend still parses no numbers.** Every figure arrives as a string;
  `lib/money.ts` is the only file allowed to touch a JS number, including the
  percentage that becomes a weight bar's width, and the coverage banner decides which
  rows it is about by filtering them rather than by parsing `"1/2"`.
- **A failed read shows nothing rather than something stale**, and distinguishes an
  unreachable API from one that answered and declined -- the 422 for a ledger holding
  a transaction kind with no folding rule is the one that will actually happen.

### The portfolio, and a simulated one to compute it over

- **Positions are a function, not a table.** `txn` is append-only and holdings are
  folded out of it on every read -- average-cost method, with a buy's fee
  capitalized into the cost basis and a sale deliberately leaving the average
  alone, which is the whole difference between average-cost and FIFO.
- **A transaction the fold has no rule for stops the read.** Six of the seven
  `txn` kinds have a rule; `fee` raises and names itself. Skipping one would report
  a smaller holding than the ledger describes.
- **Moving shares between brokers is not a trade.** `transfer_in` folds
  arithmetically as a purchase and `transfer_out` as a sale **minus the realised
  line** -- a custody change books no gain or loss, and folding one as a sale would
  manufacture a trading result out of paperwork. Both need a price the schema does
  not require: on the way in it is the cost basis carried over from the other broker
  and on the way out it is what the shares were worth as they left, and neither can
  be guessed. Typing the wrong one of those two into the box is the sharpest mistake
  this form allows -- it folds without complaint and silently rewrites every gain the
  position has.
- **A correction removes a pair, retroactively.** A row that corrects another one
  used to stop the read as well, on the grounds that folding it as a sale would
  manufacture realised P&L out of a data-entry fix. It does not now: the
  correcting row and the row it names are **both dropped** and neither one's
  arithmetic is applied, at every historical date rather than from the correction
  forward, because a transaction entered by mistake did not happen on any day.
  What still stops the read is a correction whose target is not in the ledger --
  nothing removes it, so applying it would be exactly the failure the refusal was
  written for. A chain of corrections, and two rows correcting one, are refused
  rather than netted: both have a plausible answer that is wrong.
- **A price that cannot be had is never a zero.** `market_value` is null with a
  reason, `total_value` is null while *any* held position is unpriced rather than
  being a partial sum, and `freshness` distinguishes four states -- `fresh`,
  `stale`, `unavailable` (we have a price but it is too old to quote as current)
  and `missing` (we never had one).
- **A cold cache falls back to the system of record.** The Redis last-price key
  lives for ninety seconds on crypto, so `get_quotes` degrades to the most recent
  `minute_bar` close and says `source: "last_bar"` when it does. Without that, a
  price simply vanished two minutes after the streamer stopped.
- **A foreign currency with no rate is refused, not assumed.** Converting at 1.0
  would be wrong by a factor of eight with nothing downstream to question it, so
  the demo's EUR holding reports that its value cannot be stated in the base
  currency. `daily_fx` is that writer, and it runs on a daily bucket -- so on a
  clone `fx_rate` is empty for up to a day, and in that window `total_value` and
  `coverage_by_cost` are both null with the banner naming the row. Run the backfill
  below to skip the wait.

Load a simulated portfolio for the seeded demo user:

```bash
uv run python scripts/seed_demo_portfolio.py          # idempotent; run it twice
uv run python scripts/seed_demo_portfolio.py --show   # fold and print, write nothing
```

Then fetch the prices it is valued against:

```bash
uv run python scripts/backfill_daily_bars.py --years 3   # keyless; ~1100 bars per coin
```

Not optional in practice, though nothing fails without it. The nightly `daily_bars`
job reaches back a week, so until this has run the daily history is a week deep: the
third display tier has little to fall back on when the streamer stops, and
`tests/contract/test_demo_fixture.py` -- which checks every recorded trade price
against the day it claims to have happened on -- **skips** rather than passes.

The trades live in `fixtures/portfolio/demo_txns.jsonl`, one per line, hand-written
and invented -- **no real portfolio goes through the free model tier**. The crypto
prices are values those instruments really traded at on those dates, checked by the
test above; the equities have no daily source until Alpaca, so theirs are unchecked. A data file
plus a loader rather than a fourth seed migration, because `txn` is append-only: a
migration's `downgrade` would have to `DELETE FROM txn` and so would be the first
thing to break the invariant its own table exists to hold.

Reports for the periods that closed before this system existed:

```bash
uv run python scripts/backfill_reports.py --user 1 --dry-run      # the plan, no writes
uv run python scripts/backfill_reports.py --user 1 --months 12    # figures only, free
uv run python scripts/backfill_reports.py --user 1 --months 12 --narrative
```

Nothing needs it -- `agent_report` writes each week and month as it closes -- but a
clone's archive is empty until a period ends, and the whole history has always been
computable: `txn` carries the real `trade_date` and `daily_bar` reaches three years
back. `--narrative` is opt-in because it spends about $0.02 a report.

**It sends no mail on any path**, and that is not a flag: the `outbox` row for a
report is written by `agent_report`, a job this script does not run. Nobody wants
twelve emails at once.

Then ask a question that needs them:

```bash
uv run python scripts/try_agent_turn.py "what do I hold and what is my unrealized P&L?"
```

### Reports, and their delivery

A `report` row per week or month that has closed, for each user, frozen by a
compare-and-set so a period's figures are written exactly once. Every section of
the Block 07 facts schema is present, and the five it cannot compute carry a
named reason token rather than a zero or an absent key.

The prose is a separate job with no tools, grounded by `verify_within` against
the *rendered* figures table rather than against a tool transcript -- and stricter
for it, because in a string a person is about to read a scale change is a
different number rather than a rendering choice. A summary that does not verify
leaves the report at `facts_ready` with every figure intact.

The mail is written in the freeze's own transaction rather than by the narrative
job, so the requirement that a report with no analysis still sends its numbers is
structural instead of a branch. `/reports` serves the archive, one report, a
printable view sharing one renderer with the page, and a CSV that keeps full
precision where the page rounds.

### Preferences, and the ones a model proposes

Five preferences on an append-only table, each rendering as one of five tiers,
and two of those tiers may not be called the user's own: a default nobody has
seen is not a preference. `/settings` shows the same verdict the prompt is built
from, because both read one classifier over one statement rather than each
deciding for itself. One of them, `report_focus`, changes which fields a weekly
report states, and the document records which reading shaped it.

The model may also **propose** one from a conversation. What makes that safe is
not the row's status: it is that the quote must appear verbatim in a `user`
message of that same conversation, or nothing is written at all. A proposal
enters no prompt, waits on a card at the top of `/settings` and at the end of a
report, and expires on a daily job if nobody ever answers it.

### Reading the logs

Every service logs one JSON object per line with `trace_id` as a top-level field.
`scripts/logs.py` reads them all back as a single timeline, ordered by each
record's own timestamp rather than by the order Docker happened to receive it:

```bash
uv run python scripts/logs.py                       # last 15m, every service
uv run python scripts/logs.py --errors              # WARNING and above
uv run python scripts/logs.py --trace d82b0a1b0638  # one chain, every process
uv run python scripts/logs.py --service worker --since 2h
uv run python scripts/logs.py --grep outbox --since 24h
```

`--trace` is the one that matters, and it is the skeleton-acceptance criterion
made cheap. One id follows an alert from the scheduler enqueueing the evaluation,
through the state transition, to the mail leaving thirty seconds later in a
*different job* -- which is how you can see that the send is logged under the
evaluation's traceparent and not its own. That was a real defect, found by hand,
and this is what checks it stayed fixed.

Two things it deliberately does rather than the tidier alternative. Logs are
bounded in `compose.dev.yml` (10MB x 5 per service) because Docker's `json-file`
default carries no rotation options at all and the file grows until the disk
does -- measured at 3-4MB a day across this stack. And a line that is not our JSON
is **shown**, not dropped: four of the nine services are third-party images that
log plain text, and a tool that kept only what it could parse would hide
postgres reporting its own errors. Lines stating no level at all are excluded from
`--errors` and counted in the footer, so their absence is visible.

### Engineering gates

`uv run python scripts/check_all.py` runs sixteen checks in about 70 seconds and
reports `PASS` / `FAIL` / `SKIP` as three distinct outcomes:

| Gate | Enforces |
|---|---|
| `ruff` | lint and import order |
| `check_no_float_money.py` | `float(` appears only in `domain/risk_model.py` |
| `check_ascii_source.py` | source stays ASCII / English-only |
| `lint-imports` | `domain/` imports no `store`, `providers` or driver |
| `check_openapi_drift.py` | committed `openapi.json` matches the code |
| `check_api_types_drift.py` | committed `frontend/lib/api-types.ts` matches `openapi.json` |
| `check_frontend_token.py` | `INTERNAL_API_TOKEN` is read in exactly one frontend module |
| `check_message_catalogues.py` | `en.json` and `zh.json` agree on keys and placeholders |
| `check_doc_links.py` | every `](FILE.md#anchor)` between the tracked docs resolves |
| `check_skills.py` | skill frontmatter, token ceilings, tool names exist |
| `pytest tests/unit` | the domain and decoder tests; zero services required |
| `pytest tests/contract` | contract + fixture replay (needs live Postgres) |
| `pytest tests/eval` | Regime 3 mode A: replayed prose against live tools in a frozen world |
| `pytest tests/e2e` | the acceptance against the running stack; `--e2e` only |
| `eslint` | the frontend money rules, including decimal.js's own `toNumber()` |
| `vitest` | the pure frontend modules: money formatting, SSE framing |

The unit suite passes with no Postgres, no Redis and no network. `ci.yml` runs
most of this list -- the static gates, the Linux and Windows unit matrix, the
contract suite against a real Postgres **and** Redis, and the regime A eval --
and its own header enumerates the delta rather than summarising it. **Four rows
run here and not there**: `check_message_catalogues.py`, `vitest`, api-types
drift, and `tests/e2e`. That is why `check_all.py` is still what guards a commit
locally, and closing those four is the remaining CI work.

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

- **AkShare, and a fallback *chain*.** Alpaca, Frankfurter and Binance's REST
  klines all poll on a schedule (Units 11 and 19), so `ingest_poll` exists and the
  database holds three years of daily bars in both adjustment series. AkShare is
  still unscheduled -- no module, no dependency, no code. And what is there is not
  yet a fallback *chain*: three sources that each own their own instruments is not
  two sources that can answer for the same one.

  `fetch_prev_close` is also still unwritten. The websocket feeds push trades and
  never yesterday's close, so `drawdown_from_ref(prev_close)` reads its reference
  off `daily_bar` and reports `INSUFFICIENT_DATA` when the poller has not run --
  which is honest, but it means the reference arrives on the nightly rhythm rather
  than at the open.
- **Two of the four rule types, and parts of the two that work.**
  `vol_normalized_drop` and `limit_proximity` have no evaluator -- the second needs
  an A-share spot feed. `drawdown_from_ref` is refused on two of its four
  references, `cost_basis` and `trailing_high_n`. `metric_threshold` is refused on
  two of its eight metrics, `beta_vs_benchmark` and `benchmark_sigma_percentile`,
  because a benchmark comparison has no evaluator. The series itself arrived in Unit
  34 -- `SPY` carries an `alpaca` alias and three years of both adjustment series --
  so what blocks these two is now only the code that would read it. Everything
  unimplemented is recognised and skipped with a log line rather
  than silently ignored, and the skip names **which** of five reasons it is,
  because they are five different fixes.
- **Watchlist, alert rule creation, and correcting a transaction.**
  `/v1/positions`, `/v1/accounts`, `/v1/pnl`, `/v1/holdings/{symbol}`, `/v1/txn`
  (read **and**, since Unit 39, write), `/v1/instruments`, the three `/v1/alerts`
  reads and the acknowledgement write, the three `/v1/reports` reads, the five
  `/v1/preferences` routes, plus `/v1/chat` and its run fetch, are all live -- so
  `FIRING -> ACKED` has had a trigger since Unit 18, a preference has had a writer
  since Unit 30b, and the ledger has had one outside a seed script since Unit 39.
  `/v1/watchlist` does not exist, which is what blocks watchlist tier management on
  `/settings`; rule creation and deletion are blocked on a design decision about
  whether a rule belongs to a user or to an account, and on the fact that "delete"
  cannot be a `DELETE` -- `alert_rule` versions are kept forever for
  `alert_event.rule_version`.

  Adding a transaction is now a form on `/holdings`, and since Unit 40 so is adding an
  **instrument** -- `POST /v1/instruments` plus `GET /v1/venues`, so the catalogue grows
  without a migration. That write enforces three things at the write door which nothing
  else catches in time: the venue must be one this build has a provider for (`XSHG` and
  `XSHE` are excluded because AkShare has no code, not because of a calendar); the
  provider's symbol quota, whose existing check fires at *subscribe* time and takes the
  whole connection with it; and one tick feed per instrument. It also schedules three
  years of daily history in the create's own transaction.

  **Correcting a transaction** is built too, and it is the eighth write: a button on each
  row of the holding-detail ledger, posting one id. Everything else about the row it
  appends is derived from the row being corrected, so a client cannot claim to undo ten
  shares while writing a row that undoes one. There is still no edit and no delete, and
  there will not be -- on an append-only ledger a correction *is* a row, and both rows stay
  in the table naming each other. `scripts/seed_demo_portfolio.py` still offers no
  `--reverse`, which is now a choice about a development script rather than a consequence
  of the fold. **Deactivating an instrument** is unbuilt for a different reason -- it
  changes what the streamer subscribes to and what the nightly poller fetches, so it is a
  write with three consequences. Entering a **transfer** is built as of Unit 44, so
  `fee` is the only `txn` kind a form cannot write -- and it stays that way, because a
  fee row carries no direction the schema pins and is not a position event at all.
  Creating and **closing** an account is built: the
  `/holdings` panel's third form, and the only one of the three that also lists what
  exists -- because a closed account has to stay visible somewhere or a mistaken
  closure has no way back. Closing is not deleting: the transactions stay in every
  figure, the switcher stops offering the scope, and the entry form stops accepting
  it. There is no **re-open** and no **rename**, both for the same reason -- a closed
  account keeps its name reserved, so either one is really a decision about whether a
  closed name may be reused.

  **Re-running a failed backfill is unbuilt**, and it is the gap an operator meets first.
  A create schedules its history in the same transaction; a *second* create answers
  `already_exists` and schedules nothing, by design. So if that job dies -- for instance
  against a worker deployed before the handler existed, which is how Unit 40 found it --
  the instrument exists with no history and nothing queued, and there is no way to ask for
  another from inside the product. The `dead` job carries the instrument id in its payload;
  recovery today is an `INSERT INTO job` by hand.
- **Chat history that outlives the session.** The *backend* takes more than one turn
  since Unit 45: `POST /v1/chat` accepts the thread it continues, loads the earlier
  turns into the prompt, and answers under the preferences turn one froze. A thread
  holds sixty turns and then refuses -- a cap that used to be the only thing standing
  between a long thread and an answerless turn, and is now a measured bound either side
  of compaction layer 2 -- and it refuses a turn at all if the tool list or
  skill index has moved since it was opened, which is the invariant's first enforcer
  rather than a new rule. Since Unit 46 the page renders the conversation as a stack of
  question-and-answer cards, each with its own timestamp and run id, surviving a reload
  along with the thread it continues and marking where one thread ended and the next
  began.

  What is missing is the tier above that: history across sessions, and `/chat`'s
  designed "full run history with search". Both are one absent endpoint -- nothing
  lists a user's runs -- and the card is deliberately shaped as the row such an endpoint
  would serve, so that arrives as a data source rather than as a rewrite. Two things
  `page-ask.md` asks for are also absent with the reason recorded: an account scope on
  a card, because nothing scopes a turn and no table has the column, and cost visibility
  as a preference, because there is no such preference and the cost is already shown.
- **The rest of the agent.** Four tools over data that already exists, plus
  `context_retrieve` and `load_skill`. `numeric_verify`'s L4 async judge waits on
  Block 08's mode B, and so does the rubric judge. All three compaction layers are in, and the
  third of them only since Unit 49 -- Unit 47's record said "all three" when layer 3
  could name a tool call and not a message, which meant a turn replaced by a summary
  was unreadable for the rest of that turn. Layer 2 writes the summary with the same
  client the turn uses, billed to the same run, and it is refused outright if it
  carries a digit, a Chinese numeral or a receipt marker -- a summary has no
  transcript to be checked against, so every number in one is unsourced by
  construction. Layer 3 is what makes that survivable: the summary block lists the
  turns it replaced as `m1, m2, ...` and `context_retrieve` reads any of them back.
  A message comes back as prose marked `is_evidence: false`, so it restores what was
  said and grounds no figure -- for a number the model calls a tool again.

  Unit 49 also found layer 2 running only at a turn's **first** checkpoint. The
  question being asked is folded into the history so round two does not lose it, and
  the boundary that separates this turn from the thread was counting rather than
  reading a mark -- so once a tool round had happened, compaction reported a
  malformed history and summarized nothing. Which is the checkpoint that matters: a
  context goes over the threshold *because* tool results arrived.

  What is not in is persistence: the summary lives for one turn, `message` stays the
  record, and `conversation.summary` still has no writer. So a long thread is
  compressible but not yet cheap. **Both hosted providers are
  demo surfaces only**, for unrelated reasons and neither of them the price:
  Google's terms say unpaid content is used to improve its products and may be
  read by human reviewers, and DeepSeek -- which has no free tier at all -- says
  in its privacy policy that inputs train its models. So both drivers run as the
  seeded user and never a real portfolio.

  Since Unit 48 there is a third: `LLM_PROVIDER=ollama` runs a Qwen on the machine
  itself, with no key and no bill, which is what makes trying a prompt change cost
  nothing. It is also the first provider whose data question answers yes -- the
  request never leaves the box -- though that on its own does not move
  `MODEL_SAFE_USER`, which is a decision of its own. What it cost to add was one
  measured failure: Ollama silently truncates a prompt longer than its context
  window and answers 200 from whatever survived, dropping the *front* -- the system
  prompt. So the client sends `num_ctx` on every request and refuses a response
  whose own token count reached it. A local model is weaker in a way worth knowing
  too: a two-tool question completed and verified, with one citation on three
  figures where a hosted model carries one per number, and it is the citations that
  L2 and L3 of `numeric_verify` need to fire at all.
- **The rail's status block.** The nav rail's footer is designed to show streamer
  liveness, last tick age and the worker heartbeat, and none of the three has an
  HTTP surface a server component can read -- `/metrics` is Prometheus text, not
  JSON. That is a backend endpoint before it is a frontend change.

  No chart library is used, and that is now a refusal rather than a gap. The P&L
  series, the allocation bar and the contribution bars are all hand-built from the
  geometry in `frontend/lib/money.ts`, which is what keeps the one module allowed a
  JS number the only one that has one.
- **Five of a report's figures, and the skills layer.** Units 29a to 29d built the
  document, every way of reading it and its delivery; Units 30a to 30d built the
  preferences that shape it and the proposal path a model writes one through.
  Block 07 is closed. What a report still cannot state is five fields that carry a
  named refusal rather than a number, because this build has no benchmark series,
  no drawdown evaluator, no root finder for a money-weighted return and no FX
  attribution -- each of which is its own piece of work rather than a report
  problem.

  Block 08 has its first tier. Regime 3 replay mode A runs the real loop over the
  real tools with a recorded model, against a **world** that owns its own ledger,
  instruments, prices and clock inside a rolled-back transaction -- because a
  recording carries fixed numbers and the tools read live prices, and an eval that
  goes red because the poller ran is one somebody switches off. Three golden cases
  so far against the design's thirty, and seven tests about the harness, the first
  of which watches a case go red. What it found is worth stating: prose grounding
  alone would have **forgiven a world whose prices moved by a factor of a hundred**,
  because the verifier's tolerance admits exactly that scale for a ratio -- so a
  golden assertion with no tolerance sits beside it, and the mutation test that
  found this is kept.

  Still unbuilt in that block: mode B and everything needing a real model, Regime
  2's volatility evaluation (blocked on a decision -- the candidate model is GARCH,
  `arch` is a measured 221MB this project refused twice, and `risk_model` has no
  loss function at all), the release pipeline, and image publishing. The CI
  layering itself landed in Unit 33 -- Redis on the contract job, the eval tier as
  its own job, and `--require-services` so an absent service fails instead of
  skipping -- and what is left of it is the four rows named above.

  Block 05's skills layer is half built. Tiers 1 and 2 run -- an `always` skill in
  the prefix, an index the model routes on, `load_skill` for the body -- with two
  of the four skills. `drawdown-diagnosis` names two tools that do not exist and
  would be refused by the gate that now checks exactly that;
  `portfolio-review`'s framework is written inline in the report prompt, so
  landing it is a `report@3` bump plus a deletion, and until then the report
  path's deterministic injection has nothing to inject and
  `report_narrative.skillset_version` stays NULL.

- **One calendar-day stand-in, of the six there were.** Counting landed in Unit
  26b, so `REFERENCE_MAX_AGE_DAYS` became `REFERENCE_MAX_MISSED_SESSIONS` and the
  poller stops at each venue's own last close. What remains is
  `staleness.CLOSE_MAX_AGE_DAYS`, and it is not waiting on the calendar:
  `close_within_window` takes an **age in seconds**, and no number of seconds
  becomes a session count without the bar's own date and a `now`. XSHE also keys
  both threshold tables and has no captured calendar at all, so the calendar-day
  rule survives underneath as the uncovered-venue fallback whatever else changes.
- **Auto-refresh, which is owed and has no unit number.** Nothing in the browser
  ever issues a second request: the pages are `force-dynamic` with `cache: "no-store"`,
  so a market value is correct when the server renders it and never afterwards. Unit
  38 deferred this to "Unit 39"; that number was reassigned to the transaction write
  before either was built, so the debt is real and unnumbered. The cost was measured
  rather than guessed -- 231KB at minute resolution, which is traffic and not storage
  -- and what it needs first is a refresh *policy*, because a page that reloads
  itself has to decide what happens to a form somebody is halfway through.
- **A forced reconnect against a real endpoint.** The unit tests cover "the socket
  ended, redial", but no real drop has ever been provoked. Waiting for one is cheap;
  simulating one well is not.
- **Finnhub's trade-conditions field.** The decoder drops `c`, which for US equities
  decides whether a trade updates the official last price. That was a deferral rather
  than an oversight, and it is now testable. The first captured recording was all
  `BINANCE:BTCUSDT`, taken out of hours, so the field could not appear in it;
  `fixtures/ticks/trades_equity.jsonl` is AAPL during a session and carries it.

Smaller things, named here so they are not lost:

- `search_instruments` as an agent tool -- three lines of logic, its own change,
  because it bumps `toolset_version` and moves the front of the cached prefix.
- `get_bars`, the seventh of Block 03's portfolio reads, which has no reader; it is
  also what the empty price-chart slot on the holding detail page is waiting for.
- The freshness label has no room in the holdings column budget at 768, which needs
  re-measuring with `measure_layout.py --fit` in both locales.
- A transaction entry point on the holding detail page, pre-filled with that symbol.
- The `note` column on `txn` reaches the wire and nothing draws it.
- `stream_status` carries no venue: one equities connection covers XNAS, XNYS and
  ARCX, and the record names none of them.
- No `BarProvider` protocol, so the three REST sources share no seam the way the two
  websocket feeds do.
- `market_clock.previous_trading_day` was named in the plan and never written;
  `sessions_between(x, d, d + 1) == 0` answers the same question.
- `validate_schedule` checks only that *scheduled* kinds have handlers, so an
  unregistered event-driven kind shows up as a `dead` job and nothing else.
- `GET /v1/instruments` neither pages nor filters. When twenty rows stops being
  true the answer is a search resource, not an optional `q` on a catalogue.
- `schemas/` holds one of the four types this codebase consumes.
- The `/settings` unread badge, and a daily provider liveness workflow.

Three things read like gaps and are not:

- **No chart library**, though `lightweight-charts` and `recharts` are both
  installed. Handing either one a `number[]` is precisely what the money rules
  exist to prevent, so this is a refusal that has already been made.
- **Skill tier 3** (`load_skill_reference`) is refused by the skills design itself.
- **Allocation colour follows rank, not entity**, so changing account scope can
  repaint a holding. The alternative is hashing the symbol, where a collision makes
  the legend lie; this is a chosen trade-off.

The hard gate before chat could go in front of anyone was `numeric_verify` plus
replay regime A, and both are in place in the sense that matters: the checks run
inside the turn, a failure is fed back once, and an answer that still does not
verify is withheld rather than published. That gate is now closed over HTTP as
well. The next milestone is the page in front of it.

Being a blocking check, its own failures are the ones worth reading. Every answer
it has ever withheld -- three, across the whole run history -- was a **correct**
answer, refused for the same reason: a provenance marker written for something
that is not a quantity, such as the currency code or the timestamp beside a price,
was read as a second claim about the price itself. Unit 9 decided which number a
marker is about by what the marker points at rather than by how close it sits,
because counting real traffic showed a fifth of well-formed markers sit one space
away from their number and an adjacency rule would have discarded all of them.

---

## Running it

Docker Compose is the only supported way to run the stack, and it behaves
identically on Windows and Linux.

```bash
cp .env.example .env        # fill in what you have; provider keys are not
                            # needed for the replay path
docker compose -f compose.dev.yml up --build
docker compose -f compose.dev.yml down
```

`down` keeps the data. **`down -v` deletes the `pgdata` volume and with it the
ledger** -- take a backup first, and see below for what that means.


| Service | URL |
|---|---|
| API | http://localhost:8000/healthz `/readyz` `/metrics` `/v1/chat` `/v1/positions` |
| UI | http://localhost:3000 |
| MailHog | http://localhost:8025 |
| pgweb | http://localhost:8081 -- browse the tables, dev only |

`pgweb` is a development table browser, in the same category as MailHog: it never
ships, and it exists because there is no read API yet, so `psql` was the only way to
look at what the rest of the stack produces. It is the one service bound to
`127.0.0.1` rather than `0.0.0.0` -- an unauthenticated database console reachable
from the network is a different class of exposure from a health endpoint.

Asking it something, which needs `LLM_API_KEY` and `INTERNAL_API_TOKEN` set:

```bash
curl -N http://localhost:8000/v1/chat \
  -H "X-Internal-Token: $INTERNAL_API_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"question":"what is BTCUSDT trading at?"}'
```

The stream is `progress` events naming each tool, then one `answer`. Losing the
connection does not lose the answer: `GET /v1/chat/runs/{run_id}` returns it, and
the run is never re-run. The token is a shared secret between the BFF and the API
and never reaches a browser; an unconfigured one refuses every caller rather than
allowing all of them.

Backend development:

```bash
uv sync --frozen
uv run pytest tests/unit -q             # domain layer, zero I/O
uv run pytest tests/contract -q         # contracts + fixture replay
uv run alembic upgrade head             # or downgrade -1
uv run python scripts/check_all.py      # everything, ~35s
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
assembly, tools, budget, compaction, `numeric_verify` and the model, in one call.
The endpoint has taken over as the way a person asks a question; the script stays
because it prints the outcome, the verdict and the budget in one screen, which is
what you want when the thing under investigation is the turn rather than the
transport. Like the endpoint, it withholds the prose when verification failed
rather than printing an answer the checks rejected.

Frontend development:

```bash
cd frontend
cp .env.local.example .env.local     # API_BASE_URL + INTERNAL_API_TOKEN
corepack pnpm install
corepack pnpm dev                    # http://localhost:3000, full HMR
corepack pnpm lint && corepack pnpm build
```

The compose stack deliberately gives `web-ui` no source bind mount -- bind mounts
are slow on Windows and `next dev`'s many small reads are the worst case for them
-- so the fast loop is `pnpm dev` on the host against the API compose already
publishes on 8000. The cost is real and has to be paid: that loop runs `next dev`
rather than the standalone build the image ships, so **`pnpm build` before every
commit and `docker compose -f compose.dev.yml up --build web-ui` before review**.

`lib/api-types.ts` is generated from `openapi.json` and **committed**, because the
image is built with `./frontend` as its context and cannot reach the spec.
Regenerate after any API change:

```bash
uv run python scripts/check_api_types_drift.py --write
```

### Backups, and why there is a script for it

The ledger is the only thing in here that cannot be re-fetched. Bars, FX rates
and ticks all rebuild from a provider; `txn` is hand-entered, append-only, and a
correction appends a second row rather than editing the first -- so there is no
copy of it anywhere else, and nothing in the product removes a row either.

```bash
python scripts/backup_db.py           # -> backups/fin-<utc-stamp>.dump, verified
python scripts/backup_db.py --keep 30
```

Two things it does that a bare `pg_dump` does not. It **verifies every dump**,
with no flag to turn that off: `pg_restore --list` reads the archive's table of
contents, so a dump truncated by a full disk fails now rather than three months
from now when it is the only copy. And it writes **outside the volume it is
backing up** -- `backups/` is on the host and gitignored, because a dump stored
in `pgdata` is deleted by the same command that makes you need it.
`FIN_BACKUP_DIR` overrides the destination.

The verify step earned its keep on its first run. The dump was fine and the
*check* was broken: `pg_restore --list /dev/stdin` looks like the obvious form
and fails with `did not find magic string in file header`, because a
custom-format archive has to be seekable and the stdin `docker compose exec -T`
hands over is not. That is the exact shape of failure this script exists to
catch, met immediately.

Restore is printed rather than performed -- it is destructive and belongs to a
person who has decided to do it:

```bash
docker compose -f compose.dev.yml exec -T postgres \
  pg_restore -U fin -d fin --clean --if-exists < backups/fin-<stamp>.dump
```

**A backup that has never been restored is not a backup.** Restoring into a
scratch database is the non-destructive way to prove one, and it is worth doing
after the first backup rather than after the first loss:

```bash
docker compose -f compose.dev.yml exec -T postgres createdb -U fin fin_restore_test
docker compose -f compose.dev.yml exec -T postgres sh -c \
  'cat > /tmp/r.dump && pg_restore -U fin -d fin_restore_test --no-owner /tmp/r.dump' \
  < backups/fin-<stamp>.dump
# compare, then:
docker compose -f compose.dev.yml exec -T postgres dropdb -U fin fin_restore_test
```

### The walking-skeleton acceptance

One drawdown, one mail, one recovery, across the processes on the alert path.
Nothing is mocked and no network is used.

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
the seeded rule instead -- so it needs the **replay profile**, and the two live
streamers stopped. `fixtures/ticks/dev.jsonl` and this recording both cover
instruments the live feeds cover, and two feeds over one instrument make a
`minute_bar` row that sums both:

```bash
docker compose -f compose.dev.yml up -d --build
docker compose -f compose.dev.yml stop streamer-crypto streamer-equities
STREAM_REPLAY_PATH=/app/fixtures/ticks/alert_drawdown.jsonl \
  docker compose -f compose.dev.yml --profile replay up -d streamer-replay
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
  time, and once more than `staleness.REFERENCE_MAX_MISSED_SESSIONS` (3) sessions
  have traded since it, every evaluation becomes `INSUFFICIENT_DATA` rather than
  measuring against a stale number. The seeded instrument is CRYPTO, which trades
  every day, so that is four days. Re-run the seed to reset it:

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
| Containers | Docker Compose, seven services (the streamer is one process per feed) |

Versions are pinned to the patch level with no `^` or `~` ranges, and lockfiles
are committed. Base images are pinned by digest.

Deployment target is a 2GB VPS. Measured idle footprint of the full stack is
245MiB RSS against a 600MB budget; the backend image is 316MB and the frontend
image is 285MB.

## Configuration

`.env.example` is committed and documents where to obtain every value.

**Two tiers, and the difference is deliberate** (`app/settings.py`). `DATABASE_URL`
and `REDIS_URL` have no default and fail when settings are constructed -- nothing
in this system does anything useful without them. Every other secret defaults to
empty and fails on the one code path that needs it, through `require_secret()`,
which names the variable, so only the feature you actually reach complains.

**One service is now an exception to that, and it is worth reading before the
first `up`.** Since the market source became real, compose starts
`streamer-crypto` (Binance, no credential) and `streamer-equities` (Finnhub,
which needs `FINNHUB_API_KEY`). With no key that one service logs a single record
naming the variable and exits 2, and `restart: unless-stopped` loops it; nothing
else in the stack is affected, and the crypto feed is live either way. For a
stack that is healthy with **no keys and no network**, use the replay profile:

```bash
docker compose -f compose.dev.yml stop streamer-crypto streamer-equities
docker compose -f compose.dev.yml --profile replay up -d streamer-replay
```

While the replay profile is what is running, `/metrics` exports no streamer
series. That is by design rather than a fault: web-api enumerates a *declared*
list (`STREAM_INSTANCES`, default `binance,finnhub`) because it cannot ask a
container which feed it opened, and a declared instance that is not running looks
exactly like a dead one -- absent, never zero. Set `STREAM_INSTANCES=replay` on
web-api if you want the series while replaying.

Note that Finnhub allows one connection per key, so `scripts/capture_ws_fixture.py`
cannot run while `streamer-equities` is up -- and the symptom of trying is silence
for one of them rather than an error.

Needed at startup: `DATABASE_URL` `REDIS_URL`. Needed by the feature that uses it:
`INTERNAL_API_TOKEN` (every `/v1` call), the selected LLM provider's key (a chat
turn), `FINNHUB_API_KEY` (the equities feed, which the default stack starts) or
`ALPACA_*` (historical daily bars; a paper-trading credential is enough),
`SMTP_*` (real mail rather than MailHog). Read but not yet enforced anywhere:
`SESSION_SECRET`, which belongs to the cookie session Block 06 describes and has
no reader until that lands.

**Switching provider is one variable.** `LLM_PROVIDER` is `gemini` (the default),
`deepseek` or `ollama`. The two hosted ones each have their own key -- `LLM_API_KEY` from
[Google AI Studio](https://aistudio.google.com/apikey),
`DEEPSEEK_LLM_API_KEY` from
[DeepSeek](https://platform.deepseek.com/api_keys) -- because they are separate
accounts and one shared variable would have to be re-pasted to switch. The name
matters: settings are read with `extra="ignore"`, so a variable that does not
match a field -- `GEMINI_API_KEY`, say -- is discarded in silence, and the failure
looks like a key that is configured and does nothing.

`LLM_MODEL` and `LLM_FALLBACK_MODELS` are both optional and empty means "this
provider's default chain", which is what keeps the switch to one variable. Name a
model and it is checked against the provider before anything opens a socket, so
`LLM_PROVIDER=deepseek` left beside a Gemini `LLM_MODEL` fails naming both
variables instead of dying on its first request. Every entry also needs a price in
`agent/budget.py`, or degrading to it ends the turn it was meant to save.

**`ollama` is the local one and needs no key.** It reaches a model running on the
machine, so what it needs instead is an address and a context window:
`OLLAMA_BASE_URL` (which differs per *process* -- a shell reaches `localhost`, a
container reaches the host, and `compose.dev.yml` sets that) and `OLLAMA_NUM_CTX`.
The second is not decoration. Ollama silently truncates a prompt longer than its
context window -- 200, no error, and the part it drops is the front, which is the
system prompt -- so the client sends the window explicitly and refuses any response
whose own `prompt_eval_count` reached it. 16,384 is the default because it is the
largest window that keeps a 7B model wholly in VRAM on an 8GB card; a bigger card
can raise it. Expect a cold model load of a few seconds to half a minute, which is
why no *trigger* defaults to it: naming it in `LLM_PROVIDER` is how it is used.

**Neither hosted provider may be pointed at a real portfolio, and paying does not
change that.** Gemini's free tier is excluded by Google's terms for the Unpaid Services;
DeepSeek has no free tier at all and is excluded anyway, because its privacy policy
says inputs train their models and the opt-out it offers is a consumer-product
setting with no verified API equivalent. The rule is about the provider's
commitment rather than the price -- see `ARCHITECTURE.md`, product boundaries --
and a new provider's terms belong in `.env.example` beside its key.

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
  agent/       the tool loop, budget, context, verification, the model client
  api/         FastAPI app, health endpoints, /metrics, /v1/chat and its SSE
               framing, fourteen read-only resources -- positions, accounts,
               pnl, holdings, txn, alerts, reports, preferences, instruments
               and venues -- and ten writes
  domain/      pure functions, zero I/O, import-linter enforced -- the ledger fold,
               valuation, the alert machine, both staleness tables
  health/      liveness, readiness, heartbeat, exec probes
  providers/   external market data adapters, both the websocket and the REST half
  services/    streamer, worker, job runtime, ingestion, alerts, outbox, DTOs
  store/       Postgres and Redis access
migrations/    28 Alembic migrations
schemas/       JSON Schema for alert rules
scripts/       CI gates, the local check runner, and the developer tools that are
               deliberately not gates: the fixture captures, the portfolio seeder,
               and logs.py, which reads the whole stack as one timeline
tests/         unit (no I/O, property-based over the ledger), contract (needs
               Postgres and Redis), eval (regime 3 mode A) and e2e (needs the
               whole stack, opt-in)
frontend/      Next.js App Router -- seven routes and two BFF routes
evals/         the frozen world, the case format and the golden cases
fixtures/      recorded provider frames, synthetic ticks, and the demo portfolio
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the planned structure, the
component-by-component build status, and the invariants that hold across the
whole codebase. Two files hang off it and are read on demand rather than up
front: [units.md](docs/technical/units.md), what each review-gated unit built and what it
found, and [dependencies.md](docs/technical/dependencies.md), the rationale behind
each row of
its cross-block dependency index.
