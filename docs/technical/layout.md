# Directory structure

The present-day layout, with planned additions marked. This is a map, not a rule:
it is regenerable from the tree and it changes whenever a file is added, which is
why it does not live in `ARCHITECTURE.md` -- that file is imported into every
session, and a directory listing is not an invariant.

Build status per entry: **built** is implemented and exercised by tests,
**partial** exists but is incomplete with the gap named, **planned** is designed
with no code.

## At a glance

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

## Every file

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
