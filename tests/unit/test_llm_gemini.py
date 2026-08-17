"""The Gemini client, tested against recorded exchanges. No key, no network.

Every response asserted here came off the live endpoint through
`scripts/capture_llm_fixture.py` before the decoder existed. That ordering is the
point: a hand-authored fixture proves only that the decoder matches the format we
believed in, and Unit 4 already paid for believing wrong.

Five of these tests exist because the recording contradicted a document:

  * a thought signature comes back and has to be sent again
  * a bad key answers 400, not 401
  * an error body is a JSON array -- and, from a later recording, sometimes a bare
    object with a `code` and no `status` and no details at all
  * `requires_action` is what wanting a tool looks like
  * the "MUST resend" is literal: a `function_call` step with no thought step
    beside it is rejected outright, not merely answered worse

The fifth arrived late and cost three runs their answer, because the shape it
governs -- a request carrying a `function_call` back -- was the one shape with no
recording. Every fixture was a first round, so a review had nothing to check a
plausible argument against. `interaction_tool_result.json` and
`function_call_without_signature.json` are that pair now: one live first round,
two second rounds differing by one step, 200 and 400.

The transport is exercised with a stub `httpx` transport rather than a mock
client, so the status-code and body handling under test is the real thing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.agent.llm.base import LLMAuthError, ModelError, RateLimited
from app.agent.llm.gemini import (
    INTERACTIONS_URL,
    GeminiClient,
    from_response,
    sanitize_schema,
    to_request,
    tool_call_key,
)
from app.agent.llm.replay import RecordedTurn

pytestmark = pytest.mark.asyncio

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "providers" / "gemini"


def recording(name: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Header, the request that was accepted, and the response verbatim."""
    lines = (FIXTURES / name).read_text(encoding="utf-8").splitlines()
    header = json.loads(lines[0])
    assert "_fixture" in header, "not a fixture file"
    return header, json.loads(lines[1]), json.loads(lines[2])


# -- decoding a real response ------------------------------------------------


async def test_a_recorded_text_answer_decodes():
    _header, _req, raw = recording("interaction_text.json")

    completion, thoughts = from_response(raw)

    assert completion.stop_reason == "end_turn"
    assert not completion.wants_tools
    assert "stop-loss" in completion.text
    assert completion.model == "gemini-3.7-flash"
    # The thought step came back even on a plain answer, and it is kept.
    assert thoughts and "signature" in thoughts[0]


async def test_a_recorded_tool_request_decodes_with_the_providers_own_id():
    """`requires_action` is the status that means "the model wants a tool" -- not
    a documented mapping we guessed, an observed one. And the call carries an
    `id`, which is why the ordinal grammar needed no synthesized ids."""
    _header, _req, raw = recording("interaction_tools.json")

    completion, thoughts = from_response(raw)

    assert completion.stop_reason == "tool_use"
    assert completion.wants_tools
    call = completion.tool_calls[0]
    assert call.name == "get_quote"
    assert call.args == {"symbols": ["BTCUSDT"]}
    assert call.id.startswith("call_"), "the id is the provider's, not ours"
    assert thoughts, "a thinking model's signature must survive the decode"


async def test_thinking_tokens_are_billed_as_output():
    """The pricing page puts response cost at "the sum of output tokens and
    thinking tokens", and the recorded totals only balance that way: 35 input +
    35 output + 449 thought = 519 total. Dropping thoughts would have made this
    turn read six times cheaper than it was."""
    _header, _req, raw = recording("interaction_text.json")
    reported = raw["usage"]

    completion, _ = from_response(raw)

    assert completion.usage.input_tokens == reported["total_input_tokens"]
    assert completion.usage.output_tokens == (
        reported["total_output_tokens"] + reported["total_thought_tokens"]
    )
    assert completion.usage.cache_creation_input_tokens == 0
    # The arithmetic that settled it, asserted so a provider change shows up here
    # rather than as a cost graph that quietly halves.
    assert (
        completion.usage.input_tokens
        + completion.usage.output_tokens
        + reported["total_tool_use_tokens"]
        + reported["total_cached_tokens"]
        == reported["total_tokens"]
    )


async def test_a_failed_interaction_is_a_model_error_not_an_empty_answer():
    completion_raw = {"status": "failed", "steps": [], "usage": {}}

    with pytest.raises(ModelError, match="failed"):
        from_response(completion_raw)


