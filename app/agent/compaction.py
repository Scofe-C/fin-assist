"""Compaction layer 1: tool-result clearing. Pure, and it invents nothing.

Block 04 designs three layers. This is the first and, for now, the only one:
tool results older than the last few rounds are removed from the prompt and
replaced by a stub naming the call. Zero model cost, and no information is lost
-- the result is still in `agent_tool_call`, still in the turn's transcript, and
`context_retrieve` hands it back on request.

Layer 2, the reversible summary, is `agent/summarize.py` and is deliberately not
here: it calls a model, and this module is pure. The two are composed by
`summarize.compact_context`, which runs this first and summarizes only when this
found nothing -- clearing costs nothing and invents nothing, so it is never worth
spending a model call to skip it. Nothing in this module writes
`ThreadContext.compaction_summary`.

## What compaction may and may not touch

It rewrites the prompt. It does not touch the transcript, and the distinction is
the whole safety argument. `run_turn` accumulates `list[tuple[ToolCall,
ToolOutcome]]` beside the history and hands *that* to the verifier, so clearing
changes what the model can see and never what `numeric_verify` treats as
sourced. A figure the model quotes from a result cleared three rounds ago is
still checked against the value the tool really returned, and still passes. That
is not a hole to be closed by pruning the transcript to match -- it is the same
"same values, two lifetimes" split the L0 question settled in Unit 6b, and a
test asserts it in both directions so nobody closes it by accident.

It also never touches the `message` table, which no code here could reach in any
case: this module takes a `ThreadContext` and returns one.

## The numbering comes from the transcript, not from the history

A stub says `result_ref: "t3"`, and `[t3:...]` in the answer has to mean the same
call or the ref is one the model cannot act on and cannot be told is wrong. So
the ordinals are built by walking the transcript -- exactly what
`verification.receipts_from` does, one-based, same order.

Reading them off the history instead would have been shorter and wrong. History
can carry earlier turns of the conversation, loaded from `message` by the driver,
and counting their tool calls would shift every ordinal in this turn. Keying off
the transcript also scopes clearing for free: a block whose `tool_use_id` was not
produced by this turn is not in the map, so it is never touched. Clearing across
turns needs a ref that can name another `agent_run`, and that is layer 2.

## Why the count comes back, and not just a thread

The hook returns `Compaction`, not `ThreadContext`. A pass that cleared nothing
and a pass that cleared four look identical from the outside, and the loop has to
tell them apart or it compacts in a circle until `max_compactions` runs out and
reports a budget problem where there was a structural one. That is the same seam
mistake Unit 6c found in the verify hook, which returned `str | None` and threw
the verdict away; it is cheaper to widen the return type than to rediscover it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from app.agent.budget import Usage
from app.agent.context import AssembledPrompt, ThreadContext, for_provider
from app.agent.llm.base import LLMClient, ToolCall
from app.agent.results import format_ref
from app.agent.tools.registry import ToolOutcome

if TYPE_CHECKING:  # pragma: no cover - the annotation only, never imported at runtime
    from app.agent.core import TurnContext

# How many of the most recent tool-call rounds are never cleared. Two rather than
# one because the model asked for the newest results a moment ago: clearing them
# guarantees an immediate `context_retrieve`, which is compaction that costs a
# tool call to undo itself. Two rather than one also because chat allows ten tool
# calls and an answer comparing the last round to the one before it is ordinary.
#
# The consequence is that a turn with this many rounds or fewer is structurally
# incompressible. That is not an edge case to be surprised by later -- it is why
# `Compaction.reason` distinguishes "nothing is old enough" from "everything old
# is already cleared".
KEEP_LAST_ROUNDS = 2

# The threshold a driver uses if it has no opinion. Well under chat's 60k
# `max_tokens_total`, because the point of compacting is to leave room for the
# answer rather than to arrive at the limit with the context exactly full.
DEFAULT_COMPACT_THRESHOLD = 30_000

# Bytes per token. A crude constant on purpose: this number decides whether to
# compact, not what anything costs, and `Budget` does the accounting from the
# provider's own `usage`.
_BYTES_PER_TOKEN = 4

CLEARED_NOTE = (
    "This result was cleared from the context to make room. It is not empty and "
    "it is not gone: call context_retrieve with this ref to read the full result "
    "again."
)


@dataclass(frozen=True, slots=True)
class CallRef:
    """One tool call as compaction needs to describe it."""

    seq: int
    name: str
    args: Mapping[str, Any]
    is_error: bool

    @property
    def ref(self) -> str:
        return format_ref(self.seq)


@dataclass(frozen=True, slots=True)
class Compaction:
    """One pass, whichever layer ran.

    `cleared` counts tool results layer 1 removed; `summarized` counts earlier
    conversation turns layer 2 replaced. Two counters rather than one total,
    because they are two different events with two different costs and a caller
    reading "3" would not know whether a model was called.

    `usage` is why this type exists in this shape at all. Layer 2 spends tokens
    and the `Budget` lives in `run_turn`, not in the hook -- so a pass that
    charged nowhere would take the summary's cost out of `agent_run.cost_usd`,
    which is Block 04's first constraint on summarizing and one of the few
    numbers this project sells. It is returned on the **failure** paths too: two
    refused attempts cost what they cost, and a run that gets cheaper when it goes
    wrong cannot be reasoned about. This is the same seam lesson as Unit 6c's
    verify hook, which returned `str | None` and threw the verdict away.
    """

    thread: ThreadContext
    cleared: int
    reason: str | None = None
    summarized: int = 0
    usage: Usage | None = None
    # Whoever answered, which is not necessarily `ctx.llm.model`: a client with a
    # fallback chain can degrade, and `Budget.add` prices against the responder.
    usage_model: str | None = None

    @property
    def made_progress(self) -> bool:
        return self.cleared > 0 or self.summarized > 0


def estimate_tokens(prompt: AssembledPrompt) -> int:
    """A local, deterministic estimate of the assembled prompt's size.

    Never the provider's reported `usage`, and never a counting endpoint. Both
    would make the compaction trigger depend on something outside the recording,
    so the same trace could compact on one run and not on the next -- and replay
    regime A exists precisely to hold that still. An estimate is enough for a
    threshold; it is not used for billing, where `Budget` reads real numbers.
    """
    blob = json.dumps(for_provider(prompt), sort_keys=True, ensure_ascii=False)
    return len(blob.encode("utf-8")) // _BYTES_PER_TOKEN


def threshold_for(client: LLMClient, default: int = DEFAULT_COMPACT_THRESHOLD) -> int:
    """The token estimate above which this turn must compact, for this client.

    `default` unless the client owns a smaller ceiling of its own, which is the one
    thing `LLMClient.context_budget` exists to say. A local model's window is set by
    us and enforced by the server *silently*, so its client refuses a response whose
    prompt reached it -- and if the driver went on compacting at 30,000 while that
    refusal fired at about 27,300, the turn would die before either layer ever ran.
    Compaction would be unreachable code on that provider.

    `min` rather than "whatever the client says", because the default is also a
    ceiling: it exists to leave room for an answer inside a much larger window, and a
    client with a big context does not stop that being a good idea.

    Read with `getattr`, and that is not laxity. `LLMClient` is a structural Protocol
    with a *default* for this member, exactly as it has for `fallbacks` -- and a
    default in a Protocol is not inherited by the classes that satisfy it, because
    none of them subclass it. So a client that declares nothing has no ceiling of its
    own, which is the same answer the two hosted ones give explicitly and the right
    one for every test double. The alternative was found the hard way: an attribute
    read straight off the client turned a fake with three members into a turn that
    died mid-flight, ten seconds into a contract test, with an AttributeError nowhere
    near the seam it came from.
    """
    budget = getattr(client, "context_budget", None)
    return default if budget is None else min(default, budget)


def refs_from(
    transcript: Sequence[tuple[ToolCall, ToolOutcome]],
) -> dict[str, CallRef]:
    """Map each provider `tool_use_id` to its one-based ordinal for this turn.

    `enumerate(..., start=1)`, the same numbering `verification.receipts_from`
    uses, and a test asserts the two agree. If they ever diverge, a stub saying
    `t4` and an annotation saying `[t4:...]` name different calls, and every
    retrieval is quietly answering the wrong question.
    """
    return {
        call.id: CallRef(
            seq=seq, name=call.name, args=dict(call.args), is_error=outcome.is_error
        )
        for seq, (call, outcome) in enumerate(transcript, start=1)
    }


def clear_tool_results(
    thread: ThreadContext,
    transcript: Sequence[tuple[ToolCall, ToolOutcome]],
    *,
    keep_last_rounds: int = KEEP_LAST_ROUNDS,
) -> Compaction:
    """Replace the bodies of old tool results with a stub that names the call."""
    # One is a floor, not a default. Clearing the round the model is in the
    # middle of reading is never right, whatever a caller passes.
    keep = max(1, keep_last_rounds)
    refs = refs_from(transcript)
    rounds = [i for i, m in enumerate(thread.history) if _result_blocks(m, refs)]
    clearable = rounds[:-keep]

    if not clearable:
        return Compaction(thread, 0, reason=_nothing_eligible(len(rounds), keep))

    history = list(thread.history)
    cleared = 0
    for index in clearable:
        history[index], count = _clear_message(history[index], refs)
        cleared += count

    if cleared == 0:
        return Compaction(
            thread,
            0,
            reason=(
                "every tool result old enough to clear is already cleared, or is "
                "smaller than the stub that would replace it"
            ),
        )
    return Compaction(replace(thread, history=tuple(history)), cleared)


async def compact_tool_results(
    ctx: TurnContext,
    thread: ThreadContext,
    transcript: Sequence[tuple[ToolCall, ToolOutcome]],
) -> Compaction:
    """The `ctx.compact` hook, wired to layer 1.

    The shape mirrors `verification.verify_answer` on purpose: the context, the
    live thing being worked on, and the transcript. Async because the hook is,
    not because anything here waits -- layer 1 costs no model call, which is most
    of why it is the layer that shipped first. A layer that summarizes will need
    the await for real.
    """
    return clear_tool_results(thread, transcript)


def _result_blocks(
    message: Mapping[str, Any], refs: Mapping[str, CallRef]
) -> list[Mapping[str, Any]]:
    """This turn's `tool_result` blocks in one message, if it carries any.

    Membership in `refs` is doing two jobs. It says which messages are rounds of
    *this* turn, and it makes an earlier turn's history structurally untouchable
    rather than merely skipped by a rule somebody could later relax.
    """
    content = message.get("content")
    if message.get("role") != "user" or not isinstance(content, list):
        return []
    return [
        b
        for b in content
        if isinstance(b, Mapping)
        and b.get("type") == "tool_result"
        and str(b.get("tool_use_id")) in refs
    ]


def _clear_message(
    message: Mapping[str, Any], refs: Mapping[str, CallRef]
) -> tuple[Mapping[str, Any], int]:
    """Rewrite one round's results. Blocks are replaced, never dropped or moved.

    Every `tool_use` must keep a matching `tool_result` carrying the same id or
    the provider rejects the whole request, so only the `content` string of a
    block ever changes and every other key is copied through.
    """
    content: list[Any] = []
    cleared = 0
    for block in message.get("content", []):
        ref = (
            refs.get(str(block.get("tool_use_id")))
            if isinstance(block, Mapping) and block.get("type") == "tool_result"
            else None
        )
        if ref is None or ref.is_error:
            # An error result is never cleared. It is small, so clearing buys
            # nothing, and the body is the record that this call already failed
            # -- lose it and the model has a stub inviting it to retry a tool
            # that will fail again.
            content.append(block)
            continue
        body = _stub(ref)
        current = block.get("content")
        if isinstance(current, str) and len(current) <= len(body):
            # The stub is not free: it carries a ref, the arguments and a
            # sentence of instruction. Replacing a body shorter than that would
            # make the context *larger*, which is the direction that ends in the
            # compaction loop `max_compactions` exists to bound. This branch also
            # subsumes idempotence -- an already-cleared block is exactly the
            # same length as its replacement, so it is left alone and counted as
            # no progress.
            content.append(block)
            continue
        content.append({**block, "content": body})
        cleared += 1

    if cleared == 0:
        return message, 0
    return {**message, "content": content}, cleared


def _stub(ref: CallRef) -> str:
    """What stands where a result used to be.

    `cleared: true` is the point of it. "The result is not here" and "the tool
    returned nothing" are different facts, and a stub that rendered like an empty
    result would collapse them -- the same missing-is-not-zero rule that keeps
    `price: null` distinct from `price: 0`. It is a key no real tool result
    carries, so it cannot be mistaken for `{}` or for `{"quotes": []}`, and every
    reader branches on the key rather than comparing the stub to a value.

    Deliberately carries no `as_of` and no `data_quality`. That envelope is what
    a tool returns when it has data; putting it on a stub is exactly what would
    let the stub be read as data.

    A pure function of the ref and nothing else, so clearing an already-cleared
    block produces identical bytes -- which is both what makes "this pass changed
    nothing" a fact rather than a guess, and what lets the size guard in
    `_clear_message` recognise an already-cleared block without parsing it.

    The arguments stay. They are small, they are what makes the stub readable
    without a retrieval, and dropping them would leave the model a ref with no
    way to judge whether fetching it is worth a tool call.
    """
    return json.dumps(
        {
            "cleared": True,
            "tool": ref.name,
            "args": dict(ref.args),
            "result_ref": ref.ref,
            "note": CLEARED_NOTE,
        },
        sort_keys=True,
        ensure_ascii=False,
    )


def _nothing_eligible(rounds: int, keep_last_rounds: int) -> str:
    """Why a pass could not begin, in words that name the right cause.

    Not the same failure as "already cleared", and saying so is worth the branch.
    A context over the threshold with too few rounds to compress is not a
    compaction problem at all -- it is one oversized result or one oversized
    message, and reporting it as compaction sends somebody to tune a threshold
    that was never involved. This is the argument `core` already makes about
    keeping its six outcomes apart, one level down.
    """
    if rounds == 0:
        return "this context holds no tool results, so clearing them cannot make it smaller"
    return (
        f"nothing is old enough to clear: the last {keep_last_rounds} tool-call rounds "
        f"are always kept and this turn has only {rounds}"
    )
