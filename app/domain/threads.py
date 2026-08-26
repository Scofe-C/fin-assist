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

**What makes the cap necessary rather than cautious.** `compaction.refs_from` enumerates
*this turn's* tool calls, so layer 1 can never shrink loaded history: prior turns are
structurally untouchable and `tests/unit/test_compaction.py` asserts it in both
directions. So a thread whose history alone exceeds the compact threshold reaches
`core.run_turn`'s first checkpoint with an empty transcript, finds nothing to clear, and
ends `budget_exceeded` with the reason "this context holds no tool results, so clearing
them cannot make it smaller" -- before any model call, with no answer at all. That is a
sentence about compaction attached to a problem compaction cannot solve. Refusing at the
door is what lets the one sentence on this path be the true one.

Layer 2, the reversible summary, is the absent layer. The cap is its honest placeholder:
when a summary exists the cap can rise or go, and `MAX_TURNS` is the single line to
revisit.
"""

from __future__ import annotations

# How many turns one thread may hold.
#
# **A chosen number under a measured ceiling, and the distinction is worth keeping.**
# The first draft of this comment claimed the figure was measured, in the way
# `tokens.css`'s eight categorical slots and `lib/table-widths.ts`'s allowances are.
# The measurement says otherwise: a full twenty-turn thread of deliberately wordy
# questions and answers assembles to about 8,350 tokens against a 30,000 compact
# threshold, of which 2,980 is the prefix -- system prompt, skills and the whole tool
# schema set -- before any history at all. So roughly 270 tokens per turn, and the
# ceiling is somewhere past a hundred.
#
# Twenty is therefore a **product** judgement: a reader with twenty questions on one
# subject is better served by a fresh thread than by a context that keeps every one of
# them, and Hermes' finding that stale memory is the first cause of strange agent
# behaviour argues the same way. What the measurement is for is the *relationship* --
# the cap has to sit under the ceiling with room for an answer several times longer
# than the one the test uses -- and `tests/unit/test_threads.py` pins that rather than
# the value, so it fails on the drift that matters: a prefix that grows into the
# budget, not a number somebody chose.
#
# `MAX_TURNS` is also the single line to revisit when compaction layer 2 lands, because
# a reversible summary is what makes a longer thread cheap rather than merely legal.
MAX_TURNS = 20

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