# -- building the request ----------------------------------------------------


def system_blocks() -> list[dict[str, Any]]:
    return [
        {"type": "text", "text": "You are an assistant.", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "Environment: now"},
    ]


def tool_definition() -> dict[str, Any]:
    return {
        "name": "get_quote",
        "description": "prices",
        "input_schema": {
            "type": "object",
            "properties": {"symbols": {"type": "array", "items": {"type": "string"},
                                       "maxItems": 25, "description": "tickers"}},
            "required": ["symbols"],
            "additionalProperties": False,
        },
    }


async def test_the_request_matches_the_shape_the_endpoint_accepted():
    """Pinned against the request recorded beside the response it produced, so
    "this shape works" is evidence rather than belief."""
    _header, accepted, _raw = recording("interaction_tools.json")

    built = to_request(
        system_blocks(),
        [{"role": "user", "content": "What is BTCUSDT trading at right now?"}],
        [tool_definition()],
        model="gemini-3.7-flash",
    )

    assert set(built) == set(accepted)
    assert built["store"] is False
    assert built["generation_config"]["tool_choice"] == "auto"
    assert built["tools"][0]["type"] == accepted["tools"][0]["type"]
    assert set(built["tools"][0]) == set(accepted["tools"][0])


async def test_the_second_round_request_matches_the_shape_the_endpoint_accepted():
    """The shape that had no recording, which is why a defect survived a review.

    Every earlier fixture here was a first round, so "a request carrying a
    `function_call` back looks like this and is accepted" was belief rather than
    evidence -- and a plausible argument for dropping the thought step went
    unchallenged. This pins the accepted shape against the response it produced.
    """
    _header, accepted, raw = recording("interaction_tool_result.json")

    call = next(s for s in accepted["input"] if s["type"] == "function_call")
    thought = next(s for s in accepted["input"] if s["type"] == "thought")
    built = to_request(
        system_blocks(),
        [
            {"role": "user", "content": "What is BTCUSDT trading at right now?"},
            {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": call["id"],
                        "name": call["name"],
                        "input": call["arguments"],
                    }
                ],
            },
            {
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": call["id"], "content": "{}"}],
            },
        ],
        [tool_definition()],
        # From the recording, not hard-coded. Which model answered is incidental to
        # the shape being pinned, and a re-capture on another model must not turn
        # this into a failure that says nothing about the request.
        model=accepted["model"],
        thoughts={tool_call_key([call["id"]]): [thought]},
    )

    assert [s["type"] for s in built["input"]] == [s["type"] for s in accepted["input"]]
    assert not unsigned_calls(built)
    assert not unsigned_calls(accepted), "the recorded request is the accepted one"
    assert raw["status"] == "completed"


async def test_the_recorded_rejection_differs_by_exactly_the_signature():
    """The pair is the evidence, and the pair is the point.

    Two recordings whose requests differ in one step: the accepted one carries the
    thought step, the rejected one does not, and nothing else changed between them
    -- same model, same call id, same tool, same result. So the 400 is attributable
    to the omission rather than merely coincident with it.

    This is what makes `_answer` keeping signatures across a model switch a
    measurement instead of a preference, and it is here so the argument for
    dropping them cannot be re-derived without meeting the counter-evidence.
    """
    _ok_header, accepted, _ok = recording("interaction_tool_result.json")
    header, rejected, body = recording("function_call_without_signature.json")

    assert header["http_status"] == 400
    without = [s for s in accepted["input"] if s["type"] != "thought"]
    assert rejected["input"] == without, "the pair must differ by the thought step alone"
    assert rejected["model"] == accepted["model"], "a second variable would explain nothing"
    assert unsigned_calls(rejected), "this is the shape the invariant forbids"

    assert body["error"]["message"] == "Request contains an invalid argument."


