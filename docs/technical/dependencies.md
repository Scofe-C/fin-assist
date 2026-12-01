# Cross-block dependencies -- the rationale

The index is `ARCHITECTURE.md` section 8: what change triggers a check, and
which files and symbols to check. This file is the *why* behind each row -- the
defect that made the row necessary, and what collapsing the distinction costs.

One section per indexed row. The index carries the symbols and paths a change has
to visit; the argument for why lives here, and only here. Rows short enough to
state their whole check in one line have no section.

This file is tracked and deliberately not imported by `CLAUDE.md`. Reach it from
the row that sent you.

---

## A statistic rather than an amount

`float` touching money is a defect and a volatility is not money, so Block 03 draws the
line by *quantity kind*: Decimal for quantities, prices, amounts, cost basis, P&L and FX
rates; float for volatilities, z scores, correlations and quantiles.
`scripts/check_no_float_money.py` allowlists `app/domain/risk_model.py` and nothing else --
it has allowlisted that path since before the file existed -- and it catches float
**annotations** as well as calls, which is the half that matters: `def price(...) -> float`
is the signature that lets float money spread.

Two rules keep the boundary real rather than nominal. Entry converts once, at the top of a
function, and the Decimal argument is not mixed back in afterwards. Exit is
`Decimal(repr(x))` and never `Decimal(x)` -- the latter turns 0.1 into
`0.1000000000000000055511151231257827`, which would put seventeen digits of binary residue
into every `vol_estimate` row and into every tool result a model reads back.

Nothing float-typed may leave the module, so `services/` can carry these figures without
the gate needing a second exception. And every exported figure is quantized to
`RATIO_PLACES`, which happens to match the `ratio` DOMAIN's `numeric(12,8)` -- so a figure a
model quotes and a figure a row holds are one number rather than two roundings of an
estimate -- but the reason comes first from the estimate itself: a sigma from 750 noisy
observations does not have seventeen significant digits.

A test file is **not** a reason to widen the allowlist. `tests/unit/test_risk_model.py`
writes its expectations with `Decimal.ln`, `Decimal.exp` and `Decimal.sqrt`, which is also
the better test: reproducing the implementation's own `float(a) / float(b)` asserts it
against a copy of itself.

## A second volatility estimator

`vol_estimate` carries `estimator` (a CHECK over `ewma` and `garch11`), `converged`,
`fallback_from` and `n_obs`, and migration 004's docstring says why: "without these three
columns the model degrades silently and you never find out". Adding an estimator means
deciding what each of them says, and there are **three separate absences on one row** that
must not borrow each other's names:

- `sigma_unavailable` (`SIGMA_UNAVAILABLE_KINDS`) is why *this* estimator produced nothing.
  Two members. `insufficient_history` waits for data; `no_variation` means the series never
  moved, which a halted equity and a pegged pair both reach. A flat series has a variance of
  exactly 0, which is true of the sample and a false claim about tomorrow -- a conditional
  volatility of zero says the price *cannot* move -- so it is `None` with a reason, per
  section 6's rule that a cannot-be-computed never shares a representation with zero.
- `garch_unavailable` (`GARCH_UNAVAILABLE_KINDS`) is why the *other* estimator has no row at
  all. Three members: `not_implemented`, `insufficient_history`, `not_converged`. **The
  order is load-bearing.** `not_implemented` is reported even for a series that is also too
  short, because no series gets a GARCH estimate today whatever its length, so
  `insufficient_history` would send a reader to collect data that changes nothing. Same
  finding as Unit 18's capability-before-state, and only a series that is *both* too short
  and unimplemented discriminates the two orderings -- which is the case the test uses,
  because Unit 18 shipped an ordering test that passed reversed.
- `fallback_from` is which estimator handed over, and today that is **nobody**. It is the
  obvious place to record GARCH's absence and it would be a lie: `fallback_from='garch11'`
  asserts a fit was attempted and fell back, and nothing was attempted.

`not_implemented` against `not_converged` is the sixth instance of the split this file keeps
tracking, after `no_rule`/`reversal`, `1H`/`1D`, `no_evaluator`/`never_evaluated`,
`unknown_symbol`/`not_held_in_scope` and `no_type_evaluator`/`no_reference_evaluator`. One
says wait for somebody to write code; the other says this series defeated code that exists.

GARCH itself is absent by measurement rather than by oversight: `arch` pulls numpy, scipy,
pandas and statsmodels for a **measured 221MB**, against the 198MB `exchange-calendars` was
refused for. numpy alone is 41.7MB and numpy plus scipy is 149.5MB, so the decision is
recorded with its numbers and can be revisited against them.

## A portfolio-level metric

`risk_model.PORTFOLIO_METRICS` is the closed set and `METRIC_UNAVAILABLE_KINDS` is why a
value is absent. Migration 011 deliberately gave `portfolio_metric` **no CHECK** on
`metric` -- it says the constraint "lives in the application layer, alongside the
metric_threshold rule parameter it is coupled to" -- so this is that layer, and a member
with no producer is a null nobody can explain.

`Metric` enforces that exactly one of `value` and `unavailable_kind` is set, because a row
with both lets a renderer show a figure beside a sentence explaining its absence.

**The table could not hold the reason until Unit 27.** Migration 011 got the
missing-is-not-zero half right -- `value` is nullable, paired with `n_obs` -- and had
no column for *which* absence, so all four collapsed into one NULL. That is the Unit
23 lesson one layer down: `insufficient_history` means wait for the backfill,
`weights_withheld` means go and look at a price feed, `no_benchmark` means no amount
of waiting helps, and sending somebody to do one when they needed another is the
whole cost. Migration 022 adds `unavailable_reason` and `n_holdings`, with **no
CHECK** for the same reason 011 put none on `metric`, so `store/portfolio_metric` is
where the value-xor-reason invariant is preserved on the way in and re-asserted on
the way out.

**There is a fifth absence, and it is not in `METRIC_UNAVAILABLE_KINDS`.** A metric
can have **no row at all**, which means `compute_portfolio_metric` never ran for
that day -- the scheduler is stateless and nothing replays a backlog. That says
"look at the queue" where every stored reason says something about the data, so it
gets its own token (`services/alerts.NO_METRIC_ROW`) rather than borrowing
`insufficient_history`, the nearest existing word and the wrong one. `on_date`
therefore **omits the key** rather than returning a row of nulls: an absent row and
a row saying "absent" are different claims, and only the second is evidence the job
ran.

**Two reads, and the evaluator must use the narrower one.** `on_date` answers for a
specific day and `latest` answers "the best figure there is". The evaluator reads the
day it is evaluating, because a threshold crossed last Tuesday and not since is not a
threshold crossed today -- reading the newest row would make a stalled job look like
a steady signal. Same split `latest_daily` grew a `src` parameter for.

**The window stored is not the window designed.** Block 07 section 1.2 gives each
metric its own window; `get_risk_metrics` has one, `RISK_WINDOW_DAYS = 365` calendar
days, argued in place because a trading-day count is a per-exchange fact and this
portfolio holds both a 24-hour pair and a US equity. What is stored is what was
computed, and the consequence has to be said out loud: a correlation over ~250
sessions is a **smoother** estimate than one over 60, so a threshold cannot be
carried across from the design doc unexamined. Measured on the demo ledger,
`avg_pairwise_corr` is about 0.27 against section 1.3's example threshold of 0.75.

**Two counts, not one.** `n_obs` counts observations (dates in the shared window) and
`n_holdings` counts positions. One field carried both for a commit, which put "41" meaning
days on one row and "9" meaning holdings on the next with nothing on the wire saying which
-- and these rows go to a model, so a reader comparing them infers a window that never
existed. That is `PnlOut.resolution`'s rule arriving in a second place: a field that
sometimes means one thing and sometimes another forces a branch at every read site forever.
A new metric has to say which counts apply to it, and `None` in either is a third state
rather than a zero -- a concentration has **no** date count, because it is a snapshot and
not a statistic over a series, and a benchmark-relative metric has neither. Both are
populated on a refusal wherever they are known: `insufficient_history` with `n_obs=41` says
how much longer to wait and a bare null does not.

The four reasons are four different things to do about it, which is the whole point of them
being separate:

- `insufficient_history` -- fewer than `MIN_CORR_OBS` dates on which *every* instrument has
  a return. That floor is migration 011's own figure and its own argument: below 60 days "a
  correlation is meaningless, and writing NULL is better than computing a number from 12
  points -- the latter silently manufactures a false signal".
- `weights_withheld` -- a weight is needed and the portfolio's weights are withheld, which
  happens all-or-nothing whenever any holding could not be priced. This is Unit 16's
  `weight`-versus-`cost_share` asymmetry arriving here: a concentration of a subset of the
  money is not the portfolio's concentration. The weights are read off
  `_value_whole_portfolio`'s own result, never recomputed, so a concentration here cannot
  disagree with the weight `/holdings` renders.
- `not_enough_holdings` -- fewer than two holdings, so a pairwise statistic has no pair.
  There is nothing to wait for; the question does not apply.
- `no_benchmark` -- no benchmark **comparison** exists in this deployment. Not a third
  flavour of insufficient history, and since Unit 34 not a data problem either: `SPY` was
  an `instrument` row with **no `instrument_alias`**, so nothing could fetch a bar for it
  and no backfill would have helped; it now carries an `alpaca` alias and three years of
  both adjustment series. The refusal did not move, because it never depended on the data
  -- `refuse("beta_vs_benchmark", "no_benchmark", ...)` is an unconditional literal, and
  `portfolio_risk` still takes no benchmark parameter at all, because a parameter with no
  implementation behind it is an abstraction whose branch no test can reach. What changed
  is that the token now names one blocker instead of two, and whoever writes the
  comparison does not also have to wait three years for a history.

Two rules the window itself has to follow. The shared window is an **intersection**, not a
union: a covariance over a union pairs a real return against a hole, and filling the hole
with zero states that the price did not move on a day nobody observed it. And a held
instrument with **no bars at all** must still reach the domain as an empty series -- the
store omits it, and omitting the key instead made `avg_pairwise_corr` report
`not_enough_holdings` for a two-holding portfolio where one holding had no history, which
names the wrong problem and sends a reader to the ledger instead of to the bars.

Finally, `var95_1d` and `es95_1d` are **positive fractions of loss** and are historical
simulation over *today's* weights. That is not a backtest and the distinction is the
constant weights: a realised path would be a P&L curve over time, which is on this project's
Do Not list.

## A facts field, or anything that changes what a report can state

`facts` is frozen at `facts_ready` and never rewritten, so a field's meaning is
fixed for every document already in the archive. That is what makes the version
rule load-bearing rather than bureaucratic: **A/B comparison of two narratives is
valid inside one major version**, and `prev_period` is the first code that enforces
it -- a stored predecessor under a different major is refused with
`facts_version_incomparable` rather than quietly compared.

The practical consequence for a change: **adding an optional field is free**
(minor bump, comparability preserved), and **shipping a field whose semantics later
change is not** (major bump, every prior report becomes incomparable). This is the
whole argument for `facts_version 1.0.0` carrying every section of the schema with
five of them marked unavailable, rather than omitting the five. An absent key and a
key that never existed are indistinguishable to a reader; a named refusal is not,
and filling it in later costs a minor bump.

`FACT_UNAVAILABLE_KINDS` is **composed by splat** from
`risk_model.METRIC_UNAVAILABLE_KINDS` and `performance.TWR_UNAVAILABLE_KINDS`,
never restated. A domain module must not import a services tuple -- import-linter
forbids it and the layering says why -- so each pure module owns its own absences
and the service folds them together. A unit test asserts the composition rather
than the resulting literal, which is what keeps a token added in `domain/` from
going missing on the wire.

Two pairs must never be collapsed, and both were nearly one token:

- **`metric_not_computed` against `insufficient_history`.** The first means no
  `portfolio_metric` row exists and sends a reader to the job queue; the second
  means a row exists and declined, and sends them to wait for data.
  `store/portfolio_metric` keeps them apart by returning a mapping that **omits**
  a metric with no row rather than filling in a null, and the distinction has to
  survive the trip onto the page or that design does nothing.
- **`not_implemented` against `not_applicable_to_period_kind`.** "Write the code"
  against "nothing to do, the schema says so on purpose". A weekly report withholds
  `var95_1d` by choice, and reporting that as `not_implemented` would put a
  permanent item on somebody's backlog.

**A field a preference decides carries one extra rule.** Unit 30c let
`report_focus` reopen two weekly withholdings -- `var95_1d` and the attribution trim
-- and both were withheld on a *judgement* about what is worth a reader's attention,
never on missing data. That is the line: a preference may reopen a judgement and may
never conjure a row, so `metric_not_computed` and a metric's own refusal are
untouched. Only an attributable tier may move a field, because
`DEFAULTS["report_focus"]` is `"risk"` and admitting a default would silently
overturn section 2.2 point 5 for every reader who never chose. And the document has
to record which reading shaped it, or two reports of one period kind carry different
fields for a reason nothing on the page explains.

## A figure a narrative is allowed to write

`services/report.render_facts` is the only producer of the rendered figures table,
and that string has **three** consumers: the user message a narrative turn is
given, the whitelist `numeric_verify.verify_within` grounds its output against,
and -- from the delivery gate onwards -- the body of the mail. They have to be one
string. `enrich_alert_narrative` established the shape against a five-line alert
body and states the reason there: a figure the prose is allowed to quote is by
construction a figure the reader is looking at.

**What makes it a dependency row rather than a formatting choice** is that
`verify_within` is unforgiving in a way a renderer can silently violate. Its
whitelist is `{abs(n.value) for n in extract_numbers(source)}` -- plain `Decimal`
value equality, with none of `verify`'s `renderings` tolerance. So:

- **Quantize.** `facts` holds full precision on purpose: `Position.realized_pnl`
  lands on `ledger._divide`'s eighteen-place scale and a real July document carries
  `16227.03338931999999999991`. Print that and a model writing `16227.03` is
  reported as having invented a number -- and in the log that is indistinguishable
  from a hallucination. The audit copy stays in `report.facts`; the rendering
  carries what a reader and a checker can share.
- **Render both forms of a ratio.** `0.08479618` and `8.48%` are two unrelated
  numbers to the checker, so whichever form the table omits is a form the prose
  cannot legally use however correct it is. This is Unit 28's "the honest fix for a
  thin paragraph is to widen `rendered`" applied to *renderings* rather than to
  content -- the axis it was not applied on.
- **Print every refusal in words.** `_REASON_TEXT` must cover
  `FACT_UNAVAILABLE_KINDS` exactly, and a token that reaches a reader raw looks
  deliberate rather than missing. It is also what lets `report@1` ask for the
  withheld figures to be named: the reasons are inside the whitelist, so saying
  them is grounded rather than invented.

The enforcing test is a round trip -- quote the table back at itself and nothing
may be reported as invented. A thousands separator the extractor reads differently,
a currency mark it does not know, a unit applied on one side only: each of these
fails a compliant narrative and none of them looks like a renderer bug from the
log. Measured before `report@1` was written, and the number it produced is the
reason the prompt says what it says: sixteen figures in a hand-written compliant
draft against forty available, and not one false failure.

### Adding a field is a minor bump, and that has a structural half

Section 2.2 says an added optional field stays A/B comparable. Two things have to
be true for that to hold, and only one of them is about versions.

**The wire type has to mark it `NotRequired`.** `report.facts` is frozen, so a
document written under the previous minor will never gain the key -- and FastAPI
validates a response against the declared type. A required key type-checks
perfectly, passes every unit test that builds its own fixture, and then answers
**500** for every report the archive already holds. That is not hypothetical:
`data_quality.covered_sessions` shipped required in Unit 29c and the archive page
said the API could not be read, on eight real reports, until it was relaxed.
`tests/contract/test_reports_api.py` stores a document without the key and asserts
a 200, because `get_type_hints` reports the annotation either way and a fixture
builder has no reason to omit a field.

**Every renderer has to tolerate its absence.** `render_facts` and
`lib/reports-view.coverageLabel` both have an arm for the older shape, and the
second is in `lib/` rather than in the component precisely because that arm runs
against nothing else -- a branch reached only by legacy documents is a branch no
one exercises by using the page.

### `data_quality.missing_bars` holds instrument symbols, not dates

`series.PnlSeries.incomplete` says so in its own docstring -- "the instruments that
withheld at least one day" -- and the name in `facts` reads as dates. Two renderers
were built on the wrong reading before anybody checked: `render_facts` labelled the
list "Days with no complete valuation" **inside the table a narrative is grounded
against**, and the coverage header computed `sessions_count - missing_bars.length`,
subtracting a number of holdings from a number of sessions and printing it as the
element `page-reports.md` calls the most important on the page. Both read correctly
only because every report that existed had the list empty.

Renaming the field would change a field's meaning, which is a **major** bump and
breaks comparability with every report already written. So the name stays, every
renderer labels it for what it is, and the count the coverage ratio is built from is
stated by the function that computes it rather than reconstructed by a page.

## A second writer on `report`

Block 02 section 9 makes `report.facts` immutable once `status` reaches
`facts_ready`, and says outright that the guard is the application layer -- no
CHECK, no trigger, one write path. So `store/report.freeze_facts` **is** the
constraint, and anything creating a row with its own `INSERT` removes it.

The freeze is a `WHERE` clause on the upsert's `DO UPDATE`, not a read-then-write,
and the difference is not theoretical: `periods_closed_on` returns a bounded
catch-up list, so a recovering queue can legitimately hold several `agent_report`
jobs at once. A read-then-write races there, and the loser overwrites a document
somebody may already have been sent.

`pending` and `failed` rows are overwritten on purpose. The freeze point is
`facts_ready`, not row creation, and a period that failed to compute has nothing
anybody could have read.

**Act on the return.** `freeze_facts` gives back `(report_id, wrote)`, and `wrote`
being False is the ordinary answer on a catch-up run rather than an error. It is a
value and not a swallowed no-op because the caller has a decision to make with it:
an already-frozen report does not need a narrative job queued behind it.

One thing `report.facts` being `jsonb NOT NULL` decides for you: "a failed report"
and "no report row" are different states and the caller must choose deliberately. A
period whose *frame* is unknowable -- an unfoldable ledger, a period outside the
captured calendar -- gets **no row**, because an archive entry that cannot say
which period it describes is worse than a gap. A period that is knowable but partly
unstatable gets a row with reason tokens. An archive with holes against an archive
with lies.

## A second narrative for one report

Two write-once rules live in `store/report.py` and this is the second. Neither has
a CHECK or a trigger behind it, so the module is the whole of the constraint.

`report_narrative` is on the append-only list, so regenerating prose against one
frozen set of figures adds a `version` rather than replacing one. That is the A/B
view and it is the point. What makes the comparison mean anything is that exactly
one of those versions is the one a reader received, and that it cannot move
afterwards -- otherwise "the report you actually read" changes every time somebody
re-runs the job and no row records that it did.

So `publish` is `UPDATE ... WHERE delivered_narrative_id IS NULL AND status =
'facts_ready'`, the `outbox.attach_narrative` shape, and **the caller must act on
its return**. A `False` is the ordinary answer on a concurrent second writer, not
an error: the narrative row it just wrote is a legitimate version and nothing is
rolled back.

The status half of that guard is doing separate work. Publishing a `pending`
report would attach prose to figures still moving; publishing a `failed` one would
attach prose to a document that says it could not be computed.

**A withheld summary writes no row at all**, and `narrative text NOT NULL` is what
enforces it rather than a convention somebody has to remember. So the failure state
is exactly `facts_ready` with zero narratives, which is the shape Block 07 section
2.6 describes -- and "the model produced nothing publishable" is an absence rather
than an empty string that a renderer would have to special-case.

There is a cheaper guard in front of the compare-and-set, and it is not redundant
with it. `report_narrative`'s handler refuses a report whose status is not
`facts_ready` **before building a client**, because a re-queued job on a published
report would otherwise pay for a turn whose result `publish` then declines. Two
guards, and only the compare-and-set survives a genuine race.

## A reporting period's bounds, or a new period kind

The bounds are Gregorian -- Monday to Sunday, the first to the last of the month --
and `domain/report_period` touches the captured calendar in exactly one function,
`sessions_count`. A structural test asserts that, because the failure mode is
silent.

The argument is `UNIQUE (user_id, period_kind, period_start)`. A session-derived
`period_start` is a fact about `app/domain/calendar_data.py`, and that file is a
**capture**: re-run `scripts/capture_exchange_calendar.py` with a corrected holiday
and the first session of some week moves by a day. The unique key would then admit
a *second* row for the same week, and the archive would hold two documents claiming
one period with no rule for which one a reader was sent. A Gregorian bound cannot
move.

Nothing is lost, because the session information a reader wants is
`period.sessions_count`, which section 2.3 puts in `facts` precisely so the
boundary is auditable after the fact. A period says which days it spans **and** how
many of them the market was open.

That decision also settles the trigger, and this is the part worth copying if a
third period kind ever arrives. Because the bounds are arithmetic, "has this period
closed" is one comparison -- `period.end <= trading_day` -- rather than a calendar
lookup. It cannot raise `CalendarUnavailable` while deciding whether to do any work
at all; a month-end that is also a Friday closes two periods with no branch; and a
period the scheduler slept through **stays closed**, so a bounded look-back
produces it the moment the chain recovers.

Do not confuse that date with `meta.trading_day`. The latter is
`ingest_poll.settled_utc_day`, a venue-agnostic poller bookkeeping stamp meaning
"the nightly run whose data day is D has completed", and it is used for exactly one
thing: `is_kind_done`, where it **must** match the stamp
`compute_portfolio_metric` was given or the prerequisite never fires and the job
dies daily saying only "waiting". Which periods closed is a calendar question about
a date. Two questions, two functions, and `ARCHITECTURE.md` already records that
`trading_day_of` and `last_settled_session` differ by a day mid-session -- this is
the same shape one layer up.

## Reading `portfolio_metric` from anywhere that is not the evaluator

Three reads now, and picking the wrong one is a bug that looks like missing data.

- **`on_date`** -- one exact day. Right for `evaluate_trend_alerts`, which must
  read the day it is evaluating: a threshold crossed a week ago and not since is
  not a threshold crossed today.
- **`latest`** -- the newest row of all, whatever day it came from. Right for a
  page that wants the best answer there is.
- **`on_or_before`** -- the newest row per metric dated at or before a day. Right
  for a **report**, and neither of the others will do.

A monthly period ends on a Gregorian bound, so its last day lands on a weekend
roughly two months in seven, and `compute_portfolio_metric` writes nothing for a
day the market did not settle. `on_date` would therefore report
`metric_not_computed` for most monthly reports -- and send an operator to inspect a
job queue that was working perfectly. `latest` fails in the opposite direction: a
report about July must not quote a figure computed in September, because a
historical document that silently refreshes is not a document.

The stored row is also deliberately preferred over recomputing from
`get_risk_metrics`. That stored row is the one `evaluate_trend_alerts` fired on, and
recomputing against a `daily_bar` table that has since been backfilled produces a
report whose risk figures disagree with the alert mail the reader already received.


## A second writer on `alert_state`

`store/alerts.upsert_state` takes an `expect` and **returns whether it
applied**, and a caller that ignores the answer is the defect rather than the
guard. That row is written whole from a snapshot `evaluate()` reads once at the
top of its loop, so any other writer -- today only the acknowledgement -- is a
lost update: the branch that then runs is `_renotify`, which sends a mail and
writes `FIRING` back over an `ACKED`, in a window one evaluation interval wide
sitting exactly where the button is. Guarding the *ack* does not help; the ack
succeeds and is overwritten. **The `continue` is the load-bearing half**:
skipping only the state write leaves the `alert_event` append and the `outbox`
insert to record a transition that did not happen and mail somebody about it,
which is worse than the lost update because an append-only audit table has no
correcting record. `expect=None` means the caller read **no row**, and
`alert_state.state = NULL` is never true, so a row that appeared meanwhile is
left alone -- the one place in that file where NULL-not-matching is
load-bearing. A test asserting the refusal must reach the branch: seeded inside
its cooldown or past its daily cap, `_renotify` returns the status unchanged, no
write is attempted, and the test passes having checked nothing.

**On the rule side there is a second writer now too, and it is not a `DELETE`.**
`store/alerts.retire_rule` clears `is_current` and the row stays. `alert_state` and
`alert_event` both reference `alert_rule(id)` with no `ON DELETE`, so deleting a row
the worker has ever evaluated fails on `alert_state_alert_rule_id_fkey` -- confirmed
the hard way while cleaning up after a live test -- and `alert_event.rule_version` is
what says which threshold an alert three months ago fired on, so keeping old versions
is the point rather than a constraint to work around. Retiring frees the partial
unique index `(user_id, rule_key) WHERE is_current`, so the same key can be written
again, and `create_rule` derives `coalesce(max(version), 0) + 1`: a collision that
appears only on the **second** create, which is the one nobody runs by hand

## A rule type, a reference, or anything that changes what can be evaluated

### A deactivated instrument is a seventh verdict, and it is **not** a seventh capability

`capability` is a decision table over what the codebase has written: it cannot move
without a deploy, which is precisely what lets a caller read it before it reads anything
else. `is_active` is a column. Folding the two together would make a rule come back
`unsupported` or not depending on the contents of a table -- the failure
`docs/LESSONS.md` records this codebase getting wrong once, when a verdict depended on
whether a price happened to be in Redis.

So `INSTRUMENT_INACTIVE` is a verdict `evaluability` returns and `capability` never can,
`CAPABILITIES` stays the closed **six**, and `EVALUABILITY_VERDICTS` is the closed
**seven** every consumer that must handle all of them reads --
`services/alerts._SKIP_MESSAGES` asserts against that one at import, and asserting
against the narrower tuple is what would let the new verdict arrive with no sentence and
turn one refused rule into a dead job.

**The ordering is code, then the instrument, then the calendar.** Code first for the
reason it already was: a reference refused on every venue must not blame a venue. The
instrument before the calendar because a deactivated instrument is not being fetched at
all, so "needs a trading calendar" would send somebody to capture a calendar for a feed
nobody is reading. `instrument_active` is asserted `None` **iff** the rule is
portfolio-scoped, the same iff `calendar_coverage` obeys and for both of its reasons: a
bool on a portfolio rule is a claim about a row that does not exist, and a default of
`True` on an instrument rule reports a switched-off instrument as evaluable -- an absent
marker read as a value, twice.

**The rule is not dropped from the fan-out, and that is the decision.** All three fan-out
queries in `store/alerts` used to join `AND i.is_active`. Deactivating an instrument
therefore removed its rules from the worker's result set: evaluation stopped, the state
machine froze at whatever it last was, and `get_alerts` went on listing the rule because
it is rule-first. Nothing said anything. A rule that silently never fires cannot be told
from one being watched, which is what
`test_an_unknown_metric_is_refused_rather_than_assumed` names and why the account
dimension did not narrow this fan-out either. The two fan-outs have to agree, because one
decides what `/alerts` lists and the other what the worker evaluates.

`t1_instrument_id` stopped filtering for the same reason one level out: it resolves the
symbol in an `/alerts` URL, and a listed rule that cannot be addressed is a tab stop whose
activation does nothing.


`domain/alert_engine.capability` and its closed set of **six**, plus
`EVALUATED_RULE_TYPES` and `EVALUATED_REFERENCES`. `SESSION_SENSITIVE_REFERENCES`
is gone: it named `day_open` as the one reference that needed a session, and
since Unit 26a-2 the calendar gates every reference, because `prev_close` needs
the trading *day* and an uncovered venue cannot supply one either. Deliberately
**not**
`store/alerts.MINUTE_RULE_TYPES`, which answers a different question: that tuple
says which rules the minute job *selects* and it contains `vol_normalized_drop`,
which is selected and then skipped -- deriving the page's verdict from it
reports a rule as evaluated that the worker declines every minute. **Five**
refusals, five fixes, five sentences: a type nobody wrote, a reference nobody
wrote, a metric nobody wrote, a venue nobody captured, and a capture that has
reached its horizon. `services/alerts._SKIP_MESSAGES` is asserted equal to
`CAPABILITIES` minus `evaluated` **at import**, because a verdict added without a
sentence there raises inside the log call and turns one unsupported rule into a
dead job. The last two make the verdict per **(rule, instrument)**, because one
rule is evaluated on BTCUSDT and refused on an uncovered venue in the same
breath. `day_open` on AAPL used to be that example and is not any more -- XNAS has
a captured calendar, so it reads the session open; XSHE has none, and
`exchange_calendars` has no Shenzhen calendar to capture.

Two things about the verdict changed with the calendar and are easy to undo by
accident. The set is **six**, and two of those members are separate because a
venue nobody captured (`reference_needs_clock`) and a capture that has reached
its horizon (`no_calendar_for_day`) are different fixes. And the calendar answer is composed
with the rule answer by `evaluability` rather than passed into `capability`:
`capability` must stay a decision table over what the codebase has written, or a
verdict starts moving when a captured artefact and today's date do. `_read` and
`get_alerts` both go through `evaluability`, so the ordering between the two
questions lives in one place instead of in both callers. Adding a member needs copy in both catalogues or `capabilityLabelKey`
falls back to a sentence nobody wrote, and `frontend/lib/alerts-view.chipKind`
reads capability **before** state -- reachable not by editing a rule (a new
version is a new `alert_rule.id`, so no state) but by a **code** change leaving
a row with its id intact.

**The third reference is what made the account load-bearing.**
`EVALUATED_REFERENCES` held exactly two until Unit 51 and both were pure price
comparisons: `prev_close` and `day_open` fire at the same instant under every
account, so the account was a label. `cost_basis` is folded per account, so one price
gives two answers -- 90 against an average of 100 is a 10% fall and against 200 it is
55% -- and the fold runs once per (user, account, day) for a whole run, counted by a
test rather than trusted, because a cache keyed on the wrong thing still returns the
right number. A position folded flat keeps a real `avg_cost` and is **dropped** rather
than compared against, or a holding somebody sold out of reports a drawdown against
its cost for ever. That is missing-is-not-zero one layer in from where this file
usually states it.

Adding a third member also exposed how `_read` dispatched: `if ref == "prev_close":
... else: <day_open>`, correct only while the tuple held exactly two. A third
reference would have gone down the `day_open` arm and produced a wrong number with no
error. It is three named branches and a raising fallthrough now, the shape
`domain/ledger._apply` already had.

The refusals that remain are not all the same kind, and the difference decides who
gets sent to fix what. `vol_normalized_drop`'s estimator exists
(`risk_model.estimate_vol`), `trailing_high_n`'s bars are in `daily_bar`, and the two
benchmark metrics have SPY's two adjustment series -- in all three only the reading
code is missing. `limit_proximity` is the one still genuinely blocked, on an A-share
spot feed this build has no code for

## Which account a rule is about

The account is a field of `alert_rule.spec` rather than a column, and that choice is
what keeps the change small: one rule belongs to one account, so `(rule, instrument)`
still identifies an alert. `alert_state` is not widened, `events_for`'s
`IS NOT DISTINCT FROM` is unchanged, `alerts-view.parseSelection` keeps its grammar,
and URLs written before the account existed keep resolving to the row they always did.
The column shape was considered and rejected for the opposite reason: `metric_threshold`
is about a portfolio that spans accounts, so the column would have to be nullable, and
`NULL` would then mean both "spans every account" and "no account applies".

**The schema is documentation and not a gate.** `schemas/alert_rule.v2.json` says the
field is required for every instrument-scoped type and forbidden for `metric_threshold`,
and nothing checks that at runtime: there is no `jsonschema` dependency in the project,
and the five places that cite the schema are all prose. So `services/alerts._account_of`
is the only copy that can refuse anything, and it refuses in both directions. A missing
account is not "every account" -- the fan-out is about what one account holds, so an
absent value would widen a rule silently. An account on a portfolio rule is refused too,
because `portfolio_metric` has no account dimension and accepting one would put a figure
under a heading naming a scope it was never narrowed to.

**Existing rows get a new rule version, not an edited spec.** `alert_event.rule_version`
references what fired, so editing the current version rewrites what past events were
evaluated under. Migration 029 retires version 1 and inserts version 2 in full, which is
026's precedent.

The account was also **not** distributed by a loop, and the reason generalises: a rule
fans out over the whole T1 watchlist and `alert_rule` carries no `instrument_id`, so
"the account that holds the instrument" is not a single value for a rule. The seeded data
lands in that ambiguity -- BTCUSDT is held by two accounts -- and a quantity tie-break
would be the invented answer section 6 refuses for a chain of corrections.

**Two fields on the wire, and the second is not decoration.** `account_id is None` says
the rule is portfolio-scoped. An `account_id` that resolves to no name is a broken
reference, and with one field it would render as the first -- telling a reader the rule
watches every account, which is the widest available claim drawn from the least
information. `frontend/lib/alerts-view.accountLabel` therefore returns three answers, and
`frontend/tests/alerts-view.test.ts` pins that the third is not the first.

Names come from `store/ledger.all_accounts` and never from `accounts_for`, which filters
`is_active`. A closed account is still the account a rule is about; losing its name there
would make a closed account indistinguishable from a deleted one.

**Presence and ownership are two doors, and only the second asks whose account it
is.** `_account_of` refuses an absent account and a portfolio rule that carries one.
It does not ask whether the id belongs to this user, because it runs over rows that
are already stored, and raising there would take down the evaluation of every other
rule for one bad row. The check that matters sits at the write door, which Unit 52
built: `services/alerts.create_rule` reads `all_accounts` for the user and answers
`unknown_account`, so an id that is not theirs never becomes a rule. A foreign id
that predates that door still surfaces downstream as a null `account_name`, which is
the third answer `accountLabel` exists for rather than a silent widening

## A rule somebody wrote, and one that is retired

`/alerts` could list rules and acknowledge them, and every rule in the database had
been written by a migration: no store function, no service function, no route. The
page's own docstring said why and named a blocker migration 029 had answered one unit
earlier, which is the shape of stale rationale this file exists to catch.

**Removing a rule is retiring it, and the schema decided that.** The argument is under
`A second writer on alert_state`; the consequence for whoever adds the next write is
here. `retire_rule` returns whether it applied, so a caller ignoring the answer
reports success for a rule that was already retired or was never this user's. And
`create_rule` derives `coalesce(max(version), 0) + 1`, so a key written, retired and
written again is version 3 -- the collision that appears only on the second create,
which is the one nobody runs by hand.

**Only what can be evaluated may be created, and the list is derived.**
`CREATABLE_TYPES` is built by calling `capability`, so a type that gains an evaluator
appears in the form with no edit here and one that loses it disappears. A hand-written
list puts a control in front of a reader that makes something guaranteed never to
fire, and renders it as a rule being watched -- the failure `EVALUATED_RULE_TYPES`
exists to prevent, arriving one layer up.

