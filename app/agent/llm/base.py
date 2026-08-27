"""The shape of a model call, independent of who answers it.

Deliberately narrower than the provider's API. `core.run_turn` needs to send a
prompt and a tool list and receive text, tool calls, usage and a stop reason;
everything else the provider offers is either configured once at construction
(model, effort, thinking) or is not used. A narrow seam is what lets the replay
client be twenty lines instead of a mock framework.

## Why a manual loop rather than the SDK's tool runner

The SDK ships a helper that drives the request-execute-loop cycle, and for most
agents it is the right answer. Not here, and the reason is not control for its own
sake: **the runner owns the loop, and this project has to be able to replay the
loop with no model at all.** Regime A swaps `LLMClient` for a client that reads
recorded responses; a runner that makes its own API calls has no such seam. The
budget checkpoint at the loop top, the tool-loop signature detection and the
numeric_verify repair pass all live in the same place for the same reason -- they
are the parts a fake-LLM replay is supposed to test.

## stop_reason carries a case the design table missed

`refusal` arrives as a successful HTTP 200 with an empty or partial content list,
not as an exception, so code that reads the first content block unconditionally
breaks on it. Block 04's failure-mode table does not list it -- but Block 02's
`agent_run.outcome` CHECK already allows `'refused'`, so the schema anticipated
what the harness spec did not. `core` maps it to that outcome rather than to
`model_error`, because a refusal is a decision, not a fault, and the two want
different responses from whoever reads the run.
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

        A property beside `refused` because it is the same shape of problem: a 200
        that must not be read as a complete answer. Both providers already normalise
        their own vocabulary onto `max_tokens` -- DeepSeek's `length`, Gemini's
        `incomplete` and `budget_exceeded` -- so a reader never has to know which one
        answered.

        Nothing read this for three units, and a measured run is what found it:
        `agent_run` 1547 spent exactly `MAX_OUTPUT_TOKENS` on its final round, came
        back with `stop_reason: max_tokens`, no tool calls and **no text at all**, and
        was recorded `completed` with `verification_passed = true`. An empty fragment
        was reported as a verified answer, which is the failure ARCHITECTURE section 6
        describes when it says a truncated transcript that reads as complete invites
        the same invention as a truncated JSON document.
        """
        return self.stop_reason == "max_tokens"

    @property
    def wants_tools(self) -> bool:
        return bool(self.tool_calls)


@dataclass(frozen=True, slots=True)
class ToolResultMessage:
    """Results for one round of tool calls, on their way back to the model.

    One object holding every result of a round, not one per call, and that is
    load-bearing: the provider requires all `tool_result` blocks for a parallel
    round to arrive in a *single* user message. Splitting them across messages is
    accepted but silently teaches the model to stop making parallel calls, which
    shows up as a gradual latency regression with no error anywhere.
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

        Empty for a client that cannot degrade. It is on the seam rather than
        left to the client's own business because `Budget` has to price every
        model that might answer *before* the run opens -- pricing only `model`
        let an unpriced fallback pass startup and then fail after a 429, in
        `budget.add`, outside the loop's only try block and after the call was
        paid for. That is the exact failure eager pricing was added to remove,
        one step further along the chain.
        """
        return ()

    @property
    def context_budget(self) -> int | None:
        """The largest prompt the loop should assemble before compacting, in
        `estimate_tokens` units.

        Not the largest prompt this client will *accept*, which is strictly larger:
        the budget leaves room for the answer and for the estimate being an estimate.

        `None` for a provider that decides its own context window and simply refuses
        or degrades when a prompt is too large -- which is both hosted ones, and is
        why this defaults to the answer they give.

        It exists for the one provider whose window **this side sets**. A local
        Ollama truncates a prompt longer than `num_ctx` silently, so the client
        refuses such a response; without a budget on the seam, the driver would go
        on compacting at a threshold above the point where the refusal fires, and
        compaction would never run on that provider at all. That is the failure Unit
        47 named one layer down -- a layer nothing can reach -- so the number that
        decides when to compact has to be able to come from whoever owns the ceiling.

        In estimate units rather than real tokens because `count_tokens` is what the
        loop compares against, and the conversion between the two is the client's
        business: it is the thing that knows its own tokenizer.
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

    Kept separate for the same reason `providers.base.ProviderAuthError` is:
    every other transport failure is worth another attempt and this one is not,
    so retrying or falling back to a second model only spends time and quota to
    be told the same thing again.

    Detecting it is not a status-code check. A Gemini key that is not valid comes
    back **HTTP 400 `INVALID_ARGUMENT`**, not 401 -- the recorded fixture
    `fixtures/providers/gemini/api_key_invalid.json` is what says so -- and 400
    is otherwise the code for a request this code built wrong. The two need
    different people, so the distinguishing detail is `reason: API_KEY_INVALID`
    in the error body, not the status line.
    """


class ServerError(ModelError):
    """The provider broke on its own side, and it may well not next time.

    The only failure here worth simply repeating. Two of the first six real turns
    died on an HTTP 500 that succeeded when the identical request was sent again,
    so a turn that gives up on the first one throws away a third of its chances
    for nothing.

    Deliberately not a reason to walk the model chain, which is what separates it
    from `RateLimited` and `ModelUnavailable`: those say "this model cannot answer
    you", while this says "the endpoint stumbled" -- and every model in the chain
    is behind the same endpoint.
    """


class ModelUnavailable(ModelError):
    """This model cannot be called, but another one might be.

    Found by running the thing rather than by reading about it: a model can be
    listed by the models endpoint, documented as stable, and still answer 404
    "no longer available to new users" when you generate with it. A whole model
    family did exactly that.

    It sits beside `RateLimited` because the caller's move is the same -- try the
    next model in the chain -- and apart from it because the cause is not: a rate
    limit clears on its own and this never does, so a chain that has run out of
    models for this reason is a configuration to fix, not a quota to wait for.
    """


class RateLimited(ModelError):
    """The tier's quota is spent for now.

    A subclass rather than a flag because the caller's response is structurally
    different: a rate limit is the one error where trying a *different model*
    is the right move, and a client with a fallback chain branches on exactly
    this type. `retry_after` is whole seconds as the header gives them, or None,
    and it is reported rather than slept on: chat has a wall-clock budget measured
    in seconds and a user waiting on it.
    """

    def __init__(self, message: str, *, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after
