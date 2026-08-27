"""The DeepSeek client: the second provider, and the first proof the seam holds.

Named for the vendor, as `gemini.py` and `providers/binance.py` are, and split
the same way for the same reason: **the translation is pure and the transport is
not.** `to_request` and `from_response` are functions over dicts, tested against
recorded exchanges with no key and no network. `DeepSeekClient.complete` is the
only part that opens a socket.

`LLMClient` needed no change to accept it, which is the claim Unit 6a made about
the seam being narrow on purpose and could not yet demonstrate.

## Everything below was measured against the live endpoint

`scripts/capture_deepseek_fixture.py` ran before a line of this file existed --
6e's lesson, which the thought-signature defect had already made expensive once.
Seven things the probes settled that no document did:

1. **`arguments` is a JSON string, not an object.** Gemini hands back a decoded
   `arguments` map; here it is `"{\\"symbols\\": [\\"BTCUSDT\\"]}"` and has to be
   parsed. A decoder written from the Gemini shape produces a `ToolCall` whose
   args are a string, and every tool then reports invalid arguments.
2. **`reasoning_content` must NOT be sent back, and this is the exact opposite of
   Gemini's thought signatures.** Two round-two requests differing in nothing
   else: with `reasoning_content` -> 200, and with it removed -> **200 as well**.
   So it is not required, and it is dropped -- resending would spend input tokens
   on text the provider does not want.

   The contrast is the point and it is why this file does not share code with
   `gemini.py`. There, omitting the equivalent field is **400 INVALID_ARGUMENT**,
   measured, after a review reasoned it away and cost three runs their answer.
   Two providers, opposite contracts, and both are measured rather than argued.
   Nobody should unify them on the strength of one.
3. **`prompt_tokens` already includes the cached tokens.** Observed directly:
   `prompt_tokens: 557` with `prompt_cache_hit_tokens: 384` and
   `prompt_cache_miss_tokens: 173`, and 384 + 173 = 557. So mapping
   `input_tokens = prompt_tokens` *and* `cache_read_input_tokens = cached` bills
   the cached half twice -- once at full price and once at the cache rate. See
   `_usage`.

   This is the question `gemini.py` had to leave open, because every Gemini
   recording reported zero cached tokens and the arithmetic closed either way.
   Here a cache hit was observed, so for this provider it is settled.
4. **`reasoning_tokens` is inside `completion_tokens`, not beside it.** Round one:
   `prompt 393 + completion 65 = total 458` with `reasoning_tokens: 15`. Adding
   them would double-count. Also the opposite of Gemini, where thought tokens are
   a separate addend and leaving them out made a turn look six times cheaper.
5. **A bad key is HTTP 401 `type: authentication_error`** -- but its `code` is
   `invalid_request_error`, the same string an unknown model's `type` carries. So
   classification reads `type` and never `code`. (Gemini's bad key is a 400, which
   is why neither client can classify on the status line alone.)
6. **An unknown model is HTTP 400**, not 404, and the message names the models
   that do exist. Treated as a request this code built wrong rather than as a
   reason to walk the chain: unlike Gemini's 404-on-a-documented-model, there is
   nothing here for a fallback to route around.
7. **Parallel tool calls fan out to one `role: tool` message each.** Two calls,
   two `tool` messages, accepted -> 200. `ToolResultMessage`'s docstring records
   that Anthropic requires the opposite -- all results of a round inside a
   *single* user message -- so this is a real per-provider difference and not a
   style choice. It was measured with two calls rather than assumed from one,
   because "one call worked so two will" is exactly the belief that let the
   signature defect through a review.

## Peak pricing, and why there is no clock here

DeepSeek charges double during two windows of the day. `budget.PRICING` carries
the **peak** numbers, because that module already decided cost is "an upper bound
on the real spend, and the budget is enforced against the upper bound". A
time-of-day price would also put a wall clock inside `cost_of`, which is pure, and
would make a replayed run cost a different amount than the run it replays.

## No fallback chain by default

Gemini's chain exists because a free tier's daily quota runs out mid-turn.
DeepSeek's 429 is a **concurrency** limit -- documented as 2500 concurrent for
flash -- and this project runs one turn at a time, so there is nothing for a chain
to route around. `deepseek-v4-pro` costs three times more per token and degrading
into it on a transient blip would be a surprise on the bill rather than a
recovery. A chain is still honoured if one is configured, because a setting that
is silently ignored is worse than either behaviour.

The chain-walk below is therefore near-duplicate of `gemini.py`'s, deliberately.
Extracting a shared base while adding an unproven second client would double the
blast radius on the one file that took a day of measurement to get right. A third
provider is the trigger to extract it; two is where it is still cheaper to read
both.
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
    LLMAuthError,
    ModelError,
    ModelUnavailable,
    RateLimited,
    ServerError,
    ToolCall,
)
from app.logging_setup import get_logger

log = get_logger(__name__)

CHAT_URL = "https://api.deepseek.com/chat/completions"

# The models this client will accept in a chain. Explicit rather than a
# `deepseek-` prefix test: a prefix would pass a typo, and every entry has to
# exist in `budget.PRICING` anyway, so a curated list costs nothing that pricing
# did not already cost. `tests/unit/test_llm_factory.py` asserts this set is
# priced and disjoint from the other provider's, which is what keeps the two
# tables from drifting apart.
KNOWN_MODELS = frozenset({"deepseek-v4-flash", "deepseek-v4-pro"})

# One model, no fallback. See the module docstring.
DEFAULT_MODELS: tuple[str, ...] = ("deepseek-v4-flash",)

# Four times Gemini's, and the asymmetry is the point rather than an oversight.
#
# This model's reasoning content counts against `max_tokens` and is discarded
# between rounds, so the ceiling has to hold a round's *thinking* as well as its
# answer. Measured on one real three-tool turn: two rounds of 8,285 and 8,409
# output tokens producing 3,641 and 2,653 characters of text -- roughly seven
# eighths of each round went to reasoning. At 4,096 every such round truncated, and
# since Unit 24 a truncated round correctly ends the turn `budget_exceeded`, so the
# `report` trigger would have shipped unable to answer anything.
#
# Not a licence to spend: `PRESETS` still bounds the turn. `report` allows 120,000
# tokens and $0.20 against a measured 28k and $0.027, and `chat` allows 60,000 --
# and a deployment pointing `chat` at this provider is choosing a 115s answer, which
# is why the trigger table does not.
MAX_OUTPUT_TOKENS = 16384
REQUEST_TIMEOUT_SECONDS = 60
RETRY_DELAY_SECONDS = 1

# What our stop-reason vocabulary calls each `finish_reason`. The vocabulary stays
# ours (`llm/base.KNOWN_STOP_REASONS`) so `core` reads one set of words whoever
# answers.
_FINISH_TO_STOP_REASON = {
    "stop": "end_turn",
    "tool_calls": "tool_use",
    "length": "max_tokens",
    # [Assumption: unobserved.] `content_filter` is the OpenAI vocabulary this API
    # follows and nothing this project sent has been filtered, so it is mapped
    # from the shape rather than from a recording. Marked because the cost of
    # being wrong is asymmetric: `Completion.refused` routes straight to
    # `outcome='refused'`, and calling an ordinary answer a policy refusal is the
    # more misleading of the two mistakes. If it turns out to mean something else,
    # this is the line.
    "content_filter": "refusal",
}


def to_request(
    system: Sequence[Mapping[str, Any]],
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
    *,
    model: str,
) -> dict[str, Any]:
    """One request body, from the shapes `build_context` and `core` produce.

    No `thoughts` parameter, unlike `gemini.to_request`. There is no per-round
    state to carry: `reasoning_content` is measured not to be required back, so
    this client keeps nothing between rounds and a degrade cannot drop anything.
    """
    body: dict[str, Any] = {
        "model": model,
        "messages": [*_system_messages(system), *_messages(messages)],
        "max_tokens": MAX_OUTPUT_TOKENS,
        # Prose is never streamed to the client: `numeric_verify` runs on a
        # complete answer, so there is nothing to do with a partial one.
        "stream": False,
    }
    if tools:
        body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    # No sanitizing step, unlike Gemini's OpenAPI subset: this API
                    # takes JSON Schema, so `additionalProperties` survives and
                    # the tool's schema means here exactly what it means in
                    # `definition()`.
                    "parameters": dict(tool.get("input_schema") or {}),
                },
            }
            for tool in tools
        ]
        body["tool_choice"] = "auto"
    return body


def _system_messages(system: Sequence[Mapping[str, Any]]) -> Iterator[dict[str, Any]]:
    """The system blocks, flattened into the one message this API takes.

    `cache_control` disappears here and nothing is lost by it. It marks an
    Anthropic breakpoint; DeepSeek's context cache is automatic and has no inline
    marker, wanting only the stable content first -- which is the layout
    `build_context` already produces for a different provider's reason.
    """
    text = "\n\n".join(str(b.get("text", "")) for b in system if b.get("text"))
    if text:
        yield {"role": "system", "content": text}


def _messages(messages: Sequence[Mapping[str, Any]]) -> Iterator[dict[str, Any]]:
    """Our message list, in this API's shape.

    Three translations, and the third is the one with a measurement behind it:

    * a plain user string passes through
    * an assistant turn's `tool_use` blocks become `tool_calls`, with `arguments`
      re-encoded as a JSON *string* because that is the direction the wire runs in
    * `tool_result` blocks **fan out to one `role: tool` message each**. Anthropic
      requires the opposite and `ToolResultMessage` says so; sending one message
      per result here was measured with two parallel calls and accepted.
    """
    for message in messages:
        content = message.get("content")
        role = message.get("role")

        if role == "user" and isinstance(content, str):
            yield {"role": "user", "content": content}
            continue

        if not isinstance(content, list):
            continue

        if role == "assistant":
            yield from _assistant(content)
            continue

        for block in content:
            if isinstance(block, Mapping) and block.get("type") == "tool_result":
                yield {
                    "role": "tool",
                    "tool_call_id": str(block.get("tool_use_id")),
                    "content": str(block.get("content", "")),
                }


def _assistant(content: Sequence[Any]) -> Iterator[dict[str, Any]]:
    """One assistant message, text and tool calls together.

    Together rather than as two messages: `tool_calls` belongs on the same message
    as the content that introduced it, and a `role: tool` message must follow the
    assistant message carrying the id it answers.
    """
    text = "".join(
        str(b.get("text", ""))
        for b in content
        if isinstance(b, Mapping) and b.get("type") == "text"
    )
    calls = [
        {
            "id": str(b.get("id")),
            "type": "function",
            "function": {
                "name": str(b.get("name")),
                "arguments": json.dumps(dict(b.get("input") or {})),
            },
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


def from_response(raw: Mapping[str, Any]) -> Completion:
    """One response, as a `Completion`.

    Returns one value where `gemini.from_response` returns two. There is no
    per-round state to hand back, which is the whole of the difference between the
    two providers' clients.
    """
    choices = raw.get("choices") or []
    if not choices or not isinstance(choices[0], Mapping):
        raise ModelError("deepseek returned no choices")
    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, Mapping):
        raise ModelError("deepseek returned a choice with no message")

    return Completion(
        text=str(message.get("content") or ""),
        stop_reason=_stop_reason(str(choice.get("finish_reason") or "")),
        usage=_usage(raw.get("usage") or {}),
        model=str(raw.get("model", "")),
        tool_calls=tuple(_tool_calls(message)),
        raw=raw,
    )


def _tool_calls(message: Mapping[str, Any]) -> Iterator[ToolCall]:
    """The calls the model asked for, with `arguments` decoded.

    ## A malformed `arguments` string is the call's problem, not the turn's

    `arguments` arrives as text the model generated, so it can be invalid JSON.
    The call still gets made, with no arguments, and the log carries what could
    not be parsed.

    That reads like "missing treated as zero" and is the opposite of it: nothing
    accepts the emptiness as a value. Every tool that needs an argument raises
    `ToolError`, which `run_turn` feeds back to the model as an errored tool
    result -- so the model is told, and it gets to try again. Only
    `TOOL_FAILURE_LIMIT` failures in a row end the turn.

    The alternative was raising `ModelError`, which reads more principled and
    ends a turn a person is waiting on over a formatting slip that one retry
    fixes. `get_positions` is the one tool taking no arguments, and it is
    unaffected either way.
    """
    for call in message.get("tool_calls") or []:
        if not isinstance(call, Mapping):
            continue
        function = call.get("function")
        if not isinstance(function, Mapping):
            continue
        raw_args = function.get("arguments")
        try:
            parsed = json.loads(raw_args) if isinstance(raw_args, str) and raw_args else {}
        except ValueError:
            parsed = None
        if not isinstance(parsed, Mapping):
            log.warning(
                "deepseek sent tool arguments that are not a JSON object; "
                "calling with none so the tool can refuse and the model can retry",
                extra={"tool": function.get("name"), "arguments": str(raw_args)[:200]},
            )
            parsed = {}
        yield ToolCall(
            id=str(call.get("id")),
            name=str(function.get("name")),
            args=dict(parsed),
        )


def _stop_reason(finish_reason: str) -> str:
    try:
        return _FINISH_TO_STOP_REASON[finish_reason]
    except KeyError:
        # No default, and `end_turn` is the wrong one to have picked. A reason
        # this code has never seen is a turn nobody has reasoned about, and
        # calling it a completed answer is how a partial response gets published
        # as a whole one. Failing names it, so the mapping gets a line.
        raise ModelError(f"deepseek returned an unknown finish_reason {finish_reason!r}") from None


def _usage(usage: Mapping[str, Any]) -> Usage:
    """`usage`, mapped onto the four fields `Budget` accounts in.

    Two measured facts drive every line here, and both of them are the reverse of
    Gemini's:

    **`prompt_tokens` includes the cached tokens.** So input is `prompt_tokens`
    *minus* the cached count, never `prompt_tokens` itself. Reading both fields
    straight across bills the cached half twice -- at full price as input and
    again at the cache rate -- and the error grows with every cache hit, which is
    to say with every round after the first. Observed: 557 = 384 cached + 173
    fresh.

    Subtraction rather than reading `prompt_cache_miss_tokens` directly, even
    though that field exists and agreed in every recording. It cannot
    double-count by construction, and it keeps working if only the standard
    `prompt_tokens_details.cached_tokens` is present. Clamped at zero because a
    derived count that goes negative should read as "none" and not as a credit.

    **`reasoning_tokens` is inside `completion_tokens`.** So output is
    `completion_tokens` alone. Observed: 393 + 65 = 458 total, with 15 of that 65
    being reasoning. Adding them, which is right for Gemini, would over-report
    output here.

    Nothing is charged for writing this cache -- it is automatic, like Gemini's
    implicit one -- so `cache_creation_input_tokens` is zero because there is
    nothing to count, not because it was not looked for.
    """
    prompt = _int(usage.get("prompt_tokens"))
    details = usage.get("prompt_tokens_details")
    cached = _int(details.get("cached_tokens")) if isinstance(details, Mapping) else 0
    if not cached:
        cached = _int(usage.get("prompt_cache_hit_tokens"))
    return Usage(
        input_tokens=max(prompt - cached, 0),
        output_tokens=_int(usage.get("completion_tokens")),
        cache_read_input_tokens=cached,
        cache_creation_input_tokens=0,
    )


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


class DeepSeekClient:
    """`LLMClient` over DeepSeek's chat-completions API.

    Stateless between rounds, which is the structural difference from
    `GeminiClient`: there is no opaque per-round blob to remember, so there is
    nothing a mid-turn model switch can drop. The bug that cost 6e three runs
    cannot exist in this shape.
    """

    def __init__(
        self,
        api_key: str,
        *,
        models: Sequence[str] = DEFAULT_MODELS,
        client: httpx.AsyncClient | None = None,
        timeout: int = REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        # Constructor-time, like `GeminiClient` and `FinnhubQuoteProvider`: fail
        # naming the variable rather than at the handshake several layers down.
        if not api_key:
            raise ValueError("deepseek: refusing to start without an API key")
        if not models:
            raise ValueError("deepseek: refusing to start with an empty model chain")
        self._api_key = api_key
        self._models = tuple(models)
        self._index = 0
        self._client = client
        self._timeout = timeout
        self._trace: list[dict[str, Any]] = []
        self._attempts: list[dict[str, Any]] = []

    @property
    def model(self) -> str:
        """The model in use, or the last one tried once the chain is spent."""
        return self._models[min(self._index, len(self._models) - 1)]

    @property
    def fallbacks(self) -> tuple[str, ...]:
        """Everything left in the chain. `Budget` prices these before the run opens."""
        return self._models[self._index + 1 :]

    @property
    def trace(self) -> list[dict[str, Any]]:
        """What `agent_run.llm_trace` stores, in the dialect replay already reads."""
        return list(self._trace)

    @property
    def context_budget(self) -> int | None:
        """None: DeepSeek owns its own context window and says so when a prompt is too
        large. See `LLMClient.context_budget` for the provider that does not."""
        return None

    @property
    def model_params(self) -> dict[str, Any]:
        """What `agent_run.model_params` records.

        `api` names the wire shape rather than the vendor, because the vendor is
        already in `agent_run.model`. A run answered by an OpenAI-compatible
        endpoint and one answered by the Interactions API are different requests
        for the same conversation, and that is the thing worth reading back.
        """
        return {
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "model_chain": list(self._models),
            "api": "chat_completions",
        }

    async def complete(
        self,
        *,
        system: Sequence[Mapping[str, Any]],
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> Completion:
        """One round, traced whether it worked or not.

        Failures are recorded for the reason `gemini.complete` gives: a trace
        appended only on success stores `[]` for exactly the runs most worth
        replaying.
        """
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
            body = to_request(system, messages, tools, model=self.model)
            try:
                raw = await self._post(body)
            except (RateLimited, ModelUnavailable) as exc:
                last = exc
                tried.append(self.model)
                self._attempts.append(
                    {"model": self.model, "error": str(exc), "error_type": type(exc).__name__}
                )
                log.warning(
                    "this model cannot answer, degrading for the rest of this turn",
                    extra={
                        "model": self.model,
                        "cause": type(exc).__name__,
                        "retry_after": getattr(exc, "retry_after", None),
                    },
                )
                # Sticky, like Gemini's: climbing back would let one answer be
                # written by two models and would throw away the context cache,
                # which is per model, at every switch.
                self._index += 1
                continue

            completion = from_response(raw)
            self._trace.append(
                {
                    "model": completion.model or self.model,
                    "stop_reason": completion.stop_reason,
                    "text": completion.text,
                    "tool_calls": [
                        {"id": c.id, "name": c.name, "args": dict(c.args)}
                        for c in completion.tool_calls
                    ],
                    "usage": {
                        "input_tokens": completion.usage.input_tokens,
                        "output_tokens": completion.usage.output_tokens,
                        "cache_creation_input_tokens": (
                            completion.usage.cache_creation_input_tokens
                        ),
                        "cache_read_input_tokens": completion.usage.cache_read_input_tokens,
                    },
                    **({"attempts": list(self._attempts)} if self._attempts else {}),
                }
            )
            return completion

        retry_after = getattr(last, "retry_after", None)
        raise ModelError(
            f"no model in the chain could answer ({', '.join(tried)}); "
            f"last was {last}" + (f" (retry after {retry_after}s)" if retry_after else "")
        )

    def _failure(self, exc: ModelError) -> dict[str, Any]:
        """A call that produced no answer, in the shape replay reads.

        `error` is what makes it distinguishable from a silent successful round.
        """
        return {
            "model": self.model,
            "error": str(exc),
            "error_type": type(exc).__name__,
            **({"attempts": list(self._attempts)} if self._attempts else {}),
        }

    async def _post(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """One request, with a single retry for a server-side blip.

        The same one retry `gemini._post` gets, and for the same reason: a 5xx is
        the one failure worth simply repeating, it is not a per-model fault so it
        does not walk the chain, and the wait is short because a person is waiting
        on a 45-second budget.
        """
        try:
            return await self._post_once(body)
        except ServerError as exc:
            log.warning(
                "deepseek returned a server error, retrying once",
                extra={"model": self.model, "error": str(exc)},
            )
        await asyncio.sleep(RETRY_DELAY_SECONDS)
        return await self._post_once(body)

    async def _post_once(self, body: Mapping[str, Any]) -> dict[str, Any]:
        client = self._client or httpx.AsyncClient(timeout=self._timeout)
        try:
            response = await client.post(
                CHAT_URL,
                json=body,
                headers={
                    # A header, never a query parameter. A URL carrying a
                    # credential ends up in logs, in shell history and in pasted
                    # terminal output -- a leak that outlives the process.
                    "authorization": f"Bearer {self._api_key}",
                    "content-type": "application/json",
                },
            )
        except httpx.HTTPError as exc:
            raise ModelError(f"deepseek request failed: {type(exc).__name__}") from exc
        finally:
            if self._client is None:
                await client.aclose()

        if response.status_code >= 400:
            raise _error_for(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ModelError("deepseek returned a body that is not JSON") from exc
        if not isinstance(payload, dict):
            raise ModelError(f"deepseek returned {type(payload).__name__}, expected an object")
        return payload


def _error_for(response: httpx.Response) -> ModelError:
    """Classify a failure, reading `type` and never `code`.

    Measured, and it is a trap either way round: a bad key answers
    **401 `type: authentication_error`** whose `code` is `invalid_request_error`,
    which is also what an unknown model's `type` is. So a classifier reading
    `code` files a dead credential as a malformed request -- and those go to
    different people, which is the same argument `core` makes for keeping its six
    outcomes apart.

    The status line is not enough on its own either. It happens to agree here,
    where 401 really does mean authentication, and it does not agree for Gemini,
    where a rejected key is a 400. Reading the body is the habit that survives
    both.
    """
    error = _error_object(response)
    kind = str(error.get("type") or "")
    message = str(error.get("message") or response.text[:200])

    if kind == "authentication_error" or response.status_code in (401, 403):
        return LLMAuthError(f"deepseek rejected the credential: {message}")
    if response.status_code == 429 or kind == "rate_limit_error":
        return RateLimited(f"deepseek rate limit: {message}", retry_after=_retry_after(response))
    if response.status_code == 402 or kind == "insufficient_balance":
        # Its own sentence, because it is the one failure here that no retry and
        # no fallback can help and the fix is not a code change. Not
        # `LLMAuthError` -- the credential is fine -- but it shares the property
        # that trying again only spends time to be told the same thing.
        #
        # [Assumption: the 402 is documented rather than observed; the account
        # under test had a balance.] Whichever field carries it, an empty account
        # must not read as a transient fault.
        return ModelError(f"deepseek account has no balance: {message}")
    if response.status_code >= 500:
        return ServerError(f"deepseek HTTP {response.status_code}: {message}")
    # A 400 lands here, which is where an unknown model lands. Deliberately not
    # `ModelUnavailable`: the message names the models that do exist, so this is a
    # configuration to fix rather than something a fallback should route around.
    # Gemini needs the opposite treatment because there a *documented, listed*
    # model answers 404.
    return ModelError(f"deepseek HTTP {response.status_code}: {message}")


def _error_object(response: httpx.Response) -> dict[str, Any]:
    """The `error` object, tolerating the array shape Gemini uses.

    An object here in every recording. The list branch costs one line and exists
    because the other provider's error body *is* an array, and a reader comparing
    the two files should not have to wonder whether the difference was deliberate.
    """
    try:
        payload = response.json()
    except ValueError:
        return {}
    if isinstance(payload, list):
        payload = next((item for item in payload if isinstance(item, Mapping)), {})
    if not isinstance(payload, Mapping):
        return {}
    error = payload.get("error")
    return dict(error) if isinstance(error, Mapping) else {}


def _retry_after(response: httpx.Response) -> int | None:
    """`Retry-After`, in whole seconds, or None when there is no number.

    An int for the reason `gemini._retry_after` gives: the header's other legal
    form is an HTTP date, which is not a delay this code can use without a
    calendar, and a parsed 0.0 would read as "retry immediately".
    """
    raw = response.headers.get("retry-after")
    try:
        return int(raw) if raw else None
    except ValueError:
        return None