async def test_the_rejection_is_reported_as_a_bad_request_and_nothing_more():
    """A second error-body shape, decoded from the recording rather than guessed.

    `api_key_invalid.json` is a JSON array whose error carries `status` and a
    `details.reason`; this one is a bare object with `code`, no `status` and no
    details. So the classifier has nothing to key on and falls through to a plain
    `ModelError` -- correctly, because that is what it is, and *not* a rate limit,
    an auth failure or something retried. The opacity is real and is exactly why
    the fix had to be found by probing rather than by reading the error.
    """
    _header, _rejected, body = recording("function_call_without_signature.json")
    client = GeminiClient("k", models=["a", "b"], client=stub(httpx.Response(400, json=body)))

    with pytest.raises(ModelError) as caught:
        await client.complete(system=[], messages=[], tools=[])

    assert not isinstance(caught.value, RateLimited | LLMAuthError)
    assert "Request contains an invalid argument." in str(caught.value)
    assert client.model == "a", "a bad request is ours to fix, so it must not degrade"


async def test_the_cache_breakpoint_does_not_go_on_the_wire():
    """It marks an Anthropic breakpoint. Gemini's implicit caching has no inline
    marker, so it is dropped -- and the stable-content-first layout that earned it
    still helps, for the other provider's reason."""
    built = to_request(system_blocks(), [], [], model="gemini-3.7-flash")

    assert "cache_control" not in json.dumps(built)
    assert built["system_instruction"].startswith("You are an assistant.")
    assert "Environment: now" in built["system_instruction"]


async def test_a_tool_round_becomes_a_call_and_a_result_that_name_each_other():
    """A `tool_result` block carries `tool_use_id` and no tool name, while a
    `function_result` step wants the name. It is recovered from the `tool_use`
    block that always precedes it.

    The thought step is passed in rather than left out, though nothing here asserts
    it. An earlier version of this test built the round with no signature and
    asserted the resulting three steps as the correct shape -- which the endpoint
    rejects with a 400, so the test read as a licence for the request that broke
    three runs. A test is a claim about what is right, and this one is not entitled
    to model an invalid request just because it is asking about something else.
    """
    messages = [
        {"role": "user", "content": "how is BTC"},
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "c1", "name": "get_quote", "input": {"n": 1}}],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "c1", "content": '{"price":"1"}'}],
        },
    ]
    thoughts = {"c1": [{"type": "thought", "signature": "sig"}]}

    steps = to_request(system_blocks(), messages, [], model="m", thoughts=thoughts)["input"]

    kinds = [s["type"] for s in steps]
    assert kinds == ["user_input", "thought", "function_call", "function_result"]
    assert steps[2]["id"] == "c1"
    assert steps[3]["call_id"] == "c1"
    assert steps[3]["name"] == "get_quote", "an unnamed result is a result for nothing"


async def test_thought_blocks_are_resent_ahead_of_the_round_they_came_from():
    """The documentation is emphatic for stateless callers -- and `store: false`
    makes us one: "You MUST always resend all thought blocks exactly as they were
    received." They are opaque, so nothing here inspects them; they are only
    carried."""
    messages = [
        {"role": "user", "content": "how is BTC"},
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "c1", "name": "get_quote", "input": {}}],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "{}"}],
        },
    ]
    thought = {"type": "thought", "signature": "opaque-blob"}

    steps = to_request(
        system_blocks(), messages, [], model="m", thoughts={"c1": [thought]}
    )["input"]

    assert [s["type"] for s in steps] == [
        "user_input", "thought", "function_call", "function_result",
    ]
    assert steps[1] == thought, "resent exactly as received"


async def test_a_key_covers_every_id_of_its_round_not_just_the_first():
    """Two ids, one round. Keying on the first alone would let a later round that
    happened to reuse it collect the wrong signatures."""
    assert tool_call_key(["c1", "c2"]) != tool_call_key(["c1"])
    assert tool_call_key([]) is None, "a round with no tools files nothing"


async def test_an_assistant_message_with_no_matching_key_sends_no_thoughts():
    """A prior turn's assistant message is in `history` and predates anything this
    client remembers. It must miss rather than pick up a neighbour's signatures."""
    messages = [
        {"role": "user", "content": "and now"},
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "older", "name": "get_quote", "input": {}}],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "older", "content": "{}"}],
        },
    ]

    steps = to_request(
        system_blocks(),
        messages,
        [],
        model="m",
        thoughts={"c1": [{"type": "thought", "signature": "not-yours"}]},
    )["input"]

    assert [s["type"] for s in steps] == ["user_input", "function_call", "function_result"]


# -- the schema subset -------------------------------------------------------