**The unit a threshold is collected in must equal the unit the page prints.**
`METRIC_IS_PERCENT` moved into `domain/` for that: the form and the mail both need the
fact, and a second copy fails silently. A form in percent against an evaluator in
ratios writes a rule that fires a hundred times early and a notification that
correctly says so. `assert set(METRIC_IS_PERCENT) == set(EVALUATED_METRICS)` runs at
import, and a test asserts it again for the reader who never imports the module.

**The form's copy of that vocabulary is hand-written, and the derivation stops at the
API.** `frontend/lib/alerts-view.CREATABLE_RULE_TYPES`, `CREATABLE_REFERENCES` and
`CREATABLE_METRICS` are three lists a reader is shown, and nothing computes them from
`capability`: there is no resource carrying it. Their own docstring is honest about
that -- the backend refuses the rest with its own token, so these lists decide what is
*offered* and not what is *allowed*. The cost is the mirrored-constant shape this file
tracks everywhere else. A reference gaining an evaluator is **two** edits, and
`frontend/tests/alerts-view.test.ts` pins the types at length 2 and asserts
`trailing_high_n` is absent, so that test moves with the list instead of catching it
standing still. Forgetting the frontend after adding one leaves a control offering less
than the engine can evaluate, which is the mild direction; forgetting it after removing
one is a form that writes a rule the worker declines every minute.

Two of the refusals belong to the account -- `account_required` and
`account_forbidden` -- and they are the write door's copy of what `_account_of` refuses
over rows already stored. Thresholds and both ids cross the wire as digit strings, so
nothing on this path reaches for `Number()`

## A chip, a state, or any other thing `/alerts` renders

`frontend/lib/alerts-view.ts`, and `frontend/tests/alerts-view.test.ts` must
pass. `CHIP_TREATMENTS` is a **value** because acceptance criterion 1 --
"distinguishable with colour removed entirely" -- is not a question
`scripts/measure_layout.py` can answer, and a greyscale screenshot compared by
eye is a judgement rather than a check. The fingerprint is the **whole**
treatment: `FIRING` and `ACKED` share a glyph deliberately and `OK` and
`RESOLVED` share a border, so asserting on either axis alone passes while two
chips look identical. No treatment may name a direction-of-money token. **Eight,
not the spec's seven**: `never_evaluated` is its own treatment because a rule
with no `alert_state` row is not `OK`, and it is *dotted* where `no_evaluator`
is *dashed* -- two absences, two waits, one for the next evaluation and one for
somebody to write code. Glyphs live in `frontend/messages/` rather than here,
because `scripts/check_ascii_source.py` scans `frontend/lib` and a glyph on a
screen is a UI string

## A client island on a server-rendered page

Two rules, and the second is narrower than it looks. A **function** cannot be
passed to a client component, so an island takes `messages` and calls
`makeTranslate` itself -- `ChatClient`'s call site has said so since Unit 7b-1
and three new islands took `t` anyway, which 500'd the whole page. And a server
component may import a **component** from a `"use client"` module and *nothing
else*: its other exports are client references, so a message-key list living
beside its island came back as a proxy and `for (const key of keys)` threw "keys
is not iterable". Shared values go in a module that is neither --
`lib/alerts-view.ts` here. Neither defect is visible to the build, TypeScript,
eslint or the unit suite, all of which stop at the module boundary; only a
render reaches the seam, which is why the render pass is part of a unit's middle
rather than its end. `i18n.pick` exists so only the keys an island reads cross:
`catalogue(locale)` sends all 292, which works and stops the props from saying
which copy the component uses

## A live figure on a page that otherwise ships no client JavaScript

Decide it knowingly, and know that the answer has already moved once. `/` and
`/holdings` shipped none and that was a stated property until Unit 52b;
`/alerts` never could, because the sustain countdown and the
queued-notification counter both change with nothing on the server changing, and
a countdown frozen at 43 seconds reads as a stalled machine rather than a stale
page. The island owns the **clock and nothing else**: `sustainRemainingSeconds`
and `queuedForSeconds` take `now` as a parameter and live in
`lib/alerts-view.ts`, so the edge cases -- a deadline already passed, a
notification already sent, a state with no window -- are testable, which they
are not inside a component. The instant parsing is
`money.secondsUntil`/`secondsSince`, because `Date.parse` returns a JS number
and signals failure with `NaN`, and `Number.isNaN` is blocked everywhere but the
one module where a number's failure mode is reviewed. It answers `null` rather
than `0` for an unparseable instant, and is deliberately **signed** -- a
negative countdown means the window elapsed and nothing has re-evaluated, which
the caller has a sentence for.

**A second island took that property from all three pages**, deliberately, and it
has a row of its own below. What belongs here is only the consequence for this
one: two islands now share these pages, they own different clocks, and the
countdown's arithmetic staying in `lib/alerts-view.ts` is what keeps them from
being one component with two jobs

## A page that must not go stale while somebody is looking at it

Every page was `force-dynamic` with `cache: "no-store"`, which made every figure
correct at the instant it rendered and never afterwards. Nothing re-fetched, so a
board left open through a session showed the opening price all afternoon -- under a
freshness label that was itself stale. `as_of` said so honestly, which is the only
reason that was a wart rather than a lie.

**The island owns the clock and nothing else, read as narrowly as it can be.**
`router.refresh()` re-runs the **server** component, so a refreshed figure comes off
the same render path as the first paint. A client-side fetch would have introduced a
second way to compute a figure, which is what the layering in section 3 is spent on
avoiding. The pages that ship it are `/`, `/holdings` and `/alerts`; `/reports` and
`/settings` do not, because a frozen report is a frozen report. `/` and `/holdings`
shipped zero client JavaScript before this, and spending that was a decision rather
than a drift: a page whose prices move and never change is worse than three kilobytes
of clock.

**`REFRESH_SECONDS` and `shouldRefresh` are in `lib/` and not in the island**, for
two reasons this file states elsewhere and that both apply here. A condition written
inside a component has no possible test under a node-only `vitest.config.ts`. And a
server component importing a non-component value from a `"use client"` module gets a
client reference rather than the value, which is `LiveDuration`'s recorded defect.

**Both of `shouldRefresh`'s false answers are failures that happen, not failures that
could.** A hidden tab does not poll, or a dozen forgotten tabs hit the API once a
minute each for a reader looking at none of them -- and returning to a tab refreshes
immediately instead of waiting out the interval, because an hour-old tab is the
staleness this exists for. A page with a focused form does not refresh either:
`/holdings` and `/alerts` both carry forms, and a re-render underneath somebody typing
is the data loss nobody can report -- they typed, it went, and nothing recorded a
failure. React would probably preserve an uncontrolled input through a patch, and
probably is not the standard for a half-entered transaction

## A write on this API, or a form in the frontend

`web-api` is no longer read-only; sections 1 and 5 say so. A write is a **server
action** in `app/actions.ts`, not a second BFF route: `app/api/chat/` exists
because SSE has to stream to the browser, and nothing else does, so a form
submission keeps the property both preference toggles have -- it works with **no
client JavaScript** and the next paint is already correct because
`revalidatePath` re-renders the server tree. Verify it by posting the rendered
form's own action id **without** a `Next-Action` header: that header is the
JavaScript path, and confirming mechanism A by exercising mechanism B is the
mistake `docs/LESSONS.md` records. Idempotency belongs in `domain/`, not in a
check in the service -- `acknowledge` returns no `from_state` for a state
already ACKED and the caller appends an event only when it transitioned, which
is the whole guarantee, because the runtime is at-least-once and `alert_event`
is append-only. The redirect must carry the scope **and** the selection: this is
a POST landing back on a filtered view, and losing `?account=` silently changes
what every figure is about.

**The second and third writes on `/alerts` are a create and a retire**, and the
create's vocabulary is **derived**: `domain/alert_rules.CREATABLE_TYPES` is built by
calling `capability` rather than by listing types, because a form that could write the
rest would be a button that makes something guaranteed never to fire and renders it as
a rule being watched. `METRIC_IS_PERCENT` moved into `domain/` for the reason every
other mirrored constant here did: the form collects a threshold in the unit the page
prints, and a second copy fails **silently** -- a form in percent against an evaluator
in ratios writes a rule that fires a hundred times early and a notification that
correctly says so. Thresholds and both ids cross the wire as digit strings, so nothing
on this path reaches for `Number()`. And the empty state has to render **after** the
create panel: it returned before it, so a reader with no rules -- the one who most
needs to write one -- had no way forward

## A transaction somebody typed in

`txn` had one writer from migration 002 until Unit 39: `scripts/seed_demo_portfolio.py`,
reading a JSONL fixture. So the product's answer to "where do I add a stock, or change
what I hold" was *nowhere*, and the honest answer to an empty account was a shell script.
In an append-only model changing a holding is **writing another transaction**, and this
row is what that write has to get right.

Almost none of it is new machinery. The schema was built for hand entry in 2026 and had
simply never been used: `txn.source` defaults to `'manual'` while the seed writes `'csv'`,
so the two channels can never collide inside `UNIQUE (user_id, source, external_id)`; that
index is the idempotency; and four CHECKs -- `sign_in`, `sign_out`, `need_px`,
`need_ratio` -- already hold the validation in the one place that really refuses a row.
The work was arranging the code so none of that is restated somewhere it can drift.

### The frontend may not put a minus sign on a quantity

`sign_out` requires `quantity < 0` for a `sell`. Negating a decimal string is arithmetic,
and `frontend/lib/money.ts` is the only module allowed one -- an eslint rule and
`scripts/check_frontend_money.py` both say so, and the scan reads comments, so the
literal cannot hide in a docstring.

So the form submits an **unsigned magnitude** plus a kind, and `domain/ledger.signed_quantity`
applies the sign. Not the route, and not `money.ts` with a new `negate()`: that would open a
legitimate exit on the no-arithmetic line for a subtraction that belongs in the backend, and
it would put the ledger's sign convention in two files with nothing tying them together.
`signed_quantity` refuses a kind outside `FOLDABLE_KINDS` rather than defaulting to positive,
which is the same attitude `fold_effect` takes: two of the three unfoldable kinds genuinely
are positive and `transfer_out` is not, so a function that guessed would be right twice and
wrong once, and the wrong one understates a holding.

It also refuses an already-negative magnitude. That is the caller having applied the sign
itself, and passing it through would double-negate a sell into a buy of the same size -- a
row that passes every CHECK and describes the opposite transaction.

### The form's vocabulary is `FOLDABLE_KINDS`, not `txn.kind`'s CHECK

The column allows seven kinds; the fold folds four and **raises** on `fee`, `transfer_in`
and `transfer_out`. One `transfer_in` entered through a form is a perfectly legal row that
puts `/holdings`, `/` and the holding detail page into their whole-page fold-failure state
-- a correct write and a broken product, with nothing going red anywhere.
`fixtures/portfolio/demo_txns.jsonl` records the same hazard under `no_fee_transfer_rows`.

`ENTERABLE_KINDS` is therefore `FOLDABLE_KINDS` and the two must not become two lists that
agree today. The offer travels to the browser **on the wire**, from `GET /v1/instruments`,
and is deliberately not mirrored in `lib/txn-form.ts` the way the outcome set is. The
difference is worth stating because it looks inconsistent: an outcome is a *response* the
page needs copy for whether or not the server mentioned it -- including when the server did
not answer at all -- while a kind is an *offer*, and a mirrored offer would let the form keep
rendering a control after the fold stopped understanding it.

### A dividend is refused for something the schema permits

`need_px` requires a price for `buy` and `sell` only. But `_dividend` reads
`quantity * price` as the cash received, so a dividend with a NULL price folds as **zero
income** -- a figure a reader is shown, produced by an absence. `check_entry` refuses it,
which makes the mirror deliberately *stricter* than the constraint it copies rather than a
copy of it.

The reverse asymmetry is on `split`: its `quantity` column is not a position delta and
nothing reads it, so the magnitude is not asked about at all and the form draws no quantity
box. A required positive quantity there would refuse a correctly-filled form.

The whole per-kind table is `check_entry`, in `domain/`, and the frontend's `fieldsFor`
mirrors it one-directionally: `fieldsFor` decides what to **draw** and `check_entry` decides
what to **accept**. Drawing a field the backend ignores is clutter; not drawing one it needs
is a form that cannot be submitted successfully.

### `currency` is not a field

`txn.currency` has no CHECK tying it to `instrument.currency`, and `domain/valuation` states
in as many words that "every input's currency is the instrument's, so there is nothing to
convert". A form field able to contradict the assumption the fold runs under is a defect
waiting for its first multi-currency portfolio -- and it would not surface as an error, it
would surface as a wrong total. So `services/ledger` reads the currency off the instrument
and the wire has no place to put one. What the form shows is the instrument's own currency
on the selector row, so a reader typing a price knows the unit.

### The return of `insert_txn` is the point, not a courtesy

`ON CONFLICT (user_id, source, external_id) DO NOTHING ... RETURNING id` gives a row on an
insert and nothing on a conflict, and the caller **must act on the difference**. This runtime
is at-least-once and `txn` is append-only, so "this was written" and "this was a replay" are
two things that happened, and an audit table claiming two entries where somebody typed one has
no correcting record. Same shape as `alert_engine.acknowledge` returning no `from_state` for a
row already ACKED. An id rather than a bool, because a later reversal has to point
`reverses_txn_id` at something.

That difference reaches the reader: `written` and `already_written` are separate members of
`WRITE_OUTCOMES` with separate sentences in both catalogues, and `txn_id` is **null** on the
replay branch even though a row exists -- returning the pre-existing id would make the two
indistinguishable to anything reading only that field.

### `external_id` is generated when the form is rendered

NULLs do not conflict in a Postgres unique index, so an absent `external_id` makes the insert
unconditional and the idempotency silently disappears -- the failure mode that looks exactly
like working. The server puts a `crypto.randomUUID()` in a hidden field **when it draws the
form**, so the id belongs to the rendered markup rather than to the press: a double-click, a
refresh-and-resubmit or a retried POST all carry the same id and the second one is a no-op the
API reports rather than a second transaction. Generating it inside the action would make every
submission a fresh write with the property nominally in place.

### Every amount and both ids cross the wire as strings

"Strings at every JSON boundary" was written about what this API *emits*; `TxnBody` is the
first thing it receives. A `Decimal`-annotated Pydantic field accepts a JSON float and converts
it, which is a float that touched money on the way in -- silently, on a path no gate watches,
because `check_no_float_money.py` reads our source and not the wire. So the amount fields are
`str` with a pattern, `Decimal` is applied once in the route, and `"3.7.2"` is a 422 rather
than a rounded number.

The two **ids** are strings for a different reason: `Number()` is a restricted global in the
frontend and the restriction is not only about money. An id is opaque, nothing arithmetic ever
happens to it, and `board.scopeFromParam` already handles `?account=` by matching the digits
against data rather than parsing them. `int()` happens once, where the value is about to become
a database parameter.

### A split writes one row, in one account

`fold_positions` runs per account, so a split is one row per account holding the instrument --
the demo fixture records this under `a_split_needs_a_row_per_account`, after one row folded 396
shares into 1584. The write does exactly what it was asked for and does **not** fan out.

That is a decision rather than an omission. Fanning out would be this code deciding, on
somebody's behalf and invisibly, which of their accounts a corporate action touched. The form
carries the sentence instead, which is the same choice the proposal card's "later" made: say it
rather than build a control that quietly does something the reader did not ask for.

### "Today" is the user's today, and it is not a market question

A future `trade_date` is refused and whose calendar decides is a real choice.
`settled_utc_day()` is yesterday and would refuse a trade made this morning; UTC's today
refuses one made this evening in Shanghai. It is today in `app_user.timezone` -- a column that
has existed since 002 -- because this is a hand-typed date and the person used their own
calendar. An unrecognised timezone falls back to UTC, which is the lenient direction: a data
problem in our own table must not cost somebody their entry, and UTC's answer is at worst a day
early.

It is deliberately **not** a `market_clock` question. The calendar can say XNAS was shut on a
date, and refusing a trade there would be refusing a correction somebody is entitled to make.
The only thing knowable enough to refuse is a date that has not happened.

### The user-boundary gate stopped banning request bodies

`test_no_v1_endpoint_can_be_pointed_at_another_user` asserted `"BaseModel" not in source` for
every user-scoped `/v1` module. That is a proxy -- "no body at all" standing in for "no user id
in a body" -- and it held only while every module in the map happened to take none, exactly the
way the same test's earlier "no parameters at all" held until Unit 13 gave `positions` an
`account`.

A transaction is **content**, not identity: its ten fields are the transaction rather than whose
it is. The blanket ban would have fired on correct work, which is the direction whose cheapest
fix under time pressure is to delete the gate. It now reads **field names off the AST** and
refuses any that is user-shaped -- stronger than the ban it replaced, and immune to the failure
`docs/LESSONS.md` records about assertions over source text, since the docstring explaining this
boundary contains the word "user" and a substring check cannot tell the explanation from the
violation. (`chat.py` keeps its own string version, which already has to strip `user_message`
out of the class body to work.)

`instruments.py` joins the map at the same time. Its resource is a table of symbols owned by
nobody, and it is scoped anyway, because it answers one per-user question -- what "today" is.
The moment a route accepts a user id, the boundary is a parameter for every field it returns,
and a harmless field is how that arrives.

### What is still not here

Editing and deleting, and they never will be: on an append-only ledger both are the same thing,
a correcting row, and that is what Unit 42 built. See **A transaction somebody corrected**
below. `seed_demo_portfolio.py` still offers no `--reverse`, and that is now a choice about a
development script rather than a consequence of the fold.

---

## A transaction somebody corrected

`reverses_txn_id` has been a column since migration 002 and had no writer and no reader that
did anything with it: `store/ledger` selected it and reduced it to `is_reversal`, a bool, and
`fold_positions` **refused** any row carrying one. So the product's answer to "I typed that
wrong" was nothing at all, and a hand-written correction would have put every page into its
whole-page refusal state. Unit 42 is the writer, the reader and the folding rule.

### The rule is removal in pairs, and it is retroactive

A correction is not a sale. Folding a reversing sell as an ordinary sale would report realised
P&L for a data-entry fix, which is why the fold refused for so long. `reversal_pairs` is the
answer and it is not a fifth folding rule: **the correcting row and the row it names are both
dropped, and what is left is folded.** Neither row's arithmetic is ever applied, which is why
the mirrored row's `price` and `quantity` exist only to satisfy `need_px`, `sign_in` and
`sign_out`, and why a later "tidy-up" that zeroed the fee or matched the target's sign would
pass every test in `domain/ledger` and be visible only on the page.

Order-independence is what removal buys, and it is the objection the old refusal was built on
-- "un-applying a reversal is order-dependent in a way the four rules are not". A set of ids to
drop is not.

The removal is **retroactive**: the pair is absent at every `as_of`, not from the correction's
own date onwards. A transaction entered by mistake did not happen, so no historical day may
show its phantom holding. That is implemented by pairing **before** `_in_scope` filters, and it
is a decision rather than a detail -- the alternative would make the position between the two
rows real, and it is not.

### Ambiguity is refused, not netted

Two states have a plausible net answer that is wrong, and both are storable by hand:

- **A chain.** Pairing every reversal independently -- which the first version of
  `reversal_pairs` did -- puts all three ids in `removed` and **deletes a purchase the last
  correction put back**. Walking the pointers instead is a graph traversal over a
  self-referencing FK with no cycle guard, which is what order-independence was bought to
  avoid.
- **Two corrections naming one row.** Removing the target once and both claimants leaves the
  position short by whatever the second claim said it was undoing.

So both go to `Pairing.unmatched`, the fold raises, and the page names the row. A wrong number
with a `frozenset` behind it is worse than a refusal. `reverse_transaction` refuses to write
either, and **migration 027** makes the second unwritable: a partial unique index on
`reverses_txn_id`. The pre-check stays beside it and is not redundant -- that function answers
refusals with a token, and a `UniqueViolation` raised mid-transaction poisons the transaction
instead of returning one. The index is for the race; the pre-check is for the sentence.

### `fold_effect` stopped being a function of one row

This is the change that ripples furthest. Under pair removal the same `buy` is
`increases_position` in a ledger nothing corrects and `reversed` in one where a later row names
it, so `fold_effect(txn, *, pairing)` takes the ledger and **cannot default it**. This change adds
two members to `FOLD_EFFECTS`, which is a set that has grown since and whose current length is
`domain/ledger`'s to state:

- `reversal` -- matched; **`stops_the_fold` flipped to false**, which is the whole of this unit
  as a reader of the page experiences it.
- `reversed` -- the row that was corrected. Without its own member a reader sees a `buy`
  labelled "adds to the position" in a table whose figures do not include it.
- `unmatched_reversal` -- carries the refusal `reversal` used to. A change that moved the flip
  without splitting the token would fold an unmatched correction as an ordinary sale, which is
  precisely the manufactured-P&L failure the refusal was written for.

Everything mirroring that set moves with it: `frontend/lib/holding-view.FOLD_EFFECTS`, the two
message catalogues, `txnFlagKey`'s branches, and `TxnRowOut`'s docstring. `txn.flag.reversal`
was **deleted** -- a matched correction stops nothing, so flagging it would mark a working
mechanism as a problem.

### `daily_flows` and `intraday_series` read the ledger without folding it

Both iterate rows directly, so neither gets the pairing free, and both had a version of the same
bug. `daily_flows` skipped `is_reversal` rows, which was right while the fold refused and became
a *new* way to be wrong the moment it stopped: the correction was ignored and **the row it
corrects was still counted**, so a period return kept the capital of a trade that never happened.

The pairing must run over the **whole account**, not over the rows the loop visits. `days` is a
*window*, not a prefix -- a purchase inside it whose correction was typed after it would keep
its flow. `intraday_series` has the same shape: it scans for a transaction dated in the session
before any fold sees the rows, and a corrected pair must not make the session unstatable.

### `trade_date` is the target's, because it decides visibility and not only display

This was today's date first, on the reasoning that removal is retroactive so the date changes no
figure -- which would leave it free to record when the fix was made. **That reasoning is wrong
and only a live check found it.** Every windowed read filters `trade_date` in SQL, and
`services/portfolio`'s series reads end at `settled_utc_day()`, which is yesterday. A correction
dated today was absent from the rows the series folded: the pair never formed, and the mistaken
holding stood on **every intermediate day** of a chart whose endpoints were both correct.

So the pair carries one date and travels as a unit through every filter, SQL or pure. Nothing is
lost -- `txn.created_at` defaults to `now()` and is the honest record of when the correction was
typed -- and the ledger reads better for it, since the display sort is `(trade_date DESC, id
DESC)` and a correction now sits immediately above the row it corrects.

### The oversell refusal, and the second thing the live check found

Removing a purchase whose shares a later sale consumed leaves that sale folding against an
`avg_cost` of **zero**, which reports the entire proceeds as profit: large, plausible, and
wrong with nothing raising anywhere. `oversold_after_removal` refuses it at the write door with
its own token, and three properties are load-bearing:

- **The trough, not the final quantity.** Buy, sell, buy again ends square having been short in
  the middle, and it is the middle that books against nothing.
- **A difference, not a test.** Nothing in `domain/ledger` refuses a sale larger than the
  holding today, so a correction must not become the first thing that does -- it would refuse a
  fix over a state the fix did not cause. Per instrument, too, so an unrelated short elsewhere
  in the same account cannot veto it.
- **The corrections already in the ledger apply to both scans.** This was wrong first, and the
  unit suite could not see it because every case there held at most one pair: a ledger holding a
  buy, a sell, and a correction *of that sale* refused the buy's own correction, because the
  baseline still counted a sale that had already been undone. The question is what the fold
  would do afterwards, and the fold removes every matched pair.

### The write path derives everything, and the body is one id

`POST /v1/txn/reverse` takes a `txn_id` and a note. Kind, quantity, price, fee and ratio all
come from `domain/ledger.mirror_of` applied to the stored row, so a caller cannot claim to undo
a purchase of ten shares while writing a row that undoes one -- accepted by every CHECK,
invisible in every figure, because pair removal never reads either row's arithmetic. Same rule
as `POST /v1/instruments` refusing a `src` on the body, and `extra="forbid"` makes the attempt a
422.

`buy` mirrors to `sell` and not to a `buy` of minus ten, and the schema is what forces it:
`sign_in` requires `quantity > 0` for a `buy`. `REVERSIBLE_KINDS` equals `ENTERABLE_KINDS`
equals `FOLDABLE_KINDS` -- only the kinds a form can write are the kinds it can undo, six of
them since Unit 44. Being an **alias** is what makes that dangerous: widening the fold makes a
kind correctable in the same statement, so `mirror_of` guards on `_MIRROR_KIND` rather than on
the name, or a kind with no mirror entry passes the guard and raises `KeyError` one line later.
`fee` is the one kind left out, and pair removal would in fact work on it -- that extension is
deliberately not taken.

`external_id` is **deterministic**: `reverse:{txn_id}`. A correction's identity *is* the row it
corrects, which is the argument the report mail's dedup key already makes for the period's
natural identity over a surrogate. So re-rendering the page and pressing again cannot write a
second row, and the idempotency does not depend on a token surviving a redirect -- the
asymmetry with `addTransaction`'s rendered key, and the same one `addInstrument` has.

`REVERSE_OUTCOMES` is its **own** closed set, not an extension of `WRITE_OUTCOMES`. They share
`written` and `already_written` and nothing else: `unsupported_kind` refuses a kind somebody
chose from a list of six, `unsupported_target_kind` refuses the kind of a row already in the
ledger and not choosable at all, and one sentence cannot say both. `future_trade_date` cannot
occur here -- the date is not submitted. `unknown_txn` is deliberately one answer to two
situations, because `txn_for_reversal` is scoped by `user_id` and distinguishing "no such row"
from "not yours" would confirm the existence of a row the caller may not see.

### And the page finally has the affordance it used to explain the absence of

`page-holding-detail.md` asked the UI to say there is no pencil rather than offer one that
cannot work, and `POST /v1/txn`'s docstring said why: a control whose successful use blanks the
portfolio is worse than no control. The fold understands corrections now, so `ReverseButton`
exists -- `ghost`, because that variant is for table row actions and this is the product's
first one; not `danger`, because the ledger is not losing anything. The note under the table
stays and says what it can now say: nothing is edited and nothing is deleted, both rows remain,
and each names the other.

---

## An account somebody created or closed

Every `account` row in this build arrived through migration 020, which seeds three: Main
brokerage, Retirement, Crypto exchange. They are demo data, they are wrong for a real
person, and the only way to be rid of them was to write another migration -- so the scope
switcher spoke somebody else's vocabulary permanently. Unit 43 makes both a runtime write,
and this row is what those two writes have to get right.

### Creating is the easy half, and uniqueness is where it is not

`domain/accounts.check_account` owns the field rules -- `ACCOUNT_KINDS` mirrors migration
020's CHECK, and `venues.admissible_currencies()` is **derived** from `VENUES` so a fifth
venue in a new currency reaches the form for free. `NAME_MAX` is the one bound that is not
the schema's: `account.name` is `text`, and sixty characters is about a scope switcher
rendering every name side by side in a fixed-width rail. A display rule, so it lives beside
the other form rules rather than in the migration.

`UNIQUE (user_id, name)` is **case-sensitive**, so `main brokerage` and `Main brokerage`
both fit -- while migration 020's own DDL comment says "Two accounts with one name is a
scope switcher a person cannot use". The constraint does not deliver the comment, and the
service adds the missing half with `casefold()`.

**And that half is deliberately not a migration, which is the opposite of Unit 42's
choice.** There, a partial unique index could be added without deciding anything else.
Here a `UNIQUE (user_id, lower(name))` has to answer whether a **closed** account's name
may be reused -- and the existing constraint already answers no, so delivering the
case-insensitive rule structurally means *replacing* a shipped constraint. That is a
decision about account lifecycle, not about a form. The difference is stated in the
service's docstring rather than left to read as inconsistency.

The pre-check does not make the constraint redundant either: two requests reading at the
same instant both find the name free, so `insert_account` returns `None` and the caller
answers `already_exists` a second way. A `UniqueViolation` raised instead would poison the
transaction rather than returning a token.

### Closing is a read then a write, because one statement cannot say three things

A conditional `UPDATE ... WHERE id = %s AND user_id = %s AND is_active` returns zero rows
for **three** situations: no such id, not this user's, and already closed. The first two
are one answer -- `unknown_account`, because distinguishing them would confirm the
existence of a row the caller may not see, the rule `txn_for_reversal` follows -- and the
third is a different one. A boolean would force `already_inactive` and `unknown_account`
into one sentence, which is the missing-versus-zero mistake applied to an outcome set. So
`account_by_id` answers the first two and the `UPDATE` answers the third, both in the
caller's transaction.

**`account` is not on section 6's append-only list, and it should not be.** A closed
account is not a *claim* that was superseded -- it is the same account in a later state,
and what a reader wants to know is whether it is open now. `user_preference` takes the
other answer with `superseded_by_id`, because "how did my risk tolerance move over six
months" is a question somebody asks and "when exactly did I close this account" is not.
The `txn` table next door forbids `UPDATE` outright, so the two answers sitting in one
`store/ledger.py` need the reason written down where both are visible.

### The last open account is refused, and it is the unit's one real decision

`add_transaction` validates against `accounts_for`, which filters `is_active`. So closing
the last open account makes **every** subsequent entry answer `unknown_account`: a
successful action that permanently breaks a different feature, which is the shape
`POST /v1/txn`'s docstring refused when it declined to offer a correction whose successful
use blanked the portfolio. The count is of *active* rows and comes from the same read the
panel renders, so the two cannot disagree, and `lib/account-form.canClose` mirrors it so
the control is not drawn at all -- a disabled button is a question about why.

### Two reads that are not interchangeable, and a third that must never filter

- `accounts_for` -- **active only**. "Which scopes may I look at." A switcher must not
  offer a scope nobody can add to.
- `all_accounts` -- **everything**. "Which accounts do I have." A panel that could not
  show a closed account would leave a mistaken closure with no way even to see it, which
  is the question Unit 42 learned to ask before shipping a write.
- `txns_by_account` -- **never filters `is_active`**, and must not start. A closed account
  keeps its history and every figure that included its rows still includes them.

Two endpoints and not one boolean parameter, for the reason the store gives: a flag would
make handing the *wider* answer to a scope switcher the shorter thing to write. The shapes
differ as well, since only one of them carries the vocabularies a form draws controls from.

### A closed account meets two existing write paths, which disagree on purpose

`add_transaction` validates against `accounts_for` and **refuses** a new entry.
`reverse_transaction` reads the account off the stored row and does **not** check, so
history stays correctable -- which it must, because the mistake somebody is trying to fix
may be the reason they closed the account. Both halves are asserted, because the asymmetry
is the sort of thing a later reader unifies, and either direction is a loss: refusing the
correction strands a wrong row for ever, and allowing the entry makes "closed" mean
nothing.

### An outcome parameter must not be named `account`

It was, and a live run is what showed the cost. `?account=` is the **scope**, so a create
made from a scoped page set the scope and then overwrote it with an outcome token: the
reader landed on the combined view with every figure silently about something else, which
is the rule `board.scopeHref` exists for. `scopeFromParam` would have refused
`account=created` as a scope so no wrong number rendered -- what was lost was the scope
the reader chose. Two parameters that share a name are one parameter, whatever the code
calls them, and the test asserts the whole set is distinct rather than that two members
differ.

### Where a closed account is visible, and one place it turned out not to be

The panel's `StatusToken` -- a member of the closed set, so never a sentence in a cell and
never a hue, since closed is not a gain or a loss -- and the **account column of the
holding-detail ledger**, which receives the active list and so can genuinely be missing a
name. The id stays in that sentence, because the column exists to tell two accounts apart
and two closed ones would otherwise read identically.

**Not** the scope switcher, which this unit's plan expected to need a chip and which
needed no change: `board.scopeFromParam` already resolves an unmatched id to `null`, so a
bookmark carrying a closed account renders the combined view with *All accounts*
highlighted, consistent with the figures beside it. The chip was written, found
unreachable at every one of the seven call sites, and removed. Its comment survives in
`ScopeSwitcher`, because "this needed no change and here is why" is the thing the next
person will otherwise re-derive.

---

### Switching one off is a second door, and it changes what the first one accepts

`is_active` had **ten readers and no writer** from migration 002 until
`POST /v1/instruments/{id}/deactivate`, so every one of those filters had only ever run
in the direction where it was true. Three of them are what a deactivation is *for*:
`aliases_for` **is** the streamer's subscription list, `ingest_poll` reads the same
function per source, and `active_currencies` narrows the FX pairs. The first takes effect
at the next reconnect, because aliases are read once per connection -- the same limitation
`live_after_restart` reports on the way in, symmetric on the way out. The second takes
effect immediately.

The one nobody would look for is `alias_count`, which counts with the **same `is_active`
filter** `aliases_for` uses, deliberately and by its own docstring. So switching an
instrument off **frees a slot against the feed's symbol cap** -- the deactivate door
changes what the create door will accept. Two doors, one counter, which is why they are
one row.

**What must not change.** `by_ids` does not filter and must not: a position in a delisted
instrument is still a position. `instrument_id_for` does not filter either, so the
(venue, symbol) pair stays owned and a create still answers `already_exists`. And
`resolve_symbols` **stopped** filtering with this unit -- it backs the holding page, the
P&L scope and the price series, and a filter there made all three answer `unknown_symbol`,
"an instrument this deployment has never had", about something the ledger says is held,
while `/holdings` went on listing the position and linking to it. A row may navigate
somewhere only if the destination exists.

So the deactivated state is a **label, not a refusal**: `HoldingOut.instrument_active`
travels and `holding-view.inactiveNoticeKey` renders a sentence. Nothing here is
uncomputable -- the ledger folds, the stored bars are there, the last price is still the
last price. Only new prices stop.

`DEACTIVATE_OUTCOMES` shares nothing with `CREATE_OUTCOMES`, the same split accounts make.
There is deliberately no `last_active_instrument` refusal: closing the last *account* is
refused because `add_transaction` validates against `accounts_for` and would break every
later entry, and deactivating the last instrument breaks nothing.

**It is not user-scoped, and that is the sentence to re-read one day.** `instrument` has
no `user_id`, so this write stops fetching for everybody. There is no boundary to cross
because there is no per-user row to cross into, which is not the same as the boundary
being safe; `tests/unit/test_gates.py` records it beside the handler name.

## An instrument somebody added

Every `instrument` row in this build arrived through a migration -- 013, 019 and 025 -- so
adding a symbol meant editing code, running Alembic, and remembering four things that were
recorded, when they were recorded at all, in a migration comment. Unit 40 makes it a
runtime write, and this row is what that write has to get right.

The INSERT is one statement. What makes it a unit is that three separate things break
**later and elsewhere** if it is done unguarded, and none of them is caught by anything
that runs at write time.

### The "closed set of exchanges" was two sets that disagree

