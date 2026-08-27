"""The Gemini client: the first thing in this repo that has ever called a model.

Named for the vendor, as `providers/binance.py` and `providers/finnhub.py` are.
`ARCHITECTURE.md` reserved the name `real.py` while the provider was undecided;
the question is now answered, so the placeholder name goes with it.

Split the way `providers/` splits, and for the same reason: **the translation is
pure and the transport is not.** `to_request`, `from_response` and
`sanitize_schema` are functions over dicts, tested against recorded exchanges
with no key and no network. `GeminiClient.complete` is the only part that opens a
socket.

## Everything below was learned from a recording, not from a document

`scripts/capture_llm_fixture.py` ran before a line of this file existed, which is
Unit 4's lesson applied: a hand-authored fixture proves only that the decoder
matches the format we believed in, and cannot discover that we believed wrong.
Four things it discovered that the published documentation did not tell us:

1. **Thought signatures must travel back.** A response carries
   `{"type": "thought", "signature": "..."}` steps, and in stateless mode -- which
   `store: false` makes us -- the documentation is emphatic: "You **MUST** always
   resend all `thought` blocks exactly as they were received." Our `thread.history`
   has nowhere to keep an opaque provider blob and should not grow one, so the
   client remembers them, keyed by the round's own tool-call ids, and `_steps`
   splices them back in. Keyed rather than counted, for the reason `_steps`
   gives at length: a verification repair makes a round that has thoughts and no
   assistant message, so any ordinal runs off by one from there on.

   The documentation's "MUST" turns out to be literal, which a later probe had to
   establish because reading it as advice is what broke three runs: a request
   whose `function_call` step travels without its thought step is **400
   INVALID_ARGUMENT**, not a request that works less well. `_answer` records the
   measurement and both directions of it.
2. **A bad key is HTTP 400, not 401.** `INVALID_ARGUMENT` with
   `reason: API_KEY_INVALID`. Keying auth failure off the status code would file
   a dead credential under "this code built a bad request", which is a different
   person's afternoon.
3. **An error body is a JSON array**, not an object -- `[{"error": {...}}]`. A
   `payload.get("error")` on the parsed body returns nothing and the real message
   is lost exactly when it is most wanted.
4. **`status` is the stop reason**, and `requires_action` is what "the model wants
   a tool" looks like.

## What is still provisional, and why it is not a test's job

Both recordings report `total_cached_tokens: 0`, and with a zero the arithmetic
closes under either reading of whether `total_input_tokens` already includes
cached tokens. So that question is **open**, and a test written now would only
enshrine the guess. The mapping below treats cached tokens as a separate addend,
which is what the observed sum shows; settling it needs one recording with a
cache hit, which needs a prefix over the 4,096-token implicit-cache floor.

The consequence of being wrong is bounded and in the safe direction: input tokens
would be undercounted by the cached amount, so cost would read low, never high.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Iterator, Mapping, Sequence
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

INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"

# The models this client will accept in a chain, and the chain it uses when a
# deployment names none. Curated rather than a `gemini-` prefix test, for the
# reason `llm/factory.py` gives at length -- and the 2.5 family is the argument
# for curating it: still listed by the models endpoint, still documented as
# stable, and it answers 404 when you generate with it. A prefix test would have
# admitted it.
KNOWN_MODELS = frozenset({"gemini-3.7-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"})

# Ordered by what can answer a turn, not by capability, and the head is the part
# that matters: it is what `LLM_PROVIDER=gemini` alone resolves to.
#
# `gemini-3.7-flash` led this chain until Unit 25 and could not serve `chat`.
# Measured on the same client, payload and endpoint: 43.74s (45.05 / 45.65 / 61.90
# on repeats) against `PRESETS["chat"].max_wall_ms` of 45,000, which the loop has
# enforced *mid-request* since Unit 24 -- so every chat turn ended
# `budget_exceeded` instead of answering late. Its siblings were 1.13s and 0.66s on
# that same test.
#
# It stays in the chain, last, and stays priced. The fallback triggers on 429 and
# 5xx only -- a slow success is neither -- so it is reached exactly when both faster
# models are refusing, and there a slow answer beats no answer. What would be wrong
# is reaching it first.
DEFAULT_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.7-flash",
)

# Module constants rather than settings: nothing varies them per deployment yet,
# and both are recorded in `agent_run.model_params` so a run is still readable
# afterwards. They become settings the day something needs them to differ.
THINKING_LEVEL = "low"
MAX_OUTPUT_TOKENS = 4096
REQUEST_TIMEOUT_SECONDS = 60
# How long to wait before the one retry a 5xx gets. Short on purpose: this is
# inside a turn a person is waiting on, and the wall-clock budget is 45s.
RETRY_DELAY_SECONDS = 1

# Gemini's `parameters` is an OpenAPI subset, not JSON Schema. Keys outside it
# are dropped rather than sent: an unrecognised key can fail the whole request,
# and `any` mode is documented as rejecting large or deeply nested schemas.
#
# `required` is in this list and that is the important part -- dropping it would
# leave a tool the model may call with no arguments at all, which is a far
# quieter failure than a rejected request.
_SCHEMA_KEYS = frozenset(
    {"type", "description", "properties", "required", "items", "enum", "format", "nullable"}
)

# What our stop-reason vocabulary calls each `status`. The vocabulary stays ours
# (`llm/base.KNOWN_STOP_REASONS`) so `core` reads one set of words whoever answers.
_STATUS_TO_STOP_REASON = {
    "completed": "end_turn",
    "requires_action": "tool_use",
    "incomplete": "max_tokens",
    # The provider's own budget, not ours, and it truncates the answer exactly as
    # a token limit does. Unmapped it would have fallen through to `end_turn` --
    # a cut-off answer reading as a finished one, which is the same hazard the
    # 32KB tool-result cap exists for.
    "budget_exceeded": "max_tokens",
}

# Nothing here is a finished turn: `queued` and `in_progress` belong to the
# background mode this client does not use, and `failed`/`cancelled` are faults.
# Named rather than lumped into the fall-through, so a status arriving in one of
# these states is reported as itself.
_NOT_AN_ANSWER = frozenset({"failed", "cancelled", "queued", "in_progress"})


def sanitize_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """Our JSON Schema, reduced to the subset the provider accepts.

    Done here rather than at the tool definitions, deliberately. `input_schema`
    is what the tool means and a contract test asserts `additionalProperties`
    survives into `definition()`; what each provider will swallow is the
    provider's business, and the day there are two providers the tools should not
    have been bent toward either.

    Dropping `additionalProperties` means the model may pass arguments we did not
    ask for. Every handler already ignores extras -- `get_alert_status` takes
    `_args`, the others use `args.get` -- so this is safe, and a test says so
    rather than leaving it to be rediscovered.
    """
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key not in _SCHEMA_KEYS:
            continue
        if key == "properties" and isinstance(value, Mapping):
            out[key] = {k: sanitize_schema(v) for k, v in value.items() if isinstance(v, Mapping)}
        elif key == "items" and isinstance(value, Mapping):
            out[key] = sanitize_schema(value)
        else:
            out[key] = value
    return out


def to_request(
    system: Sequence[Mapping[str, Any]],
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
    *,
    model: str,
    thoughts: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> dict[str, Any]:
    """One request body, from the shapes `build_context` and `core` produce."""
    body: dict[str, Any] = {
        "model": model,
        "system_instruction": _system_text(system),
        "input": list(_steps(messages, thoughts or {})),
        # Our `message` table is the record of the conversation, and a stored
        # interaction would be a second copy of the user's holdings living on the
        # free tier. Both reasons point the same way.
        "store": False,
        "generation_config": {
            "thinking_level": THINKING_LEVEL,
            "max_output_tokens": MAX_OUTPUT_TOKENS,
        },
    }
    if tools:
        body["tools"] = [
            {
                "type": "function",
                "name": tool["name"],
                "description": tool["description"],
                "parameters": sanitize_schema(tool.get("input_schema") or {}),
            }
            for tool in tools
        ]
        body["generation_config"]["tool_choice"] = "auto"
    return body


def _system_text(system: Sequence[Mapping[str, Any]]) -> str:
    """The system blocks, flattened to the one string the field takes.

    `cache_control` disappears here and nothing is lost by it. It marks an
    Anthropic breakpoint; Gemini's implicit caching has no inline marker and just
    wants the stable content first, which is the layout `build_context` already
    produces for a different provider's reason.
    """
    return "\n\n".join(str(block.get("text", "")) for block in system if block.get("text"))


def tool_call_key(ids: Iterable[str]) -> str | None:
    """The handle a round's thought signatures are filed under.

    Every id the provider issued for one round, in order, joined by a character
    that cannot occur in one. Deriving it from the ids rather than from a counter
    is what lets both ends agree without sharing state: the client computes it
    from the `Completion` it just received, `_steps` computes it from the
    assistant message `core` built out of that same completion, and the two match
    because `_append_round` copies the ids across verbatim.

    `None` when the round asked for no tools, which is the signal not to file or
    look up anything -- see `_steps` for why that case never needs to be.
    """
    joined = "\x1f".join(ids)
    return joined or None


def _steps(
    messages: Sequence[Mapping[str, Any]],
    thoughts: Mapping[str, Sequence[Mapping[str, Any]]],
) -> Iterator[dict[str, Any]]:
    """Our message list, as input steps, with the model's own thoughts restored.

    `thoughts` is keyed by `tool_call_key`, so a round's signatures are attached
    to the assistant message they were actually produced with. **Keyed, not
    counted**, and that distinction is the whole of it: an earlier version walked
    an ordinal and incremented it per assistant message, on the reasoning that
    `core._append_round` appends exactly one per round and `_append_repair`
    appends none. The second half of that sentence is what breaks it -- a
    verification repair produces a completion, and therefore a thought entry,
    whose assistant message is deliberately withheld from `history`. From there
    the two lists are off by one for the rest of the turn, so every subsequent
    request carries one round's opaque signatures attached to a different round's
    content, and the round they belonged to sends none at all. The same
    off-by-one arrives a second way once a thread has prior turns in `history`:
    those assistant messages predate anything in this client's memory.

    Keying it makes the withheld case fall out with no branch: that message is
    simply never looked up, which is right because its signature is not needed
    again.

    **A prior turn's message is the other case and it is not benign.** It misses
    and yields nothing, and a miss is measured to be HTTP 400 rather than a
    degraded-but-valid request -- see the note in `_answer`, where dropping a
    signature on purpose cost three runs their answer. Nothing reaches it today
    because 7a is single-turn and loads no history, but the moment `build_context`
    replays a `message` table containing an earlier turn's `tool_use` blocks, the
    first request of turn two carries a `function_call` step this client has no
    signature for. Whoever builds that has to decide what to send -- most likely
    to re-shape the prior turn rather than replay it as function steps -- and the
    thing not to do is read this miss as harmless.

    Only an assistant message carrying a `tool_use` block can be looked up, and
    nothing is lost by that within a turn. `_append_round` is the only thing that
    appends an assistant message and it runs only when the model asked for tools;
    a prose completion either ends the turn or is withheld for repair, so its
    thoughts are never needed again.

    A `tool_result` block carries `tool_use_id` but not the tool's name, and a
    `function_result` step wants the name -- so the mapping is built from the
    `tool_use` blocks as they go past. They always precede their results.
    """
    names: dict[str, str] = {}

    for message in messages:
        content = message.get("content")
        role = message.get("role")

        if role == "user" and isinstance(content, str):
            yield {"type": "user_input", "content": [{"type": "text", "text": content}]}
            continue

        if not isinstance(content, list):
            continue

        if role == "assistant":
            key = tool_call_key(
                str(block.get("id"))
                for block in content
                if isinstance(block, Mapping) and block.get("type") == "tool_use"
            )
            if key is not None:
                yield from (dict(step) for step in thoughts.get(key, ()))
            for block in content:
                if block.get("type") == "text":
                    yield {
                        "type": "model_output",
                        "content": [{"type": "text", "text": block.get("text", "")}],
                    }
                elif block.get("type") == "tool_use":
                    names[str(block.get("id"))] = str(block.get("name"))
                    yield {
                        "type": "function_call",
                        "id": block.get("id"),
                        "name": block.get("name"),
                        "arguments": dict(block.get("input") or {}),
                    }
            continue

        for block in content:
            if block.get("type") != "tool_result":
                continue
            call_id = str(block.get("tool_use_id"))
            yield {
                "type": "function_result",
                "call_id": call_id,
                "name": names.get(call_id, "unknown"),
                "result": [{"type": "text", "text": str(block.get("content", ""))}],
            }


def from_response(raw: Mapping[str, Any]) -> tuple[Completion, list[dict[str, Any]]]:
    """One response, as a `Completion` plus the thought steps to carry forward."""
    status = str(raw.get("status", ""))
    steps = raw.get("steps") or []

    text_parts: list[str] = []
    calls: list[ToolCall] = []
    thoughts: list[dict[str, Any]] = []

    for step in steps:
        if not isinstance(step, Mapping):
            continue
        kind = step.get("type")
        # A thought step is opaque and is never inspected, only kept and resent.
        # The first recording's step carried a `signature` and the type was the
        # only way to recognise it, so both are accepted.
        if kind == "thought" or (kind is None and "signature" in step):
            thoughts.append(dict(step))
        elif kind == "model_output":
            for part in step.get("content") or []:
                if isinstance(part, Mapping) and part.get("type") == "text":
                    text_parts.append(str(part.get("text", "")))
        elif kind == "function_call":
            calls.append(
                ToolCall(
                    id=str(step.get("id")),
                    name=str(step.get("name")),
                    args=dict(step.get("arguments") or {}),
                )
            )

    if status in _NOT_AN_ANSWER:
        raise ModelError(f"the interaction ended as {status!r}")

    return (
        Completion(
            text="".join(text_parts),
            stop_reason=_stop_reason(status, raw),
            usage=_usage(raw.get("usage") or {}),
            model=str(raw.get("model", "")),
            tool_calls=tuple(calls),
            raw=raw,
        ),
        thoughts,
    )


def _stop_reason(status: str, raw: Mapping[str, Any]) -> str:
    """`status`, in our vocabulary.

    The safety branch is **provisional**: no recording of a blocked response
    exists yet, so which field carries it is inferred rather than observed. It is
    written to fail toward `end_turn` rather than toward `refusal`, because
    `Completion.refused` routes straight to `outcome='refused'` and calling an
    ordinary answer a policy refusal is the more misleading of the two mistakes.
    """
    blocked = str(raw.get("block_reason") or raw.get("blocked_reason") or "")
    if blocked:
        return "refusal"
    try:
        return _STATUS_TO_STOP_REASON[status]
    except KeyError:
        # No default, and `end_turn` is the wrong one to have picked. A status
        # this code has never seen is a turn nobody has reasoned about, and
        # calling it a completed answer is how a partial response gets published
        # as a whole one. Failing names the status, so the mapping gets a line.
        raise ModelError(f"gemini returned an unknown status {status!r}") from None


def _usage(usage: Mapping[str, Any]) -> Usage:
    """`usage`, mapped onto the four fields `Budget` accounts in.

    Thinking tokens are folded into `output_tokens` because that is how they are
    billed -- the pricing page puts response cost as "the sum of output tokens and
    thinking tokens" -- and because the observed totals only balance that way:
    the first recording read 35 input + 35 output + 449 thought = 519 total.

    Leaving them out would have made a turn look six times cheaper than it was,
    which is the direction that gets noticed late.
    """
    return Usage(
        input_tokens=_int(usage.get("total_input_tokens")),
        output_tokens=_int(usage.get("total_output_tokens"))
        + _int(usage.get("total_thought_tokens")),
        cache_read_input_tokens=_int(usage.get("total_cached_tokens")),
        # Implicit caching is automatic and charges nothing to write, so there is
        # no counterpart to Anthropic's cache-creation tokens. Zero because there
        # is nothing to count, not because it was not looked for.
        cache_creation_input_tokens=0,
    )


def _int(value: object) -> int:
    return value if isinstance(value, int) else 0


class GeminiClient:
    """`LLMClient` over the Interactions API, with a rate-limit fallback chain.

    ## The degrade is sticky

    On a 429 the client moves to the next model and stays there for the rest of
    the turn. Climbing back sounds better and is worse: a burst of rate limiting
    would alternate models round by round, so one answer would be written by two
    models, `Completion.model` would mean nothing across a turn, and the implicit
    cache -- which is per model -- would be thrown away at every switch.

    Nothing here sleeps. Chat has a 45-second wall budget and a user waiting on
    it, and Block 04 already decided that a rate-limited chat tells the user
    rather than waiting. `Retry-After` is reported in the error, never obeyed.
    """

    def __init__(
        self,
        api_key: str,
        *,
        models: Sequence[str],
        client: httpx.AsyncClient | None = None,
        timeout: int = REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        # Constructor-time, like `FinnhubQuoteProvider`: fail naming the variable
        # rather than at the handshake with an error several layers down.
        if not api_key:
            raise ValueError("gemini: refusing to start without an API key")
        if not models:
            raise ValueError("gemini: refusing to start with an empty model chain")
        self._api_key = api_key
        self._models = tuple(models)
        self._index = 0
        self._client = client
        self._timeout = timeout
        # Keyed by `tool_call_key`, not indexed by round. See `_steps`.
        self._thoughts: dict[str, list[dict[str, Any]]] = {}
        self._trace: list[dict[str, Any]] = []
        # Attempts within the call currently running, reset by `complete`.
        self._attempts: list[dict[str, Any]] = []

    @property
    def model(self) -> str:
        """The model in use, or the last one tried once the chain is spent.

        Clamped rather than left to run off the end. The index walks past the
        last entry when every model has refused, and until something read this
        property on that path it was an `IndexError` waiting for whoever wanted
        to report which model a failed turn died on -- which is precisely when it
        gets read. Reporting the one it stopped at is both true and useful.
        """
        return self._models[min(self._index, len(self._models) - 1)]

    @property
    def fallbacks(self) -> tuple[str, ...]:
        """Everything left in the chain. `Budget` prices these before the run opens."""
        return self._models[self._index + 1 :]

    @property
    def trace(self) -> list[dict[str, Any]]:
        """What `agent_run.llm_trace` stores, in the dialect replay already reads.

        Our field names, not the provider's, so `RecordedTurn.from_json` parses a
        captured production run without translation -- which is what makes
        turning a real bad run into a regression case a copy rather than a
        rewrite. That was documented in `replay.py` before anything wrote it.
        """
        return list(self._trace)

    @property
    def context_budget(self) -> int | None:
        """None: Gemini owns its own context window and says so when a prompt is too
        large. See `LLMClient.context_budget` for the provider that does not."""
        return None

    @property
    def model_params(self) -> dict[str, Any]:
        """What `agent_run.model_params` records. The chain is part of the config."""
        return {
            "thinking_level": THINKING_LEVEL,
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "model_chain": list(self._models),
            "api": "interactions",
        }

    async def complete(
        self,
        *,
        system: Sequence[Mapping[str, Any]],
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> Completion:
        """One round, traced whether it worked or not.

        The trace used to be appended only after a response decoded, so every
        failure path raised past it and a turn that died on its first call stored
        `[]` -- leaving `replay.py`'s promise, that a bad production run becomes a
        regression case by copying a column, true for good runs and false for
        exactly the bad ones it names.

        One entry per call, still. A degrade is an attempt *inside* one call, not
        a round of its own, and recording it as a round would make a replay end
        the turn where production recovered from it -- so attempts hang off the
        entry rather than beside it.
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
            body = to_request(
                system, messages, tools, model=self.model, thoughts=self._thoughts
            )
            try:
                raw = await self._post(body)
            except (RateLimited, ModelUnavailable) as exc:
                last = exc
                tried.append(self.model)
                self._attempts.append(
                    {
                        "model": self.model,
                        "error": str(exc),
                        "error_type": type(exc).__name__,
                    }
                )
                log.warning(
                    "this model cannot answer, degrading for the rest of this turn",
                    extra={
                        "model": self.model,
                        "cause": type(exc).__name__,
                        "retry_after": getattr(exc, "retry_after", None),
                    },
                )
                self._index += 1
                # The signatures deliberately survive the switch, and an earlier
                # version of this line cleared them. The reasoning for clearing
                # read well -- a signature is opaque, it belongs to the model that
                # produced it, and the contract demanding it be resent is a
                # per-model contract -- and it was wrong in the direction that
                # costs an answer. Measured against the live endpoint, two
                # requests differing in nothing else:
                #
                #   function_call step with its thought step   -> 200
                #   the same step with the thought omitted     -> 400 INVALID_ARGUMENT
                #
                # and a 3.5-flash signature sent to 3.5-flash-lite -> 200. So the
                # provider accepts a foreign signature and rejects its absence.
                # That has to be so: `store: false` makes it stateless, so it sees
                # only the steps we send and cannot tell a dropped signature from
                # one never issued.
                #
                # This is why a degrade on round one recovered and a degrade on
                # round two died -- round two is the first request that carries a
                # `function_call` step at all.
                #
                # [Assumption: 3.5 -> lite is the edge that was measured; 3.7 -> 3.5
                # was not, because 3.7's daily quota was spent. Clearing is measured
                # to fail on both edges tried, so keeping dominates either way.]
                continue

            completion, thoughts = from_response(raw)
            key = tool_call_key(call.id for call in completion.tool_calls)
            if key is not None:
                if not thoughts:
                    # There is nothing to send next round, and the request without
                    # it is invalid rather than merely worse: the measurement in
                    # the degrade branch above is that a `function_call` step with
                    # no thought step beside it is a 400, and being stateless the
                    # provider cannot distinguish a signature we dropped from one
                    # it never issued. So this round is already unanswerable and
                    # the only choice is which error a reader gets -- this one,
                    # which names the cause, or "Request contains an invalid
                    # argument" one round later, which does not.
                    #
                    # Every response observed at `thinking_level: "low"` has
                    # carried a thought step ahead of its calls, so this is not a
                    # path anything has reached; it is the guard for the day a
                    # model or a thinking setting stops doing that.
                    raise ModelError(
                        f"{self.model} asked for a tool but sent no thought step, "
                        "so the next request would carry an unsigned function_call "
                        "and be rejected"
                    )
                self._thoughts[key] = thoughts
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

        # Every model in the chain refused. One error naming all of them and the
        # last reason, because "rate limited" without saying what was tried sends
        # someone to raise a limit that was already raised -- and if the real
        # cause was an unavailable model, no limit needed raising at all.
        retry_after = getattr(last, "retry_after", None)
        raise ModelError(
            f"no model in the chain could answer ({', '.join(tried)}); "
            f"last was {last}" + (f" (retry after {retry_after}s)" if retry_after else "")
        )

    def _failure(self, exc: ModelError) -> dict[str, Any]:
        """A call that produced no answer, in the shape replay reads.

        `error` is the field that makes it distinguishable. Without it the entry
        would parse as a `RecordedTurn` with empty text and `end_turn` -- a failed
        round replaying as a silent successful one, which is the same class of
        error as a truncated transcript reading as a complete one.
        """
        return {
            "model": self.model,
            "error": str(exc),
            "error_type": type(exc).__name__,
            **({"attempts": list(self._attempts)} if self._attempts else {}),
        }

    async def _post(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """One request, with a single retry for a server-side blip.

        Measured, not assumed: two of the first six real turns died on HTTP 500
        "Internal error encountered", both on requests that succeeded when
        repeated. A third of turns lost to a fault that clears by itself is worth
        one retry.

        One, and a short wait. Chat has a 45-second wall budget and a person
        waiting on it, so this is the opposite case from a rate limit -- there the
        wait is measured in the tens of seconds the quota needs and the answer is
        to degrade instead. A 5xx is not a per-model fault either, so it does not
        walk the chain: the next model lives behind the same endpoint that just
        failed.
        """
        try:
            return await self._post_once(body)
        except ServerError as exc:
            log.warning(
                "gemini returned a server error, retrying once",
                extra={"model": self.model, "error": str(exc)},
            )
        await asyncio.sleep(RETRY_DELAY_SECONDS)
        return await self._post_once(body)

    async def _post_once(self, body: Mapping[str, Any]) -> dict[str, Any]:
        client = self._client or httpx.AsyncClient(timeout=self._timeout)
        try:
            response = await client.post(
                INTERACTIONS_URL,
                json=body,
                # A header, never `?key=`. Gemini accepts the key in the query
                # string, and a URL carrying a credential ends up in logs, in
                # shell history and in pasted terminal output -- a leak that
                # outlives the process.
                headers={"x-goog-api-key": self._api_key, "content-type": "application/json"},
            )
        except httpx.HTTPError as exc:
            raise ModelError(f"gemini request failed: {type(exc).__name__}") from exc
        finally:
            if self._client is None:
                await client.aclose()

        if response.status_code >= 400:
            raise _error_for(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ModelError("gemini returned a body that is not JSON") from exc
        if not isinstance(payload, dict):
            raise ModelError(f"gemini returned {type(payload).__name__}, expected an object")
        return payload


def _error_for(response: httpx.Response) -> ModelError:
    """Classify a failure, from the body rather than from the status line.

    The recording is why. A key that is not valid comes back **400
    INVALID_ARGUMENT** with `reason: API_KEY_INVALID`, and 400 is otherwise what
    a request this code built wrong looks like -- so a status-code check would
    file a dead credential as a bug in the request builder. The two go to
    different people, which is the same argument `core` makes for keeping its six
    outcomes apart.

    And the body is a JSON *array*: `[{"error": {...}}]`. Reading `.get("error")`
    off the parsed body finds nothing, so the real message is lost exactly when
    somebody needs it.
    """
    error = _error_object(response)
    reason = _reason(error)
    message = str(error.get("message") or response.text[:200])

    if reason == "API_KEY_INVALID" or response.status_code in (401, 403):
        return LLMAuthError(f"gemini rejected the credential: {message}")
    if response.status_code == 429 or error.get("status") == "RESOURCE_EXHAUSTED":
        return RateLimited(
            f"gemini rate limit: {message}", retry_after=_retry_after(response)
        )
    if response.status_code == 404:
        # A model the endpoint lists and the documentation calls stable can still
        # answer 404 here. Treated as "try the next one" rather than as a dead
        # turn, because that is what the chain is for -- and reported as its own
        # cause, because unlike a rate limit it will never clear by itself.
        return ModelUnavailable(f"gemini has no such model for this key: {message}")
    if response.status_code >= 500:
        # Only a server-side fault is worth repeating. A 4xx that reaches here is
        # a request this code built wrong, and sending it again changes nothing
        # but the latency.
        return ServerError(f"gemini HTTP {response.status_code}: {message}")
    return ModelError(f"gemini HTTP {response.status_code}: {message}")


def _error_object(response: httpx.Response) -> dict[str, Any]:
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


def _reason(error: Mapping[str, Any]) -> str:
    for detail in error.get("details") or []:
        if isinstance(detail, Mapping) and detail.get("reason"):
            return str(detail["reason"])
    return ""


def _retry_after(response: httpx.Response) -> int | None:
    """`Retry-After`, in whole seconds.

    An int, not a float, and not only because the no-float gate says so: the
    header is defined as delay-seconds or an HTTP date, and the date form is not
    a delay this code can use without a calendar. Returning None for it is
    honest -- there is no number here -- where a parsed 0.0 would read as "retry
    immediately".
    """
    raw = response.headers.get("retry-after")
    try:
        return int(raw) if raw else None
    except ValueError:
        return None