async def test_the_sanitizer_drops_what_the_provider_rejects_and_keeps_the_rest():
    """`required` staying is the load-bearing half. Dropping it would leave a tool
    the model may call with no arguments at all -- much quieter than a rejected
    request."""
    cleaned = sanitize_schema(tool_definition()["input_schema"])

    assert "additionalProperties" not in cleaned
    assert "maxItems" not in cleaned["properties"]["symbols"]
    assert cleaned["required"] == ["symbols"]
    assert cleaned["properties"]["symbols"]["items"] == {"type": "string"}
    assert cleaned["properties"]["symbols"]["description"] == "tickers"


async def test_the_sanitizer_reaches_into_nested_objects():
    nested = {
        "type": "object",
        "properties": {
            "outer": {
                "type": "object",
                "additionalProperties": False,
                "properties": {"inner": {"type": "string", "maxLength": 4}},
            }
        },
    }

    cleaned = sanitize_schema(nested)

    assert "additionalProperties" not in cleaned["properties"]["outer"]
    assert "maxLength" not in cleaned["properties"]["outer"]["properties"]["inner"]


# -- the transport, over a stub ----------------------------------------------


def stub(*responses: httpx.Response) -> httpx.AsyncClient:
    """A real httpx client over a scripted transport, so status and body handling
    under test is the code that will run."""
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL(INTERACTIONS_URL)
        # The key travels in a header. A URL carrying a credential ends up in
        # logs and shell history, and outlives the process.
        assert "key=" not in str(request.url)
        assert request.headers["x-goog-api-key"]
        return queue.pop(0)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def ok(text: str = "hi", model: str = "gemini-3.7-flash") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "status": "completed",
            "model": model,
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}],
            "usage": {"total_input_tokens": 1, "total_output_tokens": 2},
        },
    )


def rate_limited() -> httpx.Response:
    return httpx.Response(
        429,
        headers={"retry-after": "31"},
        json={"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}},
    )


async def test_an_invalid_key_is_recognised_from_the_body_not_the_status():
    """The recorded truth: a key that is not valid comes back 400
    INVALID_ARGUMENT, and 400 is otherwise what a request this code built wrong
    looks like. A status-code check would file a dead credential as a bug in the
    request builder, and those go to different people."""
    _header, _req, body = recording("api_key_invalid.json")
    client = GeminiClient("k", models=["a"], client=stub(httpx.Response(400, json=body)))

    with pytest.raises(LLMAuthError, match="credential"):
        await client.complete(system=[], messages=[], tools=[])


async def test_the_error_message_survives_a_body_that_is_a_json_array():
    """`[{"error": {...}}]`, not `{"error": {...}}`. Reading `.get("error")` off
    the parsed body finds nothing and loses the message exactly when it matters."""
    _header, _req, body = recording("api_key_invalid.json")
    assert isinstance(body, list), "the recording is what makes this test real"

    client = GeminiClient("k", models=["a"], client=stub(httpx.Response(400, json=body)))

    with pytest.raises(LLMAuthError, match="API key not valid"):
        await client.complete(system=[], messages=[], tools=[])


async def test_an_invalid_key_never_falls_back():
    """Every model shares the credential, so trying the next one spends quota to
    be told the same thing. This is the failure that does not fix itself."""
    client = GeminiClient(
        "k",
        models=["a", "b"],
        client=stub(httpx.Response(400, json=[{"error": {
            "message": "API key not valid", "status": "INVALID_ARGUMENT",
            "details": [{"reason": "API_KEY_INVALID"}],
        }}])),
    )

    with pytest.raises(LLMAuthError):
        await client.complete(system=[], messages=[], tools=[])
    assert client.model == "a", "it did not move on"


async def test_a_rate_limit_degrades_to_the_next_model():
    client = GeminiClient(
        "k", models=["a", "b"], client=stub(rate_limited(), ok(model="b"))
    )

    completion = await client.complete(system=[], messages=[], tools=[])

    assert completion.model == "b"
    assert client.model == "b"


async def test_the_degrade_is_sticky_for_the_rest_of_the_turn():
    """Climbing back would alternate models round by round under sustained rate
    limiting: one answer written by two models, `Completion.model` meaningless
    across a turn, and the per-model implicit cache discarded at every switch."""
    client = GeminiClient(
        "k", models=["a", "b"], client=stub(rate_limited(), ok(model="b"), ok(model="b"))
    )

    await client.complete(system=[], messages=[], tools=[])
    second = await client.complete(system=[], messages=[], tools=[])

    assert second.model == "b"
    assert client.model == "b"


# -- thought signatures across a turn, through the real client ----------------


def spy(*responses: httpx.Response) -> tuple[httpx.AsyncClient, list[dict[str, Any]]]:
    """A stub that keeps every request body, so a test can read what was sent."""
    queue = list(responses)
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return queue.pop(0)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), sent


