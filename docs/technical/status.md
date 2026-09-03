# Build status

What works, what does not, and why not. One section per area, each covering both
sides, because the two questions have the same answer in different words.

Everything described as working has been run, not just designed. Everything
described as missing names what blocks it, since most of the remaining work is
blocked on a small number of decisions rather than on volume.

---

## Infrastructure and schema

Seven long-lived services in one Docker Compose file: `postgres`, `redis`,
`web-api`, `web-ui`, `streamer-crypto`, `streamer-equities` and `worker`. A
one-shot `migrate` runs before them. Three more are development-only: MailHog as a
mail sink, `pgweb` for browsing tables, and `streamer-replay` behind
`--profile replay`. One command brings it up on Windows and Linux. All base images
are pinned by digest rather than by tag.

There are two streamer services because one process cannot hold two websockets to
two providers. Each derives its own Redis keys from its own `STREAM_SOURCE`
setting, so the service name and the keys it writes cannot disagree.

The database is 28 Alembic migrations: 27 tables, 5 `DOMAIN` types, range
partitioning and every index, verified `up` / `down` / `up`. Postgres also serves
as the job queue and the transactional outbox, so there is no separate broker.

Liveness and readiness are separate endpoints. `/healthz` reports only that the
process is alive and checks no dependency. `/readyz` checks Postgres, Redis and
the Alembic head, and returns 503 as an RFC 9457 `application/problem+json`
document. Compose
`depends_on` uses liveness, so one slow dependency cannot cascade into a restart
storm.

---

## Jobs and scheduling

The queue is Postgres: idempotent enqueue, `FOR UPDATE SKIP LOCKED` dequeue,
stale-lease reaping, and a `UNIQUE (kind, idempotency_key)` constraint that turns a
naming convention into something the database enforces.

The scheduler holds no state. Each tick enqueues the current time bucket for every
job kind, and the unique constraint collapses duplicates. A worker that was down
for an hour resumes at the current bucket instead of replaying a backlog, so there
is no missed-run bookkeeping that could be wrong.

Delivery is at-least-once with idempotent handlers. Failures sort into two classes:
transient ones back off and retry, permanent ones such as an invalid payload or an
unregistered handler go straight to dead without consuming the retry budget.

`GET /metrics` exposes queue depth, oldest queued job age, DEFAULT-partition row
counts, heartbeat ages, tick age and tick counters in Prometheus text format. It is
hand-written rather than pulling in `prometheus_client`.

**Not yet:** `validate_schedule` only checks that *scheduled* job kinds have
handlers. An event-driven kind that nobody registered shows up as a dead job and
nothing else.

---

## Market data

Ticks arrive over websockets from Binance and Finnhub, behind one `QuoteProvider`
protocol. The streamer writes last price to Redis immediately and accumulates OHLCV
minute bars for Postgres, flushing the in-progress minute on shutdown.

Three things about this pipeline are load-bearing:

- **Last-price writes go through a Redis Lua compare-and-set**, so an out-of-order
  or duplicate tick cannot move the price backwards. The ordering rule is
  implemented twice, in Python and in Lua, so the rule itself is stored as data:
  `tests/ordering_cases.py` drives both implementations from one table.
- **Minute bars merge column by column.** A restart across a minute boundary
  produces two disjoint half-bars. Both `DO NOTHING` and a whole-row overwrite lose
  half of one, and `high` is the column the alert engine's sustain check reads.
- **The last-price guard returns three verdicts, not two.** A tick that loses the
  race is either a distinct trade that arrived out of order or a provable repeat,
  and only the second is kept out of the minute bar. Proving it needs an identical
  `(timestamp, seq)`, so on a feed with no sequence numbers nothing is ever
  provable -- which is why treating every refusal as a duplicate dropped 20% of the
  US equity feed's ticks and 20.1% of its quantity, `high` included. Recovering
  them made `open` and `close` order-aware: they are now the earliest and latest by
  timestamp rather than the first and last received.
