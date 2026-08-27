"""The Ollama client, against recordings a local server really produced.

Every response body below comes from `fixtures/providers/ollama/`, written by
`scripts/capture_ollama_fixture.py` on a machine with the models pulled. Nothing here
reaches a socket, which is what lets a provider that needs a GPU have unit tests at
all -- and the recordings are the reason the tests can be about this API's actual
shape rather than about the shape the client was written to expect.

Three of those shapes are this API's own and none of them is what an OpenAI-compatible
endpoint does: `arguments` arrives as an object rather than a JSON string, a round that
asked for tools reports `done_reason: "stop"` like any other, and a tool result goes
back identified by name because there is no `tool_call_id` field to put an id in.

The file's centre of gravity is the truncation guard. Ollama cuts a prompt longer than
`num_ctx` and returns 200 with nothing to say about it, so the only evidence is that
`prompt_eval_count` stopped at the ceiling -- and the recording carries a canary that
proves what was lost was the *front* of the prompt.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.agent.budget import PRICING, Usage, cost_of
from app.agent.compaction import DEFAULT_COMPACT_THRESHOLD, threshold_for
from app.agent.llm.base import ModelError, ModelUnavailable
from app.agent.llm.gemini import GeminiClient
from app.agent.llm.ollama import (
    DEFAULT_MODELS,
    DEFAULT_NUM_CTX,
    KNOWN_MODELS,
    MAX_OUTPUT_TOKENS,
    OllamaClient,
    TruncatedPrompt,
    from_response,
    to_request,
)

# No module-level asyncio mark: `asyncio_mode = "auto"` runs the async tests, and most
# of this file is synchronous because the translation and the decoding are pure.
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "providers" / "ollama"


def recording(name: str) -> dict[str, Any]:
    """One captured exchange: the header, the request sent, the response verbatim."""
    body = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    assert "_fixture" in body, "not a fixture file"
    return body


def transport(*responses: tuple[int, dict[str, Any]]) -> httpx.AsyncClient:
    """An httpx client answering with the given bodies, in order."""
    queue = list(responses)
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        status, body = queue.pop(0) if queue else (200, {})
        return httpx.Response(status, json=body)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client.sent = sent  # type: ignore[attr-defined]
    return client


# -- what the recordings settle ------------------------------------------------


def test_arguments_arrive_as_an_object_and_not_as_a_json_string():
    """The one difference from every OpenAI-shaped API, and it is recorded.

    A decoder written from the other two clients would call `json.loads` on a dict and
    fail on every tool call this provider makes.
    """
    raw = recording("chat_tool_call")["response"]
    assert isinstance(raw["message"]["tool_calls"][0]["function"]["arguments"], dict)

    completion = from_response(raw)
    assert [call.name for call in completion.tool_calls] == ["get_quotes"]
    assert completion.tool_calls[0].args == {"symbols": ["BTCUSDT"]}


def test_a_round_that_asked_for_tools_still_says_stop():
    """There is no tool-call stop reason here, so nothing may branch on one.

    `wants_tools` has to read the calls. A client that switched on the reason would
    treat every tool round as a finished answer and publish an empty one.
    """
    completion = from_response(recording("chat_tool_call")["response"])
    assert recording("chat_tool_call")["response"]["done_reason"] == "stop"
    assert completion.stop_reason == "end_turn"
    assert completion.wants_tools
    assert not completion.truncated


def test_two_calls_in_one_round_keep_their_order():
    """Order is the only thing tying a result to its call: results go back positionally."""
    completion = from_response(recording("chat_parallel_tool_calls")["response"])
    assert [call.name for call in completion.tool_calls] == ["get_quotes", "get_alert_status"]
    assert len({call.id for call in completion.tool_calls}) == 2


def test_usage_comes_from_this_apis_own_two_fields():
    raw = recording("chat_tool_result")["response"]
    completion = from_response(raw)
    assert completion.usage.input_tokens == raw["prompt_eval_count"]
    assert completion.usage.output_tokens == raw["eval_count"]
    # No cache fields exist in this API, so they are zero because there is nothing to
    # count rather than because the decoder forgot to look.
    assert completion.usage.cache_read_input_tokens == 0
    assert completion.usage.cache_creation_input_tokens == 0


def test_thinking_never_becomes_the_answer():
    """qwen3 reasons in a field beside the answer, and the reasoning quotes the price.

    Concatenating them would hand `numeric_verify` figures the answer never claimed,
    and the recording is what makes that concrete: the thinking block contains the same
    number the answer does, with none of the citation that makes it checkable.
    """
    raw = recording("chat_thinking")["response"]
    thinking = raw["message"]["thinking"]
    assert "78606" in thinking.replace(",", ""), "the recording no longer shows the risk"

    completion = from_response(raw)
    assert completion.text == raw["message"]["content"]
    assert thinking[:40] not in completion.text


def test_the_output_ceiling_is_a_hard_stop_and_reads_as_truncated():
    """`num_predict` is honoured exactly, and the reason it reports is the one that
    makes `Completion.truncated` true.

    That mapping is load-bearing twice. It stops a fragment being published as a
    finished answer -- the defect `Completion.truncated` was added for -- and the
    same ceiling is what `context_budget` subtracts before deciding when to compact.
    A server that ignored `num_predict` would let a long answer shift the context past
    the subtraction, so this recording is what says the subtraction means anything.
    """
    document = recording("chat_output_ceiling")
    raw = document["response"]
    assert raw["eval_count"] == document["request"]["options"]["num_predict"]
    assert raw["done_reason"] == "length"

    completion = from_response(raw, num_ctx=document["request"]["options"]["num_ctx"])
    assert completion.stop_reason == "max_tokens"
    assert completion.truncated


# -- the truncation guard ------------------------------------------------------


def test_a_prompt_that_reached_the_ceiling_is_refused():
    """The failure this client exists for, and the recording is a silent one.

    HTTP 200, `done_reason: "stop"`, an answer -- and the canary placed at the very
    start of the prompt is gone from it, because what Ollama dropped was the front:
    the system prompt and the tool contract. `prompt_eval_count` stopping exactly at
    `num_ctx` is the only evidence in the response that anything happened.
    """
    document = recording("chat_truncated")
    raw = document["response"]
    num_ctx = document["request"]["options"]["num_ctx"]

    assert raw["prompt_eval_count"] == num_ctx
    assert raw["done_reason"] == "stop"
    assert "CANARY" not in raw["message"]["content"], "the recording no longer truncates"

    with pytest.raises(TruncatedPrompt) as refused:
        from_response(raw, num_ctx=num_ctx)
    # The message names the variable, because the fix is either compaction or that.
    assert "OLLAMA_NUM_CTX" in str(refused.value)


def test_a_prompt_under_the_ceiling_is_not_refused():
    """The guard is a comparison, not a suspicion: room to spare and it stays quiet."""
    raw = dict(recording("chat_truncated")["response"])
    raw["prompt_eval_count"] = 4000
    assert from_response(raw, num_ctx=4096).stop_reason == "end_turn"


def test_a_context_that_shifted_while_answering_is_refused_too():
    """The second silent cut, which the first guard cannot see.

    The window holds the prompt *and* the generation, so a prompt that fitted can
    still push the front out while the answer is being written. Measured on this box:
    `num_ctx` 4,096, a 3,638-token prompt, a 1,537-token answer, `done_reason: "stop"`
    -- a sum of 5,175 and nothing anywhere saying the model lost its instructions
    half way through writing.
    """
    raw = dict(recording("chat_truncated")["response"])
    raw["prompt_eval_count"] = 3638
    raw["eval_count"] = 1537

    with pytest.raises(TruncatedPrompt, match="shifted"):
        from_response(raw, num_ctx=4096)

    # And the same prompt with a short answer is fine, which is what makes this about
    # the sum rather than about the prompt.
    raw["eval_count"] = 100
    assert from_response(raw, num_ctx=4096).stop_reason == "end_turn"


def test_compaction_happens_before_the_guard_can_fire():
    """The relationship that keeps both compaction layers reachable on this provider.

    The guard refuses at `num_ctx` real tokens; the loop compacts at
    `threshold_for(client)` estimated ones. If the second were the larger, a growing
    context would hit the refusal first and neither layer would ever run -- which is
    Unit 47's "a layer nothing can reach", arriving through a constant in another
    file. The assertion is the inequality, in the units the loop actually compares in.

    It also has to leave room for the answer: the window is shared, so the budget
    subtracts the output ceiling before converting.
    """
    client = OllamaClient("http://localhost:11434")
    guard_fires_at = DEFAULT_NUM_CTX * 10 // 6  # the same conversion, in estimate units
    budget = client.context_budget
    assert budget is not None
    assert budget < guard_fires_at, (
        f"compaction would start at {budget} estimated tokens and the truncation "
        f"guard fires at about {guard_fires_at}, so the turn dies before it compacts"
    )
    assert threshold_for(client) == budget
    # Room for a full-length answer inside the window, or the shift guard fires on a
    # prompt the compaction threshold called acceptable.
    assert budget * 6 // 10 + MAX_OUTPUT_TOKENS <= DEFAULT_NUM_CTX


def test_a_client_that_declares_no_ceiling_keeps_the_default():
    """A Protocol default is not inherited by the classes that satisfy it.

    None of the clients subclasses `LLMClient`, so `context_budget`'s default body
    reaches none of them, and a test double with three members has no such attribute
    at all. Reading it straight off the client killed a turn mid-flight in a contract
    test, ten seconds from the seam that caused it. "No ceiling of its own" is a real
    answer here, and it is the same one the hosted clients give.
    """

    class Minimal:
        model = "whatever"
        fallbacks = ()

    assert threshold_for(Minimal()) == DEFAULT_COMPACT_THRESHOLD  # type: ignore[arg-type]


def test_a_hosted_client_keeps_the_default_threshold():
    """`context_budget` is None for a provider that owns its own window, and `min`
    then leaves the default alone -- so adding this seam changed nothing for the two
    clients that were already there."""
    assert threshold_for(GeminiClient("k", models=("gemini-3.5-flash",))) == (
        DEFAULT_COMPACT_THRESHOLD
    )


def test_the_guard_is_a_model_error_and_therefore_ends_the_turn():
    """Not `ModelUnavailable`, which would walk the chain to a smaller context.

    Every model in the chain has the same window or less, so degrading sends the same
    oversized prompt to something that truncates it sooner.
    """
    assert issubclass(TruncatedPrompt, ModelError)
    assert not issubclass(TruncatedPrompt, ModelUnavailable)


# -- the request shape ---------------------------------------------------------


def test_num_ctx_is_sent_on_every_request():
    """Never left to the server's default, which is 8,192 on this machine.

    That default is a quarter of what `DEFAULT_COMPACT_THRESHOLD` lets a prompt be, so
    an unset `num_ctx` is how a prompt this build considers in-budget still loses its
    system prompt.
    """
    body = to_request([], [{"role": "user", "content": "hi"}], [], model="qwen2.5:7b")
    assert body["options"]["num_ctx"] == DEFAULT_NUM_CTX
    assert body["stream"] is False
    assert "keep_alive" in body


def test_system_blocks_flatten_and_the_cache_marker_disappears():
    body = to_request(
        [
            {"type": "text", "text": "rules"},
            {"type": "text", "text": "skills", "cache_control": {"type": "ephemeral"}},
        ],
        [],
        [],
        model="qwen2.5:7b",
    )
    assert body["messages"][0] == {"role": "system", "content": "rules\n\nskills"}
    assert "cache_control" not in json.dumps(body)


def test_a_tool_result_goes_back_by_name_because_there_is_no_id_field():
    """The name comes from the `tool_use` block that produced the id.

    Sending the id in a `tool_name` field would look right and be wrong: the model
    matches on the name it asked with.
    """
    body = to_request(
        [],
        [
            {"role": "user", "content": "what is BTC at?"},
            {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": "call_a", "name": "get_quotes", "input": {"s": 1}}
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "call_a", "content": "{\"price\": 1}"}
                ],
            },
        ],
        [],
        model="qwen2.5:7b",
    )
    assistant, result = body["messages"][1], body["messages"][2]
    assert assistant["tool_calls"][0]["function"]["arguments"] == {"s": 1}
    assert result == {"role": "tool", "tool_name": "get_quotes", "content": '{"price": 1}'}


def test_results_keep_call_order_because_the_correspondence_is_positional():
    body = to_request(
        [],
        [
            {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": "a", "name": "get_quotes", "input": {}},
                    {"type": "tool_use", "id": "b", "name": "get_alert_status", "input": {}},
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "a", "content": "1"},
                    {"type": "tool_result", "tool_use_id": "b", "content": "2"},
                ],
            },
        ],
        [],
        model="qwen2.5:7b",
    )
    assert [m.get("tool_name") for m in body["messages"] if m["role"] == "tool"] == [
        "get_quotes",
        "get_alert_status",
    ]


def test_a_cleared_result_survives_the_translation_untouched():
    """Layer 1's stub is the content string of a tool result, so it passes through.

    If it did not, a compacted context would arrive at this provider as an empty
    result -- which is the missing-versus-zero collapse the stub exists to prevent.
    """
    stub = '{"cleared": true, "result_ref": "t1", "tool": "get_quotes"}'
    body = to_request(
        [],
        [
            {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": "a", "name": "get_quotes", "input": {}}],
            },
            {
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": "a", "content": stub}],
            },
        ],
        [],
        model="qwen2.5:7b",
    )
    assert body["messages"][-1]["content"] == stub


def test_loaded_history_passes_through_as_plain_messages():
    """Prior turns arrive as `{"role", "content": str}` from `history_for`."""
    body = to_request(
        [],
        [
            {"role": "user", "content": "first question"},
            {"role": "assistant", "content": "first answer"},
            {"role": "user", "content": "second question"},
        ],
        [],
        model="qwen2.5:7b",
    )
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]


def test_tool_schemas_pass_through_as_json_schema():
    body = to_request(
        [],
        [],
        [
            {
                "name": "get_positions",
                "description": "holdings",
                "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
            }
        ],
        model="qwen2.5:7b",
    )
    schema = body["tools"][0]["function"]["parameters"]
    assert schema["additionalProperties"] is False


# -- failures ------------------------------------------------------------------


def test_an_unknown_done_reason_is_refused_rather_than_read_as_an_answer():
    raw = dict(recording("chat_tool_result")["response"])
    raw["done_reason"] = "something_new"
    with pytest.raises(ModelError, match="something_new"):
        from_response(raw)


async def test_a_model_that_will_not_fit_degrades_to_the_next_one():
    """On an 8GB card one model is resident at a time, so this is the routine failure.

    `ModelUnavailable` rather than a hard error, because the answer to "this one does
    not fit" is a smaller one -- which is what makes the default chain a chain rather
    than a list.
    """
    client = OllamaClient(
        "http://localhost:11434",
        models=("qwen3:14b", "qwen2.5:7b"),
        client=transport(
            (500, {"error": "model failed to load, this may be due to resource limitations"}),
            (200, recording("chat_tool_result")["response"]),
        ),
    )
    completion = await client.complete(system=[], messages=[], tools=[])

    assert completion.text
    assert client.model == "qwen2.5:7b"
    assert client.fallbacks == ()
    assert client.trace[0]["attempts"][0]["error_type"] == "ModelUnavailable"


async def test_a_model_that_is_not_pulled_names_the_fix():
    client = OllamaClient(
        "http://localhost:11434",
        models=("qwen3:14b",),
        client=transport((404, {"error": "model 'qwen3:14b' not found"})),
    )
    with pytest.raises(ModelUnavailable, match="ollama pull"):
        await client.complete(system=[], messages=[], tools=[])


async def test_a_server_error_is_retried_once_and_the_retry_answers():
    client = OllamaClient(
        "http://localhost:11434",
        models=("qwen2.5:7b",),
        client=transport(
            (503, {"error": "something transient"}),
            (200, recording("chat_tool_result")["response"]),
        ),
    )
    completion = await client.complete(system=[], messages=[], tools=[])
    assert completion.text


async def test_an_unreachable_server_names_the_setting():
    """The overwhelmingly likely cause is that nothing is listening, or that a
    container reached for `localhost` while the server is on the host."""

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = OllamaClient(
        "http://localhost:11434",
        models=("qwen2.5:7b",),
        client=httpx.AsyncClient(transport=httpx.MockTransport(refuse)),
    )
    with pytest.raises(ModelError, match="OLLAMA_BASE_URL"):
        await client.complete(system=[], messages=[], tools=[])


def test_the_constructor_refuses_an_empty_address():
    """Naming the variable, rather than failing at a socket several layers down."""
    with pytest.raises(ValueError, match="base URL"):
        OllamaClient("")
    with pytest.raises(ValueError, match="model chain"):
        OllamaClient("http://localhost:11434", models=())


# -- the tables ----------------------------------------------------------------


def test_the_default_chain_leaves_out_the_model_that_does_not_fit():
    """9.3GB against an 8GB card. It stays known, so a bigger machine can name it."""
    assert "qwen3:14b" in KNOWN_MODELS
    assert "qwen3:14b" not in DEFAULT_MODELS
    assert set(DEFAULT_MODELS) <= KNOWN_MODELS


def test_a_local_model_costs_nothing_and_the_budget_says_so():
    """Zero is the honest list price of a model you already own -- and the consequence
    is that `max_cost_usd` cannot bind for this provider, which `budget.py` states."""
    for model in KNOWN_MODELS:
        assert model in PRICING
        assert cost_of(Usage(input_tokens=1_000_000, output_tokens=1_000_000), model) == 0


def test_model_params_record_the_context_window():
    """The one parameter that decides whether the model saw the whole prompt.

    A stored run without it leaves the most important question about it
    unanswerable -- the other two clients have no equivalent because they have no
    setting that can silently drop half a prompt.
    """
    client = OllamaClient("http://localhost:11434", num_ctx=4096)
    assert client.model_params["num_ctx"] == 4096
    assert client.model_params["api"] == "ollama_chat"