def thinking(signature: str, *, call_id: str | None = None) -> httpx.Response:
    """A response with a thought step, optionally asking for a tool."""
    steps: list[dict[str, Any]] = [{"type": "thought", "signature": signature}]
    if call_id is None:
        steps.append({"type": "model_output", "content": [{"type": "text", "text": "answer"}]})
        status = "completed"
    else:
        steps.append(
            {"type": "function_call", "id": call_id, "name": "get_quote", "arguments": {}}
        )
        status = "requires_action"
    return httpx.Response(
        200,
        json={
            "status": status,
            "model": "gemini-3.7-flash",
            "steps": steps,
            "usage": {"total_input_tokens": 1, "total_output_tokens": 2},
        },
    )


def answered(call_id: str) -> list[dict[str, Any]]:
    """The two messages `core._append_round` adds for one tool round."""
    return [
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": call_id, "name": "get_quote", "input": {}}],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": call_id, "content": "{}"}],
        },
    ]


async def test_a_withheld_answer_does_not_shift_the_next_rounds_signatures():
    """The regression this keying exists for. A verification failure produces a
    completion -- and therefore a thought -- whose assistant message `core` never
    appends, because `_append_repair` feeds the failure back as a plain user
    message instead. An ordinal walked over assistant messages is off by one from
    that point on, so round three would carry the withheld answer's signature and
    round two's own would never be sent at all."""
    transport, sent = spy(
        thinking("withheld"),                    # round 1: prose, then verify fails
        thinking("real", call_id="c1"),          # round 2: asks for a tool
        thinking("later", call_id="c2"),         # round 3
    )
    client = GeminiClient("k", models=["a"], client=transport)
    question = [{"role": "user", "content": "how is BTC"}]

    await client.complete(system=[], messages=question, tools=[])
    # What `_append_repair` leaves behind: the failed answer is not in history.
    repaired = [*question, {"role": "user", "content": "Verification failed"}]
    await client.complete(system=[], messages=repaired, tools=[])
    await client.complete(
        system=[], messages=[*repaired, *answered("c1")], tools=[]
    )

    signatures = [s["signature"] for s in sent[2]["input"] if s.get("type") == "thought"]
    assert signatures == ["real"], "the signature must belong to the message it precedes"


def unsigned_calls(body: dict[str, Any]) -> list[str]:
    """Every `function_call` step in a request that no thought step precedes.

    The invariant the endpoint actually enforces, asserted over the request rather
    than over any one code path that can break it. `_steps` emits a round as its
    thoughts and then its calls, so walking back over consecutive calls to look
    for a thought is exactly the grouping the provider sees.

    Written as a list of offenders rather than a bool so a failure names the call.
    """
    offenders: list[str] = []
    steps = body.get("input") or []
    for index, step in enumerate(steps):
        if step.get("type") != "function_call":
            continue
        back = index - 1
        while back >= 0 and steps[back].get("type") == "function_call":
            back -= 1
        if back < 0 or steps[back].get("type") != "thought":
            offenders.append(str(step.get("id")))
    return offenders


async def test_switching_models_keeps_the_signatures_the_next_request_needs():
    """The bug this replaces was the reverse assertion, and it read well: a
    signature is opaque, it belongs to the model that produced it, and the
    contract demanding it be resent is per-model -- so a switch cleared them.

    Measured against the live endpoint, that is a rejected request. A
    `function_call` step whose thought step was omitted is 400 INVALID_ARGUMENT,
    while a 3.5-flash signature sent to 3.5-flash-lite is 200; the provider is
    stateless under `store: false` and cannot tell a dropped signature from one it
    never issued. Three real runs died on it, all of them degrading on round two
    -- the first request that carries a `function_call` at all -- while every
    degrade on round one recovered.
    """
    transport, sent = spy(
        thinking("from-a", call_id="c1"),
        rate_limited(),
        ok(model="b"),
    )
    client = GeminiClient("k", models=["a", "b"], client=transport)
    question = [{"role": "user", "content": "how is BTC"}]

    await client.complete(system=[], messages=question, tools=[])
    await client.complete(system=[], messages=[*question, *answered("c1")], tools=[])

    assert client.model == "b"
    signatures = [s["signature"] for s in sent[2]["input"] if s.get("type") == "thought"]
    assert signatures == ["from-a"], "the switch must not strip what the request needs"