`ARCHITECTURE.md` reads as though there were one. There are two, and neither is the right
question:

- `domain/staleness` keys both threshold tables on `{XNYS, XNAS, ARCX, CRYPTO, XSHG, XSHE}`
- `domain/calendar_data.VALID_THROUGH` covers `{ARCX, XHKG, XNAS, XNYS, XSHG}`

`XSHE` has thresholds and no captured calendar. `XHKG` has a calendar and no thresholds.
`CRYPTO` is deliberately in neither calendar table, because a 24/7 venue has no session
bounds inside a UTC day and `market_clock.is_continuous` answers for it first.

Both absences are silent and they fail in opposite directions. An exchange missing from the
threshold tables takes `DEFAULT_DISPLAY_MAX_AGE_SECONDS`, which is the **max** of the
table, and `DEFAULT_ALERT_MAX_AGE_SECONDS`, which is the **min** -- so it gets the most
forgiving display rule and the strictest alerting one, neither chosen for it and neither
visible anywhere. One missing from the calendar makes `evaluability` refuse every rule on
the instrument with `no_calendar_for_day` for as long as it exists.

So admissibility is asked of `domain/venues.VENUES`, which is narrower than both and asks a
third question: **does this build have a provider?** `XSHG` and `XSHE` are excluded for that
reason and not for a calendar one -- AkShare has no module, no dependency and no code, so an
A-share instrument would be a row with no source, priced by nothing, permanently
`INSUFFICIENT_DATA`. Written as a test rather than as an omission, so undoing it is a
decision somebody makes rather than a dict entry somebody adds.

Three assertions keep the map honest rather than trusting it. Every key has an entry in
**both** staleness tables and is either continuous or inside `VALID_THROUGH`. Every `src` it
names is a member of `domain/types.MARKET_SOURCES` -- a provider name spelled here and
nowhere else would be invisible twice, because `is_simulated` answers True for a name it
does not recognise, so every price on the instrument would be flagged as invented, and the
alias would match no fetcher, so no price would arrive to be flagged. And every seeded
instrument's `(exchange, asset_class, currency)` triple is admitted by its own venue, which
is what makes the table a measurement rather than a guess.

### The Finnhub quota has to be counted before the row exists

`providers/finnhub.MAX_SYMBOLS` is 50 and the existing check runs at **subscribe** time.
That is not a refusal of the fifty-first symbol; it fails the connection, so the other fifty
go with it, at the next reconnect, at a moment unconnected to the write that caused it. A
row already in the table by then is a row somebody has to find and delete under pressure.

`services/instruments.FEED_CAPS` is a map rather than a constant, because the cap is a
property of the provider's tier and the two feeds do not share one -- Binance's combined
stream has no equivalent limit, which is why it is **absent** from the map rather than
present with a large number. A missing entry means uncapped, and inventing a ceiling for a
feed that has none would refuse a create for a reason that does not exist.

`store.alias_count` filters `is_active`, and that has to match `aliases_for` exactly. That
is the function the streamer builds its subscription list from, so a count over every row
would refuse a create because of symbols the feed is not paying for -- two readings of "how
many symbols am I subscribed to", inside the guard that exists to stop precisely that.

**A create that asks for a live feed and cannot have one is refused, not quietly given bars
only.** Silently returning less than was asked for is missing-is-not-zero applied to a
write, and the reader would find out weeks later from a price that never moves. What
`streamed=False` is for is the decision migration 025 made by hand for `SPY`: a benchmark
wants a history and not a tick, and spending a capped symbol on a series no page reads is
the wrong trade. Making it a parameter is what stops the next such instrument being argued
about in a migration comment.

### One tick feed per instrument, at a second door

`tests/contract/test_instrument_aliases.test_no_instrument_is_streamed_by_two_feeds` reads
the **seed migrations**, and its docstring explains why it must keep doing so:
hand-inserting an overlapping row is the documented way to exercise Finnhub out of hours,
and a test that reddens during a recommended procedure gets deleted. So
`store.stream_srcs_for` is a **second** check, in code, at the runtime door -- not a
relocation of that one, and the seed test must not be touched.

What two feeds over one instrument costs is not a crash. `store/bars.upsert_minute_bars` is
a column-wise merge, so `volume` and `tick_count` from two providers reporting the same
trades are **added** and `src` names whichever wrote last. The row describes neither feed
and nothing goes red anywhere.

On the create path the rule holds by construction -- a new instrument gets exactly one
stream alias -- and it is asserted anyway, because it is cheap and because the thing it
guards against costs nothing visible.

### The aliases are derived, never typed

A venue names its stream source and its bar source, so the body has no `src` field for a
caller to contradict the venue with; `extra="forbid"` makes one a 422 rather than something
silently ignored. The provider symbol is the display symbol at all 24 seeded alias rows
across both feeds and both bar sources, so it is derived too. A `provider_symbol` field
would be a field that can disagree with the symbol the rest of the product shows, and the
resulting row would be an instrument aliased to a feed that does not carry it -- which
nothing downstream can detect.

### The currency is a set, not a derivation, and that limit is named

US venues quote in USD and there is nothing to choose. `CRYPTO` is the one that cannot be
derived: `BTCUSDT` is recorded in USD and `BTCEUR` in EUR, both on the same venue and the
same feed, so the quote asset is a property of the pair rather than of the market.

Deriving it from the symbol's suffix was the alternative and is not taken. It needs a
quote-asset table -- `USDT` to USD, `USDC` to USD, then a guess for the next stablecoin --
and a wrong guess is a position denominated in a currency nobody chose, which
`value_positions` would convert at a rate for a different asset. A closed set per venue
makes the wrong answer *reachable* -- somebody may still record BTCEUR as USD -- but never
*silent*. Nothing in this build knows what Binance quotes a pair in, so the limit is real
and is stated rather than papered over.

### The refusal has to roll back, which is why it is an exception

By the time an alias can collide, the instrument row is already written. `insert_alias` is
`ON CONFLICT DO NOTHING`, so **nothing errored at the database** -- a Python exception does
not abort a Postgres transaction, and the row is sitting there uncommitted.

So `AliasConflict` is raised rather than returned, and what undoes the row is the route's
`async with pool.connection()` ending badly. A returned token would have been a clean exit,
the context manager would have committed, and the table would hold an instrument with no
source on one side -- priced by nothing, created by a call that said it had refused. The
route catches it and answers the same 200 with a token, so the wire contract does not know
the difference. `tests/contract/test_instruments_api.py` pins the HTTP half and
`test_instrument_write.py` pins that the row **is** still present at the moment of the raise,
which is the assertion that makes the exception necessary rather than stylistic.

### No `watchlist` row

`alert_rule` has no `instrument_id`; a rule fans out over every T1 instrument the user has.
Migration 025 records that 019 did exactly this once, put the seeded drawdown rule onto an
instrument with no reference price, and turned five alert contract tests red. Block 02 also
separates subscription *intent* from the *fact* of holding, and adding an instrument is
neither.

### The history is a job, and the enqueue shares the create's transaction

A three-year fetch is tens of seconds across two providers and must not share a fate with
the request: a provider down at the moment somebody adds an instrument should not lose them
the instrument. So `backfill_instrument` is enqueued **inside the create's own
transaction** -- the instrument and the promise of its history commit together or not at
all, the same property the alert write and its outbox row have. There is no path that
creates the row and forgets to schedule it.

It is the first **event-driven** kind that is about a row somebody made. `trading_day` stays
NULL, so `store/jobs.is_kind_done` can never match it and it can never be another kind's
prerequisite -- correct, because whether an instrument has a history is not a question about
a market being open. Its `idempotency_key` is `backfill:{instrument_id}`, which is how the
scheduler's one-run-per-bucket rule is written for something with no bucket.

**Nothing is enqueued on `already_exists`**, and that is a decision rather than a
consequence of `ON CONFLICT` returning no id: the instrument that was already there has a
history and a nightly poll of its own, and re-fetching three years because somebody
submitted a form twice is a cost nobody asked for. Which is why `backfill_enqueued` is a
field of its own beside `instrument_id`: "an instrument exists" and "this call scheduled its
history" are different claims, and a page inferring one from the other would tell somebody a
backfill was running when nothing was.

`validate_schedule` checks only that *scheduled* kinds have handlers, so nothing catches an
unregistered event-driven kind but a `dead` job. The test that stands in for it has to read
`handlers/__init__.py` off the **AST**: a test importing the handler module to name its
payload registers it as a side effect, and then measures its own import rather than the
package's. That was the first version and it stayed green through the mutation.

### Dailies only, and the minute bars are named rather than forgotten

`scripts/backfill_minute_bars.py` says in its own docstring that a scheduled minute path is
a separate decision with its own `trading_day`. The consequence of not having one is already
designed for: portfolio-scope `1D` needs one UTC day covering **every** holding, so a new
holding with no minute history makes that window answer the `intraday_session` refusal **by
name**, with copy saying the bars are obtainable and are not collected yet. An honest
degradation rather than a break -- and it is a degradation for every other holding too, so
the operator step belongs in the runbook.

### The serial, and a later seed

Runtime rows take the serial. Every seed migration to date sets `id` explicitly and then
calls `setval`, which is consistent with this today -- and a *later* migration seeding
explicit ids after runtime rows exist would collide. Measured on this stack, the first
created instrument took **7001**, because a sequence is not transactional and the contract
suite's rolled-back inserts consume `nextval` regardless. So a new seed has to start above
`max(id)` rather than at the next number a reader would guess from the table.

---

## An alert's identity, in a URL or anywhere else

The (rule, instrument) **pair**, never a single id. `alert_state` has no
surrogate key -- `UNIQUE NULLS NOT DISTINCT (alert_rule_id, instrument_id)` --
because a rule carries no instrument and fans out over the T1 watchlist, so one
rule is many alerts and `page-alerts.md`'s `POST /v1/alerts/{id}/ack` named an
id that does not exist. A `bigserial` is the worse fix and not for REST reasons:
`alert_rule` is `UNIQUE (user_id, rule_key) WHERE is_current`, so resolving a
rule key **requires** a user id, and `WHERE id = %s` looks complete while being
unscoped. Prefer the key that cannot be used without its scope. The symbol is
**required** with no encoding for its absence -- an omitted symbol meaning "the
portfolio-scoped one" makes an absence carry a value, so the portfolio-scoped ack
has a route of its own -- `POST /v1/alerts/{rule_key}/portfolio/ack`, beside the
read at `/alerts/{rule_key}/portfolio`. `parseSelection`
needs both halves for the same reason, and `events_for` matches the NULL
instrument with `IS NOT DISTINCT FROM`, because `NULL = NULL` returns nothing
while looking like a query that ran.

Retiring a rule does not touch that pair: the row keeps its id and its events, and a
key written again is a **new** version and therefore a new `alert_rule.id`, so it
starts with no `alert_state` row at all

## Which rules a user has, and what state they are in

One producer. `services/alerts.get_alerts` is **rule-first** and
`services/market.get_alert_status` narrows it -- a state-first read (`FROM
alert_state JOIN alert_rule`, which is what `user_alert_view` was) is
structurally blind to every rule that has never been evaluated, which is every
rule with no evaluator, which is exactly the set `page-alerts.md`'s criterion 3
wants rendered. Ask what the user **declared**, then look up what the system
**did**, with the state and the newest event as lookups allowed to **miss**: a
`LEFT JOIN LATERAL` onto a row that does not exist is a different query from a
dictionary lookup returning `None`, and only the second can say *never
evaluated*. The fan-out is a **decision** and lives in the service, not in SQL
-- a portfolio-scoped rule keeps one row with a NULL instrument rather than one
per holding. Changing the tool's shape means bumping `TOOLSET_VERSION`, which
invalidates the prefix cache for threads in flight, and that is the point

## A count or a duration a renderer prints

Absence and zero are different claims and JSX loses one of them: `{null}`
renders nothing and `{0}` renders "0", so the distinction survives by accident
one way and vanishes the other. `fired_today` is `int | null` -- "never
evaluated, so nothing has fired" is not "fired 0 times" -- and `firedTodayLabel`
owns the choice so it is not a `??` in a component. Same for a subject with no
symbol: a blank cell reads as a lookup that failed and the rule key in the
symbol column reads as a symbol, so `subjectKey` gives it a token of its own.
And a derived **sentence** outlives its condition -- `last_reason` freezes once
a pair enters `INSUFFICIENT_DATA`, because `decide` writes no further
transition, so `last_reason_at` ships beside it or the page states a stale
diagnosis as a live one

## `outbox.payload` fields

Three keys are optional and two of them are new. `narrative_fallback` is a
*report* key and an alert payload must not grow one -- see "A mail whose
optional half may never arrive" for why the two channels answer an absent
paragraph differently. `report_id` is what a teardown and every report-scoped
query joins on, because `outbox` has exactly one foreign key and it points at
`alert_event`.

`payload` is `jsonb` and carries no CHECK, no default and no index. Migration 006
constrains `state` and `dedup_key` and says nothing at all about what is inside
the document, so every rule about the payload's shape lives in application code
and nowhere else. `NARRATIVE_STATUSES` is that rule for the one field with a
closed vocabulary, and `attach_narrative` refuses a value outside it -- because a
typo would be written happily and `build_message` would then silently never
append, which is a feature that stops working with nothing to read.

Four statuses because four things happen, and the pair that looks redundant is
the pair that matters. `failed` means a model was asked and did not deliver --
refused, timed out, or its prose was withheld. `skipped` means no model was asked
at all, because none is configured. They send a reader to different places: to
the run, or to the environment. Collapsing them would be the same mistake as
`alerts.available = false` reading as `alerts.fired = 0`, one layer down.

### A second writer on a row that is about to be consumed

This is the only place in the codebase where a row is modified between being
written and being read, and it needed the compare-and-set that `alert_state`
needed, for the identical reason: two writers, no shared lock, so the write has
to carry the expectation. `attach_narrative` is
`UPDATE ... WHERE id = %s AND state = 'pending'` and returns whether it applied.

**Act on the return.** A `False` is not an error and not a missing row -- it is
the sender having claimed the mail while the model was still writing, and it is
the one failure mode of this design that is otherwise completely silent. The
handler logs it at INFO naming the outbox row and the run. Without that line, the
narrative feature could stop working entirely and every test would stay green.

Deliberately **not** locking the row for the duration. The narrative job reads
the body, spends up to fifteen seconds on a model call, and only then writes; a
`FOR UPDATE` held across that would block `send_outbox` for the whole window,
which is precisely the thing the twenty-second delay exists to avoid making
worse. Losing the race is the accepted outcome. Blocking the sender is not.

The residue is worth naming rather than tidying: a sent mail can keep
`narrative_status: pending` forever. That is not a loose end, it is the honest
record of what was true when the mail left -- a paragraph was queued and had not
arrived. Correcting it afterwards would mean editing a sent mail.

### The merge, and what it must not lose

`payload || jsonb` rather than `jsonb_set`, and top-level rather than nested.
Both keys are written in one merge, so "a status with no narrative" and "a
narrative under the wrong status" are not states this function can produce. What
the merge must never do is replace: `rendered`, `to` and `subject` are what make
the mail sendable, and they were complete before this job existed. A test asserts
they survive, because the failure would be a mail with a paragraph and no body.

### `build_message` needed no change, and that is the design working

It reads `narrative_status == "ready"` and not the narrative's presence, and it
has done since before anything wrote either field. The status decides, because an
empty string and a failed generation are different things and only the status can
tell them apart. A change here that starts inferring readiness from the text
would undo that.

## Anything that enqueues a report mail

**`agent_report` writes it, complete, in the same transaction as `freeze_facts`.**
Not `report_narrative`, and the difference is not stylistic.

Block 07 section 2.6 requires a mail even when the narrative never arrives --
`facts_ready` is a state with a user-visible form. Enqueuing from the narrative job
would put delivery behind the one step that is allowed to fail: a job that goes
`dead`, or is never dequeued, or runs while the worker is down, would leave a
report with every figure frozen and total silence. The mail therefore does not
depend on the prose at all; the prose is merged into a mail that already exists,
which is the `evaluate_alerts` / `enrich_alert_narrative` shape at a different
size, and Block 01 section 2's founding outbox argument unchanged.

Four things a change here has to keep:

- **The window is `REPORT_NARRATIVE_WINDOW`, not `NARRATIVE_WINDOW`.** Two windows,
  two sizes, and picking the wrong one is silent: 20 seconds was sized for
  `alert_enrich`'s 15-second budget, and a report mail delayed by it leaves before a
  180-second turn could possibly have written anything. The only symptom would be
  that reports never carry prose.
- **It is sized for one attempt**, because there is only one. `run_turn` is total,
  so a model fault arrives as a `TurnResult`, `write_narrative` returns cleanly, and
  the runner marks the job **done**. Sizing for a backoff ladder the code does not
  walk delays every report mail for a retry that cannot happen -- and past about
  five minutes it also turns `fin_outbox_pending`, Block 01 section 8's "alerts are
  not being delivered" gauge, into a recurring nonzero reading with nothing wrong.
- **`alert_event_id` stays NULL.** `store/outbox.latest_by_alert` INNER JOINs that
  column, so a report mail is invisible to the alerts page by construction rather
  than by a filter. The cost is that `tests/e2e/conftest.py`'s `DELETE FROM outbox`,
  which scopes itself *through* `alert_event`, cannot see one either -- so the
  teardown carries a second statement. An orphan a later `send_outbox` claims and
  delivers is worse than one that fails a foreign key: the foreign key says so.
- **The dedup key is the period's natural identity**, `sha256` over
  `report|{user_id}|{period_kind}|{period_start}` -- the components of
  `UNIQUE (user_id, period_kind, period_start)` and not `report.id`. A mail is about
  a *period*, so if a row were ever rewritten under a new id the reader must not
  receive a second copy of a month they have already read.

**A URL in a mail is the one thing here that fails silently.** `PUBLIC_BASE_URL`
empty means "derive it from `WEB_UI_PORT`", and `settings.report_base_url` is the
one resolver -- a literal default repeating the port is how the two came to
disagree, and every mail written that day carried a link to a port nothing listens
on while every test and the manual MailHog read passed. The failure lives past the
last thing any of them does. Verify it by resolving it **inside the container** and
fetching the URL, not by reading the payload.

**A backfill enqueues nothing**, and that is an absence rather than a flag:
`scripts/backfill_reports.py` calls `freeze_facts` directly and never runs
`agent_report`, so there is no `--no-mail` option for anybody to invert. Section
2.5's reason is not data quality -- it is that nobody wants twelve emails at once.
`tests/contract/test_report_backfill.py` asserts it on the **count**, unscoped,
because scoping the count to the periods under test would pass even if the script
mailed about something else.

## A mail whose optional half may never arrive

Two channels have one now and they answer the absence differently, which is the
thing to decide rather than to inherit.

An **alert** mail is complete without its paragraph: the template already states
the symbol, the price, the drawdown, the threshold and the rule. So the absence is
**silent**, and a sentence apologising for it would be noise on the channel this
project is most careful about.

A **report** mail is not. `facts_ready` is a state Block 02 section 9 calls the
report's core value, and section 2.6 requires the mail to go out and to say there
is no analysis -- a reader who cannot tell "there is none" from "it said nothing"
has been told the wrong thing. That sentence is `services/report.NARRATIVE_FALLBACK`
and it travels in the payload, written by the enqueuer, because whoever discovers
the narrative failed may be a job that never ran.

So `services/outbox.build_message` stays a renderer and branches on a key rather
than on a channel: `narrative_fallback` present means append it, absent means say
nothing. Two rules a change has to keep:

- **The fallback fires on `pending` too**, and `pending` is the likeliest of the
  three. `failed` and `skipped` mean a job ran and decided something; `pending`
  means nobody ever looked. A fallback wired only to statuses somebody remembered
  to set is absent in exactly the case where nobody was there to set one.
- **`ready` replaces the fallback rather than joining it.** Both would be a mail
  carrying an analysis and an apology for its absence.

`narrative_status` itself stays the closed four of `store/outbox.NARRATIVE_STATUSES`,
and the distinction between `failed` and `skipped` still earns its place: one sends
a reader to the run, the other to the environment.

## Adding an `outbox` channel beyond email

That channel's own length cap and markup flavour.
`services/outbox.build_message` renders one `EmailMessage` and assumes no
practical size limit; the 32KB tool-result cap exists because a silently clipped
document is the worst failure class here, and an outbound channel can clip too
-- real limits range from about 1KB to about 39KB depending on the service

## `daily_bar` / `adjust_kind`

`risk_model` inputs; the `drawdown-diagnosis` skill. Every reader takes
`adjust_kind` as a **required keyword** -- it is in the primary key, and an
aggregate that forgets it doubles every figure. And a bulk write needs its
months to exist first: a non-empty DEFAULT partition does not merely raise
`fin_default_partition_rows`, it makes that month's real partition
**uncreatable**, because attaching one revalidates DEFAULT's constraint.
`services/partitions.ensure_months` runs in its own committed transaction and
`uncovered_months` is what a writer asks before inserting

## A second adjustment series for an instrument

`domain/types.ADJUST_KINDS` is the closed set and `adjust_kind` is in
`daily_bar`'s primary key, so a provider serving both writes two rows per
session and neither overwrites the other. Two rules that are easy to get wrong:
they must be **fetched together**, because `ingest_poll` resumes from the newest
stored `raw` bar and a run that wrote one series would mark those days done for
the other; and `back` from Alpaca is split **and dividend** adjusted, so it is a
total-return series rather than the same prices with splits undone. Crypto has
no `back` at all -- there are no corporate actions, and a row claiming one would
assert a re-adjustment nobody performed -- so the first `back` consumer has to
choose between duplicating crypto rows and falling back to `raw`

## A market-data provider's feed or tier

Measure the boundary, do not read it. Alpaca's first `sip` probe was a 403 and
the obvious conclusion -- "this key is IEX only" -- was wrong: the body says
*recent*, and the same feed answers 200 for any window ending before today.
Getting that wrong would have written 2.5% of the volume and a close a few cents
off the tape into three years of history. A refusal on the better feed must stay
**loud**: falling back would put two tapes under one `src` with nothing in the
row saying which, which is the same class as a fixture price reaching the wire
as `price_source: live`. Both the 200 and the 403 belong in
`fixtures/providers/`

## A provider that needs a credential

`rest_client(headers=...)` -- on the client, because authentication belongs to a
batch and not to a call, which keeps `get_json` the one HTTP entry point with
one shape. `poll_daily_bars` builds one client per source for that reason. And
`ingest_poll.source_headers` returns `None` rather than `{}` when the key is
absent: `{}` would send an unauthenticated request, get a 403, and report a
provider *failure*, which sends whoever reads the log to check the key's
validity instead of its presence. `None` is a named skip, the same distinction
`check_all.py` makes between SKIP and PASS

## A price in the demo ledger

