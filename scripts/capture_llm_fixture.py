"""Record a real Gemini Interactions API exchange into a fixture file.

    uv run python scripts/capture_llm_fixture.py text
    uv run python scripts/capture_llm_fixture.py tools
    uv run python scripts/capture_llm_fixture.py tool_result   # writes TWO files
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

## Why there is a two-step scenario

For a while every recording here was a *first* round, and the request shape that
matters most had none: the one that carries a `function_call` step back. That gap
is why a defect survived a review. A reviewer reasoned that a thought signature
belongs to the model that produced it and should be dropped when the client
degrades to another model, which reads well, and there was no recording to
contradict it. Three real turns then died on `400 Request contains an invalid
argument` -- always the ones that degraded on round two, never round one, because
round two is the first request with a `function_call` in it.

`tool_result` records that request -- and writes **two** files from one live first
round: the request as it should be sent, and the same request with the thought
step removed. Both go out with the same model, the same call id and the same
result, so the difference between the 200 and the 400 is one step and the 400 is
attributable rather than merely coincident.

One invocation, two files, deliberately. Capturing the halves separately is what
the first attempt did, and it needed a second live first round -- so the pair also
differed by its call id, and a pair that differs in two things demonstrates
nothing. The pair is the unit; there is no flag for half of it.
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

# A tool result in the shape the tool layer really returns, written out by hand
# for the same circularity reason as the definition above.
QUOTE_RESULT = json.dumps(
    {
        "as_of": "2026-08-17T12:00:00+00:00",
        "data_quality": {"coverage": "1/1", "stale": []},
        "quotes": [
            {
                "symbol": "BTCUSDT",
                "price": "61251.30",
                "as_of": "2026-08-17T12:00:00+00:00",
            }
        ],
    }
)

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
    "tool_result": {
        "prompt": "What is BTCUSDT trading at right now?",
        "tools": [QUOTE_TOOL],
        "why": (
            "the second round of a tool turn; pins the shape that carries a "
            "function_call and its thought step back, which is what a first-round "
            "recording cannot show"
        ),
        # Needs a live first round: the call id and the signature it sends back are
        # the provider's, and inventing either is the circularity this file avoids.
        "two_step": True,
    },
}


def build_request(scenario: str, model: str) -> dict[str, Any]:
    """The first request of a scenario. For `tool_result` that is round one."""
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


def build_second_round(
    scenario: str, model: str, first: Any, *, drop_signature: bool
) -> dict[str, Any]:
    """Round two, from what round one actually returned.

    `drop_signature` omits the thought step and changes nothing else, which is the
    whole design of the pair: two files whose requests differ by one step, so the
    400 is attributable rather than merely recorded.
    """
    thoughts: list[dict[str, Any]] = []
    call: dict[str, Any] | None = None
    for step in first.get("steps") or []:
        if not isinstance(step, dict):
            continue
        kind = step.get("type")
        if kind == "thought" or (kind is None and "signature" in step):
            thoughts.append(dict(step))
        elif kind == "function_call" and call is None:
            call = dict(step)

    if call is None:
        raise SystemExit(
            "round one did not ask for a tool, so there is no second round to "
            f"record (status {first.get('status')!r}). Run it again."
        )
    if not thoughts and not drop_signature:
        raise SystemExit(
            "round one sent no thought step, so the accepted shape cannot be "
            "recorded from it. Run it again."
        )

    steps: list[dict[str, Any]] = [
        {"type": "user_input", "content": [{"type": "text", "text": SCENARIOS[scenario]["prompt"]}]}
    ]
    if not drop_signature:
        steps.extend(thoughts)
    steps.append(
        {
            "type": "function_call",
            "id": call["id"],
            "name": call["name"],
            "arguments": dict(call.get("arguments") or {}),
        }
    )
    steps.append(
        {
            "type": "function_result",
            "call_id": call["id"],
            "name": call["name"],
            "result": [{"type": "text", "text": QUOTE_RESULT}],
        }
    )

    body = build_request(scenario, model)
    body["input"] = steps
    return body


def post(body: dict[str, Any], key: str, timeout: int) -> tuple[int, Any]:
    import httpx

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


@dataclass(frozen=True)
class Exchange:
    """One request and what came back, ready to be written."""

    name: str
    why: str
    status: int
    request: dict[str, Any]
    response: Any


def resolve_key(bad_key: bool) -> str:
    key = BAD_KEY if bad_key else get_settings().llm_api_key
    if not key:
        raise SystemExit(
            "LLM_API_KEY is empty. Set it in .env, or pass --bad-key to capture the "
            "authentication failure, which needs no valid credential."
        )
    return key


def capture(scenario: str, model: str, *, bad_key: bool, timeout: int) -> list[Exchange]:
    """Run the scenario and return every exchange worth writing.

    A list rather than one tuple, because `tool_result` is a pair and the pair is
    what carries the meaning -- see the module docstring. The request travels with
    its response rather than being rebuilt by the caller: rebuilding was harmless
    while every scenario was one deterministic request, and is wrong the moment a
    request depends on a live response, because it would file round one's body
    beside round two's answer.
    """
    key = resolve_key(bad_key)
    body = build_request(scenario, model)
    print(f"POST {ENDPOINT}  model={model} scenario={scenario}")
    status, payload = post(body, key, timeout)

    if bad_key:
        return [
            Exchange(
                "api_key_invalid.json",
                "a rejected credential; pins that a bad key is 400, not 401",
                status,
                body,
                payload,
            )
        ]
    if not SCENARIOS[scenario].get("two_step"):
        return [
            Exchange(
                f"interaction_{scenario}.json", SCENARIOS[scenario]["why"], status, body, payload
            )
        ]
    if status >= 400:
        # Report round one's failure as itself rather than writing it under a
        # two-step name. Nothing can be built on it, and a first-round rejection
        # filed in the file that documents a second-round shape would be worse than
        # no recording -- it would look like the answer to a question it never asked.
        raise SystemExit(
            f"round one failed with HTTP {status}, so there is no second round to "
            f"record: {json.dumps(payload)[:300]}"
        )

    first = payload
    out: list[Exchange] = []
    # The accepted request first, then the same request minus its thought step.
    # One `first` for both, so the two differ by exactly that step.
    #
    # Nothing is written until both are in hand, and `expect` is why. A capture that
    # runs out of quota mid-pair used to overwrite two good recordings with two
    # rate-limit bodies, which is the worst outcome available: a fixture named for
    # an accepted shape whose contents are a refusal still loads, still parses, and
    # asserts the opposite of what it claims. A failed capture must leave the last
    # good one alone.
    for name, why, drop, expect in (
        ("interaction_tool_result.json", SCENARIOS[scenario]["why"], False, 200),
        (
            "function_call_without_signature.json",
            "the same second round with the thought step removed and nothing else "
            "changed; pins that an unsigned function_call is 400, which is why the "
            "client keeps signatures across a model switch",
            True,
            400,
        ),
    ):
        second = build_second_round(scenario, model, first, drop_signature=drop)
        print(f"POST {ENDPOINT}  model={model} scenario={scenario} round=2 drop={drop}")
        status, payload = post(second, key, timeout)
        if status != expect:
            raise SystemExit(
                f"expected HTTP {expect} for {name} and got {status}. Nothing written. "
                f"{json.dumps(payload)[:300]}"
            )
        out.append(Exchange(name, why, status, second, payload))
    return out


def write_fixture(
    path: Path,
    *,
    scenario: str,
    model: str,
    status: int,
    request: dict[str, Any],
    response: Any,
    key_used: str,
    why: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = {
        "_fixture": "one captured Gemini Interactions exchange: request, then response",
        "provider": "gemini",
        "api": "interactions",
        "endpoint": ENDPOINT,
        "model": model,
        "scenario": scenario,
        # `why` is decided by the caller, beside the filename it belongs to. It was
        # a conditional here, and a stale one: `argparse` constrains `scenario` to
        # `SCENARIOS`, so `if scenario in SCENARIOS else "auth failure"` never chose
        # its second branch and the committed 400 recording ended up headed "a turn
        # that answers in text". A flag decides both the name and the reason, so
        # deciding them in one place is what keeps them from disagreeing again.
        "why": why,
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
    ap.add_argument(
        "--out",
        default=None,
        # Refused rather than applied to the first of two: the pair's files are
        # named in `capture` beside the reason each exists, and one `--out` cannot
        # name both. A flag that silently covered half a pair would be worse than
        # one that is not accepted.
        help="write to this path instead of the default name; single-file scenarios only",
    )
    args = ap.parse_args(argv)

    # The names the tests read. One of them was `unauthorized.json`, which no test
    # ever opened, so re-capturing left the real fixture stale beside a fresh orphan
    # -- and the recording is the only thing keeping the decoder honest about a
    # provider that answers 400 for a dead key.
    exchanges = capture(
        args.scenario, args.model, bad_key=args.bad_key, timeout=args.timeout
    )
    if args.out and len(exchanges) > 1:
        raise SystemExit(
            f"{args.scenario!r} writes {len(exchanges)} files and --out names one. "
            "Drop it, or capture a single-file scenario."
        )

    for exchange in exchanges:
        write_fixture(
            Path(args.out) if args.out else FIXTURE_DIR / exchange.name,
            scenario=args.scenario,
            model=args.model,
            status=exchange.status,
            request=exchange.request,
            response=exchange.response,
            key_used="deliberately invalid" if args.bad_key else "as configured",
            why=exchange.why,
        )
    # A non-2xx is an observation, not a failure of the capture: the error body
    # is exactly what the client has to decode, and recording it is the point.
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
