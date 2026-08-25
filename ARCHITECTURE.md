# Architecture

The planned shape of fin-assist, and how much of it exists. This is the design
document; [README.md](README.md) is the introduction.

It is the only file `CLAUDE.md` imports, so it holds the invariants and the
current shape and nothing that is read on demand. Two tracked files hang off it:
[UNITS.md](UNITS.md), what each review-gated unit built and what it found, behind
section 7; and [DEPENDENCIES.md](DEPENDENCIES.md), the rationale behind each row
of section 8's index.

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
| `web-api` | FastAPI. REST plus chat SSE. Runs no scheduled work | partial (health, metrics, chat SSE, **thirteen** read-only resources -- positions, accounts, pnl, holdings, txn, the two alert reads, the three report reads, the preference read and, since Unit 39, the instrument catalogue, joined in Unit 40 by the venue table -- and **seven** writes. The report archive is the first resource addressed by a caller-supplied surrogate id, so its user scope is in `store/report`'s statements rather than in its routes; `/v1/preferences/{key}` is the third answer this API has given to what a resource's identity is, and it takes the natural key for a reason neither of the first two had -- the table is append-only, so the id of the row a page rendered is what the write invalidates. The two writes Unit 30d-1 added are on that same table and are addressed by **id**, which is the first time one table has answered to both kinds of identity: a proposal card outlives the row its key points at, so it is also this API's second surrogate-id resource. Unit 39's `POST /v1/txn` is the sixth write and the first that changes what the user **owns** rather than what a state machine has been told -- so it is also the first body this API accepts that is a payload rather than an identity, which is why the gate over `user_id` in a request body stopped banning bodies and started reading their field names. Unit 40's `POST /v1/instruments` is the seventh and the first that adds something to *price* rather than something to own -- and the first whose refusal has to **roll back**, because the row is already written by the time an alias can collide) |
| `web-ui` | Next.js App Router. Thin BFF, no business logic | built (all six surfaces of section 7's list: the board, `/holdings`, the holding detail page, the chat page, `/alerts` and -- since Unit 29c -- `/reports`, one report, a printable view and a CSV download. Plus `/settings` since Unit 30b, which is **not** one of that six: the brief never covered it, and the six pages `docs/blocks/06-frontend.md` names are a different six that includes it. `docs/blocks-frontend/page-settings.md` was written in 30b against that gap. Unit 30d-2 adds no route and one component to two of them: a proposal card at the top of `/settings` and at the end of a report, which section 3.3 calls two positions for one record -- so it is rendered from one component and carried by neither the printable view nor the mail. Unit 39 adds no route either and puts the product's **first write of domain state a person authors** on `/holdings`: a transaction form, disclosed from the URL like the sort and the filter, with no client JavaScript and an idempotency key the server puts in the markup rather than the browser generating one at submit time) |
| `streamer-crypto` | WebSocket ingestion for the four crypto instruments, via Binance. Keyless | partial (proven live: 23k trades accepted, four minute bars a minute. `expects_continuous_ticks=True`, so its probe judges **tick age** and not just the heartbeat -- and it is provable at any hour, because the venue never closes. No reconnect proven against a real drop) |
| `streamer-equities` | WebSocket ingestion for the eleven US equities, via Finnhub. Needs `FINNHUB_API_KEY` | partial (proven live **inside a session**, which is the only time it can be: `expects_continuous_ticks=False`, because outside one silence is correct and indistinguishable from a broken feed. So the heartbeat is the whole of its health, and the `market_clock` input `stream_status` wants is still missing -- one connection covers XNAS, XNYS and ARCX and the record names none of them. One connection per key, so `capture_ws_fixture.py` cannot run beside it) |
| `streamer-replay` | The same process over a recorded fixture. Behind `--profile replay`, and **not** one of the seven | built (the offline path, the no-key path, and what the walking-skeleton acceptance drives. Profiled rather than default because `fixtures/ticks/dev.jsonl` covers every instrument both live feeds cover, so replay beside a live feed is two writers on one instrument -- and compose cannot express mutual exclusion, so the *default set* is what gets made safe) |
| `worker` | Poller, alert engine, outbox sender, agent runs | partial (job runtime, alert evaluation on both rhythms, the first prerequisite chain, outbox sender, and -- since Unit 28 -- **agent runs**: the alert narrative is the first model call made outside an HTTP request. Unit 29a added `agent_report`, which shares that job runtime and makes no model call at all: it computes a period's figures and freezes them. Unit 29b added the prose as that separate kind, `report_narrative` -- so this process now holds two of the three model drivers, and both of them run for somebody who did not ask. Unit 29d added no kind at all: `agent_report` also writes the **mail**, in the freeze's own transaction, and `report_narrative` merges its outcome into a row that already exists. Unit 30d-1 added `expire_stale_proposals`, the first daily kind with no market in it: nothing waits on it and it stamps no `trading_day`, because whether a reader has left a card alone for thirty days is a calendar question. Unit 40 added `backfill_instrument`, the first **event-driven** kind that is about a row somebody made: no schedule at all, so `validate_schedule` -- which checks only that scheduled kinds have handlers -- cannot see it go unregistered, and the only symptom would be a `dead` job. Its `idempotency_key` is the instrument it is about, which is how the one-run-per-bucket rule is written for something with no bucket) |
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
                       and RFC 9457 for the framework's own refusals            built
    metrics.py         Prometheus text exposition, hand-written. Enumerates the
                       streamer instances from a **declared** list rather than by
                       scanning Redis, because a label set that is a function of
                       live state cannot be pinned against compose -- and both
                       per-instance loops sit inside the helpers, or `_render`
                       emits a second `# HELP` and the exposition is invalid  built
    deps.py            the internal-token check and the model client seam      built
    sse.py             SSE framing. Pure, hand-written, no new dependency      built
    v1/chat.py         POST /v1/chat and GET /v1/chat/runs/{id}; the second
                       driver of run_turn, and the first one a person reaches   built
    v1/positions.py    GET /v1/positions, /v1/accounts, /v1/pnl, and
                       /v1/holdings/{symbol} + /v1/txn -- one module because they
                       are one resource read five ways. The reason `PortfolioOut`
                       exists                                                  built
    v1/alerts.py       GET /v1/alerts, one alert's detail, and the ack --
                       this API's first write of domain state                  built
    v1/reports.py      the archive, one report, and the same report as a file.
                       The first resource addressed by a surrogate id, so the
                       user scope lives in the store's statements rather than
                       in the route; and the one place a refusal is a 404
                       rather than a 200 with a token, because a spreadsheet
                       renders no token                                        built
    v1/instruments.py  the instrument catalogue plus the two vocabularies a
                       form needs -- the enterable kinds and the user's own
                       today -- and, since Unit 40, the venue table and the
                       create. Its own module rather than a sixth route on
                       `positions.py`, whose five are one resource read five
                       ways; a catalogue is a different resource. `/v1/venues`
                       is a third route rather than a field on the catalogue,
                       by the same argument one level down                     built
    v1/preferences.py  the five preferences, one write per key, the write that
                       records a rendering, and -- since Unit 30d-1 -- a proposal
                       card's two. Addressed by `pref_key`: this table is
                       append-only, so a form posting the id it rendered would be
                       posting the identity of the version it replaces. The two
                       card routes take an **id** on the same table, because a
                       card rendered in a report three weeks ago names a row, not
                       a key that may since have been answered by another one  built
    v1/                the rest of the read-only REST resources                planned
  domain/              pure, zero I/O, import-linter enforced
    pref_annotation.py the `[pref:...]` marker's body grammar and its seven
                       refusal tokens, plus the merge a proposal would store.
                       Separate from `numeric_verify`, which owns only the
                       marker's outer shape -- and separate from `preferences.py`
                       for the reason a decision is separate from a row            built
    venues.py          which markets this build can create an instrument on, and what
                       one inherits: permitted asset classes, permitted currencies, and
                       the two sources its aliases are derived from. Narrower than either
                       staleness table and narrower than the captured calendar, because
                       the question it answers is neither of theirs -- it is whether a
                       **provider** exists. The currencies are a set rather than a
                       derivation, because on CRYPTO the quote asset is a property of the
                       pair and not of the market                                built
    preferences.py     the five tiers a stored preference renders as, and the
                       two of them an agent may not call the user's. `proposed`
                       is not a sixth: it is an exclusion, so `tier_of` refuses
                       one and the store's WHERE clause makes that unreachable.
                       Since Unit 30b also `normalise` and the three closed
                       vocabularies -- here rather than in the route because
                       `unchanged` compares a submitted value against a stored
                       one, and that is only meaningful if both went through it   built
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
                       reader can be shown, and the refusal reads it. Since
                       Unit 39 also the **write** half: `check_entry`, the four
                       CHECKs of migration 002 read as questions about a form,
                       and `signed_quantity`, which is where the sign convention
                       is applied because a browser may not negate a decimal
                       string                                                  built
    valuation.py       value_positions, StalePolicy, coverage_by_cost. The
                       refusal branch reads the freshness verdict rather than
                       recomputing from seconds                              partial
                       (current valuation; period P&L waits on daily bars)
    series.py          unrealised P&L per day and per minute, and each holding's
                       contribution
                       to its change. Re-folds per account per day, and
                       withholds a day it cannot state. Three rules it owned
                       privately are public since Unit 29 because
                       `performance.py` reads under them: `value_on`, `rate_on`
                       and `value_as_of`                                        built
    performance.py     the period arithmetic a report is made of: external flows
                       from a ledger with no cash account, the linked
                       time-weighted return, realised change converted per day,
                       the position diff and the attribution weights. The
                       denominator is **capital at work**, not the opening value
                       -- the naive form is wrong by a factor of ten on exactly
                       the case that makes TWR and MWR differ                    built
    report_period.py   which week or month a report is about, and when one has
                       closed. Bounds are **Gregorian**, not session-derived, so
                       a re-captured calendar cannot move a `period_start` that
                       is part of `report`'s unique key                          built
    risk_model.py      EWMA volatility, the anomaly score, and the portfolio
                       block. The only float zone, and it has no third-party
                       dependency at all                                    partial
                       (no GARCH: `arch` measured +221MB, and its absence is a
                        named reason rather than a fallback that never ran)
    alert_engine.py    the alert state machine, and the sign convention a
                       comparator is normalised into before it reaches it      built
    market_clock.py    sessions and the trading day, resolved from a captured
                       calendar: coverage, a day's sessions, continuity, which
                       session an instant is in, which trading day it belongs
                       to, how many sessions lie in a range, and which day has
                       last settled                                         partial
                       (`previous_trading_day` is unwritten -- it was named in
                        the plan and acquired no caller, which is the Unit 6b
                        shape. One day-count stand-in is left, and it is not
                        waiting on this module: see section 8)
    calendar_data.py   the capture itself. Generated, literal, stdlib-only, and
                       carrying a per-exchange `valid_through` it refuses past  built
  services/            all I/O lives here
    streamer.py        streamer entrypoint, one process per feed. Derives its
                       instance from `STREAM_SOURCE` and threads it into the
                       heartbeat *and* the status -- the probe reads both under
                       one instance, so a per-instance status beside a bare-kind
                       heartbeat is a process that runs and reports as never
                       started. A missing credential is a named log record and
                       `SystemExit(2)`, not a traceback in a restart loop    built
    worker.py          worker entrypoint                                       built
    _runloop.py        composable supervised loops                             built
    ingest_stream.py   tick -> Redis + minute bar                              built
    stream_sources.py  replay / null sources + the QuoteProvider adapter       built
    jobs/
      registry.py      handler + Pydantic payload model per job kind           built
      runner.py        dequeue, revalidate, split failures **three** ways, back
                       off. Waiting on a prerequisite is not failing            built
      scheduler.py     stateless bucket functions                              built
      handlers/        ensure_partitions, evaluate_alerts, send_outbox,
                       enrich_alert_narrative -- the only handler that opens an
                       agent run, and the only one whose failure is recorded
                       rather than raised,
                       agent_report -- one daily kind that writes every period
                       that has closed, with a bounded catch-up so a week the
                       queue slept through is not lost, and which enqueues
                       report_narrative **and the mail itself** only on the
                       branch that actually froze -- the mail complete, so a
                       narrative that never arrives costs a paragraph and
                       never a delivery,
                       report_narrative -- the second driver nobody asked for,
                       and the third failure policy: a summary that does not
                       verify leaves the report at `facts_ready` with every
                       figure intact, and merges that outcome into the mail
                       waiting on it -- `outbox_id` is absent exactly when no
                       mail is waiting, which is the backfill's case,
                       expire_stale_proposals -- the daily job that releases a
                       `pref_key` an unjudged proposal has been holding, on two
                       branches: section 3.3's thirty days after a card was seen,
                       and ninety after one nobody ever rendered,
                       backfill_instrument -- the first event-driven kind about a row
                       somebody made rather than a bucket of time, enqueued inside the
                       create's own transaction, dailies only,
                       daily_bars, daily_fx, and the first two kinds with a
                       prerequisite -- compute_portfolio_metric and
                       evaluate_trend_alerts                                   partial
    partitions.py      the I/O half: create the months a write needs, report
                       DEFAULT. One owner, because three callers were growing
                       their own copy                                          built
    alerts.py          load, evaluate, persist, queue the mail -- on two
                       rhythms, and the daily one is a second function rather
                       than a branch                                           built
    outbox.py          transactional outbox sender, the only SMTP caller.
                       `build_message` needed no change for the narrative: it
                       already read a status it had never been sent            built
    market.py          quote + alert-status DTOs with the as_of envelope, and
                       the shared four-tier price read both it and portfolio
                       use -- the tiers are not a strict order               built
    preferences.py     the proposal path, and opening a thread under a frozen
                       snapshot. `propose_from_answer` reads the marker out of an
                       answer, checks the quote against the conversation and
                       writes a `proposed` row -- best effort, because a turn that
                       has already answered must not fail over a thing we did not
                       learn. Writes
                       `conversation.preference_snapshot` and then **reads it
                       back**, so the freeze is a property of the row rather than
                       of how long a local lives. Plus the three `/settings`
                       operations, whose read goes through the same `tier_of` the
                       prompt does -- the page and the prompt cannot disagree
                       about provenance because they are one function          built
    instruments.py     creating an instrument the seed never had. Three gates at the
                       write door, none of which anything else catches in time: the
                       venue, the feed's symbol quota (whose existing check fires at
                       *subscribe* time and takes the whole connection with it), and one
                       tick feed per instrument. Enqueues the backfill in the create's
                       own transaction, and writes **no** `watchlist` row -- a rule fans
                       out over T1, and 019 did that once                          built
    ledger.py          the write path, and the catalogue a form is drawn from.
                       Decides nothing itself: `domain/ledger` owns the field
                       rules and the sign, and this owns only what needs I/O --
                       does the instrument exist, is the account this user's,
                       and is the date in the future. Currency is read off the
                       instrument and is not a field, because a form able to
                       contradict `domain/valuation`'s one assumption is a
                       defect waiting for its first multi-currency portfolio    built
    chat.py            one answer DTO, serialized by the stream and by the
                       run-fetch endpoint. Strips the annotation markers        built
    agent_runs.py      the TurnStore Protocol over Postgres; the only layer
                       allowed to name both the loop and the driver            built
                       (`chat.py` names the loop too, for `TurnResult`, but
                        never a driver)
    ingest_poll.py     daily bars + FX, scoped by instrument_alias. `through`
                       is always yesterday                                partial
                       (no Alpaca, so no equity history)
    portfolio.py       get_portfolio, get_period_pnl, get_holding,
                       get_holding_txns, get_risk_metrics and get_accounts --
                       six of Block
                       03's seven, each having arrived with the data it needed.
                       `get_bars` is the one left and has no reader       partial
    report.py          `build_facts`: every section of Block 07 section 2.1,
                       with an uncomputable one carrying its own reason token
                       rather than a zero or an absent key. Owns
                       `FACTS_VERSION` and `FACT_UNAVAILABLE_KINDS`, which is
                       **composed** from the two domain tuples rather than
                       restated. And `render_facts`, the one string a reader, a
                       model and `verify_within` all share -- so `facts` keeps
                       full precision and the rendering keeps what those three
                       can agree on. Plus the three reads the archive serves and
                       `facts_csv`, which is **not** `render_facts`: an export
                       whose purpose is further arithmetic keeps every place
                       -- and `mail_payload`, the third consumer of
                       `render_facts`, here rather than in the handler so
                       that claim can be checked by opening one file. Since
                       Unit 30c `build_facts` also freezes the preference
                       snapshot and `_focus_of` reads it back through
                       `domain/`, which is the one classifier              built
  providers/           the one abstraction point, because there are >=2 real
                       implementations: Finnhub, Binance, Alpaca, Frankfurter.
                       AkShare is **not** among them -- no module, no
                       dependency, no code -- and section 7 says so correctly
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
    context.py         the nine prompt segments, the cache breakpoint, and the
                       two channels segment [5] renders for -- chat's copy is
                       the byte-identical default                            built
    llm/base.py        the LLMClient seam: one protocol, narrow on purpose     built
    llm/replay.py      replay regime A -- recorded responses, no model         built
    llm/gemini.py      the provider client: Gemini over the Interactions API    built
    llm/deepseek.py    the second provider, over chat-completions. Stateless
                       between rounds, so nothing a degrade can drop            built
    llm/factory.py     which provider answers, the chain check that keeps a
                       switched provider from meeting the old model list, and
                       `MODEL_SAFE_USER` -- whose data may reach a model at all,
                       here because every driver must import this module to get
                       a client                                                built
    tools/registry.py  registration, sorted definitions, the 32KB cap          built
    tools/__init__.py  `TOOL_NAMES` and `RESULT_FIELDS`, exported for one reader
                       that is not this package: the skill gate. A skill naming a
                       renamed tool sends the model to call something that is not
                       there, and the model follows the skill rather than the
                       registry. `RESULT_FIELDS` is derived from the tool-result
                       TypedDicts plus the two closed metric sets, so a field
                       real in `domain/` and absent from the wire still fails    built
    tools/impl.py      the tools themselves, and `default_registry` which
                       assembles them; six so far                             partial
    verification.py    numeric_verify adapted to the loop's hook               built
    prompts.py         all three prompts and all three version namespaces.
                       `alert_enrich@` is at 2 before its first release, because
                       version 1 asked for two things nothing verifies;
                       `report@1` was corrected before release for the mirror
                       fault, describing its own input back to the reader       built
    compaction.py      layer 1, tool-result clearing. Pure                     built
    results.py         the ResultSource seam context_retrieve reads through    built
    skills/            the loader, `VERSION`, and two of the four skills:
                       `number-citation` (`always`) and `concentration-analysis`
                       (`on_demand`). Under `app/` rather than at the repo root
                       because the Dockerfile copies `app/` and five other paths
                       and nothing else -- a repo-root `skills/` is absent from
                       every container with no symptom but a model that has
                       forgotten how to work. Parses its own frontmatter, because
                       `pyyaml` is a dev-group dependency and the image is built
                       `--no-dev`. `metadata.loading` rather than a top-level
                       `x-loading`: the design chose the latter from second-hand
                       summaries, and the specification defines the former for
                       exactly this purpose                            partial
                       (tier 3, `references/`, is not implemented and the design
                        says so; `portfolio-review` needs `report@3` and
                        `drawdown-diagnosis` names two tools that do not exist)
  domain/
    numeric_verify.py  L1-L3 checks of model output against the transcript, the
                       **four** marker kinds -- `pref` is not provenance and is
                       excluded from binding, but a function that did not know it
                       left it in the prose and read the user's own quoted digits
                       as the model's claims,
                       plus `verify_within` -- the same L1 claim against a
                       rendered string rather than a transcript, and stricter
                       for it -- and the product boundary's first enforcing
                       code, on the one channel with no undo                  built
    zh_numerals.py     Chinese numeral vocabulary, for reading model prose     built
  store/               Postgres and Redis access
    db.py              psycopg3 async pool                                     built
    redis.py           Redis client lifecycle                                  built
    jobs.py            enqueue / dequeue / mark / reap / depth, and
                       `earliest_done_at`, which is how a report proves alerting
                       was watching instead of asserting it                     built
    lastprice.py       Lua compare-and-set, put / get                          built
    bars.py            minute-bar upsert, reference-price reads, last_close,
                       and daily_bar: upsert, daily_closes, latest_daily      built
    instruments.py     id -> exchange, provider symbol -> id, by_ids -- the one
                       read that does not filter is_active -- and, since Unit
                       39, `active_instruments`, the catalogue a selector needs.
                       Unit 40 gave this table its first writer outside a
                       migration: `insert_instrument` and `insert_alias`, both
                       reporting whether they wrote, plus `alias_count`, whose
                       `is_active` filter has to match `aliases_for`'s or the
                       quota guard counts symbols nobody is paying for          built
    ledger.py          txns_for, txns_by_account, accounts_for,
                       entries_for_instrument -- the one read ordered for
                       display rather than for the fold -- and
                       `first_trade_date`, which the report path needs on the
                       branch where the fold **refused**. Since Unit 39 also
                       `insert_txn`, this table's first writer outside a seed
                       script: `ON CONFLICT DO NOTHING ... RETURNING id`, and
                       the caller must act on the None                          built
    fx.py              upsert_rates, latest, on_date. Had two readers and no
                       rows until Unit 11 gave it a writer                    built
    portfolio_metric.py  upsert_metrics, on_date, latest, and `on_or_before` --
                       three reads, three callers, and none of them
                       interchangeable. Writer and reader in one change: a table
                       of derived numbers nothing consults is worse than an
                       absent one                                               built
    alerts.py          rule fan-out, **compare-and-set** state upsert, event
                       append, the rule-first reads a page needs -- current
                       rules, the T1 set, states, latest events, one timeline --
                       and `events_between`, which a report reads because
                       `alert_state` holds the state *now* and a report is about
                       a window that ended                                      built
    outbox.py          enqueue / claim / mark, the dedup key, and the
                       compare-and-set that merges a narrative into a mail only
                       while that mail can still change                        built
    partitions.py      pure DDL builders, shared with migration 003            built
    agent_runs.py      open a run, append tool calls, settle it                built
    report.py          freeze the facts, read them back, append a narrative
                       version, and publish. **Both** write-once rules live
                       here and neither has a CHECK behind it: the freeze is a
                       `WHERE` clause on an upsert, and `delivered_narrative_id`
                       is a compare-and-set on `IS NULL` whose return has to be
                       acted on                                                built
    conversations.py   conversation + message, reading one run back, and
                       `user_message_quoting` -- the check that makes a proposed
                       preference's quote evidence rather than prose, and where
                       `evidence_message_id` comes from                        built
    users.py           the first reader base_currency, timezone and email
                       have had                                                built
    preferences.py     the first reader or writer `user_preference` has ever
                       had: the active read, the startup defaults, `seen_at`, and
                       -- since Unit 30b -- `set_from_form`, four statements in
                       one transaction because the partial unique index means the
                       old row must leave `status='active'` before the new one
                       enters it. `status = 'active'` is in the read's statement,
                       which is where the proposed-never-reaches-a-prompt rule is
                       enforced. Since Unit 30d-1 the other status has statements
                       too -- propose, read, mark seen, decide, expire -- and
                       `stale` is decided on the **id** rather than on
                       `created_at`, because `now()` is the transaction's clock
                       and cannot order two rows written inside one              built
  health/              heartbeat, readiness, exec probe, stream status. Keys are
                       `hb:{role}[:{instance}]` and `stream:status:{instance}`;
                       `hb:worker` deliberately did not move. `stream_status` is
                       the naming authority -- `INSTANCES`, `status_key` and
                       `instance_of`, which is the identity function on purpose  built
  logging_setup.py     JSON logs; renames keys that collide with LogRecord     built
  tracing.py           W3C traceparent, propagated into job payloads           built
  settings.py          fail loud at startup and name the missing variable, and
                       `public_base_url` -- the one setting nothing here fetches,
                       and empty means derive it from `web_ui_port`,
                       because it is what a mail's recipient clicks           built