`tests/contract/test_demo_fixture.py`, and it has now caught invented prices
**twice** -- eight crypto prices in Unit 11 and all nineteen equity prices in
Unit 19, the second batch self-consistent with an invented AAPL split that the
same rewrite removed. Every dated amount must be a value that instrument
actually traded at that session, read off `daily_bar`; the unverifiable set is
empty and pinned, so widening it is a decision somebody writes down rather than
a quiet skip. Two things the guard itself got wrong: a `dividend` row's `price`
is a per-share cash amount and range-checking it reports every dividend as
impossible, and a synthetic split contradicts the `raw` series the moment one
exists -- if a fixture needs a split, use a real one (NVDA's 10:1 on 2024-06-10
is in a three-year window; AAPL's 4:1 is not)

## An intraday series, or a second one

`domain/series.intraday_series`, and four rules the daily path does not have.
The ledger is folded **once**, not per point, because `txn` has a trade date and
**no time** -- so a session containing a transaction is unstatable and raises
rather than guessing, and `1D` walks back to the newest session that is both
covered and statable. Which session is a **data** question (the newest UTC day
every holding has bars for) and cannot be yesterday: the consolidated tape
embargoes a window ending yesterday once UTC rolls over. Minute bars are
**sparse** -- AAPL answers 865 for a session, not 960 -- so a missing minute is
a quiet minute and prices carry forward unbounded within the session, seeded
from the close strictly *before* it (the session's own close is a figure from
the future of the point being drawn). And a day the portfolio did not exist on
is **not a candidate**: every holding trivially has a bar, which once drew 1,440
points of zero -- `gaps()` returns `None` for that as a third answer beside the
empty set

## A minute-bar writer

Two writers on one row is the hazard: `upsert_minute_bars` is a column-wise
merge, so a second `src` covering a window somebody already wrote sums two
providers' volume and `tick_count` under one provider's name. The streamer
writes `binance` for today and `scripts/backfill_minute_bars.py` writes
`binance_rest` for past days, and that script **refuses loudly** rather than
merging. `tick_count` takes the venue's own trade count from a REST bar rather
than 1, or every minute would claim to be a single print. There is deliberately
**no scheduled minute poll** -- `MINUTE_FETCHERS` exists so the backfill walks a
registry, and a scheduled version would lift the script and need its own
`trading_day`

## A series over time

`domain/series.py`, and three rules that are each a defect somebody would
otherwise ship. The ledger is re-folded **per account, as of every day** -- Unit
13's split defect is not a property of the final fold, and a flat fold's answer
depends on the order two accounts' rows arrive in. The closes must be **`raw`**,
because the ledger records quantities as traded and a back-adjusted series
against a raw-quantity fold applies the corporate action twice. And a day that
cannot be stated produces **no point** and is counted: plotted flat it reads as
a quiet market, plotted zero as a crash. A weekend is not a gap and a closed
position cannot withhold a day

## A range, a scope, or any other reason a window is withheld

`services/portfolio.UNAVAILABLE_KINDS` and `lib/pnl-view.UNAVAILABLE_KINDS`,
which `tests/pnl-view.test.ts` pins against both catalogues -- a kind with no
message ships as a vague sentence nobody wrote, because `unavailableKey` falls
back rather than rendering the key on the page. Two collapses to avoid, both of
which were live: `1H` and `1D` are **not** one refusal (`1D` needs minute bars
Alpaca measurably serves, `1H` needs a market trading in the hour and a mixed
portfolio cannot have one for both -- one says wait, the other has nothing to
wait for), and `unknown_symbol` is **not** `not_held_in_scope` (a data defect
versus the account switcher). The kind is the token a client switches on and
`unavailable_reason` is the English diagnostic beside it for a `title`; neither
is optional, and choosing copy from the *range* instead is what this replaced

## A read of `txn` for a person rather than for the fold

`store/ledger.entries_for_instrument`, and it is a **second read** rather than a
filter of `txns_by_account` for two reasons. It is ordered `(trade_date, id)`
**descending**, which is the display order and exactly wrong for folding --
`trade_date` cannot separate a same-day buy from a sell, and a sell folded first
realizes against a cost basis that does not exist yet. Hence `LedgerEntry`
rather than `domain.Txn`: the shape does not fit `fold_positions`, so the
mistake is a type error and not a plausible wrong answer. And it must not share
a failure mode with the fold, because `page-holding-detail.md`'s acceptance
criterion 2 wants the offending row visible **while** the figures above it are
replaced -- one read serving both takes the explanation down with the symptom.
It returns every row including the three kinds with no rule and every reversal,
for the reason `txns_for` documents: a store that filtered them turns a loud
refusal into a silently smaller position

## A refusal about a subject rather than a window

`services/portfolio.SCOPE_UNAVAILABLE_KINDS`, factored out of
`UNAVAILABLE_KINDS` so `/v1/pnl`, `/v1/holdings/{symbol}` and `/v1/txn` spell
one concept once -- a second spelling is the shape this file already tracks four
times. It is a **200 with a token**, never a 404: the page must tell
`unknown_symbol` from `not_held_in_scope`, and a 404 carrying that only in
`detail` puts the frontend on English prose *and* leaves the branch absent from
`openapi.json`, since `check_openapi_drift` guards what a handler declares. The
**copy** is per-page and that asymmetry is deliberate --
`pnl-view.unavailableKey` and `holding-view.holdingUnavailableKey` read the same
tokens and write different sentences, because "the series could not be drawn for
NVDA" is wrong on a page about NVDA. Held **nowhere** is not a third kind: the
reason string hedges with "may be held in another account", which is true either
way, and the service cannot tell them apart without a scope it was not given.

`GET /v1/bars/{symbol}` is a fourth endpoint about a symbol and it keeps only half
of this. `unknown_symbol` is still a **200 with a token**, for the reason above. But
it has **no `account` parameter, and that absence is the design**: a price is a fact
about the instrument, scoping it would imply the series differs by account, and
`not_held_in_scope` -- the token every other symbol endpoint here can answer -- is
not something that can be true of a price. The page passes its scope to the *holding*
read beside it, where it belongs. A test-gate map naming which handlers answer scope
refusals had to be widened with that written down, because it is a different answer
from every other handler in the module

## A row that is one tab stop

One anchor per row carrying an `aria-label` from
`holding-view.rowAccessibleName`, plus `.row-link::after` in `globals.css` and
`position: relative` on the row. Not a link per cell -- that makes one row eight
tab stops reading eight fragments -- and not a `<tr>` inside an anchor, which is
not valid HTML. The name reads `board.rowState` and **not** the wire's
`freshness`: the five renderings are not the four wire states, and the one they
differ by is a current price with no FX rate, whose figures are absent for a
reason nothing else on the row explains. `ROW_STATE_KEYS` is a `Record<RowState,
string>` so a new rendering fails to compile until it has copy, which matters
most here because a missing accessible name is heard rather than seen. The
containing block is under-defined by the CSS spec for table rows, so **measure
it** rather than reason about it -- and hit-test a point inside the *row*, not
the midpoint of the last cell's rect, which falls outside it and reported a
working hit area as broken

## A subject a figure is about

It refuses where a *preference* falls back, and the two tolerances must not be
unified. `parseRange` ignores an unknown value because a hand-edited URL is not
worth a page; `parseSymbol` passes one through, because widening `?symbol=NVDA`
to the whole portfolio relabels every number rather than losing a preference --
the rule `board.scopeHref` already applies to `account`. A control that changes
one dimension must carry the others: `pnlHref` writes account, symbol and range
in that fixed order and only when non-default. The options come from
`positions[]` rather than an endpoint, so a control can never offer a symbol the
portfolio does not hold, and it renders nothing below two -- a chooser with one
option lies about what is behind it. And a per-subject series must be the **same
fold over a smaller ledger**, never a second function: the parts summing to the
whole at every point is asserted, on real data

## An instrument's own price series

`GET /v1/bars/{symbol}` exists because the holding detail page had a chart slot and
nothing to put in it. Three decisions travel with it.

**The series is `raw`, and that is this endpoint's one real choice.** Valuation marks
`raw`, returns and indicators read `back`, and a price chart is neither: it shows what
the instrument traded at, and `back` is continuous across a split precisely because it
is not a price anybody could have paid. So the wire says which one it is, and
`daily_closes` takes `adjust_kind` as a required keyword -- the rule under `daily_bar`
/ `adjust_kind`, arriving at a third reader with its own reason for it.

**No `account` parameter, and the absence is the design.** A price is a fact about the
instrument; scoping it would imply the series differs by account, and
`not_held_in_scope` -- the refusal every other symbol endpoint here can answer -- is
not something that can be true of a price. The page passes its scope to the *holding*
read beside this one, where it belongs. That makes this the one handler in the module
that answers no scope refusal, which is why the test-gate map naming them was widened
with the reason written down and not just the entry.

**What is drawn over the series is a different question from what it returns.** The
cost baseline is `plotSeries`'s optional mark and both of its rules are under `A chart
with an axis`. The part that belongs here is where the split comes from: the
**ledger**, never a ratio test over the prices this endpoint returns. An endpoint
serving prices cannot tell you what a share cost, and a ratio big enough to look like
a split catches dividends too

## A chart of any kind

The geometry belongs in `frontend/lib/money.ts` -- `barWidth`, `plotSeries`,
`divergingWidth`, `largestMagnitude` -- because a coordinate out of a decimal
string is a number and that file is the only place allowed one. What leaves is
text: path data, a percentage, a `y` attribute. This is also why no chart
library is used: `lightweight-charts` and `recharts` are installed and unused,
and both take a `number[]`, which would put every figure on the page outside the
one module that can be reasoned about. Hue is allowed **only** where the value
is a direction of money -- the P&L band above and below zero, and a contribution
bar -- and nowhere else, per section 2

### A chart with an axis

`plotSeries` replaced `baseline` in Unit 38 and the rename is not cosmetic: it
returns ticks as well as paths, and five of its rules are ones a later change
can quietly undo.

**A daily series and a minute series are two entry points, not one with a
field.** `PnlPointOut.at` is deliberately `null` at daily resolution -- inventing
20:00Z for a day is our clock wearing the provider's -- so `at ?? day` is not
available. Written that way it either fails the ISO shape check, putting **every
daily chart** back on index positions, which is the defect being fixed and would
show up only on the range nobody screenshotted; or the shape check is relaxed and
one name becomes sometimes-a-date-and-sometimes-an-instant, which is the collapse
`services/portfolio` refused when it gave the DTO two fields. The union in
`PlotInput` makes a daily point carrying an `at` unrepresentable, and
`pnl-view.plotInput` is the one place resolution picks a shape.

**Zero is not in the domain any more, so a fill means one of two things.** The
domain fits the series, which puts zero off screen on any window that never
crosses it. Anchored at zero a fill's **height is a quantity** -- distance from
break-even -- and both areas come back as one shape for the caller to clip apart
at the axis. Anchored at the bottom of the box it is a **region tint**: this
whole window was a gain, or this whole window was a loss, in the one colour every
value shares. `zeroY` being `null` is what distinguishes them, and it also
decides whether the caller clips: clipping a frame-anchored area against an axis
that is not on screen erases it.

The tint is only honest beside a **labelled** y axis, and that is the constraint
to check before touching either. This was first written the other way -- no fill
at all once zero left the domain -- because a band whose floor is invisible reads
as a magnitude it does not have. The ticks are what removed that objection, so a
change that takes the y labels away has to take the frame-anchored fill with
them. A series flat at exactly zero gets neither colour: break-even is not a gain
of nothing.

**A degraded x axis loses its labels, not just its projection.** Any stamp that
fails its shape check drops the whole series to index positions, and then
`xTicks` is empty. Labels under an axis that is no longer time assert a spacing
that is not there -- worse than the unlabelled axis this replaced, because they
look authoritative. The two halves must move together.

**A mark is projected by the line's own scale, and dropped rather than
clamped.** `plotSeries` takes an optional `markValue` -- a horizontal reference
the caller wants drawn across the plot, today a cost basis. It is named that
because `mark` was already the extreme-label helper and a parameter shadowing it
broke every importer of the module. It is drawn when it falls inside `min`..`max`,
the **padded** domain rather than the observed range, so a baseline a hair above
the high is still drawn; outside that, `markY` is `null` and the caller draws
nothing, because a line pinned to the top of the box says the cost was the
window's high.

**And a baseline is withheld where the comparison stops meaning anything.** NVDA's
10:1 on 2024-06-10 breaks `raw` from 1208.88 to 121.79 while the fold's average
cost is post-split at 92.39, so the line would cross the series for arithmetic
reasons. The split is read out of the **ledger** and never inferred from a price
ratio, because a ratio test catches dividends too. What is withheld is the
**line**, not the chart. A fully closed position is a different absence -- there is
no average cost to draw at all -- so that one is `absent` rather than `withheld`,
and printing "your average cost is 0.00" would break the missing-is-not-zero rule
on a new channel.

**The chart carries its own numbers, so the text around it must not repeat
them.** The extremes are marked on the points that produced them -- `extremes`,
`null` on a flat series where two labels would be one label drawn twice -- rather
than printed in a footer, and `windowKey` returns `null` on a daily range because
the first and last x labels already *are* `start` and `end`. It does not return
`null` on a minute range: those labels are times of day, so that heading is the
only thing naming the day, and deleting both would have taken a date off the page
rather than a repetition. Anything added back around this chart is worth checking
against the axis first.

**And the extremes must not be separated from the axis by hue.** They started
wearing `.label` like everything else, so a figure measured off the series looked
like axis furniture. The obvious repair is a green high and a red low, and it is
the one thing forbidden: on this chart more than anywhere else in the product
those two colours mean gain and loss, and a portfolio up all month has a peak and
a trough that are both profits. The separation is **ink weight** (`--fg` against
the axis's `--fg-muted`), **case** (`mono` in natural case against `.label`'s
uppercase and tracking) and **structure** (a dot on the point), which is the same
escape freshness and alert state take. `frontend/tests/tokens.test.ts` reads the
component and fails on `fg-up`, `fg-down`, `fill-up` or `fill-down` inside
`ExtremeLabel`. The dot is HTML, not an SVG `<circle>`: inside a
`preserveAspectRatio="none"` plot a circle is drawn as an ellipse.

Two smaller ones with the same shape. The x tick **labels are stamps out of the
series**, never interpolated: an interpolated label is a date nothing was
measured on printed under a point that was. And `niceStep` rounds to the
**nearest** candidate rather than up to the next: a real month of 55,539 to
72,869 asks for a step of 5,025, misses 5,000 by half a percent, takes 10,000
under the ceiling form and draws two grid lines on a box 160 units tall.

The tick labels are **HTML**, not SVG `<text>`. The plot carries
`preserveAspectRatio="none"` so a 720-unit path fills any width, and that would
stretch a `<text>` by the same factor. Positions come back as percentages for
this reason.

Grid lines stay inside the SVG and take the *same* percentage strings the labels
use, which is one value and not two -- but the two sides resolve it differently:
the label against its HTML box, the line against the viewport the `viewBox`
establishes. They agree because SVG resolves a percentage length against that
viewport, which is a specification detail rather than arithmetic anything here
tested, and "almost aligned" is how it would have failed. Measured on the running
board: four labels, four lines, every pair 0.01px apart. A change that positions
one of them in user units instead is the thing to re-measure.

`--grid` is its own token because `--rule` and `--border` are hairlines at
1.1--1.3:1. That is correct between two rows of text, where the text locates the
line, and measures as no grid at all across the open middle of a chart.
`frontend/tests/tokens.test.ts` pins it above the hairline and below
`--fg-subtle`, which the zero line wears -- the grid says how far apart the
numbers are, the zero line says which side of nothing you are on

## Adding or removing a provider

The `instrument_alias.src`, `daily_bar.src` and `minute_bar.src` value sets; the
fallback chain; and **`domain/types.MARKET_SOURCES`**, or the new feed's prices
are reported as simulated. That set is an allowlist on purpose -- a denylist of
the fake writers fails toward calling an unrecognised name real, and a new test
writer, a fixture or a typo in a provider's name would all be absent from it.
Over-warning is the safe half

## Aliasing one instrument to a second live feed

Two writers then share a `minute_bar` row, and `src`, `tick_count` and `volume`
stop describing one feed. The seed keeps one feed per instrument for this reason.

Unit 35 made this load-bearing and then, for the first time, enforced it. With
one streamer process the rule was a nicety; with one process per feed it is the
whole of what replaced "only the streamer writes `lp:*`". The replacement is
narrower and has to be stated exactly: **one writer per instrument**, owned by
`instrument_alias`, because a stream `src` claims a disjoint set of instrument
ids.

Three things were already multi-writer-safe and are worth naming, because the one
that was not is the whole risk: `TickPipeline` holds no module-level state, the
Lua compare-and-set is per `lp:{id}` and runs server-side, and `minute_bar`'s
upsert is a column-wise merge. Two feeds over one instrument is the case none of
them covers.

What overlap costs is not a crash. `upsert_minute_bars` is a column-wise merge,
so two feeds reporting the same trades have their `volume` and `tick_count`
**added** and `src` names whichever process wrote last. The row then describes
neither feed and nothing anywhere goes red.

`tests/contract/test_instrument_aliases.test_no_instrument_is_streamed_by_two_feeds`
is the enforcement, and where it reads from is the interesting decision. It reads
the **seed migrations**, not the database, because inserting an overlapping alias
by hand is the documented way to exercise the Finnhub path outside US market
hours -- and a test that goes red during a procedure this codebase recommends
gets deleted, after which it guards nothing. The database is checked
one-directionally instead: every seeded stream row must be present, and extra
rows are allowed.

The rule is scoped to *stream* srcs deliberately. Instrument 1 carries
`finnhub_ws` and `alpaca`, which is the normal case -- different tables,
different writers, no interaction -- so a rule over all srcs would forbid the
shipped seed. That is asserted too, so nobody "fixes" it.

The same overlap is why `streamer-replay` sits behind a compose profile:
`fixtures/ticks/dev.jsonl` covers every instrument both live feeds cover, so
replay beside a live feed is exactly this hazard. Compose cannot express mutual
exclusion, so the *default set* is what gets made safe -- a bare `up` can never
collide, and producing one takes an explicit `--profile replay`.

## A second long-lived process of an existing kind

The defect that made this row necessary is not the Redis keys. It is that **the
observers of a process assumed there was one of it**, in three different places
that each looked local and correct.

`heartbeat.ROLES` was a two-element tuple named after kinds and read as if it
named processes. `stream:status` was one Redis key with the publisher's name
*inside* the record, so a second publisher would have overwritten another feed's
counters and the last writer's `source` field would have won -- a probe reading a
healthy record written by a process it was not asking about. And `/metrics`
iterated `ROLES`, so whichever feed lost the race would simply not be exported.
None of the three is wrong on its own. All three are wrong the moment there are
two, and nothing in the type system or the tests said so.

**Derive the identity, do not configure it.** The plan for this unit said
`STREAM_NAME`, and that is the thing to refuse. `STREAM_NAME=equities` beside
`STREAM_SOURCE=finnhub` is a contradiction nothing can catch, and this repo has
already written the verdict on that shape: `services/market.Quote.simulated` and
`.stale` are derived rather than stored, *"two fields that can disagree
eventually do"*. So `stream_status.instance_of` derives the instance from the one
setting that already decides which feed the process opens.

That derivation looks like it has a flaw, and the flaw is the argument for it:
`STREAM_SOURCE=none` on a live service **renames its own keys**, so its series
goes absent and the probe says "no heartbeat recorded". A free-form name would
have gone on announcing `equities` over a feed that was never opened. Note also
that the instance is not `source.name` -- that is `replay:dev.jsonl`, a Redis key
that moves when you change fixture file.

**The instance belongs in the key, not in the record.** `StreamStatus.source`
stayed a field, and it is a different fact: `finnhub_ws` is the provider that
wrote the record, `finnhub` is the process that published it. Putting the
instance in the key is what makes it impossible to read a record somebody else
wrote and believe it is yours.

**A field added to a live record needs a third state, not a default.** The
record gained `exchanges` when the equities probe started asking the calendar,
and that is a field a running streamer writes and a redeployed probe reads --
so for the length of a rollout the two disagree. The answer is not a default:
`None` means the writer predates the field and the probe judges nothing, `()`
means no venue constrains this source and the probe judges normally, and a tuple
is a question for `market_clock`. Collapsing absent into empty would leave the
check switched on against a record that cannot support it; collapsing empty into
absent would switch the check off for the replay feed, which is the one the
walking-skeleton acceptance drives. Same rule as "missing is not zero", applied
to a wire format rather than to a figure.

**Scope the set to the subscriptions, not to the database.** `active_exchanges`
is every venue any active instrument sits on, and for the equities feed that
includes CRYPTO -- continuous, so always open, so the in-session check would
never fire. That reached a live container before it was caught; `TickPipeline`
intersects with `aliases_for`, which *is* the subscription list, rather than
running a second query whose `is_active` filter could drift from it. The
measurement that caught it: the published field read `ARCX,CRYPTO,XNAS,XNYS` for
a feed subscribed to thirteen instruments on two exchanges.

**It has to reach the heartbeat, not only the caller's own publishing.** This is
the one thing a green unit suite did not catch, and it was found by looking at a
running container. The streamer threaded its instance into `stream_status.publish`
and *not* into `_runloop.run`, so it beat on `hb:streamer` while publishing
`stream:status:replay`. The probe resolves one instance and reads **both** keys
under it, so the process was running and reported as never started -- an
unhealthy container whose own logs showed a working feed. Neither helper's
isolated test could see it, because the gap was in the wiring; the guard that
exists now (`test_the_instance_reaches_the_heartbeat_and_not_only_the_caller`)
asserts the wiring rather than either half.

While in `_runloop.run`, `role` also gained a check against `ROLES`. It had been
an unvalidated string on its way to `beat`, so a typo wrote a heartbeat under a
key no probe reads and no metric enumerates: healthy from the inside, absent from
the outside, and nothing anywhere red. Raising there is safe against the
"anything before `_runloop.run` cannot log" row above, because both entrypoints
call `configure()` first.

**The probe's argument stays the kind.** Every streamer service in compose
carries a byte-identical healthcheck line, and which streamer a container is
comes from its own `STREAM_SOURCE`. So `ROLES` did not need to grow, the argv
gate did not need new values, and `probe streamer-crypto` is a usage error --
pinned, because a service spelling its own instance there would exit 2 on every
check and flap for ever with the reason being one word in a list.

**`/metrics` enumerates a declared list, not a scan.** web-api carries no
`STREAM_*` environment and cannot ask a container which feed it opened, so
`settings.declared_streamers` is the list. The reason is *not* the one that first
suggests itself -- "a dead instance still emits a series with a null age" is
false about this code, because `metrics.py` already skips on `None` and a dead
instance emits nothing either way. The reason that survives is that a declared
list makes the label set a function of **tracked configuration**, which is the
only thing that lets a test read both files and assert they agree. Its cost is
stated rather than hidden: a shell `STREAM_SOURCE=` override desynchronises a
service from the declaration, and the symptom -- one absent series -- is
identical to a dead process.

**Both per-instance loops go inside the helpers.** `_render` emits `# HELP` and
`# TYPE` for any non-empty sample list, so a loop around it ships two
`# HELP fin_stream_last_tick_age_seconds` lines. That is invalid exposition
format, every sample is present and correctly labelled, and nothing in the module
would notice -- so the assertion is a count of `# HELP` lines and not a count of
samples.

**One `try` per read block, not per instance.** The instances share the
connection, so a Redis outage blanks all of them together. A half-populated
scrape would invite an alert on the difference between two instances when the
fact is that Redis is down.

Two smaller things that came with it. `publish` never `HDEL`-ed
`last_tick_at_ms`, so a process that restarted and had not yet ticked inherited
its own pre-restart timestamp and read as a live feed -- masked for as long as
the only continuous source declared `expects_ticks=False`, and Binance declares
`True`. The delete goes **before** the write: a reader takes the hash in one
`HGETALL`, so deleting first shows no-tick beside old counters (harmless) where
writing first shows new counters beside a stale tick (the lie). And `hb:worker`
did not move, which is why this change is not breaking for the kind that has only
ever had one process; the only window is a partial rollout, bounded by one `up`
and by a 30s TTL, and it was observed -- a container running old code beside a
healthcheck reading new code reports unhealthy until it is restarted.

## A compaction pass that costs anything

Layer 1 costs nothing. It is pure, it invents nothing, and everything it removes is
still in `agent_tool_call` and still fetchable with `context_retrieve`. Every property
the compaction hook had until Unit 47 came from that, and layer 2 has none of them: it
calls a model, it spends tokens, it waits on a provider, and it replaces prose with
prose. So four things that were true by construction now have to be arranged.

**The order is not a preference.** `compact_context` runs layer 1 and, if it cleared
anything, returns. The loop re-measures and calls back if the context is still too big.
Doing both in one pass would spend a model call the free layer might have made
unnecessary, and the free layer is also the reversible one. Layer 2 runs only where
layer 1 is structurally unable to help -- a context whose bulk is conversation rather
than tool results, which is exactly the case `refs_from` puts out of layer 1's reach.

**A pass that spent tokens has to say so, because the `Budget` is a local in
`run_turn`.** `Compaction` carries `usage` and `usage_model` back and the loop calls
`budget.add` **before** it reads `made_progress`. Two consequences, both deliberate: a
refused summary is charged, because two round trips that produced nothing cost what they
cost and a run that gets cheaper when it goes wrong cannot be reasoned about; and the
model priced is whoever answered, not `ctx.llm.model`, because a client with a fallback
chain can degrade mid-turn. Block 04 names the billing as the first of the summary's
three constraints, and this is the seam that makes it true rather than intended. It is
the same lesson as Unit 6c's verify hook, which returned `str | None` and dropped the
verdict, the findings and the annotation coverage at the seam.

**The hook is inside the wall deadline.** `core` wraps `ctx.compact` in the same
`asyncio.timeout(budget.remaining_ms / 1000)` as the model call, and a compaction that
outlasts it is `budget_exceeded` with a reason naming the compaction -- never
`model_error`, and never the driver's own HTTP timeout deciding. Layer 1 could not wait,
so the hook did not need this; layer 2 makes the compaction hook the second place a turn
can hang, which is the row above this one applied to a new caller.

**A model call inside a compaction pass shares the turn's client, and that has a visible
consequence.** A summary call that meets a rate limit advances the client's fallback
index, which is sticky for the rest of the turn -- so a compaction pass can change which
model writes the answer. Observed in live verification rather than reasoned about. It is
still the right arrangement: a second client would bill a different chain, would need its
own `TRIGGER_PROVIDERS` entry, and would send the same conversation to a provider chosen
by nothing.

### What the summary may contain, and why the rule is stricter than the answer's

`domain/summary.defects_in` refuses any digit, any Chinese numeral and any bracketed
marker, and it reads `numeric_verify.extract_numbers` with `mask=False`. One scanner,
two entry points, opposite biases -- the shape `verify` and `verify_within` already
have.

The asymmetry is the whole point. `mask_non_financial` is permissive on purpose: an
answer is checked against a transcript, so a date read as a quantity would withhold a
correct sentence, and the comments on `_NON_FINANCIAL` argue explicitly for "a missed
hallucination, never a blocked correct answer". A summary has no transcript and never
will -- the tool results it might cite were cleared rounds ago and the turns it stands
in for are the ones being removed. So *every* number in a summary is unsourced, and the
masking that protects an answer is the hole. "The value on 2026-08-26" is exactly as
unanchored as "$412,880.14", and it is what a model writes when told not to write the
second.

A marker is refused for a sharper reason than tidiness. `history_for` returns raw
content, markers and all, so the turns being summarized are full of
`[t1:quotes.0.price]`. In the turn that reads the summary, `t1` names *that* turn's first
tool call -- so a copied ref does not dangle, it resolves to something plausible and
wrong. Any bracketed span is refused rather than only a well-formed annotation, because
a malformed `[t9:` is not an improvement and a summary has no other use for a bracket.

The prompt asks for English and the CJK rule is what makes that enforceable rather than
hopeful: the ordinary Chinese words for "some" and "together" begin with the character
for one, so a Chinese summary is almost certain to be refused. That is the intended
outcome for a prompt that asked for English, and it is written down in
`domain/summary`'s docstring because it is the wrong thing to meet as a mystery.

**A failing summary is refused, never repaired into compliance.** One feedback attempt
quoting the offending fragments -- `describe` quotes them because "a number was found" is
not actionable -- and then the pass reports no progress and the turn ends with an honest
sentence. Editing the digits out would be this codebase's oldest rule broken in a new
place: a check that mutates output is not a check.

### Which turns may go, and what must not

`KEEP_LAST_TURNS` is two, and it is **not** symmetry with layer 1's `KEEP_LAST_ROUNDS`.
Unit 45's whole point was that "and what did I pay for it?" resolves against the turn
before it; summarizing that turn removes the antecedent of the question being asked.

Whole pairs only, and the shape is asserted rather than trusted. `history_for` returns
adjacent `user`/`assistant` pairs and drops any question whose turn published nothing,
precisely so the provider never sees two `user` roles in a row. Layer 2 removes a prefix
of that list, so an odd count, a leading `assistant` or content that is not a plain
string means it summarizes nothing rather than handing the provider a conversation that
begins mid-exchange -- a failure that arrives as a provider rejection with nothing local
to explain it.

**Which list that check runs on is a mark, never a count.** `core._folded` puts the
question being asked into `history` so round two does not lose it, and `_append_repair`
can add a second message with no tool block at all. `_this_turn_starts_at` finds this
turn's messages by tool-block id, so neither of those was excluded and the boundary
landed one message too late -- `prior` came back odd and the pairs check refused. Which
meant layer 2 ran **only at a turn's first checkpoint**, before any tool call. That is
the opposite of the checkpoint that fires: a context goes over the threshold *because*
tool results arrived. Unit 47 verified the first checkpoint and could not have seen it;
Unit 49 saw it live, on a sixty-turn thread, with the summariser reporting a malformed
history that was not malformed.

So `context.THIS_TURN` marks what `core` appends and `summarize._thread_history` trims a
**trailing run** of it. Two properties to keep. A mark is a fact where parity was an
inference -- it held for one appended message and at two would have summarized the
question and its repair as though they were a prior turn. And the trim is trailing
rather than a filter: a mark in the middle can only come from `history` being assembled
wrong, and filtering would remove half a pair and produce a refusal blaming the shape of
the history, which is the misdirection this change exists to remove.

One summary per turn. A second pass would be summarizing a summary, and the only new
material it could fold in is the turns that were deliberately kept.

### The cap either side of it

`domain/threads.MAX_TURNS` used to be a wall: without it a long thread reached the first
checkpoint, found nothing to clear, and ended `budget_exceeded` before any model call.
With layer 2 it is two measured relationships, and both are in
`tests/unit/test_threads.py`:

- history alone at the cap stays **under** the compact threshold, so no turn opens by
  paying for a summary before it has read the question. That matters because nothing
  persists a summary, so the cost would recur every turn.
- history at the cap **plus** the tool results layer 1 may never clear goes **over** it,
  so layer 2 is reachable at all. At the old cap of twenty it did not: the worst context
  a turn could build came to 83% of the threshold, which would have made the summarizer
  unreachable code with a prompt, a gate and a repair path.

### What is not built, and why the absence is safe

Nothing persists a summary. `conversation.summary`, `summary_upto_message_id` and
`summarizer_version` have had no writer since migration 007 and still do. The
consequence is a cost -- a long thread re-summarizes on each turn that needs it -- and a
guarantee: `message` remains the record, `build_context` re-derives, and a bad summary
lives for one turn instead of becoming a fact about the thread. When persistence lands,
`SUMMARIZER_VERSION` gets its writer and the first bound on the cap can relax.

What *is* built, since Unit 49, is the retrieval: `context_retrieve` names a `message`
row and the summary block lists the refs of the turns it replaced. Its own row is
[A message a model can read back](#a-message-a-model-can-read-back). One thing that
changed here as a result: a summary no longer has to be sufficient, only a good enough
index that the model knows which turn to ask for -- a dropped detail costs a tool call
rather than the detail. What is still owed is granularity, and this is where it should
be revisited: a summary that folds new turns into a stored one is the shape that stops
re-reading the whole thread, and it needs persistence first.

---

## Anything a turn waits on

A limit checked only *between* rounds cannot stop the round it is inside. That is
not a subtlety about where to put an `if`: `run_turn`'s checkpoint is at the top of
the loop on purpose, so that a turn which runs out always has a complete model
response in hand and can return a partial answer -- and the direct consequence is
that nothing was bounding the await in the middle.

What filled the gap was the client's own HTTP timeout, which is the wrong owner and
was also not the number it looked like.
`httpx.AsyncClient(timeout=60)` expands to `Timeout(60)` applied **separately** to
connect, read, write and pool, so 60 is not a total; with one retry on a 5xx a
single `complete()` could spend 60 + 1 + 60 = 121s against `PRESETS["chat"]`'s
45,000ms. A measured run spent 60,156ms and reported a model error. The figure was
known -- the comment directly above `REQUEST_TIMEOUT_SECONDS = 60` says "the
wall-clock budget is 45s" -- and simply not derived from.

So `core` wraps the model call in `asyncio.timeout(budget.remaining_ms / 1000)`.
Three parts of that are deliberate:

- **The limit lives in the loop, not on the seam.** `LLMClient` is narrow on
  purpose and a provider client has no business knowing about budgets. Adding a
  parameter there would put the same figure in every implementation, including the
  replay one, which has nothing to time.
- **`remaining_ms` is clamped at zero.** It is passed to a timeout, and a negative
  timeout either raises at once or errors on its argument at the moment the run is
  already failing.
- **The outcome is `budget_exceeded`, never `model_error`.** The provider did
  nothing wrong and retrying fixes nothing; filing it under the model sends
  somebody to read a status page for a limit that is ours. `ARCHITECTURE` section 6
  is explicit that a run which ran out of budget is not a short successful run, and
  section 5's `agent_runtime` note about outcomes having different audiences is the
  same argument.

`asyncio.timeout` rather than a bare `wait_for` result check, because it **cancels**
the in-flight request instead of leaving it running behind an abandoned await. A
test asserts the cancellation reached the client, not merely that the turn ended.

**It is a deliberate exception to the checkpoint rule, and the exception has to be
written down where the rule is.** `core`'s docstring promises that when something
runs out there is always a complete model response in hand, so the turn can return
a partial answer -- and a cancellation breaks that for the round it kills. Text from
an *earlier* round survives and is returned with `partial` set, which keeps the
promise for the realistic shape (the model has said something, asked for a tool, and
the clock goes while it composes the answer). What does not survive is a first round
cancelled before anything answered: that turn returns no text at all. Both halves
have a test, because the second one is a decision and not an oversight.

**A floor below which a round is refused before it starts was considered and
rejected.** It sounds like the safer design and it cannot be given a defensible
value: the floor has to be an absolute duration, 1s would refuse turns that a 20ms
model completes comfortably, and anything short enough to avoid that does not
prevent the cancellation it exists to prevent. `can_afford_round_trip` is not a
precedent for it -- tool calls are counted, and counting is exact where timing is a
guess about a provider we do not control.

The reason string therefore carries **both** the limit and the elapsed time. One
number cannot distinguish a budget that was nearly spent before this round began -- a
tuning problem -- from a single request that consumed the whole allowance, which is a
slow provider, and those go to different people.

One thing this does not do: make a slow model usable. Measured on one endpoint with
one client and one payload, `gemini-3.7-flash` answers "Say hi" in 43-62s while
`gemini-3.5-flash` takes 1.13s, `gemini-3.5-flash-lite` 0.66s and
`deepseek-v4-flash` 0.94s. It is first in `DEFAULT_MODELS`, so it is what every chat
turn uses, and against a 45s budget those turns now end honestly instead of timing
out at 60. The fallback chain does not rescue it either: it triggers on 429 and 5xx,
and a slow success is neither.

## A response the provider cut short

`max_tokens` sat in `KNOWN_STOP_REASONS` from Unit 6a until Unit 24 **with no reader
anywhere**. A response that hit the provider's output ceiling was read as an ordinary
answer, and `agent_run` 1547 is what that looks like: the final round spent exactly
`MAX_OUTPUT_TOKENS`, came back with no tool calls and no text at all, and was recorded
`completed` with `verification_passed = true`. `services/chat._status` then reports a
completed turn with no prose and no failed verdict as `answered`. An empty fragment,
published as a verified answer.

It is `Completion.truncated`, beside `refused`, because the two are the same shape of
problem: a successful HTTP response that must not be read as a complete answer. Both
clients already fold their own vocabulary onto `max_tokens` -- DeepSeek's `length`,
Gemini's `incomplete` and `budget_exceeded` -- so this is checked once in the loop and a
third provider inherits it by mapping its own stop reason.

The outcome is `budget_exceeded` rather than a seventh value. An output ceiling is a
budget, and section 6 puts deadline and tool-budget exhaustion under one outcome so that
"did this turn run out of room" has one column to ask. What distinguishes them is the
reason string, which names the ceiling and the token count -- a wall clock, a cost cap and
an output limit have three different fixes and three different people.

**A truncated fragment's tool calls are not invoked**, even though they parsed. A
truncated response is a truncated *document*, so an argument in it may be cut off, and
acting on a half-read request is precisely the invention the rule about truncated JSON
exists to prevent. Whatever an earlier round produced is still returned as a partial.

The interaction worth knowing: `4096` is not a lot when the model's reasoning content
counts against it. Measured on one DeepSeek round, 8,285 output tokens produced 3,641
characters of text, so about seven eighths of the ceiling went to reasoning this client
discards between rounds. Raising the ceiling is a knob; what must not happen is the
ceiling being reached and reported as an answer.

## Anything that publishes a turn's prose

`verify` used to run in one branch: the one where the model stopped asking for tools and
was therefore answering. Every other exit -- three `budget_exceeded` paths, `tool_loop`,
`tool_error`, `model_error`, `refused` -- returned `last_text` with not one number in it
checked. `agent_run` 1511 is a complete risk answer full of figures whose
`verification_passed` is NULL.

Two claims here, and conflating them overstates the first. Over HTTP nothing unverified
reached a person: `services/chat.answer_of` publishes prose only from a `completed` turn.
But that is one driver remembering a condition, not a gate -- `scripts/try_agent_turn.py`
prints `TurnResult.text` and did show it, and the report and eval drivers are unwritten.
So the check belongs where the answer is produced, in `_finish`, which every exit passes.
It is free: `numeric_verify` is pure over the in-memory transcript, needs no model call
and no budget. What it cannot do there is the repair round trip, so a failure degrades
straight to withholding through the one shared `_withhold`.

The second claim stands on its own. A run that produced seventeen figures and recorded
`verification_passed` NULL says "not checked", and a post-hoc review reads "not checked"
as *there were no numbers to check*. Missing is not zero, applied to the verifier's own
column.

The mirror of that argument sits one door over: verification **passes** on an empty
answer, so running on every exit is necessary and not sufficient. A turn that produced
no prose has to be refused where the prose is expected rather than where it is checked
-- see `agent_run.outcome` values.

**The stop reason is composed, never replaced.** Unit 6c's finding was a budget message
reported where a verification failure had happened; overwriting the reason here would be
that same defect pointing the other way, sending somebody to a verifier when a wall-clock
deadline is what ended the turn. Both facts are true, the caller gets both, and the
structured verdict travels in its own column so nobody has to parse the sentence. A test
fails on exactly the clobbering mutation.

A verifier that raises **fails closed and still settles the run**. Publishing anyway would
assert a check that did not run, which is what a mutated answer does; letting the
exception escape would leave `agent_run` open with no outcome and no `finished_at`, since
`_finish` is what guarantees every run gets one.

No progress event is emitted from that path. `frontend/lib/progress.ts` resolves its three
steps from a `settled` flag the caller owns, so a `verifying` event arriving after the loop
has decided to stop would add a step transition for a turn already heading to the panel's
error state.

One asymmetry this leaves on purpose: a partial that now *passes* is still withheld by
`answer_of`, so over HTTP the check is currently an audit rather than a publication
decision. Whether a verified partial should reach a reader is a product question that
`answer_of`'s docstring answers "no" to, and Unit 24 did not reopen it.

## The model or its fallback chain

`budget.PRICING` must hold every entry, or a rate limit degrades into an
unpriced model and the turn dies where it was supposed to recover. Enforced
rather than remembered: `LLMClient.fallbacks` puts the rest of the chain on the
seam and `Budget` prices all of it at construction, so a bad chain fails before
the run opens. `model_params` records the chain, so a cost question later reads
it from the run. And whatever the client carries *per round* has to survive the
switch: thought signatures do, measured, because the provider rejects a
`function_call` step that arrives without one -- a degrade that drops per-round
state fails on the round after it, not on the round that degraded, which is why
one turn in four failed and four in five looked fine

## A model call outside a user's own request

Every driver before Unit 28 was reached through an HTTP request or a command
line, and each pinned its subject to migration 012's seeded user:
`api/v1/chat.py`, `api/v1/positions.py`, `api/v1/alerts.py` and
`scripts/try_agent_turn.py` all carry `DEMO_USER = 1`. That is not repetition for
its own sake -- ARCHITECTURE section 6 names it as the *enforcement* of "no real
portfolio goes to a model tier that may train on it", and says outright that
`try_agent_turn.py` "hard-codes that user rather than accepting one".

`enrich_alert_narrative` is the first driver with nobody to ask. It runs because a
threshold was crossed, so its subject is whoever owns the rule that fired, and it
reads that from the job payload. **That converts a structural guarantee into a
parameter.**

The failure mode is the reason this row exists. Nothing breaks today, because
there is one real user, so every test passes and the payload is always `1`. The
boundary would be crossed the first time a second user existed -- with no change
to this handler, no failing test, and nothing in section 6 to suggest anybody
should look. A guarantee that holds by coincidence reads exactly like one that
holds by construction.

And the payload is not innocuous. It is easy to reason that holdings never enter a
prompt here, which is true, and to stop there. The notification body carries a
symbol, a price, a drawdown percentage and a threshold, or a portfolio metric and
its value -- which is the same "a quote list plus an alert state is a portfolio
described" that section 6 uses to explain why tool results count.

So the subject is checked, and three details of where matter:

- **Before the client is built.** Refusing after the model call would have already
  sent the body; refusing after `build_client` would leak nothing but would still
  cost a credential lookup for a turn that must not happen.
- **`skipped`, not `failed`.** No model was asked. It shares the status with a
  missing credential and the reason lives in the log, for the reason `_status_of`
  gives about collapsing outcomes: the payload tells `build_message` what to do,
  and the diagnosis belongs where somebody investigating actually looks.
- **A warning, not info.** A missing credential is a development state. A
  notification declining to be enriched because of whose it is means the
  deployment has grown past what section 6 permits, and that should be visible.

The one line to relax is this constant, and the thing that licenses relaxing it is
a provider committing in writing not to train on its inputs and not to have them
read by humans -- the axis section 6 settled after Unit 10, which is not the price
of the key.

**Unit 29b made it two drivers, and moved the constant.** `report_narrative` reads
its subject off a `report` row for the same reason: nobody asked. So the check now
lives in `llm/factory` as `MODEL_SAFE_USER` and `may_reach_model`, beside
`TRIGGER_PROVIDERS` -- the other "who gets to talk to a model" decision, and the
module a driver must import to obtain a client at all, which is as close to
unavoidable as a Python import gets.
`enrich_alert_narrative.ENRICHMENT_USER` is an alias, kept because ARCHITECTURE
section 6 and its section 8 row both name that symbol in prose and no gate would
notice either going stale.

The argument is stronger on the second driver and it is worth saying how much. An
alert body is a portfolio partly described. A report's figures table **is** the
portfolio -- opening and closing value, external flows, every holding's average
weight and period return, what opened, what closed, and the concentration of the
whole -- and it is sent as the model's entire user message rather than as one
number inside a template.

Two consequences for the shape of the refusal, and they differ from the alert
path's on purpose:

- **There is no status to write.** An alert has a `narrative_status` on a mail
  that is going out regardless; a report simply stays `facts_ready`, which is a
  state a reader can use. So the refusal is a log line and nothing else.
- **The test asserts an absence.** `SELECT count(*) FROM agent_run WHERE trace_id`
  must be zero. A run row would mean a turn was opened, and a turn opened is data
  assembled and prepared to be sent -- checking that no *request* went out would be
  checking one layer too late.

One more thing this row now covers, because it is the same defect shape twice.
A driver whose pipeline differs from chat's inherits chat's *sentences* as well as
its code, and two of them named a channel that does not exist here:
`core._append_repair` closed with "the tool results above" for a turn that offers
no tools, and `verify_within` reported a bad figure as "not in the notification
body" for a document that is not a notification. Both are now parameters --
`TurnContext.repair_instruction` and `verify_within(source_name=...)` -- and both
default to the existing wording byte for byte. Report is the first driver that
could reach the repair branch at all, which is why they sat wrong and unfound:
chat has never failed verification twice under `PRESETS["chat"]`, and
`alert_enrich`'s budget of 1 was chosen so that it cannot.

## Adding an LLM provider

Four things, and only the first is code. `KNOWN_MODELS` and `DEFAULT_MODELS` on
the client, checked against `budget.PRICING` and against the other providers'
sets by `tests/unit/test_llm_factory.py` -- `PRICING` is keyed by model name and
carries no provider, so those sets are the only thing saying who can answer with
what. A `PROVIDERS` entry naming which settings field holds its credential,
because two providers are two accounts and one `LLM_API_KEY` would have to be
re-pasted to switch. Its data terms answered **in writing** in `.env.example`
beside the key, per the product boundary above: paid is not the same as safe.
And the per-round question -- what the client keeps between rounds and whether
it must be resent -- answered by a **captured pair**, not by reading the
documentation, because the two hosted providers give opposite answers and both
were measured

### A provider with no credential

Unit 48 added a third and it has no key, which broke two of those four in ways
worth naming rather than patching.

`Provider.key_field` is `str | None`, and `None` is a real answer rather than an
omission. The obvious alternative -- an empty `key_field` -- routes through
`settings.require_secret`, whose entire job is to refuse an empty value naming
the variable, so a keyless provider written that way fails at startup telling
somebody to set `OLLAMA_API_KEY`, which does not exist. What it declares instead
is `settings_field`, the setting that stands in for a credential, plus `options`
for anything else the constructor needs off `Settings`. `build_client` branches
once on which of the two is present and raises if neither is, so a provider
registered with nothing to construct from fails in the factory rather than at the
one call site.

The data-terms rule still applies and the answer is the interesting part. The
question ARCHITECTURE.md asks of a provider -- does it commit not to train on our
inputs, and not to have them read by humans -- is answered here **structurally**:
the model runs on this machine and the request does not leave it, so there is no
commitment to obtain and nobody to obtain it from. It is the first provider for
which the answer is yes. That does not by itself make a real portfolio safe to
send: the rule is one constant, `llm/factory.MODEL_SAFE_USER`, and relaxing it is
a decision to take on its own rather than a side effect of adding a client.

### The two tables a local model breaks

**`PRICING` at zero, which is the opposite of the mistake it looks like.** The
entries for the hosted models carry list price even where the tier is free of
charge, and the comment there says why: a free tier is a discount on a priced
service, so zero would make `max_cost_usd` unable to trip and leave the first
expensive month with no graph. A model on this machine has no list price at all
-- no bill can arrive, no tier can end, and the real cost is electricity and a
card already bought. So zero is the honest number, an imputed one would be a
figure on no price list in the one table whose job is reviewability, and the
consequence is stated where it will be read: **for this provider `max_cost_usd`
is not a limit**, and `max_wall_ms` is the one that binds.

Priced entries rather than absent ones, because `cost_of` raises
`UnknownModelError` and `Budget` prices the whole fallback chain before the run
opens. A missing row is a provider that cannot start -- which also decides the
**order** this work lands in: pricing first, or there is a commit in the middle of
the sequence where the provider exists and cannot run.

**For this variable a *value* in `.env.example` is the defect, not the
documentation.** `OLLAMA_BASE_URL` differs per **process** rather than per deployment:
from a shell the server is `localhost`, from a container it is
`host.docker.internal`. One uncommented line meant no container could ever reach
Ollama, because compose interpolates `.env` **before** its own default can apply and
`:-` fires only when the variable is unset. Two comments described the split correctly
and neither could prevent it, because the mechanism that decides is interpolation
order and neither file is where that is visible. So the line ships commented out, with
the sentence saying why beside it.

**`TRIGGER_PROVIDERS` gains nothing.** A cold model load is 4.5-5.6s with the
weights in the file cache and up to 33.5s off disk, against chat's 45,000ms --
and `qwen3:8b` spent the entire budget on a two-tool question while
`qwen2.5:7b` finished the same one in 15.4s. A provider that cannot finish inside
a trigger's budget must not be its default, which is the argument already written
into that table about DeepSeek and `alert_enrich`. `resolve` puts explicit
configuration ahead of every trigger, so `LLM_PROVIDER=ollama` is how it is used
and nothing has to be re-tuned to use it.

### A context window that is ours to set, and a truncation nothing admits to

This is the one failure that makes the client a client rather than an adapter.

Ollama truncates a prompt longer than `num_ctx` and returns **200** with no
indication: `done_reason` is `"stop"`, there is no error field, and the only
evidence anywhere in the response is that `prompt_eval_count` stopped exactly at
the ceiling. `fixtures/providers/ollama/chat_truncated.json` records it with a
canary at the very start of the prompt, absent from the answer -- because what
gets dropped is the **front**, which is the system prompt, the tool contract and
the rule that numbers come from tools. It is the failure ARCHITECTURE section 6
already names for a truncated JSON document, arriving through the prompt.

Three parts, and none of them works alone:

- **send `num_ctx` on every request.** The server's default here is 8,192, which
  is a quarter of what `DEFAULT_COMPACT_THRESHOLD` permits a prompt to be, so
  leaving it unset truncates prompts this build considers well within budget.
- **refuse a response whose `prompt_eval_count` reached it**, with
  `TruncatedPrompt`. The provider's own count is exact where `estimate_tokens` is
  not, so the check compares two numbers instead of guessing at tokenization. It
  is a `ModelError` and never `ModelUnavailable`: every model in the chain has the
  same window or smaller, so degrading sends the same oversized prompt to
  something that cuts it sooner.
- **refuse one where `prompt_eval_count + eval_count` exceeded it.** The window
  holds the prompt *and* the generation, so a prompt that fitted can still push the
  front out while the answer is being written -- measured at `num_ctx` 4,096 with a
  3,638-token prompt and a 1,537-token answer, `done_reason: "stop"`, sum 5,175.
  The first guard cannot see this one, and it is the same silent loss arriving
  later.

**The threshold that decides when to compact has to come from whoever owns the
ceiling.** Work the numbers against each other: the guard fires at 16,384 real
tokens, `DEFAULT_COMPACT_THRESHOLD` is 30,000 *estimated* ones, and this tokenizer
is more efficient than bytes-over-four by a measured 0.593 -- so the refusal sits
at about 27,300 estimated, **below** the threshold. Left alone, a growing context
would hit the refusal before it ever reached the point where compaction runs, and
both compaction layers would be unreachable code on this provider. That is Unit
47's own lesson arriving through a constant in another file.

So `LLMClient.context_budget` is on the seam: `None` for a provider that owns its
own window, and estimate-units for the one whose window this side sets.
`compaction.threshold_for(client)` is the `min` both drivers pass, the budget
subtracts `MAX_OUTPUT_TOKENS` before converting because the window is shared, and
the relationship -- compaction starts strictly before the guard can fire -- is
pinned by a test rather than by this paragraph.

The value of `num_ctx` is a VRAM decision and is measured rather than chosen.
On an 8GB card with a 7B at Q4: 16,384 keeps the model wholly on the GPU at 6.3GB
resident, and 32,768 needs 8.7GB and leaves a fifth of the layers on the CPU for
the rest of the session. There is a second measured row since Unit 53: `qwen3.5:4b`,
3.16GB of weights, is **5.98GB resident at 16,384 with 100% in VRAM**, read off
`/api/ps` -- below the 7B at the same window, so it is the first entry that leaves
headroom rather than filling the card. Warm it answers a three-tool turn in 19.1s
against chat's 45,000ms; cold it takes 45.9s and records `budget_exceeded`, which is
the load and not the model. Hence the 16,384 default -- and the arithmetic that
follows from it, which is that a prompt at the top of the compact budget (30,000
estimated, about 17,600 real, since bytes-over-four over-counts this tokenizer by
roughly 1.7x) is just past the window. That case is a loud refusal, and the ways
out are a larger window at the cost of the spill, or a lower compact threshold for
this provider.

One blind spot, written down because it is invisible otherwise: if a future
Ollama reports only newly-evaluated tokens when it reuses a cached prefix, a
truncated prompt would come back under the ceiling. That is a missed detection
rather than a false alarm, and the recording is what to re-take if the field's
meaning moves.

### What a local model is measurably worse at

Not a seam, but the reason to keep the hosted providers configured. On the same
two-tool question, `qwen2.5:7b` completed and verified -- and its
`annotation_coverage` was 0.33, one citation on three figures, where the hosted
models routinely carry one per number. `numeric_verify` still passed it, because
L1 found every figure in the transcript; what a low coverage costs is L2 and L3,
which only fire on an annotated number. A local model is a development surface in
a second sense, then: not only what it may be sent, but how much of the
verification stack its output actually reaches.

The sharper case is run 12137. Asked how the portfolio was doing, the same model
wrote a per-holding table with a `[calc:pct(...)]` citation on every row and paired
each expression with the **next row's** value. Eight recomputations disagreed, the
repair round ran, and the answer was withheld. That is the check doing exactly what
it is for -- and it is also a failure mode worth expecting from a small model, which
assembles a long list of citations less reliably than it writes one.

`qwen3.5:4b` adds a third cost of the same kind: it writes the annotation grammar
unreliably -- `pct(x)` with one argument where the operator takes two -- so an answer
carrying several derived figures is withheld by `numeric_verify` rather than
published. The check is right and the answer is lost either way, which is the trade a
smaller model is.

## A provider's request or response shape

Capture before decoding, and capture the shape you are about to rely on rather
than the one that is easy to get. Every Gemini fixture was a *first* round, so
the request that carries a tool call back had no recording and a plausible
review argument had nothing to contradict it. `capture_deepseek_fixture.py`
records two parallel calls for the same reason: "one call worked so two will" is
the same belief wearing different clothes

## `numeric_verify` rules

Injected-hallucination cases; the provenance badge in the UI. And whether the
change is blocking: a `fail` that fires on a correct sentence withholds a good
answer, and the first fix anyone reaches for is switching the layer off.
`_known_entities` and `entity_of` must keep reading one field list. Every
failure recorded in real traffic so far has been a false positive, so a new
rule's first question is which correct sentences it refuses

### Three whitelist sources, three guarantees

Unit 28 added a second entry point and Unit 57 a third source inside the first,
and the thing to decide before changing any of them is which one a change is
about, because they do not agree and are not meant to.

`verify(text, receipts)` grounds a number in a tool transcript, through
`grounded` -> `renderings`, which admits x1 for a bare, currency or wan/yi figure,
x1 and x100 for a percentage, and both roundings at the number's own precision; the
sign is kept and `sign_finding` requires the prose to state a negative
([ADR 0001](../adr/0001-unit-sign-aware-tolerance.md)). The x100 is correct there:
the model read a ratio out of JSON and wrote a percentage.

`verify_within(text, source)` grounds it in a string a person is about to read.
The source has already committed to a rendering, so a scale change is not a
rendering choice -- it is a second number for one quantity in one email, which is
the confusion the check exists to prevent. It admits a dropped sign, for the
reason `renderings` gives (the verb carries the direction), and nothing else:
Decimal equality, so `5.0` and `5` both fail against `5.02`.

Two consequences of the strict form, both found by writing tests against the real
template rather than a tidy fixture:

- **The whitelist is the whole body, including the parts nobody designed as
  figures.** `_metric_mail_payload` ends with `decision.reason`, which reads
  `metric 0.27310000 at or past 0.20000000` -- the raw comparison. So the body
  contains two renderings of one quantity and a paragraph may quote either. The
  check is right; the duplication is the mail's, and narrowing the whitelist below
  the body would refuse a figure printed above the paragraph.
- **A label that contains a number widens it.** `es95_1d` renders as
  "Expected shortfall (95%, 1 day)", which puts 95 and 1 in the whitelist. Wanted:
  a paragraph must be able to name the metric the alert is about.

`stated` is the third source and the only one that is not a tool. It is an
argument to `verify` rather than a fourth entry point, and
`agent/verification.stated_from` is the one caller that fills it. A number the
user themselves put on record -- a whole percent typed into settings -- reaches
the model in the system prompt and appears in no transcript, so "your 20%
drawdown limit" quotes what the reader chose and was withheld as a fabrication.
Two rules travel with it. **Attributable tiers only**, which is
`domain/preferences.ATTRIBUTABLE` reused rather than a second judgement: a
default nobody chose may not be called the user's preference, so its digits are
not the user's figures either. And it is read off the **frozen snapshot** the
prompt was built from, never live, or a preference changed mid-turn makes a
correct answer unverifiable.

The cost runs one way, and it is the cost `harvest` already accepts for
identifiers: a whitelisted value is grounded **anywhere** in the answer, so a 20
written about something else passes L1. That is a missed hallucination and never
a blocked correct sentence, which is the trade this module makes on purpose.

### The product boundary, and why its code is here

`directional_findings` is the enforcing code on "no direction, no signals, no
forecasting", and it landed with the alert narrative first for one reason: **a mail
cannot be recalled.** Leaving chat behind it was wrong, and Unit 54 is the correction:
`verify()` never called it, so chat -- the one channel where somebody can ask for a
recommendation, be refused, and ask again -- was the one channel where this boundary
was carried by the prompt alone, which is the thing this file says a prompt may not be
asked to do. It runs on a chat answer now, with `mentions_allowed=True`, because a
refusal has to name what it is refusing and without that flag every correct refusal
fails.

**What separates an instruction from a mention is measured rather than chosen.** An
imperative has **nothing in front of the verb**: an auxiliary, an infinitive marker, a
negation or an article makes it a mention. The alternative was dropping the bare verbs
altogether, and the two were scored on the sentences this product really produces --
11/11 and 7/7 for the lead-word rule against 11/11 and 5/7 for dropping them.

**`verdict_findings` is a second function and not a parameter.** One reads the answer
alone; the other cannot work without the question. A bare "no" is a good answer to "do
I hold TSLA" and a verdict in answer to "is my portfolio too concentrated", and only
what was asked tells them apart -- so the question comes off the context the `verify`
hook already receives and no seam moves. A verdict with arithmetic under it is still a
verdict.

The list is deliberately narrow, and three of its entries were settled by watching
it work rather than by choosing them. Two were narrowed by tests that caught them
refusing correct sentences -- the expensive class of failure here, because the first
fix anybody reaches for is switching the check off -- and one was added because a
correct sentence revealed a gap:

- bare `expect` refuses "Expected shortfall", the metric's own label
- bare `forecast` refuses "this is not a forecast", a *denial* of the thing being
  guarded against, and the likeliest way the word appears at all given a prompt
  that rules forecasting out
- and the third came from the other direction: a live paragraph wrote "does not by
  itself indicate a need for reallocation", which correctly passes -- and showed
  that `rebalance`, `reallocate` and `diversify` were **missing as verbs**. Added
  as verbs only, because a word boundary does not match inside "reallocation",
  "rebalancing" or "diversification", which is how a denial reads

`predict` needs no such care, because a word boundary does not match inside
"prediction". English only: the body is English, and the Chinese patterns belong
with regime 3.

What it cannot see is the blind spot `verify`'s own docstring names under
`causation`, and one measured turn hit it twice. Every figure was grounded and
the prose still claimed a `prev_close` drawdown tracked "peak-to-trough" decline
and pointed the reader at a screen that does not exist. **Nothing checks a
non-numeric claim**, so the prompt must not ask for one -- see the version bump
on `alert_enrich@`. Half of that is enforced now and the other half is still the
prompt's: a verdict phrased as description is not caught, and the vocabulary of
evaluation is open.

## What counts as a timestamp

Two definitions with different scope, and this codebase has been bitten by that
shape three times already (`_known_entities` versus `entity_of`, the two
staleness tables, `NO_SEQ` in Python and in Lua). `_NON_FINANCIAL[0]` reads
prose and must match the whole of an ISO string including the fractional second
and the offset; `_looks_like_timestamp` reads a JSON leaf and only needs the
prefix. They do not disagree today because a leaf with a fractional tail fails
`Decimal()` anyway -- so the coupling is real but currently harmless, which is
exactly when it is cheapest to write down.

A third member joined the same family, and it is the one that has actually cost
an answer. Masking a date is **not** one rule but three, because a model writes
dates three ways: the ISO pattern takes the whole string, two month-name patterns
take the *day* of `Aug 18` and `18 Aug` in either order, and the bare-year pattern
takes the year in every format. Splitting them that way is deliberate -- folding
the year into the month-name patterns would be a second rule for the same thing,
free to drift from the first.

Two guards on those patterns are load-bearing, and both were learned the
expensive way:

- The bare-year guard asks whether a **digit** follows the separator
  (`(?!\d)(?![.,]\d)`), not whether a separator follows at all. As `(?![\d.,])`
  it excluded a year followed by any "." or ",", so a year ending a sentence or a
  clause -- the ordinary way to write one -- was never masked, was read as a
  quantity, and withheld a correct answer. It cannot simply be dropped either: it
  is what stops `\b` treating a decimal point as a boundary and masking the
  leading four digits of "1900.01", which affected every price between 1900 and
  2099. The two requirements only stop conflicting once the question is the right
  one.
- The month-name patterns need `\b` **after** the name. Without it `Mar(?:ch)?`
  reaches the "Mar" inside "Market", and the failure is worse than losing a
  number: "Decreased 3.2%" masks "Decreased 3" and leaves ".2%", so the claim
  silently becomes 0.2 rather than disappearing.

## The window around a number

Two of them, and they must not be merged. `entities_near` is clipped to the
number's own line, because it decides whether to **raise** an attribution
failure and a structured list puts the next record's heading a few characters
away -- that withheld a wholly correct answer. `_reads_as_money` is not clipped,
because it decides whether to **refuse** an `[est]` and narrowing it would
remove refusals. Same span, opposite consequences

## Which number a marker is about

`_bind`, and it is decided by what the marker points at rather than by how far
away it sits -- a fifth of well-formed markers in real traffic sit one space
from their number, so an adjacency rule discards them. The kinds are
deliberately unlike each other: a `calc` never consults distance because
dropping one fails correct answers, a `ref` that fails to resolve must stay a
failure or "unresolvable" becomes a way out, and a word-separated `est` is
dropped only when the number is already cited -- unconditionally is what
reintroduced the defect the unit removes. Anything added to `_NON_FINANCIAL`
changes what counts as a number at all, which changes both `numbers_checked` and
the coverage the badge shows.

**Markers can collide, and then no rule about pointing helps.**
`split_annotations` records an offset into the *cleaned* text, so two markers
written back to back get the identical offset and `_attach` hands both to the same
number -- there is no consumption rule and none would help, because the grammar
genuinely does not say which number the earlier marker was for. The prompt asks
for a marker "immediately after" its number and a model citing two figures in one
clause stacks both at the end instead, which is how a person writes a citation.

`_ambiguous_offsets` resolves it without leaving the pointing rule, because the
observation is arithmetic: two refs resolving to **different** values cannot both
be claims about one number. At most one is, nothing says which, so the provenance
is ambiguous rather than wrong and the number reverts to the whitelist -- dropping
a citation moves a number to a different check, never past one. Two exemptions
carry their own tests: refs that **agree** are kept, since two tools reporting one
figure is a real shape; and a group containing an **unresolvable** ref is kept
whole and fails, or a fabricated citation would be excused by standing beside a
disagreement.

## A BFF route that is not the chat pipe

There are two, and the rule they are exceptions to is worth restating: **a read gets
a Server Component and no route**, because a Server Component can call FastAPI
directly with `INTERNAL_API_TOKEN` and never expose it. Every JSON read on every
page in this application works that way.

The chat pipe earns a route because only the browser can start a streaming POST.
The CSV download earns one because the response is a **file** -- a
`Content-Disposition` a browser has to receive from a URL a person clicked -- and a
server component has no way to send one. A direct `<a href="/v1/reports/1/csv">`
would either 401 or require shipping the token to the client, which is what
`import "server-only"` at the top of `lib/server/api.ts` exists to prevent.

**It adds a token and forwards the status unchanged.** That second half is the part
a future edit is likely to break. `/v1/reports/{id}` answers a missing report with a
**200 and a token**, because a page has to tell `unknown_report` from an unreachable
API without reading English prose; `/v1/reports/{id}/csv` answers **404**, because a
spreadsheet renders no token and there is no four-column arrangement of "this report
does not exist" anybody would rather have. That asymmetry is decided in
`api/v1/reports.py` and this handler must not repair it -- normalising the 404 into
a 200 with an empty body would produce a downloaded file containing nothing, which
is the one outcome worse than an error.

The CSV itself is serialized in Python, in `services/report.facts_csv`, so the
format has a test that needs no browser and no running Next. Rendering it in the
route handler would put the one part of this feature a spreadsheet can break into
the layer this project tests least.

## Any endpoint's response shape

Declare it as a `TypedDict` beside the `as_json()` that produces it --
`ChatAnswerOut`, `PortfolioOut`, `DataQualityOut` -- and annotate the handler
with it. `check_openapi_drift` guards what the app *declares*, so a handler
returning `-> dict` passes every gate, puts an untyped object in `openapi.json`,
and hands the frontend `unknown`. The key-set test must recurse into nested
shapes, because FastAPI **drops** keys a declared type does not name: the
endpoint keeps returning 200 with the field silently gone. Then regenerate
`openapi.json` and `frontend/lib/api-types.ts` through their scripts; both are
committed, so both can be stale. A field added for a renderer must be the value
the backend **already** decided from, not a second derivation:
`price_age_seconds` carries out the integer `valuation` had already given to
`display_freshness` and `age_phrase`, so the cell and the reason string cannot
describe one price differently

## A share of a total

Two fields, two denominators, and they must not be merged. `weight` is a share
of market value and needs every holding priced; `cost_share` is a share of
`total_cost` and needs no market, so it survives partial coverage -- which is
what makes `page-portfolio.md`'s allocation block v1 while its charts are v2.
Both are withheld for **every** row or for none, and a new one must say which
condition withholds it. The numerator is the **converted** cost, carried out of
`value_positions`' own loop rather than recomputed: a consumer dividing
`cost_basis` by `total_cost` divides EUR by USD, which on a measured two-holding
portfolio is 40% against a true 7.9%. Zero is not null here -- a closed
position's share is `0`, and the renderer drops it rather than drawing an
invisible segment with a visible label

## Labelling a figure from `PositionRowOut` with a currency

Three of them are in the **instrument's** currency and two are in the base one,
and there is no field saying which. `cost_basis`, `realized_pnl` and
`total_fees` are `position.*` untouched -- `value_positions` computes
`cost_in_base` inside itself and never carries it out, because a row whose
currency has no rate must still be able to state what it cost. `market_value`
and `unrealized` are the only two a rate was applied to. The detail page
labelled all three with the base currency for one commit, so the demo ledger's
EUR row printed "Cost basis 1,178.00 USD" beside "Market value 1,287.14 USD" --
a visible 9% gain on the same card as a stated -5.61%. Two checks: cost basis
**is** quantity times average cost, so it cannot be in a different currency from
`avg_cost`; and the guard belongs on the **priced** branch, since the unpriced
one never computes a converted cost and a test there cannot see a change that
converts one. Only a foreign row discriminates at all, and the demo ledger has
exactly one

## A currency conversion reaching a reader

### `src` is in the key, so a pair and a date no longer identify a rate

Migration 031 widened `fx_rate`'s primary key to `(base, quote, rate_date, src)`. Two
providers may publish EUR/USD for the same Tuesday and neither is wrong, and on the
narrower key the second one was an `ON CONFLICT` update -- the table held one opinion and
the `src` column recorded whichever poll ran last.

**Today this buys nothing**, and that is worth saying rather than implying otherwise.
There is one FX provider and it publishes once per pair per TARGET working day, measured
and recorded in `ingest_poll.fx_through`. The original worry behind the change -- an
intraday provisional rate colliding with a final one -- was checked and is not real. It is
made now because the alternative is making it while somebody is trying to add a provider.

**Widening the key is the easy half.** The half that would have been a silent defect is
what the reads do with the ambiguity it opens. All three answered `DISTINCT ON (base,
quote)` ordered by `rate_date DESC` alone, so with two rows for one date Postgres returns
whichever it reaches first -- a wrong exchange rate on the figure section 6 calls the
single easiest thing to get wrong in a multi-currency portfolio, chosen by row order, with
nothing in any test able to see it. So the migration lands **with**
`domain/valuation.FX_SOURCES` and every read sorting by it. A migration without those is
the defect.

`rates_between` needed more than an `ORDER BY`. It builds a dict keyed by `(pair, day)`,
so two rows for one day leave whichever arrived **last** -- row order reached through a
data structure instead of a query, where it is harder to see. It takes `DISTINCT ON (base,
quote, rate_date)` so that this read and `on_date` cannot disagree about one Tuesday.

**A declared order rather than the freshest `as_of`.** Both look deterministic; only one
is deterministic in fact. Taking the newest fetch makes the answer depend on the order the
poller happened to run, so the same database yields a different period P&L depending on
which provider was polled last. A source **not** in the tuple sorts last rather than
raising -- an unrecognised writer is a row somebody added by hand, and losing to every
declared source is the conservative answer -- and `src` breaks the remaining tie so two
runs agree.

`FxConversion.src` travels for the reason `rate_date` does, one step on: with two possible
rates, "which rate did this figure use" stops being answerable from the pair and the date.
`None` for the identity, which is not a missing source -- no conversion happened.

The `ON CONFLICT` target moved with the key. Re-polling one source must still overwrite
that source, or the table grows a row per poll and the tie-break starts choosing between a
provider and itself.


`domain/valuation.FxConversion` carries the rate **and** its date, and
`FxTable.rate()` returns that object rather than a `Decimal` -- so the figure a
page shows is read off the conversion the arithmetic multiplied by, never looked
up a second time. The rule is `price_age_seconds`': a field added for a renderer
must be the value the backend already decided from. `rate_date` is **None for
the identity** and a caller must ask `is_identity` rather than testing `rate ==
1`, because a pegged pair can genuinely fix at 1.0000 and reclassifying that as
"no conversion" hides the one fact explaining a foreign-currency row.
`fx_rate`/`fx_rate_date` on `PositionRowOut` have **no defaults** on
`PositionValuation` for the reason Unit 12 learned: `_replace_weight` rebuilds
every field by hand and a default turns a forgotten one from a `TypeError` into
every weighted row silently reporting no conversion. And `on_date` walking back
over a weekend returns **Friday's** date, not the Saturday asked for --
invisible until the date travelled, and a page naming the Saturday would claim a
day nobody published on

## Where a price came from

`PricePoint` carries `source` (the tier, in descending immediacy) **and**
`provider` (the writer), and they are two fields because they are two facts --
adding `replay` to `PRICE_SOURCES` would make a closed set documented as
immediacy carry an origin instead. `services/market.price_points` must pass the
writer at **all three** tiers: only wiring the live one leaves the fallback
laundering a fixture into an unattributed price, and the fallback is what a
reader sees exactly when something has gone wrong. `data_quality.simulated`
lists the symbols, filled once by `value_positions` and passed through, never
recomputed in `services/` -- and the frontend reads that list rather than the
allowlist, so there is one producer. The defect it exists for: `compose.dev.yml`
defaults `STREAM_SOURCE=replay`, Redis stored `src` all along, and dropping it
at one line meant the whole board showed fixture prices as `price_source:
"live"`, `freshness: fresh`, seconds old -- measured wrong by 14 to 43 percent
against the live feed with no marker anywhere. It is a **correctness** defect
because it reaches `numeric_verify`: a tool result carrying fixture prices
stamped `as_of: now` is internally consistent, so verification passes it. That
check stops a model inventing figures and cannot see figures the data layer
invented, so the data layer has to say so itself. And a replay source marks its
ticks **at load**, not at emit: `once` mode keeps the recorded timestamps and
never reaches `_at`, so a capture from a live endpoint replayed in that mode
arrived under the real provider's name

## A surface that expands, or a rail that collapses

A panel's control belongs in **its own corner**, not in whichever cluster is
convenient: the nav rail's is the wordmark (`components/shell/BrandToggle`, top
left, above the rail), the Ask rail's is the icon in the top right, and neither
may sit inside the panel it hides or collapsing it takes its own way back with
it. Both are hidden below 1024, where neither rail can dock, because a control
that writes a cookie and changes nothing on screen asserts a panel that is not
there. Two toggles in one corner is what produced the report *the sidebar button
is still not on the left*. The control that grows a surface and the control that
shrinks it are **one component**, rendered in the same corner at both widths --
`components/shell/AskHeader` with a `mode`. `/chat` is the Ask panel expanded
and **not a page beside the board**, which `page-ask.md` states outright ('one
component, two widths'). Putting it in the left nav as a peer of the board put
the pair of controls that resize one panel on the opposite side of the screen
from it, under two unrelated names (`chat` and `board`), and the reported
symptom was that the expansion could not be undone. Both directions go through
`board.scopeHref`, so expanding under one account and collapsing returns to that
account -- losing the scope on the round trip would silently change what the
figures are about. A consequence worth keeping: with `/chat` out of the page
list there is exactly **one** page, so the rail renders no page links at all, on
the rule `ScopeSwitcher` already applies to itself -- a chooser with one option
lies about the shape of what is behind it. They land with `/holdings`

## Anything a reader can press

Its boundary is `--control-edge`, never `--border`. Two tokens because they are
two jobs and one value cannot serve both: measured against the page, `--border`
is **1.18:1** light and **1.34:1** dark, which is correct for a hairline between
table rows and invisible on a control -- WCAG 1.4.11 wants 3:1 for the boundary
of a user interface component. Every bordered button in the product had a border
nobody could see, and it surfaced as a usability report naming a consequence
rather than a cause: *after expanding the Ask panel there is no button to go
back*. There was one. Raising `--border` is the wrong fix -- it puts a heavy
line between every pair of rows -- so `frontend/tests/tokens.test.ts` computes
both ratios and fails if `--control-edge` drops below 3.0 **or** `--border`
rises above 2.0, in both modes. Section 5's `ghost` variant is for table row
actions only; using it for header chrome is what produced borderless controls in
the first place, and `secondary` is the brief's stated default. A `<Link>` that
acts as a control wears `buttonClass()` rather than hand-rolled classes, so
section 5's numbers have one home.

**Three things decide whether a control reads as one, and only the first is a
token.** `buttonClass()` composes a `SHARED` string, so an appended utility is a
**tie on specificity** and not an override: `buttonClass("secondary", "h-7 w-7
px-0")` rendered an empty box, because `SHARED` carries `px-3` and which of the
two wins is decided by the order Tailwind emits them -- 28px of button minus 24px
of padding left 4px for a glyph. The fix is not a heavier override, it is **not
declaring the property twice**, which is what `iconButtonClass` does. Second,
Tailwind v4's preflight has no `cursor` rule for a `<button>` where v3's did, so
half the controls pointed one way and half the other, which reads as some of them
being dead; the rule is in `@layer base` now. Third, the brief allows one
`primary` per view, and the defect behind that rule was worse than a wrong hue:
the entry point to every write this product has -- add a transaction, add an
instrument, open an account -- was three small underlined phrases in a panel
header, so a reader could not find where to change a holding. `Button.tsx`'s own
docstring already recorded that happening once

## Which provider answers, and for which trigger

Two layers. `llm/factory.TRIGGER_PROVIDERS` says who answers a *kind* of turn when
nothing is configured; `LLM_PROVIDER` and `LLM_MODEL` override it for every kind.
`resolve(trigger, settings)` is the whole precedence, and it is pure so the decision
is assertable with no credential and no socket -- the property `models_for` was split
out for.

**The key set must equal `budget.PRESETS`'.** That is the check this row exists for:
`agent_run.trigger` has a CHECK for exactly three values, both tables are total over
it by construction, and a new trigger needs a budget *and* a provider. Neither table
can see the other, so a trigger added to one is exactly the drift section 8 catches.
`tests/unit/test_llm_factory.py` asserts the set equality rather than two lengths,
because a trigger present in both and misspelled in one is the failure.

**There is a third table, and it is a migration.** `agent_run.trigger`'s CHECK is
the one that has to be widened in SQL, and Unit 28 is where that first happened --
four values now, `alert_enrich` beside the original three. Of the three
disagreements possible, only one is loud: a trigger missing from `PRESETS` raises
`KeyError` before the run opens, a trigger missing from `TRIGGER_PROVIDERS` raises
`ValueError` before any socket, and a trigger missing from the **CHECK** fails at
`begin_run` -- after the client is built, inside the handler, as an integrity
error that names a constraint rather than a table of triggers. So all three move
together, and the migration is the one to write first.

Also worth stating because it looked like a free choice: `alert_enrich` takes
**gemini**, and the measurement above is the whole argument. Its budget is
15,000ms and DeepSeek averaged 115s on a real turn, so the better reasoner cannot
finish inside this trigger's window even once. Because the paragraph is
omissible, that failure would have been silent -- a feature that never worked and
never complained. Measured: 3,935ms and $0.007068 on gemini-3.5-flash for a
forty-word paragraph.

`eval` maps to `None`, which is an answer and not a gap: an evaluation whose model
can move is not comparable with the run it is measured against, the same reason
`PRESETS["eval"]` carries `max_compactions=0`. It names its provider or it is
refused, naming the variable.

**A trigger's chain head has to answer inside that trigger's own `max_wall_ms`**,
which the loop has enforced *mid-request* since Unit 24 -- so a slow head does not
answer late, it ends every turn `budget_exceeded`. This is why the head of a chain is
not a free choice and why `gemini.DEFAULT_MODELS` is ordered by what can finish
rather than by capability: `gemini-3.7-flash` measured 43.74s against chat's 45,000
and sits last, reached only when both faster models return 429 or 5xx, where a slow
answer beats none. The fallback chain does not solve this on its own -- it triggers on
429 and 5xx, and a slow success is neither.

### A smoke test measures the connection, not the turn

Unit 24 set a single global default from `"Say hi"` with the tool block attached:
`gemini-3.7-flash` 43.74s (45.05 / 45.65 / 61.90 on repeats), `gemini-3.5-flash`
1.13s, `gemini-3.5-flash-lite` 0.66s, `deepseek-v4-flash` 0.94s. On that evidence
DeepSeek was the fastest thing available and became the default.

One real three-tool risk question inverted it:

| | wall | output tokens | inside chat's 45s / its ceiling |
|---|---|---|---|
| `deepseek-v4-flash` | 115.0s | 16,824 | no |
| `gemini-3.5-flash` | 8.9s and 21.9s | 1,565-3,825 | yes, and verification passes |

Not verbosity -- the answers are 2.6-3.6k characters either way. One DeepSeek round
spent 8,285 output tokens to produce 3,641 characters, so about seven eighths of its
output budget is reasoning content, which counts against `max_tokens` and the wall
clock and which the client discards between rounds. A smoke test cannot see that,
because a one-word answer needs no reasoning. **The measurement that settles a
provider question has to be a turn.**

That is also why `MAX_OUTPUT_TOKENS` is per client and DeepSeek's is 16,384 against
Gemini's 4,096: the ceiling has to hold a round's thinking as well as its answer, and
at 4,096 every such round truncated. Since Unit 24 a truncated round correctly ends
the turn `budget_exceeded`, so that failed loudly rather than silently -- which is the
only reason the `report` row could be added in the same unit as the ceiling.

### The four places, and the one that stopped repeating itself

`llm/factory.TRIGGER_PROVIDERS` is the default. `settings.llm_provider`,
`.env.example` and `compose.dev.yml` are overrides, and all three now default to
**empty** rather than naming a provider. Repeating a name is how they drifted apart
before: three copies of one decision, and a measurement that invalidated it had to
find all three.

The compose entry is interpolated -- `${LLM_PROVIDER:-}` -- and the empty default is
safe there for a non-obvious reason. An `environment:` key does take precedence over
`env_file`, so a literal empty value would blank out a provider chosen in `.env`; but
compose interpolation reads `.env` first, so a value set there survives and the shell
still wins over both.

Adding a provider does not change this row -- see "Adding an LLM provider" -- but
pointing a *trigger* at one does, and the question to ask is whether its chain head
can finish that trigger's turn. Neither of the two configured today is safe for real
data, for the reasons under the product boundaries, and nothing here changes that:
both remain development and demo surfaces.

## A holdings column allowance, or either rail's width

`frontend/lib/table-widths.ts`, and `frontend/tests/table-widths.test.ts` must
pass. The allowances are `ch` values summed against a measured symbol-column
floor, and the two tier thresholds **are** those sums -- the container query in
`app/globals.css` carries the same figure and the test fails if they drift. This
row exists because the defect it prevents had no owner: seven allowances grew by
2ch each, their total crossed the container, `table-fixed` gave the one
undeclared column zero width, and its content painted over the column beside it,
with nothing anywhere computing the sum and 67 passing tests silent. Set a new
allowance from `scripts/measure_layout.py --fit "<selector>" --nowrap` in
**both** locales rather than by adjusting the old number -- the symbol column is
narrower in Chinese, so the wider locale is a per-column answer. Changing either
rail's width changes the container and therefore which tier a viewport lands in,
which is why the rails are named here too.

**Measure the widest state, not the state the market happens to be in.** The floor
is a function of whichever label in the cell is longest, and the symbol cell holds
symbol + exchange + a freshness chip whose English label is one of five widths --
`stale` (5), `simulated` (9), `live tick` (9), `settled close` (13) and
`last minute bar` (15). It was set from `simulated`. Re-measured with a settled
market it is **132px = 15.71ch in `en`** against `SYMBOL_MIN_CH = 14`, so the chip
overlaps the numeric cells beside it and overflows with `overflow-x: visible` and
nothing to scroll, at 1023, 1024 and 1100. In `zh` the same cell measures 112px =
13.33ch and there is no overlap at any width: the defect is English-only, which is
exactly why the instruction above says both locales.

That also explains a measurement that was *correct and useless*: a later unit
measured the same band as clean because the market was live and the chip read
`live tick`. It measured one state rather than the layout -- the same shape as
verifying a poller through the backfill script's path.

**And do not treat a floor as the fix, because two defects share these symptoms.**
Raising the floor to 16ch was tried once and reverted for causing a scroll at
1100px, which read as the floor being too generous. It was not. Between 1024 and
roughly 1180 the Ask rail is docked, the content container is 608-684px, and the
shed tier needs `(10 + 15 + 10 + 15 + 21 + 14) * 8.4 = 714px` -- so the table is
30-106px too wide for its container **at any floor value**, and the `min-width`
that was supposed to turn that into a scrollbar is not producing one. The floor and
the tier are independent, and a change to one must be measured without assuming the
other is sound.

**The rail's width is now a reader's choice, and the arithmetic that relates it to the
container is `frontend/lib/rail-width.ts`.** It used to be a literal inside
`tests/table-widths.test.ts` -- `1280 - 132 - 320 - 32 - 26` -- and it went stale the day
the rail widened from 320 to 420 for a reader who reported the panel as too small. The
test kept passing, because subtracting the smaller rail makes the bound **looser**: it
asserted the shed tier fits in 770px when the real container was 670px and the table's
own `min-width` is 731px. An error in the safe direction is the one a green run cannot
tell you about, and this is the second time this constant has drifted -- its docstring
already records the nav rail being modelled at 38px when the docked width is 132.

So the figures live beside the default width, and the test derives the container by
calling `contentWidthAt` rather than restating the subtraction. Confirmed against the
browser rather than reasoned about: `measure_layout.py --widths 1280,1440` reports
`main=728 aside=420`, `table 731px in 670px`, and an 830px container at 1440, which are
the two values the function returns.

**What the bound now says is that the table scrolls, not that it never does.** Clamping
the rail so the shed tier always fits would cap it near 359px at 1280 and undo the
widening, so the trade is taken explicitly: `SHED_TIER_FITS_FROM_PX` is 1341 -- measured
at 1340 as `731px in 730px` and at 1341 as `731px in 731px` -- and below it the container
scrolls. `table-widths.ts`'s `min-width` is what makes that a scrollbar rather than a
collapsed column, which is the safety net working rather than the absence of a cost. A
maximum is derived from the full tier at 1920 rather than picked, and the minimum is
**declared**: 320 is the width already measured as unusable, and a bound is where the
known-bad boundary goes.

Three sentences elsewhere quoted the old container figures -- `app/globals.css`,
`AppShell` and `PnlScope`, all saying "794px at a docked 1280", all marked *measured*.
One of them was also carrying an argument the numbers contradicted: `PnlScope` says
eleven 32px segments want 770px and therefore cannot be a segmented control, against a
container it called 794px, where they fit. At the real 670px the argument is sound. A
figure copied into prose has no gate, and this is what that costs.

**And the tool has a blind spot that no amount of re-measuring closes.**
`measure_layout.py`'s overlap check **excludes absolutely positioned elements**, on
the stated reasoning that overlap is what `position` exists for. Every tick label on
every chart here is absolutely positioned, so it reported a clean page at every width
in **both** locales while a date label sat on top of the chat rail; a person looking
at the screen found it. A clean `--fit` run is therefore evidence about the columns it
measured and about nothing that is positioned, so a layout change that touches a chart
has to be looked at

## Hiding a table column

Never `display: none` on the cell. A cell removed from its row does not leave a
gap: every later cell shifts one column left, which puts each figure under the
previous heading -- plausible, mis-labelled, and much harder to notice than a
collision. Take the `<col>`'s width to zero and hide the cell's *content*; the
width is what `table-fixed` actually reclaims, and hiding content alone leaves
the colgroup still holding the space

## A report field a page renders

Three seams, and each one compiles perfectly while rendering nothing.

**The reason sets are mirrored, not derived.** `frontend/lib/reports-view.ts`
restates `services/report.FACT_UNAVAILABLE_KINDS` and `REPORT_UNAVAILABLE_KINDS` by
hand. That is not laziness: `api-types.ts` is generated from `openapi.json`, where
a `Figure` is `string | Unavailable` and `Unavailable.reason` is a bare `string`, so
the tuple's membership is a Python constant that does not survive the schema.
`frontend/tests/reports-view.test.ts` pins both against **both** message catalogues,
which is the only thing standing between a new token and a blank cell.

They stay two sets for Unit 23's reason. A facts token means the report is fine and
one section of it is thin; `unknown_report` means there is nothing to open. Merging
them would let the page say "not implemented in this build" where the honest answer
is that the document does not exist.

**`figureFormat` decides ratio against amount, because nothing in the type does.**
Both are decimal strings on the wire. A ratio through `fmtMoney` reads `0.08 USD` --
a very small amount of money rather than an 8.48% return -- and there is no type
error, no failing test and nothing visually alarming about it. So the decision is a
value with a test rather than a `fmtPct` chosen inline in each of three components.

**Ask `isRefusal`, never `"available" in x`.** `Unavailable` is
`{available: false, reason}` and `AlertsFired` is `{available: true, fired, ...}`,
so a presence check is true of both -- and an alerts section that fired three times
reads as withheld, with a `reason` of `undefined` that then renders through the
unknown-token fallback. Caught by a test on the first run, and it is the same
sentinel rule this project has now paid for three times: once in Python where
`NO_SEQ = -1` was compared arithmetically, once in the Lua that Redis runs, and once
here. A marker needs an explicit branch at every comparison site, and "the key
exists" is not the comparison.

Two smaller things a change here has to keep:

- **Withheld figures are grouped by cause, not repeated per field.** A real report
  withholds eleven figures for six reasons; five risk metrics share
  `metric_not_computed` and three unrelated fields share `not_implemented`. Listed
  flat, the page says the same sentence five times and hides that they are one
  thing to fix. `withheldByReason` also walks `prev_period`'s **own** fields when
  that block is present -- found by rendering a real report, where a previous
  period's uncomputed HHI showed `unavailable` with the reason nowhere on the page.
- **Only three figures on the page are signed.** `total`, `realized` and
  `unrealized_change` are directions of money; dividends and fees are magnitudes
  with a fixed sign by definition, and `+0.00 USD` on a period with neither asserts
  a direction on a zero. Colour encodes the direction of money and nothing else, so
  widening the signed set is widening what colour means.

- **`focusState` is three answers and not a boolean.** A document written before
  facts 1.2.0 has no `preferences` key at all; one frozen with no attributable focus
  has the key and applied nothing. Rendering both the same way would claim a decision
  that was never taken for the older document, so the absent case renders nothing.
  And `focus_applied` is read off the wire, never recomputed from the snapshot's
  `source`: which tiers count as the reader's own is `domain/preferences`' decision,
  and a page that re-derives it is the second classifier that can disagree with the
  prompt -- Unit 30b's rule for `attributable`, one page over.

## A rendering decision inside a component

Move it to a pure function in `frontend/lib/` with a test before adding a second
consumer. Three instances so far, each found by rendering rather than by
testing: the `missing`-versus-`unavailable` collapse that shipped as three lines
of JSX (`board.pnlCell`), the sort test that passed with the grouping disabled,
and `signClass` -- which a second layout reproduced from memory and got
backwards, putting every P&L figure in `--fg-stale` so a fresh gain and a stale
loss looked identical (`board.pnlTone`). `vitest.config.ts` refuses DOM testing
on purpose, so a decision in JSX is a decision with no possible test, and
`scripts/measure_layout.py` sees geometry and cannot see this class at all

## A holdings view parameter, or a new filter

`frontend/lib/holdings-view.ts`, and `frontend/tests/holdings-view.test.ts` must
pass. The sort and the freshness filter live in the URL rather than in a
component, because the ordering rule was a `useState` that no test could reach
-- `vitest.config.ts` is node-only, so a decision in JSX is a decision with no
possible test. Two specifics: only non-default values are written, so a default
view has a bare URL and the test asserts that boring half; and a filter
predicate must ask `board.rowState` rather than the wire's `freshness`, or the
no-FX row -- current price, no figure -- drops out of `needs attention`, which
is the filter that exists to explain a withheld total

## A page the nav rail lists

`components/shell/NavRail.PAGES` is the one list, and `ActivePage` is derived
from it, so a page cannot be linked without being markable or marked without
being linked. The rail carried **no** links while there was one page, on the
rule that a chooser with one option lies about the shape of what is behind it,
and `/chat` is deliberately not in the list -- it is the Ask panel expanded, per
`page-ask.md`, and listing it once is what left the expansion with no visible
way back. A link must carry the scope through `scopeHref`, or moving between two
pages silently changes what the figures are about

## A row that navigates somewhere

Only if the destination exists. A link to a route that is not built is worse
than no link, because a reader cannot tell a missing page from a broken one --
and a single tab stop whose activation does nothing is the same lie for a screen
reader. `page-holdings.md`'s row navigation and its accessible-name rule
therefore land with `/holdings/[symbol]`, not before

## What counts as `stale`

One field, two producers. `data_quality.stale` is filled by `get_quotes` for
every price that is not `fresh` and by `value_positions` for the same set -- and
it listed only the `STALE` state until the board rendered a price aged past an
hour, so a portfolio holding one reported `stale: []` while a quote for the same
instrument listed it. `services/market.Quote.stale` is the definition to match:
`freshness in (STALE, UNAVAILABLE)`. Fourth instance of the shape the row above
describes

## The SSE event vocabulary

`Progress.kind` is the loop's own; `api/v1/chat._progress_json` maps it and the
BFF renders it. Adding a kind is additive, renaming one is a break for every
client, and no kind may carry a tool result

## `agent_run.outcome` values

`services/chat._status`, which decides whether a run reads as answered,
withheld, failed or still running. A new outcome that is not `completed` reads
as `failed` by default, which is right for a stop and wrong for anything else.

**The vocabulary stayed at six, and Unit 54's empty turn is why that was a
decision.** A 200 asking for no tool and carrying no content is a model that has
neither answered nor asked for anything, and the answering branch called it
`completed`: 537 output tokens, empty content, no `message` row -- a turn that said
nothing, recorded as a turn that answered briefly. It survived because **verification
passes on an empty string**: no number is unsourced and no phrase is directional,
which is exactly what a clean answer looks like, so the one check standing there
agreed. The resolution is `model_error` with a `reason` and **not** a seventh value,
for the reason a provider-truncated response is `budget_exceeded`: the question a
reader has is "did the model fail to answer", `reason` says which way, and a seventh
member is a migration on this column's CHECK that buys no new answer. What has to
stay apart is the two ways to reach no prose -- verification took it away, or there
never was any -- and only the first is a withholding

## A price source

`domain/types.PRICE_SOURCES`, and how `domain/staleness.freshness` judges it. A
tick's age in seconds is the right question and a settled close's is not: judged
on the seconds table, yesterday's close is 24 hours old and every equity row
would be refused whenever the market is shut. `daily_close` therefore has a
**day** rule -- `staleness.close_within_window`, which is where that comparison
lives because `freshness` and `services/market.price_points` both ask it and
only one of them has an exchange to hand -- reads `stale` and never `fresh`, and
is valued under `for_display` while `for_alerting` still excludes it -- one
price, opposite outcomes, and nothing special-cases the source to get that.
`services/market.price_points` orders the tiers by which answer is *better*, not
by tier number: an aged `minute_bar` is demoted below a close, because taking it
would refuse a row the close would have valued. Reason strings go through
`age_phrase` and `too_old_phrase`, so a page and a tool result cannot describe
one price differently, and the frontend's `staleLabelKey` needs a label for it

## A display tier, or a `freshness` state

`frontend/lib/board.rowState`, and the three functions that read it --
`rowIsGreyed`, `pnlCell`, `asOfKind`. Four `freshness` states plus one
orthogonal refusal make **five** renderings: a row can be `fresh` with no
`market_value` (a price in a currency with no FX rate), which has no state of
its own and does have its own token. Every one of those decisions is a pure
function in `board.ts` rather than a branch in the component, and that is not
tidiness -- the `missing`-versus-`unavailable` collapse the brief forbids by
name shipped as three lines of JSX that no test could see, and only rendering
the page found it. The greying belongs to the whole `<tr>`, because everything
in the row derives from that one price, and it is a **separate question** from
whether the figures exist: a `no_fx_rate` row whose price arrived a second ago
must not be greyed for an age it does not have

## A colour that identifies rather than valuing

`--fg-up` and `--fg-down` mean gain and loss and may mean nothing else. Every
other hue is available for **identity**, and only from `frontend/styles/tokens.css`'s
`--cat-1..8` -- eight slots, both modes, bridged to Tailwind as `--color-cat-N` so
`bg-cat-N` resolves. `frontend/tests/tokens.test.ts` pins three things about them:
there are exactly `board.ALLOCATION_SLOTS` of them, every one is aliased in the
`@theme inline` block, and none of them equals either money-direction hue in
either mode. That last one is the rule itself, as a test.

The palette is validated rather than picked -- lightness band, chroma floor,
colour-vision separation, normal-vision separation, contrast against each mode's
own surface. Two light-mode slots fall under 3:1, which obliges visible labels;
the legend beside the bar is that relief and it is not optional.

**Eight is a measurement.** Excluding red and green, no eight hues clear those
floors across all pairs -- and no eight-hue palette does, including one that keeps
red and green. A stacked composition bar is read on *adjacent* pairs, which these
eight clear in both modes. So the ninth category is never a generated hue:
`board.allocation` folds everything past the eighth **by share** into one `other`
slice in `--fg-subtle`, carrying the tail's summed share and how many holdings it
stands for. Three things that fold has to keep: the sum goes through
`money.sumAmounts`, because arithmetic on decimal strings lives in that one file;
the tail keeps its share, or the bar silently stops summing to the whole; and the
fold happens after the sort, or which holdings get a colour depends on the order
the wire happened to use.

What this replaced is worth recording, because it was not merely ugly. Three
neutral inks cycled over thirteen holdings put one ink on four legend entries, so
the swatch asserted a mapping that was not injective. A legend that cannot
identify is a stronger defect than a legend that is hard to read

## An `as_of` that stands for many prices

`PortfolioOut.as_of` is the **oldest** contributing price and must stay that:
`domain/valuation.py` refuses the maximum by name, because an answer is exactly
as current as its weakest input and one live quote must not vouch for four
settled closes. Nothing on the page may show a newer instant *as* the envelope.

What changes is what sits beside it. A settled close is never `fresh`, so from
the US close until the next open a portfolio holding crypto and equities is
marked from a live tick and yesterday's close at once, and a bare timestamp
reads as broken while being exactly right. `frontend/lib/board.asOfMix` decides
whether the envelope stands alone, and `components/board/AsOfEnvelope` is the
one renderer -- one component on two pages, because `/` and `/holdings` read the
same endpoint and therefore make the same statement.

Five rules, and each is a way of getting it wrong:

- **The contributing set mirrors `valuation.py`'s**: a `price_as_of` counts only
  where `market_value` is not null. Filtering on anything else describes a
  different set from the one that produced the number in the header.
- **Mixed is decided by `asOfKind`, not by distance.** Two live ticks ten
  seconds apart are one kind of answer. Asking whether the timestamps differ
  puts the second line on the screen permanently, which is the same as not
  having it.
- **The oldest is never recomputed.** The header renders `portfolio.as_of`, one
  producer. But the two reductions can disagree, and the symptom is a header
  naming an instant absent from the set the second line counts -- so they are
  compared and a mismatch falls back to saying nothing. A fixture test cannot
  fire in production; that branch can.
- **A timestamp that is not plainly UTC buys silence**, the same trade
  `timeOfDayUtc` makes: the guess would be published as the newest price held.
- **This count and `CoverageBanner`'s are different questions.** One counts
  priced holdings, the other unpriced ones; both appear on one screen and they
  must not be reconciled. See `coverage` anywhere, which is the same collision
  one level down.

Not `/alerts`, which renders the same envelope from `get_quotes`: `AlertRowOut`
carries no `price_as_of`, `freshness` or `price_source`, so the mix is not
derivable there without a backend field. And not the holding detail page, where
one row's price is not an envelope at all -- it renders that row's own moment
through `priceAsOfLabel`, under its own key, because `board.as_of` means the
portfolio's envelope everywhere else and a **date** is what a settled close
deserves

## Facts schema

Bump `facts_version`; assertion paths in evaluations; report rendering. Adding
an optional field is minor; changing semantics or removing a field is major, and
only a major break invalidates A/B comparability

## `txn.kind`, or a folding rule

`domain/ledger.FOLDABLE_KINDS` **and `FOLD_EFFECTS`**, which are one decision
with two consumers: `fold_effect` names what the fold does with a row and
`_refuse_unfoldable` reads it, so a wire field saying a row folds cannot
disagree with a fold that raises on it. Six of the seven kinds have a rule and
`fee` **raises**; adding a value to the CHECK without adding a rule turns every
portfolio read for a user who has one into an error, which is deliberate --
silently skipping it would understate a holding. Two things not to collapse:
**two independent causes** stop the fold and need two tokens (`no_rule` is
undecided, `unmatched_reversal` is a rule that must not be applied -- one needs
work, the other needs somebody to find a row), and the **reversal test comes
first**, because a correction to a purchase is itself a `buy` and asking the kind
first reports "adds to the position" for a row the fold refuses. `income_only` is
its own member because a dividend's `quantity` is not a position delta. A new
effect needs copy in both catalogues, or `foldEffectKey` falls back to a sentence
nobody wrote -- and it needs a decision about
`frontend/lib/holding-view.REVERSIBLE_EFFECTS`, which is what draws the correction
button at all.

### The widening is five literals in one edit, and Unit 44 walked into two of them

`transfer_in` and `transfer_out` gained rules in Unit 44 and the interesting part is
not the arithmetic -- it is how many places had to move together, each of which fails
differently when it does not.

**`_apply`'s fallthrough was `_dividend`.** Widening `FOLDABLE_KINDS` and
`_EFFECT_BY_KIND` without adding a branch there folded the new kind as **income**:
`realized_pnl` moving, the position not, and no exception anywhere. Measured rather
than reasoned about -- a ten-share ledger with one `transfer_in` reported 1198 of
realized P&L and a quantity of ten. It raises now, and a test pins
`set(_EFFECT_BY_KIND) == FOLDABLE_KINDS`, because those two literals had nothing
holding them together.

**`REVERSIBLE_KINDS` is an alias**, so the same statement that widened the fold made
a transfer correctable. `mirror_of` checked `target.kind not in REVERSIBLE_KINDS` and
then did `_MIRROR_KIND[target.kind]`, so the guard would have passed and the lookup
raised `KeyError` -- a 500 on a route where every other branch is a 200 with a token.
The guard reads `_MIRROR_KIND` now, which cannot drift from the table that has to
answer.

**A kind whose price `need_px` does not cover.** The CHECK requires a price only for
`buy` and `sell`, so the schema will take a priceless transfer. `check_entry` demands
one at the form, and **both** fold rules call `_price_of` -- including
`transfer_out`, which does not use the value. That call looks like dead code and is
the only thing standing between a hand-written row and `performance._flow_of`
reporting a several-thousand withdrawal as a withdrawal of one commission.

**`stops_the_fold` stays at two members.** `reduces_without_realizing` is a
*successful* fold whose whole content is that a column did not move, which reads like
an omission. On the stopping side it would take the portfolio down over a custody
change.

**`_flow_of` needed no branch and `_FLOW_KINDS` did.** `sign_in` and `sign_out` give
the transfers opposite signs, so the existing `quantity * price + fee` already reports
one as capital entering and the other as capital withdrawn -- which is exactly what a
time-weighted return neutralises. Adding a branch would have been a second copy of
arithmetic that was already right.

### What the transfers do *not* change, and the line that is the unit

`transfer_out` differs from `sell` in exactly one column: it books **no realized
result**. Changing brokers is not a disposal, so folding it as a sale manufactures a
gain or a loss out of a custody change -- the same failure class as folding a
correction as a sale, and the reason it has its own effect rather than sharing
`reduces_position`. `transfer_in` shares `increases_position` with `buy` on purpose:
the sentence is accurate for both and the `kind` column beside it is what says an
arrival is not a purchase.

`price` now means four different things across six kinds -- a trade price, a
dividend's cash per share, an incoming cost basis, and an outgoing market value. Only
`buy` and `sell` mean it literally. `frontend/lib/txn-form.priceLabelKey` naming each
one is the whole of the defence, and the failure it prevents has no symptom: typing
today's price into the incoming box is arithmetically fine and silently zeroes out
every gain the position has ever made

## `coverage` anywhere

Two names, two meanings, and they must not be merged. `data_quality.coverage` is
a count string (`"2/5"`) and the frontend compares it as a string on purpose;
`coverage_by_cost` is a cost-weighted ratio serialized as a string. An unpriced
position that is 1% of the money and one that is 70% read identically on the
count. The board's banner derives which rows it is about by filtering
`positions[]`, never by parsing the count -- that would put a number parse
outside `lib/money.ts`. And `coverage_by_cost` is **null** when a holding's cost
basis cannot be stated in the base currency: such a position is missing from
`total_cost`, so the ratio came back as exactly 1 -- full coverage, quoted in a
banner naming the position it does not cover. The board therefore needs two
banner sentences, because the other one's grammar promises a figure

## An instrument in a currency nobody held before

Four things. `daily_fx` starts doing work, because it reads `active_currencies`
over every active instrument rather than an alias list; a contract test that
asserted the shipped set was all-USD has to make that state instead of assuming
it. `coverage_by_cost` goes null until the first rate lands, which on a fresh
clone is up to a day. `total_cost` leaves an unconvertible position out, so it
is a partial sum in a field documented as always answerable, and
`total_realized` / `total_fees` are summed **unconverted** -- exact only while
one currency is in play, and the fix needs each transaction's own rate, which is
`get_period_pnl`'s. The demo ledger's EUR row therefore carries no fee and no
sell

## A preference reaching a prompt

Block 02 section 8 states the failure in one sentence, and it is the reason this
whole area exists: an agent that says "given your moderate risk tolerance" to
somebody who never said any such thing has hallucinated, and **the hallucination
came out of the database rather than out of the model.**

`moderate` has to exist -- downstream code must always find an active value, which
is the entire reason `DEFAULTS` is there. It must never be quotable back as the
user's own. Three things keep those apart and a change has to keep all three.

**The classification is `domain/` and the wording is `agent/`.** Which of five
tiers a row is in is a decision about evidence, made over a closed set, and it
belongs where a test can assert it -- `domain/preferences.tier_of`, with
`ATTRIBUTABLE` as the judgement. What to *say* about a tier is prompt copy, and
prompt copy moving is a `prompt_version` bump. Merging them would make a reworded
sentence indistinguishable from a changed rule.

**`_TIER_PHRASE`'s key set must equal `TIERS`.** A tier with no phrase renders as
nothing, which on `DEFAULT_UNSEEN` means silently dropping the warning that is the
whole point of it. Same rule as `services/report._REASON_TEXT`, and the same test.

**`proposed` is not a sixth tier.** Block 02's table has six rows and calls itself
five; the sixth is `chat + proposed -> does not enter the prompt at all`, which is
an exclusion rather than a rendering. It lives in
`store/preferences.active_for`'s `WHERE` clause, and `tier_of` **raises** if it is
ever handed one. The two assert each other: a row the query cannot return is a row
no renderer can mishandle, and the raise turns future drift into a loud failure
rather than an unconfirmed guess the agent believes.

Two smaller things:

- **`DEFAULT_SEEN` is outside `ATTRIBUTABLE`**, and that is the line most likely to
  be argued with. Opening `/settings`, seeing `moderate` and changing nothing is not
  telling us anything -- silence is not assent, and "did not object" is exactly the
  gap an agent would paper over into "chose". It may be called a default the user
  has seen; it may not be called their preference.
- **The warning is appended once, and only when it applies.** Five unseen defaults
  is otherwise five copies of one instruction inside a 1500-token budget, and
  `agent/context.py`'s own argument is that an unnecessary instruction is not
  neutral -- it is a conflict the model has to adjudicate before starting.

**Two channels since Unit 30c, and the copy is per channel.** Wiring the block into
the report pipeline needed no new renderer -- `ThreadContext.preferences` already
existed and `build_context` already assembled segment [5] -- but both of its
sentences named a channel a report does not have. The header promised the snapshot
held until "the next conversation"; the warning ended "invite them to set it", which
on this channel means pointing at a settings page one paragraph after the report
prompt forbids naming a screen. `CHANNELS` and `_CHANNEL_COPY` are the fix, chat's strings
are the **byte-identical default** because segment [5] sits inside the cached prefix,
and this is the third instance of the pattern after `verify_within.source_name` and
`TurnContext.repair_instruction`.

**A number reaches the prompt with its unit, and the unit is code rather than
copy.** `agent/context._KEY_UNIT` renders `risk_tolerance` as `N%`, because a bare 20
in a snapshot could be a percentage, a horizon in years or a rank, and the model would
have to guess. That line is also what `verification.stated_from` reads, so the
rendered value and the whitelist come off one frozen snapshot rather than two reads.
Six contract tests assert against the rendered `risk_tolerance: N%` now, and two of
them used to do `str(before) in system` against a JSON prompt full of dates and
prices -- a substring test that answers about one of those rather than about the
preference.

**A report has no `conversation` row, so the freeze lives in `facts`.** The snapshot
goes into the frozen document and the narrative reads it back from there. Two reasons
and both are about comparison: `delivered_narrative_id` is the control in every A/B
comparison, so regenerating a summary must change the prompt and nothing else; and
the freeze and the narrative job are minutes apart, so a live read lets the figures
and the prose disagree about which reading the report was written for.

## A preference a model proposes

**The marker had to enter the verifier's own grammar, and that is the load-bearing
half of this row.** `numeric_verify._ANNOTATION_RE` is the only definition of what a
marker *is*, and it knew three kinds. A `[pref:...]` marker was therefore not a marker
at all: it survived `split_annotations`, which means `services/chat.display_text`
would have printed it to the reader, and `extract_numbers` ran over text that still
contained it -- so the digits inside the user's own quoted sentence became claims and
were checked against the tool transcript. *"I never want more than 20 percent in
tech"* fails a correct answer on a `20` the model was quoting, and the log cannot tell
that from a hallucination. `verify_within`'s "any annotation" refusal missed it too,
because that branch reads parsed annotations rather than unknown bracketed tokens.

Two asymmetric consequences follow, and they are not the same decision made twice:

- **Excluded from `_attach`.** A preference marker is not a number's provenance.
  Binding it to whatever figure it happens to follow would count that figure as
  annotated, and `numbers_annotated` is the input to L2 and L3 -- so an unsourced
  number would score as sourced, which is the quiet direction of that failure.
- **Not excluded from `verify_within`.** That path is the report and the alert mail,
  where every marker is forbidden. A `[pref:]` arriving there is a real failure and
  should read as one.

**The prompt rule's enforcing counterpart is the quote, and it is L1's shape.**
`store/conversations.user_message_quoting` requires the quote to appear **verbatim
inside a `user` message of that conversation**, or the whole marker is discarded. A
sentence the user never wrote is a fabricated quote, and the card built on one asks
somebody to confirm words that were put in their mouth. `role = 'user'` is half of it:
quoting its own summary back would let a turn manufacture its own evidence. It is also
where `evidence_message_id` comes from, so the grounding is not a check beside the
insert -- it is what makes the insert satisfy `evidence_required` at all.

**The quote grounds the sentence, and until Unit 57 nothing grounded the operand.**
With three words it barely mattered: a value outside `VALUE_CHOICES` was refused by
the vocabulary anyway. With a percent it is a real sentence beside an invented number
-- a fabricated figure carrying a genuine receipt, which is worse than an obvious lie
because the receipt checks out. `value_not_quoted` closes it for number-kind keys and
`_quotes_number` bounds the match by digits on **both** sides, so a proposal of 2 is
not satisfied by the 2 in "25%". It is the eighth member of `PROPOSAL_REFUSALS`, and
the split holds: the grammar owns the body, `numeric_verify` owns the marker's outer
shape.

**Three closed sets, three owners, and none of them is `WRITE_OUTCOMES`.** Grammar
refusals live in `domain/pref_annotation` (the marker could not be read, and nobody is
asked to repair it). `PROPOSAL_OUTCOMES` lives beside the statement that answers them
(the marker was read and no row was written). `DECISION_OUTCOMES` is a card's answer.
`WRITE_OUTCOMES` is the form's, and extending it would put "the model wrote nonsense"
and "you already have this" in one vocabulary that one renderer has to translate.

**`no_change` is not tidiness and it is not `unchanged`.** It compares the merged
value *and* whether the active row is already attributable, which is Unit 30c's
finding arriving on the other channel: a `default` row holding the same value is a
different claim, because adopting it moves the preference into a tier the assistant
may cite. And it is the loop-breaker -- accepting a proposal writes no `rejected_at`,
so the thirty-day cooldown never arms for one, and without this branch a model that
keeps hearing the same sentence proposes it on every turn for ever.

**`stale` is decided on the id, never on `created_at`.** Accepting supersedes whatever
is active, and a card may be weeks old, so a form write made in between must not be
rolled back by a button. `now()` in Postgres is the *transaction's* start time, so two
rows written inside one transaction carry the same timestamp and the comparison cannot
separate them -- which is the ordinary shape of a contract test, and is how this was
found. `bigserial` orders the two writes whatever clock they share.

**A proposal is recorded only from a published answer, and only inside the turn's own
transaction.** Prose that verification withheld was never read, so a preference taken
from it would rest on a sentence nobody saw; and the proposal and the message it cites
as evidence have to commit together, which is the argument the alert write and its
outbox row are one transaction for. The cost is real and is worth stating: an
unrelated L3 failure discards the preference silently.

**Everything on this path is best effort at the driver.** The turn has already
answered. A refusal costs a thing we did not learn, and the system was already in that
state -- so it is logged and never raised, which is `enrich_alert_narrative`'s policy
one layer down.

**The per-conversation cap is inert in this build** and is implemented anyway.
`api/v1/chat.py` opens a thread per request and hard-codes `seq=2`, so one conversation
is one turn and `UNIQUE ... WHERE status='proposed'` already covers what section 3.2's
second cap describes. Its test has to hand-build two messages in one conversation,
which production never produces -- so read that test as proving the statement, not the
behaviour. Today's real limiters are the cooldown and that index.

**Expiry has a branch section 3.3 does not, and the reason is the index.** Section 3.3
expires a proposal seen and left unjudged for thirty days. But the partial unique index
holds the `pref_key` whether or not the card was ever rendered, and an unseen proposal
has no clock at all -- so a reader who never opens `/settings` and never reads a report
is never asked about that key again. That is the failure section 3.3 was written to
prevent, reached through the other door. Ninety days on `created_at` closes it; the
override is recorded in Block 07 section 4 with the original line kept.

## A preference a person can write

**`unchanged` compares the value and the channel, not the value alone.** Unit 30c
found the cost of the narrower rule by running it: `DEFAULTS["report_focus"]` is
`"risk"`, so a reader choosing risk from the form submitted the value already sitting
on a `default` row, got `unchanged`, and left the tier reading as a system fallback.
The one preference nobody could express was agreement with the default -- and since
only an attributable tier shapes a report, that made the whole of section 3.5
unreachable for the value most readers would pick. Adopting a default moves `source`
from `default` to `form`, which the provenance line shows and an append-only history
whose promise is "what changed" owes a row. Re-saving a value already on a `form` row
still writes nothing.

Three closed sets have to keep agreeing and one of them did not exist until Unit 30b.
`PREF_KEYS` says which preferences there are, `DEFAULTS` says what each falls back to,
and `VALUE_KINDS` plus `VALUE_CHOICES` say what a person may put in one. A key missing
from `VALUE_KINDS` is a card the page cannot draw at all; a choice-kind key missing
from `VALUE_CHOICES` is a segmented control with no segments.

The vocabularies are **closed for two of the five keys**, and the reason is not
validation hygiene. A free-text `report_focus` would have to be displayed in whatever
language it was typed in, inside a page that is otherwise translated, and it would
reach the prompt as an uncontrolled string. A closed set has a message key per member
in both catalogues, which is what makes the value renderable at all -- so adding a
member is three edits, not one.

**`risk_tolerance` was a third and stopped being one, which is the more useful
lesson.** A reader asked what `moderate` meant and nothing here could answer, because
nothing computed from the word -- it reached the prompt as a word and the model made
of it what it liked. It is a whole percent between `MIN_VALUE` and `MAX_VALUE` now,
the peak-to-trough fall somebody is willing to hold through, so `VALUE_KINDS` has a
fourth kind. A closed set is the right answer for a key whose members are *labels*
and the wrong answer for one whose members were standing in for a number.

`_normalise_number` refuses `float` and `bool` as well as anything out of bounds, and
the reason is `unchanged` rather than hygiene: if `20` and `20.0` could both be
stored, the comparison that decides `unchanged` starts answering about the spelling.
`bool` is refused **ahead of** `int` for the reason `numeric_verify.harvest` gives --
`isinstance(True, int)` is true, so a flag would store as a 1.

`DEFAULTS` and the vocabularies were chosen in different units, in that order, and
nothing structurally makes them agree. `test_every_default_is_a_value_the_form_would_accept`
is what does. A default outside its own vocabulary renders as a control with nothing
selected, and the user could never return to it because the option would not be there.

**`normalise` lives in `domain/` because of `unchanged`.** The outcome is decided by
comparing a submitted value against a stored one, and that comparison is only
meaningful if both went through the same normalisation -- a form submitting
`"  Defense  "` and one submitting `"Defense"` are one preference. Put it in the route
and the store would record a change of mind that did not happen.

**`set_from_form` is four statements and their order is forced.** The partial unique
index `WHERE status = 'active'` permits one active row per key, so the old row leaves
that predicate before the new one enters it; `superseded_by_id` then needs an id that
does not exist until the insert. Lock, supersede, insert, point back -- all in the
caller's transaction, which is what makes the intermediate state (a key with no active
row) unobservable. Split across transactions and `active_for` returns four preferences
out of five, and the fifth reads as a key that was never seeded.

**`unchanged` writes nothing, and it is not a formality.** Block 02 justifies
append-only with a question a user can ask -- how did my risk tolerance move over six
months -- and a no-op save that appended an identical row answers it with events that
did not happen, caused by the reader who pressed the button.

One thing the schema does *not* enforce: `pref_value` is `jsonb` with no CHECK, so
`normalise` is the only constraint on what a row can hold. The bounds on `exclusions`
and `goals` are a limit on what one user can spend of a shared prompt budget, which is
why they answer `invalid_value` rather than a 422 -- while a body large enough not to
be a preference somebody typed is refused by the route's own `max_length` before any
of this runs. Two bounds, two layers, two different questions -- and a third family
since `risk_tolerance` became a number: a range, answering `invalid_value` beside the
length caps rather than a 422, because it is a rule about preferences and not about
wire shape.

## An address a person can be reached at

`app_user.email` came with migration 002, was written once by migration 012's seed, and
had **no writer in `app/` at all** until there was a form for it. Every alert and every
report mail has been addressed to `dev@localhost` since the day it was written, which is
a delivery path nobody could see and nobody could change.

**It is not a preference, and keeping it out of that table is the decision this row
exists for.** `user_preference` is append-only, its keys are a closed five, and every row
carries a tier saying how much evidence there is that the user meant it -- because a
preference can be *inferred* from a conversation, and a prompt has to know the difference
between "they said this" and "we guessed". An address has nothing to infer, no tier to
attribute, and no business in a prompt. Storing it there would hand it a provenance
vocabulary with no use and put personal data one `active_for` call away from the prompt
builder. The frontend split follows: `lib/contact-view.ts` rather than `settings-view.ts`,
whose whole subject is tiers, and its own card outside the five rather than a sixth in the
row -- where the absent tier line would read as provenance that failed to load.

**An `UPDATE`, not an appended row**, and the precedent is `account`: also not on section
6's append-only list, which is why closing one is an `UPDATE` while correcting a `txn` is
a row. The difference is what reads the history. Every figure derived from a ledger
correction changes, so both rows stay and name each other; nothing computes from a
previous address, so keeping one would be keeping a copy of somebody's personal data for
no reader.

**`CONTACT_OUTCOMES` is a fourth closed set over one `outcome` string**, after
`WRITE_OUTCOMES`, `CREATE_OUTCOMES` and `DEACTIVATE_OUTCOMES`. `updated` and `unchanged`
are shared and mean the same thing everywhere; `invalid_email` is this set's alone and
must stay so, because it names a rule and a page reading it out of the wrong vocabulary
would word it as a different action. The two `unreachable` constants spell the same word
in two modules deliberately -- they land in different query parameters, and sharing the
constant invites sharing the parameter, after which one page's failed write renders inside
another page's card.

**`unchanged` writes nothing**, which is what makes `PUT` idempotent by construction
rather than by claim -- `PUT /v1/preferences/{key}` is the precedent. Asserted on `xmin`
rather than on the stored value, because a value assertion passes for a write that stored
the same string, and a reload that re-posts the form must not read as a change.

**The check is generous on purpose, and refusing `dev@localhost` is a consequence.**
`domain/contact` does not implement RFC 5322 and does not try: a conforming address may
carry quoted strings, comments and bracketed literals, and the only evidence an address
works is a message arriving at it. So the bar is "refuse what is certainly a typo", and
being generous is the safe direction -- a rejected good address locks somebody out of
their own notifications, while an accepted bad one is a bounce, which is visible. One
consequence is worth stating rather than discovering: the domain must contain a dot, so
the seed address is one this form will not accept. That is correct. The seed is a sink for
MailHog, not a person, and the two should not be interchangeable.

**Not case-folded.** The domain is case-insensitive and the local part is not -- RFC 5321
leaves it to the receiving host -- so lower-casing changes the address rather than tidying
it. `normalise_email` trims and stops, and it is one function so the comparison that
answers `unchanged` and the value that gets written normalise identically.

**A mail already queued keeps the address it was enqueued with.** `store/alerts` joins
`u.email AS user_email` on the rule fan-out and `services/alerts` writes it into the
outbox payload's `to`; `agent_report` reads it through `users.fetch`. So `build_message`
resolves the recipient from the payload and never from the table, and changing the address
does not redirect a message already written. That is the channel's existing rule --
`attach_narrative` is a compare-and-set precisely because a mail is not editable after it
is sent -- and not an oversight. Guarded structurally rather than end to end: a
queued-but-unsent row has a short window, so a test that waited for one would quietly stop
running, and `inspect.signature(build_message)` naming one parameter is the claim that
cannot rot. Read through `inspect` and not off the source text, which a docstring
satisfies.

## A preference that is a number

`risk_tolerance` was one of three words and is a whole percent between `MIN_VALUE` and
`MAX_VALUE`: the peak-to-trough fall somebody is willing to hold through. Why the
vocabulary went is under `A preference a person can write`. What a *number* costs is
here, because it touched four things a word never did.

**Migration 030 translates nothing, and that is the load-bearing decision.** Mapping
`moderate` to 20 while keeping the row's `source` and `seen_at` would have preserved
the tier, and a tier is a claim about evidence: `form_active` means this person filled
in a form saying so, and nobody ever filled in a form saying 20. Active string rows
are superseded and `ensure_all_defaults` writes the fresh `default` row at the next
worker boot. Proposed ones are **rejected** rather than carried, because an offer that
can still be accepted would raise inside a request the day somebody presses the
button.

**A numeric preference is a figure with no tool transcript behind it.** It reaches the
model in the system prompt and appears in no transcript, so "your 20% drawdown limit"
-- correct, and quoting what the reader typed into settings -- harvested as an
ungrounded number and took the prose down with it. `verification.stated_from` is the
third whitelist source, under `numeric_verify` rules. Until a preference held a number
this could not arise: a word is nothing for that module to check.

**`value` admits `int` on the wire, and it is the one shape here that is not a
string.** Every figure crosses as a string because a `Decimal` does not survive a JS
number, and a whole percent is not money: `jsonb` round-trips it exactly, so the read
side types it `str | int | list[str] | null` and the page does not parse what the API
already knows. The **write** side still takes digits inside a string, and
`_normalise_number` is what turns one into the other.

**A preference nothing reads is a preference nothing can be wrong about.**
`alerts-view.drawdownDefault` is the number's first consumer: somebody who said they
can hold through a 25% fall opens the drawdown rule form with 25 in the box, and the
form says where that came from instead of pre-filling in silence. Attributable tiers
only, so a default nobody chose is not handed back as a suggestion, and
portfolio-scoped rules get nothing because their threshold is a metric's own unit. The
flow is one way on purpose: editing the threshold writes nothing back to the
preference it started from

## A proposal card

**One component, two pages, because the design says one record.** Block 07 section 3.3
puts the same card at the top of `/settings` and at the end of a report and says
outright that those are two positions for one thing. A second rendering would be two
places for it to disagree, which is the argument `ReportBody` is shared with the
printable view under -- and there the disagreement is discovered by whoever files the
paper copy. Here it would be discovered by somebody confirming a preference they had
already declined.

**Three sentences the wire cannot get right on its own**, all found by looking at the
rendered page rather than at the payload:

- **`value` is the merged list.** Printing it after the word "add" produces *"add
  Defense, tobacco, coal to your exclusions"* when two of the three are already stored.
  `addedItems` diffs against `current_value` case-insensitively, because
  `domain/preferences.normalise` deduplicates that way and keeps the first spelling --
  a comparison that missed that would call an entry new and print it beside the one it
  matched.
- **A closed vocabulary is stored as a token and read as a label.** Without `kind` and
  `choices` on `ProposalOut` the card said *"set your horizon to short_term"*. They
  travel on the wire under `PreferenceOut`'s own argument: the vocabulary is one
  decision, and a second copy in the frontend is a second place to change it.
- **Every answer removes its own card**, and the sentence saying what happened lived on
  it. Accepting at least moved a provenance line one card down; declining changed
  nothing a reader could see. `orphanOutcome` renders it where the card was, and
  returns null while the card is still there so one outcome never reads as two events.

**The redirect target is rebuilt from a surface token, never posted.** The card is on
two pages, so the action has to decide where to land. A path read out of a form field
is an open redirect, and "our own component only ever posts two values" is not a
property of what arrives at a server action. An unrecognised surface lands on
`/settings`, which lists every pending proposal, so there is no case where the reader
ends up somewhere with no card.

**"Later" is a sentence and not a button.** It writes nothing by design -- the card
reshows and `expire_stale_proposals` is the release valve -- so a third control would
be one whose activation does nothing, which this file's own row about a row that
navigates somewhere already calls indistinguishable from a broken one. The override
against section 3.3's three buttons is recorded in Block 07 section 4.

**Neither button is `primary`.** The brief allows one per view and `/settings` can hold
a card per `pref_key`. Beyond the rule: on a card asking somebody to confirm what a
model believes it heard, the emphatic variant is arguing for one of the answers.

**The printable view does not carry it, and that is two decisions pointing one way.** A
confirm button on paper cannot be pressed; and rendering the card **is** the write that
starts its thirty-day clock, so a print preview, a crawler or a background render would
spend the reader's one first viewing on a page nobody read.

**The id is opaque and never parsed.** `board.scopeFromParam`'s argument applies
unchanged -- an identifier that happens to be written in digits, never in arithmetic --
and `parseInt` is banned outside `lib/money.ts` in any case. `decidedFrom` checks digits
with a `RegExp` and compares as a string.

**A contract test on the demo user must scope to its own rows.** These endpoints
hard-code `DEMO_USER`, so the isolation is temporal rather than by user, and asserting
the whole proposal list is asserting that nobody has ever used the system -- which went
red the first time a live verification left one standing.

## A preference the page renders

**Three closed sets mirrored by hand, and one boolean that must not be.**

`openapi.json` types `tier` and `outcome` as bare `string`, because both come from a
`TypedDict` whose field is `str` and a Python `Final` tuple does not survive into a
JSON Schema. So `frontend/lib/settings-view.ts` restates `TIERS`, `ATTRIBUTABLE` and
`WRITE_OUTCOMES`, and `frontend/tests/settings-view.test.ts` pins every one of them
against **both** catalogues -- the same arrangement `lib/reports-view.ts` has for the
two reason vocabularies, for the same reason: a token with no phrase renders as
itself, which reads as deliberate rather than as a gap.

On this page that failure is worse than on `/reports`. A missing tier sentence is a
value displayed with **no statement about where it came from**, on the one surface
whose entire purpose is making that statement.

`attributable` is the exception and it goes the other way: it arrives on the wire as a
boolean and a component must read it rather than recompute it from `tier`. The
classification is `domain/preferences.ATTRIBUTABLE`, and a second implementation in
TypeScript is a second thing that can be wrong about the one rule this page exists
for. The mirrored set is there so a test can assert the two agree, not so a component
can ask it.

**`seen_at` is written after the render, and the ordering is load-bearing.** The page
reads, renders from that read, then posts the keys it drew. Marking first would be
tidier and wrong twice: it would make the page assert a tier that no turn in this
system's history had ever had, and it would make `default_unseen` unobservable on the
one surface whose job is to display it. Asserted live rather than argued -- clear
`seen_at`, and the first load carries the fallback sentence on every card while the
second carries none.

`markSeen` and `markProposalSeen` are allowed to fail without failing the page;
`decideProposal` is not, because somebody pressed a button. The seen write is the
only call in this frontend where that is true. The degradation points the safe
way: a preference displayed but not recorded as displayed stays in the forbidden
tier, so the assistant keeps declining to cite it.

**A prefetch must not count as a viewing.** Rendering this page writes, which makes it
the only route in the product where a link's prefetch would record evidence about
somebody who never arrived -- the same defect as marking before the render, and harder
to see, because nothing on screen is wrong. Measured on this build a prefetch answers
307 and never runs the page; `NavRail` carries `prefetch: false` on that one entry
anyway, because the measurement describes Next's behaviour today and the prop is what
makes it a property of the design.

**Every bound travels on the response**, beside `kind` and `choices`, and the form's
`maxLength` is set from them. This is the same argument the response already
made for the vocabulary: raising `MAX_GOALS_LENGTH` with a literal `500` in the
component leaves a textarea truncating at the old figure with nothing said. They are
`null` where they do not apply rather than a large number -- "no limit" and "a limit of
10000" are different claims and a form would enforce the second.

`min_value` and `max_value` joined them when `risk_tolerance` became a number, and
they set a `NumberControl`'s `min` and `max` for the identical reason: a bound written
into the component is a second copy of a rule `domain/preferences` owns.
`settings-view.asNumber` answers `null` for a value that is not a number, so a
leftover string cannot render as a preference nobody set -- a defence rather than a
path, since migration 030 leaves no such row behind.

**A transport failure is not an unrecognised outcome.** `savePreference` writes
`?outcome=unreachable` when the API never answered, and `outcomeKey` gives it its own
sentence rather than the catch-all. "The save returned an outcome this build does not
recognise" sends a reader to look at the backend; "the API did not answer" sends them
to press the button again. `UNREACHABLE` is exported so both spell it the same way and
is deliberately not a member of `WRITE_OUTCOMES` -- that tuple mirrors what the API
can report, and this is the case where it reported nothing.

`ackOutcomeKey` on `/alerts` has the same gap and still falls through to
`alerts.ack.unknown`. Recorded rather than fixed in 30b, because it is a copy change
on a page that gate does not otherwise touch.

**The distinction is structural, never hue.** Colour encodes one thing in this
product, the direction of money. A preference has no direction, so a non-attributable
value separates by ink weight and by carrying one more sentence -- which also keeps it
legible with hue removed. And it is not an error state: nothing is wrong when the
assistant does not know your risk tolerance, so a dashed border or a warning colour
would read as a fault the reader has to repair.

**Since Unit 30d-2 the prefetch rule has a second page under it.** Rendering
`/reports/[id]` writes too -- `seen_at` on any proposal card it draws -- so the archive's
row links carry `prefetch: false` for the reason `NavRail`'s `/settings` entry does. On a
proposal the cost is worse than on a settings card: `seen_at` starts the thirty-day
expiry, so a hover would spend the reader's one first viewing and the card would then be
rejected on schedule for a page nobody opened. Measured the same way and with the same
result -- a prefetch answers 307 and never runs the page -- and the prop is what turns
that measurement into a guarantee. Excluding the card from the printable view protects
the `printHref` link from the same thing, which is a third reason for that decision.

**One edge is recorded rather than built.** A transport failure whose write actually
landed leaves the card gone, no `key` in the redirect, and `outcome=unreachable` -- which
`orphanOutcome` drops, so the reader sees nothing at all. Its sentence would be wrong
anyway ("nothing was changed"), which is why the branch is a copy problem before it is a
code one, and `lib/server/preferences.ts` already names `status: 0` as the case where the
API said nothing rather than the case where it refused.

## A message a model can read back

Compaction layer 3's other half, built in Unit 49. `context_retrieve` could name an
`agent_tool_call` row and nothing else, so a turn layer 2 had replaced with a summary
was gone for the rest of that turn -- and the summary block said so outright rather than
inviting a call that could not be served.

### Two scopes, one grammar, and no hash

`results.py` predicted this would need *content* addressing, "because a summary
references `message` rows across runs". It did not, and the prediction is rewritten
rather than left standing. `m7` is the seventh message of this conversation: `message`
already has a `seq`, `UNIQUE (conversation_id, seq)` already makes it a key, and the
argument that made `t3` safe carries over one scope up without a word changed.

That argument is the load-bearing one and it is worth restating, because it is the only
authorization there is. An ordinal means nothing outside the scope the source was
constructed against -- `t3` cannot leave its run and `m7` cannot leave its
conversation -- so a ref the model invents can only ever miss inside the reader's own
data. There is no id it could pass that would reach somebody else's. A hash would have
bought a second numbering scheme, which the `t3` decision rejected, in exchange for
addressing across threads that nothing wants.

`parse_any_ref` is the one parser and it returns which scope it read; `parse_ref` and
`parse_message_ref` narrow it for the two callers that must not be handed the other
scope's ordinal. Three near misses are refused by name rather than guessed at: `"3"` is
the number without the grammar, `"sha256:..."` is Block 04's original form, and
`"t3:quotes.0.price"` is an *annotation* -- it shares the ordinal but means "the value at
this path", which is a thing an answer cites and not a thing a retrieval asks for.

### The seam has four methods, and the in-memory one answers all four

`ResultSource` is `fetch`/`refs` over this turn's tool calls and
`fetch_message`/`message_refs` over this conversation's messages. Both pairs on one
Protocol, because the tool that reads them is one tool and a second seam would be a
second object the driver has to construct consistently.

**`MemoryTurnStore` takes the history.** This is the part most easily left out and it is
the part `results.py`'s own docstring warns about: a Postgres-only `fetch_message` is a
branch replay regime A can never exercise, so every message retrieval in an eval would
take the "not found" path forever while the path that matters shipped untested. The
driver passes the **same** sequence it put on `ThreadContext.history` -- one list read
two ways, not a second copy of the conversation that could disagree with the prompt.

`PostgresTurnStore` takes `conversation_id`, and it is optional on purpose: two of the
three drivers that build it -- `report_narrative` and `enrich_alert_narrative` -- open no
`conversation` row at all, so `None` is the honest answer and the tool turns the empty
tuple into a sentence saying there is no thread here rather than an `available:` that
trails off. Requiring it would have forced those two to invent a thread.

### The seq travels on the message and never reaches a provider

`store/conversations.history_for` writes `_seq` onto each loaded message and
`context.for_provider` strips every `_`-prefixed key -- the `_volatile` convention,
extended from system blocks to messages. It rides in the same mapping rather than in a
parallel tuple on `ThreadContext` because layer 2 removes a **prefix** of that list,
which is exactly the operation that desynchronises two containers indexed the same way.

A history assembled by hand carries no `_seq`: every unit test, and `evals/harness.py`
until a case gets a thread. `summary_block_header(())` then falls back to
`SUMMARY_BLOCK_NO_REFS`, the sentence saying the turns cannot be retrieved. Keeping that
branch is not tidiness -- a block promising refs it cannot serve costs a tool call to
disprove, which is the failure the original sentence was written to avoid.

### A retrieved message is context and never evidence

The two scopes come back in **two shapes**, deliberately. A tool result is splatted at
the top level with its `as_of` and its `data_quality`, because it is data. A message
comes back as `ref`, `role`, `content` and `is_evidence: false`, with no envelope,
because it is not: a message has no observation time -- it has a moment somebody typed
it, which is a different claim and would be read as the first.

**The flag is honest rather than aspirational, and that rests on two modules agreeing
while neither names the other.** `verification.receipts_from` numbers *every* tool call
of the turn into the whitelist, so a retrieval **is** a receipt. But
`numeric_verify.harvest` admits a leaf only when the whole leaf parses as a number, and
a sentence does not -- so a price inside retrieved prose is not whitelisted by being
retrieved, and a model re-quoting it fails verification. Without that, an old answer
could launder its own figures into the whitelist and a number would become a permanent
fact with no `as_of`, which is the same failure `domain/summary` refuses one layer up.

A property nothing checks is a property that stops being true, so
`tests/unit/test_context_retrieve.py` asserts it in both directions **and** carries a
control on the first scope. Without the control, "a retrieval grounds nothing" is a
passing reading of the two adversarial tests -- and that reading would break `t`
retrieval, whose entire purpose is that a cleared result is still a source.

Naming the flag in the negative is deliberate. A retrieval that ever *is* evidence has
to add a value here rather than remove a key, and adding is the change somebody notices.

### Refs may carry digits; the summary may not

`domain/summary.defects_in` refuses any digit, and `m3` is a digit. It is legal in the
block only because the gate runs on the model's text **before** the header is joined to
it -- so the same characters are a refusal in one string and an address in the other.
`SUMMARIZER_PROMPT` is therefore untouched: asking the summarizer to name a ref would be
asking it to fail its own gate.

### The one line that makes it reach a user

`conversation_id=conversation_id` where `api/v1/chat.py` builds the store. With that line
set to `None` the entire suite passed and every `m` ref in production would have answered
"no earlier conversation" -- a defence that exists and can never fire, which is Unit 46's
button behind an impossible condition in a new place. Two contract tests over replay
regime A kill that mutant, and they assert on `agent_tool_call.result` rather than on the
answer, because the model is a recording and would say the same thing with an empty
context.

`TOOLSET_VERSION` moved 7 -> 8 with **no** new tool. A changed tool description sits at
the very front of the cached prefix, so it is the same prefix-invalidating event a new
tool is, and `domain/threads.resumable` consequently refuses a later turn on every thread
opened under 7. That is the rule working; it is written down here so it is noted rather
than discovered.

### Observed, and not a defect

A 7B given 116 refs picks one at random. On a sixty-turn thread the header lists every
replaced message, so its usefulness degrades with length while the *summary* is what
tells the model which ref to want -- a small model retrieved `m32`, got filler, and said
honestly that the names were not there. That is a statement about summary quality rather
than about this mechanism, and it points at the same place the granularity note above
does: an incremental summary, once one is persisted.

---

## A second turn on one thread

Chat was single-turn until Unit 45 and the machinery for more had been built twice
over: `ThreadContext.history` was a field nothing filled, `preferences_of` was written
for a caller that did not exist, and `store/preferences.propose`'s
`conversation_capped` branch described itself as inert. What was missing was the second
turn, and what it brought with it is a set of things that are each individually small
and wrong in a different way if skipped.

### The cap is what makes the one sentence on this path true

`compaction.refs_from` enumerates **this turn's** tool calls, so layer 1 can never
shrink loaded history: prior turns are structurally untouchable and
`tests/unit/test_compaction.py` asserts it in both directions. Layer 2, the reversible
summary, is the absent layer.

So without a cap a long thread reaches `core.run_turn`'s first checkpoint with an empty
transcript, finds nothing to clear, and ends `budget_exceeded` with the reason "this
context holds no tool results, so clearing them cannot make it smaller" -- before any
model call, with no answer at all. A sentence about compaction attached to a problem
compaction cannot solve. `threads.MAX_TURNS` refuses at the door instead, and the
refusal names the thread.

**The number is a product judgement under a measured ceiling, not a measurement.** A
full twenty-turn thread of deliberately wordy turns assembles to about 8,350 tokens
against a 30,000 threshold, of which 2,980 is the prefix before any history. The
ceiling is past a hundred. `tests/unit/test_threads.py` therefore pins the
**relationship** -- a full thread fits with a stated share to spare -- which fails on a
prefix growing into the budget and stays quiet about a figure somebody chose.

### The two frozen versions, and why NULL refuses

Section 6 promises the tool list and the skill index are frozen within a thread, and
before multi-turn that promise had nothing to hold: a thread could not outlive a
request. `conversation.skillset_version` had existed since migration 007 with **no
writer at all** -- the entire codebase issued two statements against that table -- and
`toolset_version` had no column.

Block 04 states the rule as "a new tool takes effect for new Threads only". A running
process cannot hold an older registry, so the honest reading is not "serve turn seven
the old tools", it is "turn seven does not happen on this thread". `resumable` refuses,
and the token is one for both versions because the fix for both is the same; the
`problem+json` detail names which moved.

**A NULL recorded version refuses rather than matching.** Every row written before
migration 028 carries one, and a comparison that let NULL pass would let exactly those
threads -- the ones whose build nobody recorded -- resume under any toolset at all.
Missing is not zero, applied to a resume check instead of to a figure.

Deliberately **not** extended to `prompt_version`. Segment [1] is inside the prefix too,
so a moved prompt has the same cache consequence, and it is not here because section 6
names three things and the prompt is not one of them. Adding it would settle whether a
`chat@` bump is breaking for a thread in flight, which nobody has asked.

### The refusal is a status, and it opens no run

`POST /v1/chat` answers with a stream and its own docstring says why validation happens
before the first byte: once a 200 and `text/event-stream` are on the wire the status can
no longer change. So a thread refusal is a **4xx**, not a 200 with a token -- the one
place this API departs from the 200-with-a-token habit, and the reason is the transport
rather than a change of mind. `unknown_thread` is a **404**, matching what
`GET /v1/chat/runs/{run_id}` already answers for an id that names nothing readable; the
other two are **409**, because the request is well formed and the thread's own state is
what refuses it.

The check therefore runs in the route handler on its own short-lived connection, and
`_run_chat` resolves the thread again because it needs the preferences and the history
anyway. Two reads with one authority, which is `services/preferences.propose`'s shape
stated in its own words: the earlier one is arithmetic, the later one is the decision
about a row.

**Nothing is spent on a refusal** -- no `agent_run` row, no `message` row -- and it is
asserted rather than assumed, the same way `report_narrative` refusing ahead of
`build_client` is, for the reason given there: a run opened is data prepared to be sent.

### `seq` and the adjacency two files depend on

`next_seq` is `coalesce(max(seq),0)+1`. The race it leaves is closed elsewhere:
`MAX_CONCURRENT_TURNS` is 1, in-process, on one replica, and that guard is load-bearing
rather than defensive -- a chat turn holds its connection for up to `max_wall_ms`, so
concurrent turns would starve `/readyz`. `UNIQUE (conversation_id, seq)` stays the
backstop for the day that changes, and its violation is the right failure then.

The answer's seq is the question's **plus one**, never a second `next_seq` read. That is
not an optimisation: `history_for` finds a turn's reply at exactly `seq + 1`, so the two
are one decision written in two files. Anything looser breaks on a withheld answer in
the *middle* of a thread -- `1 user, 2 assistant, 3 user (withheld), 4 user, 5
assistant`, where "some later assistant row exists" keeps row 3 and hands the provider
adjacent `user` roles.

### What history is

**Raw content, markers and all.** `message` is the conversation as it actually happened
and `build_context()` re-deriving from it is the stated contract, so `[t1:...]` goes
back in as written -- stripping would make the prompt and `context_retrieve` disagree
about the bytes of one message, and the display path already strips once in
`services/chat.display_text`.

**Answered turns only.** A question whose turn published nothing is left out of the
prompt and stays in the table, and it still counts toward the cap. Two reasons pointing
one way: nothing was said back for the model to continue from, and two adjacent `user`
roles is a shape some providers reject.

**Not a whitelist.** `verify_answer` builds receipts from this turn's transcript, and
that must not change. A figure the assistant stated on turn one does not license
repeating it on turn five: the number has no `as_of` any more, which is the failure
"summaries never restate specific numbers" is about, arriving through history instead of
through a summary. It holds by construction and a contract test makes it a property --
mutation-checked, because only a receipt carrying the *number as a leaf* reproduces the
failure at all.

### The id travels twice, and the loop stays out of it

`run_started` carries it after the commit that makes the row durable, which is the only
moment a client whose stream dies mid-turn could learn its thread. `ChatAnswerOut`
carries it because `GET /v1/chat/runs/{id}` returns that object, so a reconnect recovers
the thread and not only the answer -- without it the next question opens a new
conversation and only the reader knows the two were related.

It is added in `api/v1/chat._progress_json` and **not** on `core.Progress`. The loop
imports no driver and no database and does not know what a conversation is; a field on
that dataclass which only one of the three pipelines could fill would be the first thing
in it that is not about a turn. On the frontend the type is hand-written
(`ProgressTrail.TurnProgress`), and the BFF **rebuilds** the request body from named
fields, so an unknown key is silently dropped there -- which is why a new field is two
edits and not zero.

### Two things this unit made live rather than built

`store/preferences.propose`'s `conversation_capped` fires for the first time, and
`user_message_quoting` can now match a message from an earlier turn -- which is what it
was written for and could only ever match `seq = 1` before. Neither needed a line
changed. The test that covers the cap had to be rewritten twice to actually observe it:
two markers on one `pref_key` are refused by the partial unique index, and `goals+=` is
a grammar refusal, so both earlier drafts passed with the cap deleted.

---

## A card the chat surface keeps

The stack is a browser-owned copy of something the database also holds, which is the
shape most likely to start disagreeing with it. Four rules keep it honest.

**The thread lives in the blob, not beside it.** Unit 45 kept the thread id in React
state and deliberately out of storage, and the reason was not caution: a thread that
survives a reload while the page renders one answer is a memory the reader cannot see,
and the model then answers a follow-up out of a question no longer on screen. The stack
is what makes persisting it legible, so `writeStack` writes both under one key and
`readStack` returns both. Splitting them would restore either a conversation with no
visible history or a history that continues nothing.

**One writer.** `ChatClient.commit` is the only function that touches the ref, the render
state and `sessionStorage`, and it writes all three. The ref exists because `ask` reads
the thread id after several awaits; the state exists because the cards render. Two copies
that one function writes cannot drift, and the previous design's second key --
`fin-assist.chat.run_id` -- is deleted rather than kept in step, because the newest card
with an id and no answer is the same fact.

**Three card states, and a fourth question.** `cardState` is `settled` / `pending` /
`orphaned`: an answer, a run id that can still be read back, or neither. The last is a
turn that very likely reached the model and was paid for, so its card is shown and is not
a spinner and is not deleted. What to *print* is `cardStatus`, a separate function,
because the answer depends on what else is on screen -- a moving progress trail says it
better than a sentence, and a card this page posted a second ago is not orphaned merely
because no id has come back yet. Driving the real page is what found that: recovery makes
a restored card the active one, active deferred to the trail, and the trail draws nothing
until it has events, so the card polled in silence for a minute.

**A refusal drops its card, and hands the question back.** The four branches that return
before the stream opens -- 429, 404, 409, unreachable -- leave no run behind, so a card
from one can never settle and can never be recovered. Each drops it, and each restores the
typed text, because the copy on the thread-ended branch tells the reader their next
question starts a new conversation and retyping it is not part of that promise.

Two shape rules that a later change will want to break. The stored blob carries a
`STACK_VERSION` and a foreign one is **dropped whole** rather than migrated -- guessing at
a half-understood card puts an answer on screen under a real run id. And the card is
one-to-one with what a list endpoint would serve (`message.content`, `message.created_at`,
the two foreign keys, `ChatAnswerOut`), which is why it carries **no account scope**:
nothing scopes a turn, and `conversation`, `message` and `agent_run` have no account
column for a persisted card to have carried one in.

## A thread's preference snapshot

**Frozen on `conversation.preference_snapshot`, and read back from it.**
`services/preferences.open_thread` writes the column and then goes through
`preferences_of` rather than reusing the values it just had in hand. That extra
query is the mechanism, not an oversight.

ARCHITECTURE section 6 promises the snapshot is frozen within a thread. Built from
an in-memory read, that promise holds only for as long as one Python function keeps
a local alive -- true while a turn is one HTTP request, and quietly false the first
time a second turn is served by another process. Built from the column, it is a
property of the data.

Two consequences worth keeping:

- **Multi-turn adds a caller and no path**, and Unit 45 is where that stopped being
  a prediction. `preferences_of` is the only read of a frozen snapshot there is, turn
  one already went through it, and `resume_thread` calls it unchanged -- so turn seven
  is answered under what turn one froze because it calls the same function, not because
  somebody remembered to.
- **Segment [5] is inside the cached prefix**, so a snapshot that moves mid-thread
  costs everything after it. The failure is not a wrong answer; it is a **cache miss
  with nothing in the diff to explain it**, which is the same reason the tool
  registry sorts its definitions.

`from_snapshot` sorts, because `jsonb` does not preserve key order -- it stores an
object sorted by key length then bytewise -- so a caller relying on iteration order
gets something stable and arbitrary. `Preferences.render` sorts again rather than
trusting it, because the two have different reasons and only one is about storage.

**Defaults are not written on this path.** `ensure_all_defaults` runs at worker
startup; a read that writes can fail for reasons its caller cannot explain, and this
one runs inside a chat turn's transaction. A user with no rows therefore gets an
empty snapshot and no preference block, which is the honest degradation and exactly
what the forbidden tier exists to make sayable.

## Anything a process does before `_runloop.run`

**It cannot log.** `configure()` is called by `_runloop.run` at the point it takes
over, so every line `main()` emits first goes to an unconfigured root logger and is
dropped.

Found in Unit 30a in the way that makes the point: `ensure_all_defaults` ran, wrote
five rows, and the line saying so was nowhere. The dropped success line is harmless.
What it means is not -- the branch beside it reports a *failure* to write defaults,
deliberately non-fatal so a worker does not refuse to boot over a table it otherwise
does not use, and that failure would have been completely silent. So would
`validate_schedule()` raising, which is the other thing `main()` does first.

`configure()` replaces the root handler rather than adding one, so calling it first
and letting `_runloop.run` call it again costs nothing.

## Adding any job

**A job payload's schema is a wire contract between two deploys.** The job sits
in Postgres and the code that reads it does not, so a field added to a payload
model is met by whatever worker happens to dequeue it. Every payload here sets
`extra="forbid"`, which is right and which makes a *new* field breaking
backwards: an old worker rejects it, and the runner correctly calls an invalid
payload a **permanent** failure -- straight to `dead`, no retry budget consumed,
and re-deploying does not resurrect it. This is not hypothetical; Unit 29d added
`NarrativePayload.outbox_id` and eight queued `report_narrative` jobs died that
way. The forward direction is covered by giving the field a default, so a job
queued before the change still validates. The backward direction has no code
fix and the answer is to drain the kind before deploying, or to accept the
degradation knowingly -- there it was eight reports keeping every figure and
mailing without prose, which is the designed outcome.

**An event-driven kind is the case this section did not cover until Unit 29b.**
`report_narrative` is enqueued by another handler rather than by the scheduler,
and two things follow. It leaves `trading_day` NULL on purpose -- nothing may
depend on it, and `is_kind_done` filters on that column, so leaving it NULL is
the honest way to say so. And it takes its `idempotency_key` from the row it is
about, `report:{id}`, which under `UNIQUE (kind, idempotency_key)` makes "one
narrative request per report" structural in the same way a bucket string makes
"one run per tick" structural for a scheduled kind.

The safety net is thinner here and worth knowing. `validate_schedule` fails at
startup for a *scheduled* kind with no registered handler; an event-driven kind
is in neither `SCHEDULE` nor any check, so forgetting its import in
`handlers/__init__.py` surfaces only as jobs going `dead` for lack of a handler.
That is exactly the symptom `validate_schedule` was written to replace.

It must be registered in the Block 01 job list, and it must decide whether it
carries `trading_day`. `store/jobs.is_kind_done` filters on that column, so a
kind leaving it NULL cannot be another kind's prerequisite -- which was true of
every scheduled kind until Unit 11 gave `Periodic` a `trading_day` callable

## A write that ends a job run

**A job's lease is two columns, not a lock.** `dequeue` commits in tx1, and the
commit releases the row lock, so from then on "this worker owns the job" is
`locked_by` plus `locked_at` and nothing else. Before Unit 64 the writes that end a
run -- `mark_done`, `mark_failed` -- filtered on `id` alone. A handler that outlived
`STALE_LOCK` was reaped, claimed by a second worker, and then both of them wrote a
final state; the first one's late failure could overwrite the second one's
`running`. The fence is `AND locked_by = worker AND state = 'running'`, and its
return is the whole point: `False` or `None` means the caller rolls tx2 back, so the
handler's writes go with it. `state` is in the fence as well as `locked_by` because
between the reap and the next claim the row is `queued` with no owner, and the old
worker must not finish it in that gap.

**The fence alone turns a duplicate into a job that never completes.** A job that
legitimately runs longer than the lease would be discarded on every attempt and then
go `dead`. So `runner._keep_lease` renews `locked_at` every `STALE_LOCK / 5`, on its
**own** connection, because an update inside tx2 is invisible until tx2 commits. And
it stops at `MAX_LEASE_SECONDS`: a heartbeat with no ceiling keeps a hung handler's
job `running` for ever, which is the failure the reaper exists to prevent. The
heartbeat runs on the event loop, so a handler that blocks the loop starves it and
is reclaimed -- correctly, since nothing else can tell a blocked loop from a dead one.

**Every path back to `queued` honours `max_attempts`.** Unit 63: the cap lived only
in `mark_failed`, and a job that kills its worker never reaches `mark_failed` -- it
reaches the reaper, which requeued unconditionally. `attempts` is counted at
`dequeue`, so the reaper compares without incrementing, and buries the job with
`REAPED_ERROR` once the budget is spent.

**What the fence changes for `send_outbox`.** Its rows are claimed with `FOR UPDATE
SKIP LOCKED` and marked sent inside tx2. A worker that lost its lease now rolls back
"sent" for mail SMTP already accepted, and the next run sends it again. That is
inside at-least-once, and unreachable at a measured 193ms against a five-minute
lease, but it is a change in which side of the race wins.

**Accepted, not fixed:** tx2 holds a transaction and a pool connection across every
SMTP and model call. At one user and a pool of four that is a trade, not a defect;
it becomes one when a handler's external call is long enough to matter for
`idle in transaction` and vacuum.

## Evaluation rhythm

The state machine is rhythm-independent and Unit 27 is the first thing to check it
rather than restate it. `condition_met_since` is a timestamp, so `sustain_seconds:
259200` means three days at any cadence; a test drives the same rule at a daily and
at a minute rhythm and asserts it fires at the same **instant**, not after the same
number of readings. If that ever stops holding, a counter has appeared somewhere.

What is *not* rhythm-independent is a rule's own durations, and this is a property of
the rule rather than of the machine.

**A duration that is an exact multiple of the cadence loses to jitter.** Both
`sustain_seconds` and `cooldown_minutes` are compared against wall-clock instants,
and `daily_bucket` does not fire at the same second every day. With
`cooldown_minutes: 1440` -- Block 07 section 1.5's own value -- a run twenty seconds
earlier than yesterday's sees 23h59m50s elapsed, decides the cooldown has not passed,
and sends nothing. The rule is still firing and goes quiet for a day, and the symptom
reads as a broken state machine.

`max_per_trading_day` is checked **first** and is already the once-a-day control, so
a daily rule's cooldown only has to be short enough not to fight it. The seeded demo
rule uses 1380 minutes, and a test pins the reason so nobody tidies it up to a round
1440.

**`sustain_seconds: 0` does not mean "fires on the first evaluation".** `OK ->
PENDING` starts the window and `PENDING -> FIRING` is a separate transition, so two
evaluations are needed whatever the window says -- at a daily cadence, two days. At a
minute rhythm this is invisible, which is why it went unnoticed until there was a
daily one. Migration 016 met the same shape from the other side, choosing
`sustain_seconds = 60` so its acceptance would read as three minute evaluations.

## A job with a prerequisite

`is_kind_done` existed from Unit 11 and had **no production caller** until Unit 27;
`scheduler.py` said so in prose. Block 01 section 7's "re-enqueue 15 minutes later,
at most 4 times, then dead" existed only in a `store/jobs.py` docstring, and
nothing implemented it.

**Raise `PrerequisiteNotReady`, not a bare exception.** A bare raise lands in
`runner`'s generic clause and logs "job failed" at WARNING, escalating to ERROR on
the last attempt -- so a daily chain waiting forty minutes for `daily_bars` reads
exactly like a handler that is broken, in the log an operator opens first. Block 01
splits transient from permanent precisely so "retry everything" cannot hide a
structural break; letting "waiting" hide inside "failed" reintroduces the same
conflation one level down. So there is a third outcome: same backoff, same
`dead` terminal state, INFO while it waits and ERROR once it gives up -- because a
chain that never completed *is* a gap in `portfolio_metric` and not something to
find out about later.

**The doc's numbers were amended rather than implemented.** `runner`'s existing
backoff is `2^attempts` minutes capped at an hour, so five attempts span about 62
minutes -- close enough to 15x4 that a second mechanism would be a parallel path
maintained for one job's benefit. An explicit self re-enqueue was considered and
rejected for two failure modes it would have introduced: `store/jobs.enqueue` is
`ON CONFLICT DO NOTHING`, so re-enqueuing under the same daily bucket returns None
and the chain stops **silently**; and `meta.attempts` is per job *row*, so it
resets on every re-enqueue and cannot count the waits.

**Both kinds must stamp `trading_day` with the same function.** `is_kind_done` is
an equality match, so a dependent that derived the day even slightly differently
would never see its prerequisite as done -- and the symptom is not an error, it is
a job that waits out its attempts and dies *every single day* while the log says
only "waiting". `daily_bars`, `compute_portfolio_metric` and `evaluate_trend_alerts`
all use `ingest_poll.settled_utc_day`, and a unit test asserts they share the
function rather than the value.

**Depend on the nearest link, not the furthest.** `evaluate_trend_alerts` waits on
`compute_portfolio_metric` and not on `daily_bars`. Depending on the further-upstream
kind would let it run on a day whose bars arrived and whose metrics did not, which
produces "no row" -- a different absence, with a different fix, from a metric that
was computed and declined.

**`JobMeta.trading_day` was typed `object | None`**, which was survivable while no
handler read it and stopped being so the moment two of them had to pass it to a
function whose whole job is comparing it to a date column.

## A portfolio-scoped rule type, or a metric gaining an evaluator

Unit 27 is the trigger, so this row is now a record of what the three stand-ins
cost rather than a prediction of it. All three expired, and they were cheap -- the
services had taken an optional instrument since Unit 18, so what was missing was
two routes, a URL shape and a form field.

**The ack route.** `POST /v1/alerts/{rule_key}/instruments/{symbol}/ack` requires a
symbol and has no encoding for its absence. A path segment reading `portfolio`
would put "the whole portfolio" into the space of instrument symbols -- so an
instrument displayed as `PORTFOLIO` would address this rule, and, worse, the
absence of an instrument would be spelled exactly like an instrument. Hence
`POST /v1/alerts/{rule_key}/portfolio/ack` and `GET .../portfolio`, two routes
rather than a nullable segment. `services/alerts.acknowledge_alert` and
`get_alert_detail` needed no change at all: both already took `int | None` and
`str | None`, and `get_alert_detail` already matched the NULL-instrument row.

**The URL shape.** `frontend/lib/alerts-view.Selection` became a discriminated
union -- `{scope: "instrument", rule, symbol}` or `{scope: "portfolio", rule}` --
rather than a symbol that may be null. The discriminant is the whole point: a
consumer that forgets one shape gets a type error instead of a lookup that
silently matches the wrong rows. `parseSelection` still refuses a bare `?rule=`,
because the scope must be **written down** to count; reading a missing symbol as
"the portfolio one" is the sentinel hazard this project has paid for twice.

Getting `isSelected` wrong here has a specific shape worth naming. Ignore the
symbol for a portfolio selection and every instrument row of that rule lights up
at once -- the same class of error as `events_for` needing `IS NOT DISTINCT FROM`
rather than `=`. Both directions are asserted, plus a round-trip property: the
href `alertHref` writes must parse back into a selection that matches the row it
came from. Neither function alone can be wrong in a way a test of one would catch.

**And `PORTFOLIO_SCOPED_TYPES` stopped being a refusal.** It is now only what it
says -- the fan-out rule -- and the refusal moved to where it belongs.

### What the row did not predict, and what it cost

**`capability` had no room for a metric.** It was a two-question decision table,
type then reference, and a `metric_threshold` spec carries no `ref` at all. Adding
the type to `EVALUATED_RULE_TYPES` therefore made the *second* question answer
`no_reference_evaluator` -- reporting a missing reference for a rule whose
reference is not the problem, which is the identical failure the type-before-
reference ordering was written to avoid, one branch further in. So there is a third
question and a fifth verdict, `no_metric_evaluator`, and the closed set is now six.

`EVALUATED_METRICS` is deliberately **not** derived from
`risk_model.PORTFOLIO_METRICS`. They answer different questions: that tuple is the
storage vocabulary -- every member gets a `portfolio_metric` row, two of them
always carrying a reason instead of a value -- and this one is the set an evaluator
can read a *number* out of. Deriving one from the other would make a metric
evaluable the moment somebody widened the table's vocabulary, which is exactly the
drift `capability` exists to refuse: a verdict must move only when code moves.

**`evaluability` was asking the calendar about a portfolio.** It composes code
capability with venue calendar coverage, and `market_clock.covers()` needs an
exchange a portfolio does not have -- the same reason `get_risk_metrics` dates its
window with the venue-agnostic `settled_utc_day` rather than
`last_settled_session`. The page had been passing `NO_CALENDAR_FOR_EXCHANGE` in
for such a rule, with a comment observing it could never decide anything *because
the rule was refused on its type first*. That protection is exactly what an
evaluator removes: the fabricated token would have begun answering "needs a trading
calendar" about a rule that needs no calendar.

So `calendar_coverage` is `str | None`, and **None iff portfolio-scoped** is
asserted rather than defaulted. A default would have let the next caller pass
`COVERED` and be believed.

**A metric needs a unit before it needs a mail.** `_METRIC_RENDERING` carries one
flag and one label per metric, and the flag is the part that cannot be guessed:
`top1_weight` is a share of the portfolio and reads as 27%, while `hhi` is a
Herfindahl index and 0.17 is the number people quote -- rendering it as 17% is a
category error that produces a plausible figure nobody can reconcile. Multiplying
by 100 because it is right for the first metric wired up is how a unit becomes a
bug, and it is the same asymmetry that made Block 07 choose `hysteresis_abs` over a
percentage band in the first place. The set is asserted equal to
`EVALUATED_METRICS` at import, because the lookup happens while building a mail --
after the event row is written and after the state has moved, which is the most
expensive place in the chain for a `KeyError`.

**The comparator collapses four onto two, and the caller normalises.** The schema
admits `gt|lt|gte|lte`; the engine has one comparison and it is inclusive. So the
strict and non-strict forms are not distinguished -- the over-warning direction,
which is the side this codebase takes wherever it has the choice, and close to
unreachable on a figure quantized to eight places. A falling comparator negates
**both** value and threshold; `hysteresis_abs` is not passed to the normaliser at
all, because a band is a width and not a position. Negating it would make recovery
easier to reach than firing, so a rule would resolve in the evaluation that fired
it.

The negated value is what `alert_state.last_notified_metric` and
`alert_event.observed_metric` store, which keeps a stored value and a threshold
directly comparable. It is **not** what the mail prints: telling somebody their
correlation is -0.30 because the rule was written with `lt` is a number that
contradicts every other place they can see it. Both pairs are therefore passed to
the renderer separately rather than one being recovered from the other.

**A metric is not a price.** `alert_event.observed_price` is NULL for a portfolio
metric. Putting the metric there would place two different kinds of number in one
column, and a reader would have no way to tell which.

**And three reads could not be reused.** `store/alerts.minute_rule_targets` joins
`watchlist` and `instrument` and types all four instrument fields as required,
because every consumer dereferences all four -- so widening them would push a None
check into the staleness threshold, the trading-day lookup and the mail's symbol
and currency, and the first one forgotten is a mail addressed about "None".
`load_states` filters `instrument_id IS NOT NULL`, as its own docstring promises.
`states_for` keeps the NULL row and looks like the answer, and is worse than either:
it returns `StateRow`, a **display** type that deliberately drops
`last_notified_metric`, so feeding it to the engine would silently reset the
renotification floor to zero on every evaluation and mail on every run past the
cooldown. A display type is not an engine input.

`upsert_state`, `record_event`, `events_for` and `status_of` all worked unchanged --
`alert_state`'s conflict target is `UNIQUE NULLS NOT DISTINCT` and the reads already
used `IS NOT DISTINCT FROM`. Only their `instrument_id: int` annotations were wrong,
which is the kind of lie that costs nothing until somebody trusts it.

## An exchange, or the captured calendar's horizon

`app/domain/calendar_data.py` is generated by
`scripts/capture_exchange_calendar.py` and is the only committed generated file
in this repo with **no drift gate**. The others have one -- `openapi.json` and
`frontend/lib/api-types.ts` are both checked by re-running their generator --
and this one cannot, because its generator needs `exchange-calendars` and the
entire point of capturing is that neither CI nor the image installs it.

What replaces the gate is `tests/unit/test_calendar_data.py`: structural
invariants plus known answers, no third-party import. It is not optional
tidiness. An 86KB blob of literal dates that nothing checks is a blob nobody can
review, and the invariant that matters most is that **no session crosses
midnight UTC** -- the encoding is minutes within one UTC day, so a venue that
straddled it would be silently truncated rather than refused.

Adding an exchange means four places, and they are easy to do three of.
`EXCHANGES` in the capture script is where the data comes from. Both `staleness`
threshold tables key by the same names and are what makes an exchange *known* to
the rest of the codebase. `agent/context.MARKET_CLOCK_EXCHANGES` decides what
the model is told about, and it is deliberately a fixed deployment-level list
rather than the user's own venues -- naming those would put the shape of a
portfolio into a prompt. And `tests/session_cases.py` needs a case, because no
seeded instrument uses XSHG, XSHE or XHKG: that table is the *only* thing in the
repo that exercises a two-session day, so an exchange added without one has its
lunch break tested by nothing.

Two absences that must stay absent, for different reasons. `CRYPTO` is answered
by rule and never captured: its session ends at 24:00, which is the next date,
so it cannot be stored as minutes inside one UTC day, and `00:00-23:59` would
leave a one-minute hole every day for `session_containing` to fall into. `XSHE`
is absent because `exchange_calendars` has no such calendar -- Shenzhen keys both
staleness tables and is the first real `no_calendar_for_exchange`, and aliasing
it onto XSHG to close the hole would be an assumption wearing a measurement's
clothes.

Extending the horizon is a re-run, and the diff must stay append-only: the
capture assigns pattern ids in first-appearance order over a sorted walk, so ids
that shuffled with dict iteration order would let a library bump rewrite the
whole file and bury the real change in the noise.

## `market_clock` landing

**Two of the six are gone.** Unit 26a replaced
`services/alerts.CONTINUOUS_EXCHANGES` with `market_clock.is_continuous`, changing
no verdict for any seeded instrument -- the acceptance criterion, met with the four
alert test files unedited. Unit 26a-2 replaced `trading_day = moment.date()` with
`market_clock.trading_day_of`, computed per target, which **is** a behaviour
change and got its own unit for that reason.

`capability` still does not know about calendars, and that survived both units on
purpose. Coverage is a precondition of the target rather than a parameter of the
rule verdict, and `evaluability` composes the two. A calendar lookup inside
`capability` would make the verdict depend on captured data and today's date as
well as on code -- the same conflation `docs/LESSONS.md` records this codebase
getting wrong once, when one rule came back `unsupported` or `INSUFFICIENT_DATA`
depending on whether a price happened to be in Redis.

**One stand-in remains of six**, and Unit 26b's finding is that the other three
in this list were not one problem. Counting them as four was the row being wrong
in the direction it had already been wrong in once.

`staleness.CLOSE_MAX_AGE_DAYS` is the one left, and it is **not waiting on
`market_clock`**. `close_within_window` takes an **age in seconds**, and no
number of seconds becomes a session count -- that needs the bar's own date and a
`now`. Changing the signature reaches `freshness`, `StalePolicy.judge` in
`domain/valuation.py`, both `display_freshness` callers and
`services/market.price_points`. Past all of that, XSHE keys both `staleness`
threshold tables and `exchange_calendars` has no XSHE calendar at all, so the
calendar-day rule survives underneath as the uncovered-venue fallback whatever
else happens: the change **adds a path beside this constant rather than removing
it**, which is why it is a named gap and not an oversight.

`staleness.REFERENCE_MAX_AGE_DAYS` is gone, and the unit was the defect rather
than the number. Fourteen calendar days was never a tolerance for a broken
poller -- it was the length of the longest closure an exchange may legitimately
take, spent entirely on not mistaking a holiday for a failure. Shanghai over
Spring Festival week is five weekdays and zero sessions, so the whole budget went
on the confound. `REFERENCE_MAX_MISSED_SESSIONS = 3`, counted by
`sessions_between`, reads instead as "three consecutive nightly `daily_bars` runs
delivered nothing". The two counts are now in different **units**, which is a
better guarantee against aliasing than the note asking for it ever was.

`ingest_poll.yesterday` **split**, and could not have moved. The plan said it
becomes the last settled session per exchange; of its five callers only the fetch
bound has an exchange to ask about. `job.trading_day` is one column, and
`services/portfolio`'s two `as_of` defaults are for a portfolio that spans
venues. So `_fetch_bound` asks `market_clock.last_settled_session` **per
instrument** -- a source is not a venue, one Alpaca key already serves XNAS and
XNYS, and the exchange lives on the instrument rather than being derivable from
the provider's name. What is left is `settled_utc_day`, renamed so it stops
reading as leftover and documented as explicitly **not** a stand-in: a caller
with no venue needs a day by which no market anywhere still has a session
running, and folding it back into `last_settled_session` would be adding a
parameter to a function whose value is not having one.

The stamp is the part to keep honest. `settled_utc_day` is **not** an upper bound
over the per-instrument bounds -- at 00:00 UTC every venue's last close is behind
us so D-1 sits at or above all of them, but that is a property of the hour. Move
`daily_bucket` to 22:00 UTC and XNAS's bound becomes today while the stamp still
answers D-1. `is_kind_done(kind, D)` means "the nightly run whose data day is D
completed" and has no production caller yet; it has never meant "a bar for D
exists".

`ingest_poll.fx_through` was **never** a `market_clock` stand-in, and listing it
here was the same class of error as omitting the sixth. The ECB fixes on TARGET
working days: a payment-system calendar with no sessions, no venue and no
half-days, which is not what the capture holds. It is waiting on nothing, and
building a TARGET calendar would be a separate capture wanted by nobody today.
It stays beside the others only so a reader who reaches to unify the three day
rules meets the paragraph saying why they are three.

**The general shape, for the next stand-in retired.** Enumerate the callers
before deciding what the constant becomes, and ask which of them can supply the
new input. The ones that cannot are not waiting on the module -- they are a
different rule that was sharing a name.

The sixth, which this row omitted until Unit 26a went looking, is now fixed:
`services/alerts.py`'s `trading_day = moment.date()`. It was a *third* day rule --
today in UTC, where `yesterday()` is D-1 and `fx_through()` is today-for-FX -- and
a bare `.date()` where both of those normalise with `.astimezone(UTC)` first.
ARCHITECTURE.md said the daily notification cap was the only thing depending on
it; that was wrong. `alert_engine.py`'s trading-day rollover reads it too, zeroing
`fire_count_today` and emitting a `RESOLVED -> OK` event, and `outbox.dedup_key`
hashes it.

It is now `market_clock.trading_day_of`, computed per target because the trading
day is a property of the exchange. Two things to know before touching it again.
It is **monotonic non-decreasing** by construction, and it has to be: the rollover
fires on a difference, so a definition that stepped backwards would reset the mail
cap twice in one day. And `acknowledge_alert` still computes its own
`datetime.now(UTC).date()` -- annotated rather than changed, because that branch
runs only where no state row exists, so the value is never persisted and has
nothing to disagree with. Making it a second real producer is the thing not to do

## System prompt or skill

Evaluations must re-run, and the bump goes on **the one that changed**. There are
five version numbers -- `prompt_version`, `toolset_version`, `skillset_version`,
`facts_version` and `SUMMARIZER_VERSION` -- and `prompt_version` itself has three
namespaces, `chat@`, `report@` and `alert_enrich@`, which also move independently.
`summary@` is deliberately **not** a fourth of those namespaces: rewording the
summarizer does not invalidate a chat evaluation, and rewording chat does not make
an old summary wrong.

They are separate so that a result can be attributed to what moved. That is the
whole value, and it is destroyed in **both** directions. Bumping nothing after an
edit makes two different prompts share a version, and every eval result recorded
under it becomes uninterpretable. Bumping something that did not change is the
mirror fault and is easier to commit, because it feels like the cautious choice:
it claims an edit that did not occur, and the next reader attributes a movement in
the numbers to a prompt that is byte-for-byte the one before it.

Unit 31 is the recorded case of the second, and of declining it. Filling segments
[2] and [3] changes the *assembled* system prompt and asks for a `skillset_version`
bump, which it got. `chat@3` was deliberately left alone: `CHAT_SYSTEM_PROMPT` is
byte-identical, so a bump there would have claimed a prompt edit that did not
happen. The reason is written into `chat.py` beside the fields, because a version
that was deliberately *not* moved leaves no trace anywhere else.

## A new tool, or a renamed tool

The claim in section 8 used to be "CI catches skill references automatically",
and it was false for as long as it stood there. `scripts/check_skills.py` did
`from app.agent.tools import TOOL_NAMES` inside a `try`, caught **every**
exception, and returned `None` on failure -- and `app/agent/tools/__init__.py`
had never exported that name. So the gate printed "(toolset registry absent,
tool-name check skipped)", which was a true sentence before Block 03 and a false
one afterwards, and the single most valuable rule in that file had never run.

