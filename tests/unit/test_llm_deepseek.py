"""The DeepSeek client, tested against recorded exchanges. No key, no network.

Every response asserted here came off the live endpoint through
`scripts/capture_deepseek_fixture.py` before the decoder existed -- the ordering
Unit 4 and Unit 6e both paid to learn.

Five of these tests exist because the recording contradicted an assumption
carried over from the first provider, and in every case the answer is the
*reverse* of Gemini's:

  * `arguments` is a JSON string, not a decoded object
  * `reasoning_content` must NOT be sent back; omitting it is 200, where omitting
    Gemini's thought signature is 400
  * `prompt_tokens` already includes the cached tokens, so reading both fields
    straight across bills the cached half twice
  * `reasoning_tokens` is inside `completion_tokens`, not beside it
  * tool results fan out to one `role: tool` message each, where Anthropic
    requires all of a round's results inside a single user message

That five-for-five inversion is the argument for two clients rather than one
shared base, and these tests are where a future attempt to merge them fails.

The fixture files are one JSON object each rather than the three-line form
`fixtures/providers/gemini/` uses. Deliberate: a single document has somewhere to
put the HTTP status, which the error recordings need and the line form has no slot
for.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.agent.budget import PRICING, Usage, cost_of
from app.agent.llm.base import LLMAuthError, ModelError, RateLimited, ServerError
from app.agent.llm.deepseek import (
    CHAT_URL,
    DEFAULT_MODELS,
    KNOWN_MODELS,
    DeepSeekClient,
    from_response,
    to_request,
)
from app.agent.llm.replay import RecordedTurn

pytestmark = pytest.mark.asyncio

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "providers" / "deepseek"


def recording(name: str) -> dict[str, Any]:
    """One captured exchange: the header, the request sent, the response verbatim."""
    body = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    assert "_fixture" in body, "not a fixture file"
    return body


# -- decoding a real response ---------------------------------------------------


async def test_a_recorded_tool_call_decodes():
    raw = recording("chat_tool_call.json")["response"]

    completion = from_response(raw)

    assert completion.stop_reason == "tool_use"
    assert completion.wants_tools
    call = completion.tool_calls[0]
    assert call.name == "get_quote"
    assert call.args == {"symbols": ["BTCUSDT"]}
    assert call.id.startswith("call_")


async def test_the_recorded_arguments_really_are_a_string():
    """The claim the decoder rests on, asserted against the recording rather than
    trusted. A decoder written from Gemini's shape hands the tool layer a string
    where it expects a mapping, and every tool then reports invalid arguments."""
    raw = recording("chat_tool_call.json")["response"]

    arguments = raw["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]

    assert isinstance(arguments, str)
    assert json.loads(arguments) == {"symbols": ["BTCUSDT"]}


async def test_a_recorded_text_answer_decodes():
    raw = recording("chat_tool_result_no_reasoning.json")["response"]

    completion = from_response(raw)

    assert completion.stop_reason == "end_turn"
    assert not completion.wants_tools
    assert "61,251.30" in completion.text or "61251.30" in completion.text


async def test_two_parallel_calls_decode_as_two():
    raw = recording("chat_parallel_tool_calls.json")["response"]

    completion = from_response(raw)

    assert len(completion.tool_calls) == 2
    assert {c.args["symbol"] for c in completion.tool_calls} == {"AAPL", "BTCUSDT"}
    assert len({c.id for c in completion.tool_calls}) == 2, "ids must be distinct"


async def test_an_unknown_finish_reason_is_refused_rather_than_called_an_answer():
    """A reason nobody has reasoned about must not read as a finished turn, which
    is how a partial response gets published as a whole one."""
    with pytest.raises(ModelError, match="unknown finish_reason"):
        from_response(
            {"choices": [{"finish_reason": "something_new", "message": {"content": "x"}}]}
        )


async def test_a_response_with_no_choices_is_refused():
    with pytest.raises(ModelError, match="no choices"):
        from_response({"choices": []})


# -- the usage arithmetic, which is where the money is --------------------------


@pytest.mark.parametrize(
    "name",
    [
        "chat_tool_call.json",
        "chat_tool_result_no_reasoning.json",
        "chat_parallel_tool_calls.json",
        "chat_parallel_fan_out.json",
    ],
)
async def test_every_recorded_usage_adds_up_to_the_reported_total(name: str):
    """The invariant that makes double-counting impossible to miss.

    `billable_total` is input + output + both cache counters, and the provider
    reports `total_tokens` independently. If input were read as `prompt_tokens`
    while cached tokens were also counted, this sum would exceed the total by the
    cached amount -- silently, and by more on every round after the first, because
    that is when the cache starts hitting.
    """
    raw = recording(name)["response"]

    usage = from_response(raw).usage

    assert usage.billable_total == raw["usage"]["total_tokens"]


async def test_the_cached_half_of_the_prompt_is_not_charged_twice():
    """`prompt_tokens` includes the cached tokens: 598 = 384 cached + 214 fresh.
    So input is the difference, and the cached count is carried separately at the
    cache rate."""
    raw = recording("chat_tool_result_no_reasoning.json")["response"]
    reported = raw["usage"]
    cached = reported["prompt_tokens_details"]["cached_tokens"]
    assert cached > 0, "this fixture exists to carry a cache hit"

    usage = from_response(raw).usage

    assert usage.cache_read_input_tokens == cached
    assert usage.input_tokens == reported["prompt_tokens"] - cached
    assert usage.input_tokens + usage.cache_read_input_tokens == reported["prompt_tokens"]


async def test_reasoning_tokens_are_inside_the_output_count_not_beside_it():
    """The opposite of Gemini, where thought tokens are a separate addend and
    leaving them out made a turn look six times cheaper than it was. Here adding
    them over-reports, and the recorded total is what says which."""
    raw = recording("chat_tool_call.json")["response"]
    reported = raw["usage"]
    reasoning = reported["completion_tokens_details"]["reasoning_tokens"]
    assert reasoning > 0, "this fixture exists to carry reasoning tokens"

    usage = from_response(raw).usage

    assert usage.output_tokens == reported["completion_tokens"]
    assert reported["prompt_tokens"] + reported["completion_tokens"] == reported["total_tokens"]


async def test_a_derived_input_count_never_goes_negative():
    """A subtraction that underflows should read as "none", never as a credit."""
    usage = from_response(
        {
            "choices": [{"finish_reason": "stop", "message": {"content": "x"}}],
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 1,
                "prompt_tokens_details": {"cached_tokens": 99},
            },
        }
    ).usage

    assert usage.input_tokens == 0


async def test_the_legacy_cache_field_is_read_when_details_are_absent():
    """`prompt_cache_hit_tokens` sits beside the standard nested field and agreed
    in every recording. Read as a fallback so a response carrying only the older
    shape still avoids double-counting."""
    usage = from_response(
        {
            "choices": [{"finish_reason": "stop", "message": {"content": "x"}}],
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 5,
                "prompt_cache_hit_tokens": 40,
            },
        }
    ).usage

    assert usage.cache_read_input_tokens == 40
    assert usage.input_tokens == 60


# -- building a request ---------------------------------------------------------


def system_blocks() -> list[dict[str, Any]]:
    return [
        {"type": "text", "text": "You are an assistant."},
        {"type": "text", "text": "Rules follow.", "cache_control": {"type": "ephemeral"}},
    ]


async def test_the_system_blocks_flatten_into_one_message():
    built = to_request(system_blocks(), [], [], model="deepseek-v4-flash")

    system = [m for m in built["messages"] if m["role"] == "system"]
    assert len(system) == 1
    assert system[0]["content"] == "You are an assistant.\n\nRules follow."
    assert "cache_control" not in json.dumps(built)


async def test_tool_results_fan_out_to_one_message_each():
    """Measured with two parallel calls, and the reverse of Anthropic's rule.

    `ToolResultMessage` records that the other provider requires every result of a
    round inside a *single* user message, and notes that splitting them there
    silently teaches the model to stop calling tools in parallel. Here the split is
    what the API takes, so the rule cannot be shared -- which is the whole reason
    it is asserted rather than assumed from the single-call case.
    """
    messages = [
        {"role": "user", "content": "both please"},
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "call_a", "name": "get_quote", "input": {"symbol": "A"}},
                {"type": "tool_use", "id": "call_b", "name": "get_quote", "input": {"symbol": "B"}},
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "call_a", "content": "{}"},
                {"type": "tool_result", "tool_use_id": "call_b", "content": "{}"},
            ],
        },
    ]

    built = to_request([], messages, [], model="deepseek-v4-flash")

    tool_messages = [m for m in built["messages"] if m["role"] == "tool"]
    assert len(tool_messages) == 2
    assert [m["tool_call_id"] for m in tool_messages] == ["call_a", "call_b"]
    assistant = [m for m in built["messages"] if m["role"] == "assistant"]
    assert len(assistant) == 1, "the calls belong on one message, before their results"
    assert len(assistant[0]["tool_calls"]) == 2


async def test_tool_call_arguments_are_re_encoded_as_a_string():
    """The wire runs in both directions: what arrives as text has to leave as text."""
    messages = [
        {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "call_a",
                    "name": "get_quote",
                    "input": {"symbols": ["AAPL"]},
                }
            ],
        }
    ]

    built = to_request([], messages, [], model="deepseek-v4-flash")

    arguments = built["messages"][0]["tool_calls"][0]["function"]["arguments"]
    assert isinstance(arguments, str)
    assert json.loads(arguments) == {"symbols": ["AAPL"]}


async def test_nothing_carries_reasoning_content_back():
    """Measured, in both directions, and the reverse of Gemini.

    `chat_tool_result_no_reasoning.json` is a round two whose assistant message
    had its `reasoning_content` stripped, accepted with 200. There is therefore no
    per-round state to keep -- and so nothing a mid-turn model switch can drop,
    which is the defect that cost Unit 6e three runs.
    """
    fixture = recording("chat_tool_result_no_reasoning.json")
    assert fixture["http_status"] == 200
    sent = [m for m in fixture["request"]["messages"] if m["role"] == "assistant"]
    assert sent and "reasoning_content" not in sent[0], "the fixture must be the stripped one"

    built = to_request(
        [],
        [
            {
                "role": "assistant",
                "content": [{"type": "text", "text": "thinking out loud"}],
            }
        ],
        [],
        model="deepseek-v4-flash",
    )

    assert "reasoning_content" not in json.dumps(built)


async def test_a_tool_schema_passes_through_unreduced():
    """This API takes JSON Schema, so unlike Gemini's OpenAPI subset there is
    nothing to strip -- and `additionalProperties`, which a contract test asserts
    survives into `definition()`, means here what it means there."""
    tools = [
        {
            "name": "get_positions",
            "description": "holdings",
            "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        }
    ]

    built = to_request([], [], tools, model="deepseek-v4-flash")

    assert built["tools"][0]["function"]["parameters"]["additionalProperties"] is False
    assert built["tool_choice"] == "auto"


async def test_no_tools_means_no_tool_choice():
    built = to_request([], [], [], model="deepseek-v4-flash")

    assert "tools" not in built
    assert "tool_choice" not in built


# -- malformed arguments are the call's problem, not the turn's -----------------


async def test_unparseable_arguments_call_the_tool_with_none_rather_than_ending_the_turn():
    """A formatting slip one retry fixes must not cost the whole turn.

    The empty args are not accepted as a value anywhere: every tool that needs an
    argument raises `ToolError`, which `run_turn` feeds back as an errored result,
    and only `TOOL_FAILURE_LIMIT` failures in a row end the turn. That is the
    difference between this and "missing treated as zero".
    """
    completion = from_response(
        {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_x",
                                "type": "function",
                                "function": {"name": "get_quote", "arguments": "{not json"},
                            }
                        ],
                    },
                }
            ]
        }
    )

    assert completion.tool_calls[0].name == "get_quote"
    assert completion.tool_calls[0].args == {}


async def test_arguments_that_are_valid_json_but_not_an_object_are_treated_the_same():
    completion = from_response(
        {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "tool_calls": [
                            {
                                "id": "call_x",
                                "type": "function",
                                "function": {"name": "get_quote", "arguments": "[1, 2]"},
                            }
                        ]
                    },
                }
            ]
        }
    )

    assert completion.tool_calls[0].args == {}


# -- pricing --------------------------------------------------------------------


async def test_the_published_cache_price_is_used_rather_than_a_derived_ratio():
    """0.014 against 0.44 is 7/220, a repeating decimal. The published figure goes
    in as itself so the table stays reviewable against a price list."""
    price = PRICING["deepseek-v4-flash"]
    assert price.cache_read_per_mtok == Decimal("0.014")
    assert price.cache_read_price == Decimal("0.014")

    cost = cost_of(Usage(cache_read_input_tokens=1_000_000), "deepseek-v4-flash")

    assert cost == Decimal("0.014")


async def test_a_provider_without_a_published_cache_price_still_uses_the_multiplier():
    """The branch every existing entry takes. Adding the absolute field must be a
    no-op for the five models priced before it existed."""
    price = PRICING["gemini-3.7-flash"]
    assert price.cache_read_per_mtok is None
    assert price.cache_read_price == price.input_per_mtok * price.cache_read_multiplier

    cost = cost_of(Usage(cache_read_input_tokens=1_000_000), "gemini-3.7-flash")

    assert cost == (Decimal("0.75") * Decimal("0.1")).quantize(Decimal("0.000001"))


async def test_peak_prices_are_recorded_because_cost_is_an_upper_bound():
    """Off-peak is exactly half of each. `budget` enforces against the upper bound
    on purpose -- the alternative is a cap that quietly lets more through than it
    says -- and a time-of-day price would also make a replayed run cost a
    different amount than the run it replays."""
    assert PRICING["deepseek-v4-flash"].input_per_mtok == Decimal("0.44")
    assert PRICING["deepseek-v4-pro"].input_per_mtok == Decimal("1.32")
    assert PRICING["deepseek-v4-flash"].output_per_mtok == Decimal("1.32")


# -- the transport --------------------------------------------------------------


def stub(*responses: httpx.Response) -> httpx.AsyncClient:
    """A real httpx client over a scripted transport, so the status-code and body
    handling under test is the code that will run."""
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL(CHAT_URL)
        # The key travels in a header. A URL carrying a credential ends up in logs
        # and shell history, and outlives the process.
        assert "key=" not in str(request.url)
        assert request.headers["authorization"].startswith("Bearer ")
        return queue.pop(0)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def ok(text: str = "hi", model: str = "deepseek-v4-flash") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"finish_reason": "stop", "message": {"content": text}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
        },
    )


async def test_a_recorded_bad_key_is_an_auth_error_read_off_the_type():
    """401 here, 400 for Gemini, so no client can classify on the status line
    alone. And its `code` is `invalid_request_error` -- the same string an unknown
    model's `type` carries -- so `code` is the field not to read."""
    fixture = recording("api_key_invalid.json")
    assert fixture["http_status"] == 401
    error = fixture["response"]["error"]
    assert error["type"] == "authentication_error"
    assert error["code"] == "invalid_request_error", "the collision this test exists for"

    client = DeepSeekClient("bad", client=stub(httpx.Response(401, json=fixture["response"])))

    with pytest.raises(LLMAuthError, match="rejected the credential"):
        await client.complete(system=[], messages=[], tools=[])