- **Timestamps are stored as integer milliseconds.** Lexical order equals
  chronological order only when the text format is byte-identical across providers,
  which it never is.

Provider fixtures were captured from the live endpoints rather than written from
the published schema. That is what caught a decoder defect which had been rejecting
85% of one provider's trades.

A replay source feeds a recorded fixture onto the current clock, so the whole stack
behaves as though something is trading with no provider key and no network access.

Both feeds are judged on tick age, not only on a heartbeat. A market-hours source
could not be until the record said which venues it was subscribed to: outside a
session silence is correct, and the only honest thing to do without that input was
to check nothing. The record now carries the exchange set -- the source's own
subscriptions, which is narrower than every venue in the database and has to be, or
one crypto instrument in the set makes an equities feed look open at 03:00 UTC.
Every reason the calendar cannot answer fails open, including the record being
written by a streamer that predates the field, which is what makes adding it to a
running stack safe.

Daily bars and FX rates arrive by polling, through `ingest_poll`. Alpaca,
Frankfurter and Binance's REST klines are all scheduled, and the database holds three years of daily bars in both
adjustment series.

### Not yet

**AkShare has no code at all** -- no module, no dependency, nothing scheduled. It
is the intended source for A-share and Hong Kong data.

**What exists is not yet a fallback chain.** Three sources that each own their own
instruments is not two sources that can answer for the same one.

**`fetch_prev_close` is unwritten.** Websocket feeds push trades and never
yesterday's close, so `drawdown_from_ref(prev_close)` reads its reference from
`daily_bar` and reports `INSUFFICIENT_DATA` when the poller has not run. That is
honest, but it means the reference arrives on the nightly rhythm rather than at the
open.

**No reconnect has been proven against a real drop.** Unit tests cover "the socket
ended, redial". Waiting for a real outage is cheap; simulating one convincingly is
not.

**Finnhub's trade-conditions field `c` is dropped by the decoder.** For US equities
it decides whether a trade updates the official last price. This was a deferral
rather than an oversight, and it is now testable: the first captured recording was
all `BINANCE:BTCUSDT` taken out of hours, so the field could not appear in it,
while `fixtures/ticks/trades_equity.jsonl` is AAPL during a session and carries it.

**There is no `BarProvider` protocol**, so the three REST sources share no seam the
way the two websocket feeds do.

---

## Alerting

The alert state machine is a pure function over a rule, its stored state and one
reading. It has six states. The sustain test compares timestamps rather than
counting evaluations, which makes the evaluation cadence a performance dial: one
test replays a single price history at 30s, 60s and 120s and asserts the
transitions are identical.

`INSUFFICIENT_DATA` is absorbing rather than an error. It records the state it came
from and returns there, so one provider blip cannot discard a sustain timer. A cold
Redis, a stale quote and a missing reference price all reach it the same way, and
none of them becomes a number.

The alert write and the outbox insert share one transaction. That is the whole
reason Postgres is the outbox rather than a queue sitting next to it.

Exactly one mail is sent per firing, enforced by `outbox.dedup_key`, which is
`sha256(user | rule | version | instrument | trading_day | fire_ordinal)`. A
replayed evaluation collides with the original; a legitimate second notification
after the cooldown does not.

Sends split two ways. A refused connection backs off and retries. A rejected
recipient fails immediately without consuming the retry budget.

Three of `drawdown_from_ref`'s four references are evaluated. `prev_close` reads the
last `daily_bar` before the trading day. `day_open` reads the first minute bar of
the day's first session, which `market_clock` supplies. Both are refused on a venue
the captured calendar cannot answer for, and the refusal says which case it is: no
calendar for this exchange, or a capture that has reached its horizon. A first bar
arriving more than five minutes into the day is also refused, because a streamer
started at 06:00 leaves a mid-session price where an opening price belongs and
nothing in the row would say so.

`cost_basis` is the third, and the only reference whose answer depends on which
account the rule is about. Cost is folded per account, so one price gives two
answers: 90 against an average of 100 is a 10% fall and against 200 it is 55%. The
fold runs once per (user, account, day) for a whole run. A position folded flat
keeps a real `avg_cost` and is dropped rather than compared against, because a
holding somebody sold out of is not a holding down 40% from its cost for ever.

