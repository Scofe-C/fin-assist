"""What the streamer publishes about itself, beyond "still turning".

The heartbeat answers "is the process alive". For the streamer that is not the
question worth asking. A websocket that is connected and silent looks exactly
like a healthy process from the outside: the loop turns, the heartbeat lands,
and no price has moved for ten minutes. Block 01 calls this out -- the
streamer's probe has to be last_tick_age, not liveness.

So the streamer publishes a second record, and the probe reads both.
Deliberately a separate key rather than more fields on hb:streamer: "the
process is alive" and "data is arriving" are different facts with different
consequences, and merging them into one record is how you end up unable to
tell a dead process from a dead feed.

One record per *instance*, because there is more than one streamer process. The
key carries the instance and the record does not, which is the same distinction
one level down: two publishers on one key overwrite each other's counters and
the last writer's `source` field wins, so a probe reads a healthy record written
by a process it was not asking about. `instance_of` is the only place a process
name is derived, and it derives it from STREAM_SOURCE rather than accepting one.

Three fields decide whether tick age is even a fault:

  expects_ticks   whether *this* source is supposed to produce a stream at all.
                  A one-shot replay finishing is success. A looping replay or a
                  24/7 crypto socket going quiet is not. Without this flag the
                  probe cannot tell the two apart and has to either cry wolf or
                  say nothing.
  exchanges       which venues constrain it, so a market-hours source can be
                  judged only while one of them is open. Three states and absent
                  is not empty: `None` is a record written before this field
                  existed, `()` is a source no venue constrains, and a tuple is
                  a question for market_clock. `market_open` is the reader.
  started_at      grace. At startup last_tick_at is legitimately absent, and
                  a probe that failed on absence would kill the container
                  before its first tick could arrive -- a restart loop caused
                  entirely by the health check.

The set is the source's own **subscriptions**, not every venue in the database.
The unscoped read is `active_exchanges`, which for the equities feed includes
CRYPTO -- continuous, therefore always open, therefore an equities probe that
answers "in session" at 03:00 UTC and never fires. That shipped as far as a live
container before it was caught, which is why `TickPipeline` intersects with
`aliases_for`, the subscription list itself, rather than taking the wider set.

Every reason `market_open` cannot answer fails open, because a health check that
goes red the day a committed calendar runs out would flap on every container at
once -- and the field being absent is one of those reasons, which is what makes
adding it to a live record safe: a probe deployed ahead of its streamer judges
nothing rather than judging wrongly.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from redis.asyncio import Redis

from app.domain import market_clock
from app.domain.ticks import from_epoch_ms, to_epoch_ms

# The instances a streamer process can be, which is exactly the values STREAM_SOURCE
# accepts. Written out here rather than read off `Settings` with `get_args`, so that
# `app.health` does not import `app.settings`; a test pins the two together, which is
# the seam where a fifth source would otherwise become an un-nameable instance.
INSTANCES: tuple[str, ...] = ("none", "replay", "finnhub", "binance")

KEY_PREFIX = "stream:status:"


def status_key(instance: str) -> str:
    return f"{KEY_PREFIX}{instance}"


def instance_of(source: str) -> str:
    """Which instance a process configured with this STREAM_SOURCE is.

    The identity function, and that is the design decision rather than an accident
    of it. A process's Redis keys are derived from the one setting that already
    decides which feed it opens, so there is no second field to contradict the
    first -- the alternative considered was a free-form STREAM_NAME, and
    STREAM_NAME=equities beside STREAM_SOURCE=finnhub is a lie nothing catches.
    This repo has already written that verdict once: `services/market.Quote.stale`
    and `.simulated` are derived rather than stored, because two fields that can
    disagree eventually do.

    What the derivation costs is worth stating, because it looks like a flaw and is
    the argument: STREAM_SOURCE=none on a live service renames its own keys, so its
    heartbeat goes absent and the probe says "no heartbeat recorded". A free-form
    name would have kept announcing `equities` over a feed that was never opened.

    So this returns its argument, and exists for the membership gate plus one
    documented place where the derivation is written down. Inlining it would break
    nothing except that.
    """
    if source not in INSTANCES:
        raise ValueError(
            f"STREAM_SOURCE={source!r} is not a stream instance; expected one of "
            f"{', '.join(INSTANCES)}"
        )
    return source


@dataclass(frozen=True, slots=True)
class StreamStatus:
    source: str
    expects_ticks: bool
    # The venues this source's own subscriptions sit on, sorted. Three states, and
    # absent is not empty: `None` is a record written before this field existed,
    # `()` is a source no venue constrains (a replay), and a tuple asks the calendar.
    exchanges: tuple[str, ...] | None
    started_at: datetime
    last_tick_at: datetime | None
    accepted: int
    rejected: int
    # `None` for a record written before the outcomes became a partition of three
    # refusals rather than two. Not 0: on a sequenced feed a real 0 says a
    # reconnect has never redelivered, which is a claim worth being able to make.
    duplicates: int | None
    # `None` means the writer predates these fields. Not 0: a real zero and an
    # unpublished counter want opposite responses, and `/metrics` omits a series
    # it cannot read rather than exporting a figure nobody measured.
    rejected_volume: Decimal | None
    rejected_volume_unknown: int | None
    late: int
    unknown_instrument: int
    future_dated: int
    bars_written: int


async def publish(client: Redis, status: StreamStatus, ttl_seconds: int, *, instance: str) -> None:
    """Write this instance's record. `instance` is required, and deliberately so.

    A default would be a second answer to "which process is this", and the whole
    point of `instance_of` is that there is one. See the module docstring.
    """
    key = status_key(instance)
    mapping: dict[str, str] = {
        "source": status.source,
        "expects_ticks": "1" if status.expects_ticks else "0",
        # Sorted, so a set iterated in a different order does not rewrite the field
        # on every beat and make the record look like it changed. Written even when
        # empty, because a reader must be able to tell empty from absent.
        "exchanges": ",".join(status.exchanges or ()),
        "started_at_ms": str(to_epoch_ms(status.started_at)),
        "accepted": str(status.accepted),
        "rejected": str(status.rejected),
        "duplicates": str(status.duplicates or 0),
        # `normalize()` and the `'f'` travel together, or a large quantity leaves as
        # scientific notation and neither Prometheus nor `Decimal` reads it back.
        "rejected_volume": format((status.rejected_volume or Decimal(0)).normalize(), "f"),
        "rejected_volume_unknown": str(status.rejected_volume_unknown or 0),
        "late": str(status.late),
        "unknown_instrument": str(status.unknown_instrument),
        "future_dated": str(status.future_dated),
        "bars_written": str(status.bars_written),
    }
    if status.last_tick_at is not None:
        mapping["last_tick_at_ms"] = str(to_epoch_ms(status.last_tick_at))
    else:
        # Removed rather than left, and removed BEFORE the write.
        #
        # The field is only ever written when a tick exists, and nothing used to
        # delete it -- so a process that restarted and had not yet ticked inherited
        # its own pre-restart timestamp and read as a live feed. Masked until now by
        # the only continuous source declaring expects_ticks=False; Binance declares
        # True, so the mask is gone.
        #
        # The order is the whole of the atomicity story, because these are separate
        # round trips against a hash a reader takes in one HGETALL. Deleting first
        # means an interleaved read sees no tick beside the old counters, which
        # understates progress and is harmless. Writing first means it sees the new
        # counters beside a stale tick, which is exactly the lie being removed.
        await client.hdel(key, "last_tick_at_ms")
    await client.hset(key, mapping=mapping)
    # Same backstop as the heartbeat: after kill -9 the key expires rather
    # than leaving a frozen status that reads as current.
    await client.expire(key, ttl_seconds)


def _decimal_of(raw: str | None) -> Decimal | None:
    """`None` for an absent field. See StreamStatus on why that is not zero."""
    return None if raw is None else Decimal(raw)


def _int_of(raw: str | None) -> int | None:
    """`None` for an absent field. See StreamStatus on why that is not zero."""
    return None if raw is None else int(raw)


def _exchanges_of(raw: str | None) -> tuple[str, ...] | None:
    """`None` for an absent field, `()` for a present empty one. See StreamStatus."""
    return None if raw is None else tuple(x for x in raw.split(",") if x)


async def read(client: Redis, instance: str) -> StreamStatus | None:
    """Read one instance's published status, or None if it has published none.

    None is "this instance has not spoken", which is not the same as "a streamer
    reporting zeros" -- and, now that there is more than one, also not the same as
    "no streamer has spoken". The probe and /metrics treat them differently.
    """
    stored = await client.hgetall(status_key(instance))
    if not stored:
        return None
    last_tick_ms = stored.get("last_tick_at_ms")
    return StreamStatus(
        source=stored.get("source", "unknown"),
        expects_ticks=stored.get("expects_ticks") == "1",
        exchanges=_exchanges_of(stored.get("exchanges")),
        started_at=from_epoch_ms(int(stored["started_at_ms"])),
        last_tick_at=from_epoch_ms(int(last_tick_ms)) if last_tick_ms else None,
        accepted=int(stored.get("accepted", 0)),
        rejected=int(stored.get("rejected", 0)),
        duplicates=_int_of(stored.get("duplicates")),
        rejected_volume=_decimal_of(stored.get("rejected_volume")),
        rejected_volume_unknown=_int_of(stored.get("rejected_volume_unknown")),
        late=int(stored.get("late", 0)),
        unknown_instrument=int(stored.get("unknown_instrument", 0)),
        future_dated=int(stored.get("future_dated", 0)),
        bars_written=int(stored.get("bars_written", 0)),
    )


def market_open(exchanges: tuple[str, ...], now: datetime) -> tuple[bool | None, str]:
    """Is any of these venues trading now -- and if that cannot be said, why not.

    **Any**, not all: the question is whether this connection ought to be carrying
    data, and one open venue is enough to make silence a fault. The three US
    exchanges one Finnhub socket covers keep the same regular hours, so today the
    two readings agree; `any` is the one that stays right if they stop agreeing.

    `None` is "unjudgeable" and is returned for three different reasons, kept apart
    in the message because they send an operator to three different places: the
    field is absent (a probe ahead of its streamer, mid-rollout), no captured
    calendar owns the venue, or the capture's horizon has passed. All three fail
    open at the caller, because a health check that goes red the day a committed
    calendar runs out would flap on every container at once.

    An **empty** set is not one of them and does not fail open: it says no venue
    constrains this source at all.
    """
    if exchanges is None:
        return None, "record predates the exchange field"
    if not exchanges:
        # A replay is not market-hours bound: it produces ticks from a file on
        # whatever schedule its mode says, so its silence is judgeable at any hour.
        # This is the branch that keeps the walking skeleton's own feed checked.
        return True, "no venue constrains this source"
    day = now.astimezone(UTC).date()
    unjudgeable: list[str] = []
    for exchange in exchanges:
        coverage = market_clock.covers(exchange, day)
        if coverage != market_clock.COVERED:
            unjudgeable.append(f"{exchange}: {coverage}")
            continue
        if market_clock.is_continuous(exchange):
            return True, f"{exchange} trades continuously"
        session = market_clock.session_containing(exchange, now)
        if session is not None:
            return True, f"{exchange} is in session"
    if unjudgeable and len(unjudgeable) == len(exchanges):
        return None, "; ".join(unjudgeable)
    return False, f"no session at {', '.join(exchanges)}"


def tick_fault(
    status: StreamStatus,
    now: datetime,
    max_age_seconds: int,
    *,
    open_now: bool | None,
) -> str | None:
    """Reason the feed is unhealthy, or None if it is fine or unjudgeable.

    Pure so the branch table can be unit-tested without Redis, which is why the
    calendar arrives as `open_now` rather than being read here. The five ways this
    returns None are all "no fault", but for different reasons, and conflating them
    is the mistake this function exists to prevent: the source makes no continuity
    promise; its venues are shut, so silence is correct; whether they are shut
    cannot be said; not enough time has passed to judge; ticks are arriving.
    """
    if not status.expects_ticks:
        return None
    if open_now is not True:
        return None
    if (now - status.started_at).total_seconds() <= max_age_seconds:
        return None
    if status.last_tick_at is None:
        return f"source {status.source} connected but has never delivered a tick"
    age = (now - status.last_tick_at).total_seconds()
    if age > max_age_seconds:
        return f"no tick for {age:.0f}s from {status.source}, limit {max_age_seconds}s"
    return None