async def test_an_unknown_model_is_a_configuration_error_not_a_reason_to_degrade():
    """400 with the valid names in the message. Walking the chain would hide a
    misconfiguration behind a working fallback -- the opposite of Gemini, where a
    documented, listed model really does answer 404."""
    body = {
        "error": {
            "message": "The supported API model names are deepseek-v4-pro or deepseek-v4-flash",
            "type": "invalid_request_error",
            "code": "invalid_request_error",
        }
    }
    client = DeepSeekClient(
        "k",
        models=["deepseek-v4-flash", "deepseek-v4-pro"],
        client=stub(httpx.Response(400, json=body)),
    )

    with pytest.raises(ModelError, match="supported API model names"):
        await client.complete(system=[], messages=[], tools=[])
    assert client.model == "deepseek-v4-flash", "the chain did not move"


async def test_a_rate_limit_degrades_to_the_next_model_and_stays_there():
    client = DeepSeekClient(
        "k",
        models=["deepseek-v4-flash", "deepseek-v4-pro"],
        client=stub(
            httpx.Response(
                429, json={"error": {"message": "slow down"}}, headers={"retry-after": "3"}
            ),
            ok(model="deepseek-v4-pro"),
            ok(model="deepseek-v4-pro"),
        ),
    )

    first = await client.complete(system=[], messages=[], tools=[])
    assert first.model == "deepseek-v4-pro"
    assert client.model == "deepseek-v4-pro"
    # The cause is recorded as itself. A rate limit clears on its own and a
    # configuration error does not, so a reader of the trace must be able to tell
    # which one spent the chain.
    assert client.trace[0]["attempts"][0]["error_type"] == RateLimited.__name__

    await client.complete(system=[], messages=[], tools=[])
    assert client.model == "deepseek-v4-pro", "the degrade is sticky for the whole turn"