Whether a rule can be evaluated is decided before any data is read. Capability does
not depend on data, so a rule must never come back "unsupported" or
"INSUFFICIENT_DATA" depending on whether a price happened to be in Redis. The second
answer would send somebody to fix a feed that was never the problem.

Rules are written and removed from `/alerts`. Only what can be evaluated may be
created: `CREATABLE_TYPES` is derived by calling `capability` rather than listed, so
the form cannot offer a rule that is guaranteed never to fire and would render as
one being watched. Removing a rule is retiring it -- `is_current` is cleared and the
row stays, because `alert_event.rule_version` is what says which threshold an alert
three months ago fired on -- and the freed key can be written again at
`max(version) + 1`. The account is read at the write door rather than assumed, and
an id that is not this user's is refused there.

### Not yet

Two of the four rule types have no evaluator: `vol_normalized_drop`, and
`limit_proximity`, which needs an A-share spot feed.

`drawdown_from_ref` is refused on its fourth reference, `trailing_high_n`. The
bars it needs are in `daily_bar` already, three years of them in both adjustments;
only the reading code is missing.

`metric_threshold` is refused on two of its eight metrics, `beta_vs_benchmark` and
`benchmark_sigma_percentile`, because a benchmark comparison has no evaluator. The
data is there: `SPY` has carried an `alpaca` alias and three years of both
adjustment series since Unit 34. Only the reading code is missing.

Everything unimplemented is recognised and skipped with a log line rather than
silently ignored, and the log names which of five reasons applies, because they are
five different fixes.

**There is no edit.** Changing a threshold is retiring the rule and writing it
again, which is right on the schema and unhelpful on the page. And a notification
body still does not name the account the rule is about.

---

## The ledger and valuation

Positions are computed, not stored. `txn` is append-only and holdings are folded
out of it on every read, using average cost. A buy's fee is capitalised into the
cost basis; a sale deliberately leaves the average alone, which is the difference
between average cost and FIFO.

A transaction the fold has no rule for stops the read. Six of the seven `txn` kinds
have a rule and `fee` raises, naming itself. Skipping it would report a smaller
holding than the ledger describes.

Moving shares between brokers is not a trade. `transfer_in` folds arithmetically as
a purchase and `transfer_out` as a sale minus the realised line, because a custody
change books no gain or loss. Both need a price the schema does not require: on the
way in it is the cost basis carried over from the other broker, on the way out it
is what the shares were worth as they left. Neither can be guessed, and entering
the wrong one is the sharpest mistake this form allows. It folds without complaint
and silently rewrites every gain the position has.

A correction removes a pair, retroactively. The correcting row and the row it names
are both dropped, and neither one's arithmetic is applied at any historical date,
because a transaction entered by mistake did not happen on any day. What still
stops the read is a correction whose target is not in the ledger: nothing removes
it, so applying it would produce exactly the manufactured result the refusal exists
to prevent. A chain of corrections, and two rows correcting one, are refused rather
than netted, because both have a plausible answer that is wrong.

A price that cannot be had is never a zero. `market_value` is null with a reason.
`total_value` is null while any held position is unpriced, rather than being a
partial sum. `freshness` distinguishes four states: `fresh`, `stale`, `unavailable`
(a price exists but is too old to quote as current) and `missing` (no price was
ever seen).

A cold cache falls back to the system of record. The Redis last-price key lives for
ninety seconds on crypto, so `get_quotes` degrades to the most recent `minute_bar`
close and reports `source: "last_bar"` when it does. Without that, a price simply
vanished two minutes after the streamer stopped.

A foreign currency with no rate is refused, not assumed. Converting at 1.0 would be
wrong by a factor of eight with nothing downstream to question it, so the demo's
EUR holding reports that its value cannot be stated in the base currency.
`daily_fx` runs on a daily bucket, so on a fresh clone `fx_rate` is empty for up to
a day, and in that window `total_value` and `coverage_by_cost` are both null with a
banner naming the row.

