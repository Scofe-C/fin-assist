"""Whether a thread may take another turn. Pure, zero I/O.

The write door's pure half for resuming, the same shape `accounts.check_account` is
for creating: questions about a stored thread answered with a **token** from a closed
set rather than a raise. `turn_count` and the two versions arrive from
`store/conversations.thread_for`. See `dependencies.md`, "A second turn on one
thread".

The cap lives here rather than in `budget.py` because it is a different kind of
limit: `BudgetSpec` bounds one turn and resets, while a thread's length only grows
and nothing in the turn budget can see it.
"""

from __future__ import annotations

# How many turns one thread may hold.
#
# Sixty, from `estimate_tokens` over a real assembled prompt with deliberately wordy
# turns:
#
#     prefix, before any history                        2,980 tokens
#     one turn (a long question and a long answer)        268 tokens
#     twenty turns, history alone                       8,350   (28% of the threshold)
#     twenty turns + the two 32KB results layer 1 keeps 24,842   (83%) -- under
#     sixty turns, history alone                       19,090   (64%) -- door-safe
#     sixty turns + those same two results             35,582  (119%) -- layer 2 runs
#
# Two relationships have to hold, and `tests/unit/test_threads.py` pins the
# relationships rather than the number, because that is what fails on the drift that
# matters -- a prefix growing into the budget, or a change to what a tool result costs:
#
#   - a full thread must not need a summary to ask its first question, or every turn
#     of a long thread pays for a model call before reading the question, and nothing
#     persists a summary yet;
#   - layer 2 has to be reachable at the cap, or the summarizer is a layer nothing can
#     call. At twenty it was not: the worst case a turn can construct still fits, five
#     thousand tokens short of the threshold.
#
# Sixty satisfies both with room. A reader with sixty questions on one subject is still
# better served by a fresh thread, and nothing here stops them starting one.
MAX_TURNS = 60

# Why a thread cannot take another turn, as a closed set a caller switches on.
#
# Unlike `ledger.ENTRY_REFUSALS` these do not travel as a 200 with a token: `POST
# /v1/chat` answers with a stream, and a status cannot change once
# `text/event-stream` is on the wire. Each becomes an HTTP refusal whose
# `problem+json` carries the token, and the route declares all three so they reach
# `openapi.json`.
#
# `UNKNOWN_THREAD` is deliberately one answer to two situations -- no such row, and
# not this caller's -- because distinguishing them would confirm the existence of a
# thread the caller may not see.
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

    `UNKNOWN_THREAD` is not answered here -- it is the absence of a row, so the caller
    that read nothing returns it without asking. Three things this signature decides:

    - `turn_count` counts **questions, not messages**. A withheld answer writes no
      `assistant` row, and every question asked is in history whether or not it was
      answered, so a thread of withheld answers still fills up.
    - A **NULL** stored version refuses rather than matching. `None != current_toolset`
      gives that for free, and it is stated because "it falls out of the operator" is
      how it would be undone.
    - `TOOLSET_MOVED` covers the skill index too: the fix for both is the same, so a
      second token would be a distinction a reader could not act on. The
      `problem+json` detail names which one moved.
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

    Separate from `resumable` so a caller wanting only a verdict does not unpack a
    tuple it never reads. Empty when neither moved, rather than raising.
    """
    moved: list[str] = []
    if stored_toolset != current_toolset:
        moved.append("toolset")
    if stored_skillset != current_skillset:
        moved.append("skillset")
    return tuple(moved)
