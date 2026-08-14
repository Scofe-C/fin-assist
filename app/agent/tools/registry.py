"""Tool registration, schema generation, invocation, and the size cap.

A tool validates its arguments, calls a service, and serializes the answer. It
performs no calculation -- a tool that needs logic absent from `services/` is a
signal that `services/` is incomplete, and the logic belongs there. There is one
recorded exception in the whole design, `context_retrieve`, which reads the
`agent_tool_call` table instead of wrapping a service; it is written down as an
exception precisely so nobody adds a second one by following its example.

## Definitions are sorted, and that is not cosmetic

The provider renders `tools` first in the prompt, ahead of `system` and
`messages`, so the tool list sits at the very front of the cached prefix. Any
byte change there invalidates everything after it. Two consequences:

  * the definition list is emitted in sorted order, so a registry built by
    iterating a dict in insertion order cannot silently change the prefix between
    two processes;
  * the tool list is frozen for the lifetime of a thread. Adding a tool
    mid-conversation is not a small cost, it is a full prefix rebuild, and a
    conversation dozens of turns long pays it on every remaining turn.

## The cap, and why truncation drops rather than downsamples

Every result is capped at 32KB. Without it a three-year history request returns
hundreds of KB and gets clipped by some middle layer, and **a model will
hallucinate the rest of a truncated JSON document** -- the hardest error class
here to detect, because the output is well-formed and wrong.

When the cap bites, items are dropped from the end and the count is reported.
Downsampling would be the tempting alternative and is forbidden: a downsampled
series disagrees with the chart, and the two are supposed to be the same numbers
read twice.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.logging_setup import get_logger

log = get_logger(__name__)

# 32KB, counted in bytes of the serialized result rather than characters: the cap
# exists because of what a transport will clip, and transports count bytes.
MAX_RESULT_BYTES = 32 * 1024

ToolHandler = Callable[[Mapping[str, Any]], Awaitable[Mapping[str, Any]]]


class ToolError(Exception):
    """A tool failed in a way the model should be told about.

    Raised by handlers for conditions the model can act on -- an unknown symbol,
    an argument out of range. It comes back as a tool result with `is_error`, not
    as an exception, so the model can try a different approach. It still counts
    against the budget: an error the model caused is work that was done.
    """


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    input_schema: Mapping[str, Any]
    handler: ToolHandler

    def definition(self) -> dict[str, Any]:
        """The provider-facing definition.

        `strict` is not set. It guarantees the arguments validate exactly, which
        is worth having, but it requires `additionalProperties: false` and a
        complete `required` list on every schema -- a promise to make per tool
        rather than a default to inherit. Revisit when the toolset stops growing.
        """
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": dict(self.input_schema),
        }


@dataclass(frozen=True, slots=True)
class ToolOutcome:
    """What one invocation produced, ready for both the model and the DB.

    `payload` is what goes back to the model; `stored_bytes` is what
    `agent_tool_call.result_bytes` records. They can differ -- the stored row
    keeps the full result even when the model saw a truncated one, because a
    later `context_retrieve` is supposed to be able to hand back what was
    actually fetched.
    """

    payload: Mapping[str, Any]
    is_error: bool
    stored: Mapping[str, Any]
    stored_bytes: int
    truncated: bool = False


class Registry:
    """The tools one thread may use. Immutable once the thread starts."""

    def __init__(self, specs: Sequence[ToolSpec] = ()) -> None:
        self._specs: dict[str, ToolSpec] = {}
        for spec in specs:
            self.register(spec)

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._specs:
            raise ValueError(f"tool {spec.name!r} is already registered")
        self._specs[spec.name] = spec

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._specs))

    def definitions(self) -> list[dict[str, Any]]:
        """Sorted by name. See the module docstring for why that matters."""
        return [self._specs[name].definition() for name in sorted(self._specs)]

    async def invoke(self, name: str, args: Mapping[str, Any]) -> ToolOutcome:
        """Run one tool. Never raises for anything the model could fix.

        An unknown name comes back as a result listing what does exist, rather
        than as an error the model can only repeat. That is the same treatment
        `load_skill` gets for a bad skill name, and for the same reason: a model
        that can see the valid options corrects itself in one turn, while a bare
        "unknown tool" invites it to try the same wrong name again.

        ## `ToolError` is the only thing a handler may say to the model

        This used to also catch `KeyError`, `TypeError` and `ValueError` and
        report them as "invalid arguments", on the reasoning that a malformed
        argument set is the model's to fix. The reasoning was right and the
        detection was not: a handler validates arguments *and* calls a service,
        so those types arrive from either side and the branch could not tell them
        apart. It guessed, and it guessed "the model's fault".

        The first real turn against a live model showed what that costs. A
        missing `decode_responses` made `store.lastprice.get` raise
        `KeyError: 'price'` -- a client bug, nothing to do with the arguments --
        and the model was told `invalid arguments: KeyError: 'price'`. It did the
        sensible thing: tried different arguments, failed the same way, and the
        turn ended as `tool_error` blaming a tool that was fine. Three failures
        in one: a wrong message to the model, a wrong label to the operator, and
        two calls spent learning nothing.

        So a handler that wants to tell the model something raises `ToolError`,
        and everything else is a fault. Faults are not swallowed here; `run_turn`
        converts them into a result so the turn can still finish, shows the model
        a redacted "get_quote failed: KeyError", and keeps the real message in
        `stored` for the column an operator greps. That is what `core`'s own
        docstring has always said this module does.

        The risk this moves rather than removes is a tool that forgets to
        validate, whose `args["symbols"]` now reads as a fault. That is a test's
        job, not a catch clause's: every shipped tool has one asserting it raises
        `ToolError` for a missing or malformed argument.
        """
        spec = self._specs.get(name)
        if spec is None:
            return self._error(
                f"no tool named {name!r}",
                available=list(self.names),
            )

        try:
            result = await spec.handler(args)
        except ToolError as exc:
            log.info("tool returned an error to the model", extra={"tool": name, "error": str(exc)})
            return self._error(str(exc))

        return self._cap(result)

    @staticmethod
    def _error(message: str, **extra: Any) -> ToolOutcome:
        payload: dict[str, Any] = {"error": message, **extra}
        blob = _dumps(payload)
        return ToolOutcome(
            payload=payload, is_error=True, stored=payload, stored_bytes=len(blob)
        )

    @staticmethod
    def _cap(result: Mapping[str, Any]) -> ToolOutcome:
        stored = dict(result)
        blob = _dumps(stored)
        if len(blob) <= MAX_RESULT_BYTES:
            return ToolOutcome(
                payload=stored, is_error=False, stored=stored, stored_bytes=len(blob)
            )

        trimmed, omitted = _drop_until_it_fits(stored)
        log.info(
            "tool result exceeded the size cap",
            extra={"bytes": len(blob), "cap": MAX_RESULT_BYTES, "omitted_count": omitted},
        )
        return ToolOutcome(
            payload=trimmed,
            is_error=False,
            stored=stored,
            stored_bytes=len(blob),
            truncated=True,
        )


def _dumps(payload: Mapping[str, Any]) -> bytes:
    """Serialize the way the cap is measured and the way the model will see it.

    `sort_keys` because an unsorted dict serializes differently between runs, and
    a tool result is part of the growing region of a cached prompt.
    `ensure_ascii=False` so a byte count is the byte count of what is actually
    sent rather than of an escaped expansion of it.
    """
    return json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")


def _drop_until_it_fits(payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Drop items from the longest top-level list until the result fits.

    The longest list is the one carrying the size, and it is the one a caller
    asked to be long. Dropping from the end keeps the earliest items, which for
    every series here means the oldest -- the opposite choice would silently turn
    "the last three years" into "the last three months" while still claiming to
    answer the question asked.
    """
    key = max(
        (k for k, v in payload.items() if isinstance(v, list)),
        key=lambda k: len(payload[k]),
        default=None,
    )
    if key is None:
        # Nothing to drop: a single large scalar or a deep object. Replacing it
        # would be inventing a shape the caller never returns, so it is reported
        # as over-cap and left to the service to fix by returning less.
        payload = dict(payload)
        payload["truncated"] = True
        payload["omitted_count"] = 0
        payload["truncation_note"] = (
            "result exceeds the size cap and has no list to trim; "
            "the service should return a narrower selection"
        )
        return payload, 0

    items: list[Any] = list(payload[key])
    total = len(items)

    def attempt(keep: int) -> dict[str, Any]:
        candidate = dict(payload)
        candidate[key] = items[:keep]
        candidate["truncated"] = True
        candidate["omitted_count"] = total - keep
        return candidate

    # Binary search on how many items fit, not one pop per iteration. Dropping
    # singly is the obvious loop and is quadratic: each step re-serializes the
    # whole payload, so a three-day minute series (4320 rows, a routine request)
    # costs thousands of serializations of a large dict and takes seconds. The
    # search costs about a dozen.
    #
    # It relies on the serialized length growing monotonically with the item
    # count, which holds because the items are only ever appended to a fixed
    # envelope. `omitted_count` changing width by a digit moves the total by one
    # byte, which the search absorbs by verifying its answer below.
    low, high = 0, total
    while low < high:
        middle = (low + high + 1) // 2
        if len(_dumps(attempt(middle))) <= MAX_RESULT_BYTES:
            low = middle
        else:
            high = middle - 1

    best = attempt(low)
    # One guard against the digit-width wobble: if the chosen size does not
    # actually fit, step down until it does. In practice this runs zero or one
    # times, and being certain is worth more than the assumption.
    while low > 0 and len(_dumps(best)) > MAX_RESULT_BYTES:
        low -= 1
        best = attempt(low)

    return best, total - low
