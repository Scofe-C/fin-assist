"""alert_rule / alert_state / alert_event SQL. No business logic, only statements.

## How a rule finds its instruments

`alert_rule` has no `instrument_id`, and `schemas/alert_rule.v1.json` sets
`unevaluatedProperties: false` without defining one -- so the spec cannot name an
instrument either. That is not an omission. A rule **fans out over the user's T1
watchlist**, and `alert_state` carries the instrument, one row per
(rule, instrument). The nullable `instrument_id` plus `UNIQUE NULLS NOT
DISTINCT` is what lets a portfolio-level rule keep exactly one row with NULL in
the same table.

The consequence worth knowing: adding a T1 position silently puts every existing
rule to work on it. That is the intended behaviour -- "alert me on a 5% drawdown"
means all of my positions, not the ones I owned when I wrote the rule.

## Why `spec::text`

psycopg parses `jsonb` with `json.loads`, which turns every JSON number into a
float, and `threshold_pct` is a number. Selecting the column as text and parsing
it with `parse_float=Decimal` is the same trick `providers/base.py` uses on
websocket frames, and for the same reason: the float is created during parsing,
so no later conversion can undo it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from psycopg import AsyncConnection

from app.domain.alert_engine import State, Status

# The kinds `evaluate_alerts` owns. `metric_threshold` is portfolio-scoped and
# belongs to the daily `evaluate_trend_alerts` (Block 01 section 7): the split is
# by dependency chain, not by convenience -- these two need nothing, that one
# needs three upstream jobs.
MINUTE_RULE_TYPES = ("drawdown_from_ref", "vol_normalized_drop")


@dataclass(frozen=True, slots=True)
class RuleTarget:
    """One rule paired with one instrument it applies to."""

    alert_rule_id: int
    user_id: int
    user_email: str
    rule_key: str
    version: int
    spec_json: str
    instrument_id: int
    exchange: str
    display_symbol: str
    currency: str


async def minute_rule_targets(conn: AsyncConnection) -> list[RuleTarget]:
    """Every (current rule, T1 instrument) pair the minute evaluation owns.

    Only `tier = 'position'`. Block 02 section 2: attaching an alert to a
    delayed T2 quote produces false alarms, so the tier filter is a correctness
    control rather than a cost one.
    """
    cur = await conn.execute(
        """
        SELECT r.id   AS alert_rule_id,
               r.user_id, u.email AS user_email, r.rule_key, r.version,
               r.spec::text AS spec_json,
               i.id   AS instrument_id,
               i.exchange, i.display_symbol, i.currency
        FROM alert_rule r
        JOIN app_user    u ON u.id = r.user_id
        JOIN watchlist   w ON w.user_id = r.user_id AND w.tier = 'position'
        JOIN instrument  i ON i.id = w.instrument_id AND i.is_active
        WHERE r.is_current
          AND r.spec->>'type' = ANY(%s)
        ORDER BY r.id, i.id
        """,
        (list(MINUTE_RULE_TYPES),),
    )
    return [RuleTarget(**row) for row in await cur.fetchall()]


async def load_states(conn: AsyncConnection) -> dict[tuple[int, int], Status]:
    """Current state for every instrument-scoped alert, keyed (rule, instrument).

    A missing key means the alert has never been evaluated. The caller supplies
    the starting `Status` rather than this function inventing one, because the
    starting trading day is the reading's, and only the caller knows it.
    """
    cur = await conn.execute(
        """
        SELECT alert_rule_id, instrument_id, state, state_before_insufficient,
               condition_met_since, trading_day, fire_count_today,
               last_fired_at, last_notified_metric
        FROM alert_state
        WHERE instrument_id IS NOT NULL
        """
    )
    out: dict[tuple[int, int], Status] = {}
    for row in await cur.fetchall():
        before = row["state_before_insufficient"]
        out[(row["alert_rule_id"], row["instrument_id"])] = Status(
            trading_day=row["trading_day"],
            state=State(row["state"]),
            state_before_insufficient=State(before) if before else None,
            condition_met_since=row["condition_met_since"],
            fire_count_today=row["fire_count_today"],
            last_fired_at=row["last_fired_at"],
            last_notified_metric=row["last_notified_metric"],
        )
    return out


async def upsert_state(
    conn: AsyncConnection, alert_rule_id: int, instrument_id: int, status: Status
) -> None:
    """Write the state back. Whole-row, because the engine returns a whole row.

    Unlike `minute_bar`, there is no column-wise merge here and there must not
    be: the six fields are one consistent answer from one evaluation, and
    merging two of them from different evaluations would produce a state no
    reading ever produced.
    """
    await conn.execute(
        """
        INSERT INTO alert_state (alert_rule_id, instrument_id, state,
                                 state_before_insufficient, condition_met_since,
                                 trading_day, fire_count_today, last_fired_at,
                                 last_notified_metric, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, now())
        ON CONFLICT ON CONSTRAINT alert_state_uq DO UPDATE SET
          state = EXCLUDED.state,
          state_before_insufficient = EXCLUDED.state_before_insufficient,
          condition_met_since = EXCLUDED.condition_met_since,
          trading_day = EXCLUDED.trading_day,
          fire_count_today = EXCLUDED.fire_count_today,
          last_fired_at = EXCLUDED.last_fired_at,
          last_notified_metric = EXCLUDED.last_notified_metric,
          updated_at = now()
        """,
        (
            alert_rule_id,
            instrument_id,
            status.state.value,
            status.state_before_insufficient.value if status.state_before_insufficient else None,
            status.condition_met_since,
            status.trading_day,
            status.fire_count_today,
            status.last_fired_at,
            status.last_notified_metric,
        ),
    )


async def record_event(
    conn: AsyncConnection,
    *,
    alert_rule_id: int,
    rule_version: int,
    instrument_id: int,
    from_state: State,
    to_state: State,
    observed_price,
    observed_metric,
    reason: str,
    trace_id: str,
) -> int:
    """Append one transition. Returns the new row's id, for `outbox`.

    `trace_id` is NOT NULL by design: one `X-Trace-Id` has to grep out the whole
    chain from the tick that caused the transition to the mail that reported it.
    """
    cur = await conn.execute(
        """
        INSERT INTO alert_event (alert_rule_id, rule_version, instrument_id,
                                 from_state, to_state, observed_price,
                                 observed_metric, reason, trace_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            alert_rule_id,
            rule_version,
            instrument_id,
            from_state.value,
            to_state.value,
            observed_price,
            observed_metric,
            reason,
            trace_id,
        ),
    )
    row = await cur.fetchone()
    return row["id"]


