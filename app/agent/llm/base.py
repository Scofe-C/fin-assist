"""The shape of a model call, independent of who answers it.

Deliberately narrower than the provider's API: `core.run_turn` sends a prompt and a
tool list and receives text, tool calls, usage and a stop reason, and everything else
is configured once at construction or unused. A narrow seam is what lets the replay
client be twenty lines instead of a mock framework.

**The loop is written out rather than driven by the SDK's tool runner**, because the
runner owns the loop and regime A has to replay the loop with no model at all: it
swaps `LLMClient` for a client reading recorded responses, and a runner making its own
API calls has no such seam. The budget checkpoint, the tool-loop signature detection
and the `numeric_verify` repair pass sit in that loop for the same reason -- they are
what a fake-LLM replay exists to test.

`refusal` is worth knowing about before reading a `Completion`: it arrives as a
successful 200 with an empty or partial content list rather than as an exception, so
code reading the first content block unconditionally breaks on it. `core` maps it to
`outcome='refused'`, which the schema has always allowed, because a refusal is a
decision and not a fault.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.agent.budget import Usage

# What the provider can end a response with. Kept as a frozen set rather than an
# enum: it is the provider's vocabulary, not ours, and a value we have not seen
# before should surface as an unknown stop reason rather than fail to parse.
KNOWN_STOP_REASONS = frozenset(
    {"end_turn", "max_tokens", "stop_sequence", "tool_use", "pause_turn", "refusal"}
)


@dataclass(frozen=True, slots=True)
class ToolCall:
    """One tool invocation the model asked for.

    `id` is the provider's handle and has to travel back on the matching result;
    losing it is how a tool result gets attributed to the wrong call.
    """

    id: str
    name: str
    args: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class Completion:
    """One model response.

    `tool_calls` is a tuple rather than a list because a response is a record of
    what happened, and the loop passes it around; a mutable sequence here invites
    a caller that filters it in place and leaves the recorded turn disagreeing
    with the turn that ran.
    """

    text: str
    stop_reason: str
    usage: Usage
    model: str
    tool_calls: tuple[ToolCall, ...] = ()
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def refused(self) -> bool:
        return self.stop_reason == "refusal"

    @property
    def truncated(self) -> bool:
        """The provider stopped at its output ceiling, so this response is a fragment.

        A property beside `refused` because it is the same shape of problem: a 200 that
        must not be read as a complete answer. Both hosted clients normalise their own
        vocabulary onto `max_tokens` -- DeepSeek's `length`, Gemini's `incomplete` and
        `budget_exceeded` -- so a reader never has to know which one answered. Unread,
        an empty fragment is recorded `completed` with `verification_passed = true`.
        """
        return self.stop_reason == "max_tokens"

    @property
    def wants_tools(self) -> bool:
        return bool(self.tool_calls)


@dataclass(frozen=True, slots=True)
class ToolResultMessage:
    """Results for one round of tool calls, on their way back to the model.

    One object per round, not per call, and that is load-bearing: the provider wants
    every `tool_result` block of a parallel round in a *single* user message. Splitting
    them is accepted and silently teaches the model to stop calling in parallel, which
    reads as a gradual latency regression with no error anywhere.
    """

    results: tuple[tuple[str, str, bool], ...]  # (tool_use_id, serialized, is_error)


class LLMClient(Protocol):
    """Everything the loop needs from a model.

    `system` is separate from `messages` because the provider renders it in a
    fixed place in the prefix, and the cache breakpoint sits at its end.
    """

    @property
    def model(self) -> str: ...

    @property
    def fallbacks(self) -> Sequence[str]:
        """Models that may answer *instead of* `model` before this turn ends.

        Empty for a client that cannot degrade. On the seam rather than left to the
        client, because `Budget` has to price every model that might answer *before*
        the run opens: pricing only `model` lets an unpriced fallback pass startup and
        then fail in `budget.add` after a 429, outside the loop's only try block and
        after the call was paid for.
        """
        return ()

    @property
    def context_budget(self) -> int | None:
        """The largest prompt the loop should assemble before compacting, in
        `estimate_tokens` units.

        Not the largest prompt this client will *accept*, which is strictly larger: the
        budget leaves room for the answer and for the estimate being an estimate.
        `None` for a provider that decides its own window and refuses or degrades on
        its own, which is both hosted ones.

        It exists for the one provider whose window **this side sets**, so the number
        deciding when to compact can come from whoever owns the ceiling. See
        `dependencies.md`, "Adding an LLM provider". Estimate units rather than real
        tokens because the conversion is the client's business -- it is the thing that
        knows its own tokenizer.
        """
        return None

    async def complete(
        self,
        *,
        system: Sequence[Mapping[str, Any]],
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> Completion: ...


class ModelError(RuntimeError):
    """The model could not be reached or answered unusably.

    Distinct from a refusal, which is a successful response. This is the class
    that maps to `outcome='model_error'`.
    """


class LLMAuthError(ModelError):
    """The credential was rejected. The one failure that does not fix itself.

    Separate for `providers.base.ProviderAuthError`'s reason: every other transport
    failure is worth another attempt and this one is not.

    Detecting it is **not a status-code check**. An invalid Gemini key comes back HTTP
    400 `INVALID_ARGUMENT`, not 401 -- `fixtures/providers/gemini/api_key_invalid.json`
    says so -- and 400 is otherwise the code for a request this code built wrong. The
    distinguishing detail is `reason: API_KEY_INVALID` in the body.
    """


class ServerError(ModelError):
    """The provider broke on its own side, and it may well not next time.

    The only failure here worth simply repeating: two of the first six real turns died
    on an HTTP 500 that succeeded on an identical retry. Deliberately **not** a reason
    to walk the model chain, unlike `RateLimited` and `ModelUnavailable` -- those say
    this model cannot answer, this says the endpoint stumbled, and every model in the
    chain is behind the same endpoint.
    """


class ModelUnavailable(ModelError):
    """This model cannot be called, but another one might be.

    A model can be listed by the models endpoint, documented as stable, and still
    answer 404 "no longer available to new users" on generate -- a whole family did.

    Beside `RateLimited` because the caller's move is the same, apart from it because
    the cause is not: a rate limit clears on its own and this never does, so a chain
    out of models for this reason is a configuration to fix rather than a quota to wait
    for.
    """


class RateLimited(ModelError):
    """The tier's quota is spent for now.

    A subclass rather than a flag because a rate limit is the one error where trying a
    *different model* is right, and a client with a fallback chain branches on this
    type. `retry_after` is whole seconds as the header gives them, or None, and it is
    reported rather than slept on: chat has a wall-clock budget and a user waiting.
    """

    def __init__(self, message: str, *, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after