migrations/versions/   001-026: 26 tables, 5 DOMAIN types, partitions, seed,
                       sixteen instruments the demo ledger holds fifteen of, the
                       account dimension, the alpaca bar aliases, the reason a
                       portfolio metric has no value, the fourth trigger
                       `agent_run`'s CHECK had to learn, and -- since 025 --
                       three storage names whose correlation is checkable plus
                       the `SPY` alias 021 deferred until a client existed. The
                       trend rule is at **version 2**: 023 derived its threshold
                       from a nine-holding ledger and said so, and 025 made that
                       paragraph false, so 026 is the seed following the data
                       rather than the data being trimmed to fit the seed  built
schemas/               alert_rule.v1.json (one of four types consumed)         partial
scripts/               seven gates + check_all.py, and eight developer tools
                       that are deliberately not gates                         built
  backfill_reports.py  the periods that closed before this system existed.
                       Sends **no mail on any path**, and that is an absence
                       rather than a flag: the outbox row is written by
                       `agent_report`, which this script does not run          built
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
evals/                 Regime 3 mode A: the frozen world, the case format and the
                       golden cases. At the repo **root** rather than under `app/`
                       for the mirror of Unit 31's reason -- the Dockerfile copies
                       `app/` and five other paths, so a skill had to be inside it
                       and an eval must not be. An import-linter contract keeps the
                       dependency one-way                                   partial
  cases.py             the case format and a loader that refuses rather than
                       defaults: a mistyped assertion key is a case that cannot
                       fail                                                    built
  harness.py           the world -- own user, own instruments, own bars, own Redis
                       keys, inside a rolled-back transaction -- plus the pinned
                       clock, the turn, and `check`, which returns failures as
                       sentences so a test can watch a case go red             built
  world/               one world today; JSONL and not `.sql`, written in through the
                       same store functions the poller uses                    built
  traces/              `llm_trace`-shaped recordings, `ensure_ascii`             built
  tasks/v1/            the cases                                            partial
                       (three of the design's thirty; mode B, the rubric judge and
                        Regime 2 are all unbuilt)
