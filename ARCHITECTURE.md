# Architecture

The planned shape of fin-assist, and how much of it exists. This is the design
document; [README.md](README.md) is the introduction.

Every section marks build status:

- **built** -- implemented and exercised by tests
- **partial** -- exists but incomplete, with the gap named
- **planned** -- fully designed, no code

---

## 1. Runtime topology

Six long-lived services, plus a one-shot migrator and two development-only tools.
One command brings the whole thing up, identically on Windows and Linux.

| Service | Role | Status |
|---|---|---|
| `postgres` | System of record, job queue, transactional outbox | built |
| `redis` | Last price and rate-limit token bucket only; `--save ""`, no persistence | built |
| `migrate` | One-shot `alembic upgrade head`, runs before anything else | built |
| `web-api` | FastAPI. Read-only REST plus chat SSE. Runs no scheduled work | partial (health, metrics, chat SSE, and five read-only resources: positions, accounts, pnl, holdings and txn) |
| `web-ui` | Next.js App Router. Thin BFF, no business logic | partial (the board, `/holdings`, the holding detail page and the chat page; `/alerts` and `/reports` remain) |
| `streamer` | WebSocket ingestion, last price, minute bars | partial (Binance and Finnhub trades; no reconnect proven against a real drop) |
| `worker` | Poller, alert engine, outbox sender, agent runs | partial (job runtime, alert evaluation, outbox sender) |
| `mailhog` | Development mail sink, never sends real mail | built |
| `pgweb` | Development table browser. Bound to `127.0.0.1` only, unlike everything else here: an unauthenticated database console reachable from the LAN is a different class of exposure from a health endpoint | built |

`migrate` is a separate service rather than an entrypoint step: multiple
replicas starting at once would race over the migration. There is one replica
today, but this shape costs nothing now and changing it later means touching
both the entrypoint and the orchestration.

Redis holds no durable state by design. A cold Redis means `INSUFFICIENT_DATA`,
not a price of zero -- which is the missing-versus-zero invariant applied to
infrastructure.

### Health contract

`/healthz` is liveness and checks no dependency. `/readyz` checks Postgres,
Redis and the Alembic head. Compose `depends_on` uses liveness, because a
readiness-based dependency turns one dependency blip into a cascading restart.

The `streamer` and `worker` have no HTTP server and are probed by `python -m
app.health.probe <name>`, which checks a heartbeat plus -- for sources that
promise a continuous feed -- the age of the last tick. Heartbeat alone cannot
tell you the connection is alive but has produced nothing for 90 seconds.

## 2. Data flow

```
Finnhub WS ---+
Binance WS ---+--> streamer --> Redis lp:{id} --+
                                                |  per-minute job
Alpaca / AkShare / Frankfurter --> poller --> Postgres --> alert_engine
                                                                |  same txn
                                                        outbox --> SMTP

browser --cookie--> Next.js (server fetch) --token--> FastAPI --> Postgres/Redis
```

Two independent rhythms, and conflating them is the classic mistake:
**ingestion is continuous** (WebSocket push, polling), **evaluation is discrete**
(once a minute). Changing the evaluation rhythm must not change alerting
behaviour -- the state machine keys off a `condition_met_since` timestamp, not a
counter, so the rhythm is a pure performance knob. If changing it changes
behaviour, that is a bug.

The alert write and the outbox insert share one transaction. That is the entire
reason Postgres is the outbox: an alert that fired and a mail that will be sent
commit together or not at all.

## 3. Layering

```
              domain/     pure functions, zero I/O
              fold_positions - value_positions - estimate_vol - anomaly
                              |
              services/   load data -> call domain -> return a Pydantic DTO
                 +------------+------------+
              API / UI    report.facts   agent tools
```

**One calculation, three consumers.** The DTO is the shared contract: the chart,
the report facts and the agent's tool result are the same Pydantic object
serialized three ways (HTTP JSON, `jsonb`, tool result JSON). When the chart
shows -3.2% and the model says -3.2%, that is because they are two consumers of
one function return -- not two calculations that happen to agree. Disagreement is
structurally impossible rather than merely unlikely.

The direct consequence: **agent tools contain no calculation logic.** A tool
validates arguments, calls a service, and serializes. A tool that needs logic
absent from `services/` is a signal that `services/` is incomplete -- the logic
goes there, never into the tool.

`domain/` doing zero I/O is enforced, not merely documented: two import-linter
contracts in `pyproject.toml` forbid `app.domain` from importing `app.store`,
`app.providers`, `psycopg`, `redis`, and (more strictly than the written rule)
`app.api`, `app.services` and `app.health`.

## 4. Directory structure

Present-day layout with planned additions marked.

```
app/
  api/
    main.py            FastAPI app, /healthz /readyz, traceparent middleware,
                       and RFC 9457 for the framework's own refusals            built
    metrics.py         Prometheus text exposition, hand-written                built
    deps.py            the internal-token check and the model client seam      built
    sse.py             SSE framing. Pure, hand-written, no new dependency      built
    v1/chat.py         POST /v1/chat and GET /v1/chat/runs/{id}; the second
                       driver of run_turn, and the first one a person reaches   built
    v1/positions.py    GET /v1/positions, /v1/accounts, /v1/pnl, and
                       /v1/holdings/{symbol} + /v1/txn -- one module because they
                       are one resource read five ways. The reason `PortfolioOut`
                       exists                                                  built
    v1/                the rest of the read-only REST resources                planned
  domain/              pure, zero I/O, import-linter enforced
    money.py           the one Decimal -> string entry point                   built
    ticks.py           tick validation, ordering rule, minute-bar accumulator  built
    staleness.py       both threshold tables, the four display states, and one
                       age rule the callers parameterise -- including the day
                       rule a settled close is judged by                      built
    types.py           frozen dataclasses: Txn, Position, InstrumentRef,
                       PricePoint. Owned here because domain may import
                       neither store.Instrument nor services.Quote            built
    ledger.py          fold_positions: buy/sell/split/dividend, and a loud
                       refusal for the other three kinds and for a reversal.
                       `fold_effect` is the same verdict as a closed token a
                       reader can be shown, and the refusal reads it           built
    valuation.py       value_positions, StalePolicy, coverage_by_cost. The
                       refusal branch reads the freshness verdict rather than
                       recomputing from seconds                              partial
                       (current valuation; period P&L waits on daily bars)
    series.py          unrealised P&L per day and per minute, and each holding's
                       contribution
                       to its change. Re-folds per account per day, and
                       withholds a day it cannot state                          built
    risk_model.py      volatility, drawdown, anomaly. The only float zone       planned
    alert_engine.py    the alert state machine                                 built
    market_clock.py    trading days and sessions, multi-session aware          planned
  services/            all I/O lives here
    streamer.py        streamer entrypoint                                     built
    worker.py          worker entrypoint                                       built
    _runloop.py        composable supervised loops                             built
    ingest_stream.py   tick -> Redis + minute bar                              built
    stream_sources.py  replay / null sources + the QuoteProvider adapter       built
    jobs/
      registry.py      handler + Pydantic payload model per job kind           built
      runner.py        dequeue, revalidate, split failures, back off           built
      scheduler.py     stateless bucket functions                              built
      handlers/        ensure_partitions, evaluate_alerts, send_outbox,
                       daily_bars, daily_fx                                    partial
    partitions.py      the I/O half: create the months a write needs, report
                       DEFAULT. One owner, because three callers were growing
                       their own copy                                          built
    alerts.py          load, evaluate, persist, queue the mail                 built
    outbox.py          transactional outbox sender, the only SMTP caller       built
    market.py          quote + alert-status DTOs with the as_of envelope, and
                       the shared four-tier price read both it and portfolio
                       use -- the tiers are not a strict order               built
    chat.py            one answer DTO, serialized by the stream and by the
                       run-fetch endpoint. Strips the annotation markers        built
    agent_runs.py      the TurnStore Protocol over Postgres; the only layer
                       allowed to name both the loop and the driver            built
                       (`chat.py` names the loop too, for `TurnResult`, but
                        never a driver)
    ingest_poll.py     daily bars + FX, scoped by instrument_alias. `through`
                       is always yesterday                                partial
                       (no Alpaca, so no equity history)
    portfolio.py       get_portfolio, get_period_pnl, get_holding and
                       get_holding_txns. The last two are the detail page's
                       two independent reads. get_risk_metrics waits on
                       domain/risk_model, not on data                     partial
    report.py          deterministic facts + LLM narrative                     planned
  providers/           the one abstraction point, because there are >=2 real
                       implementations: Finnhub, Binance, Alpaca, AkShare,
                       Frankfurter
    base.py            QuoteProvider protocol, ProviderQuote, stream_quotes,
                       and the REST half: ProviderBar plus get_json, the one
                       place this package speaks HTTP                          built
    binance.py         combined-stream trade decoder, carries a trade id       built
    finnhub.py         trade decoder, no sequence number, 50-symbol cap        built
    binance_rest.py    daily klines, keyless, paged with two guards            built
    alpaca.py          US equity dailies on the consolidated tape, both
                       adjustment series from one call, and the session-start
                       timestamp the provider actually gives                   built
    frankfurter.py     daily FX rates, queried with the foreign currency as
                       base so nothing is ever inverted                        built
                       Alpaca (REST side); still no BarProvider protocol       planned
  agent/
    core.py            run_turn: the tool loop. Imports no driver, no database  built
    budget.py          five limits, list-price cost accounting, pure           built
    context.py         the nine prompt segments and the cache breakpoint       built
    llm/base.py        the LLMClient seam: one protocol, narrow on purpose     built
    llm/replay.py      replay regime A -- recorded responses, no model         built
    llm/gemini.py      the provider client: Gemini over the Interactions API    built
    llm/deepseek.py    the second provider, over chat-completions. Stateless
                       between rounds, so nothing a degrade can drop            built
    llm/factory.py     which provider answers, and the chain check that keeps
                       a switched provider from meeting the old model list      built
    tools/registry.py  registration, sorted definitions, the 32KB cap          built
    tools/impl.py      the tools themselves; three so far                      partial
    verification.py    numeric_verify adapted to the loop's hook               built
    prompts.py         the chat system prompt and its version namespace        built
    compaction.py      layer 1, tool-result clearing. Pure                     built
    results.py         the ResultSource seam context_retrieve reads through    built
    skills/            four skills, three-tier loading                         planned
  domain/
    numeric_verify.py  L1-L3 checks of model output against the transcript     built
    zh_numerals.py     Chinese numeral vocabulary, for reading model prose     built
  store/               Postgres and Redis access
    db.py              psycopg3 async pool                                     built
    redis.py           Redis client lifecycle                                  built
    jobs.py            enqueue / dequeue / mark / reap / depth                 built
    lastprice.py       Lua compare-and-set, put / get                          built
    bars.py            minute-bar upsert, reference-price reads, last_close,
                       and daily_bar: upsert, daily_closes, latest_daily      built
    instruments.py     id -> exchange, provider symbol -> id, and by_ids --
                       the one read that does not filter is_active           built
    ledger.py          txns_for, txns_by_account, accounts_for, and
                       entries_for_instrument -- the one read ordered for
                       display rather than for the fold                        built
    fx.py              upsert_rates, latest, on_date. Had two readers and no
                       rows until Unit 11 gave it a writer                    built
    alerts.py          rule fan-out, **compare-and-set** state upsert, event
                       append, and the rule-first reads a page needs: current
                       rules, the T1 set, states, latest events, one timeline    built
    outbox.py          enqueue / claim / mark, and the dedup key               built
    partitions.py      pure DDL builders, shared with migration 003            built
    agent_runs.py      open a run, append tool calls, settle it                built
    conversations.py   conversation + message, and reading one run back        built
    users.py           the first reader base_currency and timezone have had    built
  health/              heartbeat, readiness, exec probe, stream status         built
  logging_setup.py     JSON logs; renames keys that collide with LogRecord     built
  tracing.py           W3C traceparent, propagated into job payloads           built
  settings.py          fail loud at startup and name the missing variable      built

migrations/versions/   001-021: 26 tables, 5 DOMAIN types, partitions, seed,
                       eleven instruments the demo ledger holds ten of, the
                       account dimension, and the alpaca bar aliases          built
schemas/               alert_rule.v1.json (one of four types consumed)         partial
scripts/               seven gates + check_all.py, and seven developer tools
                       that are deliberately not gates                         built
  measure_layout.py    drives the local Chrome over CDP and reports
                       overlapping text, unreachable overflow and the
                       resolved colgroup. Not a gate: it needs a browser
                       binary and a running stack, and it fails loudly
                       naming the paths it looked for                          built
  check_message_catalogues.py  the two UI catalogues must agree on keys and on
                       placeholders. The one gate over `frontend/messages/`,
                       which the ASCII gate deliberately does not scan         built
  capture_ws_fixture.py  developer tool, makes network calls, never a gate     built
  capture_bar_fixture.py the same, for the two REST sources                     built
tests/
  unit/                zero I/O, the bulk of the suite                         built
  contract/            contracts + fixture replay, needs Postgres              built
  ordering_cases.py    one table driving both the Python and Lua implementations  built
  e2e/                 the acceptance, against the running stack; opt-in        built
fixtures/ticks/        hand-written ticks for offline replay; ten instruments  built
fixtures/portfolio/    the simulated demo ledger, loaded by a script           built
fixtures/providers/    frames captured from the live endpoints                 partial
frontend/
  styles/tokens.css    every colour in both modes, the radii, and the two font
                       families. The one file a hex may appear in                built
  app/globals.css      the `dark:` variant and the six shared utilities         built
  app/fonts.ts         IBM Plex Sans and Mono through next/font/local, so the
                       faces land in .next/static and not in public/            built
  app/actions.ts       the only writers of the theme and locale cookies         built
  app/layout.tsx       the top bar, and the tri-state `data-theme` attribute    built
  app/page.tsx         the portfolio overview: KPIs and both banners. No
                       holdings table -- page-portfolio.md never had one        built
  app/holdings/page.tsx  the full position list: five renderings, URL-held
                       sort and freshness filter, cards below 768, and the
                       Kpis footer over the whole scope                        built
  app/holdings/[symbol]/  one holding: the facts, the always-present method
                       note, and the ledger with what the fold does to each
                       row. No price chart -- no endpoint serves one           partial
  app/chat/page.tsx    the chat surface                                        built
  app/api/health/      BFF health route                                        built
  app/api/chat/        the SSE pipe; the only BFF route, because a read needs
                       none                                                     built
  components/primitives/  Button, Chip, SegmentedControl, StatusToken, Card --
                       the closed token set is a union type here               built
  components/board/    the two display rules: AllocationBar, PnlChart,
                       PnlScope, ContributionBars, CoverageBanner,
                       SimulatedBanner,
                       Kpis, HoldingsTable, WeightBar, FoldFailure, and
                       HoldingCards -- the same five renderings below 768,
                       one shape per state, plus PositionFacts and TxnTable   built
  components/alerts/   the eight chip treatments, the rule list, the detail
                       panel with its event timeline, the copyable trace id, the
                       ack form, and the page's one client island                built
  components/chat/     the answer, the progress trail, the client              built
  components/shell/    section 7's three-column frame at all four widths:
                       the rail (132px, 38px icons from 1024), the Ask rail
                       (docked from 1024), AskButton below it, AskHeader's
                       expand/collapse pair, the palette control, 5 icons,
                       and BrandToggle -- the wordmark is the rail's own
                       control, in the corner above the rail            built
  lib/board.ts         which of the five renderings a row gets, what each cell
                       holds, the row comparator, and the one timestamp
                       reading in the frontend                                 built
  lib/theme.ts         the palette cookie, tri-state: null means follow the
                       system, and the attribute must then be absent           built
  lib/prefs.ts         the two preference cycles, pure so they are testable    built
  lib/money.ts         the only place allowed a JS number                      built
  lib/progress.ts      a turn's events as section 9's three fixed steps.
                       Pure, because the tool names it replaces were a
                       forbidden decision living in three lines of JSX     built
  lib/alerts-view.ts   every decision `/alerts` makes: the eight chip treatments
                       as a value a test can assert over, the three no-evaluator
                       labels, the attention ordering, the selection in the URL,
                       and the two live durations' arithmetic                   built
  lib/holdings-view.ts the sort and the freshness filter as a value read from
                       the URL, so the ordering rule is testable at all        built
  lib/holding-view.ts  the detail page's four decisions: where a row navigates,
                       what a screen reader hears on it, which sentence a
                       refused subject gets, and the Effect column's copy      built
  lib/pnl-view.ts      which window and which subject the P&L block shows,
                       from the URL; the closed refusal vocabulary, and
                       whether a contribution block would be a tautology       built
  lib/server/portfolio.ts  the two reads `/` and `/holdings` share, and the
                       three rules they are made under                         built
  lib/server/alerts.ts   the three reads and the one write, the reads issued
                       together so a refused detail cannot take the list down   built
  lib/server/holding.ts  the detail page's two data reads, issued together so
                       the ledger answers while the fold refuses               built
  lib/table-widths.ts  the holdings column budget: measured `ch` allowances,
                       the symbol floor, and both tier thresholds as sums.
                       A value rather than seven literals in a className,
                       because nothing was adding them up                  built
```

## 5. The sixteen components

One line of responsibility each.

