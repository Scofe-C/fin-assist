"""The minute alert evaluation. All the I/O the state machine is not allowed.

Deliberately flat: load what the rules need, ask `domain/alert_engine.decide` one
question per (rule, instrument), write the answer. Nothing here decides anything -- a
branch in this file that looks like policy belongs in `domain/`.

**One transaction.** The state write, the `alert_event` append and the `outbox` insert
all run on the connection the job runner handed us, so they commit with the job being
marked done. That is the whole reason Postgres is the outbox: there is no moment at
which an alert that fired exists and the mail that will be sent does not.

**Every way "cannot be computed" arises here**, each reaching the engine as
`severity=None` and none of them falling back to a number:

  * Redis has no last price (cold Redis, or the key aged out)
  * the last price is older than `staleness.alert_max_age_seconds(exchange)`
  * there is no reference bar before today
  * more than `staleness.REFERENCE_MAX_MISSED_SESSIONS` sessions have traded since
    the reference bar
  * `ref='day_open'` and no minute bar has been written for today yet
  * `ref='day_open'` and the first bar we have starts too late to be an open

Each carries its own `unavailable_reason` into `alert_event.reason`, because
`INSUFFICIENT_DATA` alone tells an operator nothing about which one to go and fix.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import TypedDict

from psycopg import AsyncConnection
from redis.asyncio import Redis

from app.domain import alert_rules, market_clock, staleness
from app.domain.alert_engine import (
    EVALUABILITY_VERDICTS,
    EVALUATED,
    EVALUATED_METRICS,
    GT,
    INSTRUMENT_INACTIVE,
    NO_CALENDAR_FOR_DAY,
    NO_METRIC_EVALUATOR,
    NO_REFERENCE_EVALUATOR,
    NO_TYPE_EVALUATOR,
    REFERENCE_NEEDS_CLOCK,
    Acknowledgement,
    InvalidRuleError,
    Reading,
    Rule,
    State,
    Status,
    acknowledge,
    decide,
    drawdown_from,
    evaluability,
    fans_out_over_instruments,
    is_falling,
    normalise_metric,
)
from app.domain.alert_rules import METRIC_IS_PERCENT
from app.domain.ledger import fold_positions
from app.domain.money import serialize
from app.logging_setup import get_logger
from app.services.market import DataQuality, DataQualityOut
from app.store import alerts as alert_store
from app.store import bars as bar_store
from app.store import jobs as job_store
from app.store import lastprice, outbox
from app.store import ledger as ledger_store
from app.store import portfolio_metric as metric_store
from app.tracing import trace_id_of

log = get_logger(__name__)

# The reference bar to measure a drawdown against. Declared rather than defaulted,
# because a signature has to say which adjustment it expects.
#
# `raw` and not `back`: a live websocket price is raw, and a comparison is only
# meaningful between two prices on the same basis. The cost is that a split between the
# reference bar and now reads as a crash, and the fix is not `back` here -- it is
# `fetch_prev_close` writing a reference already adjusted. A documented hole until that
# job exists, and it cannot bite the seeded crypto instrument.
REFERENCE_ADJUST_KIND = "raw"

# How late the first minute bar of the day may start before its `open` stops being an
# opening price.
#
# A streamer started at 14:00 leaves the day's earliest bar at 14:00, and using its open
# measures the drawdown against an arbitrary mid-session price while reporting it as the
# day's move. Nothing about that row says it is not the open, so the guard comes from
# the clock. Erring tight is free: refusing produces INSUFFICIENT_DATA.
DAY_OPEN_MAX_LATENESS = timedelta(minutes=5)

# One line per verdict, because the three are three different fixes and an
# operator reading the log wants to know which. `domain/alert_engine.capability`
# owns the decision; this owns how it reads in a log, the same split as
# `staleness.age_phrase` versus `staleness.freshness`.
_SKIP_MESSAGES = {
    NO_TYPE_EVALUATOR: "alert rule type not implemented, skipping",
    NO_REFERENCE_EVALUATOR: "drawdown reference not implemented, skipping",
    NO_METRIC_EVALUATOR: "no evaluator for this portfolio metric, skipping",
    REFERENCE_NEEDS_CLOCK: "no captured trading calendar for this exchange, skipping",
    NO_CALENDAR_FOR_DAY: "the captured trading calendar does not reach today, skipping",
    INSTRUMENT_INACTIVE: "instrument is deactivated, skipping",
}

# Every refusal must have a sentence. The lookup below happens *inside* the log
# call, so a missing key raises where the exception has nowhere useful to go and
# takes the whole evaluation down rather than one target -- a verdict added to
# `EVALUABILITY_VERDICTS` without a line here would turn one unsupported rule into a
# dead job. Asserted at import rather than left to a test that might not be written.
#
# Against `EVALUABILITY_VERDICTS` and not `CAPABILITIES`: `instrument_inactive` is a
# verdict `evaluability` returns and `capability` cannot, because it is about a column
# rather than about what the codebase has written. Checking the narrower tuple would
# have let it arrive here with no sentence -- which is the dead job this line exists
# to prevent, reached through the one verdict that is not in the set it was checking.
assert set(_SKIP_MESSAGES) == set(EVALUABILITY_VERDICTS) - {EVALUATED}

# Why a portfolio metric could not be read, when the reason is not one the computation
# gave. `risk_model.METRIC_UNAVAILABLE_KINDS` covers every way the calculation declines;
# this is the one way it can be missing without having declined --
# `compute_portfolio_metric` never ran for that day.
#
# Its own token rather than `insufficient_history`, the nearest existing word and the
# wrong one: that says wait for a backfill, this says look at the job queue.
NO_METRIC_ROW = "not_computed"


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    """Counts, for the log line and for the tests. Deliberately not booleans."""

    evaluated: int = 0
    transitions: int = 0
    notifications: int = 0
    insufficient: int = 0
    unsupported: int = 0
    # A target whose row was written by somebody else between `load_states` and
    # the write. Counted rather than silent, because a number that is normally
    # zero and suddenly is not is the only signal that the two writers are
    # fighting over something more than the occasional ack.
    stale: int = 0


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
    trace_id = trace_id_of(traceparent)

    targets = await alert_store.minute_rule_targets(conn)
    states = await alert_store.load_states(conn)
    result = EvaluationResult()
    # One fold per (user, account, day) for the whole run, not one per rule.
    costs = _AccountCost(conn)

    for target in targets:
        try:
            spec = _load_spec(target.spec_json)
            rule = _rule_from_spec(spec)
            account_id = _account_of(spec)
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

        # Per target, because the trading day is a property of the *exchange* and not
        # of this loop, and it reaches further than the notification cap:
        # `alert_engine` rolls the day over on it and zeroes `fire_count_today`, and
        # `outbox.dedup_key` hashes it. A UTC `.date()` here is wrong for a US session
        # after 20:00 ET.
        #
        # Computed after the capability check, because `trading_day_of` raises on an
        # exchange the capture cannot answer for and `_read` has already turned that
        # refusal into a verdict.
        reading = await _read(
            conn, client, target, spec, moment, account_id=account_id, costs=costs
        )
        if reading is None:
            result = _bump(result, unsupported=1)
            continue

        trading_day = reading.trading_day
        key = (target.alert_rule_id, target.instrument_id)
        stored = states.get(key)
        current = stored if stored is not None else Status(trading_day=trading_day)
        decision = decide(rule, current, reading)
        result = _bump(
            result,
            evaluated=1,
            insufficient=1 if reading.severity is None else 0,
        )

        if decision.status != current:
            # `expect` is the state this decision was made from, and `stored is
            # None` is passed through as None rather than as `current.state` --
            # the default `Status` says OK, so expecting OK would let this write
            # land on a row that appeared since `load_states` ran.
            applied = await alert_store.upsert_state(
                conn,
                target.alert_rule_id,
                target.instrument_id,
                decision.status,
                expect=stored.state if stored is not None else None,
            )
            if not applied:
                # Somebody else -- today, only an acknowledgement -- wrote this
                # row after `load_states` read it. The `continue` is the load-
                # bearing half: skipping only the state write would leave the
                # `alert_event` and the `outbox` insert below to record a
                # transition that did not happen and mail somebody about it.
                # Next cycle re-reads the new state and `decide` handles it.
                result = _bump(result, stale=1)
                log.info(
                    "alert state changed under the evaluation, skipping this target",
                    extra={
                        "alert_rule_id": target.alert_rule_id,
                        "instrument_id": target.instrument_id,
                        "symbol": target.display_symbol,
                        "expected_state": stored.state.value if stored else None,
                    },
                )
                continue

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
            await _queue_enrichment(
                conn, outbox_id=queued, user_id=target.user_id, traceparent=traceparent
            )

    log.info("alerts evaluated", extra=asdict(result) | {"targets": len(targets)})
    return result


# What stands in for an instrument id in a dedup key when there is no instrument.
# A literal rather than `str(None)`, which is what passing None used to produce:
# it worked, and it made an absence into the four characters "None" by accident
# rather than on purpose. The same discipline as `NO_SEQ` needing an explicit
# branch at every comparison site -- a marker for absent must be written, never
# fallen into.
_NO_INSTRUMENT = "portfolio"


async def evaluate_trend(
    conn: AsyncConnection,
    traceparent: str,
    *,
    trading_day: date,
    now: datetime | None = None,
) -> EvaluationResult:
    """Evaluate every portfolio-scoped alert once, for one trading day.

    The daily sibling of `evaluate`, and a second function rather than a branch inside
    it: the minute job needs no prerequisites and must stay that way, while this one
    cannot run until `daily_bars` and `compute_portfolio_metric` have. Folding them
    would make the every-minute path check those preconditions 1440 times a day for
    inputs that change once.

    The state machine is not different. `decide` is the same call with the same `Rule`,
    which is the dividend of keying the FSM on `condition_met_since` rather than on a
    counter: "sustained three days" is `sustain_seconds: 259200` and needs no new
    semantics.

    **The metric is read for `trading_day` specifically.** `metric_store.latest` exists
    and is wrong here -- a threshold crossed last Tuesday and not since is not a
    threshold crossed today, and the newest row would make a stalled
    `compute_portfolio_metric` look like a steady signal.

    **Two absences, and neither is zero.** No row at all means the computation never
    ran for this day; a row with a NULL value carries its own reason for declining. Both
    produce a `Reading` with `severity=None`, which freezes the machine and notifies
    nobody, as a cold Redis does in `_read`.
    """
    moment = now or datetime.now(UTC)
    trace_id = trace_id_of(traceparent)

    targets = await alert_store.portfolio_rule_targets(conn)
    states = await alert_store.load_portfolio_states(conn)
    result = EvaluationResult()

    for target in targets:
        try:
            spec = _load_spec(target.spec_json)
            rule = _rule_from_spec(spec)
            metric = spec["metric"]
            comparator = spec.get("comparator", GT)
            # Validated here, inside the guard, and not left to `normalise_metric`
            # further down. The schema admits four comparators and a spec could
            # carry a fifth; raising mid-loop would take every remaining rule's
            # evaluation down with it, which is the failure this try block exists
            # to prevent for an unreadable spec.
            is_falling(comparator)
        except (InvalidRuleError, ValueError, KeyError) as exc:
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

        # Capability before any read, as on the minute path, and for the same
        # reason: a rule must not come back "unsupported" or "INSUFFICIENT_DATA"
        # depending on whether a row happened to be there. `calendar_coverage` is
        # None because a portfolio has no venue -- `evaluability` asserts that
        # rather than accepting a token, so this cannot be got wrong quietly.
        # Both Nones are the same fact stated twice: a portfolio-scoped rule has no
        # instrument, so it has neither an exchange to ask the calendar about nor a
        # row to be switched off. `evaluability` asserts the pairing rather than
        # defaulting either.
        verdict = evaluability(
            spec.get("type"), spec.get("ref"), None, metric, instrument_active=None
        )
        if verdict != EVALUATED:
            log.warning(
                _SKIP_MESSAGES[verdict],
                extra={
                    "capability": verdict,
                    "type": spec.get("type"),
                    "metric": metric,
                    "rule_key": target.rule_key,
                },
            )
            result = _bump(result, unsupported=1)
            continue

        day_metrics = await metric_store.on_date(conn, target.user_id, trading_day)
        stored_metric = day_metrics.get(metric)
        if stored_metric is None:
            # Distinct from a stored refusal, and the distinction is the whole
            # reason `on_date` omits the key rather than returning a null row: this
            # says the job did not run, which sends a reader to the queue rather
            # than to a price feed.
            unavailable: str | None = NO_METRIC_ROW
        elif stored_metric.value is None:
            unavailable = stored_metric.unavailable_reason
        else:
            unavailable = None

        observed: Decimal | None = None
        threshold: Decimal | None = None
        if unavailable is not None:
            reading = Reading(
                at=moment,
                trading_day=trading_day,
                severity=None,
                unavailable_reason=unavailable,
            )
        else:
            assert stored_metric is not None and stored_metric.value is not None
            # The engine only asks `severity >= threshold` and requires that larger
            # is worse, so an `lt` rule is negated on both sides here. Both pairs
            # are kept: the normalised one drives the machine and is what
            # `last_notified_metric` stores, the raw one is what a mail prints.
            severity, normalised = normalise_metric(
                stored_metric.value, rule.threshold, comparator
            )
            observed, threshold = stored_metric.value, rule.threshold
            rule = replace(rule, threshold=normalised)
            reading = Reading(at=moment, trading_day=trading_day, severity=severity)

        stored = states.get(target.alert_rule_id)
        current = stored if stored is not None else Status(trading_day=trading_day)
        decision = decide(rule, current, reading)
        result = _bump(result, evaluated=1, insufficient=1 if reading.severity is None else 0)

        if decision.status != current:
            applied = await alert_store.upsert_state(
                conn,
                target.alert_rule_id,
                # The portfolio row: one per rule, with a NULL instrument. The
                # conflict target is `UNIQUE NULLS NOT DISTINCT`, so this resolves
                # to the same row every day rather than inserting a second one.
                None,
                decision.status,
                expect=stored.state if stored is not None else None,
            )
            if not applied:
                # An acknowledgement landed between the read and the write. The
                # `continue` skips the event and the mail as well, exactly as on the
                # minute path: writing them would record a transition that did not
                # happen and mail somebody about it.
                result = _bump(result, stale=1)
                log.info(
                    "alert state changed under the evaluation, skipping this target",
                    extra={
                        "alert_rule_id": target.alert_rule_id,
                        "rule_key": target.rule_key,
                        "expected_state": stored.state.value if stored else None,
                    },
                )
                continue

        if not decision.transitioned:
            continue

        event_id = await alert_store.record_event(
            conn,
            alert_rule_id=target.alert_rule_id,
            rule_version=target.version,
            instrument_id=None,
            from_state=decision.from_state,
            to_state=decision.status.state,
            # No price. A portfolio metric is not a quote, and putting it in
            # `observed_price` would place two different kinds of number in one
            # column. `observed_metric` carries the normalised value, which is what
            # keeps it directly comparable with the threshold stored beside it.
            observed_price=None,
            observed_metric=reading.severity,
            reason=decision.reason,
            trace_id=trace_id,
        )
        result = _bump(result, transitions=1)
        log.info(
            "alert transition",
            extra={
                "alert_rule_id": target.alert_rule_id,
                "rule_key": target.rule_key,
                "metric": metric,
                "from_state": decision.from_state.value,
                "to_state": decision.status.state.value,
                "reason": decision.reason,
            },
        )

        if not decision.notify:
            continue

        if observed is None or threshold is None:
            # `decide` only notifies on a severity it compared, so this is
            # unreachable -- and it is a raise rather than a default for the same
            # reason `_mail_payload` stopped defaulting its percentage to zero. A
            # mail is the one artefact a person keeps.
            raise InvalidRuleError(
                f"{target.rule_key}: a notification needs an observed value, and "
                "this reading had none"
            )

        queued = await outbox.enqueue(
            conn,
            dedup_key=dedup_key(
                user_id=target.user_id,
                alert_rule_id=target.alert_rule_id,
                rule_version=target.version,
                instrument_id=None,
                trading_day=trading_day,
                fire_ordinal=decision.status.fire_count_today,
            ),
            channel="email",
            payload=_metric_mail_payload(
                target,
                decision,
                metric=metric,
                comparator=comparator,
                observed=observed,
                threshold=threshold,
                sustain_seconds=rule.sustain_seconds,
                at=reading.at,
            ),
            traceparent=traceparent,
            alert_event_id=event_id,
        )
        if queued is not None:
            result = _bump(result, notifications=1)
            await _queue_enrichment(
                conn, outbox_id=queued, user_id=target.user_id, traceparent=traceparent
            )

    log.info("trend alerts evaluated", extra=asdict(result) | {"targets": len(targets)})
    return result


def dedup_key(
    *,
    user_id: int,
    alert_rule_id: int,
    rule_version: int,
    instrument_id: int | None,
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
            _NO_INSTRUMENT if instrument_id is None else str(instrument_id),
            trading_day.isoformat(),
            str(fire_ordinal),
        )
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


ENRICH_KIND = "enrich_alert_narrative"


async def _queue_enrichment(
    conn: AsyncConnection,
    *,
    outbox_id: int,
    user_id: int,
    traceparent: str,
) -> None:
    """Queue the narrative job for a mail that was just written.

    On the same connection, so the enrichment job exists if and only if the mail does --
    which is why this is here rather than in a periodic sweep for un-enriched rows.

    `idempotency_key` is the outbox id and not None. A NULL key is how an event-driven
    job usually enqueues, but NULL never conflicts, so a replayed evaluation would queue
    a second job writing the same paragraph into the same row. The outbox row is already
    the unit of deduplication here.

    `trading_day` is NULL, which `store/jobs.is_kind_done` filters on, so this kind can
    never be another job's prerequisite: nothing may wait on a step allowed to be
    skipped.
    """
    await job_store.enqueue(
        conn,
        ENRICH_KIND,
        {"outbox_id": outbox_id, "user_id": user_id},
        traceparent,
        idempotency_key=f"outbox:{outbox_id}",
    )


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


def _account_of(spec: dict) -> int | None:
    """The account an instrument-scoped rule is about, or None for a portfolio rule.

    Enforced here because **nothing validates `schemas/alert_rule.v2.json` at runtime**:
    there is no jsonschema dependency, so that document is the contract and this is the
    only copy that can refuse anything.

    Absent is refused rather than read as "every account". The fan-out set is T1
    intersected with what the account holds, so an absent account would make the
    intersection silently the whole watchlist -- a marker for missing behaving as a
    value, which is the failure this codebase has paid for twice.
    """
    kind = spec.get("type")
    account_id = spec.get("account_id")
    if not fans_out_over_instruments(kind):
        if account_id is not None:
            raise InvalidRuleError(
                f"a portfolio-scoped rule spans accounts and carries no account_id: {kind!r}"
            )
        return None
    if account_id is None:
        raise InvalidRuleError(f"an instrument-scoped rule needs an account_id: {kind!r}")
    return int(account_id)


class _AccountCost:
    """Average cost per instrument for one account, folded once for the whole run.

    The fold is identical work for every rule on the same account and the minute job runs
    it once a minute -- the rule `domain/series.intraday_series` states one layer out.
    """

    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn
        self._folds: dict[tuple[int, int, date], dict[int, Decimal]] = {}

    async def avg_cost(
        self, *, user_id: int, account_id: int, as_of: date, instrument_id: int
    ) -> Decimal | None:
        """This account's average cost, or None if it holds none of the instrument.

        A flat position keeps a real `avg_cost`, so it is dropped here rather than left
        for a caller to remember: comparing a live price against the average of a
        position that was closed is a sentence about a holding that does not exist.
        """
        key = (user_id, account_id, as_of)
        fold = self._folds.get(key)
        if fold is None:
            grouped = await ledger_store.txns_by_account(
                self._conn, user_id=user_id, as_of=as_of, account_id=account_id
            )
            positions = fold_positions(grouped.get(account_id, []), as_of)
            fold = {i: p.avg_cost for i, p in positions.items() if p.quantity != 0}
            self._folds[key] = fold
        return fold.get(instrument_id)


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
    *,
    account_id: int | None,
    costs: _AccountCost,
) -> Reading | None:
    """Compute the severity for one target, or say why it cannot be computed.

    `None`, as opposed to a `Reading` carrying `severity=None`, means this rule type is
    not implemented -- a gap in the code and not in the data, which must not be reported
    as INSUFFICIENT_DATA because that sends an operator to look at the feed.

    **Every capability check happens first, before a single read.** Interleaving them
    classifies one rule two ways: a `day_open` rule came back `unsupported` when a price
    happened to be in Redis and INSUFFICIENT_DATA when it did not.
    """
    kind = spec.get("type")
    ref = spec.get("ref")
    # One call rather than the capability decision written out in a function that also
    # does I/O: `/alerts` has to render the same verdict, and a verdict a page cannot
    # reach is one the page re-derives.
    #
    # Coverage is asked for the UTC date rather than the trading day, and has to be:
    # `trading_day_of` walks back through `sessions()`, so a day the capture cannot
    # answer for would raise here instead of producing a renderable verdict.
    verdict = evaluability(
        kind,
        ref,
        market_clock.covers(target.exchange, moment.date()),
        instrument_active=target.is_active,
    )
    if verdict != EVALUATED:
        log.warning(
            _SKIP_MESSAGES[verdict],
            extra={
                "capability": verdict,
                "type": kind,
                "ref": ref,
                "exchange": target.exchange,
                "rule_key": target.rule_key,
            },
        )
        return None

    trading_day = market_clock.trading_day_of(target.exchange, moment)
    sessions = market_clock.sessions(target.exchange, trading_day)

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
        try:
            # Sessions strictly after the reference's own day. `sessions_between`
            # is half-open, so starting the day after is what excludes the
            # reference from its own age -- a bar delivered for the previous
            # session counts zero, which is what a healthy nightly poller looks
            # like.
            missed = market_clock.sessions_between(
                target.exchange, bar_date + timedelta(days=1), trading_day
            )
        except market_clock.CalendarUnavailable:
            # Only the *reference* day can be uncovered here. The target's own
            # day was settled by `evaluability` before this function was called,
            # which is the payoff for keeping coverage a precondition rather than
            # a test inside the rule verdict. A bar older than the capture reaches
            # is older than any tolerance this constant could express, so the
            # refusal is the answer and not a fallback.
            return unavailable(
                f"reference bar of {bar_date.isoformat()} is older than the captured "
                f"calendar reaches, so the sessions since it cannot be counted",
                stored.price,
            )
        if missed > staleness.REFERENCE_MAX_MISSED_SESSIONS:
            return unavailable(
                f"reference bar of {bar_date.isoformat()} has {missed} trading sessions "
                f"after it, over the {staleness.REFERENCE_MAX_MISSED_SESSIONS}-session limit",
                stored.price,
            )

    elif ref == "cost_basis":
        if account_id is None:
            raise InvalidRuleError("a cost_basis rule reached _read with no account")
        # No FX. `avg_cost` is a quantity of the instrument's own currency and so is the
        # last price, so this is the one drawdown path that never meets `FxConversion` --
        # worth saying, because `services/portfolio` converts on the neighbouring read.
        reference = await costs.avg_cost(
            user_id=target.user_id,
            account_id=account_id,
            as_of=trading_day,
            instrument_id=target.instrument_id,
        )
        if reference is None:
            return unavailable(
                f"account {account_id} holds no {target.display_symbol} as of "
                f"{trading_day.isoformat()}, so it has no average cost",
                stored.price,
            )

    elif ref == "day_open":
        # The day's open is the open of its *first* session. On a venue with a
        # lunch break the second session opens at a price that is nobody's
        # opening price, and before this the whole question was refused rather
        # than answered.
        opening = sessions[0]
        first = await bar_store.first_bar_in(
            conn, target.instrument_id, start=opening.start, end=opening.end
        )
        if first is None:
            # Normal for the first minute of every session: the accumulator
            # still holds the opening bucket in memory and flushes it when the
            # minute closes, so there is genuinely nothing to read yet. Also
            # normal for every hour before the session opens at all.
            return unavailable("no minute bar on this trading day yet", stored.price)

        bucket, reference = first
        lateness = bucket - opening.start
        if lateness > DAY_OPEN_MAX_LATENESS:
            return unavailable(
                f"the first bar of the day starts {int(lateness.total_seconds() // 60)}m "
                f"in, too late for its open to be the day's open",
                stored.price,
            )

    else:
        # Unreachable: `evaluability` admitted only `EVALUATED_REFERENCES` above. It
        # raises rather than falling through because until this unit the `day_open` arm
        # *was* the `else`, so adding a third reference would have been read as the
        # second and produced a wrong number with no error. `domain/ledger._apply`
        # records what that shape costs when the fallthrough does real work.
        raise InvalidRuleError(f"no reader for reference {ref!r}")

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
    if reading.severity is None:
        # Unreachable while `decide` only notifies on a severity it compared, and
        # asserted rather than defaulted because the default was `or Decimal(0)` --
        # which would mail somebody "0.00% below its reference" about a reading
        # that could not be computed. A missing number becoming a zero in a
        # rendered sentence is the invariant this project states first.
        raise InvalidRuleError("a notification needs a severity; this reading has none")
    percent = reading.severity * 100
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
        "narrative_status": "pending",
        "symbol": target.display_symbol,
        "state": decision.status.state.value,
    }


# What each metric is called in a sentence. The other half of a rendering -- whether it
# is a percentage -- moved to `domain/alert_rules.METRIC_IS_PERCENT` when the create
# form needed it: a threshold is typed in the unit this renders, and a second copy of
# that fact fails silently, as a form in percent against a mail in ratios producing a
# rule that fires a hundred times early and a notification that correctly says so.
#
# **The unit cannot be guessed**, which is why it is a table at all. `top1_weight` is a
# share and reads as 31%; `hhi` is a Herfindahl index and 0.19 is the number people
# quote, so 19% is simply wrong; `avg_pairwise_corr` is a coefficient and a correlation
# of "68%" is a category error. These figures are not all ratios of the same thing,
# which is also why `hysteresis_abs` is absolute rather than a percentage band.
_METRIC_LABEL = {
    "avg_pairwise_corr": "Average pairwise correlation",
    "es95_1d": "Expected shortfall (95%, 1 day)",
    "hhi": "Concentration (HHI)",
    "portfolio_sigma_ann": "Portfolio volatility (annualised)",
    "top1_weight": "Largest single holding",
    "var95_1d": "Value at risk (95%, 1 day)",
}

# Every evaluable metric must have a rendering, and the check is at import for the
# same reason `_SKIP_MESSAGES`' is: the lookup happens while building a mail, so a
# gap would fail the notification of an alert that had already fired and already
# written its event -- the one moment in the chain where a KeyError costs the most.
assert set(_METRIC_LABEL) == set(EVALUATED_METRICS)


def _render_metric(value: Decimal, metric: str) -> str:
    """One metric as a person reads it, in its own unit."""
    if METRIC_IS_PERCENT[metric]:
        return f"{(value * 100).quantize(Decimal('0.01'))}%"
    return f"{value.quantize(Decimal('0.0001'))}"


def _duration_phrase(seconds: int) -> str:
    """A sustain window in the largest unit that does not round it away.

    Block 07 section 1.3 writes these in days (`259200`), and a daily rule is the
    only thing that produces one -- but the field is seconds and nothing stops a
    rule carrying 3600. Printing whole days only is how "an hour" became "0 days".
    """
    if seconds % 86400 == 0:
        return f"{seconds // 86400} day(s) required"
    if seconds % 3600 == 0:
        return f"{seconds // 3600} hour(s) required"
    if seconds % 60 == 0:
        return f"{seconds // 60} minute(s) required"
    return f"{seconds} second(s) required"


def _metric_mail_payload(
    target: alert_store.PortfolioRuleTarget,
    decision,
    metric: str,
    comparator: str,
    observed: Decimal,
    threshold: Decimal,
    sustain_seconds: int,
    at: datetime,
) -> dict:
    """The trend mail. Template only, and complete at write time.

    `observed` and `threshold` are the **un-normalised** numbers. The engine stores the
    normalised pair -- an `lt` rule negates both sides so larger is always worse -- which
    is right for `alert_state.last_notified_metric`, where a stored value and a threshold
    stay comparable, and wrong for a sentence: an average correlation reported as -0.30
    because the rule used `lt` is a number nobody can reconcile. So both pairs are passed
    separately rather than one being recovered by re-reading the comparator.

    No symbol, exchange or currency, because there is no instrument. The drawdown
    renderer prints all three and cannot be reused: a branch inside it would be four
    `if instrument is None` checks in a body of one sentence and a table.
    """
    label = _METRIC_LABEL[metric]
    direction = "below" if is_falling(comparator) else "above"
    # Only when there is one, and never in a unit that rounds it away. Dividing
    # seconds by 86400 renders a one-hour window as "0 day(s)", which reads as a
    # rule with no sustain requirement -- and the seeded demo rule, which genuinely
    # has none, printed exactly that. Two different facts, one sentence.
    sustained = (
        [f"Sustained {_duration_phrase(sustain_seconds)}"] if sustain_seconds > 0 else []
    )
    subject = (
        f"[fin-assist] {label} is {direction} its threshold "
        f"({_render_metric(observed, metric)})"
    )
    body = "\n".join(
        (
            f"Portfolio {decision.status.state.value}",
            "",
            f"Metric    {label} ({metric})",
            f"Observed  {_render_metric(observed, metric)}",
            f"Threshold {_render_metric(threshold, metric)} ({comparator})",
            *sustained,
            # Not a second "Observed". The value and the instant it was observed at
            # are two facts, and giving them one label made the mail read as though
            # a percentage and a timestamp were the same field.
            f"As of     {at.isoformat()}",
            f"Rule      {target.rule_key} v{target.version}",
            f"Reason    {decision.reason}",
            "",
            "This is an observation, not advice.",
        )
    )
    return {
        "to": target.user_email,
        "subject": subject,
        # Strings at the JSON boundary, as in `_mail_payload`. `payload` is jsonb
        # and a Decimal written as a JSON number comes back as a float.
        "rendered": body,
        "narrative_status": "pending",
        "metric": metric,
        "state": decision.status.state.value,
    }


_COUNTERS = (
    "evaluated",
    "transitions",
    "notifications",
    "insufficient",
    "unsupported",
    "stale",
)


def _bump(result: EvaluationResult, **deltas: int) -> EvaluationResult:
    return EvaluationResult(
        **{field: getattr(result, field) + deltas.get(field, 0) for field in _COUNTERS}
    )


async def acknowledge_alert(
    conn: AsyncConnection,
    *,
    user_id: int,
    alert_rule_id: int,
    instrument_id: int | None,
    rule_version: int,
    traceparent: str,
) -> Acknowledgement:
    """FIRING -> ACKED for one alert. The first write on this API.

    **Idempotent because the domain says so, not because this function checks.**
    `acknowledge` returns `from_state=None` for a state already ACKED and this appends an
    `alert_event` only on a transition, so pressing twice produces one row. `alert_event`
    is append-only and has no correcting record, so a second row would be an audit log
    asserting two acknowledgements where a reader pressed once.

    **The state write is a compare-and-set against the state just read.** The evaluator
    is the other writer and holds a snapshot from the top of its loop. Losing the race is
    not an error -- the ack was aimed at something no longer true -- so the outcome is
    reported rather than retried.

    **`trace_id` comes from the request.** An acknowledgement is a hop in the chain one
    `X-Trace-Id` greps out, and minting a fresh one breaks the link between the mail a
    reader received and the button they pressed because of it.
    """
    current = await alert_store.status_of(conn, alert_rule_id, instrument_id)
    if current is None:
        # Never evaluated, so there is no state to move and no `OK` to invent.
        # `NOT_FIRING` is the honest answer and its reason says which of the two.
        #
        # The UTC date here is **not** a trading-day stand-in and must not be copied as
        # one. `Status` requires the field, this branch runs only where no state row
        # exists, so the value is never persisted and never compared against a stored
        # day. Computing it properly would mean loading the instrument to reach its
        # exchange, and letting an acknowledgement fail because a capture reached its
        # horizon, for a field that says nothing.
        return Acknowledgement(
            outcome="not_firing",
            status=Status(trading_day=datetime.now(UTC).date()),
            from_state=None,
            reason="this alert has never been evaluated, so there is nothing to acknowledge",
        )

    result = acknowledge(current)
    if not result.transitioned:
        return result

    applied = await alert_store.upsert_state(
        conn,
        alert_rule_id,
        instrument_id,
        result.status,
        expect=current.state,
    )
    if not applied:
        return Acknowledgement(
            outcome="not_firing",
            status=current,
            from_state=None,
            reason="the alert state changed while the acknowledgement was being written",
        )

    await alert_store.record_event(
        conn,
        alert_rule_id=alert_rule_id,
        rule_version=rule_version,
        instrument_id=instrument_id,
        from_state=result.from_state,
        to_state=result.status.state,
        # No price and no metric. An acknowledgement observes nothing about the
        # market, and putting the last known figures on the row would make the
        # audit log say a reading happened here. Both columns are nullable, and
        # NULL is the representation for "not observed" that the schema already
        # has.
        observed_price=None,
        observed_metric=None,
        reason=result.reason,
        trace_id=trace_id_of(traceparent),
    )
    log.info(
        "alert acknowledged",
        extra={
            "alert_rule_id": alert_rule_id,
            "instrument_id": instrument_id,
            "user_id": user_id,
            "from_state": result.from_state.value,
            "to_state": result.status.state.value,
        },
    )
    return result


# ---------------------------------------------------------------------------
# The read: one producer, two consumers
# ---------------------------------------------------------------------------
#
# `GET /v1/alerts` and the agent's `get_alert_status` tool read the same function.
# `services/market.get_alert_status` narrows this result rather than issuing its own
# query, because a rule-first page read beside a state-first tool read would be two
# producers of "what are my alerts".

# `outbox.state` is passed through unmapped: four values, four renderings. Folding
# them into a boolean would lose the two a reader most needs, because a mail that
# will never arrive looks exactly like one that has not arrived yet.
NOTIFICATION_KINDS = ("pending", "sent", "failed", "abandoned")


@dataclass(frozen=True, slots=True)
class AlertRow:
    """One (rule, instrument) pair, as a person reads it.

    Every field that can be absent is absent for a stated reason, and three of
    them are absences that must not be read as values:

    * `symbol is None` means the rule is portfolio-scoped, not that the symbol
      failed to load. Only `metric_threshold` reaches it today.
    * `state is None` means **never evaluated**, which is not `OK`. That pair is
      the oldest invariant in this codebase pointed at a page: "nothing is wrong"
      and "nothing has looked" are opposite answers to the same question, and the
      reassuring one is the wrong default.
    * `last_reason is None` means no transition has ever been recorded, so there
      is no sentence to date. `last_reason_at` exists because the sentence goes
      **stale**: once a pair is in INSUFFICIENT_DATA, `decide` returns no
      transition for any later reading, so the reason freezes at the cause of
      entry. If the cause then changes from a cold Redis to a reference bar
      ageing out, the newer cause is nowhere -- so the page dates the sentence
      rather than presenting it as current.
    """

    rule_key: str
    rule_version: int
    rule_type: str | None
    reference: str | None
    # What a portfolio-scoped rule is about, where `reference` is what an
    # instrument-scoped one is about. Exactly one of the two is ever set, and
    # neither is a fallback for the other -- a rule with no reference and no
    # metric is a rule whose type could not be read.
    metric: str | None
    threshold: Decimal | None
    hysteresis: Decimal | None
    sustain_seconds: int | None
    cooldown_minutes: int | None
    max_per_trading_day: int | None
    symbol: str | None
    exchange: str | None
    currency: str | None
    # Which account the rule is about, and **two** fields rather than one.
    # `account_id is None` says the rule is portfolio-scoped, the same claim
    # `symbol is None` makes. A name that failed to resolve is a different thing
    # entirely, and with one field it would read as the first: an account deleted out
    # from under a rule would present as "spans every account", which is the widest
    # possible reading of a broken reference.
    account_id: int | None
    account_name: str | None
    capability: str
    state: str | None
    state_before_insufficient: str | None
    condition_met_since: datetime | None
    sustain_deadline: datetime | None
    trading_day: date | None
    fired_today: int | None
    last_fired_at: datetime | None
    state_updated_at: datetime | None
    last_reason: str | None
    last_reason_at: datetime | None
    last_from_state: str | None
    notification: str | None
    notification_queued_at: datetime | None
    notification_due_at: datetime | None
    notification_sent_at: datetime | None

    def as_json(self) -> AlertRowOut:
        return {
            "rule_key": self.rule_key,
            "rule_version": self.rule_version,
            "rule_type": self.rule_type,
            "reference": self.reference,
            "metric": self.metric,
            "threshold": serialize(self.threshold) if self.threshold is not None else None,
            "hysteresis": serialize(self.hysteresis) if self.hysteresis is not None else None,
            "sustain_seconds": self.sustain_seconds,
            "cooldown_minutes": self.cooldown_minutes,
            "max_per_trading_day": self.max_per_trading_day,
            "symbol": self.symbol,
            "exchange": self.exchange,
            "currency": self.currency,
            "account_id": self.account_id,
            "account_name": self.account_name,
            "capability": self.capability,
            "state": self.state,
            "state_before_insufficient": self.state_before_insufficient,
            "condition_met_since": _iso(self.condition_met_since),
            "sustain_deadline": _iso(self.sustain_deadline),
            "trading_day": self.trading_day.isoformat() if self.trading_day else None,
            "fired_today": self.fired_today,
            "last_fired_at": _iso(self.last_fired_at),
            "state_updated_at": _iso(self.state_updated_at),
            "last_reason": self.last_reason,
            "last_reason_at": _iso(self.last_reason_at),
            "last_from_state": self.last_from_state,
            "notification": self.notification,
            "notification_queued_at": _iso(self.notification_queued_at),
            "notification_due_at": _iso(self.notification_due_at),
            "notification_sent_at": _iso(self.notification_sent_at),
        }


class AlertRowOut(TypedDict):
    """The wire shape of `AlertRow`, declared beside the serializer.

    Same convention and same reason as `PortfolioOut` and `ChatAnswerOut`: FastAPI
    **drops** keys a declared response type does not name, silently and with a 200,
    so the key-set test has to recurse and this declaration has to be complete.
    """

    rule_key: str
    rule_version: int
    rule_type: str | None
    reference: str | None
    metric: str | None
    threshold: str | None
    hysteresis: str | None
    sustain_seconds: int | None
    cooldown_minutes: int | None
    max_per_trading_day: int | None
    symbol: str | None
    exchange: str | None
    currency: str | None
    account_id: int | None
    account_name: str | None
    capability: str
    state: str | None
    state_before_insufficient: str | None
    condition_met_since: str | None
    sustain_deadline: str | None
    trading_day: str | None
    fired_today: int | None
    last_fired_at: str | None
    state_updated_at: str | None
    last_reason: str | None
    last_reason_at: str | None
    last_from_state: str | None
    notification: str | None
    notification_queued_at: str | None
    notification_due_at: str | None
    notification_sent_at: str | None


class AlertEventOut(TypedDict):
    from_state: str
    to_state: str
    reason: str | None
    trace_id: str
    occurred_at: str


class AlertsOut(TypedDict):
    as_of: str
    available: bool
    # `DataQualityOut` and not `dict[str, object]`, which is what this shipped as for one
    # commit. An untyped object puts no schema in `openapi.json`, so `openapi-typescript`
    # emits `{[key: string]: unknown}` and a reader gets nothing -- the defect the
    # cross-block table names for a handler annotated `-> dict`. Nothing reads it today,
    # which is exactly why it would have stayed wrong.
    data_quality: DataQualityOut
    alerts: list[AlertRowOut]


class AlertDetailOut(TypedDict):
    as_of: str
    available: bool
    unavailable_kind: str | None
    unavailable_reason: str | None
    alert: AlertRowOut | None
    events: list[AlertEventOut]


class AckOut(TypedDict):
    outcome: str
    reason: str
    alert: AlertRowOut | None


@dataclass(frozen=True, slots=True)
class AlertsResult:
    alerts: tuple[AlertRow, ...]
    available: bool
    requested: int
    answered: int
    as_of: datetime

    def as_json(self) -> AlertsOut:
        return {
            "as_of": self.as_of.isoformat(),
            # `available` is whether the user has any **rule**, which is not
            # `len(alerts) > 0` and not "any rule has been evaluated". A user with
            # rules that have never run has alerts to show and nothing answered,
            # and reporting that as unavailable would hide the rows whose whole
            # point is to say so.
            "available": self.available,
            # Through `DataQuality`, so the count string is built in one place rather than
            # spelled out here as well. The three lists are empty and not omitted: the shape
            # is shared with every other tool result, and a missing key is a different claim
            # from an empty one.
            "data_quality": DataQuality(requested=self.requested, answered=self.answered).as_json(),
            "alerts": [a.as_json() for a in self.alerts],
        }


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


# The one reason a refusal here is a 200 with a token: `page-alerts.md` needs the
# detail route to tell "no rule by that name" from "that rule is not evaluated on
# that symbol", and `check_openapi_drift` guards what a handler *declares* -- so a
# refusal living in a `problem+json` body is absent from `openapi.json` and arrives
# at the BFF as `unknown`. Same decision, same reasons, as
# `portfolio.SCOPE_UNAVAILABLE_KINDS`.
ALERT_UNAVAILABLE_KINDS = ("unknown_rule", "not_paired_with_symbol")


async def get_alerts(
    conn: AsyncConnection, user_id: int, *, now: datetime | None = None
) -> AlertsResult:
    """Every rule this user has, fanned out over the instruments it applies to.

    Rule-first, and that is the whole shape of this function. A state-first read
    -- which is what `user_alert_view` was -- can only see a pair that has been
    evaluated at least once, and two of the four rule types have no evaluator at
    all, so `_read` returns None for them and no `alert_state` row is ever
    written. `page-alerts.md`'s acceptance criterion 3 wants exactly those rules
    rendered, as *no evaluator yet*, and says rendering them as disabled would
    send somebody to re-enable a rule that was never off.

    Four reads rather than one join, because two of the four are the fan-out's
    inputs and the other two are lookups that must be allowed to **miss**. A
    LATERAL subquery onto a row that does not exist is a different query from a
    dictionary lookup that returns None, and the second is the one that can say
    "never evaluated".
    """
    moment = now or datetime.now(UTC)
    rules = await alert_store.current_rules(conn, user_id)
    instruments = await alert_store.t1_instruments(conn, user_id)
    account_rows = await ledger_store.all_accounts(conn, user_id=user_id)
    accounts = {a.account_id: a.name for a in account_rows}
    states = await alert_store.states_for(conn, user_id)
    events = await alert_store.latest_events(conn, user_id)
    notifications = await outbox.latest_by_alert(conn, user_id)

    rows: list[AlertRow] = []
    for rule in rules:
        spec = _spec_or_empty(rule)
        rule_type = spec.get("type")
        if fans_out_over_instruments(rule_type):
            targets: list[alert_store.InstrumentRow | None] = list(instruments)
        else:
            # One row, no instrument. Not "an instrument we failed to resolve":
            # `alert_state`'s UNIQUE NULLS NOT DISTINCT exists precisely so a
            # portfolio-level rule keeps one row with NULL in the same table.
            targets = [None]
        for instrument in targets:
            rows.append(
                _alert_row(
                    rule, spec, instrument, states, events, notifications,
                    moment.date(), accounts,
                )
            )

    # Deterministic, because this same object is a tool result and an unordered
    # one changes the growing region of a cached prompt for no reason. Portfolio
    # rules last, since they have no symbol to sort on -- the *attention* ordering
    # `page-alerts.md` requires is a display decision and lives in
    # `frontend/lib/alerts-view.ts`, where a test can reach it.
    rows.sort(key=lambda r: (r.symbol is None, r.symbol or "", r.rule_key))

    # An alert with no state, or one frozen in INSUFFICIENT_DATA, is not an
    # answered alert. Counting either as answered would let a wholly blind system
    # report full coverage, which is what this field exists to prevent.
    answered = sum(
        1 for r in rows if r.state is not None and r.state != State.INSUFFICIENT_DATA.value
    )
    return AlertsResult(
        alerts=tuple(rows),
        available=bool(rules),
        requested=len(rows),
        answered=answered,
        as_of=moment,
    )


async def get_alert_detail(
    conn: AsyncConnection,
    user_id: int,
    *,
    rule_key: str,
    symbol: str | None,
    limit: int = 50,
    now: datetime | None = None,
) -> AlertDetailOut:
    """One alert and its event timeline.

    Derived from `get_alerts` rather than from its own query, so the figures on
    the detail panel cannot disagree with the figures on the row that led to it --
    the rule Unit 17 established when `HoldingOut.position` became the list's own
    row rather than a second per-holding valuation.

    **That costs seven statements where a targeted query would take two, and the cost
    is the point.** Five of them are `get_alerts`, which reads every rule and every
    state to hand back one row; the other two re-resolve the rule and the instrument
    so the timeline can be fetched. A single query filtered to one pair would be a
    second computation of a figure the list already computed, which is exactly the
    disagreement a single-subject fixture cannot see. Do not narrow this into one
    query without deciding, in a test, which of the two answers is correct.

    The symbol match is case-insensitive and the canonical spelling is echoed
    back, the same as `/v1/holdings/{symbol}`.
    """
    listing = await get_alerts(conn, user_id, now=now)
    wanted = symbol.upper() if symbol else None
    by_rule = [a for a in listing.alerts if a.rule_key == rule_key]
    if not by_rule:
        return _detail_refusal(
            listing.as_of,
            "unknown_rule",
            f"no current rule is called {rule_key!r}",
        )

    match = next((a for a in by_rule if (a.symbol.upper() if a.symbol else None) == wanted), None)
    if match is None:
        return _detail_refusal(
            listing.as_of,
            "not_paired_with_symbol",
            f"rule {rule_key!r} is not evaluated on {symbol!r}; it may apply to other "
            f"instruments, or be portfolio-scoped",
        )

    events = await _events_for_row(conn, user_id, match, limit)
    return {
        "as_of": listing.as_of.isoformat(),
        "available": True,
        "unavailable_kind": None,
        "unavailable_reason": None,
        "alert": match.as_json(),
        "events": events,
    }


def _detail_refusal(as_of: datetime, kind: str, reason: str) -> AlertDetailOut:
    return {
        "as_of": as_of.isoformat(),
        "available": False,
        "unavailable_kind": kind,
        "unavailable_reason": reason,
        "alert": None,
        # An empty list rather than a null, because "no events" is a real answer
        # for a rule that has never been evaluated and the refusal above is the
        # field that says the subject was not found.
        "events": [],
    }


async def _events_for_row(
    conn: AsyncConnection, user_id: int, row: AlertRow, limit: int
) -> list[AlertEventOut]:
    rule = await alert_store.current_rule(conn, user_id, row.rule_key)
    if rule is None:  # pragma: no cover - the row came out of the same read
        return []
    instrument_id = (
        await alert_store.t1_instrument_id(conn, user_id, row.symbol) if row.symbol else None
    )
    events = await alert_store.events_for(
        conn,
        user_id=user_id,
        alert_rule_id=rule.alert_rule_id,
        instrument_id=instrument_id,
        limit=limit,
    )
    return [
        {
            "from_state": e.from_state,
            "to_state": e.to_state,
            "reason": e.reason,
            "trace_id": e.trace_id,
            "occurred_at": e.occurred_at.isoformat(),
        }
        for e in events
    ]


def _spec_or_empty(rule: alert_store.RuleRow) -> dict:
    """A rule row whose spec will not parse is still a rule a reader must see.

    The evaluator's answer to this is to skip the target and log an error, which
    is right for the evaluator and wrong for the page: a rule that has become
    unreadable is exactly the thing somebody needs to find, and hiding it leaves
    them with a rule they wrote and cannot see. An empty spec makes `capability`
    return `no_type_evaluator`, which is the honest answer -- there is no
    evaluator for a rule whose type cannot be read.
    """
    try:
        parsed = _load_spec(rule.spec_json)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _alert_row(
    rule: alert_store.RuleRow,
    spec: dict,
    instrument: alert_store.InstrumentRow | None,
    states: dict[tuple[int, int | None], alert_store.StateRow],
    events: dict[tuple[int, int | None], alert_store.EventRow],
    notifications: dict[tuple[int, int | None], outbox.Notification],
    today: date,
    account_names: dict[int, str],
) -> AlertRow:
    instrument_id = instrument.instrument_id if instrument else None
    key = (rule.alert_rule_id, instrument_id)
    state = states.get(key)
    event = events.get(key)
    mail = notifications.get(key)

    rule_type = spec.get("type")
    reference = spec.get("ref")
    # A portfolio-scoped rule names a metric where an instrument-scoped one names
    # a reference. Both are read off the spec here and only one of them is ever
    # set, which is why `capability` asks about whichever the type calls for
    # rather than about both.
    metric = spec.get("metric")
    # Read straight off the spec rather than through `_account_of`, which raises. This
    # function renders a rule a person has, including one whose spec is wrong, and a
    # page that 500s on a bad row shows nothing about the good ones.
    raw_account = spec.get("account_id")
    account_id = int(raw_account) if isinstance(raw_account, int | str) else None
    sustain = spec.get("sustain_seconds")
    sustain_seconds = int(sustain) if sustain is not None else None
    notify = spec.get("notify") if isinstance(spec.get("notify"), dict) else {}

    # The deadline is computed here rather than in the browser for the reason
    # `price_age_seconds` was: a figure a renderer needs must be the value the
    # backend already decided from, not a second derivation. The browser still has
    # to tick, but it ticks towards an instant this function chose.
    deadline: datetime | None = None
    if state is not None and state.condition_met_since is not None and sustain_seconds:
        deadline = state.condition_met_since + timedelta(seconds=sustain_seconds)

    return AlertRow(
        rule_key=rule.rule_key,
        rule_version=rule.version,
        rule_type=rule_type if isinstance(rule_type, str) else None,
        reference=reference if isinstance(reference, str) else None,
        metric=metric if isinstance(metric, str) else None,
        threshold=_optional_decimal(_first_present(spec, THRESHOLD_FIELDS)),
        hysteresis=_optional_decimal(_first_present(spec, HYSTERESIS_FIELDS)),
        sustain_seconds=sustain_seconds,
        cooldown_minutes=_optional_int(notify.get("cooldown_minutes")),
        max_per_trading_day=_optional_int(notify.get("max_per_trading_day")),
        symbol=instrument.display_symbol if instrument else None,
        exchange=instrument.exchange if instrument else None,
        currency=instrument.currency if instrument else None,
        account_id=account_id,
        # `all_accounts` and not `accounts_for`: a closed account is still the account a
        # rule is about, and a rule whose account was closed must say which one rather
        # than losing its name.
        account_name=account_names.get(account_id) if account_id is not None else None,
        capability=evaluability(
            rule_type if isinstance(rule_type, str) else None,
            reference if isinstance(reference, str) else None,
            # None, not a coverage token: a portfolio-scoped rule has no
            # instrument and therefore no exchange, and `evaluability` skips the
            # calendar question for it rather than answering a question nobody
            # asked. This used to pass `NO_CALENDAR_FOR_EXCHANGE` with a comment
            # saying it could never decide anything, because such a rule was
            # refused on its type first. Unit 27 gave `metric_threshold` an
            # evaluator, so it *would* have started deciding -- reporting "needs a
            # trading calendar" about a rule that needs no calendar. The
            # assertion inside `evaluability` is what makes that unwritable now.
            market_clock.covers(instrument.exchange, today) if instrument else None,
            metric if isinstance(metric, str) else None,
            # The page and the worker have to reach the same verdict, so this reads
            # the same flag off the same fan-out. `t1_instruments` stopped filtering
            # on it precisely so this row can exist and say why it is not moving.
            instrument_active=instrument.is_active if instrument else None,
        ),
        state=state.state if state else None,
        state_before_insufficient=state.state_before_insufficient if state else None,
        condition_met_since=state.condition_met_since if state else None,
        sustain_deadline=deadline,
        trading_day=state.trading_day if state else None,
        fired_today=state.fire_count_today if state else None,
        last_fired_at=state.last_fired_at if state else None,
        state_updated_at=state.updated_at if state else None,
        last_reason=event.reason if event else None,
        last_reason_at=event.occurred_at if event else None,
        last_from_state=event.from_state if event else None,
        notification=mail.state if mail else None,
        notification_queued_at=mail.created_at if mail else None,
        notification_due_at=mail.next_attempt_at if mail else None,
        notification_sent_at=mail.sent_at if mail else None,
    )


def _optional_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return _decimal(value)
    except InvalidRuleError:
        return None


def _optional_int(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, slots=True)
class AlertStatus:
    """One alert, as a **model** reads it. Narrower than `alerts.AlertRow` on purpose.

    Six fields out of that row's twenty-eight, because a tool result is charged
    against a 32KB cap and a model has no use for a sustain deadline or an outbox
    `next_attempt_at`. What it does need, and what this gained in Unit 18, is
    `capability` -- a rule with no evaluator is not a quiet rule, and a result that
    reported `state: null` with no reason would invite exactly the invention the
    truncation cap exists to prevent.

    `state` is nullable for the same reason it is nullable on the wire: a pair with
    no `alert_state` row has never been evaluated, and `OK` is not that.
    """

    display_symbol: str | None
    rule_key: str
    state: str | None
    capability: str
    since: datetime | None
    fired_today: int | None
    last_reason: str | None

    def as_json(self) -> dict[str, object]:
        return {
            # None means portfolio-scoped, which is a real answer and not a
            # lookup that failed. See `alerts.AlertRow`.
            "symbol": self.display_symbol,
            "rule": self.rule_key,
            "state": self.state,
            "capability": self.capability,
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
    """Every alert this user has, narrowed from the one read `/v1/alerts` serves.

    It **narrows** `get_alerts` rather than issuing its own query,
    and that is the whole point of the function now. Before Unit 18 it read
    `user_alert_view`, which was state-first: `FROM alert_state JOIN alert_rule`,
    so a rule that has never been evaluated -- which is every rule whose type has
    no evaluator -- was invisible to it. The page needs those rows, so if this kept
    its own query there would be two producers of "what are my alerts" answering
    differently, which is the shape ARCHITECTURE's cross-block table already tracks
    four times.

    The counting rule is unchanged and is worth restating: an alert frozen in
    INSUFFICIENT_DATA is not a working alert, and neither is one that has never
    been evaluated. Counting either as answered would let a wholly blind system
    report full coverage, which is the one thing `data_quality` exists to stop.
    """
    listing = await get_alerts(conn, user_id, now=now)
    alerts = tuple(
        AlertStatus(
            display_symbol=row.symbol,
            rule_key=row.rule_key,
            state=row.state,
            capability=row.capability,
            since=row.condition_met_since,
            fired_today=row.fired_today,
            last_reason=row.last_reason,
        )
        for row in listing.alerts
    )
    return AlertStatusResult(
        alerts=alerts,
        available=listing.available,
        data_quality=DataQuality(requested=listing.requested, answered=listing.answered),
        as_of=listing.as_of,
    )


# -- writing a rule -------------------------------------------------------------
#
# The first write path onto `alert_rule`. Every rule before this one was inserted by a
# migration, which is why the refusals had nowhere to live until `domain/alert_rules`.

RULE_CREATED = "created"
RULE_ALREADY_EXISTS = "already_exists"
UNKNOWN_ACCOUNT = "unknown_account"

# Created, the two collisions, and every way the spec itself is refused. Closed, and
# both message catalogues carry a sentence per member.
RULE_CREATE_OUTCOMES = (
    RULE_CREATED,
    RULE_ALREADY_EXISTS,
    UNKNOWN_ACCOUNT,
    *alert_rules.RULE_REFUSALS,
)

RULE_RETIRED = "retired"
RULE_NOT_FOUND = "unknown_rule"

# Its own closed set, sharing nothing with the one above. Two vocabularies because the
# two acts fail in different ways, the same split `CREATE_OUTCOMES` and
# `DEACTIVATE_OUTCOMES` make on an account.
RULE_RETIRE_OUTCOMES = (RULE_RETIRED, RULE_NOT_FOUND)


class RuleWriteOut(TypedDict):
    """A 200 with a token, as every other write on this API answers.

    `rule_key` is the normalised key on the branch that wrote one and `None` everywhere
    else, including on `already_exists`. It travels because it is the rule's identity --
    a caller that typed "BTC Drawdown" needs `btc-drawdown` to address it afterwards,
    and deriving it a second time on the client would be the normalisation living in
    two places.
    """

    outcome: str
    rule_key: str | None


async def create_rule(
    conn: AsyncConnection,
    *,
    user_id: int,
    name: str,
    rule_type: str,
    account_id: int | None,
    reference: str | None,
    metric: str | None,
    comparator: str | None,
    threshold: str,
    sustain_seconds: int,
) -> RuleWriteOut:
    """Write one alert rule, or say why not.

    Validation is `domain/alert_rules.check_rule` and the account read is here, which
    is the split every write on this API makes: what is wrong with the figures is a
    pure question, and whether account 3 is this user's is a question for the database.

    **Ownership is checked, not assumed.** `_account_of` refuses a *missing* account id
    and reads no further, so an id belonging to somebody else would pass it and produce
    a rule whose fan-out is empty for reasons nothing explains. `all_accounts` rather
    than `accounts_for`: a closed account is still an account this user has, and
    refusing to write a rule about one would be a different refusal than the one this
    returns -- but a *closed* account is also not somewhere new alerts belong, so it is
    the active set that is offered by the form and the whole set that is accepted here.
    """
    refusal = alert_rules.check_rule(
        name=name,
        rule_type=rule_type,
        account_id=account_id,
        reference=reference,
        metric=metric,
        comparator=comparator,
        threshold=threshold,
        sustain_seconds=sustain_seconds,
    )
    if refusal is not None:
        return {"outcome": refusal, "rule_key": None}

    if account_id is not None:
        owned = {row.account_id for row in await ledger_store.all_accounts(conn, user_id=user_id)}
        if account_id not in owned:
            return {"outcome": UNKNOWN_ACCOUNT, "rule_key": None}

    rule_key = alert_rules.normalise_key(name)
    spec = alert_rules.build_spec(
        rule_type=rule_type,
        account_id=account_id,
        reference=reference,
        metric=metric,
        comparator=comparator,
        threshold=threshold,
        sustain_seconds=sustain_seconds,
    )
    written = await alert_store.insert_rule(
        conn, user_id=user_id, rule_key=rule_key, spec_json=json.dumps(spec)
    )
    if written is None:
        return {"outcome": RULE_ALREADY_EXISTS, "rule_key": None}
    return {"outcome": RULE_CREATED, "rule_key": rule_key}


async def remove_rule(conn: AsyncConnection, *, user_id: int, rule_key: str) -> RuleWriteOut:
    """Take a rule out of service. Its history stays.

    One statement, and its return is the whole answer: zero rows means this user has no
    live rule by that key, which covers both "never existed" and "already retired". The
    two are one sentence to a reader -- the rule is not there -- and separating them
    would need a second read to tell a key nobody wrote from one somebody removed.
    """
    retired = await alert_store.retire_rule(conn, user_id=user_id, rule_key=rule_key)
    return {
        "outcome": RULE_RETIRED if retired else RULE_NOT_FOUND,
        "rule_key": rule_key if retired else None,
    }
