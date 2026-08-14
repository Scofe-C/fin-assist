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

The threshold it marks with is the alert-side table, which is stricter than a
display table should be. That is deliberate for now: the alert table is the only
one transcribed (`domain/staleness.py` says so outright, and says the display-side
three-tier degradation belongs to the frontend), and erring strict on a *label*
means greying something that could have been shown. The reverse error would be
presenting a stale price as current. Loosen when the display table lands with the
frontend that renders it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from psycopg import AsyncConnection
from redis.asyncio import Redis

from app.domain import staleness
from app.domain.money import serialize
from app.store import alerts as alert_store
from app.store import instruments as instrument_store
from app.store import lastprice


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

    def as_json(self) -> dict[str, object]:
        return {
            "coverage": f"{self.answered}/{self.requested}",
            "stale": list(self.stale),
            "unresolved": list(self.unresolved),
        }


@dataclass(frozen=True, slots=True)
class Quote:
    """One instrument's last price, or the fact that there isn't one."""

    display_symbol: str
    exchange: str
    currency: str
    price: str | None
    as_of: datetime | None
    stale: bool
    unavailable_reason: str | None = None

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

    quotes: list[Quote] = []
    stale: list[str] = []
    ages: list[datetime] = []

    for requested in symbols:
        instrument = resolved.get(requested)
        if instrument is None:
            continue

        stored = await lastprice.get(client, instrument.id)
        if stored is None:
            quotes.append(
                Quote(
                    display_symbol=instrument.display_symbol,
                    exchange=instrument.exchange,
                    currency=instrument.currency,
                    price=None,
                    as_of=None,
                    stale=False,
                    unavailable_reason="no last price (cold cache, or the key aged out)",
                )
            )
            continue

        max_age = staleness.alert_max_age_seconds(instrument.exchange)
        age_seconds = int((moment - stored.as_of).total_seconds())
        is_stale = age_seconds > max_age
        if is_stale:
            stale.append(instrument.display_symbol)
        ages.append(stored.as_of)

        quotes.append(
            Quote(
                display_symbol=instrument.display_symbol,
                exchange=instrument.exchange,
                currency=instrument.currency,
                price=serialize(stored.price),
                as_of=stored.as_of,
                stale=is_stale,
                unavailable_reason=(
                    f"{age_seconds}s old, past the {max_age}s threshold for {instrument.exchange}"
                    if is_stale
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