Two things about the fix are worth keeping. The bare `except Exception` is gone:
an import failure now fails the gate, because "I could not tell" and "there is
nothing to check" are the missing-is-not-zero distinction applied to a gate's own
output. And the vocabulary lives in `app/agent/tools/__init__.py` rather than
being derived from a built registry, because building one needs a connection, a
Redis client and a store -- a gate that needs a database is a gate that gets
skipped in the environment where it matters. `TOOL_NAMES` is therefore a written
tuple pinned by a test against `default_registry`, the same mirrored-closed-set
shape used for every vocabulary the frontend copies from Python.

`RESULT_FIELDS` is derived, recursively, from the TypedDicts the tool results are
annotated with, plus `PORTFOLIO_METRICS` and `METRIC_UNAVAILABLE_KINDS` -- whose
members travel as **values** rather than as keys, so `hhi` is not a field of
anything and a skill telling the model which metric to read has to be allowed to
name it. The asymmetry that makes the whole check worth having: `fallback_from`
exists on `risk_model.VolEstimate` and never reaches a tool result, so a skill
naming it sends the model looking for a field that is not there. Only a
wire-derived vocabulary catches that. And two tool results are still
`dict[str, object]` -- `get_quote` and `get_alert_status` -- so their fields are
deliberately absent: a skill that needs one has to type that result first, which
section 8's response-shape row already asks for.