async def test_a_spent_chain_names_everything_it_tried():
    client = DeepSeekClient(
        "k",
        models=["deepseek-v4-flash", "deepseek-v4-pro"],
        client=stub(
            httpx.Response(429, json={"error": {"message": "no"}}),
            httpx.Response(429, json={"error": {"message": "no"}}),
        ),
    )

    with pytest.raises(ModelError, match="deepseek-v4-flash, deepseek-v4-pro"):
        await client.complete(system=[], messages=[], tools=[])


async def test_a_server_error_is_retried_once_and_does_not_walk_the_chain():
    """The next model lives behind the same endpoint that just failed, so a 5xx is
    the one failure worth simply repeating."""
    client = DeepSeekClient(
        "k",
        models=["deepseek-v4-flash", "deepseek-v4-pro"],
        client=stub(httpx.Response(500, json={"error": {"message": "oops"}}), ok()),
        timeout=1,
    )

    completion = await client.complete(system=[], messages=[], tools=[])

    assert completion.text == "hi"
    assert client.model == "deepseek-v4-flash"


async def test_a_second_server_error_gives_up():
    client = DeepSeekClient(
        "k",
        client=stub(
            httpx.Response(500, json={"error": {"message": "oops"}}),
            httpx.Response(503, json={"error": {"message": "again"}}),
        ),
    )

    with pytest.raises(ServerError):
        await client.complete(system=[], messages=[], tools=[])


