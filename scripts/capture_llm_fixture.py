"""Record a real Gemini Interactions API exchange into a fixture file.

    uv run python scripts/capture_llm_fixture.py text
    uv run python scripts/capture_llm_fixture.py tools
    uv run python scripts/capture_llm_fixture.py text --bad-key   # -> api_key_invalid.json

THIS IS NOT A GATE. It makes a network call and spends free-tier quota, so it is
never added to check_all.py or to CI, and CI makes no network access at all.

It exists for the reason `capture_ws_fixture.py` exists, and the reason is not
tidiness: a hand-authored fixture proves only that the decoder matches the format
we believed in, and cannot discover that we believed wrong. Unit 4 paid for that
lesson -- the captured Finnhub frames are what exposed a defect rejecting 85% of
one provider's trades, which no unit test could have seen. The Interactions API
is new enough that the published documentation does not pin every field this
client has to read, so nothing is decoded until a real response is on disk.

**This script builds its request by hand and imports nothing from
`app/agent/llm/`.** That is deliberate. A capture script that used the client
would record whatever the client already believes, which is precisely the
circularity the recording is supposed to break.

Three fields are recorded so they can be settled by arithmetic rather than by
assumption, because reading them wrong is silent:

  * whether `total_input_tokens` already includes `total_cached_tokens`
  * whether `total_thought_tokens` is inside `total_output_tokens` or beside it
  * what a turn that wants a tool actually reports in `status`

Each file is one exchange: a header line, the request we sent, then the response
verbatim. The request is recorded too because the decoder is only half the
contract -- the other half is that this request shape was accepted.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.settings import get_settings  # noqa: E402

FIXTURE_DIR = REPO_ROOT / "fixtures" / "providers" / "gemini"
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"

# The one place a bad credential is spelled out, so a reader can tell an
# accidental leak from a deliberately invalid string.
BAD_KEY = "invalid-key-for-fixture-capture"

SYSTEM = (
    "You are a personal finance assistant. Every number you write must come from "
    "a tool result in this conversation."
)

# A tool definition in the provider's shape, written out rather than generated
# from the registry -- see the module docstring on circularity.
QUOTE_TOOL: dict[str, Any] = {
    "type": "function",
    "name": "get_quote",
    "description": (
        "Get the latest known price for one or more instruments, by ticker symbol. "
        "Call this whenever the answer depends on a current price."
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
}

SCENARIOS: dict[str, dict[str, Any]] = {
    "text": {
        "prompt": "In one sentence, what is a stop-loss order?",
        "tools": [],
        "why": "a turn that answers in text; pins status, usage and the text step",
    },
    "tools": {
        "prompt": "What is BTCUSDT trading at right now?",
        "tools": [QUOTE_TOOL],
        "why": "a turn that wants a tool; pins the function_call step and its id",
    },
}


def build_request(scenario: str, model: str) -> dict[str, Any]:
    spec = SCENARIOS[scenario]
    body: dict[str, Any] = {
        "model": model,
        "system_instruction": SYSTEM,
        "input": spec["prompt"],
        # Our own `message` table is the record of the conversation, and a stored
        # interaction would be a second copy of the user's data living on the
        # free tier. Off in the capture too, so the recording matches production.
        "store": False,
        "generation_config": {"thinking_level": "low", "max_output_tokens": 1024},
    }
    if spec["tools"]:
        body["tools"] = spec["tools"]
        body["generation_config"]["tool_choice"] = "auto"
    return body


def capture(scenario: str, model: str, *, bad_key: bool, timeout: int) -> tuple[int, Any]:
    import httpx

    key = BAD_KEY if bad_key else get_settings().llm_api_key
    if not key:
        raise SystemExit(
            "LLM_API_KEY is empty. Set it in .env, or pass --bad-key to capture the "
            "authentication failure, which needs no valid credential."
        )

    body = build_request(scenario, model)
    print(f"POST {ENDPOINT}  model={model} scenario={scenario}")
    # The key travels in a header, never in the query string. Gemini accepts
    # `?key=`, and a URL carrying a credential is a secret that ends up in logs,
    # shell history and pasted terminal output -- a leak that outlives the
    # process. `capture_ws_fixture.py` redacts for the same reason.
    response = httpx.post(
        ENDPOINT,
        json=body,
        headers={"x-goog-api-key": key, "content-type": "application/json"},
        timeout=timeout,
    )
    try:
        payload = response.json()
    except ValueError:
        payload = {"_unparseable_body": response.text[:2000]}
    print(f"HTTP {response.status_code}")
    return response.status_code, payload


def write_fixture(
    path: Path,
    *,
    scenario: str,
    model: str,
    status: int,
    request: dict[str, Any],
    response: Any,
    key_used: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = {
        "_fixture": "one captured Gemini Interactions exchange: request, then response",
        "provider": "gemini",
        "api": "interactions",
        "endpoint": ENDPOINT,
        "model": model,
        "scenario": scenario,
        # `argparse` constrains `scenario` to `SCENARIOS`, so the old
        # `if scenario in SCENARIOS else "auth failure"` never chose its second
        # branch -- which is how the committed 400 recording ended up headed "a
        # turn that answers in text". What the capture is *for* is the credential,
        # not the prompt it happened to send.
        "why": "a rejected credential; pins that a bad key is 400, not 401"
        if key_used == "deliberately invalid"
        else SCENARIOS[scenario]["why"],
        "http_status": status,
        "credential": key_used,
        "captured_at": datetime.now(UTC).isoformat(),
        "provisional": False,
        "note": (
            "Captured from the live endpoint. Do not tidy, reorder or reformat: "
            "these bytes are the contract the decoder is tested against. Line 2 is "
            "the request that was accepted; line 3 is the response verbatim."
        ),
    }
    blob = json.dumps(response, ensure_ascii=False)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(header, ensure_ascii=False) + "\n")
        handle.write(json.dumps(request, ensure_ascii=False) + "\n")
        handle.write(blob + "\n")
    print(f"wrote {_display(path)}")
    _report_usage(response)


def _report_usage(response: Any) -> None:
    """Print the token arithmetic, because it is what settles two open questions.

    `total_tokens` balances against its parts under exactly one reading of "does
    input already include cached", and under exactly one reading of "are thinking
    tokens inside output". Deciding that by reading documentation and then writing
    a test from the same reading would enshrine the guess; this prints the numbers
    so the decoder can be written against arithmetic that closes.
    """
    usage = response.get("usage") if isinstance(response, dict) else None
    if not isinstance(usage, dict):
        print("no usage object in the response; the decoder cannot be settled from this one")
        return
    print("\nusage as reported:")
    for key in sorted(usage):
        print(f"  {key} = {usage[key]!r}")
    parts = ("total_input_tokens", "total_output_tokens", "total_thought_tokens",
             "total_tool_use_tokens", "total_cached_tokens")
    got = {k: usage.get(k) for k in parts if isinstance(usage.get(k), int)}
    total = usage.get("total_tokens")
    if isinstance(total, int) and got:
        summed = sum(got.values())
        print(f"\n  sum of parts = {summed}, total_tokens = {total}, difference = {total - summed}")
        print("  a difference equal to total_cached_tokens means input already includes it")


def _display(path: Path) -> str:
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(REPO_ROOT))
    except ValueError:
        return str(resolved)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scenario", choices=tuple(SCENARIOS))
    ap.add_argument("--model", default="gemini-3.7-flash")
    ap.add_argument(
        "--bad-key",
        action="store_true",
        # 400, not 401, and the wrong number here is not a typo worth shrugging
        # at: the whole reason this flag exists is that the status code does not
        # identify a dead credential, so help text repeating "401" argues against
        # the recording it produces.
        help="send a deliberately invalid key and record the 400 INVALID_ARGUMENT",
    )
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    status, payload = capture(
        args.scenario, args.model, bad_key=args.bad_key, timeout=args.timeout
    )

    # The name the tests read. It was `unauthorized.json`, which no test has ever
    # opened, so re-capturing left the real fixture stale beside a fresh orphan --
    # and the recording is the only thing keeping the decoder honest about a
    # provider that answers 400 for a dead key.
    name = "api_key_invalid.json" if args.bad_key else f"interaction_{args.scenario}.json"
    out = Path(args.out) if args.out else FIXTURE_DIR / name
    write_fixture(
        out,
        scenario=args.scenario,
        model=args.model,
        status=status,
        request=build_request(args.scenario, args.model),
        response=payload,
        key_used="deliberately invalid" if args.bad_key else "as configured",
    )
    # A non-2xx is an observation, not a failure of the capture: the error body
    # is exactly what the client has to decode, and recording it is the point.
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