| Component | Responsibility | Status |
|---|---|---|
| `market_clock` | Sole owner of trading-day and session logic; supports multiple sessions per day (A-share and HK lunch breaks) | planned |
| `providers/*` | Adapt each external feed to one internal shape; the only abstraction point in the codebase | partial (two websocket feeds; no REST provider yet) |
| `ingest_stream` | WebSocket ticks to last price and minute bars | built |
| `ingest_poll` | REST polling with an explicit fallback chain | partial (crypto dailies, US equity dailies in both adjustments, and FX; still not a fallback *chain* -- three sources that each own their instruments is not two sources that can answer for the same one) |
| `ledger` | Fold transactions into positions; average-cost method | partial (four of seven `txn` kinds; the other three and a reversal raise rather than skip) |
| `valuation` | Value positions, period P&L, FX conversion at historical rates | partial (current valuation with an explicit refusal where no rate exists, and period P&L in `domain/series.py` -- each day converted at **that day's** rate. What remains is realized P&L at each transaction's own rate) |
| `risk_model` | Volatility, drawdown, anomaly scoring. Three components, zero prediction | planned |
| `alert_engine` | The alert state machine, its rule evaluation, and what this build can evaluate at all | partial (the machine is complete and `ACKED` finally has a producer; one of four rule types is evaluated, on two of its four references -- and `capability` now says which of three reasons refuses the rest) |
| `outbox` | Transactional outbox; exactly-once-observable notification | built |
| `report` | Deterministic facts plus regenerable narrative | planned |
| `agent_tools` | Validate, call, serialize. No calculation | partial (three tools over data that exists, plus `context_retrieve`; `get_period_pnl` and `get_risk_metrics` wait on daily bars) |
| `agent_runtime` | Tool loop, budget, context assembly, compaction, replay | partial (loop, budget, context, replay regime A, verification, run persistence, compaction layer 1, and two provider clients behind one unchanged seam; compaction layers 2 and 3 are planned) |
| `numeric_verify` | Check every number in model output against the tool transcript | partial (L1-L3, the tolerance model, and both halves of the failure path -- one correction retry, then the prose is withheld; L4's async judge waits on Block 08) |
| `evals` | Frozen, versioned evaluation across three regimes | planned |
| `web_api` | REST plus chat SSE; runs no scheduled work | partial (chat SSE, the run-fetch endpoint, positions / accounts / pnl / holdings / txn / alerts, and the alert acknowledgement -- **the first write**, so `FIRING -> ACKED` has a trigger at last. Watchlist, reports and rule creation remain) |
| `ui` | Six pages, two display rules, bilingual copy | partial (four of six pages, now inside section 7's three-column shell: a nav rail with the scope switcher at its top, and an Ask rail reusing `ChatClient` **unchanged** at 320px, which is the claim `page-ask.md` makes about one component at two widths. Both display rules exercised in all five renderings; design tokens, both modes, self-hosted faces, primitives. The palette is three icon buttons rather than a cycle, so follow-the-system is directly selectable, and the write path is measured by submitting the form -- including the transition that **deletes** the cookie. Still absent: the rail's status block, because streamer liveness and tick age have no HTTP surface; and `/holdings`, `/holdings/[symbol]`, `/alerts`, `/reports`, four of which are blocked on endpoints that do not exist rather than on frontend work) |

## 6. Invariants

These hold across the whole codebase. Several are enforced by a gate; the rest
are conventions that a reviewer should treat as blocking.

### Money and numbers

- **Never a `float` for money.** `Decimal` in Python, `NUMERIC` in Postgres.
  `float(` may appear only in `domain/risk_model.py`; anywhere else fails CI
  (`scripts/check_no_float_money.py`).
- **Strings at every JSON boundary**, serialized through exactly one entry point:
  `format(d.normalize(), 'f')`. The `normalize()` and the `'f'` must always
  travel together -- `normalize()` alone can produce scientific notation.
- **The frontend never parses numbers** outside `lib/money.ts`. `parseFloat` and
  `Number()` are blocked by an eslint rule everywhere else.
- **Converting into the float zone uses `Decimal(repr(x))`, never `Decimal(x)`.**
- Crypto quantities use the `qty` DOMAIN, never something like `numeric(10,2)`.

### Missing is not zero

**"Cannot be computed" always has a representation distinct from zero**, all the
way to the rendered pixel. This has been independently required three times:
`INSUFFICIENT_DATA` is not `OK`; `portfolio_metric.value = NULL` is not `0`;
`alerts.available = false` is not `alerts.fired = 0`. The same discipline
applies to test output -- `check_all.py` prints `SKIP` distinctly from `PASS` and
says outright that a skipped check did not pass, after a swallowed exception
once disguised a driver bug as a green run of fourteen skips.

The dual of the rule, and the one that is easier to break: **a marker for
"absent" must never be compared as if it were a value.** `NO_SEQ = -1` says the
provider gave no ordering information, and comparing it arithmetically made "we
cannot tell these two apart" indistinguishable from "these are the same tick" --
which silently discarded 85% of a provider's trades, and with them the volume
and `tick_count` of every bar those trades belonged to. A sentinel needs an
explicit branch at every comparison site, in every language: the same fix had to
land twice, once in Python and once in the Lua that Redis runs.

Related but distinct: **stale** is a display concept (grey it out, still show
it), while `INSUFFICIENT_DATA` is an alerting state (freeze the state machine,
notify nobody). Do not use one threshold table for both.

### Time and adjustment

- **UTC and timezone-aware everywhere.** Every price record carries the `as_of`
  the provider gave, not the time we stored it.
- **Tick timestamps are integer milliseconds.** Lexical order equals
  chronological order only if the text format is byte-identical across
  providers, which it never is.
- **`adjust_kind` is part of the primary key**, values `raw` and `back`.
  Valuation uses `raw`; returns, technical indicators and GARCH use `back`.
  Function signatures must declare which they expect.
- Period P&L uses the **exchange rate of the period**, not today's rate. This is
  the single easiest thing to get wrong in a multi-currency portfolio, and
  `fx_rate.rate_date` exists solely to make it possible to get right.

### Data model

- **Append-only tables**: `txn`, `alert_event`, `user_preference`,
  `report_narrative`, `agent_run`, `agent_tool_call`. Corrections are written as
  reversing records; never `UPDATE` or `DELETE`.
- **A new `DOMAIN` must not collide with a `pg_catalog` type name.** On
  collision `CREATE DOMAIN` still succeeds, but `pg_catalog` sits first in
  `search_path` and every referencing column silently gets the built-in type.
  This is not hypothetical: a DOMAIN named `money` was shadowed by
  `pg_catalog.money` and had to be renamed `amt`.
- **Every external seam has a recorded fixture**, and CI makes no network access.
- **A `src` column names a writer, not a guarantee about the whole row.** On
  `minute_bar` the row is a column-wise merge, so `src` is the provider of the
  most recent tick folded in and says nothing about where `open` or `tick_count`
  came from. What keeps that honest is one writer per instrument at a time, not
  the merge rule; a `COMMENT ON` records this where a reader of the schema will
  meet it. A `DOMAIN` does not carry `NOT NULL`, so per-column nullability has
  to be stated per column -- three of `minute_bar`'s four price columns were
  nullable because a trailing `NOT NULL` bound only to the last one.

### Jobs and delivery

- **At-least-once delivery, idempotent handlers.** Exactly-once is not pursued.
- **Failures split two ways**: transient failures back off and retry; permanent
  failures (invalid payload, no registered handler) go straight to dead without
  consuming the retry budget.
- **The scheduler is stateless.** Each tick enqueues the current bucket for every
  kind and the unique constraint collapses duplicates. Nothing replays a
  backlog, so there is no missed-run bookkeeping that could be wrong.
- **`UNIQUE (kind, idempotency_key)`**, not a global unique -- a prefix naming
  convention promoted into a structural constraint.
- **Every enqueued job payload carries `traceparent`**, enforced by a `NOT NULL`
  column. One `X-Trace-Id` must grep out the full chain across six processes.
- **Errors are RFC 9457 `application/problem+json`.**

### LLM boundary

- **The LLM never computes a number.** Every figure is produced by `domain/`,
  returned through a tool, and read by the model.
- **Tools contain no calculation logic.** The single recorded exception is
  `context_retrieve`, which reads the `agent_tool_call` table.
- **Skill directories contain no `scripts/`.** A skill shipping its own script
  would bypass the tool layer and `numeric_verify` entirely.
- **A check that mutates output is not a check.** `numeric_verify` fails the run
  and surfaces the failure; it never edits a number, a verdict or a sentence into
  agreement, and neither does anything else on this boundary. A patched answer
  keeps the reasoning that produced the wrong one, so the artefact contradicts
  itself and the provenance badge asserts a check that did not really pass. The
  same applies to the no-directional-output rule under product boundaries: it is
  enforced by the run failing, not by rewriting a recommendation into a milder
  one.
- **Compaction never modifies the `message` table.** `message` stores the
  conversation that actually happened; `build_context()` re-derives from it each
  time.
- **Summaries never restate specific numbers**, or they become permanent "facts"
  with no `as_of`.
- **Within one thread the tool list and the preference snapshot are frozen** --
  prefix cache reuse, and zero instruction conflict. Freezing them is necessary
  and not sufficient: the provider renders `tools` ahead of `system` and
  `messages`, so tool definitions sit at the very front of the cached prefix and
  are emitted in sorted order. A registry iterating a dict in insertion order
  would change the prefix between two processes that registered the same tools in
  a different sequence -- a cache miss with nothing in the diff to explain it.
- **Holdings never go into a prompt**; they are reachable only through a tool.
  Two reasons: cache stability and correctness.
- A preference with `source='default'` and `seen_at IS NULL` **must not be called
  a user preference.**
- Every tool result carries top-level `as_of` and `data_quality` (coverage plus
  the stale list), and a hard 32KB size cap with `truncated: true` and
  `omitted_count`. Without the cap, a three-year history request returns hundreds
  of KB and gets clipped by some middle layer -- and **a model will hallucinate
  the rest of a truncated JSON document**, which is the hardest error class to
  detect. Truncation drops points; it never downsamples, because a downsampled
  series would disagree with the chart.
- **A run that ran out of budget is not a short successful run.** Deadline and
  tool-budget exhaustion are recorded on `agent_run` as their own outcome, beside
  which stage degraded and why. This is "missing is not zero" applied to the agent
  loop, and the failure it prevents is the one directly above: a truncated
  transcript that reads as complete invites exactly the same invention as a
  truncated JSON document.
- **Prose is never streamed token by token, and no progress event carries a tool
  result.** The first half follows from verification running on a complete answer:
  a figure on screen before the check finishes is a figure already believed, and a
  correction afterwards is worse than a wait. The second is the free-tier boundary
  applied to the way out -- a channel that exists to say "fetching quotes" must not
  become a second path for the quotes.
- **Four version numbers move independently**: `prompt_version`,
  `toolset_version`, `skillset_version`, `facts_version`. `prompt_version` has
  three namespaces that evolve separately: `chat@`, `report@`, `alert_enrich@`.

### Product boundaries

No direction prediction, no buy/sell signals, no return forecasting. No LSTM or
Transformer on price series. Model output must not contain directional
instructions. No live trading API and no order placement. No third-party skills
are installed.

**No real portfolio goes to a model tier that may train on it.** Holdings never
enter a prompt directly -- that rule is about cache stability as much as privacy --
but tool *results* do, and a quote list plus an alert state is a portfolio
described. So every provider configured today is a development and demo surface,
running as migration 012's seeded user, and `scripts/try_agent_turn.py` hard-codes
that user rather than accepting one.

**The axis is the provider's commitment, not the price.** This rule was originally
written as "no real portfolio goes to an *unpaid* tier... a paid key removes the
constraint; nothing else does", because the only provider was Gemini and there the
two coincide: Google's terms for the free tier say content submitted to the Unpaid
Services is used "to provide, improve, and develop Google products", that "human
reviewers may read, annotate, and process your API input and output", and, as an
instruction rather than a disclosure: "Do not submit sensitive, confidential, or
personal information to the Unpaid Services."

Unit 10 disproved the general form. DeepSeek has **no** free tier -- the key under
test is topped up with real money and carries a zero granted balance -- and it is
still not safe for real data. Its privacy policy says Personal Data is used "to
improve and develop the Services and to train and improve our technology, such as
our machine learning models and algorithms", it states that DeepSeek "directly
collect, process and store your Personal Data in People's Republic of China", and
the opt-out it grants is an account setting on the consumer product with no
verified API-level equivalent. Paying bought capacity, not a commitment.

So the question to ask of a new provider is whether it commits not to train on our
inputs and not to have them read by humans, and "is the key paid" is at best a
proxy for it. Adding a provider means answering that question in writing before
its first turn, and the answer belongs in `.env.example` beside its key, because
that is where somebody about to paste a credential will read it.

### Engineering boundaries

No Celery, no TimescaleDB, no `pg_partman`, no ECharts, no Tremor, no third
runtime language. No general-purpose expression evaluator -- alert rules and
`calc` operators are both fixed allowlists. No speculative abstraction:
`providers/` is the only abstraction point, and it earns that because there are
at least two real implementations behind it.

### Source language

The codebase is English -- comments, docstrings, logs, test messages, gate
output -- enforced by `scripts/check_ascii_source.py`. This is a gate rather than
a convention for two reasons. Unenforced, "English by default" decays into a
mix within months, and a mixed codebase is worse than either pure choice because
you can never predict which language a given comment is in. And non-ASCII bytes
in config files are a real, already-hit failure: import-linter and Alembic read
ini-style config with `configparser`, which uses the *system* encoding -- GBK on
a Chinese Windows box -- so a config with non-ASCII comments dies with a
`UnicodeDecodeError` whose traceback points at the parser rather than the
comment. Bilingual UI copy is an i18n feature and unrelated to this rule.

## 7. Delivery plan

Design is split into eight blocks, all of which are fully specified.

```
01 infrastructure -> 02 database -> 03 compute + API -> 06 frontend (skeleton)
                                                |
                                    * walking skeleton acceptance
                                                |
                             04 harness -> 05 skills -> numeric_verify
                                                |
                                    * chat can go live -- hard gate:
                                      numeric_verify L0-L2 and replay
                                      regime A both in place
                                                |
                          07 trend alerts -> 07 reports -> 08 regimes 2/3
                                                |
                                    * image publishing (last)
```

| Block | Scope |
|---|---|
| 01 | Container topology, Postgres-as-queue, ingestion and evaluation rhythm, data sources |
| 02 | All DDL, DOMAIN types, indexes, partitioning, migration list |
| 03 | `domain/` pure functions, `services/` DTOs, the tool layer, the REST contract |
| 04 | Tool loop, budget, context assembly, compaction, replay, `numeric_verify` |
| 05 | Three-tier skill loading, four skills, versioning and tests |
| 06 | Six pages, chart libraries, the SSE contract, the two display rules |
| 07 | Facts schema, trend alerts, preference writes |
| 08 | Three evaluation regimes, dual-mode replay, layered CI, release |

**"In place" means wired, not written**, and Unit 6c is what made the difference
real. `numeric_verify` was a pure tested function that nothing called, which
gates nothing. It is now the loop's `verify` hook: a failure is fed back once,
and a second failure withholds the prose and keeps the numbers.

Two things that were only visible once it was wired. The correction retry is
charged against `max_tool_calls` and `violated()` trips on `>=`, so spending the
last slot ended the *next* checkpoint as `budget_exceeded` -- reporting a tuning
problem where a verification failure had happened. `Budget.can_afford_round_trip`
asks first. And the hook's original signature could not carry a verdict back at
all: it took `Sequence[ToolOutcome]` and returned `str | None`, so the tool name,
the ordinal and all three verification columns died at the seam. That, not
inattention, is why those columns had no writer.

The gate is closed, and as of Unit 7a it is closed over HTTP: `POST /v1/chat`
streams a real turn, verification runs inside it, and an answer that does not
verify is withheld rather than published. What is left between that and a person is
a page, which is Unit 7b.

**What the gate's "L0" means, settled by Unit 6b.** L0 reads as a dependency on
the `agent_tool_call` table, and it is not one. The guardrail runs in flight,
inside the turn, where the loop still holds every tool result in memory -- so
the values L1 checks against are the live transcript, and `domain/` reads no
table (which import-linter would refuse in any case). The durable row is the
*auditable* copy: what `context_retrieve` reads later and what a post-hoc review
trusts. Same values, two lifetimes, and only the in-memory one gates chat.

Two sequencing decisions are deliberate and worth preserving. **Trend alerts are
scheduled before reports** inside Block 07 because they test the assumption
"reuse `alert_rule` rather than build a second system" -- the assumption failed
half-way (it needs `portfolio_metric` plus `metric_threshold`), and building it
first is what surfaced that early. **Replay regime A cannot be deferred to the
end**: it is the precondition for putting chat in front of a user, or every
subsequent model and prompt change ships unprotected.

Execution is broken into review-gated units:

```
Unit 1    repo skeleton + compose + all migrations                  done
Unit 1.5  English-only source, private docs, schema fixes, gates    done
Unit 2    job queue runtime + worker scheduling + /metrics          done
Unit 3    streamer tick pipeline + Redis Lua CAS + minute bars      done
Unit 4    QuoteProvider + two real WS clients + captured fixtures    done
Unit 5    alert FSM + outbox + MailHog  <- skeleton acceptance       done
Unit 6a   tool loop + budget + context + replay regime A            done
Unit 6b   numeric_verify L1-L3, pure; no caller yet                 done
Unit 6c   verify() in run_turn + the first real TurnStore + the
          chat system prompt that asks for annotations              done
Unit 6d   compaction layer 1 + context_retrieve + the two seam
          bugs wiring it exposed                                    done
Unit 6e   the Gemini client, and the first real turn               done
Unit 7a   POST /v1/chat over SSE + the run-fetch endpoint, and the
          first writer conversation and message have had           done
Unit 7b-1 the /chat page, the BFF seam, and one shape per SSE
          event name                                              done
Unit 8    the ledger, current valuation, get_positions, and a
          simulated portfolio to compute it over                  done
Unit 9    which number a marker is about, measured against the
          traffic that had been failing on it                     done
Unit 10   a second provider, and the paid-is-not-safe correction   done
Unit 7b-2 the board, GET /v1/positions, and the two display
          rules exercised in every tier                          done
Unit 11   daily bars, FX, and a bigger simulated portfolio       done
Unit 12   the design tokens in both modes, self-hosted type,
          the primitives, and the five-rendering holdings table  done
Unit 13   the account dimension, and the fold that has to run
          per account and sum                                   done
Unit 14   the column budget nothing was computing, and three of
          the four breakpoints that were never built            done
Unit 15   /holdings, the view state that had to leave a
          component, and two false positives in the instrument  done
Unit 16   the allocation bar, and the one field a chart may
          not derive for itself                                 done
Unit 19   Alpaca, both adjustment series, and the demo prices
          a real tape refused                                   done
Unit 20   the P&L series, the two charts it draws, and the
          fold that has to run once per day                     done
Unit 21   the subject a series is about, and two refusals
          that had been sharing one sentence                    done
Unit 22   minute bars, and the half of that pair that turned
          out to be a collection problem                        done
Unit 17   the holding detail page, the ledger a person reads,
          and the effect column that had two causes             done
Unit 18   the alerts page, the first write on this API, and the
          read that could not see the rules it had no rows for  done
```

**Unit 18: the read that could not see its own subject, and the first write.** `GET
/v1/alerts`, `GET /v1/alerts/{rule_key}/instruments/{symbol}`, `POST .../ack`, and
`/alerts`. `page-alerts.md` says outright that there is no read-only version of this page
worth shipping -- a state machine you can watch but not answer is a monitoring dashboard --
which is why `ARCHITECTURE`'s "read-only REST" claim ends here rather than being defended.

**`user_alert_view` was state-first and therefore structurally blind to the rows that
matter.** It read `FROM alert_state JOIN alert_rule`, and three of the four rule types have
no evaluator at all: `_read` returns `None` before it touches Redis, so **no `alert_state`
row is ever written for them** and they were invisible. Acceptance criterion 3 wants exactly
those rules rendered, as *no evaluator yet*, and says rendering them as disabled would send
somebody to re-enable a rule that was never off. The read is rule-first now -- current rules
fanned out over the T1 watchlist, with the state and the newest event as lookups allowed to
**miss**, because a `LEFT JOIN LATERAL` onto a row that does not exist is a different query
from a dictionary lookup returning `None`, and only the second can say *never evaluated*.

`services/market.get_alert_status` **narrows** that one result rather than keeping its own
query, so the agent tool and the page cannot answer differently. That is the shape this file
tracks four times already, most recently `data_quality.stale` reporting an empty list while a
quote for the same instrument called the price stale. The tool's shape changed with it --
`state` is nullable and `capability` is new -- so `TOOLSET_VERSION` is 4, which invalidates
the prefix cache for any thread in flight. That is correct and intended: a model holding a
cached contract that no longer describes the arriving results is the thing the version exists
to prevent.

**Never evaluated is not `OK`, and it is the eighth chip.** The spec specified seven
treatments and the brief changed first. *Nothing is wrong* and *nothing has looked* are
opposite answers to one question and the reassuring one is the wrong default -- and the pair
it must also not merge with is *no evaluator yet*: two absences, two different **waits**, one
for the next evaluation and one for somebody to write code. Dotted against dashed. Fourth
time this project has made that split, after `no_rule`/`reversal` and `1H`/`1D`.

**Capability is read before state, and only a code change makes that matter.** Reading state
first is unreachable by *editing* a rule -- a new version is a new `alert_rule.id` and
therefore a new state key -- but very reachable by shrinking `EVALUATED_REFERENCES`, or by
`CONTINUOUS_EXCHANGES` losing an exchange when `market_clock` lands: the row survives with
its id unchanged, and `FIRING` is the worst thing to show for a rule nothing evaluates any
more. The first version of the test for that ordering **passed with the order reversed**,
because it used a row with a non-null state and both orderings then reach the same branch.
The case that discriminates is the ordinary one, no evaluator *and* no state row. **Fifth
instance of a test passing for a reason unrelated to what it checks**, found by mutation.

**`domain/alert_engine.capability` is a closed set of four because three independent things
stop an evaluation.** `no_type_evaluator` is a type nobody has written; `no_reference_evaluator`
is a type that works and a reference that does not; `reference_needs_clock` is a reference
that works and refuses **this instrument**. Three different fixes -- and the third depends on
the *instrument*, so the verdict is computed per (rule, instrument) pair: one `day_open` rule
is evaluated on BTCUSDT and refused on AAPL in the same breath. It was three `return None`
branches inside `services/alerts._read`, whose own docstring already argued the decision is
pure ("capability does not depend on data"); it was right and the code was in the wrong place.
The spec's list of these was wrong in both directions -- it omitted `limit_proximity`, a
fourth type with no evaluator, and included `trailing_high_n`, which is a reference and not a
type, so two things needing different work sat under one label.

**The ack is addressed by its natural key, and the surrogate id was the worse option.**
`page-alerts.md` asked for `POST /v1/alerts/{id}/ack` and there is no such id: `alert_state`
has no surrogate key, because a rule carries no instrument and fans out, so one rule is many
alerts. A `bigserial` was available and refused for a reason that is not REST aesthetics --
`alert_rule` is `UNIQUE (user_id, rule_key) WHERE is_current`, so **resolving a rule key
requires a user id**. The scope is in the statement or the statement does not run; `WHERE id =
%s` looks complete while being unscoped, and the boundary would become something a reviewer
has to notice rather than something the schema enforces. The symbol is **required** and there
is no encoding for its absence: an omitted symbol meaning "the portfolio-scoped one" would
make an absence carry a value, which is the dual this project has paid for twice.

**The evaluation would have undone every acknowledgement, and that is the defect worth
keeping.** `evaluate()` calls `load_states()` **once** and then writes whole rows per target,
so an ack committing part-way through the loop is invisible to it -- and the branch that then
runs is `_renotify`: it sends a mail and writes `FIRING` back over the acknowledgement. Press
ack, get mailed anyway, watch the chip return to firing, in a window one evaluation interval
wide that sits exactly where the button is. Guarding the *ack* does not fix it; the ack
succeeds and is then overwritten. `store/alerts.upsert_state` takes an `expect` and returns
whether it applied -- the same idiom as `store/lastprice.py`'s Lua compare-and-set, for the
same reason. **The load-bearing half is the `continue`**: skipping only the state write leaves
the `alert_event` append and the `outbox` insert to record a transition that did not happen
and mail somebody about it, which is worse than the lost update because an append-only audit
table has no correcting record.

That test could not reach its own branch at first. Seeded against a rule capped at one mail a
day and inside its cooldown, `_renotify` takes the cap branch and returns the status
**unchanged**, so no write is attempted and the guard is never exercised; it passed having
checked nothing. Asserting `stale >= 1` rather than `>= 0` is what caught it. Second instance
in this one unit.

**Acking twice writes one row, and the idempotency is a property of the domain rather than a
check in the service.** `acknowledge` returns no `from_state` for a state that is already
ACKED, and the caller appends an event only when it transitioned. `alert_event` is append-only
and the runtime is at-least-once, so a second row would be an audit log asserting two
acknowledgements where a reader pressed once. A third answer was added rather than refused:
`INSUFFICIENT_DATA` whose snapshot is `FIRING` writes the acknowledgement to
`state_before_insufficient` and leaves the visible state alone -- that is the state the seeded
development rule spends most of its life in, and refusing there would take the button away
from somebody who has just been mailed about a real firing and then mail them again.

**Two distinct server/client boundary defects, and the fix for the first caused the second.**
Neither was visible to the build, TypeScript, eslint or 276 unit tests, all of which stop at
the module boundary. A `Translate` is a **function** and cannot be passed to a client
component -- `ChatClient`'s own call site says so in as many words. The fix put each island's
message-key list beside the island; a `"use client"` module's exports are **client
references** on the server, so `for (const key of keys)` failed with "keys is not iterable".
The rule is narrower than "pass data, not functions": a server component may import a
*component* from a client module and nothing else. The lists live in `lib/alerts-view.ts` now,
and only the keys an island reads cross, so the props say which copy it uses rather than
handing over all 292 strings.

**Criterion 1 needed an instrument that did not exist.** "The eight chip treatments are
distinguishable with colour removed entirely" is not a question `measure_layout.py` can answer
-- it reports geometry -- and a greyscale screenshot compared by eye is a judgement. So
`CHIP_TREATMENTS` is a **value** and `tests/alerts-view.test.ts` asserts over it. The subtlety
is that neither axis separates the eight alone: `FIRING` and `ACKED` share a glyph
deliberately, `OK` and `RESOLVED` share a border, so the fingerprint has to be the whole
treatment or the test would pass with two chips looking identical. It also asserts no
treatment names a direction-of-money token, because hue is reserved and an alert state is not
a direction of money.

**One client island, decided rather than drifted into.** `/` and `/holdings` ship zero client
JavaScript and this page cannot: the sustain countdown and criterion 4's elapsed queued count
both change with nothing on the server changing, and a countdown frozen at 43 seconds reads as
a stalled machine rather than a stale page. `LiveDuration.tsx` owns the clock and nothing else
-- the arithmetic is pure functions taking `now` as a parameter, and the instant parsing is in
`lib/money.ts`, because `Date.parse` returns a JS number and signals failure with `NaN`, so
`Number.isNaN` belongs in the one module where a number's failure mode is reviewed.

**The eight states were made rather than waited for, and that pass found four things.** Live,
`/alerts` shows one row: BTCUSDT, evaluated, quiet -- one of eight treatments, because Unit 8
deliberately does not promote holdings to T1 and an **equity** is required for
`reference_needs_clock` to fire at all. Seeding rules of every kind plus temporary watchlist
rows is what surfaced both boundary defects, a label built by stripping digits out of a
sentence with a regular expression (which worked in English by accident and would have left
the Chinese label mid-phrase), and the trace id overflowing a 360px viewport by 10px with
`overflow-x: visible` -- unreachable, which is the worse half of that tool's remit.

That last one is worth its own line, because the tell preceded the measurement. The trace id
wore `buttonClass("ghost")`, and `buttonClass` puts `whitespace-nowrap` in its shared classes:
right for a 13px sentence-case label, wrong for a 32-character hex identifier needing 299px on
one line. **Every one of section 5's numbers was already being overridden** -- height, font,
size -- which is what says it was never a section-5 control. It is its own style now with
`break-all`, and the focus ring copied deliberately, since that is the one part that did apply.

**A sentence that freezes, and a field to date it with.** Once a pair is in
`INSUFFICIENT_DATA`, `decide` returns no transition for any later reading, so no event is
written and `last_reason` stays at the cause of entry -- if a cold Redis recovers only for the
reference bar to age out, the newer cause is nowhere on the wire. Criterion 6's three
sentences are still satisfiable and the sentence is still not a live diagnosis, so
`last_reason_at` travels beside it. The ~20 second silence criterion 4 exists for was measured
rather than estimated: `NARRATIVE_WINDOW` is exactly 20 seconds and `enqueue` writes
`next_attempt_at = now() + NARRATIVE_WINDOW`, on top of up to the half-minute bucket
`send_outbox` runs on, so the observed silence is 20 to 50 seconds. `outbox.state` goes out
**unmapped** -- four values, four renderings -- because `failed` and `abandoned` mean the mail
will not arrive and a boolean would make that look exactly like waiting.

Verified live end to end: all eight treatments rendered, all three no-evaluator labels, the
portfolio-scoped row with no symbol, all four notification states, both `INSUFFICIENT_DATA`
snapshots, and no untranslated key anywhere. The write path was exercised through the rendered
form's **own action id with no `Next-Action` header** -- the no-JavaScript path, which is the
one being claimed, and the mistake `docs/LESSONS.md` records is confirming mechanism A by
exercising mechanism B. Two presses gave one `ACKED` event, the redirect carried `account`,
`rule`, `symbol` and the outcome, and the chip flipped. Geometry clean at 360 to 1920 in both
locales, on the list and on the detail.

Deliberately not built, with reasons. **Rule creation and editing** is blocked on brief
section 11's open question 2, rule ownership, which blocks the account picker, which blocks the
form -- the spec says so. **Deleting** is blocked on something the spec does not mention:
`alert_rule` versions are kept forever because `alert_event.rule_version` points at them, so
"delete" cannot be a `DELETE` and the real operation is `is_current = false`, a second write
with undecided semantics (what happens to the `alert_state` rows, and whether the timeline
survives). So the `danger` variant still has no consumer on this page, and criterion 8's other
two halves -- ack is `secondary`, no `primary` on the row -- hold. **`?account=` is carried and
does not filter**: `alert_rule` has no `account_id`, so filtering by it would invent a
dimension the data does not have, which is the mistake Unit 12 avoided by not shipping the
switcher at all.

**Unit 17: one holding, and the two reads that must fail independently.**
`GET /v1/holdings/{symbol}`, `GET /v1/txn?symbol=` and `/holdings/[symbol]`. This is what
Unit 15 deferred the holdings row's navigation and its single tab stop for -- "a link to a
route that is not built is worse than no link, because a reader cannot tell a missing page
from a broken one" -- and both land here with the destination.

**The detail row is the list row, and that is the one design decision with teeth.**
`HoldingOut.position` is `PositionRowOut`, picked out of the **whole portfolio's** valuation
rather than computed for one instrument. Two of its fields are shares of portfolio-wide
denominators, so a per-holding valuation would have reported `weight` and `cost_share` as
100% on the detail page and as their true fraction on `/holdings` -- one holding, two numbers,
disagreeing, and invisible in any single-holding fixture. The contract test compares the two
endpoints' **own output** rather than a literal, because a literal would be satisfied by a
second computation that happened to agree today; mutation-tested by writing the tempting
per-holding version, which fails exactly the two tests written for it. The reuse also means
`lib/board.ts`'s five display renderings work unchanged -- a detail-page row shape would have
needed a second copy of all of them.

**The transaction table has to answer while the fold is refusing.** `page-holding-detail.md`'s
acceptance criterion 2 wants a `transfer_in` row shown as `no rule` on a page whose figures
have been replaced by the fold failure, and that is only satisfiable with two independent
reads: `get_holding` folds and raises, `get_holding_txns` folds nothing and cannot. One fetch
serving both would 422 and take the explanation down with the symptom, which that spec names
as the worst available outcome. They are issued in parallel rather than in sequence, because
sequencing them is an invitation to add the early return that breaks the criterion.

**The Effect column is a closed set of six because two independent things stop the fold.**
`domain/ledger.FOLD_EFFECTS`, with `stops_the_fold` derived beside it and `_refuse_unfoldable`
**reading** `fold_effect` rather than repeating its two tests -- so the sentence a reader is
shown and the refusal the fold makes are one decision. `no_rule` means nobody has written a
rule for this kind; `reversal` means the kind has a perfectly good rule that must not be
applied to a correction. Two different fixes, so two different tokens, which is the split Unit
21 made for `1H`/`1D` and Unit 13 for `unknown_symbol`/`not_held_in_scope`.

The reversal test comes **first**, and the ordering is the whole correctness: a correction to a
purchase is itself a `buy`, so asking about the kind first reports *adds to the position* for a
row the fold refuses outright -- and mutation-testing that inversion fails two tests while
leaving the fold-agreement test green, which is exactly right. Routing both through one
producer means they cannot disagree; it takes a different test to say which of them is correct.
`income_only` is its own member for the hazard `_dividend` documents: a dividend's `quantity`
is not a position delta, so "adds to the position" would state on the page the defect the fold
exists to avoid.

**A refused subject is a 200 with a token, not a 404 with a sentence.** Two reasons and neither
is REST aesthetics. The page has to tell *never existed* from *held in another account*, and a
404 carrying that only in `detail` would put the frontend on English prose -- forbidden
outright. And `check_openapi_drift` guards what a handler **declares**, so a refusal living in a
`problem+json` body is absent from `openapi.json` and arrives at the BFF as `unknown`: the
defect 7a's run-fetch endpoint shipped and Unit 7b-2 closed. `SCOPE_UNAVAILABLE_KINDS` is
factored **out of** `UNAVAILABLE_KINDS` rather than duplicated, so `/v1/pnl` and these two
endpoints spell one concept once; the *copy* is per-page, because "the series could not be drawn
for NVDA" is the wrong sentence on a page about NVDA.

**One row is one tab stop, and the containing block was measured rather than assumed.** A
`<tr>` cannot be wrapped in an anchor and a link per cell would make one row eight tab stops
reading eight fragments, so there is one anchor carrying an `aria-label` and
`.row-link::after` stretches its hit area against `position: relative` on the `<tr>` -- which
the CSS spec leaves under-defined for table rows. Hit-tested at 5%, 50% and 90% of the row
width in Chrome: the anchor at all three, `tabStopsInRow: 1`. It degrades safely, since the
accessible name does not depend on the rule at all.

**And the probe cried wolf, which is the finding worth keeping.** Its first version hit-tested
the midpoint of the *last* cell's bounding rect, which falls outside the row, and reported the
hit area as broken. **Third time the instrument rather than the thing measured was at fault** --
`measure_layout.py` shipped two false positives of exactly this kind in Unit 15 -- and the cost
is the same: a check that cries wolf is worse than no check, because the next reader discounts
the real finding with it.

**A review then found three defects in the same block, and all three needed the state the demo
ledger cannot make.** Every one of the ten demo instruments is priced, so `PositionFacts`'
withheld branch never rendered here -- and `vitest.config.ts` is node-only, so nothing pure
could reach it either. Stubbing `/v1/holdings/{symbol}` in the scratchpad for `missing`,
`unavailable` and `no_fx_rate` is what showed them, the same technique Unit 7b-2 used for the
empty ledger and the never-priced holding.

- **Both withheld cards were labelled "Market value".** One component renders both and it
  hardcoded that key, so an unpriced holding named the same figure twice and never named
  unrealised P&L at all. That is the one state `page-holding-detail.md`'s acceptance criterion
  1 singles out by name -- "present in every state, **including when every market figure
  failed**".
- **Three of the six figures are in the instrument's currency and were labelled with the base
  one.** `value_positions` puts `cost_basis`, `realized_pnl` and `total_fees` on the row
  **unconverted**: `cost_in_base` lives inside that function and is never carried out, because
  a row whose currency has no rate must still state what it cost. On the demo ledger's real
  EUR holding the page printed "Cost basis 1,178.00 USD" beside "Market value 1,287.14 USD" --
  a visible 9% gain on the same card as a stated -5.61%. The check that should have caught it
  instantly: cost basis **is** quantity times average cost, and average cost was already
  labelled `row.currency` one line above.
- **The last known price printed under both withheld cards.** One price, said twice, for two
  figures missing for the same reason.

Two things about the guard for the second one. It is pinned on the **priced** branch, and
mutation-testing found out why: a backend change converting `cost_basis` left the unpriced test
green, because that path never computes a converted cost at all -- so the test that looked like
the guard was the one that could not see the mutation. And the first version of the priced test
**skipped**, because a `daily_close` is judged by a day rule and the bar was dated five months
back to stay inside one partition; it reported green having checked nothing, which is the
guard-with-a-vacuous-test shape this file tracks repeatedly. It asserts `market_value is not
None` now rather than skipping on it.

The same review moved `absentValueToken` into `board.ts`. Three of the five renderings have no
figure and take three different tokens, and that mapping had become the same nested ternary in
`PositionFacts` and in the page's header chip -- the second-consumer moment the cross-block
table names, and the shape that produced `signClass` in Unit 14. And
`test_the_positions_endpoint_cannot_be_pointed_at_another_user` covered `async def positions(`
alone while the module's docstring claims a gate holds for the module; it discovers every
handler now, which caught its own defect on the way in -- an anchored closing paren let
`accounts`' single-line signature consume `pnl`'s terminator, so `pnl` went unfound and
therefore unchecked, four of five endpoints silently guarded.

Three smaller things. `store/ledger.LedgerEntry` exists rather than reusing `domain.Txn`
because a reader needs the two id columns that type deliberately drops, and because the read is
ordered **newest first** -- the opposite of the fold's order, so handing it to `fold_positions`
is a type error rather than a plausible wrong answer. The schema is what forces a reversal's
shape: `txn`'s `sign_in` CHECK ties the sign to the kind, so undoing a purchase is a negative
**`sell`** carrying `reverses_txn_id`, which is precisely the row `_refuse_unfoldable`'s message
describes and the first test to build it out of real DDL. And `data_quality` on a holding is
scoped to **that** holding: a reader on AAPL's page does not want to be told two of ten
positions are unpriced when AAPL is one of the eight that are.

Deliberately not built, with reasons rather than silence. The **price chart** with a cost
baseline and transaction markers needs a bars endpoint that does not exist and that the page
spec never named; what renders instead is `GET /v1/pnl?symbol=` under its own heading, labelled
as unrealised P&L -- reuse, not a substitution, and the distinction is that nothing occupies
the price chart's slot. **Related alerts** is v3 and Unit 18's. And a closed position draws a
flat zero P&L line, which is *honest* -- `KO` is sold to zero, so its unrealised P&L genuinely
is zero at every point -- and useless; suppressing it is a new rendering decision needing its
own function and test, so it is recorded in `page-holding-detail.md` as a decision to take
rather than taken in passing.

**Unit 22: `1D` from `minute_bar`, and the split from Unit 21 earning its keep.** One
member of that pair was a data refusal and the other a design refusal; collecting the
data moved exactly one of them, which a single shared sentence could not have
expressed. `providers/{alpaca,binance_rest}.fetch_minute_bars`,
`store/bars.minute_closes` and `minute_bar_days`, `domain/series.intraday_series`, and
`scripts/backfill_minute_bars.py`. 29,215 bars across three sessions for all ten
instruments; verified live, 1,440 points for 2026-08-17 running 37,874 to 38,861.

**Which session is a data question, and it cannot be "yesterday".** The newest UTC
day on which *every* holding has minute bars. Not a calendar answer, because
`market_clock` does not exist and a session nothing collected is not a session this
can draw -- and not yesterday, because the consolidated tape refuses a window ending
yesterday once the day has rolled over in UTC. That embargo is the same one the
nightly `daily_bars` job runs into; here it is a documented default rather than a
discovery.

**A session holding a transaction has no intraday series at all.** `txn` records a
`trade_date` and **no time**, so the quantity held at 10:00 is unknowable -- folding
as of the day's end shows a purchase from midnight and folding as of the day before
hides it, and both are inventions. `intraday_series` raises rather than guessing, and
`1D` walks back to the newest session that is both covered and statable. When there is
none the kind is `session_unstatable` and not `intraday_session`: one says run the
backfill, the other says the ledger cannot support the question, and sending somebody
to run a backfill for the second wastes their time. **That branch can never fire on
the demo ledger** -- its newest trade is months old -- so its tests *make* the state
rather than asserting the happy path, which is the guard-with-a-vacuous-test shape
this file tracks repeatedly.

**Minute bars are sparse, and that is the finding the implementation turns on.**
Measured: AAPL answers **865** bars for one session across sixteen hours of
extended-hours trading, not 960; crypto answers 1,440. So a missing minute is a minute
nothing printed in, not a minute without a price, and the last known price is carried
forward -- unbounded within the session, seeded from the prior settled close. That
carry is precisely what makes a **day** drawable where an **hour** is not: a holding
whose exchange is shut is worth its last close all session, and every market has had
its session inside a UTC day while an hour may contain none. The prior close is read
**strictly before** the session, because the session's own daily close would value the
pre-open minutes at a figure from the future of the point being drawn.

The consequence is stated on the page rather than hidden: a flat stretch has two
causes -- a shut exchange and a quiet minute -- and without `market_clock` nothing can
tell them apart. Neither is a gap, because in both cases the price is known, so
`withheld_minutes` correctly stays at zero and the ambiguity has nowhere else to live.

**The bug a test found while checking something else.** A day *before* the first
purchase holds nothing, so every holding trivially had a bar, so the coverage check
said "fully covered" -- and `1D` answered `available` with 1,440 points of **zero**
for a portfolio that did not exist yet. A flat zero line is exactly what
missing-is-not-zero forbids. `gaps()` returns `None` for "not a candidate" as a third
answer beside the empty set, and the regression is pinned.

**Two fields on the wire rather than one that changes meaning.** `PnlOut.resolution` is
`daily` or `minute` and `PnlPointOut.at` is the instant, null at daily resolution. A
single field holding sometimes-a-date-and-sometimes-an-instant forces a branch at every
read site forever, and the nullability is honest: a daily point genuinely has no
instant, because Alpaca gives a session start, no close time, and a fabricated 20:00Z
would be our clock wearing the provider's. A client switches on `resolution`, never on
`range == "1D"` -- the same rule Unit 21 established for the refusal copy, and the
reason `PERMANENTLY_UNAVAILABLE` in the frontend now holds `1H` alone: a range whose
refusal is structural can be pre-marked dashed, and one whose refusal was only ever
missing data cannot.

**No scheduled minute poll, deliberately.** `1D` needs one settled session rather than
a continuous feed, and a nightly job writing 8,000 rows for a chart nobody may open is
a cost with no asked-for benefit. `MINUTE_FETCHERS` is registered beside `BAR_FETCHERS`
so the backfill walks a registry rather than a hard-coded provider, and a scheduled
version would lift the script.

The backfill refuses **loudly** where another `src` already covered a window: the
streamer writes `binance` and this writes `binance_rest`, and `upsert_minute_bars` is a
column-wise merge that would sum two providers' volume under one `src`. Verified by
pointing it at the day the streamer owns.

**Left as a decision rather than taken: at this resolution `baseValue: 0` makes the
chart useless.** 2026-08-17 ran 37,874 to 38,861 -- a 2.5% swing inside a 0..38,861
domain, drawn as a flat band at the top. The compression was already recorded as an
accepted trade for monthly windows; over one session it is not a trade, it is the
block's whole content gone. The principled fix is that **over one session the
meaningful reference is the session's opening P&L, not zero** -- zero matters on a
multi-month window because P&L crosses it, and a one-day window does not, so the zero
line spends the entire vertical axis carrying nothing. That is a change to brief
section 8 and is recorded in `page-portfolio.md` rather than made in passing.

**Unit 21: a question about a missing control, and the control was there.** *Why does the
line chart have W M Y but no H and D.* Both segments were rendered, dashed and pressable,
with their labels in `--fg-subtle` -- measured at **2.81:1** against the surface they sit
on in light mode, below even the 3:1 large-text allowance. Beside a filled `1M` they read
as decoration. **Second time a token under its contrast floor surfaced as a report that a
control did not exist**; the first was `--border` at 1.18:1 and *there is no button to go
back*.

The fix is at the call site and `--fg-subtle` is deliberately **not** raised, which is the
distinction Unit 12 left open and this settles for one of the two uses. On a greyed row
that token is intentional de-emphasis of *data* whose meaning is carried elsewhere, by an
age tag at 4.57:1. On a control the label **is** the identity: a reader who cannot read
`1H` cannot choose it, and the dash says only that something is unavailable, never which
range. So the floor is 1.4.3's 4.5:1 for text rather than 1.4.11's 3:1 for a boundary,
`SegmentedControl` uses `--fg-muted` at 6.48:1 light and 6.72:1 dark, and
`tokens.test.ts` **reads the primitive** to find which token it really uses -- naming one
there would keep passing after somebody changed the class. It also asserts the boring
half, that an unavailable segment stays dimmer than an available one, so the fix cannot
overshoot into making the dash carry the whole distinction alone.

**And the two ranges were sharing one sentence, which was a promise about `1H` that no
backfill can keep.** They are different refusals. `1D` is the last settled session at
minute resolution and is a **data** refusal -- probed, Alpaca serves `1Min` bars on the
consolidated tape for a window ending before today, so those are collectable and this is
genuinely not-collected-yet. `1H` is the trailing hour and is a **design** refusal: an
hour only has meaning for a market trading in it, and a portfolio holding a 24-hour pair
beside a US equity meets an open exchange and a shut one in the same hour -- and for the
equity the trailing hour is precisely the window `feed=sip` refuses, which Unit 19 decided
not to answer from IEX instead. Collapsing them is the missing-versus-zero mistake applied
to a refusal: one tells a reader to wait, the other has nothing to wait for.

So `services/portfolio.UNAVAILABLE_KINDS` is a closed set of seven and `PnlOut` carries
`unavailable_kind` beside the prose. The frontend was choosing its sentence with
`value === "1H" || value === "1D"` inside `PnlChart` -- backend knowledge re-derived in
JSX, unreachable by any test, and the **fourth** instance of the shape this file already
tracks three times. It is `lib/pnl-view.unavailableKey` now.

**The feature asked for in the same breath: the block can show one holding instead of the
portfolio.** `GET /v1/pnl?symbol=` narrows the series, and `domain/series.py` is untouched
-- it is handed a smaller ledger and knows nothing about the scope. That is the whole
reason it is one endpoint: a per-instrument series computed by a second function could
disagree with the portfolio series it is supposed to be part of. Asserted rather than
argued, and on real data -- all **ten** parts sum to the whole exactly, at every one of
the 31 points in the month.

**An unknown subject refuses where an unknown range falls back, and the asymmetry is the
design.** A range is a preference about how to show a figure, so a hand-edited URL is not
worth a page. A subject is what every figure in the answer is *about*, and quietly widening
`?symbol=NVDA` to the whole portfolio would relabel a number rather than lose a preference
-- the rule `board.scopeHref` already follows for `account`. The two scope refusals are
also kept apart from **each other**: `unknown_symbol` is an instrument this deployment
never had, `not_held_in_scope` is one held in a different account, and collapsing them
would tell a reader who had narrowed to Retirement that their MSFT does not exist --
sending them to hunt a data defect instead of to the account switcher. Verified live on
the demo ledger, which holds MSFT in exactly one of three accounts.

**The contribution block disappears under a single subject, because that bar is a
tautology.** One holding contributed the whole change by construction: full-width bar,
figure equal to the line's, and a reader would take the agreement of two blocks as
corroboration when it is an identity. `showsContribution` owns it, pure, rather than as a
condition in `page.tsx`.

Two smaller decisions. The subject control is **chips, not segments**, and it is a size
decision: eleven 32px segments want 770px against the 794px container a docked 1280 gives,
and `SegmentedControl` does not wrap -- so `Chip` gained an exported `chipClass` for the
same reason `buttonClass` is exported, and section 5's numbers still have one home. And
`get_period_pnl` had **no contract test at all**: Unit 20 verified it by hand against the
running stack, which exercised the happy path and none of the refusals.
`tests/contract/test_period_pnl.py` covers all six, asserts each has its own kind, and
carries the both-directions pairs -- a symbol refused under one account **and** available
under the other, or the filter could be refusing everything and both halves would pass.

**Unit 20: the two remaining charts, and a series where every term moves.** `domain/series.py`
computes unrealised P&L per day and each holding's contribution to its change;
`services/portfolio.get_period_pnl` loads for it, `GET /v1/pnl` serves it, and `/` renders it
as `page-portfolio.md`'s baseline chart and diverging contribution bars. Both were blocked on
`daily_bar` holding one seeded row, which Unit 19 fixed.

**Unrealised P&L on day D is `quantity_D * close_D - cost_basis_D`, and all three terms
move.** So the ledger is re-folded as of every day -- `fold_positions` already took an
`as_of` -- and the cost basis comes out of that same fold rather than being carried back from
today. That is O(days * transactions), which for a three-year window over 34 transactions is
1,001 points in well under a second; a running fold walking forward would be faster and would
have to reimplement every rule in `ledger.py`, including the refusals.

**Per account then summed, at every point.** Unit 13's finding is not a property of the final
fold: the demo ledger's real NVDA 10:1 sits in two accounts inside the window, so a flat fold
applies the ratio once per row to one running position. The test asserts both answers and the
wrong one is instructive -- 220,000 rather than the 400,000 a reader would predict, because
`fold_positions` is stable within a trade date and concatenating two accounts gives
buy-split-buy-split. **An answer that depends on the order two accounts' rows arrive in is
not an answer**, which is a stronger argument for the per-account fold than any single wrong
figure.

**A day that cannot be stated produces no point.** Before an instrument's first bar, or after
a gap longer than `CARRY_FORWARD_DAYS`, the day is withheld and counted, with the symbols
responsible named. Plotting the rest would draw a line that dips wherever a history begins,
which reads as a loss; plotting zero would read as a crash. A weekend is **not** a gap -- a
close is carried forward, because a portfolio holding both AAPL and BTCEUR meets a closed
exchange and an open one on the same date, so "trading day" is not a property the portfolio
has. And a closed position cannot withhold a day: zero quantity needs no price, and the naive
implementation asks for one anyway and deletes every point after a sale.

**The window ends at the last settled session, not at now.** Every point is a close, so
appending today's live tick would put a different kind of figure at the end of the series --
one settled and consolidated, one from a market still trading. The KPI row above the chart is
where today's number belongs.

**`1H` and `1D` are a 200 with `available: false` and a reason.** They need `minute_bar`,
which covers four of ten instruments, and a range covering part of the portfolio is a partial
sum. A 4xx would make a client guess whether it had sent a bad request or met a limitation;
an unknown range name answers the same way and names the ranges that exist.
`SegmentedControl` finally renders the dashed-but-pressable state it was written for, and its
first consumer at all was Unit 15's freshness filter.

**Hand-written SVG rather than `lightweight-charts`, and the reason is the number rule.** A
charting library takes a `number[]`, which would put every figure on the page outside
`lib/money.ts`; the geometry is `money.baseline` and `money.divergingWidth` instead, and what
reaches a component is path text and a percentage string. `/` therefore still ships no client
JavaScript. `baseValue: 0` is honoured literally -- zero is forced into the domain, so a month
of gains is a band above the axis rather than a line that happens to be high, at the cost of
compressing a window whose variation is small next to its level.

Verified against the running stack: `1M` gives 31 points with no withheld days, `since` gives
1,001 from the first trade in 2023, `1H` refuses with its reason, and an unknown range names
the six that exist. The contribution bars rank AAPL at -6,305.60 against MSFT at +3,461.20
over the month, and NVDA at +17,242.02 since inception.

**Unit 19: the equity history, and the fixture it exposed.** `providers/alpaca.py` is the
US equity bar source Block 01 designed and every unit since deferred for want of a
credential. Migration 021 seeds the six aliases migration 018 said would "land with the
client", `BAR_FETCHERS` gains its second entry, and `scripts/backfill_daily_bars.py` walks
the registry instead of one hard-coded provider. 13,412 bars for ten instruments, three
years, plus 767 FX rates.

**Two adjustments, because one would have shipped a fake crash.** `adjustment=raw` is the
observed OHLC and `adjustment=all` is the series re-adjusted for splits and dividends; a
`raw`-only history hands anything computing returns AAPL's 4:1 as a **-74% day**. So
`fetch_daily_bars` makes two requests and returns both series from one call, tagged `raw`
and `back` -- `adjust_kind` is in the primary key, so they coexist, and the two are fetched
together because `ingest_poll` resumes from the newest stored `raw` bar and would otherwise
leave the adjusted series permanently short by the days it had already marked done.

The caveat is recorded rather than smoothed over: `all` adjusts for dividends too, so this
`back` series is a **total-return** series and not a split-only one. That is the right input
for returns, volatility and drawdown, and it is not the same thing. Crypto stays `raw`-only,
because there are no corporate actions and a `back` row there would claim a re-adjustment
nobody performed -- so a `back` reader sees equities only, and whoever writes the first one
decides between duplicating crypto rows and falling back to `raw`.

**The first probe of the consolidated tape was a 403, and the easy conclusion was wrong.**
"subscription does not permit querying **recent** SIP data" -- and measured across three
windows, `feed=sip` answers 200 for 2020, for a fortnight ending a month ago, and for one
ending yesterday, refusing only a window that reaches into today. The bar poller's window is
always `yesterday()`, so the history is the real tape rather than IEX's 2.5% of it: AAPL on
2026-08-17 closed at 305.59 on 38.4M shares consolidated against 305.655 on IEX alone. The
refusal is left **loud**: a window into today raises `ProviderAuthError` rather than falling
back, because a silent switch would write two tapes under one `src` with nothing in the row
saying which -- the provenance defect this project already paid for once. Both halves are
captured, so the distinction is evidence rather than a reading of documentation.

**A daily bar carries the session's start, and no close time is invented.** Alpaca stamps a
bar `04:00:00Z` in summer and `05:00:00Z` in winter -- midnight in New York -- and sends no
close time at all. `as_of` is that instant, because the rule is that a price record carries
the `as_of` the provider gave and a fabricated 20:00Z would be our timestamp wearing the
provider's clothes. Nothing reads it as a tick age: a `daily_close` is judged by
`staleness.close_within_window`, a day rule. The UTC date of that instant is the session
date, which is the only place this decoder would otherwise need a trading calendar.

**And then the demo ledger's own guard fired, exactly as its docstring predicted.**
`tests/contract/test_demo_fixture.py` pinned six equities as "unverifiable without a daily
source" and said the failure that would cause when Alpaca landed was the point. All
**nineteen** equity prices were outside their own session's range -- AAPL recorded at 729.80
on a day it traded 235.03..238.19, JPM at 188 against 289.53..292.48. Self-consistent
fiction for the second time: the fixture also carried an **invented 4:1 AAPL split in 2026**,
with pre-split prices chosen to match it.

The fixture reads every price off the tape now, and its split is NVDA's **real 10:1 of
2024-06-10** -- verified in `daily_bar` as raw closes of 1208.88 then 121.79 with a
continuous back-adjusted series. That keeps Unit 13's per-account split lesson (one running
position folded across two accounts applied the ratio twice: 1584 shares against a true 396)
on a corporate action that actually happened, and AAPL keeps the two-accounts-with-a-sale
shape that makes `merge_positions` differ. AAPL's real 4:1 was 2020-08-31, outside a
three-year window, so it carries no split at all.