tests/
  unit/                zero I/O, the bulk of the suite                         built
  contract/            contracts + fixture replay, needs Postgres **and Redis** --
                       35 of these take a `redis_client` fixture, and until Unit 33
                       CI declared only Postgres                                built
  eval/                the Regime 3 runner and its own tests. Its own tier, its own
                       row in `check_all.py` and -- since Unit 33 -- its own CI
                       **job**, all three for one reason: a tier hidden inside
                       another one cannot be seen to have not run              built
  ordering_cases.py    one table driving both the Python and Lua implementations  built
  e2e/                 the acceptance, against the running stack; opt-in        built
fixtures/ticks/        hand-written ticks for offline replay; ten instruments  built
fixtures/portfolio/    the simulated demo ledger, loaded by a script           built
fixtures/providers/    frames captured from the live endpoints                 partial
frontend/
  styles/tokens.css    every colour in both modes, the radii, and the two font
                       families. The one file a hex may appear in; since
                       Unit 37 the eight-slot categorical palette `--cat-1..8`
                       -- validated in both modes and excluding the up/down
                       pair, because those two mean gain and loss -- and since
                       Unit 38 `--grid`, a third line weight, because a hairline
                       that works between two rows of text measures as no grid
                       at all drawn across open space                      built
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
  components/board/AsOfEnvelope.tsx  the one renderer of a page-level `as_of`,
                       on `/` and `/holdings`. One line, and a second naming the
                       span when the prices behind it are of more than one kind
                       -- the envelope is a minimum and overnight it looks
                       broken without saying so                                built
  components/alerts/   the eight chip treatments, the rule list, the detail
                       panel with its event timeline, the copyable trace id, the
                       ack form, and the page's one client island                built
  components/chat/     the answer, the progress trail, the client              built
  components/shell/    section 7's three-column frame at all four widths:
                       the rail (132px, 38px icons from 1024), the Ask rail
                       (docked from 1280), AskButton below it, AskHeader's
                       expand/collapse pair, the palette control, 5 icons,
                       and BrandToggle -- the wordmark is the rail's own
                       control, in the corner above the rail            built
  lib/board.ts         which of the five renderings a row gets, what each cell
                       holds, the row comparator, the one timestamp reading in
                       the frontend, and -- since Unit 36 -- `asOfMix`, whether
                       the page-level envelope stands for every price behind it.
                       Decided by **kind** rather than by distance, over the same
                       contributing set `domain/valuation` reduced              built
  lib/theme.ts         the palette cookie, tri-state: null means follow the
                       system, and the attribute must then be absent           built
  lib/prefs.ts         the two preference cycles, pure so they are testable    built
  lib/txn-form.ts      every decision the transaction form makes: which fields
                       a kind needs, which form and which kind the URL is
                       asking for, the outcome vocabulary mirrored from Python,
                       and the one label that is not the same question for
                       every kind -- a dividend's amount is cash per share and
                       not a trade price                                       built
  components/board/TxnForm.tsx  the form and, separately, the sentence saying
                       what the last submission did. Two components because a
                       write that **succeeded** closes the form, so a banner
                       living inside it would only ever show refusals          built
  lib/server/ledger.ts the catalogue read and the transaction post; every
                       amount crosses as the string it arrived as             built
  lib/instrument-form.ts  every decision the "add an instrument" form makes:
                       which venue the URL asks for, whether a venue's
                       vocabulary is a **choice** or a fact -- a one-option
                       control is not a control -- and the three separately
                       true sentences a create produces: what happened, whether
                       a history was scheduled, and whether the tick feed is
                       waiting on a streamer restart                          built
  components/board/InstrumentForm.tsx  the form, and separately the outcome.
                       Same split as `TxnForm`: a create closes the form, so a
                       banner inside it would only ever show refusals          built
  lib/server/instruments.ts  the venue read and the create post. No idempotency
                       key, unlike the transaction post -- `(exchange,
                       display_symbol)` is the identity, so the table is the
                       deduplication                                          built
  lib/money.ts         the only place allowed a JS number, and since Unit 38 the
                       whole of a chart's geometry: `plotSeries` projects x from
                       the stamps rather than from the point index, fits the
                       domain to the series, and returns the ticks both axes
                       need, plus where each extreme sits so it can be labelled
                       on its own point. Zero is no longer forced into the
                       domain, so a fill is two things: anchored at the axis its
                       height is a quantity, anchored at the frame it is a region
                       tint saying the whole window was a gain -- and the second
                       is only honest beside a labelled y axis            built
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
                       from the URL; the closed refusal vocabulary, whether a
                       contribution block would be a tautology, and the four
                       decisions resolution makes -- which geometry entry point
                       (`plotInput`), which tick label, which too-short sentence
                       and which provenance line. `RANGES` dropped `1H` in Unit
                       38: the endpoint still answers it, and a control whose
                       every activation does nothing is one the page must not
                       offer                                                   built
  lib/server/portfolio.ts  the two reads `/` and `/holdings` share, and the
                       three rules they are made under                         built
  lib/server/alerts.ts   the three reads and the one write, the reads issued
                       together so a refused detail cannot take the list down   built
  lib/server/holding.ts  the detail page's two data reads, issued together so
                       the ledger answers while the fold refuses               built
  app/reports/         the archive, one report, and a printable view that shares
                       `ReportBody` with it -- a second rendering is how a page
                       and its printout come to disagree                        built
  app/api/reports/     the CSV pipe. The **second** BFF route, and it earns that
                       by needing a `Content-Disposition` a server component
                       cannot send                                              built
  components/reports/  the figures as description lists, the one table that is
                       genuinely tabular, and "what this report does not say"
                       grouped by cause rather than repeated per field          built
  app/settings/        the five preference cards, one form each, and since Unit
                       30d-2 any pending proposal above them. The read comes
                       first and the seen-write follows the render, so a first
                       visit displays the forbidden tier and a reload does not --
                       and for a proposal that ordering is the clock that
                       eventually releases its `pref_key`                           built
  components/settings/ the card, the provenance line, and the three controls --
                       a choice, a tag list and free text, none of them a client
                       island. Plus `ProposalCard` since Unit 30d-2, the one
                       component rendered on two unrelated pages -- section 3.3
                       calls `/settings` and a report's end two positions for one
                       record, so a second rendering would be two places for it
                       to disagree                                                  built
  lib/proposals-view.ts  every decision a proposal card makes, shared because the
                       card is on two pages: `DECISION_OUTCOMES` and `STRENGTHS`
                       mirrored, `addedItems` (an addition names what it adds and
                       not the merged list it would produce) and `orphanOutcome`
                       -- every answer removes its own card, so the sentence saying
                       what happened has nowhere to render unless something puts
                       it where the card was                                       built
  lib/settings-view.ts every decision `/settings` makes: the two closed sets
                       mirrored from Python, which control a key gets, and
                       `unreachable` as its own sentence rather than as an
                       unrecognised answer                                          built
  lib/server/preferences.ts  one read and four writes; `markSeen` and
                       `markProposalSeen` fail silently, because the degradation
                       points at the cautious answer -- a card not recorded as
                       shown is simply shown again -- and `decideProposal` does
                       not, because somebody pressed a button                       built
  lib/reports-view.ts  every decision `/reports` makes: the two reason sets
                       mirrored from Python, whether a figure is a ratio or an
                       amount, whether prose is absent or merely unwritten, and
                       `isRefusal`, which asks what `available` **is**           built
  lib/server/reports.ts  the two reads, issued one per route rather than
                       together: a list and a detail are two pages here          built
  lib/table-widths.ts  the holdings column budget: measured `ch` allowances,
                       the symbol floor, and both tier thresholds as sums.
                       A value rather than seven literals in a className,
                       because nothing was adding them up                  built
