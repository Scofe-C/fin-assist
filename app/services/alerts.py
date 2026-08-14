"""The minute alert evaluation. All the I/O the state machine is not allowed.

The shape is deliberately flat: load what the rules need, ask
`domain/alert_engine.decide` one question per (rule, instrument), write the
answer. Nothing here decides anything -- if a branch in this file looks like
policy, it belongs in `domain/`.

## One transaction

The state write, the `alert_event` append and the `outbox` insert all happen on
the connection the job runner handed us, so they commit with the job being
marked done. That is the whole reason Postgres is the outbox: an alert that
fired and a mail that will be sent cannot end up disagreeing, because there is
no moment at which one exists and the other does not.

## What "cannot be computed" covers here

Four separate conditions all arrive at the engine as `severity=None`, and none
of them may fall back to a number:

  * Redis has no last price (cold Redis, or the key aged out)
  * the last price is older than `staleness.alert_max_age_seconds(exchange)`
  * there is no reference bar before today
  * the reference bar is older than `staleness.REFERENCE_MAX_AGE_DAYS`
  * `ref='day_open'` and no minute bar has been written for today yet
  * `ref='day_open'` and the first bar we have starts too late to be an open

Each carries its own `unavailable_reason` into `alert_event.reason`, because
"INSUFFICIENT_DATA" on its own tells an operator nothing about which of them to
go and fix.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from psycopg import AsyncConnection
from redis.asyncio import Redis

from app.domain import staleness
from app.domain.alert_engine import (
    InvalidRuleError,
    Reading,
    Rule,
    Status,
    decide,
    drawdown_from,
)
from app.logging_setup import get_logger
from app.store import alerts as alert_store
from app.store import bars as bar_store
from app.store import lastprice, outbox
from app.tracing import trace_id_of

log = get_logger(__name__)

# The reference bar to measure a drawdown against. Declared rather than
# defaulted, because ARCHITECTURE.md requires a signature to say which
# adjustment it expects.
#
# `raw` and not `back`: the live price arriving from a websocket is raw, and a
# comparison is only meaningful between two prices on the same basis. The cost
# is that a split falling between the reference bar and now reads as a crash.
# The fix is not `back` here -- it is `fetch_prev_close` writing a reference
# already adjusted for actions since, which is where corporate actions get
# handled at all. Until that job exists, this is a documented hole rather than a
# silent one, and it cannot bite the seeded crypto instrument.
REFERENCE_ADJUST_KIND = "raw"

# Exchanges whose trading day has no session structure, so the whole UTC day is
# one continuous stretch of trading and its first minute bar is the day's open.
#
# This is the smallest piece of market_clock that `ref='day_open'` cannot do
# without, and it is a set literal rather than a call into that module because
# the module does not exist: ARCHITECTURE.md defers it until a caller needs
# trading *days*, and `exchange-calendars` costs 198MB of image to answer a
# question this rule does not ask. A session-based exchange is refused outright
# rather than approximated -- see `_read`. Delete this when market_clock lands.
CONTINUOUS_EXCHANGES = frozenset({"CRYPTO"})

# How late the first minute bar of the day may start before its `open` stops
# being an opening price.
#
# The failure this exists for: a streamer started at 14:00 leaves the day's
# earliest bar at 14:00, and using its open would measure the drawdown against
# an arbitrary mid-session price while reporting it as the day's move. Nothing
# about that row says it is not the open, so the guard has to come from the
# clock. Erring tight is free -- refusing produces INSUFFICIENT_DATA, which is
# the safe direction everywhere else in this file too.
DAY_OPEN_MAX_LATENESS = timedelta(minutes=5)


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    """Counts, for the log line and for the tests. Deliberately not booleans."""

    evaluated: int = 0
    transitions: int = 0
    notifications: int = 0
    insufficient: int = 0
    unsupported: int = 0


async def evaluate(
    conn: AsyncConnection,
    client: Redis,
    traceparent: str,
    *,
    now: datetime | None = None,
) -> EvaluationResult:
    """Evaluate every T1 alert once. Idempotent in the way that matters.

    Running twice for the same minute writes the second evaluation's state
    (which is the same state, from the same inputs) and inserts no second mail,
    because `outbox.dedup_key` collides. It may append a second `alert_event`
    only if the two runs genuinely saw different prices, which is a real
    transition and belongs in the audit log.
    """
    moment = now or datetime.now(UTC)
    # The trading-day stand-in. `market_clock` is deliberately deferred
    # (ARCHITECTURE.md section 7), so "which trading day is this" has no owner
    # yet and the UTC date is the placeholder. It is wrong for a US session
    # after 20:00 ET, which lands on the next UTC date; the only thing that
    # currently depends on it is the daily notification cap, so the error is a
    # cap that resets a few hours early. Replace with market_clock, not with a
    # local timezone -- pretending we have session logic is worse than an
    # obviously provisional date.
    trading_day = moment.date()
    trace_id = trace_id_of(traceparent)

    targets = await alert_store.minute_rule_targets(conn)
    states = await alert_store.load_states(conn)
    result = EvaluationResult()

    for target in targets:
        try:
            spec = _load_spec(target.spec_json)
            rule = _rule_from_spec(spec)
        except (InvalidRuleError, ValueError, KeyError) as exc:
            # A rule row that cannot be read is a permanent problem with that
            # row, not with the evaluation. Skipping it keeps every other alert
            # working; failing the job would take them all down.
            log.error(
                "unusable alert rule, skipping",
                extra={
                    "alert_rule_id": target.alert_rule_id,
                    "rule_key": target.rule_key,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            result = _bump(result, unsupported=1)
            continue

        reading = await _read(conn, client, target, spec, moment, trading_day)
        if reading is None:
            result = _bump(result, unsupported=1)
            continue

        current = states.get(
            (target.alert_rule_id, target.instrument_id), Status(trading_day=trading_day)
        )
        decision = decide(rule, current, reading)
        result = _bump(
            result,
            evaluated=1,
            insufficient=1 if reading.severity is None else 0,
        )

        if decision.status != current:
            await alert_store.upsert_state(
                conn, target.alert_rule_id, target.instrument_id, decision.status
            )

        if not decision.transitioned:
            continue

        event_id = await alert_store.record_event(
            conn,
            alert_rule_id=target.alert_rule_id,
            rule_version=target.version,
            instrument_id=target.instrument_id,
            from_state=decision.from_state,
            to_state=decision.status.state,
            observed_price=reading.price,
            observed_metric=reading.severity,
            reason=decision.reason,
            trace_id=trace_id,
        )
        result = _bump(result, transitions=1)
        log.info(
            "alert transition",
            extra={
                "alert_rule_id": target.alert_rule_id,
                "instrument_id": target.instrument_id,
                "symbol": target.display_symbol,
                "from_state": decision.from_state.value,
                "to_state": decision.status.state.value,
                "reason": decision.reason,
            },
        )

        if not decision.notify:
            continue

        queued = await outbox.enqueue(
            conn,
            dedup_key=dedup_key(
                user_id=target.user_id,
                alert_rule_id=target.alert_rule_id,
                rule_version=target.version,
                instrument_id=target.instrument_id,
                trading_day=trading_day,
                fire_ordinal=decision.status.fire_count_today,
            ),
            channel="email",
            payload=_mail_payload(target, decision, reading, rule),
            traceparent=traceparent,
            alert_event_id=event_id,
        )
        if queued is not None:
            result = _bump(result, notifications=1)

    log.info("alerts evaluated", extra=asdict(result) | {"targets": len(targets)})
    return result


def dedup_key(
    *,
    user_id: int,
    alert_rule_id: int,
    rule_version: int,
    instrument_id: int,
    trading_day: date,
    fire_ordinal: int,
) -> str:
    """The exactly-one-mail guarantee, as one string (Block 02 section 6).

    `fire_ordinal` is the piece that makes it work in both directions, and it is
    not a column: it is `alert_state.fire_count_today` *after* the increment, so
    a legitimate second notification the same day (a renotification past the
    cooldown) gets a different key, while replaying the same evaluation gets the
    same one. A key without it would suppress the second real mail; a key with a
    timestamp in it would suppress nothing at all.
    """
    material = "|".join(
        (
            str(user_id),
            str(alert_rule_id),
            str(rule_version),
            str(instrument_id),
            trading_day.isoformat(),
            str(fire_ordinal),
        )
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _load_spec(spec_json: str) -> dict:
    """Parse with Decimal, never float. See store/alerts.py for why it is text."""
    return json.loads(spec_json, parse_float=Decimal)


# The four rule types name their threshold and their hysteresis differently,
# and the difference is meaningful rather than cosmetic: a drawdown threshold is
# a percentage, a volatility one is a z-score, and a portfolio metric is a bare
# number whose hysteresis has to be absolute because not every metric is a ratio
# (Block 02 section 5). The engine takes one pair of numbers, so the translation
# happens here, once, in a table rather than in four branches.
THRESHOLD_FIELDS = ("threshold_pct", "z_threshold", "threshold")
HYSTERESIS_FIELDS = ("hysteresis_pct", "hysteresis_abs")


def _first_present(spec: dict, fields: tuple[str, ...]) -> object | None:
    for field in fields:
        if spec.get(field) is not None:
            return spec[field]
    return None


def _rule_from_spec(spec: dict) -> Rule:
    notify = spec["notify"]
    hysteresis = _first_present(spec, HYSTERESIS_FIELDS)
    if hysteresis is None:
        raise InvalidRuleError(f"spec carries none of {HYSTERESIS_FIELDS}")
    renotify = notify.get("renotify_on_worsening_by")
    return Rule(
        threshold=_decimal(_first_present(spec, THRESHOLD_FIELDS)),
        hysteresis=_decimal(hysteresis),
        sustain_seconds=int(spec.get("sustain_seconds", 0)),
        cooldown_minutes=int(notify["cooldown_minutes"]),
        max_per_trading_day=int(notify["max_per_trading_day"]),
        renotify_on_worsening_by=_decimal(renotify) if renotify is not None else None,
    )


def _decimal(value: object) -> Decimal:
    if value is None:
        raise InvalidRuleError("missing a required numeric field")
    if isinstance(value, Decimal):
        return value
    try:
        # Integers and strings only. A float cannot arrive here -- _load_spec
        # parses with parse_float=Decimal -- and if one ever does, str() is what
        # keeps 0.05 from becoming 0.05000000000000000277.
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise InvalidRuleError(f"not a number: {value!r}") from exc


async def _read(
    conn: AsyncConnection,
    client: Redis,
    target: alert_store.RuleTarget,
    spec: dict,
    moment: datetime,
    trading_day: date,
) -> Reading | None:
    """Compute the severity for one target, or say why it cannot be computed.

    None (as opposed to a Reading carrying `severity=None`) means this rule type
    is not implemented, which is a gap in our code rather than in the data. It
    must not be reported as INSUFFICIENT_DATA: that state says "the market data
    is missing" and would send an operator to look at the feed.

    Every such check happens first, before a single read. Capability does not
    depend on data, so letting the two interleave would classify one rule two
    ways: a `day_open` rule on a session-based exchange came back `unsupported`
    when a price happened to be in Redis and INSUFFICIENT_DATA when it did not,
    and the second answer sends somebody to fix a feed that was never the
    problem. Ask what this code can do, then ask what the data supports.
    """
    kind = spec.get("type")
    if kind != "drawdown_from_ref":
        log.warning(
            "alert rule type not implemented, skipping",
            extra={"type": kind, "rule_key": target.rule_key},
        )
        return None

    ref = spec.get("ref")
    if ref not in ("prev_close", "day_open"):
        # cost_basis needs domain/ledger.py and a txn history; trailing_high_n
        # needs N days of daily_bar. Neither exists, and guessing a reference
        # would be worse than declining to alert.
        log.warning(
            "drawdown reference not implemented, skipping",
            extra={"ref": ref, "rule_key": target.rule_key},
        )
        return None

    if ref == "day_open" and target.exchange not in CONTINUOUS_EXCHANGES:
        # On an exchange with sessions the first bar of the UTC day is not the
        # session open, and no amount of data fixes that -- it needs
        # market_clock.
        log.warning(
            "day_open needs market_clock on an exchange with sessions, skipping",
            extra={"exchange": target.exchange, "rule_key": target.rule_key},
        )
        return None

    def unavailable(reason: str, price: Decimal | None = None) -> Reading:
        return Reading(
            at=moment,
            trading_day=trading_day,
            severity=None,
            price=price,
            unavailable_reason=reason,
        )

    stored = await lastprice.get(client, target.instrument_id)
    if stored is None:
        return unavailable("no last price (cold Redis or the key aged out)")

    max_age = staleness.alert_max_age_seconds(target.exchange)
    age = moment - stored.as_of
    if age > timedelta(seconds=max_age):
        return unavailable(
            f"last price is {int(age.total_seconds())}s old, "
            f"over the {max_age}s alert threshold for {target.exchange}",
            stored.price,
        )

    if ref == "prev_close":
        previous = await bar_store.close_before(
            conn, target.instrument_id, trading_day, adjust_kind=REFERENCE_ADJUST_KIND
        )
        if previous is None:
            return unavailable(
                "no reference bar before today; fetch_prev_close has never run",
                stored.price,
            )
        bar_date, reference = previous
        reference_age = (trading_day - bar_date).days
        if reference_age > staleness.REFERENCE_MAX_AGE_DAYS:
            return unavailable(
                f"reference bar is {reference_age} days old, over the "
                f"{staleness.REFERENCE_MAX_AGE_DAYS}-day limit",
                stored.price,
            )

    else:
        first = await bar_store.day_open(conn, target.instrument_id, trading_day)
        if first is None:
            # Normal for the first minute of every UTC day: the accumulator
            # still holds the 00:00 bucket in memory and flushes it when the
            # minute closes, so there is genuinely nothing to read yet.
            return unavailable("no minute bar on this trading day yet", stored.price)

        bucket, reference = first
        lateness = bucket - bar_store.utc_day_start(trading_day)
        if lateness > DAY_OPEN_MAX_LATENESS:
            return unavailable(
                f"the first bar of the day starts {int(lateness.total_seconds() // 60)}m "
                f"in, too late for its open to be the day's open",
                stored.price,
            )

    return Reading(
        at=moment,
        trading_day=trading_day,
        severity=drawdown_from(reference, stored.price),
        price=stored.price,
    )


def _mail_payload(target, decision, reading: Reading, rule: Rule) -> dict:
    """What the sender renders. `rendered` is complete at write time.

    Block 07 adds `narrative` alongside it, written later by a job that is
    allowed to fail. Keeping the template text complete here is what makes that
    safe: the mail is always sendable the moment it is queued.
    """
    percent = (reading.severity or Decimal(0)) * 100
    subject = (
        f"[fin-assist] {target.display_symbol} is "
        f"{percent.quantize(Decimal('0.01'))}% below its reference"
    )
    body = "\n".join(
        (
            f"{target.display_symbol} ({target.exchange}) {decision.status.state.value}",
            "",
            f"Price     {reading.price} {target.currency}",
            f"Drawdown  {percent.quantize(Decimal('0.01'))}%",
            f"Threshold {(rule.threshold * 100).quantize(Decimal('0.01'))}%",
            f"Observed  {reading.at.isoformat()}",
            f"Rule      {target.rule_key} v{target.version}",
            f"Reason    {decision.reason}",
            "",
            "This is an observation, not advice.",
        )
    )
    return {
        "to": target.user_email,
        "subject": subject,
        # Strings at the JSON boundary. `payload` is jsonb, and a Decimal
        # written as a JSON number comes back through json.loads as a float.
        "rendered": body,
        "narrative_status": "skipped",
        "symbol": target.display_symbol,
        "state": decision.status.state.value,
    }


_COUNTERS = ("evaluated", "transitions", "notifications", "insufficient", "unsupported")


def _bump(result: EvaluationResult, **deltas: int) -> EvaluationResult:
    return EvaluationResult(
        **{field: getattr(result, field) + deltas.get(field, 0) for field in _COUNTERS}
    )