**The guard had its own defect, and only real data could show it.** A `dividend` row's
`price` is the per-share cash amount, not a price the share traded at, so range-checking it
against the session's high and low reported every dividend as impossible. That branch had
never run: the crypto rows pay no dividends and the equities were skipped entirely. It now
checks the invariant a dividend actually has -- positive, and less than the share price,
which catches a misplaced decimal point -- and the pinned unverifiable set is **empty**,
asserted so that widening it is a decision somebody writes down.

Two smaller things. `rest_client` takes headers, because authentication belongs to a batch
rather than to a call, and `poll_daily_bars` builds one client per source instead of one per
run -- two sources now need different ones. A source whose credential is missing is
**skipped and named** rather than fatal, and `None` from `source_headers` is deliberately
not `{}`: an empty header set would send an unauthenticated request and get a 403, sending
whoever reads the log to check the key's validity rather than its presence.

**Unit 16: the one chart this page can have, and the field it could not compute itself.**
`page-portfolio.md` puts allocation in v1 and the two other charts in v2, and the reason is
the whole design: allocation **by cost basis** is a fold over the ledger, so it renders while
the two market-dependent KPIs above it read `unavailable`, while the P&L baseline and the
contribution bars wait on `daily_bar`.

**The share is a wire field because the alternative is wrong three ways.** Dividing
`cost_basis` by `total_cost` in the frontend is a domain calculation in the UI, it is a number
parse outside `lib/money.ts` -- which this page's own acceptance criteria forbid by name,
"including the allocation bar widths" -- and on a foreign row it divides EUR by USD.
Measured: a 1000 HKD holding beside a 1500 USD one is 40% of the cost basis by its own
numbers and **7.9%** of it converted. So `PositionValuation.cost_share` is computed in
`domain/valuation` from the same converted cost `total_cost` was summed from; `value_positions`
now carries those per-row costs out of its loop rather than recomputing them, because a
numerator from a second computation can disagree with its denominator.

