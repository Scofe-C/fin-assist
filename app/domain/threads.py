"""Whether a thread may take another turn. Pure, zero I/O.

Chat was single-turn until Unit 45: `ChatRequest` carried no conversation id, so every
request opened its own `conversation` row and no second turn could exist. The machinery
for one was already built and had nothing to act on -- `ThreadContext.history` was a
field nothing filled, and `store/preferences.propose`'s `conversation_capped` branch
described itself as inert.

This module is the write door's pure half for resuming, the same shape
`accounts.check_account` is for creating: two questions about a stored thread, answered
with a **token** from a closed set rather than a raise. It owns nothing that needs a
read -- `turn_count` and the two versions arrive from `store/conversations.thread_for`.

## The cap is here rather than in `budget.py`, and it is a different kind of limit

`BudgetSpec` bounds one turn: tool calls, tokens, cost, wall time, compactions. Every
one of them resets when the next turn opens a new `Budget`. A thread's length is the
opposite -- it only ever grows, and nothing in the turn budget can see it.

**What the cap was for, and what it is for now.** `compaction.refs_from` enumerates
*this turn's* tool calls, so layer 1 can never shrink loaded history: prior turns are
structurally untouchable and `tests/unit/test_compaction.py` asserts it in both
directions. Until Unit 47 that was the whole argument -- a thread whose history alone
exceeded the compact threshold reached `core.run_turn`'s first checkpoint with an empty
transcript, found nothing to clear, and ended `budget_exceeded` with a sentence about
compaction, before any model call and with no answer at all.

Layer 2 is what removes that failure. `agent/summarize` replaces the earlier turns --
exactly the ones layer 1 cannot touch -- so a long thread is now compressible rather than
merely legal. The cap therefore stops being a wall and becomes two measured
relationships, both pinned by `tests/unit/test_threads.py`:

- **a full thread must not need a summary to ask its first question.** History alone at
  the cap has to sit under the threshold, or every turn of a long thread opens by paying
  for a model call before it reads the question. Nothing persists a summary yet, so that
  cost would be paid again on every turn.
- **layer 2 has to be reachable at the cap.** A thread at the cap plus the tool results
  layer 1 is not allowed to clear must be able to exceed the threshold, or the summarizer
  is a layer nothing can call -- a defence with no test, in the shape this project keeps
  finding.

The second is the one that moved the number. See `MAX_TURNS`.
"""

from __future__ import annotations

# How many turns one thread may hold.
#
# **Sixty, and the number came from a measurement this time.** Twenty was a product
# judgement under a measured ceiling -- Unit 45 was careful to say so after a first draft
# claimed it was measured -- and it made compaction layer 2 unreachable. The arithmetic,
# taken from `estimate_tokens` over a real assembled prompt with deliberately wordy turns:
#
#     prefix, before any history                        2,980 tokens
#     one turn (a long question and a long answer)        268 tokens
#     twenty turns, history alone                       8,350   (28% of the threshold)
#     twenty turns + the two 32KB results layer 1 keeps 24,842   (83%) -- under
#     sixty turns, history alone                       19,090   (64%) -- door-safe
#     sixty turns + those same two results             35,582  (119%) -- layer 2 runs
#
# At twenty, the worst case a turn can construct still fits: the two rounds layer 1 is
# forbidden to clear are the largest results the 32KB tool cap allows, and the total is
# five thousand tokens short of the threshold. So layer 2 could never be called, and a
# layer that cannot be called is a layer that is not there.
#
# Sixty is the value where both relationships hold with room: a full thread's history is
# under two thirds of the threshold, so no turn opens by summarizing, and a full thread
# carrying the results layer 1 must keep is over it, so the summarizer is reachable. The
# test pins the two relationships rather than the number, which is what fails on the
# drift that matters -- a prefix growing into the budget, or a tool result cap that
# changes what "the results layer 1 keeps" costs.
#
# The product judgement behind twenty has not been abandoned, it has been outvoted by a
# structural one: a reader with sixty questions on one subject is still better served by
# a fresh thread, and nothing here stops them starting one. What changed is that the cap
# is no longer the only thing standing between a long thread and an answerless turn.
MAX_TURNS = 60

