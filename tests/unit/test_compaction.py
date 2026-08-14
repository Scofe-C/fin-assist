"""Compaction layer 1, which is a pure function and is tested like one.

No model, no database, no clock. `clear_tool_results` takes a `ThreadContext` and
the turn's transcript and returns a new `ThreadContext`, so everything worth
asserting about it is an assertion about two data structures.

Two properties carry more weight than the rest and are worth naming here. The
ordinals in a stub must be the ordinals `numeric_verify` assigns, or `result_ref`
and `[t4:...]` point at different calls. And a pass that clears nothing must be
distinguishable from a pass that clears something, or the loop compacts in a
circle and reports the wrong cause when it gives up.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from app.agent.compaction import (
    KEEP_LAST_ROUNDS,
    clear_tool_results,
    estimate_tokens,
    refs_from,
)
from app.agent.context import EnvironmentContext, ThreadContext, build_context
from app.agent.llm.base import ToolCall
from app.agent.tools.registry import ToolOutcome
from app.agent.verification import receipts_from

NOW = datetime(2026, 8, 14, 13, 55, tzinfo=UTC)


def outcome(price: str = "61250.10", *, is_error: bool = False) -> ToolOutcome:
    """A result of roughly the size a real one has.

    Not one quote but twenty, because a body shorter than the stub replacing it
    is deliberately left alone -- so a fixture built from a single quote would be
    testing the branch that declines to compact rather than the one that does.
    """
    body: dict[str, Any] = (
        {"error": "the feed is unreachable"}
        if is_error
        else {
            "as_of": NOW.isoformat(),
            "data_quality": {"coverage": "20/20", "stale": [], "unresolved": []},
            "quotes": [
                {"symbol": f"SYM{n:02d}", "price": price, "as_of": NOW.isoformat()}
                for n in range(20)
            ],
        }
    )
    return ToolOutcome(payload=body, is_error=is_error, stored=body, stored_bytes=len(str(body)))


def a_round(
    seq: int, *, name: str = "get_quote", is_error: bool = False
) -> tuple[tuple[ToolCall, ToolOutcome], list[dict[str, Any]]]:
    """One round, in both the shapes the loop keeps it in.

    The history pair is built exactly as `core._append_round` builds it, because
    a test that invented its own message shape would pass while the real one
    drifted underneath.
    """
    call = ToolCall(f"tu{seq}", name, {"symbols": ["BTCUSDT"], "n": seq})
    result = outcome(is_error=is_error)
    messages = [
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": call.id, "name": call.name, "input": dict(call.args)}
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": call.id,
                    "content": json.dumps(result.payload, sort_keys=True),
                    **({"is_error": True} if is_error else {}),
                }
            ],
        },
    ]
    return (call, result), messages


def conversation(
    rounds: int, *, errors: frozenset[int] = frozenset()
) -> tuple[ThreadContext, list[tuple[ToolCall, ToolOutcome]]]:
    transcript: list[tuple[ToolCall, ToolOutcome]] = []
    history: list[dict[str, Any]] = [{"role": "user", "content": "how is BTC doing"}]
    for seq in range(1, rounds + 1):
        entry, messages = a_round(seq, is_error=seq in errors)
        transcript.append(entry)
        history.extend(messages)
    thread = ThreadContext(
        system_prompt="You are a portfolio assistant.",
        prompt_version="chat@2",
        toolset_version="2",
        tool_definitions=[],
        environment=EnvironmentContext(now=NOW, base_currency="USD", timezone="UTC"),
        history=tuple(history),
    )
    return thread, transcript


def stubs_in(thread: ThreadContext) -> list[dict[str, Any]]:
    found = []
    for message in thread.history:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            body = block.get("content") if isinstance(block, dict) else None
            if not isinstance(body, str):
                continue
            parsed = json.loads(body)
            if isinstance(parsed, dict) and parsed.get("cleared") is True:
                found.append(parsed)
    return found


# -- what is cleared, and what is not ---------------------------------------


def test_the_most_recent_rounds_are_never_cleared():
    """The model asked for them a moment ago. Clearing them would guarantee a
    context_retrieve, which is compaction undoing itself at the price of a tool
    call."""
    thread, transcript = conversation(5)

    result = clear_tool_results(thread, transcript)

    assert result.cleared == 5 - KEEP_LAST_ROUNDS
    assert [s["result_ref"] for s in stubs_in(result.thread)] == ["t1", "t2", "t3"]


def test_a_turn_too_short_to_compress_says_so_rather_than_saying_nothing_is_left():
    """Two different causes with two different fixes. 'Nothing is old enough'
    means one oversized result; 'already cleared' means the context really is
    full of conversation. Reporting both as the same thing sends somebody to tune
    a threshold that was never involved."""
    thread, transcript = conversation(KEEP_LAST_ROUNDS)

    result = clear_tool_results(thread, transcript)

    assert result.cleared == 0
    assert not result.made_progress
    assert "old enough" in (result.reason or "")
    assert result.thread is thread


def test_a_context_with_no_tool_results_names_that_cause():
    thread, _ = conversation(0)

    result = clear_tool_results(thread, [])

    assert result.cleared == 0
    assert "no tool results" in (result.reason or "")


def test_an_error_result_is_never_cleared():
    """It is small, so clearing buys nothing, and its body is the record that the
    call already failed. Replace it with a stub and the model is looking at an
    invitation to retry a tool that will fail again."""
    thread, transcript = conversation(5, errors=frozenset({1}))

    result = clear_tool_results(thread, transcript)

    assert [s["result_ref"] for s in stubs_in(result.thread)] == ["t2", "t3"]
    assert result.cleared == 2


def test_the_newest_round_survives_even_when_a_caller_asks_for_zero():
    """One is a floor, not a default."""
    thread, transcript = conversation(4)

    result = clear_tool_results(thread, transcript, keep_last_rounds=0)

    assert [s["result_ref"] for s in stubs_in(result.thread)] == ["t1", "t2", "t3"]


def test_history_from_an_earlier_turn_is_structurally_untouchable():
    """Its tool_use_ids are not in this turn's transcript, so there is no ordinal
    that could name them. Clearing across turns needs a ref that can name another
    agent_run, which is layer 2."""
    thread, transcript = conversation(4)
    _, older = a_round(99)
    thread = replace(thread, history=(*older, *thread.history))

    result = clear_tool_results(thread, transcript)

    assert [s["result_ref"] for s in stubs_in(result.thread)] == ["t1", "t2"]
    # The older round's body is still verbatim.
    assert '"quotes"' in result.thread.history[1]["content"][0]["content"]


# -- the stub itself ---------------------------------------------------------


def test_the_stub_names_the_call_and_carries_no_data_envelope():
    """`as_of` and `data_quality` are what a result wears when it has data.
    Putting them on a stub is exactly what would let it be read as data."""
    thread, transcript = conversation(4)

    stub = stubs_in(clear_tool_results(thread, transcript).thread)[0]

    assert stub["cleared"] is True
    assert stub["tool"] == "get_quote"
    assert stub["args"] == {"symbols": ["BTCUSDT"], "n": 1}
    assert stub["result_ref"] == "t1"
    assert "context_retrieve" in stub["note"]
    assert "as_of" not in stub
    assert "data_quality" not in stub


def test_a_cleared_result_does_not_look_like_a_tool_that_returned_nothing():
    """Missing is not zero, applied to a new marker for absent. An empty result
    and a removed one are different facts and must not render the same."""
    thread, transcript = conversation(4)

    stub = stubs_in(clear_tool_results(thread, transcript).thread)[0]

    assert stub != {}
    assert stub.get("quotes") is None
    assert "cleared" in stub
    # And it is not an error either: nothing here says the call failed.
    assert "error" not in stub


def test_every_tool_use_still_has_its_matching_result_block():
    """The provider rejects the whole request if one is missing. Blocks are
    replaced, never dropped or reordered."""
    thread, transcript = conversation(5)

    after = clear_tool_results(thread, transcript).thread

    before_ids = [_ids(m) for m in thread.history]
    assert [_ids(m) for m in after.history] == before_ids
    assert len(after.history) == len(thread.history)


def _ids(message: dict[str, Any]) -> list[str]:
    content = message.get("content")
    if not isinstance(content, list):
        return []
    return [str(b.get("id") or b.get("tool_use_id")) for b in content]


# -- idempotence, which the loop's exit depends on ---------------------------


def test_a_second_pass_clears_nothing_and_says_which_nothing_it_is():
    """The stub is a pure function of the ref, so re-clearing produces identical
    bytes. That is what makes 'this pass changed nothing' a fact and not a
    guess -- and what stops the loop compacting until the budget runs out and
    reporting a tuning problem."""
    thread, transcript = conversation(5)

    once = clear_tool_results(thread, transcript)
    twice = clear_tool_results(once.thread, transcript)

    assert once.cleared == 3
    assert twice.cleared == 0
    assert "already cleared" in (twice.reason or "")
    assert twice.thread.history == once.thread.history


# -- the numbering, which two modules have to agree about --------------------


def test_the_stub_ordinals_are_the_ordinals_the_verifier_assigns():
    """If these ever diverge, `result_ref: t4` and `[t4:...]` name different
    calls, every retrieval quietly answers the wrong question, and nothing in
    either module looks wrong on its own."""
    _, transcript = conversation(5)

    refs = refs_from(transcript)
    receipts = receipts_from(transcript)

    assert [refs[call.id].seq for call, _ in transcript] == [r.seq for r in receipts]
    assert [refs[call.id].name for call, _ in transcript] == [r.name for r in receipts]


# -- what compaction must not touch ------------------------------------------


def test_the_cached_prefix_is_untouched():
    """Clearing rewrites the growing region only. If it moved a system block the
    whole prefix would be re-billed on the next call, which is most of what
    compaction was supposed to save."""
    thread, transcript = conversation(5)

    after = clear_tool_results(thread, transcript).thread

    assert (
        build_context(after).prefix_fingerprint()
        == build_context(thread).prefix_fingerprint()
    )


def test_no_summary_is_written():
    """Layer 1 writes no prose at all, which is why 'summaries never restate
    numbers' is satisfied structurally here rather than by a template."""
    thread, transcript = conversation(5)

    assert clear_tool_results(thread, transcript).thread.compaction_summary is None


def test_a_plain_user_message_is_left_alone():
    thread, transcript = conversation(5)

    after = clear_tool_results(thread, transcript).thread

    assert after.history[0] == {"role": "user", "content": "how is BTC doing"}


# -- the trigger -------------------------------------------------------------


def test_the_estimate_is_a_pure_function_of_the_prompt():
    """It must never read the provider's reported usage: the same recording would
    compact on one run and not on the next, and regime A exists to hold exactly
    that still."""
    thread, _ = conversation(3)
    prompt = build_context(thread)

    assert estimate_tokens(prompt) == estimate_tokens(build_context(thread))


def test_clearing_makes_the_estimate_smaller():
    thread, transcript = conversation(6)

    after = clear_tool_results(thread, transcript).thread

    assert estimate_tokens(build_context(after)) < estimate_tokens(build_context(thread))
