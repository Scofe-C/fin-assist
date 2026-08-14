"""Registration, schema emission, and the 32KB cap.

The cap is the part worth testing hard. Without it a large request gets clipped by
some middle layer, and **a model will hallucinate the rest of a truncated JSON
document** -- the hardest error class here to detect, because the output is
well-formed and wrong.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import pytest

from app.agent.tools.registry import (
    MAX_RESULT_BYTES,
    Registry,
    ToolError,
    ToolSpec,
)

pytestmark = pytest.mark.asyncio


def spec(name: str, result: Mapping[str, Any] | None = None, *, raises: Exception | None = None):
    async def handler(_args: Mapping[str, Any]) -> Mapping[str, Any]:
        if raises is not None:
            raise raises
        return result or {"ok": True}

    return ToolSpec(
        name=name,
        description=f"the {name} tool",
        input_schema={"type": "object", "properties": {}},
        handler=handler,
    )


# -- definitions ------------------------------------------------------------


async def test_definitions_come_out_sorted_by_name():
    """Not cosmetic. Tools render at the very front of the cached prefix, so a
    registry that emitted insertion order would change the prefix between two
    processes that registered the same tools in a different sequence."""
    registry = Registry([spec("zebra"), spec("alpha"), spec("middle")])
    assert [d["name"] for d in registry.definitions()] == ["alpha", "middle", "zebra"]


async def test_registering_the_same_name_twice_is_an_error():
    registry = Registry([spec("get_quote")])
    with pytest.raises(ValueError, match="already registered"):
        registry.register(spec("get_quote"))


async def test_a_definition_carries_exactly_the_three_provider_fields():
    """`strict` is deliberately absent: it requires additionalProperties false and
    a complete required list on every schema, which is a promise to make per tool
    rather than a default to inherit."""
    definition = Registry([spec("get_quote")]).definitions()[0]
    assert set(definition) == {"name", "description", "input_schema"}


# -- errors the model can act on -------------------------------------------


async def test_an_unknown_name_returns_the_real_ones():
    """A bare "unknown tool" invites the model to try the same wrong name again."""
    outcome = await Registry([spec("get_quote")]).invoke("get_positions", {})
    assert outcome.is_error
    assert outcome.payload["available"] == ["get_quote"]


async def test_a_tool_error_becomes_a_result_not_an_exception():
    outcome = await Registry([spec("x", raises=ToolError("the feed is down"))]).invoke("x", {})
    assert outcome.is_error
    assert outcome.payload["error"] == "the feed is down"


@pytest.mark.parametrize(
    "raised", [KeyError("price"), TypeError("bad"), ValueError("bad"), ZeroDivisionError()]
)
async def test_only_a_tool_error_is_turned_into_a_result(raised: Exception):
    """`ToolError` is the one thing a handler may say to the model; everything
    else is a fault and reaches `run_turn`, which knows how to report it.

    KeyError, TypeError and ValueError used to be caught here and reported as
    "invalid arguments". A handler validates arguments *and* calls a service, so
    those types arrive from either side and the branch could not tell them apart
    -- it guessed the model's fault. A missing `decode_responses` in a client made
    `lastprice.get` raise `KeyError: 'price'` and the model was told its
    arguments were wrong; it tried different ones, failed identically, and the
    turn ended blaming a tool that was fine.
    """
    with pytest.raises(type(raised)):
        await Registry([spec("x", raises=raised)]).invoke("x", {})


# -- the cap ---------------------------------------------------------------


def big_list(n: int) -> dict[str, Any]:
    return {
        "as_of": "2026-08-14T13:55Z",
        "bars": [
            {"bucket": f"2026-08-14T{i // 60:02d}:{i % 60:02d}Z", "close": "61250.10"}
            for i in range(n)
        ],
    }


async def test_a_small_result_passes_through_untouched():
    outcome = await Registry([spec("x", {"ok": True})]).invoke("x", {})
    assert not outcome.truncated
    assert outcome.payload == {"ok": True}


async def test_an_oversized_result_is_truncated_and_says_so():
    outcome = await Registry([spec("x", big_list(4000))]).invoke("x", {})

    assert outcome.truncated
    assert outcome.payload["truncated"] is True
    assert outcome.payload["omitted_count"] > 0
    assert len(json.dumps(outcome.payload, ensure_ascii=False).encode()) <= MAX_RESULT_BYTES


async def test_truncation_drops_items_and_never_downsamples():
    """The tempting alternative is forbidden: a downsampled series disagrees with
    the chart, and the two are supposed to be the same numbers read twice.

    The kept items must therefore be a contiguous prefix of the originals, not
    every second one."""
    full = big_list(4000)
    outcome = await Registry([spec("x", full)]).invoke("x", {})

    kept = outcome.payload["bars"]
    assert kept == full["bars"][: len(kept)]


async def test_the_omitted_count_accounts_for_every_dropped_item():
    full = big_list(4000)
    outcome = await Registry([spec("x", full)]).invoke("x", {})
    assert len(outcome.payload["bars"]) + outcome.payload["omitted_count"] == 4000


async def test_the_stored_result_keeps_everything_the_model_did_not_see():
    """agent_tool_call.result holds the full fetch even when the model saw less --
    that is what makes a later context_retrieve able to hand back what was actually
    fetched, rather than the trimmed version."""
    outcome = await Registry([spec("x", big_list(4000))]).invoke("x", {})

    assert len(outcome.stored["bars"]) == 4000
    assert outcome.stored_bytes > MAX_RESULT_BYTES
    assert len(outcome.payload["bars"]) < 4000


async def test_an_oversized_result_with_nothing_to_trim_says_that_instead():
    """A single huge scalar. Inventing a shape the service never returns would be
    worse than reporting that the service has to return less."""
    outcome = await Registry([spec("x", {"blob": "x" * (MAX_RESULT_BYTES + 10)})]).invoke("x", {})

    assert outcome.truncated
    assert outcome.payload["omitted_count"] == 0
    assert "narrower selection" in outcome.payload["truncation_note"]


async def test_the_cap_is_measured_in_bytes_not_characters():
    """The cap exists because of what a transport will clip, and transports count
    bytes. A multi-byte character costs what it costs on the wire."""
    # Built from an escape rather than pasted: the source stays ASCII, which is a
    # gate here, while the value on the wire is three bytes per character.
    wide = {"note": chr(0x4E2D) * (MAX_RESULT_BYTES // 2)}
    outcome = await Registry([spec("x", wide)]).invoke("x", {})
    assert outcome.truncated, "3 bytes per character, so this is over the cap"
