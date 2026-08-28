"""`get_alerts`, `get_alert_detail` and `acknowledge_alert` against real Postgres.

Four things a pure test cannot see, and each of them is a defect this file exists to
pin.

**The read is rule-first, so a rule with no evaluator is a row.** `user_alert_view` was
`FROM alert_state JOIN alert_rule`, and three of the four rule types are never evaluated,
so no `alert_state` row is ever written for them and they were invisible. That is
`page-alerts.md`'s acceptance criterion 3 -- a `vol_normalized_drop` rule must render as
*no evaluator yet* and never as disabled -- and it is only checkable against a database
that holds such a rule and no state for it.

**Never evaluated is not `OK`.** A pair with no state row comes back with `state: null`.
The two are opposite answers to *is anything wrong* and the reassuring one is the wrong
default, which is this codebase's oldest invariant pointed at a page.

**A portfolio-scoped rule is one row, not one per holding.** The fan-out is a decision,
so it is made in the service and asserted here over a watchlist with more than one
instrument -- with one, every wrong answer looks right.

**The evaluation cannot clobber an acknowledgement.** `evaluate()` reads every state once
and writes whole rows, so an ack committing part-way through its loop was a lost update
that also sent a mail. The interleave is constructed rather than waited for: the read is
patched to hand back a snapshot from before the ack, which is exactly the state the real
race produces.

Own user, own instruments, own rules, all rolled back. Alert history is deleted **inside
the transaction** for the reason `test_alert_pipeline.py` gives: a developer with the
compose stack up has a worker committing rows every minute, and rollback hides what this
test wrote rather than what somebody else already committed.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio
from redis.asyncio import Redis

from app.domain.alert_engine import (
    EVALUATED,
    NO_CALENDAR_FOR_DAY,
    NO_METRIC_EVALUATOR,
    NO_REFERENCE_EVALUATOR,
    NO_TYPE_EVALUATOR,
    REFERENCE_NEEDS_CLOCK,
    State,
    Status,
)
from app.domain.ticks import Tick
from app.services import alerts as alert_service
from app.store import alerts as alert_store
from app.store import lastprice
from app.tracing import new_traceparent

pytestmark = pytest.mark.asyncio

# Distinct from `test_holding.py`'s 902 and `test_period_pnl.py`'s 901.
TEST_USER = 903

REFERENCE = Decimal("100")
BREACHED = Decimal("90")  # a 10% drawdown, past the 5% threshold below
TTL = 300

# `account_id` is required for every instrument-scoped type since Unit 51, and
# `services/alerts._account_of` refuses a spec without one before any read. The value is
# not resolved here: the page reads a rule without touching the account, and the
# evaluator's fan-out narrows on it.
DRAWDOWN_SPEC = {
    "type": "drawdown_from_ref",
    "account_id": 3,
    "ref": "prev_close",
    "threshold_pct": 0.05,
    "sustain_seconds": 60,
    "hysteresis_pct": 0.01,
    "notify": {"channel": "email", "cooldown_minutes": 60, "max_per_trading_day": 1},
}
DAY_OPEN_SPEC = {**DRAWDOWN_SPEC, "ref": "day_open"}
TRAILING_HIGH_SPEC = {**DRAWDOWN_SPEC, "ref": "trailing_high_n", "trailing_high_n": 20}
VOL_SPEC = {
    "type": "vol_normalized_drop",
    "vol_estimator": "ewma",
    "z_threshold": 3,
    "sustain_seconds": 60,
    "hysteresis_abs": 0.5,
    "notify": {"channel": "email", "cooldown_minutes": 60, "max_per_trading_day": 1},
}
# The same rule with room to renotify. `DRAWDOWN_SPEC` caps at one mail a day, so a
# FIRING row that has already fired takes `_renotify`'s cap branch and returns the status
# **unchanged** -- which means no write is attempted and the compare-and-set is never
# reached. The first version of the lost-update test used it and passed with a stale
# count of zero, having exercised nothing; asserting `>= 1` rather than `>= 0` is what
# caught that, which is the guard-with-a-vacuous-test shape this project keeps paying for.
RENOTIFY_SPEC = {
    **DRAWDOWN_SPEC,
    "notify": {"channel": "email", "cooldown_minutes": 60, "max_per_trading_day": 3},
}
METRIC_SPEC = {
    "type": "metric_threshold",
    "metric": "hhi",
    "scope": "portfolio",
    "comparator": "gt",
    "threshold": 0.3,
    "sustain_seconds": 0,
    "hysteresis_abs": 0.02,
    "notify": {"channel": "email", "cooldown_minutes": 60, "max_per_trading_day": 1},
}


@pytest_asyncio.fixture
async def clean(conn: psycopg.AsyncConnection) -> psycopg.AsyncConnection:
    """No committed alert history in this transaction's view. See the module docstring."""
    for table in ("outbox", "alert_event", "alert_state"):
        await conn.execute(f"DELETE FROM {table}")  # noqa: S608  fixed names
    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
        VALUES (%s, 'alerts-contract-test@localhost', '!', 'USD', 'UTC')
        ON CONFLICT (id) DO NOTHING
        """,
        (TEST_USER,),
    )
    return conn


async def instrument(
    conn: psycopg.AsyncConnection, symbol: str, exchange: str, asset_class: str
) -> int:
    cur = await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES (%s, %s, %s, 'USD', %s)
        RETURNING id
        """,
        (asset_class, exchange, symbol, f"{symbol}, created and rolled back by a test"),
    )
    row = await cur.fetchone()
    assert row is not None
    await conn.execute(
        "INSERT INTO watchlist (user_id, instrument_id, tier) VALUES (%s, %s, 'position')",
        (TEST_USER, row["id"]),
    )
    return row["id"]


