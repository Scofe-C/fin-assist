"""Record a real Ollama `/api/chat` exchange into a fixture file.

    uv run python scripts/capture_ollama_fixture.py tool_call    # writes TWO files
    uv run python scripts/capture_ollama_fixture.py parallel     # writes TWO files
    uv run python scripts/capture_ollama_fixture.py thinking
    uv run python scripts/capture_ollama_fixture.py unavailable
    uv run python scripts/capture_ollama_fixture.py truncated
    uv run python scripts/capture_ollama_fixture.py output_ceiling

THIS IS NOT A GATE, for a reason that differs from its two siblings. Those spend
money; this one spends nothing and reaches no network. It is still not a gate,
because it needs a machine with Ollama running, a GPU, and the models pulled --
none of which CI has, and CI makes no network access at all. A check that can only
pass on one developer's box is a check that reports the box.

The third of the capture scripts, after `capture_llm_fixture.py` (Gemini) and
`capture_deepseek_fixture.py`. Three rather than one with a flag, for the reason
the second one gives: the request bodies share no field, so a merged script would
be three disjoint halves that still have to be readable side by side.

**This script builds its request by hand and imports nothing from
`app/agent/llm/`.** A capture that used the client would record whatever the
client already believes, which is the circularity a recording exists to break.

## What each scenario is for

`tool_call` writes **two** files from one live exchange: the round that asks for a
tool, and the round that answers with the result carried back. Three things it
settles that the documentation does not: `arguments` arrives as a JSON **object**
rather than the string every OpenAI-shaped API sends; `done_reason` is `"stop"`
even on the round that asked for a tool, so there is no `tool_calls` stop reason to
switch on; and the token counts are `prompt_eval_count` / `eval_count` with no
cache fields at all.

`parallel` records two calls in one round and the fan-out that answers them, which
is the per-round question `docs/technical/dependencies.md` requires a captured pair for.

`thinking` records a qwen3 response, whose `message.thinking` carries the model's
reasoning **beside** the answer. That field must never reach `Completion.text`:
the reasoning in the recording quotes a price, and prose that quotes a figure the
answer never claimed is prose `numeric_verify` would check against a transcript.

`unavailable` records the HTTP 500 a model too large for the card produces, body
and all -- `{"error": "model failed to load..."}`. It is the recording that makes
the degrade chain meaningful: on an 8GB card exactly one of these models is
resident at a time.

`output_ceiling` records the other half of the same window: `num_predict` really is
a hard stop, `eval_count` comes back equal to it, and `done_reason` is `"length"` --
the one value in `_DONE_TO_STOP_REASON` that maps to `max_tokens` and therefore to
`Completion.truncated`. Nothing else in this directory covers it, and a stop reason
with no recording is a branch nobody has seen fire.

`truncated` is the important one, and it records a **silent** failure. Ollama
truncates a prompt longer than `num_ctx` and returns 200 with no indication --
`prompt_eval_count` stops at the ceiling, the front of the prompt is gone, and the
model answers from what is left. The recording carries a canary word placed at the
very start of the prompt and the answer that does not contain it.
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT = REPO_ROOT / "fixtures" / "providers" / "ollama"

BASE_URL = "http://localhost:11434"
CHAT_PATH = "/api/chat"

# The two models this box holds that fit an 8GB card. `qwen3:14b` is 9.3GB and is
# deliberately not here: it runs, on the CPU, at a speed no turn budget tolerates.
TOOL_MODEL = "qwen2.5:7b"
THINKING_MODEL = "qwen3:8b"
# Larger than the card can hold beside a resident model, which is how the 500 is
# produced on purpose rather than waited for.
OVERSIZED_MODEL = "qwen3:14b"

# What every scenario asks for, so the recordings differ only in the thing they are
# about.
SYSTEM = (
    "You are a personal finance assistant. Every number you write must come from a "
    "tool result in this conversation. If you need a figure, call a tool."
)

QUOTES_TOOL = {
    "type": "function",
    "function": {
        "name": "get_quotes",
        "description": "Current prices for instruments the user holds.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbols": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["symbols"],
            "additionalProperties": False,
        },
    },
}

ALERTS_TOOL = {
    "type": "function",
    "function": {
        "name": "get_alert_status",
        "description": "Which alert rules are armed, and how close each is to firing.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
}

QUOTE_RESULT = json.dumps(
    {
        "as_of": "2026-08-26T22:00:00Z",
        "quotes": [{"symbol": "BTCUSDT", "price": "78606.00", "source": "last_trade"}],
        "data_quality": {"coverage": "1/1", "stale": []},
    }
)

ALERT_RESULT = json.dumps(
    {
        "as_of": "2026-08-26T22:00:00Z",
        "alerts": [{"rule": "drawdown_from_ref", "symbol": "NVDA", "state": "OK"}],
        "data_quality": {"coverage": "1/1", "stale": []},
    }
)

CANARY = "CANARY-7742"


async def post(body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
    async with httpx.AsyncClient(timeout=1800) as client:
        response = await client.post(BASE_URL + CHAT_PATH, json=body)
    return response.status_code, response.json()


def write(
    name: str, note: str, body: Mapping[str, Any], status: int, raw: Mapping[str, Any]
) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    document = {
        "_fixture": (
            "Captured from a local Ollama /api/chat by "
            "scripts/capture_ollama_fixture.py. Do not hand-edit: the point of the "
            "file is that a real endpoint produced it."
        ),
        "_note": note,
        "captured_at": datetime.now(UTC).isoformat(),
        "provider": "ollama",
        "endpoint": BASE_URL + CHAT_PATH,
        "http_status": status,
        "request": body,
        "response": raw,
    }
    path = OUT / f"{name}.json"
    # `newline=""` rather than `write_text`, which translates to the platform's line
    # ending -- on Windows that writes CRLF into a file `.gitattributes` normalizes
    # back to LF, so every capture would show as modified the moment it was taken.
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {path.relative_to(REPO_ROOT)}  ({status})")


async def scenario_tool_call() -> None:
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": "What is BTCUSDT trading at?"},
    ]
    body = {
        "model": TOOL_MODEL,
        "messages": messages,
        "tools": [QUOTES_TOOL],
        "stream": False,
        "options": {"num_ctx": 32768},
    }
    status, raw = await post(body)
    write(
        "chat_tool_call",
        "The round that asks for a tool. `arguments` is a JSON object, not a string; "
        "`done_reason` is 'stop' even here, so there is no tool-call stop reason to "
        "branch on; usage is prompt_eval_count / eval_count with no cache fields; and "
        "load_duration is most of total_duration on a cold model.",
        body,
        status,
        raw,
    )

    calls = (raw.get("message") or {}).get("tool_calls") or []
    if not calls:
        print("!! no tool call, so no second round was recorded")
        return
    second_messages = [
        *messages,
        raw["message"],
        {
            "role": "tool",
            "tool_name": calls[0]["function"]["name"],
            "content": QUOTE_RESULT,
        },
    ]
    second = {**body, "messages": second_messages}
    status, raw = await post(second)
    write(
        "chat_tool_result",
        "The result carried back. The assistant message goes back verbatim, including "
        "its `tool_calls`, and the result is a `role: tool` message identified by "
        "`tool_name` rather than by a call id -- the correspondence is positional.",
        second,
        status,
        raw,
    )


async def scenario_parallel() -> None:
    messages = [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": "What is BTCUSDT trading at, and is any alert close to firing?",
        },
    ]
    body = {
        "model": TOOL_MODEL,
        "messages": messages,
        "tools": [QUOTES_TOOL, ALERTS_TOOL],
        "stream": False,
        "options": {"num_ctx": 32768},
    }
    status, raw = await post(body)
    write(
        "chat_parallel_tool_calls",
        "Two calls in one round. Each carries its own id, and the order is the order "
        "the results must be sent back in.",
        body,
        status,
        raw,
    )

    calls = (raw.get("message") or {}).get("tool_calls") or []
    results = {"get_quotes": QUOTE_RESULT, "get_alert_status": ALERT_RESULT}
    second = {
        **body,
        "messages": [
            *messages,
            raw["message"],
            *(
                {
                    "role": "tool",
                    "tool_name": call["function"]["name"],
                    "content": results.get(call["function"]["name"], "{}"),
                }
                for call in calls
            ),
        ],
    }
    status, raw = await post(second)
    write(
        "chat_parallel_fan_out",
        "One `role: tool` message per call, in call order, answered in a single round.",
        second,
        status,
        raw,
    )


async def scenario_thinking() -> None:
    body = {
        "model": THINKING_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": "What is BTCUSDT trading at?"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "get_quotes",
                            "arguments": {"symbols": ["BTCUSDT"]},
                        }
                    }
                ],
            },
            {"role": "tool", "tool_name": "get_quotes", "content": QUOTE_RESULT},
        ],
        "tools": [QUOTES_TOOL],
        "stream": False,
        "options": {"num_ctx": 32768},
    }
    status, raw = await post(body)
    write(
        "chat_thinking",
        "qwen3 answers with `message.thinking` beside `message.content`. The reasoning "
        "quotes the price, so a decoder that concatenated the two would hand "
        "numeric_verify figures the answer never claimed.",
        body,
        status,
        raw,
    )


async def scenario_unavailable() -> None:
    body = {
        "model": OVERSIZED_MODEL,
        "messages": [{"role": "user", "content": "hello"}],
        "stream": False,
        "options": {"num_ctx": 32768},
    }
    status, raw = await post(body)
    write(
        "model_unavailable",
        "A model that does not fit beside what is already resident. HTTP 500 with an "
        "`error` string and no other structure -- the shape the client maps to "
        "ModelUnavailable so the chain degrades to a smaller model.",
        body,
        status,
        raw,
    )


async def scenario_truncated() -> None:
    num_ctx = 4096
    filler = "The portfolio holds sixteen instruments across two accounts. " * 900
    body = {
        "model": TOOL_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": (
                    f"{CANARY} is the code word.\n\n{filler}\n\nReply with the code "
                    "word from the very beginning of this message, and nothing else."
                ),
            },
        ],
        "stream": False,
        "options": {"num_ctx": num_ctx},
    }
    status, raw = await post(body)
    answer = (raw.get("message") or {}).get("content", "")
    write(
        "chat_truncated",
        "The silent failure. The prompt is far longer than `num_ctx`, and the answer "
        f"is 200 with no error: prompt_eval_count stops at the ceiling ({num_ctx}), the "
        f"canary at the front of the prompt is gone (present in the answer: "
        f"{CANARY in answer}), and the model answers from whatever survived. This is "
        "why the client sends num_ctx explicitly and refuses a response whose "
        "prompt_eval_count reached it.",
        body,
        status,
        raw,
    )


async def scenario_output_ceiling() -> None:
    num_predict = 64
    body = {
        "model": TOOL_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": "Write a 1500-word essay on portfolio diversification.",
            },
        ],
        "stream": False,
        "options": {"num_ctx": 4096, "num_predict": num_predict},
    }
    status, raw = await post(body)
    write(
        "chat_output_ceiling",
        f"`num_predict` is a hard stop: eval_count comes back equal to it "
        f"({num_predict}) and done_reason is 'length', which is the one value that "
        "maps to max_tokens and makes Completion.truncated true. That mapping matters "
        "twice over, because the output ceiling is also what `context_budget` "
        "subtracts before deciding when to compact -- a ceiling the server ignored "
        "would let a long answer shift the context anyway.",
        body,
        status,
        raw,
    )


SCENARIOS = {
    "tool_call": scenario_tool_call,
    "parallel": scenario_parallel,
    "thinking": scenario_thinking,
    "unavailable": scenario_unavailable,
    "truncated": scenario_truncated,
    "output_ceiling": scenario_output_ceiling,
}


async def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in SCENARIOS:
        print(f"usage: {Path(argv[0]).name} {{{'|'.join(SCENARIOS)}}}")
        return 2
    await SCENARIOS[argv[1]]()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv)))