async def test_no_request_carries_a_function_call_the_provider_would_reject():
    """The invariant, over the shape that goes out.

    Three separate causes produce the same 400 -- clearing on a degrade, a
    completion that sends calls without a thought, and a prior turn whose
    signatures this client never saw -- so the guard belongs on the request, not on
    any one of them. The degrade sequence is asserted above because it is what
    reproduces the real ordering; this is what catches the next cause.
    """
    transport, sent = spy(
        thinking("one", call_id="c1"),
        rate_limited(),
        thinking("two", call_id="c2"),
        ok(model="b"),
    )
    client = GeminiClient("k", models=["a", "b"], client=transport)
    history: list[dict[str, Any]] = [{"role": "user", "content": "how is BTC"}]

    await client.complete(system=[], messages=history, tools=[])
    history += answered("c1")
    await client.complete(system=[], messages=history, tools=[])
    history += answered("c2")
    await client.complete(system=[], messages=history, tools=[])

    for index, body in enumerate(sent):
        assert not unsigned_calls(body), f"request {index} sends an unsigned function_call"


async def test_a_tool_request_with_no_thought_fails_naming_the_reason():
    """A completion asking for a tool with no thought step to resend.

    Nothing has reached this -- every response observed at `thinking_level: "low"`
    thinks before it calls -- but the round is already unanswerable when it
    happens, because the next request would carry an unsigned `function_call`. The
    only choice is whether a reader gets a sentence naming the cause or the
    provider's "Request contains an invalid argument" one round later, which is the
    message that cost a day.
    """
    unthinking = httpx.Response(
        200,
        json={
            "status": "requires_action",
            "model": "gemini-3.7-flash",
            "steps": [
                {"type": "function_call", "id": "c1", "name": "get_quote", "arguments": {}}
            ],
            "usage": {"total_input_tokens": 1, "total_output_tokens": 2},
        },
    )
    transport, _ = spy(unthinking)
    client = GeminiClient("k", models=["a"], client=transport)

    with pytest.raises(ModelError, match="no thought step"):
        await client.complete(
            system=[], messages=[{"role": "user", "content": "how is BTC"}], tools=[]
        )


async def test_exhausting_the_chain_names_every_model_tried():
    """"Rate limited" without saying what was tried sends someone to raise a
    limit that was already raised."""
    client = GeminiClient(
        "k", models=["a", "b"], client=stub(rate_limited(), rate_limited())
    )

    with pytest.raises(ModelError) as caught:
        await client.complete(system=[], messages=[], tools=[])

    assert "a" in str(caught.value) and "b" in str(caught.value)
    assert "31" in str(caught.value), "the retry-after the provider gave is reported"


async def test_a_rate_limit_is_never_slept_on():
    """Chat has a 45-second wall budget and a user waiting on it. `Retry-After`
    is reported, not obeyed; Block 04 decided a rate-limited chat tells the user."""
    limited = RateLimited("quota", retry_after=3600)

    assert limited.retry_after == 3600
    assert isinstance(limited, ModelError)


async def test_the_key_is_in_no_error_message():
    # Two responses because a 5xx is retried once, and the retry must not leak
    # the key either.
    boom = httpx.Response(500, json={"error": {"message": "boom"}})
    client = GeminiClient("sekrit-key-value", models=["a"], client=stub(boom, boom))

    with pytest.raises(ModelError) as caught:
        await client.complete(system=[], messages=[], tools=[])

    assert "sekrit" not in str(caught.value)


async def test_the_client_refuses_to_start_without_a_key_or_a_chain():
    """Constructor-time, naming the thing that is missing -- the discipline
    `FinnhubQuoteProvider` established, so the failure is not a 400 several layers
    down at the first real request."""
    with pytest.raises(ValueError, match="API key"):
        GeminiClient("", models=["a"])
    with pytest.raises(ValueError, match="model chain"):
        GeminiClient("k", models=[])


