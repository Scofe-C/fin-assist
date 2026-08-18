"""Record real REST responses from the bar and FX providers into fixtures.

    uv run python scripts/capture_bar_fixture.py binance_rest
    uv run python scripts/capture_bar_fixture.py frankfurter
    uv run python scripts/capture_bar_fixture.py all

THIS IS NOT A GATE. It makes network calls, so it is never in check_all.py and
CI makes none. It exists because a hand-written fixture proves only that the
decoder matches the format we believed in.

The klines capture deliberately asks for a window ending *now*, so the last
candle in the file is genuinely in progress. That is the shape closed_only()
exists to drop, and capturing a tidy closed window would leave the guard with
nothing real to prove.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.providers import binance_rest, frankfurter  # noqa: E402
from app.providers.base import rest_client  # noqa: E402

FIXTURE_ROOT = REPO_ROOT / "fixtures" / "providers"

HEADER = (
    "Captured from the live endpoint by scripts/capture_bar_fixture.py. Do not "
    "hand-edit: the point of the file is that a real provider produced it."
)


async def capture_binance(client: Any) -> list[Path]:
    today = datetime.now(UTC).date()
    start = today - timedelta(days=5)

    written = [
        await record(
            client,
            "binance_rest",
            "klines_btcusdt",
            binance_rest.KLINES_URL,
            binance_rest.kline_params(
                "BTCUSDT", _midnight_ms(start), int(datetime.now(UTC).timestamp() * 1000)
            ),
            note=(
                "Six daily klines for BTCUSDT, the last of which is TODAY and "
                "therefore in progress: its close is the current price and its "
                "high, low and volume are incomplete. Prices are quoted as "
                "strings here, which is why Binance alone could never have "
                "caught the .json() float defect."
            ),
        ),
        await record(
            client,
            "binance_rest",
            "klines_invalid_symbol",
            binance_rest.KLINES_URL,
            binance_rest.kline_params("NOTAPAIR", _midnight_ms(start), _midnight_ms(today)),
            note=(
                "An unknown symbol. The status and the body are the whole "
                "observation: it is not an empty list, so a caller cannot read "
                "a typo as an instrument with no history."
            ),
        ),
    ]
    return written


async def capture_frankfurter(client: Any) -> list[Path]:
    end = datetime.now(UTC).date()
    start = end - timedelta(days=9)
    return [
        await record(
            client,
            "frankfurter",
            "rates_eur_usd",
            frankfurter.rates_url(start, end),
            frankfurter.rates_params("EUR", ["USD"]),
            note=(
                "Ten calendar days with EUR as the base, so the rate is USD per "
                "EUR and nothing has to be inverted. Two things this file "
                "proves: the rates are JSON numbers rather than strings, and "
                "weekends are simply absent."
            ),
        )
    ]


async def record(
    client: Any,
    provider: str,
    name: str,
    url: str,
    params: dict[str, Any],
    *,
    note: str,
) -> Path:
    """One request to one file, body stored exactly as received."""
    response = await client.get(url, params=params)
    try:
        body = json.loads(response.text)
    except json.JSONDecodeError:
        body = response.text

    directory = FIXTURE_ROOT / provider
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.json"
    path.write_text(
        json.dumps(
            {
                "_fixture": HEADER,
                "_note": note,
                "captured_at": datetime.now(UTC).isoformat(),
                "provider": provider,
                "url": url,
                "params": params,
                "http_status": response.status_code,
                "response": body,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {path.relative_to(REPO_ROOT)}  (HTTP {response.status_code})")
    return path


def _midnight_ms(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() * 1000)


async def run(target: str) -> int:
    async with rest_client() as client:
        if target in ("binance_rest", "all"):
            await capture_binance(client)
        if target in ("frankfurter", "all"):
            await capture_frankfurter(client)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("binance_rest", "frankfurter", "all"))
    args = parser.parse_args(argv)
    return asyncio.run(run(args.target))


if __name__ == "__main__":
    raise SystemExit(main())
