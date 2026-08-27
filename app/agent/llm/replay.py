"""A model client that reads recorded responses instead of calling anything.

This is replay regime A: real tools, real context assembly, real budget
arithmetic, real truncation, and a model that only replays what a model once
said. Fully deterministic, free, and fast enough to run on every change.

## Why determinism has to come from here

`temperature=0` does not give it. The provider documents that identical requests
may still produce different output, seeds improve reproducibility without
guaranteeing it, and a heterogeneous GPU fleet makes bit-for-bit replay
impractical in principle. Anything built on "pin the sampling parameters and the
output is stable" is building on a property that does not exist -- and on the
current models those parameters are rejected outright, so the question is settled
by the API as well as by the physics.

So the two things worth testing get separated instead of conflated. This client
holds the model still and tests the scaffolding. Regime B holds the database
still and tests the model, accepting non-determinism and sampling repeatedly.

## Running out of recording is a failure, not an end

If the harness asks for more turns than were recorded, the scaffolding has
changed shape -- an extra tool round, a repair pass that did not use to fire, a
compaction that now triggers. That is exactly the regression this tier exists to
catch, so it raises rather than returning something plausible. A client that
quietly returned an empty completion would turn a caught regression into a
passing test with different behaviour.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agent.budget import Usage
from app.agent.llm.base import Completion, ModelError, ToolCall


class ReplayExhaustedError(AssertionError):
    """The loop wanted another response and the recording had none left.

    An AssertionError rather than a RuntimeError because in this tier it is a test
    failure with a specific meaning: the harness now takes more model turns than
    it did when the trace was recorded.
    """


class ReplayMismatchError(AssertionError):
    """The loop sent something the recording did not expect.

    Only raised when the recorded turn declares an expectation. A trace that
    records responses alone still replays; a trace that also records what the
    request should have contained additionally pins the context assembly.
    """


@dataclass(frozen=True, slots=True)
class RecordedTurn:
    """One model response as it was recorded, plus optional assertions.

    `expect_tool_count` and `expect_system_contains` are how a trace pins the
    scaffolding rather than just the answers. They are optional because the
    cheapest useful trace is a list of responses, and requiring assertions up
    front would mean nobody records one.
    """

    text: str = ""
    stop_reason: str = "end_turn"
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage = Usage()
    expect_tool_count: int | None = None
    expect_system_contains: str | None = None
    # A call that produced no answer. The real client records these, so without a
    # field for it here a failed round would load as a `RecordedTurn` with empty
    # text and `end_turn` -- replaying as a silent success where production
    # errored, which is precisely the run you copied the column to reproduce.
    error: str | None = None

    @classmethod
    def from_json(cls, raw: Mapping[str, Any]) -> RecordedTurn:
        calls = tuple(
            ToolCall(id=c["id"], name=c["name"], args=c.get("args", {}))
            for c in raw.get("tool_calls", ())
        )
        usage_raw = raw.get("usage", {})
        return cls(
            text=raw.get("text", ""),
            # Default follows the content: a recorded turn that asks for tools
            # ended with stop_reason 'tool_use', and making the trace author
            # restate that invites traces where the two disagree.
            stop_reason=raw.get("stop_reason", "tool_use" if calls else "end_turn"),
            tool_calls=calls,
            usage=Usage(
                input_tokens=usage_raw.get("input_tokens", 0),
                output_tokens=usage_raw.get("output_tokens", 0),
                cache_creation_input_tokens=usage_raw.get("cache_creation_input_tokens", 0),
                cache_read_input_tokens=usage_raw.get("cache_read_input_tokens", 0),
            ),
            expect_tool_count=raw.get("expect_tool_count"),
            expect_system_contains=raw.get("expect_system_contains"),
            error=raw.get("error"),
        )


class ReplayLLMClient:
    """Serves a recorded list of turns, in order, once each."""

    def __init__(self, turns: Sequence[RecordedTurn], *, model: str = "claude-opus-5") -> None:
        self._turns = tuple(turns)
        self._model = model
        self._index = 0
        # Kept so a test can assert on what the harness actually sent -- the
        # request side is half of what regime A is checking, and without this the
        # only observable would be the responses we already knew.
        self.requests: list[dict[str, Any]] = []

    @classmethod
    def from_trace(cls, path: Path | str, *, model: str | None = None) -> ReplayLLMClient:
        """Load `agent_run.llm_trace`-shaped JSON: a list of recorded turns.

        The same shape the real client writes, so turning a real bad run into a
        regression case is a copy rather than a translation. That is the fastest
        way an eval set grows, and it is why `llm_trace` is on by default.

        **The model comes out of the recording**, from the envelope or from the
        first turn that names one, and `model` only overrides it. That is not
        tidiness: `Budget` prices against `client.model`, and every trace this
        repository has to replay was written by `gemini-3.5-flash` at $1.50/$9.00
        per Mtok while this class used to default to `claude-opus-5` at $5/$25 --
        so a replayed run cost about three times what it really cost. Block 08
        calls cost a first-class assertion, and an assertion against a number that
        wrong is worse than none. A recording that names no model at all is
        refused rather than guessed at, for the reason `PRICING` refuses an unknown
        model rather than assuming a price.

        **A recording naming two models is refused as well**, and that is the other
        half of the same rule rather than a nicety. The real client writes
        `llm_trace` per round, so a run that fell down its fallback chain has a
        first round from one model and later rounds from another. Reading the first
        one and pricing every round against it is the same mispricing this method
        exists to prevent, arriving by the path the docstring above actively invites
        -- harvesting a real bad run. `fallbacks` returns nothing on the claim that
        "a recording has exactly one model in it, by construction"; this is the
        construction, and until now nothing enforced it.
        """
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        turns = raw["turns"] if isinstance(raw, dict) else raw
        named = {t["model"] for t in turns if t.get("model")}
        envelope = raw.get("model") if isinstance(raw, dict) else None
        if envelope is not None:
            named.add(envelope)
        if len(named) > 1 and model is None:
            raise ValueError(
                f"{path} names more than one model ({sorted(named)}). The real client writes "
                "a trace entry per round, so this is what a run that fell down its fallback "
                "chain looks like -- and every round would be priced against whichever model "
                "answered first. Split it, or pass `model=` to say which one this case is "
                "about."
            )
        resolved = model or envelope or next(iter(named), None)
        if resolved is None:
            raise ValueError(
                f"{path} names no model, in its envelope or in any turn. The cost of a "
                "replayed run is priced against it, so guessing would price the run wrong "
                "rather than fail loudly."
            )
        return cls([RecordedTurn.from_json(t) for t in turns], model=resolved)

    @property
    def model(self) -> str:
        return self._model

    @property
    def fallbacks(self) -> tuple[str, ...]:
        """None. A recording has exactly one model in it, and `from_trace` refuses
        one that does not -- so this is enforced rather than merely asserted."""
        return ()

    @property
    def context_budget(self) -> int | None:
        """None. A replay has no context window at all -- there is no model to fill
        one -- and a budget here would make a recorded run compact at a threshold the
        run being replayed did not use."""
        return None

    @property
    def turns_served(self) -> int:
        return self._index

    async def complete(
        self,
        *,
        system: Sequence[Mapping[str, Any]],
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> Completion:
        self.requests.append(
            {"system": list(system), "messages": list(messages), "tools": list(tools)}
        )

        if self._index >= len(self._turns):
            raise ReplayExhaustedError(
                f"the harness asked for model turn {self._index + 1} but the recording has "
                f"{len(self._turns)}. The loop now takes more turns than when this trace was "
                f"recorded -- re-record it, or find what changed."
            )

        turn = self._turns[self._index]
        self._index += 1

        if turn.expect_tool_count is not None and len(tools) != turn.expect_tool_count:
            raise ReplayMismatchError(
                f"turn {self._index} was recorded against {turn.expect_tool_count} tools, "
                f"got {len(tools)}. The tool list changed shape; every prefix cache for this "
                f"thread is also invalid."
            )

        if turn.expect_system_contains is not None:
            rendered = json.dumps(list(system), sort_keys=True)
            if turn.expect_system_contains not in rendered:
                raise ReplayMismatchError(
                    f"turn {self._index} expected the system prefix to contain "
                    f"{turn.expect_system_contains!r} and it does not"
                )

        if turn.error is not None:
            # The recorded call produced no answer, so neither does this one. A
            # replay that turned a failure into an empty success would be a worse
            # regression case than no replay at all: the run reads as complete and
            # the fault it was captured for has vanished.
            raise ModelError(turn.error)

        return Completion(
            text=turn.text,
            stop_reason=turn.stop_reason,
            usage=turn.usage,
            model=self._model,
            tool_calls=turn.tool_calls,
        )