# -- the trace ---------------------------------------------------------------


async def test_the_trace_is_written_in_the_dialect_replay_reads():
    """`replay.py` has claimed since Unit 6a that `from_trace` reads "the same
    shape the real client writes", while nothing wrote it. This is that claim
    becoming true: a captured production run replays without translation."""
    client = GeminiClient("k", models=["a"], client=stub(ok(text="BTC is at 1")))
    await client.complete(system=[], messages=[], tools=[])

    entry = client.trace[0]
    turn = RecordedTurn.from_json(entry)

    assert turn.text == "BTC is at 1"
    assert turn.usage.input_tokens == 1
    assert turn.usage.output_tokens == 2
    assert entry["model"] == "gemini-3.7-flash"


async def test_a_call_that_never_answered_is_still_traced():
    """The trace used to be appended only after a response decoded, so a turn that
    died on its first call stored `[]` -- and the runs worth turning into
    regression cases are exactly the ones that died."""
    client = GeminiClient("k", models=["a"], client=stub(rate_limited()))

    with pytest.raises(ModelError):
        await client.complete(system=[], messages=[], tools=[])

    assert len(client.trace) == 1
    # The entry carries the error the caller saw -- a spent chain, since one
    # model is still a chain -- and the attempt underneath carries the cause.
    assert client.trace[0]["error_type"] == "ModelError"
    assert "quota" in client.trace[0]["error"]
    assert client.trace[0]["attempts"][0]["error_type"] == "RateLimited"


async def test_a_recovered_degrade_is_one_traced_call_not_two():
    """A degrade is an attempt inside one `complete`, not a round of its own.
    Recorded as a separate entry it would replay as a turn that failed where
    production recovered, because replay serves one entry per call."""
    client = GeminiClient(
        "k", models=["a", "b"], client=stub(rate_limited(), ok(model="b"))
    )

    await client.complete(system=[], messages=[], tools=[])

    assert len(client.trace) == 1, "one call, one entry"
    assert "error" not in client.trace[0], "the call succeeded"
    assert client.trace[0]["attempts"][0]["model"] == "a"


async def test_a_traced_failure_replays_as_a_failure():
    """Without an `error` field the entry loads as a `RecordedTurn` with empty
    text and `end_turn` -- the captured fault vanishing into a silent success,
    which is the same hazard as a truncated transcript reading as complete."""
    from app.agent.llm.replay import ReplayLLMClient

    client = GeminiClient("k", models=["a"], client=stub(rate_limited()))
    with pytest.raises(ModelError):
        await client.complete(system=[], messages=[], tools=[])

    replayed = ReplayLLMClient([RecordedTurn.from_json(e) for e in client.trace])

    with pytest.raises(ModelError, match="quota"):
        await replayed.complete(system=[], messages=[], tools=[])


async def test_model_params_records_the_whole_chain():
    """`agent_run.model` holds one string. Which models a run was allowed to fall
    back to is configuration, and a cost or quality question later cannot be
    answered without it."""
    client = GeminiClient("k", models=["a", "b"])

    assert client.model_params["model_chain"] == ["a", "b"]
    assert client.model_params["thinking_level"]
    assert client.model_params["api"] == "interactions"


async def test_a_model_that_404s_degrades_instead_of_ending_the_turn():
    """Found by running it. A model the models endpoint lists and the docs call
    stable can answer 404 "no longer available to new users" -- a whole family
    did. That is a per-model failure, which is exactly what the chain is for, so
    it degrades rather than killing a turn that another model could finish."""
    gone = httpx.Response(
        404,
        json={"error": {"code": 404, "message": "This model is no longer available"}},
    )
    client = GeminiClient("k", models=["old", "new"], client=stub(gone, ok(model="new")))

    completion = await client.complete(system=[], messages=[], tools=[])

    assert completion.model == "new"


