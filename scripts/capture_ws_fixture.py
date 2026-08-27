"""Record real frames from a provider's websocket into a fixture file.

    uv run python scripts/capture_ws_fixture.py binance --frames 40
    uv run python scripts/capture_ws_fixture.py finnhub --symbols AAPL --frames 40
    uv run python scripts/capture_ws_fixture.py finnhub --bad-key    # auth failure

THIS IS NOT A GATE. It opens a network connection, so it is never added to
check_all.py or to CI, and CI makes no network access at all. It exists because
a hand-authored fixture proves only that the decoder matches the format we
believed in; it cannot discover that we believed wrong. The captured file is
what the decoder tests assert against, so if the provider's real frames differ
from the published schema, the test fails and the decoder is what changes.

Frames are written exactly as received, one per line, under a header line
carrying where they came from and when. Nothing is reordered and nothing is
prettified: a fixture that has been tidied up no longer contains whatever made
it worth recording.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.providers.binance import BinanceQuoteProvider  # noqa: E402
from app.settings import get_settings  # noqa: E402

FIXTURE_ROOT = REPO_ROOT / "fixtures" / "providers"

DEFAULT_SYMBOLS = {
    "binance": ["BTCUSDT"],
    "finnhub": ["AAPL"],
}


def build_provider(name: str, *, bad_key: bool):
    if name == "binance":
        return BinanceQuoteProvider()
    if name == "finnhub":
        from app.providers.finnhub import FinnhubQuoteProvider

        token = "invalid-key-for-fixture-capture" if bad_key else get_settings().finnhub_api_key
        if not token:
            raise SystemExit(
                "FINNHUB_API_KEY is empty. Set it in .env, or pass --bad-key to capture "
                "the authentication-failure frames, which need no valid credential."
            )
        return FinnhubQuoteProvider(token=token)
    raise SystemExit(f"unknown provider {name!r}; expected 'binance' or 'finnhub'")


class HandshakeRejected(Exception):
    """The socket never opened. Recorded as a fixture in its own right.

    An invalid Finnhub token does not produce an error frame -- the HTTP
    upgrade is refused with 401 and there is nothing to receive. So the
    "auth failure fixture" for this provider cannot be a list of frames; it is
    the status code, which is the only thing there is to observe.
    """

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


async def capture(
    provider,
    symbols: list[str],
    frames: int,
    timeout_seconds: int,
) -> list[str]:
    from websockets.asyncio.client import connect
    from websockets.exceptions import InvalidStatus

    endpoint = provider.endpoint()
    print(f"connecting to {_redact(endpoint)}")

    try:
        return await _drain(connect, endpoint, provider, symbols, frames, timeout_seconds)
    except InvalidStatus as exc:
        raise HandshakeRejected(exc.response.status_code, exc.response.reason_phrase) from exc


async def _drain(connect, endpoint, provider, symbols, frames, timeout_seconds) -> list[str]:
    captured: list[str] = []
    async with connect(endpoint) as ws:
        for frame in provider.subscribe_frames(symbols):
            await ws.send(frame)
            print(f"sent: {frame}")

        while len(captured) < frames:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=timeout_seconds)
            except TimeoutError:
                print(f"no frame for {timeout_seconds}s; stopping at {len(captured)}")
                break
            except Exception as exc:  # noqa: BLE001  a closed socket is a result too
                print(f"socket ended after {len(captured)} frames: {type(exc).__name__}: {exc}")
                break
            if isinstance(raw, bytes | bytearray):
                raw = bytes(raw).decode("utf-8", errors="replace")
            captured.append(raw)
            print(f"  [{len(captured):>3}] {raw[:110]}")

    return captured


def _redact(endpoint: str) -> str:
    """Never print a token, including into a terminal someone will paste."""
    head, _, _ = endpoint.partition("token=")
    return head + "token=***" if _ else endpoint


def write_fixture(path: Path, provider_name: str, endpoint: str, frames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = {
        "_fixture": "captured websocket frames, verbatim and unsorted",
        "provider": provider_name,
        "endpoint": _redact(endpoint),
        "captured_at": datetime.now(UTC).isoformat(),
        "frames": len(frames),
        "provisional": False,
        "note": (
            "Captured from the live endpoint. Do not tidy, reorder or reformat: "
            "these bytes are the contract the decoder is tested against."
        ),
    }
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(header) + "\n")
        for frame in frames:
            handle.write(frame.replace("\n", " ") + "\n")
    print(f"\nwrote {len(frames)} frame(s) to {_display(path)}")


def _display(path: Path) -> str:
    """Relative to the repo when it is inside it, absolute otherwise.

    relative_to raises rather than falling back, so a --out given as a relative
    path used to crash here -- after the file had already been written, which
    is the confusing half: the capture succeeded and the script exited 1.
    """
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(REPO_ROOT))
    except ValueError:
        return str(resolved)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("provider", choices=("binance", "finnhub"))
    ap.add_argument("--symbols", nargs="+", default=None)
    ap.add_argument("--frames", type=int, default=40)
    ap.add_argument("--timeout", type=int, default=30, help="seconds to wait for one frame")
    ap.add_argument("--bad-key", action="store_true", help="finnhub: capture an auth failure")
    ap.add_argument("--out", default=None, help="output path; defaults under fixtures/providers/")
    args = ap.parse_args(argv)

    provider = build_provider(args.provider, bad_key=args.bad_key)
    symbols = args.symbols or DEFAULT_SYMBOLS[args.provider]
    default_name = "auth_failure.jsonl" if args.bad_key else "trades.jsonl"
    out = Path(args.out) if args.out else FIXTURE_ROOT / args.provider / default_name

    try:
        frames = asyncio.run(capture(provider, symbols, args.frames, args.timeout))
    except HandshakeRejected as exc:
        # Not a failed capture: the refusal is the observation. Recorded so the
        # decoder side can be tested against a real status code rather than an
        # assumed one, and so a provider that later starts answering in-band
        # instead shows up as a changed fixture.
        record = FIXTURE_ROOT / args.provider / "handshake_rejected.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(
            json.dumps(
                {
                    "_fixture": "the websocket handshake was refused; no frames exist",
                    "provider": provider.name,
                    "endpoint": _redact(provider.endpoint()),
                    "captured_at": datetime.now(UTC).isoformat(),
                    "status": exc.status,
                    "reason": exc.detail,
                    "credential": "deliberately invalid" if args.bad_key else "as configured",
                    "provisional": False,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"handshake refused: {exc}")
        print(f"wrote {_display(record)}")
        return 0

    if not frames:
        print("captured nothing; leaving any existing fixture alone")
        return 1

    write_fixture(out, provider.name, provider.endpoint(), frames)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