## A skill

Block 05's file format is portable and its loading is ours, so almost every rule
in this row is a consequence of *our* runtime rather than of the format. Five of
them, each with something behind it.

**Location.** `app/agent/skills/`, not the repo root, and this is not a taste
question. The Dockerfile copies `app/`, `migrations/`, `schemas/`, `fixtures/` and
`alembic.ini` and nothing else. A repo-root `skills/` therefore passes every gate
and every test on a developer machine and is **absent from every container**, and
the only symptom is a model that has forgotten how to work -- no error, no log
line, an empty index rendering as an empty segment. `scripts/check_skills.py` and
`scripts/check_all.py` both pointed at the repo root before Unit 31, so the design
and the two gates disagreed about where skills live while none of them was wrong
out loud. `load()` raises `SkillsUnavailable` rather than returning an empty
catalogue for exactly this failure, and a test asserts the Dockerfile copies the
path the loader reads.

**Frontmatter, and no YAML.** `pyyaml` is in the `dev` dependency group and the
image builds with `--no-dev`, so a loader importing it works in every test and
raises `ModuleNotFoundError` in every container -- the same class of failure that
moved `httpx` into the runtime dependencies in Unit 6e. The parser in
`app/agent/skills/__init__.py` is deliberately narrow (flat `key: value` plus one
nesting level under `metadata:`) and raises on anything else, and the **gate uses
that same parser**, so the check and the runtime cannot disagree about what a file
says. That narrowness is affordable only because no third-party skill is ever
installed, which is a settled decision rather than a temporary state.

