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

## Rule-first, not state-first

`user_alert_view` used to read `FROM alert_state JOIN alert_rule`, which can only
see a rule that has been evaluated at least once. Three of the four rule types
have no evaluator, so `_read` returns `None` for them and **no `alert_state` row
is ever written** -- they were invisible to that query. `page-alerts.md` requires
exactly those rules to render, as *no evaluator yet*, and says rendering them as
disabled would send somebody to re-enable a rule that was never off.

So the reads here are rule-first: `current_rules` and `t1_instruments` come back
separately and the caller fans one over the other. The fan-out is not in SQL
because it is a **decision** -- a portfolio-scoped rule has one row with no
instrument rather than one row per holding -- and a decision in SQL is a decision
no pure test can reach.

The consequence worth stating: a pair with no `alert_state` row now has a
rendering, and it is not `OK`. "Never evaluated" and "evaluated, nothing wrong"
are opposite answers to *is anything wrong*, and collapsing them is this
project's oldest invariant pointed at a page.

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

from app.domain.alert_engine import PORTFOLIO_SCOPED_TYPES, State, Status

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
    # Carried rather than filtered on. `evaluability` turns it into a verdict with a
    # sentence; dropping the pair here would freeze the state machine with nothing
    # saying why.
    is_active: bool


async def minute_rule_targets(conn: AsyncConnection) -> list[RuleTarget]:
    """Every (current rule, T1 instrument) pair the minute evaluation owns.

    Only `tier = 'position'`. Block 02 section 2: attaching an alert to a
    delayed T2 quote produces false alarms, so the tier filter is a correctness
    control rather than a cost one.

    **`is_active` is selected and not filtered on.** It used to be a join condition,
    which meant deactivating an instrument removed its rules from this read -- the
    worker stopped evaluating them, the state machine froze at whatever it last was,
    and `get_alerts` went on listing them because it is rule-first. A rule that
    silently never fires cannot be told from one being watched, which is the danger
    `test_an_unknown_metric_is_refused_rather_than_assumed` names and the reason the
    account dimension did not narrow this fan-out either. The pair is evaluated,
    refused as `instrument_inactive`, and the refusal is logged and rendered.
    """
    cur = await conn.execute(
        """
        SELECT r.id   AS alert_rule_id,
               r.user_id, u.email AS user_email, r.rule_key, r.version,
               r.spec::text AS spec_json,
               i.id   AS instrument_id,
               i.exchange, i.display_symbol, i.currency, i.is_active
        FROM alert_rule r
        JOIN app_user    u ON u.id = r.user_id
        JOIN watchlist   w ON w.user_id = r.user_id AND w.tier = 'position'
        JOIN instrument  i ON i.id = w.instrument_id
        WHERE r.is_current
          AND r.spec->>'type' = ANY(%s)
        ORDER BY r.id, i.id
        """,
        (list(MINUTE_RULE_TYPES),),
    )
    return [RuleTarget(**row) for row in await cur.fetchall()]


@dataclass(frozen=True, slots=True)
class PortfolioRuleTarget:
    """One rule that is about the whole portfolio, so about no instrument.

    A separate type rather than a `RuleTarget` with four fields made optional.
    `RuleTarget` types `instrument_id`, `exchange`, `display_symbol` and
    `currency` as required because every consumer of it dereferences all four --
    the reading uses the exchange for its staleness threshold and its trading day,
    and the mail prints the symbol and the currency. Widening them would push a
    `None` check into every one of those places to serve a target shape that
    has none of them, and the first one forgotten is a mail addressed about
    "None".

    So the two shapes stay apart and the two evaluators stay apart with them,
    which is the split Block 01 section 7 draws by dependency chain: the minute
    job needs nothing, this one needs the day's metrics.
    """

    alert_rule_id: int
    user_id: int
    user_email: str
    rule_key: str
    version: int
    spec_json: str


