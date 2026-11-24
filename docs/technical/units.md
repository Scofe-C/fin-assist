# Unit history

What each review-gated unit built, what it found, and what it deliberately did not
build. Newest first.

This is the record behind the other documents rather than a document you read from
the top. `ARCHITECTURE.md` holds the invariants and the current shape;
[status.md](status.md) says what works today. Come here when a particular unit's
findings matter.

Nothing here is a rule. The rules are in `ARCHITECTURE.md` section 6, and the
per-change checks in its section 8.

Each entry is a summary of a much longer record. The full narrative for every
unit -- the measurements, the alternatives that were rejected and the reasoning
behind each decision -- is kept in an untracked archive on the author's machine and
is not part of a clone.

## Units that predate this file

These units have no entry below. What they built is in `ARCHITECTURE.md` section 1
and in [layout.md](layout.md); why is in the untracked working notes.

- Unit 1 -- repo skeleton, Docker Compose, all migrations
- Unit 1.5 -- English-only source, private docs, schema fixes, gates
- Unit 2 -- job queue runtime, worker scheduling, `/metrics`
- Unit 3 -- streamer tick pipeline, Redis Lua compare-and-set, minute bars
- Unit 4 -- `QuoteProvider` plus two real websocket clients and captured fixtures
- Unit 5 -- alert state machine, outbox, MailHog, the walking-skeleton acceptance
- Unit 6a -- tool loop, budget, context assembly, replay regime A

## Contents

