"""`context_retrieve`, and the two things it must not quietly break.

The tool itself is small -- parse a ref, read a recorded call, put the envelope
back on. What is worth testing is everything around it: that a bad ref says so
instead of returning an empty result, that the size cap still bites on the one
tool whose body is the untruncated copy, and that clearing a result out of the
context does not change a single thing about what `numeric_verify` will accept.

The last pair is the adversarial case that has to land with the defence. Both
directions are asserted, and the passing one is not a tautology: it is the
assertion that stops somebody later "tidying" compaction by pruning the
transcript to match the context.

Unit 49 added the second scope and with it a second adversarial pair, at the
bottom of the file. A message read back is prose, and prose enters the transcript
like any other tool result -- so the claim that retrieving a message does **not**
make the numbers inside it quotable is a property of two shapes agreeing
(`harvest` admits only a whole-numeric leaf) rather than a rule anybody wrote. A
property nothing checks is a property that stops being true, so both directions
are asserted here too: the figure is not whitelisted, and an annotation pointing
at the prose fails to resolve.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest

from app.agent.compaction import clear_tool_results
from app.agent.context import EnvironmentContext, ThreadContext
from app.agent.llm.base import ToolCall
from app.agent.results import (
    MemoryTurnStore,
    format_message_ref,
    format_ref,
    parse_any_ref,
    parse_message_ref,
    parse_ref,
)
from app.agent.tools.impl import TOOLSET_VERSION, context_retrieve_tool, default_registry
from app.agent.tools.registry import MAX_RESULT_BYTES, Registry, ToolOutcome
from app.agent.verification import receipts_from
from app.domain.numeric_verify import harvest, verify

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 8, 14, 13, 55, tzinfo=UTC)


def quotes(n: int = 3, price: str = "61250.10") -> dict[str, Any]:
    return {
        "as_of": NOW.isoformat(),
        "data_quality": {"coverage": f"{n}/{n}", "stale": [], "unresolved": []},
        "quotes": [
            {"symbol": f"SYM{i:02d}", "price": price, "as_of": NOW.isoformat()}
            for i in range(n)
        ],
    }


async def source_with(
    *outcomes: ToolOutcome, name: str = "get_quote"
) -> MemoryTurnStore:
    store = MemoryTurnStore()
    await store.begin_run(None)  # type: ignore[arg-type]  the spec is unused here
    for seq, outcome in enumerate(outcomes, start=1):
        call = ToolCall(f"tu{seq}", name, {"symbols": ["BTCUSDT"]})
        await store.record_tool_call(store.run_id, seq, call, outcome)
    return store


def held(body: dict[str, Any], *, seen: dict[str, Any] | None = None) -> ToolOutcome:
    """A result as the loop holds it: what the model saw, and what was fetched."""
    return ToolOutcome(
        payload=seen if seen is not None else body,
        is_error=False,
        stored=body,
        stored_bytes=len(json.dumps(body)),
        truncated=seen is not None,
    )


async def retrieve(store: MemoryTurnStore, ref: object) -> ToolOutcome:
    registry = Registry([context_retrieve_tool(store)])
    return await registry.invoke("context_retrieve", {"ref": ref})


# -- reading one back --------------------------------------------------------


async def test_it_returns_the_complete_result_not_the_one_the_model_saw():
    """The stored copy is the point. Handing back the truncated one would make
    the round trip cost a tool call and return nothing the model did not have."""
    store = await source_with(held(quotes(40), seen=quotes(3)))

    outcome = await retrieve(store, "t1")

    assert not outcome.is_error
    assert len(outcome.payload["quotes"]) == 40


async def test_the_body_sits_at_the_top_level_where_the_size_cap_can_reach_it():
    """The cap drops items from the longest *top-level* list. Nested under a
    `result` key there is no such list, so an over-cap retrieval would come back
    over-cap with `omitted_count: 0` -- the cap failing silently on the one tool
    whose body is the untruncated copy."""
    store = await source_with(held(quotes(4000)))

    outcome = await retrieve(store, "t1")

    assert outcome.truncated
    assert outcome.payload["truncated"] is True
    assert outcome.payload["omitted_count"] > 0
    assert len(json.dumps(outcome.payload).encode()) <= MAX_RESULT_BYTES


async def test_as_of_is_when_the_data_was_observed_not_when_it_was_read_back():
    """Relabelling old data as fresh is the failure this tool exists to prevent.
    A legitimate path to an old number that lost the timestamp would be worse
    than no path at all."""
    store = await source_with(held(quotes()))

    outcome = await retrieve(store, "t1")

    assert outcome.payload["as_of"] == NOW.isoformat()
    assert outcome.payload["data_quality"]["refreshed"] is False
    assert outcome.payload["retrieved_from"] == {
        "ref": "t1",
        "tool": "get_quote",
        "args": {"symbols": ["BTCUSDT"]},
    }
    assert "retrieved_at" not in outcome.payload


async def test_a_result_with_no_timestamp_keeps_the_key_and_leaves_it_null():
    store = await source_with(held({"answer": 1}))

    outcome = await retrieve(store, "t1")

    assert outcome.payload["as_of"] is None


async def test_a_call_that_failed_comes_back_as_a_failure_not_as_data():
    """That call failed is not the same fact as this call failing."""
    failed = ToolOutcome(
        payload={"error": "the feed is unreachable"},
        is_error=True,
        stored={"error": "ConnectionError: the feed is unreachable"},
        stored_bytes=48,
    )
    store = await source_with(failed)

    outcome = await retrieve(store, "t1")

    assert not outcome.is_error
    assert outcome.payload["original_error"] == "ConnectionError: the feed is unreachable"
    assert outcome.payload["data_quality"]["coverage"] == "0/1"


# -- refs that do not work ---------------------------------------------------


async def test_a_ref_that_does_not_resolve_names_the_ones_that_do():
    """An empty result would say 'there is nothing there' when the truth is
    'that is not where it is', and the model cannot tell those apart."""
    store = await source_with(held(quotes()), held(quotes()))

    outcome = await retrieve(store, "t9")

    assert outcome.is_error
    assert "t9" in outcome.payload["error"]
    assert "t1, t2" in outcome.payload["error"]


async def test_a_run_with_no_calls_yet_says_so_rather_than_listing_nothing():
    store = await source_with()

    outcome = await retrieve(store, "t1")

    assert outcome.is_error
    assert "none yet" in outcome.payload["error"]


@pytest.mark.parametrize("ref", ["sha256:abc123", "3", "", "t", "t0", "tx", 4, None])
async def test_a_ref_in_the_wrong_shape_is_refused_with_the_right_shape(ref: object):
    """`"3"` is the number without the grammar and `sha256:` is the form the
    design originally specified, so both are shapes a model could produce.
    Accepting either would teach it a grammar the annotation checker does not
    share."""
    store = await source_with(held(quotes()))

    outcome = await retrieve(store, ref)

    assert outcome.is_error
    assert "t4" in outcome.payload["error"]


async def test_parse_ref_and_format_ref_agree():
    assert parse_ref(format_ref(7)) == 7


# -- the toolset -------------------------------------------------------------


async def test_the_tool_is_in_the_default_set_and_the_version_names_that_set():
    """Registered from turn one whether or not compaction ever fires. Tools sit
    at the very front of the cached prefix in sorted order, so a thread that
    gained one mid-conversation would rewrite its own prefix and pay for it on
    every remaining turn, with nothing in the diff to explain the miss.

    The names and the version are asserted as one tuple rather than on two lines,
    which is what makes this a guard instead of a reminder. Adding `get_positions`
    found the earlier version of this test asserting `TOOLSET_VERSION == "2"` and
    nothing else -- so it failed, correctly, and the cheapest way to make it pass
    was to edit the literal and ship a new toolset under the old version. Comparing
    both together means the only way through is to change both.

    The version tracks the tool set **and every tool's shape**, which the
    cross-block table already required and this docstring did not say. Unit 18
    bumped it to 4 with the names unchanged: `get_alert_status` gained a
    `capability` field and its `state` became nullable, because the read behind it
    became rule-first and can now report a rule that has never been evaluated. A
    model holding a cached prefix built against the old shape would be reading a
    contract that no longer describes the results arriving.

    Unit 23 bumped it to 5 by adding `get_risk_metrics`, and this test failed on the
    name tuple rather than on the version -- the pair working in the other direction
    from the case above, which is why both halves are in one assertion.

    Unit 24 bumped it to 6 with the names unchanged again, and this time the shape
    change was one added field: `get_risk_metrics` now states `var_confidence`. That
    is worth a prefix invalidation for a reason the field's own comment gives -- the
    confidence level existed only inside `var95_1d`'s name, and `numeric_verify`
    harvests leaf values rather than key substrings, so a model writing "1-day 95%
    value-at-risk" had a correct answer withheld. A cached prefix built against the
    old shape describes a result that no longer arrives, which is the same reason
    Unit 18's field addition moved it.

    Unit 31 bumped it to 7 by adding `load_skill`, and that one is a name rather
    than a shape: Block 05's tier 2, the second tool that wraps no service.

    Unit 49 bumped it to 8 and added **no** name, which is why the tuple has two
    halves. `context_retrieve` grew a second ref form, so its description and its
    argument description both moved -- and definitions render at the very front of
    the cached prefix, so that is the same prefix-invalidating event a new tool is.
    A test pinning only `registry.names` would have called this change free.

    `None` for the connection and the Redis client is safe because nothing here
    invokes a handler; the tools only close over them. `load_skill` is the one
    exception in spirit -- it closes over the real catalogue, read off disk when the
    registry is built -- and that is deliberate: a packaging miss must fail here
    rather than at the first turn that wanted a skill.
    """
    registry = default_registry(None, None, 1, MemoryTurnStore())  # type: ignore[arg-type]

    assert (registry.names, TOOLSET_VERSION) == (
        (
            "context_retrieve",
            "get_alert_status",
            "get_positions",
            "get_quote",
            "get_risk_metrics",
            "load_skill",
        ),
        "8",
    )
    assert "context_retrieve" in registry.names, "registered before compaction fires"


def test_the_clock_seam_is_invisible_to_the_model():
    """Unit 32a gave `default_registry` a `now`, and this is the other half of that.

    The evaluation tier has to pin the clock the way it already pins the prices, and
    the four data services all accepted a `now` that the tools were not passing. So
    it is a **factory** keyword defaulting to None: production is unchanged, the
    bytes at the front of the cached prefix are identical, and `TOOLSET_VERSION`
    does not move -- which the test above asserts.

    What must never happen is `now` becoming a tool *argument*. A clock the model
    can pass is a clock the model can get wrong, and it would be the second thing
    on that list after `user_id`: a schema that accepts a timestamp invites a turn
    that values a portfolio as of a date nobody asked for. The schema is the
    refusal, so this reads the schema.

    Reads the property **names**, not the serialized schema. The first version of
    this test asked whether the string "now" appeared anywhere in
    `json.dumps(input_schema)`, which is a rule about the letters n-o-w rather than
    about a clock: the first property description written as "the last known price"
    -- a phrase two of these tools already use in their descriptions -- would have
    failed with "exposes a clock to the model". A test that fails on correct work is
    the blunt-proxy shape this repository refuses elsewhere, and its cheapest fix is
    deletion.
    """
    registry = default_registry(None, None, 1, MemoryTurnStore())  # type: ignore[arg-type]

    forbidden = {"now", "as_of", "asof", "as_of_date", "user_id"}
    for spec in registry.definitions():
        properties = set(spec["input_schema"].get("properties", {}))
        offenders = properties & forbidden
        assert not offenders, (
            f"{spec['name']} accepts {sorted(offenders)}; a clock or a user the model can "
            "pass is one the model can get wrong, and the schema is the refusal"
        )



# -- the adversarial pair ----------------------------------------------------


def compacted_thread(store: MemoryTurnStore) -> ThreadContext:
    transcript = [(call, outcome) for _seq, call, outcome in store.tool_calls]
    history: list[dict[str, Any]] = []
    for call, outcome in transcript:
        history.append(
            {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": call.id, "name": call.name, "input": {}}
                ],
            }
        )
        history.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": call.id,
                        "content": json.dumps(outcome.payload, sort_keys=True),
                    }
                ],
            }
        )
    thread = ThreadContext(
        system_prompt="x",
        prompt_version="chat@2",
        toolset_version=TOOLSET_VERSION,
        tool_definitions=[],
        environment=EnvironmentContext(now=NOW, base_currency="USD", timezone="UTC"),
        history=tuple(history),
    )
    return clear_tool_results(thread, transcript).thread


async def test_a_number_from_a_cleared_result_still_verifies():
    """Not a tautology, and the reason to write it down: this is the assertion
    that fails if somebody later prunes the transcript to match the context. The
    guardrail reads the transcript in flight, so clearing changes what the model
    can see and never what the checker treats as sourced."""
    store = await source_with(held(quotes()), held(quotes()), held(quotes()))
    thread = compacted_thread(store)
    transcript = [(call, outcome) for _seq, call, outcome in store.tool_calls]

    # The first round really is a stub now.
    assert '"cleared": true' in thread.history[1]["content"][0]["content"]

    verdict = verify(
        "SYM00 is at 61250.10[t1:quotes.0.price].", receipts_from(transcript)
    )

    assert verdict.passed


async def test_a_number_attributed_to_a_cleared_result_is_still_checked():
    """The other direction. A cleared result is not a blind spot the model can
    hide an invented figure behind."""
    store = await source_with(held(quotes()), held(quotes()), held(quotes()))
    compacted_thread(store)
    transcript = [(call, outcome) for _seq, call, outcome in store.tool_calls]

    verdict = verify(
        "SYM00 is at 99999.99[t1:quotes.0.price].", receipts_from(transcript)
    )

    assert not verdict.passed
    assert verdict.failures


# -- the contract that replaced a catch clause -------------------------------


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("get_quote", {}),
        ("get_quote", {"symbols": 5}),
        ("get_quote", {"symbols": []}),
        ("context_retrieve", {}),
        ("context_retrieve", {"ref": "nonsense"}),
    ],
)
async def test_every_tool_signals_a_bad_argument_with_a_tool_error(
    tool: str, args: dict[str, Any]
):
    """`Registry.invoke` no longer guesses that a KeyError means the model got the
    arguments wrong -- it could not tell a handler's own KeyError from a service's,
    and it guessed the model's fault. The guarantee that replaced the guess is
    this one: a handler validates its arguments and says so with `ToolError`, so a
    genuinely malformed call still comes back as something the model can act on.

    Asserted per tool rather than once, because the risk moved here: a tool that
    forgets to validate now reads as a fault, and this is what notices.
    """
    from app.agent.tools.impl import quote_tool

    store = MemoryTurnStore()
    registry = Registry(
        [quote_tool(None, None), context_retrieve_tool(store)]  # type: ignore[arg-type]
    )

    outcome = await registry.invoke(tool, args)

    assert outcome.is_error, "a bad argument must come back as a result, not a fault"
    assert "error" in outcome.payload


# -- the second scope: a message read back -----------------------------------
#
# Compaction layer 3's other half. `t3` names a tool call of this turn; `m7` names
# a message of this conversation, which is what makes a turn layer 2 summarized
# readable again.


def thread_of(*messages: tuple[int, str, str]) -> MemoryTurnStore:
    """A store over a loaded history: `(seq, role, content)` per message.

    `_seq` is the key `store/conversations.history_for` writes, and it is the same
    mapping that goes on `ThreadContext.history` -- one list read two ways, which is
    the whole reason `MemoryTurnStore` takes it rather than keeping its own copy.
    """
    return MemoryTurnStore(
        history=[
            {"role": role, "content": content, "_seq": seq}
            for seq, role, content in messages
        ]
    )


async def test_a_message_ref_returns_what_was_said_and_says_it_is_not_evidence():
    store = thread_of(
        (1, "user", "what is bitcoin at?"),
        (2, "assistant", "BTCUSDT is at 61250.10 [t1:quotes.0.price]"),
    )

    outcome = await retrieve(store, "m2")

    assert not outcome.is_error, outcome.payload
    assert outcome.payload["role"] == "assistant"
    assert outcome.payload["content"] == "BTCUSDT is at 61250.10 [t1:quotes.0.price]"
    assert outcome.payload["ref"] == "m2"
    # The one field that exists only to be read by the model. The two tests near the
    # bottom of this file are why it is true; this is why the model is told.
    assert outcome.payload["is_evidence"] is False
    # No envelope. A message has no observation time and no coverage, and giving it
    # either would be dressing prose as data.
    assert "as_of" not in outcome.payload
    assert "data_quality" not in outcome.payload


async def test_a_message_ref_comes_back_raw_markers_and_all():
    """The same contract `history_for` keeps: `message` is what was said.

    Stripping the marker here would make the retrieval and the prompt disagree about
    the bytes of one message, which is exactly what `history_for`'s docstring refuses
    to do one layer down.
    """
    store = thread_of((3, "assistant", "your crypto is up [calc:pct(t1:a,t1:b)] [est]"))

    outcome = await retrieve(store, "m3")

    assert outcome.payload["content"] == "your crypto is up [calc:pct(t1:a,t1:b)] [est]"


async def test_an_unknown_message_ref_names_the_ones_that_exist():
    store = thread_of((1, "user", "hello"), (2, "assistant", "hello back"))

    outcome = await retrieve(store, "m9")

    assert outcome.is_error
    assert "m1, m2" in outcome.payload["error"]


async def test_a_turn_with_no_thread_says_so_rather_than_listing_nothing():
    """`available:` followed by nothing is a sentence that reads as a bug.

    Two of the three drivers that build a store open no conversation at all --
    `report_narrative` and `enrich_alert_narrative` -- so this is the honest state
    rather than an edge case, and the model needs to be able to tell "that ref is
    wrong" from "there is no conversation here to read".
    """
    outcome = await retrieve(MemoryTurnStore(), "m1")

    assert outcome.is_error
    assert "no earlier conversation" in outcome.payload["error"]


async def test_a_history_message_with_no_seq_is_not_addressable():
    """A hand-assembled `ThreadContext` -- every unit test, and the eval harness.

    It has to answer "not found" rather than fall back to positional counting: a
    position is not a `message.seq`, and a ref that resolved by position would name a
    different row the moment an unanswered question was left out of the history.
    """
    store = MemoryTurnStore(history=[{"role": "user", "content": "hello"}])

    assert await store.message_refs() == ()
    outcome = await retrieve(store, "m1")
    assert outcome.is_error


# -- the two scopes are one grammar ------------------------------------------


def test_the_two_ref_forms_parse_into_their_own_scopes():
    assert parse_any_ref("t4") == ("t", 4)
    assert parse_any_ref("m7") == ("m", 7)
    # Narrowed, so neither caller can be handed the other scope's ordinal.
    assert parse_ref("m7") is None
    assert parse_message_ref("t4") is None
    assert format_ref(4) == "t4"
    assert format_message_ref(7) == "m7"


@pytest.mark.parametrize(
    "ref", ["7", "sha256:abc", "t3:quotes.0.price", "M7", "m0", "m", ""]
)
def test_a_near_miss_is_refused_rather_than_guessed_at(ref: str):
    """Shapes a model could plausibly produce, refused by name rather than guessed at.

    `t3:quotes.0.price` is the sharp one: it is a real *annotation*, sharing the
    ordinal with a ref but meaning "the value at this path", which is a thing an
    answer cites rather than a thing a retrieval asks for. Accepting it would teach
    the model one grammar for two jobs and then silently ignore the path.
    """
    assert parse_any_ref(ref) is None


# -- a message is context, never evidence ------------------------------------


def receipt_for(payload: dict[str, Any]) -> list[Any]:
    """One transcript entry, numbered the way `receipts_from` numbers them."""
    return receipts_from(
        [
            (
                ToolCall("tu1", "context_retrieve", {"ref": "m2"}),
                ToolOutcome(
                    payload=payload, is_error=False, stored=payload, stored_bytes=0
                ),
            )
        ]
    )


async def test_retrieving_a_message_does_not_whitelist_the_numbers_inside_it():
    """The adversarial half, and the reason `is_evidence` is honest.

    A retrieval **is** a receipt -- `receipts_from` numbers every tool call of the
    turn -- so if `harvest` read prose the way it reads a result, an old answer could
    launder its own figures into the whitelist and a price quoted from three turns
    ago would verify with no `as_of` behind it. It does not, because a leaf is
    admitted only when the whole leaf parses as a number, and a sentence does not.

    Asserted rather than trusted: this is a property of two modules agreeing, and
    nothing in either one names the other.
    """
    store = thread_of((2, "assistant", "BTCUSDT is at 61250.10, up 3.2 percent"))
    outcome = await retrieve(store, "m2")
    receipts = receipt_for(dict(outcome.payload))

    # The claim, at its source: nothing in that sentence reached the whitelist.
    assert harvest(receipts) == {}
    # And the consequence, at the boundary that acts on it.
    result = verify("Bitcoin is at 61250.10.", receipts)
    assert not result.passed
    assert any("61250.10" in f.claim for f in result.failures)


async def test_an_annotation_pointing_into_retrieved_prose_does_not_resolve():
    """The other direction. `[t1:content]` names a real path holding a real string.

    `resolve_ref` has to refuse it, or the model would have a grammar for citing its
    own earlier sentence as a source -- the same failure as above, arrived at through
    the annotation rather than through the whitelist.
    """
    store = thread_of((2, "assistant", "BTCUSDT is at 61250.10"))
    outcome = await retrieve(store, "m2")

    result = verify(
        "Bitcoin is at 61250.10 [t1:content].", receipt_for(dict(outcome.payload))
    )

    assert not result.passed


async def test_a_retrieved_tool_result_still_does_whitelist_its_numbers():
    """The control, and it is not a tautology.

    Without it, "a retrieval grounds nothing" is a passing reading of the two tests
    above -- and that reading would break the *first* scope, whose entire purpose is
    that a cleared result is still a source. The two scopes differ, and this is the
    assertion that says the difference is the shape and not the tool.
    """
    store = await source_with(held(quotes()))
    outcome = await retrieve(store, "t1")

    result = verify("Bitcoin is at 61250.10.", receipt_for(dict(outcome.payload)))

    assert result.passed, [f.detail for f in result.failures]
