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
