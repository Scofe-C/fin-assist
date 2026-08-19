"""REST polling: daily bars and FX rates. The I/O the two daily jobs do.

Scoped by `instrument_alias`, not by watchlist: an instrument is worth a daily
bar because we can price it, and `watchlist` holds one row today (see Part 5 of
the Unit 11 plan for why it stays that way).

Two rules the whole module is built around.

**`through` is yesterday for bars and today for rates**, and the two must not be
merged. For a *bar*, `daily_bucket` is UTC, so the day is enqueued at 00:00 UTC --
20:00 ET, twenty-one hours before the US close. Never writing today's date drops
Binance's in-progress candle and Alpaca's partial session bar by construction, and
means "which market has closed?" needs no answer, which is the only honest posture
in a codebase with no `market_clock`.

A daily reference *rate* is not a candle and has no partial state: the ECB fixes
once per working day and Frankfurter serves that fixing from the moment it appears.
So `yesterday()` was not conservatism there, it was a day of latency for nothing --
measured at 14:58 UTC on 2026-08-18, where today's EUR/USD was already published at
1.1576 and every foreign holding was being valued at yesterday's 1.1593. `fx_through`
is the separate rule, and `rate_observed_at` exists because end-of-day is an honest
`as_of` for a settled date and a future timestamp for the current one.

**A provider failing is a partial success.** One symbol 500ing must not discard
the bars that arrived, and the job must not retry the half that worked. Failures
come back named in the result and the caller logs them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from psycopg import AsyncConnection

from app.logging_setup import get_logger
from app.providers import alpaca, binance_rest, frankfurter
from app.providers.base import RAW, ProviderBar, rest_client
from app.services.partitions import uncovered_months
from app.settings import get_settings
from app.store import fx as fx_store
from app.store import instruments as instrument_store
from app.store import users as user_store
from app.store.bars import DailyBar, LatestClose, latest_daily, upsert_daily_bars

log = get_logger(__name__)

# One name per bar source, matching `instrument_alias.src`. An alias for a
# provider absent here is skipped and said so, rather than failing the run --
# capability before data, the same ordering `services/alerts` uses.
BAR_FETCHERS = {
    binance_rest.NAME: binance_rest.fetch_daily_bars,
    alpaca.NAME: alpaca.fetch_daily_bars,
}

# The same registry for minute bars, and a **separate** one rather than a second entry per
# source: the two have different signatures on purpose. A daily fetcher takes dates and a
# minute fetcher takes instants with a half-open end, because a caller of the second means
# one UTC day and an inclusive 23:59 end is an off-by-one minute nothing would notice.
#
# Nothing scheduled reads this. `1D` needs one settled session rather than a continuous
# feed, so the writer is `scripts/backfill_minute_bars.py`; a nightly job writing 8,000
# rows for a chart nobody may open is a cost with no asked-for benefit. Registered here
# anyway so the backfill walks a registry rather than a hard-coded provider -- the lesson
# Unit 19 recorded when `backfill_daily_bars` had grown its own single-provider copy.
MINUTE_FETCHERS = {
    binance_rest.NAME: binance_rest.fetch_minute_bars,
    alpaca.NAME: alpaca.fetch_minute_bars,
}

# How far back to reach for an instrument that has no bars yet, and for one whose
# last bar is older than that. Not a backfill: three years is what
# scripts/backfill_daily_bars.py is for. A week means a worker down over a long
# weekend catches up on its own.
CATCHUP_DAYS = 7

# The FX window. Frankfurter publishes business days only, so a two-week request
# covers any single holiday closure and costs one call.
FX_LOOKBACK_DAYS = 14


class PartitionGapError(RuntimeError):
    """A bar's month has no partition. Refused rather than written.

    Letting the row land in DEFAULT is not a soft failure: it makes that month's
    real partition uncreatable afterwards. See services/partitions.
    """


@dataclass(slots=True)
class PollResult:
    written: int = 0
    skipped: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures


def yesterday(now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(UTC).date() - timedelta(days=1)


def fx_through(now: datetime | None = None) -> date:
    """How far forward to ask an FX provider for rates: **today**, not yesterday.

    A different day rule from `yesterday()` and deliberately not sharing it, because
    the two answer different questions. A daily *bar* for today does not exist until
    the session closes, so asking for it gets a partial candle or nothing. A daily
    reference *rate* for today is published mid-session and is final when it appears:
    the ECB fixes once per working day and Frankfurter serves it from that moment.

    Measured rather than reasoned about, which is what settled it. At 14:58 UTC on
    2026-08-18 `GET /v1/latest?base=EUR&symbols=USD` answered
    `{"date":"2026-08-18","rate":1.1576}` while `fx_rate`'s newest row was
    2026-08-17 at 1.1593 -- so `through = yesterday()` was refusing a published rate
    that was already available, and every foreign-currency holding was valued one
    publication late.

    This is the third calendar stand-in for the absent `market_clock`, and it goes
    with the other two when that module lands. It is listed separately in
    ARCHITECTURE.md's cross-block table for the reason the others are: aliasing them
    to one name would imply they move together, and this one is precisely the case
    where they do not.
    """
    return (now or datetime.now(UTC)).astimezone(UTC).date()


def bar_end_of_day(day: date) -> datetime:
    """The instant a bar for `day` covers up to, for a provider that gives none."""
    return datetime.combine(day, time(23, 59, 59), tzinfo=UTC)


def rate_observed_at(day: date, now: datetime | None = None) -> datetime:
    """When a rate for `day` was true, never later than the moment we asked.

    `bar_end_of_day` alone was fine while `through` was always yesterday, and became
    wrong the moment today entered the window: it would stamp a rate fetched at 15:20
    with an `as_of` of 23:59:59 **today**, a timestamp that has not happened yet.

    ARCHITECTURE's rule is that every price record carries the `as_of` the provider
    gave. Frankfurter gives a date and no time, so end-of-day is the honest reading
    for a settled past date and a lie for the current one. Clamping to now says "this
    was the rate as of when we looked", which is the strongest true claim available.
    """
    return min(bar_end_of_day(day), (now or datetime.now(UTC)).astimezone(UTC))


def source_headers(src: str) -> dict[str, str] | None:
    """The headers this source's requests need, or `None` if its credential is missing.

    `None` is a **skip**, not a failure: a build with no Alpaca key must still poll the
    keyless sources, and it must say why the other one did not run. That is the same
    capability-before-data ordering as an alias with no fetcher, and the same reason
    `check_all.py` prints SKIP distinctly from PASS.

    The credential is read here rather than inside the provider, so `app/providers/` stays
    settings-free -- `stream_sources` makes the same split for the Finnhub token.
    """
    if src != alpaca.NAME:
        return {}
    settings = get_settings()
    if not settings.alpaca_key_id or not settings.alpaca_secret_key:
        return None
    return alpaca.auth_headers(settings.alpaca_key_id, settings.alpaca_secret_key)


async def poll_daily_bars(
    conn: AsyncConnection,
    *,
    through: date | None = None,
    catchup_days: int = CATCHUP_DAYS,
) -> PollResult:
    """Fetch and store every missing daily bar up to `through` (default yesterday)."""
    end = through or yesterday()
    result = PollResult()

    # One client per source rather than one for the run: two sources now need different
    # headers, and a shared client would have to carry both accounts' credentials to
    # every host it talks to.
    for src in sorted(_bar_sources()):
        aliases = await instrument_store.aliases_for(conn, src)
        if not aliases:
            result.skipped.append(f"{src}: no aliases")
            continue
        headers = source_headers(src)
        if headers is None:
            result.skipped.append(f"{src}: no credential configured")
            continue
        async with rest_client(headers=headers) as client:
            await _poll_one_source(conn, client, src, aliases, end, catchup_days, result)

    for src in sorted(await _aliased_sources_without_fetcher(conn)):
        result.skipped.append(f"{src}: no fetcher in this build")

    return result


async def _poll_one_source(
    conn: AsyncConnection,
    client: object,
    src: str,
    aliases: dict[str, int],
    end: date,
    catchup_days: int,
    result: PollResult,
) -> None:
    fetch = BAR_FETCHERS[src]
    # Scoped to this source: how far *its* history reaches. A row from another
    # writer is data, not evidence that this provider has been polled.
    stored = await latest_daily(conn, sorted(aliases.values()), adjust_kind=RAW, src=src)

    for symbol, instrument_id in sorted(aliases.items()):
        start = _resume_from(stored.get(instrument_id), end, catchup_days)
        if start > end:
            continue
        try:
            bars = await fetch(client, symbol, start, end)
        except Exception as exc:  # noqa: BLE001  one symbol must not end the run
            result.failures.append(f"{src}:{symbol}: {exc}")
            continue
        result.written += await write_bars(conn, bars_to_rows(bars, instrument_id, src))


def _resume_from(last: LatestClose | None, end: date, catchup_days: int) -> date:
    """Where to start: the day after the last stored bar, or a bounded catch-up.

    An instrument with no history gets `catchup_days`, not everything the
    provider has -- a nightly job that silently backfills three years is a
    nightly job whose cost nobody predicted.
    """
    floor = end - timedelta(days=catchup_days)
    if last is None:
        return floor
    return max(last.bar_date + timedelta(days=1), floor)


def bars_to_rows(bars: Sequence[ProviderBar], instrument_id: int, src: str) -> list[DailyBar]:
    return [
        DailyBar(
            instrument_id=instrument_id,
            bar_date=bar.bar_date,
            adjust_kind=bar.adjust_kind,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            volume=bar.volume,
            src=src,
            as_of=bar.as_of,
        )
        for bar in bars
    ]


async def write_bars(conn: AsyncConnection, bars: Sequence[DailyBar]) -> int:
    """Refuse a month we do not cover, then upsert."""
    if not bars:
        return 0
    missing = await uncovered_months(conn, "daily_bar", [bar.bar_date for bar in bars])
    if missing:
        months = ", ".join(month.isoformat() for month in missing)
        raise PartitionGapError(
            f"daily_bar has no partition for {months}; "
            "run scripts/backfill_daily_bars.py --extend-partitions first"
        )
    return await upsert_daily_bars(conn, bars)


async def poll_daily_fx(
    conn: AsyncConnection,
    *,
    through: date | None = None,
    lookback_days: int = FX_LOOKBACK_DAYS,
) -> PollResult:
    """Fetch and store rates for every pair the instrument set needs.

    One call per foreign currency, with that currency as `base`, because that is
    the direction `store/fx` is keyed on and valuation asks for. Nothing is
    inverted anywhere.
    """
    end = through or fx_through()
    start = end - timedelta(days=lookback_days)
    result = PollResult()

    quotes = sorted(await user_store.base_currencies(conn))
    foreign = sorted(await instrument_store.active_currencies(conn) - set(quotes))
    if not quotes or not foreign:
        result.skipped.append("no foreign currency to convert")
        return result

    async with rest_client() as client:
        for base in foreign:
            try:
                rates = await frankfurter.fetch_rates(client, base, quotes, start, end)
            except Exception as exc:  # noqa: BLE001  one pair must not end the run
                result.failures.append(f"{frankfurter.NAME}:{base}: {exc}")
                continue
            result.written += await fx_store.upsert_rates(
                conn,
                [
                    fx_store.FxRate(
                        base=rate.base,
                        quote=rate.quote,
                        rate_date=rate.rate_date,
                        rate=rate.rate,
                        src=frankfurter.NAME,
                        as_of=rate_observed_at(rate.rate_date),
                    )
                    for rate in rates
                ],
            )

    return result


def _bar_sources() -> set[str]:
    return set(BAR_FETCHERS)


async def _aliased_sources_without_fetcher(conn: AsyncConnection) -> set[str]:
    """Alias sources this build cannot fetch, so the skip is reported not silent.

    Deliberately excludes the websocket sources: `binance` and `finnhub_ws` are
    quote feeds and were never bar sources, so naming them would be noise.
    """
    cur = await conn.execute(
        """
        SELECT DISTINCT src FROM instrument_alias
        WHERE src LIKE '%%_rest' OR src = 'alpaca'
        """
    )
    return {row["src"] for row in await cur.fetchall()} - _bar_sources()