**It is not a mode of `weight`, and the asymmetry is the point.** Both are withheld
all-or-nothing, and on **different conditions**: a weight needs every holding priced, while a
cost share needs only that `total_cost` is whole -- precisely the condition that makes
`coverage_by_cost` null. One unpriced holding therefore withholds every weight and no share,
which is what makes the spec's "allocation still valid" state true, and the test asserts both
halves. A closed position gets `0` rather than null, because zero of anything is statable --
and `board.allocation` drops it, since an invisible segment with a visible label reads as a
slice that failed to draw.

**No hue, which a composition bar normally assumes.** Section 2 reserves colour for the
direction of money, so the segments cycle three neutral inks with a `--surface` hairline and
the legend carries identity. Ten hues here would spend the page's one meaning-carrying
channel on labelling.

Verified on the running stack: nine slices summing to 1, the EUR row among them at its
converted weight, and `KO` -- sold to zero -- correctly absent from the bar and present in
the ledger's totals.

**Unit 15: the second page, and what having two of them settled.** `/holdings` is
`page-holdings.md` -- "the only page that can be built completely today" -- and it needed no
backend work: it reads the `GET /v1/positions` the board already read. The table and the
cards moved off `/`, which `page-portfolio.md`'s fixed layout never contained, and that is
what finally lets the **nav rail carry page links**: a chooser with one option lies about the
shape of what is behind it, so it carried none while there was one page.

**The sort left the component, and that is the unit's real content.** `HoldingsTable` was a
client component holding `{column, direction}` in `useState`, which made the ordering rule
unreachable by any test -- `vitest.config.ts` is node-only. `page-holdings.md` asks for two
things that cannot both be taken literally, "sorting and filtering are client-side" and "sort
state and filter live in the URL so a view is shareable"; the URL is the half that survives,
and it is how `?account=` already works. So `lib/holdings-view.ts` owns the view as a value,
the headers are `<Link>`s, and the page ships **no client JavaScript at all**. Four mutations
were checked and all four fail a test: reading `freshness` where `rowState` is meant, skipping
the filter, writing default parameters into the URL, and dropping the unpriced grouping from
the comparator.

**The filter's edge case is a state the spec's own wording excludes.** `needs attention` is
defined there as "every non-`fresh` row", and the no-FX row is `fresh` with no figure -- so a
predicate over the wire field would omit the state most likely to be *causing* the withheld
total that filter exists to explain. It asks `board.rowState`, the five-state answer. The
opposite pairing is also not a complement: `priced` keeps rows that have a **figure**, which
is not the set of rows that have a price.

**The footer is `Kpis`, and it needed a second sentence.** `page-holdings.md` asks for cost
basis, realised P&L and fees with the two market-dependent figures reading `unavailable` --
which is exactly what `Kpis` already renders, dashed border included, so this reuses it
rather than reimplementing five states. It reports the whole scope and never the filtered
subset, and rendering it showed that saying so once was not enough: six rows above a market
value covering ten reads as a total of the six. The row count says `showing 6 of 10` beside
the filter, and the footer's own header names the count it covers whenever a filter is on.

**Both false positives were in the instrument, and finding them is why it is committed.**
`scripts/measure_layout.py` reported 12 overlapping text boxes on a page a screenshot shows
to be clean, and then 1 more:

- It compared **element** bounding rects. An inline element that wraps has one rect covering
  every line it touches, including the empty space left of its first fragment -- and a stale
  holding's symbol cell reads `AAPL XNAS last minute bar simulated` and wraps onto two lines.
  It compares `getClientRects()`, one rect per line box, now.
- Those rects are **not clipped by a scroll container**. The shed tier genuinely scrolls at
  1024, so a header cell outside the visible area intersected a suggestion button in the Ask
  rail 200px away. Every rect is now clipped to the intersection of its clipping ancestors,
  and `overflow: visible` still does not clip -- which is what keeps the `unreachable` half of
  this tool working.

A tool that cries wolf is worse than no tool, because the next reader discounts the real
finding with it. Both fixes were checked against the same page that produced them.

Also here: `FoldFailure` and the provenance banner became components, because `/` and
`/holdings` read one endpoint and therefore meet the same 422 and make the same statement --
a second copy would have been the fifth instance of the shape this file tracks twice already.
`lib/server/portfolio.readPortfolio` owns the two reads and their three rules. And
`SegmentedControl` got its first consumer since it was written, as links rather than
callbacks, so section 5's segment numbers still have one home.

Deliberately not built: the row's navigation to `/holdings/[symbol]`, because the destination
does not exist and a link to a 404 is worse than no link -- a reader cannot tell a missing
page from a broken one. The row is not a single tab stop yet for the same reason.

**Unit 14: the sum nothing computed, and a defect 67 passing tests could not see.** Two
reports -- overlapping text in the holdings table, and a cramped left rail -- turned out to
be one cause and one omission, both measured against a real browser rather than reasoned
about. `scripts/measure_layout.py` is the instrument, and it is a developer tool rather than
a gate: it drives the local Chrome over the DevTools Protocol using the `websockets`
dependency the streamer already has, and reports overlapping text boxes, unreachable
overflow, and the resolved `<colgroup>`.

**The overlap was the seven column allowances exceeding their container.** `HoldingsTable`
declared 121ch of fixed columns -- 1016px at the measured 8.4px/ch -- inside the 954px
container a 1440px viewport gives when both rails are docked. `table-fixed` honours declared
widths, so it overflowed and gave the one column with **no** declared width zero: the symbol
column collapsed and painted `AAPL XNAS simulated` on top of the quantity column. 24
overlapping text boxes at 1440px, 14 still at 1600px, clean at 1920px -- which is exactly
the report, fine on a 27-inch screen and broken on an 18-inch one.

The direct cause was the previous commit. `fde96ec` grew all seven allowances by 2ch to pay
for new `pl-3` padding, taking them from 107ch (899px, which fitted) to 121ch (which did
not). That commit's reasoning about `box-sizing` was right and its assumption that there was
room was wrong, and **nothing in the codebase computed the sum**, so no test and no review
could have caught it. The comment even stated the premise it had just broken: "the symbol
column takes what is left". The remainder can be negative.

**So the budget is a value now, and the guard is arithmetic.** `frontend/lib/table-widths.ts`
holds the allowances, the symbol floor and both tier thresholds;
`frontend/tests/table-widths.test.ts` adds them up, checks each threshold *equals* its own
sum rather than merely exceeding it, and reads `globals.css` to confirm the container query
still carries the module's figure -- the `tokens.test.ts` trick. Mutation-tested: growing one
column by 24ch fails two assertions in under a second.

**Every allowance is measured, and the measurement refuted two guesses.** `--fit` binary-
searches the narrowest width at which a real cell stops overflowing, per column and per
locale. The symbol column is **narrower** in Chinese (156px against 193px) because the
`simulated` chip is shorter there, so "size to the wider locale" is a per-column question and
not a global one. And market value was the widest column in the table only because the FX
note inside it was `whitespace-nowrap`: 21 characters of tracked uppercase 11px mono, setting
the budget for a column of figures, and spilling 18px into `unrealized` besides. The
hand-written allowances turned out to be 13ch more generous than the content needs.

**Three tiers, decided by the container and not the viewport.** That distinction is the fix
rather than a refinement of it: the two rails collapse independently and a cookie removes
either, so one viewport is several content widths -- 1280px is a 794px container with both
rails docked and 1112px with the Ask rail put away, measured, and the column set that fits
one does not fit the other. `<main>` is a container query context; below the shed tier the
table scrolls inside its own column, which is a **floor and not the answer** -- a `min-width`
so that being wrong about width produces a scrollbar rather than a silently clipped figure.

**The rail complaint was three of the brief's four breakpoints never being built.** The nav
rail was `lg:block xl:w-[132px]`: visible from 1024 and sized only from 1280, so in that
whole band it was a `shrink-0` flex item auto-sized to its longest account name, squeezing
the content column by an amount that depended on the data in it. Section 7 gives that band a
38px icon rail with the Ask rail **still docked**, and the implementation did the reverse --
it kept a full-width labelled rail and *hid* the Ask rail below 1280. So the content column
got **narrower as the window got wider**, which is why a table that fitted at 1279 collapsed
at 1280. The icon rail is not cosmetic: it returns 94px in exactly the band with the least
room. Also built here: cards below 768, the floating Ask control, full-height rail hairlines,
and a top bar that wraps instead of pushing out of a narrow viewport.

**Two defects only rendering could find, after the geometry was already clean.** The tool
reported zero overlaps and zero unreachable overflow, and the screenshot showed a card
layout in which every P&L figure was `--fg-stale` -- a fresh gain and a two-hour-old loss
indistinguishable, with the one channel the brief reserves for the direction of money
carrying nothing. The cause is the familiar one: `signClass` was local to `HoldingsTable`
with a second inline condition beside it, so the new layout reproduced the decision from
memory and got it wrong. It is `board.pnlTone` now, with a test asserting the four answers
and that up and down differ. **Third time this project has learned that a decision living
inside a component is a decision no test can see.** The other was the floating control:
`secondary` is `bg-transparent`, so holdings scrolled visibly through it.

**Two mistakes made and kept as warnings.** `display: none` on a shed cell is the obvious
implementation and it is wrong -- a cell removed from its row does not leave a gap, so every
later cell shifts one column left. Measured, it put the price under the avg-cost heading and
the market value under quantity: a table where every figure is plausible and mis-labelled,
which is worse than the overlap it replaced and far harder to notice. The cell keeps its slot
and only its content is hidden, and the test asserts the *negative* half. And `min-width`
pinned to the full tier made a shed table 992px wide inside a 930px container -- six columns
that fitted, scrolling anyway.

One thing confirmed rather than fixed: `ch` was resolving in IBM Plex Sans, because the
`<table>` carried no `mono` class while its cells did. Both faces put the zero glyph at
0.6em, so it measured 8.4px either way -- the wrong premise was invisible rather than wrong.
The class is on the table now and `CH_PX` was re-measured afterwards rather than assumed.

Left as a measured consequence rather than papered over: the 1024-1280 band docks a 320px
Ask rail beside a 38px icon rail, which at 1024 leaves 608px against a shed tier needing
714px, so that band scrolls about a hundred pixels. Closing it means shedding a third column
or narrowing the Ask rail, and both are changes to the brief rather than to an
implementation.

A second measured limit, in the band that had no measurement until it was asked for: at
360px the card's position line **wraps**, so the constant row height section 7 requires is
not achieved below about 420px. It wraps rather than colliding, so the geometry pass reports
it clean -- which is the point worth keeping, because a check that sees overlap cannot see a
layout rule about heights. The cause is that the card carries a `simulated` chip and an
unrealized line beyond the two lines the brief specifies, and every way out changes what the
brief specifies, so it is recorded there as a decision rather than taken here.

**A follow-up report, and the fix is a rule this file already had.** *The sidebar button
still is not on the left.* It was not: both rail toggles sat together in the top-right
cluster, so the control for the leftmost column lived at the opposite edge of the screen
from it. The wordmark is the nav rail's toggle now -- `components/shell/BrandToggle`,
leftmost corner, directly above the column it discloses -- and the Ask rail's toggle stays
on the right beside the palette. That is the rule the row about **a surface that expands**
already states for the Ask panel, applied to the other rail; what has not changed is that
neither control lives *inside* its own panel, or collapsing one would take its own way back
with it. `PanelToggles` exports one `PanelToggle` that both render through, so there is
still exactly one place that knows how a panel toggle is built.

Both toggles are now hidden below 1024, which is the same honesty rule in a second place:
`NavRail` and the Ask `<aside>` are both `lg:block`, so a press in the narrow bands would
write a cookie and change nothing on screen -- a control asserting a panel exists to be
shown. The wordmark renders as plain text there instead, and `BrandToggle` owns both
readings so a later reader cannot add a third somewhere else.

Also deliberate here: the Ask control below 1024 **navigates to `/chat`** instead of opening
the drawer section 7 describes. A drawer has to render `ChatClient` and the docked rail
already renders one, so two instances would be two state machines with their own run-id
recovery and polling loops -- and `page-ask.md` claims the rail and `/chat` are one component
at two widths. Re-parenting a single instance by CSS is not available: an element cannot be a
docked `<aside>` at one width and a `<details>` drawer at another.

**Unit 13: the account dimension, and a split that applied twice.** Migration 020 adds
`account` and a NOT NULL `txn.account_id`, `GET /v1/positions?account=` scopes the read,
`GET /v1/accounts` feeds the switcher, and `/` binds it to a URL parameter. This is what
Unit 12 deferred for want of a data model.

**The combined view folds each account separately and sums, and that is not a refinement
of folding the whole ledger at once.** `domain/ledger.merge_positions` is the sum; the
brief's open question 1 recommended it and the reason is that average cost belongs to the
account holding the shares, so a sale realizes against that account's average and not
against a blend with an untouched tranche elsewhere. `cost_basis` adds and `avg_cost` is
**derived** from the sums, never averaged -- averaging two averages weights the accounts
equally instead of by size.

**How large the difference is was the surprise.** Expected: a few percent on a realized
figure. Measured, once the demo ledger held AAPL in two accounts: **1584 shares against a
true 396**. A split is an event on the *instrument*, so every account holding it carries
its own split row -- and one running position meeting both of them applies the 4:1 twice.
The cost basis is conserved by a split, so it agreed either way; the quantity was four
times too large and the average cost a quarter of the real one, and every figure
reconciled with every other one. That is the shape worth remembering: the wrong answer
was internally consistent, and only a second account could produce it.

`scripts/seed_demo_portfolio.py --show` was reporting the flat fold, so the script and
the endpoint printed different numbers for the same ledger -- leaving a reader to choose
between "the seed is broken" and "the API is broken" when neither was. It folds per
account now.

**Two gates earned their keep and one had to be tightened.**
`tests/contract/test_demo_fixture.py` refused an invented BTC price: 97,400 on a day BTC
never traded above 73,341. That guard exists because a previous draft of this fixture was
plausible and impossible, and it caught the same class of thing again within minutes.

The tightened one is `test_the_positions_endpoint_cannot_be_pointed_at_another_user`. It
asserted the handler's signature was **empty**, as a proxy for "no user id", and that held
only while the endpoint happened to need no parameters. Adding a legitimate `account`
scope failed it, reporting a parameter and implying the boundary had moved. It names
`user_id` and `as_of` now, and additionally asserts the scope is passed *beside* the fixed
user id. A blunt proxy fails in whichever direction is convenient, and the too-tight
direction is worse -- the fix under time pressure is to delete the gate.

**Decisions worth keeping.** `account_id` is NOT NULL rather than nullable: `NULL` would
have to mean "attributed to no account", and then every per-account read excludes those
rows while the combined read includes them -- a holding in the total and in none of the
parts. The migration backfills, which is not a `txn` correction: no economic field
changes, and a nullable column is the only alternative. An unknown `account` id is an
**empty portfolio, not a 404** -- there really is nothing held under that scope, and
`user_id` filters in the same statement so it cannot leak. `GET /v1/accounts` carries no
figures, so the switcher renders when pricing is down or when the portfolio read is
refusing with a 422 -- which is exactly when somebody reaches for it to find out which
account the unfoldable transaction is in, and the fold-failure page keeps the switcher for
that reason.

Still deferred: writing transactions, so accounts can only be created by a migration or
the seed script; and per-account base currencies, which the column carries and nothing
yet reads -- `account.base_currency` is what an account is denominated in and is
deliberately not `app_user.base_currency`.

**Unit 12: the design foundation, and the collapse a test could not see.**
`FRONTEND_BRIEF.md` and six page specs became the design authority, and the frontend
predated all of it. Three of the brief's rules were not merely absent but **inverted**:
colour encoded verification state, banner severity and a weight bar while P&L -- the one
thing hue is reserved for -- had none; the holdings table wrote a sentence inside a
`colSpan`; and there was no dark mode at all.

**One field was added to the wire, and it is the one decision that reached past the
frontend.** Section 6's closed token set has `47m old` in the As of column and the wire
carried no age -- only prose, inside `unavailable_reason`, which nothing may parse. The
field is not a second derivation: `valuation` already computed `age_seconds` and already
handed it to *both* `display_freshness` and `age_phrase`, so `price_age_seconds` carries
that same integer out. A test asserts the age reported is the age the verdict was made
from, because the failure worth preventing is a cell reading "47m old" beside a reason
string that says something else. It goes out as a **number and not a formatted string**,
because the token has a Chinese form and an English `"47m old"` from the backend could
not be translated; `lib/money.ts` splits it into a magnitude and a unit and the catalogue
supplies the wording.

**The `colSpan` was undone, and the argument for it was half right.** ARCHITECTURE said
four em dashes invite a reader to hunt for numbers that do not exist. True of four *bare*
dashes -- and the five-row matrix is not that: it prints the last known price in `Last`,
its age in `As of`, and one token only in the column that genuinely cannot be computed.
More information than the sentence carried, in a shape that scans downward. What survived
is the distinction the argument was really defending: printing a last known price only
when there is one is what tells a dead feed from an instrument nobody streams.

