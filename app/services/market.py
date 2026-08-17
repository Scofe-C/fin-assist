"""Read-side DTOs for the agent tools: quotes and alert status.

The layer that exists so tools contain no logic. A tool validates arguments,
calls one of these, and serializes; every judgement about what the data means --
which prices are stale, how much of the request could be answered, what `as_of`
to claim for the whole thing -- is made here, once, and the same DTO is what a
REST endpoint and a report will read later.

## The envelope is the contract

Every result carries top-level `as_of` and `data_quality`. Those two fields are
the difference between a model that can say "your last price is four minutes old"
and one that quotes a stale number with total confidence, and there is no way for
a model to infer either from the numbers themselves.

`as_of` for a multi-instrument answer is the **oldest** contributing timestamp,
not the newest. It answers "how current is this answer", and an answer is only as
current as its weakest part; taking the newest would let one fresh quote vouch for
four stale ones. Each row keeps its own `as_of` as well, so nothing is lost by
being conservative at the top.

## Staleness here labels, it never withholds

`stale` is a display concept -- grey it out, still show it -- while
`INSUFFICIENT_DATA` is an alerting state that stops the machine. This module is
on the display side of that line: it marks and it reports, and it never drops a
price for being old.

It used to mark with the *alert* table, because that was the only one
transcribed, and this docstring said to loosen it when the display table landed.
It has landed -- valuation needed it -- so `freshness` is now the display-side
answer and `stale` is derived from it rather than computed against a second
table. One threshold source, so a quote cannot come back `stale: true` beside
`freshness: "fresh"`, which is the kind of self-contradiction a model reading a
tool result has no way to resolve.

## The fallback, and why absence needed a durable source

The Redis last-price key expires at `alert_max_age_seconds(exchange) * 3` --
ninety seconds for crypto. So without a second source a quote goes from fresh to
*absent* within two minutes of the streamer stopping, and the display rule's
third tier ("too old to present as current; here is the last known price") could
never fire: it has to print a price and there would be nothing to print.

So a missing key degrades to the most recent `minute_bar` close, and `source`
says which happened. That distinction is not cosmetic. A tick from a second ago
and a bar that closed twenty minutes ago are different claims, and a model
answering "what is BTC at" is owed the difference exactly as much as a page is.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TypedDict

from psycopg import AsyncConnection
from redis.asyncio import Redis

from app.domain import staleness
from app.domain.money import serialize
from app.domain.types import PricePoint
from app.store import alerts as alert_store
from app.store import bars as bar_store
from app.store import instruments as instrument_store
from app.store import lastprice


class DataQualityOut(TypedDict):
    """The wire shape of `DataQuality`, declared beside the serializer.

    Same convention and same reason as `services/chat.ChatAnswerOut`: a `TypedDict`
    rather than a Pydantic model, so every DTO in this layer stays a frozen
    dataclass with an `as_json()`, and the declaration sits in the file that
    produces it. What it buys is that an endpoint returning a DTO puts a real schema
    in `openapi.json` -- a handler annotated `-> dict` passes the drift gate and
    still hands the frontend `unknown`.

    `coverage` is a **count string** ("2/3"), not a ratio. The frontend compares it
    as a string on purpose, because parsing it would put a number parse outside
    `lib/money.ts`.

    `Quote` and `QuoteResult` have no declaration yet: no endpoint returns them, and
    a wire type nothing reads is the contract 7a learned not to ship. Whichever
    endpoint gets there first declares them here, this way.
    """

    coverage: str
    stale: list[str]
    unresolved: list[str]


@dataclass(frozen=True, slots=True)
class DataQuality:
    """How much of what was asked for could actually be answered.

    `coverage` is a fraction rendered as a string ("3/5") rather than a ratio,
    because "three of the five you asked about" is the fact, and a model reading
    0.6 has to reconstruct it. `stale` and `unresolved` are lists of the symbols
    concerned -- a count would tell the model something was wrong without telling
    it what to say.
    """

    requested: int
    answered: int
    stale: tuple[str, ...] = ()
    unresolved: tuple[str, ...] = ()

    def as_json(self) -> DataQualityOut:
        return {
            "coverage": f"{self.answered}/{self.requested}",
            "stale": list(self.stale),
            "unresolved": list(self.unresolved),
        }


@dataclass(frozen=True, slots=True)
class Quote:
    """One instrument's last price, or the fact that there isn't one.

    `freshness` is one of `domain/staleness.DISPLAY_FRESHNESS` and is the field to
    read: four states, where `unavailable` means the price is too old to present
    as current and `missing` means there is no price at all. `stale` is the older
    boolean, kept because the tool result's shape is a contract the model has been
    prompted against, and derived from `freshness` so the two cannot disagree.

    `source` is `live` for a tick out of Redis and `last_bar` for the close of the
    most recent minute bar. `None` when there is no price.
    """

    display_symbol: str
    exchange: str
    currency: str
    price: str | None
    as_of: datetime | None
    freshness: str
    source: str | None = None
    unavailable_reason: str | None = None

    @property
    def stale(self) -> bool:
        return self.freshness in (staleness.STALE, staleness.UNAVAILABLE)

    def as_json(self) -> dict[str, object]:
        return {
            "symbol": self.display_symbol,
            "exchange": self.exchange,
            "currency": self.currency,
            # Absent stays absent. A price of zero would be a claim about the
            # market; null is a claim about our knowledge, and only one of those
            # is true when Redis is cold.
            "price": self.price,
            "as_of": self.as_of.isoformat() if self.as_of else None,
            "freshness": self.freshness,
            "source": self.source,
            "stale": self.stale,
            "unavailable_reason": self.unavailable_reason,
        }


@dataclass(frozen=True, slots=True)
class QuoteResult:
    quotes: tuple[Quote, ...]
    data_quality: DataQuality
    as_of: datetime | None

    def as_json(self) -> dict[str, object]:
        return {
            "as_of": self.as_of.isoformat() if self.as_of else None,
            "data_quality": self.data_quality.as_json(),
            "quotes": [q.as_json() for q in self.quotes],
        }


async def price_points(
    conn: AsyncConnection,
    client: Redis,
    instrument_ids: Sequence[int],
) -> dict[int, PricePoint]:
    """The best price available per instrument, and where it came from.

    Redis first; one batched `minute_bar` query for whatever Redis could not
    answer. The batching matters because the portfolio caller values every holding
    at once, and a per-instrument round trip would be a query per position.

    Shared by `get_quotes` and `services/portfolio` deliberately. The fallback is
    a judgement about what counts as a usable price, and two copies of it would
    eventually disagree -- at which point the quote a page shows and the quote a
    valuation used would differ, which is precisely the disagreement the
    "one calculation, three consumers" rule exists to make impossible.

    Returns `PricePoint`, a `domain/` type carrying Decimals. The serialization to
    strings happens once per consumer at its own JSON boundary, not here: a
    valuation needs to multiply these, and handing it strings would mean parsing
    them back.
    """
    live: dict[int, PricePoint] = {}
    for instrument_id in instrument_ids:
        stored = await lastprice.get(client, instrument_id)
        if stored is not None:
            live[instrument_id] = PricePoint(
                price=stored.price, as_of=stored.as_of, source="live"
            )

    cold = [i for i in instrument_ids if i not in live]
    fallback = await bar_store.last_close(conn, cold)
    for instrument_id, (bucket, close) in fallback.items():
        live[instrument_id] = PricePoint(price=close, as_of=bucket, source="last_bar")
    return live


async def get_quotes(
    conn: AsyncConnection,
    client: Redis,
    symbols: list[str],
    *,
    now: datetime | None = None,
) -> QuoteResult:
    """Last price for each requested symbol, labelled with its age.

    A symbol that does not resolve and a symbol with no price are different
    outcomes and are reported differently: the first is in `unresolved` (the user
    may have typed it wrong), the second comes back as a quote with a null price
    and a reason (the feed is the problem). Collapsing them would send someone to
    check a spelling when the streamer is down.
    """
    moment = now or datetime.now(UTC)
    resolved = await instrument_store.resolve_symbols(conn, symbols)
    points = await price_points(conn, client, [i.id for i in resolved.values()])

    quotes: list[Quote] = []
    stale: list[str] = []
    ages: list[datetime] = []

    for requested in symbols:
        instrument = resolved.get(requested)
        if instrument is None:
            continue

        point = points.get(instrument.id)
        if point is None:
            quotes.append(
                Quote(
                    display_symbol=instrument.display_symbol,
                    exchange=instrument.exchange,
                    currency=instrument.currency,
                    price=None,
                    as_of=None,
                    freshness=staleness.MISSING,
                    source=None,
                    unavailable_reason=(
                        "no last price: the cache is cold and no minute bar has ever "
                        "closed for this instrument"
                    ),
                )
            )
            continue

        age_seconds = int((moment - point.as_of).total_seconds())
        freshness = staleness.display_freshness(instrument.exchange, age_seconds)
        threshold = staleness.display_max_age_seconds(instrument.exchange)
        if freshness != staleness.FRESH:
            stale.append(instrument.display_symbol)
        ages.append(point.as_of)

        quotes.append(
            Quote(
                display_symbol=instrument.display_symbol,
                exchange=instrument.exchange,
                currency=instrument.currency,
                price=serialize(point.price),
                as_of=point.as_of,
                freshness=freshness,
                source=point.source,
                unavailable_reason=(
                    f"{age_seconds}s old, past the {threshold}s threshold for "
                    f"{instrument.exchange}"
                    if freshness != staleness.FRESH
                    else None
                ),
            )
        )

    unresolved = tuple(s for s in symbols if s not in resolved)
    return QuoteResult(
        quotes=tuple(quotes),
        data_quality=DataQuality(
            requested=len(symbols),
            answered=sum(1 for q in quotes if q.price is not None),
            stale=tuple(stale),
            unresolved=unresolved,
        ),
        as_of=min(ages) if ages else None,
    )


@dataclass(frozen=True, slots=True)
class AlertStatus:
    display_symbol: str
    rule_key: str
    state: str
    since: datetime | None
    fired_today: int
    last_reason: str | None

    def as_json(self) -> dict[str, object]:
        return {
            "symbol": self.display_symbol,
            "rule": self.rule_key,
            "state": self.state,
            "since": self.since.isoformat() if self.since else None,
            "fired_today": self.fired_today,
            "last_reason": self.last_reason,
        }


@dataclass(frozen=True, slots=True)
class AlertStatusResult:
    alerts: tuple[AlertStatus, ...]
    available: bool
    data_quality: DataQuality
    as_of: datetime

    def as_json(self) -> dict[str, object]:
        return {
            "as_of": self.as_of.isoformat(),
            # `available` is not the same as `len(alerts) == 0`, and the pair is
            # the whole reason this field exists: "no alert has ever been
            # evaluated" and "every alert is quiet" are opposite answers to "is
            # anything wrong", and a bare empty list reads as the reassuring one.
            "available": self.available,
            "data_quality": self.data_quality.as_json(),
            "alerts": [a.as_json() for a in self.alerts],
        }


async def get_alert_status(
    conn: AsyncConnection, user_id: int, *, now: datetime | None = None
) -> AlertStatusResult:
    """Every instrument-scoped alert this user has, with its current state."""
    moment = now or datetime.now(UTC)
    views = await alert_store.user_alert_view(conn, user_id)

    alerts = tuple(
        AlertStatus(
            display_symbol=v.display_symbol,
            rule_key=v.rule_key,
            state=v.state,
            since=v.condition_met_since,
            fired_today=v.fire_count_today,
            last_reason=v.last_reason,
        )
        for v in views
    )
    # An alert frozen in INSUFFICIENT_DATA is not a working alert, and counting it
    # as answered would let a wholly blind system report full coverage.
    usable = sum(1 for a in alerts if a.state != "INSUFFICIENT_DATA")
    return AlertStatusResult(
        alerts=alerts,
        available=bool(views),
        data_quality=DataQuality(requested=len(alerts), answered=usable),
        as_of=moment,
    )