async def test_a_rate_limit_reports_retry_after_rather_than_sleeping_on_it():
    client = DeepSeekClient(
        "k",
        client=stub(
            httpx.Response(429, json={"error": {"message": "wait"}}, headers={"retry-after": "7"})
        ),
    )

    with pytest.raises(ModelError, match="retry after 7s"):
        await client.complete(system=[], messages=[], tools=[])


async def test_an_empty_balance_is_not_reported_as_a_transient_fault():
    client = DeepSeekClient(
        "k",
        client=stub(
            httpx.Response(402, json={"error": {"message": "Insufficient Balance"}}),
            ok(),
        ),
    )

    with pytest.raises(ModelError, match="no balance"):
        await client.complete(system=[], messages=[], tools=[])


# -- the trace ------------------------------------------------------------------


async def test_a_failed_call_is_traced_so_the_worst_runs_are_replayable():
    """A trace appended only on success stores `[]` for exactly the runs most
    worth turning into regression cases."""
    client = DeepSeekClient("k", client=stub(httpx.Response(401, json={"error": {}})))

    with pytest.raises(LLMAuthError):
        await client.complete(system=[], messages=[], tools=[])

    assert len(client.trace) == 1
    assert client.trace[0]["error_type"] == "LLMAuthError"


async def test_a_degrade_hangs_off_the_call_rather_than_becoming_a_round_of_its_own():
    """Recorded as a round, a degrade would replay as a turn that failed where
    production recovered."""
    client = DeepSeekClient(
        "k",
        models=["deepseek-v4-flash", "deepseek-v4-pro"],
        client=stub(httpx.Response(429, json={"error": {"message": "no"}}), ok()),
    )

    await client.complete(system=[], messages=[], tools=[])

    assert len(client.trace) == 1
    assert len(client.trace[0]["attempts"]) == 1


