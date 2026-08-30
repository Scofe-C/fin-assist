"""`LLMClient` over a local Ollama, for the Qwen models on this machine.

The third provider, and the first that is not a service. Everything about it that
differs from Gemini and DeepSeek follows from one fact: the model runs on the same
box as the process calling it, so there is no credential, no list price, no
network, and no vendor. What there *is* instead is a card with a fixed amount of
memory, which is a constraint the other two never had.

## The failure this client exists to prevent

Ollama truncates a prompt longer than `num_ctx` and says nothing about it. The
recording is `fixtures/providers/ollama/chat_truncated.json`: HTTP 200,
`done_reason: "stop"`, `prompt_eval_count` stopped exactly at the ceiling, the
canary placed at the very start of the prompt gone, and an answer written from
whatever survived. No error field, no flag, nothing in the response that says the
system prompt was cut off.

That is the shape ARCHITECTURE section 6 already names in another place -- a model
will hallucinate the rest of a truncated JSON document -- arriving through the
prompt instead of through a tool result, and it is worse here because the part
that gets dropped is the front: the system prompt, the tool contract, the rules
about where numbers come from.

So two things, together:

* `num_ctx` is sent on **every** request rather than left to the server's default.
  The default on this machine is 8192 -- measured, not read -- which is a quarter
  of what `DEFAULT_COMPACT_THRESHOLD` allows a prompt to be.
* a response whose `prompt_eval_count` reached `num_ctx` is **refused**, with
  `TruncatedPrompt`. The provider's own count is exact where our estimate is not,
  so the check is a comparison of two numbers rather than a guess about
  tokenization. It is a `ModelError` and therefore ends the turn: no fallback
  helps, because a smaller model has a smaller context, and retrying sends the
  same oversized prompt again.

The check has one known blind spot, stated because it is invisible otherwise: if a
future Ollama reports only the *newly evaluated* tokens when it reuses a cached
prefix, `prompt_eval_count` would come back below the ceiling on a truncated
prompt. That direction is a missed detection rather than a false alarm, and the
recording is what a reader should re-take if the field's meaning changes.

## Everything else this provider does differently

**No credential.** `Provider.key_field` is None for this one, and `build_client`
branches on it rather than passing an empty string into `require_secret` -- which
exists to fail loudly and would.

**No price.** `budget.PRICING` carries zero for these models, which is the honest
list price of a model you already own, and the consequence is stated there: for
this provider `max_cost_usd` stops being a limit and the other four carry the
whole budget.

**Arguments arrive as an object.** Every OpenAI-shaped API sends `arguments` as a
JSON string; this one sends the parsed object, so there is no decode step and no
malformed-JSON branch. Recorded in `chat_tool_call.json` rather than assumed.

**`done_reason` is `"stop"` even on a round that asked for tools.** There is no
`tool_calls` stop reason to switch on, which is why `wants_tools` reads the calls
and not the reason.

**qwen3 answers with a `thinking` field beside `content`.** It never becomes
`Completion.text`: the reasoning in the recording quotes the price, and prose that
quotes a figure the answer never claimed is prose `numeric_verify` would go
looking for in a transcript.

**A model that will not fit answers 500.** On an 8GB card exactly one of these is
resident at a time, so asking for a second one while the first is loaded is a
`model failed to load` -- mapped to `ModelUnavailable` so the chain degrades to a
smaller model instead of ending the turn.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

import httpx

from app.agent.budget import Usage
from app.agent.llm.base import (
    Completion,
    ModelError,
    ModelUnavailable,
    ServerError,
    ToolCall,
)
from app.logging_setup import get_logger

log = get_logger(__name__)

CHAT_PATH = "/api/chat"

# What this box has, and what each is for.
#
# A curated set for the reason `factory` gives about the other two: a prefix test
# passes a typo, every model has to appear in `budget.PRICING` anyway, and the set
# is the one place that says which provider a model belongs to.
KNOWN_MODELS = frozenset({"qwen2.5:7b", "qwen3:8b", "qwen3:14b", "qwen3.5:4b"})

# The default chain, and `qwen3:14b` is deliberately absent from it.
#
# Measured rather than reasoned: the 14B is 9.3GB against an 8GB card, so it does
# not fit in VRAM and Ollama either refuses it (the `model_unavailable` recording)
# or runs it partly on the CPU at a speed no turn budget tolerates. It stays in
# `KNOWN_MODELS` because a machine with a larger card can name it in
# `LLM_MODEL`; it is not a default anywhere.
#
# `qwen2.5:7b` leads because it answers without a reasoning pass -- 4.7GB, and the
# warm round in the recording is about a second. `qwen3:8b` follows: it fits too,
# it thinks before answering, and it is the better reasoner of the two. The order
# is a latency judgement in the same direction `TRIGGER_PROVIDERS` makes for chat.
DEFAULT_MODELS = ("qwen2.5:7b", "qwen3:8b")

# The context window every request asks for, and it is a ceiling this client
# enforces rather than a hint.
#
# **16,384 because that is the largest window that keeps the model entirely in
# VRAM on an 8GB card.** The models declare 32,768 (`/api/show` reports
# `qwen2.context_length: 32768`) and it works, but the KV cache is the cost and it
# is not small. Measured on this box with `qwen2.5:7b`, reading `size_vram` off
# `/api/ps`:
#
#     num_ctx    resident   in VRAM
#      4,096       4.9GB      100%
#      8,192       5.3GB      100%
#     16,384       6.3GB      100%
#     32,768       8.7GB       76%   -- 2.1GB of layers on the CPU
#
# The cold load is about five seconds at every one of those; what the spill costs
# is generation speed for the rest of the session, which is the part a turn budget
# actually feels.
#
# Leaving it unset is not an option: the server's own default here is 8,192, which
# is below what `DEFAULT_COMPACT_THRESHOLD` permits a prompt to be, so a compacted,
# in-budget prompt would still lose its system prompt -- silently.
#
# What 16,384 does not cover is a prompt at the very top of the compact budget.
# `estimate_tokens` counts bytes over four and over-counts this tokenizer by
# roughly 1.7x (42,700 characters estimated at 10,675 tokens really evaluated as
# 6,327), so a prompt at the 30,000 threshold is around 17,600 real tokens -- just
# past this window. That case is a **loud refusal** rather than a silent
# truncation, which is the whole point of the guard, and the two ways out are
# `OLLAMA_NUM_CTX=32768` at the cost of the spill above, or a lower compact
# threshold for this provider.
DEFAULT_NUM_CTX = 16_384

# How many real tokens one `estimate_tokens` unit is worth, as a fraction written in
# tenths so the arithmetic stays integer.
#
# `estimate_tokens` counts UTF-8 bytes over four across the whole assembled prompt,
# JSON punctuation included, and this tokenizer is more efficient than that: 42,700
# characters estimated at 10,675 came back as 6,327 evaluated, a ratio of 0.593.
# Rounded **up** to 0.6, because the direction that is safe is over-estimating how
# many real tokens an estimate stands for -- that compacts earlier rather than later,
# and later is a refused turn.
#
# Not a general truth about tokenizers. It is a measurement of these models on this
# text, and it exists only to convert one ceiling into the units the loop compares in.
_REAL_PER_ESTIMATE_TENTHS = 6

# Output ceiling, mirroring the other two clients' `MAX_OUTPUT_TOKENS`. `-1` is
# Ollama's "until the model stops", which is exactly the unbounded generation the
# other providers' ceilings exist to prevent.
MAX_OUTPUT_TOKENS = 4_096

# How long the model stays resident after a round.
#
# The cold load is the largest fixed cost this provider has, and it varies by more
# than one number can carry: about 4.5-5.6s when the weights are in the operating
# system's file cache, and 12.6s (8B) to 33.5s (7B) on the first load after a boot,
# when they come off the disk. Against chat's 45,000ms that is the difference
# between a turn and a `budget_exceeded` -- measured, in both directions, on run
# 11987.
#
# Half an hour keeps a working session warm. The server's own default is five
# minutes, which expires between one question and the next and makes every second
# question pay the load again.
KEEP_ALIVE = "30m"

REQUEST_TIMEOUT_SECONDS = 600
RETRY_DELAY_SECONDS = 1


class TruncatedPrompt(ModelError):
    """The prompt was longer than the context window and the server cut it.

    Its own class because it is the one failure here that must never be retried
    and must never be routed around: the next model in the chain has the same
    window or a smaller one, and the same prompt truncates again. A subclass of
    `ModelError` so `run_turn` ends the turn with the reason rather than
    publishing an answer written from half a prompt.
    """


def to_request(
    system: Sequence[Mapping[str, Any]],
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
    *,
    model: str,
    num_ctx: int = DEFAULT_NUM_CTX,
) -> dict[str, Any]:
    """One request body, from the shapes `build_context` and `core` produce."""
    body: dict[str, Any] = {
        "model": model,
        "messages": [*_system_messages(system), *_messages(messages)],
        # Prose is never streamed to the client: `numeric_verify` runs on a
        # complete answer, so there is nothing to do with a partial one.
        "stream": False,
        "keep_alive": KEEP_ALIVE,
        "options": {"num_ctx": num_ctx, "num_predict": MAX_OUTPUT_TOKENS},
    }
    if tools:
        body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    # JSON Schema straight through, like DeepSeek and unlike
                    # Gemini's OpenAPI subset: the recording shows
                    # `additionalProperties` surviving, so a tool's schema means
                    # here what it means in `definition()`.
                    "parameters": dict(tool.get("input_schema") or {}),
                },
            }
            for tool in tools
        ]
    return body


def _system_messages(system: Sequence[Mapping[str, Any]]) -> Iterator[dict[str, Any]]:
    """The system blocks, flattened into the one message this API takes.

    `cache_control` disappears here and nothing is lost by it: it marks an
    Anthropic breakpoint, and a local model has no prefix cache to mark. What the
    layout still buys is the thing it was arranged for -- Ollama reuses a KV prefix
    across rounds of one conversation, and the stable-first ordering is what makes
    that reuse possible.
    """
    text = "\n\n".join(str(b.get("text", "")) for b in system if b.get("text"))
    if text:
        yield {"role": "system", "content": text}


def _messages(messages: Sequence[Mapping[str, Any]]) -> Iterator[dict[str, Any]]:
    """Our message list, in this API's shape.

    Three translations, and the third is the one with a recording behind it:

    * a plain user string passes through
    * an assistant turn's `tool_use` blocks become `tool_calls`, with `arguments`
      as an **object** -- this API's own shape, and the one place it differs from
      every OpenAI-compatible endpoint
    * `tool_result` blocks fan out to one `role: tool` message each, carrying
      `tool_name` rather than a call id. This API has no `tool_call_id` field, so
      the correspondence between a call and its result is **positional**: the
      results must be emitted in the order the calls were made, which
      `chat_parallel_fan_out.json` records being accepted.

    The name is resolved from the `tool_use` block that produced the id, kept from
    the assistant message immediately above. Sending the id in its place would
    look right and be wrong -- the model matches on the name it asked with.
    """
    names: dict[str, str] = {}
    for message in messages:
        content = message.get("content")
        role = message.get("role")

        if role == "user" and isinstance(content, str):
            yield {"role": "user", "content": content}
            continue
        if role == "assistant" and isinstance(content, str):
            # Loaded history: an earlier turn's answer, stored as plain text.
            if content:
                yield {"role": "assistant", "content": content}
            continue
        if not isinstance(content, list):
            continue

        if role == "assistant":
            names.update(_names_in(content))
            yield from _assistant(content)
            continue

        for block in content:
            if isinstance(block, Mapping) and block.get("type") == "tool_result":
                identifier = str(block.get("tool_use_id"))
                yield {
                    "role": "tool",
                    "tool_name": names.get(identifier, ""),
                    # A layer-1 stub travels as the content string like any other
                    # result, so clearing survives this translation untouched.
                    "content": str(block.get("content", "")),
                }


def _names_in(content: Sequence[Any]) -> dict[str, str]:
    return {
        str(block.get("id")): str(block.get("name"))
        for block in content
        if isinstance(block, Mapping) and block.get("type") == "tool_use"
    }


def _assistant(content: Sequence[Any]) -> Iterator[dict[str, Any]]:
    """One assistant message, text and tool calls together."""
    text = "".join(
        str(b.get("text", ""))
        for b in content
        if isinstance(b, Mapping) and b.get("type") == "text"
    )
    calls = [
        {
            "function": {
                "name": str(b.get("name")),
                "arguments": dict(b.get("input") or {}),
            }
        }
        for b in content
        if isinstance(b, Mapping) and b.get("type") == "tool_use"
    ]
    if not text and not calls:
        return
    out: dict[str, Any] = {"role": "assistant", "content": text}
    if calls:
        out["tool_calls"] = calls
    yield out


def from_response(raw: Mapping[str, Any], *, num_ctx: int = DEFAULT_NUM_CTX) -> Completion:
    """One response, as a `Completion`, or a refusal if the prompt was cut.

    The truncation check is first and is not a heuristic: `prompt_eval_count` is
    the server's own count of the tokens it evaluated, and reaching `num_ctx`
    exactly means it stopped there. See the module docstring for why this is a
    refusal rather than a flag on the completion -- unlike `Completion.truncated`,
    which is about the *output* ceiling and leaves a fragment worth keeping, a
    truncated prompt leaves an answer written without the instructions.
    """
    evaluated = _int(raw.get("prompt_eval_count"))
    generated = _int(raw.get("eval_count"))
    if evaluated >= num_ctx:
        raise TruncatedPrompt(
            f"ollama evaluated {evaluated} prompt tokens against a num_ctx of "
            f"{num_ctx}, so the front of the prompt -- the system prompt and the "
            "tool contract -- was silently dropped. Compact the context or raise "
            "OLLAMA_NUM_CTX"
        )
    if evaluated + generated > num_ctx:
        # The second silent cut, and the first guard cannot see it: the window holds
        # the prompt *and* the generation, so a prompt that fitted can still push the
        # front out while the answer is being written. Measured at `num_ctx` 4,096
        # with a 3,638-token prompt and a 1,537-token answer -- a sum of 5,175, and
        # `done_reason: "stop"` as though nothing had happened.
        raise TruncatedPrompt(
            f"ollama evaluated {evaluated} prompt tokens and generated {generated} "
            f"against a num_ctx of {num_ctx}, so the context shifted while the answer "
            "was being written and the model lost the front of the prompt part way "
            "through. Compact the context, lower the output ceiling, or raise "
            "OLLAMA_NUM_CTX"
        )

    message = raw.get("message")
    if not isinstance(message, Mapping):
        raise ModelError("ollama returned no message")

    return Completion(
        # `thinking` is deliberately not read. See the module docstring.
        text=str(message.get("content") or ""),
        stop_reason=_stop_reason(str(raw.get("done_reason") or "")),
        usage=_usage(raw),
        model=str(raw.get("model", "")),
        tool_calls=tuple(_tool_calls(message)),
        raw=raw,
    )


def _tool_calls(message: Mapping[str, Any]) -> Iterator[ToolCall]:
    """The calls the model asked for.

    `arguments` is already an object here, so there is no parse and no
    malformed-JSON branch -- the difference from `deepseek._tool_calls` is the
    whole of it, and it is recorded rather than assumed.

    An id is synthesized when the response carries none. Every id in the
    recordings is present, but the field is not in this API's documented shape and
    the loop cannot work without one: `refs_from`, `context_retrieve` and layer 1's
    stubs all key on it. A positional id is correct for the round it is in, which
    is the only scope any of those readers use.
    """
    for index, call in enumerate(message.get("tool_calls") or []):
        if not isinstance(call, Mapping):
            continue
        function = call.get("function")
        if not isinstance(function, Mapping):
            continue
        arguments = function.get("arguments")
        yield ToolCall(
            id=str(call.get("id") or f"call_{index}"),
            name=str(function.get("name") or ""),
            args=dict(arguments) if isinstance(arguments, Mapping) else {},
        )


# Ollama's vocabulary, onto the one the loop reads.
#
# `"stop"` covers both a finished answer and a round that asked for tools -- this
# API has no separate reason for the second, which `chat_tool_call.json` records.
# `"length"` is the output ceiling and is what `Completion.truncated` reads.
# `"load"` and `"unload"` are lifecycle replies to an empty request and never
# arrive on a round with messages in it; they are here so an unexpected one is
# named rather than read as a completed answer.
_DONE_TO_STOP_REASON = {
    "stop": "end_turn",
    "length": "max_tokens",
    "load": "end_turn",
    "unload": "end_turn",
}


def _stop_reason(done_reason: str) -> str:
    try:
        return _DONE_TO_STOP_REASON[done_reason]
    except KeyError:
        # No default, for the reason `deepseek._stop_reason` gives: a reason this
        # code has never seen is a turn nobody has reasoned about, and calling it a
        # completed answer is how a partial response gets published as a whole one.
        raise ModelError(f"ollama returned an unknown done_reason {done_reason!r}") from None


def _usage(raw: Mapping[str, Any]) -> Usage:
    """Token counts, under this API's names.

    `prompt_eval_count` and `eval_count`, and there is no third field: a local
    model has no billed cache, so `cache_read_input_tokens` is zero because there
    is nothing to count rather than because it was not looked for. `Budget` prices
    all of it at zero anyway -- see `budget.PRICING`.
    """
    return Usage(
        input_tokens=_int(raw.get("prompt_eval_count")),
        output_tokens=_int(raw.get("eval_count")),
    )


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


class OllamaClient:
    """`LLMClient` over a local Ollama server.

    Stateless between rounds like `DeepSeekClient`: there is no opaque per-round
    blob to carry, so a mid-turn model switch drops nothing.
    """

    def __init__(
        self,
        base_url: str,
        *,
        models: Sequence[str] = DEFAULT_MODELS,
        num_ctx: int = DEFAULT_NUM_CTX,
        client: httpx.AsyncClient | None = None,
        timeout: int = REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        # A base URL where the others take a key: same constructor-time refusal,
        # naming the variable rather than failing at a socket several layers down.
        if not base_url:
            raise ValueError("ollama: refusing to start without a base URL")
        if not models:
            raise ValueError("ollama: refusing to start with an empty model chain")
        self._base_url = base_url.rstrip("/")
        self._models = tuple(models)
        self._num_ctx = num_ctx
        self._index = 0
        self._client = client
        self._timeout = timeout
        self._trace: list[dict[str, Any]] = []
        self._attempts: list[dict[str, Any]] = []

    @property
    def model(self) -> str:
        return self._models[min(self._index, len(self._models) - 1)]

    @property
    def fallbacks(self) -> tuple[str, ...]:
        return self._models[self._index + 1 :]

    @property
    def trace(self) -> list[dict[str, Any]]:
        return list(self._trace)

    @property
    def context_budget(self) -> int | None:
        """When the loop should compact, in `estimate_tokens` units -- which is not
        the same as the largest prompt this client will accept.

        Two subtractions and one conversion, and every one of them is load-bearing.

        The window holds the prompt **and** the generation -- measured: with
        `num_ctx` 4,096 a 3,638-token prompt and a 1,537-token answer came back
        `done_reason: "stop"` and a sum of 5,175, which means the context shifted
        mid-answer and the model lost the front of the prompt while writing. So the
        room a prompt may occupy is `num_ctx - MAX_OUTPUT_TOKENS`, not `num_ctx`.

        Then into estimate units, because that is what `count_tokens` gives the loop.

        Without this the provider would compact **never**: the guard fires at 16,384
        real tokens, which is about 27,600 estimated, and `DEFAULT_COMPACT_THRESHOLD`
        is 30,000 -- so a growing context would hit the refusal before it ever
        reached the threshold, and both compaction layers would be unreachable code
        on this provider. That is exactly the failure Unit 47 found one layer down,
        and it would have arrived here through a constant in a different file.
        """
        return (self._num_ctx - MAX_OUTPUT_TOKENS) * 10 // _REAL_PER_ESTIMATE_TENTHS

    @property
    def model_params(self) -> dict[str, Any]:
        """What `agent_run.model_params` records.

        `num_ctx` is in here and the other clients have no equivalent, because it
        is the one parameter that decides whether the model saw the whole prompt.
        A run answered under 8,192 and one answered under 32,768 are different
        requests for the same conversation, and reading a stored run without it
        would leave the most important question about it unanswerable.
        """
        return {
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "model_chain": list(self._models),
            "api": "ollama_chat",
            "num_ctx": self._num_ctx,
            "keep_alive": KEEP_ALIVE,
        }

    async def complete(
        self,
        *,
        system: Sequence[Mapping[str, Any]],
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> Completion:
        """One round, traced whether it worked or not."""
        self._attempts = []
        try:
            return await self._answer(system, messages, tools)
        except ModelError as exc:
            self._trace.append(self._failure(exc))
            raise

    async def _answer(
        self,
        system: Sequence[Mapping[str, Any]],
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> Completion:
        tried: list[str] = []
        last: ModelError | None = None
        while self._index < len(self._models):
            body = to_request(
                system, messages, tools, model=self.model, num_ctx=self._num_ctx
            )
            try:
                raw = await self._post(body)
            except ModelUnavailable as exc:
                # The one failure that walks the chain here, and on this provider it
                # is the ordinary one: a card that holds one model at a time answers
                # 500 when asked for a second. A smaller model is exactly the right
                # thing to try.
                last = exc
                tried.append(self.model)
                self._attempts.append(
                    {"model": self.model, "error": str(exc), "error_type": type(exc).__name__}
                )
                log.warning(
                    "this model cannot answer, degrading for the rest of this turn",
                    extra={"model": self.model, "error": str(exc)},
                )
                self._index += 1
                continue

            completion = from_response(raw, num_ctx=self._num_ctx)
            self._trace.append(self._success(raw, completion))
            return completion

        raise last or ModelError(f"ollama: no model left in the chain, tried {tried}")

    def _success(self, raw: Mapping[str, Any], completion: Completion) -> dict[str, Any]:
        return {
            "model": completion.model or self.model,
            "stop_reason": completion.stop_reason,
            "usage": {
                "input_tokens": completion.usage.input_tokens,
                "output_tokens": completion.usage.output_tokens,
            },
            "tool_calls": [call.name for call in completion.tool_calls],
            # Kept because it is the number that says whether the box was cold, and
            # on this provider that is most of a turn's wall clock.
            "load_duration_ms": _int(raw.get("load_duration")) // 1_000_000,
            **({"attempts": list(self._attempts)} if self._attempts else {}),
        }

    def _failure(self, exc: ModelError) -> dict[str, Any]:
        return {
            "model": self.model,
            "error": str(exc),
            "error_type": type(exc).__name__,
            **({"attempts": list(self._attempts)} if self._attempts else {}),
        }

    async def _post(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """One request, with a single retry for a server-side blip."""
        try:
            return await self._post_once(body)
        except ServerError as exc:
            log.warning(
                "ollama returned a server error, retrying once",
                extra={"model": self.model, "error": str(exc)},
            )
        await asyncio.sleep(RETRY_DELAY_SECONDS)
        return await self._post_once(body)

    async def _post_once(self, body: Mapping[str, Any]) -> dict[str, Any]:
        client = self._client or httpx.AsyncClient(timeout=self._timeout)
        try:
            response = await client.post(
                self._base_url + CHAT_PATH,
                json=body,
                headers={"content-type": "application/json"},
            )
        except httpx.HTTPError as exc:
            # Names the setting, because the overwhelmingly likely cause is that
            # nothing is listening: a server that is not running, or a container
            # reaching for `localhost` when the server is on the host.
            raise ModelError(
                f"ollama request to {self._base_url} failed: {type(exc).__name__}. "
                "Is `ollama serve` running, and is OLLAMA_BASE_URL right for this "
                "process?"
            ) from exc
        finally:
            if self._client is None:
                await client.aclose()

        if response.status_code >= 400:
            raise _error_for(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ModelError("ollama returned a body that is not JSON") from exc
        if not isinstance(payload, dict):
            raise ModelError(f"ollama returned {type(payload).__name__}, expected an object")
        return payload


def _error_for(response: httpx.Response) -> ModelError:
    """Classify a failure by reading the body, which here is one `error` string.

    There is no error *object* and no `type` field to read -- the recording is
    `{"error": "model failed to load, ..."}` and nothing else -- so the string is
    what there is. Two cases are worth separating and both are `ModelUnavailable`,
    because both are answered by trying a different model:

    * **it does not fit.** A 500 whose message is about loading. On an 8GB card
      this is the routine one, and the fix is the next model in the chain.
    * **it is not pulled.** A 404 naming the model. A fallback may well be
      present, so the chain is worth walking -- and if none of them is, the final
      error carries this message, which names the fix (`ollama pull`).

    Everything else 5xx is a `ServerError` and gets the one retry; anything else is
    a plain `ModelError`, because a 400 from this API means the request was
    malformed and no other model will like it better.
    """
    message = _error_message(response)
    lowered = message.lower()

    if response.status_code == 404:
        return ModelUnavailable(f"ollama has no such model: {message}. Try `ollama pull`")
    if response.status_code >= 500 and ("load" in lowered or "memory" in lowered):
        return ModelUnavailable(f"ollama could not load the model: {message}")
    if response.status_code >= 500:
        return ServerError(f"ollama HTTP {response.status_code}: {message}")
    return ModelError(f"ollama HTTP {response.status_code}: {message}")


def _error_message(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:200]
    if isinstance(payload, Mapping):
        return str(payload.get("error") or json.dumps(dict(payload))[:200])
    return str(payload)[:200]