@dataclass(frozen=True, slots=True)
class AlertView:
    """One alert as a reader sees it, rather than as the engine sees it.

    `Status` is what `decide()` needs; this is what a person needs, which is a
    different set of fields: the symbol rather than the instrument id, the rule
    key rather than its row id, and the reason the last transition gave. Keeping
    them separate stops the engine's input shape from drifting to accommodate a
    display concern.
    """

    rule_key: str
    display_symbol: str
    state: str
    trading_day: date
    condition_met_since: datetime | None
    fire_count_today: int
    last_fired_at: datetime | None
    last_reason: str | None


async def user_alert_view(conn: AsyncConnection, user_id: int) -> list[AlertView]:
    """Current alert state for every one of a user's instrument-scoped rules.

    A LEFT JOIN onto the newest event supplies the reason. The alternative --
    reading `alert_event` separately and stitching in Python -- would need a
    second round trip per alert, and the reason is only ever wanted alongside the
    state it explains.

    Ordered so two calls in one thread produce byte-identical results; an
    unordered tool result changes the growing region of a cached prompt for no
    reason.
    """
    cur = await conn.execute(
        """
        SELECT r.rule_key, i.display_symbol, s.state, s.trading_day,
               s.condition_met_since, s.fire_count_today, s.last_fired_at,
               e.reason AS last_reason
        FROM alert_state s
        JOIN alert_rule r ON r.id = s.alert_rule_id
        JOIN instrument  i ON i.id = s.instrument_id
        LEFT JOIN LATERAL (
            SELECT reason FROM alert_event
            WHERE alert_rule_id = s.alert_rule_id AND instrument_id = s.instrument_id
            ORDER BY id DESC LIMIT 1
        ) e ON true
        WHERE r.user_id = %s AND s.instrument_id IS NOT NULL
        ORDER BY i.display_symbol, r.rule_key
        """,
        (user_id,),
    )
    return [
        AlertView(
            rule_key=row["rule_key"],
            display_symbol=row["display_symbol"],
            state=row["state"],
            trading_day=row["trading_day"],
            condition_met_since=row["condition_met_since"],
            fire_count_today=row["fire_count_today"],
            last_fired_at=row["last_fired_at"],
            last_reason=row["last_reason"],
        )
        for row in await cur.fetchall()
    ]
