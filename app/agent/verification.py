"""The adapter between the tool loop and `domain/numeric_verify`.

`core.run_turn` calls an injected `ctx.verify`; `numeric_verify.verify` is a pure
function over text plus a transcript. This module is the twenty lines that join
them, and it exists as its own file for one structural reason: it must not import
`core`, or `core` could not import it back to render a repair message. It depends
on `llm.base` and `tools.registry` for the two shapes it reads, and on `domain`
for the verifier. Nothing else.

## The receipt is built from what the model saw

`ToolOutcome` carries the same result twice: `payload` is what went back to the
model, truncated if it was over the 32KB cap, and `stored` is the complete value.
The receipt is built from **`payload`**.

That is deliberate and it is the opposite of what the database does.
`agent_tool_call.result` stores `stored`, because migration 007 says that column
is the whole of reproducibility -- answering "what did the tool actually return
that day" needs everything. But verification asks a different question: could the
model have known this number? Checking against `stored` would ground a figure
that truncation removed before the model ever read it, scoring a lucky guess as
sourced. The whole point of the check is that the model cannot invent, and a
number it could not see is one it invented.

The two choices disagree on purpose, and they disagree because they answer
different questions about the same call.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import TYPE_CHECKING

from app.agent.llm.base import ToolCall
from app.agent.tools.registry import ToolOutcome
from app.domain import preferences as prefs
from app.domain.numeric_verify import ToolReceipt, VerificationResult, verify

if TYPE_CHECKING:  # pragma: no cover - the annotation only, never imported at runtime
    from app.agent.core import TurnContext


def receipts_from(transcript: Sequence[tuple[ToolCall, ToolOutcome]]) -> list[ToolReceipt]:
    """Number the transcript the way the annotation grammar does.

    One-based, because `[t1:...]` means the first tool call of the turn. It is
    also the `seq` written to `agent_tool_call`, so a stored row and an
    annotation in the answer refer to the same call by the same number -- which
    is what makes a failure traceable after the fact rather than only during it.
    """
    return [
        ToolReceipt(seq=seq, name=call.name, result=outcome.payload)
        for seq, (call, outcome) in enumerate(transcript, start=1)
    ]


def stated_from(entries: Iterable[prefs.PreferenceEntry]) -> dict[Decimal, list[str]]:
    """The numbers the user themselves put on record, as a whitelist.

    `numeric_verify.verify` grounds every figure in the tool transcript, and a
    numeric preference is in neither: `risk_tolerance` reaches the model in the
    system prompt. So an answer saying "your 20% drawdown limit" -- correct, and
    quoting what the reader typed into settings -- came back as a fabricated figure
    and was withheld. This is the third whitelist source, and the only one that is
    not a tool.

    **Attributable tiers only.** `is_attributable` is the same closed judgement that
    decides whether the assistant may call a value the user's preference at all, and
    the reason carries over exactly: a `default_unseen` 20 is a number this codebase
    invented so something could always be read, and quoting it back as though the
    reader had chosen it is the hallucination `domain/preferences` was written to
    prevent. A tier that may not be attributed may not be quoted.

    Only numeric values, and `bool` is refused ahead of `int` for the reason
    `harvest` gives: `isinstance(True, int)` would put 1 in the whitelist for every
    flag anybody ever stores here. A string preference has no number in it and
    contributes nothing, which is why this was unnecessary before Unit 57.
    """
    values: dict[Decimal, list[str]] = {}
    for entry in entries:
        if isinstance(entry.value, bool) or not isinstance(entry.value, int | float):
            continue
        if not prefs.is_attributable(entry):
            continue
        # `repr` and not the value, per the rule for crossing into the float zone.
        # An `int` is exact either way; a float is not, and one spelling here is
        # cheaper than remembering which keys are which.
        values.setdefault(Decimal(repr(entry.value)), []).append(f"preference:{entry.key}")
    return values


async def verify_answer(
    ctx: TurnContext,
    text: str,
    transcript: Sequence[tuple[ToolCall, ToolOutcome]],
) -> VerificationResult:
    """The `ctx.verify` hook, wired to the real verifier.

    Async because the hook is, not because anything here waits: `verify` is a
    pure function. The signature is what the loop needs, and keeping it async
    leaves room for a driver that wants to check something over the network
    without changing `core`.
    """
    # The question comes off the context the hook already receives, so no seam moves.
    # `verdict_findings` cannot work without it: a bare "no" is a good answer to "do I
    # hold TSLA" and a verdict in answer to "is my portfolio too concentrated", and
    # only what was asked tells them apart.
    return verify(
        text,
        receipts_from(transcript),
        question=ctx.thread.user_message,
        # Off the frozen snapshot the prompt was built from, never a live read: the
        # whitelist has to be what the model was shown, or a preference changed
        # mid-turn makes a correct answer unverifiable.
        stated=stated_from(ctx.thread.preferences.entries),
    )


def describe_failures(result: VerificationResult) -> str:
    """Render the blocking findings as the sentence the model is asked to fix.

    Only `fail` findings appear. A `warn` -- the proximity heuristic's
    `suspicious` mark -- is recorded and returned to the user unchanged, so
    putting it in front of the model as something to correct would ask it to
    rewrite an answer that is probably right, on the strength of a guess the
    code itself refuses to block on.
    """
    if not result.failures:
        # Unreachable today: `passed` is defined as "no fail-severity finding",
        # so a verdict that did not pass has at least one. It stops being
        # unreachable the moment something makes a verdict fail without
        # appending a finding, and the failure mode is quiet -- the model is
        # handed "Verification of your previous answer failed:" followed by
        # nothing and asked to correct it, then burns the repair on a guess.
        return "the answer did not pass verification, but no specific finding was recorded"
    return "\n".join(f"- {f.claim}: {f.detail}" for f in result.failures)
