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
