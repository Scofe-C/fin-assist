"""Record a real DeepSeek chat-completions exchange into a fixture file.

    uv run python scripts/capture_deepseek_fixture.py tool_call    # writes TWO files
    uv run python scripts/capture_deepseek_fixture.py parallel     # writes TWO files
    uv run python scripts/capture_deepseek_fixture.py bad_key

THIS IS NOT A GATE. It makes a network call and spends real money -- this
provider has no free tier -- so it is never added to check_all.py or to CI, and CI
makes no network access at all.

The sibling of `capture_llm_fixture.py`, which is Gemini's despite its generic
name. Two scripts rather than one with a flag: the request bodies share no field,
so a merged script would be two disjoint halves in one file, and the halves would
have to stay readable side by side anyway. Renaming the older one would break the
references to it in `ARCHITECTURE.md` and in `gemini.py` for no gain.

It exists for the reason `capture_ws_fixture.py` exists, and the reason is not
tidiness: a hand-authored fixture proves only that the decoder matches the format
we believed in, and cannot discover that we believed wrong. Unit 6e paid for that
twice -- once when the captured frames revealed a thought signature that must be
resent, and again when a *missing* recording let a reviewer reason that signature
away and cost three runs their answer.

**This script builds its request by hand and imports nothing from
`app/agent/llm/`.** A capture script that used the client would record whatever
the client already believes, which is exactly the circularity the recording is
supposed to break.

## What each scenario is for

`tool_call` writes **two** files from one live first round: the round that asks
for a tool, and then a round two carrying the result back **with
`reasoning_content` removed**. That pairing is the point. The equivalent probe
against Gemini returns 400 when its per-round field is dropped; here it returns
200, so the two providers have opposite contracts and both are measured rather
than argued. A reader tempted to unify the clients has the counter-example on
disk.

`parallel` records two tool calls in one round and the fan-out that answers them:
one `role: tool` message per `tool_call_id`, which is the reverse of the single
user message Anthropic requires. Recorded with two calls specifically, because
"one call worked so two will" is the shape of belief that let the signature defect
survive a review.

`bad_key` records the 401. Its `code` is `invalid_request_error` -- the same
string a *valid* key with an unknown model reports as its `type` -- which is why
the client classifies on `type` and never on `code`.

Each file is one exchange: a header line, the request we sent, then the response
verbatim. The request is recorded too, because the decoder is only half the
contract; the other half is that this request shape was accepted.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.settings import get_settings  # noqa: E402

FIXTURE_DIR = REPO_ROOT / "fixtures" / "providers" / "deepseek"
ENDPOINT = "https://api.deepseek.com/chat/completions"

# The one place a bad credential is spelled out, so a reader can tell an
# accidental leak from a deliberately invalid string.
BAD_KEY = "sk-invalid-key-for-fixture-capture"

SYSTEM = (
    "You are a personal finance assistant. Every number you write must come from "
    "a tool result in this conversation."
)

# Tool definitions in the provider's shape, written out rather than generated from
# the registry -- see the module docstring on circularity.
QUOTE_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_quote",
        "description": (
            "Get the latest known price for one or more instruments, by ticker "
            "symbol. Call this whenever the answer depends on a current price."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "symbols": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Ticker symbols, for example BTCUSDT or AAPL.",
                }
            },
            "required": ["symbols"],
        },
    },
}

ONE_SYMBOL_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_quote",
        "description": "Get the latest known price for one instrument, by ticker symbol.",
        "parameters": {
            "type": "object",
            "properties": {"symbol": {"type": "string"}},
            "required": ["symbol"],
        },
    },
}


def quote_result(symbol: str, price: str) -> str:
    """A tool result in the shape the tool layer really returns, written out by
    hand for the same circularity reason as the definitions above."""
    return json.dumps(
        {
            "as_of": "2026-08-17T12:00:00+00:00",
            "data_quality": {"coverage": "1/1", "stale": []},
            "quotes": [
                {"symbol": symbol, "price": price, "as_of": "2026-08-17T12:00:00+00:00"}
            ],
        }
    )


@dataclass(frozen=True, slots=True)
class Exchange:
    """One request and the response it got, plus what the file is evidence of."""

    name: str
    note: str
    request: dict[str, Any]
    status: int
    response: Any


def write(exchange: Exchange) -> Path:
    """One exchange to one file, with a header saying what it proves."""
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    path = FIXTURE_DIR / f"{exchange.name}.json"
    path.write_text(
        json.dumps(
            {
                "_fixture": (
                    "Captured from the live DeepSeek chat-completions API by "
                    "scripts/capture_deepseek_fixture.py. Do not hand-edit: the "
                    "point of the file is that a real endpoint produced it."
                ),
                "_note": exchange.note,
                "captured_at": datetime.now(UTC).isoformat(),
                "provider": "deepseek",
                "endpoint": ENDPOINT,
                "http_status": exchange.status,
                "request": exchange.request,
                "response": exchange.response,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def post(client: Any, key: str, body: dict[str, Any]) -> tuple[int, Any]:
    response = client.post(
        ENDPOINT,
        json=body,
        headers={"authorization": f"Bearer {key}", "content-type": "application/json"},
    )
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, {"_non_json_body": response.text[:2000]}


def expect(status: int, wanted: int, label: str) -> None:
    """Refuse to write a fixture that does not show what it exists to show.

    A rate limit or a transient fault mid-scenario would otherwise overwrite a
    good recording with a refusal, and the file would still look like a capture.
    Learned from doing it: a 429 between the two halves of a pair replaced both
    with error bodies.
    """
    if status != wanted:
        raise SystemExit(f"{label}: expected HTTP {wanted}, got {status}; nothing written")


def scenario_tool_call(client: Any, key: str, model: str) -> list[Path]:
    """One live first round, then round two with `reasoning_content` removed.

    Two files from one round, deliberately. Capturing the halves separately needs
    a second live first round, so the pair would also differ by its call id -- and
    a pair differing in two things demonstrates nothing.
    """
    first = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": "What is BTCUSDT trading at?"},
        ],
        "tools": [QUOTE_TOOL],
        "tool_choice": "auto",
        "max_tokens": 512,
        "stream": False,
    }
    status, body = post(client, key, first)
    expect(status, 200, "round one")
    message = body["choices"][0]["message"]
    calls = message.get("tool_calls") or []
    if not calls:
        raise SystemExit("the model answered without asking for a tool; run it again")

    written = [
        write(
            Exchange(
                name="chat_tool_call",
                note=(
                    "The round that asks for a tool. Three things this settles: "
                    "`arguments` is a JSON string rather than an object, "
                    "`finish_reason` is 'tool_calls', and `reasoning_tokens` sits "
                    "inside `completion_tokens` (prompt + completion == total)."
                ),
                request=first,
                status=status,
                response=body,
            )
        )
    ]

    stripped = {k: v for k, v in message.items() if k != "reasoning_content"}
    second = {
        **first,
        "messages": [
            *first["messages"],
            stripped,
            {
                "role": "tool",
                "tool_call_id": calls[0]["id"],
                "content": quote_result("BTCUSDT", "61251.30"),
            },
        ],
    }
    status, body = post(client, key, second)
    expect(status, 200, "round two without reasoning_content")
    written.append(
        write(
            Exchange(
                name="chat_tool_result_no_reasoning",
                note=(
                    "Round two, carrying the assistant message back WITHOUT its "
                    "`reasoning_content`, accepted with HTTP 200. This is the "
                    "measured contrast with Gemini, where omitting the equivalent "
                    "per-round field is 400 INVALID_ARGUMENT. Two providers, "
                    "opposite contracts, both measured. Also the first recording "
                    "with a cache hit, which is what settles that `prompt_tokens` "
                    "already includes the cached tokens."
                ),
                request=second,
                status=status,
                response=body,
            )
        )
    )
    return written


def scenario_parallel(client: Any, key: str, model: str) -> list[Path]:
    """Two tool calls in one round, and the fan-out that answers them."""
    first = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": SYSTEM + " Call get_quote once per symbol, in parallel.",
            },
            {"role": "user", "content": "What are AAPL and BTCUSDT trading at? Fetch both."},
        ],
        "tools": [ONE_SYMBOL_TOOL],
        "tool_choice": "auto",
        "max_tokens": 512,
        "stream": False,
    }
    status, body = post(client, key, first)
    expect(status, 200, "parallel round one")
    message = body["choices"][0]["message"]
    calls = message.get("tool_calls") or []
    if len(calls) < 2:
        raise SystemExit(f"wanted two parallel calls, got {len(calls)}; run it again")

    written = [
        write(
            Exchange(
                name="chat_parallel_tool_calls",
                note=(
                    "Two tool calls in one assistant message. Recorded because a "
                    "single call cannot show whether results fan out or are batched."
                ),
                request=first,
                status=status,
                response=body,
            )
        )
    ]

    messages = [*first["messages"], message]
    for index, call in enumerate(calls):
        symbol = json.loads(call["function"]["arguments"])["symbol"]
        messages.append(
            {
                "role": "tool",
                "tool_call_id": call["id"],
                "content": quote_result(symbol, f"{index + 1}.00"),
            }
        )
    second = {**first, "messages": messages}
    status, body = post(client, key, second)
    expect(status, 200, "parallel fan-out")
    written.append(
        write(
            Exchange(
                name="chat_parallel_fan_out",
                note=(
                    "One `role: tool` message per `tool_call_id`, accepted with "
                    "HTTP 200. The reverse of Anthropic's rule, which requires "
                    "every result of a round inside a single user message -- see "
                    "`ToolResultMessage`. This is what makes the difference a "
                    "measurement rather than a style choice."
                ),
                request=second,
                status=status,
                response=body,
            )
        )
    )
    return written


def scenario_bad_key(client: Any, _key: str, model: str) -> list[Path]:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "hello"}],
        "max_tokens": 8,
        "stream": False,
    }
    status, payload = post(client, BAD_KEY, body)
    expect(status, 401, "bad key")
    return [
        write(
            Exchange(
                name="api_key_invalid",
                note=(
                    "A rejected credential is HTTP 401 with "
                    "`type: authentication_error` -- and `code: "
                    "invalid_request_error`, which is also what an unknown model's "
                    "`type` is. That collision is why the client classifies on "
                    "`type` and never on `code`. Gemini answers 400 for the same "
                    "condition, so neither client can classify on the status line "
                    "alone."
                ),
                request=body,
                status=status,
                response=payload,
            )
        )
    ]


SCENARIOS = {
    "tool_call": scenario_tool_call,
    "parallel": scenario_parallel,
    "bad_key": scenario_bad_key,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=sorted(SCENARIOS))
    parser.add_argument("--model", default="deepseek-v4-flash")
    args = parser.parse_args(argv)

    import httpx

    key = get_settings().deepseek_llm_api_key
    if not key and args.scenario != "bad_key":
        print("DEEPSEEK_LLM_API_KEY is not set; see .env.example", file=sys.stderr)
        return 2

    with httpx.Client(timeout=90) as client:
        for path in SCENARIOS[args.scenario](client, key, args.model):
            print(f"wrote {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