**`metadata.loading`, not `x-loading`.** The design chose a top-level `x-loading`
from second-hand summaries of the format. Read directly, the specification
enumerates the top-level fields it defines -- `name`, `description`, `license`,
`compatibility`, `metadata`, `allowed-tools` -- and defines `metadata` as "a map
from string keys to string values" for client-specific properties. A compliant
runtime ignores keys it does not recognise, so `x-loading` would not have broken
anything at runtime; a strict validator would reject it, and portability is the
entire reason this project adopted somebody else's file format. The same reading
added three `name` rules the gate did not have (no leading or trailing hyphen, no
consecutive hyphens, and the name must equal the parent directory) and revealed
that two rules the gate treats as spec rules -- the reserved words `anthropic`
and `claude`, and no XML tags -- are **platform** rules. They are kept, and now
labelled, because being loadable by Claude Code is why the format was adopted.

**The `always` budget is a sum.** One `always` skill's body is capped at 300
tokens because it sits in the cached prefix on every turn. Three 250-token skills
sit there just as heavily as one 750-token skill, so the gate checks the total as
well as each file. `number-citation` as the design described it -- the annotation
grammar, the operator list, when to skip -- measures **402 tokens** by the gate's
own estimator, so it could not have been that skill at that limit. What shipped is
the half the prompt does not carry: the digits that are not quantities. Its
enforcing counterpart is `numeric_verify.mask_non_financial`, which is what makes
it a rule rather than a wish, and the historical evidence is that every answer this
system has ever withheld was correct and was refused for a marker on a
non-quantity.