- [Unit 64: a lease that was two columns, and a fence that would have turned a duplicate into a job that never finishes](#unit-64-a-lease-that-was-two-columns-and-a-fence-that-would-have-turned-a-duplicate-into-a-job-that-never-finishes)
- [Unit 63: the cap the crash path never reached](#unit-63-the-cap-the-crash-path-never-reached)
- [Unit 62: four decisions taken in August and never carried out, and the premise of one that had rotted](#unit-62-four-decisions-taken-in-august-and-never-carried-out-and-the-premise-of-one-that-had-rotted)
- [Unit 61: the flag with ten readers and no writer, and the rule that would have stopped firing in silence](#unit-61-the-flag-with-ten-readers-and-no-writer-and-the-rule-that-would-have-stopped-firing-in-silence)
- [Unit 60: the address every notification has been going to, which nothing could see or change](#unit-60-the-address-every-notification-has-been-going-to-which-nothing-could-see-or-change)
- [Unit 59: the chat rail becomes a reader's choice, and a test that had been green on a rail that no longer existed](#unit-59-the-chat-rail-becomes-a-readers-choice-and-a-test-that-had-been-green-on-a-rail-that-no-longer-existed)
- [Unit 58: the two steps nobody connected, and a refusal that was one answer for two causes](#unit-58-the-two-steps-nobody-connected-and-a-refusal-that-was-one-answer-for-two-causes)
- [Unit 57: a preference that is a number, and the one figure no tool transcript can vouch for](#unit-57-a-preference-that-is-a-number-and-the-one-figure-no-tool-transcript-can-vouch-for)
- [Unit 56: four rounds of reader feedback, and three defects the layout tool cannot see](#unit-56-four-rounds-of-reader-feedback-and-three-defects-the-layout-tool-cannot-see)
- [Unit 55: the price chart, and the baseline that cannot always be drawn over it](#unit-55-the-price-chart-and-the-baseline-that-cannot-always-be-drawn-over-it)
- [Unit 54: the boundary the prompt was carrying alone, and a verdict with the words taken out](#unit-54-the-boundary-the-prompt-was-carrying-alone-and-a-verdict-with-the-words-taken-out)
- [Unit 53: a local model measured rather than reasoned, and a default no container could use](#unit-53-a-local-model-measured-rather-than-reasoned-and-a-default-no-container-could-use)
- [Unit 52b: a page that does not go stale while somebody is looking at it](#unit-52b-a-page-that-does-not-go-stale-while-somebody-is-looking-at-it)
- [Unit 52a: the input this page never had, and a removal the schema would not let be a delete](#unit-52a-the-input-this-page-never-had-and-a-removal-the-schema-would-not-let-be-a-delete)
- [Unit 51: the account an alert rule is about, and a sweep that reached only the tiers that had been run](#unit-51-the-account-an-alert-rule-is-about-and-a-sweep-that-reached-only-the-tiers-that-had-been-run)
- [Unit 50: three deferrals whose premises had expired, and a refusal that was one word for two facts](#unit-50-three-deferrals-whose-premises-had-expired-and-a-refusal-that-was-one-word-for-two-facts)
- [Unit 49: the message a summary stands in for, and a compaction layer that only ran where nobody needed it](#unit-49-the-message-a-summary-stands-in-for-and-a-compaction-layer-that-only-ran-where-nobody-needed-it)
- [Unit 48: a local model, and a truncation nothing in the response admits to](#unit-48-a-local-model-and-a-truncation-nothing-in-the-response-admits-to)
- [Unit 47: compaction layer 2, and the cap that made it unreachable](#unit-47-compaction-layer-2-and-the-cap-that-made-it-unreachable)
- [Unit 46: the card stack, and a button behind a condition that could never be true](#unit-46-the-card-stack-and-a-button-behind-a-condition-that-could-never-be-true)
- [Unit 45: a second turn on one thread, and three tests that proved nothing until they did](#unit-45-a-second-turn-on-one-thread-and-three-tests-that-proved-nothing-until-they-did)
- [Unit 44: two folding rules, and the fallthrough that folded a transfer as income](#unit-44-two-folding-rules-and-the-fallthrough-that-folded-a-transfer-as-income)
- [Unit 43: the account dimension's first writer, and a parameter that shared a name with the scope](#unit-43-the-account-dimensions-first-writer-and-a-parameter-that-shared-a-name-with-the-scope)
- [Unit 42: the correction the fold refused, and two defects only a running series could show](#unit-42-the-correction-the-fold-refused-and-two-defects-only-a-running-series-could-show)
- [Unit 41: a resident file that grew back to the size its split was for, and a backup whose check was the broken half](#unit-41-a-resident-file-that-grew-back-to-the-size-its-split-was-for-and-a-backup-whose-check-was-the-broken-half)
- [Unit 40: an instrument the seed never had, and a closed set of exchanges that was two sets that disagree](#unit-40-an-instrument-the-seed-never-had-and-a-closed-set-of-exchanges-that-was-two-sets-that-disagree)
- [Unit 39: a hand-written transaction, and a subtraction the frontend is not allowed to do](#unit-39-a-hand-written-transaction-and-a-subtraction-the-frontend-is-not-allowed-to-do)
- [Unit 38: an axis that was the point index, a fill that measured nothing, and a control that could not succeed](#unit-38-an-axis-that-was-the-point-index-a-fill-that-measured-nothing-and-a-control-that-could-not-succeed)
- [Unit 37: a legend swatch that identified nothing, and a palette that is measured rather than chosen](#unit-37-a-legend-swatch-that-identified-nothing-and-a-palette-that-is-measured-rather-than-chosen)
- [Unit 36: an envelope that was right and read as broken, and a page that dated one holding by another one's quote](#unit-36-an-envelope-that-was-right-and-read-as-broken-and-a-page-that-dated-one-holding-by-another-ones-quote)
- [Unit 35: two streamer processes, an identity nothing can contradict, and an instance that reached the status but not the heartbeat](#unit-35-two-streamer-processes-an-identity-nothing-can-contradict-and-an-instance-that-reached-the-status-but-not-the-heartbeat)
- [Unit 34: a trading day the poller asked for and was refused, a job that called that a success, and five instruments](#unit-34-a-trading-day-the-poller-asked-for-and-was-refused-a-job-that-called-that-a-success-and-five-instruments)
- [Unit 33: the third of the contract suite CI had never run, and two tests that needed a database with history](#unit-33-the-third-of-the-contract-suite-ci-had-never-run-and-two-tests-that-needed-a-database-with-history)
- [Unit 32a: the world a replayed answer needs, and a tolerance that would have forgiven a hundredfold](#unit-32a-the-world-a-replayed-answer-needs-and-a-tolerance-that-would-have-forgiven-a-hundredfold)
- [Unit 31: the skills layer, a gate whose best check had never run, and a repair the budget could not afford](#unit-31-the-skills-layer-a-gate-whose-best-check-had-never-run-and-a-repair-the-budget-could-not-afford)
- [Unit 30d-2: the card, and three sentences only rendering it could find](#unit-30d-2-the-card-and-three-sentences-only-rendering-it-could-find)
- [Unit 30d-1: the preference a model proposes, and a marker the checks could not see](#unit-30d-1-the-preference-a-model-proposes-and-a-marker-the-checks-could-not-see)
- [Unit 30c: a preference that shapes a report, and the sentence a report cannot say](#unit-30c-a-preference-that-shapes-a-report-and-the-sentence-a-report-cannot-say)
- [Unit 30b: the surface two prompt tiers had no producer for, and a page spec that did not exist](#unit-30b-the-surface-two-prompt-tiers-had-no-producer-for-and-a-page-spec-that-did-not-exist)
- [Unit 30a: the preference a user never expressed, and a startup step that logged into a void](#unit-30a-the-preference-a-user-never-expressed-and-a-startup-step-that-logged-into-a-void)
- [Unit 29d: the report mail, a window sized for a retry that cannot happen, and eight jobs an old worker killed](#unit-29d-the-report-mail-a-window-sized-for-a-retry-that-cannot-happen-and-eight-jobs-an-old-worker-killed)
- [Unit 29c: the report surface, the first resource with a surrogate id, and six defects only rendering it could find](#unit-29c-the-report-surface-the-first-resource-with-a-surrogate-id-and-six-defects-only-rendering-it-could-find)
- [Unit 29b: the report narrative, one string three consumers share, and two sentences that named a channel the pipeline does not have](#unit-29b-the-report-narrative-one-string-three-consumers-share-and-two-sentences-that-named-a-channel-the-pipeline-does-not-have)
- [Unit 29a: the report facts, a denominator that was wrong by a factor of ten, and a boundary that must not move](#unit-29a-the-report-facts-a-denominator-that-was-wrong-by-a-factor-of-ten-and-a-boundary-that-must-not-move)
- [Unit 28: the alert narrative, and a prompt that asked for two things nothing checks](#unit-28-the-alert-narrative-and-a-prompt-that-asked-for-two-things-nothing-checks)
- [Unit 27: the portfolio metric a rule can be about, and a duration that is a round multiple of a day](#unit-27-the-portfolio-metric-a-rule-can-be-about-and-a-duration-that-is-a-round-multiple-of-a-day)
- [Unit 26b: counting sessions, and a stand-in that was three rules sharing a name](#unit-26b-counting-sessions-and-a-stand-in-that-was-three-rules-sharing-a-name)
- [Unit 26a-2: the calendar decides what can be evaluated](#unit-26a-2-the-calendar-decides-what-can-be-evaluated)
- [Unit 26a: sessions, captured once rather than depended on](#unit-26a-sessions-captured-once-rather-than-depended-on)
- [Unit 25: the trigger picks the provider, and a smoke test that measured the wrong thing](#unit-25-the-trigger-picks-the-provider-and-a-smoke-test-that-measured-the-wrong-thing)
- [Unit 24: two defects that withheld a correct answer, and a budget that could not stop its own request](#unit-24-two-defects-that-withheld-a-correct-answer-and-a-budget-that-could-not-stop-its-own-request)
- [Unit 23: volatility, the anomaly score, and an absence that must not borrow another's name](#unit-23-volatility-the-anomaly-score-and-an-absence-that-must-not-borrow-anothers-name)
- [Unit 18: the read that could not see its own subject, and the first write](#unit-18-the-read-that-could-not-see-its-own-subject-and-the-first-write)
- [Unit 17: one holding, and the two reads that must fail independently](#unit-17-one-holding-and-the-two-reads-that-must-fail-independently)
- [Unit 22: `1D` from `minute_bar`, and the split from Unit 21 earning its keep](#unit-22-1d-from-minute_bar-and-the-split-from-unit-21-earning-its-keep)
- [Unit 21: a question about a missing control, and the control was there](#unit-21-a-question-about-a-missing-control-and-the-control-was-there)
- [Unit 20: the two remaining charts, and a series where every term moves](#unit-20-the-two-remaining-charts-and-a-series-where-every-term-moves)
- [Unit 19: the equity history, and the fixture it exposed](#unit-19-the-equity-history-and-the-fixture-it-exposed)
- [Unit 16: the one chart this page can have, and the field it could not compute itself](#unit-16-the-one-chart-this-page-can-have-and-the-field-it-could-not-compute-itself)
- [Unit 15: the second page, and what having two of them settled](#unit-15-the-second-page-and-what-having-two-of-them-settled)
- [Unit 14: the sum nothing computed, and a defect 67 passing tests could not see](#unit-14-the-sum-nothing-computed-and-a-defect-67-passing-tests-could-not-see)
- [Unit 13: the account dimension, and a split that applied twice](#unit-13-the-account-dimension-and-a-split-that-applied-twice)
- [Unit 12: the design foundation, and the collapse a test could not see](#unit-12-the-design-foundation-and-the-collapse-a-test-could-not-see)
- [Unit 11: daily bars, FX, and a price tier seconds could not measure](#unit-11-daily-bars-fx-and-a-price-tier-seconds-could-not-measure)
- [Unit 7b-2: the board, and what only rendering it could settle](#unit-7b-2-the-board-and-what-only-rendering-it-could-settle)
- [Unit 10: the seam held, and the invariant did not](#unit-10-the-seam-held-and-the-invariant-did-not)
- [Unit 9: every verification failure on record was one defect, and it was ours](#unit-9-every-verification-failure-on-record-was-one-defect-and-it-was-ours)
- [Unit 8: the ledger, and four places the design could not be built as written](#unit-8-the-ledger-and-four-places-the-design-could-not-be-built-as-written)
- [Unit 7a: the surface, and what a real client changed](#unit-7a-the-surface-and-what-a-real-client-changed)
- [Unit 6e: the provider, and what only running it could tell us](#unit-6e-the-provider-and-what-only-running-it-could-tell-us)
- [Unit 6d: the seam that keeps reappearing](#unit-6d-the-seam-that-keeps-reappearing)
- [Unit 6c: verification wired into the turn, and the seam three columns died at](#unit-6c-verification-wired-into-the-turn-and-the-seam-three-columns-died-at)
- [Unit 6b: numeric_verify with no caller, and two checks that looked like passes](#unit-6b-numeric_verify-with-no-caller-and-two-checks-that-looked-like-passes)

## Unit 64: a lease that was two columns, and a fence that would have turned a duplicate into a job that never finishes

**Built** The writes that end a job run are fenced. `mark_done` and `mark_failed` filter
on `locked_by` and `state = 'running'` as well as `id`, and report whether this worker
still owned the job; when it did not, the runner rolls tx2 back and the handler's writes
go with it. `renew_lease` plus `runner._keep_lease` renew the lease every `STALE_LOCK / 5`
on a connection of their own, up to `MAX_LEASE_SECONDS`.

**Found** The module docstring said the claimed row was "locked". It is not: tx1's commit
releases the row lock, and from then on ownership is two columns nobody checked. A handler
outliving the lease was reaped, claimed again, and then both runs wrote a final state.

The fence was the requested fix, and on its own it was a regression. A job that legitimately
outruns the lease would be thrown away on every attempt and buried -- duplicate execution
traded for no execution. The heartbeat is what makes the fence safe, and its ceiling is what
makes the heartbeat safe: without one, a hung handler's job stays `running` for ever.

The longest run in 2,917 logged completions is `daily_bars` at 3,479ms. That sample has no
`backfill_instrument` at all, and neither model-calling handler made a model call in it, so it
does not show that nothing runs long, and was not used to argue the heartbeat away.

Five tests guard the fence -- three on the store, two through the real runner with real
commits, where worker A is reaped and taken over mid-handler and then finishes -- and two
guard the lease, one slow and one hung. Each was confirmed by reverting the code it guards.

**Left** tx2 still holds a transaction across SMTP and model calls. `send_outbox` now rolls
back "sent" when it loses the lease, so mail SMTP accepted is sent again: at-least-once,
unreachable at 193ms. Both are in [dependencies.md](dependencies.md#a-write-that-ends-a-job-run).

## Unit 63: the cap the crash path never reached

**Built** `reap_stale` buries a job with `REAPED_ERROR` once `attempts` reaches
`max_attempts`, and returns `Reaped(requeued, dead)`; the reaper logs the second at ERROR.

**Found** The retry cap lived only in `mark_failed`, and a job that kills its worker -- out of
memory, a native crash -- never reaches `mark_failed`. It reaches the reaper, which requeued
unconditionally, so `attempts` climbed past five and the job ran for ever. `dequeue` does not
filter on the cap either, so nothing downstream would have stopped it.

**Left** Nothing. The test drives three claim-expire-reap cycles at `max_attempts=3` and fails
if the reaper's `CASE` is removed.

## Unit 62: four decisions taken in August and never carried out, and the premise of one that had rotted

**Built** The four things decided on 2026-08-28 and recorded as done while the code went
on saying otherwise.

**The chart libraries are gone.** `lightweight-charts` and `recharts` had been
dependencies for a year with zero imports, kept by three comments saying they would arrive
"with the first real series". The series arrived -- `daily_bar` holds three years and the
board draws two line charts -- and they were still unused, because the reasoning was wrong
about which way the requirement ran: both draw to a `<canvas>`, and these charts have to
survive `/reports/[id]/print`, a PDF and a mail body. Server-rendered SVG is not the cheap
substitute, it is the only one that works. All three comments now say that instead.

**`--fg-subtle` clears 3:1.** Measuring settled a disagreement in the record: 2.81 and 2.56
were both real and were the same colour against `--surface` and against `--page`. Dark was
already over the line at 3.45, so only light moved -- `#9A9A9A` to `#8C8C8C`, the
**lightest** grey clearing 3.0 on both, because the token's job is de-emphasis and every
step darker spends some of it. Two tests guard it now, a floor and a ceiling, because a
token raised until it satisfies every rule has stopped doing its job.

`SegmentedControl`'s call-site fix stays and its comment stops claiming the token is
deliberately low. 3.36 is a floor for non-text and a segment label is text: two problems
shared one symptom, and neither fix was ever going to be the other's.

**Found** The loopback premise had rotted. The plan said `web-ui` was the only service not
bound to loopback; `web-api` was too, and it is the more serious of the two -- every
position and transaction behind one shared token. Both are bound now, and to **both
address families**, which is not tidiness: `0.0.0.0` implicitly binds `[::]` and
`127.0.0.1` alone does not, so on Windows a v4-only binding takes every client that
resolves `localhost` through a refused v6 attempt first. That is the defect Unit 41 spent
ten minutes of contract-suite timeouts on while an IPv4 probe reported the port healthy;
`postgres` already carried the fix and the comment.

**The `fx_rate` key was the one that needed a decision before a migration.** Putting `src`
in the primary key lets one `(base, quote, rate_date)` have two legitimate rows -- and all
three reads ordered by `rate_date DESC` alone, so Postgres would have returned whichever
it reached first. A wrong exchange rate on the figure section 6 names as the easiest thing
to get wrong in a multi-currency portfolio, decided by row order, invisible to every test.

So `FX_SOURCES` is a declared preference order rather than "the freshest `as_of`": both
look deterministic and only one is, since the newest fetch depends on the order the poller
happened to run. `rates_between` needed more than an `ORDER BY` -- its dict keyed by
`(pair, day)` keeps whichever row arrives last, which is row order reached through a data
structure, so it takes `DISTINCT ON` too.

**Left** `FX_SOURCES` has one member and buys nothing today; the measurement in
`ingest_poll.fx_through` says the collision it guards against has never happened here. It
is insurance bought before the fire, and the honest description of its value is that the
next provider is added by editing a tuple rather than by discovering a wrong rate. The
`--fg-subtle` raise was not re-measured in a browser -- the ratios are computed from the
token values, which is what the test does too.

## Unit 61: the flag with ten readers and no writer, and the rule that would have stopped firing in silence

**Built** `POST /v1/instruments/{id}/deactivate`, and the first writer
`instrument.is_active` has had since migration 002. Ten reads filtered on that flag and
nothing could set it, so every one of them had only ever run in the direction where it
was true. Three are what a deactivation is for -- `aliases_for` **is** the streamer's
subscription list, `ingest_poll` reads the same function, `active_currencies` narrows the
FX pairs -- and the first takes effect at the next reconnect while the second is
immediate, which is `live_after_restart`'s limitation on the way in, symmetric on the way
out.

**Found** The consequence nobody would have looked for is `alias_count`: it counts with
the *same* filter `aliases_for` uses, deliberately, so switching an instrument off
**frees a slot against the feed's symbol cap**. The deactivate door changes what the
create door accepts, which is why they are one section 8 row.

**The defect this unit exists to have prevented** is in the alert fan-out. All three
queries in `store/alerts` joined `AND i.is_active`, so a deactivation would have removed
a rule from the worker's result set: evaluation stops, the state machine freezes at
whatever it last was, and `get_alerts` goes on listing the rule because it is rule-first.
Nothing anywhere says anything. That is the danger
`test_an_unknown_metric_is_refused_rather_than_assumed` names and the reason the account
dimension did not narrow this fan-out either. The rules stay, carry the flag, and are
refused as `instrument_inactive` with a log line and a sentence on the page.

`INSTRUMENT_INACTIVE` is a verdict `evaluability` returns and `capability` **cannot**.
Capability is a decision table over what the codebase has written and must not move when
data does; `is_active` is a column. So `CAPABILITIES` stays the closed six and
`EVALUABILITY_VERDICTS` is a closed seven -- and `_SKIP_MESSAGES` asserts against the
second, because asserting against the first is exactly what would let the new verdict
arrive with no sentence and turn a refused rule into a dead job.

**A plan revision, taken with the user.** The plan said to add a refusal token to
`SCOPE_UNAVAILABLE_KINDS` where `resolve_symbols` stops resolving. Building it showed that
would contradict the same decision's other half: those three endpoints back the holding
page, the P&L scope and the price series, so refusing hides a held position -- while
`/holdings` goes on listing it and linking there, a row navigating to a page that denies
the thing it came from exists. Nothing about a deactivated instrument is uncomputable.
`resolve_symbols` stopped filtering instead, and the state is a **label**:
`HoldingOut.instrument_active` and `holding-view.inactiveNoticeKey`.

The boundary gate caught something the previous unit left: it is parametrised over a
declared map of modules, so `user.py` -- the most personal-data-carrying router on this
API -- was guarded by nothing until it was written down. Both it and `deactivate` are in
the map now, and `deactivate`'s entry records that this write is **not user-scoped at
all**: `instrument` has no `user_id`, so switching one off stops fetching it for
everybody.

**Left** No way back. `is_active` now has one writer and it only writes `false`;
reactivating is an `UPDATE` by hand, which is the shape re-opening a closed account is
still in. The frontend has no control for any of it -- the endpoint exists and nothing
presses it. And a deactivated instrument's price simply ages through the existing
freshness states rather than saying it has stopped being fetched, so a reader who does
not open the detail page sees a stale price and not a switched-off feed.

## Unit 60: the address every notification has been going to, which nothing could see or change

**Built** `GET` and `PUT /v1/user/contact`, a card on `/settings`, and the **first write
`app_user` has ever had** outside migration 012's seed. `domain/contact` owns what a
typed address has to satisfy, `services/user` owns the three outcomes, and
`store/users.set_email` is a plain `UPDATE` -- `app_user` is not on section 6's
append-only list, and the precedent is `account`, which is why closing one is an `UPDATE`
while correcting a `txn` is a row. Nothing computes from a previous address, so keeping
one would be keeping personal data for no reader.

**It is deliberately not a sixth preference.** The five cards each carry a tier, because
a preference can be *inferred* and a prompt has to know the difference between "they said
this" and "we guessed". An address has nothing to infer, no tier, and no business in a
prompt -- so it is a column on `app_user`, its own module on both sides, and its own card
outside the row where a missing tier line would read as provenance that failed to load.

**Found** The address was never missing, only invisible: `email` came with migration 002
and every alert and report mail has been addressed to `dev@localhost` since. The card's
first render shows exactly that -- and the form would **refuse** it, because the domain
has no dot. That is correct and is asserted rather than left to be discovered: the seed is
a sink for MailHog, not a person, and the two should not be interchangeable.

The check is generous on purpose. RFC 5322 admits quoted strings, comments and bracketed
literals, and the only evidence an address works is a message arriving at it, so the bar
is "refuse what is certainly a typo". Being generous is the safe direction: a rejected
good address locks somebody out of their own notifications, while an accepted bad one is a
bounce, which is visible. It does not case-fold, because the local part is case-sensitive
per RFC 5321 and folding changes the address rather than tidying it.

**A mail already queued keeps the address it was enqueued with**, and that was true before
this unit rather than decided by it: `store/alerts` joins `u.email` on the rule fan-out and
`build_message` reads `to` off the payload. Made explicit and guarded structurally --
`inspect.signature(build_message)` names one parameter, so "look the address up at send
time" is not a change somebody could make without changing the signature. Through
`inspect` and not the source text, which a docstring satisfies.

`unchanged` writes nothing, asserted on **`xmin`** rather than on the stored value: a value
assertion passes for a write that stored the same string, and a reload that re-posts the
form must not read as a change.

**Left** No verification of the address -- nothing sends a confirmation, so a typo that
passes the check is a delivery failure nobody is told about. `ContactOut` is a document
with one field rather than a bare string precisely so a `verified` flag can join it. The
other two `app_user` columns, `base_currency` and `timezone`, still have no writer and are
hardcoded in `try_agent_turn.py`.

## Unit 59: the chat rail becomes a reader's choice, and a test that had been green on a rail that no longer existed

**Built** The chat rail is draggable and remembers its width. `lib/rail-width.ts` owns the
default, the bounds and the shell arithmetic; `app/layout.tsx` reads the cookie into
`--rail-w` so the width is right in the **first paint** rather than applied by a script;
and `RailResizer` is the first drag interaction in this codebase, following `AutoRefresh`'s
shape -- it reads the pointer, and the clamp is a pure function with a test. The pointer
sets the custom property directly, so the rail tracks the cursor with no React render, and
one server action commits on pointer-up rather than one per move. It is a `role="separator"`
with arrow keys before it is a drag, because a resize handle that answers only to a pointer
is a control that looks available and cannot be reached.

The cookie follows `panels.toggled`'s discipline: **nothing is stored at the default**, so
the default can move later without every stored value becoming a lie about what the reader
chose. A width outside the bounds is clamped rather than discarded -- it was a real choice,
and the nearest width the shell can draw is closer to it than 420 is.

**Found** `tests/table-widths.test.ts` had been asserting that the shed column tier fits in
the tightest container the shell can produce, and computing that container as
`1280 - 132 - 320 - 32 - 26`. The rail had been **420** since a reader called 320 too small
to use. The test kept subtracting 320, and passed -- because the error made its bound
*looser*. Measured against the browser, the real state is `table 731px in 670px`: the
layout had not satisfied that assertion for some time and nothing could say so. The
constant's own docstring already records fixing this same defect once, when the nav rail
was modelled at 38px against a docked 132.

The fix is not a better literal. The figures moved beside the default width and the test
derives the container by calling `contentWidthAt`, so widening the rail again moves the
assertion instead of leaving it behind -- confirmed against `measure_layout.py` at four
widths, including one where the rail is a stored 560 and the container is 690.

The bound now states the true thing: the shed tier **scrolls** below 1341, and 1341 is
measured (`731px in 730px` at 1340, `731px in 731px` at 1341). Clamping the rail so the
table always fits would cap it near 359px and undo the widening, so the trade is explicit.

Three sentences elsewhere quoted the stale container -- `globals.css`, `AppShell` and
`PnlScope`, all saying "794px at a docked 1280" and all marked *measured*. `AppShell` also
claimed the figures had been "re-measured after the change"; they had not. One of them was
carrying an argument its own numbers contradicted: `PnlScope` says eleven 32px segments
want 770px and so cannot be a segmented control, against a container it called 794px --
where they fit. At the real 670px the argument is sound. Correcting the figure repaired the
reasoning.

`lib/money.ts` gained `wholeNumber`, the **first use** of the exemption its header had been
holding open for years -- a cookie width is not money, never becomes money, and is still a
string that has to become a JS number in the one file allowed to do it.

**Left** The rail's maximum is derived from the full column tier at a 1920 viewport, which
is a choice inside a derivation: a viewport-dependent maximum would be more correct and
would make the bound something only the client knows, handing back the first-paint problem
the cookie exists to avoid. The drag itself is not covered by an automated test -- vitest
is node-only here, so the clamp is tested and the pointer arithmetic is not.

## Unit 58: the two steps nobody connected, and a refusal that was one answer for two causes

**Built** A link from the open transaction form to the instrument form, and three
separate answers where the form cannot be drawn at all. Buying something the dropdown
does not offer has always been two steps; nothing on the page said so, and the only
sentence about the pair pointed backwards -- `instrument.add.outcome.created` tells you
*afterwards* that you can now pick it. `addOpenKey` is the one spelling of a disclosure
control's label, so the way out of a dead end wears the same words as the button on the
closed panel rather than a second phrasing of the same offer.

**Found** The complaint was "the dropdown only offers what you already bought", which is
literally untrue -- it offers twenty instruments including five nobody holds -- and the
structural half behind the feeling is worse than the copy. The panel's three buttons are
replaced by a single close link the moment any form opens, so the control that adds an
instrument is **off screen at exactly the moment a reader scrolls the selector and does
not find their symbol**. No amount of wording fixes a control that is not on the page.

The second defect was in the same file and had the same shape one level down. "There are
no instruments or no accounts to enter a transaction against" is one sentence for two
independent causes, joined by an `or` a reader cannot resolve, naming neither remedy --
this codebase's own rule that a refusal is not one answer, broken in miniature.
`nothingToEnter` is three answers, each pointing at the form that fixes it, and the two
counts stay separate in its signature because a boolean argument would be the same merge
taken one step earlier, where no test could see it.

**Left** The dead-end branch was not driven live. Producing it means emptying the
development catalogue, and the both-empty case is unreachable with seeded data at all;
the decision is covered by unit tests and five mutations, its rendering is not. The
transaction form still cannot be reached from the holding detail page pre-filled with
that symbol, which is its own entry in [status.md](status.md).

## Unit 57: a preference that is a number, and the one figure no tool transcript can vouch for

**Built** `risk_tolerance` stops being one of three words and becomes a whole percent
between 1 and 100: the peak-to-trough fall somebody is willing to hold through.
Migration 030 translates nothing -- active string rows are superseded, proposed ones
are **rejected** because an offer that can still be accepted would raise inside a
request, and `ensure_all_defaults` writes the fresh `default` row at the next worker
boot. Mapping `moderate` to 20 would have kept the tier, and a tier is a claim about
evidence: nobody ever filled in a form saying 20.

`_normalise_number` refuses floats, bools and anything out of bounds, so `20.0` and
`20` cannot both be stored and make `unchanged` answer wrong. `min_value` and
`max_value` travel on `PreferenceOut` beside the length caps and the form's `min` /
`max` are set from them; `value` admits `int` on the wire, the one shape here that is
not a string, because it is a whole percent `jsonb` holds as an integer and not money.
The prompt renders it with its unit (`_KEY_UNIT`), `/settings` gets a `NumberControl`,
and `chat@5` / `report@3` follow the segment's new wording.

The number's first consumer is `alerts-view.drawdownDefault`: somebody who said they
can hold through a 25% fall opens the drawdown rule form with 25 in the box, and the
form says so rather than pre-filling in silence. Attributable tiers only, portfolio-
scoped rules get nothing. A preference nothing reads is a preference nothing can be
wrong about, and that is the whole argument for the key being a number at all.

**Found** A numeric preference is a figure `verify` has nothing to check against.
`risk_tolerance` reaches the model in the system prompt and appears in no tool
transcript, so "your 20% drawdown limit" -- which quotes what the reader typed into
settings -- harvests as an ungrounded number and takes the prose down with it. Until a
preference held a number this could not arise: a word is nothing for that module to
check. `verification.stated_from` is the third whitelist source and the only one that is
not a tool, and it reads `ATTRIBUTABLE`: a tier that may not be attributed may not be
quoted, and `bool` is refused ahead of `int` for the reason `harvest` gives. Off the
frozen snapshot, never a live read, or a preference changed mid-turn makes a correct
answer unverifiable.

Nothing tied a marker's operand to its quote. With three words that barely mattered;
with a percent it is a real sentence beside an invented number -- a fabricated figure
carrying a genuine receipt, which is worse than an obvious lie because the receipt
checks out. `value_not_quoted` closes it and `_quotes_number` bounds the match on both
sides, so a proposal of 2 is not satisfied by the 2 in "25%".

Two test fixtures built `PreferenceEntry` directly and stayed green while holding a
value the normaliser now refuses -- a fixture that bypasses `normalise` cannot go red
when the value space moves, which is the property that made it worth writing the
contract tier's version by hand. Six contract tests did fail, and they were the six
that go through a route or a service. Two of them asserted `str(before) in system`
against a JSON system prompt full of dates and prices, which is a substring test that
answers about one of those; both read the rendered `risk_tolerance: N%` line now.

And `PreferenceBody.value` still described "a choice, a list of exclusions, or free
text" after `openapi.json` had been regenerated. The drift gate compares the committed
file to the code and both carried the old sentence, so a description can go stale in
both places at once and pass. Prose in `openapi.json` is API documentation and no gate
reads it.

**Left** `tests/unit/test_preferences.py` still builds one `default`-tier fixture on
the retired vocabulary; it passes for the reason above. `settings-view.asNumber`
answers `null` for a leftover string so a card cannot render as a preference nobody
set -- defence rather than a path, since the migration leaves no such row. And the flow
between the two surfaces is one way: a rule whose threshold the reader edits writes
nothing back to the preference it started from.

## Unit 56: four rounds of reader feedback, and three defects the layout tool cannot see

**Built** The three write entry points on `/holdings` wear `buttonClass()`, adding a
transaction taking the brief's one `primary` per view. The chat composer moved to the
bottom as a band rather than a card and the stack stopped being reversed in the same
change -- the rule is that the answer to the question just asked sits against the
input, so the two follow each other. The rail is 420px, `nav.chat` and `chat.heading`
are one word, the transcript scrolls itself and stops following when the reader scrolls
up, and `<button>` gets a `cursor: pointer` rule in `@layer base`. Realized P&L takes
the money channel through `ledgerToneClass` and not `pnlToneClass`, because nothing in
a realized figure came from a price; the portfolio's `total_realized` deliberately does
not, since that sum is taken unconverted. The price and P&L charts became one block
with the P&L series as a native `<details open>`, one range control, and a disclosure
that wears a control's clothes.

**Found** The reader could not find where to change a holding, add an instrument or
open an account. All three existed, on one page, as small underlined phrases in a panel
header -- the entry point to every write this product has, rendered as chrome.
`Button.tsx`'s own docstring already recorded that defect happening once.

`measure_layout.py` cannot see a whole class of this. Its overlap check **excludes
absolutely positioned elements**, on the stated reasoning that overlap is what position
exists for, and every tick label on every chart here is absolutely positioned -- so it
reported a clean page at every width in both locales while a date label sat on top of
the chat rail. A person looking at the screen found it.

`buttonClass("secondary", "h-7 w-7 px-0")` rendered an empty box: `SHARED` carries
`px-3`, the appended `px-0` has the same specificity, and which wins is decided by the
order Tailwind emits them rather than the order they are written. 28px of button minus
24px of padding left 4px for a glyph. Twice a negative margin widened a box past its
container and put the padding inside the widened box -- `-mx-3` on the composer, then
`-mr-2 pr-2` on the transcript eight lines below a comment describing the first.
Tailwind v4's preflight has no `cursor` rule for a button where v3's did, so half the
controls pointed one way and half the other, which reads as some of them being dead.

The two charts were the same picture. Where quantity does not move inside the window,
unrealized P&L is an affine transform of the price -- the same curve against a
different axis -- and against the demo ledger at the default range **12 of 16 holdings
were literally identical**. The four that were not are what the second series is for.
Also: the three suggested questions were always the same three and two of them named
one coin; and `board.ts` already had a `MISSING` which is a `freshness` state, so
comparing a formatted money string against `"missing"` was a branch that could never be
taken.

**Left** `/chat` overflows the page by 6px, because the top bar is `py-2` around a
wrapping flex row and measures 54px at 1440x900 against the 3rem `AppShell` assumes.
Written down rather than tuned: a figure fitted to one viewport is wrong at every other
one.

## Unit 55: the price chart, and the baseline that cannot always be drawn over it

**Built** `GET /v1/bars/{symbol}` and the price chart the holding page's brief had asked
for. The slot had held the unrealized-P&L series, labelled as what it was rather than
dropped under the price chart's heading; both are on the page now, because a price
series and a P&L series answer different questions and one is not the other drawn
smaller. `get_bars` was **absent rather than stubbed** until a page asked for it, and it
needed no new store function -- `bars.daily_closes` already takes `adjust_kind` as a
keyword, which is the rule every reader of that table follows.

The series is `raw`, and that is the only decision this endpoint makes: valuation marks
against `raw` and returns read `back`, and a price chart is the first thing here that is
neither. `back` is continuous across a split and is not a price anybody could have paid.
`plotSeries` gained an optional mark, projected by the **same scale as the line** and
dropped rather than clamped outside the drawn domain, because a line pinned to the top
of the box says the cost was the window's high.

**Found** The average cost cannot always be drawn over the price. NVDA's 10:1 of
2024-06-10 takes the raw close from 1208.88 to 121.79 in a day while the ledger's
average is post-split at 92.39, so the line says a position was deeply underwater for
eight months. The prices are right and the average is right; the comparison is not. The
baseline is withheld and the chart still draws, which is this codebase's usual shape.
The split is read out of the ledger rather than inferred from the prices -- a ratio test
against `back` catches every dividend too, and the threshold that would separate them is
a magic number standing where an exact fact was available.

Two defects the rendered page found, both copy asserting something that is not there.
AAPL over one month said "the dashed line is your average cost" with no line: 250.55 is
below a month of trading, the mark was correctly dropped, and the sentence was left
describing it. KO said "your average cost is 0.00" -- it is the fully closed position,
and zero is not a price anything traded at, so a closed holding has no baseline at all.
That is `absent` and not `withheld`: nothing objected, there is simply no average. The
first version of the projection did the arithmetic in the component with
`Number.parseFloat`, which eslint refuses outside `lib/money.ts` and was right to.

**Left** No `account` parameter, and the absence is the design: a price is a fact about
the instrument, so a scoped series would imply prices differ per account and
`not_held_in_scope` cannot be true of a price. `test_gates.py`'s map is widened with
that written down, because it is a different answer from every other handler in the
module.

## Unit 54: the boundary the prompt was carrying alone, and a verdict with the words taken out

**Built** Two sections of the system prompt -- what the assistant is not for, and the
verdict it does not give -- and then the code that enforces the second, because this
project's own rule is that a prompt may only ask for what something checks.
`directional_findings` had run on every notification and report since Unit 28 through
`verify_within`; `verify()` never called it, so chat -- the one channel where somebody
can ask for a recommendation, be refused, and ask again -- was the one channel where the
boundary was prose. `verdict_findings` is a second function and not a parameter on the
first: one reads the answer alone and one cannot work without what was asked.

**Found** Wiring the existing check unchanged would have made the product worse.
Measured on eight real answers from a live turn, three failed and **every one of them
was a correct refusal**: on a report nobody asked anything, so "sell" appears only when
it is instructing, while an answer to "should I sell NVDA?" has to name what it is
refusing. Meanwhile the leak this was wanted for -- a bare "yes" to "is my portfolio too
concentrated to be safe?" -- carries no phrase at all. Unchanged, the guard would have
withheld every good refusal and published the one bad answer.

Shipped, it withheld a correct answer on its first real thread: "did I ever sell any of
it?" answered "Yes, you did sell some of your AAPL shares" and blocked on `sell`. The
exemption covered refusals only, and a refusal is not the only way an answer has to use
the word. The rule the distinction actually rests on is that **an imperative has nothing
in front of the verb** -- an auxiliary, an infinitive marker, a negation or an article
makes it a mention. Chosen against the alternative with data rather than by argument:
eleven correct answers and seven real violations, the lead-word rule 11/11 and 7/7,
dropping the bare verbs outright 11/11 and 5/7.

The bare verdict needs the question, and only the question tells the two apart: "no" is
exactly right for "do I hold TSLA" and a verdict for "is my NVDA position too big". No
seam moved -- the hook already receives the whole `TurnContext`. The first version of
the answer side asked that a judgement come with a figure, and live traffic falsified it
inside this commit's own working tree: the model answered "No" and appended the HHI and
the top weight, and a verdict with arithmetic under it is still a verdict.

And a turn that produced nothing was being recorded as a short successful one. A
response asking for no tool and carrying no content took the answering branch,
verification passed on the empty string -- no number is unsourced and no phrase is
directional, which is exactly what a clean answer looks like -- and the run was written
`completed` with no `message` row behind it. Seen on qwen3.5:4b's thinking pass: 537
output tokens, empty content. Section 6 already refuses that shape for budget
exhaustion; this is the same shape through the one door nothing was watching.

Separately and unrelated to any of it, `ES >= VaR` was broken by float division on a
flat tail: `sum(tail) / len(tail)` lands one ulp on the wrong side and `_out` quantizes
the pair to neighbouring eight-place decimals -- es 0.11499942 against var 0.11499943.
Hypothesis found it on a new seed and cached the counterexample, which is how a test
that had always passed became one that always failed.

**Left** A verdict phrased as description is not caught. The vocabulary of evaluation is
open and a wording outside both lists gets nothing -- the prompt carries the rest, which
is the honest split rather than a claim of cover.

## Unit 53: a local model measured rather than reasoned, and a default no container could use

**Built** qwen3.5:4b in `KNOWN_MODELS` and `budget.PRICING` -- pricing first, because
`Budget` prices the whole chain before the run opens and `cost_of` raises on a model it
cannot price, so the other order has a commit in it where the provider cannot start.
`DEFAULT_MODELS` is deliberately untouched: the chain stays qwen2.5:7b then qwen3:8b and
this is reached by naming it in `LLM_MODEL`, which is how the 14B entry has always
worked. Plus the README quickstart a fresh clone actually needs.

Measured rather than reasoned, the way this file's table always has been: 3.16GB of
weights, and at `num_ctx` 16384 it sits at 5.98GB resident with 100% of it in VRAM, read
off `/api/ps`. That is below qwen2.5:7b's 6.3GB at the same window, so it is the first
entry that leaves headroom rather than filling the card. A warm three-tool turn finished
in 19.1s against chat's 45,000ms; the same turn cold took 45.9s and was recorded
`budget_exceeded`. Cold load is the whole difference.

**Found** `OLLAMA_BASE_URL` was *set* in `.env.example` rather than left blank, and that
one uncommented line meant no container could ever reach Ollama. The value is right for
a shell and wrong for a container, `compose.dev.yml` carries the container's answer as a
`:-` default, and `:-` only fires when the variable is unset -- compose interpolates
`.env` before its own default can apply. Two comments described the split correctly, in
`settings.py` and in `compose.dev.yml`, and neither could prevent it: the mechanism that
decides is interpolation order, and neither file is where that is visible.

The quickstart ended at an empty board. No migration seeds `txn`, because a seed
migration's `downgrade` would have to be `DELETE FROM txn` -- the first thing to break
the invariant the table exists to hold -- so the ledger is a data file and a loader, and
both were documented only in `operations.md`. The one path a stranger takes was the one
path that did not work, and it failed silently: every service healthy, `/readyz` green,
nothing in any log, and a page of zeros that reads as a broken product rather than an
unseeded one. `INTERNAL_API_TOKEN` moved into the first block for the same reason -- an
unset token 401s the UI's own server-side fetches, which is a whole application
rendering nothing from a variable the old quickstart never named.

Two costs are the model rather than the wiring. It writes the annotation grammar
unreliably -- `pct(x)` with one argument where the operator takes two -- so an answer
carrying several derived figures is withheld by `numeric_verify` rather than published,
which is the guardrail working and the answer still lost. And with thinking on it can
spend a whole output budget reasoning and return empty content, which Unit 54 turned
into an outcome.

**Left** The default chain is unchanged, so nothing reaches this model unless somebody
names it.

## Unit 52a: the input this page never had, and a removal the schema would not let be a delete

**Built** `/alerts` could list rules and acknowledge them; every rule in the database
had been written by a migration, so there was no create path anywhere -- no store
function, no service function, no route -- and the page's own docstring said why, naming
a blocker migration 029 had answered one unit earlier. The form and the docstring are
both fixed here.

**Removing a rule is retiring it, and the schema decided that rather than taste.**
`alert_state` and `alert_event` both reference `alert_rule(id)` with no `ON DELETE`, and
`alert_event.rule_version` is what says which threshold an alert three months ago fired
on. So `retire_rule` clears `is_current`, the row stays, and the partial unique index is
freed so the key can be written again -- with the version derived as `max(version) + 1`.
Only what can be evaluated may be created, and `CREATABLE_TYPES` is derived by calling
`capability` rather than by listing: a form that could write the rest would be a button
that makes something guaranteed never to fire, rendered as a rule being watched.
Ownership is read rather than assumed -- `create_rule` reads `all_accounts` and answers
`unknown_account`, which is the door Unit 51 left open.

**Found** `DELETE` on a rule the worker had already evaluated fails on
`alert_state_alert_rule_id_fkey`, confirmed the hard way while cleaning up after a live
test. The version collision appears only on the *second* create, which is the one nobody
runs by hand. The empty state was a dead end: it returned before the create panel, so a
reader with no rules -- the one who most needs to write one -- had no way forward. And
`_METRIC_RENDERING` held "is this a percentage" as the first element of a tuple in
`services/`; the form needs the same fact, and a second copy fails silently -- a form in
percent against a mail in ratios writes a rule that fires a hundred times early and a
notification that correctly says so. It is `domain/alert_rules.METRIC_IS_PERCENT` now.

**Left** Thresholds and both ids cross the wire as digit strings, so nothing on this
path had to reach for `Number()`. A third rule type gaining an evaluator opens the form
with no edit here.

## Unit 52b: a page that does not go stale while somebody is looking at it

**Built** One auto-refresh island, on the three pages whose data moves and on neither
`/reports` nor `/settings`, because a frozen report is a frozen report. Confirmed off
the rendered payload rather than from the imports.

It owns the clock and nothing else, which is section 8's rule for a live figure on a
page that otherwise ships no client JavaScript, read as narrowly as it can be:
`router.refresh()` re-runs the **server** component, so every number is still produced
by the same render path as the first paint. A client-side fetch would have introduced a
second way to compute a figure, which is what this project spends its layering on
avoiding. `/` and `/holdings` shipped zero client JavaScript, and giving that up was
decided rather than drifted into -- a page whose prices move and never change is worse
than three kilobytes of clock.

**Found** Every page was `force-dynamic` and correct at the moment it rendered, and
nothing ever re-fetched: a board left open through a session showed the opening price
all afternoon under a freshness label that was itself stale. `as_of` said so honestly,
which is the only reason that was a wart rather than a lie.

Two conditions, both for a failure that happens rather than one that could. A hidden tab
does not refresh, or a dozen forgotten tabs poll the API once a minute each for a reader
looking at none of them -- and returning to a tab refreshes immediately rather than
waiting out the interval, because an hour-old tab is the staleness this is for. A
focused form does not refresh either: `/holdings` and `/alerts` both carry forms now,
and a re-render underneath somebody typing is the data loss nobody can report -- they
typed, it went, and nothing recorded a failure. React would probably preserve an
uncontrolled input through a patch, and "probably" is not the standard for a half-entered
transaction.

**Left** The decision is `lib/board.shouldRefresh` and not two conditions inside the
island, for the reason `vitest.config.ts` is node-only: a condition written in a
component is a condition with no possible test. `REFRESH_SECONDS` lives in `lib/` for
the reason `LiveDuration`'s docstring records -- a server component importing a
non-component value from a `"use client"` module gets a client reference rather than the
value.

## Unit 51: the account an alert rule is about, and a sweep that reached only the tiers that had been run

**Built** `schemas/alert_rule.v2.json`, migration 029, and the two halves either side of
it: the account goes into the rule's `spec` and becomes required, and then it reaches a
reader. In `spec` rather than in a column is what keeps it cheap -- one rule belongs to
one account, so `(rule, instrument)` still identifies an alert, `alert_state` is not
widened, `events_for`'s `IS NOT DISTINCT FROM` is unchanged and existing `/alerts` URLs
keep resolving. `services/alerts._account_of` is the enforcing copy of that schema,
because the project carries no `jsonschema` dependency and the document can refuse
nothing by itself: required for every instrument-scoped type and **forbidden** for
`metric_threshold`, whose metric has no account dimension at all.

`cost_basis` joins `EVALUATED_REFERENCES` with it, and that is the reason the two landed
together. `prev_close` and `day_open` are pure price comparisons, so a rule fires at the
same instant under every account and the account is a label; cost is folded per account,
so one price gives two answers -- 90 against an average of 100 is 10% and against 200 it
is 55%. The fold runs once per (user, account, day) for the whole run, counted by a test
rather than trusted, because a cache keyed on the wrong thing still returns the right
number.

The fan-out is deliberately **not** narrowed to what the account holds: a rule that
vanished from `/alerts` the moment its account emptied would be indistinguishable from
one being watched. Two fields cross the wire, and the second is not decoration -- an
`account_id` that resolves to no name is a broken reference, and with a single field it
would render as the portfolio-scoped answer, the widest available claim drawn from the
least information. Names come from `all_accounts` and never `accounts_for`, or a closed
account loses its name and closed becomes indistinguishable from deleted.

**Found** Making a field required sweeps only the tiers you run. `account_id` invalidated
every seeded instrument-scoped spec; sixteen unit and contract tests went red, were
fixed, the gate went green and four commits shipped -- while `tests/e2e/conftest.py` kept
writing accountless rules, because that tier had not been run. The walking-skeleton
acceptance then timed out after four minutes waiting for `FIRING`, with the worker
logging the reason once a minute. The gate had said so: `SKIP pytest e2e | not
requested`, and under it `Skipped checks did NOT pass -- they did not run`. What a person
carries away from that screen is `15 passed, 0 failed`. The shape of the lesson is that a
change invalidating **data** rather than code is invisible to every type checker, and the
only enumeration is every place that writes the thing.

`_read` dispatched on the reference as `if prev_close ... else <day_open>`, correct only
while `EVALUATED_REFERENCES` held exactly two -- a third would have gone down the
`day_open` arm and produced a wrong number with no error. A position folded to flat keeps
a real `avg_cost`, so a closed holding reported a drawdown against it for ever: missing
is not zero, one layer in from where this project usually states it. The plan's
"assign existing rules to the account holding the instrument" does not survive the
schema, because `alert_rule` has no `instrument_id` and the data lands in the ambiguity
anyway -- BTCUSDT is held by two accounts. And `test_agent_tools.py` was green by luck,
taking its rule from `WHERE is_current LIMIT 1` with no `ORDER BY`.

One thing worth keeping from how the e2e failure behaved: the worker degraded correctly.
One `ERROR unusable alert rule, skipping` per evaluation, every other rule still
evaluated, no dead job -- the branch `_rule_from_spec`'s try block exists for, never
exercised against a real running worker until then.

**Left** `_account_of` checks that an account id is *present*, not that it belongs to
this user; today a foreign id surfaces as a null `account_name` on the page, and the
write door is where it should be refused -- which Unit 52 built. Three expired refusals
remain (`vol_normalized_drop`, `trailing_high_n`, and the two benchmark metrics), and a
notification body still does not name the account.

## Unit 50: three deferrals whose premises had expired, and a refusal that was one word for two facts

**Built** An audit of everything outstanding, then the items in it that needed no
decision. The equities probe judges tick age again: `expects_continuous_ticks` is
True for Finnhub, and the new input is a separate question -- `stream_status.market_open`,
read at the probe where "now" lives, so `tick_fault` stays pure.
`/metrics` reports the quantity the last-price guard rejects, kept apart from the
rejections that carried none. And the guard itself returns a closed three:
`OUT_OF_ORDER` reaches the minute bar, `DUPLICATE` does not, and `supersedes` is
derived from the verdict rather than being a second rule. Also the gates -- the
unit and e2e rows read pytest's tally rather than its exit code, `tests/unit/conftest.py`
makes that tier hermetic, and `--e2e` ran for the first time: 16 passed, 0 skipped.
Eight `report_narrative` jobs that had gone `dead` under a payload the code has since
fixed were re-driven, which is the only route there is -- `dead` is not undone by
redeploying, and there is no product entry point for it: `facts_ready` 13 to 5,
`published` 17 to 25.

**Found** The refusal was one word for two facts, and it cost 20% of the US equity
feed's ticks and 20.1% of its quantity, measured in session. Earning `DUPLICATE`
needs an identical `(as_of_ms, seq)` with a real sequence number on both sides, so
a feed that sends none has no duplicates at all -- the sentinel lesson one level
up, which survived the fix to the sentinel because it lives in a different
comparison. Recovering those ticks made `_OpenBar.add` wrong: `close` was set
unconditionally and `open` once at bucket creation, correct only while the guard
admitted monotonic ticks. Three comments justified the silent equities probe by
`market_clock` not existing, four units after it landed. The probe's first version
published every venue in the database, so CRYPTO made the equities record answer
"in session" at any hour and the check could never have fired; `TickPipeline` now
intersects with the subscription list itself. `Settings(_env_file=None)` isolates
from the file and not from `os.environ`, so the unit tier was not hermetic. Eleven
claims in the tracked documents no longer matched the code. And a 16-trade capture
had predicted rejected ticks carry disproportionate volume at 1.34x; at scale it
is 1.03x, so that was noise. And the mirror of the venue bug was sitting in the test
fixture: `status()` hard-coded the two US equity venues while its default source is
`binance`, so the test whose whole subject is that a silent feed must be caught was
green by having the check switched off -- and only between 09:30 and 16:00 ET, which
is when the work was verified in-container.

**Left** A reconnect that redelivers a *sequenced* batch is still refused as
duplicate and excluded from the bar -- the case that made splitting the verdict
worth more than folding everything in. The audit's twelve pending decisions are
untouched, and seven of them block work rather than opinion.

## Unit 49: the message a summary stands in for, and a compaction layer that only ran where nobody needed it

**Built** Compaction layer 3's second half: `context_retrieve` can now name a
`message` row by ordinal ref (`m7`), and the layer 2 summary block lists the refs of
the turns it replaced instead of declaring them unreachable. An `m` ref returns
`ref`, `role`, `content` and `is_evidence: false` with no evidence envelope, so
retrieved prose cannot launder an old figure into a verified fact.

**Found** Layer 2 was refusing at every checkpoint except the first. `core._folded`
appends the current question to `history` and `_append_repair` can add a second
message with no tool block, so `_this_turn_starts_at` (which matches by tool-block
id) left an odd `prior` list and the alternating-pairs check refused, blaming the
history's shape. Fixed with a `context.THIS_TURN` mark that
`summarize._thread_history` trims as a trailing run. Separately,
`conversation_id=conversation_id` in `api/v1/chat.py` was untested: set to `None`,
every unit test, contract test and live run still passed while every production `m`
ref would answer "no earlier conversation". Live: 58 turns and 116 refs compressed
from 88,649 characters to 324, with the model quoting message 1 back verbatim.

**Left** Persistence. `conversation.summary`, `summary_upto_message_id` and
`summarizer_version` still have no writer, so a long thread is still not cheap; that
is where the one-pass-over-the-whole-span decision gets revisited.

## Unit 48: a local model, and a truncation nothing in the response admits to

**Built** A third LLM provider, `LLM_PROVIDER=ollama`, running Qwen locally at zero
cost, with recorded fixtures under `fixtures/providers/ollama/` and
`Provider.key_field` widened to `str | None` for a provider with no credential.

**Found** Ollama silently truncates any prompt longer than `num_ctx` and returns
HTTP 200 with `done_reason: "stop"` and no error field; the only evidence is
`prompt_eval_count` stopping exactly at the ceiling, measured at a default window of
8,192. What is dropped is the front of the prompt: system prompt, tool contract, and
the rule that numbers come from tools. A second cut exists on the sum of prompt plus
generation, measured at `num_ctx` 4,096 with a 3,638-token prompt and a 1,537-token
answer. The resulting `TruncatedPrompt` guard nearly made both compaction layers
unreachable: this tokenizer is more efficient than bytes-over-four by a measured
0.593, so the 16,384-token guard fires at about 27,300 estimate units, below the
30,000 `DEFAULT_COMPACT_THRESHOLD`. Fixed with `LLMClient.context_budget` and
`compaction.threshold_for(client)`.

**Left** No change to `MODEL_SAFE_USER`, and no automated tests calling the live
local model -- CI has no GPU or network, so tests replay recordings.

## Unit 47: compaction layer 2, and the cap that made it unreachable

**Built** The reversible summary layer: `summarize.eligible_turns` replaces
prior-conversation messages with a model-written summary, gated by `domain/summary`
(no digits, no Chinese numerals, no bracketed refs), with one repair attempt and
then a no-progress report.

**Found** At `domain/threads.MAX_TURNS = 20` layer 2 could never run. Measured over
a real assembled prompt: twenty turns plus the two 32KB results layer 1 keeps reach
24,842 tokens, five thousand short of the threshold, so the summarizer, its prompt,
its gate and its repair path would all have shipped unreachable. `MAX_TURNS` is now
60, pinned by two tests -- history alone under the threshold, history plus
unclearable results over it. Three seams moved: `Compaction` carries `Usage` back so
the summarizer call is billed to the same `agent_run`; the compaction hook moved
inside the wall deadline so a provider hang is not reported as the driver's fault;
and a pass runs only one layer, composing both reasons when both decline.

**Left** Granularity (a pass summarizes the whole eligible span in one call),
persistence (nothing writes `conversation.summary`), and retrieval of a summarized
turn, since `context_retrieve` could not yet name a `message` row.

## Unit 46: the card stack, and a button behind a condition that could never be true

**Built** `frontend/lib/chat-stack.ts` plus `AnswerCard`, turning the single
`AnswerPanel` into a stack of per-turn cards; the stack and the thread it continues
live under one `sessionStorage` key written by one function, and the separate
`fin-assist.chat.run_id` key is gone.

**Found** `ChatClient`'s 429 recovery button was offered under `phase === "busy" &&
runId !== null`, but `ask` set `runId` to `null` four lines earlier, so the offer
had been unreachable on every path that could produce it since Unit 7b-1. Driving
the real page found a second defect no test could reach: a card restored from
storage mid-flight became the active card, which suppressed its status sentence in
favour of `ProgressTrail`, which renders `null` with no events -- so a card polled
for up to a minute rendered an empty body. Split into `cardState` (what a card is)
and `cardStatus` (what to say about it). Fifteen mutants were applied; the two
survivors were both the author's own claims, including a docstring asserting
`hourCycle: "h23"` differs from `hour12: false` when this Node renders both as
`00:05`.

**Left** The account scope on a card (no table carries an account column) and cost
gated on a settings preference (`PREF_KEYS` has no such member); persisted
cross-session history is blocked on a missing endpoint.

## Unit 45: a second turn on one thread, and three tests that proved nothing until they did

**Built** Multi-turn chat: `POST /v1/chat` accepts a thread id, reuses the
conversation, and appends messages at computed `seq`. Migration 028 records the
toolset and skill index versions on `conversation`, giving `skillset_version` its
first writer since migration 007 and refusing a later turn under a moved version.

**Found** Three tests passed on their first run and two would have passed with the
mechanism they name deleted. The proposal-cap test used two markers on one key, so
the `ON CONFLICT (user_id, pref_key) WHERE status = 'proposed'` index already
limited it to one proposal and the cap's `return` could be removed with no effect;
rewritten with two different keys it now fails when the cap is deleted. The
history-whitelist test needed three attempts before it discriminated -- only a
receipt carrying the number itself as a JSON leaf reproduced the failure. And
`domain/threads.py` claimed `MAX_TURNS` was measured when twenty wordy turns
assemble to about 8,350 tokens against a 30,000 threshold; the test now pins the
relationship rather than the number. Separately, `test_gates.py`'s chat check
asserted the word "user" was absent from the class source, which a new docstring
paragraph would have failed; it reads field names off the AST now.

**Left** The card stack (Unit 46), compaction layer 2, a thread list endpoint, and a
multi-turn eval -- `evals/harness.py` sets neither `history` nor `preferences`.

## Unit 44: two folding rules, and the fallthrough that folded a transfer as income

**Built** Folding rules for `transfer_in` and `transfer_out`, previously storable
but unfoldable, so one such row put `/`, `/holdings` and `/holdings/[symbol]` into a
whole-page refusal. `transfer_in` folds as a buy; `transfer_out` folds as a sell
without the realized-P&L line, since changing brokers is not a disposal.

**Found** `_apply` ended in `else: _dividend(state, txn)`, so widening
`FOLDABLE_KINDS` and `_EFFECT_BY_KIND` without adding a branch folded transfers as
income: a ten-share ledger with one `transfer_in` reported 1198 of realized P&L with
the position unmoved and nothing raised. `_apply` now names all six kinds and its
final `else` raises. A second defect was predicted in pre-flight: `REVERSIBLE_KINDS`
is an alias of `FOLDABLE_KINDS`, so `mirror_of`'s guard passed while
`_MIRROR_KIND[target.kind]` raised `KeyError`; the guard now reads `_MIRROR_KIND`
directly. `transfer_out` also needs `_price_of` even though it uses the price
nowhere arithmetically -- `performance._flow_of` reads `quantity * price + fee`, so
a priceless row reports a large withdrawal as a withdrawal of one commission.

**Left** A folding rule for `fee` (its sign is pinned by no CHECK and it is not a
position event), a transfer's counterparty (two rows with nothing pairing them), and
any change to the demo ledger.

## Unit 43: the account dimension's first writer, and a parameter that shared a name with the scope

**Built** Create and close for `account`, whose only writer since migration 020 was
that migration's three seeded demo rows. Closing is a read plus a conditional
`UPDATE` so that "no such id", "not this user's" and "already closed" stay three
outcomes rather than one boolean.

**Found** `CREATED_PARAM` was `account`, colliding with `?account=` the scope
parameter, so `addAccount` set the scope and then overwrote it with an outcome token
-- a create from a scoped page landed the reader on the combined view with every
figure about something else. No wrong number rendered, because `scopeFromParam`
refuses `account=created` as a scope, so the only symptom was a scope quietly
disappearing. Found by posting the form as a browser with no JavaScript would and
reading the `Location` header; the regression test asserts the whole parameter set
is distinct. A planned chip for a bookmark carrying a closed account's id was
written, found unreachable at all seven call sites, and removed, because
`board.scopeFromParam` already resolves an unmatched id to `null`.

**Left** A case-insensitive uniqueness index, because a `lower(name)` index has to
answer whether a closed account's name may be reused and that means replacing a
shipped constraint. Also renaming and re-opening, both the same lifecycle question;
and `clear_dev_seed.py`, dropped because the fabricated reference price it targeted
no longer exists.

## Unit 42: the correction the fold refused, and two defects only a running series could show

**Built** `POST /v1/txn/reverse`, writing a mirror row derived from the stored
target, plus pair removal in `domain/ledger`: `reversal_pairs` drops both halves
before `_in_scope` filters, so a corrected transaction is absent at every `as_of`.
Migration 027 adds a partial unique index making a second correction of one row
unwritable.

**Found** `fold_effect` stopped being a function of one row -- the same `buy` is
`increases_position` in an uncorrected ledger and `reversed` where a later row names
it -- so it now takes a `pairing` it cannot default, `FOLD_EFFECTS` went from six
members to eight, and `unmatched_reversal` took over the refusal from
`stops_the_fold(REVERSAL)`. Two further defects the unit suite could not see were
found by driving a live series. Corrections were dated today, and every windowed
read filters `trade_date` in SQL while the series ends at `settled_utc_day()`, so
the pair never formed and a back-dated mistake of 100 shares stood on 21 of 31 days
of a chart whose endpoints were both correct. And the oversell dry run ignored
corrections already in the ledger, refusing a legitimate correction because its
baseline still counted an undone sale -- a correct-looking refusal that nine passing
unit tests could not distinguish.

**Left** Correcting the other three `txn` kinds, which needs the mirror table grown
from four entries to seven, each a separate judgement. Chains and double corrections
go to `unmatched` and raise rather than resolving to a plausible net answer.

## Unit 41: a resident file that grew back to the size its split was for, and a backup whose check was the broken half

**Built** `scripts/check_doc_links.py`, a gate over 154 internal anchors across
seven markdown files that nothing had ever checked; `ARCHITECTURE.md` cut from
160,442 to 98,307 bytes with section 6's invariants unchanged to the byte;
`scripts/backup_db.py`, the first backup tooling in the repository; and
`compose.dev.yml` hardened with `restart: unless-stopped` and loopback port
bindings.

**Found** The doc-links gate found a shipped dead link on its first execution:
GitHub drops a dot rather than converting it to a hyphen, so an anchor pointing at
`#anything-a-process-does-before-_runloop-run` rendered, was clickable, and dropped
the reader at the top of a 3,547-line file. The relocation check ran three times and
failed three times, and caught ten units (1, 1.5, 2, 3, 4, 5, 6a, 6b, 6c, 11) that
existed only in the ledger about to be deleted. `textwrap` breaks on hyphens by
default, so the rendered section 4 split symbol names across lines and they were not
in the document at all. `pg_restore --list /dev/stdin` fails with "did not find
magic string in file header" because a custom-format archive must be seekable. And
the loopback hardening took the contract suite down: `0.0.0.0` implicitly binds
`[::]` while `127.0.0.1` does not, and Windows `getaddrinfo("localhost")` returns
`::1` first, so `check_all.py` went from 70 seconds to a ten-minute timeout while an
IPv4 socket probe reported the port fine.

**Left** `web-ui` on `0.0.0.0:3100` and `web-api` on `8000` are unchanged, since
binding the UI to loopback changes how a person reaches it. The script prints a
restore command rather than performing one.

## Unit 40: an instrument the seed never had, and a closed set of exchanges that was two sets that disagree

**Built** A create endpoint for `instrument`, whose every row previously arrived
through a migration, with a `domain/venues` table deciding which exchanges are
admissible, a quota check against `providers/finnhub.MAX_SYMBOLS`, and a
`backfill_instrument` job enqueued inside the create's own transaction.

**Found** There are two closed sets of exchanges and they disagree:
`domain/staleness` keys `{XNYS, XNAS, ARCX, CRYPTO, XSHG, XSHE}` while
`domain/calendar_data.VALID_THROUGH` covers `{ARCX, XHKG, XNAS, XNYS, XSHG}`. Both
absences are silent and fail in opposite directions -- missing from staleness gives
the most forgiving display rule and the strictest alerting one, missing from the
calendar makes `evaluability` refuse every rule on the instrument. `domain/venues`
therefore asks a third question: does this build have a provider? The alias-conflict
path also had to raise rather than return a token, because `insert_alias` is `ON
CONFLICT DO NOTHING` and a clean return would have committed an instrument with no
source. A test asserting `KIND in registered_kinds()` was measuring its own import
and stayed green when the handler import was deleted; it reads the AST now. Live,
the first backfill went `dead` because the worker container predated the handler,
and the unit broke its own tests -- `TSLA` and `IVV` were used as absent symbols and
were created by this unit's own verification, turning five tests from `created` to
`already_exists`. The first created instrument took id 7001 rather than 17, because
rolled-back contract inserts still consume `nextval`.

**Left** Re-running a failed backfill, which has no path out of the product; a
minute-bar backfill job; editing or deactivating an instrument; AkShare; a search
endpoint; and `search_instruments` as an agent tool.

## Unit 39: a hand-written transaction, and a subtraction the frontend is not allowed to do

**Built** The first API writer for `txn`, which had only ever been written by
`scripts/seed_demo_portfolio.py`, plus a no-JavaScript form on `/holdings` where
kind selection is a row of links and a query parameter. `external_id` is a
`crypto.randomUUID()` placed in a hidden field when the server draws the form, so
idempotency belongs to the rendered markup rather than the press.

**Found** The frontend cannot negate a decimal -- `lib/money.ts` is the only module
allowed arithmetic and both eslint and a CI grep enforce it -- so the form posts an
unsigned magnitude and `domain/ledger.signed_quantity` applies the sign, refusing an
already-negative magnitude that would double-negate a sell into a buy of the same
size. `ENTERABLE_KINDS` is asserted equal to `FOLDABLE_KINDS`, because a legal
`transfer_in` puts three pages into their fold-failure state with nothing red.
`check_entry` is stricter than the database: `need_px` omits `dividend`, and
`_dividend` reads `quantity * price`, so a priceless dividend folds as zero income.
`test_no_v1_endpoint_can_be_pointed_at_another_user` asserted `"BaseModel" not in
source`, a proxy that would have fired on correct work; it reads field names off the
AST now. Verification wrote a second demo row at 61,000 for a BTCUSDT bar that
closed at 78,992.75 -- 22.8% low, understating the demo cost basis by 179.93 USD --
and `test_demo_fixture.py` was green throughout because it reads the fixture file
and this unit opened a second writer into the same table.

**Left** Editing or deleting a transaction (a domain gap first: `fold_positions`
refuses a reversing row), an entry point on the holding detail page, a `note` field,
creating an account, `search_instruments` as an agent tool, and auto-refresh.

## Unit 38: an axis that was the point index, a fill that measured nothing, and a control that could not succeed

**Built** A real x axis, y ticks, a `--grid` token and point-labelled extremes on
the P&L chart; `PlotInput` as a union so a daily point carrying an `at` is
unrepresentable; removal of the `1H` range from the frontend `RANGES`.

**Found** The chart's x axis was the point index, so a withheld day was silently
closed up, the SVG contained no `<text>` at all, and the y domain was padded to
include zero so a profitable window drew as a band at the top. Fitting the domain
then broke the area fill, whose height meant distance from zero; the fill is now
anchored at the bottom of the box as a region tint, honest only while the y axis is
labelled. `niceStep` rounded the step up to the next candidate and collapsed on a
quotient just above one -- the live month ran 55,539 to 72,869, asked for 5,025,
missed 5,000 by half a percent and drew two grid lines instead of four. The y label
column was 80px against labels needing about 97px, positioned `absolute right-0`
with nothing clipping, so the overflow left the card silently. The panel subtitle
read "from daily closes" over every minute chart and had been false on every `1D`
since Unit 22. `1H` was removed because an hour means nothing for a portfolio
holding a 24-hour pair beside a US equity, so its refusal can never be lifted; the
backend still answers `intraday_hour` and its contract test still pins it.

**Left** The `available: true` with zero points case, which needs a new backend
refusal kind and both catalogues; auto-refresh, still owed and now unnumbered; a
chart library, since handing either installed one a `number[]` defeats the number
rules; and nudging an extreme label off the line.

## Unit 37: a legend swatch that identified nothing, and a palette that is measured rather than chosen

**Built** Eight categorical hues for `AllocationBar`, validated in both modes for
lightness band, chroma floor, colour-vision separation, normal-vision separation and
contrast, with `board.allocation` folding everything past the eighth into one
`other` slice.

**Found** The reported problem was that the allocation colours were too similar; the
measurement made it worse. `AllocationBar` cycled three neutral inks over thirteen
holdings, so one ink sat beside four different symbols and the legend swatch's claim
that colour identifies its row was false. The rule being obeyed, "hue is reserved
for the direction of money", was protecting the `--fg-up` / `--fg-down` pair rather
than the whole channel. `tokens.test.ts` grew three guards and one found a
pre-existing gap: the Tailwind-bridge assertion matched `--color-[a-z-]+`, so
numbered aliases matched nothing and an alias list skipping all eight new slots
would still have passed.

**Left** A ninth hue. With red and green excluded, no set of eight clears the floors
on all twenty-eight pairs, and a stacked bar is read on adjacent pairs only. Colour
follows rank rather than entity, so switching account scope can repaint a holding --
accepted over hashing symbols into eight slots, where a collision makes the legend
claim two segments differ when they do not.

## Unit 36: an envelope that was right and read as broken, and a page that dated one holding by another one's quote

**Built** `board.asOfMix` and a shared `components/board/AsOfEnvelope`, adding a
second line naming how many priced holdings the envelope covers and the newest of
them whenever the contributing prices are of more than one kind.

**Found** The board header showed the oldest contributing price, which is correct --
an answer is as current as its weakest input -- but after Unit 35 made both feeds
real this became the nightly norm, with a portfolio headed by yesterday while a row
two lines below is twelve seconds old. The tempting fixes, the maximum or the word
"live", both re-break the rule the envelope exists for. The holding detail page had
a worse version: it appended `data.as_of`, the whole portfolio's envelope, to a
single instrument's identity line, so AAPL was dated by whichever holding happened
to be oldest. Mixing is decided by `asOfKind` rather than by distance, and the live
observation proved why: with `streamer-equities` stopped, eleven equity prices fell
from `live` to `last_bar` while still `fresh`, and the second line correctly stayed
hidden until they crossed the XNAS display threshold at ten minutes.

**Left** `/alerts` renders the same envelope and is not fixed, because `AlertRowOut`
carries no `price_as_of`, `freshness` or `price_source`, so the mix is not derivable
in the frontend; fixing it needs a backend field first.

## Unit 35: two streamer processes, an identity nothing can contradict, and an instance that reached the status but not the heartbeat

**Built** Two live streamer processes, one websocket per provider, with
`stream_status.instance_of` deriving the instance from `STREAM_SOURCE` rather than
accepting a free-form `STREAM_NAME` that could contradict it. The instance goes in
the Redis key rather than in the record, the probe resolves its own instance, and
`/metrics` enumerates `settings.declared_streamers`.

**Found** Three places assumed a single streamer: `heartbeat.ROLES` was a tuple
named after kinds, `stream:status` was one key with the publisher's name inside the
record, and `/metrics` iterated `ROLES` so whichever feed lost the race exported
nothing. Every new test passed and the container was still unhealthy -- the instance
reached `stream_status.publish` but not `_runloop.run`, so the process beat on
`hb:streamer` while publishing `stream:status:replay`, and neither helper's isolated
test could see a gap that lived in the wiring. `stream_status.publish` never
`HDEL`-ed `last_tick_at_ms`, so a restarted process inherited its own pre-restart
timestamp and read as a live feed, masked only while the sole continuous source
declared `expects_ticks=False`. The `/metrics` per-instance loop had to go inside
the helpers, because `_render` emits `# HELP` per call and a loop around it ships
duplicate `# HELP` lines -- invalid exposition format with every sample correct.

**Left** No reconnect proven against a real drop; the `market_clock` input
`stream_status` wants is still missing, since one Finnhub connection covers three
exchanges and the record names none; the dashboard's mixed-freshness envelope (Unit
36); `fin_stream_undeclared_publisher`; and an `src`-refusing `minute_bar` upsert.

## Unit 34: a trading day the poller asked for and was refused, a job that called that a success, and five instruments

**Built** `SIP_RECENCY_MARGIN` clamping the daily poll's `end` to twenty minutes in
the past, `PollResult.raise_if_nothing_landed` separating three outcomes,
`store/jobs.note_partial_failure`, and migration 025 adding META, AMZN, MU, WDC and
STX with bar and stream aliases plus `SPY`'s first bar alias.

**Found** `daily_bar` was missing every US equity session for 2026-08-24 while the
job row read `state='done'` with an empty `last_error`. The calendar, coverage
horizon, last settled session and resume window were all correct, so the bar was
requested. `bar_params` sends `end` as the last instant of the day and
`daily_bucket` fires just after 00:00 UTC, so the 00:12:06Z run asked for a window
ending twelve minutes in the past and Alpaca's free tier refused recent SIP data --
measured at 403 for `now - 2 minutes`, 200 for `now - 20 minutes`. The larger defect
made it invisible: `_poll_one_source` turns every per-symbol exception into
`result.failures` and both handlers logged at INFO and returned, so a run where all
six equities were refused recorded success. Adding the five instruments then turned
`tests/e2e/test_trend_delivery.py` red: fifteen holdings dropped the largest weight
to a measured 0.194, below the seeded `top1_weight gt 0.20` threshold, so the rule
wrote no state row at all; migration 026 sets version 2 at 0.13.

**Left** The stream source stays `replay`, since two live feeds need two processes
and `heartbeat.ROLES` and `stream_status.KEY` both assume one. No benchmark
evaluator, no new `alert_rule`, no `watchlist` row, and `minute_bar_params` is
untouched because nothing schedules its only caller.

## Unit 33: the third of the contract suite CI had never run, and two tests that needed a database with history

**Built** A `redis` service on the CI `contract` job with `TEST_REDIS_URL`, a
separate `eval` job, `--require-services` in `tests/conftest.py` making an absent
Postgres or Redis a failure rather than a skip, and `timeout-minutes: 10` on all
five jobs.

**Found** 35 contract tests take a `redis_client` fixture that skips when Redis is
unreachable, the CI job declared only Postgres, and pytest exits 0 when tests skip
-- so a third of that suite had never run on a remote runner under a green job.
Verified against a freshly migrated throwaway database, two more tests failed for an
unrelated reason: `test_the_read_carries_a_pending_proposal` and
`test_declining_a_card_leaves_the_preference_alone` both read a `report_focus`
preference in force, which `ensure_all_defaults` writes from the worker and never
from `web-api`, so they had been passing on developer databases populated weeks
earlier. The adversarial test for the new flag went quiet instead of red: written as
`pytest.raises(pytest.fail.Exception)`, deleting the strict branch made
`pytest.skip` fire inside the test body, skipping the guard rather than failing it.
Measured: with `TEST_REDIS_URL` on a dead port, `tests/eval` is 16 passed / 10
skipped / exit 0 without the flag and 16 passed / 10 errors / exit 1 with it.

**Left** The four rows CI still does not run; `check_all.py` staying lenient on
SKIP; pinning CI service images by digest; and a `connect_timeout` on the fixtures
that open the real app's pool -- an unreachable Postgres hangs rather than failing,
reproduced with the flag off, so `timeout-minutes` bounds the damage without fixing
the cause.

## Unit 32a: the world a replayed answer needs, and a tolerance that would have forgiven a hundredfold

**Built** Replay mode A: `evals/` at the repo root under a one-way import-linter
contract, `evals/cases.py` (a loader that refuses unknown keys rather than
defaulting), `evals/harness.py` with a frozen world seeded through the product's own
stores, a `tests/eval/` tier with its own `check_all.py` row, three cases and seven
harness tests. `default_registry` takes `now` as a factory keyword so tools stop
reading the wall clock, with a test asserting neither `now` nor `as_of` appears in
any tool schema.

**Found** The first case format had no numeric assertion, on the argument that
`verification: passed` already grounds every figure. A mutation multiplied one
seeded price by a hundred and the case stayed green, because `renderings` admits
x100, x0.01, x1e-4 and both signs and must, for prose. `values` now pins a tool
result at a JSONPath with Decimal equality and no scale tolerance.
`RecordedTurn.from_json` dropped the per-turn `model` and `ReplayLLMClient`
defaulted to `claude-opus-5` while every trace was written by `gemini-3.5-flash`,
pricing every recording three times over; the fix was then found to be one level
shallow, since `from_trace` read the first turn naming a model without checking the
rest agreed. Review found five more checks that could not fail, including the new
`check_all.py` row reporting PASS over a tier where every case skipped,
`must_not_contain_pattern` being vacuous against a withheld (empty) answer, and
`discover()` globbing `*.yaml` only.

**Left** Mode B entirely, the rubric judge and `numeric_verify` L4, the remaining
twenty-seven cases and the design's 10/8/9/3 ratio, the `get_news` injection case
(that tool does not exist), the chat channel's directional check, regime 2 (blocked
on a decision: `arch` is a measured 221MB and `risk_model` has no loss function or
backtest), and CI parity.

## Unit 31: the skills layer, a gate whose best check had never run, and a repair the budget could not afford

**Built** `app/agent/skills/` (`load()`, `parse_frontmatter()`, `compute_version()`,
cached `catalogue()`), two skills -- `number-citation` (`always`, 221 tokens) and
`concentration-analysis` (`on_demand`, 880) -- the `load_skill` tool
(`TOOLSET_VERSION` 6 to 7), a rewritten gate, and the first writer for
`agent_run.skillset_version`.

**Found** `scripts/check_skills.py` imported `TOOL_NAMES` from `app.agent.tools`,
which never exported it, inside a bare `except Exception: return None`, so the
tool-name check had never executed once; the vocabulary is now a written
`TOOL_NAMES` tuple plus `RESULT_FIELDS` derived from the tool-result TypedDicts.
Live turns showed models omitting `load_skill` from the tool ordinals (2 of 4
turns), while chat's `max_cost_usd` of 0.05 made the single correction retry
unaffordable at $0.0518 and $0.0567; the ceiling is now 0.08 and a repaired turn
completed at $0.0688.

**Left** tier 3 `references/`; `drawdown-diagnosis` (names `get_instrument_history`
and `get_news`, neither of which exists); `portfolio-review` (needs `report@3`);
eval cases, since no harness exists until Block 08.

## Unit 30d-2: the card, and three sentences only rendering it could find

**Built** `frontend/lib/proposals-view.ts`, one `ProposalCard` rendered both at the
top of `/settings` and at the end of a report, a `decideProposalAction` server
action that reconstructs its redirect path rather than reading it from a form field,
and seventeen message keys in both catalogues.

**Found** Rendering exposed three copy defects: `value` on the wire is the merged
list, so "add" printed items already stored (`addedItems` now diffs against
`current_value`); a closed vocabulary rendered its stored token as a label until
`kind` and `choices` were carried on `ProposalOut`; and the outcome sentence lived
on the card that both buttons remove, so `orphanOutcome` renders it in the card's
place, bound to the `key` the decision was about after
`?decided=999999&outcome=accepted` produced a confirmation of a decision that never
happened. A live model wrote `risk_tolerance=conservative` unquoted and the parser
dropped it silently; operand quotes are now optional.

**Left** an unread badge beside the nav entry (needs a count on every page), a card
line in the report mail, and a history view for `superseded_by_id`, which now has
three writers and no reader.

## Unit 30d-1: the preference a model proposes, and a marker the checks could not see

**Built** `domain/pref_annotation` for the `[pref:...]` grammar, `pref` as a fourth
marker kind in `numeric_verify`, `chat@3`, five statements in `store/preferences`,
`POST /v1/preferences/{id}/seen` and `/{id}/decision`, `proposals` on `GET
/v1/preferences`, and a daily `expire_stale_proposals`.

**Found** `_ANNOTATION_RE` matched only `t1:`, `calc:` and `est`, so a `[pref:...]`
marker survived `split_annotations` -- it would have been printed to the reader, and
digits inside the user's own quoted sentence were extracted as model claims and
reported as fabricated. `stale` was written as a `created_at` comparison, but
`now()` in Postgres is the transaction clock, so both rows shared a timestamp; it
reads off `id` now. Section 3.3 expires only proposals with `seen_at` set, leaving a
`seen_at IS NULL` row locking its key forever, so a ninety-day `created_at` bound
was added.

**Left** the two card surfaces (Unit 30d-2), the chat channel's directional check,
and any carrying of markers forward from a rejected attempt -- a correction retry
can silently lose a preference, and the alternative writes one out of prose the
checks refused.

## Unit 30c: a preference that shapes a report, and the sentence a report cannot say

**Built** Facts **1.2.0** carrying a `NotRequired` `preferences` section, two
focus-sensitive weekly gates (`var95_1d` under focus `risk`, the attribution trim
under `performance`), system segment [5] built from the frozen block, `report@2`,
and one focus line on `/reports`.

**Found** The directional-phrase boundary missed "consider selling", because a word
boundary after the bare verb `sell` never lands inside *selling*; ten multiword
phrases are now tested in both directions. `set_from_form` compared values only, so
choosing the stored default returned `unchanged` and left the tier a fallback --
assent was inexpressible, and `unchanged` now requires the same value from the same
channel. `scripts/backfill_reports.py` had no `WindowsSelectorEventLoopPolicy` and
died as a 30-second `PoolTimeout`.

**Left** an `allocation` focus (it would change no facts field), the chat channel's
directional check (the phrase set holds bare `buy`), and the proposal path.

## Unit 30b: the surface two prompt tiers had no producer for, and a page spec that did not exist

**Built** `/settings` and three endpoints, `page-settings.md` written first because
the brief had no mention of the page, and `store/preferences.set_from_form` as four
statements -- lock, supersede, insert, point back -- in the caller's transaction.

**Found** Two of Block 02's five prompt tiers had no producer: `mark_seen` existed,
was tested, and had no caller, so `default_seen` was unreachable. The page reads,
renders from that read, then marks, so a first visit shows five `default_unseen`
cards and a reload shows the reverse. Copying `ackOutcomeKey` would have rendered a
transport failure as "an outcome this build does not recognise", so `unreachable`
got its own branch and is deliberately excluded from `WRITE_OUTCOMES`. A prefetch of
`/settings` answers 307 on this build, but `NavRail` now carries `prefetch: false`
to make that a property of the design.

**Left** the proposal cards (nothing can create a `status='proposed'` row until the
annotation is parsed), watchlist tier management (no endpoint writes a `watchlist`
row), and a reader for `superseded_by_id`.

## Unit 30a: the preference a user never expressed, and a startup step that logged into a void

**Built** Five tiers in `domain/preferences.TIERS` with three in `ATTRIBUTABLE`,
`store/preferences.active_for`, `ensure_all_defaults` at worker boot, and
`services/preferences.open_thread`, which writes `conversation.preference_snapshot`
and then reads it back through `preferences_of` so the freeze is a property of the
data rather than of a stack frame.

**Found** `_runloop.run` calls `configure()` at the point it takes over, which is
after everything `main()` does, so `ensure_all_defaults` logged into an unconfigured
root logger. The dropped success line was harmless; the branch beside it reports a
failure to write defaults and is deliberately non-fatal, so that failure would have
been completely silent, as would `validate_schedule()` raising. `configure()` now
runs first and replaces the root handler.

**Left** anything that writes a preference -- `source='form'` arrives in 30b and
`source='chat'` in 30d, because `UNIQUE ... WHERE status='proposed'` locks a
`pref_key` until something can resolve the proposal.

## Unit 29d: the report mail, a window sized for a retry that cannot happen, and eight jobs an old worker killed

**Built** Report delivery with no new job kind, table or migration: the facts job
writes the complete mail in the same transaction as `freeze_facts`, and
`report_narrative` merges a paragraph in by compare-and-set, so a dead narrative job
still produces a mail. `backfill_reports` calls `freeze_facts` directly and
therefore sends nothing.

**Found** 29b's docstring claimed the narrative handler retries; `run_turn` is
total, every outcome arrives as a `TurnResult`, and there was never a second attempt
-- `REPORT_NARRATIVE_WINDOW` is five minutes on that basis. Eight `report_narrative`
jobs carrying the new `outbox_id` field were dequeued by a container running the old
image, and `model_config = {"extra": "forbid"}` made all eight permanent failures: a
job payload schema is a wire contract between two deploys. `public_base_url`
defaulted to the literal `http://localhost:3000` on a box publishing on 3100, so
every mail carried a dead link that no test could see; it now derives from
`WEB_UI_PORT`. Two of five live turns were lost to a provider `ReadTimeout`.

**Left** a `/settings` trigger for the backfill, a weekly backfill, charts in the
mail, and truncation of the narrative to two paragraphs -- `report@1` puts the
withheld figures last.

## Unit 29c: the report surface, the first resource with a surrogate id, and six defects only rendering it could find

**Built** Three read endpoints, the `/reports` archive, a report detail page, a
printable route sharing `ReportBody` with it, and a four-column CSV (section, field,
value, `unavailable_reason`) served through a BFF route that forwards the upstream
status unchanged.

**Found** `withheldByReason` asked `"available" in block`, and the key is present on
both `Unavailable` and `AlertsFired`, so an alerts section that fired three times
rendered as withheld; `isRefusal` asks what `available` is. The coverage header
computed `sessions_count - missing_bars.length`, but `missing_bars` holds
instruments rather than dates, and the same misreading had already reached
`render_facts`, labelling a list of symbols as days inside the table a narrative is
grounded against. Facts **1.1.0** states `data_quality.covered_sessions` instead --
and declaring it required made every stored 1.0.0 report answer 500, so it is
`NotRequired`. Also found: two panels titled the same thing, `+0.00 USD` on fee and
dividend memo lines, unexplained refusals inside `prev_period`, and `str(False)` in
the CSV.

**Left** a `?period=` explorer (`period_kind` admits two values), PDF export, and
pagination -- about 64 rows a year against `limit=100`.

## Unit 29b: the report narrative, one string three consumers share, and two sentences that named a channel the pipeline does not have

**Built** `render_facts`, the `report_narrative` job, `report@1`, and two write-once
guards. One string is the model's user message, `verify_within`'s whitelist and the
mail body, so it quantizes (a real July document carries
`16227.03338931999999999991`), renders both forms of every ratio, and prints every
refusal in words.

**Found** `core._append_repair` closed with "Correct it using only values present in
the tool results above" and `verify_within` reported a bad figure as "not in the
notification body" -- both wrong for a toolless pipeline reporting on a document
that is not a notification, and both unnoticed because report is the first driver
that can reach the repair branch at all. They are now
`TurnContext.repair_instruction` and `verify_within(source_name=...)`. The first
live turn passed verification and still wrote a bad paragraph: the prompt described
its own input and the model wrote that description into the report, then listed all
nine holdings.

**Left** anything that enqueues a mail (which job does so was left open on purpose),
`report@2` (version 1 was corrected before release and before any row existed under
it), and the endpoints, page and backfill.

## Unit 29a: the report facts, a denominator that was wrong by a factor of ten, and a boundary that must not move

**Built** A `report` row per closed week or month carrying a frozen `facts` document
at version 1.0.0, `domain/performance.py`, `domain/report_period.py`,
`services/report.py`, and one daily job. No model call anywhere in it.

**Found** The approved plan's return formula `(MV_end - flow) / MV_start - 1` is
correct on every case tried by hand and wrong on the case the design exists for:
100k start, a 900k purchase, everything gains 1% gives +9% against a truth of +1%.
The correct form prices against capital at work, and `gross_inflow` is not `max(net,
0)`. `data_quality.coverage` was measured over calendar days and could not fall
below one, because `domain/series` carries a close forward over gaps of up to seven
days; it is measured over sessions now. The weekly attribution trim sliced a
magnitude ranking, keeping the five biggest movers and the five smallest rather than
the top and bottom five.

**Left** `schemas/report_facts.v1.json` (there is no `jsonschema` dependency, and a
second unvalidated definition would drift from the `FactsV1` TypedDict), any
migration, and the narrative, delivery, backfill, endpoints and page.

## Unit 28: the alert narrative, and a prompt that asked for two things nothing checks

**Built** `enrich_alert_narrative`, the first model call nobody requested and the
only model output on a push channel. `verify_within(text, source)` is a second entry
point beside `verify`, admitting only a dropped sign and exact Decimal equality; the
prompt input and the verification whitelist are the same string,
`payload["rendered"]`.

**Found** `report@1`-style overreach: prompt version 1 asked for what the rule
measures and where to look next, neither of which `verify_within` can check, and one
real turn described a `drawdown_from_ref` rule as tracking peak-to-trough decline
and directed the reader to a trading terminal that does not exist -- every figure
correct and grounded. Version 2 forbids explaining the rule's method or naming any
surface. `max_tool_calls: 0` is unrepresentable because `violated()` trips on
`tool_calls >= max_tool_calls`; `1` is how zero is written. The cost ceiling of
$0.005 was passed by a $0.007068 turn, because the cost check runs at the next
round's checkpoint and a one-round turn has none. The handler read its subject from
the job payload, replacing the hard-coded seeded user with a parameter -- the e2e
fixture sent a real portfolio for user 900001 to Gemini, and nothing failed.

**Left** any widening of `rendered`, any change to `verify` or to chat, any retry
(the runner's backoff lands past the 20-second window), and a Chinese narrative.

## Unit 27: the portfolio metric a rule can be about, and a duration that is a round multiple of a day

**Built** A writer and a reader for `portfolio_metric` together, two jobs,
`PrerequisiteNotReady` as a third runner outcome logging at INFO, migration 022
adding `unavailable_reason` and `n_holdings`, and a second mail renderer for metric
alerts.

**Found** The design's own example rule, `avg_pairwise_corr gt 0.75`, measures 0.270
on the seeded ledger and could never fire; the seeded rule is `top1_weight gt 0.20`
at 0.274. `cooldown_minutes: 1440` is an exact multiple of a daily cadence, so a run
twenty seconds early sees 23h59m50s and sends nothing; the seeded rule uses 1380.
`sustain_seconds: 0` still needs two evaluations, because `OK -> PENDING` and
`PENDING -> FIRING` are separate transitions. `states_for` returns `StateRow`, a
display type that drops `last_notified_metric`, so using it as an engine input would
reset the renotification floor on every run. Testing the migration downgrade found
that dropping and re-adding `unavailable_reason` leaves rows `StoredMetric` refuses
to construct, so `on_date` raises for the whole day.

**Left** `enrich_alert_narrative`, `vol_estimate` persistence, per-account metrics
(the primary key has nowhere to put one), and rule creation.

## Unit 26b: counting sessions, and a stand-in that was three rules sharing a name

**Built** `sessions_between` and `last_settled_session`, replacing calendar-day
stand-ins. `REFERENCE_MAX_AGE_DAYS` of fourteen calendar days becomes
`REFERENCE_MAX_MISSED_SESSIONS = 3`, which reads as three consecutive nightly runs
delivering nothing. `_fetch_bound` now asks per instrument rather than per source,
since one Alpaca key serves both XNAS and XNYS.

**Found** The fourteen-day budget was spent entirely on not mistaking a holiday for
a failure -- Shanghai over Spring Festival week is five weekdays and zero sessions
-- leaving nothing for the broken feed it was meant to catch. The scheduler comment
called `settled_utc_day` the run's upper bound over the per-instrument bounds; that
holds only at 00:00 UTC, and moving `daily_bucket` to 22:00 would make a run reach
past its own stamp. `test_the_horizon_itself_is_countable` asserted `>= 0` on a
count, which passes for a function that always answers zero.

**Left** `previous_trading_day`, which acquired no caller. `CLOSE_MAX_AGE_DAYS`
stays at fourteen calendar days, because `close_within_window` takes an age in
seconds and changing that signature reaches five call sites. `fx_through` was
reclassified rather than converted: the ECB fixes on TARGET working days, which have
no sessions or venue.

## Unit 26a-2: the calendar decides what can be evaluated

**Built** Calendar coverage as a precondition of the target rather than a parameter
of `capability`: `capability(rule_type, reference)` answers from the rule alone,
`market_clock.covers` answers separately, and `evaluability` composes them with code
capability asked first. `trading_day_of` walks back to the last session that has
opened, bounded by `valid_from`.

**Found** The plan assumed coverage would gate only `day_open`. It gates everything
-- `prev_close` reads `close_before(instrument, trading_day)`, and
`alert_state.trading_day` is NOT NULL, so an uncovered venue would have to invent a
day. `SESSION_SENSITIVE_REFERENCES` was deleted rather than emptied. The plan also
warned of a one-time rollover resetting `fire_count_today` and re-firing an
already-mailed alert; the database holds one `alert_state` row, on CRYPTO, where
`trading_day_of` equals the UTC date, so the deploy-timing advice was withdrawn.

**Left** `reference_needs_clock` keeps its name, which now reads as being about the
reference and is about the venue -- renaming a rendered token costs a coordinated
change across the wire, both catalogues and three documents. `acknowledge_alert`
keeps its own `datetime.now(UTC).date()`, annotated, because that branch never
persists the value.

## Unit 26a: sessions, captured once rather than depended on

**Built** `app/domain/calendar_data.py`, generated by running `exchange-calendars`
once in a dependency group neither CI nor the image installs. The backend image
reads 320MB against the 513MB the library would have cost, and `pandas`, `numpy` and
`exchange_calendars` are absent from it. `VALID_THROUGH` is read from each
calendar's own `last_session` and the module refuses past it.

**Found** Choosing a single horizon would have been wrong by eighteen months: the US
calendars reach 2027-08-19 while XSHG stops at 2026-12-31, so a flat two-year
horizon would have emitted A-share trading days nobody has announced.
`get_calendar("XSHE")` raises `InvalidCalendarName` -- Shenzhen keys both staleness
threshold tables and is now the first real `no_calendar_for_exchange`. A Hong Kong
half-day ends the morning and never reopens, unlike a US half-day's single shortened
session. `check_all.py` reported PASS for an e2e run whose only real test skipped
because MailHog was down.

**Left** trading-day counting (`sessions_between`, `previous_trading_day`,
`last_settled_session`) until the stand-ins have callers; session-aware stream
health, which needs a schema change to a live Redis record; and
`TRADING_DAYS_PER_YEAR = 252`, an annualisation convention rather than a calendar
lookup.

## Unit 25: the trigger picks the provider, and a smoke test that measured the wrong thing

**Built** `TRIGGER_PROVIDERS` as a second dimension on the existing `budget.PRESETS`
key, guarded so its key set must equal `PRESETS`'. `build_client` takes `trigger` as
a required keyword; `eval` maps to `None`. `gemini.DEFAULT_MODELS` is reordered by
what can finish inside the budget, with `gemini-3.7-flash` last and still priced as
a 429/5xx fallback.

**Found** The default set in Unit 24 came from a `"Say hi"` smoke test and could not
answer a multi-part risk question at all: `deepseek-v4-flash` took 115.0s and 16,824
output tokens against chat's 45s, while `gemini-3.5-flash` took 8.9s and 21.9s. The
cause is reasoning content, not verbosity -- one DeepSeek round spent 8,285 output
tokens to produce 3,641 characters. One mutation reported SURVIVED because a `.pyc`
records the source mtime as an integer second plus the size, and reordering three
strings in a tuple is size-preserving; the runner now sets `PYTHONDONTWRITEBYTECODE`
and all six are killed.

**Left** classifying question text to pick a model (a keyword table, plus doubled
latency if a model decides), and any asserted cost ranking between the two providers
-- the cached-token reading is supported by one turn's round-by-round deltas and is
recorded as evidence rather than as settled.

## Unit 24: two defects that withheld a correct answer, and a budget that could not stop its own request

**Built** No features. Four defect fixes in separate commits, all invisible to
twelve gates that were green throughout, plus the two decisions that came back from
review: undocking the Ask rail through 1024-1280 and moving the default provider.

**Found** `_NON_FINANCIAL` had no English month-name pattern, so the day of "Aug 18,
2026" was extracted as a quantity, and the bare-year guard `(?![\d.,])` never masked
a year ending a sentence -- the same prose passed or failed on a trailing full stop.
Two adjacent markers share one offset in `split_annotations`, so `_attach` gave both
to one number; refs resolving to different values now leave the number on the
whitelist. `budget.violated()` runs at the top of the loop and nothing bounded the
await, while `httpx.AsyncClient(timeout=60)` applies 60s separately to connect,
read, write and pool with one 5xx retry, so a single `complete()` could spend 121s
inside a 45s turn. Unit 24b then found `max_tokens` in `KNOWN_STOP_REASONS` with no
reader -- a fragment with no text at all recorded `completed` with
`verification_passed = true` -- and `verify` running in only one exit branch.

**Left** the holdings symbol column was measured, reported and stopped for review
rather than patched, because every option changed `FRONTEND_BRIEF.md`, and a change
contradicting the brief changes the brief first.

## Unit 23: volatility, the anomaly score, and an absence that must not borrow another's name

**Built** `domain/risk_model.py`, `services/portfolio.get_risk_metrics`, and
`get_risk_metrics` as the fourth tool, importing `math` and nothing else. Measured
into a throwaway venv: numpy alone 41.7MB, numpy plus scipy 149.5MB, `arch` 221.4MB
against a 316MB backend image.

**Found** `ewma_sigma` returned `Decimal(0)` for a series that never moved,
contradicting `VolEstimate`'s own docstring, so `SIGMA_UNAVAILABLE_KINDS` gained
`no_variation`. Inside `garch_unavailable`, reporting `insufficient_history` for a
short series sends a reader to collect data that changes nothing, since no series
gets a GARCH estimate at any length; `not_implemented` wins unconditionally.
`store/bars.daily_closes` omits an instrument with no rows, so `common_window` could
not refuse on its behalf and reported `not_enough_holdings` for a two-holding
portfolio. Mutation testing found four tests guarding nothing, including a
missing-holding test that passed an empty series and so refused one branch earlier
than the branch it named.

**Left** no endpoint (`RiskMetricsOut` is declared beside its serializer and nothing
serves it), no `vol_estimate` or `portfolio_metric` writes, no drawdown (no consumer
until the `drawdown-diagnosis` skill), and no `as_of` parameter, refused loudly
because weights come from a valuation priced at the latest quote.

## Unit 18: the read that could not see its own subject, and the first write

**Built** `GET /v1/alerts`, `GET /v1/alerts/{rule_key}/instruments/{symbol}`, `POST
.../ack` and the `/alerts` page, with `domain/alert_engine.capability` and one
client island for the countdown. This is the first write endpoint on an otherwise
read-only API.

**Found** `evaluate()` calls `load_states()` once and then writes whole rows, so an
ack that commits mid-loop is invisible and `_renotify` mails the user and writes
`FIRING` back over the acknowledgement; `upsert_state` now takes an `expect` and the
`continue` also skips the `alert_event` and outbox writes. The list read was
state-first, and three of four rule types have no evaluator, so `_read` returns
`None` and no `alert_state` row is ever written -- those rules were invisible to a
page whose job is to show them.

**Left** Rule creation, editing and deletion: creation waits on the undecided
question of rule ownership, and deletion is really `is_current = false` because
`alert_event.rule_version` pins old versions forever. `?account=` is carried but
does not filter, since `alert_rule` has no `account_id`.

## Unit 17: one holding, and the two reads that must fail independently

**Built** `GET /v1/holdings/{symbol}`, `GET /v1/txn?symbol=` and
`/holdings/[symbol]`. The detail row reuses `PositionRowOut` from the
whole-portfolio valuation, and the two reads are issued in parallel so the
transaction table still renders when the fold refuses.

**Found** `value_positions` leaves `cost_basis`, `realized_pnl` and `total_fees` in
the instrument's currency, and the page labelled all three with the base currency:
on a real EUR holding it printed "Cost basis 1,178.00 USD" beside "Market value
1,287.14 USD", a visible 9% gain on a card stating -5.61%. Two more in the same
block: one component rendered both withheld cards and hardcoded the "Market value"
key, so unrealised P&L was never named, and the last known price printed under both.
The row hit-test probe also reported a false failure by testing the midpoint of the
last cell's bounding rect, which falls outside the row.

**Left** The price chart with cost baseline and transaction markers, which needs a
bars endpoint that does not exist; related alerts, which belong to Unit 18; and
suppressing the flat zero P&L line a closed position draws, recorded as a decision
because it needs its own rendering function and test.

## Unit 22: `1D` from `minute_bar`, and the split from Unit 21 earning its keep

**Built** Minute-bar fetchers for Alpaca and Binance, `store/bars.minute_closes` and
`minute_bar_days`, `domain/series.intraday_series`, and a backfill script. 29,215
bars over three sessions for ten instruments; 1,440 points verified for 2026-08-17.

**Found** A day before the first purchase holds nothing, so every holding trivially
had a bar and the coverage check reported full coverage -- `1D` then answered
`available` with 1,440 points of zero for a portfolio that did not yet exist.
`gaps()` now returns `None` for "not a candidate" as a third answer beside the empty
set. Measurement also showed minute bars are sparse: AAPL prints 865 bars in a
session rather than 960, so a missing minute means no trade rather than no price,
and the last known price is carried forward within the session.

**Left** No scheduled minute poll, because `1D` needs one settled session and a
nightly job writing 8,000 rows serves a chart nobody may open. `baseValue: 0` is
left as a recorded decision: a 2.5% intraday swing inside a 0..38,861 domain draws
as a flat band.

## Unit 21: a question about a missing control, and the control was there

**Built** `services/portfolio.UNAVAILABLE_KINDS` as a closed set of seven with
`unavailable_kind` on `PnlOut`, `GET /v1/pnl?symbol=` to narrow the series to one
holding, and a chip-based subject picker.

**Found** The `1H` and `1D` segments were rendered, dashed and pressable, but their
labels sat at 2.81:1 contrast against their own surface and read as decoration,
which is why they were reported as missing controls; the fix raises the control's
label to `--fg-muted` at 6.48:1 light and 6.72:1 dark rather than raising
`--fg-subtle` globally. The two ranges also shared one refusal sentence while being
different refusals, and the frontend picked that sentence with `value === "1H" ||
value === "1D"` inside `PnlChart` -- backend knowledge re-derived in JSX and
unreachable by any test. It is `lib/pnl-view.unavailableKey` now.

**Left** `--fg-subtle` is deliberately not raised: on a greyed data row it is
intentional de-emphasis whose meaning is carried by an age tag at 4.57:1, so only
the control use moves.

## Unit 20: the two remaining charts, and a series where every term moves

**Built** `domain/series.py` computes unrealised P&L per day and each holding's
contribution to its change, `get_period_pnl` loads for it, `GET /v1/pnl` serves it,
and `/` renders the baseline chart and diverging contribution bars as hand-written
SVG.

**Found** Folding all accounts together as one running position gives an answer that
depends on row arrival order: the demo ledger's NVDA 10:1 sits in two accounts,
`fold_positions` is stable within a trade date, and concatenating accounts yields
buy-split-buy-split for a result of 220,000 against the 400,000 a reader would
predict. The fold is therefore per account and then summed. A closed position also
must not withhold a day -- zero quantity needs no price, and the naive
implementation asks for one and deletes every point after a sale.

**Left** No charting library, although two are installed: a library takes
`number[]`, which would put every figure on the page outside `lib/money.ts`, so the
geometry is computed there and components receive path text and percentage strings.

## Unit 19: the equity history, and the fixture it exposed

**Built** `providers/alpaca.py` as the US equity bar source, migration 021 seeding
six aliases, a second entry in `BAR_FETCHERS`, and a backfill that walks the
registry. 13,412 bars for ten instruments over three years, plus 767 FX rates.

**Found** The demo fixture's own guard fired as its docstring predicted: all
nineteen equity prices were outside their session's traded range -- AAPL recorded at
729.80 on a day it traded 235.03 to 238.19, JPM at 188 against 289.53 to 292.48 --
and the fixture carried an invented 4:1 AAPL split in 2026 with pre-split prices
chosen to match it. The guard had its own defect that only real data could expose: a
`dividend` row's `price` is per-share cash rather than a traded price, so
range-checking it reported every dividend as impossible. The fixture now reads
prices off the tape and uses NVDA's real 2024-06-10 10:1 split.

**Left** Crypto stays `raw`-only, because there are no corporate actions and a
`back` row would claim a re-adjustment nobody performed; whoever writes the first
`back` reader decides between duplicating crypto rows and falling back to `raw`.

## Unit 16: the one chart this page can have, and the field it could not compute itself

**Built** `PositionValuation.cost_share` on the wire and the allocation bar on `/`,
computed as a fold over the ledger so it renders while the market-dependent KPIs
above it read `unavailable`.

**Found** Computing the share in the frontend divides unconverted amounts: a 1000
HKD holding beside a 1500 USD one is 40% of the cost basis by its own numbers and
7.9% once converted. It is now computed in `domain/valuation` from the same
converted costs `total_cost` was summed from. It is also not a mode of `weight`: a
weight needs every holding priced while a share needs only a whole `total_cost`, so
one unpriced holding withholds every weight and no share.

**Left** The P&L baseline and contribution bars are staged to v2 because they wait
on `daily_bar`, which held one seeded row at this point.

## Unit 15: the second page, and what having two of them settled

**Built** `/holdings` over the existing `GET /v1/positions`, with the table and
cards moved off `/`, sort and filter state in the URL via `lib/holdings-view.ts`,
and the nav rail finally carrying page links now that there is more than one page.

**Found** Both `measure_layout.py` reports were instrument defects. It compared
element bounding rects, so a wrapped inline element produced one rect covering the
empty space left of its first fragment and yielded 12 false overlaps on a visibly
clean page; it uses `getClientRects()` now. Its rects were also not clipped by
scroll containers, so a header cell scrolled out of view intersected a button 200px
away. Separately, the `needs attention` filter read the wire `freshness` field,
which would omit the no-FX row -- `fresh` with no figure, and the state most likely
to be causing the withheld total the filter explains.

**Left** The row's link to `/holdings/[symbol]` and its single tab stop, because the
destination does not exist and a reader cannot tell a missing page from a broken
one.

## Unit 14: the sum nothing computed, and a defect 67 passing tests could not see

**Built** `scripts/measure_layout.py`, a developer tool driving local Chrome over
the DevTools Protocol to report overlapping text boxes, unreachable overflow and
resolved `<colgroup>` widths; plus `lib/table-widths.ts`, three container-query
tiers, and the icon nav rail.

**Found** `HoldingsTable` declared 121ch of fixed column widths, 1016px at the
measured 8.4px/ch, inside the 954px container a 1440px viewport gives with both
rails docked; `table-fixed` honours declared widths and gave the one undeclared
column zero, so the symbol column collapsed and painted over quantity -- 24
overlapping boxes at 1440px, clean at 1920px. Commit `fde96ec` grew the allowances
from 107ch to 121ch and nothing in the codebase computed the sum, so no test could
catch it. Rendering then found `signClass` local to `HoldingsTable` with a second
inline copy, so the card layout painted every P&L figure `--fg-stale`; it is
`board.pnlTone` now.

**Left** Two measured limits recorded rather than papered over: the 1024-1280 band
leaves 608px against a tier needing 714px and scrolls about a hundred pixels, and at
360px the card's position line wraps. Both fixes are changes to the brief.

## Unit 13: the account dimension, and a split that applied twice

**Built** Migration 020 adds `account` and a NOT NULL `txn.account_id`, `GET
/v1/positions?account=` scopes the read, `GET /v1/accounts` feeds the switcher, and
`/` binds it to a URL parameter. `domain/ledger.merge_positions` folds each account
separately and sums.

**Found** A split is an event on the instrument, so every account holding it carries
its own split row -- and one running position folded across the whole ledger meets
both and applies the 4:1 twice. Measured on AAPL held in two accounts: 1584 shares
against a true 396, with the average cost a quarter of the real one. Cost basis is
conserved by a split, so it agreed either way and every figure reconciled with every
other one. A gate also had to be loosened:
`test_the_positions_endpoint_cannot_be_pointed_at_another_user` asserted the
handler's signature was empty as a proxy for "no user id", so adding a legitimate
`account` scope failed it.

**Left** Writing transactions, so accounts are created only by migration or the seed
script; and per-account base currencies, which `account.base_currency` carries and
nothing reads.

## Unit 12: the design foundation, and the collapse a test could not see

**Built** The design token system in plain `:root` with `@theme inline` aliases,
tri-state dark mode, fonts through `next/font/local`, `price_age_seconds` added to
the wire, and the five-row freshness matrix replacing the holdings table's `colSpan`
sentence.

**Found** With all five renderings built and 67 tests green, the rendered page
showed `unavailable` in the P&L column of a row whose state was `missing` -- the one
collapse the brief forbids by name -- because the choice lived in three lines of JSX
that no pure test can reach. It is `board.pnlCell` now. Two Tailwind facts were
measured against the installed 4.3.3: a colour utility requires the `--color-*`
namespace, so `@theme { --page: #F4F4F4 }` with a `bg-page` candidate compiles to
nothing at all with no error, and plain `@theme` tree-shakes, which had already
dropped `--color-warning` from the build.

**Left** The nav and Ask rails, the `?account=` switcher (there is no `account`
table and `txn` has no account column), the allocation bar, and three chart
templates with no data source. `--fg-subtle` measured 2.56:1 light and 3.45:1 dark
against the page, recorded as a decision to take rather than made in passing.

## Unit 11: daily bars, FX, and a price tier seconds could not measure

**Built** `providers/binance_rest.py` and `frankfurter.py`; `store/bars` with
`upsert_daily_bars`, `daily_closes` and `latest_daily`, plus `store/fx.upsert_rates`
and `services/partitions.py`, which collapses three copies of the same partition
query; `services/ingest_poll.py` and the `daily_bars` and `daily_fx` jobs; the
`daily_close` price tier; and migration 019's nine further instruments, taking the
demo ledger from eight rows to twenty-eight and ten positions.

Four decisions worth keeping. Klines are decoded by index out of a twelve-element
array, with two independent pagination guards -- a maximum page count and a next
window start that must strictly advance. FX always asks with the **foreign**
currency as base (`?base=EUR&symbols=USD`), because `store/fx` is keyed on
`(base, quote)` and the reverse query returns nothing, which reads as missing seed
data rather than as a wrong question. The daily upsert overwrites the **whole row**,
unlike `minute_bar`'s column-wise merge, because a settled day's bar arrives
complete in one call. And `through` is always `today_utc - 1`.

**Found** `scheduler.tick()` had never written `trading_day`, so `is_kind_done`
could never match; `Periodic` gained an optional `trading_day` callback.

**Seconds are the wrong axis for a close.** Yesterday's close is twenty-four hours
old measured in seconds and would be refused outright, so `staleness.freshness`
became a ladder: a close takes the day rule `CLOSE_MAX_AGE_DAYS = 14` and reads
`stale`, never `fresh`. `for_display` with `on_stale='flag'` prices the row anyway;
`for_alerting` excludes it. `valuation._price_for`'s refusal branch now **reads the
verdict** instead of recomputing seconds, because a label saying stale beside a value
of `None` is worse than a missing number. The hole the plan had not predicted:
`last_close` had no age bound at all, so a stale `minute_bar` left behind by a
stopped streamer **outranked** the close and was then refused at 3600s, defeating
the reason the tier exists. An old bar now ranks *below* the close rather than being
dropped, since the third tier has to print some price.

**`coverage_by_cost` lied, and that was a new clone's default state.** It is
`valued_cost / total_cost`, and a holding with no exchange rate is absent from
**both**, so the two absences cancel and the ratio is exactly 1: full coverage,
printed inside a banner naming what it could not cover. `fx_rate` has no seed row
and `daily_fx` is a daily bucket, so a fresh checkout sits in that window for up to
a day. It returns `None` now, at the cost of a second banner sentence, since the
original wording's grammar promises a number and `fmtPct(null)` would put a dash
there. The choice lives in `lib/board.bannerKey` rather than in the component,
because vitest here is node-only.

**Three tests passed for unrelated reasons**, the same shape as Unit 8's six: the FX
skip test assumed every shipped instrument is USD, and three store tests read
`fx_rate` through `DISTINCT ON`, which the first real poll overwrote. They build
their own state now, under the ISO 4217 reserved code `XTS`.

**None of the demo ledger's eight crypto trade prices was possible.** Three years of
real bars made it one SQL question (`t.price BETWEEN b.low AND b.high`): BTCUSDT was
recorded at 58,200 on a day whose real range was 121,066 to 124,197, and SOLUSDT at
168 on a day of 84.36 to 88.09. The prices had been written to match
`fixtures/ticks/dev.jsonl`, which is itself invented, so two fictions corroborated
each other and review could not see it. Each instrument is now bought twice, once
near a 2025 high and once near a 2026 low, both inside that day's real range -- which
gave the ledger its first realized loss. `tests/contract/test_demo_fixture.py` guards
it and says what it did not check: no daily bars is a **skip**, not a pass, and a bar
missing for one day fails as a backfill hole rather than quietly narrowing coverage.

**Migration 016's seeded reference price blocked the poller that should have replaced
it.** That row is dated yesterday, which is exactly `through`, so `latest_daily` read
unscoped answered "yesterday is already stored" and a new clone's first nightly run
fetched nothing at all. `latest_daily` takes a `src` now, because a price consumer
wants the best close there is while a poller wants how far **its own** history
reaches, and one read was answering both. `ARCHITECTURE.md` had claimed the poller
overwrote the seed row on its first run; only the backfill script ever did, so the
claim had been verified through a code path that was not the one it described.

Live: with real dailies replacing that seeded 61250.10 -- which sat far enough below
spot that a 5% drawdown was unreachable -- `btc-drawdown-dev` armed for real and
fired on a 5.02% move within two minutes of the backfill, one mail, the first time
that path had run end to end on data nobody hand-wrote. Ten rows all priced, total
158,254.80, BTCEUR valued at 1293.32 USD. Stopping the streamer and moving `now`
forward two hours dropped only BTCUSDT to `daily_close`, still priced, while the
other nine correctly printed a last-known price and time; twenty days on, the close
passed fourteen days and went `unavailable`.

**Left** Alpaca, whose key was already in `.env`: it is what makes the second tier
real on the equity rows and the precondition for Unit 12's value curve. Until then
the equity half of the demo ledger cannot be price-checked at all, and is marked
UNCHECKED in the fixture header. `total_cost` is itself that shortened sum while
sitting in a field that always answers, and `total_realized` and `total_fees` are
summed unconverted -- recorded rather than fixed, because doing it properly needs
each transaction's own rate. One warn from a real turn was a markdown list ordinal,
`"1"` read as a number to check, which only lowers displayed coverage; masking it
belongs with `_NON_FINANCIAL`. And whether Gemini's `total_input_tokens` already
includes cached tokens is still unsettled.

## Unit 7b-2: the board, and what only rendering it could settle

**Built** `GET /v1/positions` declared as a `PortfolioOut` `TypedDict` so
`openapi.json` carries a real schema, and `/`, the portfolio overview, rendering the
five-state freshness matrix, the coverage banner and the KPI row.

**Found** `data_quality.stale` had two producers that disagreed: `get_quotes` lists
every symbol whose price is not `fresh`, while `value_positions` listed only the
`STALE` state, so a portfolio holding a two-hour-old price reported `stale: []`
while a quote for the same instrument flagged it. A review then found the same class
of defect in the other branch of `_with_weights`, which returns weights untouched
when the total is null or zero: a ledger sold down to zero was fully valued with no
banner and every weight an em dash. The withheld sentence is now chosen by asking
whether any weight survived.

**Left** No chart library, although both are installed: two holdings is not a donut,
a proportional bar is one `div`, and the net-worth series needs daily history the
database does not have.

## Unit 10: the seam held, and the invariant did not

**Built** A DeepSeek client over its chat-completions API, selected by one
environment variable, with `LLMClient`, `core`, `context`, `numeric_verify`,
`budget` and the tool layer untouched. `Pricing.cache_read_per_mtok` carries an
absolute cached-input price.

**Found** `prompt_tokens` includes cached tokens -- observed as 598 = 384 cached +
214 fresh -- so mapping `input_tokens = prompt_tokens` beside
`cache_read_input_tokens` bills the cached half twice, growing with every round and
failing nothing. The input count is derived by subtraction now, guarded by a test
that `Usage.billable_total` equals the provider's own `total_tokens`. A second
defect: `sign` is an optional regex group, so `"" in "<two chars>"` is a substring
test that returned `"-"` for every number in the codebase, and all 706 tests passed
with every positive figure negated because the tolerance treats `305.86` and
`-305.86` as one claim.

**Left** No shared base class extracted from `gemini.py` and `deepseek.py`: five
behaviours are exact opposites between the two, only about thirty lines actually
duplicate, and a third provider is the trigger to extract.

## Unit 9: every verification failure on record was one defect, and it was ours

**Built** `_attach` now rejects a marker whose `ref` resolves to a non-numeric leaf,
reverting the number to the whitelist check, and a mis-citation finding names the
value it found and where the written value actually lives.

**Found** All three answers ever withheld were correct, and all three failed the
same way: `_attach` binds a marker to the nearest preceding number, so the citation
on the word "USD" was read as a second claim about the price beside it. The obvious
fix -- demanding strict adjacency, which the module's own docstrings describe -- was
refuted by counting 79 markers across 39 recorded answers: 58 flush, 17
whitespace-only and well-formed, 4 defective. The verifying portfolio answer has all
eight of its markers in the whitespace bucket, so strict adjacency would have
reported a fully cited answer as unsourced. The ISO timestamp mask also stopped at
seconds, so `128000` was read out of a quoted `as_of` as a fabricated quantity.

**Left** Considered and not built: degrading every other citation on a number to
`warn` when one clean citation is present. It fixes the recorded cases but weakens a
defence against a shape the measurement says does not occur.

## Unit 8: the ledger, and four places the design could not be built as written

**Built** The first reader for `txn`: `domain/types.py` owns the fold's own types so
the ledger runs with no database, `coverage_by_cost` is weighted by cost basis, the
display staleness table has four states, and `get_positions` is the third agent
tool.

**Found** The demo portfolio's first draft was arithmetically perfect and
economically impossible -- AAPL trades recorded at post-split prices beside a 4:1
split row, giving a cost basis of 49 against a live price of 190 and a 287%
unrealised gain. Seeding a holding also changed alerting: the loader promoted every
held instrument to `watchlist.tier = 'position'`, and since `alert_rule` has no
`instrument_id` and fans out over T1, the seeded BTC drawdown rule began evaluating
AAPL and reporting INSUFFICIENT_DATA forever; five contract tests failed. Committing
demo data then broke six more contract tests that had asserted against a shared user
and the absence of rows they did not create.

**Left** `get_period_pnl`, `get_risk_metrics`, volatility, drawdown and
`portfolio_metric`, all needing daily history the database lacks; FX conversion
beyond refusing to fake it; and `GET /v1/positions`, deferred to the page that
renders it.

## Unit 7a: the surface, and what a real client changed

**Built** The chat HTTP surface: a `progress` hook injected beside `verify` and
`compact` that streams tool name and ordinal but never a result, with the answer
delivered whole rather than streamed, and `conversation`/`message` gaining their
first writer.

**Found** One connection held for the whole turn means one transaction, and with the
only commit at the end the `agent_run` row was invisible to every other connection
-- so the reconnect endpoint answered 404 for exactly the window it exists to serve,
the `running` status was unreachable through the API, and a killed process left no
row at all. The run row commits at `run_started` now. The first turn through the
endpoint also withheld a correct answer: `entity_of` and `_known_entities` disagreed
about what an entity is, so `currency: "USD"` in a quote result became an entity a
number could be misattributed to.

**Left** Single-turn only, with no history loaded, because a preference snapshot
frozen for a one-turn thread cannot be observed to be frozen. Annotation spans are
computed and dropped until a reader exists, and typing the run response so
`openapi.json` carries a schema is left to the page that needs it.

## Unit 6e: the provider, and what only running it could tell us

**Built** A Gemini client over the Interactions API with a rate-limit fallback
chain, `agent_run.llm_trace` gaining a writer in the dialect
`RecordedTurn.from_json` already parses, and `Budget` pricing the whole model chain
at construction rather than after a paid call.

**Found** Thought signatures were indexed by counting assistant messages, but a
verification repair produces a round whose assistant message is deliberately
withheld, so from the first repair onward every request carried one round's opaque
signatures attached to another round's content. The review that fixed this also
dropped signatures on a model switch, and that half was wrong: it broke roughly one
turn in four once the primary quota was spent, with a 400 naming nothing.
`llm_trace` split five runs cleanly -- a degrade on round one recovered, a degrade
on round two died -- and three probes isolated it: signature present 200, omitted
400, foreign signature 200. The provider accepts a foreign signature and rejects its
absence.

**Left** Whether `total_input_tokens` already includes cached tokens is deliberately
unsettled: both recordings report zero cached tokens, so the arithmetic closes
either way and a test written now would enshrine a guess.

## Unit 6d: the seam that keeps reappearing

**Built** Compaction layer 1, which clears old tool results from the prompt and
leaves a stub carrying a ref, plus `context_retrieve` to read the result back. The
ref is `t3`, the one-based ordinal already in `agent_tool_call.seq`, which also
bounds authorization structurally since it means nothing outside its own run.

**Found** Two seam bugs in `core`. `ctx.compact(ctx)` passed the frozen context,
whose `.thread` is the thread as it stood before the turn began, so a compactor
would have compacted an empty history and returned it, discarding every round the
turn had run. And `_append_round` never folded `user_message` into `history`, so
from the second round the prompt no longer held the question and `messages` began
with an assistant block, which a provider rejects outright -- round one is
byte-identical either way, which is why nothing caught it.

**Left** No content addressing and no hash column: that is what layer 2 needs,
because a summary refers to `message` rows across runs, and this unit ships none of
it.

## Unit 6c: verification wired into the turn, and the seam three columns died at

**Built** A producer for the `verify` hook, the first concrete `TurnStore`, migration
017, and the chat system prompt -- which `app/` had never had:
`ThreadContext.system_prompt` was passed in by the caller and the only value that had
ever existed was a placeholder inside a test.

**Found** Exploration corrected the unit's own premise. `TurnContext.verify`, the
one-shot repair branch and `_append_repair` were all written in Unit 6a. What was
missing was three narrow things: nobody *supplied* the callable, `TurnStore` had no
concrete implementation, and **the hook's signature could not carry the answer
back**. It took `Sequence[ToolOutcome]`, which drops the `ToolCall`, so a receipt had
neither the tool name nor the ordinal that `[t1:...]` refers to; and it returned
`str | None`, which drops the verdict entirely. That, not inattention, is why all
three verification columns had no writer.

`agent_run.outcome` was `NOT NULL` with no default, so **no row could be inserted
before the turn ended** -- while `begin_run` has to return an id for
`agent_tool_call` to reference. Every other part of the table was designed for
open-then-close: `started_at` defaults to `now()` and `finished_at` is nullable.
Nobody had found it because migrations 007 to 011 are all DDL and nothing had ever
written the table. `core.py`'s own docstring had described "a row with no outcome and
no finished_at" as a state to avoid -- right about the cause and wrong about the
representation, because that row is the only honest record of a process killed
mid-turn, and forbidding it prevents nothing except counting. Migration 017 makes the
column nullable with a partial index, and argues the two alternatives in place:
writing once at the end leaves a crashed run with no trace, and a placeholder outcome
lands every crash inside some real value.

Two choices that look contradictory and are not. The verifier reads
`outcome.payload`, which is truncated and is what the model actually saw, while the
database stores `outcome.stored`, which is complete: verifying against `stored` would
treat a number the model never received as sourced, recording a guess as evidence.
And `verification_failures` is wider than `verification_passed` -- warn-level
findings are written while the answer still returns, because that column is a trend
indicator and an unrecorded warning cannot be counted.

The budget interaction was caught in review rather than in production. The repair
retry is charged against `max_tool_calls` and `violated()` trips on `>=`, so spending
the last slot ends the *next* checkpoint as `budget_exceeded` -- reporting a tuning
problem where a verification failure had happened, and those two send an operator to
different places. `Budget.can_afford_round_trip` asks first.

The prompt matters more than it looks. With no instruction asking for annotations,
`annotation_coverage` is structurally zero and **L2 and L3 never fire in
production**, however good the unit tests are. Its operator list is generated from
`CALC_OPERATORS` rather than typed, and the asymmetry is worth stating: an operator
the evaluator accepts and the prompt omits is merely unused, while one the prompt
offers and the evaluator refuses is a repair loop that is guaranteed to happen and
that the user pays for.

**Left** `llm/real.py` still unwritten, because no provider had been chosen; the SSE
endpoint deferred to Block 06.

## Unit 6b: numeric_verify with no caller, and two checks that looked like passes

**Built** `numeric_verify` tiers L1 to L3 as pure functions with no caller at all:
harvest the numbers a tool transcript contains, extract the ones model prose states,
bind each to whatever its marker points at, and compare within a tolerance the text's
own precision decides. Plus `app/domain/zh_numerals.py`, so a Chinese numeral in
prose is a number rather than punctuation.

**The tolerance model is the real difficulty**, and it comes from the precision the
text promised rather than from a fixed epsilon: `3.2%` and `3.25%` are two different
claims about a stored `-0.0324`, and only one of them is true. One decimal place at
the ten-thousand or hundred-million scale means precision to the thousand, so the
places count subtracts the exponent -- otherwise a sentence that is correct and
rounded gets rejected.

**Found** Two defects, both by tests rather than by reading the code.

A property test failed on `price=1900.01`. The mask for a bare four-digit year ate
the `1900`, and the verifier compared the remaining `01` against the transcript, so
**every price and every portfolio value between 1900 and 2099** was affected. No
hand-written case used a number in that range and none ever would. Fixed with
lookaround on both sides, forbidding an adjacent decimal point, digit or currency
symbol.

The neighbouring-entity heuristic had never fired once. `harvest()` built its paths
with dots (`t1.quotes.0.price`) while the annotation grammar uses a colon
(`t1:quotes.0.price`), so every path failed to parse, every owner came back `None`,
and **"no finding" looked exactly like "the check passed"** -- missing is not zero,
one layer in. Both sides use the annotation grammar now, with an assertion.

Two judgements about the spec rather than the implementation. **L0 is not a
dependency**: the spec reads as though L1 needs the `agent_tool_call` table, and it
does not -- the guardrail runs in flight, where the loop still holds every
`ToolOutcome`, and the durable row is the auditable copy. And the spec's **hedge
tolerance contradicted itself**: it widened tolerance to 5% for "about" and
"approximately" and only for `[est]`, while the same table said `[est]` is not
compared at all. A tolerance that applies only where nothing is compared can never
fire. What shipped is the half with teeth -- `[est]` is refused outright on an amount
or a return, and a hedged number carrying no `[est]` is checked strictly, or "about"
becomes a word the model can write to escape verification.

Getting the Chinese numeral table past the ASCII gate is its own small decision.
`\uXXXX` escapes plus a romanisation column, all confined to one module; every
codepoint checked against its Unicode name, and re-checked by a test, because the
failure mode of an escape is one wrong digit that still parses and silently means
another character. Putting the table under `schemas/` as a data file was considered
and refused: it would have passed the gate only because `schemas/` is not in
`SOURCE_ROOTS`, which is an omission rather than a decision, and a table placed to
route around a gate is the decay the gate exists to prevent.

**Left** Three blind spots, written into the module docstring rather than left
implicit: attribution error, since an unannotated number passes with only a
warn-level neighbour heuristic; invented causation, where every number checks out and
the because-clause is fiction, which is entirely invisible here; and paraphrase,
which is a fixed grammar against an open one.