async def portfolio_rule_targets(conn: AsyncConnection) -> list[PortfolioRuleTarget]:
    """Every current portfolio-scoped rule, once each.

    No `watchlist` join and no `instrument` join, which is the point: a
    portfolio-scoped rule is evaluated once whatever the T1 set contains, so it
    needs no watchlist row to be reachable. That is worth knowing when seeding
    one -- the trap `scripts/seed_demo_portfolio.py` documents at length for an
    instrument-scoped rule, where a rule with no watchlist row is invisible to the
    evaluator, does not exist here.

    Filtered on `domain/alert_engine.PORTFOLIO_SCOPED_TYPES` and emphatically not
    on the complement of `MINUTE_RULE_TYPES`. Those two are different questions:
    `MINUTE_RULE_TYPES` says what the minute job *selects*, and it contains
    `vol_normalized_drop`, which is selected and then skipped. A rule type that is
    in neither tuple -- `limit_proximity` -- is selected by neither job and shown
    by the page as having no evaluator, which is the truth.
    """
    cur = await conn.execute(
        """
        SELECT r.id AS alert_rule_id,
               r.user_id, u.email AS user_email, r.rule_key, r.version,
               r.spec::text AS spec_json
        FROM alert_rule r
        JOIN app_user   u ON u.id = r.user_id
        WHERE r.is_current
          AND r.spec->>'type' = ANY(%s)
        ORDER BY r.id
        """,
        (list(PORTFOLIO_SCOPED_TYPES),),
    )
    return [PortfolioRuleTarget(**row) for row in await cur.fetchall()]


async def load_portfolio_states(conn: AsyncConnection) -> dict[int, Status]:
    """Current state for every portfolio-scoped alert, keyed by rule alone.

    Keyed by rule and not by a pair, because the pair's second half is always
    NULL -- and a dict keyed `(rule_id, None)` invites a caller to look up a
    tuple whose second element it had to invent.

    A third state read rather than a parameter on one of the two that exist, and
    both of those are genuinely unsuitable. `load_states` filters
    `instrument_id IS NOT NULL`, which is what its own docstring promises.
    `states_for` keeps the NULL row but returns `StateRow`, a *display* type that
    deliberately drops `last_notified_metric` -- so feeding it to the engine would
    silently reset the renotification floor to zero on every evaluation and mail on
    every run past the cooldown. A display type is not an engine input.
    """
    cur = await conn.execute(
        """
        SELECT alert_rule_id, state, state_before_insufficient,
               condition_met_since, trading_day, fire_count_today,
               last_fired_at, last_notified_metric
        FROM alert_state
        WHERE instrument_id IS NULL
        """
    )
    out: dict[int, Status] = {}
    for row in await cur.fetchall():
        before = row["state_before_insufficient"]
        out[row["alert_rule_id"]] = Status(
            trading_day=row["trading_day"],
            state=State(row["state"]),
            state_before_insufficient=State(before) if before else None,
            condition_met_since=row["condition_met_since"],
            fire_count_today=row["fire_count_today"],
            last_fired_at=row["last_fired_at"],
            last_notified_metric=row["last_notified_metric"],
        )
    return out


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
    conn: AsyncConnection,
    alert_rule_id: int,
    # None is the portfolio-scoped row, and this has always worked: the conflict
    # target is `UNIQUE NULLS NOT DISTINCT (alert_rule_id, instrument_id)`, so the
    # NULL row resolves like any other. Only the annotation was wrong, which is
    # the kind of lie that costs nothing until somebody trusts it.
    instrument_id: int | None,
    status: Status,
    *,
    expect: State | None,
) -> bool:
    """Write the state back. Whole-row, because the engine returns a whole row.

    Unlike `minute_bar`, there is no column-wise merge here and there must not
    be: the six fields are one consistent answer from one evaluation, and
    merging two of them from different evaluations would produce a state no
    reading ever produced.

    ## Why it is a compare-and-set, and what it stops

    Whole-row plus a read that happens once at the top of the evaluation is a
    lost update waiting for a second writer, and Unit 18 added one: the ack.
    `evaluate()` calls `load_states()` once and then works through every target,
    so a `FIRING -> ACKED` committing part-way through that loop is invisible to
    it -- and the branch that then runs is `_renotify`, which sends a mail and
    writes `FIRING` back over the acknowledgement. The reader presses ack, is
    mailed anyway, and watches the chip return to firing. The window is one
    evaluation interval wide, 30 to 120 seconds, and it sits exactly where the
    button is.

    Guarding the *ack* does not fix it: the ack succeeds and is then overwritten.
    So the guard is here, on the update, and it is the same idiom as
    `store/lastprice.py`'s Lua compare-and-set -- for the same reason, which is
    that two writers with no shared lock need the write itself to carry the
    expectation.

    `expect=None` says the caller read **no row**. `alert_state.state = NULL` is
    NULL and therefore never true, so a row that appeared in the meantime is left
    exactly as it is, which is the intended answer: our whole-row value was
    computed from an absence that is no longer true. That is the one place in this
    file where NULL-not-matching is load-bearing rather than a hazard, so it is
    spelled out here instead of being noticed later.

    Returns whether the write applied. A caller that ignores it writes the state
    it wanted, skips it silently, and then appends the `alert_event` and the
    `outbox` row anyway -- which is worse than the lost update, because the audit
    log would record a transition that did not happen.
    """
    cur = await conn.execute(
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
        WHERE alert_state.state = %s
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
            expect.value if expect else None,
        ),
    )
    return cur.rowcount == 1