### The API surface

Live and read-only: `/v1/positions`, `/v1/accounts` and `/v1/accounts/all`,
`/v1/pnl`, `/v1/holdings/{symbol}`, `/v1/bars/{symbol}`, `/v1/txn`,
`/v1/instruments`, `/v1/venues`, `/v1/preferences`, the three `/v1/alerts` reads,
the three `/v1/reports` reads, and `/v1/chat` with its run fetch.

Fourteen routes take a `POST` or a `PUT`. One is `/v1/chat` above; the other
thirteen are writes: the two alert acknowledgements that give `FIRING -> ACKED` a
trigger, the rule create and its retire, `POST /v1/instruments`, the transaction
write and the correction, the two account operations, and the four preference
writes.

### Writes that exist

Adding a transaction, adding an instrument, correcting a transaction, and creating
or closing an account are all forms on `/holdings`. Writing and retiring an alert
rule is a form too, on `/alerts`, and is described under alerting.

Adding an instrument enforces three things at the write door that nothing else
catches in time: the venue must be one this build has a provider for, the
provider's symbol quota must not be exceeded, and an instrument may have only one
tick feed. It also schedules three years of daily history in the create's own
transaction. `XSHG` and `XSHE` are excluded because AkShare has no code, not
because of a calendar.

Correcting a transaction posts one id. Everything else about the appended row is
derived from the row being corrected, so a client cannot claim to undo ten shares
while writing a row that undoes one. There is no edit and no delete, and there will
not be: on an append-only ledger a correction is a row, and both rows stay in the
table naming each other.

Closing an account is not deleting it. The transactions stay in every figure, the
account switcher stops offering the scope, and the entry form stops accepting it.
The account panel is the only one of the three forms that also lists what exists,
because a closed account has to stay visible somewhere or a mistaken closure has no
way back.

### Not yet

**`/v1/watchlist` does not exist**, which is what blocks watchlist tier management
on `/settings`.

**Re-running a failed backfill** is the gap an operator meets first. A create
schedules its history in the same transaction, and a second create answers
`already_exists` and schedules nothing, by design. So if that job dies, the
instrument exists with no history and nothing queued, and there is no way to ask
for another from inside the product. The dead job carries the instrument id in its
payload; recovery today is an `INSERT INTO job` by hand.

**Deactivating an instrument** is unbuilt for a different reason: it changes what
the streamer subscribes to and what the nightly poller fetches, so it is a write
with three consequences.

**Re-opening and renaming an account** are both really one decision, about whether
a closed account's name may be reused. A closed account keeps its name reserved.

**A `fee` row cannot be entered from a form**, and it stays that way. It carries no
direction the schema pins and is not a position event at all.

**Realised P&L at each transaction's own exchange rate** is still missing. Period
P&L already converts each day at that day's rate.

---

## The agent and chat

`POST /v1/chat` streams a real turn. Progress events name the tool that is running,
and one `answer` event carries the whole verified reply.

Prose is not streamed token by token, and that follows from verification rather
than from preference. `numeric_verify` checks a complete response, so a figure
rendered as it arrives is a figure the reader has already believed, and striking it
through afterwards is worse than waiting a few seconds.

Every number in an answer is checked against the tool transcript before the answer
exists. A failure is fed back to the model once. A second failure withholds the
prose and keeps the numbers, and the client is told which figure was rejected and
what the transcript actually held.

A disconnect does not cancel the turn. The run has already been paid for, so it
finishes and commits with nobody listening, and `GET /v1/chat/runs/{run_id}`
returns exactly what would have been streamed. Verified by killing a client three
seconds into a real turn.

Provenance markers never reach a reader. The model writes
`$61,251[t1:quotes.0.price]` because that is what makes the figure checkable.
`message.content` keeps it, and one function strips it on the way out.

