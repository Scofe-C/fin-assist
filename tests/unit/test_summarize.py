"""Compaction layer 2: which turns it may replace, what it refuses, and what it charges.

Layer 1 clears tool results and structurally cannot touch an earlier turn --
`refs_from` enumerates *this* turn's calls. Layer 2 is the other half, and the boundary
between them is the same map read the opposite way, which is what these tests pin
first: not "layer 2 leaves this turn alone" as a rule somebody wrote down, but that the
two functions partition the history between them.

The rest is about the paths that cost money. A summary is a model call, so every one of
its outcomes -- accepted, repaired, refused twice, empty, larger than what it replaced,
provider error -- has to end with the tokens charged to the same run, because a run that
gets cheaper when it goes wrong is a run nobody can reason about.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from app.agent.budget import Budget, Usage, preset_for
from app.agent.compaction import KEEP_LAST_ROUNDS
from app.agent.context import (
    THIS_TURN,
    EnvironmentContext,
    ThreadContext,
    build_context,
    for_provider,
)
from app.agent.core import TurnContext
from app.agent.llm.base import Completion, ModelError, ToolCall
from app.agent.prompts import (
    SUMMARIZER_PROMPT,
    SUMMARY_BLOCK_NO_REFS,
    summary_block_header,
)
from app.agent.results import MemoryTurnStore
from app.agent.summarize import (
    KEEP_LAST_TURNS,
    _usable,
    compact_context,
    eligible_turns,
    summarize_history,
)
from app.agent.tools.registry import Registry, ToolOutcome
from app.domain.summary import defects_in

# No module-level `asyncio` mark: `asyncio_mode = "auto"` handles the async tests, and
# the eligibility half of this file is synchronous because `eligible_turns` is pure.
NOW = datetime(2026, 8, 26, 20, 0, tzinfo=UTC)

# Long enough that a summary can be smaller than it. The size guard is real -- a summary
# no shorter than the turns it replaces would grow the context -- so a test using
# one-word turns would exercise the refusal rather than the success.
QUESTION = "What is the portfolio worth, and which holdings moved it most this month? " * 3
ANSWER = "It is worth a good deal more than last month, and the memory names led. " * 3

CLEAN_SUMMARY = (
    "The user asked what the portfolio is worth and which holdings moved it, and said "
    "they care about the US equities rather than the crypto side."
)


class ScriptedLLM:
    """A client that answers with the texts it was given, in order.

    `ReplayLLMClient` is the shared one and is not used here: it asserts on the *turn*
    shape and raises when a recording is exhausted, which is exactly right for the loop
    and wrong for a summarizer that may legitimately be called once or twice. What these
    tests need is control over the second answer and a record of what was sent.
    """

    model = "gemini-3.5-flash"
    model_params: Mapping[str, Any] = {}
    fallbacks: Sequence[str] = ()

    def __init__(self, *texts: str, usage: Usage | None = None, error: Exception | None = None):
        self.texts = list(texts)
        self.usage = usage or Usage(input_tokens=100, output_tokens=20)
        self.error = error
        self.calls: list[dict[str, Any]] = []

    async def complete(
        self,
        *,
        system: Sequence[Mapping[str, Any]],
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> Completion:
        self.calls.append(
            {"system": list(system), "messages": list(messages), "tools": list(tools)}
        )
        if self.error is not None:
            raise self.error
        text = self.texts.pop(0) if self.texts else ""
        return Completion(
            text=text, stop_reason="end_turn", usage=self.usage, model=self.model
        )


def history_of(turns: int) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    for index in range(turns):
        messages.append({"role": "user", "content": f"{QUESTION} ({index})"})
        messages.append({"role": "assistant", "content": f"{ANSWER} ({index})"})
    return messages


def round_of(call_id: str) -> list[dict[str, Any]]:
    """One tool-call round as `core._append_round` writes it."""
    return [
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": call_id, "name": "get_positions", "input": {}}
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": call_id, "content": "{}"}
            ],
        },
    ]


def thread_of(history: Sequence[Mapping[str, Any]], **over: Any) -> ThreadContext:
    base: dict[str, Any] = {
        "system_prompt": "You are a portfolio assistant.",
        "prompt_version": "chat@3",
        "toolset_version": "1",
        "tool_definitions": [],
        "environment": EnvironmentContext(now=NOW, base_currency="USD", timezone="UTC"),
        "history": tuple(history),
        "user_message": "and what did I pay for it?",
    }
    base.update(over)
    return ThreadContext(**base)


def transcript_of(*call_ids: str) -> list[tuple[ToolCall, ToolOutcome]]:
    return [
        (
            ToolCall(id=call_id, name="get_positions", args={}),
            ToolOutcome(payload={"ok": True}, is_error=False, stored={}, stored_bytes=2),
        )
        for call_id in call_ids
    ]


def context_with(llm: ScriptedLLM) -> TurnContext:
    return TurnContext(
        thread=thread_of([]),
        llm=llm,  # type: ignore[arg-type]
        tools=Registry([]),
        store=MemoryTurnStore(),
        budget_spec=preset_for("chat"),
        trigger="chat",
    )


# -- which turns are eligible ------------------------------------------------


def test_the_two_layers_partition_the_history():
    """The boundary is `refs`, read the opposite way, and nothing else.

    Layer 1 rewrites a message iff its tool blocks are in this turn's transcript; layer 2
    may replace a message iff they are not. Asserting the partition rather than each half
    separately is what makes it impossible for a later change to leave a message that
    both layers claim, or one that neither does.
    """
    history = [*history_of(5), *round_of("call_a"), *round_of("call_b")]
    thread = thread_of(history)
    split = eligible_turns(thread, transcript_of("call_a", "call_b"))

    assert len(split.summarize) == (5 - KEEP_LAST_TURNS) * 2
    # Everything layer 2 took is a plain conversation message; everything it left
    # includes both rounds of this turn.
    assert all(isinstance(message["content"], str) for message in split.summarize)
    assert list(split.summarize) + list(split.kept) == history


def test_this_turns_rounds_are_never_eligible_even_with_no_prior_history():
    split = eligible_turns(thread_of(round_of("call_a")), transcript_of("call_a"))
    assert split.summarize == ()
    assert "only 0" in (split.reason or "")


def test_the_last_turns_are_kept_because_a_follow_up_refers_to_them():
    """`KEEP_LAST_TURNS` is not symmetry with layer 1's window -- see the constant.

    "And what did I pay for it?" resolves against the turn before it. Summarizing that
    turn removes the antecedent of the question being asked, which is the capability
    multi-turn was added for.
    """
    split = eligible_turns(thread_of(history_of(KEEP_LAST_TURNS)), [])
    assert split.summarize == ()

    split = eligible_turns(thread_of(history_of(KEEP_LAST_TURNS + 1)), [])
    assert len(split.summarize) == 2
    assert len(split.kept) == KEEP_LAST_TURNS * 2


def test_a_history_that_is_not_clean_pairs_is_refused_rather_than_cut():
    """A provider rejects two adjacent `user` roles, with nothing local to explain it.

    `history_for` guarantees adjacent pairs. If it ever stops, this refuses to guess.
    """
    odd = [{"role": "user", "content": QUESTION}, *history_of(3)]
    split = eligible_turns(thread_of(odd), [])
    assert split.summarize == ()
    assert "alternating" in (split.reason or "")

    leading_assistant = [{"role": "assistant", "content": ANSWER}, *history_of(3)[1:]]
    assert eligible_turns(thread_of(leading_assistant), []).summarize == ()


def test_what_is_kept_still_begins_a_turn():
    """The half of the pair rule that a provider would notice."""
    split = eligible_turns(thread_of(history_of(6)), [])
    assert split.kept[0]["role"] == "user"
    assert len(split.kept) % 2 == 0


# -- the summary itself ------------------------------------------------------


async def test_an_accepted_summary_replaces_the_turns_and_charges_the_run():
    llm = ScriptedLLM(CLEAN_SUMMARY)
    thread = thread_of(history_of(6))
    result = await summarize_history(context_with(llm), thread, [])

    assert result.made_progress and result.summarized == 6 - KEEP_LAST_TURNS
    assert result.cleared == 0
    assert len(result.thread.history) == KEEP_LAST_TURNS * 2
    assert result.thread.compaction_summary == SUMMARY_BLOCK_NO_REFS + CLEAN_SUMMARY
    # The cost comes back on the pass, because the `Budget` lives in `run_turn`.
    assert result.usage == llm.usage
    assert result.usage_model == llm.model


async def test_the_assembled_prompt_carries_the_summary_and_not_the_turns():
    """The claim the whole layer rests on, checked where it actually lands.

    Every other test here stops at `thread.compaction_summary`. What matters is the
    prompt: the summary has to appear as a system block, the replaced turns have to be
    gone from `messages`, and the kept ones have to still be there. A field set correctly
    and rendered nowhere would pass everything else in this file.
    """
    llm = ScriptedLLM(CLEAN_SUMMARY)
    thread = thread_of(history_of(6))
    before = build_context(thread)
    result = await summarize_history(context_with(llm), thread, [])

    after = build_context(result.thread)
    rendered = json.dumps(for_provider(after), ensure_ascii=False)
    assert CLEAN_SUMMARY in rendered
    assert SUMMARY_BLOCK_NO_REFS.strip() in rendered
    # The first four turns are gone from the message list; the last two are not.
    assert len(after.messages) == len(before.messages) - (6 - KEEP_LAST_TURNS) * 2
    assert f"({6 - KEEP_LAST_TURNS - 1})" not in json.dumps(list(after.messages))
    assert f"({6 - 1})" in json.dumps(list(after.messages))
    # And it is a system block rather than a message, which is where segment [6] lives.
    assert any(CLEAN_SUMMARY in block.get("text", "") for block in after.system)


async def test_the_summarizer_is_given_no_tools():
    """Not tidiness. A tool call here writes to no transcript.

    `record_tool_call` numbers against the turn, and a figure fetched by the summarizer
    could reach the summary with no receipt anywhere -- the exact failure the whole layer
    is built to avoid, arriving through the side door.
    """
    llm = ScriptedLLM(CLEAN_SUMMARY)
    await summarize_history(context_with(llm), thread_of(history_of(4)), [])
    assert llm.calls[0]["tools"] == []


async def test_a_summary_with_a_number_is_repaired_once_and_then_refused():
    """Two attempts, both charged, and the prose is never edited into compliance.

    A check that mutates output is not a check. So the failing summary is not stripped of
    its digits and used; the pass reports no progress and names what it saw.
    """
    llm = ScriptedLLM(
        "They asked about the portfolio, worth $412,880.14.",
        "They asked about the portfolio, up 5% on the month.",
        usage=Usage(input_tokens=100, output_tokens=20),
    )
    result = await summarize_history(context_with(llm), thread_of(history_of(6)), [])

    assert not result.made_progress
    assert "after one repair" in (result.reason or "")
    assert "5%" in (result.reason or "")
    assert len(llm.calls) == 2
    # Both round trips are charged. This is the path where under-reporting would matter
    # most: the run that spent the most and produced nothing.
    assert result.usage == Usage(input_tokens=200, output_tokens=40)
    # And the repair instruction quoted the first attempt's defect back.
    assert "$412,880.14" in str(llm.calls[1]["messages"][-1]["content"])


async def test_a_repaired_summary_is_used():
    llm = ScriptedLLM("worth $412,880.14 today", CLEAN_SUMMARY)
    result = await summarize_history(context_with(llm), thread_of(history_of(6)), [])
    assert result.made_progress
    assert result.thread.compaction_summary == SUMMARY_BLOCK_NO_REFS + CLEAN_SUMMARY
    assert result.usage == Usage(input_tokens=200, output_tokens=40)


async def test_an_empty_answer_is_not_repaired():
    """There is nothing to quote back, so a second call would be bought on hope."""
    llm = ScriptedLLM("", CLEAN_SUMMARY)
    result = await summarize_history(context_with(llm), thread_of(history_of(6)), [])
    assert not result.made_progress
    assert "returned nothing" in (result.reason or "")
    assert len(llm.calls) == 1


async def test_a_summary_no_smaller_than_the_turns_is_refused():
    """Growing the context is the direction that ends in the loop `max_compactions` bounds.

    The header ships with the summary and is counted, which is what makes this a real
    bound rather than one a long preamble walks past.
    """
    bulky = "The user asked a series of questions about their holdings. " * 40
    llm = ScriptedLLM(bulky)
    result = await summarize_history(context_with(llm), thread_of(history_of(3)), [])
    assert not result.made_progress
    assert "grow the context" in (result.reason or "")
    assert result.usage is not None


async def test_a_provider_error_is_the_passs_failure_and_not_the_turns():
    llm = ScriptedLLM(error=ModelError("upstream is down"))
    result = await summarize_history(context_with(llm), thread_of(history_of(6)), [])
    assert not result.made_progress
    assert "summarizer call failed" in (result.reason or "")


async def test_a_thread_that_already_carries_a_summary_is_not_summarized_again():
    """One summary per turn: the only new material would be the turns kept on purpose."""
    llm = ScriptedLLM(CLEAN_SUMMARY)
    thread = thread_of(history_of(6), compaction_summary="already summarized")
    result = await summarize_history(context_with(llm), thread, [])
    assert not result.made_progress
    assert "already summarized" in (result.reason or "")
    assert llm.calls == []


# -- the composed hook -------------------------------------------------------


async def test_layer_1_runs_first_and_layer_2_is_not_called_when_it_worked():
    """The free, lossless layer always goes first, and a pass does one thing.

    A pass that cleared something returns immediately: `run_turn` re-measures and calls
    back if the context is still too big. Doing both here would spend a model call the
    free layer might have made unnecessary.
    """
    llm = ScriptedLLM(CLEAN_SUMMARY)
    history = [
        *history_of(6),
        *round_of("call_a"),
        *round_of("call_b"),
        *round_of("call_c"),
    ]
    # A body long enough that the stub is an improvement, or layer 1 declines it.
    history[-1] = {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "call_c", "content": "x" * 4000}
        ],
    }
    history[-3] = {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "call_b", "content": "y" * 4000}
        ],
    }
    history[-5] = {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "call_a", "content": "z" * 4000}
        ],
    }
    result = await compact_context(
        context_with(llm),
        thread_of(history),
        transcript_of("call_a", "call_b", "call_c"),
    )

    assert result.cleared == 1 and result.summarized == 0
    assert llm.calls == []
    assert result.thread.compaction_summary is None


async def test_layer_2_runs_when_layer_1_has_nothing_to_clear():
    """The case `MAX_TURNS` used to have to prevent: history and nothing else."""
    llm = ScriptedLLM(CLEAN_SUMMARY)
    result = await compact_context(context_with(llm), thread_of(history_of(6)), [])
    assert result.summarized == 6 - KEEP_LAST_TURNS
    assert len(llm.calls) == 1


async def test_both_layers_declining_reports_both_reasons():
    """One sentence per layer, because they send a reader to different places.

    "Compaction made no progress" carrying only the conversation half sends somebody to
    look at a thread when the answer may be one enormous tool result in a round layer 1
    is not allowed to touch.
    """
    llm = ScriptedLLM(CLEAN_SUMMARY)
    history = [*history_of(KEEP_LAST_TURNS), *round_of("call_a")]
    result = await compact_context(
        context_with(llm), thread_of(history), transcript_of("call_a")
    )
    assert not result.made_progress
    reason = result.reason or ""
    assert "old enough to clear" in reason
    assert "old enough to summarize" in reason
    assert KEEP_LAST_ROUNDS >= 1


async def test_the_charge_reaches_a_budget_the_way_run_turn_makes_it():
    """The seam, exercised end to end without the loop.

    `Compaction.usage` exists because the `Budget` is a local in `run_turn` and the hook
    cannot reach it. This asserts the arithmetic that closes the gap: the same numbers,
    added to a real `Budget`, move `cost_usd`.
    """
    llm = ScriptedLLM(CLEAN_SUMMARY, usage=Usage(input_tokens=4000, output_tokens=200))
    result = await summarize_history(context_with(llm), thread_of(history_of(6)), [])

    budget = Budget(preset_for("chat"), llm.model)
    before = budget.snapshot()["cost_usd"]
    assert result.usage is not None
    budget.add(result.usage, result.usage_model)
    assert budget.snapshot()["cost_usd"] != before
    assert budget.snapshot()["tokens_in"] == result.usage.input_tokens
    assert budget.snapshot()["tokens_out"] == result.usage.output_tokens


# -- the summary block names what it replaced --------------------------------
#
# Layer 3's other half, from layer 2's side. Until Unit 49 the block ended "they
# cannot be retrieved during this turn", which was true; now the turns have refs
# and the block has to hand them over, or the capability exists and nothing tells
# the model it does.


def loaded_history(turns: int, *, first_seq: int = 1) -> list[dict[str, Any]]:
    """`history_of`, plus the `_seq` a real load carries.

    Two functions rather than a flag, because the *absence* of `_seq` is a case
    this file has to keep exercising: it is what a hand-assembled thread looks
    like, and it is the branch that must not promise a ref.
    """
    messages = history_of(turns)
    for offset, message in enumerate(messages):
        message["_seq"] = first_seq + offset
    return messages


async def test_the_block_names_the_refs_of_the_turns_it_replaced():
    llm = ScriptedLLM(CLEAN_SUMMARY)
    thread = thread_of(loaded_history(6))

    result = await summarize_history(context_with(llm), thread, [])

    summary = result.thread.compaction_summary
    assert summary is not None
    # Four turns replaced, two kept: eight messages, m1 through m8.
    assert "m1, m2, m3, m4, m5, m6, m7, m8" in summary
    assert "context_retrieve" in summary
    # And the kept turns are not offered, because they are still in the prompt --
    # a ref to something the model can already read is a tool call bought for
    # nothing.
    assert "m9" not in summary


async def test_the_block_says_the_opposite_when_the_turns_have_no_refs():
    """The honest fallback, and the reason it survived rather than being deleted.

    A `ThreadContext` assembled by hand carries no `_seq` -- every other test in
    this file, and `evals/harness.py` until a case gets a thread. A header that
    promised refs there would cost the model a tool call to discover they do not
    resolve, which is the exact failure the original sentence was written to avoid.
    """
    llm = ScriptedLLM(CLEAN_SUMMARY)

    result = await summarize_history(context_with(llm), thread_of(history_of(6)), [])

    assert result.thread.compaction_summary == SUMMARY_BLOCK_NO_REFS + CLEAN_SUMMARY
    assert "context_retrieve" not in SUMMARY_BLOCK_NO_REFS


async def test_the_refs_reach_the_prompt_and_the_seq_does_not():
    """Both halves of the same plumbing, checked where they land.

    `_seq` is ours: it travels on the message so the ref can be derived from it,
    and `for_provider` strips it on the way out. Asserting only the first would
    pass with an unknown field in every history message on the wire.
    """
    llm = ScriptedLLM(CLEAN_SUMMARY)
    result = await summarize_history(
        context_with(llm), thread_of(loaded_history(6)), []
    )

    sent = for_provider(build_context(result.thread))
    rendered = json.dumps(sent, ensure_ascii=False)

    assert "m1, m2" in rendered
    assert "_seq" not in rendered
    assert all("_seq" not in message for message in sent["messages"])


async def test_a_ref_in_the_header_is_not_a_defect_in_the_summary():
    """The split Unit 49 rests on, asserted so it cannot be closed by tidying.

    `domain/summary` refuses any digit, and `m1` is a digit. It is legal here only
    because the gate runs on the model's text before the header is joined to it --
    so the same characters are a refusal in one string and an address in the other.
    Merging the two checks would make the block refuse itself.
    """
    llm = ScriptedLLM(CLEAN_SUMMARY)
    thread = thread_of(loaded_history(6))

    result = await summarize_history(context_with(llm), thread, [])

    summary = result.thread.compaction_summary
    assert summary is not None
    assert defects_in(CLEAN_SUMMARY) == ()
    # The joined block would not pass the gate, and does not have to.
    assert defects_in(summary) != ()


def test_the_summarizer_is_never_asked_to_write_a_ref():
    """The corollary. A prompt asking for `m3` would ask for a guaranteed refusal."""
    assert "context_retrieve" not in SUMMARIZER_PROMPT
    assert "m1" not in SUMMARIZER_PROMPT


def test_the_header_grows_with_the_turns_and_the_size_guard_counts_it():
    """It stopped being a constant, so the guard has to read the one in play.

    A hundred replaced turns is roughly four hundred characters of refs, which on a
    short thread is the difference between a summary that shrinks the context and
    one that grows it. Measuring the relationship rather than a figure: the test
    survives a reworded header and fails a header the guard stopped reading.
    """
    text = "a summary"
    short = summary_block_header(("m1", "m2"))
    long = summary_block_header(tuple(f"m{n}" for n in range(1, 41)))
    assert len(long) > len(short)

    # Sized from the short header rather than hardcoded, so the test measures the
    # relationship and survives a reworded block.
    replaced = [{"role": "user", "content": "x" * (len(short) + len(text) + 1)}]

    assert _usable(text, (), replaced, short) is True
    # Same summary, same replaced turns, and only the header moved.
    assert _usable(text, (), replaced, long) is False


# -- the boundary after this turn has appended something ----------------------
#
# Every test above drives layer 2 at the turn's **first** checkpoint, where
# `history` is exactly what the driver loaded. That is the case Unit 47 verified
# and it is the case that does not matter: a context goes over the threshold
# *because* tool results arrived, so the checkpoint that fires in production is a
# later one, and at a later one `core` has already folded the question in.
#
# Unit 49 found it live -- gemini, a sixty-turn thread, two tool calls, and layer 2
# refusing with "the loaded history is not the alternating user/assistant pairs
# this layer knows how to replace". A true sentence about the wrong list.


def question_of(text: str = "and what did I pay for it?") -> dict[str, Any]:
    """The current question as `core._folded` puts it into history."""
    return {"role": "user", "content": text, THIS_TURN: True}


def test_the_question_this_turn_is_asking_is_not_part_of_the_thread():
    """The regression, at the level where it lives.

    Six loaded turns plus the folded question is thirteen messages. Before the mark
    that made `prior` odd, `_pairs_cleanly` refused, and layer 2 reported a
    malformed history rather than summarizing four turns.
    """
    history = [*loaded_history(6), question_of()]
    transcript = transcript_of("tu1")
    thread = thread_of([*history, *round_of("tu1")], user_message="")

    split = eligible_turns(thread, transcript)

    assert split.reason is None
    assert len(split.summarize) == (6 - KEEP_LAST_TURNS) * 2
    # And the question is still there afterwards -- it is kept, not replaced.
    assert any(m.get(THIS_TURN) for m in split.kept)


def test_a_repair_message_is_this_turns_too():
    """`_append_repair` appends with no tool block, and may be the only thing appended.

    A verification repair happens after the model has stopped calling tools, so
    there is no later round whose id could mark the boundary. Two appended messages
    is also what broke the parity rule the mark replaced: one made the count odd,
    two made it even again and would have had layer 2 summarize the question and
    the repair as though they were a prior turn.
    """
    history = [
        *loaded_history(6),
        question_of(),
        {"role": "user", "content": "Verification failed: ...", THIS_TURN: True},
    ]

    split = eligible_turns(thread_of(history, user_message=""), [])

    assert split.reason is None
    assert len(split.summarize) == (6 - KEEP_LAST_TURNS) * 2
    assert all(not m.get(THIS_TURN) for m in split.summarize)


def test_only_a_trailing_run_is_trimmed():
    """Trimming from the end, not filtering throughout, and the difference is visible.

    A marked message among the loaded turns could only come from `history` being
    assembled wrong, and it stays where it is: `prior` still has to pair cleanly and
    still does, so the message is summarized like any other. Filtering throughout
    would instead remove one half of a pair, leave an odd list, and turn a bug in
    `core` into layer 2 reporting a malformed history -- which is precisely the
    misdirection this whole boundary change was fixing.
    """
    history = loaded_history(6)
    history[2] = {**history[2], THIS_TURN: True}

    split = eligible_turns(thread_of([*history, question_of()], user_message=""), [])

    assert split.reason is None
    assert len(split.summarize) == (6 - KEEP_LAST_TURNS) * 2
    assert any(m.get(THIS_TURN) for m in split.summarize)


async def test_layer_2_runs_at_a_later_checkpoint_and_the_refs_survive_it():
    """The whole thing, end to end, in the shape production actually takes.

    A tool round has happened, the question has been folded in, and the context is
    over the threshold. Layer 1 has nothing old enough to clear -- one round, and
    two are always kept -- so layer 2 runs, and the block it writes names the refs
    of the turns it replaced. Before the mark this asserted nothing: the pass
    refused and `compaction_summary` stayed `None`.
    """
    llm = ScriptedLLM(CLEAN_SUMMARY)
    thread = thread_of(
        [*loaded_history(6), question_of(), *round_of("tu1")], user_message=""
    )

    result = await summarize_history(context_with(llm), thread, transcript_of("tu1"))

    summary = result.thread.compaction_summary
    assert summary is not None
    assert "m1, m2, m3, m4, m5, m6, m7, m8" in summary
    assert result.summarized == 6 - KEEP_LAST_TURNS


async def test_the_refs_survive_a_layer_1_pass():
    """The case with the most history to lose, and it fails silently if it breaks.

    A long thread with three or more tool rounds compacts twice: layer 1 clears the
    oldest round, `run_turn` re-measures, and only then does layer 2 summarize. So
    layer 2 runs on a history layer 1 has already rewritten -- and `_seq` lives in
    those mappings.

    If layer 1 rebuilt untouched messages as `{"role", "content"}` instead of
    leaving them alone, `_seq` would be gone by the second pass,
    `message_refs_of` would return `()`, and `summary_block_header` would fall
    back to the sentence saying the turns cannot be retrieved. No error and no
    failing test: the capability would simply not be there, in the thread that
    needs it most. It holds because `_result_blocks` only matches messages
    carrying this turn's `tool_result` blocks, and a loaded message has string
    content -- a structural property, so it is asserted rather than trusted.
    """
    # Bulky, because layer 1 declines to replace a body smaller than its own stub --
    # `round_of`'s `"{}"` is, so a test built on it would exercise the refusal.
    def bulky(call_id: str) -> list[dict[str, Any]]:
        rounds = round_of(call_id)
        rounds[1]["content"][0]["content"] = json.dumps({"quotes": ["x" * 40] * 40})
        return rounds

    transcript = transcript_of("tu1", "tu2", "tu3")
    thread = thread_of(
        [
            *loaded_history(6),
            question_of(),
            *bulky("tu1"),
            *bulky("tu2"),
            *bulky("tu3"),
        ],
        user_message="",
    )
    ctx = context_with(ScriptedLLM(CLEAN_SUMMARY))

    # Pass one: layer 1 has three rounds and keeps two, so it clears the oldest and
    # returns without spending a model call.
    first = await compact_context(ctx, thread, transcript)
    assert first.cleared == 1
    assert first.summarized == 0
    assert first.thread.compaction_summary is None

    # Pass two, on layer 1's output: nothing left to clear, so layer 2 runs.
    second = await compact_context(ctx, first.thread, transcript)
    assert second.summarized == 6 - KEEP_LAST_TURNS
    summary = second.thread.compaction_summary
    assert summary is not None
    assert "m1, m2, m3, m4, m5, m6, m7, m8" in summary
