"""`domain.threads`: whether a thread may take another turn, and why the cap is 20.

Two claims, and the second is the one that could rot.

**The refusals are a closed set with three distinct causes.** A thread that is full and
a thread whose build moved need different sentences, because the fix for one is to start
a new conversation and the fix for the other is also to start a new conversation -- but a
reader who is told "full" after two turns has been told something false, and a reader
told "the tools changed" when they have asked twenty questions has been sent to look for
a deploy. The token is what the page renders and the tokens are not interchangeable.

**The cap has a measured ceiling above it, which is a weaker claim than "measured".**
`MAX_TURNS` exists because compaction layer 1 structurally cannot shrink loaded history
-- `refs_from` enumerates this turn's tool calls, so prior turns are untouchable -- and
layer 2, the reversible summary, is not built. Without a cap, a long thread reaches
`run_turn`'s first checkpoint, finds nothing to clear, and ends `budget_exceeded` with a
reason about compaction, before any model call and with no answer.

Twenty is not derived from that ceiling: it is a product judgement with a lot of room
under it. So the test below pins the **relationship** and not the number -- a full
thread fits, and it fits with a stated margin, so an answer several times longer than
the one used here would still fit. That fails on the drift worth catching (a prefix
growing into the budget) and stays quiet about a figure somebody chose on purpose.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.agent.compaction import DEFAULT_COMPACT_THRESHOLD, estimate_tokens
from app.agent.context import EnvironmentContext, ThreadContext, build_context
from app.agent.prompts import CHAT_SYSTEM_PROMPT
from app.agent.tools.impl import TOOLSET_VERSION, default_registry
from app.domain import threads

TOOLSET = "toolset@1"
SKILLSET = "skills@1"


def verdict(**over: object) -> str | None:
    base: dict[str, object] = {
        "turn_count": 1,
        "stored_toolset": TOOLSET,
        "stored_skillset": SKILLSET,
        "current_toolset": TOOLSET,
        "current_skillset": SKILLSET,
    }
    base.update(over)
    return threads.resumable(**base)  # type: ignore[arg-type]


# -- the closed set ----------------------------------------------------------


def test_the_refusals_are_three_and_distinct():
    """A duplicate in a closed set makes one member unreachable, silently: the page
    renders the survivor's sentence for both and nothing errors."""
    assert len(threads.RESUME_REFUSALS) == 3
    assert len(set(threads.RESUME_REFUSALS)) == 3


def test_every_refusal_this_module_can_answer_is_in_the_set():
    """`UNKNOWN_THREAD` is in the vocabulary and is never returned here -- it is the
    absence of a row, decided by the caller that read nothing. Asserting the two this
    function *can* say are members is what stops a fourth arriving as a bare string."""
    answers = {
        verdict(turn_count=threads.MAX_TURNS),
        verdict(stored_toolset="toolset@2"),
    }
    assert answers <= set(threads.RESUME_REFUSALS)
    assert threads.UNKNOWN_THREAD in threads.RESUME_REFUSALS


# -- the cap -----------------------------------------------------------------


def test_a_thread_under_the_cap_is_resumable():
    assert verdict(turn_count=threads.MAX_TURNS - 1) is None


def test_the_cap_is_reached_rather_than_exceeded():
    """`>=`, not `>`. At `MAX_TURNS` questions the thread has had its allowance, and
    an off-by-one is a turn past the bound rather than a rounding -- the same reason
    `budget.violated()` trips on `tool_calls >= max_tool_calls`."""
    assert verdict(turn_count=threads.MAX_TURNS) == threads.THREAD_FULL
    assert verdict(turn_count=threads.MAX_TURNS + 1) == threads.THREAD_FULL


def test_a_full_thread_is_refused_before_the_versions_are_looked_at():
    """Order, and it is a decision about which sentence a reader gets.

    A thread that is both full *and* opened under an older build is full: that is the
    thing the reader did, and "the tools changed" would send them to look for a deploy
    they cannot see. The refusal a reader can act on wins.
    """
    assert (
        verdict(turn_count=threads.MAX_TURNS, stored_toolset="toolset@2")
        == threads.THREAD_FULL
    )


# -- the frozen versions -----------------------------------------------------


def test_a_moved_toolset_refuses():
    assert verdict(stored_toolset="toolset@2") == threads.TOOLSET_MOVED


def test_a_moved_skillset_refuses_under_the_same_token():
    """One token for two versions. They are two of the three things section 6 freezes
    and the fix for both is identical, so a second token would be a distinction a
    reader could not act on -- `moved_versions` is what writes the detail line."""
    assert verdict(stored_skillset="skills@2") == threads.TOOLSET_MOVED


@pytest.mark.parametrize(
    ("stored_toolset", "stored_skillset"),
    [(None, SKILLSET), (TOOLSET, None), (None, None)],
)
def test_an_unknown_stored_version_refuses_rather_than_matching(
    stored_toolset: str | None, stored_skillset: str | None
):
    """The one that would have been wrong by default.

    Every `conversation` row written before migration 028 carries NULL, and a
    comparison that let NULL pass would let exactly those threads -- the ones whose
    build nobody recorded -- resume under any toolset at all. Missing is not zero,
    applied to a resume check instead of to a figure.
    """
    assert (
        verdict(stored_toolset=stored_toolset, stored_skillset=stored_skillset)
        == threads.TOOLSET_MOVED
    )