**The defect this unit exists as a warning about.** With the five renderings built and 67
tests green, the rendered page showed `unavailable` in the P&L column of a row whose state
was `missing` -- the single collapse the brief forbids by name. The cause was that the
choice lived in three lines of JSX, and `vitest.config.ts` is node-only, so nothing pure
could reach it. It is now `board.pnlCell`, with a test asserting the four states get four
distinct answers. **The lesson is not "write more tests" but "put the decision where a
test can see it"**: every one of the five renderings had a test, and the composition of
them did not.

A second instance of the same shape, caught by mutation rather than by rendering. The
sort test asserting that token rows tail the list *passed with the grouping disabled
entirely*: `Array.prototype.sort` is stable and every unpriced row compares equal on a
null amount, so the fixture's insertion order reproduced the expected tail by accident.
The fixture is now fed in reverse and carries its own receipt. Third time this project has
paid for a test that passed for a reason unrelated to what it checks.

**Two Tailwind facts, measured against the installed 4.3.3 rather than reasoned about.**
A colour utility requires the `--color-*` namespace -- `@theme { --page: #F4F4F4 }` with a
`bg-page` candidate compiles to **nothing at all**, no error and no warning, which is how
a renamed token silently stops painting. So the brief's names live in a plain `:root` and
`@theme inline` aliases them, which keeps one vocabulary for utilities and hand-written
CSS both. And plain `@theme` **tree-shakes**: `--color-warning` was already being dropped
from the build, so a token could exist in the dark block and be missing from the light
one. Plain CSS is always emitted, which is the other reason for that shape.

Dark mode is tri-state and the third state is the default: `[data-theme]` for a persisted
choice, `:root:not([data-theme])` inside a `prefers-color-scheme` query for the system, and
`:root` for light. **`data-theme=""` would match `[data-theme]`** and silently kill the
system branch, so the attribute is spread in conditionally and `currentTheme()` returns
`Theme | null`. The dark assignment list has to be written twice, because CSS cannot share
a declaration block across an at-rule boundary; `tests/tokens.test.ts` reads the file and
fails if the two copies disagree, if a light token has no dark value, or if any pair is
equal -- a prose invariant would have rotted at the first token added.

**Fonts through `next/font/local`, and `public/` would have shipped a 404.** The runtime
stage of `frontend/Dockerfile` copies `.next/standalone` and `.next/static`, and Next's
standalone output does not include `public/` -- while `.dockerignore` does not exclude it,
so the *builder* carries it and the runtime does not. Committed fonts under `public/` work
perfectly under `pnpm dev` and 404 in the container. `next/font/local` emits to
`.next/static/media/`, which that Dockerfile already copies; verified by fetching all four
faces from the running container at their committed byte counts.

**The contrast measurement Block 06 left open, now taken rather than argued.** Section 10
asked for it and this is the first unit that could answer. `--fg-subtle`, which is the
greyed row, is **2.56:1** against the page in light mode and 3.45:1 in dark -- below 3.0
either way. It matters more than the brief assumed: a settled close is never `fresh`, so
overnight the whole table is that treatment rather than one row of it. The mitigations are
real and were designed in for other reasons -- the age tag is `--fg-stale` at 4.57:1 and
carries the meaning, and every figure carries a sign -- but the number is what it is.
Reaching 3.0 needs `#8D8D8D` and 4.5 needs `#707070`, at the cost of the de-emphasis the
greying exists for. **Left as a decision to take rather than one to make in passing.**

The measurement also found something the open item did not ask about: **`--fg-up` is
3.99:1 in light mode and `--fg-down` is 4.54**, so the money pair is asymmetric and the
gain is the half that fails. Nothing depends on the colour alone, because direction always
carries a sign, but a token pair the brief presents as symmetric is not.

**The write path was measured through the form, not inferred from the reader.** Both
toggles are server actions, which cannot be curled like a page, so the read path got
checked exhaustively and the write path not at all -- and this file was about to claim the
language switch works on that basis. `docs/LESSONS.md` already names the mistake: a claim
about mechanism A confirmed by exercising mechanism B is unverified, and reads as verified
afterwards. Posting the rendered form's own action id against the running container walks
the full cycle: no cookie to `theme=light`, to `theme=dark`, then to a **deleted** cookie
-- which is the riskiest link, because returning to follow-the-system is an absence rather
than a value and `cookies().delete()` inside an action is the only thing that produces it.
`lib/prefs.ts` gained the test its own docstring had argued for, walked over four calls
rather than three, since the state that would vanish silently is the return to `null`.

Two smaller corrections a review caught, both the same kind -- something built and then
not connected to. `Button` had four variants and no consumer while the top bar wrote raw
`<button>` elements beside it, so the toggles use the primitive now. And the table had no
fixed widths at all, which made the locale-reflow rule a checked box that had not been
checked: `unavailable` against its three-glyph Chinese form would have resized the column.
`table-fixed` plus a `<colgroup>` in `ch` units closes it.

A near-miss worth recording because it is the third instance of one shape: a check
reported the container serving no Chinese at all, and the **check** was wrong -- piping
`curl` into Python decodes stdin as GBK on this machine, so the UTF-8 bytes were mangled
before the comparison. Same family as `try_agent_turn.py` printing through a GBK console,
and as the `configparser` failure that motivated the source-ASCII gate. Reading a response
from a file with an explicit encoding is the habit; a pipe is where it gets forgotten.