A thread takes more than one turn. `POST /v1/chat` accepts the conversation it
continues, loads the earlier turns into the prompt, and answers under the
preferences that turn one froze. A thread holds sixty turns and then refuses. It
also refuses a turn outright if the tool list or the skill index has moved since
the thread was opened.

All three compaction layers are in. Layer 1 clears old tool results from the prompt
at no cost. Layer 2 replaces earlier turns with a written summary, billed to the
same run, and refuses that summary outright if it carries a digit, a Chinese
numeral or a receipt marker: a summary has no transcript to be checked against, so
every number in one is unsourced by construction. Layer 3 is what makes that
survivable. The summary block lists the turns it replaced as `m1, m2, ...` and
`context_retrieve` reads any of them back. A message returns as prose marked
`is_evidence: false`, so it restores what was said and grounds no figure; for a
number the model calls a tool again.

Three model providers sit behind one unchanged interface, chosen by one environment
variable. Two are hosted. The third, `LLM_PROVIDER=ollama`, runs a Qwen on the
machine itself with no key and no bill, which makes trying a prompt change free.

The local client carries one guard the hosted ones do not need. Ollama silently
truncates a prompt longer than its context window and answers 200 from whatever
survived, dropping the front of it, which is where the system prompt sits. So the
client sends `num_ctx` on every request and refuses any response whose own token
count reached that ceiling.

**Every provider is a demo surface, structurally.** The endpoint runs as the seeded
user and takes no user id, and a test asserts it cannot grow one. Both hosted
providers are development surfaces for reasons that are not the price: Google's
terms say unpaid content is used to improve its products and may be read by human
reviewers, and DeepSeek, which has no free tier at all, says in its privacy policy
that inputs train its models. The local model is the first whose data question
answers yes, since the request never leaves the machine, but that on its own does
not relax `MODEL_SAFE_USER`. That is a decision of its own.

### What verification has actually caught

Every answer the checker has ever withheld -- three, across the whole run history
-- was a correct answer. All three were refused for the same reason: a provenance
marker written for something that is not a quantity, such as a currency code or a
timestamp beside a price, was read as a second claim about the price itself.

Which number a marker refers to is therefore decided by what the marker points at,
not by how close it sits. Counting real traffic showed that a fifth of well-formed
markers sit one space away from their number, so an adjacency rule would have
discarded all of them.

The local model is weaker in a way worth knowing. A two-tool question completed and
verified, but with one citation across three figures where a hosted model carries
one per number, and it is the citations that the second and third tiers of
`numeric_verify` need in order to fire at all.

### Not yet

**Four agent tools** over data that already exists: `get_instrument_history`,
`get_news`, `get_user_preferences` and `search_instruments`. The last is three
lines of logic and still its own change, because it bumps `toolset_version` and
moves the front of the cached prompt prefix.

**Compaction persistence.** The summary lives for one turn. `message` stays the
record and `conversation.summary` still has no writer, so a long thread is
compressible but not yet cheap.

**Chat history across sessions**, and the "full run history with search" the design
asks for. Both are one absent endpoint: nothing lists a user's runs. The chat card
is deliberately shaped as the row such an endpoint would serve, so it arrives as a
data source rather than as a rewrite.

**`numeric_verify`'s fourth tier**, an asynchronous judge, waits on Block 08's
replay mode B.

**Two of the four skills.** Tiers 1 and 2 of the loader run: an `always` skill
injected into the prompt prefix, an index the model routes on, and `load_skill`
to fetch a body on demand.
`drawdown-diagnosis` names two tools that do not exist and would be refused by the
gate that checks exactly that. `portfolio-review`'s framework is written inline in
the report prompt, so landing it is a prompt-version bump plus a deletion. Until
then the report path has nothing to inject and `report_narrative.skillset_version`
stays NULL.

---

## Reports and preferences

A `report` row exists per week or month that has closed, per user, frozen by a
compare-and-set so a period's figures are written exactly once. Every section of
the facts schema is present. The five fields it cannot compute carry a named reason
token rather than a zero or an absent key.