# Why a thread cannot take another turn, as a closed set.
#
# Tokens for `ledger.ENTRY_REFUSALS`' two reasons -- a bilingual page needs one, and a
# caller has to switch on them exhaustively. Unlike that set these do not travel as a
# 200 with a token: `POST /v1/chat` answers with a stream, and its own docstring says
# validation happens before the first byte because a status cannot change once
# `text/event-stream` is on the wire. So each of these becomes an HTTP refusal whose
# `problem+json` carries the token, and the route declares all three so they reach
# `openapi.json`.
#
# `UNKNOWN_THREAD` is deliberately one answer to two situations -- no such row, and not
# this caller's -- because `store/conversations.thread_for` carries `user_id` in its
# `WHERE`. Distinguishing them would confirm the existence of a thread the caller may
# not see, which is the rule `txn_for_reversal` and `account_by_id` already follow.
UNKNOWN_THREAD = "unknown_thread"
THREAD_FULL = "thread_full"
TOOLSET_MOVED = "toolset_moved"
RESUME_REFUSALS = (UNKNOWN_THREAD, THREAD_FULL, TOOLSET_MOVED)


def resumable(
    *,
    turn_count: int,
    stored_toolset: str | None,
    stored_skillset: str | None,
    current_toolset: str,
    current_skillset: str,
) -> str | None:
    """Which member of `RESUME_REFUSALS` refuses this thread, or None if none does.

    `UNKNOWN_THREAD` is not answered here: it is the absence of a row, so the caller
    that read nothing returns it without asking this function anything. Naming it in the
    same closed set anyway is the `ledger.REVERSAL_REFUSALS` pattern -- the set is the
    vocabulary a page needs copy for, and where each member is decided is a separate
    matter.

    ## `turn_count` counts questions, not messages

    A withheld answer writes no `assistant` row -- `api/v1/chat.py` appends one only
    when there is text to publish -- so a message count is not twice a turn count. The
    question is what history has grown to, and every question asked is in it whether or
    not it was answered, because the `user` row is written before the turn runs and
    stays whatever the turn does. So a thread of withheld answers still fills up, which
    is right: the history really is that long.

    ## A NULL stored version is a refusal, not a match

    Rows written before migration 028 carry no `toolset_version`, and a comparison that
    let NULL pass would let exactly the threads this check exists for resume under a
    changed toolset. `None != current_toolset` gives that for free, and it is stated
    here because "it falls out of the operator" is how it would be undone.

    ## The two versions share one token

    `TOOLSET_MOVED` covers the skill index as well. They are two of the three things
    section 6 freezes and the fix for both is the same -- start a new thread -- so a
    second token would be a distinction a reader could not act on. The `problem+json`
    detail names which one moved; the token says what to do about it.
    """
    if turn_count >= MAX_TURNS:
        return THREAD_FULL
    if stored_toolset != current_toolset or stored_skillset != current_skillset:
        return TOOLSET_MOVED
    return None


def moved_versions(
    *,
    stored_toolset: str | None,
    stored_skillset: str | None,
    current_toolset: str,
    current_skillset: str,
) -> tuple[str, ...]:
    """Which of the two frozen versions moved, for the refusal's own sentence.

    Separate from `resumable` because it answers a different question: that one decides
    *whether*, this one says *which*, and only the second is needed to write a detail
    line. Folding them into one return would make every caller that just wants a verdict
    unpack a tuple it does not read.

    Empty when neither moved, which the caller never asks for -- but returning `()`
    rather than raising keeps this a plain description of two comparisons.
    """
    moved: list[str] = []
    if stored_toolset != current_toolset:
        moved.append("toolset")
    if stored_skillset != current_skillset:
        moved.append("skillset")
    return tuple(moved)
