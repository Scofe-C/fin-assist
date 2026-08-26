"""`domain.threads`: whether a thread may take another turn, and why the cap is 20.

Two claims, and the second is the one that could rot.

**The refusals are a closed set with three distinct causes.** A thread that is full and
a thread whose build moved need different sentences, because the fix for one is to start
a new conversation and the fix for the other is also to start a new conversation -- but a
reader who is told "full" after two turns has been told something false, and a reader
told "the tools changed" when they have asked twenty questions has been sent to look for
a deploy. The token is what the page renders and the tokens are not interchangeable.

**The cap sits between two measured bounds, and Unit 47 moved it because of the second
one.** `MAX_TURNS` was a product judgement -- twenty -- under a ceiling that made
compaction layer 2 unreachable: even the worst context a turn can build at twenty turns
(a full thread plus the two maximum-size tool results layer 1 is forbidden to clear)
came to 83% of the compact threshold, so the summarizer could never be called and would
have been a layer with nothing able to reach it.

So the two tests below pin two **relationships** and not the number:

- a full thread's history alone stays under the threshold, so no turn of a long thread
  opens by paying for a summary before it has read the question. Nothing persists a
  summary yet, so that cost would recur every turn.
- a full thread plus the results layer 1 must keep goes **over** it, so layer 2 is
  reachable at the cap.

Both fail on the drift worth catching -- a prefix growing into the budget, a toolset
gaining definitions, a tool-result cap that changes what layer 1 has to keep -- and both
stay quiet about a figure somebody chose on purpose.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.agent import compaction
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


# How much of the threshold a full thread's history may use. Measured at 64% for sixty
# turns (19,090 of 30,000, with 2,980 of that the prefix), so two thirds is a bound that
# holds today and would fail on a real regression rather than on a rounding.
#
# A fraction rather than an absolute, because what matters is the ratio. It is looser
# than the third this was before Unit 47, and that is the cost of the cap tripling: what
# it still guarantees is that a full thread can open a turn without summarizing, which is
# the claim that matters now that a summary costs a model call every time.
MAX_SHARE_OF_THRESHOLD = 2 / 3

# The largest a single tool result may be, from `tools/registry`'s 32KB cap, and how many
# of them layer 1 is forbidden to clear (`compaction.KEEP_LAST_ROUNDS`). Their product is
# the context a turn is stuck with however hard layer 1 works, and it is what layer 2 has
# to be reachable *over*.
KEPT_RESULT_BYTES = 32 * 1024


def _assembled(history: list[dict[str, object]]) -> int:
    """`estimate_tokens` over a full assembled prompt, history included.

    The **whole** prompt -- system blocks, the entire tool schema set and every message
    -- as UTF-8 bytes over four, which is what the loop measures at its checkpoint. A
    large part of the 30,000 is spent before the first history message, so the margins
    these tests report are the real ones.
    """
    registry = default_registry(None, None, 1, None)  # type: ignore[arg-type]
    return estimate_tokens(
        build_context(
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
    )


def _full_thread() -> list[dict[str, object]]:
    history: list[dict[str, object]] = []
    for _ in range(threads.MAX_TURNS):
        history.append({"role": "user", "content": LONG_QUESTION})
        history.append({"role": "assistant", "content": LONG_ANSWER})
    return history


def test_a_full_thread_opens_a_turn_without_summarizing():
    """The first bound: history alone fits, with a stated share to spare.

    What it protects is not the fit but the cost. A thread whose history alone exceeds
    the threshold reaches `run_turn`'s first checkpoint before any tool has run, so layer
    1 has nothing to clear and layer 2 answers -- correctly, and by calling a model. Since
    nothing persists a summary, that call is paid again on the next turn and the one after
    it. A cap that keeps history under the threshold is what makes the summarizer a
    fallback rather than a toll.

    It fails in three useful directions: `MAX_TURNS` raised past what the ceiling
    supports, the system prompt grown into the budget, or the toolset gaining
    definitions. All three look identical to a reader, and this is the only place any of
    them is visible before it happens.
    """
    size = _assembled(_full_thread())
    assert size < DEFAULT_COMPACT_THRESHOLD, (
        f"a full thread of {threads.MAX_TURNS} long turns assembles to {size} tokens, "
        f"over the {DEFAULT_COMPACT_THRESHOLD} compact threshold, so every turn on a "
        "full thread would open by summarizing -- before reading the question, and again "
        "on the next turn. Lower MAX_TURNS, or persist the summary"
    )
    assert size < DEFAULT_COMPACT_THRESHOLD * MAX_SHARE_OF_THRESHOLD, (
        f"a full thread uses {size} of {DEFAULT_COMPACT_THRESHOLD} tokens, past the "
        f"{MAX_SHARE_OF_THRESHOLD:.0%} share this cap is sized to leave. It still fits, "
        "which is the point: a real answer is longer than the one this test uses, so "
        "the margin is the thing being kept and not the fit"
    )


def test_layer_2_is_reachable_at_the_cap():
    """The second bound, and the one that moved the number in Unit 47.

    Layer 1 keeps the last `KEEP_LAST_ROUNDS` rounds whatever happens, and a tool result
    may be up to the registry's 32KB cap. So the smallest context a turn can be stuck
    with after layer 1 has done everything it can is a full thread plus those two
    results -- and if *that* is under the threshold, the compaction hook never reaches
    layer 2 and the summarizer is unreachable code.

    At the old cap of twenty it was 83% of the threshold, which is how a layer with a
    prompt, a gate and a repair path could have shipped without ever being called on a
    real turn. The assertion is the inequality, not the number.
    """
    history = _full_thread()
    for index in range(compaction.KEEP_LAST_ROUNDS):
        history.append(
            {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": f"call_{index}",
                        "name": "get_positions",
                        "input": {},
                    }
                ],
            }
        )
        history.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": f"call_{index}",
                        "content": "x" * KEPT_RESULT_BYTES,
                    }
                ],
            }
        )

    size = _assembled(history)
    assert size > DEFAULT_COMPACT_THRESHOLD, (
        f"a full thread carrying the {compaction.KEEP_LAST_ROUNDS} maximum-size tool "
        f"results layer 1 may never clear assembles to {size} tokens, still under the "
        f"{DEFAULT_COMPACT_THRESHOLD} threshold. Nothing can then reach compaction layer "
        "2: every context that gets there is one layer 1 could have handled. Raise "
        "MAX_TURNS, or lower the threshold"
    )