The prose is a separate job with no tools. It is grounded by `verify_within` against
the rendered figures table rather than against a tool transcript, and is stricter
for it: in a
string a person is about to read, a scale change is a different number rather than
a rendering choice. A summary that does not verify leaves the report at
`facts_ready` with every figure intact.

The mail is written in the freeze's own transaction rather than by the narrative
job. That makes "a report with no analysis still sends its numbers" structural
instead of a branch somebody has to remember.

`/reports` serves the archive, one report, a printable view sharing one renderer
with the page, and a CSV that keeps full precision where the page rounds.

Five preferences live on an append-only table, each rendering as one of five tiers.
Two of those tiers may not be described as the user's own, because a default nobody
has seen is not a preference. `/settings` shows the same verdict the prompt is
built from, since both read one classifier over one statement rather than each
deciding for itself. One preference, `report_focus`, changes which fields a weekly
report states.

The model may propose a preference from a conversation. What makes that safe is not
the row's status: it is that the quote must appear verbatim in a `user` message of
that same conversation, or nothing is written at all. A proposal enters no prompt,
waits on a card at the top of `/settings` and at the end of a report, and expires
on a daily job if nobody answers it.

**Not yet:** five report figures carry a named refusal rather than a number, because
this build has no benchmark series, no drawdown evaluator, no root finder for a
money-weighted return and no FX attribution. Each is its own piece of work rather
than a report problem.

---

## The web interface

Seven pages over nine `page.tsx` files, server-rendered, with no client JavaScript
outside a few named islands. Pages fetch the API directly from server components;
only SSE needs a proxy route.

Two display rules run through every surface.

**Every figure is framed by its own `as_of`, and an old one degrades in three
steps.** A fresh price renders normally with its time beside it. Past its exchange's
display threshold the whole row greys, keeps its figures, and puts the exact age on
hover. The row rather than the price cell, because market value and P&L are that
same price times something and are exactly as old. Past an hour the price, market
value, P&L and weight collapse into one cell reading "data unavailable" plus the
last known price and its time, because with no usable price those four are not
missing but uncomputable.

An instrument that never had a price says so differently from one whose feed died.
There is no last known price to print, and collapsing the two would make a dead
feed look like an instrument nobody streams.

**An incomplete total is withheld, not partial.** When any holding cannot be priced,
market value and unrealised P&L read as unavailable and a banner names the symbols
and the share of cost basis that is covered. The KPI row leads with the three
totals the ledger always answers, since cost basis, realised P&L and fees need no
market at all. The weight column is withheld with the total, because a share of a
partial sum reads as a share of the portfolio.

The frontend parses no numbers. Every figure arrives as a string, and
`frontend/lib/money.ts` is the only file allowed to touch a JS number. That includes
the percentage that becomes a weight bar's width, and the coverage banner decides
which rows it is about by filtering them rather than by parsing `"1/2"`.

A failed read shows nothing rather than something stale, and distinguishes an
unreachable API from one that answered and declined. The 422 for a ledger holding
a transaction kind with no folding rule is the second case that will actually
happen.

Chat renders as a stack of question-and-answer cards, each with its own timestamp
and run id, surviving a reload along with the thread it continues and marking where
one thread ended and the next began.

The holding detail page draws a price series and an unrealised P&L series as two
charts, because a price series and a P&L series answer different questions and one
is not the other drawn smaller. The prices are `raw` and say so on the wire:
valuation marks against `raw`, returns read `back`, and a price chart is neither --
`back` is continuous across a split and is not a price anybody could have paid. The
average-cost baseline over it is withheld where a split sits in the window, since
the ledger's average is post-split and the raw closes are not, and absent for a
closed position. The chart still draws either way.

**The three pages whose figures move refresh themselves once a minute** -- `/`,
`/holdings` and `/alerts`, and neither `/reports` nor `/settings`, because a frozen
report is a frozen report. The island owns the clock and nothing else:
`router.refresh()` re-runs the server component, so a refreshed number comes off the
same render path as the first paint rather than a second way of computing it. A
hidden tab does not poll, returning to one refreshes immediately rather than waiting
out the interval, and a page with a focused form does not refresh underneath
somebody typing. The decision is `lib/board.shouldRefresh` rather than two
conditions inside the island, for the reason `vitest.config.ts` is node-only.

