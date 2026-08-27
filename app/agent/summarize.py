"""Compaction layer 2: the reversible summary, and the layered hook.

Layer 1 clears tool results and invents nothing. It also cannot touch a single
byte of an earlier turn: `compaction.refs_from` enumerates *this* turn's tool
calls, so a message whose `tool_use_id` this turn did not produce is not in the
map and is never rewritten. That is a structural property rather than a rule, and
it is the reason `domain/threads.MAX_TURNS` existed as layer 2's placeholder --
a thread long enough to fill the context on its own reached the loop's first
checkpoint, found nothing to clear, and ended `budget_exceeded` with a sentence
about compaction, before any model call.

This is the other half. The turns layer 1 structurally cannot touch are exactly
the ones this replaces, and the boundary between them is not a convention: it is
`refs`, read the two opposite ways.

## What it costs, and who pays

A model call, charged to the same `agent_run` as the turn that triggered it --
Block 04 section 4 names that as the first of the summary's three constraints,
because a compaction that billed nowhere would put a hole in the one thing this
project sells. `Compaction` carries the `Usage` back and `core.run_turn` adds it
to the live `Budget`, including on the paths where the summary was **refused**:
two round trips that produced nothing still cost what they cost, and a run whose
cost drops when it goes wrong is a run nobody can reason about.

The hook is also inside `run_turn`'s wall-clock deadline for the same reason the
model call is. A limit has to be enforced where the time is spent.

## What it may not produce

`domain/summary` is the gate and its docstring carries the argument. One repair
attempt, then the pass reports no progress and the turn ends honestly -- rather
than a summary edited into compliance, which would be this codebase's oldest rule
broken in a new place: a check that mutates output is not a check.

## One pass over the whole span, whatever the span is

A pass summarizes **every** eligible turn in one call -- fifty-eight of them at the
cap -- rather than compressing the oldest few and leaving the rest. That is a chosen
limit and not an oversight, and it is worth naming because the size guard cannot see
it: `_usable` refuses a summary longer than what it replaces, which bites on a short
span and is trivially satisfied on a long one.

The reason to keep it is that granularity costs model calls. Summarizing in slices
would mean several calls per turn, each with its own gate and its own repair path, to
save context that one call already saves -- and with `max_compactions` at two, the loop
would run out of passes before it ran out of history. The reason it might not survive is
persistence: once a summary is stored, an *incremental* summary that folds new turns
into an old one is the shape that stops re-reading the whole thread, and that is where
this decision should be revisited rather than here.

## What "reversible" means here, and what it does not

The `message` table is untouched -- compaction never writes to it -- and
`build_context` re-derives the prompt from it every turn, so a summary lives for
one turn and is then gone. A bad summary cannot become a fact about the thread,
which is a stronger guarantee than the design asked for and is what makes storing
nothing the safe default rather than the lazy one.

What **is** available, since Unit 49, is retrieval within the turn. `context_retrieve`
can name a `message` row, so the summary block lists the refs of the turns it
replaced and invites the call rather than warning it off. That closes the gap this
paragraph used to describe and it changes what a summary has to be: it no longer has
to be sufficient, only to be a good enough index that the model knows *which* turn to
ask for. A summary that drops a detail now costs a tool call rather than the detail.

The refs come from `_seq`, which `store/conversations.history_for` puts on each
loaded message and `context.for_provider` strips before the request goes out. A
history assembled by hand carries none, and the header then falls back to the
sentence that says the turns cannot be retrieved -- true of that thread, and the
one thing a header must never do is promise a capability the turn does not have.

Still owed: persisting a summary on `conversation.summary` (with
`summary_upto_message_id` and `summarizer_version`, which have had no writer since
migration 007) is what would make a long thread cheap rather than merely possible.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from app.agent.budget import Usage
from app.agent.compaction import Compaction, compact_tool_results, refs_from
from app.agent.context import THIS_TURN, ThreadContext
from app.agent.llm.base import ModelError, ToolCall
from app.agent.prompts import (
    SUMMARIZER_PROMPT,
    SUMMARIZER_VERSION,
    SUMMARY_REPAIR_INSTRUCTION,
    summary_block_header,
)
from app.agent.results import format_message_ref
from app.agent.tools.registry import ToolOutcome
from app.domain import summary as rules
from app.logging_setup import get_logger

if TYPE_CHECKING:  # pragma: no cover - the annotation only, never imported at runtime
    from app.agent.core import TurnContext

log = get_logger(__name__)

# How many of the most recent completed turns are never summarized.
#
# Two, and the reason is not symmetry with `KEEP_LAST_ROUNDS`. Unit 45's whole
# point was that "and what did I pay for it?" resolves against the turn before
# it; summarizing that turn would remove the antecedent of the question being
# asked, which is the one capability multi-turn added. Two rather than one
# because a follow-up to a follow-up is ordinary and costs about 270 tokens to
# keep.
KEEP_LAST_TURNS = 2

# How many times the summarizer is asked. Two: one attempt and one repair.
#
# The same shape as `core`'s single verification repair and for the same reason -- a
# second failure of the same instruction is evidence about the instruction rather than
# about the attempt, and each attempt is a round trip somebody pays for. Written as a
# constant because it is the only thing bounding the loop below: an `attempt == 0` guard
# beside it would be a second expression of one rule, and the mutation that proved it
# redundant is why it is not there.
MAX_ATTEMPTS = 2

# The instruction that arrives as the summarizer's user message. The turns being
# summarized are the messages before it; this says what to do with them.
_SUMMARIZE_REQUEST = "Summarize the conversation above under the rules given."


@dataclass(frozen=True, slots=True)
class Eligible:
    """Which messages layer 2 may replace, and which stay.

    `reason` is filled only when `summarize` is empty, and it names which of the
    several structural cases this is -- the same discipline `_nothing_eligible`
    follows one layer down, and for the same reason: "compaction made no
    progress" sends somebody to tune a threshold, while "this thread has two
    turns and both are kept" sends them to look at one oversized tool result.
    """

    summarize: tuple[Mapping[str, Any], ...]
    kept: tuple[Mapping[str, Any], ...]
    reason: str | None = None


def eligible_turns(
    thread: ThreadContext,
    transcript: Sequence[tuple[ToolCall, ToolOutcome]],
    *,
    keep_last_turns: int = KEEP_LAST_TURNS,
) -> Eligible:
    """The completed earlier turns, minus the last few. Pure.

    ## Where this turn begins

    Read off `refs`, exactly as layer 1 reads it -- and read the opposite way. A
    message carrying a tool block whose id is in this turn's transcript belongs to
    this turn; everything before the first such message is what the driver loaded
    out of `message`. Deriving the boundary from a *count* the driver passed in
    would be a second fact that can disagree with the first, and this one cannot:
    the ids come from the transcript the loop is holding.

    ## Two things this turn puts in `history`, and only one of them has a tool block

    `core._append_round` appends the model's tool blocks, and `_this_turn_starts_at`
    finds them by id. It also folds the **question being asked** in ahead of them --
    `_folded`, so that round two does not lose it -- and a repair message can follow
    with no tool block at all. Neither of those carries an id, so neither was
    excluded, and the boundary landed one message too late.

    The consequence was not a wrong summary; it was no summary. `prior` came back
    odd, `_pairs_cleanly` refused, and layer 2 reported "the loaded history is not
    the alternating pairs this layer knows how to replace" -- a true sentence about
    the wrong list. Which meant layer 2 ran **only at the turn's first checkpoint**,
    before any tool call: exactly the case Unit 47 verified and the opposite of the
    case that matters, since a context goes over the threshold *because* tool results
    arrived. Unit 49 found it by driving compaction at a later checkpoint, which it
    had a reason to do because a summarized turn had finally become fetchable.

    So `core` marks what it appends with `THIS_TURN` and this function trims it. A
    mark is a fact; the parity it replaces was an inference that held for one
    appended message and broke at two.

    ## Whole pairs, and a shape that is asserted rather than trusted

    `history_for` returns adjacent `user`/`assistant` pairs and leaves out any
    question whose turn published nothing, precisely so the provider never sees
    two `user` roles in a row. Layer 2 removes a prefix of that list, so it takes
    whole pairs and checks the shape before it does: an odd count, a leading
    `assistant`, or content that is not a plain string means this is not the
    history this function knows how to cut, and it summarizes nothing rather than
    handing the provider a conversation that starts mid-exchange. That failure
    arrives as a provider rejection with nothing local to explain it, which is the
    worst kind to trade a guess for.
    """
    refs = refs_from(transcript)
    prior = _thread_history(thread, refs)

    if not _pairs_cleanly(prior):
        return Eligible(
            (),
            tuple(thread.history),
            reason=(
                "the loaded history is not the alternating user/assistant pairs this "
                "layer knows how to replace, so nothing was summarized"
            ),
        )

    keep_messages = max(0, keep_last_turns) * 2
    cut = len(prior) - keep_messages
    if cut <= 0:
        return Eligible(
            (),
            tuple(thread.history),
            reason=(
                f"nothing is old enough to summarize: the last {keep_last_turns} turns "
                f"are always kept and this thread has only {len(prior) // 2}"
            ),
        )
    return Eligible(tuple(prior[:cut]), tuple(thread.history[cut:]))


async def summarize_history(
    ctx: TurnContext,
    thread: ThreadContext,
    transcript: Sequence[tuple[ToolCall, ToolOutcome]],
    *,
    keep_last_turns: int = KEEP_LAST_TURNS,
) -> Compaction:
    """Replace earlier turns with a summary. One model call, or two with a repair."""
    if thread.compaction_summary:
        # One summary per turn. A summary of a summary is a lossy derivative of a
        # lossy derivative, and the only new material it could fold in is the
        # turns that were deliberately kept -- so the second pass would buy very
        # little and would spend a model call to lose the one part of the history
        # a follow-up refers to.
        return Compaction(
            thread,
            0,
            reason=(
                "the earlier turns are already summarized and the rest are kept for "
                "continuity, so there is nothing further to replace"
            ),
        )

    split = eligible_turns(thread, transcript, keep_last_turns=keep_last_turns)
    if not split.summarize:
        return Compaction(thread, 0, reason=split.reason)

    # Computed once, before the first attempt, because it is a term in the size
    # guard `_usable` applies to every attempt -- deriving it inside the loop would
    # let two attempts be judged against two different headers.
    header = summary_block_header(message_refs_of(split.summarize))

    spent = Usage()
    model: str | None = None
    messages: list[dict[str, Any]] = [
        {"role": message["role"], "content": message["content"]} for message in split.summarize
    ]
    messages.append({"role": "user", "content": _SUMMARIZE_REQUEST})

    for attempt in range(MAX_ATTEMPTS):
        try:
            completion = await ctx.llm.complete(
                system=[{"type": "text", "text": SUMMARIZER_PROMPT}],
                messages=messages,
                # No tools, and not because a summarizer has nothing to gain from
                # one. A tool call here would produce a result nothing records --
                # the transcript belongs to the turn, `record_tool_call` numbers
                # against it, and a figure fetched here could reach the summary
                # with no receipt anywhere. The empty list is the enforcement.
                tools=[],
            )
        except ModelError as exc:
            # Not the turn's failure. The caller is a compaction pass, and a pass
            # that could not run is a pass that made no progress -- `run_turn`
            # then ends the turn with its own sentence about the context being
            # over the threshold, which is the true cause.
            return Compaction(
                thread,
                0,
                reason=f"the summarizer call failed: {type(exc).__name__}: {exc}",
                usage=spent,
                usage_model=model,
            )

        spent = _add(spent, completion.usage)
        model = completion.model or model
        text = completion.text.strip()
        defects = rules.defects_in(text)

        if _usable(text, defects, split.summarize, header):
            summarized = len(split.summarize) // 2
            log.info(
                "compaction layer 2 replaced earlier turns with a summary",
                extra={
                    # The fifth version number. Logged rather than stored, because
                    # nothing persists a summary yet -- see `prompts`.
                    "summarizer_version": SUMMARIZER_VERSION,
                    "turns_summarized": summarized,
                    # Zero means the replaced turns are not fetchable back, which
                    # is a different pass from one where they are: the same summary
                    # is a complete loss in one case and an index in the other.
                    "retrievable_messages": len(message_refs_of(split.summarize)),
                    "summary_chars": len(text),
                    "replaced_chars": _size_of(split.summarize),
                    "attempts": attempt + 1,
                },
            )
            return Compaction(
                replace(
                    thread,
                    history=split.kept,
                    compaction_summary=header + text,
                ),
                0,
                summarized=summarized,
                usage=spent,
                usage_model=model,
            )

        if defects:
            # Fed back, naming what to remove -- and only when there are defects to
            # name: an empty answer and a summary longer than what it replaces are
            # both failures a repair instruction cannot describe, and asking again
            # with nothing to point at is a second call bought on hope. The loop
            # bound is what stops this repeating; see `MAX_ATTEMPTS`.
            messages = [
                *messages,
                {"role": "assistant", "content": text},
                {
                    "role": "user",
                    "content": SUMMARY_REPAIR_INSTRUCTION.format(
                        defects=rules.describe(defects)
                    ),
                },
            ]
            continue
        break

    return Compaction(
        thread,
        0,
        reason=_refusal(text, defects, split.summarize, header),
        usage=spent,
        usage_model=model,
    )


async def compact_context(
    ctx: TurnContext,
    thread: ThreadContext,
    transcript: Sequence[tuple[ToolCall, ToolOutcome]],
) -> Compaction:
    """The `ctx.compact` hook: layer 1, then layer 2 only if layer 1 found nothing.

    The order is not a preference. Layer 1 costs nothing, invents nothing and is
    reversible inside the same turn through `context_retrieve`; layer 2 costs a
    model call and replaces prose with prose. So a pass that could clear a tool
    result does that and stops, and the summary is what happens when the only
    thing left in the context is conversation -- which is exactly the shape layer 1
    is structurally unable to help with.

    A pass that clears something returns immediately rather than also summarizing.
    The loop calls back: `run_turn` re-measures, and if the context is still over
    the threshold the next pass takes the next step. Doing both here would spend a
    model call the free layer might have made unnecessary.
    """
    cleared = await compact_tool_results(ctx, thread, transcript)
    if cleared.made_progress:
        return cleared

    summarized = await summarize_history(ctx, thread, transcript)
    if summarized.made_progress or summarized.reason is None:
        return summarized
    # Both layers declined, and each has its own account of why. Reported
    # together, because "compaction made no progress" with only the second half
    # sends a reader to look at a conversation when the real answer may be that
    # this turn has one enormous tool result and two rounds.
    return replace(summarized, reason=f"{cleared.reason}; and {summarized.reason}")


def _this_turn_starts_at(
    history: Sequence[Mapping[str, Any]], refs: Mapping[str, Any]
) -> int:
    """The index of the first message this turn appended, or the length if none."""
    for index, message in enumerate(history):
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, Mapping):
                continue
            identifier = block.get("tool_use_id") or block.get("id")
            if identifier is not None and str(identifier) in refs:
                return index
    return len(history)


def _thread_history(
    thread: ThreadContext, refs: Mapping[str, Any]
) -> list[Mapping[str, Any]]:
    """The thread's earlier turns: `history` minus everything this turn put there.

    Two cuts, because this turn appends two shapes. The tool rounds are found by id
    and cut by index; the question and any repair carry no id and are found by their
    mark.

    Trimming a trailing run rather than filtering throughout. A mark in the middle
    could only come from `history` being assembled wrong, and filtering would remove
    one half of a pair -- leaving an odd list and a refusal that blames the shape of
    the history, which is the exact misdirection this function was changed to stop.
    Left where it is, the message is summarized like any other and the pairs check
    still guards the shape.
    """
    prior = list(thread.history[: _this_turn_starts_at(thread.history, refs)])
    while prior and prior[-1].get(THIS_TURN):
        prior.pop()
    return prior


def _pairs_cleanly(prior: Sequence[Mapping[str, Any]]) -> bool:
    """Whether these messages are the alternating string-content pairs we expect."""
    if len(prior) % 2:
        return False
    for index, message in enumerate(prior):
        expected = "user" if index % 2 == 0 else "assistant"
        if message.get("role") != expected or not isinstance(message.get("content"), str):
            return False
    return True


def message_refs_of(messages: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    """The `m` refs of the messages being replaced, in order. Pure.

    Empty when the history was assembled by hand rather than loaded, and the header
    reads that as "not retrievable" rather than as an empty list to print. Whole
    messages rather than whole turns, so a follow-up that needs only the question can
    fetch the question -- `history_for` pairs them adjacently, so `m3`/`m4` is one
    exchange and the model can see that from the numbers.
    """
    return tuple(
        format_message_ref(seq)
        for seq in (message.get("_seq") for message in messages)
        if isinstance(seq, int) and not isinstance(seq, bool)
    )


def _usable(
    text: str,
    defects: tuple[rules.SummaryDefect, ...],
    replaced: Sequence[Mapping[str, Any]],
    header: str,
) -> bool:
    """Three conditions, and the third is the one layer 1 also has.

    A summary no smaller than the turns it replaces makes the context larger, and
    growing the context is the direction that ends in the loop `max_compactions`
    exists to bound. Layer 1 guards the same way against a stub longer than the
    body it stands in for; the arithmetic here counts the block header too, because
    that ships with the summary and is not free -- and since Unit 49 the header
    grows with the number of turns replaced, roughly four characters each, so it is
    now a term that actually moves rather than a constant carried for honesty.
    """
    if not text or defects:
        return False
    return len(header) + len(text) < _size_of(replaced)


def _refusal(
    text: str,
    defects: tuple[rules.SummaryDefect, ...],
    replaced: Sequence[Mapping[str, Any]],
    header: str,
) -> str:
    """Why the summary was not used, in words that name the right cause."""
    if not text:
        return "the summarizer returned nothing, so there is no summary to use"
    if defects:
        return (
            "the summary still contained material a summary may not carry after one "
            f"repair: {rules.describe(defects)}"
        )
    return (
        f"the summary is {len(header) + len(text)} characters against the "
        f"{_size_of(replaced)} it would replace, so using it would grow the context"
    )


def _size_of(messages: Sequence[Mapping[str, Any]]) -> int:
    return sum(len(str(message.get("content", ""))) for message in messages)


def _add(spent: Usage, more: Usage) -> Usage:
    """Accumulate usage across the summarizer's attempts.

    Two calls are two charges. `Budget.add` is called once with the total rather
    than once per attempt only because the pass returns once -- the arithmetic is
    the same and the seam is narrower.
    """
    return Usage(
        input_tokens=spent.input_tokens + more.input_tokens,
        output_tokens=spent.output_tokens + more.output_tokens,
        cache_creation_input_tokens=(
            spent.cache_creation_input_tokens + more.cache_creation_input_tokens
        ),
        cache_read_input_tokens=spent.cache_read_input_tokens + more.cache_read_input_tokens,
    )


__all__ = [
    "KEEP_LAST_TURNS",
    "Eligible",
    "compact_context",
    "eligible_turns",
    "summarize_history",
]
