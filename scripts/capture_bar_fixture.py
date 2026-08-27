"""Record real REST responses from the bar and FX providers into fixtures.

    uv run python scripts/capture_bar_fixture.py binance_rest
    uv run python scripts/capture_bar_fixture.py frankfurter
    uv run python scripts/capture_bar_fixture.py alpaca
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

from app.providers import alpaca, binance_rest, frankfurter  # noqa: E402
from app.providers.base import rest_client  # noqa: E402
from app.settings import get_settings  # noqa: E402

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


async def capture_alpaca(client: Any) -> list[Path]:
    """Two windows, and the second one is the whole reason this provider needs a fixture.

    The recent window is the shape the nightly poller sees. The **split** window is a pair:
    the same six sessions requested `raw` and `all`, across AAPL's 4:1 on 2020-08-31. Its
    value is that the two files disagree by a factor of four on three of the days and agree
    on the volume, which is what a decoder claiming `adjust_kind` has to get right -- and a
    pair captured from one window in two adjustments differs in exactly the one variable.
    That is the lesson the Gemini two-step scenario paid for: a pair differing in two
    things demonstrates nothing.

    Also captured: the two feeds. `sip` answers a **403** for a window reaching into today
    and 200 for a settled one, which is the distinction the module reads off that message
    -- so both are recorded, because "the consolidated tape is available for history and
    not for today" is a claim about a live endpoint and not a reading of documentation.
    """
    today = datetime.now(UTC).date()
    start, end = alpaca.probe_window(today)
    url = alpaca.BARS_URL.format(symbol="AAPL")
    # `bar_params` clamps `end` to `now - SIP_RECENCY_MARGIN`, which is the whole point of
    # the clamp: that window is the one `sip` answers. This script is the one caller that
    # wants the **refused** window, so the `bars_sip_forbidden` capture below hands the
    # clamp a `now` that puts its ceiling exactly on the unclamped instant -- otherwise the
    # request that used to record a 403 records a 200, and the fixture stops being
    # reproducible by the script that produced it. Not a flag on `bar_params`: a knob on a
    # hot path for one developer tool is worse than one line here.
    unclamped = datetime.combine(end, datetime.max.time(), tzinfo=UTC) + alpaca.SIP_RECENCY_MARGIN
    written = [
        await record(
            client,
            "alpaca",
            "bars_aapl_recent",
            url,
            alpaca.bar_params(start, end, "raw", None, feed=alpaca.FEED_IEX),
            note=(
                "Six calendar days of AAPL daily bars, ending today, on the IEX feed "
                "because the consolidated one refuses a window reaching into today. So "
                "includes weekend days the provider simply omits and -- during a "
                "session -- a bar for a day that has not closed. Prices are JSON "
                "numbers, not strings, and the timestamp is the session's START "
                "(04:00Z in summer, midnight in New York): there is no close time in "
                "the payload at all."
            ),
        )
    ]
    for adjustment in ("raw", "all"):
        written.append(
            await record(
                client,
                "alpaca",
                f"bars_aapl_split_{adjustment}",
                url,
                alpaca.bar_params(date(2020, 8, 26), date(2020, 9, 2), adjustment, None),
                note=(
                    f"AAPL across its 4:1 split on 2020-08-31, adjustment={adjustment}. "
                    "The pair of files differs in exactly one request parameter, which "
                    "is what makes them evidence: raw shows 499.345 falling to 129.11 "
                    "overnight and all shows 120.98 rising to 125.13. The volumes are "
                    "identical on the post-split days and differ before it. Note that "
                    "`all` adjusts for dividends too, so it is a total-return series "
                    "rather than a split-only one."
                ),
            )
        )
    written.append(
        await record(
            client,
            "alpaca",
            "bars_sip_forbidden",
            url,
            alpaca.bar_params(start, end, "raw", None, feed=alpaca.FEED, now=unclamped),
            note=(
                "The consolidated tape asked for a window ending TODAY, and refused: "
                "HTTP 403, and the body says 'recent'. That one word is why the daily "
                "history uses this feed anyway -- the same request for a settled window "
                "answers 200, and bars_aapl_split_raw.json is that request. `get_json` "
                "turns this status into ProviderAuthError, which is deliberately not "
                "caught: falling back to IEX would write two tapes under one `src`. "
                "Captured with the recency clamp bypassed, because the clamp exists to "
                "avoid exactly this refusal -- see the comment at the call site."
            ),
        )
    )
    return written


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
    if target in ("alpaca", "all"):
        # Its own client, because this is the only provider here that authenticates.
        settings = get_settings()
        if not settings.alpaca_key_id or not settings.alpaca_secret_key:
            print("alpaca: ALPACA_KEY_ID / ALPACA_SECRET_KEY are empty; nothing captured")
            return 1
        headers = alpaca.auth_headers(settings.alpaca_key_id, settings.alpaca_secret_key)
        async with rest_client(headers=headers) as client:
            await capture_alpaca(client)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("target", choices=("binance_rest", "frankfurter", "alpaca", "all"))
    args = parser.parse_args(argv)
    return asyncio.run(run(args.target))


if __name__ == "__main__":
    raise SystemExit(main())