### Not yet

**The nav rail's status block.** It is designed to show streamer liveness, last tick
age and the worker heartbeat, and none of the three has an HTTP surface a server
component can read. `/metrics` is Prometheus text, not JSON. That is a backend
endpoint before it is a frontend change.

**A transaction entry point on the holding detail page**, pre-filled with that
symbol.

**The freshness label** has no room in the holdings column budget at 768px, which
needs re-measuring with `measure_layout.py --fit` in both locales.

**The `note` column on `txn`** reaches the wire and nothing draws it. So does the
`/settings` unread badge.

**`GET /v1/instruments` neither pages nor filters.** When twenty rows stops being
true, the answer is a search resource rather than an optional `q` on a catalogue.

---

## Evaluation and CI

`scripts/check_all.py` runs seventeen checks locally in about 85 seconds. They are
described in [checks.md](checks.md).

Replay regime A runs the real tool loop over the real tools with a recorded model,
against a world that owns its own ledger, instruments, prices and clock inside a
rolled-back transaction. That isolation matters: a recording carries fixed numbers
while the tools read live prices, and an evaluation that goes red because the
poller ran is one somebody switches off.

Three golden cases exist against the design's thirty, plus seven tests about the
harness itself, the first of which watches a case go red.

What that tier found is worth stating. Grounding against prose alone would have
forgiven a world whose prices moved by a factor of a hundred, because the verifier's
tolerance admits exactly that scale for a ratio. So a golden assertion with an
explicit tolerance sits beside the prose check, and the mutation test that found
this is kept.

CI is layered: Redis on the contract job, the eval tier as its own job, and
`--require-services` so an absent service fails instead of skipping.

### Not yet

**Replay mode B**, and everything needing a real model. The local provider removed
the "every run costs money" objection, so what remains is that `evals/harness.py`
sets neither conversation history nor preferences, and no evaluation has ever
exercised compaction.

**Regime 2's volatility evaluation** is blocked on a decision rather than on work.
The candidate model is GARCH, the `arch` library is a measured 221MB this project
has refused twice, and `risk_model` has no loss function at all.

**The release pipeline and image publishing.**

**`schemas/`** holds one of the four types this codebase consumes.

**A daily provider liveness workflow**, which is the only early warning that a free
tier has been tightened.

---

## Things that look like gaps and are not

**No chart library**, though `lightweight-charts` and `recharts` are both installed.
Handing either one a `number[]` is precisely what the money rules exist to prevent.
The P&L series, the allocation bar and the contribution bars are hand-built from
geometry in `frontend/lib/money.ts`, which is what keeps the one module allowed a JS
number the only one that has one.

**Skill tier 3** (`load_skill_reference`) is refused by the skills design itself.

**Allocation colour follows rank, not entity**, so changing account scope can
repaint a holding. The alternative is hashing the symbol, where a collision makes
the legend lie. This is a chosen trade-off.

**One calendar-day stand-in remains of six.** The others resolved when session
counting landed: `REFERENCE_MAX_AGE_DAYS` became `REFERENCE_MAX_MISSED_SESSIONS`,
and the poller now stops at each venue's own last close. The survivor is not
waiting on the calendar.
`staleness.CLOSE_MAX_AGE_DAYS` survives because `close_within_window` takes an age
in seconds, and no number of seconds becomes a session count without the bar's own
date and a reference time. XSHE also keys both threshold tables and has no captured
calendar, so the calendar-day rule survives underneath as the fallback for
uncovered venues whatever else changes.

**`market_clock.previous_trading_day`** was named in the plan and never written.
`sessions_between(x, d, d + 1) == 0` answers the same question.

**`scripts/seed_demo_portfolio.py` offers no `--reverse`.** That is now a choice
about a development script rather than a consequence of the fold.