**`load_skill` returns one string.** `numeric_verify.harvest` walks a tool result
for leaves it can read as a number, and a markdown document is not one -- so a
skill body contributes nothing to the whitelist. Return `{"body": [lines]}` or
`{"sections": {...}}` instead and every example figure inside a SKILL.md becomes a
value the model may cite as though a tool had returned it, which is the whitelist
laundering the whole module exists to prevent. Two tests assert both directions:
`harvest` over a `load_skill` receipt is empty, and a figure attributed to
`t1:body` fails `verify`. The result also carries no `as_of` and no
`data_quality`, which makes it the second written-down exception to the envelope
beside `context_retrieve`: an `as_of` on a method is a timestamp a model can quote
as a figure.

**And the thing measurement found.** A model does not count `load_skill` in the
tool ordinals. Two live turns cited `t1:` for what was `t2:` and `t2:` for what
was `t3:` -- every value correct, every ordinal one low -- and adding a sentence to
the tool description saying the call is numbered like any other did not change it.
What fixed it was the correction retry, which had been **unaffordable**: chat's
`max_cost_usd` was 0.05 and a turn that loads a skill and makes three data calls
costs about 0.052 to 0.069, so `can_afford_round_trip` refused the repair at
exactly the moment the repair was the answer. The ceiling is 0.08 and the third
turn completed and verified. The same off-by-one shape as Unit 6c's finding, one
layer out: a limit that made the recovery path unreachable, so a recoverable
failure read as two unrelated ones.

## A golden case, or anything that changes what one asserts

Regime 3 mode A holds the model still and tests the scaffolding. Everything in
this row follows from one sentence the design doc does not contain: **a replayed
recording carries fixed numbers, and the tools it drives read live prices.** If
the data moves between recording and replay, the figures stop matching, the
verifier fails the case, and the failure is not a regression. An eval suite that
goes red because the poller ran is an eval suite somebody marks skipped -- the
same death the five-minute rule is about, arriving by a different road.

**The world is the case's, all of it.** Its own `app_user`, its own accounts, its
own `instrument` rows, its own bars, its own Redis keys, inside a transaction that
is rolled back. Not the demo portfolio: user 1's ledger is committed, its prices
are *meant* to change, and `daily_bar` already holds real rows for its
instruments. `tests/contract/test_risk_metrics.py` reached this conclusion for the
same reason before Block 08 existed; this is that pattern with the data moved into
files, written in through `store.bars.upsert_daily_bars` and `store.lastprice.put`
so the world is built by the code the poller and the streamer use.

`.sql` was refused, and the design's own open-design item -- how to de-identify a `.sql`
snapshot from real data -- is moot for two reasons rather than one. There is no
real data (the demo fixture's header says so in its first line), **and** the format
is wrong: a dump pins surrogate ids, embeds partition names, cannot be read in a
diff, and bypasses the store.

**The clock was the axis that could not be frozen from outside.** All four data
services already took a `now`; none of the tools passed one. So `default_registry`
takes `now` as a **factory** keyword defaulting to `None` -- production unchanged,
no `input_schema` touched, `TOOLSET_VERSION` unmoved, and a test reads every schema
to assert the model cannot pass a clock. That last rule matters as much as the
seam: a clock the model can pass is a clock the model can get wrong, and it would
be the second entry on that list after `user_id`.

Pinned **absolutely**, not as an offset from today. `market_clock_status` renders
into the cached prefix and branches on the weekday and the holiday calendar, so a
world anchored on "today" lands on a Saturday one day in seven. Dates inside the
world are offsets *from that anchor*, which is a readability choice and not a
second clock.

**Prose grounding is not the golden-value tier, and this was measured rather than
argued.** The first draft of the format had no numeric assertion, on the reasoning
that `verification: passed` already asserts the recording agrees with the service
for every number at once. Then a test moved one seeded price by a factor of a
hundred and the case stayed green: `numeric_verify.renderings` then admitted x1,
x100, x0.01, x1e-4, x1e-8 and both signs (narrowed by
[ADR 0001](../adr/0001-unit-sign-aware-tolerance.md)). So a world scaled by a hundred grounds every figure a recording
quotes. `values` pins a tool result at a path with Decimal equality and no scale
tolerance at all, it is mandatory wherever a case quotes money, and the x100 test
is kept as the thing that would notice if either half ever changed.

**`model_turns` is how a repair round becomes observable.** `TurnResult` carries
only the final verdict, so a loop that answered once and a loop that answered,
failed the check and answered again look identical from outside -- and
`ReplayExhaustedError` fires on asking for *more* turns than were recorded, never
on asking for fewer, so an unused fourth turn is silent. The count is the
assertion.

**The budget in a case is a ceiling, never the limit.** The turn runs on
`preset_for(trigger)`. A case carrying its own limit stops noticing when the
product's moves, which happened one unit earlier when chat's went from 0.05 to
0.08 for a measured reason -- and `PRESETS["eval"]` is still at 0.05, which is a
disagreement mode B will have to settle.

**Cost is an assertion and there is no right-answer exemption.** Over budget fails.

**No field can express tool-call order.** Not writing an order assertion is weaker
than having nowhere to write one; the design's reason is that order changes with
the model and produces a batch of false failures that get skipped away.

**The tier keeps its own `check_all.py` row, and its own directory.** Hidden inside
`pytest tests/contract`, an unreachable service reports one SKIP for the whole
suite and the absence of the eval tier is invisible -- which is this project's own
absent-is-not-OK rule pointed at its own runner. The same audit found that
`check_all.py` probed only Postgres while **thirty-five** contract tests take a
`redis_client` fixture that skips on a connection failure, so a run with Redis down
printed PASS over a suite a third of which had not executed. `redis_reachable`
joins `postgres_reachable`, and the SKIP names which service is missing.

Unit 33 found the same hole one layer out and it was worse there: `ci.yml`'s
`contract` job declared **only Postgres**, so those thirty-five tests had never run
on a remote runner at all and the job was green -- `check_all.py`'s three outcomes
are a property of the local runner, and GitHub Actions reads an exit code. The tier
now has its own **CI job** for the reason it has its own row, and both jobs pass
`--require-services`, which makes an unreachable service **fail** rather than skip.
Deliberately narrower than refusing every skip: three contract tests skip on a data
precondition CI structurally cannot provide -- no worker, so no `evaluate_alerts`
run; no poller, so no `daily_bar` to check the demo ledger against -- and turning
those red puts the pressure on the guard instead of the gap. One function in
`tests/conftest.py` decides it and both tiers' fixtures call it, so the two conftests
cannot answer the same question differently. And a test asserting that flag must
catch **both** outcomes and check the type: written as
`pytest.raises(pytest.fail.Exception)`, deleting the defence made `pytest.skip` fire
inside the test body, which skips the guard rather than failing it.

**The replay client's model comes out of the recording.** `RecordedTurn.from_json`
dropped the per-turn `model` and `ReplayLLMClient` defaulted to `claude-opus-5`,
while every replayable trace in this repository was written by `gemini-3.5-flash`
-- $5/$25 against $1.50/$9.00 per Mtok. Cost being a first-class assertion, an
assertion against a figure three times wrong is worse than none. A recording that
names no model is refused rather than priced by guess.

**A trace is authored, not harvested, and the toolset is why.** `toolset_version`
moves and old `agent_run` rows never migrate, so most stored runs ground against a
tool shape that is no longer current. Version 6 changed `get_risk_metrics`'s result
*shape*, and a trace's `[tN:path]` markers resolve against whatever shape was live
when it ran. On 2026-08-27, with the current version at 8, the distribution was 8
rows at 8, 29 at 7, 28 at 6, 4 at 5 and 28 with none recorded -- the shape of that
spread is the point, not the figures. Worse, the numbers in a harvested trace belong
to the afternoon it ran: two runs minutes apart reported the same portfolio's
herfindahl index as 0.16983727 and 0.16987977. So a case takes its **shape** from a
real run and its **figures** from `scripts/show_eval_world.py`, which prints what
the world's own tools return.

**Traces are ASCII-escaped.** `evals/` is scanned by `check_ascii_source.py` and
`.json` is in its suffix list, so a model answer carrying an em dash or a right
single quote has to be written with `ensure_ascii=True`. "Make the fixture
readable" is the obvious next edit and it breaks the gate.

**A fixture that builds its own object cannot go red when the value space moves.**
Unit 57 narrowed what `risk_tolerance` may hold, and two fixtures went on passing
while holding a value the normaliser now refuses -- because they constructed
`PreferenceEntry` directly instead of going through `normalise`. The six tests that
did fail were the six that go through a route or a service. So a fixture standing in
for stored data is a second copy of the rules about that data, and the tier that
matters is the one whose world is built the way the product builds it. Writing the
contract tier's version by hand is what makes it able to fail.