async def test_the_trace_is_the_dialect_replay_already_reads():
    """What makes a bad production run a regression case by copying a column."""
    client = DeepSeekClient("k", client=stub(ok("answer")))

    await client.complete(system=[], messages=[], tools=[])

    turn = RecordedTurn.from_json(client.trace[0])
    assert turn.text == "answer"


# -- construction ---------------------------------------------------------------


async def test_a_missing_key_fails_naming_the_problem_rather_than_at_the_handshake():
    with pytest.raises(ValueError, match="without an API key"):
        DeepSeekClient("")


async def test_an_empty_chain_is_refused():
    with pytest.raises(ValueError, match="empty model chain"):
        DeepSeekClient("k", models=[])


async def test_the_default_chain_is_one_model_because_the_429_is_a_concurrency_limit():
    """Gemini's chain exists for a free tier's daily quota. This provider's rate
    limit is concurrency, this project runs one turn at a time, and the fallback
    would be three times the price -- so degrading into it would be a surprise on
    the bill rather than a recovery."""
    assert DEFAULT_MODELS == ("deepseek-v4-flash",)
    assert set(DEFAULT_MODELS) <= KNOWN_MODELS

    client = DeepSeekClient("k")

    assert client.fallbacks == ()


async def test_model_params_names_the_wire_shape():
    """`agent_run.model` already names the vendor; what is worth reading back is
    which request shape produced the answer."""
    client = DeepSeekClient("k", models=["deepseek-v4-flash", "deepseek-v4-pro"])

    assert client.model_params["api"] == "chat_completions"
    assert client.model_params["model_chain"] == ["deepseek-v4-flash", "deepseek-v4-pro"]
