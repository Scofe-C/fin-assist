# Architecture

The planned shape of fin-assist, and how much of it exists. This is the design
document; [README.md](README.md) is the introduction.

It is the only file `CLAUDE.md` imports, so it holds the invariants and the
current shape and nothing that is read on demand. Two tracked files hang off it,
both under `docs/technical/`: [units.md](docs/technical/units.md), what each
review-gated unit built and what it found, behind section 7; and
[dependencies.md](docs/technical/dependencies.md), the rationale behind each row of
section 8's index.

Every section marks build status:

- **built** -- implemented and exercised by tests
- **partial** -- exists but incomplete, with the gap named
- **planned** -- fully designed, no code

---

## 1. Runtime topology

Seven long-lived services, plus a one-shot migrator and three development-only
tools. One command brings the whole thing up, identically on Windows and Linux.

The streamer is **two** services since Unit 35, one per feed, because one process
cannot hold two websockets to two providers. What made that a unit rather than a
copied compose block is that everything observing a streamer assumed there was
one: `heartbeat.ROLES` named kinds and was read as if it named processes, and
`stream:status` was a single Redis key whose `source` field the second publisher
would have overwritten. A process's identity is now **derived** from its own
`STREAM_SOURCE` (`health.stream_status.instance_of`) rather than configured
beside it, for the reason `services/market` derives `simulated` rather than
storing it: two fields that can disagree eventually do.