async def record_event(
    conn: AsyncConnection,
    *,
    alert_rule_id: int,
    rule_version: int,
    # None for a portfolio-scoped alert. `alert_event.instrument_id` is nullable
    # and `events_for` already matches it with `IS NOT DISTINCT FROM`, so the read
    # side was ready before the write side admitted it.
    instrument_id: int | None,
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
class RuleRow:
    """One current rule, as written. The spec is still text -- see the module note."""

    alert_rule_id: int
    rule_key: str
    version: int
    spec_json: str
    created_at: datetime


async def current_rules(conn: AsyncConnection, user_id: int) -> list[RuleRow]:
    """Every live rule this user has, evaluated or not.

    `is_current` rather than the newest version: editing a rule inserts a new
    version and keeps the old one forever, because `alert_event.rule_version`
    points at it. The partial unique index guarantees one live row per rule_key.

    The `user_id` filter is what makes the boundary structural rather than
    remembered. `alert_rule` is `UNIQUE (user_id, rule_key) WHERE is_current`, so
    a caller holding only a rule key **cannot** resolve it without saying whose
    it is -- which is why the ack endpoint addresses an alert by its natural key
    and not by a surrogate id. A `WHERE id = %s` looks complete while being
    unscoped, and the one thing `tests/unit/test_gates.py` guards about these
    endpoints is that the user cannot come from the request.
    """
    cur = await conn.execute(
        """
        SELECT id AS alert_rule_id, rule_key, version, spec::text AS spec_json, created_at
        FROM alert_rule
        WHERE user_id = %s AND is_current
        ORDER BY rule_key
        """,
        (user_id,),
    )
    return [RuleRow(**row) for row in await cur.fetchall()]


@dataclass(frozen=True, slots=True)
class InstrumentRow:
    """The instrument fields an alert row needs. Not `store.instruments.Instrument`.

    Five of that type's fields and none of the rest: an alert row names a symbol,
    says which venue decides its session, quotes a currency, and says whether the
    instrument is switched on.

    `is_active` is here **because this read no longer filters on it**. It used to,
    and the comment in its place warned that reusing the wider type would invite a
    page to read a flag off a row that had been filtered by it -- true then, and the
    filter is what has gone.
    """

    instrument_id: int
    display_symbol: str
    exchange: str
    currency: str
    is_active: bool


async def t1_instruments(conn: AsyncConnection, user_id: int) -> list[InstrumentRow]:
    """The T1 watchlist, which is the set every instrument-scoped rule fans out over.

    Same set as `minute_rule_targets` and deliberately a separate read rather
    than a join onto it: the fan-out itself is a decision (a portfolio-scoped rule
    does **not** fan out) and it belongs where a test can see it, not in SQL.

    Neither read filters `is_active` any more, and the two have to agree: this one
    decides what `/alerts` lists and that one decides what the worker evaluates, so a
    filter on one and not the other would be a rule visible on the page that nothing
    ever looks at, or the reverse.
    """
    cur = await conn.execute(
        """
        SELECT i.id AS instrument_id, i.display_symbol, i.exchange, i.currency, i.is_active
        FROM watchlist  w
        JOIN instrument i ON i.id = w.instrument_id
        WHERE w.user_id = %s AND w.tier = 'position'
        ORDER BY i.display_symbol
        """,
        (user_id,),
    )
    return [InstrumentRow(**row) for row in await cur.fetchall()]


@dataclass(frozen=True, slots=True)
class StateRow:
    """`alert_state` as a reader sees it: the keys kept, the engine's fields dropped.

    `Status` is what `decide()` needs and this is what a person needs, which is a
    different set -- `updated_at` matters to a reader and to nothing in the
    machine, while `last_notified_metric` is the reverse. Keeping them apart is
    what stops a display concern from drifting into the engine's input shape.
    """

    alert_rule_id: int
    instrument_id: int | None
    state: str
    state_before_insufficient: str | None
    condition_met_since: datetime | None
    trading_day: date
    fire_count_today: int
    last_fired_at: datetime | None
    updated_at: datetime


async def states_for(conn: AsyncConnection, user_id: int) -> dict[tuple[int, int | None], StateRow]:
    """Every persisted state for one user, keyed (rule, instrument).

    `load_states` is the evaluator's read and reads every user's rows with
    `instrument_id IS NOT NULL`; this one is scoped to a user and keeps the NULL,
    because a portfolio-scoped rule's row is exactly the one with no instrument.
    A missing key means the pair has never been evaluated, which is a state of its
    own and emphatically not `OK`.
    """
    cur = await conn.execute(
        """
        SELECT s.alert_rule_id, s.instrument_id, s.state, s.state_before_insufficient,
               s.condition_met_since, s.trading_day, s.fire_count_today,
               s.last_fired_at, s.updated_at
        FROM alert_state s
        JOIN alert_rule r ON r.id = s.alert_rule_id
        WHERE r.user_id = %s
        """,
        (user_id,),
    )
    return {
        (row["alert_rule_id"], row["instrument_id"]): StateRow(**row)
        for row in await cur.fetchall()
    }


@dataclass(frozen=True, slots=True)
class EventRow:
    """One `alert_event`, for the timeline. `trace_id` is the point of the block."""

    from_state: str
    to_state: str
    reason: str | None
    trace_id: str
    occurred_at: datetime


async def latest_events(
    conn: AsyncConnection, user_id: int
) -> dict[tuple[int, int | None], EventRow]:
    """The newest transition per pair, for the reason line on a list row.

    One statement rather than one per row: `DISTINCT ON` over the covering index
    `(alert_rule_id, occurred_at DESC)`. The previous shape was a LATERAL
    subquery inside the list read, which cannot survive that read becoming
    rule-first -- there are now rows with no event at all, and a LATERAL onto a
    row that does not exist is a different query from a lookup that misses.

    The reason is dated by its own event and never by `now()`. Once a pair is in
    `INSUFFICIENT_DATA`, `decide` returns `from_state=None` for every subsequent
    reading, so no event is written and this sentence **freezes** at the cause of
    the transition into that state. If the cause then changes from a cold Redis to
    a reference bar ageing out, the newer cause is nowhere on the wire -- so the
    page has to label the sentence as of the transition rather than as current,
    or it states a stale diagnosis as a live one.
    """
    cur = await conn.execute(
        """
        SELECT DISTINCT ON (alert_rule_id, instrument_id)
               alert_rule_id, instrument_id,
               from_state, to_state, reason, trace_id, occurred_at
        FROM alert_event e
        WHERE e.alert_rule_id IN (SELECT id FROM alert_rule WHERE user_id = %s)
        ORDER BY alert_rule_id, instrument_id, occurred_at DESC, id DESC
        """,
        (user_id,),
    )
    return {
        (row.pop("alert_rule_id"), row.pop("instrument_id")): EventRow(**row)
        for row in await cur.fetchall()
    }


async def events_for(
    conn: AsyncConnection,
    *,
    user_id: int,
    alert_rule_id: int,
    instrument_id: int | None,
    limit: int,
) -> list[EventRow]:
    """The timeline for one alert, newest first.

    `user_id` is in the statement even though `alert_rule_id` already identifies
    the row, for the reason `current_rules` gives: a scope that is enforced by the
    query cannot be forgotten by a caller.

    `instrument_id IS NULL` is matched with `IS NOT DISTINCT FROM` rather than
    `=`, because `NULL = NULL` is NULL and the portfolio-scoped row would return
    nothing while looking like a query that ran. That is the sentinel-compared-as-
    a-value dual this project has already paid for twice, in Python and in Lua.
    """
    cur = await conn.execute(
        """
        SELECT e.from_state, e.to_state, e.reason, e.trace_id, e.occurred_at
        FROM alert_event e
        JOIN alert_rule r ON r.id = e.alert_rule_id
        WHERE r.user_id = %s
          AND e.alert_rule_id = %s
          AND e.instrument_id IS NOT DISTINCT FROM %s
        ORDER BY e.occurred_at DESC, e.id DESC
        LIMIT %s
        """,
        (user_id, alert_rule_id, instrument_id, limit),
    )
    return [EventRow(**row) for row in await cur.fetchall()]


@dataclass(frozen=True, slots=True)
class PeriodEvent:
    """One transition inside a reporting window, named the way a report names things.

    Not `EventRow`. That one answers a timeline panel and carries `trace_id`,
    which is the whole point of the block it feeds; this one answers "what did
    alerting do last month" and carries the rule and the subject instead. A report
    that printed a trace id would be quoting an operator's tool at a reader.
    """

    rule_key: str
    symbol: str | None
    from_state: str
    to_state: str
    occurred_at: datetime


async def events_between(
    conn: AsyncConnection, *, user_id: int, start: datetime, end: datetime
) -> list[PeriodEvent]:
    """Every transition this user's alerts made in `[start, end)`, oldest first.

    Half-open, like every other range in this codebase, so two adjacent periods
    partition the log rather than double-counting the instant between them.

    Read from `alert_event` rather than from `alert_state`, and the difference
    matters for a report specifically: `alert_state` holds the state *now*, and a
    report is about a window that ended. There is no stored end-of-period state, so
    the append-only log is the only auditable source for what happened inside one.

    A portfolio-scoped rule has no instrument and `symbol` is None -- the same
    NULL this table matches with `IS NOT DISTINCT FROM` everywhere else. The LEFT
    JOIN is what keeps those rows in the answer; an inner join would silently drop
    every trend alert from every report.
    """
    cur = await conn.execute(
        """
        SELECT r.rule_key, i.display_symbol AS symbol,
               e.from_state, e.to_state, e.occurred_at
        FROM alert_event e
        JOIN alert_rule r ON r.id = e.alert_rule_id
        LEFT JOIN instrument i ON i.id = e.instrument_id
        WHERE r.user_id = %s
          AND e.occurred_at >= %s
          AND e.occurred_at < %s
        ORDER BY e.occurred_at, e.id
        """,
        (user_id, start, end),
    )
    return [PeriodEvent(**row) for row in await cur.fetchall()]


async def status_of(
    conn: AsyncConnection, alert_rule_id: int, instrument_id: int | None
) -> Status | None:
    """One pair's persisted state, or None if it has never been evaluated.

    The ack needs this and `load_states` is the wrong shape for it: that read is
    every user's instrument-scoped rows, which is right for a job iterating all of
    them and absurd for a single button press.
    """
    cur = await conn.execute(
        """
        SELECT state, state_before_insufficient, condition_met_since, trading_day,
               fire_count_today, last_fired_at, last_notified_metric
        FROM alert_state
        WHERE alert_rule_id = %s AND instrument_id IS NOT DISTINCT FROM %s
        """,
        (alert_rule_id, instrument_id),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    before = row["state_before_insufficient"]
    return Status(
        trading_day=row["trading_day"],
        state=State(row["state"]),
        state_before_insufficient=State(before) if before else None,
        condition_met_since=row["condition_met_since"],
        fire_count_today=row["fire_count_today"],
        last_fired_at=row["last_fired_at"],
        last_notified_metric=row["last_notified_metric"],
    )


async def current_rule(conn: AsyncConnection, user_id: int, rule_key: str) -> RuleRow | None:
    """Resolve one live rule by its key. None means this user has no such rule.

    Two reads rather than one that resolves the whole (rule, symbol) pair, because
    the two misses are two different answers: a rule key nobody wrote and a symbol
    that rule is not paired with need different sentences, and a single `None`
    would force the caller to guess. Same split as `unknown_symbol` versus
    `not_held_in_scope` on `/v1/holdings/{symbol}`.
    """
    cur = await conn.execute(
        """
        SELECT id AS alert_rule_id, rule_key, version, spec::text AS spec_json, created_at
        FROM alert_rule
        WHERE user_id = %s AND rule_key = %s AND is_current
        """,
        (user_id, rule_key),
    )
    row = await cur.fetchone()
    return RuleRow(**row) if row else None


async def t1_instrument_id(conn: AsyncConnection, user_id: int, symbol: str) -> int | None:
    """The T1 instrument this symbol names, for this user. Case-insensitive.

    Scoped to the watchlist rather than to `instrument` at large, and the scope is
    the security property: an instrument the user does not hold at T1 is not a
    thing they have an alert on, so resolving it would let a caller address a pair
    that does not exist for them. `display_symbol` is `UNIQUE (exchange,
    display_symbol)`, so a dual-listed symbol could match twice -- `ORDER BY` plus
    `LIMIT 1` makes the answer deterministic rather than arbitrary, and the
    ambiguity is recorded here rather than resolved by luck.

    `is_active` is not filtered, and must not be: this resolves the symbol in an
    `/alerts` URL, and a rule on a deactivated instrument is still listed, still has a
    state and can still be acknowledged. Filtering here would make that row's own link
    resolve to nothing -- a tab stop whose activation does nothing, which this page
    refuses elsewhere.
    """
    cur = await conn.execute(
        """
        SELECT i.id
        FROM watchlist  w
        JOIN instrument i ON i.id = w.instrument_id
        WHERE w.user_id = %s AND w.tier = 'position' AND upper(i.display_symbol) = upper(%s)
        ORDER BY i.exchange, i.id
        LIMIT 1
        """,
        (user_id, symbol),
    )
    row = await cur.fetchone()
    return row["id"] if row else None


async def insert_rule(
    conn: AsyncConnection, *, user_id: int, rule_key: str, spec_json: str
) -> int | None:
    """Write a new live rule. None means this user already has one under that key.

    Two things the statement has to get right, and both come from migration 005's
    partial unique index `(user_id, rule_key) WHERE is_current`.

    **The version is derived, not one.** A retired rule keeps its rows -- that is what
    `retire_rule` does and why `alert_event.rule_version` still resolves afterwards --
    so re-creating a key that once existed would collide on `UNIQUE (user_id,
    rule_key, version)` if this always wrote 1. `max(version) + 1` covers the first
    write and every later one with the same expression.

    **The conflict target is the partial index**, so a second live rule under one key
    is refused by the database rather than by a read this statement raced. `DO NOTHING`
    plus a `RETURNING` that comes back empty is how the caller learns it, which is the
    same shape `store/ledger.insert_txn` uses to say a transaction was already there.
    """
    cur = await conn.execute(
        """
        INSERT INTO alert_rule (user_id, rule_key, version, is_current, spec)
        SELECT %s, %s, coalesce(max(version), 0) + 1, true, %s::jsonb
          FROM alert_rule
         WHERE user_id = %s AND rule_key = %s
        ON CONFLICT (user_id, rule_key) WHERE is_current DO NOTHING
        RETURNING id
        """,
        (user_id, rule_key, spec_json, user_id, rule_key),
    )
    row = await cur.fetchone()
    return row["id"] if row else None


async def retire_rule(conn: AsyncConnection, *, user_id: int, rule_key: str) -> bool:
    """Take a rule out of service. False means this user has no live rule by that key.

    **Not a `DELETE`, and the schema is what decides that.** `alert_state` and
    `alert_event` both reference `alert_rule(id)` with no `ON DELETE`, so removing a
    row that has ever been evaluated fails on a foreign key -- and the migrations that
    do delete a seeded rule spell out why they must go children-first. But the deeper
    reason is the one migration 005 states: old versions are kept forever because
    `alert_event.rule_version` points at them, and without that there is no way to say
    what threshold an alert three months ago fired on.

    So a retired rule is a row that stops being current. The history stays readable,
    `get_alerts` is rule-first over `current_rules` and stops showing it, and the
    partial unique index is freed so the same key can be written again.

    The `user_id` is in the `WHERE` rather than resolved to an id first, for the reason
    `current_rules` gives: a statement keyed on a rule key alone looks complete while
    being unscoped.
    """
    cur = await conn.execute(
        "UPDATE alert_rule SET is_current = false "
        "WHERE user_id = %s AND rule_key = %s AND is_current",
        (user_id, rule_key),
    )
    return cur.rowcount > 0
