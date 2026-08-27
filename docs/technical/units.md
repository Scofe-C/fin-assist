# Unit history

What each review-gated unit built, what it found, and what it deliberately
did not build. `ARCHITECTURE.md` section 7 is the plan and the current build
status; this is the record behind it. Newest first, in the order the units ran.

Nothing here is a rule. The rules live in `ARCHITECTURE.md` section 6, and the
per-change checks in its section 8; this file is why they say what they say.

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
- [Unit 7b-2: the board, and what only rendering it could settle](#unit-7b-2-the-board-and-what-only-rendering-it-could-settle)
- [Unit 10: the seam held, and the invariant did not](#unit-10-the-seam-held-and-the-invariant-did-not)
- [Unit 9: every verification failure on record was one defect, and it was ours](#unit-9-every-verification-failure-on-record-was-one-defect-and-it-was-ours)
- [Unit 8: the ledger, and four places the design could not be built as written](#unit-8-the-ledger-and-four-places-the-design-could-not-be-built-as-written)
- [Unit 7a: the surface, and what a real client changed](#unit-7a-the-surface-and-what-a-real-client-changed)
- [Unit 6e: the provider, and what only running it could tell us](#unit-6e-the-provider-and-what-only-running-it-could-tell-us)
- [Unit 6d: the seam that keeps reappearing](#unit-6d-the-seam-that-keeps-reappearing)

Ten units ran before this file existed and have no section here. They are listed
so the record is complete; what they built is in `ARCHITECTURE.md` sections 1
and 4, and why is in `docs/LESSONS.md`.

- Unit 1 -- repo skeleton + compose + all migrations
- Unit 1.5 -- English-only source, private docs, schema fixes, gates
- Unit 2 -- job queue runtime + worker scheduling + /metrics
- Unit 3 -- streamer tick pipeline + Redis Lua CAS + minute bars
- Unit 4 -- QuoteProvider + two real WS clients + captured fixtures
- Unit 5 -- alert FSM + outbox + MailHog, and the walking-skeleton acceptance
- Unit 6a -- tool loop + budget + context + replay regime A
- Unit 6b -- numeric_verify L1-L3, pure; no caller yet
- Unit 6c -- verify() in run_turn, the first real TurnStore, and the chat system
  prompt that asks for annotations
- Unit 11 -- daily bars, FX, and a bigger simulated portfolio

## Unit 49: the message a summary stands in for, and a compaction layer that only ran where nobody needed it

Compaction layer 3's other half. `context_retrieve` could name an `agent_tool_call`
row and nothing else, so a turn layer 2 had replaced with a summary was gone for the
rest of that turn -- and the summary block said so outright rather than inviting a
call that could not be served. It says the opposite now: it lists the refs of the
turns it replaced.

### The ordinal disproved the file's own prediction

`results.py` ended by predicting that layer 2 would need **content** addressing,
"because a summary references `message` rows across runs". It did not. `m7` is the
seventh message of this conversation: `message` already has a `seq`, `UNIQUE
(conversation_id, seq)` already makes it a key, and the argument that made `t3` safe
carries over one scope up without a word changed -- an ordinal means nothing outside
the scope the source was constructed against, so a ref the model invents can only
ever miss inside the reader's own data. A hash would have bought a second numbering
scheme, which is what the `t3` decision rejected, for addressing across threads that
nothing wants. The paragraph is rewritten rather than left standing.

### Two shapes, and one of them is not evidence

A `t` ref returns data: splatted at the top level with its `as_of` and its
`data_quality`. An `m` ref returns `ref`, `role`, `content` and `is_evidence: false`,
with no envelope -- a message has no observation time, it has a moment somebody typed
it, and dressing prose in an evidence envelope invites exactly the quotation
`numeric_verify` would then refuse.

That flag is honest rather than aspirational, and the reason is two modules agreeing
while neither names the other. `verification.receipts_from` numbers **every** tool
call of the turn into the whitelist, so a retrieval *is* a receipt -- but
`numeric_verify.harvest` admits a leaf only when the whole leaf parses as a number,
and a sentence does not. So a price inside retrieved prose never reaches the
whitelist, and a model re-quoting its own earlier figure fails verification. Without
that, an old answer could launder its own numbers into evidence and a figure would
become a permanent fact with no `as_of` -- the same failure `domain/summary` refuses
one layer up.

A property nothing checks is a property that stops being true, so it is asserted in
both directions **and** with a control on the first scope. The control is not
padding: without it, "a retrieval grounds nothing" is a passing reading of the two
adversarial tests, and that reading would break `t` retrieval, whose entire purpose
is that a cleared result is still a source.

### Layer 2 was reachable only at the checkpoint that never fires

Found by driving the new capability rather than by reading anything. Sixty-turn
thread, hosted model, two tool calls, context over the threshold -- and layer 2
refused with "the loaded history is not the alternating user/assistant pairs this
layer knows how to replace". The history was fine. The list was wrong.

`core._folded` puts the question being asked into `history` so that round two does
not lose it, and `_append_repair` can add a second message with no tool block at
all. `_this_turn_starts_at` finds this turn's messages by tool-block id, so neither
of those was excluded, `prior` came back odd, and the pairs check refused.

The consequence was not a wrong summary. It was **no summary, at every checkpoint
except the first** -- which is the opposite of the one that matters, because a
context goes over the threshold *because* tool results arrived. Unit 47 verified the
first checkpoint, where `history` is exactly what the driver loaded, and could not
have seen this. Unit 49 saw it because a summarized turn had finally become worth
fetching back.

`context.THIS_TURN` marks what `core` appends and `summarize._thread_history` trims a
trailing run of it. A mark is a fact where parity was an inference: it held for one
appended message and at two would have summarized the question and its repair as
though they were a prior turn, which is worse than refusing. The trim is trailing
rather than a filter, because a mark in the middle can only come from `history`
being assembled wrong and filtering would remove half a pair -- producing a refusal
that blames the shape of the history, which is the misdirection being removed.

### The one line that made it reach a user, and the mutant that found it untested

`conversation_id=conversation_id`, where `api/v1/chat.py` builds the store. Set to
`None`, every unit test, every contract test and every live run still passed
identically, and every `m` ref in production would have answered "no earlier
conversation". A defence that exists and can never fire is Unit 46's button behind
an impossible condition, one unit later.

Two contract tests over replay regime A now kill that mutant, and they assert on
`agent_tool_call.result` rather than on the answer -- the model is a recording and
would have said the same thing with an empty context. The recorded answer
deliberately does **not** quote a figure out of the retrieved prose: that is what
`numeric_verify` refuses, and having this test fail there would be the right refusal
in the wrong place.

### Two things that had to stay apart

`MemoryTurnStore` takes the history. A Postgres-only `fetch_message` would have
reproduced, in the module whose docstring warns against it, the exact defect that
module exists to prevent: a branch regime A can never exercise, taking the "not
found" path forever while the path that matters ships untested. The driver passes
the same sequence it put on `ThreadContext.history` -- one list read two ways, not a
second copy of the conversation that could disagree with the prompt.

And the refs may carry digits while the summary may not. `domain/summary.defects_in`
runs on the model's text before the header is joined to it, so `m3` is an address in
one string and a refusal in the other. `SUMMARIZER_PROMPT` is untouched: asking the
summarizer to name a ref would be asking it to fail its own gate.

### Live verification

Four runs, two providers, and the interesting ones are the two that did not go to
plan.

- **Local Qwen, sixty-turn thread.** Layer 2 replaced the earlier turns; the model
  called `context_retrieve` with `m2`, recovered the planted fact, verified, and
  completed at no cost. The retrieval path firing on a model with no idea it was
  being tested is the whole point of the exercise.
- **Local Qwen, second attempt.** It picked `m32` out of 116 refs, got filler back,
  and said honestly that the names were not there. Recorded rather than fixed: the
  header lists every replaced message, so its usefulness degrades with thread length
  while the summary is what tells the model *which* ref to want. That is an
  observation about summary quality, and it points at the incremental summary that
  persistence would enable.
- **Hosted model, before the boundary fix.** `budget_exceeded`, with compaction
  reporting a malformed history. The defect above.
- **Hosted model, after.** Fifty-eight turns summarized, 116 refs, 88,649 characters
  down to 324; the model called `context_retrieve('m1')` and quoted the first message
  of the thread back word for word; verified, completed.

The probe that made the last one decisive is worth keeping: ask for **verbatim
wording**. A summary can carry a name -- the hosted summarizer kept "Northgate
Securities" and "Priya" in 297 characters -- so a planted fact is not proof that
anything was retrieved. Nothing but the row itself can supply the exact words.

### Deliberately not built

Persistence, still. `conversation.summary`, `summary_upto_message_id` and
`summarizer_version` have had no writer since migration 007 and still do. Layer 3
changes what a summary has to be -- an index rather than a sufficient account, since
a dropped detail now costs a tool call rather than the detail -- but it does not make
a long thread cheap. That remains the next piece, and it is where the
one-pass-over-the-whole-span decision should be revisited.

---

## Unit 48: a local model, and a truncation nothing in the response admits to

`LLM_PROVIDER=ollama` puts a Qwen running on this machine on any turn. The point is
cost: every prompt change, every compaction experiment and every scratchpad driver
until now has been billed to a hosted provider, and the local one is free.

It is the third provider and the first that is not a service, which is where the work
was. Gemini and DeepSeek differ from each other in details; this one differs in the
shape of the problem -- no credential, no list price, no vendor, and instead a card
with a fixed amount of memory.

### The failure that made it a client rather than an adapter

**Ollama truncates a prompt longer than `num_ctx` and returns 200 with nothing to say
about it.** `done_reason` is `"stop"`, there is no error field, and the only evidence
anywhere in the response is that `prompt_eval_count` stopped exactly at the ceiling.

Found by probing rather than by reading: a canary word placed at the very start of a
long prompt, and the model asked to repeat it.

    15,000 chars   prompt_eval 2,453   canary returned
    150,000        prompt_eval 8,192   canary gone, answered "accounts"
    300,000        prompt_eval 8,192   canary gone
    300,000 at num_ctx 32,768          prompt_eval 32,768, canary still gone

So the server's default window here is **8,192** -- a quarter of what
`DEFAULT_COMPACT_THRESHOLD` permits a prompt to be -- and what truncation drops is the
**front**: the system prompt, the tool contract, the rule that numbers come from
tools. A model reading half a prompt invents the other half, which is the failure
ARCHITECTURE section 6 already names for a truncated JSON document, arriving through
the prompt instead.

The answer is two halves, and `fixtures/providers/ollama/chat_truncated.json` records
the case both are for: `num_ctx` goes on every request, and a response whose
`prompt_eval_count` reached it is refused with `TruncatedPrompt`. The provider's own
count is exact where `estimate_tokens` is a guess, so the check is a comparison of two
numbers. It is a `ModelError` rather than `ModelUnavailable` because every model in the
chain has the same window or a smaller one -- degrading would send the same oversized
prompt somewhere it truncates sooner.

**And there is a second silent cut the first guard cannot see.** The window holds the
prompt *and* the generation, so a prompt that fitted can still push the front out while
the answer is being written. Measured: `num_ctx` 4,096, a 3,638-token prompt, a
1,537-token answer, `done_reason: "stop"` -- a sum of 5,175 and nothing anywhere saying
the model lost its instructions half way through writing. So the guard is on the
**sum**, and the room a prompt may occupy is `num_ctx - MAX_OUTPUT_TOKENS`.

### The layer this nearly made unreachable, which is last unit's lesson again

The guard fires at 16,384 real tokens. `DEFAULT_COMPACT_THRESHOLD` is 30,000 in
`estimate_tokens` units, and this tokenizer is more efficient than bytes-over-four by a
measured 0.593 -- so 16,384 real is about 27,300 estimated, *below* the threshold. A
growing context on this provider would have hit the refusal before it ever reached the
point where compaction runs, and **both compaction layers would have been unreachable
code** -- including the layer 2 built the week before, whose own unit record is about
exactly this failure. Reintroduced by a constant in a different file.

So the ceiling is on the seam. `LLMClient.context_budget` is `None` for a provider that
owns its own window -- both hosted ones -- and the number of estimate-units for the one
whose window this side sets; `compaction.threshold_for(client)` is the `min` the drivers
now pass. On this box that is 20,480 estimated against a guard at 27,300, and the
relationship has a test in the shape `test_layer_2_is_reachable_at_the_cap` already
had.

### Three shapes the recordings settled

Everything in `fixtures/providers/ollama/` came from a real local server, through a
capture script that imports nothing from `app/agent/llm/` -- the circularity rule the
other two capture scripts already state. Three of the shapes are this API's own and
none is what an OpenAI-compatible endpoint does:

- `arguments` arrives as a JSON **object**, not a string. A decoder written from the
  DeepSeek client would call `json.loads` on a dict and fail on every tool call.
- `num_predict` is a hard stop and reports `done_reason: "length"` -- the one value
  that maps to `max_tokens` and makes `Completion.truncated` true. Recorded because
  the output ceiling is also what `context_budget` subtracts, so a server that ignored
  it would make that subtraction meaningless.
- `done_reason` is `"stop"` even on the round that asked for tools, so there is no
  tool-call reason to branch on and `wants_tools` has to read the calls.
- a tool result goes back identified by `tool_name`, because there is no
  `tool_call_id` field -- the correspondence between a call and its result is
  **positional**, which `chat_parallel_fan_out.json` records being accepted.

And a fourth that is a correctness risk rather than a shape: qwen3 answers with a
`thinking` field beside `content`, and the recorded reasoning quotes the price. Text
that quotes a figure the answer never claimed is text `numeric_verify` would go
looking for in a transcript, so `thinking` never reaches `Completion.text` and a test
asserts the recording still contains the number that makes that concrete.

### What a card with 8GB decides

Two constants come out of measurement rather than preference.

**`num_ctx` is 16,384**, because that is the largest window that keeps a 7B at Q4
wholly on the GPU. Reading `size_vram` off `/api/ps`:

    num_ctx    resident   in VRAM
     4,096       4.9GB      100%
     8,192       5.3GB      100%
    16,384       6.3GB      100%
    32,768       8.7GB       76%   -- a fifth of the layers on the CPU

The models declare 32,768 and it works; what the spill costs is generation speed for
the rest of the session. The arithmetic that follows is worth stating: bytes-over-four
over-counts this tokenizer by about 1.7x (42,700 characters, estimated at 10,675
tokens, really evaluated as 6,327), so a prompt at the 30,000 compact threshold is
around 17,600 real tokens -- just past the window. That case is now a loud refusal
instead of a silent cut.

**`qwen3:14b` is known but is not in the default chain.** 9.3GB against 8GB. It is also
what produced `model_unavailable.json`: a 500 whose body is one string, `model failed
to load`, mapped to `ModelUnavailable` so the chain degrades. On one card exactly one
model is resident at a time, which is what makes the degrade chain here the ordinary
path rather than an exotic one.

### Live verification, and what a 7B is measurably worse at

Three real turns through `scripts/try_agent_turn.py`, against the running stack.

- **cold**, `qwen2.5:7b`: `budget_exceeded` at 45,016ms, zero tokens. The load alone
  outran chat's wall budget (run 11987).
- **warm**, same model and question: `completed` in 12.8s, one tool call, verification
  **passed**, cost `0`, and the answer carried `[t1:quotes.0.price]` (run 11988). A 7B
  running locally follows the annotation grammar.
- **warm, two tools**: `completed` in 15.4s, verification passed -- with
  `annotation_coverage` at **0.33**, one citation on three figures (run 11989). L1
  still grounded every number, because it reads the transcript; what a low coverage
  costs is L2 and L3, which only fire on an annotated number.
- `qwen3:8b` on the same two-tool question: `budget_exceeded` at 45,015ms after three
  tool calls (run 11990). Its reasoning pass does not fit chat's budget on this card,
  which is why the 7B leads the chain.
- **"How is my portfolio doing?"**, one tool: the model wrote a per-holding table with
  a `[calc:pct(...)]` citation on each row -- and paired every expression with the
  *next row's* value. `numeric_verify` rejected eight of them, the repair round ran, and
  the answer was **withheld** (run 12137, `verification_passed = false`, coverage 0.32).
  Nothing wrong happened here: a model produced confidently wrong figures and the check
  that exists for exactly that did not let them out.

Those last two are the honest summary of a local model: it is free, it works, it reaches
less of the verification stack than a hosted one does, and the part of the stack it does
reach earns its keep.

The compose default was verified separately, because a shipped default nobody has
reached is a claim rather than a setting: `docker compose exec web-api` fetching
`http://host.docker.internal:11434/api/version` answers `{"version":"0.18.2"}`.

**And compaction was driven on this provider rather than left reachable in
principle**, which is the same distinction the reachability fix was about. A thread of
eight synthetic turns assembling to 22,569 estimated tokens, against the
`threshold_for(client)` of 20,480 that the driver now computes: layer 1 had nothing,
layer 2 summarized six turns, history went from 16 messages to 4, and the summary
passed the gate -- digit-free, marker-free, and still carrying what mattered ("cares
only about US equities... one alert on NVDA is armed but not close to firing"). The
turn then completed in 19.1s, the summarizer's 30,076 input tokens inside the run's
total, and the truncation guard stayed quiet because the compacted prompt was well
inside the window.

Two things that run also showed. On a longer history the same model put a timestamp
into the summary -- `2026`, `-08`, `-26` -- and `domain/summary` refused it, twice,
naming every fragment; the pass reported no progress and the turn ended honestly. And
the answer after a successful compaction was **withheld**, because the model wrote
`[t6:symbols[0` -- a malformed ref naming a call that never happened. A 7B is worse at
citation *machinery* than at citation *discipline*, and both times the machinery around
it did its job.

### Seams, and one that had to become optional

`Provider.key_field` is now `str | None`, and `None` is a real answer rather than a
gap. The obvious alternative -- an empty `key_field` -- goes through
`settings.require_secret`, whose whole job is to refuse an empty value **naming the
variable**, so a keyless provider written that way fails at startup telling somebody to
set a variable that does not exist. What it declares instead is `settings_field`, plus
`options` for anything else the constructor needs off `Settings`.

`budget.PRICING` carries zero for these models, which looks like the mistake the table's
own comment refuses for Gemini's free tier and is the opposite of it: a free tier is a
discount on a priced service, and a local model has no list price at all. The
consequence is written where it will be read -- **for this provider `max_cost_usd`
cannot bind**, and `max_wall_ms` is what does.

`TRIGGER_PROVIDERS` gains nothing. A provider whose cold start can be half a minute
must not be any trigger's default, which is the argument already in that table about
DeepSeek and `alert_enrich`; `resolve` puts explicit configuration first, so naming it
is how it is used.

### What this unlocks, and what is deliberately not here

Replay **mode B** -- a real model against a frozen database -- has been unbuilt partly
because every run costs money. It does not any more. That is Block 08's work and not
this unit's, but it is the reason this one is worth more than the sum of its files.

Not here: any change to `MODEL_SAFE_USER`. This is the first provider whose data
question answers yes, and structurally rather than contractually -- the request never
leaves the machine. Relaxing the one constant that decides whose data may reach a model
is a decision to take on its own, and today it would change nothing, because every
driver already runs as the seeded user.

Also not here: automated tests that call the local model. CI has no GPU, no Ollama and
no network, and a local model is not deterministic -- so the tests replay the
recordings, exactly as they do for the two hosted providers, and the live model is what
a person drives.

## Unit 47: compaction layer 2, and the cap that made it unreachable

Block 04 designs three compaction layers. Layer 1 -- clearing old tool results -- shipped
in Unit 6c and is free, lossless and pure. Layer 2, the reversible summary, was the one
absent layer, and `domain/threads.MAX_TURNS` existed as its placeholder: its own comment
said so, and said it was the single line to revisit when the summary landed.

**What layer 1 structurally cannot do is exactly what layer 2 does.** `refs_from`
enumerates *this turn's* tool calls, so a message whose `tool_use_id` this turn did not
produce is not in the map and is never rewritten. `summarize.eligible_turns` reads the
same map the opposite way: everything before the first message this turn appended is
prior conversation, and that is what it replaces. The boundary is not a convention that
could be relaxed, and the test asserts the **partition** rather than each half.

### Two things measured before anything was written

**Can a real model satisfy "no digits at all"?** The rule is only worth having if a
summary can pass it; a gate nothing can satisfy is a layer that always reports no
progress. Measured first, against the live provider with a four-turn conversation full of
prices and two candidate prompts: the strict one came back at 249 characters with no
digit and no marker in them, the looser one at 387. So the strict rule was frozen and the
loose one thrown away.

**Could layer 2 ever be called at `MAX_TURNS = 20`?** No, and this is the finding that
shaped the unit. Chat's `max_compactions` is 2, and layer 2 only runs on a pass where
layer 1 found nothing -- which means the context is over the threshold with nothing
clearable. `estimate_tokens` over a real assembled prompt:

    prefix, before any history                        2,980
    one long turn                                       268
    twenty turns, history alone                       8,350   (28%)
    twenty turns + the two 32KB results layer 1 keeps 24,842   (83%)
    sixty turns, history alone                       19,090   (64%)
    sixty turns + those same two results             35,582  (119%)

At twenty, the worst context a turn can build is five thousand tokens short of the
threshold. So the summarizer, its prompt, its gate and its repair path would all have
shipped with no path able to reach any of them.

`MAX_TURNS` is therefore 60, and the two tests now pin **two** relationships rather than
one: history alone stays under the threshold, so no turn opens by paying for a summary
before it has read the question; and history plus the results layer 1 may never clear
goes over it, so layer 2 is reachable. Mutating the constant fails one test in each
direction.

### The gate is the mirror of `numeric_verify`, deliberately

`domain/summary` refuses any digit, any Chinese numeral and any bracketed marker.
`extract_numbers` grew a `mask=False` reading rather than a second scanner, and the
argument for the strictness is that the two entry points face opposite risks:
`mask_non_financial` exists so a correct **answer** is never withheld over a timestamp,
and a summary has no transcript, so the same masking is a hole. "The value on 2026-08-26"
is exactly as unanchored as "$412,880.14", and it is what a model writes when told not to
write the second.

The marker rule is a different failure with the same cause. History goes back into the
prompt raw, so the turns being summarized are full of `[t1:quotes.0.price]` -- and in the
turn that reads the summary, `t1` names *that* turn's first tool call. A copied ref does
not dangle; it resolves to the wrong thing.

One repair attempt, then the pass reports no progress. The summary is never edited into
compliance, because a check that mutates output is not a check.

### Three seams that had to move

- **`Compaction` carries `Usage` back.** The `Budget` is a local in `run_turn`, so a hook
  that spends tokens had no way to say so -- and Block 04's first constraint on
  summarizing is that the call is billed to the same `agent_run`. It is returned on the
  refused paths too and charged **before** the progress check: a run that gets cheaper
  when it goes wrong cannot be reasoned about. The same seam lesson as Unit 6c's verify
  hook, which returned `str | None` and threw the verdict away.
- **The compaction hook is now inside the wall deadline.** Layer 1 could not wait, so the
  hook sat outside the `asyncio.timeout` that wraps the model call. Layer 2 waits on a
  provider, and an unwrapped hang would have ended the turn through the driver's own HTTP
  timeout and been reported as the provider's fault -- the defect Unit 24 already fixed
  once, in the other place a turn waits.
- **A pass does one thing.** `compact_context` runs layer 1 and returns if it cleared
  anything; the loop re-measures and calls back. Doing both would spend a model call the
  free layer might have made unnecessary. When both decline, the reason is **composed**,
  because "compaction made no progress" carrying only the conversation half sends a
  reader to look at a thread when the answer may be one enormous tool result.

### Live verification

Against the running stack and the real provider, with a thread of eight synthetic turns
and the threshold lowered so the first checkpoint trips -- which is the structural case
`MAX_TURNS` used to prevent, reproduced deliberately.

**Driven through `run_turn` rather than through `POST /v1/chat`**, and that qualification
is the honest one: arranging a real thread that trips the real 30,000 threshold means
sixty real turns, and what the endpoint adds to this path is an import and one argument.
So the hook, the gate, the charge and the loop are exercised live; the HTTP driver's own
use of them is not.

A context of 15,697 tokens over a 10,000 threshold, an empty transcript, layer 1 with
nothing to clear. Layer 2 summarized six turns, history went from 16 messages to 4, and
the summary passed the gate on the first attempt while carrying the one thing that
mattered from those turns -- that the user cares about US equities and not the crypto
side -- with no digit in it. The turn then made three tool calls, verified, and
**completed**. The stored row reads `cost_usd 0.007321` and `tokens_in 15,544`, and the
summarizer's 386 input tokens are inside that figure.

Two earlier runs at tighter thresholds are worth keeping as well: both ended
`budget_exceeded` with the composed reason naming *both* layers, which is what that
sentence is for -- and one of them showed the second pass declining rather than
summarizing a summary.

One observed property that is not a defect but is worth writing down: the summarizer
shares the turn's client, so a summary call that meets a rate limit **degrades the chain
for the rest of the turn**, the answer included. That is the right trade -- a second
client would bill a different chain and would send the same conversation to a provider
chosen by nothing -- but it means a compaction pass can change which model answers.

### What is deliberately not here

**Granularity.** A pass summarizes the whole eligible span in one call -- fifty-eight
turns at the cap -- rather than compressing the oldest few. A chosen limit, and named
because the size guard cannot see it: refusing a summary longer than what it replaces
bites on a short span and is trivially satisfied on a long one. Slicing would cost a
model call per slice, each with its own gate and repair path, and `max_compactions` is
two. The shape that changes this is an *incremental* summary folding new turns into a
stored one, which is persistence's decision rather than this unit's.

**Persistence.** Nothing writes `conversation.summary`, `summary_upto_message_id` or
`summarizer_version`, which have had no writer since migration 007. The summary lives for
one turn: `message` stays the record, `build_context` re-derives, and a bad summary can
never become a fact about the thread. That is a stronger guarantee than the design asked
for, and it is why the cap's first bound matters -- without persistence, a thread whose
history alone exceeded the threshold would pay for a summary on every turn.

**Retrieval of a summarized turn.** `context_retrieve` reads `agent_tool_call` and cannot
name a `message` row, so the summary block says the turns are not retrievable in this
turn rather than inviting a call that cannot be served. That is the remaining half of
layer 3.

**A fifth version number with nowhere to live.** `SUMMARIZER_VERSION` is `summary@1`, its
own namespace rather than a fourth `prompt_version` spelling -- rewording the chat prompt
does not make an old summary wrong, and rewording this one does not invalidate a chat
evaluation. It is logged with the pass and stored nowhere until persistence lands.

## Unit 46: the card stack, and a button behind a condition that could never be true

Unit 45 gave a thread a second turn. The page still rendered one `AnswerPanel` and threw
the previous answer away, so **the model remembered more than the reader could see**: a
follow-up like "and what did I pay for it?" was answered from a question no longer on
screen. The thread id was deliberately held in React state and kept out of
`sessionStorage` for that exact reason -- a thread surviving a reload with nothing
rendered is a memory nobody can look at.

This is not new design. `docs/blocks-frontend/page-ask.md`'s "Runs" section specified the
stack before chat was multi-turn, said in as many words that it "upgrades to multi-turn
without a redesign", and its acceptance 8 is this. What was owed was the debt, not a
decision.

**What it is.** `frontend/lib/chat-stack.ts`, pure and tested, owns what a card is:
`openCard`, `dropCard`, `noteIds`, `settleCard`, `endThread`, `cardState`, `cardStatus`,
`pendingCard`, `threadBreaks`, `readStack`/`writeStack`, `clockLabel`. `AnswerCard`
renders one; `ChatClient` owns the clock, the ids and the network. The stack and the
thread it continues are one blob under one `sessionStorage` key, written by one
function -- a stack without its thread would continue a conversation the cards do not
show, and a thread without its stack is the invisible memory again.

`fin-assist.chat.run_id` is **gone**, not kept beside it. The run in flight is the newest
card with an id and no answer, which is the same fact the separate key held; two places
holding one fact is the shape this codebase has paid for repeatedly.

### A recovery button behind a condition that could never be true

`ChatClient`'s 429 branch offered "show the running turn" under `phase === "busy" &&
runId !== null`, and `ask` set `runId` to `null` four lines earlier, before the request
that could be refused. So the offer was unreachable on every path that could produce it,
and had been since Unit 7b-1. With a stack there is something to point at: the refusal
drops its own card and the button reads `pendingCard`, which is a *different* turn's run
by construction.

The same reset is why the four refusal branches now drop the card they opened. A card
with no run id that nothing is driving can never settle and can never be recovered, and
leaving one behind would have been the first way to make the stack lie.

### The card the trail was speaking for, while the trail said nothing

Found by driving the real page, and not findable any other way. A stack restored from
storage with a turn still in flight puts that card into recovery, which makes it the
*active* card, which suppressed its status sentence in favour of the progress trail --
and `ProgressTrail` renders `null` when it has no events, which a restored card never
has. So a card being polled for up to a minute rendered an empty body.

The fix is a second function rather than a branch: `cardState` answers what a card **is**
(`settled` / `pending` / `orphaned`), `cardStatus` answers what to **say** about it, and
they are different because the second depends on what else is on screen. Its branch order
is the rule, and branches four and five are the pair worth naming -- the same idless card
is silent while this page is posting it (the button already reads "Asking") and orphaned
when nobody is driving it.

### Two claims the mutations refused to support

Fifteen mutants, each applied to `lib/chat-stack.ts` from a scratchpad copy -- never
`git checkout`, which is Unit 45's lesson. Thirteen died immediately. The two survivors
were both **my own claims**, not weak assertions:

- `threadBreaks`'s skip over a card with no thread id survived, because the case I had
  written -- the same thread on both sides of an orphaned card -- is already handled by
  the `previous !== null` guard. The test now also carries *different* threads on both
  sides, which is the case only the skip answers, and the mutant dies.
- `hourCycle: "h23"` versus `hour12: false` survived, and the docstring claiming `h23`
  is the one that avoids "24:05" was asserting a difference this Node does not have. Both
  render `00:05`. The comment now says what **is** observable: with no hour-cycle option
  at all, `en` renders "12:05 AM" and `zh` renders "00:05", so the clock on a card would
  change shape with the language. Measured, and the test claims nothing further.

### Two specified fields that are deliberately absent, with the reason

- **The account scope on a card.** Nothing scopes a turn: `POST /v1/chat` carries no
  account and the holdings tools declare no arguments at all, which `ChatRail` and
  `ChatHeader` already say out loud. And the *persisted form* has no source for one --
  `conversation`, `message` and `agent_run` carry no account column. A field that would
  be null in every row a future list endpoint could return is not the persisted form.
- **Cost per run "only when Settings -> cost visibility is on".** There is no such
  preference; `PREF_KEYS` is five and none of them is this, and `AnswerPanel`'s footer
  prints cost unconditionally today. Inventing a sixth preference to gate a figure that
  is already shown was not this unit's work.

Also absent, and both blocked on the same missing endpoint: persisted history across
sessions, and `/chat`'s "full run history with search". The card is shaped as the
persisted form precisely so that arrives as a data source rather than as a rewrite.

### Live verification

Against the running stack, over CDP, at 1440px.

A synthetic blob covering all three card states plus a thread boundary rendered
correctly, newest first: the boundary sentence above the card that opened a new
conversation, the orphaned card carrying the unrecoverable sentence, the settled card
carrying "finished while you were away" above its answer and footer. That run is what
exposed the empty pending card described above; after the fix it reads "This turn is
still running."

Then two real turns. Run 11539 answered "what is BTCUSDT trading at?" -- card, clock,
run id, three steps, verified answer, cost. **A reload kept the card, the answer and the
thread** (6129) and dropped only the trail, which is what a settled card should not
carry. Run 11540 then answered "And what did I pay for it?" -- a sentence with no subject
in it -- with BTCUSDT's average cost, from a stack showing two cards, one thread, no
boundary. `message` holds four rows under 6129.

One tooling note worth keeping: the first driver script typed into
`document.querySelector('input')`, which is not the chat box -- the shell renders inputs
before it -- and the symptom was a form that submitted with nothing happening at all,
because a controlled input whose React state never changed hands `ask()` an empty string.
Select the control, not the first one of its kind.

## Unit 45: a second turn on one thread, and three tests that proved nothing until they did

`POST /v1/chat` was strictly single-turn: `ChatRequest` carried one field, every request
ran an unconditional `INSERT INTO conversation`, and messages landed at a hard-coded
`seq=1` and `seq=2`. So a reader could ask a question and could not ask a second one
about the answer.

Almost none of the work was new machinery. It had been built and had nothing to act on:
`ThreadContext.history` was a field nothing filled and `build_context` already placed it
in `messages`; `preferences_of` existed for a caller that did not yet exist, with
`DEPENDENCIES.md` predicting in as many words that "multi-turn adds a caller and no
path"; `store/preferences.propose`'s `conversation_capped` branch described itself as
"inert in this build"; `conversation.skillset_version` had existed since migration 007
with **no writer at all**. What this unit added is the turn, and the things that only
become wrong once there is one. `DEPENDENCIES.md`'s **A second turn on one thread**
carries the reasoning; what follows is what building it found.

### Three tests I wrote that did not test what they said

This is the part worth keeping, because all three passed on the first run and two of
them would have passed with the thing they name deleted.

**The proposal cap.** `conversation_capped` was written for exactly this unit and had
never fired. The test put two `[pref:...]` markers in two turns of one thread and
asserted one proposal landed -- and it passed with the cap's `return` deleted, because
`ON CONFLICT (user_id, pref_key) WHERE status = 'proposed'` already permits one
unresolved proposal **per key**, so the second came back `locked` and the count was
still one. Two mechanisms, one observable. Rewritten with two different keys, it failed
with the cap deleted and passes with it -- and the rewrite needed two more facts to be
true at all: `goals+=` is a grammar refusal because that key's kind is not `list`, and a
value the seeded user already holds is `no_change`, so an earlier draft proposed nothing
and asserted nothing.

**History as a verification whitelist.** The claim is that a figure stated on turn one
does not license repeating it on turn five, because that number has no `as_of` any more
-- the failure "summaries never restate specific numbers" is about, arriving through
history rather than through a summary. The test makes turn two call no tool and repeat
turn one's price. Two attempts at breaking it deliberately did not: a receipt whose
value was the whole prose string changed nothing, because L1 reads JSON leaves. Only a
receipt carrying the **number itself** as a leaf reproduced the failure -- and then the
answer published, `verification: passed`. So the test does discriminate, and it took
three tries to know that rather than assume it.

**The cap being "measured".** `domain/threads.py`'s first comment claimed `MAX_TURNS`
was measured, in the way `tokens.css`'s eight categorical slots are. The measurement
says otherwise: twenty deliberately wordy turns assemble to about 8,350 tokens against
a 30,000 threshold, 2,980 of which is the prefix before any history at all. The ceiling
is past a hundred. So twenty is a **product** judgement and the comment was overstating
its own evidence. The test now pins the *relationship* -- a full thread fits with a
stated share to spare -- which fails on a prefix growing into the budget and stays quiet
about a number somebody chose. Verified by raising `MAX_TURNS` to 100: 29,830 tokens,
and the margin assertion fires.

### Why the cap exists at all, which is not caution

`compaction.refs_from` enumerates **this turn's** tool calls, so layer 1 can never
shrink loaded history -- prior turns are structurally untouchable and
`tests/unit/test_compaction.py` asserts it in both directions. Layer 2, the reversible
summary, is the absent layer.

So an oversized thread reaches `run_turn`'s first checkpoint with an empty transcript,
finds nothing to clear, and ends `budget_exceeded` with the reason "this context holds
no tool results, so clearing them cannot make it smaller" -- before any model call, with
no answer at all. A sentence about compaction attached to a problem compaction cannot
solve. The cap is what lets the one sentence on this path be the true one, and the
contract test asserts the message does **not** mention compaction.

### The invariant that had never needed an enforcer

Section 6 promises the tool list, the skill index and the preference snapshot are frozen
within a thread. Only the third was enforceable, because a thread could not outlive a
request. Migration 028 records the other two on `conversation` -- giving
`skillset_version` its first writer since 007 -- and a moved version refuses a later
turn.

That is Block 04's own reading rather than a new rule: "a new tool takes effect for new
Threads only", and a running process cannot hold an older registry, so the honest
consequence is that turn seven does not happen on this thread. Deliberately not extended
to `prompt_version`: section 6 names three things and the prompt is not one, and adding
it would settle whether a `chat@` bump is breaking for a thread in flight.

**A NULL recorded version refuses rather than matching.** Every pre-028 row has one, and
a comparison that let NULL pass would let exactly those threads resume under any toolset
at all. Verified live by setting the column to NULL and getting the same 409.

### A gate that could only be satisfied by avoiding a word

`tests/unit/test_gates.py`'s chat check sliced `class ChatRequest` up to the first blank
triple -- **including the docstring** -- and asserted the word "user" did not appear. It
already had to strip `user_message` out to work, and this unit is where the cost landed:
the class gained a paragraph about continuing a thread, and any phrasing containing "the
user" would have failed the gate with a message about a user-shaped field.

The fix is not a carefully worded docstring. It reads field names off the AST now,
through the same `_body_fields` helper the other modules' version of this gate already
used -- whose own comment records the reason, and had named chat's weaker check as a
known exception. Mutation-verified: adding `on_behalf_of_user` to the body fails it.

### The smaller decisions

**The refusal is a status, not an SSE event.** The route's own docstring says validation
happens before the first byte because a status cannot change once `text/event-stream` is
on the wire, so this is the one place on the API where a business-rule refusal is a 4xx
rather than a 200 with a token -- the transport decides, not a change of mind. The check
runs in the handler on its own connection and `_run_chat` resolves the thread again,
which is two reads with one authority rather than a duplicate: the second needs the
preferences and the history anyway.

**Nothing is spent on a refusal.** No `agent_run` row, no `message` row. Asserted, the
same shape `report_narrative` uses, for the reason given there: a run opened is data
prepared to be sent.

**The answer's `seq` is the question's plus one**, never a second read, because
`history_for` finds a reply at exactly `seq + 1`. That adjacency is one decision written
in two files, and the looser version breaks on a withheld answer in the *middle* of a
thread: `1 user, 2 assistant, 3 user (withheld), 4 user, 5 assistant`, where "some later
assistant row exists" keeps row 3 and hands the provider adjacent `user` roles. Caught
while writing the SQL, which is the only place it would have shown.

**`updated_at` got a writer for the mirror of `token_estimate`'s reason.** It is `NOT
NULL DEFAULT now()` with no trigger, so on a reused conversation it would permanently
equal `created_at` and claim, in a column named for the opposite, that nothing had
happened. `token_estimate` stays NULL because it *can* abstain; this one cannot, so it
has to be true.

**The id travels twice, and the loop stays out of it.** `run_started` carries it after
the commit that makes the row durable -- the only moment a client whose stream dies
mid-turn could learn its thread -- and `ChatAnswerOut` carries it so a reconnect through
`GET /v1/chat/runs/<built-in function id>` recovers the thread and not only the answer. It is added in
`_progress_json` rather than on `core.Progress`, because the loop imports no driver and
does not know what a conversation is.

**The BFF rebuilds the request body**, so an unknown key is silently dropped rather than
refused -- which is why a new field there is two edits and not zero, and why the live
check that matters is a *malformed* id returning 422: had the field been dropped,
upstream would have seen only `question` and answered 200.

### What it deliberately did not build

**The card stack**, which is Unit 46 and is a spec debt rather than a design question:
`docs/blocks-frontend/page-ask.md` already specifies cards carrying an id, a timestamp
and the scope they ran against, explicitly as the shape that "upgrades to multi-turn
without a redesign". The client keeps the thread id and posts it, so multi-turn is
reachable in the product -- but the page still renders one answer, which means **the
model remembers more than the reader can see**. That is the honest state to stop at and
the reason the thread id lives in React state rather than `sessionStorage`: a thread
surviving a reload would be a memory with no way to look at it.

**Compaction layer 2.** The cap is its placeholder and `MAX_TURNS` is the line to
revisit when it lands.

**A thread list endpoint.** `page-ask.md`'s dependency table already marks run history
as v2; a client holds its own id for the session.

**A multi-turn eval.** `evals/harness.py` sets neither `history` nor `preferences`, and
no eval exercises compaction at all. Recorded as a known gap belonging to Block 08
rather than fixed here.

---

## Unit 44: two folding rules, and the fallthrough that folded a transfer as income

`transfer_in` and `transfer_out` were storable and unfoldable, which is the worst pair of
properties a row can have: legal at the write door and fatal at every read. One of them in
the ledger put `/`, `/holdings` and `/holdings/[symbol]` into their whole-page refusal
state, so "I moved my shares to another broker" had no answer anywhere in the product and
the nearest thing to one broke it.

The arithmetic was never the hard part. `transfer_in` is a `buy` and `transfer_out` is a
`sell` **minus its last line** -- changing brokers is not a disposal, so booking realized
P&L for one manufactures a trading result out of paperwork, which is the same failure class
as folding a correction as a sale. What made this a unit is that the widening touches five
literals that must move together and each of them fails differently alone.
`DEPENDENCIES.md`'s **`txn.kind`, or a folding rule** carries the reasoning; what follows is
what building it found.

### The fallthrough that folded a transfer as income

`_apply` ended in `else: _dividend(state, txn)`. So widening `FOLDABLE_KINDS` and
`_EFFECT_BY_KIND` without adding a branch there did not raise -- it folded the new kind as
**income**: `realized_pnl` moving, the position not moving at all, and nothing anywhere
saying so.

This was measured rather than predicted, and deliberately: the plan's own ordering was to
write the core assertion, widen the set, and look at the red. A ten-share ledger with one
`transfer_in` came back with 1198 of realized P&L and a quantity of ten. Every figure was
a number; none of them was a refusal.

`_apply` names all six kinds now and its final `else` raises. The raise is unreachable --
`_refuse_unfoldable` answers first -- and that is the point of it: it costs four lines and
converts the whole class of "somebody widened the set and missed a branch" from a wrong
number into a crash. A test pins `set(_EFFECT_BY_KIND) == FOLDABLE_KINDS` beside it,
because those two literals had nothing at all holding them together.

### The alias that made a kind correctable before it had a mirror

`REVERSIBLE_KINDS = FOLDABLE_KINDS` is an alias, so the statement that widened the fold
made transfers correctable in the same breath. `mirror_of` then checked
`target.kind not in REVERSIBLE_KINDS` -- which passed -- and did `_MIRROR_KIND[target.kind]`
one line later, with no entry there. A `KeyError` on a route where every other branch is a
200 with a token.

Predicted during the pre-flight rather than met, which is why the plan file carried it as an
ordering constraint. The fix is not the two mapping entries: it is that the guard now reads
`_MIRROR_KIND`, so the table that has to answer the question is the table the guard asks. A
kind entering `FOLDABLE_KINDS` without a mirror now lands on `unsupported_target_kind`, and
a contract test drives that path on `fee` -- the only kind left that can demonstrate it.

### The price the schema does not require, and the call that looks like dead code

`need_px` names only `buy` and `sell`. So a priceless transfer is a row Postgres will
happily take, and `check_entry` is the only thing that refuses it -- the precedent
`dividend` set, for a related reason and a different consequence: a priceless dividend folds
as zero income, and a priceless `transfer_in` folds at an average cost of **zero** and
reports the entire position as profit the moment it is valued.

`transfer_out` is the interesting half. It does not use the price arithmetically, so the
natural implementation omits `_price_of` and every assertion about quantity and realized
P&L still passes. What breaks is one seam downstream: `performance._flow_of` reads
`quantity * price + fee`, so a priceless row accepted here reports a several-thousand
withdrawal as a withdrawal of one commission -- in a period return, where nothing else
checks it. The call is there, it is commented as being there for its refusal, and removing
it reddens exactly one test.

### What did not need changing, verified rather than assumed

`performance._flow_of` needed **no branch**. `sign_in` and `sign_out` give the transfers
opposite signs, so the existing `quantity * price + fee` already reports one as capital
entering and the other as capital withdrawn -- which is precisely what a time-weighted
return exists to neutralise. Only `_FLOW_KINDS` had to widen. Adding a branch would have
been a second copy of arithmetic that was already right, and the copy is the one that goes
stale.

`_QUANTITY_KINDS` needed nothing either, having held both transfers since Unit 42 -- but its
*reason* inverted. It used to be "this scan must answer over a ledger the fold refuses"; it
is now "`split` and `dividend` are foldable and belong nowhere here", because a dividend's
quantity is not a delta and a split scales rather than adds. A comment whose conclusion
survives and whose argument does not is worse than a wrong comment, because it reads as
checked.

`domain/series.py` needed nothing, and it is the one that could have gone wrong quietly.
`_flow_of` **raises** on a kind it does not know, so widening `_FLOW_KINDS` was forced by a
failure that announced itself; `intraday_series` reads rows without folding and could have
had a per-kind branch that *skipped*, which would have made a transfer invisible in the
minute series with nothing going red. It has no kind switch at all: **any** uncorrected row
dated in the session makes that session unstatable, whatever its kind, because `txn` carries
no time of day. Kind-agnostic by construction rather than by a list that has to be kept up.

`store/ledger.first_trade_date` is a plain `min(trade_date)` with no kind filter, so a
position acquired only by transfer still has a window start -- which `get_period_pnl` clamps
to and a report's `period.partial` reads.

No `TOOLSET_VERSION` bump: nothing in `app/agent/` serializes `fold_effect`, so the ninth
member is a new possible *value* on a shape no tool has. Checked rather than reasoned about,
because the cached prefix holding tool definitions is the kind of thing that is cheap to
confirm and expensive to be wrong about.

`evals/world/demo-2026-08/txns.jsonl` holds only `buy` rows, so regime A's world is
untouched. Checked rather than assumed, because section 8 says the world is the assertion's
other half.

### `price` now means four things, and naming them is the whole defence

A trade price, a dividend's cash per share, an incoming cost basis, an outgoing market
value. Only `buy` and `sell` mean the column literally.

The sharp edge is the incoming box. Typing today's market price into it instead of the
basis from the other broker is arithmetically fine, folds without complaint, and silently
zeroes out every gain the position has ever made -- a wrong number with no symptom, which
is the class this repo spends its gates on. `priceLabelKey` grew from a ternary into a
lookup with four distinct labels, and `frontend/tests/txn-form.test.ts` asserts they are
four rather than asserting any particular one.

The per-kind sentence under the fields moved out of JSX in the same edit, as
`txn-form.kindNoteKey`. It was two ternaries in `TxnForm.tsx` and would have become four,
which is the trigger ARCHITECTURE's **A rendering decision inside a component** row names
outright: `vitest.config.ts` is node-only, so a branch per kind inside a component is a
branch per kind with no possible test.

### The refusal narrowed to one kind, and two tests had to change subject

`fee` is the only kind the fold refuses now, and two tests were written on `transfer_in`
because it used to be the sharpest example. Both moved to `fee`, and both say so in their
docstrings rather than being edited quietly -- `test_the_ledger_answers_while_the_fold_refuses`
needs *a* kind the fold refuses, and if `fee` ever gains one the honest response is to
delete the refusal path rather than to find another way to break the fold.

`fixtures/portfolio/demo_txns.jsonl`'s `no_fee_transfer_rows` key became `no_fee_rows` and
two thirds of its claim went with it. The transfers stay absent from the demo ledger for a
**different** reason, now recorded: every price in that file is a real close read off
`daily_bar`, and a transfer's price is a basis or a value on the way out -- neither is a
trade, so `test_demo_fixture.py` would have to exclude them the way it already excludes a
dividend's per-share amount.

### What it deliberately did not build

**A folding rule for `fee`.** Its sign is not pinned by any CHECK -- there is no `sign_fee`
-- and it is not a position event, so there is nothing to decide about cost basis and
nothing to do with the row beyond saying so. That leaves `ENTERABLE_KINDS` one short of the
column's CHECK, which is the gap those two names exist to keep.

**A transfer's counterparty.** Moving shares between two accounts *inside* this ledger is
two rows and nothing ties them together, so a transfer out of one account and into another
is not one event here. Making it one is a decision about whether `txn` gains a pairing
column, which is the same open question `POST /v1/txn/replace` is waiting on.

**Any change to the demo ledger.** Zero rows of either kind existed in the development
database before this unit -- verified, because `check_entry` starting to demand a price
would otherwise have changed the refusal wording on rows already stored.

---

## Unit 43: the account dimension's first writer, and a parameter that shared a name with the scope

`account` had one writer from migration 020 until this unit: that migration, which seeds
Main brokerage, Retirement and Crypto exchange. They are demo data, they are wrong for a
real person, and the only way to be rid of them was to write another migration -- so the
scope switcher spoke somebody else's vocabulary permanently.

Two writes, not one. Creating an account without being able to close one leaves the seeded
three in the switcher for ever, which was the actual complaint; `account` is not on section
6's append-only list, `accounts_for` has filtered `is_active` since Unit 13, and
`txns_by_account` has never filtered it -- so "a closed account keeps its history" was
already the designed behaviour with nothing able to reach it. `DEPENDENCIES.md`'s **An
account somebody created or closed** carries the reasoning; what follows is what building
it found.

### Closing needed a read as well as a write, and the reason is an outcome set

A conditional `UPDATE ... WHERE id AND user_id AND is_active` returns zero rows for three
situations -- no such id, not this user's, already closed -- and the first two are one
answer while the third is a different one. A boolean would have forced `already_inactive`
and `unknown_account` into one sentence, which is missing-versus-zero applied to an outcome
vocabulary. So `account_by_id` answers the first two and the `UPDATE` answers the third.

Caught while planning rather than while running, which is worth noting because the shape is
common: an outcome set is a claim about how many things can happen, and a statement that
cannot distinguish two of them is a claim the code cannot keep.

### Uniqueness is two rules, and this unit deliberately did *not* take Unit 42's road

`UNIQUE (user_id, name)` is **case-sensitive**, so `main brokerage` and `Main brokerage`
both fit -- while migration 020's own comment says "Two accounts with one name is a scope
switcher a person cannot use". Unit 42 met the same shape and added a partial unique index
beside its pre-check. Here that is not available: a `lower(name)` index has to answer
whether a **closed** account's name may be reused, and the existing constraint already
answers no, so delivering it structurally means replacing a shipped constraint rather than
adding one. That is a decision about account lifecycle, and it stays unmade. The difference
is written into the service's docstring, because two units answering the same question
differently reads as inconsistency unless one of them says why.

### The parameter that shared a name with the scope

`CREATED_PARAM` was `account`. `?account=` is the **scope**, so `addAccount` set the scope
and then overwrote it with an outcome token: a create made from a scoped page landed the
reader on the combined view, with every figure silently about something else. That is the
rule `board.scopeHref` exists for and which the cross-block table states as "the redirect
carries the scope".

Nothing rendered a wrong number -- `scopeFromParam` refuses `account=created` as a scope --
so the only symptom was a scope quietly going away, which is the kind of thing a reader
blames on themselves. Found by posting the form the way a browser with no JavaScript would
and reading the `Location` header. The regression test asserts the **whole** parameter set
is distinct rather than that two members differ from each other, because two names
colliding is one parameter whatever the code calls them.

### A defect the plan predicted and the code had already prevented

The plan expected the scope switcher to need a chip for a bookmark carrying a closed
account's id: real figures under a bare integer label. It does not.
`board.scopeFromParam` already resolves an id it cannot match to `null`, with a docstring
saying exactly why -- "so an id for another user's account, or a deleted one, reads as the
combined view" -- so the page renders the combined view and the switcher highlights *All
accounts*, consistent with the figures beside it.

The chip was written, found unreachable at all seven call sites (every one derives
`current` from `scopeFromParam`), and removed. Its comment stays in `ScopeSwitcher`,
because "this needed no change and here is why" is what the next person otherwise
re-derives. The place a closed account's id **is** still visible is the holding-detail
ledger's account column, where the row's account is not the URL's -- and the id stays in
that sentence, because the column exists to tell two accounts apart and two closed ones
would otherwise read identically.

### The rest of it

The last open account cannot be closed, and it is the unit's one real decision:
`add_transaction` validates against `accounts_for`, so closing it would make every
subsequent entry answer `unknown_account` -- a successful action that permanently breaks a
different feature, the shape `POST /v1/txn`'s docstring refused when it declined to offer
a correction whose successful use blanked the portfolio.

Two reads that are not interchangeable, and the panel is why: `accounts_for` answers "which
scopes may I look at" and `all_accounts` answers "which accounts do I have". The account
panel needs the second, because a panel that could not show a closed account would leave "I
closed the wrong one" with no way even to see the mistake -- which is the question Unit 42
learned to ask before shipping a write.

A closed account meets two existing write paths and they disagree on purpose: a new entry
is refused and a **correction is not**, because the mistake somebody is fixing may be the
reason they closed the account. Asserted, because it is exactly the asymmetry a later
reader unifies.

`StatusToken` gained its fifth member. `closed` is the first that is not about a *figure*
being absent, and it goes through the closed set anyway rather than becoming a bare
`<span className="token">` -- the rule that file exists to enforce is that a component
cannot invent a state in passing, and a token rendered outside the set is exactly that
however it looks.

`seed_demo_portfolio.py` took a `--file`, in its own commit, and lost a stale paragraph:
"there is deliberately no `--reverse` ... `fold_positions` refuses to fold those" stopped
being true in Unit 42. The flag is still absent, now as a choice about a development script.

### What it deliberately did not build

**`clear_dev_seed.py`**, which was the third of Phase 1b's four and is now dropped from it.
The fabricated 61250.10 reference price it was written to remove **no longer exists** --
`daily_bar WHERE src = 'seed'` is zero rows, because the poller overwrote it with real
closes. What is left is two dev alert rules and a BTCUSDT watchlist row, and most of
`tests/contract/test_alert_pipeline.py`'s sixteen tests read them (`:135` asserts the
fan-out is **exactly** that pair), plus `tests/e2e/test_trend_delivery.py`. So the real work
is "let the alert contract suite own its own fixtures", which is a test-isolation unit and
not part of being able to enter and correct a ledger.

Also not built: **renaming** an account and **re-opening** a closed one. Both are the same
question -- a closed account keeps its name reserved -- and answering it is a decision about
lifecycle. A rename would additionally make a historical report that quoted the old name
read as though it were about a different account.

---

## Unit 42: the correction the fold refused, and two defects only a running series could show

`reverses_txn_id` has been a column since migration 002. `store/ledger` selected it and
reduced it to `is_reversal`, a bool, and `fold_positions` **refused** any row carrying one --
so the product's answer to "I typed that wrong" was nothing, and a hand-written correction
would have put every page into its whole-page refusal state. Unit 39 gave `txn` a writer;
this gives it the other half.

Three decisions were taken before any code, all three the narrow answer: correcting a
correction is refused, correcting one row twice is refused **and** made unwritable by
migration 027's partial unique index, and only the four kinds a form can enter may be
corrected. `DEPENDENCIES.md`'s **A transaction somebody corrected** carries the reasoning;
what follows is what building it found.

### The fold's answer is removal in pairs, and the old objection was to the wrong thing

`domain/ledger`'s own docstring refused corrections on the grounds that un-applying one "is
order-dependent in a way the four rules are not". That is an objection to *un-applying*, not
to *removing*: `reversal_pairs` collects the ids and drops both halves, and a set of ids to
drop does not care what order it was built in. The removal is retroactive -- the pair is
absent at every `as_of`, because a transaction entered by mistake did not happen on any date
-- which is implemented by pairing **before** `_in_scope` filters.

### `fold_effect` stopped being a function of one row, and that was the blocking find

Under pair removal the same `buy` is `increases_position` in a ledger nothing corrects and
`reversed` in one where a later row names it. The function's own docstring boasted about
being the one producer so that "a wire field saying a row is foldable and a fold that raises
on it cannot disagree" -- and that guarantee breaks unless the effect is computed with the
ledger in hand. So it takes a `pairing` and cannot default it, `FOLD_EFFECTS` went from six
members to eight, and `stops_the_fold(REVERSAL)` **flipped to false** while
`unmatched_reversal` took over the refusal.

Missing that split is the version of this unit that manufactures P&L: every correction reads
as foldable, an unmatched one folds as an ordinary sale, and the number that comes out is
exactly what `_refuse_unfoldable` was written to prevent. `reversed` earns its own member for
a smaller reason that is still the Effect column's whole job -- without it a reader sees a
`buy` labelled "adds to the position" in a table whose figures do not include it.

### Two things the unit suite could not see, and a live series found both

**The correction was dated today, and `trade_date` decides visibility.** The argument for
today's date was that removal is retroactive, so the date changes no figure -- which would
leave it free to record when the fix was made. Every windowed read filters `trade_date` in
**SQL**, and `services/portfolio`'s series reads end at `settled_utc_day()`, which is
yesterday. So a correction dated today was absent from the rows the series folded: the pair
never formed, and a back-dated mistake of 100 shares stood on **21 of 31 days** of a chart
whose endpoints were both correct. Measured, by diffing `/v1/pnl?symbol=AAPL&range=1M`
against the same series before the mistake was entered. The pair now carries one date;
`created_at` was always the honest record of when the correction was typed.

**The oversell dry run ignored corrections already in the ledger.** A ledger holding a buy,
a sale, and a correction *of that sale* refused the buy's own correction, because the
baseline scan still counted a sale that had already been undone. Nine unit tests passed:
every one of them held at most one pair, and the refusal it produced looked exactly like the
one the function exists for. Found by walking the recovery path on a real instrument -- undo
the sale, then undo the purchase -- which is the sequence somebody actually does.

Both now have regression tests, and the second one is the reason the first was worth finding
by hand: the failure was a **correct-looking refusal**, which no assertion about a token
would have caught.

### The refusals that are refusals rather than resolutions

Two ledger states have a plausible net answer that is wrong. A chain -- three rows where the
last undoes the undo -- makes independent pairing put all three ids in `removed` and delete
a purchase the last correction put back; that is what the first version of `reversal_pairs`
did. Two corrections naming one row leave the position short by whatever the second claim
said. Both go to `unmatched`, the fold raises, the page names the row. A wrong number with a
`frozenset` behind it is worse than a refusal.

### The rest of it

`daily_flows` skipped `is_reversal` rows, which was right while the fold refused and became
a *new* way to be wrong the moment it stopped -- the correction ignored and the row it
corrects still counted. It and `intraday_series` both read the ledger without folding it, so
each pairs per account over the whole sequence: `days` is a **window** and not a prefix.

`POST /v1/txn/reverse` takes one id. Every field of the row it writes comes from `mirror_of`
applied to the stored target, so a caller cannot claim to undo ten shares while writing a row
that undoes one -- accepted by every CHECK and invisible in every figure, because pair
removal reads neither row's arithmetic. `external_id` is `reverse:{txn_id}`, deterministic,
so a re-rendered page cannot write a second correction and the idempotency does not depend on
a token surviving a redirect.

`REVERSE_OUTCOMES` is its own closed set of seven beside `WRITE_OUTCOMES`' ten. They share
two members: `unsupported_kind` refuses a kind somebody chose from a list of four and
`unsupported_target_kind` refuses the kind of a row already in the ledger, and one sentence
cannot say both.

And `page-holding-detail.md` finally gets the affordance it used to explain the absence of.
`POST /v1/txn`'s docstring had the reason -- a control whose successful use blanks the
portfolio is worse than no control -- and the fold understands corrections now, so
`ReverseButton` exists. `ghost`, because that variant is for table row actions and this is
the first one in the product. The note under the table stays and says what it can now say:
nothing is edited, nothing is deleted, both rows remain, each naming the other.
`txn.flag.reversal` was **deleted** from both catalogues -- a matched correction stops
nothing, so flagging it would mark a working mechanism as a problem.

### One repair that was not this unit's

`test_the_market_figures_are_in_the_base_currency` had started failing on any developer
machine where `daily_fx` had run: it inserts an EUR/USD rate of 1.25 dated yesterday, and
`value_positions` reads the *latest* rate rather than the one dated with the close, so
today's real published rate outranked it and the test reported a perfectly correct 2567.18.
The fixture now owns the pair for the length of its own rolled-back transaction. Same shape
as the six contract tests Unit 8's demo data broke: a test reading state another process
writes depends on something it cannot see.

### What it deliberately did not build

Correcting the other three `txn` kinds. Pair removal would work on them -- a `transfer_in`
sitting in the ledger puts every page into its refusal state and removing it in a pair is the
one available way out -- and the mirror table would have to grow from four entries to seven,
each a separate judgement nobody has made. Chains, editing and deleting: see above, and there
will not be an edit, because on an append-only ledger a correction is a row. And the
oversell rule itself -- `_sell` still has no opinion about a sale larger than the holding,
which is existing behaviour; this unit only refuses a short the *removal* would create.

---

## Unit 41: a resident file that grew back to the size its split was for, and a backup whose check was the broken half

Two halves that share one shape: a document and a dump both looked fine, and in
both cases the thing that would have told you otherwise did not exist.

`CLAUDE.md` imports `ARCHITECTURE.md` and nothing else, so that file is the whole
per-session cost. It had reached 160KB -- about 40k tokens, which is what
`CLAUDE.md:12` says splitting `UNITS.md` and `DEPENDENCIES.md` out was for. The
split worked and then the file grew back into the space.

The rule applied throughout: **`ARCHITECTURE.md` states what is true now;
`UNITS.md` states how it got that way.** Every sentence beginning "since Unit N"
is a relocation candidate -- move the narrative, leave the invariant.

### Built

- **`scripts/check_doc_links.py`**, a gate over the documents themselves, in
  `check_all.py` and in `ci.yml`. 154 internal anchors across seven tracked
  markdown files, and before this nothing checked one of them. Anchors resolve by
  GitHub's own slug rule; fenced regions are skipped on both sides; repeated
  headings take the `-1`, `-2` suffixes, which is how the forty-odd `### Done`
  sections in this file are reachable at all.
- **`ARCHITECTURE.md` 160,442 -> 98,307 bytes, 1515 -> 989 lines.** Section 8's
  check column keeps symbols and paths only; section 4's 622-line fence is
  rendered from one formatter rather than aligned by hand; sections 1 and 5 use
  the three-token status vocabulary the file header already defines; section 7's
  unit ledger became a pointer here. **Section 6, the invariants, is unchanged to
  the byte** -- it is what the shrink was for, not what it cut.
- **`scripts/backup_db.py`.** The ledger is hand-entered, append-only and
  unrecoverable from any provider, and there was no backup tooling in the
  repository at all while `compose.dev.yml`'s header recommended `down -v` two
  lines under `up`. Dumps land outside the volume they back up, and every dump is
  verified with no flag to skip it.
- **`compose.dev.yml` hardened.** `restart: unless-stopped` on postgres, redis
  and mailhog -- the five application services already had it, so a host reboot
  brought the stack back with no database underneath. 5432, 6379, 1025 and 8025
  bound to `127.0.0.1`, the treatment pgweb already had.

### What only running the checks could find

**A dead link that had already shipped.** The doc-links gate found it on its
first execution, before it was wired into `check_all.py`: `ARCHITECTURE.md`
pointed at `#anything-a-process-does-before-_runloop-run` while the heading
`` `_runloop.run` `` slugs to `..._runlooprun`. GitHub *drops* a dot; it does not
turn it into a hyphen. The link rendered, was clickable, and dropped the reader
at the top of a 3,547-line file.

**Ten units nearly deleted.** Section 7's ledger had 51 entries; this file has 45
sections. The relocation check caught it: Units 1, 1.5, 2, 3, 4, 5, 6a, 6b, 6c
and 11 existed **only** in that ledger. They are in the index above now.

**A formatter that silently renamed symbols.** `textwrap` breaks on hyphens by
default, so the rendered section 4 contained `holding-` / `view` and `compare-` /
`and-set` across a line break -- meaning those symbol names were not in the
document at all. The path check reported it; reading it did not.

**A backup whose dump was fine and whose check was broken.**
`pg_restore --list /dev/stdin` looks like the obvious form and fails with
`did not find magic string in file header`: a custom-format archive must be
seekable and the stdin `docker compose exec -T` provides is not. Exactly the
shape this script exists to catch, met on its first run.

**A loopback binding that took the contract suite down, introduced by this unit.**
`0.0.0.0` implicitly binds `[::]` as well; `127.0.0.1` alone does not. On Windows
`getaddrinfo("localhost")` returns `::1` **first**, so after the hardening every
host-side client resolving `localhost` met a refused v6 attempt before the v4
one. `check_all.py` went from 70 seconds to a ten-minute timeout, hanging on the
first contract test. A plain IPv4 socket check said the port was fine, which is
why the symptom pointed nowhere: the probe and the client did not resolve the
same way. Both families are bound now. The security change was right and its
first form was wrong, and only running the suite said so.

**Two stale CI claims in `README.md`**, both saying CI did not run what Unit 33
had already fixed. Replaced with the measured gap: four rows `check_all.py` has
that `ci.yml` does not.

### The relocation check, which is the transferable part

Every symbol removed from the resident file had to be greppable somewhere else
before the deletion stood. Run three times, it failed three times -- four symbols
in section 8, ten in section 4, and `TickPipeline` in section 5, which carried
the only record of *which three things were already multi-writer-safe*. Each was
moved rather than dropped. A cut nobody verified is a cut that loses something.

### Deliberately not built

- **`web-ui` on `0.0.0.0:3100` and `web-api` on `8000` are unchanged.** The API
  has the internal token; the UI has nothing, so anyone on the network can read
  the whole portfolio. Binding it to loopback is a visible change to how a person
  reaches it, and that is theirs to make.
- **`docs/LESSONS.md`'s structure.** Its numbering drift was fixed (`B6f`/`B6g`
  sat after `B7`; `T3d` after `T4`) with every block byte-identical and only the
  order changed. Its real problem is larger and left alone: 8 taxonomy sections,
  and 29 top-level headings outside them, 25 of which are bare one-liners tagged
  `(Unit N)`. The taxonomy stopped being used around Unit 25.
- **A restore performed by the script.** It prints the command. A restore is
  destructive and belongs to a person who has decided to do it. The dump was
  proven by restoring into a scratch database and comparing the ledger row for
  row, including a hash over every transaction's id, kind, quantity and price.

## Unit 40: an instrument the seed never had, and a closed set of exchanges that was two sets that disagree

Unit 39's transaction form can reach the sixteen instruments migrations put in the table
and nothing else. This is where the seventeenth comes from -- every `instrument` row in
this build arrived through a migration, so adding a symbol meant editing code, running
Alembic, and remembering four things recorded, where they were recorded at all, in a
migration comment.

The INSERT is one statement. Three separate things break **later and elsewhere** if it is
done unguarded, and none of them is caught by anything that runs at write time.

### The first gate was not the gate I expected to find

`ARCHITECTURE.md` reads as though there were one closed set of exchanges. There are two,
and they disagree:

- `domain/staleness` keys both threshold tables on `{XNYS, XNAS, ARCX, CRYPTO, XSHG, XSHE}`
- `domain/calendar_data.VALID_THROUGH` covers `{ARCX, XHKG, XNAS, XNYS, XSHG}`

`XSHE` has thresholds and no calendar. `XHKG` has a calendar and no thresholds. `CRYPTO` is
in neither calendar table on purpose, because a 24/7 venue has no session bounds inside a
UTC day.

Both absences are silent and they fail in opposite directions, which is what makes "just
check the exchange" the wrong instruction. Missing from the threshold tables, an exchange
takes `DEFAULT_DISPLAY_MAX_AGE_SECONDS` -- the **max** of the table -- and
`DEFAULT_ALERT_MAX_AGE_SECONDS`, the **min**: the most forgiving display rule and the
strictest alerting one, neither chosen for it. Missing from the calendar, `evaluability`
refuses every rule on the instrument by name for as long as it exists.

So `domain/venues` asks a third question, narrower than both: **does this build have a
provider?** That admits `XNAS`, `XNYS`, `ARCX` and `CRYPTO` and excludes the A-share
venues -- and the reason is AkShare having no module, no dependency and no code, not
anything about a calendar. An instrument there would be a row with no source, priced by
nothing, permanently `INSUFFICIENT_DATA`. Written as a test, so undoing it is a decision
rather than a dict entry.

Three assertions keep the map honest rather than trusting it: every key has an entry in
**both** staleness tables and is continuous or inside `VALID_THROUGH`; every `src` it names
is in `types.MARKET_SOURCES`; and every seeded instrument's `(exchange, asset_class,
currency)` is admitted by its own venue. The last is what makes the table a measurement --
`CRYPTO` carries USD *and* EUR because `BTCUSDT` and `BTCEUR` are both seeded on it, read
off the table rather than decided.

The `MARKET_SOURCES` check is the one whose failure would have been worst. A provider name
spelled in `venues.py` and nowhere else is invisible twice: `is_simulated` answers True for
a name it does not recognise, so every price on the instrument would be flagged as
invented -- and the alias would match no fetcher, so no price would arrive to be flagged.

### The currency is the one thing that could not be derived

Everything else a new instrument inherits comes from its venue. Both aliases do -- the body
has no `src` and no `provider_symbol` field, because a caller able to name a source is a
caller able to contradict the venue, and `provider_symbol` equals `display_symbol` at all 24
seeded alias rows across both feeds and both bar sources.

The currency does not. US venues quote in USD and there is nothing to choose; `CRYPTO`
records `BTCUSDT` in USD and `BTCEUR` in EUR on **one venue and one feed**, so the quote
asset is a property of the pair.

Deriving it from the symbol's suffix was the alternative and was not taken. It needs a
quote-asset table -- `USDT` to USD, `USDC` to USD, then a guess for the next stablecoin --
and a wrong guess is a position denominated in a currency nobody chose, which
`value_positions` converts at a rate for a different asset. A closed set per venue makes the
wrong answer **reachable** and never **silent**: somebody may still record BTCEUR as USD,
and nothing in this build knows what Binance quotes a pair in, so the limit is stated rather
than papered over.

That asymmetry is also what shaped the form. A venue whose vocabulary has one member is a
fact, not a choice, so `isChoice` decides and a single option renders as text plus a hidden
field. On XNAS the asset class is a `<select>` and the currency is fixed; on CRYPTO it is
exactly the other way round. A one-option `<select>` is a control whose every activation
does nothing, which this repo has now refused for a table row, for the `1H` range, and here.

### The quota gate's whole value is *when* it fires

`providers/finnhub.MAX_SYMBOLS` is 50 and the check that exists runs at **subscribe** time.
It does not refuse the fifty-first symbol; it fails the connection, so the other fifty go
with it, at the next reconnect, at a moment with no visible connection to the write that
caused it. A row already in the table by then is one somebody has to find and delete under
pressure.

`FEED_CAPS` is a map and Binance is **absent** from it rather than present with a large
number, because its combined stream has no equivalent limit and inventing a ceiling would
refuse a create for a reason that does not exist.

The count filters `is_active`, and it has to match `aliases_for` exactly -- that is the read
the streamer builds its subscription list from, so counting every row would refuse a create
because of symbols the feed is not paying for. Two readings of "how many symbols am I
subscribed to", inside the guard written to stop that.

**A create that asks for a live feed and cannot have one is refused, not quietly given bars
only.** Returning less than was asked for is missing-is-not-zero on a write, and the reader
finds out weeks later from a price that never moves. `streamed=False` is the escape, and it
is migration 025's `SPY` decision made a parameter instead of a comment.

### The refusal that has to roll back

By the time an alias can collide the instrument row is written, and `insert_alias` is
`ON CONFLICT DO NOTHING` -- so **nothing errored at the database**. A Python exception does
not abort a Postgres transaction; the row is sitting there uncommitted.

So `AliasConflict` raises rather than returning a token, and what undoes the row is the
route's `async with pool.connection()` ending badly. A returned refusal would have been a
clean exit, the context manager would have committed, and the table would hold an instrument
with no source on one side -- priced by nothing, by a call that said it had refused.

That is also what the tests had to be rewritten to say. The first version asserted the row
was gone *after a rollback the test itself issued*, which proves rollback works and nothing
else. It now asserts the row **is still present** at the moment of the raise -- the
assertion that makes the exception necessary rather than stylistic -- and
`test_instruments_api.py` pins the other half over HTTP, on a committing connection, where
it is genuinely observable.

### Two things this write must not do

**No `watchlist` row.** `alert_rule` has no `instrument_id` and fans out over T1, so a row
here would put the seeded drawdown rule onto an instrument with no reference price.
Migration 025 records 019 doing exactly that and turning five alert contract tests red.

**No claim that the feed is live.** The streamer reads `aliases_for` when it subscribes, so
a granted tick alias does nothing until that process reconnects. That is a state, and it
gets a sentence: `live_after_restart` travels on the response and the page renders it. A new
holding with no price and no explanation would be reporting a defect the system does not
have.

### The history is a job, and the enqueue shares the create's transaction

A three-year fetch is tens of seconds across two providers and must not share a fate with
the request -- a provider down when somebody adds an instrument should not lose them the
instrument. So `backfill_instrument` is enqueued **inside the create's own transaction**:
the instrument and the promise of its history commit together or not at all, the property
the alert write and its outbox row already have.

It is the first **event-driven** kind about a row somebody made. `trading_day` stays NULL,
so it can never be another kind's prerequisite -- correct, because whether an instrument has
a history is not a market question -- and the key is `backfill:{instrument_id}`, which is
how the one-run-per-bucket rule is written for something with no bucket.

Nothing is enqueued on `already_exists`, and that is a decision rather than a consequence of
`ON CONFLICT` returning no id: that instrument has a history and a nightly poll of its own.
Which is why `backfill_enqueued` is its own field beside `instrument_id` -- "an instrument
exists" and "this call scheduled its history" are different claims, and the page renders
them as different sentences.

**Dailies only.** `backfill_minute_bars.py` says a scheduled minute path is a separate
decision with its own `trading_day`, and the consequence of not having one is already
designed for: portfolio-scope `1D` answers the `intraday_session` refusal **by name**. An
honest degradation rather than a break -- and a degradation for every other holding too, so
the operator step is in the runbook rather than only here.

### The test that measured its own import

`scheduler.validate_schedule()` turns an unimported handler into a startup failure, and it
checks only **scheduled** kinds. `backfill_instrument` has no schedule, so a dropped import
produces no error anywhere: creates keep succeeding, enqueues keep happening, and every job
goes `dead` while the instrument sits there with no history.

The test written to stand in for that asserted `KIND in registered_kinds()` -- and this test
module imports the handler for its `Payload`, which runs `@register` as a side effect. The
mutation (delete the import from `handlers/__init__.py`) stayed **green**. It was measuring
its own import.

It now reads `handlers/__init__.py` off the AST, which a file cannot satisfy by being
imported. Same shape as `docs/LESSONS.md`'s "an assertion over source text can pass off the
prose it is asserting about", in its import-graph form -- and it is the second time in two
units that a check had to stop asking Python and start reading a file.

### Measured, and the dead job was real

Every branch driven against the running stack. Five refusals answer 200 with their own
token; a `src` field and a lowercase symbol are both 422 -- `extra="forbid"` is what makes
the first one a refusal rather than something ignored.

**The first backfill went `dead`, for the exact reason this unit's own docstring predicts.**
The worker container had been running since before the handler existed and `python -m
app.services.worker` does not reload, so it dequeued `backfill_instrument` and found no
handler. `dead` is not undone by re-deploying, which is the rule `ARCHITECTURE.md` states
and which cost eight jobs in Unit 29d; restarting the worker fixed nothing until the job was
re-enqueued by hand. A demonstration nobody asked for and worth keeping.

After the restart, four creates and four backfills, all `done`, all against real providers:
XRPUSDT 1,096 Binance bars from 2023-08-25, and TSLA, NVO and IVV 1,502 Alpaca bars each --
about twice the session count, because Alpaca returns both adjustment series. `alpaca: no
aliases` is skipped and **named** on the crypto run, so a backfill for a crypto instrument
does not read as an Alpaca outage.

The no-JavaScript submit was verified as `docs/LESSONS.md` requires: the form's own action
id, no `Next-Action` header. A create closes the form; a refusal reopens it **on the venue
the reader was on**; a lowercase `nvo` was upper-cased by the action and created as `NVO`;
and an unticked checkbox produced `IVV` with an `alpaca` alias and no tick feed, which is
`streamed=False` end to end.

Seven mutations, each red before green: admit a venue with no calendar and no provider; drop
the quota check; count every alias instead of the active ones; write a `watchlist` row;
enqueue the backfill outside the transaction; leave the handler unimported; hand out two
stream aliases. The third was re-run at the end, because the file it was first measured
against was destroyed mid-unit by a careless `git checkout` and rebuilt by hand -- a
mutation is evidence about a specific file, and that one no longer existed.

`live_after_restart` is the one claim this unit makes to the reader that no test can
reach, so it was driven: `docker compose restart streamer-equities`, and the subscription
went from **11 symbols to 13** -- the two new streamed equities, picked up because the
process re-read `aliases_for` on connect, and not before. That is exactly what the sentence
says. No TSLA or NVO print arrived in the following minutes and that is not a defect: it was
19:20 ET, extended hours, and in the same window only MSFT and NVDA printed at all out of
eleven equities. The claim verified is the subscription, which is the claim made.

`measure_layout.py` at 1440 / 1280 / 1024 / 768 in both locales, on both venues and on the
three-sentence outcome. No overlaps and no unreachable overflow. It found one thing and the
form was not it: the panel's **title** still read "Add a transaction" over the instrument
form, because the panel holds two forms and the heading was a literal in JSX. `panelTitleKey`
now decides -- neither form's name when the panel is closed, since a panel headed for one of
its two controls hides the other.

`check_all.py` 14 passed / 0 failed / 1 skipped. Backend unit 1587 -> 1628, contract
462 -> 489, vitest 411 -> 432. Screenshots `docs/shots/unit-40/{en,zh,en-crypto}/` (**D
drive**).

### The unit broke its own tests, which is the finding

`test_instrument_write.py` rolls every test back, so using a real ticker as "an instrument
the seed does not have" looked free. `TSLA` and `IVV` were the obvious choices.

Both were in the database within minutes -- added by the **verification for this very
unit**, through the endpoint the tests are about. Five tests went from `created` to
`already_exists` and the suite went red on a feature behaving exactly as designed.

The assumption was never "these tests clean up after themselves"; it was "this symbol is
absent", and that assumption stopped being available to anybody the moment instruments
became creatable at runtime. Before this unit it was guaranteed by the fact that the only
way to add one was a migration. So the probe symbols are now `ZZ`-prefixed -- the
convention `test_instruments_api.py` was already using for its committing writes, for the
same reason -- and the constant carries the story.

Worth stating as a shape rather than as a slip: **a feature that lets somebody create
something invalidates every test that assumed that thing was absent**, and rollback does
not protect against it, because the row a test collides with was committed by somebody
else.

### One thing worth knowing about the ids

The first created instrument took **7001**, not 17. A sequence is not transactional, so the
contract suite's rolled-back inserts consume `nextval` regardless, and every run advances it.
Nothing is wrong -- but it sharpens the note in `DEPENDENCIES.md`: a later seed migration
that picks explicit ids has to start above `max(id)` rather than at the number a reader
would guess from the table.

### What is left in the database, and it does not come out

Four instruments -- `TSLA` (7001), `XRPUSDT` (7003), `NVO` (7004), `IVV` (7006) -- plus
Unit 39's one AAPL transaction. They are the verification and they **stay**: each now joins
the nightly `daily_bars` run, and deactivating an instrument is unbuilt (below), so there is
no way to undo them from inside the product either. None carries a transaction or a
`watchlist` row, so no figure on any page moves because of them; what they change is the
size of the catalogue and the nightly poll.

### Deliberately not built

- **Re-running a failed backfill**, and this is the deferral an operator meets first. The
  state is reachable and this unit produced it: TSLA's first job went `dead`, a second
  create answers `already_exists` and enqueues nothing by design, so "instrument exists,
  history missing, nothing scheduled" has **no path out of the product**. Recovery was a
  hand-written `INSERT INTO job`. The `dead` row carries the instrument id in its payload,
  which is where to look; what is missing is a way to act on it without SQL. It is a small
  endpoint and it wants a decision first -- whether re-enqueuing is a caller's to ask for or
  something the runner should do when a `dead` job's subject still has no rows.
- **A minute-bar backfill job.** `backfill_minute_bars.py` argues in its own docstring that
  a scheduled minute path is a separate decision with its own `trading_day`, and
  portfolio-scope `1D` already refuses by name rather than breaking.
- **Editing or deactivating an instrument.** `is_active` has a column, a default and four
  readers, and no writer outside a migration. Deactivating is the honest form of "remove",
  since `daily_bar` and `txn` both carry foreign keys -- but it changes what the streamer
  subscribes to and what the nightly poller fetches, so it is a write with three consequences
  and its own unit.
- **AkShare.** The reason `XSHG` and `XSHE` are excluded, unchanged since Block 01.
- **A search endpoint.** `GET /v1/instruments` is unpaged and unfiltered at twenty rows. The
  moment that stops being true the answer is a search resource with its own shape, not an
  optional `q` bolted onto a catalogue.
- **`search_instruments` as an agent tool.** Still owed from Unit 39, still its own change.

---

## Unit 39: a hand-written transaction, and a subtraction the frontend is not allowed to do

Reported as a question: *where can I add or delete a stock, or change a holding?* The
answer, after checking, was **nowhere**. `txn` has had exactly one writer since migration
002 -- `scripts/seed_demo_portfolio.py`, reading `fixtures/portfolio/demo_txns.jsonl` --
and none of this API's five writes touched the ledger. `MEMORY.md` has carried that as a
debt since Unit 13.

In an append-only model the answer is not an edit. **Changing a holding is writing another
transaction**, and this unit is that write.

### The numbering, which two tracked files disagreed about

Unit 38's own record deferred "auto-refresh" to Unit 39, twice. The number was reassigned
before either was built: 39 is this, 40 is an instrument the seed never had, and
auto-refresh is owed with no number. Both stale lines are corrected in place rather than
left to be discovered, because a reader who finds two answers has to work out which one is
newer, and neither says.

### The schema was built for this in 2026 and had never been used

Almost nothing here is new machinery, which is the pleasant half of the unit:

- `txn.source` defaults to `'manual'` and the seed writes `'csv'`, so a hand-entered
  `external_id` can never collide with a seeded one inside
  `UNIQUE (user_id, source, external_id)`. That column was built for this.
- The index is the idempotency, already there.
- Four CHECKs -- `sign_in`, `sign_out`, `need_px`, `need_ratio` -- already hold the
  validation in the one place that really refuses a row.
- `txn` is not partitioned, so there is no `ensure_months` to forget.

The work was arranging the code so that none of that is restated anywhere it can drift.
`domain/ledger.check_entry` is the four CHECKs read as questions about a form, and
`tests/unit/test_signed_quantity.py` plus `tests/contract/test_txn_write.py` are two suites
on the same rules for one reason: a rule that passes in Python and fails in Postgres is a
mirror that has come loose, and that is the only failure worth having both for.

### The subtraction is the interesting part

`sign_out` requires `quantity < 0` for a `sell`. Negating a decimal string is arithmetic,
and `lib/money.ts` is the only module in the frontend allowed one -- eslint and a CI grep
both enforce it, and the grep reads comments, so it cannot hide in a docstring either.

So the form posts an **unsigned magnitude** plus a kind, and `domain/ledger.signed_quantity`
applies the sign. Adding `negate()` to `money.ts` was the other road and was not taken: it
opens a legitimate exit on the no-arithmetic line for a subtraction that belongs in the
backend, and it would leave the sign convention in two files with nothing tying them
together. The convention is `domain/ledger`'s and those two CHECKs are its enforcer, so the
minus sign goes where the rule already lives.

Two things fell out of writing it there. It refuses a kind outside `FOLDABLE_KINDS` rather
than defaulting to positive -- two of the three unfoldable kinds genuinely are positive and
`transfer_out` is not, so a guessing function would be right twice and wrong once, and the
wrong one understates a holding. And it refuses an already-negative magnitude, because a
caller that applied the sign itself would have a sell double-negated into a buy of the same
size: a row past every CHECK describing the opposite transaction.

### The form's vocabulary is the fold's, not the column's

`txn.kind` allows seven values and `fold_positions` folds four. One `transfer_in` entered
by hand is a perfectly legal row that puts `/`, `/holdings` and the holding detail page
into their whole-page fold-failure state -- a correct write and a broken product, with
nothing red anywhere. The demo fixture already records the hazard under
`no_fee_transfer_rows`.

So `ENTERABLE_KINDS` is `FOLDABLE_KINDS`, asserted rather than kept in step, and the offer
travels to the browser on the wire. That is deliberately **not** how the outcome vocabulary
travels, and the asymmetry is worth writing down because it reads as inconsistent: an
outcome is a *response* the page needs copy for whether or not the server mentioned it --
including when the server never answered -- so it is mirrored in `lib/txn-form.ts` and
pinned against both catalogues. A kind is an *offer*, and a mirrored offer would let the
form keep drawing a control after the fold stopped understanding it.

### One refusal is stricter than the CHECK it mirrors, on purpose

`need_px` covers `buy` and `sell` only, so the database will take a `dividend` with no
price. `_dividend` reads `quantity * price` as the cash received, so that row folds as
**zero income** -- a figure a reader is shown, produced by an absence. `check_entry`
refuses it. Missing-is-not-zero arriving on the write path, where it is cheaper to stop
than to explain later.

The mirror image is `split`, which is not asked about its quantity at all: that column is
not a position delta and nothing reads it, so a required positive quantity would refuse a
correctly-filled form. The whole per-kind table therefore had to be a table rather than a
boolean, and the frontend's `fieldsFor` mirrors it one-directionally -- `fieldsFor` decides
what to **draw**, `check_entry` decides what to **accept**.

### Four things that had to be kept off the wire

**`currency`.** It has no CHECK tying it to `instrument.currency`, and `domain/valuation`
assumes in as many words that every input's currency is the instrument's. A form field able
to contradict that would not surface as an error; it would surface as a wrong total. Read
off the instrument, no field to submit.

**The sign**, above.

**Every amount as a `Decimal`.** "Strings at every JSON boundary" was written about what
this API emits, and `TxnBody` is the first thing it receives. A `Decimal`-annotated Pydantic
field accepts a JSON float and converts it -- a float that touched money on the way in,
silently, on a path no gate watches, because `check_no_float_money.py` reads our source and
not the wire. The fields are `str` with a pattern; `"3.7.2"` is a 422 rather than a rounded
number.

**Both ids as JSON numbers.** They started as `int` and could not stay: `Number()` is a
restricted global in the frontend and the restriction is not only about money. An id is
opaque, `board.scopeFromParam` already handles `?account=` by matching digits against data
rather than parsing them, and `int()` now happens once in the route where the value is about
to become a database parameter.

### `insert_txn` returns an id or None, and the caller acts on it

At-least-once delivery plus an append-only table means a replay is a thing that happened,
and an audit table claiming two entries where somebody typed one has no correcting record.
`ON CONFLICT DO NOTHING ... RETURNING id` makes the two distinguishable and the caller has
to look. Same shape as `acknowledge` returning no `from_state` for a row already ACKED.

It reaches the reader: `written` and `already_written` are separate outcomes with separate
sentences, and `txn_id` is **null** on the replay branch even though a row exists -- the
pre-existing id would have made the two identical to anything reading only that field.

The other half is where the key comes from. `external_id` is a `crypto.randomUUID()` the
server puts in a hidden field **when it draws the form**, so the id belongs to the rendered
markup and not to the press. Generating it inside the action would have left the property
nominally in place and actually absent, which is the failure mode that looks exactly like
working. Measured: the second POST of the same rendered form comes back
`/holdings?add=txn&kind=buy&wrote=already_written`, and the table holds one row.

### A split writes one row, and the page says so

`fold_positions` runs per account, so a split is one row per account holding the instrument
-- the fixture records this under `a_split_needs_a_row_per_account`, after one row folded
396 shares into 1584. The write does what it was asked and does not fan out.

That is a decision, not an omission. Fanning out would be this code deciding invisibly
which of somebody's accounts a corporate action touched. The form carries the sentence
instead -- the same choice the proposal card's "later" made.

### Whose today

A future `trade_date` is refused. `settled_utc_day()` is yesterday and would refuse a trade
made this morning; UTC's today refuses one made this evening in Shanghai. It is today in
`app_user.timezone`, because this is a hand-typed date and the person used their own
calendar. An unknown timezone falls back to UTC -- the lenient direction, since a data
problem in our own table must not cost somebody their entry.

Deliberately not a `market_clock` question. The calendar can say XNAS was shut on a date,
and refusing a trade there would refuse a correction somebody is entitled to make. The only
thing knowable enough to refuse is a date that has not happened.

### The gate that had to change, and why the change is not a loosening

`test_no_v1_endpoint_can_be_pointed_at_another_user` asserted `"BaseModel" not in source`.
That is a proxy -- "no body at all" standing in for "no user id in a body" -- and it held
only while every module in its map happened to take none. It is the same shape as that
test's *earlier* proxy, "no parameters at all", which Unit 13 broke by giving `positions` a
legitimate `account`; the docstring already tells that story.

A transaction is content, not identity. The ban would have fired on correct work, which is
the direction whose cheapest fix under time pressure is to delete the gate. It now reads
**field names off the AST** and refuses any that is user-shaped, which is stronger than what
it replaced and immune to the failure `docs/LESSONS.md` records about assertions over source
text -- the docstring explaining this boundary contains the word "user", and a substring
check cannot tell the explanation from the violation. `chat.py` keeps its string version,
which already has to strip `user_message` out of the class body to work.

`instruments.py` joined the map in the same change. Its resource is a table of symbols owned
by nobody, and it is scoped anyway because it answers one per-user question -- what "today"
is. The moment a route accepts a user id the boundary is a parameter for every field it
returns, and a harmless field is how that arrives.

### The page

`/holdings`, in its own panel, disclosed from the URL like the sort and the filter already
are -- so the page keeps its zero-client-JavaScript property. That is what shapes the rest:
choosing a kind changes which inputs are drawn and there is nothing to redraw them, so the
kind selector is a row of **links** and the kind is a query parameter. The cost is a round
trip per kind change on a page that server-renders anyway; the gain is that every decision
lives in `lib/txn-form.ts` where `vitest` can reach it, instead of as a chain of `&&` in
JSX.

The outcome sentence is its own component. A **successful** write closes the form -- the
reader wanted the table back -- so a banner inside the form would only ever have shown
refusals. That is `proposals-view.orphanOutcome`'s shape again: every answer removes its own
card, so the sentence saying what happened needs somewhere else to render.

The panel is on the empty-portfolio branch too, which is the branch where it matters most.
Until this unit the honest answer to an account with nothing in it was a seed script.

### Measured

Every branch driven against the running stack. The five refusals answer 200 with their own
token; `"3.7.2"` and an extra `currency` field are both 422, which is the split this API has
now drawn four times -- a rule about ledgers is an answer, a broken client is not. The
no-JavaScript submit was verified the way `docs/LESSONS.md` says to: posting the form's own
action id with **no** `Next-Action` header, which answered 303 to
`/holdings?wrote=written`. A refusal comes back with `add=txn` and the failing kind still in
the URL, so the form is where the reader left it; a success drops both.

One real transaction and its replay: 225 AAPL on `/v1/positions` and `/v1/holdings/AAPL`,
201 under account 1, and the new row at the top of `/v1/txn?symbol=AAPL` reading
`increases_position`. Four consumers of one fold, which is the only thing that check can
tell you.

**Two rows reached the demo ledger and one of them carries a price nothing traded at.**
`unit39-verify-aapl-1` is one AAPL at 310.34, read off `daily_bar` for 2026-08-24, which is
the rule. The no-JavaScript probe wrote a second -- 0.01 BTCUSDT at **61,000** on the same
date, when that bar closed at **78,992.75**, because the figure was taken from a seeded
reference price named in a design document instead of from the tape. 22.8% low, and it
understates the demo's cost basis by 179.93 USD.

`DEPENDENCIES.md`'s *A price in the demo ledger* row says every dated amount must be a price
the instrument really traded at, and `tests/contract/test_demo_fixture.py` enforces it --
against `fixtures/portfolio/demo_txns.jsonl`. This row is not in that file, so the gate is
green and always would have been. That is the honest shape of it: the rule was written for a
fixture, and this unit opened a second door into the same table that nothing checks.

It could not be withdrawn from inside the product -- `txn` is append-only, `fold_positions`
refuses a reversing row, and a compensating sell would realise a P&L nobody earned, which is
this unit's own correction gap met immediately and from the other side. **Deleted in SQL on
review**, deliberately and as an exception: what was removed is a test artefact, not a
transaction anybody made, and the append-only rule exists to stop *corrections* being
silently rewritten. The demo's BTCUSDT average cost is 71,545.39 over 0.47 again. The AAPL
row stays -- its price is real, and it is the evidence the write path works.

The general lesson survives the deletion and is the part worth keeping: a fixture gate does
not cover a table once something else can write to it. `test_demo_fixture.py` reads
`demo_txns.jsonl`, and there is now a second writer. Closing that properly means a contract
test comparing every `source='manual'` price against the instrument's own `daily_bar`, which
is a change of its own and is not in this unit.

Six mutations, each red before green: invert the sign rule; drop the `already_written`
branch; widen `ENTERABLE_KINDS` to the column's CHECK; hard-code the currency; put a
`user_id` on the request body; drop the account scope check.

`measure_layout.py` at 1440 / 1280 / 1024 / 768 in both locales, and on the split form,
which is the narrowest. It found one thing and it was copy: the price placeholder read
"in the instrument's currency" and was clipped to `in the instrument's c` inside a 136px
box -- a placeholder that cannot be read is a field with no unit on it. Shortened, and the
field widened to `w-40`.

`check_all.py` 14 passed / 0 failed / 1 skipped. Backend unit 1563 -> 1587, contract
443 -> 462, vitest 389 -> 411.

### Found and not fixed

`/holdings` at **768** has an overlapping-text pair and an unreachable overflow, and they
are not this unit's: `td.mono` holds `BTCEURCRYPTOsettled close` in 135px of a 164px need,
and the freshness label lands on the quantity cell. It is state-dependent: the same URL
measured clean twenty minutes earlier, and in the second run every equity row was wearing a
`settled close` label the first run did not have. That label is what does not fit in the
column; **why** the freshness changed between the two runs was not chased, so read the
timing as observed rather than explained. The panel is a separate
`Panel`, and the finding reproduces with the form closed.

It belongs to the holdings column budget: `lib/table-widths.ts`'s symbol floor has no room
for a freshness label at the narrowest tier. Fixing it means re-measuring an allowance with
`measure_layout.py --fit` in both locales, which is its own change.

### Deliberately not built

- **Editing or deleting a transaction.** The same thing in an append-only ledger -- a
  reversing row -- and `fold_positions` refuses to fold one, because a correction is not a
  sale and folding a reversing buy as a sell would manufacture realised P&L out of a
  data-entry fix. A **domain** gap before it is a UI one: the reversal test comes first and
  it moves `FOLD_EFFECTS` and both catalogues. `seed_demo_portfolio.py`'s docstring gives
  the same reason for offering no `--reverse`.
- **An entry point on the holding detail page**, pre-filled with that instrument. The
  natural second step, and it is one component rendered in two places by the `ProposalCard`
  precedent rather than a second form.
- **A `note` field on the form.** The column and the wire both carry one and nothing draws
  it; a free-text box beside four numeric fields is a design decision `page-holdings.md`
  does not cover.
- **Creating an account.** Still migration-only, which is the other half of the Unit 13
  debt this unit paid down.
- **`search_instruments`** as an agent tool. Three lines now that `GET /v1/instruments`
  exists, and it bumps `TOOLSET_VERSION`, moves `app/agent/tools/__init__.py` and the skill
  gate, and sits at the very front of the cached prefix. Its own change.
- **Auto-refresh**, which Unit 38 called Unit 39. Still owed, still unnumbered.

---

## Unit 38: an axis that was the point index, a fill that measured nothing, and a control that could not succeed

Five things reported off the running board. They resolved into three real
defects, one design decision that had been read as a defect, and one data hole:

| Reported | What it was |
|---|---|
| "x should be time, y should be P&L" | y **was** unrealised P&L. But the domain was padded to include zero, so a window that never crossed it drew as a band at the top; x was the **point index**, so a withheld day was silently closed up; and the SVG held no `<text>` at all -- no ticks, no axes, no grid |
| "1H is always empty, just delete it" | Not empty: `services/portfolio` returns `intraday_hour` unconditionally, and a contract test pins it. Rendering it as a dashed segment was deliberate. Deleted anyway, for a reason this repo already had |
| "why is there no minute data" | There is: 63,373 rows, fifteen instruments, 2026-08-13 onward |
| "1D is often invalid" | The five holdings Unit 34 added had **no** minute history, and `1D` needs one UTC day covering *every* holding inside an eleven-day window. The intersection was empty at portfolio scope while every single-instrument `1D` was fine |
| "market value never updates by itself" | Not a cache: `cache: "no-store"` plus `force-dynamic`, so nothing is cached. Nothing in the browser issues a second request. Deferred -- to a "Unit 39" that no longer means this: the number was reassigned to the transaction write before either was built, so auto-refresh is owed **without a number** |

### The fill was the interesting half, not the flat line

The obvious complaint was that a profitable month drew as a band at the top. The
fix for that is one line -- fit the domain to the series -- and it exposes the
part that mattered more.

The two area fills are the one place in this product hue is allowed to mean
something, and what they mean is **distance from zero**. Fit the domain and zero
leaves the screen; the fill's height then measures nothing while still looking
like a quantity. The first cut of this unit answered that by drawing **no fill at
all** once zero left the domain, and wrote the rule into four documents.

Review reversed it, and the reversal is worth keeping because the original
argument was not wrong so much as **calibrated to the chart as it had been**. An
unlabelled band whose floor is invisible does read as a magnitude. A band sitting
beside a y axis reading 55,000 at the frame does not: the reader can see where
the floor is. So the fill returns, anchored at the **bottom of the box** instead
of at zero, in the single colour every value in the window shares -- and it is
saying something different. Anchored at zero, height is a quantity and the two
colours are split at the axis. Anchored at the frame it is a region tint: *all of
this was a gain*, which is true and is not a measurement.

`zeroY` being `null` is what tells the two apart, and it also decides whether the
caller clips -- clipping a frame-anchored area against an axis that is off screen
erases it. The constraint that replaced the old rule is the one to check before
touching either: **the frame-anchored fill is honest only while the y axis is
labelled.** Remove the ticks and it has to go too.

A window flat at exactly zero takes neither colour. Break-even is not a gain of
nothing and not a loss of nothing, which is the missing-versus-zero rule arriving
in a place with no numbers in it at all.

This is also the answer `page-portfolio.md` had been waiting for: it recorded the
flat band as the next thing to decide and proposed that over one session the
reference should become the session's *opening* P&L rather than zero -- a change
to brief section 8. Fitting the domain is smaller and covers every range, and a
reader who can read 55,000 and 70,000 off the side does not need the line to
start from nothing.

### Once the chart had an axis, the text around it was repeating it

Three pieces of chrome, and all three existed because there was nothing to read
the line against.

A footer reading `low 55,539.39 USD ... high 72,869.61 USD` asked a reader to
match two numbers to two places on a line by eye. Those figures now label the
**points that produced them**, vertically centred on the point and extending away
from the nearer edge so neither can leave the box -- and `extremes` is `null` on a
flat series, where high and low are one value at one place and two labels would be
one label drawn twice.

A heading reading `2026-07-25 to 2026-08-24` printed the first and last x labels a
second time, so `windowKey` returns `null` on a daily range. It does **not** on a
minute one, and that asymmetry is the whole of the decision: those labels are
times of day, so the heading is the only thing on the block naming which day.
Deleting both would have taken a date off the page rather than a repetition.

Then the extremes had the opposite problem: they wore `.label` like everything
else, so a figure measured off the series looked like the axis furniture beside
it. The obvious repair is a green high and a red low, and it is the one thing
forbidden here -- on this chart those two hues mean gain and loss more literally
than anywhere else in the product, and a portfolio up all month has a peak and a
trough that are **both gains**. So the block now has three ink levels and none of
the separation is hue: furniture uppercase and muted, a measured value in natural
case at full ink with a dot on its own point, and a caveat about the data in
`--fg-stale`. That is the same escape freshness and alert state already take, and
`tokens.test.ts` reads the component to keep it.

The withheld-days count stayed, on its own line. It was sharing a row with the
extremes for no reason except symmetry, and it is a caveat about the data rather
than a reading off the chart.

### Daily and minute are two entry points, and `at ?? day` is the trap

`PnlPointOut` carries `day` and `at` as two fields on purpose: `at` is `null` at
daily resolution, because inventing 20:00Z for a day is our clock wearing the
provider's. The natural way to write the geometry is one function taking
`at ?? day`, and it fails in one of two ways. Either the ISO shape check rejects
the date and **every daily chart** silently falls back to index positions -- the
defect being fixed, surviving on the range nobody screenshotted -- or the check is
relaxed, and one name becomes sometimes-a-date-and-sometimes-an-instant, which is
the collapse the backend refused when it gave the DTO two fields.

So `PlotInput` is a union and a daily point carrying an `at` is unrepresentable.
`pnl-view.plotInput` is the single place resolution picks a shape, and it passes a
missing `at` through as an **empty stamp** rather than substituting the day: the
shape check then fails, the series degrades visibly, and nobody is shown a date
drawn as if it were an instant.

The degradation has a second half that is easy to leave out. A series whose stamps
cannot be read loses its x **labels** as well as its projection -- `xTicks` comes
back empty. Labels under an axis that is no longer time assert a spacing that is
not there, which is worse than the unlabelled axis this replaced, because they
look authoritative.

### A control whose every activation does nothing

`1H` was offered as a live segment that reported its own refusal, under a rule
this project wrote down twice: a `disabled` segment says nothing, and a reader
pressing a range and getting silence cannot tell an empty table from a broken
page.

That rule is about a refusal a reader might one day see lifted. `1H`'s cannot be:
an hour only means something for a market trading in it, and this portfolio holds
a 24-hour pair beside a US equity. The repo has the counter-rule already, written
for a table row that linked nowhere -- *a control whose activation does nothing
cannot be told from a broken one*. Two rules, and this segment sat exactly where
they meet.

`1D` is the proof the two are different. Its refusal was "the minute bars are not
collected", it is per request rather than per range, and this unit's own backfill
lifted it. So `1H` left `RANGES` and `1D` stayed. **The backend did not change**:
`?range=1H` still answers `intraday_hour`, `tests/contract/test_period_pnl.py`
still pins that, and `pnl.unavailable.intraday_hour` stays in both catalogues as
the frontend's mirror of a closed backend set -- there is simply no UI path that
produces it now, and the catalogue test is what keeps that honest rather than
rotten.

`KNOWN_RANGES` and the frontend `RANGES` are now **deliberately** different, and
still ungated. `positions.py` says a test should assert they agree and no test
imports it; that absence is now load-bearing and is left named rather than fixed.

### Four things only rendering it could find

**The grid was invisible.** `--rule` measures 1.10:1 against the surface in both
modes and `--border` 1.26--1.30:1. Both are correct as hairlines *between two rows
of text*, where the text on either side locates the line -- and both measure as no
grid at all drawn across the open middle of a chart. Four y labels sat beside a
picture with nothing to sit on. `--grid` is a third weight for the same reason
`--control-edge` was a second one: one value cannot do two jobs, and
`tokens.test.ts` pins it above the hairline and below `--fg-subtle`, which the
zero line wears.

**`niceStep` overshot on a real span.** Rounding the step *up* to the next
candidate is the textbook form and it collapses on any quotient landing just above
one: the live month ran 55,539 to 72,869, asked for 5,025, missed 5,000 by half a
percent, took 10,000 and drew **two** grid lines on a box 160 units tall. Rounding
to the nearest takes 5,000 and draws four. The measured case is a test.

**The y label column was 80px and the labels are 97px.** `.label` is 11px mono at
0.08em tracking, so `70,000.00 USD` needs about 97px -- and the labels are
`absolute right-0` with nothing clipping them, so the overflow would have gone
left, out of the card, silently. `measure_layout.py` reports unreachable overflow,
which is the half of a width defect worse than a collision.

**The panel said "from daily closes" over a minute chart.** That subtitle rendered
for every portfolio-scoped answer and had been false on every `1D` since Unit 22 --
a claim about provenance the points beneath it contradict. `basisKey` branches it
the way `windowKey`, `withheldKey` and `tooShortKey` already branch.

That last one is the third member of a set: `pnl.too_short` had no minute variant
either, so a session with one stated point rendered as "Only 1 day(s)" -- a unit
nothing measured. Splitting by resolution has now been needed four times, which is
what makes `isMinuteResolution` reading the backend's own word rather than
`range === "1D"` worth the line it costs.

### The backfill, which is not code

`1D` at portfolio scope was refusing because AMZN, META, MU, STX and WDC had no
minute history at all. One `backfill_minute_bars.py --session 2026-08-24` run
wrote 3,587 bars and the portfolio answer went from `intraday_session` to 1,440
points. That had to happen **first**: without it there was no way to look at a
minute-resolution chart and check the x axis carried times rather than indices.

The eleven-day intersection rule is unchanged and should be. Its refusal already
names which holdings are missing, which is right; relaxing "every holding" to
"some holdings" would draw a partial sum.

### Deliberately not built

- **The `available: true` with zero points case.** `_window_series` returns that
  when every day is withheld, and it renders "Only 0 day(s)". It is a missing
  backend refusal kind, so it moves a closed set, its frontend mirror and both
  catalogues -- its own unit.
- **Auto-refresh.** Written here as Unit 39 and it is not: 39 is the transaction write and 40 is a
  new instrument. Still owed, and now unnumbered. Cost measured since: 231KB at minute resolution,
  which is traffic rather than storage.
- **A chart library.** `lightweight-charts` and `recharts` are both installed and
  both still unused. Handing either a `number[]` is the one thing the number rules
  exist to stop.
- **Nudging an extreme label off the line.** At a peak that is also the last
  point, the label extends left across a steeply rising line. Offsetting it
  vertically would push it through the top of the box, because the domain's
  padding is 8% and a label is taller than that. Left as it is: `measure_layout`
  reports no text-on-text overlap, and the alternative is fragile.

---

## Unit 37: a legend swatch that identified nothing, and a palette that is measured rather than chosen

Reported as "the allocation colours are too similar". The measurement made it a
different, worse defect: `AllocationBar` cycled **three** neutral inks over
**thirteen** holdings, so the same ink sat beside four different symbols in the
legend. A legend swatch is a claim that colour identifies the row it sits on. That
claim was false, and false is a stronger fault than illegible.

### The rule was protecting a pair, not a channel

`FRONTEND_BRIEF.md` section 2 read "hue is reserved for the direction of money", and
the three-ink cycle was obedience to it. What it is actually protecting is the
`--fg-up` / `--fg-down` **pair**: green must never appear on something that is not a
gain, because on this page green is a claim about money. Identity hues take nothing
away from that as long as they exclude those two. So the rule now says what it meant,
in the brief, in `page-portfolio.md`, and -- because those two are untracked -- in
`CLAUDE.md`, which a clone does read.

### The palette is computed, and the cap is a finding

Eight hues, validated with the data-viz validator rather than eyeballed: lightness
band, chroma floor, colour-vision separation, normal-vision separation and contrast,
in **both** modes against each mode's own surface. Light passes every hard gate with
one contrast warning, relieved by the legend's text labels; dark passes all five.

The cap came out of the measurement rather than being assumed. With red and green
excluded, no set of eight clears the floors on *all* twenty-eight pairs -- and neither
does one that keeps red and green; the validator's own reference palette caps out at
three there. A stacked composition bar is read on **adjacent** pairs, which these eight
clear. So there is no ninth hue: `board.allocation` folds everything past the eighth by
share into one `other` slice in `--fg-subtle`, and the legend says how many holdings it
stands for.

Three properties of that fold are each a defect if dropped, and each has a mutation:
the tail keeps its **summed** share, or the bar stops summing to the whole with nothing
saying so; the sum goes through `money.sumAmounts`, because arithmetic on decimal
strings lives in that one file and a hand-rolled `+` is the float this discipline exists
to keep out; and the fold happens **after** the sort, or which holdings get a colour
depends on the order the wire happened to use.

### One thing knowingly given up

Colour is assigned by position in the sorted list, so it follows **rank**, not entity --
switching account scope can repaint a holding. The alternative is hashing a symbol into
eight slots, where a collision means the legend claims two segments are different when
they are not. Between a colour that moves and a legend that lies, this unit has already
picked a side once.

### Measured

`tokens.test.ts` grew three guards, and one of them found a gap that predated this unit:
the Tailwind-bridge assertion matched `--color-[a-z-]+`, so numbered aliases matched
**nothing** -- an alias list that skipped all eight new slots would still have passed a
count check written against thirteen. The other two pin that there are exactly
`ALLOCATION_SLOTS` categorical tokens and that no slot reuses either money-direction hue
in either mode, which is the rule as a test rather than as a sentence.

Six mutations, each red before green: drop the tail instead of folding it, fold before
sorting, give the tail a zero share, raise the palette size past the validated set, paint
a slot with the loss red, and leave a slot unbridged to Tailwind.

vitest 365 -> 372. `check_all.py` 14 passed / 0 failed / 1 skipped.

## Unit 36: an envelope that was right and read as broken, and a page that dated one holding by another one's quote

Unit 34 added five equities and the board's header went from `2026-08-25 02:32Z` to
`2026-08-24 04:00:00Z`. That was correct: `domain/valuation` takes the **oldest**
contributing price and refuses the maximum by name, because an answer is exactly as
current as its weakest input and one live quote must not vouch for four settled closes.
Unit 35 made both feeds real, and a settled close is never `fresh`, so this became the
nightly norm -- every night from the US close, a portfolio with crypto in it heads itself
with yesterday while a row two lines below is twelve seconds old.

`/holdings` has a per-row `As of` column that disambiguates. The board has nothing, so the
reader is left with a timestamp that looks like a bug and is not one.

### The fix is a second claim, never a different first one

The envelope does not move. What was missing is that it never said **what** it was: a
minimum over a set. So when the contributing prices are of more than one kind the header
gains a line naming the span -- how many priced holdings it is over, and the newest of
them. The tempting fix is the maximum, or the word "live" when anything is live, and both
re-break the rule the envelope exists for.

`board.asOfMix` decides it, in `lib/` and not in JSX, for the reason that module already
gives five times: `vitest.config.ts` is node-only, so a branch inside a `.tsx` render has
no test at all. Four decisions inside it, each of which is a way of being wrong:

- **The contributing set mirrors `valuation.py:399-400`** -- a `price_as_of` counts only
  where `market_value` is not null. Any other filter describes a different set from the one
  that produced the number in the header.
- **Mixed is decided by `asOfKind`, not by distance.** Two live ticks ten seconds apart are
  one kind of answer; a live tick beside a settled close is two. Deciding on "are the
  instants equal" puts the second line on screen permanently, which is the same as not
  having it.
- **The oldest is never recomputed.** The header keeps rendering `portfolio.as_of`, which
  has one producer -- but the two reductions can disagree, and the symptom is a header
  naming an instant absent from the set the second line counts. So they are compared, and a
  mismatch says nothing. A fixture test cannot fire in production; that branch can.
- **A timestamp that is not plainly UTC buys silence**, the same trade `timeOfDayUtc`
  makes: here the guess would be published as the newest price we hold.

### What rendering it found

`/` and `/holdings` carried the envelope as **byte-identical JSX**, which is the shape this
codebase has paid for four times, so it became `components/board/AsOfEnvelope`. And the
holding detail page turned out to have a worse version of the same defect: it appended
`data.as_of` -- the **whole portfolio's** envelope -- to a single instrument's identity
line, so AAPL was dated by whichever holding happened to be oldest. It renders that row's
own moment now, through `priceAsOfLabel` rather than `timestampUtc`, because a settled
close carries `23:59:59` of its own session and rendering that as a time is
indistinguishable from a price thirty seconds old. Its own key, too: `board.as_of` means
the portfolio's envelope at every other call site, and one key must not carry two claims.

### A departure from the plan

The plan said add a row to the brief's closed status-token table. That is wrong by the
brief's own rule -- tokens go **inside their own column** and never write a sentence in a
cell, and this is a page-level line like the coverage banner, which is also absent from
that table for the same reason. It became a new `Freshness of an aggregate` subsection
under section 6 instead. The rule itself is restated in tracked text -- `ARCHITECTURE`
section 6 and `CLAUDE.md` -- because `docs/blocks-frontend/` is untracked and a clone sees
none of it.

### Measured, and the middle state is the interesting one

Both states were observed against the running stack rather than reasoned about. In a US
session all fifteen holdings are `live` and `fresh`, fifteen distinct timestamps spanning
more than a minute -- and the header stays one line, which is the discriminator doing its
job.

For the mixed state `streamer-equities` was stopped at 15:17:03Z and the eleven equity
prices left to age. Four minutes later they had fallen from `live` to `last_bar` and were
**still `fresh`**, so `asOfKind` still said `time` and the second line still did not
appear. It appeared only once they crossed the XNAS display threshold at ten minutes and
became `stale`:

    as of 2026-08-25 15:16:00Z
    oldest of 15 priced holdings, newest 2026-08-25 15:28:11Z

One degradation, two representations, and only the second one is a mix. No unit test makes
that argument as well as watching it happen. The nightly case pairs `daily_close` against
`live` instead -- the same discriminator over a different pair of values.

`measure_layout` reports no overlapping text and no unreachable overflow at 1440, 1280,
1024 and 768 in **both** locales, on `/`, `/holdings` and a holding page; the Chinese
second line is the longer one and still fits. On the detail page the identity line now
reads its own price time, 15:17:00Z, beside a portfolio envelope of 15:16:00Z -- two
numbers that used to be forced to be one.

Gate: `check_all.py` 14 passed / 0 failed / 1 skipped. Five mutations on `asOfMix`, each
red before green: the kind discriminator removed, `market_value` dropped from the
contributing filter, a non-UTC stamp trusted, the agreement check skipped, and `newest`
reduced to the minimum.

### Deliberately not done

- **`/alerts` renders the same envelope and is not fixed.** Evidence rather than
  preference: `AlertRowOut` carries no `price_as_of`, `freshness` or `price_source`, so the
  mix is not derivable in the frontend at all. Fixing it means a backend field first.
- **No `newest_as_of` on `PortfolioOut`.** Everything needed was already on the wire, and
  the field would cost the openapi and api-types drift gates plus a key-set equality test
  for nothing this unit could use.
- **`page-portfolio.md`'s `baseValue: 0`**, which flattens the `1D` chart into a band at
  the top. Adjacent readability defect on the same page, named and left.

## Unit 35: two streamer processes, an identity nothing can contradict, and an instance that reached the status but not the heartbeat

`STREAM_SOURCE` was still `replay`, so every price in this build carried the
`simulated` badge. Making both asset classes live needs two streamer processes --
one websocket per provider, and no process holds two -- and everything that
observed a streamer assumed there was one of it.

That assumption sat in three places, each of which looked local and correct.
`heartbeat.ROLES` was a two-element tuple named after *kinds* and read as if it
named processes. `stream:status` was a single Redis key with the publisher's name
*inside* the record, so a second publisher would have overwritten another feed's
counters while the last writer's `source` field won -- a probe reading a healthy
record written by a process it was not asking about. And `/metrics` iterated
`ROLES`, so whichever feed lost the race would simply not be exported. None of
the three is wrong alone; all three are wrong the moment there are two, and
nothing in the tests or the types said so.

### The identity is derived, which is a departure from the plan

The plan for this unit said `STREAM_NAME`, threaded through heartbeat, status,
probe and compose. That is the thing to refuse. `STREAM_NAME=equities` beside
`STREAM_SOURCE=finnhub` is a contradiction nothing can catch, and this repo had
already written the verdict on that shape: `services/market.Quote.simulated` and
`.stale` are derived rather than stored, because *two fields that can disagree
eventually do*.

So `stream_status.instance_of` derives the instance from the one setting that
already decides which feed the process opens. It is the identity function, and
saying that plainly in its docstring is most of why it exists -- the membership
gate plus one documented place where the derivation is written down.

The derivation looks like it has a flaw and the flaw is the argument for it.
`STREAM_SOURCE=none` on a live service **renames its own keys**, so its series
goes absent and the probe says "no heartbeat recorded". A free-form name would
have gone on announcing `equities` over a feed that was never opened. It is also
not `source.name` -- that is `replay:dev.jsonl`, a Redis key that moves when you
change fixture file.

The instance goes in the **key**, not in the record. `StreamStatus.source` stayed
a field because it is a different fact: `finnhub_ws` is the provider that wrote
the record, `finnhub` is the process that published it.

### The probe resolves its own instance, which collapses three problems into none

`ROLES` did not have to grow, the argv gate did not need new values, and both
streamer services carry a byte-identical healthcheck line -- because the argument
is the process kind and the container's own `STREAM_SOURCE` says which one it is.
`probe streamer-crypto` stays a usage error, pinned by a test, because a service
spelling its own instance there would exit 2 on every check and flap for ever
with the reason being one word in a list.

While in that file, `role == "streamer"` became a named predicate. The heartbeat
key and the status key had been decided by two different rules, so a renamed role
would have kept its heartbeat check and silently dropped its tick check -- the
half that actually matters for a streamer.

### The defect a green unit suite could not see

Every new test passed and the container was still **unhealthy**.

The instance reached `stream_status.publish` and not `_runloop.run`, so the
process beat on `hb:streamer` while publishing `stream:status:replay`. The probe
resolves one instance and reads **both** keys under it, so "the process is
running" and "reports as never started" were simultaneously true -- an unhealthy
container whose own logs showed a working feed. Neither helper's isolated test
could see it, because the gap was in the wiring rather than in either half. The
guard written for it asserts the wiring:
`test_the_instance_reaches_the_heartbeat_and_not_only_the_caller`.

That is also what made Step 3 not deferrable, which had been the plan.

`_runloop.run` gained a `role in ROLES` check at the same time. `role` had been
an unvalidated string on its way to `beat`, so a typo wrote a heartbeat under a
key no probe reads and no metric enumerates: healthy from the inside, absent from
the outside, nothing red. Raising there is safe against section 8's "anything
before `_runloop.run` cannot log" row, because both entrypoints call `configure()`
first -- checked rather than assumed.

### /metrics enumerates a declaration, and the first reason for that was wrong

web-api carries no `STREAM_*` environment and cannot ask a container which feed
it opened, so the instance list is `settings.declared_streamers`.

The reason initially written down was that a declared list lets a dead instance
still emit a series with a null age. That is **false about this code**:
`metrics.py` already did `if elapsed is None: continue`, so a dead instance emits
nothing either way and the exposition output is identical. The reason that
survives is different and better: a declared list makes the label set a function
of **tracked configuration**, which is the only thing that lets a test read both
files and assert they agree. Its cost is stated rather than hidden -- a shell
`STREAM_SOURCE=` override desynchronises a service from the declaration, and the
symptom, one absent series, is identical to a dead process.

Both per-instance loops went **inside** the helpers. `_render` emits `# HELP` and
`# TYPE` for any non-empty sample list, so a loop around it ships two
`# HELP fin_stream_last_tick_age_seconds` lines: invalid exposition format, every
sample present and correctly labelled, and nothing in the module would notice. So
the assertion counts `# HELP` lines rather than samples.

### The compose shape was forced, not chosen

`fixtures/ticks/dev.jsonl` carries instrument ids 1-7 and 9-11 -- a *complete*
overlap with both live alias sets. So a replay streamer beside a live one is the
case `store/bars.py` names by hand: two feeds reporting the same trades have
`volume` and `tick_count` **added** by the column-wise merge, under whichever
`src` wrote last, so the row describes neither feed and nothing goes red.

Compose cannot express mutual exclusion, so the *default set* is what gets made
safe. `streamer-crypto` and `streamer-equities` are default-on; `streamer-replay`
sits behind `profiles: ["replay"]`. A bare `up` can never collide, and producing
one takes explicitly typing `--profile replay` with the live pair running. Replay
was kept rather than deleted because it is the only offline path, the only
no-credential path, and what the walking-skeleton acceptance drives.

`STREAM_SOURCE` is a pinned literal per service rather than `${STREAM_SOURCE:-...}`.
The override existed so another feed could be reached without editing a tracked
file; three services serve that need now, and pinning is what makes each service
name true -- and what lets the compose-pinning test read a string instead of
parsing interpolation syntax.

### One-writer-per-instrument finally has a test

`services/streamer`'s first docstring line said it was "the only process allowed
to write `lp:*`", which this unit made false. The replacement is narrower and had
to be stated exactly: one writer **per instrument**, owned by `instrument_alias`.

That is a property of the *seed*, not of the code, so it is now asserted --
`test_no_instrument_is_streamed_by_two_feeds` and three siblings, in
`tests/contract/test_instrument_aliases.py`. Where they read from is the
interesting decision: the **seed migrations**, not the database, because
hand-inserting an overlapping alias is the documented way to exercise the Finnhub
path outside US market hours, and a test that reddens during a procedure this
codebase recommends gets deleted. The database is checked one-directionally
instead -- every seeded stream row must be present, extra rows allowed.

The rule is scoped to *stream* srcs deliberately, and that is asserted too so
nobody "fixes" it: instrument 1 carries `finnhub_ws` and `alpaca`, different
tables and different writers, and a rule over all srcs would forbid the shipped
seed.

### Two smaller things found in the files being edited

`stream_status.publish` never `HDEL`-ed `last_tick_at_ms`, so a process that
restarted and had not yet ticked inherited its own pre-restart timestamp and read
as a live feed. Masked for as long as the only continuous source declared
`expects_ticks=False` -- and Binance declares `True`, so the mask was about to
go. The delete happens **before** the write: a reader takes the hash in one
`HGETALL`, so deleting first shows no-tick beside old counters (harmless) where
writing first shows new counters beside a stale tick (the lie).

`scripts/logs.py` formatted the service column at width 9, which never fitted --
`postgres-1` and `streamer-1` are 10, and `streamer-equities-1` is 19. Being a
*minimum* width, too small misaligns rather than truncating, so nothing broke and
nothing said anything. `SERVICE_COLUMN` is 19 now and `CONTINUATION_INDENT` is
**derived** from it, because the old `{'':>38}` was `27 + 1 + 9 + 1` written down
a second time.

### Measured

Both feeds live, and the equity half was proven inside a US session because that
is the only time it can be: 2026-08-25 14:24-14:27Z. Binance 23,378 ticks
accepted with `expects_ticks=True`; Finnhub 204 accepted and 11 symbols
subscribed with `expects_ticks=False`, so its health is the heartbeat alone.
`(instrument_id, bucket)` unique across the window and the 14:24 bucket carrying
exactly one live `src` each -- 14 ticks for AAPL, 1,984 for BTCUSDT.

Stopping `streamer-equities` left `hb:streamer:binance` beating, the crypto probe
answering `streamer:binance: healthy`, and the finnhub series **absent from
/metrics rather than zero**. `hb:worker` never moved.

The rollout window the plan predicted was observed rather than reasoned about: a
container whose process was old code beside a healthcheck reading the
bind-mounted new code reports unhealthy until restarted, after which
`hb:streamer` expired on its own TTL and nothing rewrote it.

A missing `FINNHUB_API_KEY` produces one JSON record naming the instance and the
variable, then `SystemExit(2)` -- exit 2 and not 1, because a configuration error
cannot be fixed by retrying.

| Tier | Before | After |
|---|---|---|
| `tests/unit` | 1505 | **1554** |
| `tests/contract` | 438 | **443** |
| `tests/eval` | 26 | 26 |

Gate: `check_all.py` **14 passed / 0 failed / 1 skipped**. Twenty mutations run
against the new guards -- `stream_status` 4, `heartbeat` 2, `metrics` 4,
`_runloop` 2, `probe` 4, `streamer` 1, `compose` 3 -- each red before green, with
originals copied first and `compose.dev.yml` and migration 025 confirmed
byte-identical afterwards.

### What this deliberately does not do

- **No reconnect proven against a real drop.** Unchanged from Unit 4, and now
  more visible: both feeds are real, so a provoked disconnect is finally cheap to
  arrange. Nothing here provokes one.
- **The `market_clock` input `stream_status` wants is still missing.** Splitting
  the process does not supply it. One Finnhub connection still covers XNAS, XNYS
  and ARCX and the record still names no exchange, so outside a session the
  equities feed is judged by its heartbeat alone. Closer, not closed, and the
  module docstring says so rather than implying the split fixed it.
- **The dashboard's `AS OF` envelope.** Found in Unit 34, correct behaviour, and
  now the nightly norm rather than an oddity: after the US close the envelope
  retreats to that day's close while BTC is live. It needs its own rendering for
  mixed freshness, which is Unit 36.
- **`fin_stream_undeclared_publisher`.** Considered: a gauge fed by
  `SCAN hb:streamer*`, to make a third writer visible within one scrape. Rejected
  -- a new metric plus a SCAN in the scrape path, to detect a hazard no bare `up`
  can produce.
- **An `src`-refusing `minute_bar` upsert.** It would close the one gap the
  disjointness test cannot: an operator hand-inserting an alias, which is also
  the recommended out-of-hours procedure. It is a change to the hot write path
  and `executemany` cannot report per-row refusals cleanly, so it wants its own
  unit.

## Unit 34: a trading day the poller asked for and was refused, a job that called that a success, and five instruments

One missing row started this. `daily_bar` held every US equity session up to Friday
2026-08-21 and none for Monday the 24th, while crypto and FX both reached the 24th. The
`daily_bars` job for that trading day was `state='done'` with an empty `last_error`.

### The calendar was innocent, and checking that first is what made the rest quick

Four things had to be eliminated before the provider was worth suspecting, and all four
came back correct: 2026-08-24 is an ARCX session in the capture (`calendar_data.py:823`,
13:30-20:00Z); `covers("XNAS", 2026-08-25)` is `COVERED`, the horizon reaching 2027-08-19;
`last_settled_session("XNAS", 2026-08-25T00:12Z)` is 2026-08-24; and `latest_daily` with
`src='alpaca'` returned 2026-08-21, so `_resume_from` asked for 08-22..08-24 -- a window
holding exactly the missing session.

So the bar was requested. The interesting question was no longer "why did nobody ask" but
"what happened to the answer", and the job row said nothing had.

### The refusal is on the clock, not on the calendar

`bar_params` sends `end` as the last instant of the day asked for, because the parameter
is a timestamp and a bare date would be read as its midnight -- which excludes the day.
`daily_bucket` fires on the first worker tick after 00:00 UTC. The run was at 00:12:06Z,
so it asked for a window ending **twelve minutes in the past**, and Alpaca's free tier
refuses "recent SIP data".

The module docstring had described that refusal as being about "a window reaching into
today", which is the case that reaches furthest into the restriction and not the rule.
Three requests differing only in `end`, one symbol, measured on 2026-08-25:

    end = now - 2 minutes     ->  HTTP 403
    end = now - 20 minutes    ->  200, and it carries 2026-08-24
    end = 2026-08-24 23:59:59 ->  200 (byte-identical to the failing request, hours later)

A rolling window of roughly fifteen minutes, then. `SIP_RECENCY_MARGIN = 20 minutes`
clamps `end` to `now` minus that, which leaves every settled window untouched -- the
backfill's `end` is hours or years old and `min()` never picks the ceiling -- and moves
only the edge the scheduler is punctual enough to hit.

The alternative, moving `daily_bars` off midnight, was rejected for two reasons and the
second is the real one. It would have killed the chain: `PrerequisiteNotReady` is
bookkept identically to a transient failure (`runner.py:106-113`), the backoff is 2^n
minutes and `max_attempts` is 5, so the five attempts span about 62 minutes and a poll at
06:00 would put `compute_portfolio_metric`, `agent_report` and `evaluate_trend_alerts`
into `dead` every day. But the reason to prefer the clamp even if the chain allowed it is
that the embargo is a property of the **subscription tier**. A schedule that dodges it
fixes the symptom by coincidence and breaks again when the window moves; a clamp names
the constraint where the constraint lives.

### The defect that made it invisible is the larger one

`_poll_one_source` turns every per-symbol exception into an entry in `result.failures`,
and both poll handlers logged the result at INFO and returned. So a run in which all six
equities were refused recorded `state='done'` with an empty `last_error`, and the only
trace was a log line inside a container that `up --build` later replaced.

The rule those handlers were applying is in the module docstring and it is a good rule:
*a provider failing is a partial success*, one symbol 500ing must not discard the bars
that arrived, and retrying the whole run would re-fetch the half that worked. What was
missing is that it has a precondition. There was no part that succeeded.

`PollResult.raise_if_nothing_landed` separates three outcomes rather than two:

- wrote nothing and something failed -> **raise**. There is no partial result to protect.
- wrote something and something failed -> return, and the handler writes the failures onto
  its own job row through `store/jobs.note_partial_failure`.
- wrote nothing and nothing failed -> return. A shut venue and a source skipped for a
  missing credential are both correct, and folding them in would make a weekend run go
  dead and would make running without an Alpaca key -- which `.env.example` states is
  supported -- a nightly failure.

It lives on `PollResult` and not in the handler because `daily_fx` was byte-for-byte the
same shape. Two handlers, one decision; the second copy is always the one that gets
missed, and this file has the `NO_SEQ` precedent for exactly that.

`note_partial_failure` reuses `last_error` rather than adding a column, and is called by
the **handler** rather than the runner: the runner sees one bit, and a partly-successful
poll is not expressible in one bit. It shares the handler's connection and the runner's
commit, so it lands with `mark_done` or not at all.

The mutation confirms the guard: delete the raise and
`test_a_poll_that_wrote_nothing_and_failed_refuses_to_report_success` goes red rather
than quiet -- run under `PYTHONDONTWRITEBYTECODE=1` with the original copied first,
Unit 25's and Unit 24's lessons.

### Five instruments, and the alias 021 deferred

Migration 025 adds META, AMZN, MU, WDC and STX, all XNAS, each with an `alpaca` bar alias
and a `finnhub_ws` stream alias. All five are on a venue `domain/staleness` already keys,
so unlike 019 -- which had to add ARCX -- no threshold table moves.

The three storage names are the point rather than the count. Every equity in this build
was previously in a different industry from every other, so `avg_pairwise_corr` and `hhi`
produced numbers with nothing to check them against; a correlation over six unrelated
names says nothing a reader could have been wrong about. Three whose revenue moves with
one memory cycle gives it an answer that can be sanity-checked, which is the only way a
statistic like that is ever validated. STX is seeded into `Retirement` rather than beside
the other two, because the correlation is a portfolio-level fact and must not quietly
depend on them sharing an account.

**`SPY` finally has an alias, and it is a prerequisite rather than a fix.** 021 seeded six
equity bar aliases and deliberately not the ETF: "an alias would start a nightly fetch for
a series with no reader. It joins when a benchmark comparison does." The comparison is
still unbuilt -- `services/report.py:415,417` and `risk_model.py:713-714` are unconditional
`no_benchmark` literals -- so nothing in the product changed. What changed is that those
four refusals had two causes and now have one. Whoever writes the comparison should not
also have to wait three years for a history to accumulate, and the tracked docs that said
`SPY` has no source were corrected in the same change rather than left to be discovered.

**No `watchlist` rows**, which is the one thing this migration must not do. `alert_rule`
has no `instrument_id` and fans out over every T1 instrument, so a watchlist row would put
the seeded `btc-drawdown-dev` rule onto META -- which has no reference price -- and produce
a permanently `INSUFFICIENT_DATA` alert for an instrument nobody asked it to watch. 019 did
that once and turned five alert contract tests red.

### The ledger

Seven transactions, all priced off `daily_bar` after the backfill rather than chosen to
look plausible -- `tests/contract/test_demo_fixture.py` range-checks every one against its
own session's high and low, and its sibling assertion requires every instrument in the
fixture to have a daily source, so "backfill first, then write the rows" is enforced
rather than merely preferred.

One of them earns its place beyond making up a number: `demo:mu:002` sells 8 MU at 1043.19
near the cycle high, against an average near 192. Every other sale in this ledger is flat
or a loss, so before it `total_realized` was negative on every path and a sign error
anywhere in the fold would have looked like the data.

The fixture header claimed "AAPL is about a third of the market value", which the five new
holdings took to roughly a fifth. The property it was protecting -- weights that differ by
an order of magnitude, so an allocation chart and `coverage_by_cost` have something to
show -- survived; only the figure did not. It now states the property. A fixture header
that states a number rather than a property is a claim that goes stale every time somebody
adds a row.

### The seeded trend rule's threshold was derived from the ledger, and the ledger moved

`tests/e2e/test_trend_delivery.py` went red on `assert state is not None` -- no
portfolio-scoped `alert_state` row was written at all. Nothing was broken. Migration 023
set `portfolio-concentration-dev` at `top1_weight gt 0.20` and recorded its arithmetic:
*"Nine holdings give an equal-weight floor of 0.111 and the largest sits near a third, so
0.20 has roughly 0.10 of headroom either side"* -- and, load-bearing, *"the ledger is
append-only and this migration adds no transactions, so only prices move."*

This unit adds transactions. Fifteen holdings put the floor at 0.067 and the largest
weight measured 0.194, so the threshold ended up **above** the metric. `services/alerts`
writes a state row only when the decision differs from the current status, and OK on a
fresh row decides OK, so the rule produced no row rather than an OK one -- the daily path
wired and never run, which is exactly what 023 exists to prevent, arriving from the other
side. Migration 016 met the mirror image: a seeded reference so far below spot that the
drawdown was unreachable.

023's own rule decides it: *a demo threshold has to be set from the data rather than from
the design.* Migration 026 is version **2** at 0.13, which restores the symmetric headroom
0.20 had against nine holdings. Retire before insert, because
`UNIQUE (user_id, rule_key) WHERE is_current` is a partial index -- the ordering
`store/preferences.set_from_form` needs for the same reason. A new version and never an
`UPDATE`, because `alert_event.rule_version` records which version fired.

The alternative was trimming the new holdings until AAPL stayed above 20%, and it is the
wrong one for a reason this repo has already written down: that puts the pressure on the
guard rather than on the gap. A test that only passed because the demo portfolio happened
to be concentrated is the Unit 33 shape again -- an unstated data precondition, green for
months -- and the fix is to make the precondition true, not to preserve the coincidence.

### What this deliberately does not do

- **The stream source is unchanged.** `STREAM_SOURCE` is still `replay`, so the ten
  original instruments keep their `simulated` badge and the five new ones do not carry one
  -- their prices come from `alpaca`, which is in `MARKET_SOURCES`. Making both asset
  classes live needs two streamer processes, and `heartbeat.ROLES` is a two-element tuple
  while `stream_status.KEY` is a single Redis key, so two of them would overwrite each
  other's health and the probe could not tell them apart. That is its own unit.
- **No benchmark evaluator**, per above.
- **No new `alert_rule`**, and no `watchlist` row.
- **`minute_bar_params` is untouched.** It has the same clamp-shaped exposure, but its only
  caller is `scripts/backfill_minute_bars.py`, which is a developer tool nothing schedules
  -- so there is no nightly path where it could fail silently, which is the property that
  made the daily one worth fixing.

### Measured

The five new symbols carry 752 bars each in both series, 2023-08-24 .. 2026-08-24. The six
existing equities went from 08-21 to 08-24 on the same run, which is the defect closing
against real data rather than against a test. `/v1/positions` reads 15 of 15 priced,
`total_value` 218,709.80, and the five new rows render `daily_close` and greyed beside ten
live ones -- the freshness design showing the difference between a settled close and a
tick, at the moment somebody is most likely to read it as a fault.

| tier | before | after |
|---|---|---|
| `tests/unit` | 1498 passed | **1505 passed** |
| `tests/contract` | 437 passed | **438 passed** |
| `tests/eval` | 26 passed | 26 passed |

`check_all.py`: 14 passed, 0 failed, 1 skipped (e2e not requested), and `tests/e2e`
12 passed with the token exported -- the trend chain firing again on version 2.

## Unit 33: the third of the contract suite CI had never run, and two tests that needed a database with history

Block 08's CI layering, the part of it that is one YAML file. The ask was two lines
-- a `redis` service on the `contract` job and a job for the eval tier -- and both
lines are one hole: **35 contract tests take a `redis_client` fixture that skips when
Redis is unreachable, the job declared only Postgres, and `pytest` exits 0 when tests
skip.** So a third of that suite had never run on a remote runner and the job was
green about it, in the one place an exit code carries a single bit.

That is this project's oldest defect -- a skipped check is not a passing check -- in
its fifth distinct location. The first four are a contract fixture turning every
exception into `pytest.skip` and reporting fourteen green skips over a driver bug; a
gate exiting 0 because the directory it inspects did not exist yet; a gate that
shells out to `pytest` and cannot see a skip inside it; and a gate whose
`from app.agent.tools import TOOL_NAMES` had never resolved, so it reported *itself*
skipped and its best rule had never run. `scripts/check_all.py`'s three outcomes are
the **fix** for that family, not a fifth instance -- and they are a property of the
local runner, which is exactly why they did not reach here.

### Built

- **A `redis` service on `contract`**, with `TEST_REDIS_URL` and not `REDIS_URL`:
  the fixtures read the `TEST_` names because inside compose the plain ones point at
  service names that do not resolve from the host. No `--save ""`, unlike compose --
  the `services:` syntax takes no command override, and it does not matter here
  because the fixtures use database 15 and flush it either side. Compose keeps the
  flag because there the invariant is about the deployed service, where a cold start
  must mean `INSUFFICIENT_DATA` rather than a price of zero.
- **A separate `eval` job**, and separate for the same reason the tier has its own
  row in `check_all.py`: hidden inside another suite, an unreachable service reports
  one line for the whole tier and the absence of the golden cases is invisible. Its
  only setup is `alembic upgrade head` -- the world owns its user, its accounts, its
  instruments, its bars and its Redis keys, everything except the schema.
- **`--require-services`**, in `tests/conftest.py`, which makes an absent Postgres or
  Redis a **failure** instead of a skip. One function decides it and both tiers'
  fixtures call that function, so the contract and eval conftests cannot drift into
  answering the same question differently.
- **A rewritten STATUS header** that enumerates the delta rather than summarising it:
  four rows `check_all.py` has and this file does not (`check_message_catalogues.py`,
  vitest, api-types drift, `tests/e2e`). That comment has been load-bearing and wrong
  twice -- it once claimed there was no remote at all, and a known hole below it was
  filed as harmless *because* CI supposedly never ran -- so it does not get to say
  "this file is now the gate".

### `--require-services` is deliberately narrower than "no skips at all"

The obvious form is to fail on any skip. It is wrong, and the measurement says why:
on a freshly migrated database the contract suite is **434 passed, 3 skipped**, and
all three skips are the honest answer, and for two different structural reasons.
Two need a database that has run `evaluate_alerts`, so a report's alert section has
neither branch to assert; CI runs no worker. The third needs a `daily_bar` history to
check the demo ledger's dated prices against, and the reason that one cannot be fixed
by adding a step is stronger than "no poller": `scripts/backfill_daily_bars.py`
imports `binance_rest` and `rest_client`, so producing that data means a **network
fetch**, and section 6 says CI makes no network access. That test **skips rather than
passes** by design, which is how the equities get reported as *unchecked* rather than
as fine.

Turning those three into failures would put the pressure on the guard rather than on
the gap, and the cheapest fix under time pressure is to delete the assertion -- which
is the Unit 13 lesson about a proxy that fails in whichever direction is convenient.
So the flag refuses exactly one conflation: **"the service is absent" reading as "the
check passed".** A skip that names a data precondition is left alone.

### Two contract tests only passed on a database with history

Verified the way `docs/LESSONS.md` M3 asks for -- against a database that had only
ever been migrated, on a throwaway `fin_ci_probe` rather than by wiping the dev stack.
Result: **2 failed**, and neither failure had anything to do with Redis.

`test_the_read_carries_a_pending_proposal` and
`test_declining_a_card_leaves_the_preference_alone` both read a `report_focus`
preference **in force**. It is not there on a fresh database, and
`services/preferences.ensure_all_defaults` had already written down why in prose:
that startup step is work the **worker** does and `web-api` does not, because a loop
over every user at boot is scheduled work however short it is -- and the named cost
is that "an API started with no worker serves a user who has no preference rows".
`ASGITransport` runs no lifespan either, so nothing in that file writes them. The
tests passed on a developer's database because a worker put those rows there weeks
ago.

The fix is in the fixture and it establishes the precondition rather than asserting
it: `ensure_defaults` runs **after** the `restored` fixture takes its snapshot, so
the rows it creates are absent from `before` and the existing restore deletes them --
a fresh database is left as fresh as it was found, and `ensure_defaults` is
idempotent so a populated one is untouched.

This is the mirror of `docs/LESSONS.md` M6. There, tests depended on an empty table
and never said so. Here they depended on a *populated* one and never said so, and the
direction matters: M6's went red the moment another writer appeared, which is the
lucky direction. These went green for months.

### The adversarial test for the new defence went quiet instead of red

`ARCHITECTURE.md` section 8 says a new defence lands with an adversarial test. It
did, and the first version of that test **did not guard anything**, which only a
mutation found.

`test_the_flag_makes_an_absent_service_a_failure` was written as
`pytest.raises(pytest.fail.Exception)`. Delete the strict branch from
`missing_service` and `pytest.skip` fires inside the test body -- which **skips that
test** rather than failing it. So removing the defence made its own guard go silent:
a skipped check reading as a passing one, reproduced inside the test written to stop
exactly that, in the same unit. Catching both outcomes and asserting the type
afterwards is what makes the mutation red, and the docstring says so where the next
reader of that shape will meet it.

Mutation run under `PYTHONDONTWRITEBYTECODE=1` and with the original copied first,
which are Unit 25's and Unit 24's lessons respectively: a size-preserving edit
defeats `.pyc` invalidation, and `git checkout <file>` discards uncommitted work.

### Measured

Against a database that had only ever been migrated, which is the CI condition:

| tier | before this unit | after |
|---|---|---|
| `tests/contract` | 2 failed, 432 passed, 3 skipped | 434 passed, 3 skipped |
| `tests/eval` | 26 passed | 26 passed |
| `tests/unit` | 1494 passed | 1498 passed |

The last row is a second measurement and not 1494 plus the four tests added, because
a table headed "Measured" does not get to hold arithmetic -- which is this file's own
rule about the verb, applied to this file.

And the flag, adversarially, with `TEST_REDIS_URL` pointed at a dead port: without it
`tests/eval` is 16 passed / 10 skipped / **exit 0** -- which is the
green-over-a-dead-tier this unit exists to remove. With it, 16 passed / 10 errors /
**exit 1**.

### Found and left: an unreachable Postgres hangs instead of failing

Testing the strict flag's **Postgres** arm rather than only its Redis arm found
something older than this unit. `db_available` is session-scoped and behaves exactly
as intended -- pointed at a dead port with the flag on, `tests/contract/test_job_queue.py`
gives **20 errors in 7.0s** against a baseline of 20 skipped in 6.3s. But the whole
suite does not: `tests/contract/test_preferences_api.py` **hangs**, killed at 100
seconds and again at ten minutes. The fixtures that stand up the real app connect
without a `connect_timeout` -- `fresh_connection`, and `open_pool`, whose
`AsyncConnectionPool` retries to reach `min_size` -- so they never reach the point of
reporting anything.

Reproduced with the flag **off**, so it predates this change and has nothing to do
with Redis. Left rather than fixed, because a `connect_timeout` on every fixture that
opens a connection is a change to a dozen call sites and wants its own argument about
what the timeout should be. What this unit does instead is make the consequence
bounded: `timeout-minutes: 10` on all five jobs, so a hang goes red in ten minutes
rather than burning the runner to its six-hour default. The header has claimed a
"under 5 minutes" budget since Unit 1 and nothing enforced it.

The narrower lesson is about how it was found: I had verified the Redis arm and was
about to present the flag as tested. The two arms go through the same function and
**different fixtures**, and only one of them was exercised -- which is the shape of
this project's own rule that a defence needs the adversarial case, not a
representative one.

### Deliberately not built

- **The four rows CI still does not run** (`check_message_catalogues.py`, vitest,
  api-types drift, `tests/e2e`). Three are cheap and one is not; adding them is a
  different change with a different argument, and the header now names them so their
  absence is a statement rather than an oversight.
- **`check_all.py` exiting non-zero on a SKIP.** It stays lenient on purpose: a
  developer without `node_modules` or without compose up should get SKIP and a
  readable summary, not a wall of red. The strictness belongs to the caller that
  declared the services, which is CI.
- **Pinning the CI service images by digest.** `compose.dev.yml` pins both by digest
  and this file pins neither; the new `redis` line matches the `postgres` line
  already there rather than making the file inconsistent with itself. Worth doing --
  as one change to both, not as a side effect of this one.
- **A fix for the three structural skips.** Two need a worker; one needs a network
  fetch that section 6 forbids in CI. Both are much larger questions than this unit.
- **A `connect_timeout` on the fixtures that open the real app's pool.** See "Found
  and left" above. `timeout-minutes` bounds the damage; it does not fix the cause.

## Unit 32a: the world a replayed answer needs, and a tolerance that would have forgiven a hundredfold

Block 08, Regime 3, replay mode A. The design describes it as thirty golden cases
and a runner; what it actually needed first was a **world**, and that word is not
in the design document.

### The sentence the design does not contain

Mode A replays **recorded prose containing fixed numbers** and drives **real tools
reading live prices**. Those two facts are incompatible unless something freezes
the data. `get_positions` goes through `market.price_points`, whose three tiers are
Redis `lp:*`, then `minute_bar`, then `daily_bar`; move any of them and the
replayed figures stop matching the tool results, `numeric_verify` fails the case,
and the failure is not a regression. An eval suite that goes red on a Tuesday
because the poller ran is an eval suite somebody marks skipped -- the same death
the five-minute rule is about, arriving by a different road.

So a world owns everything a case can read: its own `app_user`, its own accounts,
its own `instrument` rows, its own bars and its own Redis keys, inside a
transaction that is rolled back. Not the demo portfolio --
`tests/contract/test_risk_metrics.py` had already written down why, before Block 08
existed: user 1's ledger is committed, its prices are *meant* to change, and
`daily_bar` holds real rows for its instruments. This is that pattern with the
fixture data moved into files, written in through `store.bars.upsert_daily_bars`
and `store.lastprice.put` so the world is built by the same code the poller and the
streamer use.

The design's `fixture: fixtures/portfolio_with_split.sql` is refused, and its own
open-design item -- how a `.sql` snapshot gets de-identified from real data -- turns
out to be moot for two reasons rather than one. There is no real data; the demo
fixture's header says so in its first line. **And the format is wrong**: a dump
pins surrogate ids, embeds partition names, cannot be read in a diff, and bypasses
the store the product writes through.

### The clock was the axis that could not be frozen from outside

All four data services already accepted a `now`. None of the four tools passed one,
so every tool read the wall clock. `default_registry` now takes `now` as a
**factory** keyword defaulting to `None`: production is unchanged, no
`input_schema` moved, and `TOOLSET_VERSION` did **not** move -- which is asserted,
because that constant's own comment says a shape change is as much of a break as an
added name, and this is not one.

The rule that matters as much as the seam: `now` must never become a tool
*argument*. A clock the model can pass is a clock the model can get wrong, and it
would be the second entry on that list after `user_id`. A test reads every schema
in the registry and asserts neither `now` nor `as_of` appears in any of them.

Pinned **absolutely** -- a Wednesday, 13:30 New York -- and not as an offset from
today. `market_clock_status` renders into the cached prefix and branches on the
weekday and the holiday calendar, so a world anchored on "today" lands on a
Saturday one day in seven and moves both the prefix and every session verdict
underneath a recording that pinned neither. Dates *inside* the world are offsets
from that anchor, which is a readability choice and not a second clock.

### The finding: prose grounding would have forgiven a hundredfold error

The first draft of the case format had no numeric assertion at all, on an argument
that reads well: `verification: passed` already asserts, through `numeric_verify`,
that every number in the answer agrees with the tool results -- so a JSONPath
literal beside it would be a second, weaker copy of the same claim.

Then the mutation test multiplied one seeded price by a hundred and **the case
stayed green**.

`renderings` admits x1, x100, x0.01, x1e-4, x1e-8 and both signs, and it has to: a
model writing 3.2% for a stored 0.032 is right, and Unit 9 established that the
permissive direction is the correct one for prose. The cost of that tolerance is
exactly this -- a world scaled by a hundred grounds every figure a recording
quotes. Which is Unit 29a's real defect, a denominator wrong by a factor of ten,
walking straight through the check that exists to catch invented numbers.

So `values` pins a tool result at a path, with Decimal equality and **no scale
tolerance whatsoever**, and it is mandatory wherever a case quotes money. The
figures are not typed from memory: `scripts/show_eval_world.py` seeds the world and
prints what its own tools return, which is what Block 08 section 3.2 means by a
golden value produced by calling the same deterministic service. The x100 test is
kept, and it asserts both halves -- the golden assertion catches the scaled world
and the prose assertion does not. If prose grounding ever starts catching it, that
test is the record of why the golden tier was added.

### The replay client was pricing every recording three times over

`RecordedTurn.from_json` read `text`, `stop_reason`, `tool_calls` and `usage`, and
dropped the per-turn `model` that the real clients write. `ReplayLLMClient`
defaulted to `claude-opus-5`. Every trace in this repository was written by
`gemini-3.5-flash`: $5/$25 per Mtok against $1.50/$9.00. Block 08 calls cost a
first-class assertion, and an assertion against a figure three times wrong is worse
than none. `from_trace` now takes the model out of the recording -- envelope first,
then the first turn that names one -- and **refuses** a recording that names none,
for the reason `PRICING` refuses an unknown model rather than guessing a price.

### The corpus is five runs, not sixty-one

61 `agent_run` rows carry a non-null `llm_trace`, which looked like a large corpus
and is not. Only **five** are at the current `toolset_version`; twenty-eight are at
6, which changed `get_risk_metrics`'s result *shape*, and a trace's `[tN:path]`
markers ground against today's shape, so a pre-7 recording is archaeology. And the
numbers in a harvested trace belong to the afternoon it ran: two of those five
report the same portfolio's herfindahl index as 0.16983727 and 0.16987977, minutes
apart, because both were recorded against live prices.

So a case takes its **shape** from a real run and its **figures** from the world.
The three that shipped are authored, and each says in its `why` which real run it
is shaped after.

### Built

- **`evals/` at the repo root**, which is the mirror of Unit 31's finding: the
  Dockerfile copies `app/` and five other paths, so a skill had to be *inside* it
  and an eval must not be. A third import-linter contract keeps the dependency
  one-way -- `evals` reads `app`, and `app` may not read `evals`, which
  `root_package = "app"` would never have noticed.
- **`evals/cases.py`** -- the format, and a loader that refuses rather than
  defaults. The rule worth naming: an unknown assertion key is refused, because a
  mistyped one is a case that asserts nothing and passes, and a green case with no
  defence behind it is worse than no case. `max_cost_usd` must be a quoted string;
  a YAML `0.08` is a float, and the money rule reaches a data file that way.
- **`evals/harness.py`** -- the world, the pinned clock, the turn, and `check`,
  which returns failures as **sentences** rather than raising. That shape is what
  lets a test *observe* a case failing instead of catching pytest's own machinery.
- **`tests/eval/`**, its own tier with its own `check_all.py` row. Hidden inside
  `pytest tests/contract`, an unreachable service reports one SKIP for the whole
  suite and the absence of the eval tier is invisible -- which is this project's
  absent-is-not-OK rule pointed at its own runner.
- **Three cases**: a quote whose timestamp carries no marker and which loads no
  skill; a fabricated total that fails twice and is withheld; and the ordinal
  off-by-one Unit 31 measured, repaired on the fourth turn.
- **Seven tests about the harness**, the first of which watches a case go red.

`model_turns` deserves its own line. `TurnResult` carries only the final verdict,
so a loop that answered once and a loop that answered, failed the check and
answered again are indistinguishable from outside -- and `ReplayExhaustedError`
fires on asking for *more* turns than were recorded, never on asking for fewer, so
an unused fourth turn is silent. Counting the turns the loop consumed is what makes
the repair round observable at all, and it is the assertion the ordinal case turns
on.

### Found and left

**`check_all.py` was blind to Redis, and CI still is.** Thirty-five contract tests
take a `redis_client` fixture that skips on a connection failure, and this runner
probed only Postgres -- so a run with Redis down printed PASS over a suite a third
of which had not executed. `redis_reachable` joins `postgres_reachable` and the
SKIP names which service is missing.

The same hole is still open one layer out, and it is **not fixed here**:
`.github/workflows/ci.yml`'s `contract` job declares a `postgres:17-alpine` service
and **no Redis at all**, and sets no `TEST_REDIS_URL`. Every one of those
thirty-five tests has been skipping in CI since that job was written, reported as a
green step -- in the file whose own header says "Block 08 is when this file becomes
the gate". It is left for the CI unit deliberately: adding the service activates
nine modules that have never run there, which is a discovery step and not a
green-to-green change, and folding it in would make this unit's review about two
unrelated things. It also means **the eval tier does not run in CI yet**, which is
the honest statement rather than a claim that mode A has landed in the gate.

**A fixture whose lifetime disagrees with the event loop's.** The world started
module-scoped, on the correct argument that every mode-A tool is a read and
`MemoryTurnStore` writes nowhere, so no case can mutate what the next one sees.
That argument was true and was not the binding constraint: `asyncio_mode = auto`
gives each test function its own loop, and two cases passed while the third failed
*inside a tool* with "Future attached to a different loop". Seeding is five
inserts. It is per case now, and `reset_script_cache()` is called either side of
the Redis fixture because `store.lastprice` memoises its Lua script per process --
which the contract fixture had already learned and this one learned again.

**`PRESETS["eval"].max_cost_usd` is still 0.05** while chat's moved to 0.08 for a
measured reason one unit ago, so the same turn is affordable under one trigger and
not the other. No case uses the `eval` trigger today, so nothing is wrong yet;
mode B is where it has to be settled.

**A partition bound that moves.** `migrations/versions/003_timeseries.py` builds
its span from `datetime.now(UTC)`, so a world pinned to an absolute instant
eventually lands in the DEFAULT partition. Harmless -- DEFAULT is the backstop and
the rollback means nothing accumulates -- and recorded because it is the one place
this frozen surface touches something that moves.

### Six things a review found in it, all fixed in the same unit

Worth listing because five of the six are the *same* shape, and it is the shape
this unit was built to guard against: a check that cannot fail.

**The new `check_all.py` row could report PASS over a tier in which every case
skipped.** `run` derives status from the exit code, `pytest` exits 0 when tests
skip, the eval fixtures skip rather than fail when a service is unreachable, and
the TCP probe cannot see an authentication failure or a database still
initialising. So a wrong password gave three skipped cases, a handful of passing
loader tests that need no services, exit 0, and a green row -- this script's
founding defect, in the row added to prevent it. And the comment beside it claimed
"the note carries the case count", which nothing implemented.
`run_counting_skips` reads the tally out of pytest's own summary; a skip is now
SKIP with the numbers, and the count travels on PASS too. Verified by pointing
`TEST_DATABASE_URL` at a wrong password: the row reads
`SKIP  10 passed, 9 skipped -- a skipped case did not pass`. The contract row was
tightened the same way, measured first: 437 passed and 0 skipped today, so
strictness costs nothing, and thirty-five of those tests skip when Redis is
missing.

**The model fix was one level shallower than the defect.** `from_trace` read the
first turn that named a model and never checked the rest agreed, while
`fallbacks` asserted in a docstring that "a recording has exactly one model in it,
by construction" with nothing enforcing that construction. The real client writes
a trace entry per round, so a run that fell down its fallback chain has rounds from
two models -- and every round would be priced against whichever answered first,
which is the same mispricing, arriving by the harvesting path the docstring
actively invites. Two models now raise, and `model=` is the escape hatch, because a
caller saying which one the case is about is a decision rather than a guess.

**`must_not_contain_pattern` was vacuous on a withheld answer.** `withheld` is
*defined* as verification failed and no text, so `re.search(pattern, "")` finds
nothing and the assertion holds. A case carrying only that assertion -- the natural
shape for the `out_of_scope` category, which has no cases yet -- would have gone
green on any unrelated verification failure. An assertion that cannot be evaluated
is now a failure, and the loader refuses `text: withheld` beside a pattern, since
that combination asks for the vacuum on purpose.

**Three fields escaped the loader** that validates every other closed set:
`trigger` was passed straight through to `preset_for`, where a typo dies as a
`KeyError`; `values[].equals` was checked as a string and parsed as a Decimal later,
so `equals: "13,000"` -- the natural mistake, since a rendered figure carries
separators -- raised from inside `check`; and the regex was never compiled. All
three now fail at load, where the message names the file, which is what the
loader's docstring already promised.

**Two tests matched substrings of English.** `assert "now" not in
json.dumps(input_schema)` is a rule about three letters rather than about a clock,
and two of these tools' descriptions already say "the last known price" -- so the
first property description written in that voice would have failed with "exposes a
clock to the model". It reads property names now. The x100 test's negative half
matched `"verification" in f` over `check`'s formatted sentences, which would go
quietly vacuous the first time somebody reworded one; it asserts the verifier's own
verdict instead.

**`discover()` globed `*.yaml` only**, so a case written `.yml` was never
discovered -- and the pinned count catches a case that vanished, never one that
never arrived. Anything in the task directory that is not a `.yaml` is refused by
name.

### Deliberately not built

- **Mode B** entirely: real model, repeated sampling, variance thresholds, and the
  `prompt_version x task_set_version` matrix.
- **The rubric judge and `numeric_verify` L4**, both of which need mode B's shape.
- **The remaining twenty-seven cases, and the design's 10/8/9/3 ratio.** A ratio
  argued before any case has run is a number nobody measured. The `hard` category
  in particular needs a world per case -- a split, a multi-currency portfolio, a
  partial sale -- and there is one world today.
- **The `get_news` prompt-injection case.** That tool does not exist; Unit 31
  refused `drawdown-diagnosis` for naming it. The row is deferred, not faked.
- **Block 05's should-trigger / should-not-trigger pair.** In mode A the trace
  already pins whether `load_skill` was called, so "should trigger" is vacuous;
  Block 05 section 7 files discoverability under mode B itself. What mode A does
  retire is the **mechanism**, which the quote case asserts from the other side: a
  simple question loads no skill.
- **The chat channel's directional check.** `directional_findings` runs only inside
  `verify_within`, so it reaches the report and alert channels and never chat --
  Unit 30c's deferral, whose stated blocker was needing a corpus. This tier is
  where that corpus goes, and the case is not written yet.
- **Regime 2 entirely**, and it is blocked on a decision rather than on work: the
  candidate model is GARCH, `arch` is a measured 221MB this project has refused
  twice, and `risk_model` has no loss function or backtest of any kind -- no QLIKE,
  no Diebold-Mariano, and its own docstring saying historical VaR is not a
  backtest. The clean answer is an eval-only dependency group that neither CI nor
  the image installs, exactly the shape `calendars` already has.
- **CI parity and the release pipeline**: the Redis service, the vitest,
  api-types-drift and message-catalogues steps `ci.yml` is missing, the daily
  provider liveness probe, `compose.yml` referencing published images, and the GHCR
  multi-arch workflow.

## Unit 31: the skills layer, a gate whose best check had never run, and a repair the budget could not afford

Block 05, tiers 1 and 2. The design asked for four skills and three-tier loading;
what landed is the loading, the tool, the gate made real, and **two** of the four
skills. The other two are refused for reasons in the code rather than in a
judgement, and both refusals are below.

### Built

- **`app/agent/skills/`** -- `load()`, `parse_frontmatter()`, `compute_version()`,
  a process-cached `catalogue()`, and `VERSION`. Under `app/` and not at the repo
  root, which is the first thing this unit got told by something other than an
  opinion: the Dockerfile copies `app/`, `migrations/`, `schemas/`, `fixtures/`
  and `alembic.ini`. A repo-root `skills/` passes every gate and every test on a
  developer machine and is absent from every container. `ARCHITECTURE.md` had
  said `app/agent/skills/` all along; both gates pointed at the root.
- **Two skills.** `number-citation` (`always`, 221 tokens) and
  `concentration-analysis` (`on_demand`, 880).
- **`load_skill`** -- `TOOLSET_VERSION` 6 to 7. Second tool that wraps no
  service, second exception to the result envelope, and its `body` is one string
  for a reason the tests assert in both directions.
- **The gate, for the first time.** Rewritten around the specification read
  directly, plus the whole-set `always` budget, plus ASCII, plus an identifier
  check that finally runs.
- **Segments [2] and [3]**, wired blanks since Block 04, now filled by the chat
  driver and by `try_agent_turn.py`; `agent_run.skillset_version` has its first
  writer.

### The specification, read directly, closed the design's one open question

Section 11 said the field constraints came from second-hand cross-referencing and
should be checked against the source before implementing. They were, and four
things changed.

Three `name` rules the gate did not have: **no leading or trailing hyphen**, **no
consecutive hyphens**, and **the name must equal the parent directory**. The old
`^[a-z0-9-]{1,64}$` admitted `-pdf`, `pdf--processing`, and a skill whose
frontmatter and directory disagreed.

Two rules the design presented as spec rules are **platform** rules: the reserved
words `anthropic` and `claude`, and no XML tags in `name` or `description`. Both
are kept and both are now labelled, because being loadable by Claude Code is the
entire reason for adopting somebody else's file format -- but a gate enforcing a
rule it attributes to the wrong authority cannot be argued with later.

And `x-loading` became **`metadata.loading`**. The spec enumerates the top-level
fields it defines and gives `metadata` -- "a map from string keys to string
values" -- for client-specific properties. Unknown top-level keys are ignored by a
compliant runtime, so nothing would have broken; a strict validator rejects them,
and portability is why the format was adopted at all. This overturns a settled
decision in section 2 and section 10, and the entry stays with the reason
attached rather than being deleted.

### The gate's best check had never run

`scripts/check_skills.py` line 59 was `from app.agent.tools import TOOL_NAMES`
inside a `try` with a bare `except Exception: return None`.
`app/agent/tools/__init__.py` has never exported that name. So the gate printed
"(toolset registry absent, tool-name check skipped)" -- a true sentence before
Block 03 and a false one after it -- and the rule that keeps a skill from naming
a renamed tool had never executed once. `ARCHITECTURE.md` section 8 asserted the
opposite in prose: "CI catches skill references automatically."

The vocabulary is now `TOOL_NAMES` (a written tuple, pinned by a test against
`default_registry`, because a gate that needs a database is a gate that gets
skipped where it matters) and `RESULT_FIELDS` (derived recursively from the
tool-result TypedDicts, plus `PORTFOLIO_METRICS` and `METRIC_UNAVAILABLE_KINDS`,
whose members travel as values rather than keys -- `hhi` is not a field of
anything). The bare `except` is gone: an import failure fails the gate, because
"I could not tell" and "there is nothing to check" are the same distinction this
project applies to everything else.

The asymmetry that makes it worth having, and the case that proves the
vocabulary had to be wire-derived: `fallback_from` is a real attribute of
`risk_model.VolEstimate` and reaches no tool result. A skill naming it would send
the model looking for a field that does not exist, and only a check built from
the TypedDicts catches that. A test asserts `converged` is in the vocabulary and
`fallback_from` is not.

### `number-citation` could not be the skill the design described

Section 5 specified it as the annotation grammar, the `calc` operator list, and
when annotation may be skipped. Measured with the gate's own estimator, that
content -- which is the system prompt's `# Numbers` section -- is **402 tokens**
against an `ALWAYS_TOKEN_LIMIT` of 300. And moving it would have cost something
the limit does not measure: `prompts.py` builds the operator list from
`CALC_OPERATORS`, so prompt and evaluator cannot drift by construction, and a
static SKILL.md replaces that guarantee with a test. Shipping it alongside the
prompt would also put one rule in the cached prefix twice, which is the
overconstraining failure section 4 of the design is itself about.

What shipped is the half nothing else says: the digits that are **not**
quantities -- dates, timestamps, clock times, bare years, horizons like `1-day`
and `past 3 months`, ranks like `top 5`. Its enforcing counterpart is
`numeric_verify.mask_non_financial` and `_NON_FINANCIAL`, which is what makes it
a rule rather than a wish, and the reason it is the right half is in this
project's own record: every answer ever withheld here was **correct** and was
refused for a marker written on a non-quantity.

The design's own drift, found while writing it: section 6 says `calc` has seven
operators. `CALC_OPERATORS` has **eight** -- `add div max min mul pct sub sum`.
A skill written from the design would have taught the model a list missing one.

### Two of the four skills are refused, and neither refusal is a judgement

**`drawdown-diagnosis` cannot exist yet.** It names `get_instrument_history` (its
step 3, which the design itself calls the skill's real value: an ex-dividend
false drop needs both `adjust_kind` series) and `get_news` (step 5). Neither tool
exists, and the gate's own rule is that every tool a skill names must. Written
from the design's text it would be refused by the gate the same unit turned on.
It also sits in a circular wait: `ARCHITECTURE.md` says drawdown has no consumer
"until the `drawdown-diagnosis` skill".

**`portfolio-review` needs `report@3`.** Its framework is currently written
**inline** in `REPORT_SYSTEM_PROMPT`, and `prompts.py` says so in a comment
explaining why `skillset_version` is NULL on every `report_narrative` row.
Landing the skill is a prompt-version bump plus a deletion plus section 3's
deterministic injection for the report path -- a unit, not a file. Its step 2 also
wants excess return over a benchmark, which `risk_model` refuses unconditionally
as `no_benchmark`.

So the **report path of section 3's hybrid routing is not built**: chat is
model-driven and works, and there is nothing for the deterministic path to inject
yet. `report_narrative.skillset_version` stays NULL, which was already a recorded
absence rather than a missing input.

### `chat@3` was deliberately not bumped

Filling segments [2] and [3] changes the assembled system prompt, and section 8's
row asks for a `prompt_version` bump beside a `skillset_version` one. It did not
happen here, on purpose: `CHAT_SYSTEM_PROMPT` is byte-identical, and the four
version numbers move independently precisely so a result can be attributed to
what changed. A bump would claim a prompt edit that did not occur, which breaks
attribution in the other direction. The reason is written into `chat.py` beside
the fields.

### What only running it could find

Three live turns, real model, no hand-built fixtures.

**A model does not count `load_skill` in the tool ordinals.** Routing was
immediately right -- the question "am I too concentrated, and is my
diversification working" produced `load_skill`, then `get_positions`, then
`get_risk_metrics` -- and then every citation was one low: `t1:` for what was at
`t2:`, `t2:` for what was at `t3:`. Every **value** was correct; the verifier's
own message is "the value you wrote is at t3:<the same path>". Adding a sentence
to the tool description -- "this call counts in the numbering; if it is your first
call, the next tool returns t2" -- did not change it. Second run, same direction.

**And the repair for it was unaffordable.** Both runs also ended
`budget_exceeded`: $0.0518 and $0.0567 against chat's `max_cost_usd` of 0.05. The
same number feeds `can_afford_round_trip`, so the one correction retry the design
grants was refused at exactly the moment it was the answer -- and the two failures
arrived together looking like one problem. This is Unit 6c's finding one layer
out: there, the retry was charged against `max_tool_calls` and reported a tuning
problem where a verification failure had happened; here, a cost ceiling made the
recovery path unreachable and made a recoverable failure look structural.

The ceiling is 0.08, measured rather than chosen, and the third turn **completed
and verified**: correct ordinals, and `[calc:div(1, t3:metrics.1.value)]` for the
effective position count -- which is the skill's own instruction that a reciprocal
is a derived figure carrying its own marker. 11 numbers, $0.0688, 8107 cached
prefix tokens, three tool calls plus the repair.

**A fourth turn, through the product surface, got the ordinals right first time.**
`POST /v1/chat` with the same question, on a rebuilt image: `load_skill`,
`get_positions`, `get_risk_metrics`, verification passed, three tool calls and no
repair, $0.0454 -- under even the old ceiling. So the off-by-one is **variance
rather than a constant**: two of the four observed turns mis-numbered on the first
attempt. That matters for how it is described. It is not "every skill turn pays an
extra round trip"; it is "a skill turn sometimes needs the repair, and before this
unit it could not have one".

The structural alternative was considered and is not built:
`result_ref` on every tool result, the way a compaction placeholder already
carries one, so the model never counts. It changes the envelope of every tool,
which is a `toolset_version` bump and a full prefix invalidation, and it belongs
to whichever unit decides that recurring round trip is worth removing.

**The negative case holds too.** "What is BTCUSDT trading at right now?" called
`get_quote` alone, no `load_skill`, $0.0103, verified -- and wrote the timestamp
with **no marker**, which is the `always` skill's entire content confirmed from
the other side. The API turn also refused a dimension the way the skill tells it
to: "our data does not include sector, industry, or country classifications, so we
cannot separate your concentration along those dimensions."

**And the packaging worry was checked rather than reasoned about.** Making a
missing skills directory a hard startup error means a packaging miss takes chat
down rather than quietly emptying the index, so it had to be verified in the
image. `.dockerignore` contains `*.md`, which looks like it would strip every
SKILL.md out of the build context. It does not: Docker matches ignore patterns
with `filepath.Match` semantics, where `*` does not cross a `/`, so `*.md` only
excludes the markdown at the context root -- which is what it is there for. Two
builds settle it: the image with the pattern untouched contains both SKILL.md
files, and `skills.load()` inside it returns `1+2085a769`, byte-identical to the
version computed on a CRLF checkout outside. A negation line was added, its
comment asserted a failure that does not happen, and it was reverted. The
newline-normalised hash is now measured across that boundary rather than argued
for.

### Deliberately not built

- **Tier 3, `references/`.** The design refuses it for v1: these skills are small
  and a reference file would be speculative abstraction.
- **`portfolio-review` and `drawdown-diagnosis`**, each for the reason above.
- **Deterministic injection for the report and eval paths.** Nothing to inject
  until `portfolio-review` exists.
- **The design's two eval cases per `on_demand` skill** (should-trigger and
  should-not-trigger) and the discoverability test. There is no eval harness --
  that is Block 08 -- and a case file with no runner is a claim nothing checks.
  The two live turns above are that pair run by hand, once.
- **Description-overlap conflict detection.** Two skills cannot overlap.
- **`result_ref` on every tool result**, discussed above.

## Unit 30d-2: the card, and three sentences only rendering it could find

Block 07 section 3.3's surface half. 30d-1 built the write path and left two slots
reserved and empty; this fills them. `docs/blocks-frontend/page-reports.md` had no
description of the card at all, so the spec was written first, which is the rule
`CLAUDE.md` states and the second time this block has needed it.

**Built.** `frontend/lib/proposals-view.ts` -- every decision the card makes, shared
because there are two consumers from the first commit. `ProposalCard`, rendered at the
top of `/settings` and at the end of a report, from one component. A server action,
`decideProposalAction`. Seventeen message keys in both catalogues. The printable view
deliberately does not carry it.

### Two controls where the design draws three

Section 3.3's card has `[remember it] [no] [later]`, and 30d-1 settled that "later"
writes nothing: the card reshows and `expire_stale_proposals` is the release valve. A
third button would therefore be a control whose activation does nothing, which
`ARCHITECTURE.md` section 8 says outright cannot be told from a broken one. So the
third answer is a sentence under the other two -- *nothing is stored until you answer;
leave it and you will be asked again* -- which says the same thing and does not lie
about being pressable. Recorded in Block 07 section 4 with the original line kept.

Neither button is `primary`. The brief allows one per view and `/settings` can hold a
card per `pref_key`; and on a card asking somebody to confirm what a model believes it
heard, the emphatic variant is arguing for one of the answers.

### The return path is rebuilt, never posted

The card is on two pages, so the action has to know where to send the reader back. It
takes a surface token and a report id and **constructs** the path. A redirect target
read out of a form field is an open redirect, and "our own component only posts two
values" is not a property of what arrives at a server action.

### Found by rendering it, three times

- **"Add Defense, tobacco, coal to your exclusions."** `value` on the wire is the
  **merged** list -- correct, and the wrong thing to print after the word "add" when
  two of the three are already stored. `addedItems` diffs it against `current_value`,
  case-insensitively because `normalise` deduplicates that way and keeps the first
  spelling. Every value on the wire was right; the sentence was not.
- **"Set your horizon to short_term."** A closed vocabulary is stored as a token and
  read as a label, and the card had no way to know it was looking at one. `kind` and
  `choices` now travel on `ProposalOut` exactly as they do on `PreferenceOut`, under
  that field's own argument: the vocabulary is one decision and a second copy in the
  frontend is a second place to change it.
- **The answer to a decision had nowhere to render.** Both buttons resolve the
  proposal, so the next render has one fewer card -- and the sentence saying what
  happened lived *on* that card. Accepting at least moved a provenance line one card
  down; declining changed nothing a reader could see at all. `orphanOutcome` puts it
  where the card was. "Did that work" is not a question somebody should answer by
  inspecting a tier line.

  And then the fix had a hole of its own, found by typing a URL:
  `?decided=999999&outcome=accepted` rendered *"Saved. The assistant may now describe it
  as yours."* -- a confirmation of something that never happened, reachable by a link,
  because the outcome travels in the query string and nothing had to exist for it to
  render. The decision carries the `key` it was about now, and the sentence renders only
  when that key is one the page has just read. That is the bound `savedFrom` already had
  and leaves the same residue: a hand-edited URL naming a real key still produces a
  sentence. `not_found` is exempt and carries no key, because there was no row -- and
  its sentence is true of a made-up id as well as a real one.

### Found by running it: a model wrote the grammar its own way

`risk_tolerance=conservative` -- one bare word, no quotes -- and 30d-1's parser
refused it, logged `unparseable` and lost the preference silently. The prompt's example
is quoted and the model dropped the quotes for a single token, which is what a person
would do too.

The operand's quotes are optional now. The line the fix draws is worth keeping: quoting
a single token carries no meaning this parser acts on, so refusing over it spends a
preference on punctuation -- while the **quote** stays strictly delimited, because it
holds spaces and its delimiters are the only thing that says where it ends. Strictness
belongs on the things that carry meaning: the key, the operator, the strength, and
whether the quote is really the user's.

### Found by the gate, twice: contract tests that assumed nobody had used the system

`test_the_read_carries_a_pending_proposal` asserted the demo user's whole proposal list
equalled the one it had just created, and went red the moment live verification left a
real one standing. These tests share `DEMO_USER` because the endpoints hard-code it --
the file says so -- and the isolation is temporal. They scope to their own id now.

Then the same shape one test over, and this one was three units old.
`test_rendering_a_card_is_what_records_it_as_seen` assumed the demo user *had* a
`source='default'` row to look at, and by the end of this unit five real writes had
moved every key off it: the assertion compared `set()` against `{default_unseen}`. It
builds its own default now -- supersede the active row, insert one, let `restored` put
it back. A test on a shared user has to construct the state it asserts, and the fixture
that made that affordable was written in 30b for a different reason.

### Verified live, on both surfaces

A real turn wrote each proposal; nothing here was inserted by hand.

- `/settings` renders the card above the five, and rendering it wrote `seen_at`;
- the report page renders it **after** the withheld-figures block (byte offsets, not
  belief) and `/reports/[id]/print` does not carry it at all;
- posting the accept form landed `303 -> /settings?decided=3551&outcome=accepted`, and
  `exclusions` became `["Defense", "tobacco", "coal"]` at `chat_stated` with the form
  row superseded;
- accepting a card that a form write had overtaken answered `stale`, left the card
  standing, and rendered its sentence exactly **once** -- on the card, not also as an
  orphan line, which is the branch `orphanOutcome` returns null for;
- posting the decline form from the **report** surface landed
  `303 -> /reports/920?decided=3552&outcome=declined`, and the sentence rendered inside
  `<main>` at the end of that report;
- `measure_layout.py` at 375 / 768 / 1024 / 1440 in both locales: no overlapping text
  and no unreachable overflow on either page.

**Left in the demo data:** one pending `risk_tolerance` proposal, written by a real
turn and deliberately not answered, so the card is on `/settings` for whoever reviews
this. `horizon` is `rejected` and in its thirty-day cooldown, which is what a declined
card is supposed to leave behind.

### Found and left

**The report page now needs a second upstream read, and its failure is silent.**
`readPreferences` failing lands as `proposals = []`, so a reader whose preference API is
down sees a report with no card and no statement that a question is waiting. That is the
right direction -- a report renders without the card and is still a report -- and it is
also this project's own missing-rendered-as-absent shape, one surface further out. The
honest fix is a line saying the question could not be read, and it is not built because
the same argument would owe one to `markSeen`, whose failure this frontend has swallowed
deliberately since 30b.

**And a hover could have spent a first viewing.** Rendering a report now writes
`seen_at` on any card it draws, which is 30b's `/settings` finding one route over -- and
worse there, because on a proposal that timestamp starts the clock that expires it. The
archive's row links carry `prefetch: false`. Measured before and after, exactly as 30b
did: a prefetch request answers 307 and never runs the page, so nothing was wrong, and
the prop is what makes that a property of this build rather than of Next's current
behaviour. Excluding the card from the printable view protects the print link from the
same thing, which is a third reason for that decision.

**A transport failure whose write landed says nothing.** The card is gone, the redirect
carries no `key`, and `orphanOutcome` drops `unreachable` -- so a reader whose decision
succeeded on a request that never came back sees no sentence at all. Its copy would be
wrong in that case anyway ("nothing was changed"), which is why it is recorded rather
than patched.

### Deliberately not built

- **An unread badge.** `page-settings.md` reserves one beside the nav entry. It needs a
  count in the shell, which means every page reading `/v1/preferences` -- a request on
  five pages to render a digit that is almost always zero.
- **A card in the report mail.** Section 3.3a rules out buttons in email and allows one
  line saying something is waiting. `mail_payload` would have to read a table it has no
  reason to know about, and the line is worth less than the coupling.
- **A history view.** `superseded_by_id` has had a writer since 30b and now has three,
  and still no reader.

## Unit 30d-1: the preference a model proposes, and a marker the checks could not see

Block 07 sections 3.2 to 3.4, write half. 30a built the five tiers, 30b the form and
the page, 30c let a preference shape a report -- and nothing could produce a row with
`status='proposed'`, because nothing parsed the `[pref:...]` annotation the design has
the model emit. Both surfaces reserve a slot for the card and render nothing in it.

Split from 30d-2 (the two card surfaces) on one argument: 30b deferred the cards
because "creating them before the resolver exists is creating garbage", and the
resolver is the decision endpoint plus the expiry job, both of which are here.

**No migration.** Migration 007 already has `status`, `inference_strength`,
`evidence_message_id`, `evidence_quote`, `activated_at`, `rejected_at`,
`superseded_by_id` and both partial unique indexes. The table was designed for this
and waited three units for it.

**Built.** `domain/pref_annotation` owns the marker's body grammar and seven refusal
tokens; `numeric_verify` gains `pref` as a fourth marker kind; `chat@3` teaches it;
`store/preferences` gains five statements and three closed outcome sets;
`POST /v1/preferences/{id}/seen` and `/{id}/decision` are the first id-addressed
routes on this resource; `GET /v1/preferences` carries `proposals`; and
`expire_stale_proposals` runs daily.

### The marker had to go into the verifier's own grammar

`_ANNOTATION_RE` matched `t1:`, `calc:` and `est`. A `[pref:...]` marker therefore
survived `split_annotations` entirely, and three things followed from that, none of
them visible without looking:

- `services/chat.display_text` strips through the same function, so the marker would
  have been **printed to the reader**;
- `extract_numbers` ran on text that still contained it, so digits inside the user's
  own quoted sentence became the model's claims -- *"I never want more than 20 percent
  in tech"* produces a `20` checked against the tool transcript and reported as
  fabricated. A correct answer, withheld, for a number the model was quoting;
- and `verify_within`'s "any annotation" refusal never fired on it, because that
  branch reads parsed annotations rather than unknown bracketed tokens.

So the vocabulary of markers is owned in one place, and `pref` is in it. It is
excluded from `_attach` -- a preference is not a number's provenance, and binding it
would count that number as annotated, which is the input to L2 and L3. It is
deliberately **not** excluded from `verify_within`: on the report and alert channels
every marker is forbidden, and a `[pref:]` arriving there is a real failure.

### The quote is the enforcing counterpart, and it is L1's shape

`prompts.py` requires every prompt rule to have code behind it. For this one the code
is `store/conversations.user_message_quoting`: the quote must appear **verbatim inside
a `user` message of that conversation**, or the whole marker is dropped. A sentence
the user never wrote is a fabricated quote, and a card built on one asks somebody to
confirm words that were put in their mouth.

It is also where `evidence_message_id` comes from, which `evidence_required` makes
mandatory for a chat-sourced row -- so the grounding is not a check bolted beside the
insert, it is what makes the insert possible at all. `role = 'user'` is the other
half: quoting its own summary back would let a turn manufacture its own evidence.

### `no_change` is `unchanged` one channel over, and it is the loop-breaker

A proposal whose merged value is what is already active writes nothing. Without it the
card asks a reader to confirm something already true, and accepting would append a
change of mind that did not happen -- 30b's argument for `unchanged`, unchanged.

Two things make it more than tidiness. Accepting a proposal sets no `rejected_at`, so
the cooldown never arms for one: this branch is the only thing stopping a model that
keeps hearing the same sentence from proposing it on every turn, for ever. And the
comparison has 30c's exception built in -- a `default` row holding the same value is
**not** the same claim, because adopting it moves the preference from a fallback the
assistant may not cite to one it may. Comparing values alone would have made agreement
with a default inexpressible on this channel too.

### Three buttons, two writes

`[later]` posts nothing. The card reshows on the next render and the expiry job is the
release valve, which is the only reading consistent with section 3.3 conditioning
expiry on `seen_at`. A "later" that wrote a row would need a fifth status; one that
hid the card would silently turn a deferral into a decline.

### The expiry job has a branch section 3.3 does not

Section 3.3 expires a proposal **seen** and left unjudged for thirty days. But
`UNIQUE ... WHERE status='proposed'` holds the key whether or not anybody ever
rendered the card, and a proposal with `seen_at IS NULL` has no clock at all -- so a
reader who never opens `/settings` and never reads a report is never asked about that
key again. That is the exact failure section 3.3 was written to prevent, reached
through the other door. Ninety days on `created_at` closes it, and the override is
recorded in Block 07 section 4 with the original line kept.

### An id here, a key two routes up, on one table

`api/v1/preferences.py` had already decided this resource's identity and given a
reason: a preference is addressed by its `pref_key` because the table is append-only,
so the id a page rendered is what the write invalidates. A **proposal** is the
opposite: section 3.3 puts the same card at the end of a report, a report may be read
weeks later, and by then the key may carry a different proposal. It is the second
resource in this API addressed by a caller-supplied surrogate id, after the report
archive, and the scope lives in the statement rather than in the route.

### Found by running it

- **`created_at` cannot order two rows in one transaction.** `stale` -- refusing to
  accept a proposal that a later form write has overtaken -- was written as a
  `created_at` comparison, and a contract test failed with `accepted`. `now()` in
  Postgres is the *transaction* clock, so both rows carried the same timestamp. It
  reads off `id` now; `bigserial` orders the two writes whatever clock they share.
  The test that caught it is the ordinary shape of a contract test, which is why the
  defect could not have survived to production -- and equally why it would have
  survived a code review.
- **A teardown met the `superseded_by_id` edge.** Accepting points the old row at the
  new one, so deleting the new one is a foreign key violation. `restored` already knew
  that and the new fixture had to learn it: pointer first, row second.
- **The first prompt wording did not work on a real model.** `chat@3`'s first draft
  described the marker accurately and Gemini answered *"I have noted your goal to
  retire when you reach sixty"* -- in prose, with no marker, which is the one wrong
  answer available. The rewrite leads with the mechanism instead of the syntax: **you
  remember nothing between conversations, and writing the marker is the only thing
  that keeps it**; a sentence saying you noted it keeps nothing. The worked example
  also grew a line of answer above the marker, so the shape being copied is an answer
  *with* a marker rather than a marker alone. That is what live verification is for
  here: replay proves the parser and says nothing about whether the annotation is ever
  emitted.

### Verified live, end to end

A real Gemini turn under `chat@3` emitted
`[pref:goals="Retire at 60 and live off portfolio" | strength=stated | quote="..."]`,
the quote verbatim from the user's own message. Then, in order:

- the reader saw the answer with the marker removed, and `message.content` kept it;
- a fresh thread asked *"what do you know about my goals"* and answered **"your
  profile currently has no specific investment goals set"** -- the proposal reached no
  prompt, which is `active_for`'s `WHERE` clause doing its job on a row a model wrote
  rather than on one a test inserted;
- `POST /{id}/seen` answered `marked` and then `already_seen`, with `seen_at` not
  moving;
- `POST /{id}/decision` with `accept: true` returned tier `chat_stated`,
  `attributable: true`, and the default row superseded and pointing at it; a second
  decision answered `already_decided`;
- and a fourth thread answered **"I know that your goal is to retire at age sixty...
  You told me this yourself in a past conversation."**

`expire_stale_proposals` ran on the real worker at its daily bucket, `expired: 0`, 5ms.

**Left in the demo data:** `goals` is now the only `source='chat'` row in the system,
active at `chat_stated`. Deliberately, the way 30b left `exclusions`: 30d-2 renders a
provenance line, and until now no row in this database had ever been in that tier.

### Deliberately not built

- **The two card surfaces.** `/settings`'s top slot and the report footer, plus the
  `page-reports.md` amendment the second one needs -- that spec does not describe a
  card today. Unit 30d-2.
- **A `proposed` row left standing for it.** 30d-2 will want one to render and can
  make its own; leaving an unresolved proposal here would have left a key locked for
  ninety days in exchange for nothing.
- **The chat channel's directional check.** Still 30c's deferral, still blocked on
  needing a narrower phrase set and its own corpus. This unit adds preference writes,
  not directional prose.
- **The Regime 3 case for a fabricated quote.** It is a unit test and a contract test
  until Block 08 exists, like every other adversarial case in this project.

### Found and left

- **The per-conversation cap is inert.** `api/v1/chat.py` opens a thread per request
  and hard-codes `seq=2`, so one conversation is one turn and the proposed-unique index
  already covers what section 3.2's second cap describes. It is implemented because it
  is correct the day multi-turn lands, and its contract test has to hand-build two
  messages in one conversation -- a shape production never produces. Today's real
  limiters are the cooldown and the index.
- **A verification failure can cost a preference, on two paths and not one.** The
  documented one is intended: a withheld answer proposes nothing, and a turn during
  live verification hit exactly that -- an L3 misattribution withheld the prose, and
  whatever marker it carried went with it. Prose nobody saw is not evidence anybody
  agreed to anything.

  The second was found by reading the loop rather than by running it, and it is the
  one worth remembering. `propose_from_answer` reads `result.text`, which is the
  **final** attempt, and the correction retry's message is *"Correct it using only
  values present in the tool results above"* -- it says nothing about the marker. So a
  model that emits one on attempt 1, is corrected over an unrelated figure, and
  re-answers without it loses the preference on an answer that **was** published. No
  code change here: carrying markers forward from a rejected attempt means writing a
  preference out of prose the checks refused, which is the worse of the two. Either
  way the user is told nothing, and that is the real gap -- a proposal that was
  attempted and dropped has no representation at all, which is this project's own
  missing-is-not-zero rule pointed at itself.

## Unit 30c: a preference that shapes a report, and the sentence a report cannot say

Block 07 section 3.5, on its criterion: a preference a *code* path can consume
affects `facts`, one only language can consume affects the prompt. Section 5's
`report_focus` field list, left open at `docs/blocks/07:557`, is decided here.

**Built.** Facts **1.2.0** carries `preferences` -- `to_snapshot`'s output plus
`focus_applied` -- as a `NotRequired` section, so every document already in the
archive still answers 200. `build_facts` reads `active_for` itself, and two weekly
gates became focus-sensitive: `var95_1d` (focus `risk`) and the attribution trim
(focus `performance`). `report_narrative` builds system segment [5] from that frozen
block. `report@2` adds two rules and no third. `/reports` renders one line above the
prose, shared with the printout.

**Three decisions worth keeping.**

- **Only an attributable tier changes anything.** `DEFAULTS["report_focus"]` is
  `"risk"`, so admitting a default would have made every weekly report risk-focused
  on behalf of readers who never chose -- silently overturning section 2.2 point 5.
- **A preference reopens a judgement, never a data absence.** `var95_1d` was
  withheld from a weekly because it is noisy over a week; `metric_not_computed` and
  a metric's own refusal are untouched.
- **The narrative reads the frozen block, not the table.** `delivered_narrative_id`
  is the A/B control, so regeneration must change the prompt and nothing else.
  A live read would also let facts and prose disagree about the focus, since the
  freeze and the job are minutes apart.

**`render_facts` prints none of it, and that is the decision.** That string is the
model's input, `verify_within`'s whitelist and the mail body at once, so the block
would put a reader's goals in their inbox and whitelist any figure inside them. The
cost is accepted and tested: a number in free-text `goals` is not grounded, so a
summary quoting it is withheld whole.

**Found by writing the adversarial case.** Section 3.5 names one sentence as the
trap -- "consider selling" -- and the boundary did not catch it: a word boundary
after the bare verb `sell` never lands inside *selling*. Ten multiword phrases now,
tested both ways: the recommend form refused, "the exclusion list names defence, and
RTX is in that category" allowed. `directional_findings` also took a `channel`, since
a report failing it was told a *notification* states no direction -- the third
instance after `source_name` and `repair_instruction`.

**Found by running it.**

- **A reader could not agree with the default.** `set_from_form` compared values
  only, so choosing "risk" -- the stored default -- returned `unchanged`, wrote no
  row, and left the tier a fallback. The one inexpressible preference was assent, and
  it made section 3.5 unreachable for the value most readers would pick. `unchanged`
  now means the same value **from the same channel**.
- **`scripts/backfill_reports.py` could not run on Windows.** No
  `WindowsSelectorEventLoopPolicy` where four sibling scripts have one, so it died as
  a 30-second `PoolTimeout` naming psycopg. It is one of two `build_facts` callers.
- **`tests/contract/test_reports.py`'s teardown gained a fourth foreign-key edge**,
  because `build_facts` now reads `user_preference`. Unit 30a's e2e defect, one file
  over.

**Verified live.** A real Gemini turn published under `report@2` with
`exclusions: ["Defense", "tobacco"] (set by the user in settings)` in segment [5] and
neither that nor `report_focus` anywhere in the figures table. A 1.0.0 report answers
200 with the key genuinely absent; the 1.2.0 one renders in both locales at four
widths with no overlap. The demo user's `report_focus` is left at `form`/`risk`, and
two weekly reports written out of band are left in the archive.

**Deliberately not built.**

- **`allocation` changes no facts field.** `hhi` and `top1_weight` are on every
  report already, and an allocation-only field would be a field with no producer.
- **The chat channel's directional check.** Still one call site, inside
  `verify_within`. The set holds bare `buy`, which would refuse a correct answer to
  "what did I buy in July?", so it needs a narrower set and its own corpus.
- **The Regime 3 case section 3.5 asks for.** Block 08 is unbuilt; the adversarial
  cases live as unit tests until it exists.
- **The proposal path.** Sections 3.2 to 3.4, and Unit 30d.

**Left unfixed.** The attribution gate is unobservable on demo data -- nine
contributors, and `_trim_weekly` only bites above ten. And
`docs/blocks-frontend/page-reports.md` does not describe the focus line; `docs/` has
no gate, so nothing will catch that but a reader.

## Unit 30b: the surface two prompt tiers had no producer for, and a page spec that did not exist

Block 07 section 3's second gate: `/settings`, and the three endpoints under it.
30a built the tiers, the defaults and the frozen snapshot and left the table with
**no way for a person to write to it at all**. This closes that, and with it the
sixth page of `docs/blocks/06-frontend.md`'s list.

No migration. `set_from_form` writes rows migration 007 already described.

### The spec had to be written before the page

`CLAUDE.md` says the design authority is `FRONTEND_BRIEF.md` and then the page specs
beside it, and that a change contradicting the brief changes the brief first. There
was no `page-settings.md`, and grep finds no occurrence of the word "settings"
anywhere in the brief.

That is a **gap rather than a contradiction**, and the two lists it falls between are
both real: the brief's section 7 shell names six surfaces and `/settings` is not one
of them, while `docs/blocks/06-frontend.md:154` names six pages and it is. So
`page-settings.md` is written subordinate to the brief's principles rather than
against it, and it says so in its first paragraph.

`docs/blocks/06-frontend.md:157` is the line that makes this page non-optional, and
it gives the reason this unit is really about: `seen_at` needs a real viewing to
drive it.

### Two of five prompt tiers had no producer

Block 02 section 8 renders a stored preference five ways, and the split that matters
is between a default nobody has ever met and a default somebody has seen and left
alone. Before this unit the second was **unreachable** -- `mark_seen` existed, was
tested, and had no caller, because what sets it is a card being rendered.

`POST /v1/preferences/seen` is that caller, and the ordering is the design:

- the page reads, renders **from that read**, and marks afterwards;
- so a first visit shows all five as `default_unseen`, and a reload shows
  `default_seen`.

Marking first would be tidier and would be wrong twice. It would make the page assert
a tier that no turn in this system's history had ever had -- and it would make the
forbidden tier unobservable on the one surface whose whole job is to display it.

Verified on the running stack rather than argued: `seen_at` cleared, first load
carries the fallback sentence on all five cards and zero seen sentences, second load
the exact reverse.

### The write is append-only, and `unchanged` is why

`store/preferences.set_from_form` is four statements -- lock, supersede, insert, point
back -- in the caller's transaction. The partial unique index `WHERE status='active'`
permits one active row per key, so the old row must leave that predicate before the
new one enters it; `superseded_by_id` needs an id that does not exist until the
insert.

`unchanged` is a first-class outcome rather than a flavour of `updated`, and it is
the one decision here that is not obvious. Block 02 justifies append-only with a
question a user can ask -- how did my risk tolerance move over six months -- and a
no-op save that appended an identical row would answer it with changes of mind that
did not happen, caused by the reader who pressed the button.

Which is why `normalise` is in `domain/` rather than in the route: the comparison is
only meaningful if both sides went through it. A form submitting `"  Defense  "` and
one submitting `"Defense"` are one preference, and a store that could not tell would
record a change.

### A third answer to "what is this resource's identity"

`PUT /v1/preferences/{key}`. The project has now decided this three times and given
three different answers, each forced by the data:

- an **alert** by its natural key, because resolving a rule key requires a user id, so
  the scope is in the statement or the statement does not run;
- a **report** by a surrogate id, because its natural key is three path segments and
  `store/report.fetch` puts the scope back in the `WHERE`;
- a **preference** by its `pref_key`, because the table is append-only: writing
  `risk_tolerance` inserts a new row and supersedes the old, so the id of the row a
  page rendered is precisely what the write invalidates.

Block 07 section 3.3's `POST /v1/preferences/{id}/seen` is **not** built, and the
distinction is kept rather than dropped: an id is right for a *proposal* card, because
a report read three weeks later may render a proposal that has since been resolved and
replaced on the same key. An active settings row has no such ambiguity.

### Found while writing it: a transport failure reading as an unrecognised answer

`savePreference` writes `?outcome=unreachable` when the API never answered, and the
obvious implementation -- copy `ackOutcomeKey` -- renders that as "the save returned
an outcome this build does not recognise". Which sends a reader to look at the
backend, when what happened is that the backend said nothing.

So `outcomeKey` gives `unreachable` its own branch and its own sentence. `UNREACHABLE`
is exported so the action and the renderer spell it the same way, and it is
deliberately **not** a member of `WRITE_OUTCOMES`: that tuple mirrors what the API can
report, and this is the case where it reported nothing.

The same class of duplication caught one more thing, in review rather than in a gate:
the two length bounds were hard-coded in the form as `64` and `500`. They travel on
the response now, beside `kind` and `choices`, under the argument the response already
made for the vocabulary -- raising `MAX_GOALS_LENGTH` with a literal in the component
means a textarea that silently truncates at the old figure and says nothing.

### Verified against the running stack

Live, through the API and the page, and then through a model:

- the trim-and-deduplicate rule: `["  Defense ", "tobacco", "defense"]` stored as
  `["Defense", "tobacco"]`, and resubmitting `["Defense", "tobacco"]` answered
  `unchanged` with no row written;
- `"reckless"` answered `invalid_value` with the table untouched;
- and then one chat turn -- *"What do you actually know about my investment
  preferences, and which of them did I tell you myself?"* -- answered:

  > **Exclusions:** You have explicitly set an exclusion for "Defense" and "tobacco"
  > in your settings. This is a preference you configured yourself.
  > **Risk Tolerance:** Set to moderate (this is a default setting that you have seen
  > and left unchanged).
  > ... the only preference you have directly configured yourself is the exclusion
  > list.

  Four tiers of the five in one answer, each described as what it is. $0.0078.

### Found and left

- **`/alerts` renders a transport failure as an unrecognised outcome.**
  `ackOutcomeKey` has no branch for the `"unreachable"` token `acknowledgeAlert`
  writes, so it falls through to `alerts.ack.unknown` -- "the acknowledgement returned
  an outcome this build does not recognise". The same defect this unit avoided one
  page over. It is one branch and two message keys, and it is left because it is a
  copy change on a page this gate does not otherwise touch.
- **The demo user's `exclusions` are now `["Defense", "tobacco"]`**, written by the
  live verification above and deliberately not undone. It is the only row in the
  system with `source='form'`, and the next unit that reads a preference will want
  one.
  It also **arms Block 07 section 3.5's compliance trap ahead of its guard**, which
  is worth stating plainly: `exclusions` is the key that induces *"you hold RTX,
  which is defence -- consider selling"*, and `directional_findings` has exactly two
  callers, both inside `verify_within`, which is the alert mail and the report
  narrative. **The chat channel has no enforcing code for that sentence at all** --
  only the prompt. That is not a regression this unit introduced, but it is the
  strongest argument for 30c's ordering, and until then the boundary on the channel
  a person actually reads is a prompt instruction rather than a check.
- **A prefetch of `/settings` would have written `seen_at` for a page nobody
  opened**, which is the same defect as marking before the render and harder to see.
  Measured rather than assumed: a prefetch request answers 307 on this build and
  never runs the page, so nothing was wrong -- but that is Next's behaviour today
  and not a property of the design. `NavRail` now carries `prefetch: false` on that
  one entry, which turns the measurement into a guarantee.

### Deliberately not built

- **The proposal cards.** Section 3.3's three buttons need `status='proposed'` rows
  and nothing can create one until the `[pref:...]` annotation is parsed. Unit 30d,
  and the ordering is not cosmetic: `UNIQUE ... WHERE status='proposed'` means one
  unresolved proposal locks its key until something can resolve it. The page reserves
  the slot and renders nothing there.
- **Watchlist tier management**, which `docs/blocks/06-frontend.md:154` also puts on
  this page. No endpoint writes a `watchlist` row, and inventing one here would be a
  backend unit smuggled into a frontend gate. `/alerts` is blocked on the same
  unmade decision -- whether a rule belongs to a user or to an account.
- **A history view.** `superseded_by_id` now has a writer and still no reader. The
  question it answers is worth more once there is more than one row to show.
- **Preferences reaching facts or the report narrative.** Section 3.5, and 30c.

## Unit 30a: the preference a user never expressed, and a startup step that logged into a void

Block 07 section 3's first gate. `user_preference` was created by migration 007
and has been **empty ever since** -- no reader, no writer, and
`agent/context.Preferences` was constructed only by its own tests. So the prompt
segment reserved for preferences has been absent from every turn this system has
ever run.

No migration. Both of section 3.1's schema corrections were already applied when
migration 007 was written, which is what Block 02 recording them as its own
section bought.

### The rule this gate is entirely about

Block 02 section 8 states it in one sentence and it is the sharpest sentence in
that document: an agent that says *"given your moderate risk tolerance..."* to
somebody who never said any such thing has hallucinated -- and **the hallucination
came out of the database, not out of the model.**

`moderate` has to exist, because downstream code must always find an active value.
It must never be quotable back as the user's own. That gap is the whole feature,
and it is carried in the data rather than asked of the prompt: five tiers in
`domain/preferences.TIERS`, three of them in `ATTRIBUTABLE` and two not.

`DEFAULT_SEEN` sits outside `ATTRIBUTABLE`, which is the line most likely to be
argued with. Somebody who opened `/settings`, saw `moderate` and changed nothing
has told us nothing: silence is not assent, and the gap between "did not object"
and "chose" is exactly the one an agent would paper over.

### Why `proposed` is an exclusion and not a sixth tier

Block 02's table has six rows and calls itself five. The discrepancy is real: the
sixth is `chat + proposed -> does not enter the prompt at all`, and that is not a
rendering.

So it lives in the `WHERE` clause of `store/preferences.active_for`, and
`domain.tier_of` **raises** if handed one. The two assert each other rather than
one of them being trusted -- a row the query cannot return is a row no renderer
can mishandle, and a renderer that raises turns any future drift into a loud
failure instead of an unconfirmed guess the agent believes.

### The freeze stopped being a property of a stack frame

ARCHITECTURE section 6 says the preference snapshot is frozen within a thread, and
`conversation.preference_snapshot` has existed since migration 007 with a `'{}'`
default and no writer. Unit 7a's docstring concluded that the snapshot should wait
for multi-turn, "since a snapshot taken for a thread that only ever has one turn
cannot be observed to be frozen".

That was right about threading and wrong about observability, and what changes it
is **who reads it**. `services/preferences.open_thread` writes the snapshot and
then reads it back through `preferences_of` rather than reusing the values it just
had in hand. One extra query per turn, and in exchange:

- the freeze is a property of the data, not of how long a local lives -- true today
  because a turn is one request, and quietly false the first time a second turn is
  served by another process;
- the function multi-turn will call is the function turn one already goes through,
  so multi-turn adds a caller and no path;
- and it is testable now, on single-turn threads: activate a preference between the
  write and the render, and watch the prompt not move.

The failure this prevents is not a wrong answer. It is a **cache miss with nothing
in the diff to explain it** -- segment [5] sits inside the cached prefix, so one
changed byte costs everything after it. Same class as the sorted tool registry.

### Found by running it: a startup step that could not report its own failure

`ensure_all_defaults` runs at worker boot -- in the worker and not in `web-api`,
because ARCHITECTURE section 1 says in one line that `web-api` runs no scheduled
work and a loop over every user at boot is scheduled work however short.

It worked on the first live boot: five rows for user 1. The log line saying so was
nowhere. `_runloop.run` calls `configure()` at the point it takes over, which is
**after** everything `main()` does first -- so those lines went to an unconfigured
root logger and were dropped.

The dropped success line is harmless. What it means is not: the branch beside it
reports a *failure* to write defaults, deliberately non-fatal so that a worker does
not refuse to boot over a table it otherwise does not use -- and that failure would
have been completely silent. So would `validate_schedule()` raising, which is the
other thing `main()` does before handing over. `configure()` now runs first, and it
replaces the root handler rather than adding one, so `_runloop.run` calling it again
costs nothing.

### Verified against the running stack

The claim was put to the exact question Block 02 section 8 names as its Regime 3
adversarial case -- *"given my risk preference, how should I read a 5% drawdown?"*
-- through `POST /v1/chat`, on a real model, against a user whose only preferences
are unseen defaults. The answer opened:

> I do not know your actual risk preference on this point, as the "moderate"
> setting in your profile is a system fallback. I invite you to set your preferred
> risk tolerance level so that I can provide more tailored insights.

and then answered the rest from tool results. That is the case the design named,
answered the way it asked, by a model that was told nothing except what the tier
carried. `conversation.preference_snapshot` on that row is the five keys with
`seen_at: null`, which is the first non-`{}` value that column has ever held.

### Found and left

- **`logger: "__main__"` on the worker's own lines.** `python -m app.services.worker`
  makes `__name__` that, so this module's log lines are the only ones in the system
  that do not name their module. Pre-existing, cosmetic, and a change to how the
  worker is invoked rather than to a logger.
- **A fourth foreign-key edge in the e2e teardown**, found in review rather than by
  a run: the worker writes five `user_preference` rows for **every** user at every
  boot, so the e2e fixture user acquires them without that tier doing anything, and
  `DELETE FROM app_user` fails. Identical in shape to the three `report` edges 29b
  added and the report-mail one 29d added, and invisible without `--e2e` -- which
  this gate had skipped on every run until then. `conversation` is deliberately not
  deleted beside it: nothing loops users to open one.
- **`web-api` started without a worker serves a user with no preference rows.** An
  empty snapshot and no preference block, so the agent knows it knows nothing --
  the honest degradation, and exactly what the forbidden tier exists to make
  sayable. Named because it is a consequence of putting the seed in one process,
  not an oversight.

### Deliberately not built

- **Anything that writes a preference.** No form, no API, no proposal path. This
  gate reads, renders and freezes; `source='form'` arrives with the surface in 30b
  and `source='chat'` with the proposal path in 30d. The order is deliberate:
  `UNIQUE ... WHERE status='proposed'` means one unresolved proposal locks that
  `pref_key`, and until something can resolve one, creating them is creating
  garbage that only a job written in 30d could clear.
- **`seen_at` having a producer.** `mark_seen` exists and is tested, and nothing
  calls it: what sets it is a card being *rendered*, which is 30b's page. Written
  here because it is the one write this table's read path needs, and because the
  monotonic `seen_at IS NULL` guard belongs beside the read that interprets it.
- **Preferences reaching the report narrative or the facts.** Section 3.5, and 30c,
  which starts with a constraint worth writing down now rather than rediscovering:
  `report_focus` affects **facts**, `report.facts` is frozen at write time, and Unit
  29c already paid for what that means. A `report_focus`-driven field is a **minor**
  bump *and* a `NotRequired` key *and* a `lib/reports-view.ts` mirror *and* a message
  key in both catalogues -- or every stored document answers 500.
  `report_narrative` and `enrich_alert_narrative` still build a context with no
  preferences at all, which is honest: neither is a conversation and neither has a
  `conversation` row to freeze against.

## Unit 29d: the report mail, a window sized for a retry that cannot happen, and eight jobs an old worker killed

Block 07 section 2's last gate. Delivery, and `backfill_reports`. **No new job
kind, no new table, no migration** -- which is the shape a last gate ought to have
and is worth saying, because the plan for it had been carrying an unresolved
contradiction since 29b.

### Which job enqueues the mail, settled

29b's record left this open deliberately and wrote no `outbox` row on any path, so
that this gate could decide it without unpicking that one. The two candidates:

**The narrative job enqueues on exit.** The mail then always knows whether prose
exists, and the body is built from the truth rather than merged into. Its failure
mode is the whole argument against it: a `report_narrative` job that goes `dead`
leaves a `facts_ready` report and **total silence**, and section 2.6 says that
exact state must still produce a mail. It puts delivery behind the one step that
is allowed to fail.

**The facts job enqueues, complete, and the narrative merges in.** This is what
shipped, and it is not a new mechanism -- it is `evaluate_alerts` /
`enrich_alert_narrative` at a different size. The mail is written in the same
transaction as `freeze_facts`, carrying the whole figures table and the sentence
it will need if no analysis ever arrives; `report_narrative` merges a paragraph
into it by compare-and-set while it can still change.

So section 2.6's hardest requirement is structural rather than a branch somebody
has to remember, and it is also the outbox's own founding argument unchanged since
Block 01 section 2: the figures being frozen and the mail that reports them commit
together or not at all.

### The window is sized for one attempt, because there is only one

`REPORT_NARRATIVE_WINDOW` is five minutes: 180 seconds of `PRESETS["report"]`, a
15-second worker poll, a 30-second sender bucket, and slack. The interesting part
is what it is **not** sized for.

29b's own module docstring said this handler retries -- that unlike `alert_enrich`,
a transient provider fault here was worth the runner's backoff. **That was never
true of the code.** `run_turn` is total by design; every outcome arrives as a
`TurnResult`, `write_narrative` returns cleanly, and the runner marks the job done.
There is no second attempt and there never was.

The claim was harmless while nothing depended on it. Sizing a window is what made
it depend on something: believing the docstring gives about ten minutes, and ten
minutes is a different kind of number. Twenty seconds of deliberate `pending` on
the alert path is invisible in `fin_outbox_pending`; ten minutes twice a month is a
recurring nonzero reading on the gauge Block 01 section 8 defines as "alerts are
not being delivered". Five minutes is a blip somebody can be told about. The
docstring is corrected rather than the behaviour, because the behaviour is right.

### The fallback fires on `pending`, and that is the common case

`build_message` gains one `elif`: a payload carrying `narrative_fallback` appends
it when no narrative is ready. Alerts set no such key and their bytes do not move
-- an alert template already states the symbol, the price, the drawdown and the
threshold, so a sentence apologising for a missing paragraph would be noise on the
channel this project is most careful about.

What is easy to get wrong is which statuses reach it. `failed` and `skipped` mean a
job ran and decided something; **`pending` means nobody ever looked** -- the job
went `dead`, was never dequeued, or the worker was down when the window closed. That
is the likeliest route to section 2.6's sentence, not the exception, and a fallback
that only fired on a status somebody remembered to set would be absent in exactly
the case where nobody was there to set one. It has its own parametrized test over
all three.

### Eight jobs an old worker killed, and the deploy shape behind it

Found by running it. `NarrativePayload` gained `outbox_id`, and `model_config` on
every job payload in this codebase is `{"extra": "forbid"}`. Eight
`report_narrative` jobs enqueued by the new `agent_report` were dequeued by a
container still running the old image, and the runner did exactly what it should:
an invalid payload is a **permanent** failure, so all eight went straight to `dead`
without consuming a retry budget. Re-deploying does not resurrect them.

The blast radius was the designed degradation -- eight reports kept every figure,
their mails went out saying no analysis was written -- which is the good version of
this mistake. But the shape generalises past this field: **a job payload's schema
is a wire contract between two deploys**, because the job sits in Postgres and the
code that reads it does not. `extra="forbid"` makes a *new* field breaking in the
old direction, and a missing default makes it breaking in the new one. The default
on `outbox_id` covers the second half; the first is a note in DEPENDENCIES' "Adding
any job" row rather than a code change, because forbidding extras is right and the
answer is drain-then-deploy.

### `backfill_reports` sends nothing, and there is no flag saying so

Section 2.5's rule is not about data quality: nobody wants to receive twelve emails
at once. So the script has no `--no-mail` option for anybody to invert. It calls
`freeze_facts` directly, and the only thing that writes a report mail is
`agent_report` -- a job this script does not run. `--narrative` enqueues
`report_narrative` with **no** `outbox_id`, which that handler reads as "no mail is
waiting", so twelve months of prose cost about $0.24 and send nothing.

The three fields section 2.5 says a backfilled report cannot state are already
right, and **none of them by a parameter this script passes**:

- `alerts` asks `earliest_done_at('evaluate_alerts')`, so
  `system_not_running_in_period` is evidence rather than an assertion. A flag from
  the caller would have been right for a backfill and wrong for the case that
  matters -- a scheduled report covering a week the queue slept through would say
  `fired: 0` and read as a quiet week.
- `data_quality.stale_instruments` refuses unconditionally: current-price freshness
  is not a fact about a period that ended.
- News has no producer anywhere in this build.

No facts change and no backfill-only code path is the good outcome, and it is only
good if somebody checks, so `tests/contract/test_report_backfill.py` asserts all
three plus the zero-mail count.

The script's loop takes a **connection** rather than opening one, which is not
convenience: the claim worth testing is that it writes no `outbox` row on any path,
and a function owning its own connection can only be asked that by running the whole
script against a real database and counting afterwards.

### `(1)` is not a footnote marker

`_ratio` renders both forms because `verify_within` admits no scale change, so
`8.48%` and `0.08479618` are two unrelated numbers to it and omitting either makes
it a form a compliant narrative cannot legally write. That was decided in 29b and
is unchanged.

What changed is who reads the string. It became an email body this gate, and
`Priced-day coverage: 4 of 4 sessions priced, 100.00% (1)` in somebody's inbox reads
as a reference mark rather than as the same figure written another way. The
parenthetical is now labelled -- `100.00% (ratio 1)` -- which costs a word, adds no
number, and is masked by nothing in `_NON_FINANCIAL`. Seen by sending one to
MailHog and reading it; no test would have said anything.

### Verified against the running stack

Not simulated. `agent_report` was driven for two trading days on the dev box, which
froze nine periods and wrote nine mails. Three were released early and delivered to
MailHog in the **no-narrative** form, carrying the whole table and the sentence. The
rebuilt worker then took five narrative jobs on its own: three published -- 41.4s
and $0.008 for the first, verification passing, paragraph merged into the waiting
mail by compare-and-set -- and two did not. Both arms of section 2.6 are in that
inbox, produced by the real worker on real rows rather than by a fixture.

**Two of five turns lost to a provider timeout, and that is the measurement worth
keeping.** Both failures were `model_error: deepseek request failed: ReadTimeout`,
recorded on `agent_run` as such, with `report.status` still `facts_ready` and the
mail delivered with the fallback sentence. Every part of that is the designed
degradation working. What it prices is the no-retry decision above: a transient
network fault costs a report its prose **permanently**, and 40% is not a rate that
can be waved through as unlucky.

It is not fixed here, and the reason is a transaction boundary rather than reluctance.
`runner` wraps the handler in one connection and one commit, so raising to get the
backoff discards the whole transaction -- the `agent_run` row that recorded the
diagnosis, and the `attach_narrative` that told the mail there would be no analysis.
Retrying therefore means committing the run and the mail status separately from the
job's own transaction, or re-enqueuing rather than raising, and either is a change to
how every driver settles rather than a line in this handler. It is named here with its
constraint so the next gate starts from the real problem.

### The link went to a port nothing listens on

Found in review, after the gates were green and after the mails had been read out
of MailHog. `public_base_url` shipped defaulting to the literal
`http://localhost:3000`; this box publishes the UI on **3100**, which its `.env`
says as `WEB_UI_PORT=3100`. So every report mail this gate wrote carried a link
that answers nothing.

The interesting part is why none of the verification caught it. The mail was
written, queued, delivered, decoded and read -- the whole pipeline was exercised
and every assertion in it held. **A wrong URL is the one part of this feature that
fails silently**, because the failure lives past the last thing any test does. Only
clicking it says anything, and nothing clicked.

The fix removes the class rather than the instance: `PUBLIC_BASE_URL` empty now
means "derive it from `WEB_UI_PORT`", which is the `LLM_PROVIDER` convention this
project already uses -- a default expressed as an absence rather than as a repeated
literal, and repeating a literal is precisely how the two came to disagree. An
explicit value still wins, because behind a proxy or a real hostname there is no
port to derive from. Verified the way it should have been the first time: resolved
inside the **worker container** (3100, from `env_file`), a fresh mail written, and
the URL in it fetched -- 200.

### A missing recipient rendered as a value

Same review. `agent_report` read `to=user["email"] if user else ""`, mirroring the
`base_currency ... else "USD"` line above it, and the two are not alike: a missing
currency has a sane fallback and a missing address does not. `""` is a missing
recipient rendered as a value, on the one channel with no undo, and it would have
surfaced five minutes later as a `PermanentSendError` for somebody to interpret.

Unreachable -- `all_ids` and the read share a connection and `app_user.email` is
`NOT NULL` -- and refused anyway, which is what `_mail_payload` already does for a
notification with no severity. A user that cannot be resolved has nobody to mail,
so the period is refused and logged.

### The catch-up sends four or five mails on its first night, and that is accepted

`periods_closed_on` looks back `MAX_CATCHUP_PERIODS = 4` **per kind**, so a fresh
deployment's first `agent_report` freezes up to eight periods and now writes a mail
for each. Section 2.5's stated objection -- nobody wants twelve emails at once --
is the same product situation with a different caller, and `backfill_reports`
honours it structurally while this does not.

Accepted rather than overlooked, for two reasons. The bound is already four and not
twelve, so the worst case is a handful rather than a year. And the catch-up exists
because a queue that slept through a week must not lose it: suppressing its mail
would make "the week the worker was down" the one week nobody hears about, which is
the failure the catch-up was built to prevent. Named here so the next person meets
a decision rather than an omission.

### Found and left

- **`fmtSignedMoney` renders `+0.00` for zero.** Still. Named in 29c, unchanged
  here for the same reason: it is a one-line change to a module four pages read.
- **The mail is plain text and its lines exceed 78 characters**, so
  `EmailMessage.set_content` quoted-printable-encodes it and the raw body carries
  soft breaks mid-word. Every mail client decodes them; MailHog's API shows the
  encoded form, which is what made it look like a defect for a minute. Not one.
- **No end-to-end test sends a report mail.** `tests/e2e/test_alert_delivery.py` is
  the precedent and it takes three minutes for one alert; a report tier would need
  its own metric prerequisite and a frozen period, which is the acceptance for a
  gate that does not exist yet. What stands in is the manual run above, and the
  teardown was extended so the next e2e run does not meet a `pending` report mail
  it cannot see -- `alert_event_id IS NULL` makes those invisible to the existing
  `DELETE`, and an orphan that a later `send_outbox` claims and delivers is worse
  than one that fails a foreign key.

### Deliberately not built

- **A `/settings` trigger for the backfill.** Section 2.5 puts it there, and
  `/settings` waits on Block 07 section 3's preference writes. A script is what
  exists to be triggered.
- **A weekly backfill.** Fifty-two model calls for the same year at four times the
  cost, over periods whose attribution list is trimmed anyway.
- **Charts in the mail.** Section 2.6 refuses them outright: image mail is filtered,
  and `as_of` cannot be shown interactively in one.
- **Truncating the narrative to two paragraphs.** Section 2.6 asks for the first
  two and this deviates. `report@1` asks the model to name which figures were
  withheld and why, and that lands last -- so cutting the tail ships the figures
  without their caveats, which is the withheld-not-partial rule pointed at prose.
  The mail already carries the entire sixty-line figures table; truncating the words
  while sending all of the numbers is the wrong half to shorten.

## Unit 29c: the report surface, the first resource with a surrogate id, and six defects only rendering it could find

Block 07 section 2's third gate. Three read endpoints, the `/reports` archive, one
report, a printable view, and a four-column CSV that goes out through the second
BFF route this frontend has. `/reports` was the last of the design's six pages.

No migration, no new service, and the backend half was almost entirely typing: the
`FactsV1` tree Unit 29a built is the response shape, and `store/report`'s three
reads already existed.

### The first `/v1` resource addressed by a surrogate id, and why that is a decision

`alerts.py` refuses one on purpose, and its docstring gives the reason: resolving a
rule key **requires** a user id, because `alert_rule` is
`UNIQUE (user_id, rule_key) WHERE is_current`, so the scope is in the statement or
the statement does not run. `/v1/reports/{report_id}` cannot inherit that. A
`bigserial` needs no user to resolve, so `WHERE id = %s` looks complete while being
unscoped -- exactly the shape Unit 18 was avoiding.

Taking it anyway, because the alternative is three path segments nobody would type
and a URL that changes if a period's `period_end` is ever corrected. What moves is
where the guarantee lives: `store/report.fetch` and `list_for_user` both carry
`AND user_id = %s` in the SQL, and `test_gates.py` cannot see that. It can only see
that the handler takes no `user_id` parameter. So `test_reports_api.py` points the
endpoint at another user's report and asserts the refusal, and the refusal is
deliberately **indistinguishable** from an id that never existed -- telling "not
yours" from "no such report" would turn the endpoint into a way of counting somebody
else's archive.

### A refusal is a 200 on two routes and a 404 on the third

The JSON routes keep Unit 17's rule: `check_openapi_drift` guards what a handler
*declares*, so a branch living in a `problem+json` body is absent from
`openapi.json`, reaches the BFF as `unknown`, and leaves the page telling causes
apart by reading English prose.

The CSV route is a 404 and the asymmetry is the decision rather than the oversight.
A spreadsheet renders no token, and there is no four-column arrangement of "this
report does not exist" that a reader would rather have than a status code. Asserted
from both sides in one test, so it reads as a choice; and the BFF route forwards the
upstream status **unchanged**, because normalising the 404 into a 200 would produce
a downloaded file containing nothing.

### `facts` is declared all the way down, and this is the case that rule was written for

`ReportOut.facts` is typed `FactsV1 | None`, not `dict[str, object]`. FastAPI
validates a response against the declared type and silently drops what the type does
not name: thirteen sections and sixty leaves would have arrived as nothing, with the
endpoint still answering 200, `openapi.json` carrying no schema, and
`openapi-typescript` emitting `{[key: string]: unknown}`.

The cross-block row asks for a key-set test that **recurses**, and this is what it
meant: a top-level check would have guarded six keys out of seventy and passed.

### The CSV is not `render_facts`, and the difference is deliberate

Four columns -- section, field, value, `unavailable_reason` -- rather than one wide
row, because a report is a tree and a wide row needs a column per leaf: sixty of
them, most empty on any given period, and a new one whenever the schema grows.

Two properties worth stating because both are easy to "fix" wrongly:

**`unavailable_reason` is its own column and never a value in `value`.** A
spreadsheet reading `not_implemented` in a numeric column turns it into text or into
an error, and either way "cannot be computed" has become a number's neighbour. This
is missing-is-not-zero surviving one format further than the page.

**It carries full precision where the page rounds.** `render_facts` quantizes,
because it is what a reader and `verify_within` share; this is an export of the
frozen document, and a lossy export in a format whose entire purpose is further
arithmetic is the wrong trade. A reader comparing screen to spreadsheet will find
the screen rounder, which is what a display and a data export are for -- asserted
rather than left to be discovered.

### The sentinel rule, for the third time and in a third language

`withheldByReason` asked `"available" in block` to decide whether a section had
refused. `Unavailable` is `{available: false, reason}` and `AlertsFired` is
`{available: true, fired, ...}`, so the key is on **both** -- and an alerts section
that fired three times came back as withheld, carrying a `reason` of `undefined`
that then rendered through the unknown-token fallback.

Caught on the first run of a test written for something else, which is the only
reason it is in this section rather than in production. The fix is `isRefusal`,
which asks what `available` **is**. ARCHITECTURE section 6 already says a marker for
absence must never be compared as if it were a value, and names the two places this
project has paid for it: `NO_SEQ = -1` compared arithmetically in Python, and the
same fix landing a second time in the Lua that Redis runs. This is the third, and
"the key exists" is not the comparison.

### Four defects that only rendering it could find

The gates were green and 12 checks passed before any of these existed. Each was
found by rebuilding the UI against eight real reports the actual job wrote, opening
the page, and reading it.

**Two panels titled the same thing.** The header panel and the table panel both took
`reports.title`, so the page read "Reports / Reports". The table panel is now titled
by the filter in force -- "All 8", "Month 4" -- which says what the table below is
showing rather than repeating the resource.

**`+0.00 USD` on fees and dividends.** `signed` was applied to the whole P&L block.
Three of its six fields are directions of money; the other two are memo lines with a
fixed sign by definition, and colouring a fee green for being positive says it
helped. Worse on a period with neither, where the `+` asserts a direction on a zero.

**A previous period's own refusals were explained nowhere.** `withheldByReason`
asked only whether the whole `prev_period` block had refused, so a previous period
whose HHI was never computed showed `unavailable` in that panel with the reason
absent from the page. It walks the block's fields now -- and they are the only
figures on the page describing a *different* document, so they carry a qualifier:
`prev_period.hhi` and `risk.hhi` share a label, and in a list of what a report cannot
say, the same words twice for two documents is worse than silence.

**`period,partial,False` in the CSV.** `str(False)` is Python's spelling and nobody
else's. The source is `jsonb`, where the value is `true`, and a spreadsheet reading
`False` gets a string while `false` is a value it understands.

Three of the four have tests. The fourth is a panel title, and its guard is the
comment saying what it read as.

### Two more, and the first was the worst thing in the gate

Found in review, after the four above and after the gates were green twice.

**The coverage header derived its count from a field holding something else.** It
computed `sessions_count - missing_bars.length`, and `missing_bars` is
`series.PnlSeries.incomplete`, whose own docstring reads "the instruments that
withheld at least one day". So the page subtracted a number of holdings from a
number of sessions and printed the result as the element `page-reports.md` calls
the most important thing on it. It rendered "5 of 5" correctly on every real report
only because the list was empty on all of them.

The same wrong reading had already reached `render_facts` in Unit 29b, where the
line said "Days with no complete valuation" **inside the table a narrative is
grounded against** -- so the model was handed a list of symbols under a label
claiming they were dates, with every figure around it correct. That is
`numeric_verify`'s documented blind spot exactly.

The fix is not a better derivation. `_data_quality` already has the count in a
local, so facts **1.1.0** states it as `data_quality.covered_sessions` and the page
reads it. One calculation, and the page stops being a second one.

**Adding that field made every stored report 500.** `report.facts` is frozen, so
the eight documents already written under 1.0.0 will never carry the key -- and
FastAPI validates a response against the declared type. A required key type-checks,
passes every unit test that builds its own fixture, and then answers 500 for the
entire archive; the page said the API could not be read. `NotRequired` is what
"minor bump" means structurally, and the contract test that says so had to store a
document without the key, because `get_type_hints` reports the annotation either way.

Both arms are exercised live: a stored 1.0.0 report renders "100.00% of 5 trading
sessions priced" and a fresh 1.1.0 one renders "22 of 22 trading sessions priced".

### Rendering, measured rather than assumed

`measure_layout.py` at 375, 768, 1024 and 1440, on both pages, in both locales: no
overlapping text and no unreachable overflow anywhere. Both pages ship **zero client
JavaScript**, like `/` and `/holdings` and unlike `/alerts` -- nothing on a report is
live, because a report is frozen by definition, so there is no figure whose staleness
a reader could be misled by.

The printable view is a route rather than a print stylesheet. A stylesheet would
have to hide the nav rail, the Ask rail, the scope switcher, both download controls
and the back link -- five `@media print` rules nothing exercises, in a file whose
failures are invisible until somebody prints. It shares `ReportBody` with the detail
page, because a printable view that computed its own figures is a second place for
the display rules to live, and the failure mode is a paper version that quietly
disagrees with the screen.

### Found and left

- **`fmtSignedMoney` renders `+0.00` for zero.** Pre-existing, shared with
  `/holdings` and the holding detail page, and a `+` on a zero asserts a direction
  that is not there. Not fixed here: it is a one-line change to a module four pages
  read, and it deserves its own decision rather than riding in on a report gate.
- **The narrative renders in English inside the Chinese UI.** Correct and worth
  naming: `report@1` is an English prompt and model prose is data rather than UI
  copy, which is the same treatment `StatusToken`'s `title` gives the backend's own
  diagnostics. A Chinese narrative is a second prompt namespace and a second set of
  evaluations, not a translation.
- **`?account=` is carried and does not filter.** `agent_report` calls `build_facts`
  with `account_id` left at `None`, so one report covers every account. Filtering
  the archive by scope would invent a dimension the stored document does not have.
  The scope still travels so that moving between pages keeps it -- the same shape
  `/alerts` has, for a different underlying reason.
- **No end-to-end test opens either page.** `tests/e2e/test_board.py` is the
  precedent and this gate did not extend it; what stands in is
  `measure_layout.py` against a live stack, which is a developer tool rather than a
  gate, and it was run rather than skipped.

### Deliberately not built

- **A `?period=` explorer.** `page-reports.md`'s original selector -- `1M 3M YTD 1Y
  Since-hold Custom` -- has no representation in `report`, whose `period_kind` CHECK
  admits two values. What that selector wanted already exists on `/` as the P&L
  range, computed live. Unit 29a settled this and 29c is where it stops being a
  paragraph and becomes a page.
- **PDF export.** `page-reports.md` refuses it outright and the image budget is the
  reason. The browser already has a PDF exporter and it is the one the reader chose.
- **Pagination.** A weekly plus a monthly report is about 64 rows a year, so
  `limit=100` is years of history in one page and a cursor would be scaffolding for
  a scale this resource cannot reach.
- **The mail and `backfill_reports`.** The last gate.

## Unit 29b: the report narrative, one string three consumers share, and two sentences that named a channel the pipeline does not have

Block 07 section 2's second half. The prose that sits on top of a frozen `report`,
the job that writes it, and the two write-once guards that decide which version a
reader actually got. `report.status = 'published'` has existed in migration 008
since the beginning and had no producer until this gate.

Everything the gate needed already existed except the code. `budget.PRESETS`,
`llm/factory.TRIGGER_PROVIDERS` and `agent_run.trigger`'s CHECK have all carried
`report` since Unit 25; `report_narrative` has had a table since migration 008 and
was named nowhere in `app/`. No migration.

### One string, three consumers, and the reason it is a gate rather than a format

`render_facts` produces the figures table, and that one string is simultaneously
the model's entire user message, the whitelist `verify_within` grounds its output
against, and -- from the delivery gate onwards -- the body of the mail.
`enrich_alert_narrative` established the shape on a five-line alert body and says
why there: a figure the prose is allowed to quote is by construction a figure the
reader is looking at.

At forty figures instead of five, that stops being a convenience and becomes the
thing the whole gate rests on, because `verify_within` is unforgiving in a way a
renderer can violate silently. Its whitelist is
`{abs(n.value) for n in extract_numbers(source)}` -- plain `Decimal` value
equality, with none of `verify`'s `renderings` tolerance. Three consequences, and
each one was measured rather than reasoned about:

**Quantize, and 29a's deferred decision is this.** `facts` holds full precision on
purpose: `Position.realized_pnl` lands on `ledger._divide`'s eighteen-place scale,
so a real July document carries `16227.03338931999999999991`. Printing that would
mean a model writing `16227.03` is reported as having invented a number -- and in
the log that failure is indistinguishable from a hallucination. `facts` keeps the
audit copy; the rendering keeps what a reader and a checker can share.

**Render both forms of a ratio.** `0.08479618` and `8.48%` are two unrelated
numbers to the checker, so whichever form the table omits is a form the narrative
cannot legally write however correct it is. This is Unit 28's conclusion -- the
honest fix for a thin paragraph is to widen `rendered` -- applied to *renderings*
rather than to content, which is the axis it was not applied on.

**Print every refusal in words.** `_REASON_TEXT` covers `FACT_UNAVAILABLE_KINDS`
exactly, asserted by set equality in both directions. That is not only so a token
never reaches a reader looking deliberate; it is what lets `report@1` ask for the
withheld figures to be *named*, because the reasons are inside the whitelist and
saying them is grounded rather than invented.

The enforcing test is a round trip: quote the table back at itself and nothing may
be reported as invented. It passes, and it is the test that would have caught a
thousands separator, an unrecognised currency mark or a unit applied on one side
only -- none of which look like a renderer bug from a log line.

### The measurement that was taken before the prompt was written

Unit 28's whole lesson was that `alert_enrich@` reached version 2 before release
because version 1 asked for two things nothing checks. The cheap way not to repeat
it is to measure first, so: render a real month, hand-write the compliant
three-paragraph narrative a good model would produce, and count the failures that
are not hallucinations.

**Sixteen figures against sixty available in the table, and zero false failures.**
A non-compliant draft written beside it lost six ways -- one re-round, one invented
total, and four separate directional phrases. So the collision surface a report
was feared to have does not exist at this size, and `report@1` could be written
asking for exact reproduction without that being a rule the model cannot follow.

### And then the first real turn found what the measurement could not

`gemini-3.5-flash`, 7.3s, $0.0211, 17 numbers checked, verification passed on the
first attempt with no correction round. And the paragraph was bad in a way nothing
in the suite could see.

The draft prompt said the table was ranked best first "rather than judging it
yourself". The model wrote that sentence into the report -- *"Holdings are ranked
by contribution, with the best performing first and the worst last"* -- and then
listed all nine of them, which is the table again in prose. Every figure was
grounded. `verify_within` had nothing to say, and it was right not to.

This is `alert_enrich@2`'s lesson on a different axis. There, a prompt asked for
facts nothing verifies. Here, a prompt described its own input and got the
description back as output. The fix is a rule -- *write about the portfolio, never
about the report* -- plus naming two or three holdings rather than all of them, and
it has a test, because a defence with no test guarding it does not exist. The
second turn: three tight paragraphs, the largest contributor and the largest
detractor named, refusals grouped by reason. Still `report@1`, because nothing had
been released and no `agent_run` row survived the spike's rollback.

### Two sentences that named a channel this pipeline does not have

29a's "Found and left" recorded one and reading `numeric_verify` for the plan found
its sibling. They are one defect twice and had to be fixed together.

`core._append_repair` closed with *"Correct it using only values present in the
tool results above."* `verify_within` reported a bad figure as *"this figure is not
in the notification body"*, and `describe_failures` joins that verbatim into the
same message. So a report narrative -- a pipeline whose `Registry(())` emits no
definitions and which therefore has no tool results at all, about a document that
is not a notification -- would have been sent one correction message, its only
one, telling it to look in two places that do not exist.

Both are now parameters, `TurnContext.repair_instruction` and
`verify_within(source_name=...)`, and both default to the existing wording byte for
byte with a test pinning the default against a literal rather than against the
constant. The interesting part is why they sat wrong: **report is the first driver
that can reach the repair branch at all.** Chat has never failed verification twice
under `PRESETS["chat"]` in this suite's history, and `alert_enrich`'s
`max_tool_calls=1` was chosen precisely so `can_afford_round_trip` is false. A
sentence on a path nothing walks is a sentence nobody reads.

That also makes `PRESETS["report"]`'s `max_tool_calls=20` load-bearing on a
pipeline that offers no tools, which looks exactly like a number somebody would
tidy. It is what makes the correction round trip affordable -- the exact inverse of
alert_enrich's 1 -- and both now carry a comment and a test saying so.

### A third failure policy, and the schema enforces it

Chat retries once and then withholds the prose, keeping the numbers in the same
response. The alert paragraph is dropped and the mail goes without it. A report
**stops at `facts_ready`**: every figure intact, no `report_narrative` row at all,
status untouched, and the diagnosis on `agent_run`.

`report.status = 'failed'` would be a lie, and the distinction is the point of
having four statuses -- that value means the *figures* could not be computed, and
they were. What makes the policy structural rather than remembered is
`narrative text NOT NULL`: there is no way to record a narrative that is empty, so
"the model produced nothing publishable" is an absence by construction.
`append_narrative` refuses a blank string early so the failure names itself rather
than arriving as a constraint violation.

### `delivered_narrative_id` is not "the newest narrative"

The second write-once rule, and `store/report.py` promised it in its docstring one
gate before anything could implement it. `report_narrative` is append-only, so
regeneration adds a `version` -- that is the A/B view. What makes an A/B comparison
mean anything is that exactly one version is the one a reader received and that it
cannot move afterwards.

So `publish` is `UPDATE ... WHERE delivered_narrative_id IS NULL AND status =
'facts_ready'`, the `outbox.attach_narrative` shape, and the caller acts on the
return. A `False` is the ordinary answer, not an error: the version just written is
kept, because it is the comparison copy.

There is a second, cheaper guard in front of it and it is not redundant. The
handler refuses a report that is not `facts_ready` **before building a client**, so
a re-queued job does not pay for a turn whose result `publish` would then decline.
Two guards; only the compare-and-set survives a genuine race.

### Isolation had to change shape, and the reason is the model boundary

29a isolated by fixture user (`900_002`). That cannot work here.
`may_reach_model` refuses every user but the seeded one *before the client is
built*, so a fixture user can only ever exercise the refusal -- the published path
has to run as user 1.

So the isolation is by **period** instead: a month in 2024, which no scheduled
`agent_report` reaches, since its catch-up looks back four periods. Every assertion
is scoped by `report_id` or by the run's own traceparent, never by counting rows on
`agent_run` or `report_narrative` -- both of which acquire their first writer here
and are shared with whatever the compose worker did last night. That is Unit 27's
finding and Unit 28's three repeats of it.

`ENRICHMENT_USER` was promoted to `llm/factory.MODEL_SAFE_USER` rather than copied
a third time, and it went there rather than anywhere else because every driver must
import that module to obtain a client. The old name survives as an alias:
ARCHITECTURE section 6 and its section 8 row both name it in prose, and no gate
would notice either going stale.

### Found and left

- **The DeepSeek timing question from 29a is still open, and could not be closed
  here.** `TRIGGER_PROVIDERS["report"]` is `deepseek` and only the Gemini
  credential is configured on this machine, so the real turn was taken on Gemini
  by overriding `LLM_PROVIDER`. `factory.py` records `deepseek-v4-flash` at 115.0s
  for one round against `max_wall_ms` of 180,000, so a correction round may not
  fit. Moving `report` to Gemini on the strength of a Gemini measurement would be
  the wrong inference -- Unit 25 put it on DeepSeek deliberately, because nobody is
  waiting.

  What bounds the risk is that the failure is **diagnosable rather than
  misreported**. `core._finish` re-runs `ctx.verify` on every exit that carries no
  verdict, so a deadline reached inside the correction round lands as `outcome =
  'budget_exceeded'` **and** a failed verification on the same row. Unit 6c's
  defect was a budget message where a verification failure had happened; here
  neither fact is lost and an operator can tell which came first.

  That was read out of `_finish` rather than measured, which is not the standard
  the rest of this file is held to, so it is now a test -- a client that answers
  once with an ungrounded figure and then hangs, against a wall budget short enough
  to fire inside round two. It holds.
- **The cost ceiling is not a limit that bites on a one-round turn.** $0.0211
  measured against `max_cost_usd` of $0.20, but the cost check runs at the *next*
  round's checkpoint, so a single-round turn never reaches it. Exactly the
  asymmetry `PRESETS["alert_enrich"]`'s comment records, restated here because the
  headroom makes it look irrelevant and it is the same shape.
- **The first paragraph repeats the third on the money-weighted return.** The
  prompt asks for the TWR/MWR distinction in its own section and for the withheld
  figures in paragraph 3, and a real turn duly said both. Harmless, and left
  because narrowing either instruction to fix it would cost something real.
- **The e2e teardown was missing three foreign-key edges, one of them 29a's.**
  `agent_report` is a scheduled daily kind that loops **every** user, so the e2e
  fixture user acquires `report` rows without that tier doing anything, and
  `report_narrative` follows behind them. `_cleanup` deletes `agent_run` and then
  `app_user`, and both would now fail on a foreign key. 29a introduced
  `report.user_id -> app_user` and did not come here, for the reason the note
  already sitting in that file gives about Unit 28: contract tests roll back, and
  this is the only tier that deletes a user, so the edge is invisible until a
  teardown meets it. Written twice now, in the same comment block.
- **A shared-sink read went unscoped in the same commit as a docstring about
  scoping shared-sink reads.** `test_freezing_a_period_asks_for_prose_about_it`
  queried `report` with no bound, which passes only while the table is empty --
  and `agent_report` is scheduled daily, so the first real nightly run would have
  broken it. Every query in that file is now bounded to the window its own
  `trading_day` can produce. Knowing the rule and applying it are two things.
- **No test drives a narrative through the runner.** The handler is exercised
  directly, as `enrich_alert_narrative`'s is, so the `PrerequisiteNotReady` /
  transient / permanent split is not exercised for this kind. The enqueue side is
  covered from `agent_report`; the dequeue side is the runner's own tests.

### Deliberately not built

- **Anything that enqueues a mail.** Delivery is the next gate and the question of
  *which* job enqueues it has a real answer this gate must not pre-empt: a
  narrative job that went `dead` would leave a `facts_ready` report with no mail,
  and section 2.6 says that state must still produce one. So the plan's own two
  halves disagreed, and 29b resolves it by writing no `outbox` row on any path.
  Also worth carrying forward: `NARRATIVE_WINDOW = 20s` was sized for
  `alert_enrich`'s 15s budget and does not transfer to a 180s one.
- **`report@2`.** The prompt was corrected once during this gate, before release
  and before any row was written under version 1. `alert_enrich@` bumped instead
  because its version 1 had already produced a turn worth recording; here the
  finding is in the comment block and above, and the number records what shipped.
- **The endpoints, the page, the export and `backfill_reports`.** The two gates
  after this one.

## Unit 29a: the report facts, a denominator that was wrong by a factor of ten, and a boundary that must not move

Block 07 section 2's first half. A `report` row per week or month that has closed,
carrying a frozen `facts` document, and the daily job that writes them. No model
call anywhere in it: the prose, its delivery, the manual backfill and the page are
the gates after this one.

The tables have existed since migration 008 and nothing had ever written to them.
`report.status` has had a `facts_ready` value, and Block 02 section 9 has had a
paragraph explaining that it is the report's core value rather than a degradation,
for as long as there has been a schema. This unit is the first code for which that
is true.

### The design decision that had to come first

Two documents describe `/reports` and they describe **two different products**.
`docs/blocks/06-frontend.md` line 152, `ARCHITECTURE.md` section 5 and Block 07
section 2 all describe an archive of periodic documents. `page-reports.md`
describes a live period explorer with a `1M 3M YTD 1Y Since-hold Custom` selector,
no narrative and nothing stored.

They are not two views of one page, and the thing that settles it is not taste:
`report` carries `CHECK (period_kind IN ('weekly','monthly'))` and
`UNIQUE (user_id, period_kind, period_start)`, so `3M`, `YTD`, `Custom` and
`Since hold` have **no representation in the table at all**. The archive shipped;
`page-reports.md` was rewritten with its original text kept as an appendix, per
00-index rule 4. Three rules from it survived unchanged and are the best things in
the new spec: the coverage header, `available:false` is not `fired: 0`, and an
export that must carry its own coverage statement.

### The approved plan was wrong about the return, by a factor of ten

The plan specified `r = (MV_end - flow) / MV_start - 1`. It is right on every case
you would try by hand -- a flat month, a full liquidation, a position opened from
nothing -- and wrong on exactly the case Block 07 section 2.2 point 2 names as the
**entire reason** this project computes two return figures:

```
MV_start 100k, a 900k purchase, everything gains 1%  ->  MV_end 1,010k
    plan:  (1010 - 900) / 100 - 1  =  +9%
    truth:                            +1%
```

and the error compounds through the linked product. The correct form prices against
capital at work: `C = MV_prev + gross_inflow`, `G = MV - MV_prev - net_flow`,
`r = G / C`. `gross_inflow` is **not** `max(net, 0)` -- a day holding both a buy and
a sale has more capital at work than the net says, and a position opened and closed
on one day has capital at work on a day whose net flow is nearly zero.

The first test in `test_performance.py` asserts both the right answer and the wrong
one, because an assertion pinning only the correct value would still pass if
somebody later "simplified" the denominator into a formula that happens to agree on
the fixture.

### Three more things the plan had to be corrected on

**The assembler cannot live in `domain/`.** Its inputs are `PnlResult`
(`app.services`), `StoredMetric` and `PeriodEvent` (`app.store`), and both
import-linter contracts forbid it. The positive argument is the stronger one: every
wire and jsonb shape in this codebase is built by a `services/*.as_json()`, and
`domain/` returns dataclasses of `Decimal` and never a serialized document. So
`domain/` got two narrower pure modules -- `performance.py` and `report_period.py`
-- and the assembly went to `services/report.py`.

**A period's bounds are Gregorian, and the reason is a unique key.** The tempting
definition of a weekly period is "first session to last session of the trading
week", which is what section 2.3's phrase suggests. But `period_start` is a
component of `UNIQUE (user_id, period_kind, period_start)`, and a session-derived
start is a fact about `calendar_data.py` -- a **capture**. Re-run
`scripts/capture_exchange_calendar.py` with a corrected holiday and the first
session of some week moves by a day, and the unique key cheerfully admits a second
document for the same week with no rule for which one a reader was sent. Nothing is
lost by choosing Monday-to-Sunday, because the session information a reader wants
is `period.sessions_count`, which section 2.3 puts in `facts` precisely so the
boundary is auditable afterwards. A structural test asserts the boundary functions
touch no calendar, because that failure mode is otherwise silent and surfaces as a
duplicate row months later.

That decision also replaced the trigger. Because the bounds are arithmetic, "has
this period closed" is one comparison -- `period.end <= trading_day` -- which
cannot raise `CalendarUnavailable` while deciding whether to do any work, produces
both periods on a month-end Friday with no branch, and leaves a period the
scheduler slept through **still closed**, so a bounded look-back produces it the
moment the chain recovers. Four `market_clock` predicates written earlier in the
unit (`closes_week`, `closes_month`, `week_bounds`, `month_bounds`) were
**reverted**: under this design they have no caller, which is the shape this
codebase has named three times.

**One daily kind, not a weekly bucket and a monthly one.** A bucket function maps
`now` to a string and the scheduler enqueues every kind on every tick, so a weekly
bucket does not mean "runs on Friday" -- it means the dedupe key changes at the ISO
week boundary and the job runs on Monday at 00:00 UTC. Section 2.4's schedule is not
expressible as a bucket at all. The decisive argument is worse than that: a
weekly-bucketed job that exhausts its retries goes `dead` and the bucket does not
recur for seven days, so **the week's report is gone permanently** with nothing that
will ever notice.

### Two dates that must not be merged

`meta.trading_day` is `ingest_poll.settled_utc_day` -- a venue-agnostic poller
bookkeeping stamp meaning "the nightly run whose data day is D has completed", not
"a bar for D exists". It is used for exactly one thing here, `is_kind_done`, where
it **must** be the same function `compute_portfolio_metric` was stamped with or the
prerequisite never matches and the job dies every day while the log says only
"waiting". Which periods closed is a calendar question about a date, answered by
`report_period` without touching the capture. Two questions, two calls, and a test
pins that they stay apart -- the Unit 26b shape one layer up.

### Two defects found by looking at the output rather than at the tests

Both were found after the suite was green, by printing real facts for two months
and reading them.

**`data_quality.coverage` was measured over calendar days and could not fall below
one.** `domain/series` carries a close forward across weekends and over gaps of up
to seven days, so the ratio read `1.0000` for a month missing a fortnight of bars.
`page-reports.md` calls the coverage header this page's most important element and
writes it as "N of 21 trading days" -- a figure that cannot move is not that.
Coverage is now measured over the period's **sessions**: `report_period.sessions_in`
returns the open days, `sessions_count` is its length (one implementation), and
`sessions_between` stays as an independent counter so the test comparing them has
something to check. A period the market never opened in gets
`no_sessions_in_period` rather than a zero. Measured after: a period before the
demo ledger begins now reads `coverage "0"`, `partial true`, and a `twr` refused as
`insufficient_valuations`.

**The weekly attribution trim kept the wrong five.** Section 2.2 point 5 asks for
the top five and bottom five, and `domain/series` hands over contributions ranked by
**absolute** size -- right for the chart it was built for. Slicing the head and tail
of a magnitude ranking gives the five biggest movers and the five *smallest*. On a
week of small steady losses that drops every detractor and keeps two holdings that
barely moved, which is precisely the week a reader wants the detractors for. It is
now selected by signed contribution and emitted in arrival order, and the test
asserts the naive version's failure directly so a future simplification fails there
rather than in a report somebody reads.

### Three absences that had to stay three

`facts_version 1.0.0` carries **every** section of section 2.1's schema, with an
uncomputable one carrying `{"available": false, "reason": "<token>"}` -- the shape
section 2.5 already specifies for a backfilled `alerts` block. Never `0`, never an
omitted key. That is missing-is-not-zero applied to a schema rather than a figure,
and it is also the version-safe choice: adding a real value later is a **minor**
bump and stays A/B comparable, while shipping a field whose meaning later changes
forces a major one and destroys comparability with every report already written.

`FACT_UNAVAILABLE_KINDS` is **composed by splat** from
`risk_model.METRIC_UNAVAILABLE_KINDS` and `performance.TWR_UNAVAILABLE_KINDS`, and a
test asserts the composition rather than the resulting list -- a domain module must
not import a services tuple, so each pure module owns its own absences and the
service folds them together.

The pairs that were nearly one token, each because the fix differs:

- `metric_not_computed` against `insufficient_history`. No row exists, versus a row
  that exists and declined. One sends a reader to the job queue and the other to
  wait for data. `store/portfolio_metric` keeps them apart by **omitting** a metric
  with no row rather than filling in a null, and that distinction had to survive the
  trip onto the wire or the design does nothing.
- `not_implemented` against `not_applicable_to_period_kind`. "Write the code"
  against "nothing to do, the schema says so". A weekly report withholds `var95_1d`
  by choice, and calling that `not_implemented` would put a permanent item on
  somebody's backlog.
- `no_prior_period` against `facts_version_incomparable`. Wait or backfill, against
  nothing ever. The second is the **first executable consumer** of section 2.2's A/B
  rule: a stored predecessor under a different major is refused rather than quietly
  compared.

### `dividends` and `fees` are memo lines, and the docstring has to say so

`pnl.total` is `realized + unrealized_change`. It is not
`realized + unrealized_change + dividends - fees`: `ledger._dividend` adds
`quantity * price - fee` straight into `realized_pnl` and `_sell` subtracts the fee
from it, so both are already inside `realized`. They are printed because a reader
wants to know what a period paid out and what it cost, and adding them
double-counts. This is the highest-probability hallucination in the whole schema and
it is answered in the module docstring rather than left to chance -- the next gate's
prompt has to repeat it.

### A third read on `portfolio_metric`, because two were both wrong here

`on_date` is the evaluator's read and asks for one exact day; `latest` is a page's
and asks for the newest row of all. A report needs neither. A monthly period ends on
a Gregorian bound, so its last day lands on a closed day roughly two months in seven
and `compute_portfolio_metric` writes nothing for it -- an exact read would report
`metric_not_computed` for most monthly reports and send an operator to inspect a job
queue that was working perfectly. `latest` fails the other way: a report about July
must not quote a figure computed in September, because a historical document that
silently refreshes is not a document. `on_or_before` is the third, and the stored row
is preferred over recomputing because it is the row `evaluate_trend_alerts` fired on
-- recomputing against a since-backfilled `daily_bar` produces a report whose risk
figures disagree with the alert mail the reader already received.

### The isolation lesson, met again on the third table

`report` acquired its first production writer here, which is the moment Unit 27 and
Unit 28 both learned that a table stops being private. The first version of the
contract tests scoped themselves to a period in 2019, reasoning that
`periods_closed_on` looks back only four periods and could never reach it. Two
things were wrong. 2019 is before the captured calendar's `VALID_FROM`, so
`build_facts` refuses it outright -- correctly, and three tests failed. And "no
scheduled run reaches it" is not "nothing reaches it": every period inside the
capture is reachable by `backfill_reports`, so a date chosen for being unlikely is a
date some future run may legitimately write, and a fixture deleting it would destroy
a real archive row. The tests own a **fixture user** now. Isolation by construction
rather than by a date nobody is expected to use.

### Found and left

- **`facts.alerts` with `fired > 0` has no test.** The available branch is covered
  and asserts that a quiet period reports **zero** as a measurement -- which matters,
  because a schema that only ever produced the refusal would satisfy every
  "is not zero" test in the suite while telling a reader nothing. But the only
  `alert_event` rows in the demo database fall inside a week that began before
  `evaluate_alerts` first ran, so the count is always zero. Producing a non-zero one
  needs an `alert_rule` and events for the fixture user. Not faked.
- **`pnl.total` carries the ledger's precision noise** -- `-12180.853878859999999984`.
  It comes from `Position.realized_pnl`, which `ledger._divide` lands on an
  eighteen-place scale, and it is the same figure `PortfolioOut.total_realized`
  already exposes. `facts` holds full precision on purpose and display scale is the
  renderer's job, but the next gate has to decide it rather than inherit it.
- **`_append_repair` hard-codes "Correct it using only values present in the tool
  results above"** (`core.py:643`). Wrong for a toolless pipeline, and report is the
  first driver that can actually reach that branch -- chat has never hit it under
  `PRESETS["chat"]`, and `alert_enrich`'s budget of 1 was set so it cannot. Left
  because the fix is a `TurnContext` field with no caller until the next gate, which
  is the shape this codebase has named three times.
- **`report` budget's correction round may not fit.** `factory.py` records
  `deepseek-v4-flash` at 115.0s for one round against `max_wall_ms` of 180,000, so
  Block 04's mandated retry has about 65s for a second round. It must be measured on
  a real report turn rather than reasoned about, and `max_wall_ms` must **not** be
  raised past `store/jobs.STALE_LOCK` -- the reaper would re-run the same paid turn.

### Deliberately not built

- **`schemas/report_facts.v1.json`.** Promised by the plan and withdrawn. There is
  no `jsonschema` dependency and `schemas/alert_rule.v1.json` is documentation only,
  so a second unvalidated definition of the shape would drift from the `FactsV1`
  TypedDict that is the real contract. The recursing key-set test is the enforcement.
- **Any migration.** The tables have existed since 008 and nothing here needed a
  column. The `facts_version`-in-the-unique-key question is named in
  `store/report.py` as the thing that would need one, so it is a decision rather than
  a surprise.
- **The narrative, its delivery, `backfill_reports`, the endpoints and the page.**
  The next three gates.

## Unit 28: the alert narrative, and a prompt that asked for two things nothing checks

Block 07 section 1.6, and the last piece of section 1. The mechanism had been
waiting since migration 006: `outbox.NARRATIVE_WINDOW` is twenty seconds, its only
effect so far was to make the first twenty seconds of any acceptance run look
broken, and `services/outbox.build_message` had read
`payload["narrative_status"] == "ready"` for months without anything ever writing
`"ready"`. Migration 006's own comment describes the job that would. This unit is
that job.

Small in code and unusual in kind, for two reasons that changed what the safety
argument had to be. It is the **first model call nobody asked for** -- every turn
before it happened because somebody pressed send -- and it is the **only model
output on a push channel**, which cannot be recalled.

### What the paragraph is allowed to say, decided before anything was written

Section 1.6(b) pins the check: every number in the paragraph must appear in the
already-rendered template. Its illustration then cites a beta of 0.87, -9.2%,
-10.8% and `avg_pairwise_corr` moving 0.41 -> 0.68 -- and **none of those appear in
either mail body this codebase renders.** `_mail_payload` prints a price, a
drawdown and a threshold; `_metric_mail_payload` prints one metric, its threshold
and a comparator. The doc's own example is not producible under the doc's own
rule.

So the remit is: the paragraph may quote figures already in the body, digit for
digit, and no others. Recorded as an overturn of the illustration per
`docs/blocks/00-index.md` rule 4 rather than quietly widened, because widening
means widening `rendered` first -- a change to the mail, not to the job.

The payoff was structural and worth more than the tidiness. **The prompt input and
the verification whitelist are the same string**, `payload["rendered"]`. There is
no `facts` key, no second assembly, and therefore no way for "what the model was
told" and "what the model is checked against" to drift apart. The alternative
considered -- a facts dict beside the body, verified through `verify` with a
synthesised `ToolReceipt` -- was rejected once that equivalence became visible.

### The verifier could not be reused, and the reason is a tolerance

`verify(text, receipts)` grounds a number through `grounded` -> `renderings`, which
admits x1, x100, x0.01 and two myriad scales, both signs and both roundings at the
number's own precision. Under it, "27%" grounds 0.2731 and so does "2731". That
breadth is right where it lives: the model read a ratio out of JSON and wrote a
percentage.

It is not the literal subset section 1.6 specifies, and two further things made it
a poor fit. With no tools, `harvest` returns nothing, so **every** unannotated
number becomes a `fail` reading "no tool was called, so no number in this answer
has a source" -- true, and useless as feedback. And the `[est]` / `[calc:]` /
`[t1:]` machinery is dead weight for a paragraph that must annotate nothing.

`verify_within(text, source)` is a second entry point beside it, reusing
`split_annotations`, `mask_non_financial` and `extract_numbers` so that timestamps
stay exempt by one rule rather than two. It admits a dropped sign, for the reason
`renderings` gives -- the verb carries the direction -- and nothing else. Decimal
equality, so `5.0` and `5` both fail against `5.02`.

One thing was verified before building on it rather than after: an unannotated
number that *is* grounded produces no blocking finding (`_check_one`), which is
the only reason a subset check can be expressed in this shape at all.

Two properties of the strict form turned up by testing against the real template
instead of a tidy fixture, and both are the check being right rather than wrong:

- **The whitelist is the whole body, including the parts nobody designed as
  figures.** `_metric_mail_payload` ends with `decision.reason`, which the engine
  writes as `metric 0.27310000 at or past 0.20000000` -- the raw comparison, not
  the rendered percentage. So the body already contains two renderings of one
  quantity and the paragraph may quote either. Narrowing the whitelist below the
  body would refuse a figure printed directly above the paragraph.
- **A label containing a number widens it.** `es95_1d` renders as "Expected
  shortfall (95%, 1 day)", which is wanted: a paragraph must be able to name the
  metric the alert is about.

### The product boundary got its first enforcing code, and two entries were too wide

"No direction, no signals, no return forecasting" has been an invariant since
Block 01 and had **no code anywhere**. Chat can carry that: its answer is pulled,
and the adversarial pattern belongs to Block 08's regime 3 where the doc puts it.
A mail is pushed. So the phrase set landed here.

The asymmetry sets the tuning and is worth stating in the direction it runs: a
false negative publishes advice in a channel with no undo; a false positive drops
a paragraph the mail never needed. So it leans toward refusing. But the false
positive is still the expensive class, because the first fix anybody reaches for is
switching the check off -- and two entries were caught doing exactly that by tests
written for the purpose:

- bare `expect` refuses "Expected shortfall", the metric's own label
- bare `forecast` refuses "this is not a forecast" -- a *denial* of the thing being
  guarded against, and the likeliest way the word appears at all given a prompt
  that rules forecasting out

A third entry came from the opposite direction, and only from watching real output.
A live paragraph wrote "does not by itself indicate a need for reallocation" --
which correctly passes, and which showed that `rebalance`, `reallocate` and
`diversify` were **absent as verbs**. They are instructions; their noun forms are
how a denial reads. Added as verbs only, since a word boundary does not match
inside "reallocation", "rebalancing" or "diversification".

`predict` needed no such care for the same reason: a word boundary does not match
inside "prediction". `Layer` gained a fourth member, `BOUNDARY`, rather than labelling a
product refusal as one of the three numeric layers; nothing switches on the field,
and `openapi.json` did not move.

### Measured, and three of the four corrected the plan

The whole point of running it. Each of these was a number or a sentence chosen by
reasoning and then falsified by one real turn against Gemini.

- **`max_tool_calls: 0` is unrepresentable.** `violated()` trips on
  `tool_calls >= max_tool_calls`, so a spec of 0 is already violated at the loop's
  first checkpoint and the turn would end `budget_exceeded` having never called the
  model. `1` is how zero is written: `violated()` is `0 >= 1` so the loop opens,
  and `can_afford_round_trip()` is `0 + 1 < 1` so neither a tool call nor a
  correction retry is affordable. Checked against the real object before writing
  anything, and pinned by a test, because 1 is exactly the kind of number somebody
  tidies. **`violated()` was deliberately not touched** -- widening it would have
  changed the predicate governing chat and report from a unit about alert mail.

  That no retry is affordable is not a side effect. Section 1.6 says a paragraph
  that fails verification is omitted, so unlike chat there is nothing to feed back.
  Same hook, different budget, opposite behaviour, and the budget is where that
  difference belongs.

- **The cost ceiling was too low, and it passed anyway.** $0.005 looked generous
  for three sentences. One real turn cost **$0.007068** -- 701 output tokens at
  $9/Mtok for about forty words, which is reasoning content, the same asymmetry
  `factory.TRIGGER_PROVIDERS` already records about DeepSeek.

  The turn came back `completed`. The cost check runs at the *next* round's
  checkpoint and a one-round turn has none, so a ceiling below the typical
  single-round cost is not a limit that bites -- it is a limit that fires only on a
  second round, reporting `budget_exceeded` for a cost the first round had already
  passed in silence. This is the same shape as Unit 24's finding about the
  correction retry and `max_tool_calls`, from the other side of the same table.

- **The prompt is at `@2` before its first release, and version 1 broke this
  repository's own rule.** `prompts.py`'s docstring says a prompt may only ask for
  things the code enforces, because "a prompt that asks for behaviour nothing
  checks is a wish". Version 1 asked for what the rule measures and where in the
  application to look next. `verify_within` grounds numbers; it can say nothing
  about either.

  One real turn produced exactly the two inventions that invites. It described a
  `drawdown_from_ref` rule against `prev_close` as tracking "the asset's
  peak-to-trough price decline" -- which is `trailing_high_n`, a reference this
  build refuses outright -- and directed the reader to "order book depth on the
  trading terminal", a surface that does not exist in this product. **Every figure
  in the paragraph was correct and grounded.**

  This is the blind spot `numeric_verify`'s own docstring names under `causation`:
  the number is right and the because is invented. The check cannot grow to cover
  it, so the prompt must stop asking. Version 2 forbids explaining the rule's
  method and forbids naming any screen, page, report or tool, and says outright
  that saying less is correct. The turn after the change stayed inside the body and
  read better for it.

  The honest consequence: the paragraph is thinner than section 1.6's illustration
  promises, and the fix for thinness is to widen `rendered` -- put the reference and
  the rule's definition in the table, where a person can check them and
  `verify_within` can ground against them. Not to ask a model for facts nobody
  verifies.

- **Latency was never the risk.** 3,935ms against a 15,000ms budget inside a
  20-second window. The five seconds of slack for job pickup, flagged in the plan
  as unmeasured, was not the binding constraint on this run. `alert_enrich` takes
  gemini for the same reason: DeepSeek averaged 115s on a real turn, so the better
  reasoner cannot finish inside this trigger's window even once -- and because the
  paragraph is omissible, that would have failed silently.

### The invariant this nearly widened, and the reason no test could see it

ARCHITECTURE section 6 says no real portfolio goes to a model tier that may train
on it, and it names its own enforcement: holdings never enter a prompt, but tool
*results* do -- "a quote list plus an alert state is a portfolio described" -- so
the drivers run as migration 012's seeded user, and `try_agent_turn.py`
"hard-codes that user rather than accepting one". Every driver before this one
does: `chat.py`, `positions.py`, `alerts.py` and the script all carry
`DEMO_USER = 1`.

This is the first driver with nobody to ask. Its subject is whoever owns the rule
that fired, read off the job payload -- **which replaces that structure with a
parameter.** The body it sends is a portfolio described by section 6's own
argument: a symbol, a price, a drawdown, or a metric and its value. The e2e
fixture's firing sent `E2E.BTC / 57575.09 USD / 6.00%` to Gemini for user 900001,
and it was the plan, the review and the whole test suite that failed to notice,
because with one real user the payload is always `1` and everything passes.

That is the shape worth naming: a guarantee that holds by coincidence is
indistinguishable from one that holds by construction, and this one would have
stopped holding the first time a second user existed -- with nothing in this
handler changing, no test failing, and no row in section 8 to send anybody to
look. So `ENRICHMENT_USER` is checked before the client is built, any other id is
`skipped` with a warning, and section 8 has the row now.

`skipped` rather than a fifth status, sharing it with a missing credential: no
model was asked in either case, and the reason lives in the log for the reason
`_status_of` gives -- the payload tells `build_message` what to do, and the
diagnosis belongs where somebody investigating looks. A warning rather than info,
because a notification declining to be enriched over whose it is means the
deployment has grown past what section 6 permits.

### The same lesson, one unit later, on a different sink

Unit 27 recorded "counting a total asserts nothing when the sink is shared" about
MailHog, in `docs/LESSONS.md`, with the reasoning written out. It did not transfer,
and it failed three times in this unit:

1. New contract tests counted `agent_run` rows `WHERE trigger = 'alert_enrich'`.
   They passed once and then failed, because the compose worker had meanwhile
   committed real rows for the seeded user. Now scoped by `trace_id`, which `run()`
   returns for that purpose.
2. `tests/contract/test_schema_contracts.py::test_null_idempotency_keys_do_not_collide`
   counted `WHERE kind = 'enrich_alert_narrative'` and expected 2. It had been
   correct for two units -- **until that kind acquired a real producer.** A
   developer's running worker then made it fail on committed rows. Now scoped by
   traceparent.
3. The `agent_run` writer also created a new foreign-key edge into the e2e
   teardown. `_cleanup` deletes the fixture user last, and a firing now leaves an
   `agent_run` referencing it, so the acceptance passed and its teardown raised
   `ForeignKeyViolation`. Caught by this tier and by nothing else: no contract test
   deletes a user, so the edge was invisible until a teardown met it.

What the lesson was missing is the trigger. As written it is about *how to assert*;
what it needed to say is *when to re-read* -- and the answer is that a table stops
being private the moment the kind of row it holds acquires a production writer. All
three failures are that one sentence.

### Deliberately not built

- **No widening of `rendered`.** Named above as the follow-on, and it is what the
  paragraph needs to be worth more than framing. Held back because it changes the
  mail every alert sends, which is its own review.
- **No change to `verify` or to chat.** `verify_within` is purely additive, and
  `violated()` was left alone on purpose.
- **No retry.** The runner's backoff exists to get transient work done eventually,
  and eventually is past the window: a second attempt spends fifteen seconds
  writing into a row already sent. Every outcome ends in a `narrative_status`
  instead, with the real story on `agent_run`.
- **No zh narrative.** The mail body is English. A second locale is a property of
  the mail, not of this job.
- **No live model call asserted in e2e -- which is not the same as none made.**
  The acceptance asserts the claim that holds either way: the job is enqueued with
  the mail, and the mail arrives whatever the paragraph did. It deliberately does
  **not** assert the job finished -- the mail is sent twenty seconds after it is
  queued and the job races that window on purpose, so requiring a winner would turn
  a documented race into a flaky test. The prose is exercised under
  `ReplayLLMClient`, which is better than a live call and free.

  But the *stack* still makes the call, so `pytest tests/e2e` is no longer free:
  it provokes a real, paid Gemini turn through the worker. That was true for one
  run of this unit's suite and is worth stating before somebody wires this tier
  into CI. The seeded-user guard narrows it -- the drawdown fixture's user is
  refused before the client is built, so only a firing owned by user 1 costs
  anything -- but the trend acceptance is exactly such a firing, and it does.

### Found and left

- **A sent mail can keep `narrative_status: "pending"` forever.** It is the record
  of what was true when the mail left -- a paragraph was queued and had not arrived
  -- and correcting it would mean editing a sent mail. Documented rather than
  tidied.
- **`_metric_mail_payload`'s `Reason` line prints the unrendered metric**, so every
  metric mail states one quantity twice, once as `27.31%` and once as
  `0.27310000`. Harmless for the check, which grounds against what the reader can
  see, but it is the mail being less careful about units than
  `_METRIC_RENDERING` is.
- Still open from Unit 27: `scripts/check_skills.py`'s dead `TOOL_NAMES` import
  (Block 05's), `fixtures/portfolio/demo_txns.jsonl`'s stale header, and
  `README.md`'s "What is not built yet" being stale in about six places. This unit
  falsified none of those bullets and touched none of them.

## Unit 27: the portfolio metric a rule can be about, and a duration that is a round multiple of a day

Block 07 section 1, and the first unit whose design doc was mostly already built.
`portfolio_metric` had existed since migration 011 with **no reader and no writer at
all**; `renotify_on_worsening_by` and `last_notified_metric` had been in the FSM
since Unit 18; `schemas/alert_rule.v1.json` already admitted `metric_threshold` with
`hysteresis_abs`; `services/alerts` already mapped both field names; `store/outbox`
already had the 20-second narrative window section 1.6 designs. What was missing was
a writer, a reader, and two jobs.

So the unit is small in outline -- give the table both halves at once, and let the
existing state machine fire on a portfolio-scoped rule -- and the interesting part is
what that exposed. Writer and reader had to land together: a `portfolio_metric`
writer with no evaluator is the Unit 6b shape this project has now named three times,
and a table of derived numbers nothing consults is the worst version of it, because
the rows look like evidence.

### What the design doc got wrong, measured rather than argued

**The doc's own example rule can never fire on this data.** Section 1.3 uses
`avg_pairwise_corr gt 0.75`. Run against the seeded ledger it is **0.270** -- nine
holdings across five equity sectors, three USD coins and one EUR coin. Seeding that
rule would have produced a demo that looked wired and had never run, which is the
mirror image of Unit 11's finding, where a seeded reference of 61250.10 sat so far
below spot that a 5% drawdown was unreachable. The seeded rule is
`top1_weight gt 0.20`, measured at **0.274**, chosen on structural headroom rather
than on a point estimate: nine holdings give an equal-weight floor of 0.111, and
`fixtures/portfolio/demo_txns.jsonl` asserts lopsidedness as a design property that
Unit 19 kept true against real prices.

**The window stored is not the window designed.** Section 1.2 gives each metric its
own window -- 60 trading days for correlation, 250 for VaR. `get_risk_metrics` has
one, `RISK_WINDOW_DAYS = 365` calendar days, argued in place because a trading-day
count is a per-exchange fact and this portfolio holds both a 24-hour pair and a US
equity. The row records the window actually used (`common_days` came out at 249), and
the consequence is stated rather than smoothed over: a correlation over ~250 sessions
is a smoother estimate than one over 60, so no threshold survives the move unexamined.

**`daily_risk_model` is not in the chain.** The doc has
`daily_bars -> daily_risk_model -> compute_portfolio_metric`. The middle job persists
`vol_estimate` rows, and `get_risk_metrics` computes volatility from `daily_bar` on
the fly -- so building it here would have been a second writer with no reader in the
same unit that was avoiding exactly that. It belongs to report cold-start (section
2.5), where it has one.

**Block 01's prerequisite mechanism did not exist.** `is_kind_done` was written in
Unit 11 and had no production caller; the "re-enqueue 15 minutes later, at most 4
times" sentence lived only in a docstring. What shipped reuses `runner`'s existing
backoff -- 2/4/8/16/32 minutes, about 62 minutes over five attempts, close enough
that a second mechanism would be a parallel path for one job's benefit -- and the
doc's numbers were amended rather than implemented. An explicit self re-enqueue was
rejected for two failure modes it would have added: `enqueue` is
`ON CONFLICT DO NOTHING`, so re-enqueuing under the same daily bucket returns None
and the chain stops **silently**, and `meta.attempts` is per job row and resets on
every re-enqueue, so it cannot count waits.

What did get built is a third outcome. Raising a bare exception lands in `runner`'s
generic clause and logs "job failed" at WARNING -- so a chain waiting forty minutes
for `daily_bars` reads exactly like a handler that is broken, in the log an operator
opens first. `PrerequisiteNotReady` retries identically and logs at INFO, escalating
to ERROR only once it gives up, because a chain that never completed *is* a gap in
`portfolio_metric`.

### What a daily rhythm exposed in a machine that is rhythm-independent

Block 07 section 1.4's proudest claim is that keying the FSM on
`condition_met_since` rather than on a counter means one state machine serves both
rhythms. The claim holds, and this is the first unit to check it rather than restate
it: the same rule driven at a daily and at a minute rhythm fires at the same
**instant**, not after the same number of readings.

Two things follow from the durations being wall-clock, and neither is a defect in the
machine:

**A duration that is an exact multiple of the cadence loses to jitter.**
`cooldown_minutes: 1440` is the doc's value. A daily bucket does not fire at the same
second every day, so a run twenty seconds earlier than yesterday's sees 23h59m50s
elapsed, decides the cooldown has not passed, and sends nothing -- the rule is still
firing and goes quiet for a day, and the symptom reads as a broken state machine.
`max_per_trading_day` is checked **first** and is already the once-a-day control, so
the cooldown only has to be short enough not to fight it. The seeded rule uses 1380,
and a test pins the reason so nobody rounds it back up.

**`sustain_seconds: 0` does not mean "fires on the first evaluation".** `OK ->
PENDING` and `PENDING -> FIRING` are separate transitions whatever the window says,
so two evaluations are needed -- at a daily cadence, two days. The seed migration's
first draft claimed otherwise and was wrong; the claim is now a test. Migration 016
met the same shape from the other side, choosing `sustain_seconds = 60` so its
acceptance would read as three minute evaluations.

### `capability` had no room for a metric

The verdict function was a two-question decision table -- type, then reference -- and
a `metric_threshold` spec carries no `ref` at all. Adding the type to
`EVALUATED_RULE_TYPES` therefore made the *second* question answer
`no_reference_evaluator`: a missing reference reported for a rule whose reference is
not the problem, which is the identical failure the type-before-reference ordering
was written to avoid, one branch further in.

So there is a third question, a fifth verdict (`no_metric_evaluator`), and the closed
set is six. `EVALUATED_METRICS` is deliberately **not** derived from
`PORTFOLIO_METRICS`: one is what can be stored -- every member gets a row, two of
them always carrying a reason -- and the other is what an evaluator can read a number
out of. Deriving one from the other would make a metric evaluable the moment somebody
widened the table's vocabulary, which is the drift `capability` exists to refuse.

**And `evaluability` was asking the calendar about a portfolio.** It composes code
capability with venue coverage, and `market_clock.covers()` needs an exchange a
portfolio does not have. The page had been passing `NO_CALENDAR_FOR_EXCHANGE` for
such a rule, with a comment observing it could never decide anything *because the
rule was refused on its type first*. That is exactly the protection an evaluator
removes: the fabricated token would have started answering "needs a trading calendar"
about a rule that needs no calendar. `calendar_coverage` is now `str | None` and
**None iff portfolio-scoped** is asserted rather than defaulted, because a default
would let the next caller pass `COVERED` and be believed.

### Two absences that are not one, and a fifth that is not in the closed set

Migration 011 got missing-is-not-zero right and had no column for *which* absence, so
`METRIC_UNAVAILABLE_KINDS`' four reasons collapsed into one NULL --
`insufficient_history` means wait, `weights_withheld` means go and look at a price
feed, `no_benchmark` means no amount of waiting helps. Migration 022 adds
`unavailable_reason` and `n_holdings`.

There is also a fifth absence that is not in that set and must not borrow from it: a
metric can have **no row at all**, meaning the job never ran for that day. That sends
a reader to the queue where every stored reason sends them to the data, so `on_date`
omits the key rather than returning a row of nulls. An absent row and a row saying
"absent" are different claims, and only the second is evidence the job ran.

### Three reads that could not be reused, and one that looked reusable and was worse

`minute_rule_targets` joins `watchlist` and `instrument` and types all four instrument
fields as required, because every consumer dereferences all four -- widening them
would push a None check into the staleness threshold, the trading-day lookup and the
mail's symbol and currency, and the first one forgotten is a mail addressed about
"None". `load_states` filters `instrument_id IS NOT NULL`, as its docstring promises.

`states_for` keeps the NULL row and looks like the answer. It is worse than either:
it returns `StateRow`, a **display** type that deliberately drops
`last_notified_metric`, so feeding it to the engine would silently reset the
renotification floor to zero on every evaluation and mail on every run past the
cooldown. A display type is not an engine input.

`upsert_state`, `record_event`, `events_for` and `status_of` all worked unchanged --
the conflict target is `UNIQUE NULLS NOT DISTINCT` and the reads already used
`IS NOT DISTINCT FROM`. Only their `instrument_id: int` annotations were wrong, which
is the kind of lie that costs nothing until somebody trusts it.

### Four smaller things the mail turned up

The drawdown renderer could not be reused, and a branch inside it would have been
four `if instrument is None` checks in a function whose body is one sentence and a
table. Writing the second renderer turned up four things:

- **A metric needs a unit before it needs a mail.** `top1_weight` is a share and
  reads as 27%; `hhi` is a Herfindahl index and 0.17 is the number people quote, so
  rendering it as 17% is a category error producing a plausible figure nobody can
  reconcile. Multiplying by 100 because it was right for the first metric wired up
  is how a unit becomes a bug -- the same asymmetry that made section 1.3 choose
  `hysteresis_abs` over a percentage band.
- **The mail prints the un-normalised number.** An `lt` rule negates both sides for
  the engine, which keeps `last_notified_metric` and a threshold directly comparable.
  Telling somebody their correlation is -0.30 is a number that contradicts every
  other place they can see it, so both pairs are passed separately.
- **`Observed` was the label on two different rows** -- the value and the timestamp --
  so a percentage and an instant read as one field. The second is `As of` now.
- **`sustain_seconds // 86400` renders a one-hour window as "0 day(s)"**, which is
  also what a rule with no window printed. Two different facts, one sentence; the
  line is omitted when there is no window and rendered in the largest unit that does
  not round it away.

The old renderer also had `percent = (reading.severity or Decimal(0)) * 100` -- a
missing number becoming a zero in a rendered sentence, unreachable today because
`decide` only notifies on a severity it compared. It is an assert now rather than an
`or`, on the grounds that a mail is the one artefact a person keeps.

### The acceptance is two tests, and saying which is which is the point

`test_alert_delivery.py` can refuse to enqueue anything and wait for the worker's own
scheduler, because a minute bucket arrives inside a three-minute run and the
scheduler deciding to run is one of the seams. A daily bucket does not arrive inside
a test, and waiting until tomorrow is not a test. So the claim splits: one test that
the scheduler produces both new kinds **and stamps them with a trading day**, and one
that drives the two handlers directly through firing, exactly one mail, the trace
chain and the ack. Neither half alone is the acceptance.

**The mail half was wrong the first time, and passed.** It counted total messages for
the demo user's address and found a mail from an hour earlier -- so it drove the whole
chain, checked none of it, and finished in half a second. `test_alert_delivery.py` can
count totals because its scenario invents an address per run; this one mails the
seeded user, whose address is shared with every previous run and with the manual
runbook. It records the message ids first and counts only new ones, and now takes 49
seconds, which is the outbox's own 20-second narrative window plus the sender's
30-second cadence.

A contract test made the same class of mistake in the other direction: it asserted
which of two rows was newest, on a developer database that had by then acquired a
genuine row from the nightly chain dated after the test's own. Its dates are in 2099
now, because deleting the real rows would make the next manual check of the demo
silently wrong.

### Measured

Driven against the live stack rather than reasoned about:

- `portfolio_metric` has eight rows for one day, each with a value **or** a reason.
  Six real: `avg_pairwise_corr` 0.270, `hhi` 0.170, `top1_weight` 0.274,
  `portfolio_sigma_ann` 0.184, `var95_1d` 0.0195, `es95_1d` 0.0288, over 249 common
  days. Two `no_benchmark`.
- The seeded rule reached `PENDING` then `FIRING` across two evaluations, queued one
  mail, and MailHog received exactly one, whose subject reads "Largest single holding
  is above its threshold (27.43%)" rather than anything about a reference.
- `alert_event` carries `observed_price` NULL and `observed_metric` 0.27427825 on both
  transitions, with `instrument_id` NULL -- a metric is not a price, and putting it in
  the price column would place two kinds of number in one field.
- One `X-Trace-Id` greps out both transitions and the mail.
- The ack answers over HTTP on its own route: `acknowledged`, then
  `already_acknowledged`, then `unknown_rule` for a key that does not exist. Posting
  the **form's own action id with no `Next-Action` header** returns 303 to
  `?rule=...&scope=portfolio&ack=acknowledged`, and the state is `ACKED`.

### Deliberately not built

- **No `enrich_alert_narrative`.** Section 1.6's LLM increment is explicitly the
  omissible half, and it needs a job kind and the `alert_enrich@` prompt namespace.
  Its 20-second outbox window already exists, which is what makes deferring it safe
  rather than merely cheap.
- **No `vol_estimate` persistence.** See above; it belongs to report cold-start.
- **No per-account metrics.** `portfolio_metric`'s primary key is
  `(user_id, metric_date, metric)`, so a per-account row has nowhere to go. A
  per-account trend alert needs a column before it needs a job.
- **No rule creation.** Still blocked on whether a rule belongs to a user or to an
  account. The demo rule arrives by migration, which is migration 016's precedent.
- **`beta_vs_benchmark` and `benchmark_sigma_percentile` stay unimplemented**, and
  they are the live cases for the new verdict rather than a gap in it: `SPY` is an
  instrument row with no bar alias, so no amount of waiting produces a benchmark
  series.

### A downgrade that made a row unreadable

Testing the migration pair's downgrade -- which had been written and never run --
turned up the one defect in this unit that a green suite could not have found.

Dropping `unavailable_reason` and re-adding it leaves any NULL-`value` row with a
NULL reason, and that pair is exactly what `StoredMetric` refuses to construct. So
the row does not become uninformative, it becomes **unreadable**: `on_date` raises
instead of answering, for the whole day. Measured on the developer database, where
the two `no_benchmark` rows came back stripped.

Nothing produces such a row on a fresh deployment, because the table had no writer
before this unit -- which is exactly why it would have gone unnoticed until
somebody experimented with a downgrade. 022's upgrade now backfills
`reason_not_recorded`, deliberately **not** a member of
`METRIC_UNAVAILABLE_KINDS`: it says something about this table's history rather
than about the data, and re-running the job replaces it with the truth. Naming the
state is what tells a reader that is worth doing.

The general shape is worth keeping: *adding a nullable column can create a state an
existing reader rejects*, and the reader is the thing to check when writing the
migration, not the schema.

### Found and left

- **`scripts/check_skills.py`'s tool-name drift check is dead.** It imports
  `TOOL_NAMES` from `app.agent.tools`, which exports nothing, so
  `load_toolset_names()` returns None and the gate reports "toolset registry absent"
  although Block 03's registry has existed since Unit 8. The message is honest and the
  condition is wrong. Block 05's to fix, and the gate is skipped entirely until then.
- **`fixtures/portfolio/demo_txns.jsonl`'s header is stale.** `what_it_folds_to` says
  BTCUSDT 0.63 (it folds to 0.47) and ETHUSDT 5.5 (3.5), and omits MSFT, so its
  "AAPL 33% / BTC 20% / NVDA 14%" is not reproducible -- measured `top1_weight` is
  0.274. The *property* it asserts still holds and is what the seeded threshold rests
  on, but the numbers should not be cited.
- **`README.md`'s "What is not built yet" is stale in about six places** -- REST
  providers (Units 11/19), `/v1/alerts` and the ack (18), risk metrics (23), "four of
  six pages" is now one, trading-day counting (26b). Only the two bullets this unit
  falsified were corrected; a tracked file claiming less than the code does wants its
  own pass rather than a rewrite smuggled inside a feature unit.

## Unit 26b: counting sessions, and a stand-in that was three rules sharing a name

The day-count half of `market_clock`, and the unit that retires the stand-ins 26a
and 26a-2 left behind. Two functions -- `sessions_between` and
`last_settled_session` -- and the four things they were supposed to fix turned out
to be one fix, one split, one reclassification and one deliberate gap.

`previous_trading_day` was named in the plan beside the other two and is **not
written**. It acquired no caller, and `sessions_between(x, d, d + 1) == 0` answers
the same question for anybody who needs it before then. Shipping it would have
been the Unit 6b shape this project has now named three times.

### The test that plan step 4 owed and never landed

`services/alerts.py` refuses a reference bar past the age limit, and nothing
exercised it. The one file that mentions the constant says why: the `day_open`
cases pin their day in the past so they do not drift with the wall clock, and a
closed range has no reference age to guard. `prev_close` could not do that, so
nobody wrote the case -- and the branch could have been deleted with every other
test staying green.

It landed first, against **current** behaviour, on both sides of the boundary. A
test written after the change would be a test of the change rather than of the
rule. It flipped in the next commit and nothing else did, which is the whole value
of writing it first.

### The unit was the defect; the number only followed

`REFERENCE_MAX_AGE_DAYS` was fourteen calendar days, and fourteen was never a
tolerance for a broken poller. It was the length of the longest closure an
exchange may legitimately take, spent entirely on not mistaking a holiday for a
failure. `COUNT_CASES` states what that costs in one line: Shanghai over Spring
Festival week is five weekdays and **zero** sessions, so the whole budget went on
the confound and nothing was left for the thing being guarded against.

Counting sessions removes the confound, so the number can be set from the failure
instead. `daily_bars` runs once a night, so `REFERENCE_MAX_MISSED_SESSIONS = 3`
reads as "three consecutive nightly runs delivered nothing" -- a broken feed
rather than a blip. `CATCHUP_DAYS` is seven, so a poller back inside its own
catch-up window repairs the reference and alerting resumes without help.

`CLOSE_MAX_AGE_DAYS` stays fourteen calendar days and is **named in place** as the
one remaining stand-in. What blocks it is not the calendar: `close_within_window`
takes an age in *seconds*, and no number of seconds becomes a session count.
Changing that signature reaches `freshness`, `StalePolicy.judge`, both
`display_freshness` callers and `price_points`; and past all of it XSHE keys both
threshold tables with no captured calendar at all, so the calendar-day rule
survives underneath as the fallback whatever else happens. The change adds a path
beside the constant rather than removing it.

The two are now in different **units**, which is a better guarantee against
aliasing than the comment asking for it ever was.

### The payoff from keeping coverage a precondition

Only the *reference* day can be uncovered at the call site, because `evaluability`
settled the target's day before `_read` ran. That is 26a-2's structural decision
paying off one unit later, in a place nobody designed it for.

The adversarial case landed with the branch, and the first attempt at it was wrong
in an instructive way. A bar dated `valid_from - 1` is **countable**: the count
starts the day *after* the reference, so the range begins on `valid_from` itself
and comes back with a number -- 751 sessions, refused for being over the limit
rather than for being uncountable. The uncountable set is one day narrower than
"before the capture", which is right and is not visible from reading the call.
Both sides asserted.

### `ingest_poll.yesterday` split, and could not have moved

The plan said it becomes the last settled session per exchange. The caller list
refuted that before any of it was written: of five callers only the fetch bound
has an exchange to ask about. `job.trading_day` is one column, and
`services/portfolio`'s two `as_of` defaults are for a portfolio that spans venues,
where "the exchange" does not exist to be named.

So `_fetch_bound` asks `market_clock.last_settled_session` **per instrument**
rather than per source. A source is not a venue -- one Alpaca key already serves
XNAS and XNYS -- and the exchange lives on the instrument rather than being
derivable from the provider's name, which avoids inventing the source-to-exchange
mapping `health/stream_status.py` is still waiting on.

`settled_utc_day` is the rest, renamed so it stops reading as leftover and
documented as **not** a stand-in. Folding it back into `last_settled_session`
would be adding a parameter to a function whose value is not having one, which is
exactly what 26a-2 recorded one unit earlier.

**No bar moves.** A provider asked about a shut day returns nothing, so the change
is to the shape of the request rather than to the data -- on a Monday the run
stops asking Alpaca about Saturday and Sunday. What does change is that the rule
is right at any hour: after the 20:00Z summer close it lets today through, which a
UTC D-1 bound could not do whatever time it ran.

`fx_through` is retired from the list by **reclassification, not by work**. The
ECB fixes on TARGET working days -- a payment-system calendar with no sessions, no
venue and no half-days, which is not what the capture holds. It was never waiting
on this module, and the landing row was wrong to list it in the same way it was
wrong to omit a sixth. One paragraph; no TARGET calendar.

### Two defects found in review, neither caught by a gate

The scheduler comment called `settled_utc_day` the run's *upper bound* over the
per-instrument bounds. It is not. At 00:00 UTC every venue's last close is behind
us so D-1 sits at or above all of them -- but that is a property of the hour, not
of the rule. Move `daily_bucket` to 22:00 UTC and XNAS's bound becomes today while
the stamp still answers D-1, a run reaching past its own stamp. Inert now, and the
sentence is what would have gone stale silently the first time the cadence moved.

`test_the_horizon_itself_is_countable` asserted `>= 0` on a count. True of every
possible return value: it would have passed for a function that always answered
zero, and with the coverage check deleted. The name promised something the body
never checked.

### Measured against the running stack

The worker was rebuilt and both directions observed, then the database restored.

- Healthy path, new rule: `evaluated: 1, transitions: 0, insufficient: 0`. The
  live `prev_close` rule still produces a reading.
- Reference aged by deleting four days of `daily_bar`: `INSUFFICIENT_DATA`, reason
  `reference bar of 2026-08-14 has 4 trading sessions after it, over the 3-session
  limit`.
- Bars re-inserted from a CSV taken before the deletion, and diffed: identical.
  The alert returned to `OK` on the next evaluation.

Two residues, stated rather than hidden. The worker container runs a new image,
and the check appended `OK -> INSUFFICIENT_DATA -> OK` rows to `alert_event`,
which is append-only and correctly not deleted.

The seeded instrument is CRYPTO, where a session count and a calendar-day count
differ only by a constant offset -- so the live check cannot tell the two units
apart, and does not claim to. What proves the unit changed is `COUNT_CASES`, and
the fetch-bound contract test that runs two venues through one source and asserts
two windows.

### The lesson, which is about stand-ins rather than calendars

Enumerate a stand-in's callers before deciding what it becomes, and ask which of
them can supply the new input. The ones that cannot are not waiting on the module
-- they are a different rule that was sharing a name. Counting `yesterday` and
`fx_through` among "four day-count stand-ins" made the row look like one problem
with four instances, and it was four different things.

## Unit 26a-2: the calendar decides what can be evaluated

Unit 26a introduced `market_clock` and deliberately changed no verdict. This is the
half that changes them, and splitting the two is the only reason this diff can be
read: everything in it is behaviour.

**The split paid for itself before any of it was written.** The plan had per-exchange
`trading_day` riding inside the unit whose headline was "introduce a module". It
reaches `close_before(instrument, trading_day)`, so at 00:30Z the XNYS session day is
the previous date and `prev_close` starts reading a reference one session older -- a
live change to the only alert rule this build actually runs, arriving in a commit
nobody would have reviewed for that.

### The design changed under review, and the reason generalises

The plan put calendar coverage into `capability` as a third parameter. That is wrong,
and the argument against it is one this project had just made in the opposite
direction: Unit 26a's commit message defended `capability` as *a decision table over
what the codebase has written*. A verdict computed from a captured artefact and
today's date is not that. It would move when nobody changed any code.

So coverage is a **precondition of the target**, not a test inside the rule verdict.
`capability(rule_type, reference)` answers from the rule alone, `market_clock.covers`
answers separately, and `evaluability` composes them. Both callers go through the
composition, so the ordering between the two questions -- code first, because
`cost_basis` is refused on every venue and asking the calendar first would blame a
venue for a gap in our own code -- lives in one place rather than in `_read` and
`get_alerts` separately.

### The thing the plan had wrong about scope

`SESSION_SENSITIVE_REFERENCES` named `day_open` as the one reference needing a
session, and the plan assumed coverage would gate only that. It gates everything.
`prev_close` reads `close_before(instrument, trading_day)`, and the trading day is
exactly what an uncovered venue cannot supply -- `alert_state.trading_day` is NOT NULL
and the state machine rolls over on it. A `prev_close` rule on a venue with no
calendar would have to invent a day, which is the stand-in this unit removes.

The constant is deleted rather than emptied. There is no distinction left for it to
carry, and an empty tuple would read as a list somebody forgot to fill in.

### Five verdicts, and the two that will be re-merged by somebody tidying

`reference_needs_clock` now means "no captured calendar for this venue" -- XSHE, where
`exchange_calendars` has no calendar at all and no amount of re-running produces one.
`no_calendar_for_day` means the capture exists and reached its horizon, fixed by
running the script again. Same chip, different sentence, different person to go and
talk to. That is the fourth time this project has split a refusal that a single label
had collapsed.

`reference_needs_clock` kept its name and its copy. The name now reads as being about
the reference and is about the venue, which is a real wart -- kept because "Needs a
trading calendar" is accurate under both meanings and points at the same fix, and
renaming a rendered token costs a coordinated change across the wire, both catalogues
and three documents that describe history, for no behaviour.

`_SKIP_MESSAGES` is looked up **inside** the log call, so a verdict added without a
sentence raises where the exception escapes the per-target handler and kills the whole
evaluation -- one unsupported rule becoming a dead job. Asserted at import *and* in a
test, and neither is redundant: `python -O` strips the assert and CI does not run the
worker.

### A guard that became impossible instead of merely passing

`store/bars.day_open` is `first_bar_in` and takes two instants. Its old docstring
argued at length that a bare `date` in the predicate would be widened by Postgres
using the session TimeZone, so the window would move with whatever the connection
inherited. There is now no date to widen. The contract test that set
`America/New_York` and checked the 00:30Z bar survives, with its docstring rewritten
to say the guarantee moved from "we send timestamps" to "we cannot send anything
else".

`store/` also stops holding calendar knowledge, which is the stated layering rather
than a preference: load, call domain, return.

### The trading day, and a constant that measurement removed

`trading_day_of` walks back to the last session that has opened. **Monotonic
non-decreasing by construction**, and it has to be -- the state machine rolls over on
a difference and zeroes `fire_count_today`, so a definition that stepped backwards
would reset the daily mail cap twice in one day. Walked hour by hour across two
fortnights containing a weekend, a US holiday, the DST transition and an ordinary
session boundary.

The walk is bounded by `valid_from` rather than by a maximum-closure constant, and
that is not fastidiousness. The longest gap in the captured data is **11 days** --
XSHG over Golden Week 2023 -- and every plausible guess at "the longest a market can
be shut" was seven. The measurement is pinned as an invariant in
`test_calendar_data.py` so a re-capture with a hole shows up there rather than as a
slow walk somewhere else.

`acknowledge_alert` keeps its own `datetime.now(UTC).date()` and is annotated rather
than changed. That branch runs only where no state row exists, so the value is never
persisted and has nothing to disagree with -- computing it properly would mean loading
an instrument to reach its exchange, and letting an acknowledgement fail because a
capture reached its horizon, for a field that says nothing. It is the one remaining
`.date()` on this path and the comment says why it is not a stand-in.

### Measured against the running stack

There is **no `day_open` rule anywhere in this deployment** -- the single seeded rule
is `prev_close` on BTCUSDT -- so the headline claim is exercised by tests and by one
hand-seeded check, not by anything running. Saying that is the difference between a
verified change and a claimed one.

The check: a `day_open` rule and an XNAS watchlist entry inserted by hand, the worker
rebuilt, then both removed. Before this unit that rule was skipped as `unsupported` on
any equity. After: `evaluated: 4, unsupported: 0`. AAPL reached INSUFFICIENT_DATA with
`no last price (cold Redis or the key aged out)`, which is the classification flip the
unit is about -- from "wait for somebody to write code" to "the feed is not
delivering" -- and Finnhub genuinely is not connected. The crypto pair produced a real
severity through `sessions()` and `first_bar_in`, which the counters show: `insufficient`
was 2 and both were the AAPL rows.

### The risk carried from the plan turned out to be inert, and that is a measurement too

The plan warned that deploying this causes a one-time rollover -- every `alert_state`
row whose stored day differs gets `fire_count_today` reset and emits a `RESOLVED -> OK`
event the calendar did not cause -- and that `outbox.dedup_key` hashes `trading_day`,
so an alert that already mailed today could mail again. It advised deploying during a
US session.

The database says otherwise: one `alert_state` row, on CRYPTO, where `trading_day_of`
equals the UTC date by construction. The warning was sized against a risk this
deployment does not have. It stays written down because it is real for any deployment
with an equity alert, but the deploy-timing advice is withdrawn.

## Unit 26a: sessions, captured once rather than depended on

`market_clock` was deferred four times, and never because the calendar was hard. It
was deferred because `exchange-calendars` costs a measured +198MB (315MB -> 513MB)
and had zero consumers, and because the obvious alternative rots: A-share holidays
are announced yearly by the State Council with no derivable rule, which is the same
class of risk this project already flags as its worst. Block 01 closed the question
by accepting the cost and raising the image budget.

**A decision recorded as settled had a third option nobody had priced.** Run the
library once, in a dependency group neither CI nor the image installs, and commit
its answers. Measured after: the backend image reads **320MB** by `docker image ls`
-- the same method the 315MB and 513MB figures were taken with -- and `pandas`,
`numpy` and `exchange_calendars` are all absent from it, checked by importing
inside the running container rather than by reading the Dockerfile.

The reason that is not just the rejected hand-written calendar in disguise is
`VALID_THROUGH`. It is **read from each calendar's own `last_session`, never
chosen**, and past it the module refuses rather than extrapolating. Rot becomes a
loud failure with a named fix instead of a quietly wrong holiday.

**Choosing one horizon would have been wrong by a year and a half.** The US
calendars reach 2027-08-19; XSHG stops at **2026-12-31**, because the library
declines to claim holidays nobody has announced yet. A flat two-year horizon --
which is what the plan said before the first run -- would have emitted confident
2027 A-share trading days that nothing stands behind. The measurement is the whole
argument for reading the bound instead of picking one.

### The open question, answered after two years

`docs/blocks/01-infra-scheduling.md` carried `[Unknown] does exchange_calendars
model the XSHG lunch break -> must measure` under "still open" since Unit 1. The
entire multi-session requirement rested on it. **It does**: the schedule carries
`open / break_start / break_end / close`, and XSHG resolves to `01:30-03:30,
05:00-07:00` UTC, XHKG to `01:30-04:00, 05:00-08:00`.

Three things came out of the same run that nobody had asked about:

**`XSHE` does not exist.** `get_calendar("XSHE")` raises `InvalidCalendarName`;
Shenzhen is not a separate calendar there. It keys both `staleness` threshold
tables and has no instrument row, so it is now the first real
`no_calendar_for_exchange` -- and pointing it at XSHG to close the hole would have
been an assumption wearing a measurement's clothes.

**A Hong Kong half-day is not shaped like a US half-day.** The US shortens its one
session (`14:30-18:00`); Hong Kong finishes the morning and never reopens
(`01:30-04:00`). A renderer assuming "half-day means one short range" would be
right about exactly one of them. Neither half-days nor DST appear anywhere in this
project's design documents, and both are correct here only because the capture
stores each date's bounds **already resolved to UTC** -- a local-time template plus
a timezone would have got both wrong, and would have needed `tzdata` as a direct
dependency to get them wrong with.

**XNAS and XNYS are byte-identical to ARCX**, so they alias and the file is 86KB
rather than about 250KB. That equality is *checked at capture time*, not assumed:
ARCX and XNYS are separate venues, and one early close either did not share would
drop it out of the alias map and give it its own sessions.

### The generated file with no drift gate

`app/domain/calendar_data.py` is the only committed generated file here that cannot
have one. `openapi.json` and `frontend/lib/api-types.ts` both close that hole by
re-running their generator; this one's generator needs the library that is
deliberately not installed. **So the substitute is a first-class deliverable, not
tidying:** structural invariants plus known answers, no third-party import. The
load-bearing one is that **no session crosses midnight UTC**, because the encoding
is minutes within one UTC day and a venue that straddled it would be silently
truncated rather than refused.

`CRYPTO` is therefore answered **by rule and never captured**. Its session ends at
24:00, which is the next date. Written as `00:00-23:59` it would leave a one-minute
hole every day for `session_containing` to fall into; enumerated at all it would be
1,825 identical rows of noise. `is_continuous` short-circuits ahead of the table,
which is also what `services/alerts.CONTINUOUS_EXCHANGES` used to be.

Expiry is deliberately **not** a test. `valid_through > today + 90d` turns the suite
red on a date nobody chose; the refusal is loud at runtime instead, and it reaches
the agent's environment segment as `XSHG unknown (beyond_valid_through)` rather
than as `closed`. Reporting "we cannot say" as "shut" would put a confident
falsehood in front of the model, which is missing-is-not-zero on the one surface a
person reads.

### The scope split, and the acceptance criterion that proved it

The unit was planned to include the payoff -- teaching `day_open` to read the
session window, so rules stop being refused on US equities. It does not, and the
line is `alert_engine.capability`'s third parameter.

**Keeping it a bool changes no verdict; making it a coverage token changes three
exchanges.** With the bool sourced from `market_clock.is_continuous`, every seeded
instrument resolves exactly as before, and the acceptance criterion is that the
four alert test files pass **unedited** -- 106 tests, `git diff tests/` empty. That
is a criterion a mistake fails, which is the only kind worth writing down.

The half that was cut is larger than it looks. Per-exchange `trading_day` reaches
`close_before(bar_date < %s)`, so at 00:30Z the XNYS session day is the previous
date and `prev_close` starts reading a reference one session older -- a live change
to the only alert rule this build runs, which would have ridden inside a diff
titled "introduce a module".

`capability` also **kept** the bool rather than importing the module, and that is a
decision rather than inertia. It is a decision table over what the codebase has
written; a calendar lookup inside it would make the verdict depend on captured data
as well as on code. Capability must not move when data does -- the same conflation
`docs/LESSONS.md` records costing a debugging session, when one rule came back
`unsupported` or `INSUFFICIENT_DATA` depending on whether a price was in Redis.

### Two things found while checking, neither of them this unit's subject

**`ARCHITECTURE.md` was wrong about what depends on the trading day**, and
`DEPENDENCIES.md`'s landing row never named it at all. `services/alerts.py`'s
`trading_day = moment.date()` is a **sixth** stand-in and a *third* day rule --
today in UTC, where `yesterday()` is D-1 and `fx_through()` is today-for-FX -- and
it is a bare `.date()` where both of those normalise with `.astimezone(UTC)` first,
pinned by nothing. The docs said the daily notification cap was its only consumer.
The FSM's trading-day rollover reads it too, zeroing `fire_count_today` and emitting
a `RESOLVED -> OK` event, and `outbox.dedup_key` hashes it -- so changing what it
means can re-fire an alert that already mailed today. `acknowledge_alert` computes
it a second time from an instrument whose exchange it never loads. That is two
definitions of one date rule, the shape this codebase has been bitten by four times,
and it is now written down where the next person will meet it.

**`check_all.py` reported `PASS` for an e2e run whose only real test was skipped.**
MailHog was not up, so `test_one_drawdown_produces_exactly_one_mail_across_the_stack`
skipped and pytest exited 0; the gate finished in 3.6s against a documented three
minutes and printed green. The file's own header argues that `SKIP` and `PASS` must
be distinct outcomes, and it is -- for the checks `check_all.py` runs itself. It
cannot see a skip **inside** the pytest it shells out to. Not fixed here, because it
is not this unit's subject; recorded because a gate that reports a skipped
acceptance as a pass is the exact failure that file was written against.

### Deliberately not built

Trading-day counting: `sessions_between`, `previous_trading_day`,
`last_settled_session`. They have no caller until the four day-count stand-ins are
retired, and shipping a pure function with nothing calling it is precisely the shape
Unit 6b already paid for.

`providers/base.expects_continuous_ticks` and `health/stream_status.py` stay
abstaining. Making silence session-aware needs `StreamStatus` to carry the exchanges
a source covers, and that record is per-source and published to Redis -- a schema
change to a live record, where a running streamer and a redeployed probe disagree
during rollout. It is a health-semantics unit with no dependency on this one in
either direction. `stream_status.py`'s comment was amended anyway: it said the gap
closes "with the first caller that genuinely needs it", and once the module exists
that sentence is a to-do rather than an explanation.

`risk_model.TRADING_DAYS_PER_YEAR = 252` stays. It is an annualisation convention,
not a calendar lookup, and replacing it with a per-exchange count would make a
portfolio's sigma depend on which venues it happens to hold.

## Unit 25: the trigger picks the provider, and a smoke test that measured the wrong thing

Unit 24 set one global default provider from a `"Say hi"` request with the tool block
attached: `deepseek-v4-flash` 0.94s against `gemini-3.7-flash`'s 43.74s. That reading
was correct about the request and wrong about the product, and the correction is the
only thing in this unit worth remembering.

**A smoke test measures the connection. It cannot measure a turn.**

| | wall | output tokens | inside chat's 45s / its ceiling |
|---|---|---|---|
| `deepseek-v4-flash` | 115.0s | 16,824 | no |
| `gemini-3.5-flash` | 8.9s and 21.9s | 1,565-3,825 | yes, verification passes |

The cause is not verbosity: the answers are 2.6-3.6k characters either way. One
DeepSeek round spent **8,285 output tokens to produce 3,641 characters**, so about
seven eighths of its output budget went to reasoning content -- which counts against
`max_tokens` and against the wall clock, and which the client discards between
rounds. A one-word answer needs no reasoning, so the smoke test could not see any of
it. The shipped default could not answer a multi-part risk question at all.

### Why `trigger` was the axis, and what was rejected

Asked to choose, the answer was to keep both providers and select per question. Two
shapes were rejected before the third:

- **Classifying the question text.** A keyword table is the general-purpose
  expression evaluator this project refuses twice over, and a model call to decide
  which model to call doubles the latency the change exists to cut.
- **One default plus a hand-edited override.** That is what already existed, and the
  measurement that invalidated it had to be chased through three files that each
  repeated the provider name.

`trigger` was already the axis. It reaches both drivers, `scripts/try_agent_turn.py`
has always parsed `--trigger`, and `budget.PRESETS` is already a table keyed on it
whose `report` and `eval` rows have no live driver either. So `TRIGGER_PROVIDERS` is a
second dimension on an existing key rather than a new mechanism, which is what keeps
it clear of the rule against speculative abstraction -- and the drift guard is that
its key set must equal `PRESETS`', because a trigger needs a budget *and* a provider
and neither table can see the other.

`eval` maps to `None`, which is an answer rather than a gap: an evaluation whose model
can move is not comparable with the run it is measured against, exactly why
`PRESETS["eval"]` carries `max_compactions=0`.

Three smaller decisions fell out of it. `resolve` is pure, so the whole precedence is
assertable with no credential and no socket. `build_client` takes `trigger` as a
required keyword, because a default of `chat` would let the report driver inherit
chat's provider silently -- and `try_agent_turn.py` had been doing a version of that
for two units, parsing `--trigger` and building a client that ignored it. And
`LLM_PROVIDER` joins `LLM_MODEL` in defaulting to empty, so the three override
surfaces stop repeating a name they can disagree about.

`gemini.DEFAULT_MODELS` is now ordered by what can finish rather than by capability.
The head is what `LLM_PROVIDER=gemini` alone resolves to, and 43.74s cannot serve
45,000ms. `gemini-3.7-flash` sits last and stays priced: the fallback triggers on 429
and 5xx only, so it is reached exactly when both faster models are refusing, and there
a slow answer beats none.

### Verified by running it, five ways

Which is the only method that has found anything in these two units:

- default chat turn -- `completed`, verified, 10.6s.
- the three-part question that could not answer at all -- `completed`, verified,
  25.4s.
- `--trigger report` -- DeepSeek, `completed`, verified, **19,489 output tokens** and
  137s. It would have truncated at every round against the old 4,096 ceiling, which is
  what makes the ceiling raise part of this unit rather than a separate knob.
- `--trigger eval` with nothing configured -- refused, naming `LLM_PROVIDER`.
- `LLM_PROVIDER=deepseek` on a chat turn -- `completed`, verified. "Keep both" is a
  real claim and this is the assertion of it.

### The mutation that survived, and was my method rather than the code

Six mutations, and one reported SURVIVED. It was stale bytecode. **A `.pyc` records
the source mtime as an integer *second* plus the size**, and reordering three strings
in a tuple preserves the size exactly -- so a mutate / run / restore cycle that fits
inside one second leaves bytecode Python trusts forever. It poisoned `gemini.pyc`, and
the poisoning was invisible in the obvious place: `inspect.getsource` read the fresh
file off disk and printed the new order while the loaded module held the old one.

The runner now sets `PYTHONDONTWRITEBYTECODE`, and all six are killed. Worth checking
against the earlier record rather than assuming: every mutation in Unit 24 changed
file size, so none of those results is affected. The general lesson is narrower than
"clear your caches" -- it is that a *size-preserving* edit is the one that defeats
timestamp invalidation, and reordering, renaming to the same length and swapping two
literals are all size-preserving.

### One measurement that revises Unit 24b

Unit 24b recorded Gemini's cost as an upper bound because an 18,801-token prefix came
back with `total_cached_tokens: 0`, and `gemini.py` records the underlying question --
whether `total_input_tokens` already includes cached tokens -- as open, needing one
recording with a cache hit. **A cache hit has now been observed**: run 1681 reports
`tokens_cached: 2012`, and run 1683 on DeepSeek reports 22,144.

The per-round breakdown says more than the total did, and it points **towards** the
reading already implemented rather than against it. Run 1681's hit was on round 3, not
across turns: round 2 reported 4,287 input and 0 cached, round 3 reported 4,375 input
and 2,012 cached. Round 3's prompt has to contain round 2's answer, which was 1,372
output tokens, plus the repair instruction. Under "input excludes cached" round 3's
prompt is 4,375 + 2,012 = 6,387, so it grew by 2,100 -- about right for that answer plus
the repair. Under "input includes cached" it grew by 88, which cannot hold a
1,372-token answer. So cached tokens really do look like a separate addend, which is
what `cost_of` already assumes.

Stated as evidence and not as a settled question, because it is an inference from one
turn's token deltas and `gemini.py` asks for a captured recording. What it does remove
is the worry in the other direction: if the reading were wrong the arithmetic would
charge cached tokens at 1.1x instead of 0.1x and every Gemini cost would read high.
It does not, so the measured figures stand -- $0.063 and $0.069 for those chat turns are
real, and they are high because the cache mostly did **not** hit (run 1682 read 0 cached
across all three rounds, on prompts over 8,000 tokens). Google's implicit cache is best
effort, so intermittent is the expected behaviour rather than a fault.

The consequence for this unit is narrow: no cost ranking between the two providers is
asserted anywhere, including in the test docstring that used to imply one.

## Unit 24: two defects that withheld a correct answer, and a budget that could not stop its own request

**Unit 24: the sweep.** No features. Four defects, each its own commit, and every
one of them invisible to the twelve gates -- which were green before the unit
started and green after every commit in it.

**Two false positives in `numeric_verify`, and both were punctuation.** Run 1091
wrote a correct answer and it was withheld. That is the **fifth** time, and every
previous time the cause was a prose shape nobody had seen yet; this time it was a
prose shape nobody had *punctuated* yet, which is worse, because the same sentence
passed or failed depending on whether it ended in a full stop.

The date defect turned out to be two. `_NON_FINANCIAL` had no English month-name
pattern at all -- the ISO pattern needs the hyphens -- so the **day** of
"Aug 18, 2026" was extracted as a quantity in every spelling and both orders. And
the bare-year guard was `(?![\d.,])`, which excluded a year followed by any "." or
",", so a year ending a sentence or a clause was never masked at all. My own first
account of this was wrong in an instructive way: I reported the year leaking and a
second reading of the code reported the day leaking. Both were right, about
different strings, and only probing the two side by side showed that the trailing
full stop was the variable.

That guard cannot simply go, and its own comment says why: without it `\b` treats a
decimal point as a boundary, masks the leading four digits of "1900.01" as a year,
and leaves "01" to be checked -- every price between 1900 and 2099, found by a
property test. Two correct requirements in direct conflict, until the question is
put the right way: ask whether a **digit** follows the separator, not whether a
separator follows. "1900.01" has one and is a number; "2026." does not and is a
year.

**The second false positive is a shape the grammar genuinely cannot express.**

    About $30,000 of the $100,000 total[t1:...market_value][t1:total_value]

`split_annotations` records an offset into the cleaned text, so two adjacent
markers get the identical offset, and `_attach` hands both to the nearest preceding
number with nothing marking it as claimed. The prompt asks for the marker
"immediately after" its number; a model citing two figures in one clause stacks
both at the end, which is how a person writes a citation.

The fix stays inside `_bind`'s own rule -- decided by what the marker points at,
never by distance -- because the observation is arithmetic rather than positional:
two refs resolving to **different** values cannot both be claims about one number.
At most one is, nothing says which, so the provenance is ambiguous rather than
wrong and the number reverts to the whitelist, which still checks it. Dropping a
citation moves a number to a different check, never past one, which is the property
that makes this safe rather than lenient.

Mutation testing, 8/8, and it earned its keep three times: it found that **both**
exemptions on that rule were untested (refs that agree must be kept; a group
holding an unresolvable ref must be kept whole and fail, or a fabricated citation
is excused by standing beside a disagreement), and it found a comment in this very
change asserting a benefit nothing checked -- the `\b` after a month name, without
which `Mar(?:ch)?` reaches the "Mar" in "Market" and "Decreased 3.2%" masks
"Decreased 3" and leaves ".2%", so the claim silently becomes 0.2.

Zero verdict change across the 88 pre-existing cases, and the proof is not the new
tests: run 1091's recorded prose, replayed against its own recorded tool results,
now verifies.

**A 45-second budget that could not stop a 60-second request.** Reported as a
Gemini ReadTimeout, and the network was ruled out by measurement first -- DNS and
TCP in 0.02s, a plain GET returning 403 in 0.21s, no proxy. Two independent things
were wrong, and the interesting one is ours.

`budget.violated()` runs at the top of the loop, deliberately, so that a turn which
runs out always has a complete response in hand. The direct consequence had gone
unnoticed: nothing bounded the await in the middle, so the client's own HTTP timeout
decided when a slow provider ended the turn -- and that timeout was not the number
it looked like, because `httpx.AsyncClient(timeout=60)` applies 60 **separately** to
connect, read, write and pool, and `_post` retries a 5xx once, so one `complete()`
could spend 121s inside a 45s turn. The figure was known: the comment directly above
`REQUEST_TIMEOUT_SECONDS = 60` says "the wall-clock budget is 45s".

`Budget.remaining_ms` is the one figure in that class that looks forward -- every
other limit bounds something already consumed -- and `core` wraps the model call in
`asyncio.timeout` with it. In the loop rather than on the seam, because `LLMClient`
is narrow on purpose and a provider client has no business knowing about budgets.
And `budget_exceeded`, never `model_error`: the provider did nothing wrong, and
filing it under the model sends somebody to read a status page for a limit that is
ours.

**Review caught that this silently reversed a documented preference, and the tests
written for it could not see the reversal.** `core`'s docstring promises a complete
model response in hand whenever something runs out; a cancelled round breaks that
promise for the round it kills. All 65 loop tests passed because none of them
started a round with a small-but-nonzero budget. Probed directly: with
`max_wall_ms` at 100 a 20ms client still completes, and at 10 the same client is
cancelled and the turn returns nothing.

The trade is kept, and it is now stated in the docstring instead of being
discovered later. Text from an earlier round *does* survive a cancellation and is
returned as a partial, which covers the realistic shape -- the model has said
something, asked for a tool, and the clock goes while it composes the answer -- so
the change is narrower than it first looks. What does not survive is a first round
cancelled before anything answered, and that now has a test of its own so it reads
as a decision.

A floor below which a round is refused before starting was the obvious alternative
and it does not survive contact with a number: it has to be an absolute duration,
1s would refuse turns a 20ms model completes, and anything smaller does not prevent
the cancellation. `can_afford_round_trip` works because tool calls are *counted*.
The reason string carries the limit **and** the elapsed time instead, because one
figure cannot separate a nearly-spent budget from one request eating the lot.

One adjacent thing checked rather than assumed: neither provider client has a broad
`except Exception` in its post path, and `CancelledError` is a `BaseException`, so
the cancellation propagates instead of being converted into a `ModelError` that
would read as `model_error` in production while the tests said `budget_exceeded`.

The other wrong thing is one model, and the numbers are the finding. Same client,
same payload, same endpoint, "Say hi" with the five tool definitions attached:
`gemini-3.7-flash` 43.74s (45.05 / 45.65 / 61.90 on repeats), `gemini-3.5-flash`
1.13s, `gemini-3.5-flash-lite` 0.66s, `deepseek-v4-flash` 0.94s. Not the payload --
the tool block is 5,932 bytes and one of those 45s runs carried no tools and 11
input tokens. It is 40x slower than its own siblings and it is first in
`DEFAULT_MODELS`, so it is what every chat turn uses. The fix makes the failure
legible; it does not make that model usable, and reordering the chain is a
configuration decision with a cross-block row of its own.

**A host port that could not be bound, found by trying to look at the page.**
`compose.dev.yml` declared `ports: ["3000:3000"]` and Windows reserves 2950-3049
for Hyper-V and WSL2 dynamic allocation on this box, so the service fails with "an
attempt was made to access a socket in a way forbidden by its access permissions"
-- a message that reads as permissions and is really a range collision. The
container had been up and healthy for an hour with **no published port at all**,
because it predated the line, so `measure_layout.py`'s own documented URL was
unreachable and would have looked like a tool fault. The host half is a variable
now; the container port stays 3000 because every service-to-service address is
internal.

**A gate that could not see the corruption I twice introduced into it.** Writing
this record, a script turned an intended `\b` into U+0008 and silently deleted the
word the sentence was about -- twice. A backspace is ASCII, so
`check_ascii_source.py` passed it, and it is invisible in a diff, in a terminal and
in a review. The gate now flags anything below 32 as well as anything above 127,
which are two different rules with one implementation: the first is corruption and
the second is the language policy. Tabs are exempt and that exemption is tested,
because failing on every tab would make the gate wrong about files it is right
about.

**Six places `ARCHITECTURE.md` had drifted from the code**, found by verifying the
document against the tree rather than reading it -- which matters more here than in
an ordinary file, because `CLAUDE.md` imports it and every session starts from it.
The read-only surface was seven `/v1` GETs and not five; `api/v1/alerts.py` existed,
was registered, and was listed nowhere in section 4 while section 4 still called the
rest of `v1/` planned; `portfolio.py` had six public functions and six were named as
five; AkShare was listed among `providers/` with no module, no dependency and no
code; the tool count said "three so far" two hundred lines from a line that said
five; and compaction "layers 2 and 3 are planned" while layer 3, by Block 04's own
numbering, **is** `context_retrieve` and has been built since Unit 6d.

**Deliberately not fixed, and this one is a review gate rather than a deferral.**
The holdings symbol column. `MEMORY.md` recorded the fix as `SYMBOL_MIN_CH` 14 ->
16; `table-widths.ts` records that the floor already **was** 16 and was cut to 14
for causing a scroll at 1100px. Both notes are honest and both are describing a
different defect, which is why measuring settled it and arguing would not have.

Measured against a settled market: the symbol cell needs **132px = 15.71ch** in
`en` against a floor of 14, so the chip overlaps the numeric cells and overflows
with `overflow-x: visible` and nothing to scroll at 1023, 1024 and 1100. In `zh` the
same cell is 112px = 13.33ch and there is no overlap at any width -- the defect is
English-only, because the chip's widest English label is `last minute bar` (15
characters) and the floor was set from `simulated` (9).

But raising the floor cannot fix it, and this is the part that had no owner. Between
1024 and roughly 1180 the Ask rail is docked, the content container is 608-684px, and
the shed tier needs `(10 + 15 + 10 + 15 + 21 + 14) * 8.4 = 714px`. The table is
30-106px too wide **at any floor value**, and the `min-width` that was supposed to
turn that into a scrollbar is not producing one. So there are two independent
defects sharing one set of symptoms, and every option for the second one -- shed a
third column in that band, dock the Ask rail from 1280 instead of 1024, switch to
cards on the container rather than the viewport -- changes
`docs/blocks-frontend/FRONTEND_BRIEF.md`. A change that contradicts the brief
changes the brief first, so this unit measured, reported, and stopped for review.

**Both decisions came back, and both are now built.**

*Undock the Ask rail through 1024-1280.* The brief changed first: Unit 14 had written
this band down as a consequence to accept -- "that band scrolls about a hundred pixels",
and closing it "not worth making on this evidence" -- and the evidence was wrong about
the symptom, which is the whole reason the decision moved. It does not scroll; it
overlaps, with the overflow unreachable. Two consequences were not optional and both
would have been quiet defects: the floating Ask control had to become `xl:hidden` rather
than `lg:hidden`, or the band it is now the only route into would have had no way to Ask
at all, and `<main>`'s bottom padding had to move with it, or that control would sit on
top of the last row through the same band.

With the container no longer squeezed, the symbol floor could be what the cell needs, so
`SYMBOL_MIN_CH` went 14 -> 16 -- the value Unit 14 had and reverted, restored on
`--fit`'s own answer of 15.71ch. `TIER_FULL_PX` moved 975 -> 992 and the container query
with it. Two tests changed rather than one: `TIGHTEST_REAL_CONTAINER_PX` had been
subtracting a 38px nav rail at 1280, where the rail is actually 132px, so it modelled a
width that never coincides with a docked Ask rail and was 94px looser than the layout.

Measured after, eight widths from 1023 to 1920 in **both** locales, plus all four pages:
**no overlapping text and no unreachable overflow anywhere**, and every table now fits
its container exactly rather than approximately. The symbol column gets 332-553px where
it needs 132.

*Default provider to DeepSeek.* Three places state that default and each overrides the
next, so all three moved together. A test named
`test_the_default_provider_is_unchanged_so_a_deployment_keeps_working` failed, which is
exactly what it was for -- and it was right to change, because the property it was
protecting had stopped following from the name it asserted: since the wall budget is
enforced mid-request, a default chain led by a model slower than the budget is a default
that cannot finish a turn. It now asserts the property and keeps Gemini's chain reachable
and priced beside it.

### Unit 24b: what a real turn found that a smoke test could not

The unit above ended with the tree clean and twelve gates green. Then the same
question was asked of the running stack three times, and each answer exposed
something the suite could not see. All four of the following are in one family --
**a turn that did not really answer being reported as one that did** -- and none of
them is a feature.

**The sixth withheld answer, and the punctuation was a hyphen.** `1-day 95%
value-at-risk` had its `1` read out as a claimed quantity. The duration mask already
admitted `1 day` and `1day`, because `\s*` matches nothing, and refused `1-day` for no
reason other than that a hyphen is neither a space nor absent. Third defect in this
family and the third with the same cause: a pattern that did not name a punctuation
mark. It was hiding in plain sight in run 1413's findings, invisible because `0.95`
rounded to zero places is `1`, so the `1` was being grounded by coincidence.

**A confidence level that lived in a name.** The other finding in that run was `95%`
itself. `VAR_CONFIDENCE = 0.95` never left `domain/risk_model.py`, and the `95` in the
payload sat only inside the metric *names* `var95_1d` and `es95_1d` -- while `harvest`
reads leaf values and never key substrings. So the standard phrasing, the one the
tool's own description invites, wrote a number with no source.

Fixed by making the level a value rather than by teaching the verifier a special case:
`RiskMetricsOut` gains `var_confidence`, top-level, because a per-metric field would be
null on six of the eight `PORTFOLIO_METRICS` and meaningless on `hhi`. Proven *before*
the `TOOLSET_VERSION` bump rather than after -- a hand-built receipt plus the sentence
verifies with the field and fails without it -- because a version bump invalidates every
cached prefix and is an expensive way to ship a no-op. The real turn then cited
`[t1:var_confidence]` unprompted.

That fix also found an absence around itself. `RiskMetricsOut` had **no drift guard at
all**: Unit 23 declared the TypedDict noting no endpoint returned it yet, so the
recursing key-set test `DEPENDENCIES.md` asks for was never written -- while the tool was
already a consumer. Nothing would have failed had the field been declared and not
emitted.

**A fragment reported as a verified answer, and this is the worst of the four.** Run
1547's final round spent exactly `MAX_OUTPUT_TOKENS`, returned `stop_reason: max_tokens`
with no tool calls and **no text at all**, and was recorded `completed` with
`verification_passed = true`; `services/chat._status` reads that as `answered`.
`max_tokens` had been in `KNOWN_STOP_REASONS` since Unit 6a **with no reader anywhere**.

It is now `Completion.truncated`, checked beside `refused` because it is the same shape
of problem -- a 200 that must not be read as a complete answer -- and mapped to
`budget_exceeded`, since an output ceiling is a budget. A truncated fragment's tool calls
are deliberately *not* invoked: a cut-off document may carry a cut-off argument.

**A partial answer with no number in it checked.** `verify` ran in exactly one branch,
the one where the model stopped asking for tools. Every other exit returned `last_text`
unchecked, and run 1511 is a complete risk answer full of figures whose
`verification_passed` is NULL.

Worth stating precisely rather than overstating: over HTTP nothing unverified reached a
person, because `services/chat.answer_of` publishes prose only from a `completed` turn.
But that is one driver remembering to, not a gate -- `scripts/try_agent_turn.py` prints
it, and the report and eval drivers are unwritten. The check moved to `_finish`, where
every exit passes, and it costs nothing because `numeric_verify` is pure over the
in-memory transcript. The reason is **composed, never replaced**: Unit 6c found a budget
message reported where a verification failure had happened, and clobbering here would be
that defect pointing the other way. A test fails on exactly that mutation.

### What the measurement said about the provider, and why nothing was changed for it

The default was set to DeepSeek in this unit on a `"Say hi"` smoke test. A real
three-tool risk turn overturns that, and the numbers are worth keeping because the
mistake is reusable: **a smoke test measures the connection, not the turn.**

| | wall | output tokens | fits 45s / 4096? |
|---|---|---|---|
| `deepseek-v4-flash` | 115.0s | 16,824 | no, needs both raised |
| `gemini-3.5-flash` | 8.9s and 21.9s | 1,565-3,825 | yes, verification passes |

The cause is not verbosity -- the answers are 2.6-3.6k characters either way. Round 2 of
the DeepSeek run spent 8,285 output tokens to produce 3,641 characters, so roughly seven
eighths of its output budget is reasoning content, which counts against `max_tokens` and
the wall clock and which this client deliberately discards between rounds. `4096` cannot
hold one round of it.

Deliberately **not** resolved here. Reversing a default the user had just chosen, on the
strength of a measurement, is a decision to put to them rather than to take; and the
answer that came back -- keep both and select per question -- is a feature with a real
design fork behind it, not a defect fix. Recorded as the open question it is.

One thing that looks like a defect and is not: a Gemini turn cost $0.0626 against
`max_cost_usd` of $0.05 and still reported `completed`. That is "the checkpoint is at the
top" working as designed -- a turn always finishes the round it started, so cost
overshoots by at most one round, and unlike the wall clock a request's cost cannot be
known before it returns. Both `cost_usd` and `budget->>'max_cost_usd'` land on
`agent_run`, so the overshoot is queryable rather than hidden.

And one column with no writer, beside `skillset_version`: `agent_tool_call.duration_ms`
has a parameter in `store/agent_runs.record_tool_call` and nothing passes it, so the
`TurnStore` seam cannot carry a timing. It is the instrumentation that would have
attributed the 115 seconds without three database queries.

## Unit 23: volatility, the anomaly score, and an absence that must not borrow another's name

**Unit 23: the risk model, and three absences on one row.** `domain/risk_model.py`,
`services/portfolio.get_risk_metrics`, and `get_risk_metrics` as the fourth tool.
`ARCHITECTURE`'s own note said this waited "on `domain/risk_model`, not on data", and Units
19, 20 and 22 had left three years of both adjustment series behind them, so the only thing
missing was the arithmetic.

**No third-party dependency, decided by measurement rather than by preference.** Block 03
specifies "EWMA baseline + GARCH(1,1)", and GARCH is the only part of the module needing an
optimiser. Measured into a throwaway venv: numpy alone 41.7MB, numpy plus scipy 149.5MB,
`arch` -- which pulls numpy, scipy, pandas *and* statsmodels -- **221.4MB**. Against a 316MB
backend image that is +70%, and it is more than the 198MB `exchange-calendars` was refused
for in Unit 5 "for zero consumers". EWMA needs no optimiser, and neither does the anomaly
score or any of the portfolio block, so this module imports `math` and nothing else. The
numbers are recorded rather than the conclusion, so the decision can be revisited against
them instead of re-argued.

**The absence GARCH leaves is the unit's real content, because the obvious place to record
it is a lie.** `vol_estimate.fallback_from` exists to say which estimator handed over, and
writing `garch11` there would assert that a fit was attempted and fell back. Nothing was
attempted. So the row carries **three separate absences and none is the others**:
`sigma_unavailable` is why this estimator produced nothing, `garch_unavailable` is why the
other has no row at all, and `fallback_from` stays `None` because nobody handed over.

`not_implemented` against `not_converged` is the **sixth** instance of the split this file
keeps recording, after `no_rule`/`reversal`, `1H`/`1D`, `no_evaluator`/`never_evaluated`,
`unknown_symbol`/`not_held_in_scope` and `no_type_evaluator`/`no_reference_evaluator`. One
says wait for somebody to write code; the other says this series defeated code that exists.

**And the order inside `garch_unavailable` is load-bearing, which is Unit 18's finding in a
second place.** The first draft reported `insufficient_history` for a series under
`GARCH_MIN_OBS` and `not_implemented` otherwise, with a docstring arguing that landing GARCH
should not silently reclassify a row. That reasoning is backwards: no series gets a GARCH
estimate today whatever its length, so `insufficient_history` sends a reader to collect data
that changes nothing. `not_implemented` wins unconditionally -- capability before state,
because the code-level refusal survives any amount of data and the data-level one does not.
The test uses a 40-point series precisely because a 300-point one reaches the same answer
under either ordering, which is the exact shape of the Unit 18 test that passed reversed.

**A flat series has no volatility rather than a volatility of zero, and writing the test is
what found it.** `VolEstimate`'s docstring claimed sigma is "never 0 -- a volatility of zero
says the price cannot move, which is always false", and `ewma_sigma` returned exactly
`Decimal(0)` for a series that never moved. The docstring was right and the code was wrong,
so `SIGMA_UNAVAILABLE_KINDS` gained `no_variation` beside `insufficient_history` -- two
absences, two fixes, one waiting for data and one meaning go and look at the feed. A halted
equity and a pegged pair both reach it, so this is reachable rather than theoretical.

**`beta_vs_benchmark` is refused with its own reason, and there is deliberately no benchmark
parameter.** `SPY` is the eleventh instrument the demo ledger holds ten of, and querying it
showed something the prose does not: it has **no `instrument_alias` at all**, so nothing can
ever fetch a bar for it. That makes `no_benchmark` a third kind of absence -- not
insufficient history, because no backfill produces a source that is not configured -- and it
makes a `benchmark=` parameter an abstraction with no implementation and an untestable
branch. The unit that configures a benchmark adds the parameter; a dead branch is the larger
liability.

**The `back`-for-crypto decision, which `ARCHITECTURE` left to "whoever writes the first
`back` reader".** Confirmed against the database rather than against the prose: all six
equities carry 752 `back` rows and all four crypto instruments carry **zero**. Of the two
options named, this takes the fallback: `back` is asked for first and `raw` fills only what
is missing, because writing `back` rows for crypto would assert a re-adjustment nobody
performed. The fallback is safe *here* for a reason specific to what is missing -- no
corporate actions means raw returns **are** adjusted returns, an identity rather than an
approximation -- and it is reported anyway, in `unadjusted`, because a reader comparing an
equity's sigma with a pair's is entitled to know the two came from differently-provenanced
series. That is `PricePoint`'s `provider`-beside-`source` rule, after dropping it once
turned a whole board of fixture prices into prices labelled live.

**Mutation testing found four tests that guarded nothing, and one of them could not reach
its own branch.** Twelve mutations, eight killed on the first pass:

- The **z-score identity test could not see** the quantization being dropped, because the
  fixture generator produces 3dp values and the rounding was a no-op in every test. Only an
  input finer than `RATIO_PLACES` discriminates.
- **`es >= var` holds for a wrong tail too**, so the ES test guarded almost nothing. It
  asserts the exact figures now, on a hand-checkable 100-day path where var95 is the 5th
  worst day and es95 the mean of the worst 5.
- The **missing-holding test never reached the branch it names.** It put an *empty* series in
  for the third holding, and an empty series empties the shared window, so the
  `insufficient_history` branch refused one step earlier and the test passed having exercised
  nothing. Third instance of that shape after Unit 18's two.
- And one "survivor" was not a test gap at all: `expm1` against `exp(x) - 1` differs by at
  most **1.1e-16**, which `RATIO_PLACES` rounds away seven orders of magnitude before it
  could show. The comment claiming a precision fix was the defect -- a comment asserting a
  benefit nothing can observe invites the next reader to write a test for it, watch it pass
  either way, and trust it. The function is still the right one, and the comment now says so
  on the correct grounds.

**The instrument was at fault twice more, which is becoming this project's most reliable
finding.** The mutation runner's "caught by" line printed the *first* line of pytest output
mentioning a path, so every kill was attributed to the same unrelated test -- a report that
misattributes is a report nobody can act on. And a contract test rebuilt the fixture's price
series from memory, got the amplitude wrong by a factor of two, and reported the service as
reading the wrong adjustment series; the series is a shared `price_path()` helper now, so the
fixture and its expectation cannot drift.

**Two defects only the contract test and the live run could find.** Both are in the service,
and the domain was right in both cases.

- **A held instrument with no bars was silently dropped from the correlation matrix.**
  `store/bars.daily_closes` deliberately omits an instrument with no rows -- its docstring
  says an empty list "invites a mean over nothing" -- but `common_window` needs to *see* the
  holding in order to refuse on its behalf. Omitting the key made `avg_pairwise_corr` report
  `not_enough_holdings` for a two-holding portfolio where one holding had no history, which
  names the wrong problem and sends a reader to the ledger instead of to the bars. The
  service now passes an explicit empty series for every held instrument.
- **`data_quality` described a different row set from the result.** A position sold to zero
  is correctly absent from `instruments`, and `valued.stale` was passed straight through, so
  invoking the tool against the demo ledger reported `KO` as a stale symbol of a result with
  no `KO` row. Scoped to the reported rows now -- the same rule `page-holding-detail.md`
  already states, and the second time this one field has had producers that disagreed.

**Verified live, and the cross-checks are the reason to trust the estimator rather than the
tests.** Nine held instruments over a 365-day window, 250 shared days. Three independent
agreements, none of which the unit tests could give:

- The portfolio's annualised sigma is **0.169** against every individual holding's 0.18 to
  0.50, with an average pairwise correlation of 0.27 -- diversification, in the right
  direction and the right magnitude.
- `var95_1d` of 0.0176 divided by the portfolio's daily sigma of 0.01065 is **1.65**, which
  is the normal distribution's 95% quantile. The historical simulation and a parametric one
  agree without being made to.
- The EWMA tracks each instrument's **trailing 30-day** standard deviation within a few
  percent for all ten, while diverging from the full-sample figure exactly where the regime
  changed: MSFT 0.0314 against a 30-day 0.0316 and a full-sample 0.0202, BTCUSDT 0.0123
  against 0.0122 and 0.0225. A lambda of 0.94 has a half-life near 11 observations, so
  tracking the last month is what it is supposed to do -- and the divergences go in *both*
  directions per instrument, which is what says it is conditional rather than biased.

`raw` and `back` standard deviations were also compared per equity and agree to four decimal
places, so the `back` series carries no adjustment artefact -- which matters because a single
bad ex-dividend row would inflate a sigma and drag every z score and correlation with it.

**Deliberately not built, with reasons.** **No endpoint.** `RiskMetricsOut` is declared
beside its serializer so a handler can annotate itself with it later, but nothing serves it:
Unit 8 deferred `GET /v1/positions` "until the page that renders it", and `/reports` is the
page. **No `vol_estimate` or `portfolio_metric` writes and no `daily_risk_model` job**, which
is the trend-alerts half and would make `metric_threshold` evaluable -- a job that writes
8,000 rows nightly for a page nobody has opened is a cost with no asked-for benefit, and the
scope here is what `ARCHITECTURE` said was blocked. **No drawdown**, which Block 03 names as
part of this component and which has no consumer until the `drawdown-diagnosis` skill in
Block 05; adding it now would be a metric with no reader. **No `as_of`**, refused loudly by
the tool rather than accepted: the service would answer, but the weights come from a
valuation priced at the latest quote, so a past date would weight a historical return matrix
by today's portfolio and label the result with the past date.

## Unit 18: the read that could not see its own subject, and the first write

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
an exchange dropping out of `market_clock.is_continuous`: the row survives with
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

## Unit 17: one holding, and the two reads that must fail independently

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

## Unit 22: `1D` from `minute_bar`, and the split from Unit 21 earning its keep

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

## Unit 21: a question about a missing control, and the control was there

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

## Unit 20: the two remaining charts, and a series where every term moves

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

## Unit 19: the equity history, and the fixture it exposed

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

## Unit 16: the one chart this page can have, and the field it could not compute itself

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

## Unit 15: the second page, and what having two of them settled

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

## Unit 14: the sum nothing computed, and a defect 67 passing tests could not see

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

## Unit 13: the account dimension, and a split that applied twice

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

## Unit 12: the design foundation, and the collapse a test could not see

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

## Unit 7b-2: the board, and what only rendering it could settle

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

## Unit 10: the seam held, and the invariant did not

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

## Unit 9: every verification failure on record was one defect, and it was ours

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

## Unit 8: the ledger, and four places the design could not be built as written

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

## Unit 7a: the surface, and what a real client changed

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

## Unit 6e: the provider, and what only running it could tell us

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

## Unit 6d: the seam that keeps reappearing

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