| Service | Role | Status |
|---|---|---|
| `postgres` | System of record, job queue, transactional outbox | built |
| `redis` | Last price and rate-limit token bucket only; `--save ""`, no persistence | built |
| `migrate` | One-shot `alembic upgrade head`, runs before anything else | built |
| `web-api` | FastAPI. REST plus chat SSE. Runs no scheduled work | partial (health, metrics, chat SSE -- which continues a thread since Unit 45 -- fourteen read-only resources and ten writes. Watchlist and rule creation remain. Three answers to what a resource's identity is now coexist -- the natural key, a caller-supplied surrogate id, and a row id -- and `user_preference` answers to two of them) |
| `web-ui` | Next.js App Router. Thin BFF, no business logic | built (all six surfaces of section 7's list, plus `/settings`, which is **not** one of that six: the brief never covered it and `docs/blocks/06-frontend.md` names a different six that includes it. Seven routes, no client JavaScript outside the named islands) |
| `streamer-crypto` | WebSocket ingestion for the four crypto instruments, via Binance. Keyless | partial (proven live: 23k trades accepted, four minute bars a minute. `expects_continuous_ticks=True`, so its probe judges tick age and not just the heartbeat, at any hour. No reconnect proven against a real drop) |
| `streamer-equities` | WebSocket ingestion for the eleven US equities, via Finnhub. Needs `FINNHUB_API_KEY` | partial (proven live inside a session, which is the only time it can be: `expects_continuous_ticks=False`, so the heartbeat is the whole of its health. The `market_clock` input `stream_status` wants is still missing -- one connection covers XNAS, XNYS and ARCX and the record names none of them. One connection per key, so `capture_ws_fixture.py` cannot run beside it) |
| `streamer-replay` | The same process over a recorded fixture. Behind `--profile replay`, and **not** one of the seven | built (the offline path, the no-key path, and what the walking-skeleton acceptance drives. Profiled rather than default: `fixtures/ticks/dev.jsonl` covers every instrument both live feeds cover, and compose cannot express mutual exclusion) |
| `worker` | Poller, alert engine, outbox sender, agent runs | partial (job runtime, alert evaluation on both rhythms, the first prerequisite chain, the outbox sender, and agent runs -- `enrich_alert_narrative`, `agent_report` and `report_narrative`, two of the three model drivers, both running for somebody who did not ask. Plus `expire_stale_proposals`, the first daily kind with no market in it, and `backfill_instrument`, the first event-driven one, which `validate_schedule` cannot see) |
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

The streamers and the `worker` have no HTTP server and are probed by `python -m
app.health.probe <kind>`. The argument is the process **kind**, so both streamer
services carry a byte-identical healthcheck line and `ROLES` stays two long;
which streamer a container is comes from its own `STREAM_SOURCE`, resolved by the
probe from its own environment. `probe streamer-crypto` is therefore a usage
error and not a second spelling -- pinned by `tests/unit/test_health_probe.py`,
because a service spelling its own instance there would exit 2 on every check and
flap for ever. The probe which checks a heartbeat plus -- for sources that
promise a continuous feed -- the age of the last tick. Heartbeat alone cannot
tell you the connection is alive but has produced nothing for 90 seconds.

## 2. Data flow

```
Finnhub WS ---> streamer-equities --+
Binance WS ---> streamer-crypto   --+--> Redis lp:{id} --+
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
                       and RFC 9457 for the framework's own refusals       built
    metrics.py         Prometheus text exposition, hand-written; the streamer
                       instances come from a declared list                 built
    deps.py            the internal-token check and the model client seam  built
    sse.py             SSE framing. Pure, hand-written, no new dependency  built
    v1/chat.py         POST /v1/chat, which continues a thread, and
                       GET /v1/chat/runs/{id}                              built
    v1/positions.py    /v1/positions, /v1/accounts and /v1/accounts/all, /v1/pnl,
                       /v1/holdings/{symbol}, /v1/txn, the correction
                       /v1/txn/reverse, and the two account writes         built
    v1/alerts.py       /v1/alerts, one alert's detail, and the ack         built
    v1/reports.py      the archive, one report, and the same report as a
                       file                                                built
    v1/instruments.py  the catalogue, the two vocabularies a form needs,
                       /v1/venues, and the create                          built
    v1/preferences.py  the five preferences by pref_key, the seen write, and a
                       proposal card's two by id                           built
    v1/                the rest of the read-only REST resources          planned
  domain/              pure, zero I/O, import-linter enforced
    pref_annotation.py the [pref:...] marker's body grammar, its seven refusal
                       tokens, and the merge a proposal stores             built
    venues.py          which markets an instrument can be created on, what one
                       inherits from its venue, and the currencies any of them
                       admits                                              built
    accounts.py        the name, kind and currency rules a hand-created account
                       satisfies; the display bound is here and not in the
                       schema                                              built
    threads.py         whether a thread may take another turn: the cap, measured
                       either side of layer 2, and the three refusals        built
    summary.py         what a compaction summary may not carry: no digit, no CJK
                       numeral, no marker -- the strict reading              built
    preferences.py     the five tiers a stored preference renders as,
                       `normalise`, and the three closed vocabularies      built
    money.py           the one Decimal -> string entry point               built
    ticks.py           tick validation, ordering rule, minute-bar
                       accumulator                                         built
    staleness.py       both threshold tables, the four display states, and one
                       age rule the callers parameterise                   built
    types.py           frozen dataclasses: Txn, Position, InstrumentRef,
                       PricePoint                                          built
    ledger.py          `fold_positions` over six kinds, `reversal_pairs` and the
                       nine `fold_effect`s, and the write half -- `check_entry`,
                       `signed_quantity`, `mirror_of`                      built
    valuation.py       value_positions, StalePolicy, coverage_by_cost    partial
                       (current valuation; period P&L is in series.py)
    series.py          unrealised P&L per day and per minute, each holding's
                       contribution, and the three rules performance.py reads
                       under: value_on, rate_on, value_as_of               built
    performance.py     the period arithmetic a report is made of; the
                       denominator is capital at work, and a transfer is a flow
                       rather than a result                                 built
    report_period.py   which week or month a report is about, and when one has
                       closed. Bounds are Gregorian                        built
    risk_model.py      EWMA volatility, the anomaly score, the portfolio block.
                       The only float zone                               partial
                       (no GARCH, no drawdown, two metrics unimplemented)
    alert_engine.py    the alert state machine, and the sign convention a
                       comparator is normalised into                       built
    market_clock.py    sessions and the trading day, resolved from a captured
                       calendar                                          partial
                       (`previous_trading_day` unwritten and unneeded)
    calendar_data.py   the capture itself: generated, literal, stdlib-only,
                       refusing past its `valid_through`                   built
    numeric_verify.py  L1-L3 against the transcript, the four marker kinds,
                       `verify_within`, and the product boundary           built
    zh_numerals.py     Chinese numeral vocabulary, for reading model
                       prose                                               built
  services/            all I/O lives here
    streamer.py        streamer entrypoint, one process per feed; the instance
                       is derived from STREAM_SOURCE                       built
    worker.py          worker entrypoint                                   built
    _runloop.py        composable supervised loops                         built
    ingest_stream.py   tick -> Redis + minute bar                          built
    stream_sources.py  replay / null sources + the QuoteProvider adapter   built
    jobs/registry.py   handler + Pydantic payload model per job kind       built
    jobs/runner.py     dequeue, revalidate, split failures three ways, back
                       off                                                 built
    jobs/scheduler.py  stateless bucket functions                          built
    jobs/handlers/     ensure_partitions, evaluate_alerts, send_outbox,
                       enrich_alert_narrative, agent_report, report_narrative,
                       expire_stale_proposals, backfill_instrument, daily_bars,
                       daily_fx, compute_portfolio_metric,
                       evaluate_trend_alerts                             partial
    partitions.py      the I/O half: create the months a write needs, report
                       DEFAULT                                             built
    alerts.py          load, evaluate, persist, queue the mail -- on two
                       rhythms, and the daily one is its own function      built
    outbox.py          transactional outbox sender, the only SMTP caller   built
    market.py          quote + alert-status DTOs with the as_of envelope, and
                       the shared four-tier price read                     built
    preferences.py     the proposal path, the frozen thread snapshot, and the
                       three /settings operations                          built
    instruments.py     creating an instrument the seed never had: three gates at
                       the write door, and the backfill enqueue            built
    accounts.py        creating and closing one; the case-insensitive half of
                       uniqueness, and the last open account refused        built
    ledger.py          the write path, the correction path, and the catalogue a
                       form is drawn from; owns only what needs I/O        built
    chat.py            one answer DTO, serialized by the stream and by the
                       run-fetch endpoint                                  built
    agent_runs.py      the TurnStore Protocol over Postgres                built
    ingest_poll.py     daily bars + FX, scoped by instrument_alias       partial
                       (three sources that each own their instruments, not a
                       fallback chain)
    portfolio.py       six of Block 03's seven reads                     partial
                       (`get_bars` is the seventh and has no reader)
    report.py          build_facts (which also freezes the preference snapshot,
                       read back by _focus_of), render_facts, facts_csv,
                       mail_payload, and the archive's three reads         built
  providers/           the one abstraction point: Finnhub, Binance, Alpaca,
                       Frankfurter. No AkShare                           partial
                       (no BarProvider protocol)
    base.py            QuoteProvider protocol, ProviderQuote, stream_quotes,
                       ProviderBar, get_json                               built
    binance.py         combined-stream trade decoder, carries a trade id   built
    finnhub.py         trade decoder, no sequence number, 50-symbol cap    built
    binance_rest.py    daily klines, keyless, paged with two guards        built
    alpaca.py          US equity dailies on the consolidated tape, both
                       adjustment series from one call                     built
    frankfurter.py     daily FX rates, queried with the foreign currency as base
                       so nothing is inverted                              built
  agent/
    core.py            run_turn: the tool loop. Imports no driver, no
                       database                                            built
    budget.py          five limits, list-price cost accounting, pure       built
    context.py         the nine prompt segments, the cache breakpoint, the two
                       channels segment [5] renders for, and the two markers
                       for_provider strips -- _volatile and THIS_TURN      built
    llm/base.py        the LLMClient seam: one protocol, narrow on
                       purpose                                             built
    llm/replay.py      replay regime A -- recorded responses, no model     built
    llm/gemini.py      Gemini over the Interactions API                    built
    llm/deepseek.py    DeepSeek over chat-completions; stateless between
                       rounds                                              built
    llm/ollama.py      a Qwen on this machine: no key, no price, and the one
                       provider whose context window is ours to set        built
    llm/factory.py     which provider answers, the chain check, and
                       MODEL_SAFE_USER                                     built
    tools/registry.py  registration, sorted definitions, the 32KB cap      built
    tools/__init__.py  TOOL_NAMES and RESULT_FIELDS, exported for one reader
                       that is not this package: the skill gate            built
    tools/impl.py      the tools themselves, and default_registry which
                       assembles them; six so far                        partial
    verification.py    numeric_verify adapted to the loop's hook           built
    prompts.py         all four prompts, three `prompt_version` namespaces
                       and `summary@`, which is not one of them              built
    compaction.py      layer 1, tool-result clearing, and the threshold a
                       client with its own ceiling narrows. Pure           built
    summarize.py       layer 2, the reversible summary, the hook that composes
                       the two -- layer 1 first, always -- and the boundary that
                       is a mark rather than a parity                        built
    results.py         the ResultSource seam context_retrieve reads through:
                       two scopes, `t{seq}` and `m{seq}`, and one parser        built
    skills/            the loader, VERSION, and two of the four skills; under
                       app/ because the Dockerfile copies app/           partial
                       (tier 3 refused by the design; two skills blocked)
  store/               Postgres and Redis access
    db.py              psycopg3 async pool                                 built
    redis.py           Redis client lifecycle                              built
    jobs.py            enqueue / dequeue / mark / reap / depth, and
                       earliest_done_at                                    built
    lastprice.py       Lua compare-and-set, put / get                      built
    bars.py            minute-bar upsert, reference-price reads, last_close, and
                       daily_bar                                           built
    instruments.py     id -> exchange, provider symbol -> id, by_ids,
                       active_instruments, and the writers insert_instrument,
                       insert_alias, alias_count                           built
    ledger.py          txns_for, txns_by_account, accounts_for,
                       entries_for_instrument, first_trade_date, insert_txn,
                       txn_for_reversal, and the account writes plus the two
                       reads that are not interchangeable                  built
    fx.py              upsert_rates, latest, on_date                       built
    portfolio_metric.py
                       upsert_metrics, and three reads that are not
                       interchangeable: on_date, latest, on_or_before      built
    alerts.py          rule fan-out, compare-and-set state upsert, event append,
                       the rule-first reads, events_between                built
    outbox.py          enqueue / claim / mark, the dedup key, and the
                       compare-and-set that merges a narrative             built
    partitions.py      pure DDL builders, shared with migration 003        built
    agent_runs.py      open a run, append tool calls, settle it            built
    report.py          freeze, read back, append a narrative version, publish.
                       Both write-once rules live here                     built
    conversations.py   conversation + message, reading one run back,
                       user_message_quoting, the four reads a second turn
                       needs -- thread_for, next_seq, history_for, touch -- and
                       the two layer 3 reads a `m` ref resolves through     built
    users.py           base_currency, timezone and email                   built
    preferences.py     the active read, the startup defaults, seen_at,
                       set_from_form, and the proposal statements          built
  health/              heartbeat, readiness, exec probe, stream status. Keys are
                       hb:{role}[:{instance}] and stream:status:{instance};
                       stream_status is the naming authority               built
  logging_setup.py     JSON logs; renames keys that collide with
                       LogRecord                                           built
  tracing.py           W3C traceparent, propagated into job payloads       built
  settings.py          fail loud at startup and name the missing variable;
                       public_base_url, empty meaning derive it from
                       web_ui_port                                         built

migrations/versions/   001-028: 26 tables, 5 DOMAIN types, partitions, the seed,
                       the account dimension, the trend rule at version 2, one
                       correction per row, and what a thread was opened under
                                                                           built
schemas/               alert_rule.v1.json                                partial
                       (one of four types consumed)
scripts/               eight gates + check_all.py, and nine developer tools
                       that are deliberately not gates                     built
  backup_db.py         pg_dump outside the volume it backs up, and verified every
                       time -- the ledger is the one dataset nothing refetches
                                                                           built
  backfill_reports.py  the periods that closed before this system existed; sends
                       no mail on any path                                 built
  measure_layout.py    drives the local Chrome over CDP; not a gate, because it
                       needs a browser and a stack                         built
  check_doc_links.py   every internal markdown link resolves; the one gate over
                       these documents                                     built
  check_message_catalogues.py
                       the one gate over frontend/messages/, which the ASCII
                       gate does not scan                                  built
  capture_*_fixture.py developer tools; they make network calls, so they are
                       never gates                                         built
evals/                 Regime 3 mode A, at the repo root; an import-linter
                       contract keeps the dependency one-way             partial
  cases.py             the case format, and a loader that refuses an unknown
                       assertion key rather than defaulting                built
  harness.py           the world, the pinned clock, the turn, and check, which
                       returns failures as sentences                       built
  world/               one world today; JSONL, written in through the same store
                       functions the poller uses                           built
  traces/              llm_trace-shaped recordings, ensure_ascii           built
  tasks/v1/            the cases                                         partial
                       (three of the design's thirty)
tests/
  unit/                zero I/O, the bulk of the suite                     built
  contract/            contracts + fixture replay; needs Postgres and
                       Redis                                               built
  eval/                the Regime 3 runner and its own tests; its own tier, its
                       own check_all row, its own CI job                   built
  e2e/                 the acceptance, against the running stack; opt-in   built
  ordering_cases.py    one table driving both the Python and the Lua
                       implementation                                      built
fixtures/ticks/        hand-written ticks for offline replay; ten
                       instruments                                         built
fixtures/portfolio/    the simulated demo ledger, loaded by a script       built
fixtures/providers/    frames captured from the live endpoints, plus the local
                       model's -- including the silent truncation        partial
frontend/
  styles/tokens.css    every colour in both modes, the radii, the two fonts,
                       --cat-1..8 and --grid. The one file a hex may appear
                       in                                                  built
  app/globals.css      the dark: variant and the six shared utilities      built
  app/fonts.ts         IBM Plex Sans and Mono through next/font/local      built
  app/actions.ts       the theme and locale cookie writers, the three form posts,
                       the correction, and the closure                     built
  app/layout.tsx       the top bar, and the tri-state data-theme
                       attribute                                           built
  app/page.tsx         the portfolio overview: KPIs and both banners. No
                       holdings table                                      built
  app/holdings/        the full position list: five renderings, URL-held sort
                       and filter, cards below 768, and both forms         built
  app/holdings/[symbol]/
                       one holding: the facts, the always-present method note,
                       and the ledger                                    partial
                       (no price chart -- no endpoint serves one)
  app/chat/            the chat surface: a stack of question-and-answer
                       cards, newest first                                 built
  app/reports/         the archive, one report, and a printable view sharing
                       ReportBody with it                                  built
  app/settings/        the five preference cards, and any pending proposal above
                       them                                                built
  app/api/health/      BFF health route                                    built
  app/api/chat/        the SSE pipe; a read needs no BFF route, and this is not
                       a read                                              built
  app/api/reports/     the CSV pipe; the second and last BFF route         built
  components/primitives/
                       Button, Chip, SegmentedControl, StatusToken, Card -- the
                       closed token set is a union type                    built
  components/board/    the two display rules in all five renderings,
                       AsOfEnvelope, three forms each beside its own outcome,
                       ReverseButton, and AccountList                      built
  components/alerts/   the eight chip treatments, the rule list, the detail
                       panel, the ack form, one client island              built
  components/chat/     the card, the answer, the progress trail, the
                       client                                             built
  components/shell/    section 7's three-column frame at all four widths   built
  components/reports/  the figures as description lists, and what this report
                       does not say, grouped by cause                      built
  components/settings/ the card, the provenance line, the three controls, and
                       ProposalCard                                        built
  lib/money.ts         the only place allowed a JS number, and the whole of a
                       chart's geometry                                    built
  lib/board.ts         which of the five renderings a row gets, what each cell
                       holds, the comparator, asOfMix                      built
  lib/theme.ts         the palette cookie, tri-state: null means follow the
                       system                                              built
  lib/prefs.ts         the two preference cycles, pure so they are
                       testable                                            built
  lib/progress.ts      a turn's events as section 9's three fixed steps    built
  lib/chat-stack.ts    what a card is, what to say about it, where a thread
                       ends, and the stored shape one session survives a
                       reload in                                          built
  lib/table-widths.ts  the holdings column budget: measured ch allowances, the
                       symbol floor, both thresholds                       built
  lib/*-view.ts        every decision a page makes, moved out of JSX so it can
                       be tested at all: alerts-view, holdings-view,
                       holding-view, pnl-view, reports-view, settings-view,
                       proposals-view, txn-form, instrument-form,
                       reverse-form, account-form                          built
  lib/server/*.ts      the reads and the writes each page issues: portfolio,
                       alerts, holding, reports, preferences, ledger,
                       instruments, accounts                               built
```

## 5. The sixteen components

One line of responsibility each.

| Component | Responsibility | Status |
|---|---|---|
| `market_clock` | Sole owner of trading-day and session logic; supports multiple sessions per day (A-share and HK lunch breaks) | partial (sessions, a day's bounds, continuity, counting and last-settled, all resolved from the capture. `previous_trading_day` is unwritten and `sessions_between` answers it. `trading_day_of` and `last_settled_session` are two rules and must not be merged) |
| `providers/*` | Adapt each external feed to one internal shape; the only abstraction point in the codebase | partial (two websocket feeds, running at once in separate processes since Unit 35, and three REST sources; still no BarProvider protocol. The venue -> sources map is `domain/venues`) |
| `ingest_stream` | WebSocket ticks to last price and minute bars | built (two concurrent instances, and its correctness rests on one feed per instrument -- a property of `instrument_alias`, asserted by `tests/contract/test_instrument_aliases.py` rather than trusted) |
| `ingest_poll` | REST polling with an explicit fallback chain | partial (crypto dailies, US equity dailies in both adjustments, and FX; three sources that each own their instruments is not a fallback chain) |
| `ledger` | Fold transactions into positions; average-cost method | partial (six of seven `txn` kinds; only `fee` raises. `transfer_in` is arithmetically a `buy` and `transfer_out` is a `sell` **minus the realized line** -- changing brokers is not a disposal -- and both need a price the schema does not require. A **matched** correction does not raise either: `reversal_pairs` removes the pair, retroactively at every `as_of`, and an unmatched one keeps the refusal. The form's vocabulary is `ENTERABLE_KINDS` = `FOLDABLE_KINDS` = `REVERSIBLE_KINDS`, not the column's CHECK, and `_MIRROR_KIND` is what `mirror_of` guards on because that alias widens itself. Chains and a second correction of one row are refused, not resolved) |
| `valuation` | Value positions, period P&L, FX conversion at historical rates | partial (current valuation with an explicit refusal where no rate exists, and period P&L in `domain/series.py`, each day converted at that day's rate. Realized P&L at each transaction's own rate remains) |
| `risk_model` | Volatility, drawdown, anomaly scoring. Three components, zero prediction | partial (EWMA volatility, the anomaly score, and six of eight portfolio metrics, persisted daily. No GARCH and no drawdown; `beta_vs_benchmark` and `benchmark_sigma_percentile` are unconditional refusals whose data has existed since Unit 34) |
| `alert_engine` | The alert state machine, its rule evaluation, and what this build can evaluate at all | partial (the machine is complete and `ACKED` has a producer; one of four rule types is evaluated, on two of its four references, and `capability` says which of three reasons refuses the rest) |
| `outbox` | Transactional outbox; exactly-once-observable notification | built (two channels and two windows, sized independently. A narrative arriving after its mail is dropped and logged rather than forced -- the design's one otherwise-silent failure mode) |
| `report` | Deterministic facts plus regenerable narrative | partial (facts, narrative, surface, delivery, preferences and backfill all built; five facts carry a reason token because this build has no producer for them. Block 07 section 2 is closed) |
| `agent_tools` | Validate, call, serialize. No calculation | partial (four tools over data that exists, plus `context_retrieve` and `load_skill`, the two written-down exceptions to the result envelope -- and since Unit 49 `context_retrieve` answers in **two** shapes, because a `t` ref returns data and an `m` ref returns what somebody said. `get_instrument_history`, `get_news`, `get_user_preferences` and `search_instruments` remain) |
| `agent_runtime` | Tool loop, budget, context assembly, compaction, replay, and the nine prompt segments | partial (loop, budget, context, replay regime A, verification, run persistence, all three compaction layers, three-tier skill loading with tier 3 refused by the design, and **three** provider clients behind one unchanged seam, chosen per `trigger` -- two hosted and, since Unit 48, a local Qwen through Ollama, which has no key, no price and a context window this side has to set. Segment [8] has a producer since Unit 45, so a thread takes more than one turn; layer 2 replaces the earlier ones since Unit 47, billed to the same run and refused outright if the summary carries a number, and **all** of layer 3 since Unit 49 -- `context_retrieve` names a `message` row by `m{seq}`, so the summary block lists what it replaced instead of warning the model off. Unit 49 also found layer 2 reachable only at a turn's *first* checkpoint, which is the one that does not fire in production. What is absent is **persistence** -- the summary lives for one turn, so a long thread is compressible rather than cheap) |
| `numeric_verify` | Check every number in model output against the tool transcript | partial (L1-L3, the tolerance model, a `channel` on the boundary finding, and both halves of the failure path; L4's async judge waits on Block 08. Two entry points, and `verify_within` is stricter than `verify` rather than a reuse of it) |
| `evals` | Frozen, versioned evaluation across three regimes | partial (Regime 3 mode A built: a frozen world, a loader that refuses an unknown assertion key, three golden cases and seven tests about the harness itself. Regime 1 is mostly built under other names. Regime 2 is blocked on the `arch` decision rather than on work; mode B, the rubric judge and the release pipeline are unbuilt) |
| `web_api` | REST plus chat SSE; runs no scheduled work | partial (fourteen read-only resources and ten writes -- the correction, and the account create and close. Watchlist and rule creation remain. There is still no edit and no delete on `txn`, and there will not be: on an append-only table a correction is a row. `account` is **not** append-only, which is why closing one is an `UPDATE` and why the two tables answer that question differently) |
| `ui` | The pages, the two display rules, bilingual copy | partial (seven routes, and `/holdings`' disclosure now holds three forms -- the account one being the only panel that also *lists*, because a closed account has to stay visible somewhere -- every page either of the project's two six-page lists names, and those two lists are different sets -- all inside section 7's three-column shell, with both display rules exercised in all five renderings and no client JavaScript outside the named islands. Chat is a stack of question-and-answer cards since Unit 46, shaped as the persisted form a list endpoint would serve and surviving a reload with the thread it continues -- so the model no longer remembers more than the reader can see. Absent: the rail's status block, alert rule creation and deletion, watchlist tier management, and chat history beyond the session, each blocked on an endpoint or a decision) |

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

And the aggregate of many freshnesses is **the weakest of them, always**. A
figure computed from several prices carries the oldest of those prices as its
`as_of`, never the newest and never `now()`, or one live quote vouches for four
settled closes. That rule is what makes an envelope trustworthy and it is also
what makes it look broken: with crypto live and US equities at yesterday's
close, the correct envelope sits on yesterday every night. So a page showing one
says **which** claim it is making -- the oldest of a named set, and where the
other end of that set is -- rather than quietly presenting a minimum as a fact
about everything. The distinction is carried by structure, never by hue, because
hue is the direction of money.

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
  reversing records; never `UPDATE` or `DELETE`. On `txn` that is now a product
  feature rather than only a convention, and the rule the fold applies is
  **removal in pairs**: the correcting row and the row it names are both dropped
  and neither one's arithmetic is read, retroactively at every `as_of`, because a
  transaction entered by mistake did not happen on any date. What is *not*
  resolved is ambiguity -- a chain of corrections, or two rows correcting one --
  because both have a plausible net answer that is wrong, and a wrong number with
  a `frozenset` behind it is worse than a refusal.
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
  column. One `X-Trace-Id` must grep out the full chain across every process.
- **Errors are RFC 9457 `application/problem+json`.**

### LLM boundary

- **The LLM never computes a number.** Every figure is produced by `domain/`,
  returned through a tool, and read by the model.
- **Tools contain no calculation logic.** The single recorded exception is
  `context_retrieve`, which reads the `agent_tool_call` table and, since Unit 49,
  the `message` table. Two scopes, one grammar: `t3` is the third tool call of this
  turn and `m7` the seventh message of this conversation, and both are authorized
  structurally rather than by a check -- an ordinal means nothing outside the scope
  the source was constructed against, so a ref the model invents can only miss
  inside the reader's own data. **A retrieved message is context and never
  evidence.** It comes back as prose with `is_evidence: false`, and that flag is
  honest rather than aspirational: `numeric_verify.harvest` admits a leaf only when
  the whole leaf parses as a number, so a price inside a sentence is not
  whitelisted by being retrieved and re-quoting it still fails verification. Two
  modules agreeing, neither naming the other, which is why it is asserted in both
  directions.
- **Skill directories contain no `scripts/`.** A skill shipping its own script
  would bypass the tool layer and `numeric_verify` entirely. That rule was written
  into `scripts/check_skills.py` before Block 05 existed and was first *watched
  firing* in Unit 31 -- there had been no skills to fire it on, which is the same
  shape as a defence with no test.
- **A skill restates no rule the prompt already carries.** The annotation grammar
  and the calc operator list live in the system prompt, and the operator list is
  built from `CALC_OPERATORS` so it cannot drift from the evaluator. A copy in a
  skill can, and a second copy of an instruction is a conflict the model has to
  adjudicate before it starts work. What a skill carries is the part nothing else
  says: `number-citation` is only about the digits that are **not** quantities,
  whose enforcing counterpart is `numeric_verify.mask_non_financial`.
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
  time. Since Unit 49 layer 3 *reads* it, which is not the same permission: the
  read is scoped by conversation **and** by user, because a message ref arrives
  from model output rather than from a URL.
- **Summaries never restate specific numbers**, or they become permanent "facts"
  with no `as_of`. Unit 47 gave that line its enforcer, and the enforcer is
  deliberately stricter than the one over answers: `domain/summary.defects_in`
  refuses **any** digit, any Chinese numeral and any bracketed marker, reading
  `extract_numbers` with `mask=False`. The masking that protects an answer --
  `mask_non_financial`, which exists so a correct sentence is never withheld over a
  timestamp -- is a hole in a summary, because a summary has no transcript to be
  checked against and every number in one is unsourced by construction. A marker is
  refused for a sharper reason than being noise: history returns to the prompt raw,
  so a copied `[t1:...]` does not dangle in the next turn, it resolves to that
  turn's first tool call. A summary that breaks the rule is **refused, never
  edited** -- one repair attempt, then the compaction pass reports no progress.
- **Within one thread the tool list, the skill index and the preference snapshot are frozen** --
  prefix cache reuse, and zero instruction conflict. Unit 45 gave the first two an
  enforcer, which they had never needed: a thread could not outlive a request, so there
  was no second turn for a moved toolset to be observed by. `conversation` records what
  a thread was opened under and `domain/threads.resumable` **refuses** a later turn if
  either has moved -- Block 04's own reading of the rule, since a running process cannot
  hold an older registry. A NULL recorded version refuses rather than matching, because
  every row written before migration 028 has one. Freezing them is necessary
  and not sufficient: the provider renders `tools` ahead of `system` and
  `messages`, so tool definitions sit at the very front of the cached prefix and
  are emitted in sorted order. A registry iterating a dict in insertion order
  would change the prefix between two processes that registered the same tools in
  a different sequence -- a cache miss with nothing in the diff to explain it.
- **Holdings never go into a prompt**; they are reachable only through a tool.
  Two reasons: cache stability and correctness.
- A preference with `source='default'` and `seen_at IS NULL` **must not be called
  a user preference.** Enforced since Unit 30a by `domain/preferences.ATTRIBUTABLE`,
  a closed set over five tiers, rather than by asking the prompt to remember it --
  and the prompt carries one instruction saying what to do instead, because naming
  the tier is not the same as declining to answer from it. A `proposed` preference
  enters no prompt at all: that is an exclusion in `store/preferences.active_for`'s
  `WHERE` clause, and `tier_of` raises if one ever reaches it. Unit 30b gave the two
  default tiers their producer -- `seen_at` is written by a card being rendered --
  and `/settings` displays the same verdict the prompt is built from, because both
  read `tier_of` over `active_for` rather than each deciding for itself. Unit 30d-1
  gave `proposed` its producer, and the rule that makes a model-written row safe is not
  the status: it is that the **quote must be verbatim in a `user` message of that
  conversation** or nothing is written at all. A preference the model believes it heard,
  evidenced by a sentence the user never wrote, is the same class of failure as a
  fabricated number -- and it is checked the same way, against the material the model
  was given rather than against its confidence.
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
  Since Unit 47 there is a fifth, `SUMMARIZER_VERSION` (`summary@`), and it is
  deliberately not a `prompt_version` namespace: rewording the summarizer does not
  invalidate a chat evaluation and rewording chat does not make an old summary
  wrong. It has no column yet -- `conversation.summarizer_version` is where it goes
  when a summary is first persisted -- so today it is logged with the pass.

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

**A driver nobody asked for cannot hard-code its user, so it checks it.** Every
driver up to Unit 28 read a user id off a request and pinned it to `DEMO_USER = 1`,
which made this rule structural. `enrich_alert_narrative` reads it off the alert
that fired, and a notification body -- a symbol, a price, a drawdown -- is a
portfolio described just as much as a tool result is. That turned a guarantee into
a parameter, safe only for as long as there is one real user, and safe in a way
nothing in this file or any test would have noticed changing. So the parameter is
refused: `llm/factory.MODEL_SAFE_USER` is the one id whose data may reach a model,
checked before the client is built, and it sits beside `TRIGGER_PROVIDERS` because
every driver must import that module to obtain a client at all. It is the single
line to relax when a provider commits in writing not to train on its inputs.
`enrich_alert_narrative.ENRICHMENT_USER` is an alias of it, kept because this
paragraph and its section 8 row both name that symbol in prose and no gate would
catch either going stale.

Unit 29b made the rule matter more than it did. A report's figures table is not a
portfolio *described*; it **is** the portfolio -- opening and closing value,
external flows, every holding's weight and period return, what opened and what
closed -- and it is sent as the model's entire user message. So `report_narrative`
refuses ahead of `build_client` for the same reason, and the test guarding it
asserts an **absence**: no `agent_run` row, because a run opened is data prepared
to be sent.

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

Unit 48 added the first provider whose answer is **yes**, and it is yes
structurally rather than contractually: a Qwen running under a local Ollama never
leaves the machine, so there is no commitment to obtain and nobody to obtain it
from. That does not by itself move `MODEL_SAFE_USER`. Relaxing the one constant
that decides whose data may reach a model is a decision to take on its own, with
its own review, rather than something that arrives attached to a client -- and
today it would change nothing, because every driver already runs as the seeded
user.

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
| 05 | Three-tier skill loading, four skills, versioning and tests (tiers 1 and 2 and two of the skills built in Unit 31; tier 3 refused by the design itself) |
| 06 | Six pages, chart libraries, the SSE contract, the two display rules |
| 07 | Facts schema, trend alerts, preference writes |
| 08 | Three evaluation regimes, dual-mode replay, layered CI, release (Regime 3 mode A built in Unit 32a; Regime 2 blocked on the `arch` decision; mode B, the judge, the CI layering and the release pipeline unbuilt) |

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

Execution is broken into review-gated units, Unit 1 through Unit 49, and every
one of them is `done`. What each built, the defects it found and what it
deliberately did not build is [units.md](docs/technical/units.md), one section per unit and
**newest first**: the reverse of the order they were done in, so the most recent
is the one a reader meets without scrolling. Its index is the whole list,
including the ten early units that predate the file and have no section. It is deliberately not
imported by `CLAUDE.md` -- a finished unit's findings are read when they are
relevant, not held resident. The titles used to be repeated here as well, which
bought a second copy to keep in step and nothing else.

Unit 38's own record deferred "auto-refresh" to a Unit 39 that does not exist:
the number was reassigned before either was built, and auto-refresh is owed
without one. What 39 turned out to be instead is the transaction form -- `txn`
had a single writer, a seed script, so "change what I hold" had no answer
anywhere in the product.

**Walking-skeleton acceptance**: replay ticks, trigger three minute-evaluations
by hand, and MailHog receives **exactly one** mail; one `X-Trace-Id` greps out
the complete chain across the running processes; recovery moves the alert to `RESOLVED`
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
- **Two of four rule types are evaluated.** `drawdown_from_ref` on two of its
  four references -- `prev_close` and `day_open`, and as of Unit 26a-2 both are
  read on any venue the captured calendar covers, rather than `day_open` being
  refused wherever the day had sessions. And, since Unit 27, `metric_threshold`
  on six of its eight metrics, on a **daily** rhythm with its own job chain; the
  other two need a benchmark **evaluator**; the series they read exists since Unit
  34, which aliased `SPY` and backfilled it.

  Everything unimplemented is recognised and skipped with a log line rather than
  silently ignored, and the skip is decided before any read: capability does not
  depend on data, and a rule that came back `unsupported` or `INSUFFICIENT_DATA`
  depending on whether a price happened to be in Redis would send an operator to
  fix a feed that was never the problem.

  The daily path has its own acceptance and it is deliberately **two** tests
  rather than one. A minute bucket arrives inside a three-minute run, so the
  existing acceptance can refuse to enqueue anything and wait for the scheduler --
  the scheduler deciding to run is one of the seams. A daily bucket does not, so
  `tests/e2e/test_trend_delivery.py` splits the claim: one test that the scheduler
  produces both kinds *and stamps them with a trading day*, and one that drives
  the two handlers directly through firing, exactly one mail, and the ack. Neither
  half alone is the acceptance, and saying which is which is the point.
- **"Across every process" is really across two.** `web-api` and `web-ui` are
  not on the alert path, and ticks carry no trace of their own -- the chain runs
  from the evaluation job through the transition to the mail.

What is deferred, and why, is [README.md](README.md)'s "What is not built
yet" -- one list rather than three, because three drift. Two deferrals that
used to be argued here are settled and their reasoning is in
[units.md](docs/technical/units.md):
`market_clock` (Unit 26a, where the +198MB the library would have cost is
measured) and Alpaca (Unit 19).

## 8. Cross-block dependencies

Changes that require checking somewhere else. This table exists because drift
has already happened once (Block 07 added five jobs and failed to register them
in the Block 01 job list).

It is an index and it carries no argument. Each row names the change that
triggers a check and the symbols and paths to visit; the `why` link goes to that
row's own section in [dependencies.md](docs/technical/dependencies.md) -- the defect
that made
the row necessary, and what collapsing the distinction costs. A row that states
its whole check in one line carries no link, because there is nothing further to
say. A row that starts explaining itself here has outgrown the index and wants a
section instead.

| Change | Also check | Why |
|---|---|---|
| `alert_rule` schema | The `evaluate_alerts` job; the alerts page; `services/alerts._rule_from_spec`, which maps each type's threshold and hysteresis field names onto the engine's one pair | -- |
| **A second writer on `alert_state`** | `store/alerts.upsert_state` -- pass `expect` and act on the return; the `continue` must skip the `alert_event` append and the `outbox` insert too | [why](docs/technical/dependencies.md#a-second-writer-on-alert_state) |
| **A rule type, a reference, or anything that changes what can be evaluated** | `domain/alert_engine.capability` and `evaluability`, and the closed **six**; `EVALUATED_RULE_TYPES`, `EVALUATED_REFERENCES`, `EVALUATED_METRICS`; `CALENDAR_VERDICTS` against every `market_clock` coverage token; `services/alerts._SKIP_MESSAGES`; copy in both catalogues. Deliberately **not** `store/alerts.MINUTE_RULE_TYPES` | [why](docs/technical/dependencies.md#a-rule-type-a-reference-or-anything-that-changes-what-can-be-evaluated) |
| **A chip, a state, or any other thing `/alerts` renders** | `frontend/lib/alerts-view.CHIP_TREATMENTS` as a value, and `frontend/tests/alerts-view.test.ts`; glyphs live in `frontend/messages/` | [why](docs/technical/dependencies.md#a-chip-a-state-or-any-other-thing-alerts-renders) |
| **A client island on a server-rendered page** | Pass `messages`, never a `Translate` function; a server component may import a *component* from a client module and nothing else. Shared values go in `lib/` | [why](docs/technical/dependencies.md#a-client-island-on-a-server-rendered-page) |
| **A live figure on a page that otherwise ships no client JavaScript** | Decide it knowingly; the island owns the clock and nothing else. The arithmetic takes `now` in `lib/alerts-view.ts`; instant parsing is `money.secondsUntil` / `secondsSince` | [why](docs/technical/dependencies.md#a-live-figure-on-a-page-that-otherwise-ships-no-client-javascript) |
| **A write on this API, or a form in the frontend** | A server action in `app/actions.ts`, not a second BFF route; idempotency belongs in `domain/`; verify by posting the form's own action id with **no** `Next-Action` header; the redirect carries the scope | [why](docs/technical/dependencies.md#a-write-on-this-api-or-a-form-in-the-frontend) |
| **A transaction somebody typed in** | `domain/ledger.check_entry` and `signed_quantity` -- whose negation is keyed on **`sign_out`'s two kinds** and not on `sell` alone. The form's vocabulary is `ENTERABLE_KINDS` (= `FOLDABLE_KINDS`) and **not** `txn.kind`'s CHECK. `price` means four different things across six kinds and `txn-form.priceLabelKey` is the only defence; the note under the fields is `kindNoteKey`, in `lib/` because it is a branch per kind. `currency` comes off the instrument and is not a field. `insert_txn` returns the id or **None** and the caller acts on it. `external_id` is generated when the form is **rendered**. Every amount and both ids cross the wire as **strings**. A split writes one row for one account | [why](docs/technical/dependencies.md#a-transaction-somebody-typed-in) |
| **A transaction somebody corrected** | `domain/ledger.reversal_pairs` -- the pair is removed and the removal is **retroactive**, so it runs **before** `_in_scope`. `fold_effect` takes the `pairing` and cannot default it; `FOLD_EFFECTS` is **eight** and `stops_the_fold` is now false for `reversal`, true for `unmatched_reversal`. A chain and a second correction of one row are **refused**, not netted -- plus migration 027's partial unique index. `daily_flows` and `intraday_series` read rows without folding, so each pairs **per account** and never over the window. `trade_date` is the **target's**, because every windowed read filters it in SQL. `external_id` is `reverse:{id}`. `mirror_of` derives every field and the body is one id. `REVERSE_OUTCOMES` is its own closed set | [why](docs/technical/dependencies.md#a-transaction-somebody-corrected) |
| **An account somebody created or closed** | `domain/accounts.check_account` and `normalise_name`; `types.ACCOUNT_KINDS` mirrors migration 020's CHECK and has **no** narrower enterable subset. `NAME_MAX` is a **display** bound, not the schema's. Uniqueness is **two** rules -- the constraint is case-sensitive and the service adds `casefold()`; deliberately **not** a migration, unlike Unit 42's. Two closed sets, `CREATE_OUTCOMES` and `DEACTIVATE_OUTCOMES`, sharing nothing. Closing is a **read then a write**: one `UPDATE` returns zero rows for three situations. The **last open account is refused**. `accounts_for` filters `is_active` and `all_accounts` must not; `txns_by_account` never does. A new entry into a closed account is refused and a **correction is not**. An outcome parameter must not be named `account` | [why](docs/technical/dependencies.md#an-account-somebody-created-or-closed) |
| **An instrument somebody added** | `domain/venues.VENUES`, narrower than **both** staleness tables and than `calendar_data.VALID_THROUGH`. Three gates at the write door: the venue; the feed's symbol cap, counted with the *same* `is_active` filter `aliases_for` uses; and one tick feed per instrument, a **second** check beside `test_instrument_aliases`. Aliases are **derived** from the venue and the body has no `src`. Currency is a closed set per venue. `AliasConflict` **raises**, so the transaction rolls back. No `watchlist` row, ever. `backfill_instrument` is enqueued in the create's own transaction, `trading_day` NULL, keyed on the instrument, and **not** on `already_exists` | [why](docs/technical/dependencies.md#an-instrument-somebody-added) |
| **An alert's identity, in a URL or anywhere else** | The (rule, instrument) **pair**, never a surrogate id; `frontend/lib/alerts-view.parseSelection`; `events_for` matches the NULL instrument with `IS NOT DISTINCT FROM` | [why](docs/technical/dependencies.md#an-alerts-identity-in-a-url-or-anywhere-else) |
| **Which rules a user has, and what state they are in** | One producer: `services/alerts.get_alerts` is rule-first and `services/market.get_alert_status` narrows it. Changing the tool's shape bumps `TOOLSET_VERSION` | [why](docs/technical/dependencies.md#which-rules-a-user-has-and-what-state-they-are-in) |
| **A count or a duration a renderer prints** | Absence and zero are different claims and JSX loses one of them: `fired_today` is nullable and never `0`. `firedTodayLabel` and `subjectKey` own the choice; a frozen sentence ships with `last_reason_at` | [why](docs/technical/dependencies.md#a-count-or-a-duration-a-renderer-prints) |
| **A facts field, or anything that changes what a report can state** | `services/report.FACTS_VERSION` and `FACT_UNAVAILABLE_KINDS`, **composed** from `risk_model.METRIC_UNAVAILABLE_KINDS` and `performance.TWR_UNAVAILABLE_KINDS`; the `FactsV1` TypedDict tree and its recursing key-set test; a message key in **both** catalogues. An optional field is a **minor** bump and must be `NotRequired`; changing or removing one is **major**. `services/report._REASON_TEXT`'s key set must **equal** the token tuple. `missing_bars` holds instrument **symbols**. A field a **preference** decides: only an attributable tier may move it, and the document records which reading shaped it | [why](docs/technical/dependencies.md#a-facts-field-or-anything-that-changes-what-a-report-can-state) |
| **A figure a narrative is allowed to write** | `services/report.render_facts` is the **only** producer of that string, and it has three consumers -- the model's user message, `verify_within`'s whitelist, and the mail body. Render **both** forms of a ratio, and quantize | [why](docs/technical/dependencies.md#a-figure-a-narrative-is-allowed-to-write) |
| **A second writer on `report`** | `store/report.freeze_facts` -- one statement, and the freeze is a `WHERE` clause on its `DO UPDATE`. No CHECK and no trigger. **Act on the returned `wrote`** | [why](docs/technical/dependencies.md#a-second-writer-on-report) |
| **A second narrative for one report** | `store/report.publish` is a compare-and-set on `delivered_narrative_id IS NULL` and status `facts_ready`, and the caller must **act on its return**. `report_narrative` is append-only: regeneration is a new `version` and the delivered pointer does not move. A withheld summary writes no row, which `narrative text NOT NULL` enforces | [why](docs/technical/dependencies.md#a-second-narrative-for-one-report) |
| **A reporting period's bounds, or a new period kind** | `domain/report_period.py`. Bounds are **Gregorian and touch no calendar** -- `period_start` is part of `UNIQUE (user_id, period_kind, period_start)`. `sessions_count` is the only thing here that reads the capture, and `PERIOD_CALENDAR` refuses an unknown base currency | [why](docs/technical/dependencies.md#a-reporting-periods-bounds-or-a-new-period-kind) |
| **Reading `portfolio_metric` from anywhere that is not the evaluator** | Three reads, three callers, none interchangeable: `on_date` (the evaluator's exact day), `latest` (a page's best answer), `on_or_before` (a report's) | [why](docs/technical/dependencies.md#reading-portfolio_metric-from-anywhere-that-is-not-the-evaluator) |
| **`outbox.payload` fields** | `services/outbox.build_message`, and `store/outbox.NARRATIVE_STATUSES` -- the payload is `jsonb` with no CHECK, so that tuple is the only constraint there is. A second writer on a queued row uses `attach_narrative`'s compare-and-set and **acts on the return**: a mail is not editable after it is sent | [why](docs/technical/dependencies.md#outboxpayload-fields) |
| **Anything that enqueues a report mail** | `agent_report`, in the freeze's own transaction and never `report_narrative`. `outbox.REPORT_NARRATIVE_WINDOW`, **not** `NARRATIVE_WINDOW`, sized for one attempt. `alert_event_id` stays NULL, so `tests/e2e/conftest.py` needs its own statement. The dedup key is the period's natural identity, never `report.id`. A backfill enqueues nothing, asserted on an **unscoped** count | [why](docs/technical/dependencies.md#anything-that-enqueues-a-report-mail) |
| **A mail whose optional half may never arrive** | Two channels, two answers: an alert's absence is silent, a report's says so. `services/report.NARRATIVE_FALLBACK` travels in the payload because whoever discovers the failure may be a job that never ran, and the branch must fire on **`pending`** -- the likeliest of the three, and the one nobody set | [why](docs/technical/dependencies.md#a-mail-whose-optional-half-may-never-arrive) |
| Adding an `outbox` channel beyond email | `services/outbox.build_message`, and that channel's own length cap and markup flavour | [why](docs/technical/dependencies.md#adding-an-outbox-channel-beyond-email) |
| `daily_bar` / `adjust_kind` | `risk_model` inputs; the `drawdown-diagnosis` skill; `adjust_kind` as a **required keyword** at every reader; `services/partitions.ensure_months` before any bulk write | [why](docs/technical/dependencies.md#daily_bar--adjust_kind) |
| **A second adjustment series for an instrument** | `domain/types.ADJUST_KINDS`; the two series must be **fetched together**; Alpaca's `back` is total-return, and crypto has no `back` at all | [why](docs/technical/dependencies.md#a-second-adjustment-series-for-an-instrument) |
| **A market-data provider's feed or tier** | Measure the boundary rather than reading it; keep a refusal on the better feed **loud**; capture both the 200 and the 403 in `fixtures/providers/` | [why](docs/technical/dependencies.md#a-market-data-providers-feed-or-tier) |
| **A provider that needs a credential** | `rest_client(headers=...)`, one client per source; `ingest_poll.source_headers` returns `None` and never `{}` | [why](docs/technical/dependencies.md#a-provider-that-needs-a-credential) |
| **A price in the demo ledger** | `tests/contract/test_demo_fixture.py`; every dated amount must be a price that instrument really traded at, read off `daily_bar`; the unverifiable set stays empty | [why](docs/technical/dependencies.md#a-price-in-the-demo-ledger) |
| **An intraday series, or a second one** | `domain/series.intraday_series`: fold the ledger **once**, pick the session from the data, carry sparse minutes forward from the close strictly before it; `gaps()` answers `None` for a day that is not a candidate | [why](docs/technical/dependencies.md#an-intraday-series-or-a-second-one) |
| **A second long-lived process of an existing kind** | `heartbeat.key`'s instance component and `heartbeat.STREAMER`; `stream_status.INSTANCES` / `instance_of` / `status_key`, with the instance in the **key** and never in the record. Derive the identity from the setting that already picks the feed. `_runloop.run` takes the instance **and** validates `role in ROLES`, and it must reach `beat` and not only the caller's own publishing. The probe's argv stays the **kind**. `/metrics` enumerates `settings.declared_streamers` -- **declared, not scanned** -- with the loop **inside** the helpers | [why](docs/technical/dependencies.md#a-second-long-lived-process-of-an-existing-kind) |
| **A minute-bar writer** | `upsert_minute_bars` is a column-wise merge, so one `src` per window -- and the premise is one writer **per instrument**, owned by `instrument_alias` and asserted by `tests/contract/test_instrument_aliases.py`. `scripts/backfill_minute_bars.py` refuses loudly. `tick_count` is the venue's own count | [why](docs/technical/dependencies.md#a-minute-bar-writer) |
| **A series over time** | `domain/series.py`: fold **per account, as of every day**; the closes must be `raw`; a day that cannot be stated produces no point and is counted | [why](docs/technical/dependencies.md#a-series-over-time) |
| **A range, a scope, or any other reason a window is withheld** | `services/portfolio.UNAVAILABLE_KINDS` and `lib/pnl-view.UNAVAILABLE_KINDS`, pinned by `tests/pnl-view.test.ts` against both message catalogues | [why](docs/technical/dependencies.md#a-range-a-scope-or-any-other-reason-a-window-is-withheld) |
| **A read of `txn` for a person rather than for the fold** | `store/ledger.entries_for_instrument` and `LedgerEntry` -- a **second** read, ordered for display, returning every kind and every reversal | [why](docs/technical/dependencies.md#a-read-of-txn-for-a-person-rather-than-for-the-fold) |
| **A refusal about a subject rather than a window** | `services/portfolio.SCOPE_UNAVAILABLE_KINDS`; a **200 with a token**, never a 404; the copy is per-page, so `pnl-view` and `holding-view` read the same tokens and write different sentences | [why](docs/technical/dependencies.md#a-refusal-about-a-subject-rather-than-a-window) |
| **A row that is one tab stop** | One anchor per row named by `holding-view.rowAccessibleName`, `.row-link::after` in `globals.css`, `ROW_STATE_KEYS` for the copy. Measure the containing block, and hit-test a point inside the row | [why](docs/technical/dependencies.md#a-row-that-is-one-tab-stop) |
| **A subject a figure is about** | `parseSymbol` refuses where `parseRange` falls back; `pnlHref` carries every other dimension; the options come from `positions[]`; a per-subject series is the same fold over a smaller ledger | [why](docs/technical/dependencies.md#a-subject-a-figure-is-about) |
| **A chart of any kind** | The geometry lives in `frontend/lib/money.ts` -- `barWidth`, `plotSeries`, `divergingWidth`, `largestMagnitude`. No chart library, and hue only where the value is a direction of money | [why](docs/technical/dependencies.md#a-chart-of-any-kind) |
| **A chart with an axis** | `plotSeries`, and three rules a later change undoes quietly: daily and minute are **two entry points** and never `at ?? day`; `zeroY` decides both the fill's anchor and whether the caller clips, and a fill anchored at the **frame** is a region tint rather than a quantity; and a series whose stamps fail their shape check loses its x **labels** as well as its projection. Text around the chart must not repeat what the axis says. Tick labels are stamps out of the series, never interpolated, and are HTML rather than SVG `<text>`. `--grid` is its own token | [why](docs/technical/dependencies.md#a-chart-with-an-axis) |
| Evaluation rhythm | **Nothing** in the state machine -- it uses timestamps, not counters. But a **rule's own durations** are wall-clock, so an exact multiple of the cadence loses to jitter: `cooldown_minutes: 1440` on a daily rule silently skips a day, and `max_per_trading_day` is already that control | [why](docs/technical/dependencies.md#evaluation-rhythm) |
| Adding or removing a provider | The `instrument_alias.src`, `daily_bar.src` and `minute_bar.src` value sets; the fallback chain; and `domain/types.MARKET_SOURCES`, which is an **allowlist** on purpose | [why](docs/technical/dependencies.md#adding-or-removing-a-provider) |
| **Aliasing one instrument to a second live feed** | Two writers then share a `minute_bar` row, and `src`, `tick_count` and `volume` stop describing one feed. `tests/contract/test_instrument_aliases.test_no_instrument_is_streamed_by_two_feeds`, read from the **seed migrations** and not from the database. `fixtures/ticks/dev.jsonl` covers every instrument both live feeds cover, which is why `streamer-replay` is profiled rather than default | [why](docs/technical/dependencies.md#aliasing-one-instrument-to-a-second-live-feed) |
| **Anything a turn waits on** | The limit has to be enforced where the time is spent, not only between rounds: `core` wraps the model call **and the compaction hook** in `asyncio.timeout(budget.remaining_ms / 1000)`, and a deadline reached mid-request is `budget_exceeded` and never `model_error` | [why](docs/technical/dependencies.md#anything-a-turn-waits-on) |
| **A response the provider cut short** | `Completion.truncated` -- `max_tokens` is `budget_exceeded` and never an answer, its reason names the ceiling, and a fragment's tool calls are **not** invoked. Both clients already normalise onto that one value | [why](docs/technical/dependencies.md#a-response-the-provider-cut-short) |
| **Anything that publishes a turn's prose** | The gate lives in `core._finish`, so every exit passes it, not in the one branch where the model stopped asking for tools. One `_withhold`; the stop reason is **composed, never replaced** | [why](docs/technical/dependencies.md#anything-that-publishes-a-turns-prose) |
| The model or its fallback chain | `budget.PRICING` must hold every entry; `LLMClient.fallbacks` puts the rest of the chain on the seam so `Budget` prices it before the run opens; and whatever the client keeps **per round** has to survive the switch | [why](docs/technical/dependencies.md#the-model-or-its-fallback-chain) |
| **A model call outside a user's own request** | Whose data it sends: `llm/factory.MODEL_SAFE_USER` and `may_reach_model`, refused **before** the client is built, at every driver. Every driver that answers a request pins `DEMO_USER = 1` off it. Also `_append_repair`'s closing sentence and `verify_within`'s `source_name` -- both named a channel the new pipeline does not have | [why](docs/technical/dependencies.md#a-model-call-outside-a-users-own-request) |
| **Adding an LLM provider** | `KNOWN_MODELS` and `DEFAULT_MODELS`, checked against `budget.PRICING` by `tests/unit/test_llm_factory.py`; a `PROVIDERS` entry naming its credential field -- or `settings_field` where there is **no credential**, never an empty `key_field`; its data terms in writing in `.env.example`; the per-round question answered by a **captured pair**; and, for a provider whose **context window is ours to set**, `num_ctx` on every request, a refusal when `prompt_eval_count` reaches it **or when the sum with `eval_count` does**, and a `context_budget` on the seam so `compaction.threshold_for` compacts *before* that refusal can fire | [why](docs/technical/dependencies.md#adding-an-llm-provider) |
| A provider's request or response shape | Capture before decoding, and capture the shape you are about to rely on rather than the one that is easy to get; `fixtures/providers/` | [why](docs/technical/dependencies.md#a-providers-request-or-response-shape) |
| **A compaction pass that costs anything** | `agent/summarize.py`: layer 1 **first** and a pass does one thing, so the loop re-measures between them. `Compaction.usage` and `usage_model` travel back and `run_turn` charges them **before** reading `made_progress` -- the refused paths spend real tokens. The hook is inside the wall deadline. `domain/summary` is the gate and is stricter than `numeric_verify` on purpose; a failing summary is **refused, never edited**, after one repair. `KEEP_LAST_TURNS` protects the antecedent of a follow-up, and whole pairs only. `SUMMARIZER_VERSION` is a fifth version number with no column yet | [why](docs/technical/dependencies.md#a-compaction-pass-that-costs-anything) |
| **A message a model can read back** | `results.parse_any_ref` -- one grammar, two scopes, and an **ordinal** rather than a hash, because the scope is the whole of the authorization. **Four** methods on `ResultSource` and `MemoryTurnStore` answers all four, or regime A never runs the branch. `conversation_id` is **optional**: two drivers open no thread. `_seq` is written by `history_for` and stripped by `for_provider`; a history with none falls back to `SUMMARY_BLOCK_NO_REFS`. Two **shapes**, and `is_evidence: false` is honest only because `harvest` admits a whole-numeric leaf -- assert it in both directions **plus** a control on the `t` scope. The header may carry digits and the summary may not. `TOOLSET_VERSION` moves for a changed description | [why](docs/technical/dependencies.md#a-message-a-model-can-read-back) |
| **A second turn on one thread** | `domain/threads.MAX_TURNS` and the three `RESUME_REFUSALS`; a **NULL** recorded version refuses rather than matching. `services/preferences.resume_thread` is a sibling of `open_thread` and calls `preferences_of` **unchanged**. The refusal is a **4xx before the first byte**, not an SSE event, and it opens **no** `agent_run` row. `next_seq` derives the question's seq and the answer's is that **plus one** -- `history_for` finds a reply at exactly `seq + 1`. History is **raw** content, carries only answered turns, and is **not** a whitelist for `numeric_verify`. `_progress_json` owns the id, not `core.Progress` | [why](docs/technical/dependencies.md#a-second-turn-on-one-thread) |
| **A card the chat surface keeps** | `frontend/lib/chat-stack.ts`: the thread lives **in** the stored blob and `ChatClient.commit` is its only writer -- there is no second key. `cardState` is three answers and `cardStatus` is a **separate** question, because what to print depends on whether a trail is moving and on whether this page is the one that asked. Every refusal **drops its card and hands the question back**. A foreign `STACK_VERSION` is dropped **whole**. The card is the persisted form and therefore carries **no account scope** | [why](docs/technical/dependencies.md#a-card-the-chat-surface-keeps) |
| **A preference reaching a prompt** | Two channels: `context.CHANNELS` and `_CHANNEL_COPY`, whose key sets must match, and chat's two sentences are the **byte-identical default**. A report has no `conversation` row, so its snapshot is frozen in `facts` and read back from there, never live. `domain/preferences.ATTRIBUTABLE` and the five `TIERS`, whose key set must equal `context._TIER_PHRASE`'s. `proposed` is **not** a tier: it is excluded in `store/preferences.active_for`'s `WHERE`, and `tier_of` raises. The classification is `domain/` and the wording is `agent/`, so rewording is a `prompt_version` bump | [why](docs/technical/dependencies.md#a-preference-reaching-a-prompt) |
| **A preference a model proposes** | `domain/pref_annotation` owns the marker's body and its seven grammar refusals; `numeric_verify` owns its **outer** shape and must. `pref` is excluded from `_attach` and **not** from `verify_within`. `store/conversations.user_message_quoting`: verbatim, in a `user` message, or nothing is written -- and it is where `evidence_message_id` comes from. Three closed sets, three owners: grammar refusals, `PROPOSAL_OUTCOMES`, `DECISION_OUTCOMES`, and none of them is `WRITE_OUTCOMES`. `no_change` compares the merged value **and** whether the active row is already attributable | [why](docs/technical/dependencies.md#a-preference-a-model-proposes) |
| **A preference a person can write** | `domain/preferences.VALUE_KINDS` and `VALUE_CHOICES`, whose key sets must cover `PREF_KEYS` and the choice-kind keys **exactly**. `normalise` is `domain/`. `store.set_from_form` is four statements in one transaction -- the partial unique index means the old row leaves `status='active'` before the new one enters it. `WRITE_OUTCOMES` is a closed four, **not** extended by the proposal path's three vocabularies, and `unchanged` writes **nothing** -- but it compares the value **and the channel**. A label per vocabulary member in **both** catalogues | [why](docs/technical/dependencies.md#a-preference-a-person-can-write) |
| **A proposal card** | `frontend/lib/proposals-view.ts` mirrors `DECISION_OUTCOMES` and `STRENGTHS` by hand, and `frontend/tests/proposals-view.test.ts` pins both against **both** catalogues. One component on two pages. `addedItems`, because `value` is the **merged** list; `kind` and `choices` travel on the wire. `orphanOutcome`, because every answer removes its own card. The redirect target is **rebuilt** from a surface token, never posted. "later" is a sentence rather than a third button | [why](docs/technical/dependencies.md#a-proposal-card) |
| **A preference the page renders** | `frontend/lib/settings-view.ts` mirrors `TIERS`, `ATTRIBUTABLE` and `WRITE_OUTCOMES` by hand -- `openapi.json` types them as bare `string` -- and `frontend/tests/settings-view.test.ts` pins all three against **both** catalogues. Read `attributable` off the wire and never recompute it from `tier`. `seen_at` is written **after** the render, and **every route that renders a card carries `prefetch: false`**. Both length bounds travel on the response beside `choices`. A transport failure is not an unrecognised outcome | [why](docs/technical/dependencies.md#a-preference-the-page-renders) |
| **A thread's preference snapshot** | Frozen on `conversation.preference_snapshot` and read **back** from it, never carried in a local. Segment [5] is inside the cached prefix. `services/preferences` is the one path, and `open_thread` goes through `preferences_of` | [why](docs/technical/dependencies.md#a-threads-preference-snapshot) |
| **Anything a process does before `_runloop.run`** | It cannot log. `configure()` is called when the loop takes over, so `main()`'s own lines went to an unconfigured root logger -- including the one reporting a *failure*. `configure()` first; it replaces the root handler, so the second call is free | [why](docs/technical/dependencies.md#anything-a-process-does-before-_runlooprun) |
| **System prompt or skill** | Evaluations must re-run, and bump **the one that changed** -- four version numbers, and three `prompt_version` namespaces, all independent. A bump with no edit behind it is the mirror fault: `chat@3` was deliberately left alone in Unit 31 | [why](docs/technical/dependencies.md#system-prompt-or-skill) |
| `numeric_verify` rules | Injected-hallucination cases; the provenance badge in the UI; whether the change is **blocking**; `_known_entities` and `entity_of` must keep reading one field list. **Two** whitelist sources, and they give different guarantees -- decide which one a change is about | [why](docs/technical/dependencies.md#numeric_verify-rules) |
| What counts as a timestamp | Two definitions with different scope: `_NON_FINANCIAL[0]` reads prose and must match a whole ISO string, `_looks_like_timestamp` reads a JSON leaf and only needs the prefix | [why](docs/technical/dependencies.md#what-counts-as-a-timestamp) |
| The window around a number | `entities_near` is clipped to the number's own line and `_reads_as_money` is not -- same span, opposite consequences, so they do not share a rule | [why](docs/technical/dependencies.md#the-window-around-a-number) |
| Which number a marker is about | `_bind`, decided by what the marker points at and never by how far away it sits; anything added to `_NON_FINANCIAL` changes what counts as a number at all | [why](docs/technical/dependencies.md#which-number-a-marker-is-about) |
| **A BFF route that is not the chat pipe** | The CSV download is the second and the documented exception to "a read needs none": a `Content-Disposition` and a non-JSON body. It adds a token and forwards the upstream status **unchanged** -- the 200-with-a-token versus 404 asymmetry is decided in `api/v1/reports.py` and must not be repaired here | [why](docs/technical/dependencies.md#a-bff-route-that-is-not-the-chat-pipe) |
| **Any endpoint's response shape** | A `TypedDict` beside the `as_json()` that produces it, and the handler annotated with it; the key-set test must **recurse** and is owed even where the only consumer is a *tool*; then regenerate `openapi.json` and `frontend/lib/api-types.ts` | [why](docs/technical/dependencies.md#any-endpoints-response-shape) |
| **A share of a total** | `weight` and `cost_share` -- two denominators and two withholding conditions, never merged. The numerator is the **converted** cost carried out of `value_positions`' own loop | [why](docs/technical/dependencies.md#a-share-of-a-total) |
| **Labelling a figure from `PositionRowOut` with a currency** | `cost_basis`, `realized_pnl` and `total_fees` are in the **instrument's** currency; only `market_value` and `unrealized` had a rate applied. The guard belongs on the **priced** branch | [why](docs/technical/dependencies.md#labelling-a-figure-from-positionrowout-with-a-currency) |
| **A currency conversion reaching a reader** | `domain/valuation.FxConversion` carries the rate **and** its date; ask `is_identity`, never `rate == 1`; no defaults on `PositionValuation`; and `on_date` returns the date it really found | [why](docs/technical/dependencies.md#a-currency-conversion-reaching-a-reader) |
| **Where a price came from** | `PricePoint.source` (the tier) **and** `.provider` (the writer), passed at **all three** tiers of `services/market.price_points`; `data_quality.simulated` has one producer; a replay source marks its ticks at load | [why](docs/technical/dependencies.md#where-a-price-came-from) |
| **A surface that expands, or a rail that collapses** | A panel's control belongs in its own corner and never inside the panel: `shell/BrandToggle` and `shell/AskHeader`. Both hidden below 1024, and both directions go through `board.scopeHref` | [why](docs/technical/dependencies.md#a-surface-that-expands-or-a-rail-that-collapses) |
| **Anything a reader can press** | `--control-edge`, never `--border`; `frontend/tests/tokens.test.ts` fails if either leaves 3.0 / 2.0; `ghost` is for table row actions only; a `<Link>` acting as a control wears `buttonClass()` | [why](docs/technical/dependencies.md#anything-a-reader-can-press) |
| **Which provider answers, and for which trigger** | `llm/factory.TRIGGER_PROVIDERS`, whose key set must equal `budget.PRESETS`', and `agent_run.trigger`'s CHECK, which is a **migration**. `resolve` is the whole precedence and is pure; explicit settings win on every trigger. Each trigger's chain head must answer inside its own `max_wall_ms` | [why](docs/technical/dependencies.md#which-provider-answers-and-for-which-trigger) |
| **A holdings column allowance, or either rail's width** | `frontend/lib/table-widths.ts` and `frontend/tests/table-widths.test.ts`; the container query in `app/globals.css` carries the same figure; set a new allowance from `measure_layout.py --fit` in **both** locales | [why](docs/technical/dependencies.md#a-holdings-column-allowance-or-either-rails-width) |
| **Hiding a table column** | Never `display: none` on the cell -- every later cell shifts one column left. Take the `<col>` width to zero and hide the cell's *content* | [why](docs/technical/dependencies.md#hiding-a-table-column) |
| **A report field a page renders** | `frontend/lib/reports-view.ts` mirrors `FACT_UNAVAILABLE_KINDS` and `REPORT_UNAVAILABLE_KINDS` by hand, and `frontend/tests/reports-view.test.ts` pins both against **both** catalogues. `figureFormat` decides ratio against amount. Ask `isRefusal`, never `"available" in x`. `focusState` is **three** answers, not a boolean | [why](docs/technical/dependencies.md#a-report-field-a-page-renders) |
| **A rendering decision inside a component** | Move it to a pure function in `frontend/lib/` with a test **before** adding a second consumer; `vitest.config.ts` is node-only on purpose, so a decision in JSX is a decision with no possible test | [why](docs/technical/dependencies.md#a-rendering-decision-inside-a-component) |
| **A holdings view parameter, or a new filter** | `frontend/lib/holdings-view.ts` and `frontend/tests/holdings-view.test.ts`; only non-default values reach the URL; a predicate asks `board.rowState` and never the wire's `freshness` | [why](docs/technical/dependencies.md#a-holdings-view-parameter-or-a-new-filter) |
| **A page the nav rail lists** | `components/shell/NavRail.PAGES` is the one list and `ActivePage` derives from it; every link carries the scope through `scopeHref` | [why](docs/technical/dependencies.md#a-page-the-nav-rail-lists) |
| **A row that navigates somewhere** | Only if the destination exists -- a link to an unbuilt route, or a tab stop whose activation does nothing, cannot be told from a broken one | [why](docs/technical/dependencies.md#a-row-that-navigates-somewhere) |
| What counts as `stale` | One field, two producers -- `get_quotes` and `value_positions`. `services/market.Quote.stale`, which is `freshness in (STALE, UNAVAILABLE)`, is the definition to match | [why](docs/technical/dependencies.md#what-counts-as-stale) |
| The SSE event vocabulary | `Progress.kind`, `api/v1/chat._progress_json`, and the BFF renderer. Adding a kind is additive, renaming one is a break, and no kind may carry a tool result | [why](docs/technical/dependencies.md#the-sse-event-vocabulary) |
| `agent_run.outcome` values | `services/chat._status`; a new outcome that is not `completed` reads as `failed` by default, which is right for a stop and wrong for anything else | [why](docs/technical/dependencies.md#agent_runoutcome-values) |
| **A statistic rather than an amount** | `app/domain/risk_model.py` is the only file `scripts/check_no_float_money.py` allowlists; enter with `float(x)` once and leave with `Decimal(repr(x))`, quantized to `RATIO_PLACES` | [why](docs/technical/dependencies.md#a-statistic-rather-than-an-amount) |
| **A second volatility estimator** | `risk_model.ESTIMATORS`, `GARCH_UNAVAILABLE_KINDS` and `SIGMA_UNAVAILABLE_KINDS` -- three separate absences on one row, and `vol_estimate.fallback_from` is none of them | [why](docs/technical/dependencies.md#a-second-volatility-estimator) |
| **A portfolio-level metric** | `risk_model.PORTFOLIO_METRICS` and `METRIC_UNAVAILABLE_KINDS`; `portfolio_metric` carries no CHECK and neither does `unavailable_reason`, so a row must carry a value **or** a reason and the writer is what keeps that true. `EVALUATED_METRICS` and `_METRIC_RENDERING` decide whether a rule may be *about* it | [why](docs/technical/dependencies.md#a-portfolio-level-metric) |
| A price source | `domain/types.PRICE_SOURCES` and how `domain/staleness.freshness` judges it -- a settled close takes the **day** rule `close_within_window`. `price_points` orders the tiers by which answer is better, and `staleLabelKey` needs a label | [why](docs/technical/dependencies.md#a-price-source) |
| **A colour that identifies rather than valuing** | The `--fg-up` / `--fg-down` pair means gain and loss and nothing else; identity hues come from `tokens.css`'s `--cat-1..8` and from nowhere else. Eight is measured, not chosen, so a ninth category folds into `other` -- `board.ALLOCATION_SLOTS`, and the sum goes through `money.sumAmounts` | [why](docs/technical/dependencies.md#a-colour-that-identifies-rather-than-valuing) |
| **An `as_of` that stands for many prices** | It is the **oldest** and stays the oldest. `frontend/lib/board.asOfMix` decides only whether it stands alone, over the contributing set `valuation.py` reduced, by **kind** and never by distance; `components/board/AsOfEnvelope` is the one renderer. Its count and `CoverageBanner`'s are different questions. Not `/alerts` | [why](docs/technical/dependencies.md#an-envelope-over-rows-that-disagree) |
| A display tier, or a `freshness` state | `frontend/lib/board.rowState` and its three readers `rowIsGreyed`, `pnlCell`, `asOfKind`. **Five** renderings, not the four wire states, and the greying belongs to the whole `<tr>` | [why](docs/technical/dependencies.md#a-display-tier-or-a-freshness-state) |
| `portfolio_metric` metrics | The `metric` value set; `metric_threshold` rules; the `risk` section of facts | -- |
| Facts schema | Bump `facts_version`; the assertion paths in evaluations; report rendering. Only a major break invalidates A/B comparability | [why](docs/technical/dependencies.md#facts-schema) |
| **A new tool, or a renamed tool** | `scripts/check_skills.py` catches skill references. `app/agent/tools/__init__.py` is the vocabulary; bump `toolset_version` | [why](docs/technical/dependencies.md#a-new-tool-or-a-renamed-tool) |
| **A skill** | `app/agent/skills/` and nowhere else -- the Dockerfile copies `app/`. `metadata.loading`, not a top-level key. An `always` skill is capped at 300 tokens **and so is the sum of them**. The loader parses frontmatter itself. `load_skill`'s `body` stays **one string**. And a skill must restate no rule the prompt already carries -- the calc operator list is built from `CALC_OPERATORS` | [why](docs/technical/dependencies.md#a-skill) |
| **A golden case, or anything that changes what one asserts** | `evals/cases.py`'s closed sets -- an unknown assertion key is refused. The **world** is the assertion's other half: the ledger, the instruments, the bars, the Redis keys and the **clock** all belong to the case. `values` is mandatory wherever money is quoted and prose grounding is **not** a substitute. `budget` in a case is an assertion ceiling and never the limit the turn runs on. No field can express tool-call order. The tier keeps its own `check_all.py` row | [why](docs/technical/dependencies.md#a-golden-case-or-anything-that-changes-what-one-asserts) |
| Adding any new defence | **An adversarial test case must land with it.** A defence with no test guarding it does not exist | -- |
| Any new "cannot compute" case | Confirm it uses a distinct representation, not `0` | -- |
| **`txn.kind`, or a folding rule** | `domain/ledger.FOLDABLE_KINDS` **and** `FOLD_EFFECTS` **and** `_EFFECT_BY_KIND` **and** `_MIRROR_KIND` **and** `_apply` -- one decision with five consumers, widened in **one** edit. `_apply`'s fallthrough raises, because it used to be `_dividend`. Also `performance._FLOW_KINDS`, and `_flow_of` needs no branch. A kind whose price `need_px` does not cover is `check_entry`'s to demand and `_price_of`'s to enforce. The reversal test comes **first**, `stops_the_fold` stays at **two**, and a new effect needs copy in both catalogues plus `holding-view.REVERSIBLE_EFFECTS` | [why](docs/technical/dependencies.md#txnkind-or-a-folding-rule) |
| `coverage` anywhere | Two names and two meanings: `data_quality.coverage` is a count string compared as a string, `coverage_by_cost` is a cost-weighted ratio that goes **null** | [why](docs/technical/dependencies.md#coverage-anywhere) |
| **An instrument in a currency nobody held before** | `daily_fx` starts doing work; `coverage_by_cost` goes null until the first rate; `total_cost` becomes a partial sum, and `total_realized` / `total_fees` are summed **unconverted** | [why](docs/technical/dependencies.md#an-instrument-in-a-currency-nobody-held-before) |
| **Adding any job** | The Block 01 job list, and whether the kind carries `trading_day` -- `store/jobs.is_kind_done` filters on that column. An **event-driven** kind leaves it NULL on purpose and takes its `idempotency_key` from the row it is about (`report:{id}`); `validate_schedule` does not see it. A payload model is a **wire contract between two deploys**: `extra="forbid"`, the runner calls an invalid payload permanent, and `dead` is not undone by re-deploying. Give the field a default, and drain the kind before deploying | [why](docs/technical/dependencies.md#adding-any-job) |
| **A job with a prerequisite** | Raise `PrerequisiteNotReady`, never a bare exception -- `runner` splits failures **three** ways. Both kinds must stamp `trading_day` with the **same** function, or `is_kind_done` never matches | [why](docs/technical/dependencies.md#a-job-with-a-prerequisite) |
| A new prompt purpose | Register the `prompt_version` namespace | -- |
| **A new `DOMAIN`** | Confirm the name does not collide with a `pg_catalog` type | -- |
| Health endpoint contract | Compose `healthcheck` and `depends_on`. If `/healthz` starts checking dependencies, one dependency failure becomes a cascading restart | -- |
| Probe semantics | A streamer probe must use tick age, not just a heartbeat | -- |
| **A portfolio-scoped rule type, or a metric gaining an evaluator** | `capability`'s **third** question and the closed **six**; `EVALUATED_METRICS`, which is not derived from `PORTFOLIO_METRICS`. `evaluability`'s `calendar_coverage` is `None` **iff** the rule is portfolio-scoped, asserted rather than defaulted. `_METRIC_RENDERING` needs a unit | [why](docs/technical/dependencies.md#metric_threshold-gaining-an-evaluator) |
| **An exchange, or the captured calendar's horizon** | `scripts/capture_exchange_calendar.py`'s `EXCHANGES`; both `staleness` threshold tables; `agent/context.MARKET_CLOCK_EXCHANGES`; and a case in `tests/session_cases.py`, which is the only thing exercising a two-session day at all | [why](docs/technical/dependencies.md#an-exchange-or-the-captured-calendars-horizon) |
| **`market_clock` landing** | **One stand-in remains of six** and it is not waiting on this module: `staleness.CLOSE_MAX_AGE_DAYS`, blocked because `close_within_window` takes an **age in seconds**. Of the rest -- `REFERENCE_MAX_AGE_DAYS` is now `REFERENCE_MAX_MISSED_SESSIONS`, counted by `sessions_between`; `ingest_poll.yesterday` **split** into `_fetch_bound` and `settled_utc_day`; and `ingest_poll.fx_through` never was one | [why](docs/technical/dependencies.md#market_clock-landing) |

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

Design rationale beyond what is recorded here and in its two companion files
lives in local, untracked working notes (`docs/`, `MEMORY.md`,
`docs/CLAUDE.zh.md`) that do not ship. `README.md`, this file, `docs/technical/units.md` and
`docs/technical/dependencies.md` are the tracked record.