async def rule(conn: psycopg.AsyncConnection, key: str, spec: dict) -> int:
    cur = await conn.execute(
        """
        INSERT INTO alert_rule (user_id, rule_key, version, is_current, spec)
        VALUES (%s, %s, 1, true, %s::jsonb)
        RETURNING id
        """,
        (TEST_USER, key, json.dumps(spec)),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def reference_bar(conn: psycopg.AsyncConnection, instrument_id: int) -> None:
    await conn.execute(
        """
        INSERT INTO daily_bar
            (instrument_id, bar_date, adjust_kind, open, high, low, close, src, as_of)
        VALUES (%s, %s, 'raw', %s, %s, %s, %s, 'test', %s)
        ON CONFLICT (instrument_id, bar_date, adjust_kind) DO NOTHING
        """,
        (
            instrument_id,
            datetime.now(UTC).date() - timedelta(days=1),
            REFERENCE,
            REFERENCE,
            REFERENCE,
            REFERENCE,
            datetime.now(UTC),
        ),
    )


@pytest_asyncio.fixture
async def two_instruments(clean: psycopg.AsyncConnection) -> dict[str, int]:
    """One venue the capture covers and one it does not.

    Both are needed by one assertion: a rule is evaluated on the first and refused on
    the second, in the same read, which is what makes the verdict per-pair rather than
    per-rule. A single instrument cannot show that at all.

    The uncovered one used to be XNAS, back when the refusal was "this exchange has
    sessions". It is now XSHE, and the difference is the point of Unit 26a-2: XNAS has
    a captured calendar, so `day_open` reads its session open and is evaluated.
    XSHE is refused because `exchange_calendars` has no such calendar at all -- a real
    gap rather than an invented one, which is why this fixture does not reach for a
    made-up exchange code.
    """
    return {
        "CRYP": await instrument(clean, "TESTCRYP", "CRYPTO", "crypto"),
        "EQ": await instrument(clean, "TESTEQ", "XNAS", "equity"),
    }


@pytest_asyncio.fixture
async def plus_an_uncovered_venue(
    clean: psycopg.AsyncConnection, two_instruments: dict[str, int]
) -> dict[str, int]:
    """The two above plus one venue the capture cannot answer for.

    Separate rather than folded into `two_instruments`, because four other tests
    there assert over the whole instrument set and a third row would move them for
    a reason unrelated to what they check.

    XSHE and not a made-up code: `exchange_calendars` genuinely has no Shenzhen
    calendar, so this is the refusal a reader can actually hit rather than one the
    test invented for itself.
    """
    return {**two_instruments, "UNCOVERED": await instrument(clean, "TESTSZ", "XSHE", "equity")}


def row_for(result: alert_service.AlertsResult, key: str, symbol: str | None):
    return next(a for a in result.alerts if a.rule_key == key and a.symbol == symbol)


# -- rule-first, and the three capability verdicts ------------------------------


async def test_a_rule_with_no_evaluator_is_a_row_and_not_a_gap(clean, two_instruments):
    """Acceptance criterion 3, at the layer that has to produce it.

    No `alert_state` row exists for this pair and never will, because `_read` returns
    None before it touches Redis. A state-first read cannot see it, which is what this
    test would have caught.
    """
    await rule(clean, "vol", VOL_SPEC)
    result = await alert_service.get_alerts(clean, TEST_USER)

    assert {a.symbol for a in result.alerts} == {"TESTCRYP", "TESTEQ"}
    for row in result.alerts:
        assert row.capability == NO_TYPE_EVALUATOR
        assert row.state is None, "never evaluated, and that is not OK"


async def test_never_evaluated_is_not_ok(clean, two_instruments):
    """The distinction, asserted against the state a working alert actually has.

    A row reporting `OK` for a rule nothing has looked at is the reassuring answer to a
    question nobody asked, and it is indistinguishable from a healthy alert.
    """
    await rule(clean, "dd", DRAWDOWN_SPEC)
    before = await alert_service.get_alerts(clean, TEST_USER)
    assert row_for(before, "dd", "TESTCRYP").state is None

    await alert_store.upsert_state(
        clean,
        (await alert_store.current_rule(clean, TEST_USER, "dd")).alert_rule_id,
        two_instruments["CRYP"],
        Status(trading_day=datetime.now(UTC).date(), state=State.OK),
        expect=None,
    )
    after = await alert_service.get_alerts(clean, TEST_USER)
    assert row_for(after, "dd", "TESTCRYP").state == "OK"


async def test_day_open_is_evaluated_and_refused_in_the_same_read(clean, plus_an_uncovered_venue):
    """One rule, three verdicts, decided by the instrument.

    This is why the verdict is computed per (rule, instrument) pair. A per-rule answer
    would have to pick one, and any choice tells a lie about two thirds of the rows.

    The middle assertion is the behaviour change Unit 26a-2 exists for: a US equity
    used to be refused here, and now reads the session open from `market_clock`.
    """
    await rule(clean, "open", DAY_OPEN_SPEC)
    result = await alert_service.get_alerts(clean, TEST_USER)

    assert row_for(result, "open", "TESTCRYP").capability == EVALUATED
    assert row_for(result, "open", "TESTEQ").capability == EVALUATED
    assert row_for(result, "open", "TESTSZ").capability == REFERENCE_NEEDS_CLOCK


async def test_an_unimplemented_reference_is_refused_on_every_venue(clean, two_instruments):
    """And with its own token, because it is a different fix from a missing clock."""
    await rule(clean, "th", TRAILING_HIGH_SPEC)
    result = await alert_service.get_alerts(clean, TEST_USER)

    assert {a.capability for a in result.alerts} == {NO_REFERENCE_EVALUATOR}


async def test_the_rows_carry_the_threshold_as_a_string_not_a_float(clean, two_instruments):
    """`spec::text` plus `parse_float=Decimal`, all the way to the wire.

    `check_no_float_money.py` greps for `float(` and cannot see a float created inside
    `json.loads`, so this is the only thing standing between `threshold_pct: 0.05` and
    `"0.05000000000000000277"` on the page.
    """
    await rule(clean, "dd", DRAWDOWN_SPEC)
    result = await alert_service.get_alerts(clean, TEST_USER)
    row = row_for(result, "dd", "TESTCRYP")

    assert row.threshold == Decimal("0.05")
    assert row.as_json()["threshold"] == "0.05"
    assert row.as_json()["hysteresis"] == "0.01"


# -- the fan-out ---------------------------------------------------------------


async def test_a_portfolio_scoped_rule_produces_exactly_one_row(clean, two_instruments):
    """Not one per holding, and the symbol is null rather than a first instrument.

    The watchlist has two instruments precisely so this can fail. `alert_state`'s
    `UNIQUE NULLS NOT DISTINCT` exists for this row.

    The capability assertion is the part that moved. It was `no_type_evaluator`
    until Unit 27, and the row was refused before it was ever asked about a metric
    -- so the fan-out and the refusal were being tested together and only one of
    them was the subject. Now the rule is evaluated and the row is still one row,
    which is the claim this test was always making.
    """
    await rule(clean, "hhi", METRIC_SPEC)
    result = await alert_service.get_alerts(clean, TEST_USER)

    assert len(result.alerts) == 1
    assert result.alerts[0].symbol is None
    assert result.alerts[0].exchange is None
    assert result.alerts[0].metric == "hhi"
    assert result.alerts[0].capability == EVALUATED


async def test_a_portfolio_rule_is_refused_on_its_metric_not_on_its_type(
    clean, two_instruments
):
    """The refusal the test above used to carry, pointed at the right thing.

    `beta_vs_benchmark` has no evaluator because nothing computes it -- the refusal
    is an unconditional literal, and no amount of waiting or backfilling changes
    that. Since Unit 34 the series it would read does exist (`SPY`, `alpaca`, three
    years of both adjustments), which is what makes this a code verdict and not a
    data one. That is a different sentence and a different fix from "nobody has
    written this rule type", which is why it is a different token.

    Read through `get_alerts` rather than through `capability` directly, because
    the page is the consumer that has to tell the two apart, and the wire is where
    the distinction would be lost.
    """
    await rule(clean, "beta", METRIC_SPEC | {"metric": "beta_vs_benchmark"})
    result = await alert_service.get_alerts(clean, TEST_USER)

    assert len(result.alerts) == 1
    assert result.alerts[0].metric == "beta_vs_benchmark"
    assert result.alerts[0].capability == NO_METRIC_EVALUATOR


async def test_a_portfolio_rule_never_reports_a_calendar_verdict(clean, two_instruments):
    """A portfolio has no venue, so no venue may be blamed for it.

    The page used to hand `evaluability` a fabricated `no_calendar_for_exchange`
    for a portfolio row, with a comment observing that it could not decide anything
    because such a rule was refused on its type first. Giving `metric_threshold` an
    evaluator removed that protection, and the fabricated token would have started
    answering "needs a trading calendar" about a rule that needs no calendar.

    Asserted over both a metric that has an evaluator and one that does not, since
    the fabricated token could only have surfaced on the first.
    """
    await rule(clean, "hhi", METRIC_SPEC)
    await rule(clean, "beta", METRIC_SPEC | {"metric": "beta_vs_benchmark"})
    result = await alert_service.get_alerts(clean, TEST_USER)

    verdicts = {a.capability for a in result.alerts}
    assert verdicts == {EVALUATED, NO_METRIC_EVALUATOR}
    assert REFERENCE_NEEDS_CLOCK not in verdicts
    assert NO_CALENDAR_FOR_DAY not in verdicts


async def test_an_instrument_scoped_rule_fans_out_over_every_t1_instrument(clean, two_instruments):
    """The other direction. A fan-out that never fanned out would pass the test above."""
    await rule(clean, "dd", DRAWDOWN_SPEC)
    result = await alert_service.get_alerts(clean, TEST_USER)

    assert len(result.alerts) == 2
    assert sorted(a.symbol for a in result.alerts) == ["TESTCRYP", "TESTEQ"]


async def test_a_portfolio_rule_sorts_after_the_instrument_rows(clean, two_instruments):
    """Deterministic order, because this object is also a tool result.

    An unordered result changes the growing region of a cached prompt for no reason.
    The *attention* ordering the page needs is a display decision and lives in
    `lib/alerts-view.ts`.
    """
    await rule(clean, "hhi", METRIC_SPEC)
    await rule(clean, "dd", DRAWDOWN_SPEC)
    result = await alert_service.get_alerts(clean, TEST_USER)

    assert [(a.symbol, a.rule_key) for a in result.alerts] == [
        ("TESTCRYP", "dd"),
        ("TESTEQ", "dd"),
        (None, "hhi"),
    ]


# -- coverage ------------------------------------------------------------------


async def test_a_user_with_no_rules_is_unavailable_rather_than_quiet(clean, two_instruments):
    """`available` is not `len(alerts) == 0`, and an empty list must not read as calm."""
    result = await alert_service.get_alerts(clean, TEST_USER)
    assert result.alerts == ()
    assert not result.available


async def test_rules_that_have_never_run_are_available_and_answer_nothing(clean, two_instruments):
    """The pair that a boolean would collapse.

    There are rows to show and nothing has been answered, so `available` is true and
    coverage is zero. Reporting this as unavailable would hide the rows whose whole
    purpose is to say the evaluator never looked.
    """
    await rule(clean, "vol", VOL_SPEC)
    result = await alert_service.get_alerts(clean, TEST_USER)

    assert result.available
    assert result.as_json()["data_quality"]["coverage"] == "0/2"


async def test_an_alert_frozen_in_insufficient_data_is_not_an_answered_alert(
    clean, two_instruments
):
    """A wholly blind system must not report full coverage. See `data_quality`'s reason."""
    await rule(clean, "dd", DRAWDOWN_SPEC)
    rule_id = (await alert_store.current_rule(clean, TEST_USER, "dd")).alert_rule_id
    day = datetime.now(UTC).date()
    await alert_store.upsert_state(
        clean,
        rule_id,
        two_instruments["CRYP"],
        Status(trading_day=day, state=State.INSUFFICIENT_DATA, state_before_insufficient=State.OK),
        expect=None,
    )
    await alert_store.upsert_state(
        clean, rule_id, two_instruments["EQ"], Status(trading_day=day, state=State.OK), expect=None
    )

    result = await alert_service.get_alerts(clean, TEST_USER)
    assert result.as_json()["data_quality"]["coverage"] == "1/2"


# -- the tool and the page read the same thing ---------------------------------


async def test_the_agent_tool_narrows_the_same_read_the_page_serves(clean, two_instruments):
    """One producer. Asserted against the two functions' own output, not a literal.

    A literal would be satisfied by a second query that happened to agree today, which
    is the whole failure this consolidation prevents -- `data_quality.stale` had two
    producers disagreeing about one price for four units.
    """
    await rule(clean, "vol", VOL_SPEC)
    await rule(clean, "dd", DRAWDOWN_SPEC)

    listing = await alert_service.get_alerts(clean, TEST_USER)
    tool = await alert_service.get_alert_status(clean, TEST_USER)

    assert len(tool.alerts) == len(listing.alerts)
    assert [(a.rule_key, a.display_symbol, a.state, a.capability) for a in tool.alerts] == [
        (a.rule_key, a.symbol, a.state, a.capability) for a in listing.alerts
    ]
    assert (
        tool.data_quality.as_json()["coverage"] == (listing.as_json()["data_quality"]["coverage"])
    )


async def test_the_tool_result_carries_the_capability_so_a_model_cannot_read_silence(
    clean, two_instruments
):
    """A null state with no reason is exactly the shape a model invents around.

    That is the same hazard the 32KB truncation cap exists for: a result that reads as
    complete while being empty. The capability token is the field that says why.
    """
    await rule(clean, "vol", VOL_SPEC)
    tool = await alert_service.get_alert_status(clean, TEST_USER)
    payload = tool.as_json()["alerts"][0]

    assert payload["state"] is None
    assert payload["capability"] == NO_TYPE_EVALUATOR


# -- the detail read -----------------------------------------------------------


async def test_the_detail_row_is_the_row_the_list_showed(clean, two_instruments):
    """The Unit 17 rule. Two computations of one figure can disagree; one cannot."""
    await rule(clean, "dd", DRAWDOWN_SPEC)
    listing = await alert_service.get_alerts(clean, TEST_USER)
    detail = await alert_service.get_alert_detail(
        clean, TEST_USER, rule_key="dd", symbol="TESTCRYP"
    )

    assert detail["available"]
    assert detail["alert"] == row_for(listing, "dd", "TESTCRYP").as_json()


async def test_the_symbol_is_matched_case_insensitively_and_echoed_as_stored(
    clean, two_instruments
):
    await rule(clean, "dd", DRAWDOWN_SPEC)
    detail = await alert_service.get_alert_detail(
        clean, TEST_USER, rule_key="dd", symbol="testcryp"
    )
    assert detail["alert"] is not None
    assert detail["alert"]["symbol"] == "TESTCRYP"


async def test_an_unknown_rule_and_an_unpaired_symbol_are_different_refusals(
    clean, two_instruments
):
    """Two tokens, because they are two fixes: a rule nobody wrote, or the wrong symbol.

    Collapsing them would send somebody hunting for a rule they can see in the list.
    """
    await rule(clean, "dd", DRAWDOWN_SPEC)

    missing = await alert_service.get_alert_detail(
        clean, TEST_USER, rule_key="nope", symbol="TESTCRYP"
    )
    unpaired = await alert_service.get_alert_detail(
        clean, TEST_USER, rule_key="dd", symbol="NOSUCHSYMBOL"
    )

    assert missing["unavailable_kind"] == "unknown_rule"
    assert unpaired["unavailable_kind"] == "not_paired_with_symbol"
    assert missing["alert"] is None and unpaired["alert"] is None
    assert missing["events"] == [] and unpaired["events"] == []


async def test_every_refusal_uses_a_kind_the_closed_set_contains(clean, two_instruments):
    """A kind outside the set ships as a sentence nobody wrote -- `unavailableKey` falls
    back rather than rendering the token on the page."""
    await rule(clean, "dd", DRAWDOWN_SPEC)
    for kwargs in (
        {"rule_key": "nope", "symbol": "TESTCRYP"},
        {"rule_key": "dd", "symbol": "NOSUCHSYMBOL"},
    ):
        detail = await alert_service.get_alert_detail(clean, TEST_USER, **kwargs)
        assert detail["unavailable_kind"] in alert_service.ALERT_UNAVAILABLE_KINDS


async def test_a_portfolio_scoped_rule_is_not_reachable_by_symbol(clean, two_instruments):
    """There is no path for it, deliberately -- see `api/v1/alerts.py`.

    An omitted symbol meaning "the portfolio one" would make an absence carry a value,
    indistinguishable from a client that forgot it. So it refuses, and the day
    `metric_threshold` gains an evaluator it gets its own route.
    """
    await rule(clean, "hhi", METRIC_SPEC)
    detail = await alert_service.get_alert_detail(
        clean, TEST_USER, rule_key="hhi", symbol="TESTCRYP"
    )
    assert detail["unavailable_kind"] == "not_paired_with_symbol"


# -- the acknowledgement -------------------------------------------------------


async def firing(
    conn: psycopg.AsyncConnection,
    rule_id: int,
    instrument_id: int,
    *,
    fired_ago: timedelta = timedelta(minutes=4),
) -> None:
    """A FIRING row, already notified once.

    `fired_ago` is a parameter because the lost-update test needs the cooldown to have
    elapsed. Inside it, `_renotify` returns the status unchanged and the evaluation
    attempts no write at all -- so the guard under test is never reached and the test
    passes having checked nothing.
    """
    await alert_store.upsert_state(
        conn,
        rule_id,
        instrument_id,
        Status(
            trading_day=datetime.now(UTC).date(),
            state=State.FIRING,
            condition_met_since=datetime.now(UTC) - timedelta(minutes=5),
            fire_count_today=1,
            last_fired_at=datetime.now(UTC) - fired_ago,
            last_notified_metric=Decimal("0.10"),
        ),
        expect=None,
    )


async def event_count(
    conn: psycopg.AsyncConnection, pair: tuple[int, int] | None = None
) -> int:
    """Rows in `alert_event`, optionally for one (rule, instrument) pair.

    The pair argument is not tidiness. `evaluate()` has no user filter -- it works
    through every T1 alert in the database -- so a test that runs it counts the demo
    user's transitions and its own rule's *other* instrument alongside the pair under
    test. Counting the whole table reported 3 where 1 was meant, and both extra rows
    were correct: a rule with no reference bar legitimately transitions into
    INSUFFICIENT_DATA. Asserting on the pair is the difference between "no second event
    for this alert" and "the evaluation did nothing at all", and only the first is true.
    """
    if pair is None:
        cur = await conn.execute("SELECT count(*) AS n FROM alert_event")
    else:
        cur = await conn.execute(
            "SELECT count(*) AS n FROM alert_event "
            "WHERE alert_rule_id = %s AND instrument_id = %s",
            pair,
        )
    row = await cur.fetchone()
    return row["n"]


async def test_acking_a_firing_alert_moves_it_and_records_one_event(clean, two_instruments):
    rule_id = await rule(clean, "dd", DRAWDOWN_SPEC)
    await firing(clean, rule_id, two_instruments["CRYP"])

    result = await alert_service.acknowledge_alert(
        clean,
        user_id=TEST_USER,
        alert_rule_id=rule_id,
        instrument_id=two_instruments["CRYP"],
        rule_version=1,
        traceparent=new_traceparent(),
    )

    assert result.outcome == "acknowledged"
    stored = await alert_store.status_of(clean, rule_id, two_instruments["CRYP"])
    assert stored is not None and stored.state is State.ACKED
    assert await event_count(clean) == 1


async def test_acking_twice_is_indistinguishable_from_acking_once(clean, two_instruments):
    """One event, one state, whatever the button count.

    `alert_event` is append-only and the runtime is at-least-once, so this is the
    property the whole write path is shaped around. Two rows would be an audit log
    asserting two acknowledgements, with no correcting record available.
    """
    rule_id = await rule(clean, "dd", DRAWDOWN_SPEC)
    await firing(clean, rule_id, two_instruments["CRYP"])
    kwargs = {
        "user_id": TEST_USER,
        "alert_rule_id": rule_id,
        "instrument_id": two_instruments["CRYP"],
        "rule_version": 1,
        "traceparent": new_traceparent(),
    }

    first = await alert_service.acknowledge_alert(clean, **kwargs)
    second = await alert_service.acknowledge_alert(clean, **kwargs)

    assert (first.outcome, second.outcome) == ("acknowledged", "already_acknowledged")
    assert await event_count(clean) == 1
    stored = await alert_store.status_of(clean, rule_id, two_instruments["CRYP"])
    assert stored is not None and stored.state is State.ACKED


async def test_acking_something_that_is_not_firing_writes_nothing(clean, two_instruments):
    rule_id = await rule(clean, "dd", DRAWDOWN_SPEC)
    await alert_store.upsert_state(
        clean,
        rule_id,
        two_instruments["CRYP"],
        Status(trading_day=datetime.now(UTC).date(), state=State.OK),
        expect=None,
    )

    result = await alert_service.acknowledge_alert(
        clean,
        user_id=TEST_USER,
        alert_rule_id=rule_id,
        instrument_id=two_instruments["CRYP"],
        rule_version=1,
        traceparent=new_traceparent(),
    )

    assert result.outcome == "not_firing"
    assert "OK" in result.reason
    assert await event_count(clean) == 0


async def test_acking_an_alert_that_has_never_been_evaluated_says_so(clean, two_instruments):
    """No state row, so nothing to move -- and no `OK` invented to move it from."""
    rule_id = await rule(clean, "dd", DRAWDOWN_SPEC)

    result = await alert_service.acknowledge_alert(
        clean,
        user_id=TEST_USER,
        alert_rule_id=rule_id,
        instrument_id=two_instruments["CRYP"],
        rule_version=1,
        traceparent=new_traceparent(),
    )

    assert result.outcome == "not_firing"
    assert "never been evaluated" in result.reason
    assert await event_count(clean) == 0


async def test_the_acks_event_carries_the_requests_trace_id_and_no_observed_price(
    clean, two_instruments
):
    """Two halves. The trace id links the mail to the button pressed because of it, and
    `alert_event.trace_id` is NOT NULL so that one `X-Trace-Id` greps out the chain.

    No price and no metric: an acknowledgement observes nothing about the market, and
    filling those columns with the last known figures would make the audit log claim a
    reading happened here.
    """
    rule_id = await rule(clean, "dd", DRAWDOWN_SPEC)
    await firing(clean, rule_id, two_instruments["CRYP"])
    traceparent = new_traceparent()

    await alert_service.acknowledge_alert(
        clean,
        user_id=TEST_USER,
        alert_rule_id=rule_id,
        instrument_id=two_instruments["CRYP"],
        rule_version=1,
        traceparent=traceparent,
    )

    cur = await clean.execute(
        "SELECT from_state, to_state, trace_id, observed_price, observed_metric "
        "FROM alert_event ORDER BY id"
    )
    rows = await cur.fetchall()
    assert len(rows) == 1
    assert rows[0]["from_state"] == "FIRING" and rows[0]["to_state"] == "ACKED"
    assert rows[0]["trace_id"] == traceparent.split("-")[1]
    assert rows[0]["observed_price"] is None
    assert rows[0]["observed_metric"] is None


async def test_acking_a_blind_alert_that_was_firing_reaches_the_snapshot_column(
    clean, two_instruments
):
    """The state the seeded rule spends most of its life in, end to end.

    `state_before_insufficient` is the column this writes, and the visible state stays
    `INSUFFICIENT_DATA` because the data really is still missing. Without it, recovery
    returns to FIRING and renotifies somebody who has already said they know.
    """
    rule_id = await rule(clean, "dd", DRAWDOWN_SPEC)
    await alert_store.upsert_state(
        clean,
        rule_id,
        two_instruments["CRYP"],
        Status(
            trading_day=datetime.now(UTC).date(),
            state=State.INSUFFICIENT_DATA,
            state_before_insufficient=State.FIRING,
        ),
        expect=None,
    )

    result = await alert_service.acknowledge_alert(
        clean,
        user_id=TEST_USER,
        alert_rule_id=rule_id,
        instrument_id=two_instruments["CRYP"],
        rule_version=1,
        traceparent=new_traceparent(),
    )

    assert result.outcome == "acknowledged"
    stored = await alert_store.status_of(clean, rule_id, two_instruments["CRYP"])
    assert stored is not None
    assert stored.state is State.INSUFFICIENT_DATA
    assert stored.state_before_insufficient is State.ACKED
    assert await event_count(clean) == 1, "the acknowledgement is auditable on this path too"


async def test_the_detail_read_shows_the_acknowledgement_in_its_timeline(clean, two_instruments):
    """Criterion 7's block, and the one read the page uses to draw it."""
    rule_id = await rule(clean, "dd", DRAWDOWN_SPEC)
    await firing(clean, rule_id, two_instruments["CRYP"])
    await alert_service.acknowledge_alert(
        clean,
        user_id=TEST_USER,
        alert_rule_id=rule_id,
        instrument_id=two_instruments["CRYP"],
        rule_version=1,
        traceparent=new_traceparent(),
    )

    detail = await alert_service.get_alert_detail(
        clean, TEST_USER, rule_key="dd", symbol="TESTCRYP"
    )
    assert detail["alert"] is not None and detail["alert"]["state"] == "ACKED"
    assert len(detail["events"]) == 1
    assert detail["events"][0]["to_state"] == "ACKED"
    assert detail["events"][0]["trace_id"]


# -- the lost update the ack would otherwise have caused ------------------------


async def test_the_state_write_refuses_when_the_row_moved_under_it(clean, two_instruments):
    """`upsert_state`'s compare-and-set, directly.

    Both directions: the matching expectation applies and the stale one does not. A
    guard that always refused would pass the second half and break every evaluation.
    """
    rule_id = await rule(clean, "dd", DRAWDOWN_SPEC)
    day = datetime.now(UTC).date()
    await firing(clean, rule_id, two_instruments["CRYP"])

    stale = await alert_store.upsert_state(
        clean,
        rule_id,
        two_instruments["CRYP"],
        Status(trading_day=day, state=State.RESOLVED),
        expect=State.OK,
    )
    assert not stale, "the row is FIRING, so an expectation of OK must not apply"

    fresh = await alert_store.upsert_state(
        clean,
        rule_id,
        two_instruments["CRYP"],
        Status(trading_day=day, state=State.RESOLVED),
        expect=State.FIRING,
    )
    assert fresh
    stored = await alert_store.status_of(clean, rule_id, two_instruments["CRYP"])
    assert stored is not None and stored.state is State.RESOLVED


async def test_a_write_expecting_no_row_leaves_a_row_that_appeared_alone(clean, two_instruments):
    """`expect=None` is "we read nothing", and it must not overwrite something.

    This is the branch that relies on `state = NULL` never being true. Asserted rather
    than trusted, because the whole guard rests on it.
    """
    rule_id = await rule(clean, "dd", DRAWDOWN_SPEC)
    day = datetime.now(UTC).date()
    await firing(clean, rule_id, two_instruments["CRYP"])

    applied = await alert_store.upsert_state(
        clean,
        rule_id,
        two_instruments["CRYP"],
        Status(trading_day=day, state=State.OK),
        expect=None,
    )
    assert not applied
    stored = await alert_store.status_of(clean, rule_id, two_instruments["CRYP"])
    assert stored is not None and stored.state is State.FIRING


async def test_an_evaluation_holding_a_stale_snapshot_does_not_unack_or_mail(
    clean: psycopg.AsyncConnection,
    redis_client: Redis,
    two_instruments: dict[str, int],
    monkeypatch: pytest.MonkeyPatch,
):
    """The defect, constructed rather than waited for.

    `evaluate()` calls `load_states()` once and then works through every target, so an
    ack committing part-way through that loop is invisible to it. The branch that then
    runs is `_renotify`: it sends a mail and writes `FIRING` back over the
    acknowledgement, so the reader presses ack, is mailed anyway, and watches the chip
    return to firing.

    Patching `load_states` produces exactly the state the real race does -- a snapshot
    from before the ack -- without a 30-second wait or a second process. What must hold
    is all three of: the state stays ACKED, no `outbox` row appears, and no second
    `alert_event` is written. Skipping only the state write would leave the other two,
    which is worse than the lost update, because the audit log would then record a
    transition that never happened.
    """
    # `RENOTIFY_SPEC`, not `DRAWDOWN_SPEC`: the cap has to leave room and the cooldown
    # has to have elapsed, or the evaluation writes nothing and the guard is untested.
    rule_id = await rule(clean, "dd", RENOTIFY_SPEC)
    instrument_id = two_instruments["CRYP"]
    await reference_bar(clean, instrument_id)
    # 10% below the reference, so the rule is still breached: the evaluation has every
    # reason to renotify, which is what makes the guard the only thing stopping it.
    stored = await lastprice.put(
        redis_client,
        Tick(instrument_id=instrument_id, price=BREACHED, as_of=datetime.now(UTC), src="test"),
        TTL,
    )
    assert stored, "the CAS refused the tick; the test's timestamps are not increasing"

    await firing(clean, rule_id, instrument_id, fired_ago=timedelta(hours=2))
    snapshot = await alert_store.load_states(clean)
    assert snapshot[(rule_id, instrument_id)].state is State.FIRING

    await alert_service.acknowledge_alert(
        clean,
        user_id=TEST_USER,
        alert_rule_id=rule_id,
        instrument_id=instrument_id,
        rule_version=1,
        traceparent=new_traceparent(),
    )

    async def stale_states(_conn):
        return snapshot

    monkeypatch.setattr(alert_store, "load_states", stale_states)
    result = await alert_service.evaluate(clean, redis_client, new_traceparent())

    assert result.stale >= 1, "the write was refused and counted"
    after = await alert_store.status_of(clean, rule_id, instrument_id)
    assert after is not None and after.state is State.ACKED, "the acknowledgement survived"
    assert await event_count(clean, (rule_id, instrument_id)) == 1, "only the ack's own event"
    cur = await clean.execute(
        """
        SELECT count(*) AS n FROM outbox o
        JOIN alert_event e ON e.id = o.alert_event_id
        WHERE e.alert_rule_id = %s AND e.instrument_id = %s
        """,
        (rule_id, instrument_id),
    )
    assert (await cur.fetchone())["n"] == 0, "and nobody was mailed about it"


async def test_the_account_reaches_the_row_and_the_wire(clean, two_instruments):
    """Both fields, because one of them cannot say what the other says.

    `account_id is None` is a portfolio-scoped rule. `account_id` set with
    `account_name` None is an id nothing resolved -- an account deleted out from under a
    rule -- and with a single field that would render as the first, telling a reader the
    rule watches every account. The page must not recompute either, so both cross the
    wire.
    """
    await rule(clean, "dd", DRAWDOWN_SPEC)
    await rule(clean, "hhi", METRIC_SPEC)
    result = await alert_service.get_alerts(clean, TEST_USER)

    by_key = {a.rule_key: a for a in result.alerts}
    instrument_scoped = by_key["dd"]
    portfolio_scoped = by_key["hhi"]

    assert instrument_scoped.account_id == 3
    # This user has no accounts, so the name does not resolve -- which is the second of
    # the three answers and not the third, and the row says so rather than going quiet.
    assert instrument_scoped.account_name is None
    assert portfolio_scoped.account_id is None

    wire = instrument_scoped.as_json()
    assert wire["account_id"] == 3
    assert wire["account_name"] is None


async def test_a_closed_account_still_names_itself_on_the_rule(clean, two_instruments):
    """`all_accounts` and not `accounts_for`, and the difference is the whole test.

    `accounts_for` filters `is_active`, so a rule whose account was closed would come
    back with an id and no name -- indistinguishable from an account that was deleted.
    A closed account is history, not an absence, and the rule is still about it.
    """
    await clean.execute(
        """
        INSERT INTO account (id, user_id, name, kind, base_currency, is_active)
        VALUES (3, %s, 'Closed brokerage', 'brokerage', 'USD', false)
        ON CONFLICT (id) DO UPDATE SET user_id = EXCLUDED.user_id,
            name = EXCLUDED.name, is_active = false
        """,
        (TEST_USER,),
    )
    await rule(clean, "dd", DRAWDOWN_SPEC)
    result = await alert_service.get_alerts(clean, TEST_USER)

    row_out = next(a for a in result.alerts if a.rule_key == "dd")
    assert row_out.account_id == 3
    assert row_out.account_name == "Closed brokerage"