Deferred, with reasons rather than silence: the nav rail and Ask rail (two routes, and the
rail's stated purpose -- streamer liveness and tick age -- has no HTTP surface, only an
exec probe); the `?account=` scope switcher (**there is no `account` table and `txn` has no
account column**, so it would offer one option and imply a dimension the data does not
have, which also leaves the brief's aggregate-cost-basis question unanswerable); the
allocation bar (it needs a cost-basis share per row, and dividing `cost_basis` by
`total_cost` in the frontend would put a domain calculation in the UI); and the other three
chart templates, which have no data source while `risk_model`, `get_period_pnl` and
`get_risk_metrics` do not exist.

One defect found and deliberately left, because it belongs to the Ask panel: `ProgressTrail`
renders tool names, which section 9 forbids. `_progress_json` does put `tool` on the wire,
so the fix is UI-only.

**Unit 7b-2: the board, and what only rendering it could settle.** `GET /v1/positions`
and `/`, the portfolio overview. Its scope was set before Unit 8 existed and was
wrong by the time it ran: `page.tsx`'s own docstring, Unit 8's deferral of the
endpoint "until the page that renders it", and Block 06's skeleton stage all name
positions, so `watchlist` and `alerts` moved out to the page whose point is the ack
button -- a **write**, on an API that is read-only today.

**The return annotation is the whole mechanism, not a formality.** The handler is
declared `-> PortfolioOut`, a `TypedDict` beside the serializer, which is the
convention 7a settled for `ChatAnswerOut`. `check_openapi_drift` guards whatever the
app *declares*: a handler returning `-> dict` passes every gate, puts an untyped
object in `openapi.json`, and hands the frontend `unknown` -- which is exactly the
`Quote`/openapi gap Unit 8 recorded and this closes. The key-set test **recurses**,
because `PositionRowOut` is nested and a top-level assertion would have guarded ten
keys and left nineteen unguarded, and because FastAPI *drops* keys a declared type
does not name. A boundary quietly editing its own output is what this project forbids
of `numeric_verify`; it is no more acceptable here.

**Rule 1's three tiers do not map one-to-one onto `freshness`'s four states, and
reading `freshness` alone would have been wrong.** A row can be `fresh` with no
`market_value` -- a price from a second ago for an instrument in a currency with no FX
rate, where valuation refuses rather than converting at 1.0. So `market_value === null`
decides whether the value columns render and `freshness` only decides the greying.
Three consequences, each measured against a rendered page rather than argued:

- **The greying is on the `<tr>`.** Market value and unrealized P&L are that one price
  times something, so they are exactly as old as it is, and greying only the price cell
  leaves two derived figures looking current.
- **The four dependent columns collapsed into one `colSpan` cell, and Unit 12 undid
  that.** The argument here was that four dashes invite a reader to hunt for numbers
  that do not exist, which is true of four *bare* dashes and is not what the design
  called for: the five-row matrix prints the last known price in its own column, its
  age beside it, and one token only in the column that genuinely cannot be computed.
  That carries more than the sentence did. The half of this that survived is the
  distinction it was really defending -- printing a last known price only when there is
  one is what tells a feed that died from an instrument nobody ever streamed.
- **`unavailable_reason` is backend prose and therefore English in a Chinese UI**, so
  it lives in a `title` attribute while the visible copy is translated. The diagnostic
  ("711s old, past the 600s threshold for XNAS") is one hover away for whoever wants
  the number.

**Rule 2 names the symbols and quotes the cost-weighted coverage**, and it derives the
predicate by filtering the rows rather than parsing `data_quality.coverage`. That field
is a count string the frontend compares as a string on purpose, and turning it into a
predicate would put a number parse outside `lib/money.ts`. The bar's width goes through
a new `barWidth` there for the same reason -- it is the one place a page genuinely wants
a number out of a decimal string, and it returns `null` rather than `"0%"` because a
zero-width bar and an absent weight look identical.

**`total_value` stays null when any position is unpriced, decided rather than
inherited.** Block 06's banner copy presupposes a partial total ("the total below does
not include them"), and a distinctly-named `priced_value` beside it was designed and
rejected: this same object is a tool result, so "the priced rows add up to X" is a
figure a model could cite as the portfolio's value inside a sentence that would pass
verification. What the page does instead is lead the KPI row with the three totals the
ledger always answers -- cost basis, realized P&L, fees -- and say why the other two are
withheld.

**Three things only running it found.**

- **`data_quality.stale` had two producers and they disagreed.** `get_quotes` lists
  every symbol whose price is not `fresh`; `value_positions` listed only the `STALE`
  state. So a portfolio holding a two-hour-old price reported `stale: []` -- a field
  whose whole job is to warn, saying nothing is wrong -- while a quote for the same
  instrument listed it. `Quote.stale` already settles which is right, being
  `freshness in (STALE, UNAVAILABLE)`. Fourth instance of the shape the cross-block
  table tracks twice already, and visible only in the one state nobody had rendered.
- **A priced row showed an em dash for weight with nothing saying why.** Weights are
  withheld with the total, correctly, and the page never said so. The withheld sentence
  now does: a share of a partial sum reads as a share of the portfolio.
- **The failure copy was one message where two were needed.** An API answering 422 is
  not an unreachable API, and the 422 that will actually happen is a ledger holding a
  `fee` row. Telling somebody to check a container instead of reading the sentence
  underneath sends them the wrong way.

A review of the finished page then found the same weight defect in the **other branch
of one function**. `_with_weights` returns every weight untouched when the total is
null *or* **zero**, so a ledger sold down to zero is fully valued -- nothing excluded,
`total_value` of `"0"`, no banner -- and every weight was an em dash again with nothing
saying why. The sentence is now chosen by asking whether any weight survived rather
than whether the total did, and it is a *different* sentence: a closed portfolio has no
value to take a share of, which is not a withholding. It also found that
`key={row.symbol}` is not an identity -- `instrument` is
`UNIQUE (exchange, display_symbol)`, so a dual-listed symbol is two rows with one key.
The wire row carries no `instrument_id` on purpose; `PositionValuation` has one and
`_row` drops it, and it arrives with the page that links to a holding.

No chart library, though both are installed since 7b-1: two holdings is not a donut,
a proportional bar is one `div`, and the net-worth series needs the daily history the
database does not have. The e2e smoke asserts **shape and never values** -- money is a
string or null, the four freshness states, the four dependent fields absent together --
and *skips* rather than passes on an empty ledger, because every row assertion would
otherwise be vacuous while the run went green.

Two states the demo database cannot produce were rendered against a stub `/v1/positions`
in the scratchpad: an empty ledger, which is what a fresh clone shows before the seed
script has ever run, and a holding that never had a price. Everything else was live --
including a hand-inserted `fee` transaction, refused as a 422 carrying `domain/ledger`'s
own sentence, and removed afterwards.

**Unit 10: the seam held, and the invariant did not.** DeepSeek over its
chat-completions API, selected by one environment variable. `LLMClient` needed no
change -- `core`, `context`, `numeric_verify`, `budget` and the tool layer were all
untouched -- which is the claim Unit 6a made about a narrow seam and could not
demonstrate with one implementation behind it.

**Five things about this provider are the exact reverse of the first one, and all
five are measured.** That inversion is the unit's main finding, because every one
of them is a place where sharing code would have shipped a defect:

| | Gemini | DeepSeek |
|---|---|---|
| per-round state | thought signature, **must** be resent (omitting it is 400) | `reasoning_content`, must **not** be (omitting it is 200) |
| `arguments` | a decoded object | a JSON **string** |
| cached tokens | not included in the input count (still open, see below) | **included** in `prompt_tokens` |
| reasoning tokens | beside `output_tokens` | **inside** `completion_tokens` |
| a round's tool results | one message holding all of them | one `role: tool` message **each** |

So `deepseek.py` shares no code with `gemini.py`, deliberately. Extracting a base
class while adding an unproven second client would double the blast radius on the
one file that took a day of measurement to get right, and the chain-walk is the
only real duplication -- about thirty lines. A **third** provider is the trigger to
extract it; at two it is still cheaper to read both.

**The accounting bug this would have shipped.** `prompt_tokens` includes the cached
tokens -- observed directly, 598 = 384 cached + 214 fresh -- so mapping
`input_tokens = prompt_tokens` beside `cache_read_input_tokens = cached` bills the
cached half twice, once at full price and again at the cache rate. It would have
grown with every round after the first, because that is when the cache starts
hitting, and nothing would have failed. What catches it is a test asserting that
`Usage.billable_total` equals the provider's independently reported `total_tokens`
across every recorded response; the input count is therefore derived by
subtraction, which cannot double-count by construction.

This also **settles for one provider the question 6e had to leave open**. Every
Gemini recording reported zero cached tokens, so the arithmetic closed either way
and a test would only have enshrined a guess. Here a cache hit was captured. It
says nothing about Gemini -- that one still needs its own recording -- but it does
say the question was worth leaving open rather than answering by analogy.

**Pricing needed one new field and one refused temptation.** DeepSeek publishes an
absolute cached-input price, and 0.014 against 0.44 is 7/220 -- a repeating
decimal, so recording it as a multiplier would have put a number from no price list
into the one table whose job is to be reviewable. `Pricing.cache_read_per_mtok`
takes precedence when present and defaults to `None`, leaving all five existing
entries on the multiplier path unchanged, with a test on each branch. The refused
temptation is time-of-day pricing: this provider charges double during two windows
of the day, and the **peak** numbers are recorded because this module already
decided cost is an upper bound enforced against the upper bound. A clock inside
`cost_of` would also make a replayed run cost a different amount than the run it
replays.

**Two decisions where the cheaper-looking option loses an answer.** A malformed
`arguments` string -- text the model generated, so it can be invalid JSON -- calls
the tool with no arguments rather than raising. That is not "missing treated as
zero": nothing accepts the emptiness, every tool needing an argument raises
`ToolError`, and `run_turn` feeds that back so the model retries. Raising
`ModelError` reads more principled and ends a turn a person is waiting on over a
formatting slip. Separately, an unknown model is a **400** here, not Gemini's 404,
and it is treated as a configuration error rather than a reason to degrade: the
message names the models that do exist, so a fallback would hide a fix.

**The chain check exists for one specific mistake.** `LLM_PROVIDER` changed and
`LLM_MODEL` not. Both model settings are now optional -- empty means the provider's
own default chain, which is what makes switching one variable instead of three --
and a configured chain is validated against the provider's `KNOWN_MODELS` before a
credential is read. `KNOWN_MODELS` is curated rather than a `gemini-`/`deepseek-`
prefix test because a prefix passes a typo, and the 2.5 family is the standing
reminder that a name looking right is not a model that answers.

That optionality broke a test into silence, which is the Unit 9 lesson arriving one
unit later: `test_every_model_in_the_default_chain_is_priced` read
`settings.model_chain`, which now answers `()` for a deployment configuring
nothing, so it iterated an empty list and passed having checked nothing. It
resolves through the factory now and asserts the chain is non-empty first.

**Three defects only a second provider's prose could reach.** All three were found
by asking it the same questions, and none of them is about the provider.

- **A correct answer was withheld, again, and the cause was the shape of the
  writing.** DeepSeek answers the portfolio question as a structured list where
  Gemini answered in prose, so the last figure of one record sits a few characters
  before the *next* record's heading. Every citation was right; "AAPL" was two
  hundred characters back and outside the entity window while "BTCUSDT" was inside
  it, so L3 read a correctly cited number as misattributed and blocked the run.
  `entities_near` now clips to the number's own line, because the heading of the
  next section is not what a number is about. Clipping can only *remove* an entity
  so it cannot invent a *blocking* finding -- a shorter list is emptier, never
  wronger. It can add a **warning**, because `_proximity_warning` wants exactly one
  nearby name and returns early on two, so narrowing a two-entity window to one
  enables a branch that used to be skipped; that warning is the correct one and
  never blocks, and saying so beats the tidier sentence that would have been false --
  while `_reads_as_money` deliberately does **not** take the same clipping, since
  that window decides whether to *refuse* an `[est]` and narrowing it would remove
  refusals. Same span of characters, opposite consequences, so they do not share a
  rule. This is the fourth instance of one pattern: every answer this project has
  ever withheld was correct, and each time the immediate cause was a shape of prose
  nobody had seen yet.
- **A model writes different Unicode.** DeepSeek uses U+2212, the true minus sign,
  where Gemini uses an ASCII hyphen, so a sign class of `[-+]` read its negative
  amounts as positive. Mild only by luck -- `renderings` already tolerates a sign
  carried by the verb, so the figures still verified and what was lost was the
  claim's own sign, which is what a finding quotes back.
- **The fix for that introduced something worse, and 706 tests could not see it.**
  `sign` is an optional group, so it is `""` for every unsigned number, and
  `"" in "<two characters>"` is `True` -- a substring test where membership was
  meant. It returned `"-"` for every number in the codebase, and the whole suite
  passed with every positive figure negated, because the sign tolerance treats
  `305.86` and `-305.86` as the same claim. Found by extracting "a range of 3-5
  names" and noticing the 3 came back as -3. The guard now asserts the boring half,
  which is the half that broke -- the same lesson Unit 9 paid for one unit earlier
  and did not generalise: **a test that passes for a reason unrelated to what it
  checks is worse than one that fails.**

A fourth was in the developer tool rather than the product, and is worth a line
because it made a good run look like a bad one: `try_agent_turn.py` printed the
answer through a GBK console, so a turn that had completed, verified and committed
raised `UnicodeEncodeError` from the *reporting* code. Same class as the
`configparser` failure that motivated the source-ASCII gate -- an encoding
assumption that holds only on the author's machine.

**And the product boundary was wrong, which is the finding worth keeping.** The
rule said no real portfolio goes to an *unpaid* tier and that "a paid key removes
the constraint; nothing else does". DeepSeek has no free tier at all -- the key
under test is topped up with real money, granted balance zero -- and it is still
not a place for real holdings: its privacy policy says Personal Data trains their
models, storage is in the PRC, and the opt-out is a consumer-product setting with
no verified API equivalent. Paying bought capacity, not a commitment. Section 6 now
turns on whether the provider commits not to train on our inputs, and a new
provider's terms have to be answered in writing beside its key in `.env.example`
before its first turn.

**Unit 9: every verification failure on record was one defect, and it was ours.**
Three answers had ever been withheld. All three were **correct**, and all three
failed the same way: a marker written for something that is not a quantity walked
backwards and stole the last number it could find.

```
BTCUSDT is trading at 61340[t1:quotes.0.price] USD[t1:quotes.0.currency].
```

`_attach` binds a marker to the nearest preceding number, so the citation for the
*word* "USD" was read as a second claim about 61340 -- and `quotes.0.currency` is
not a number, so a right answer was withheld and the one correction retry was
spent on a finding the model could do nothing with. The model was doing the right
thing; the grammar has no way to cite a non-quantity, and the check punished it
for trying.

**The fix was chosen by measurement, and the measurement refuted the obvious
one.** The module documents strict adjacency in two places -- `_attach`'s
docstring says a marker "sits immediately after its number" and `_NUMBER_RE`'s
comment says an annotation binds to "the number whose span ends where the marker
begins" -- so demanding `offset == number.end` looked like restoring the
documented contract. Counted over 39 recorded answers and 79 markers:

| gap between the number and the marker | markers | |
|---|---|---|
| none, flush against it | 58 | well-formed |
| whitespace only | **17** | **well-formed, and strict adjacency would discard every one** |
| a word or a digit | 4 | all four the defect, no legitimate case |

A fifth of real markers sit one space away. The very portfolio answer that
verified after this change has all eight of its markers in that bucket, so the
tidy fix would have dropped the lot and reported a fully-cited answer as
unsourced. So the rule is about **what a marker points at, not how far away it
sits**: a `ref` resolving to a non-numeric leaf is not a claim about a number, and
the number reverts to the whitelist -- a *different* check, never no check.

Three consequences worth keeping.

- **Dropping a citation cannot excuse a number, and the adversarial test says so.**
  The relaxation's danger is that ignoring a marker becomes a way out, so a
  fabricated figure carrying a currency-code citation still fails -- on the
  whitelist, which is the stricter of the two paths. A ref that does not resolve
  *at all* is deliberately kept and still fails: "points at a string" is the model
  being over-helpful and "points at a path that does not exist" is the invention
  this layer exists to catch, and the two must not be treated alike.
- **`est` consults distance and `calc` must not, and the asymmetry is the design.**
  Dropping an `est` can only tighten the check, so a stray one that would have
  excused a fabricated amount is discarded. Dropping a `calc` sends a derived
  value to a whitelist that cannot reach it -- so the same rule there would fail
  correct answers. Mutation testing is what proved the test of this: the first
  version used a ratio written as a percentage, and `renderings` already treats
  `-0.0324` and `3.24%` as one claim, so the rule could have been applied to
  `calc` too and the test would still have passed. Only a derived value the
  whitelist cannot reach discriminates.
- **The first `est` rule reintroduced the defect the unit removes, one commit
  after removing it.** Dropping a word-separated `est` unconditionally closed a
  steal case with zero occurrences in the measured traffic, and in exchange
  withheld "Around 7 holdings[est] look unusual" -- a correct qualitative sentence
  whose marker is the only thing standing between the 7 and a whitelist it was
  never in. A word-separated `est` is now dropped **only when the number already
  carries a surviving citation**, which is precisely the case where the marker is
  demonstrably about something else; the bare qualitative sentence keeps it, and
  `[est]` on a bare monetary amount is still refused whatever its distance.

  It went unseen for the same reason the original defect did: the existing
  qualitative test used the adjacent form, and the far form happened to pass
  against the shared transcript because `70000.00` renders to `7` under the scale
  tolerance. A test passing for a reason unrelated to what it checks is worth more
  attention than a failing one, and the fix is what that test now says out loud --
  it carries its own receipt so the coincidence cannot cover for it again.
- **A second false positive was hiding inside the first.** The ISO mask stopped at
  the seconds, and every `as_of` this project emits looks like
  `2026-08-17T17:02:25.128000+00:00`. So a model quoting the timestamp it had just
  been handed had `128000` read out of the unmasked tail as a quantity, checked
  against the transcript, and reported as fabricated. Three of the four
  word-separated markers on record were that tail rather than the currency case.

**And the repair message now names the truth it already knew.** A finding that
says only "that citation is wrong" spends the single correction retry on a guess,
while the fields worth confusing sit beside each other in the same record. A
mis-citation now reads `t1:quotes.1.price holds 410.20, not 305.86; the value you
wrote is at t1:quotes.0.price`, which makes the repair one edit. It reports and
never repairs: the model rewrites its own sentence and the rewrite is verified
from scratch. The hint exists only when the value is genuinely in the transcript,
so it can never help a fabricated number find a home -- for an invented figure the
finding says nothing extra, which is asserted.

One thing the relaxation costs, recorded as a decision rather than left to be
discovered. A number attributed to the wrong record whose *only* citation is
non-numeric now **warns** where it used to fail: with the citation dropped there
is no statement of intent left to contradict, so the unannotated proximity
heuristic handles it, and that heuristic warns everywhere else in this module for
good reason. Both directions are asserted.

Settled rather than left open: a genuine single mis-citation stays `fail`. The
model asserted a provenance that is false, the number's identity is unconfirmed,
and the repair is now one edit. Considered and **not** built: "any clean citation
on a number degrades the others to `warn`". It would also have fixed the recorded
cases, but it weakens a defence to cover a shape the measurement says does not
occur, and it would put a new `warn` on answers that now simply pass.

The system prompt is untouched and `prompt_version` is unbumped. The grammar was
never what was wrong.

**Unit 8: the ledger, and four places the design could not be built as written.**
`txn` had existed since migration 002 with no reader and no writer, so the
product's first question -- what do I hold -- had no code path at all. It has one
now, over simulated holdings and real prices, and `get_positions` is the third
tool.

Block 03 specifies all of this down to the folding formulas, and four things in it
collided with code that shipped afterwards. Resolving those was the unit; the rest
was transcription.

- **`value_positions` could not take the types it was written to take.** Its
  signature names `Instrument` and `Quote`, which now exist in `app/store/` and
  `app/services/` -- and both import-linter contracts forbid `app.domain` from
  reaching either. So `domain/types.py` owns `Txn`, `Position`, `InstrumentRef` and
  `PricePoint`, and `services/portfolio.py` converts. Not a workaround: it is why
  the ledger's property tests run two hundred examples with no database and no
  event loop.
- **`coverage` meant two incompatible things.** A count string (`"2/5"`) on every
  tool result and in the frontend, which parses it as a string deliberately, and a
  value-weighted Decimal in the design. Two names now. The weighted one is
  `coverage_by_cost`, weighted by **cost basis** rather than market value, because
  the design's formula is not computable -- the market value of a position you
  could not price is exactly the unknown. Cost basis is known for every position
  and answers the question a reader has.
- **The display-side staleness table landed here**, not in the frontend where
  `market.py` had deferred it, because `StalePolicy(on_stale='flag')` *is* the
  display path and valuation is the first caller that had to decide whether to
  *show* an old price. Four states rather than the design's three: `unavailable`
  means we had a price and it is too old to present as current, `missing` means we
  never had one, and collapsing them makes a dead feed look like an instrument
  nobody streams.
- **Seven `txn` kinds, four rules.** `fee`, `transfer_in` and `transfer_out` raise,
  naming the kind. Skipping a `transfer_in` would understate a holding -- missing
  treated as zero in the one place it directly falsifies what the user owns -- and
  it cannot be given a rule by guessing, because `need_px` does not require a price
  for it, so its cost basis is genuinely unknown. A fifth case the design never
  mentions gets the same treatment: a **reversing** row. A correction is not a
  sale, and folding one as a sale manufactures realized P&L out of a data-entry fix.

**The `minute_bar` fallback is what makes the third display tier reachable.** The
Redis last-price key expires at `alert_max_age_seconds * 3` -- ninety seconds for
crypto -- so a quote went from fresh to *absent* within two minutes of the streamer
stopping, and "too old to quote as current, here is the last known price" could
never fire: it has to print a price and there was nothing left to print. Proven by
stopping the streamer and waiting the TTL out rather than by reasoning about it.
`price_points` is shared by `get_quotes` and `get_portfolio` so the fallback exists
once; two copies of a judgement about what counts as a usable price would end with
the quote a page shows disagreeing with the quote a valuation used.

`Quote.stale` now derives from `freshness` instead of reading a second table. It
had been computed against the *alert* thresholds because that was the only table
transcribed, and `market.py` said in its own docstring to loosen it when the
display table landed. Keeping both would let a quote come back `stale: true` beside
`freshness: "fresh"`, which a model reading a tool result cannot resolve.

**Three things only running it found.**

- **The demo portfolio's first draft was arithmetically perfect and economically
  nonsense.** AAPL's trades were recorded at post-split prices beside a 4:1 split
  row, giving a cost basis of 49 against a live price of 190 -- an unrealized gain
  of 287%. That is precisely the ledger-versus-raw-price-series disagreement
  `adjust_kind` exists for, walked into by a fixture. Demo data that cannot be
  sanity-checked cannot be used to sanity-check anything else, so the trades are
  now recorded pre-split, as they happened, and the split row does the adjusting.
- **Seeding a holding changed alerting behaviour.** The loader originally promoted
  every held instrument to `watchlist.tier = 'position'`, on Block 02's rule that
  holding something implies T1. `alert_rule` has no `instrument_id` -- rules are
  per user and fan out over every T1 instrument -- so putting AAPL on the watchlist
  made the seeded BTC drawdown rule start evaluating AAPL, which has no reference
  price and so reports INSUFFICIENT_DATA forever. Five contract tests failed and
  that is how it was found. Block 02 also says tier is *intent* while a holding is
  a *fact* and the two may disagree; what it forbids is automatic **downgrade**.
  The promotion is deferred to whatever records a transaction, where Block 02 puts
  it, with the fan-out consequence decided rather than discovered.
- **Decimal multiplication is not exact, and a docstring here claimed it was.** The
  split-conservation property found an error four parts in 1e21 larger than a bound
  derived from the division alone: `cost_basis` is a quantity times an average
  cost, and Decimal multiplication is exact only while the result fits the
  context's 28 significant digits -- which a position worth about ten million
  carried to eighteen places lands exactly on. Left as it is, because 28 digits
  over a scale of 18 keeps money exact to four places until a position is worth
  more than 1e24; the claim is what was wrong, not the arithmetic.

That property test found two errors in its own tolerance before it found that one,
which is the argument for writing invariants as properties rather than as examples:
the first bound was written against the *pre*-split quantity, so it passed a 2:1
and failed a 3:1 on a large position.

**What the contract suite learned about itself.** Committing demo data broke six
contract tests, all in the same way: they asserted against user 1 and against the
absence of rows they did not create. They now create their own user, their own
instruments and their own bars. A contract test that reads a user another process
writes to is depending on state it cannot see -- and one that needed `minute_bar`
to be empty was, after this unit, depending on how long a developer had left the
streamer running.

Deliberately not built: `get_period_pnl`, `get_risk_metrics`, volatility, drawdown
and `portfolio_metric`, all of which need daily history the database does not have;
FX conversion beyond refusing to fake it; and `GET /v1/positions`, which waits for
the page that renders it, because 7a's lesson was that an endpoint whose wire shape
nothing types is a contract with no reader.

**Where historical daily bars can actually come from**, measured rather than
assumed, so the next unit starts from evidence:

| source | probed | result |
|---|---|---|
| `data-api.binance.vision` klines | yes | 200, keyless; years of BTCUSDT daily bars |
| `api.binance.com` / `api1` | yes | 451, restricted location |
| Finnhub `/stock/candle` | yes | 403 -- not on the free tier |
| Alpaca | no | the designed US-equity source; `ALPACA_KEY_ID` is empty |
| Frankfurter | yes | 200, keyless -- the FX source, still unbuilt |
| Yahoo `v8/finance/chart` | yes | 200, keyless, real AAPL daily. Unofficial, no terms, no SLA -- the same class of rot as depending on AkShare |

**Unit 7a: the surface, and what a real client changed.** The loop gained one
optional hook -- `progress`, injected beside `verify` and `compact` -- because a
`TurnStore` wrapper cannot report a tool *before* it runs and cannot report
verification at all. `core` still imports no transport. The event carries a tool
name and an ordinal and never a result: progress is not a second egress path for
holdings-shaped data.

Progress streams and the answer does not, which is a consequence of
`numeric_verify` rather than a preference: a figure rendered as it arrives is a
figure a reader has already believed, and striking it through afterwards is worse
than waiting. What a client sees instead is which tool is running, which is the
reproducibility work made visible.

Three things only a running endpoint could settle.

- **A disconnect must not cancel the turn.** The run is already paid for, so it
  finishes and commits with nobody listening and the client reads it back by id --
  proven live by killing a client three seconds in and fetching the answer
  afterwards. That makes shutdown ordering load-bearing: the lifespan drains the
  turn tasks *before* closing Redis and the pool, or the pool is torn out from
  under a commit. And because `CancelledError` is a `BaseException`, the salvage
  commit catches that too, and so does the suppression around it -- the commit can
  itself be cancelled.
- **The run row commits when its id leaves the process, not when the turn ends.**
  One connection held for the whole turn means one transaction, and with the only
  commit at the end the row was invisible to every other connection -- so the
  reconnect endpoint answered 404 for precisely the window it exists to serve. Two
  more consequences shared that cause: the `running` status was unreachable through
  the API, and a process *killed* rather than cancelled left no row at all, because
  only a graceful cancel reaches the salvage commit. `open_runs` could not see the
  case migration 017 was added for. Committing at `run_started` costs nothing that
  matters: `context_retrieve` reads rows written afterwards in a new transaction on
  the same connection, which still sees its own uncommitted writes.
- **One turn at a time, and the guard is load-bearing rather than defensive.** The
  pool is four connections and a turn may hold one for the whole 45-second budget,
  so a burst of chat would starve `/readyz` and `/metrics` into a restart.
- **A false positive on a blocking path is the expensive kind.** The very first
  turn through the endpoint withheld a correct answer: L3 read `currency: "USD"`
  out of a quote result as an entity a number could belong to, so
  "BTCUSDT is currently trading at $61,251 USD" was reported as an attribution
  error. `entity_of` and `_known_entities` disagreed about what an entity is, and
  the half that harvested more looked more thorough. Both now read
  `_ENTITY_FIELDS`. The unannotated half of that same check has been a warning
  from the start for exactly this reason; the annotated half was one deduction
  away from needing it.

`agent_run` deliberately has no text column, so reading an answer back required
`conversation` and `message` to gain their first writer since migration 007.
`message.content` keeps the raw `[t1:...]` markers -- it is the conversation as it
happened -- and stripping goes through `split_annotations`, the verifier's own
parser, so there is no second definition of the grammar. A stopped run publishes
no prose at all: a budget overrun can leave half a paragraph in `TurnResult.text`,
and sending it would make a stopped run read as a short answer.

Single-turn only. `conversation.preference_snapshot` keeps its default and no
history is loaded, because a snapshot frozen for a thread with one turn cannot be
observed to be frozen. Annotation spans are computed and dropped: the clickable
provenance badge is Unit 7b's, and a contract with no reader is not a contract.

One thing 7b has to settle rather than inherit. `GET /v1/chat/runs/{id}` returns a
plain object, so `openapi.json` carries no schema for the answer and
`openapi-typescript` will hand the BFF `unknown` -- which defeats the point of
making that file the cross-language contract, and the money-string assertion is
supposed to exist on both sides of it. The fix is not free: every DTO in
`services/` is a frozen dataclass with `as_json`, so typing this one either
duplicates the shape in a Pydantic model or makes chat the exception to the
convention. Deciding that is the first thing the page needs and the wrong thing to
guess at now.

**Unit 6e: the provider, and what only running it could tell us.** Gemini over
the Interactions API, with a rate-limit fallback chain that degrades and stays
degraded for the turn. The narrow `LLMClient` seam held -- `core`, `context`,
`numeric_verify` and the tool layer needed no change, and the whole translation
lives in `llm/gemini.py`. Two things outside it did have to move: `httpx` from
the dev group to a runtime dependency (the image builds `--no-dev`, so an import
under `app/` would have passed every test and failed in every container), and
`PRICING`, which had no Gemini entry and looked the model up only in `add` --
*after* a paid call, outside the loop's one try block, in a function documented
never to raise. `Budget` now prices the model at construction, before the run row
is opened.

Capturing before decoding is what made this a day rather than a week, and it
found four things no document did: a `thought` step whose signature **must** be
resent on every subsequent stateless request; a bad key answering **400
INVALID_ARGUMENT**, not 401; an error body that is a JSON *array*; and
`requires_action` as the status meaning "the model wants a tool". Running it
found a fifth -- `gemini-2.5-flash` is listed by the models endpoint, documented
as stable, and answers 404 "no longer available to new users" when you generate
with it, which is why a 404 degrades to the next model instead of ending the turn
and why the chain is 3.7-flash then 3.5-flash then 3.5-flash-lite.

`agent_run.llm_trace` finally has a writer, in the dialect `RecordedTurn.from_json`
already parsed, so a bad production run becomes a regime-A regression case by
copying a column. The driver writes it rather than `TurnStore`, which keeps a
provider concept out of the loop's Protocol.

**What a review of the finished unit found, all of it in the same seam.** Three
of the six defects were one shape: state the client keeps *per round* that was
keyed by an ordinal rather than by the round.

- Thought signatures were indexed by counting assistant messages, and a
  verification repair produces a round whose assistant message is deliberately
  withheld -- so from the first repair onward every request carried one round's
  opaque signatures attached to another round's content. They are now keyed by
  the round's own tool-call ids, which also makes a thread's prior turns miss
  instead of colliding. The same review also had a model switch drop them, on the
  grounds that a signature belongs to the model that made it -- **and that half was
  wrong**, which Unit 7a's first real traffic proved. See below.
- Eager pricing had closed the unpriced-model hole for the primary and left it
  open for the fallbacks, which is where a rate limit actually goes. `LLMClient`
  now publishes `fallbacks` and `Budget` prices the whole chain before the run
  opens; a response naming something unpriced no longer raises at all, because by
  then the only reachable cause is the provider echoing an id we never configured
  and ending the turn over it would spend the answer to settle an accounting
  question.
- The trace was appended only after a response decoded, so the runs most worth
  replaying stored `[]`. Failures are now recorded too, one entry per call with
  the degrade attempts hanging off it rather than beside it -- a degrade is not a
  round, and recorded as one it would replay as a turn that failed where
  production recovered. `RecordedTurn` gained `error` so a failed round replays as
  a failure instead of as a silent empty success.

The other three were smaller and of a piece with them: the one-shot driver closed
its connection without committing, discarding the whole run record on exactly the
failures worth keeping; `--bad-key` wrote a fixture filename no test reads; and
the chain-pricing test read source defaults rather than any deployed chain, so
the case it existed for was the one case it could not see.

One thing is deliberately unsettled: whether `total_input_tokens` already
includes cached tokens. Both recordings report zero cached tokens, so the
arithmetic closes either way, and a test written now would only enshrine a guess.
It needs one recording with a cache hit, which needs a prefix over the
4,096-token implicit-cache floor. Being wrong undercounts input, so cost reads
low rather than high.

**The half of that review that was wrong, and why no review could have caught
it.** Dropping the signatures on a model switch was reasoned, not careless: a
signature is opaque, it belongs to the model that produced it, and the contract
demanding it be resent is a per-model contract. It also broke roughly one turn in
four once the primary model's daily quota was spent -- `gemini HTTP 400: Request
contains an invalid argument.`, a message that names nothing.

What identified it was `llm_trace`, which the same review had just taught to
record failures. One query over five runs split them cleanly: **a degrade on round
one recovered, a degrade on round two died.** Round two is the first request that
carries a `function_call` step at all. Three hand-built probes then isolated the
one variable -- same model, same call id, same tool, same result, thought step
present or absent:

| request | result |
|---|---|
| `function_call` with its thought step | 200 |
| the same, thought step omitted | **400 INVALID_ARGUMENT** |
| a 3.5-flash signature sent to 3.5-flash-lite | 200 |

So the provider **accepts a foreign signature and rejects its absence**, and it
has to: `store: false` makes it stateless, so it sees only the steps we send and
cannot distinguish a signature we dropped from one it never issued. The
documentation's "MUST" was literal and was read as advice. Keeping the signatures
across a switch is now measured rather than argued, and the 3.7 -> 3.5 edge is
still unmeasured only because that quota was spent -- clearing is measured to fail
on both edges tried, so keeping dominates either way.

Two consequences beyond the deletion.

- **The shape had no recording, and that is why a review could not catch it.**
  Every fixture in `fixtures/providers/gemini/` was a *first* round, so "a request
  carrying a `function_call` back is accepted in this shape" was belief. The
  capture script now has a two-step scenario that writes **two** files from one
  live first round -- the accepted request and the same request minus its thought
  step -- because a pair captured in two runs needs two first rounds and so differs
  by its call id too, and a pair differing in two things demonstrates nothing. The
  guard is on the request rather than on the path that was fixed: three distinct
  causes produce this 400, and the third has no code yet.
- **The third cause is 7c's, and `_steps` used to call it benign.** A prior turn's
  assistant message misses the signature store, which that docstring described as
  right because we do not have its signatures. The measurement says a miss is a
  400. Nothing reaches it while 7a is single-turn, but the first request of turn
  two replays a `message` table containing turn one's `tool_use` blocks -- so
  whoever loads history has to re-shape those rounds rather than replay them as
  function steps. The docstring now says so instead of the opposite.

**Unit 6d, and the seam that keeps reappearing.** Layer 1 clears old tool results
out of the prompt and leaves a stub carrying a ref; `context_retrieve` reads the
result back. They had to land together: the stub tells the model the result is
retrievable, so shipping one without the other makes that sentence false. The
tool is registered from turn one whether or not compaction ever fires, because
tools sit at the very front of the cached prefix and a thread that gained one
mid-conversation would rewrite its own prefix with nothing in the diff to explain
it.

The ref is `t3`, the one-based ordinal, not the `sha256:` the design wrote. The
model is already taught that grammar, `seq` is already that number in
`agent_tool_call`, and it settles authorization structurally -- `t3` means nothing
outside the run the tool's source was built against, so there is no id the model
could invent that reaches another user. Content addressing is what layer 2 needs,
because a summary refers to `message` rows across runs; that is when the hash
column earns its migration. This unit ships none.

Wiring it exposed two more seam bugs of exactly the kind Unit 6c found, both in
`core`:

- `ctx.compact(ctx)` passed the frozen context, whose `.thread` is the thread as
  it stood *before* the turn began. A compactor would have compacted an empty
  history and returned it, discarding every round the turn had run.
- `_append_round` never folded `user_message` into `history`, so from the second
  round the prompt no longer held the question -- and `messages` began with an
  assistant block, which a provider rejects outright. Round one is byte-identical
  either way, which is why nothing caught it.

Two things only visible once compaction was measured rather than reasoned about.
A stub is not free -- it carries a ref, the arguments and a sentence of
instruction -- so clearing a body shorter than the stub makes the context
*larger*, the direction that ends in the loop `max_compactions` exists to bound;
a pass therefore leaves those alone, which also makes it idempotent for free. And
"compaction made no progress" has two causes with different fixes: nothing old
enough to clear means one oversized result, while everything old already cleared
means the context really is full of conversation. Collapsing them would have sent
an operator to tune a threshold that was never involved.

What compaction may not touch is the transcript. The loop accumulates it beside
the history and hands *that* to the verifier, so clearing changes what the model
can see and never what `numeric_verify` treats as sourced. A figure quoted from a
result cleared three rounds ago still verifies, and an invented one attributed to
the same cleared ref still fails. Both directions are asserted, and the passing
one is the assertion that stops a later change from pruning the transcript to
match the context.

**Walking-skeleton acceptance**: replay ticks, trigger three minute-evaluations
by hand, and MailHog receives **exactly one** mail; one `X-Trace-Id` greps out
the complete chain across six processes; recovery moves the alert to `RESOLVED`
and sends no second mail.

Passed on 2026-08-14, driven by `fixtures/ticks/alert_drawdown.jsonl`; the
procedure is in [README.md](README.md). What it actually caught, which is the
only reason an acceptance test is worth writing down: the mail send was being
logged under the `send_outbox` job's own traceparent rather than the
evaluation's, so the chain broke at its last hop -- the one criterion the
in-process tests could not have checked, because they never crossed a job
boundary.

It is now also a test. `tests/e2e/test_alert_delivery.py` asserts the same three
claims against the running stack in about three minutes, and it waits for the
worker's own scheduler rather than enqueuing anything, because the scheduler
deciding to run an evaluation is one of the seams being tested. The manual
runbook stays: it is what a person reads when the automated one fails.

Three parts of it are weaker than they look, and saying so is cheaper than
discovering it later:

- **The reference price was seeded, not fetched, until Unit 11.** Migration 016
  wrote one labelled `daily_bar` row so the evaluator's query would be the query
  the real poller feeds. The poller feeds it now, which armed the rule for real --
  61250.10 sat far enough below spot that a 5% drawdown was unreachable, and it
  fired on a 5.02% move within two minutes of the backfill, one mail, the first
  time that path has run end to end on data nobody hand-wrote.

  It very nearly could not: that seeded row is dated **yesterday**, which is
  exactly the poller's `through`, so `latest_daily` read unscoped said "yesterday
  is already stored" and the first nightly run fetched nothing at all. The claim
  here used to be that the poller overwrote the row on its first run, and it was
  only ever the *backfill script* that did -- verified through the path that was
  not the one claimed. `latest_daily` now takes a `src`, because a price consumer
  wants the best close there is while a poller wants how far its own history
  reaches, and one read was answering both.
- **Only `drawdown_from_ref` is evaluated**, and of its four references only
  `prev_close` and `day_open`. Everything unimplemented is recognised and skipped
  with a log line rather than silently ignored, and the skip is decided before
  any read: capability does not depend on data, and a rule that came back
  `unsupported` or `INSUFFICIENT_DATA` depending on whether a price happened to
  be in Redis would send an operator to fix a feed that was never the problem.
- **"Across six processes" is really across two.** `web-api` and `web-ui` are
  not on the alert path, and ticks carry no trace of their own -- the chain runs
  from the evaluation job through the transition to the mail.

Deliberately deferred, with reasons:

- **`market_clock`** has no caller until the daily job chain needs a trading day.
  Pulling in `exchange-calendars` early costs 198MB of image for zero consumers
  -- measured 315MB -> 513MB at the time, against a backend image that is 316MB
  today. Writing the calendar by hand was rejected: A-share holidays are
  announced yearly by the State Council with no pattern, which is the same class
  of rot as depending on AkShare.

  It now has one blocked consumer rather than zero. `drawdown_from_ref(day_open)`
  reads the first minute bar of the UTC day, which is the day's open only where
  the day has no session structure, so `services/alerts.CONTINUOUS_EXCHANGES`
  names the one exchange class that qualifies and every other is refused
  outright. That constant is the smallest piece of `market_clock` a caller has
  needed so far, and it is the thing to delete first when the module lands.
- **A forced reconnect against a real endpoint.** The unit tests cover "the
  socket ended, redial", but no real drop has been provoked. Waiting for one is
  cheap; simulating one well is not.
- **Alpaca landed in Unit 19** on a paper-trading credential, with three years of both
  adjustment series for the six equities. AkShare is still unscheduled. Frankfurter and
  Binance's REST klines landed with `ingest_poll` in Unit 11, both keyless.
- **The trading day is the UTC date**, as a named stand-in until `market_clock`
  exists. It is wrong for a US session after 20:00 ET, and the only thing that
  depends on it today is the daily notification cap, so the error is a cap that
  resets a few hours early. Deliberately not the user's local timezone:
  pretending we have session logic is worse than an obviously provisional date.
- **A reference price older than 14 calendar days is refused**
  (`staleness.REFERENCE_MAX_AGE_DAYS`), because "is there a trading day between
  that bar and today" has no owner yet. Fourteen clears the longest real
  exchange closure -- the A-share Spring Festival, about nine calendar days --
  and still catches `fetch_prev_close` having been dead for a month while
  alerts fired against whatever it last wrote.

Settled by Unit 4, kept because the reasoning still applies:

- **Real WebSocket clients and frame decoders** were deferred until a fixture
  could be captured from a live endpoint, on the grounds that a hand-written
  fixture only proves the decoder matches the format we *believe* exists. It
  paid: the captured Finnhub frames are what exposed the `NO_SEQ` defect, which
  was rejecting 85% of that provider's trades and no unit test could have seen.

  It paid a second time. That recording was all `BINANCE:BTCUSDT`, captured out
  of hours, so it left one question open -- whether US equity symbols stream on
  the free tier, which the seeded `AAPL` alias assumed on documentation alone.
  `trades_equity.jsonl` is AAPL during a session and settles it. It also carries
  a field the crypto frames cannot: `c`, the trade conditions, which for US
  equities decide whether a trade updates the official last price. The decoder
  drops it, which was always a deferral rather than a tidy-up; now there is a
  recording in which the field exists, so the deferral is testable and the
  asymmetry is asserted rather than assumed.

## 8. Cross-block dependencies

Changes that require checking somewhere else. This table exists because drift
has already happened once (Block 07 added five jobs and failed to register them
in the Block 01 job list).

| Change | Also check |
|---|---|
| Tool arguments or return shape | `toolset_version`; tool and field names quoted in skills (CI-checked); frontend types |
| `alert_rule` schema | The `evaluate_alerts` job; the alerts page; `services/alerts._rule_from_spec`, which maps each type's threshold and hysteresis field names onto the engine's one pair |
| **A second writer on `alert_state`** | `store/alerts.upsert_state` takes an `expect` and **returns whether it applied**, and a caller that ignores the answer is the defect rather than the guard. That row is written whole from a snapshot `evaluate()` reads once at the top of its loop, so any other writer -- today only the acknowledgement -- is a lost update: the branch that then runs is `_renotify`, which sends a mail and writes `FIRING` back over an `ACKED`, in a window one evaluation interval wide sitting exactly where the button is. Guarding the *ack* does not help; the ack succeeds and is overwritten. **The `continue` is the load-bearing half**: skipping only the state write leaves the `alert_event` append and the `outbox` insert to record a transition that did not happen and mail somebody about it, which is worse than the lost update because an append-only audit table has no correcting record. `expect=None` means the caller read **no row**, and `alert_state.state = NULL` is never true, so a row that appeared meanwhile is left alone -- the one place in that file where NULL-not-matching is load-bearing. A test asserting the refusal must reach the branch: seeded inside its cooldown or past its daily cap, `_renotify` returns the status unchanged, no write is attempted, and the test passes having checked nothing |
| **A rule type, a reference, or anything that changes what can be evaluated** | `domain/alert_engine.capability` and its closed set of four, plus `EVALUATED_RULE_TYPES`, `EVALUATED_REFERENCES` and `SESSION_SENSITIVE_REFERENCES`. Deliberately **not** `store/alerts.MINUTE_RULE_TYPES`, which answers a different question: that tuple says which rules the minute job *selects* and it contains `vol_normalized_drop`, which is selected and then skipped -- deriving the page's verdict from it reports a rule as evaluated that the worker declines every minute. Three refusals, three fixes, three sentences: a type nobody wrote, a reference nobody wrote, and a reference that refuses **this instrument** and needs `market_clock`. The third makes the verdict per **(rule, instrument)**, because one `day_open` rule is evaluated on BTCUSDT and refused on AAPL in the same breath. Adding a member needs copy in both catalogues or `capabilityLabelKey` falls back to a sentence nobody wrote, and `frontend/lib/alerts-view.chipKind` reads capability **before** state -- reachable not by editing a rule (a new version is a new `alert_rule.id`, so no state) but by a **code** change leaving a row with its id intact |
| **A chip, a state, or any other thing `/alerts` renders** | `frontend/lib/alerts-view.ts`, and `frontend/tests/alerts-view.test.ts` must pass. `CHIP_TREATMENTS` is a **value** because acceptance criterion 1 -- "distinguishable with colour removed entirely" -- is not a question `scripts/measure_layout.py` can answer, and a greyscale screenshot compared by eye is a judgement rather than a check. The fingerprint is the **whole** treatment: `FIRING` and `ACKED` share a glyph deliberately and `OK` and `RESOLVED` share a border, so asserting on either axis alone passes while two chips look identical. No treatment may name a direction-of-money token. **Eight, not the spec's seven**: `never_evaluated` is its own treatment because a rule with no `alert_state` row is not `OK`, and it is *dotted* where `no_evaluator` is *dashed* -- two absences, two waits, one for the next evaluation and one for somebody to write code. Glyphs live in `frontend/messages/` rather than here, because `scripts/check_ascii_source.py` scans `frontend/lib` and a glyph on a screen is a UI string |
| **A client island on a server-rendered page** | Two rules, and the second is narrower than it looks. A **function** cannot be passed to a client component, so an island takes `messages` and calls `makeTranslate` itself -- `ChatClient`'s call site has said so since Unit 7b-1 and three new islands took `t` anyway, which 500'd the whole page. And a server component may import a **component** from a `"use client"` module and *nothing else*: its other exports are client references, so a message-key list living beside its island came back as a proxy and `for (const key of keys)` threw "keys is not iterable". Shared values go in a module that is neither -- `lib/alerts-view.ts` here. Neither defect is visible to the build, TypeScript, eslint or the unit suite, all of which stop at the module boundary; only a render reaches the seam, which is why the render pass is part of a unit's middle rather than its end. `i18n.pick` exists so only the keys an island reads cross: `catalogue(locale)` sends all 292, which works and stops the props from saying which copy the component uses |
| **A live figure on a page that otherwise ships no client JavaScript** | Decide it knowingly. `/` and `/holdings` ship none and that is a stated property; `/alerts` cannot, because the sustain countdown and the queued-notification counter both change with nothing on the server changing, and a countdown frozen at 43 seconds reads as a stalled machine rather than a stale page. The island owns the **clock and nothing else**: `sustainRemainingSeconds` and `queuedForSeconds` take `now` as a parameter and live in `lib/alerts-view.ts`, so the edge cases -- a deadline already passed, a notification already sent, a state with no window -- are testable, which they are not inside a component. The instant parsing is `money.secondsUntil`/`secondsSince`, because `Date.parse` returns a JS number and signals failure with `NaN`, and `Number.isNaN` is blocked everywhere but the one module where a number's failure mode is reviewed. It answers `null` rather than `0` for an unparseable instant, and is deliberately **signed** -- a negative countdown means the window elapsed and nothing has re-evaluated, which the caller has a sentence for |
| **A write on this API, or a form in the frontend** | `web-api` is no longer read-only; sections 1 and 5 say so. A write is a **server action** in `app/actions.ts`, not a second BFF route: `app/api/chat/` exists because SSE has to stream to the browser, and nothing else does, so a form submission keeps the property both preference toggles have -- it works with **no client JavaScript** and the next paint is already correct because `revalidatePath` re-renders the server tree. Verify it by posting the rendered form's own action id **without** a `Next-Action` header: that header is the JavaScript path, and confirming mechanism A by exercising mechanism B is the mistake `docs/LESSONS.md` records. Idempotency belongs in `domain/`, not in a check in the service -- `acknowledge` returns no `from_state` for a state already ACKED and the caller appends an event only when it transitioned, which is the whole guarantee, because the runtime is at-least-once and `alert_event` is append-only. The redirect must carry the scope **and** the selection: this is a POST landing back on a filtered view, and losing `?account=` silently changes what every figure is about |
| **An alert's identity, in a URL or anywhere else** | The (rule, instrument) **pair**, never a single id. `alert_state` has no surrogate key -- `UNIQUE NULLS NOT DISTINCT (alert_rule_id, instrument_id)` -- because a rule carries no instrument and fans out over the T1 watchlist, so one rule is many alerts and `page-alerts.md`'s `POST /v1/alerts/{id}/ack` named an id that does not exist. A `bigserial` is the worse fix and not for REST reasons: `alert_rule` is `UNIQUE (user_id, rule_key) WHERE is_current`, so resolving a rule key **requires** a user id, and `WHERE id = %s` looks complete while being unscoped. Prefer the key that cannot be used without its scope. The symbol is **required** with no encoding for its absence -- an omitted symbol meaning "the portfolio-scoped one" makes an absence carry a value, and a portfolio-scoped ack gets its own route when `metric_threshold` gains an evaluator. `parseSelection` needs both halves for the same reason, and `events_for` matches the NULL instrument with `IS NOT DISTINCT FROM`, because `NULL = NULL` returns nothing while looking like a query that ran |
| **Which rules a user has, and what state they are in** | One producer. `services/alerts.get_alerts` is **rule-first** and `services/market.get_alert_status` narrows it -- a state-first read (`FROM alert_state JOIN alert_rule`, which is what `user_alert_view` was) is structurally blind to every rule that has never been evaluated, which is every rule with no evaluator, which is exactly the set `page-alerts.md`'s criterion 3 wants rendered. Ask what the user **declared**, then look up what the system **did**, with the state and the newest event as lookups allowed to **miss**: a `LEFT JOIN LATERAL` onto a row that does not exist is a different query from a dictionary lookup returning `None`, and only the second can say *never evaluated*. The fan-out is a **decision** and lives in the service, not in SQL -- a portfolio-scoped rule keeps one row with a NULL instrument rather than one per holding. Changing the tool's shape means bumping `TOOLSET_VERSION`, which invalidates the prefix cache for threads in flight, and that is the point |
| **A count or a duration a renderer prints** | Absence and zero are different claims and JSX loses one of them: `{null}` renders nothing and `{0}` renders "0", so the distinction survives by accident one way and vanishes the other. `fired_today` is `int | null` -- "never evaluated, so nothing has fired" is not "fired 0 times" -- and `firedTodayLabel` owns the choice so it is not a `??` in a component. Same for a subject with no symbol: a blank cell reads as a lookup that failed and the rule key in the symbol column reads as a symbol, so `subjectKey` gives it a token of its own. And a derived **sentence** outlives its condition -- `last_reason` freezes once a pair enters `INSUFFICIENT_DATA`, because `decide` writes no further transition, so `last_reason_at` ships beside it or the page states a stale diagnosis as a live one |
| `outbox.payload` fields | `services/outbox.build_message`; `enrich_alert_narrative`, which writes `narrative` and `narrative_status` into a row that is already complete without them |
| Adding an `outbox` channel beyond email | That channel's own length cap and markup flavour. `services/outbox.build_message` renders one `EmailMessage` and assumes no practical size limit; the 32KB tool-result cap exists because a silently clipped document is the worst failure class here, and an outbound channel can clip too -- real limits range from about 1KB to about 39KB depending on the service |
| `daily_bar` / `adjust_kind` | `risk_model` inputs; the `drawdown-diagnosis` skill. Every reader takes `adjust_kind` as a **required keyword** -- it is in the primary key, and an aggregate that forgets it doubles every figure. And a bulk write needs its months to exist first: a non-empty DEFAULT partition does not merely raise `fin_default_partition_rows`, it makes that month's real partition **uncreatable**, because attaching one revalidates DEFAULT's constraint. `services/partitions.ensure_months` runs in its own committed transaction and `uncovered_months` is what a writer asks before inserting |
| **A second adjustment series for an instrument** | `domain/types.ADJUST_KINDS` is the closed set and `adjust_kind` is in `daily_bar`'s primary key, so a provider serving both writes two rows per session and neither overwrites the other. Two rules that are easy to get wrong: they must be **fetched together**, because `ingest_poll` resumes from the newest stored `raw` bar and a run that wrote one series would mark those days done for the other; and `back` from Alpaca is split **and dividend** adjusted, so it is a total-return series rather than the same prices with splits undone. Crypto has no `back` at all -- there are no corporate actions, and a row claiming one would assert a re-adjustment nobody performed -- so the first `back` consumer has to choose between duplicating crypto rows and falling back to `raw` |
| **A market-data provider's feed or tier** | Measure the boundary, do not read it. Alpaca's first `sip` probe was a 403 and the obvious conclusion -- "this key is IEX only" -- was wrong: the body says *recent*, and the same feed answers 200 for any window ending before today. Getting that wrong would have written 2.5% of the volume and a close a few cents off the tape into three years of history. A refusal on the better feed must stay **loud**: falling back would put two tapes under one `src` with nothing in the row saying which, which is the same class as a fixture price reaching the wire as `price_source: live`. Both the 200 and the 403 belong in `fixtures/providers/` |
| **A provider that needs a credential** | `rest_client(headers=...)` -- on the client, because authentication belongs to a batch and not to a call, which keeps `get_json` the one HTTP entry point with one shape. `poll_daily_bars` builds one client per source for that reason. And `ingest_poll.source_headers` returns `None` rather than `{}` when the key is absent: `{}` would send an unauthenticated request, get a 403, and report a provider *failure*, which sends whoever reads the log to check the key's validity instead of its presence. `None` is a named skip, the same distinction `check_all.py` makes between SKIP and PASS |
| **A price in the demo ledger** | `tests/contract/test_demo_fixture.py`, and it has now caught invented prices **twice** -- eight crypto prices in Unit 11 and all nineteen equity prices in Unit 19, the second batch self-consistent with an invented AAPL split that the same rewrite removed. Every dated amount must be a value that instrument actually traded at that session, read off `daily_bar`; the unverifiable set is empty and pinned, so widening it is a decision somebody writes down rather than a quiet skip. Two things the guard itself got wrong: a `dividend` row's `price` is a per-share cash amount and range-checking it reports every dividend as impossible, and a synthetic split contradicts the `raw` series the moment one exists -- if a fixture needs a split, use a real one (NVDA's 10:1 on 2024-06-10 is in a three-year window; AAPL's 4:1 is not) |
| **An intraday series, or a second one** | `domain/series.intraday_series`, and four rules the daily path does not have. The ledger is folded **once**, not per point, because `txn` has a trade date and **no time** -- so a session containing a transaction is unstatable and raises rather than guessing, and `1D` walks back to the newest session that is both covered and statable. Which session is a **data** question (the newest UTC day every holding has bars for) and cannot be yesterday: the consolidated tape embargoes a window ending yesterday once UTC rolls over. Minute bars are **sparse** -- AAPL answers 865 for a session, not 960 -- so a missing minute is a quiet minute and prices carry forward unbounded within the session, seeded from the close strictly *before* it (the session's own close is a figure from the future of the point being drawn). And a day the portfolio did not exist on is **not a candidate**: every holding trivially has a bar, which once drew 1,440 points of zero -- `gaps()` returns `None` for that as a third answer beside the empty set |
| **A minute-bar writer** | Two writers on one row is the hazard: `upsert_minute_bars` is a column-wise merge, so a second `src` covering a window somebody already wrote sums two providers' volume and `tick_count` under one provider's name. The streamer writes `binance` for today and `scripts/backfill_minute_bars.py` writes `binance_rest` for past days, and that script **refuses loudly** rather than merging. `tick_count` takes the venue's own trade count from a REST bar rather than 1, or every minute would claim to be a single print. There is deliberately **no scheduled minute poll** -- `MINUTE_FETCHERS` exists so the backfill walks a registry, and a scheduled version would lift the script and need its own `trading_day` |
| **A series over time** | `domain/series.py`, and three rules that are each a defect somebody would otherwise ship. The ledger is re-folded **per account, as of every day** -- Unit 13's split defect is not a property of the final fold, and a flat fold's answer depends on the order two accounts' rows arrive in. The closes must be **`raw`**, because the ledger records quantities as traded and a back-adjusted series against a raw-quantity fold applies the corporate action twice. And a day that cannot be stated produces **no point** and is counted: plotted flat it reads as a quiet market, plotted zero as a crash. A weekend is not a gap and a closed position cannot withhold a day |
| **A range, a scope, or any other reason a window is withheld** | `services/portfolio.UNAVAILABLE_KINDS` and `lib/pnl-view.UNAVAILABLE_KINDS`, which `tests/pnl-view.test.ts` pins against both catalogues -- a kind with no message ships as a vague sentence nobody wrote, because `unavailableKey` falls back rather than rendering the key on the page. Two collapses to avoid, both of which were live: `1H` and `1D` are **not** one refusal (`1D` needs minute bars Alpaca measurably serves, `1H` needs a market trading in the hour and a mixed portfolio cannot have one for both -- one says wait, the other has nothing to wait for), and `unknown_symbol` is **not** `not_held_in_scope` (a data defect versus the account switcher). The kind is the token a client switches on and `unavailable_reason` is the English diagnostic beside it for a `title`; neither is optional, and choosing copy from the *range* instead is what this replaced |
| **A read of `txn` for a person rather than for the fold** | `store/ledger.entries_for_instrument`, and it is a **second read** rather than a filter of `txns_by_account` for two reasons. It is ordered `(trade_date, id)` **descending**, which is the display order and exactly wrong for folding -- `trade_date` cannot separate a same-day buy from a sell, and a sell folded first realizes against a cost basis that does not exist yet. Hence `LedgerEntry` rather than `domain.Txn`: the shape does not fit `fold_positions`, so the mistake is a type error and not a plausible wrong answer. And it must not share a failure mode with the fold, because `page-holding-detail.md`'s acceptance criterion 2 wants the offending row visible **while** the figures above it are replaced -- one read serving both takes the explanation down with the symptom. It returns every row including the three kinds with no rule and every reversal, for the reason `txns_for` documents: a store that filtered them turns a loud refusal into a silently smaller position |
| **A refusal about a subject rather than a window** | `services/portfolio.SCOPE_UNAVAILABLE_KINDS`, factored out of `UNAVAILABLE_KINDS` so `/v1/pnl`, `/v1/holdings/{symbol}` and `/v1/txn` spell one concept once -- a second spelling is the shape this file already tracks four times. It is a **200 with a token**, never a 404: the page must tell `unknown_symbol` from `not_held_in_scope`, and a 404 carrying that only in `detail` puts the frontend on English prose *and* leaves the branch absent from `openapi.json`, since `check_openapi_drift` guards what a handler declares. The **copy** is per-page and that asymmetry is deliberate -- `pnl-view.unavailableKey` and `holding-view.holdingUnavailableKey` read the same tokens and write different sentences, because "the series could not be drawn for NVDA" is wrong on a page about NVDA. Held **nowhere** is not a third kind: the reason string hedges with "may be held in another account", which is true either way, and the service cannot tell them apart without a scope it was not given |
| **A row that is one tab stop** | One anchor per row carrying an `aria-label` from `holding-view.rowAccessibleName`, plus `.row-link::after` in `globals.css` and `position: relative` on the row. Not a link per cell -- that makes one row eight tab stops reading eight fragments -- and not a `<tr>` inside an anchor, which is not valid HTML. The name reads `board.rowState` and **not** the wire's `freshness`: the five renderings are not the four wire states, and the one they differ by is a current price with no FX rate, whose figures are absent for a reason nothing else on the row explains. `ROW_STATE_KEYS` is a `Record<RowState, string>` so a new rendering fails to compile until it has copy, which matters most here because a missing accessible name is heard rather than seen. The containing block is under-defined by the CSS spec for table rows, so **measure it** rather than reason about it -- and hit-test a point inside the *row*, not the midpoint of the last cell's rect, which falls outside it and reported a working hit area as broken |
| **A subject a figure is about** | It refuses where a *preference* falls back, and the two tolerances must not be unified. `parseRange` ignores an unknown value because a hand-edited URL is not worth a page; `parseSymbol` passes one through, because widening `?symbol=NVDA` to the whole portfolio relabels every number rather than losing a preference -- the rule `board.scopeHref` already applies to `account`. A control that changes one dimension must carry the others: `pnlHref` writes account, symbol and range in that fixed order and only when non-default. The options come from `positions[]` rather than an endpoint, so a control can never offer a symbol the portfolio does not hold, and it renders nothing below two -- a chooser with one option lies about what is behind it. And a per-subject series must be the **same fold over a smaller ledger**, never a second function: the parts summing to the whole at every point is asserted, on real data |
| **A chart of any kind** | The geometry belongs in `frontend/lib/money.ts` -- `barWidth`, `baseline`, `divergingWidth`, `largestMagnitude` -- because a coordinate out of a decimal string is a number and that file is the only place allowed one. What leaves is text: path data, a percentage, a `y` attribute. This is also why no chart library is used: `lightweight-charts` and `recharts` are installed and unused, and both take a `number[]`, which would put every figure on the page outside the one module that can be reasoned about. Hue is allowed **only** where the value is a direction of money -- the P&L band above and below zero, and a contribution bar -- and nowhere else, per section 2 |
| Evaluation rhythm | **Nothing.** The state machine uses timestamps, not counters. If behaviour changes, that is a bug |
| Adding or removing a provider | The `instrument_alias.src`, `daily_bar.src` and `minute_bar.src` value sets; the fallback chain; and **`domain/types.MARKET_SOURCES`**, or the new feed's prices are reported as simulated. That set is an allowlist on purpose -- a denylist of the fake writers fails toward calling an unrecognised name real, and a new test writer, a fixture or a typo in a provider's name would all be absent from it. Over-warning is the safe half |
| Aliasing one instrument to a second live feed | Two writers then share a `minute_bar` row, and `src`, `tick_count` and `volume` stop describing one feed. The seed keeps one feed per instrument for this reason |
| The model or its fallback chain | `budget.PRICING` must hold every entry, or a rate limit degrades into an unpriced model and the turn dies where it was supposed to recover. Enforced rather than remembered: `LLMClient.fallbacks` puts the rest of the chain on the seam and `Budget` prices all of it at construction, so a bad chain fails before the run opens. `model_params` records the chain, so a cost question later reads it from the run. And whatever the client carries *per round* has to survive the switch: thought signatures do, measured, because the provider rejects a `function_call` step that arrives without one -- a degrade that drops per-round state fails on the round after it, not on the round that degraded, which is why one turn in four failed and four in five looked fine |
| Adding an LLM provider | Four things, and only the first is code. `KNOWN_MODELS` and `DEFAULT_MODELS` on the client, checked against `budget.PRICING` and against the other providers' sets by `tests/unit/test_llm_factory.py` -- `PRICING` is keyed by model name and carries no provider, so those sets are the only thing saying who can answer with what. A `PROVIDERS` entry naming which settings field holds its credential, because two providers are two accounts and one `LLM_API_KEY` would have to be re-pasted to switch. Its data terms answered **in writing** in `.env.example` beside the key, per the product boundary above: paid is not the same as safe. And the per-round question -- what the client keeps between rounds and whether it must be resent -- answered by a **captured pair**, not by reading the documentation, because the two providers configured today give opposite answers and both were measured |
| A provider's request or response shape | Capture before decoding, and capture the shape you are about to rely on rather than the one that is easy to get. Every Gemini fixture was a *first* round, so the request that carries a tool call back had no recording and a plausible review argument had nothing to contradict it. `capture_deepseek_fixture.py` records two parallel calls for the same reason: "one call worked so two will" is the same belief wearing different clothes |
| System prompt or skill | Evaluations must re-run; bump `prompt_version` / `skillset_version` |
| `numeric_verify` rules | Injected-hallucination cases; the provenance badge in the UI. And whether the change is blocking: a `fail` that fires on a correct sentence withholds a good answer, and the first fix anyone reaches for is switching the layer off. `_known_entities` and `entity_of` must keep reading one field list. Every failure recorded in real traffic so far has been a false positive, so a new rule's first question is which correct sentences it refuses |
| What counts as a timestamp | Two definitions with different scope, and this codebase has been bitten by that shape three times already (`_known_entities` versus `entity_of`, the two staleness tables, `NO_SEQ` in Python and in Lua). `_NON_FINANCIAL[0]` reads prose and must match the whole of an ISO string including the fractional second and the offset; `_looks_like_timestamp` reads a JSON leaf and only needs the prefix. They do not disagree today because a leaf with a fractional tail fails `Decimal()` anyway -- so the coupling is real but currently harmless, which is exactly when it is cheapest to write down |
| The window around a number | Two of them, and they must not be merged. `entities_near` is clipped to the number's own line, because it decides whether to **raise** an attribution failure and a structured list puts the next record's heading a few characters away -- that withheld a wholly correct answer. `_reads_as_money` is not clipped, because it decides whether to **refuse** an `[est]` and narrowing it would remove refusals. Same span, opposite consequences |
| Which number a marker is about | `_bind`, and it is decided by what the marker points at rather than by how far away it sits -- a fifth of well-formed markers in real traffic sit one space from their number, so an adjacency rule discards them. The kinds are deliberately unlike each other: a `calc` never consults distance because dropping one fails correct answers, a `ref` that fails to resolve must stay a failure or "unresolvable" becomes a way out, and a word-separated `est` is dropped only when the number is already cited -- unconditionally is what reintroduced the defect the unit removes. Anything added to `_NON_FINANCIAL` changes what counts as a number at all, which changes both `numbers_checked` and the coverage the badge shows |
| **Any endpoint's response shape** | Declare it as a `TypedDict` beside the `as_json()` that produces it -- `ChatAnswerOut`, `PortfolioOut`, `DataQualityOut` -- and annotate the handler with it. `check_openapi_drift` guards what the app *declares*, so a handler returning `-> dict` passes every gate, puts an untyped object in `openapi.json`, and hands the frontend `unknown`. The key-set test must recurse into nested shapes, because FastAPI **drops** keys a declared type does not name: the endpoint keeps returning 200 with the field silently gone. Then regenerate `openapi.json` and `frontend/lib/api-types.ts` through their scripts; both are committed, so both can be stale. A field added for a renderer must be the value the backend **already** decided from, not a second derivation: `price_age_seconds` carries out the integer `valuation` had already given to `display_freshness` and `age_phrase`, so the cell and the reason string cannot describe one price differently |
| **A share of a total** | Two fields, two denominators, and they must not be merged. `weight` is a share of market value and needs every holding priced; `cost_share` is a share of `total_cost` and needs no market, so it survives partial coverage -- which is what makes `page-portfolio.md`'s allocation block v1 while its charts are v2. Both are withheld for **every** row or for none, and a new one must say which condition withholds it. The numerator is the **converted** cost, carried out of `value_positions`' own loop rather than recomputed: a consumer dividing `cost_basis` by `total_cost` divides EUR by USD, which on a measured two-holding portfolio is 40% against a true 7.9%. Zero is not null here -- a closed position's share is `0`, and the renderer drops it rather than drawing an invisible segment with a visible label |
| **Labelling a figure from `PositionRowOut` with a currency** | Three of them are in the **instrument's** currency and two are in the base one, and there is no field saying which. `cost_basis`, `realized_pnl` and `total_fees` are `position.*` untouched -- `value_positions` computes `cost_in_base` inside itself and never carries it out, because a row whose currency has no rate must still be able to state what it cost. `market_value` and `unrealized` are the only two a rate was applied to. The detail page labelled all three with the base currency for one commit, so the demo ledger's EUR row printed "Cost basis 1,178.00 USD" beside "Market value 1,287.14 USD" -- a visible 9% gain on the same card as a stated -5.61%. Two checks: cost basis **is** quantity times average cost, so it cannot be in a different currency from `avg_cost`; and the guard belongs on the **priced** branch, since the unpriced one never computes a converted cost and a test there cannot see a change that converts one. Only a foreign row discriminates at all, and the demo ledger has exactly one |
| **A currency conversion reaching a reader** | `domain/valuation.FxConversion` carries the rate **and** its date, and `FxTable.rate()` returns that object rather than a `Decimal` -- so the figure a page shows is read off the conversion the arithmetic multiplied by, never looked up a second time. The rule is `price_age_seconds`': a field added for a renderer must be the value the backend already decided from. `rate_date` is **None for the identity** and a caller must ask `is_identity` rather than testing `rate == 1`, because a pegged pair can genuinely fix at 1.0000 and reclassifying that as "no conversion" hides the one fact explaining a foreign-currency row. `fx_rate`/`fx_rate_date` on `PositionRowOut` have **no defaults** on `PositionValuation` for the reason Unit 12 learned: `_replace_weight` rebuilds every field by hand and a default turns a forgotten one from a `TypeError` into every weighted row silently reporting no conversion. And `on_date` walking back over a weekend returns **Friday's** date, not the Saturday asked for -- invisible until the date travelled, and a page naming the Saturday would claim a day nobody published on |
| **Where a price came from** | `PricePoint` carries `source` (the tier, in descending immediacy) **and** `provider` (the writer), and they are two fields because they are two facts -- adding `replay` to `PRICE_SOURCES` would make a closed set documented as immediacy carry an origin instead. `services/market.price_points` must pass the writer at **all three** tiers: only wiring the live one leaves the fallback laundering a fixture into an unattributed price, and the fallback is what a reader sees exactly when something has gone wrong. `data_quality.simulated` lists the symbols, filled once by `value_positions` and passed through, never recomputed in `services/` -- and the frontend reads that list rather than the allowlist, so there is one producer. The defect it exists for: `compose.dev.yml` defaults `STREAM_SOURCE=replay`, Redis stored `src` all along, and dropping it at one line meant the whole board showed fixture prices as `price_source: "live"`, `freshness: fresh`, seconds old -- measured wrong by 14 to 43 percent against the live feed with no marker anywhere. It is a **correctness** defect because it reaches `numeric_verify`: a tool result carrying fixture prices stamped `as_of: now` is internally consistent, so verification passes it. That check stops a model inventing figures and cannot see figures the data layer invented, so the data layer has to say so itself. And a replay source marks its ticks **at load**, not at emit: `once` mode keeps the recorded timestamps and never reaches `_at`, so a capture from a live endpoint replayed in that mode arrived under the real provider's name |
| **A surface that expands, or a rail that collapses** | A panel's control belongs in **its own corner**, not in whichever cluster is convenient: the nav rail's is the wordmark (`components/shell/BrandToggle`, top left, above the rail), the Ask rail's is the icon in the top right, and neither may sit inside the panel it hides or collapsing it takes its own way back with it. Both are hidden below 1024, where neither rail can dock, because a control that writes a cookie and changes nothing on screen asserts a panel that is not there. Two toggles in one corner is what produced the report *the sidebar button is still not on the left*. The control that grows a surface and the control that shrinks it are **one component**, rendered in the same corner at both widths -- `components/shell/AskHeader` with a `mode`. `/chat` is the Ask panel expanded and **not a page beside the board**, which `page-ask.md` states outright ('one component, two widths'). Putting it in the left nav as a peer of the board put the pair of controls that resize one panel on the opposite side of the screen from it, under two unrelated names (`chat` and `board`), and the reported symptom was that the expansion could not be undone. Both directions go through `board.scopeHref`, so expanding under one account and collapsing returns to that account -- losing the scope on the round trip would silently change what the figures are about. A consequence worth keeping: with `/chat` out of the page list there is exactly **one** page, so the rail renders no page links at all, on the rule `ScopeSwitcher` already applies to itself -- a chooser with one option lies about the shape of what is behind it. They land with `/holdings` |
| **Anything a reader can press** | Its boundary is `--control-edge`, never `--border`. Two tokens because they are two jobs and one value cannot serve both: measured against the page, `--border` is **1.18:1** light and **1.34:1** dark, which is correct for a hairline between table rows and invisible on a control -- WCAG 1.4.11 wants 3:1 for the boundary of a user interface component. Every bordered button in the product had a border nobody could see, and it surfaced as a usability report naming a consequence rather than a cause: *after expanding the Ask panel there is no button to go back*. There was one. Raising `--border` is the wrong fix -- it puts a heavy line between every pair of rows -- so `frontend/tests/tokens.test.ts` computes both ratios and fails if `--control-edge` drops below 3.0 **or** `--border` rises above 2.0, in both modes. Section 5's `ghost` variant is for table row actions only; using it for header chrome is what produced borderless controls in the first place, and `secondary` is the brief's stated default. A `<Link>` that acts as a control wears `buttonClass()` rather than hand-rolled classes, so section 5's numbers have one home |
| **A holdings column allowance, or either rail's width** | `frontend/lib/table-widths.ts`, and `frontend/tests/table-widths.test.ts` must pass. The allowances are `ch` values summed against a measured symbol-column floor, and the two tier thresholds **are** those sums -- the container query in `app/globals.css` carries the same figure and the test fails if they drift. This row exists because the defect it prevents had no owner: seven allowances grew by 2ch each, their total crossed the container, `table-fixed` gave the one undeclared column zero width, and its content painted over the column beside it, with nothing anywhere computing the sum and 67 passing tests silent. Set a new allowance from `scripts/measure_layout.py --fit "<selector>" --nowrap` in **both** locales rather than by adjusting the old number -- the symbol column is narrower in Chinese, so the wider locale is a per-column answer. Changing either rail's width changes the container and therefore which tier a viewport lands in, which is why the rails are named here too |
| **Hiding a table column** | Never `display: none` on the cell. A cell removed from its row does not leave a gap: every later cell shifts one column left, which puts each figure under the previous heading -- plausible, mis-labelled, and much harder to notice than a collision. Take the `<col>`'s width to zero and hide the cell's *content*; the width is what `table-fixed` actually reclaims, and hiding content alone leaves the colgroup still holding the space |
| **A rendering decision inside a component** | Move it to a pure function in `frontend/lib/` with a test before adding a second consumer. Three instances so far, each found by rendering rather than by testing: the `missing`-versus-`unavailable` collapse that shipped as three lines of JSX (`board.pnlCell`), the sort test that passed with the grouping disabled, and `signClass` -- which a second layout reproduced from memory and got backwards, putting every P&L figure in `--fg-stale` so a fresh gain and a stale loss looked identical (`board.pnlTone`). `vitest.config.ts` refuses DOM testing on purpose, so a decision in JSX is a decision with no possible test, and `scripts/measure_layout.py` sees geometry and cannot see this class at all |
| **A holdings view parameter, or a new filter** | `frontend/lib/holdings-view.ts`, and `frontend/tests/holdings-view.test.ts` must pass. The sort and the freshness filter live in the URL rather than in a component, because the ordering rule was a `useState` that no test could reach -- `vitest.config.ts` is node-only, so a decision in JSX is a decision with no possible test. Two specifics: only non-default values are written, so a default view has a bare URL and the test asserts that boring half; and a filter predicate must ask `board.rowState` rather than the wire's `freshness`, or the no-FX row -- current price, no figure -- drops out of `needs attention`, which is the filter that exists to explain a withheld total |
| **A page the nav rail lists** | `components/shell/NavRail.PAGES` is the one list, and `ActivePage` is derived from it, so a page cannot be linked without being markable or marked without being linked. The rail carried **no** links while there was one page, on the rule that a chooser with one option lies about the shape of what is behind it, and `/chat` is deliberately not in the list -- it is the Ask panel expanded, per `page-ask.md`, and listing it once is what left the expansion with no visible way back. A link must carry the scope through `scopeHref`, or moving between two pages silently changes what the figures are about |
| **A row that navigates somewhere** | Only if the destination exists. A link to a route that is not built is worse than no link, because a reader cannot tell a missing page from a broken one -- and a single tab stop whose activation does nothing is the same lie for a screen reader. `page-holdings.md`'s row navigation and its accessible-name rule therefore land with `/holdings/[symbol]`, not before |
| What counts as `stale` | One field, two producers. `data_quality.stale` is filled by `get_quotes` for every price that is not `fresh` and by `value_positions` for the same set -- and it listed only the `STALE` state until the board rendered a price aged past an hour, so a portfolio holding one reported `stale: []` while a quote for the same instrument listed it. `services/market.Quote.stale` is the definition to match: `freshness in (STALE, UNAVAILABLE)`. Fourth instance of the shape the row above describes |
| The SSE event vocabulary | `Progress.kind` is the loop's own; `api/v1/chat._progress_json` maps it and the BFF renders it. Adding a kind is additive, renaming one is a break for every client, and no kind may carry a tool result |
| `agent_run.outcome` values | `services/chat._status`, which decides whether a run reads as answered, withheld, failed or still running. A new outcome that is not `completed` reads as `failed` by default, which is right for a stop and wrong for anything else |
| A price source | `domain/types.PRICE_SOURCES`, and how `domain/staleness.freshness` judges it. A tick's age in seconds is the right question and a settled close's is not: judged on the seconds table, yesterday's close is 24 hours old and every equity row would be refused whenever the market is shut. `daily_close` therefore has a **day** rule -- `staleness.close_within_window`, which is where that comparison lives because `freshness` and `services/market.price_points` both ask it and only one of them has an exchange to hand -- reads `stale` and never `fresh`, and is valued under `for_display` while `for_alerting` still excludes it -- one price, opposite outcomes, and nothing special-cases the source to get that. `services/market.price_points` orders the tiers by which answer is *better*, not by tier number: an aged `minute_bar` is demoted below a close, because taking it would refuse a row the close would have valued. Reason strings go through `age_phrase` and `too_old_phrase`, so a page and a tool result cannot describe one price differently, and the frontend's `staleLabelKey` needs a label for it |
| A display tier, or a `freshness` state | `frontend/lib/board.rowState`, and the three functions that read it -- `rowIsGreyed`, `pnlCell`, `asOfKind`. Four `freshness` states plus one orthogonal refusal make **five** renderings: a row can be `fresh` with no `market_value` (a price in a currency with no FX rate), which has no state of its own and does have its own token. Every one of those decisions is a pure function in `board.ts` rather than a branch in the component, and that is not tidiness -- the `missing`-versus-`unavailable` collapse the brief forbids by name shipped as three lines of JSX that no test could see, and only rendering the page found it. The greying belongs to the whole `<tr>`, because everything in the row derives from that one price, and it is a **separate question** from whether the figures exist: a `no_fx_rate` row whose price arrived a second ago must not be greyed for an age it does not have |
| `portfolio_metric` metrics | The `metric` value set; `metric_threshold` rules; the `risk` section of facts |
| Facts schema | Bump `facts_version`; assertion paths in evaluations; report rendering. Adding an optional field is minor; changing semantics or removing a field is major, and only a major break invalidates A/B comparability |
| A new tool, or a renamed tool | CI catches skill references automatically; bump `toolset_version` |
| Adding any new defence | **An adversarial test case must land with it.** A defence with no test guarding it does not exist |
| Any new "cannot compute" case | Confirm it uses a distinct representation, not `0` |
| `txn.kind`, or a folding rule | `domain/ledger.FOLDABLE_KINDS` **and `FOLD_EFFECTS`**, which are one decision with two consumers: `fold_effect` names what the fold does with a row and `_refuse_unfoldable` reads it, so a wire field saying a row folds cannot disagree with a fold that raises on it. Four of the seven kinds have a rule and the other three **raise**; adding a value to the CHECK without adding a rule turns every portfolio read for a user who has one into an error, which is deliberate -- silently skipping it would understate a holding. Two things not to collapse: **two independent causes** stop the fold and need two tokens (`no_rule` is undecided, `reversal` is a rule that must not be applied -- one needs work, the other needs nothing), and the **reversal test comes first**, because a correction to a purchase is itself a `buy` and asking the kind first reports "adds to the position" for a row the fold refuses. `income_only` is its own member because a dividend's `quantity` is not a position delta. A new effect needs copy in both catalogues, or `foldEffectKey` falls back to a sentence nobody wrote |
| `coverage` anywhere | Two names, two meanings, and they must not be merged. `data_quality.coverage` is a count string (`"2/5"`) and the frontend compares it as a string on purpose; `coverage_by_cost` is a cost-weighted ratio serialized as a string. An unpriced position that is 1% of the money and one that is 70% read identically on the count. The board's banner derives which rows it is about by filtering `positions[]`, never by parsing the count -- that would put a number parse outside `lib/money.ts`. And `coverage_by_cost` is **null** when a holding's cost basis cannot be stated in the base currency: such a position is missing from `total_cost`, so the ratio came back as exactly 1 -- full coverage, quoted in a banner naming the position it does not cover. The board therefore needs two banner sentences, because the other one's grammar promises a figure |
| **An instrument in a currency nobody held before** | Four things. `daily_fx` starts doing work, because it reads `active_currencies` over every active instrument rather than an alias list; a contract test that asserted the shipped set was all-USD has to make that state instead of assuming it. `coverage_by_cost` goes null until the first rate lands, which on a fresh clone is up to a day. `total_cost` leaves an unconvertible position out, so it is a partial sum in a field documented as always answerable, and `total_realized` / `total_fees` are summed **unconverted** -- exact only while one currency is in play, and the fix needs each transaction's own rate, which is `get_period_pnl`'s. The demo ledger's EUR row therefore carries no fee and no sell |
| **Adding any job** | It must be registered in the Block 01 job list, and it must decide whether it carries `trading_day`. `store/jobs.is_kind_done` filters on that column, so a kind leaving it NULL cannot be another kind's prerequisite -- which was true of every scheduled kind until Unit 11 gave `Periodic` a `trading_day` callable |
| A new prompt purpose | Register the `prompt_version` namespace |
| **A new `DOMAIN`** | Confirm the name does not collide with a `pg_catalog` type |
| Health endpoint contract | Compose `healthcheck` and `depends_on`. If `/healthz` starts checking dependencies, one dependency failure becomes a cascading restart |
| Probe semantics | A streamer probe must use tick age, not just a heartbeat |
| **`metric_threshold` gaining an evaluator** | Three stand-ins expire together, and this row is what links them to the trigger. `POST /v1/alerts/{rule_key}/instruments/{symbol}/ack` **requires** a symbol and has no encoding for its absence, because a portfolio-scoped rule keeps one `alert_state` row with a NULL instrument and an omitted symbol meaning "that one" would make an absence carry a value; it is safe today only because no portfolio-scoped rule can reach `FIRING`. So a portfolio-scoped ack needs its **own route**, not a nullable segment. `frontend/lib/alerts-view.parseSelection` refuses a half-selection for the same reason and will need the same second shape. And `domain/alert_engine.PORTFOLIO_SCOPED_TYPES` stops being the only reason such a rule renders as `no_type_evaluator`, so that row's chip becomes a real state for the first time |
| **`market_clock` landing** | **Five** stand-ins were written for its absence and all five should go, and this row is the only thing linking them: `services/alerts.CONTINUOUS_EXCHANGES`; `staleness.REFERENCE_MAX_AGE_DAYS` and `staleness.CLOSE_MAX_AGE_DAYS`, two calendar-day counts both standing in for "is there a trading session between" and deliberately not aliased, since either may move alone; `ingest_poll.yesterday`, the UTC-date day rule for **bars**, which has two callers -- the bar poller's `through` and the `trading_day` a `daily_bars` run is stamped with (that one used to be a separate `scheduler.utc_trading_day` and the two disagreed by a day, so a run stamped D had fetched D-1); and `ingest_poll.fx_through`, which is **today** and is not the same rule. A bar for today does not exist until the session closes; a daily reference rate is published mid-session and is final when it appears, so `yesterday()` there was a day of latency for nothing -- measured, with today's EUR/USD already published while `fx_rate`'s newest row was yesterday's. The two must not be aliased and both are `trading_day` callables, so one tick stamps `daily_bars` with D-1 and `daily_fx` with D |

## 9. Glossary

| Term | Meaning |
|---|---|
| **T1 / T2 / T3** | Watchlist tiers: held / watched / benchmark. Only T1 may carry alert rules |
| **ingestion vs evaluation** | Ingestion is continuous (WS push, polling); evaluation is discrete (per minute). Independent rhythms |
| **stale vs INSUFFICIENT_DATA** | `stale` is a display concept (grey but still shown); `INSUFFICIENT_DATA` is an alerting state (state machine frozen, no notification) |
| **liveness vs readiness** | `/healthz` answers only "the process is alive"; `/readyz` checks Postgres, Redis and the migration head. Compose `depends_on` uses the former |
| **facts vs narrative** | Facts are deterministic, unit-testable numbers; narrative is model prose and can be regenerated |
| **replay regime A / B** | A = fake LLM, real tools (tests the scaffolding, deterministic); B = real LLM, frozen database (tests model behaviour) |
| **always / on_demand skill** | `always` is injected in full by code unconditionally; `on_demand` puts only metadata in the index and the model chooses |

---

Design rationale beyond what is recorded here lives in local, untracked working
notes (`docs/`, `MEMORY.md`, `CLAUDE.md`) that do not ship. This file and
`README.md` are the tracked record.