async def test_an_unavailable_model_is_not_reported_as_a_rate_limit():
    """The two go to different people. A quota clears by itself; a model that has
    been withdrawn never will, so telling an operator to wait would waste the one
    afternoon in which the chain needs editing."""
    gone = httpx.Response(404, json={"error": {"message": "no longer available"}})
    client = GeminiClient("k", models=["old"], client=stub(gone))

    with pytest.raises(ModelError) as caught:
        await client.complete(system=[], messages=[], tools=[])

    assert "retry after" not in str(caught.value)
    assert "old" in str(caught.value)


async def test_the_providers_own_budget_limit_is_not_a_finished_answer():
    """`budget_exceeded` truncates the response exactly as a token limit does.
    Read as `end_turn` it would be a cut-off answer presenting as a whole one --
    the hazard the 32KB tool-result cap exists for, arriving by another door."""
    completion, _ = from_response(
        {"status": "budget_exceeded", "model": "m", "steps": [], "usage": {}}
    )

    assert completion.stop_reason == "max_tokens"


@pytest.mark.parametrize("status", ["queued", "in_progress", "cancelled", "failed"])
async def test_a_status_that_is_not_an_answer_is_an_error(status: str):
    with pytest.raises(ModelError, match=status):
        from_response({"status": status, "steps": [], "usage": {}})


async def test_an_unknown_status_fails_rather_than_defaulting_to_completed():
    """No fall-through. A status nobody has reasoned about is not a finished
    turn, and defaulting would publish one as though it were."""
    with pytest.raises(ModelError, match="unknown status"):
        from_response({"status": "something_new", "steps": [], "usage": {}})


async def test_every_mapped_status_lands_in_the_shared_vocabulary():
    """`KNOWN_STOP_REASONS` is the word list `core` reads whoever answered. A
    provider mapping that invented a seventh value would route past every branch
    that reads one."""
    from app.agent.llm.base import KNOWN_STOP_REASONS
    from app.agent.llm.gemini import _STATUS_TO_STOP_REASON

    assert set(_STATUS_TO_STOP_REASON.values()) <= KNOWN_STOP_REASONS


async def test_the_interaction_is_never_stored_on_the_providers_side():
    """`store: false` twice over: `message` is our record of the conversation,
    and a stored interaction is a second copy of the user's holdings living on a
    tier whose terms say humans may read it. Asserted on a request that carries
    real tool traffic, not only on an empty one."""
    messages = [
        {"role": "user", "content": "how is BTC"},
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "c1", "name": "get_quote", "input": {}}],
        },
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1",
                                      "content": '{"quotes":[{"price":"1"}]}'}]},
    ]

    built = to_request(system_blocks(), messages, [tool_definition()], model="m")

    assert built["store"] is False
    assert "previous_interaction_id" not in built


# -- the one retry a server error gets ---------------------------------------


async def test_a_server_error_is_retried_once():
    """Measured, not assumed: two of the first six real turns died on HTTP 500
    "Internal error encountered", both on requests that worked when repeated.
    A third of turns lost to a fault that clears by itself is worth one retry."""
    boom = httpx.Response(500, json={"error": {"message": "Internal error encountered"}})
    client = GeminiClient("k", models=["a"], client=stub(boom, ok(text="second time")))

    completion = await client.complete(system=[], messages=[], tools=[])

    assert completion.text == "second time"


async def test_a_server_error_is_retried_once_and_not_twice():
    boom = httpx.Response(500, json={"error": {"message": "Internal error encountered"}})
    client = GeminiClient("k", models=["a"], client=stub(boom, boom))

    with pytest.raises(ModelError, match="500"):
        await client.complete(system=[], messages=[], tools=[])


async def test_a_bad_request_is_not_retried():
    """A 4xx that reaches the retry is a request this code built wrong, and
    sending it again changes nothing but the latency."""
    bad = httpx.Response(400, json={"error": {"message": "malformed"}})
    client = GeminiClient("k", models=["a"], client=stub(bad))

    with pytest.raises(ModelError, match="malformed"):
        await client.complete(system=[], messages=[], tools=[])


async def test_a_server_error_does_not_walk_the_model_chain():
    """The next model lives behind the same endpoint that just failed, so
    degrading would spend a model on a fault that was never the model's."""
    boom = httpx.Response(500, json={"error": {"message": "boom"}})
    client = GeminiClient("k", models=["a", "b"], client=stub(boom, boom))

    with pytest.raises(ModelError):
        await client.complete(system=[], messages=[], tools=[])

    assert client.model == "a"