```

## 5. The sixteen components

One line of responsibility each.

| Component | Responsibility | Status |
|---|---|---|
| `market_clock` | Sole owner of trading-day and session logic; supports multiple sessions per day (A-share and HK lunch breaks) | partial (sessions, including both lunch breaks, US half-days and DST -- all of it **data** rather than logic, because the capture stores each date's bounds already resolved to UTC. Counting arrived in Unit 26b with its callers: `sessions_between` and `last_settled_session`. `previous_trading_day` was named beside them and is **not** written -- nothing needed it, and `sessions_between(x, d, d + 1) == 0` answers the same question. Two clock rules and they must not be merged: `trading_day_of` anchors on the last session to have *opened*, `last_settled_session` on the last to have *closed*, and mid-session they differ by a day) |
| `providers/*` | Adapt each external feed to one internal shape; the only abstraction point in the codebase | partial (two websocket feeds, and since Unit 35 both run **at once** in separate processes -- which is what turned "two implementations behind one seam" from a claim into something exercised. Three REST sources exist but there is still no BarProvider protocol. Since Unit 40 the mapping from a **venue** to its two sources is written down once, in `domain/venues`, rather than being decided per migration -- which is also what makes the free tier's symbol cap enforceable at the moment an instrument is created rather than at the moment the socket reconnects) |
| `ingest_stream` | WebSocket ticks to last price and minute bars | built (two concurrent instances since Unit 35, and its correctness now rests on where its instruments come from rather than on being alone. `TickPipeline` holds no module-level state, the Lua CAS is per `lp:{id}` and server-side, and `minute_bar`'s upsert is a column-wise merge -- all three were already multi-writer-safe. What is **not** safe is two feeds over one instrument: the merge would add `volume` and `tick_count` from two providers reporting the same trades and `src` would name whichever wrote last, so the row would describe neither. Disjointness is a property of `instrument_alias`, so it is asserted by `tests/contract/test_instrument_aliases.py` rather than trusted) |
| `ingest_poll` | REST polling with an explicit fallback chain | partial (crypto dailies, US equity dailies in both adjustments, and FX; still not a fallback *chain* -- three sources that each own their instruments is not two sources that can answer for the same one) |
| `ledger` | Fold transactions into positions; average-cost method | partial (four of seven `txn` kinds; the other three and a reversal raise rather than skip -- and since Unit 39 that refusal is also the form's **vocabulary**: `ENTERABLE_KINDS` is `FOLDABLE_KINDS` and not the column's CHECK, because one `transfer_in` entered by hand is a perfectly legal row that puts every page folding this ledger into its whole-page refusal state. Correction is still unbuilt and is a domain gap rather than a UI one: a reversing row has a rule that must not be applied, and undoing one properly is order-dependent in a way the four rules are not) |
| `valuation` | Value positions, period P&L, FX conversion at historical rates | partial (current valuation with an explicit refusal where no rate exists, and period P&L in `domain/series.py` -- each day converted at **that day's** rate. What remains is realized P&L at each transaction's own rate) |
| `risk_model` | Volatility, drawdown, anomaly scoring. Three components, zero prediction | partial (EWMA volatility, the anomaly score, and six of the eight portfolio metrics **implemented** -- and since Unit 27 **persisted** once a day, so a metric has a history and a threshold can be asked "for how long" -- how many a given call can state depends on its data, and each refusal carries its own reason from one of three closed sets. No GARCH, because `arch` costs a measured 221MB against the 198MB this project already refused; no drawdown, which has no consumer until the `drawdown-diagnosis` skill; and the two unimplemented metrics are `beta_vs_benchmark` and `benchmark_sigma_percentile`, whose blocker halved in Unit 34: `SPY` had no `instrument_alias` and therefore no source, and now has an `alpaca` one and three years of both series. What is left is the code -- both refusals are still unconditional literals -- so this is a prerequisite removed rather than a metric gained, and saying which is the difference between a day's work and a day's wait) |
| `alert_engine` | The alert state machine, its rule evaluation, and what this build can evaluate at all | partial (the machine is complete and `ACKED` finally has a producer; one of four rule types is evaluated, on two of its four references -- and `capability` now says which of three reasons refuses the rest) |
| `outbox` | Transactional outbox; exactly-once-observable notification | built (and since Unit 28 the 20-second window has something to wait for. The narrative is merged by a compare-and-set on `state`, so a paragraph that arrives after the mail is **dropped and logged** rather than forced -- the design's one otherwise-silent failure mode. Unit 29d gave it a second channel and a second window: five minutes for a report, sized for **one** attempt because `run_turn` is total and the narrative job never retries, and short enough that `fin_outbox_pending` does not acquire a standing exception. A report mail carries `alert_event_id IS NULL`, so it is invisible to the alerts page by construction -- and to any teardown that scopes itself through `alert_event`) |
| `report` | Deterministic facts plus regenerable narrative | partial (**facts built**: every section of the 2.1 schema present, five of them carrying a reason token because this build has no producer -- no benchmark series, no drawdown evaluator, no IRR solver, no FX attribution, and a staleness list that has nothing to refer to in a closed period. Frozen at `facts_ready` by a compare-and-set. **Narrative built**: a fixed pipeline with no tools, grounded by `verify_within` against the rendered figures table rather than against a transcript, published under a write-once `delivered_narrative_id` so regeneration is an A/B version and never a replacement. Its failure policy is a third one -- neither chat's withheld prose nor the alert's dropped paragraph, but a report that stops at `facts_ready` with every figure standing. **Surface built**: three read endpoints, the archive and one report at every width in both locales, a printable view sharing one renderer with the page, and a four-column CSV that keeps full precision where the page rounds. **Delivery built**: `agent_report` writes the mail in the freeze's own transaction, carrying the whole figures table and the sentence it needs if no analysis ever arrives, so section 2.6's requirement that `facts_ready` still produces a mail is structural rather than a branch. **Preferences built** (Unit 30c): facts 1.2.0 freezes the snapshot, an attributable `report_focus` decides two weekly fields, and the narrative reads segment [5] out of the frozen document. **Backfill built**: twelve closed months on demand, zero mail, and the three fields section 2.5 says a backfilled report cannot state are already right without a backfill-only code path -- `alerts` asks the job log rather than the caller. Block 07 section 2 is closed) |
| `agent_tools` | Validate, call, serialize. No calculation | partial (four tools over data that exists, plus `context_retrieve` and -- since Unit 31 -- `load_skill`, the second tool that wraps no service and the second written-down exception to the result envelope: it returns instructions, and an `as_of` on a method would be a timestamp a model could quote as a figure. Its `body` is one string on purpose, because `harvest` reads number-like leaves and a markdown document is not one; split into lines or sections, every example figure inside a SKILL.md would become a value the model may cite as though a tool had returned it. `get_period_pnl` is served by `/v1/pnl` rather than by a tool of its own; `get_instrument_history`, `get_news`, `get_user_preferences` and `search_instruments` remain) |
| `agent_runtime` | Tool loop, budget, context assembly, compaction, replay, the preference snapshot -- segment [5] had no producer until Unit 30a -- and, since Unit 31, segments [2] and [3], which had been wired blanks since Block 04 | partial (loop, budget, context, replay regime A, verification, run persistence, compaction layers 1 and 3, the three-tier skill loading with tier 3 deliberately absent, and two provider clients behind one unchanged seam, chosen per `trigger` rather than per deployment -- `chat` gets the one that answers while somebody waits and `report` the one whose reasoning is worth 180 seconds, measured on a turn rather than on a smoke test. A fourth trigger, `alert_enrich`, is the first turn **nobody asked for**, and it is held to the same audit standard for that reason rather than a lower one: a real `agent_run`, a priced budget, an `llm_trace`. `report` is the second such turn and the first to make the correction retry reachable at all -- which is what found `_append_repair` hard-coding *"the tool results above"* into a pipeline that offers no tools. `TurnContext.repair_instruction` is now a field and chat's sentence is its byte-identical default. Its budget writes "no tool calls" as `max_tool_calls=1`, because 0 is already violated at the loop's first checkpoint -- and that same off-by-one makes the correction retry unaffordable, which is the behaviour Block 07 asks for. Layer 3 **is** `context_retrieve` -- that is Block 04 section 4's own numbering -- so the one absent layer is 2, the reversible summary, whose hard part is that a summary must restate no number) |
| `numeric_verify` | Check every number in model output against the tool transcript | partial (L1-L3, the tolerance model, a `channel` on the boundary finding because two channels now run it, and both halves of the failure path -- one correction retry, then the prose is withheld; L4's async judge waits on Block 08. Two entry points now, and the second is not a reuse of the first: `verify` grounds a number in a tool transcript through `renderings`, which admits x100, x0.01, both signs and both roundings, while `verify_within` grounds it in a string a person is about to read, where a scale change is a different number rather than a rendering choice. Also the first code anywhere on the product boundary -- a phrase set refusing direction, recommendation and forecast -- deliberately narrow, and narrowed twice by tests that caught it refusing correct sentences) |
| `evals` | Frozen, versioned evaluation across three regimes | partial (**Regime 3 mode A built**: a frozen world, a case format whose loader refuses an unknown key, three golden cases and seven tests about the harness itself -- including one that watches a case go red, because an eval suite that cannot fail is this project's oldest defect in a new hat. The world is the load-bearing part and it is not in the design doc: mode A replays fixed prose against live prices, so the ledger, the instruments, the bars, the Redis keys **and the clock** all have to belong to the case. The clock was the only one that could not be pinned from outside, which is why `default_registry` now takes a `now`. Regime 1 is mostly built under other names -- property tests, the FSM enumeration, the gates -- and its named gaps are an AkShare fixture for a provider with no code, a 429 and an empty-response fixture, and L4. **Regime 2 is unbuilt** and blocked on a decision rather than on work: it wants GARCH as the candidate model, `arch` is a measured 221MB this project refused twice, and `risk_model` has no loss function or backtest of any kind. Mode B, the rubric judge, the matrix and the release pipeline are all unbuilt) |
| `web_api` | REST plus chat SSE; runs no scheduled work | partial (chat SSE, the run-fetch endpoint, positions / accounts / pnl / holdings / txn / alerts / reports / preferences / instruments, the alert acknowledgement -- **the first write**, so `FIRING -> ACKED` has a trigger at last -- and since Unit 30b the preference write and the seen write. Unit 39 adds the sixth write and the first that changes what the user owns: `POST /v1/txn`. Its ten outcomes are all 200s with a token and only a malformed *shape* is a 422, which is the split this API has now drawn four times -- a rule about ledgers is an answer and a broken client is not. Unit 40 adds the seventh -- `POST /v1/instruments` -- and with it `GET /v1/venues`, so the catalogue can grow without a migration. That write is the first whose refusal has to **roll back**: the instrument row exists by the time an alias can collide, and a returned token would have committed an instrument with no source. Watchlist and rule creation remain, and so does every form of correction: `fold_positions` refuses a reversing row, so an edit or a delete is a domain gap before it is a UI one) |
| `ui` | Six pages, two display rules, bilingual copy | partial (**seven** routes now, which is every page either of the project's two six-page lists names -- the brief's section 7 shell and `docs/blocks/06-frontend.md` section 4's are different sets, and `/settings` is only in the second. All of them inside section 7's three-column shell: a nav rail with the scope switcher at its top, and an Ask rail reusing `ChatClient` **unchanged** at 320px, which is the claim `page-ask.md` makes about one component at two widths -- docked from **1280**, moved up from 1024 in Unit 24 because that band overlapped text rather than scrolling as the brief had accepted, so the claim is now exercised over a narrower range. Both display rules exercised in all five renderings; design tokens, both modes, self-hosted faces, primitives. The palette is three icon buttons rather than a cycle, so follow-the-system is directly selectable, and the write path is measured by submitting the form -- including the transition that **deletes** the cookie. `/reports` closes the list in Unit 29c: the archive, one report, a printable view and a CSV, with the closed set of reason tokens rendered as a **grouped** block rather than repeated per field -- eleven withheld figures on a real report turn out to be six causes. Still absent: the rail's status block, because streamer liveness and tick age have no HTTP surface; and alert rule creation and deletion, blocked on a design decision about whether a rule belongs to a user or an account. `/settings` closes the second list in Unit 30b: five cards, one form each, no client JavaScript, and the provenance line that is the only place in the product where a reader can see what the assistant has been told about them -- structural rather than coloured, because hue is the direction of money. Watchlist tier management is on that page in the design and has no endpoint. Unit 30d-2 puts the proposal card on two of the seven and leaves the printable view without it -- a confirm button on paper cannot be pressed, and rendering the card **is** the write that starts its expiry clock, so a print preview would spend the reader's one first viewing. Unit 36 gives the page-level `as_of` its own component and a second line: the envelope is the oldest contributing price, which is correct and which every night after the US close reads as a broken timestamp beside a live crypto row -- so it now says it is a minimum, over how many priced holdings, and where the newest of them is. Structural, because hue is the direction of money. The holding detail page stopped dating one instrument by the whole portfolio's envelope in the same change. Unit 38 gives the P&L chart the axes it never had -- a domain that fits the series rather than one padded to include zero, y labels on a round grid step, and an x projected from the stamps so a withheld day leaves a gap. With an axis to read against, the text around the chart could go: the extremes moved onto the points that produced them and a daily range lost its heading, both of which were repeating what the axis now says. It also takes `1H` out of the range control, because a refusal no collection lifts makes that segment a control whose every activation does nothing. Unit 39 adds no route and gives `/holdings` the first control in this product that changes what the reader owns: a transaction form, still with **zero** client JavaScript. That is what shapes it -- choosing a kind changes which inputs are drawn and there is nothing to redraw them, so the kind is a link and lives in the URL beside the sort and the filter. It appears on the empty-portfolio branch too, which is the branch where it matters most: until now the honest answer to an empty account was a seed script. Unit 40 puts a second form in the same panel -- add an instrument -- and the panel's **title** follows whichever is open, because one headed for one of its two controls hides the other) |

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
  column. One `X-Trace-Id` must grep out the full chain across every process.
- **Errors are RFC 9457 `application/problem+json`.**

### LLM boundary

- **The LLM never computes a number.** Every figure is produced by `domain/`,
  returned through a tool, and read by the model.
- **Tools contain no calculation logic.** The single recorded exception is
  `context_retrieve`, which reads the `agent_tool_call` table.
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
  time.
- **Summaries never restate specific numbers**, or they become permanent "facts"
  with no `as_of`.
- **Within one thread the tool list, the skill index and the preference snapshot are frozen** --
  prefix cache reuse, and zero instruction conflict. Freezing them is necessary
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
Unit 23   volatility, the anomaly score, and an absence that
          must not borrow another absence's name              done
Unit 24   two defects that withheld a correct answer, a
          budget that could not stop its own request, and a
          column budget that does not fit its container      done
Unit 25   the trigger picks the provider, and a smoke test
          that measured the connection instead of the turn   done
Unit 26a  sessions, captured once rather than depended on,
          and the lunch break a design doc left open         done
Unit 26a-2 the calendar decides what can be evaluated, and
          the trading day stops being the UTC date           done
Unit 26b  counting sessions, and a stand-in that turned
          out to be three different rules sharing a name     done
Unit 27   the portfolio metric a rule can be about, the
          first prerequisite chain, and a duration that is
          a round multiple of a day                         done
Unit 28   the alert narrative, a paragraph that may
          introduce no number, and a prompt that asked
          for two things nothing checks                     done
Unit 29a  the report facts, a return whose denominator
          was wrong by a factor of ten, and a period
          boundary that must not move                      done
Unit 29b  the report narrative, one string three
          consumers share, and two sentences that
          named a channel the pipeline does not have  done
Unit 29c  the report surface, the first resource with
          a surrogate id, and six defects only
          rendering it could find                     done
Unit 29d  the report mail, a window sized for a retry
          that cannot happen, and eight jobs an old
          worker killed                               done
Unit 30a  the preference a user never expressed, and
          a startup step that logged into a void     done
Unit 30b  the surface two prompt tiers had no
          producer for, and a page spec that did
          not exist                                 done
Unit 30c  a preference that shapes a report, and
          the sentence a report cannot say          done
Unit 30d-1 the preference a model proposes, and a
          marker the checks could not see           done
Unit 30d-2 the card, and three sentences only
          rendering it could find                   done
Unit 31   the skills layer, a gate whose best
          check had never run, and a repair the
          budget could not afford                   done
Unit 32a  the world a replayed answer needs, and
          a tolerance that would have forgiven
          a hundredfold                             done
Unit 33   the third of the contract suite CI had
          never run, and two tests that needed a
          database with history                     done
Unit 35   two streamer processes, an identity nothing
          can contradict, and an instance that reached
          the status but not the heartbeat            done
Unit 34   a trading day the poller asked for and
          was refused, a job that called that a
          success, and five instruments            done
Unit 36   an envelope that was right and read as
          broken, and a page that dated one
          holding by another one's quote          done
Unit 37   a legend swatch that identified
          nothing, and a palette that is
          measured rather than chosen             done
Unit 38   an axis that was the point index, a
          fill that measured nothing, and a
          control that could not succeed          done
Unit 39   a hand-written transaction, and a
          subtraction the frontend is not
          allowed to do                           done
Unit 40   an instrument the seed never had, and
          a closed set of exchanges that was
          two sets that disagree                  done
```

Unit 38's own record deferred "auto-refresh" to a Unit 39 that does not exist:
the number was reassigned before either was built, and auto-refresh is owed
without one. What 39 turned out to be is the write above -- `txn` had a single
writer, a seed script, so "change what I hold" had no answer anywhere in the
product.

Each unit's own record -- what it built, the defects it found, and what it
deliberately did not build -- is [UNITS.md](UNITS.md), one section per unit,
**newest first** -- the reverse of the order above, so the most recent unit is
the one a reader meets without scrolling. It is deliberately not imported by `CLAUDE.md`: a finished
unit's findings are read when they are relevant, not held resident.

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

Deliberately deferred, with reasons:

- **`market_clock` landed in Unit 26a, and not the way this section planned.**
  The deferral was never about the calendar being hard; it was about
  `exchange-calendars` costing a measured +198MB (315MB -> 513MB) for zero
  consumers, and about a hand-written calendar rotting, since A-share holidays
  are announced yearly by the State Council with no derivable rule. Block 01
  settled it by accepting the cost and raising the image budget.

  The third option is what shipped: run the library **once**, in a dependency
  group neither CI nor the image installs, and commit its answers as
  `app/domain/calendar_data.py`. Measured after: the backend image reads 320MB
  by `docker image ls`, the same method the 315MB and 513MB figures were taken
  with, and `pandas`, `numpy` and `exchange_calendars` are all absent from it.

  Rot is answered by `VALID_THROUGH`, which is read from each calendar's own
  `last_session` rather than chosen. That distinction is not theoretical: the US
  calendars reach 2027-08-19 while XSHG stops at 2026-12-31, because the library
  declines to claim State Council holidays nobody has announced. Past its own
  horizon the module refuses **loudly** -- `beyond_valid_through` is a token, it
  reaches the alerts page, and it reaches the agent's environment segment as
  `XSHG unknown (beyond_valid_through)` rather than as `closed`.

  26a deliberately changed no verdict: it swapped
  `services/alerts.CONTINUOUS_EXCHANGES` for `market_clock.is_continuous` and
  every seeded instrument resolved as before. **Unit 26a-2 is the behaviour
  change**, and it landed differently from how this paragraph first described it.
  Coverage did not become `capability`'s third parameter; it became a
  precondition of the target, asked by the caller and composed with the rule
  verdict by `evaluability`. Keeping the calendar out of `capability` is what
  lets that function stay a decision table over what the codebase has written --
  a verdict that moved with a captured artefact and today's date would not be
  one.
- **A forced reconnect against a real endpoint.** The unit tests cover "the
  socket ended, redial", but no real drop has been provoked. Waiting for one is
  cheap; simulating one well is not.
- **Alpaca landed in Unit 19** on a paper-trading credential, with three years of both
  adjustment series for the six equities. AkShare is still unscheduled. Frankfurter and
  Binance's REST klines landed with `ingest_poll` in Unit 11, both keyless.
- **A settled close older than 14 calendar days is refused**
  (`staleness.CLOSE_MAX_AGE_DAYS`). The last of the day-count stand-ins, and
  Unit 26b left it deliberately rather than by omission. Its sibling
  `REFERENCE_MAX_AGE_DAYS` became `REFERENCE_MAX_MISSED_SESSIONS = 3`; this one
  did not, because what blocks it is not the calendar. `close_within_window`
  takes an **age in seconds**, and no number of seconds becomes a session count
  -- that needs the bar's own date and a `now`. Changing the signature reaches
  `freshness`, `StalePolicy.judge`, both `display_freshness` callers and
  `services/market.price_points`; and past all of it XSHE keys both threshold
  tables and has no captured calendar at all, so the calendar-day rule survives
  underneath as the uncovered-venue fallback whatever else happens. The change
  adds a path beside the constant rather than removing it.

  One good thing about the gap: the two counts are now in different units, and
  two counts in different units cannot be quietly aliased.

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

It is an index. Each row names the change that triggers a check and the files or
symbols to check; the `why` link goes to that row's own section in
[DEPENDENCIES.md](DEPENDENCIES.md) -- the defect that made the row necessary, and
what collapsing the distinction costs. A row whose whole check fits on one line
carries no link, because there is nothing further to say.

| Change | Also check | Why |
|---|---|---|
| `alert_rule` schema | The `evaluate_alerts` job; the alerts page; `services/alerts._rule_from_spec`, which maps each type's threshold and hysteresis field names onto the engine's one pair | -- |
| **A second writer on `alert_state`** | `store/alerts.upsert_state` -- pass `expect` and act on the return; the `continue` must skip the `alert_event` append and the `outbox` insert too | [why](DEPENDENCIES.md#a-second-writer-on-alert_state) |
| **A rule type, a reference, or anything that changes what can be evaluated** | `domain/alert_engine.capability` and `evaluability`, and the closed **six**; `EVALUATED_RULE_TYPES`, `EVALUATED_REFERENCES` and `EVALUATED_METRICS`; `CALENDAR_VERDICTS`, which must cover every `market_clock` coverage token; `services/alerts._SKIP_MESSAGES`, which is read inside a log call so a gap kills the job rather than the target; copy in both catalogues. Deliberately **not** `store/alerts.MINUTE_RULE_TYPES` | [why](DEPENDENCIES.md#a-rule-type-a-reference-or-anything-that-changes-what-can-be-evaluated) |
| **A chip, a state, or any other thing `/alerts` renders** | `frontend/lib/alerts-view.CHIP_TREATMENTS` as a value, and `frontend/tests/alerts-view.test.ts`; glyphs live in `frontend/messages/` | [why](DEPENDENCIES.md#a-chip-a-state-or-any-other-thing-alerts-renders) |
| **A client island on a server-rendered page** | Pass `messages`, never a `Translate` function; a server component may import a *component* from a client module and nothing else. Shared values go in `lib/` | [why](DEPENDENCIES.md#a-client-island-on-a-server-rendered-page) |
| **A live figure on a page that otherwise ships no client JavaScript** | Decide it knowingly; the island owns the clock and nothing else. The arithmetic takes `now` in `lib/alerts-view.ts`; instant parsing is `money.secondsUntil` / `secondsSince` | [why](DEPENDENCIES.md#a-live-figure-on-a-page-that-otherwise-ships-no-client-javascript) |
| **A write on this API, or a form in the frontend** | A server action in `app/actions.ts`, not a second BFF route; idempotency belongs in `domain/`; verify by posting the form's own action id with **no** `Next-Action` header; the redirect carries the scope | [why](DEPENDENCIES.md#a-write-on-this-api-or-a-form-in-the-frontend) |
| **A transaction somebody typed in** | `domain/ledger.check_entry` and `signed_quantity` -- the four CHECKs of migration 002 mirrored, and the sign applied where the convention lives, never in a browser. The form's vocabulary is `ENTERABLE_KINDS` (= `FOLDABLE_KINDS`) and **not** `txn.kind`'s CHECK: one hand-entered `transfer_in` is a legal row that blanks every page folding this ledger. `currency` comes off the instrument and is not a field. `insert_txn` returns the id or **None** and the caller acts on it -- a replay is a thing that happened, and an append-only table has no correcting record for two entries where somebody typed one. `external_id` is generated when the form is **rendered**, or the idempotency silently does not exist. Every amount and both ids cross the wire as **strings**: a `Decimal`-annotated body field accepts a JSON float, and `Number()` is a restricted global in the frontend. And a split writes one row for one account -- fanning it out is this code deciding which of somebody's accounts a corporate action touched | [why](DEPENDENCIES.md#a-transaction-somebody-typed-in) |
| **An instrument somebody added** | `domain/venues.VENUES`, which is narrower than **both** staleness tables and than `calendar_data.VALID_THROUGH` -- those two disagree with each other, and neither asks the question that matters, which is whether this build has a **provider**. Three gates, all at the write door: the venue; the feed's symbol cap counted with the *same* `is_active` filter `aliases_for` uses, because the existing check fires at subscribe time and takes the whole connection with it; and one tick feed per instrument -- a **second** check beside `test_instrument_aliases`, which reads the seed migrations and must keep doing so. Aliases are **derived** from the venue and the body has no `src` field. The currency is a closed set per venue and not a derivation, because on CRYPTO the quote asset belongs to the pair. `AliasConflict` **raises** so the transaction rolls back: the instrument row is already written and `ON CONFLICT DO NOTHING` errors at nothing, so a returned token would commit an instrument with no source. No `watchlist` row, ever. And `backfill_instrument` is enqueued in the create's own transaction, `trading_day` NULL, keyed on the instrument -- and **not** enqueued on `already_exists` | [why](DEPENDENCIES.md#an-instrument-somebody-added) |
| **An alert's identity, in a URL or anywhere else** | The (rule, instrument) **pair**, never a surrogate id; `frontend/lib/alerts-view.parseSelection`; `events_for` matches the NULL instrument with `IS NOT DISTINCT FROM` | [why](DEPENDENCIES.md#an-alerts-identity-in-a-url-or-anywhere-else) |
| **Which rules a user has, and what state they are in** | One producer: `services/alerts.get_alerts` is rule-first and `services/market.get_alert_status` narrows it. Changing the tool's shape bumps `TOOLSET_VERSION` | [why](DEPENDENCIES.md#which-rules-a-user-has-and-what-state-they-are-in) |
| **A count or a duration a renderer prints** | Absence and zero are different claims and JSX loses one of them: `fired_today` is nullable and never `0`. `firedTodayLabel` and `subjectKey` own the choice; a frozen sentence ships with `last_reason_at` | [why](DEPENDENCIES.md#a-count-or-a-duration-a-renderer-prints) |
| **A facts field, or anything that changes what a report can state** | `services/report.FACTS_VERSION` and `FACT_UNAVAILABLE_KINDS`, which is **composed** from `risk_model.METRIC_UNAVAILABLE_KINDS` and `performance.TWR_UNAVAILABLE_KINDS` rather than restated; the `FactsV1` TypedDict tree and its recursing key-set test; a message key in **both** catalogues before the token can render. Adding an optional field is a **minor** bump and stays A/B comparable; changing a field's meaning or removing one is **major** and breaks it -- and the added field must be `NotRequired`, or every stored document under the previous minor fails response validation with a **500**. And `services/report._REASON_TEXT`, whose key set must **equal** the token tuple: a token with no phrase renders as itself, which reads as deliberate rather than as a gap. `missing_bars` holds instrument **symbols**; the name says dates and two renderers believed it. A field a **preference** decides is the same contract plus one rule: only an attributable tier may move it, and the document records which reading shaped it or two reports of one period kind differ for an invisible reason | [why](DEPENDENCIES.md#a-facts-field-or-anything-that-changes-what-a-report-can-state) |
| **A figure a narrative is allowed to write** | `services/report.render_facts` is the **only** producer of that string, and it has three consumers -- the model's user message, `verify_within`'s whitelist, and the mail body. A figure printed in a form the extractor reads differently is refused the moment a model copies it correctly, and the log cannot tell that from a hallucination. Render **both** forms of a ratio; quantize, because `facts` keeps eighteen places and a reader cannot | [why](DEPENDENCIES.md#a-figure-a-narrative-is-allowed-to-write) |
| **A second writer on `report`** | `store/report.freeze_facts` -- one statement, and the freeze is a `WHERE` clause on its `DO UPDATE`. There is no CHECK and no trigger, so a caller issuing its own `INSERT` silently removes Block 02's immutability rule. **Act on the returned `wrote`**: an already-frozen period is the ordinary answer on a catch-up run | [why](DEPENDENCIES.md#a-second-writer-on-report) |
| **A second narrative for one report** | `store/report.publish` is a compare-and-set on `delivered_narrative_id IS NULL` and status `facts_ready`, and the caller must **act on its return**. `report_narrative` is append-only, so regeneration is a new `version` and the delivered pointer does not move -- that pointer is the control in every A/B comparison. A withheld summary writes no row at all, which `narrative text NOT NULL` enforces | [why](DEPENDENCIES.md#a-second-narrative-for-one-report) |
| **A reporting period's bounds, or a new period kind** | `domain/report_period.py`. Bounds are **Gregorian and touch no calendar**, because `period_start` is part of `UNIQUE (user_id, period_kind, period_start)` and a session-derived bound moves when the capture is re-run -- admitting a second document for one July. `sessions_count` is the only thing here that reads the capture, and `PERIOD_CALENDAR` is a closed map that refuses an unknown base currency | [why](DEPENDENCIES.md#a-reporting-periods-bounds-or-a-new-period-kind) |
| **Reading `portfolio_metric` from anywhere that is not the evaluator** | Three reads, three callers, none interchangeable: `on_date` (the evaluator's exact day), `latest` (a page's best answer), `on_or_before` (a report's, because a Gregorian period end lands on a closed day about two months in seven). An exact read in a report says `metric_not_computed` and sends somebody to a job queue that was working | [why](DEPENDENCIES.md#reading-portfolio_metric-from-anywhere-that-is-not-the-evaluator) |
| **`outbox.payload` fields** | `services/outbox.build_message`, and `store/outbox.NARRATIVE_STATUSES` -- the payload is `jsonb` with no CHECK, so that tuple is the only constraint there is. A second writer on a queued row uses `attach_narrative`'s compare-and-set and **acts on the return**: a mail is not editable after it is sent | [why](DEPENDENCIES.md#outboxpayload-fields) |
| **Anything that enqueues a report mail** | `agent_report`, in the freeze's own transaction and never `report_narrative` -- delivery must not sit behind the one step allowed to fail. `outbox.REPORT_NARRATIVE_WINDOW`, **not** `NARRATIVE_WINDOW`, and sized for one attempt because `run_turn` is total and that job never retries. `alert_event_id` stays NULL, so `tests/e2e/conftest.py` needs its own statement. The dedup key is the period's natural identity, never `report.id`. A backfill enqueues nothing, asserted on an **unscoped** count | [why](DEPENDENCIES.md#anything-that-enqueues-a-report-mail) |
| **A mail whose optional half may never arrive** | Two channels, two answers: an alert's absence is silent, a report's says so. `services/report.NARRATIVE_FALLBACK` travels in the payload because whoever discovers the failure may be a job that never ran, and the branch must fire on **`pending`** -- the likeliest of the three, and the one nobody set | [why](DEPENDENCIES.md#a-mail-whose-optional-half-may-never-arrive) |
| Adding an `outbox` channel beyond email | `services/outbox.build_message`, and that channel's own length cap and markup flavour | [why](DEPENDENCIES.md#adding-an-outbox-channel-beyond-email) |
| `daily_bar` / `adjust_kind` | `risk_model` inputs; the `drawdown-diagnosis` skill; `adjust_kind` as a **required keyword** at every reader; `services/partitions.ensure_months` before any bulk write | [why](DEPENDENCIES.md#daily_bar--adjust_kind) |
| **A second adjustment series for an instrument** | `domain/types.ADJUST_KINDS`; the two series must be **fetched together**; Alpaca's `back` is total-return, and crypto has no `back` at all | [why](DEPENDENCIES.md#a-second-adjustment-series-for-an-instrument) |
| **A market-data provider's feed or tier** | Measure the boundary rather than reading it; keep a refusal on the better feed **loud**; capture both the 200 and the 403 in `fixtures/providers/` | [why](DEPENDENCIES.md#a-market-data-providers-feed-or-tier) |
| **A provider that needs a credential** | `rest_client(headers=...)`, one client per source; `ingest_poll.source_headers` returns `None` and never `{}` | [why](DEPENDENCIES.md#a-provider-that-needs-a-credential) |
| **A price in the demo ledger** | `tests/contract/test_demo_fixture.py`; every dated amount must be a price that instrument really traded at, read off `daily_bar`; the unverifiable set stays empty | [why](DEPENDENCIES.md#a-price-in-the-demo-ledger) |
| **An intraday series, or a second one** | `domain/series.intraday_series`: fold the ledger **once**, pick the session from the data, carry sparse minutes forward from the close strictly before it; `gaps()` answers `None` for a day that is not a candidate | [why](DEPENDENCIES.md#an-intraday-series-or-a-second-one) |
| **A second long-lived process of an existing kind** | `heartbeat.key`'s instance component and `heartbeat.STREAMER`; `stream_status.INSTANCES` / `instance_of` / `status_key`, and the instance goes in the **key** rather than in the record -- a field would be overwritten by the second publisher and the last writer's `source` would win. Derive the identity from the setting that already picks the feed; a free-form name beside it is a lie nothing catches. `_runloop.run` takes the instance **and** validates `role in ROLES`, and it must reach `beat` and not only the caller's own publishing -- the probe resolves one instance and reads both keys under it, so a per-instance status beside a bare-kind heartbeat is a process that runs and reports as never started. The probe's argv stays the **kind**, so every service's healthcheck line is identical and the instance comes from the container. `/metrics` enumerates `settings.declared_streamers` -- **declared, not scanned**, because only a tracked list can be pinned against compose -- with the loop **inside** the helpers, or `_render` emits a second `# HELP` and the exposition is invalid | [why](DEPENDENCIES.md#a-second-long-lived-process-of-an-existing-kind) |
| **A minute-bar writer** | `upsert_minute_bars` is a column-wise merge, so one `src` per window -- and since Unit 35 the premise is one writer **per instrument** rather than one writer at all, owned by `instrument_alias` and asserted by `tests/contract/test_instrument_aliases.py`; `scripts/backfill_minute_bars.py` refuses loudly; `tick_count` is the venue's own count | [why](DEPENDENCIES.md#a-minute-bar-writer) |
| **A series over time** | `domain/series.py`: fold **per account, as of every day**; the closes must be `raw`; a day that cannot be stated produces no point and is counted | [why](DEPENDENCIES.md#a-series-over-time) |
| **A range, a scope, or any other reason a window is withheld** | `services/portfolio.UNAVAILABLE_KINDS` and `lib/pnl-view.UNAVAILABLE_KINDS`, pinned by `tests/pnl-view.test.ts` against both message catalogues | [why](DEPENDENCIES.md#a-range-a-scope-or-any-other-reason-a-window-is-withheld) |
| **A read of `txn` for a person rather than for the fold** | `store/ledger.entries_for_instrument` and `LedgerEntry` -- a **second** read, ordered for display, returning every kind and every reversal | [why](DEPENDENCIES.md#a-read-of-txn-for-a-person-rather-than-for-the-fold) |
| **A refusal about a subject rather than a window** | `services/portfolio.SCOPE_UNAVAILABLE_KINDS`; a **200 with a token**, never a 404; the copy is per-page, so `pnl-view` and `holding-view` read the same tokens and write different sentences | [why](DEPENDENCIES.md#a-refusal-about-a-subject-rather-than-a-window) |
| **A row that is one tab stop** | One anchor per row named by `holding-view.rowAccessibleName`, `.row-link::after` in `globals.css`, `ROW_STATE_KEYS` for the copy. Measure the containing block, and hit-test a point inside the row | [why](DEPENDENCIES.md#a-row-that-is-one-tab-stop) |
| **A subject a figure is about** | `parseSymbol` refuses where `parseRange` falls back; `pnlHref` carries every other dimension; the options come from `positions[]`; a per-subject series is the same fold over a smaller ledger | [why](DEPENDENCIES.md#a-subject-a-figure-is-about) |
| **A chart of any kind** | The geometry lives in `frontend/lib/money.ts` -- `barWidth`, `plotSeries`, `divergingWidth`, `largestMagnitude`. No chart library, and hue only where the value is a direction of money | [why](DEPENDENCIES.md#a-chart-of-any-kind) |
| **A chart with an axis** | `plotSeries`, and three rules a later change undoes quietly: daily and minute are **two entry points** and never `at ?? day`; a fill anchored at the **frame** rather than at zero is a region tint and not a quantity, which is only honest while the y axis is labelled -- so `zeroY` decides both the anchor and whether the caller clips; and a series whose stamps fail their shape check loses its x **labels** as well as its projection. Text around the chart must not repeat what the axis says: the extremes are marked on their own points and a daily range has no heading, while a minute range keeps one because its labels are times of day. Tick labels are stamps out of the series, never interpolated, and they are HTML rather than SVG `<text>` because the plot stretches. `--grid` is its own token: a hairline that works between two rows of text measures as no grid at all across open space | [why](DEPENDENCIES.md#a-chart-with-an-axis) |
| Evaluation rhythm | **Nothing** in the state machine -- it uses timestamps, not counters, and Unit 27 exercised that at a daily rhythm. But a **rule's own durations** are wall-clock, so an exact multiple of the cadence loses to jitter: `cooldown_minutes: 1440` on a daily rule silently skips a day, and `max_per_trading_day` is checked first and is already that control | [why](DEPENDENCIES.md#evaluation-rhythm) |
| Adding or removing a provider | The `instrument_alias.src`, `daily_bar.src` and `minute_bar.src` value sets; the fallback chain; and `domain/types.MARKET_SOURCES`, which is an **allowlist** on purpose | [why](DEPENDENCIES.md#adding-or-removing-a-provider) |
| **Aliasing one instrument to a second live feed** | Two writers then share a `minute_bar` row, and `src`, `tick_count` and `volume` stop describing one feed -- the merge **adds** two providers' counts for the same trades. This was an unenforced sentence until Unit 35 gave it `tests/contract/test_instrument_aliases.test_no_instrument_is_streamed_by_two_feeds`, read from the **seed migrations** and not from the database, because hand-inserting such a row is the documented way to exercise Finnhub out of hours and a test that reddens during a recommended procedure gets deleted. `fixtures/ticks/dev.jsonl` covers every instrument both live feeds cover, which is why `streamer-replay` is profiled rather than default | [why](DEPENDENCIES.md#aliasing-one-instrument-to-a-second-live-feed) |
| **Anything a turn waits on** | The limit has to be enforced where the time is spent, not only between rounds: `core` wraps the model call in `asyncio.timeout(budget.remaining_ms / 1000)`, and a deadline reached mid-request is `budget_exceeded` and never `model_error` | [why](DEPENDENCIES.md#anything-a-turn-waits-on) |
| **A response the provider cut short** | `Completion.truncated` -- `max_tokens` is `budget_exceeded` and never an answer, its reason names the ceiling, and a fragment's tool calls are **not** invoked. Both clients already normalise onto that one value | [why](DEPENDENCIES.md#a-response-the-provider-cut-short) |
| **Anything that publishes a turn's prose** | The gate lives in `core._finish`, so every exit passes it, not in the one branch where the model stopped asking for tools. One `_withhold`; the stop reason is **composed, never replaced** | [why](DEPENDENCIES.md#anything-that-publishes-a-turns-prose) |
| The model or its fallback chain | `budget.PRICING` must hold every entry; `LLMClient.fallbacks` puts the rest of the chain on the seam so `Budget` prices it before the run opens; and whatever the client keeps **per round** has to survive the switch | [why](DEPENDENCIES.md#the-model-or-its-fallback-chain) |
| **A model call outside a user's own request** | Whose data it sends: `llm/factory.MODEL_SAFE_USER` and `may_reach_model`, refused **before** the client is built, at every driver. Every driver that answers a request pins `DEMO_USER = 1` off it; a driver reading its subject off data replaces that structure with a parameter, and section 6's boundary is what it silently widens. There are two such drivers now and the second sends more: a report's figures table **is** the portfolio, not a description of one. Also `_append_repair`'s closing sentence and `verify_within`'s `source_name` -- both named a channel the new pipeline does not have | [why](DEPENDENCIES.md#a-model-call-outside-a-users-own-request) |
| Adding an LLM provider | `KNOWN_MODELS` and `DEFAULT_MODELS`, checked against `budget.PRICING` by `tests/unit/test_llm_factory.py`; a `PROVIDERS` entry naming its credential field; its data terms in writing in `.env.example`; and the per-round question answered by a **captured pair** | [why](DEPENDENCIES.md#adding-an-llm-provider) |
| A provider's request or response shape | Capture before decoding, and capture the shape you are about to rely on rather than the one that is easy to get; `fixtures/providers/` | [why](DEPENDENCIES.md#a-providers-request-or-response-shape) |
| **A preference reaching a prompt** | Two channels since Unit 30c: `context.CHANNELS` and `_CHANNEL_COPY`, whose key sets must match, and chat's two sentences are the **byte-identical default** because segment [5] is inside the cached prefix. A report has no `conversation` row, so its snapshot is frozen in `facts` and read back from there -- never live, or two narratives on one report differ for a reason nothing recorded. `domain/preferences.ATTRIBUTABLE` and the five `TIERS`, whose key set must equal `context._TIER_PHRASE`'s -- a tier with no phrase renders as nothing, and on the forbidden tier that drops the warning which is the point of it. `proposed` is **not** a tier: it is excluded in `store/preferences.active_for`'s `WHERE`, and `tier_of` raises. The classification is `domain/` and the wording is `agent/`, so rewording is a `prompt_version` bump and not a changed rule | [why](DEPENDENCIES.md#a-preference-reaching-a-prompt) |
| **A preference a model proposes** | `domain/pref_annotation` owns the marker's body and its seven grammar refusals; `numeric_verify` owns its **outer** shape and must -- a marker it does not know is printed to the reader and has the user's own quoted digits read as the model's claims. `pref` is excluded from `_attach` and **not** from `verify_within`. The enforcing counterpart of the prompt rule is `store/conversations.user_message_quoting`: verbatim, in a `user` message, or nothing is written -- which is also where `evidence_message_id` comes from. Three closed sets, three owners: grammar refusals, `PROPOSAL_OUTCOMES`, `DECISION_OUTCOMES`, and none of them is `WRITE_OUTCOMES`. `no_change` compares the merged value **and** whether the active row is already attributable, because accepting a proposal arms no cooldown and that branch is the only thing stopping a model re-proposing for ever | [why](DEPENDENCIES.md#a-preference-a-model-proposes) |
| **A preference a person can write** | `domain/preferences.VALUE_KINDS` and `VALUE_CHOICES`, whose key sets must cover `PREF_KEYS` and the choice-kind keys **exactly**; `normalise` is `domain/` because `unchanged` compares a submission against a stored value and that is only meaningful if both went through it. `store.set_from_form` is four statements in one transaction -- the partial unique index means the old row leaves `status='active'` before the new one enters it. `WRITE_OUTCOMES` is a closed four, it is **not** extended by the proposal path's three vocabularies, and `unchanged` writes **nothing** -- but it compares the value **and the channel**, because adopting a default moves `source` to `form` and that is the change: comparing values alone made agreement with the default the one preference nobody could express. A label per vocabulary member in **both** catalogues | [why](DEPENDENCIES.md#a-preference-a-person-can-write) |
| **A proposal card** | `frontend/lib/proposals-view.ts` mirrors `DECISION_OUTCOMES` and `STRENGTHS` by hand and `frontend/tests/proposals-view.test.ts` pins both against **both** catalogues. One component on two pages, because section 3.3 calls them two positions for one record. `addedItems`, because `value` is the **merged** list and printing it after "add" says *add Defense, tobacco, coal* when two are already stored; `kind` and `choices` travel on the wire, or a card prints `short_term` at a reader. `orphanOutcome`, because every answer removes its own card and the sentence saying what happened lived on it -- declining otherwise changes nothing visible at all. The redirect target is **rebuilt** from a surface token, never posted: a path read out of a form field is an open redirect. And "later" is a sentence rather than a third button, because a control whose activation does nothing cannot be told from a broken one | [why](DEPENDENCIES.md#a-proposal-card) |
| **A preference the page renders** | `frontend/lib/settings-view.ts` mirrors `TIERS`, `ATTRIBUTABLE` and `WRITE_OUTCOMES` by hand -- `openapi.json` types both as bare `string` -- and `frontend/tests/settings-view.test.ts` pins all three against **both** catalogues. Read `attributable` off the wire and never recompute it from `tier`: the classification is `domain/`'s. `seen_at` is written **after** the render, and **every route that renders a card carries `prefetch: false`** -- `/settings` since 30b, and since 30d-2 the archive's row links into `/reports/[id]`. Rendering either writes, so a hover must not become evidence; on a proposal it also starts the clock that expires the card. Measured on both: a prefetch answers 307 and never runs the page, which is Next's behaviour today rather than a property of the design, and the prop is what makes it one. Both length bounds travel on the response beside `choices`, because a literal `maxLength` truncates at the old figure the day one moves. And a transport failure is not an unrecognised outcome | [why](DEPENDENCIES.md#a-preference-the-page-renders) |
| **A thread's preference snapshot** | Frozen on `conversation.preference_snapshot` and read **back** from it, never carried in a local: the freeze must survive a second turn served by another process. Segment [5] is inside the cached prefix, so getting it wrong is a cache miss with nothing in the diff. `services/preferences` is the one path, and `open_thread` goes through `preferences_of` so multi-turn adds a caller and no path | [why](DEPENDENCIES.md#a-threads-preference-snapshot) |
| **Anything a process does before `_runloop.run`** | It cannot log. `configure()` is called when the loop takes over, so `main()`'s own lines went to an unconfigured root logger -- including the one reporting a *failure*. `configure()` first; it replaces the root handler, so the second call is free | [why](DEPENDENCIES.md#anything-a-process-does-before-_runloop-run) |
| **System prompt or skill** | Evaluations must re-run, and bump the one that changed: the four version numbers are independent so a result can be attributed to what moved. Unit 31 filled segments [2] and [3] and deliberately did **not** touch `chat@3`, because `CHAT_SYSTEM_PROMPT` is byte-identical -- a bump there would claim an edit that did not happen | -- |
| `numeric_verify` rules | Injected-hallucination cases; the provenance badge in the UI; whether the change is **blocking**; and `_known_entities` and `entity_of` must keep reading one field list. There are **two** whitelist sources now and they give different guarantees -- decide which one a change is about, because `verify` tolerates a scale change and `verify_within` does not | [why](DEPENDENCIES.md#numeric_verify-rules) |
| What counts as a timestamp | Two definitions with different scope: `_NON_FINANCIAL[0]` reads prose and must match a whole ISO string, `_looks_like_timestamp` reads a JSON leaf and only needs the prefix | [why](DEPENDENCIES.md#what-counts-as-a-timestamp) |
| The window around a number | `entities_near` is clipped to the number's own line and `_reads_as_money` is not -- same span, opposite consequences, so they do not share a rule | [why](DEPENDENCIES.md#the-window-around-a-number) |
| Which number a marker is about | `_bind`, decided by what the marker points at and never by how far away it sits; anything added to `_NON_FINANCIAL` changes what counts as a number at all | [why](DEPENDENCIES.md#which-number-a-marker-is-about) |
| **A BFF route that is not the chat pipe** | The CSV download is the second and the documented exception to "a read needs none": it earns a route by needing a `Content-Disposition` and a non-JSON body, which a server component cannot send. It adds a token and forwards the upstream status **unchanged** -- the 200-with-a-token versus 404 asymmetry is decided in `api/v1/reports.py` and must not be repaired here | [why](DEPENDENCIES.md#a-bff-route-that-is-not-the-chat-pipe) |
| **Any endpoint's response shape** | A `TypedDict` beside the `as_json()` that produces it, and the handler annotated with it; the key-set test must **recurse** and is owed even where the only consumer is a *tool*; then regenerate `openapi.json` and `frontend/lib/api-types.ts` | [why](DEPENDENCIES.md#any-endpoints-response-shape) |
| **A share of a total** | `weight` and `cost_share` -- two denominators and two withholding conditions, never merged. The numerator is the **converted** cost carried out of `value_positions`' own loop | [why](DEPENDENCIES.md#a-share-of-a-total) |
| **Labelling a figure from `PositionRowOut` with a currency** | `cost_basis`, `realized_pnl` and `total_fees` are in the **instrument's** currency; only `market_value` and `unrealized` had a rate applied. The guard belongs on the **priced** branch | [why](DEPENDENCIES.md#labelling-a-figure-from-positionrowout-with-a-currency) |
| **A currency conversion reaching a reader** | `domain/valuation.FxConversion` carries the rate **and** its date; ask `is_identity`, never `rate == 1`; no defaults on `PositionValuation`; and `on_date` returns the date it really found | [why](DEPENDENCIES.md#a-currency-conversion-reaching-a-reader) |
| **Where a price came from** | `PricePoint.source` (the tier) **and** `.provider` (the writer), passed at **all three** tiers of `services/market.price_points`; `data_quality.simulated` has one producer; a replay source marks its ticks at load | [why](DEPENDENCIES.md#where-a-price-came-from) |
| **A surface that expands, or a rail that collapses** | A panel's control belongs in its own corner and never inside the panel: `shell/BrandToggle` and `shell/AskHeader`. Both hidden below 1024, and both directions go through `board.scopeHref` | [why](DEPENDENCIES.md#a-surface-that-expands-or-a-rail-that-collapses) |
| **Anything a reader can press** | `--control-edge`, never `--border`; `frontend/tests/tokens.test.ts` fails if either leaves 3.0 / 2.0; `ghost` is for table row actions only; a `<Link>` acting as a control wears `buttonClass()` | [why](DEPENDENCIES.md#anything-a-reader-can-press) |
| **Which provider answers, and for which trigger** | `llm/factory.TRIGGER_PROVIDERS`, whose key set must equal `budget.PRESETS`' -- a trigger needs both -- and `agent_run.trigger`'s CHECK, which is a **migration**: three tables, all four values, and only one of the three disagreements fails loudly. `resolve` is the whole precedence and is pure; explicit settings win on every trigger. Each trigger's chain head must answer inside its own `max_wall_ms`, which the loop enforces mid-request | [why](DEPENDENCIES.md#which-provider-answers-and-for-which-trigger) |
| **A holdings column allowance, or either rail's width** | `frontend/lib/table-widths.ts` and `frontend/tests/table-widths.test.ts`; the container query in `app/globals.css` carries the same figure; set a new allowance from `measure_layout.py --fit` in **both** locales | [why](DEPENDENCIES.md#a-holdings-column-allowance-or-either-rails-width) |
| **Hiding a table column** | Never `display: none` on the cell -- every later cell shifts one column left. Take the `<col>` width to zero and hide the cell's *content* | [why](DEPENDENCIES.md#hiding-a-table-column) |
| **A report field a page renders** | `frontend/lib/reports-view.ts` mirrors `FACT_UNAVAILABLE_KINDS` and `REPORT_UNAVAILABLE_KINDS` by hand -- `openapi.json` types a `reason` as a bare `string`, so neither closed set survives the schema -- and `frontend/tests/reports-view.test.ts` pins both against **both** catalogues. `figureFormat` decides ratio against amount, because nothing in the type does: both are decimal strings, and a ratio through the money formatter reads `0.08 USD`. Ask `isRefusal`, never `"available" in x` -- `AlertsFired` carries that key too. `focusState` is **three** answers, not a boolean: absent, applied, and neither -- a document predating the field and one frozen with no attributable focus are different claims | [why](DEPENDENCIES.md#a-report-field-a-page-renders) |
| **A rendering decision inside a component** | Move it to a pure function in `frontend/lib/` with a test **before** adding a second consumer; `vitest.config.ts` is node-only on purpose, so a decision in JSX is a decision with no possible test | [why](DEPENDENCIES.md#a-rendering-decision-inside-a-component) |
| **A holdings view parameter, or a new filter** | `frontend/lib/holdings-view.ts` and `frontend/tests/holdings-view.test.ts`; only non-default values reach the URL; a predicate asks `board.rowState` and never the wire's `freshness` | [why](DEPENDENCIES.md#a-holdings-view-parameter-or-a-new-filter) |
| **A page the nav rail lists** | `components/shell/NavRail.PAGES` is the one list and `ActivePage` derives from it; every link carries the scope through `scopeHref` | [why](DEPENDENCIES.md#a-page-the-nav-rail-lists) |
| **A row that navigates somewhere** | Only if the destination exists -- a link to an unbuilt route, or a tab stop whose activation does nothing, cannot be told from a broken one | [why](DEPENDENCIES.md#a-row-that-navigates-somewhere) |
| What counts as `stale` | One field, two producers -- `get_quotes` and `value_positions`. `services/market.Quote.stale`, which is `freshness in (STALE, UNAVAILABLE)`, is the definition to match | [why](DEPENDENCIES.md#what-counts-as-stale) |
| The SSE event vocabulary | `Progress.kind`, `api/v1/chat._progress_json`, and the BFF renderer. Adding a kind is additive, renaming one is a break, and no kind may carry a tool result | [why](DEPENDENCIES.md#the-sse-event-vocabulary) |
| `agent_run.outcome` values | `services/chat._status`; a new outcome that is not `completed` reads as `failed` by default, which is right for a stop and wrong for anything else | [why](DEPENDENCIES.md#agent_runoutcome-values) |
| **A statistic rather than an amount** | `app/domain/risk_model.py` is the only file `scripts/check_no_float_money.py` allowlists; enter with `float(x)` once and leave with `Decimal(repr(x))`, quantized to `RATIO_PLACES` | [why](DEPENDENCIES.md#a-statistic-rather-than-an-amount) |
| **A second volatility estimator** | `risk_model.ESTIMATORS`, `GARCH_UNAVAILABLE_KINDS` and `SIGMA_UNAVAILABLE_KINDS` -- three separate absences on one row, and `vol_estimate.fallback_from` is none of them | [why](DEPENDENCIES.md#a-second-volatility-estimator) |
| **A portfolio-level metric** | `risk_model.PORTFOLIO_METRICS` and `METRIC_UNAVAILABLE_KINDS`; `portfolio_metric` carries no CHECK, so this is the constraint -- and neither does `unavailable_reason`, so a row must carry a value **or** a reason and the writer is what keeps that true. `EVALUATED_METRICS` and `_METRIC_RENDERING` decide whether a rule may be *about* it | [why](DEPENDENCIES.md#a-portfolio-level-metric) |
| A price source | `domain/types.PRICE_SOURCES` and how `domain/staleness.freshness` judges it -- a settled close takes the **day** rule `close_within_window`. `price_points` orders the tiers by which answer is better, and `staleLabelKey` needs a label | [why](DEPENDENCIES.md#a-price-source) |
| **A colour that identifies rather than valuing** | The `--fg-up` / `--fg-down` pair means gain and loss and nothing else; identity hues come from `tokens.css`'s `--cat-1..8` and from nowhere else. Eight is measured, not chosen, so a ninth category folds into `other` -- `board.ALLOCATION_SLOTS`, and the sum goes through `money.sumAmounts` | [why](DEPENDENCIES.md#a-colour-that-identifies-rather-than-valuing) |
| **An `as_of` that stands for many prices** | It is the **oldest** and stays the oldest; `frontend/lib/board.asOfMix` decides only whether it stands alone, over the contributing set `valuation.py` reduced, by **kind** and never by distance; `components/board/AsOfEnvelope` is the one renderer. Its count and `CoverageBanner`'s are different questions. Not `/alerts`, whose rows carry no `price_as_of` | [why](DEPENDENCIES.md#an-envelope-over-rows-that-disagree) |
| A display tier, or a `freshness` state | `frontend/lib/board.rowState` and its three readers `rowIsGreyed`, `pnlCell`, `asOfKind`. **Five** renderings, not the four wire states, and the greying belongs to the whole `<tr>` | [why](DEPENDENCIES.md#a-display-tier-or-a-freshness-state) |
| `portfolio_metric` metrics | The `metric` value set; `metric_threshold` rules; the `risk` section of facts | -- |
| Facts schema | Bump `facts_version`; the assertion paths in evaluations; report rendering. Only a major break invalidates A/B comparability | [why](DEPENDENCIES.md#facts-schema) |
| **A new tool, or a renamed tool** | `scripts/check_skills.py` catches skill references -- true only since Unit 31, which found that its `from app.agent.tools import TOOL_NAMES` had never resolved, so the check reported itself skipped and its most valuable rule had never run. `app/agent/tools/__init__.py` is the vocabulary; bump `toolset_version` | [why](DEPENDENCIES.md#a-new-tool-or-a-renamed-tool) |
| **A skill** | `app/agent/skills/` and nowhere else -- the Dockerfile copies `app/`, so a repo-root directory is missing at runtime while every test passes. `metadata.loading`, not a top-level key: the spec defines `metadata` for client properties and enumerates the fields it owns. An `always` skill is capped at 300 tokens **and so is the sum of them**, because they sit in the cached prefix together. The loader parses frontmatter itself, because `pyyaml` is dev-group only. `load_skill`'s `body` stays **one string**, or every example figure in a SKILL.md enters `harvest`'s whitelist. And a skill must restate no rule the prompt already carries: the calc operator list is built from `CALC_OPERATORS` and cannot drift, while a copy in a skill can | [why](DEPENDENCIES.md#a-skill) |
| **A golden case, or anything that changes what one asserts** | `evals/cases.py`'s closed sets -- an unknown assertion key is refused, because a mistyped one is a case that cannot fail. The **world** is the assertion's other half: mode A replays fixed prose against live tools, so the ledger, the instruments, the bars, the Redis keys and the **clock** all belong to the case or the case rots. `values` is mandatory wherever money is quoted and prose grounding is **not** a substitute -- `renderings` forgives x100 by design, so a world scaled by a hundred passes every prose assertion, measured. `budget` in a case is an assertion ceiling and never the limit the turn runs on. No field can express tool-call order. And the tier keeps its own `check_all.py` row: hidden inside another suite, a missing service reports one SKIP and the eval tier's absence is invisible | [why](DEPENDENCIES.md#a-golden-case-or-anything-that-changes-what-one-asserts) |
| Adding any new defence | **An adversarial test case must land with it.** A defence with no test guarding it does not exist | -- |
| Any new "cannot compute" case | Confirm it uses a distinct representation, not `0` | -- |
| `txn.kind`, or a folding rule | `domain/ledger.FOLDABLE_KINDS` **and** `FOLD_EFFECTS` -- one decision with two consumers. The reversal test comes **first**, and a new effect needs copy in both catalogues | [why](DEPENDENCIES.md#txnkind-or-a-folding-rule) |
| `coverage` anywhere | Two names and two meanings: `data_quality.coverage` is a count string compared as a string, `coverage_by_cost` is a cost-weighted ratio that goes **null** | [why](DEPENDENCIES.md#coverage-anywhere) |
| **An instrument in a currency nobody held before** | `daily_fx` starts doing work; `coverage_by_cost` goes null until the first rate; `total_cost` becomes a partial sum, and `total_realized` / `total_fees` are summed **unconverted** | [why](DEPENDENCIES.md#an-instrument-in-a-currency-nobody-held-before) |
| **Adding any job** | The Block 01 job list, and whether the kind carries `trading_day` -- `store/jobs.is_kind_done` filters on that column, so a kind leaving it NULL cannot be another kind's prerequisite. An **event-driven** kind leaves it NULL on purpose and takes its `idempotency_key` from the row it is about (`report:{id}`), which is how the scheduler's one-run-per-bucket rule is written for something with no bucket. `validate_schedule` checks only that scheduled kinds have handlers, so nothing catches an unregistered event-driven kind but a dead job. And a payload model is a **wire contract between two deploys**: `extra="forbid"` makes an added field breaking backwards, the runner calls an invalid payload permanent, and `dead` is not undone by re-deploying -- eight jobs went that way in Unit 29d. Give the field a default, and drain the kind before deploying | [why](DEPENDENCIES.md#adding-any-job) |
| **A job with a prerequisite** | Raise `PrerequisiteNotReady`, never a bare exception: `runner` splits failures **three** ways now, and waiting must not read as broken in the log an operator opens first. Both kinds must stamp `trading_day` with the **same** function, or `is_kind_done` never matches and the dependent dies daily saying only "waiting" | [why](DEPENDENCIES.md#a-job-with-a-prerequisite) |
| A new prompt purpose | Register the `prompt_version` namespace | -- |
| **A new `DOMAIN`** | Confirm the name does not collide with a `pg_catalog` type | -- |
| Health endpoint contract | Compose `healthcheck` and `depends_on`. If `/healthz` starts checking dependencies, one dependency failure becomes a cascading restart | -- |
| Probe semantics | A streamer probe must use tick age, not just a heartbeat | -- |
| **A portfolio-scoped rule type, or a metric gaining an evaluator** | `capability`'s **third** question and the closed **six**; `EVALUATED_METRICS`, which is not derived from `PORTFOLIO_METRICS` -- one is what can be stored, the other what can be read a number out of. `evaluability`'s `calendar_coverage` is `None` **iff** the rule is portfolio-scoped, asserted rather than defaulted. `_METRIC_RENDERING` needs a unit, because a share is a percentage and an index is not | [why](DEPENDENCIES.md#metric_threshold-gaining-an-evaluator) |
| **An exchange, or the captured calendar's horizon** | `scripts/capture_exchange_calendar.py`'s `EXCHANGES`; both `staleness` threshold tables; `agent/context.MARKET_CLOCK_EXCHANGES`; and a case in `tests/session_cases.py`, which is the only thing exercising a two-session day at all | [why](DEPENDENCIES.md#an-exchange-or-the-captured-calendars-horizon) |
| **`market_clock` landing** | **One stand-in remains of six**, and it is not waiting on this module: `staleness.CLOSE_MAX_AGE_DAYS`, blocked because `close_within_window` takes an **age in seconds** and a session count needs a date pair. Of the rest -- `REFERENCE_MAX_AGE_DAYS` is `REFERENCE_MAX_MISSED_SESSIONS`, counted by `sessions_between`; `ingest_poll.yesterday` **split** into `_fetch_bound` (per instrument) and `settled_utc_day` (venue-agnostic, explicitly **not** a stand-in); and `ingest_poll.fx_through` never was one -- TARGET working days are a payment-system calendar, not an exchange calendar | [why](DEPENDENCIES.md#market_clock-landing) |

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
`docs/CLAUDE.zh.md`) that do not ship. `README.md`, this file, `UNITS.md` and
`DEPENDENCIES.md` are the tracked record.