def test_moved_versions_names_which_one_and_not_merely_that_one_did():
    """The detail line's input. `resumable` answers whether; this answers which, and
    only the second can produce a sentence naming the thing that changed."""
    assert threads.moved_versions(
        stored_toolset="toolset@2",
        stored_skillset=SKILLSET,
        current_toolset=TOOLSET,
        current_skillset=SKILLSET,
    ) == ("toolset",)
    assert threads.moved_versions(
        stored_toolset=None,
        stored_skillset=None,
        current_toolset=TOOLSET,
        current_skillset=SKILLSET,
    ) == ("toolset", "skillset")
    assert (
        threads.moved_versions(
            stored_toolset=TOOLSET,
            stored_skillset=SKILLSET,
            current_toolset=TOOLSET,
            current_skillset=SKILLSET,
        )
        == ()
    )


# -- the ceiling the cap sits under -----------------------------------------

# A long answer rather than a typical one. The cap has to hold for a thread of wordy
# turns, not for the average; sizing it against 200-character replies would be sizing
# it against the case that never fails.
LONG_ANSWER = (
    "Your portfolio is worth $412,880.14[t1:positions.total_value] as of "
    "2026-08-26T20:00:00Z, across sixteen holdings in two accounts. AAPL is the "
    "largest single position at 19.4%[t1:positions.0.weight] of market value, and "
    "the three memory names together come to 11.2%[calc:sum(t1,t2,t3)]. Six of the "
    "sixteen are quoted from a settled close rather than a live tick, so the "
    "as-of above is the oldest of them and not the newest."
) * 2

LONG_QUESTION = (
    "How did the portfolio do this month, and which holdings moved it most, and is "
    "the concentration in memory names something the correlation block can speak to?"
)


# How much of the threshold a full thread may use. Measured at roughly 28% when this
# was written (8,350 of 30,000, with 2,980 of that the prefix), so a third is a bound
# that holds today and would fail on a real regression rather than on a rounding.
#
# A fraction rather than an absolute, because what matters is the ratio: a real answer
# can be several times longer than `LONG_ANSWER`, so a full thread has to fit with
# multiples to spare rather than merely fit.
MAX_SHARE_OF_THRESHOLD = 1 / 3


def test_a_full_thread_fits_the_threshold_with_room_to_spare():
    """The relationship the cap depends on, pinned in both directions.

    `estimate_tokens` counts the **whole** assembled prompt -- system blocks, the full
    tool schema set, and every message -- as UTF-8 bytes over four. So a large part of
    the 30,000 is spent before the first history message, and the margin this test
    reports is the real margin.

    Two assertions rather than one. That a full thread fits is the requirement; that it
    fits with a stated multiple to spare is what makes the test useful, because a real
    answer can be far longer than the one used here and the failure it prevents arrives
    as `budget_exceeded` with a sentence about compaction and no answer at all.

    It fails in three useful directions: `MAX_TURNS` raised far past what the ceiling
    supports, the system prompt grown into the budget, or the toolset gaining
    definitions. All three look identical to a reader, and this is the only place any
    of them is visible before it happens.
    """
    registry = default_registry(None, None, 1, None)  # type: ignore[arg-type]
    history: list[dict[str, str]] = []
    for _ in range(threads.MAX_TURNS):
        history.append({"role": "user", "content": LONG_QUESTION})
        history.append({"role": "assistant", "content": LONG_ANSWER})

    prompt = build_context(
        ThreadContext(
            system_prompt=CHAT_SYSTEM_PROMPT,
            prompt_version="chat@3",
            toolset_version=TOOLSET_VERSION,
            tool_definitions=registry.definitions(),
            environment=EnvironmentContext(
                now=datetime(2026, 8, 26, 20, 0, tzinfo=UTC),
                base_currency="USD",
                timezone="UTC",
            ),
            history=tuple(history),
            user_message=LONG_QUESTION,
        )
    )

    size = estimate_tokens(prompt)
    assert size < DEFAULT_COMPACT_THRESHOLD, (
        f"a full thread of {threads.MAX_TURNS} long turns assembles to {size} tokens, "
        f"over the {DEFAULT_COMPACT_THRESHOLD} compact threshold. Layer 1 cannot shrink "
        "loaded history, so this thread would end `budget_exceeded` with a reason about "
        "compaction and no answer at all. Lower MAX_TURNS, or land compaction layer 2"
    )
    assert size < DEFAULT_COMPACT_THRESHOLD * MAX_SHARE_OF_THRESHOLD, (
        f"a full thread uses {size} of {DEFAULT_COMPACT_THRESHOLD} tokens, past the "
        f"{MAX_SHARE_OF_THRESHOLD:.0%} share this cap is sized to leave. It still fits, "
        "which is the point: a real answer is longer than the one this test uses, so "
        "the margin is the thing being kept and not the fit"
    )
