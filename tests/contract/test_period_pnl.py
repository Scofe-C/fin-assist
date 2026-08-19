"""`get_period_pnl` against real Postgres: the window, the subject scope, and the refusals.

`domain/series.py` owns the arithmetic and `tests/unit/test_series.py` tests it with no
database. This owns what a pure test cannot see: that the SQL runs, that the scope filter
reaches the right rows, and -- the reason this file exists at all -- that each way of
refusing gets its **own** `unavailable_kind`. Unit 20 shipped this service with no contract
test and verified it by hand against the running stack, which checked the happy path and
none of the six refusals.

Every test builds its own user, accounts, instruments and bars inside the transaction and
rolls all of it back, for the reason `test_portfolio.py` records: user 1 carries the
committed demo portfolio, so a test reading it depends on state it cannot see.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio

from app.domain.ticks import MinuteBar as TickMinuteBar
from app.services import portfolio
from app.store.bars import DailyBar, upsert_daily_bars, upsert_minute_bars

pytestmark = pytest.mark.asyncio

# Not 1, and not 900 either: sharing a user id with another module's fixtures would make
# these two files' rollbacks the only thing keeping them apart.
TEST_USER = 901

# A window entirely inside one month, so no partition has to be created for it.
FIRST = date(2026, 3, 2)
THROUGH = date(2026, 3, 10)


@pytest_asyncio.fixture
async def user(conn: psycopg.AsyncConnection) -> int:
    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
        VALUES (%s, 'pnl-contract-test@localhost', '!', 'USD', 'UTC')
        ON CONFLICT (id) DO NOTHING
        """,
        (TEST_USER,),
    )
    return TEST_USER


async def account(conn: psycopg.AsyncConnection, name: str) -> int:
    cur = await conn.execute(
        """
        INSERT INTO account (user_id, name, kind, base_currency)
        VALUES (%s, %s, 'brokerage', 'USD')
        RETURNING id
        """,
        (TEST_USER, name),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def instrument(conn: psycopg.AsyncConnection, symbol: str) -> int:
    cur = await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('crypto', 'CRYPTO', %s, 'USD', 'created and rolled back by a test')
        RETURNING id
        """,
        (symbol,),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def buy(
    conn: psycopg.AsyncConnection,
    instrument_id: int,
    account_id: int,
    quantity: str,
    price: str,
    day: date = FIRST,
) -> None:
    await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date, quantity,
                         price, fee, currency, source)
        VALUES (%s, %s, %s, 'buy', %s, %s, %s, 0, 'USD', 'manual')
        """,
        (TEST_USER, account_id, instrument_id, day, Decimal(quantity), Decimal(price)),
    )


async def closes(conn: psycopg.AsyncConnection, instrument_id: int, price: str) -> None:
    """One `raw` close per day of the window, so every day can be stated."""
    day = FIRST
    bars = []
    while day <= THROUGH:
        bars.append(
            DailyBar(
                instrument_id=instrument_id,
                bar_date=day,
                adjust_kind="raw",
                open=Decimal(price),
                high=Decimal(price),
                low=Decimal(price),
                close=Decimal(price),
                volume=Decimal("1"),
                src="binance_rest",
                as_of=datetime(day.year, day.month, day.day, 23, 59, tzinfo=UTC),
            )
        )
        day = date.fromordinal(day.toordinal() + 1)
    await upsert_daily_bars(conn, bars)


@pytest_asyncio.fixture
async def two_holdings(conn: psycopg.AsyncConnection, user: int) -> dict[str, int]:
    """AAPLX in one account, MSFTX in another -- the shape the scope tests need.

    Two accounts rather than one, because the interesting refusal is a symbol that exists
    and is held somewhere the caller did not ask about. With both in one account that state
    is unreachable and the test would pass while checking nothing.
    """
    first, second = await account(conn, "first"), await account(conn, "second")
    a, m = await instrument(conn, "AAPLX"), await instrument(conn, "MSFTX")
    await buy(conn, a, first, "10", "100")
    await buy(conn, m, second, "5", "200")
    await closes(conn, a, "120")
    await closes(conn, m, "180")
    return {"AAPLX": a, "MSFTX": m, "first": first, "second": second}


async def test_the_portfolio_series_covers_both_holdings(conn, two_holdings):
    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1W", through=THROUGH
    )
    assert result.available
    assert result.symbol is None
    assert result.unavailable_kind is None
    # 10 * (120 - 100) = +200, and 5 * (180 - 200) = -100.
    assert result.points[-1].unrealized == "100"
    assert {c.symbol for c in result.contributions} == {"AAPLX", "MSFTX"}


async def test_a_subject_narrows_the_series_and_echoes_the_stored_spelling(conn, two_holdings):
    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1W", symbol="aaplx", through=THROUGH
    )
    assert result.available
    # The spelling the table holds, not the one that was asked for: a control marks the
    # segment in force by comparing against this, and `AAPLX` never matches `aaplx`.
    assert result.symbol == "AAPLX"
    assert result.points[-1].unrealized == "200"
    assert [c.symbol for c in result.contributions] == ["AAPLX"]


async def test_the_parts_sum_to_the_whole(conn, two_holdings):
    """The claim that makes one endpoint serving both scopes worth having.

    A per-instrument series computed by a second function could disagree with the portfolio
    series it is supposed to be a part of. This one is the same fold over a smaller ledger,
    so the two cannot -- and that is asserted rather than argued.
    """
    whole = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1W", through=THROUGH
    )
    parts = [
        await portfolio.get_period_pnl(
            conn, user_id=TEST_USER, range_name="1W", symbol=symbol, through=THROUGH
        )
        for symbol in ("AAPLX", "MSFTX")
    ]
    assert all(part.available for part in parts)
    for index, point in enumerate(whole.points):
        total = sum(Decimal(part.points[index].unrealized) for part in parts)
        assert total == Decimal(point.unrealized), point.day


async def test_a_symbol_held_in_another_account_is_not_a_missing_symbol(conn, two_holdings):
    """The distinction the frontend cannot make and therefore must not guess at.

    Telling somebody who narrowed to one account that their holding does not exist sends
    them to look for a data defect; telling them it is held elsewhere sends them to the
    account switcher. Same HTTP status, two answers.
    """
    held_elsewhere = await portfolio.get_period_pnl(
        conn,
        user_id=TEST_USER,
        account_id=two_holdings["second"],
        range_name="1W",
        symbol="AAPLX",
        through=THROUGH,
    )
    assert held_elsewhere.available is False
    assert held_elsewhere.unavailable_kind == "not_held_in_scope"
    # The scope is still echoed, so the refusal can name it.
    assert held_elsewhere.symbol == "AAPLX"

    never_existed = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1W", symbol="NOPEX", through=THROUGH
    )
    assert never_existed.available is False
    assert never_existed.unavailable_kind == "unknown_symbol"
    assert never_existed.symbol == "NOPEX"
    assert held_elsewhere.unavailable_kind != never_existed.unavailable_kind


async def test_the_same_symbol_in_its_own_account_is_available(conn, two_holdings):
    """The other half of the test above, and the half that keeps it honest.

    Without this, the scope filter could be refusing every account-scoped request and both
    assertions above would still pass.
    """
    result = await portfolio.get_period_pnl(
        conn,
        user_id=TEST_USER,
        account_id=two_holdings["first"],
        range_name="1W",
        symbol="AAPLX",
        through=THROUGH,
    )
    assert result.available
    assert result.points[-1].unrealized == "200"


async def test_the_two_intraday_ranges_refuse_for_different_reasons(conn, two_holdings):
    """`1H` and `1D` are not one refusal, and the wire has to say so.

    `1D` needs minute bars that Alpaca serves for any window ending before today, so it is
    "not collected yet". `1H` needs a market trading in the hour, which a portfolio holding
    a 24-hour pair and a US equity cannot have for both, so no amount of collecting fixes
    it. One shared kind would tell a reader to wait for a backfill that will not help.
    """
    hour = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1H", through=THROUGH
    )
    session = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1D", through=THROUGH
    )
    assert hour.unavailable_kind == "intraday_hour"
    assert session.unavailable_kind == "intraday_session"
    assert hour.unavailable_kind != session.unavailable_kind
    # Both still name the range they were asked about, so the pressed segment can report.
    assert (hour.range, session.range) == ("1H", "1D")


async def test_a_bad_symbol_is_reported_ahead_of_an_unanswerable_range(conn, two_holdings):
    """Of the two problems in this request, only one is the caller's to fix."""
    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1H", symbol="NOPEX", through=THROUGH
    )
    assert result.unavailable_kind == "unknown_symbol"


async def test_every_refusal_carries_a_kind_and_prose_together(conn, two_holdings):
    """`available: false` never arrives without both halves.

    The kind is what a client switches on and the prose is the diagnostic beside it. A
    refusal missing the kind falls back to a generic sentence, and one missing the prose
    leaves nothing in the `title` for whoever wants the specifics -- so neither may be
    optional, and the pairing is asserted over every reachable kind rather than one.
    """
    cases = [
        {"range_name": "nonsense"},
        {"range_name": "1H"},
        {"range_name": "1D"},
        {"range_name": "1W", "symbol": "NOPEX"},
        {"range_name": "1W", "symbol": "AAPLX", "account_id": two_holdings["second"]},
    ]
    seen = set()
    for case in cases:
        result = await portfolio.get_period_pnl(
            conn, user_id=TEST_USER, through=THROUGH, **case
        )
        assert result.available is False, case
        assert result.unavailable_kind in portfolio.UNAVAILABLE_KINDS, case
        assert result.unavailable_reason, case
        assert result.points == (), case
        seen.add(result.unavailable_kind)
    # Five cases, five distinct kinds: a shared kind would make one of these vacuous.
    assert len(seen) == len(cases)


async def test_a_scope_holding_nothing_at_all_is_not_a_missing_symbol(conn, user):
    """An empty ledger says so, rather than blaming a symbol nobody asked about."""
    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1W", through=THROUGH
    )
    assert result.unavailable_kind == "no_transactions"
    assert result.symbol is None


# --------------------------------------------------------------------------- 1D
#
# `1D` is answered from `minute_bar` as of Unit 22. Which session it draws is a **data**
# question -- the newest UTC day on which every held instrument has bars -- so these tests
# make that state rather than assuming a backfill has run.


async def minutes(
    conn: psycopg.AsyncConnection,
    instrument_id: int,
    session: date,
    prices: dict[int, str],
    src: str = "binance_rest",
) -> None:
    """Minute bars at the given minutes-past-midnight, deliberately sparse.

    Sparse because that is what a real session looks like: AAPL answers 865 bars across
    sixteen hours, not 960, and a consumer that could not carry a price across a quiet minute
    would withhold most of every real day.
    """
    await upsert_minute_bars(
        conn,
        [
            TickMinuteBar(
                instrument_id=instrument_id,
                bucket=datetime(session.year, session.month, session.day, tzinfo=UTC)
                + timedelta(minutes=offset),
                open=Decimal(price),
                high=Decimal(price),
                low=Decimal(price),
                close=Decimal(price),
                volume=Decimal("1"),
                tick_count=3,
                src=src,
            )
            for offset, price in prices.items()
        ],
    )


@pytest_asyncio.fixture
async def one_session(conn: psycopg.AsyncConnection, two_holdings: dict[str, int]) -> date:
    """Minute bars for both holdings on one day inside the window."""
    session = date(2026, 3, 9)
    await minutes(conn, two_holdings["AAPLX"], session, {0: "120", 600: "130"})
    await minutes(conn, two_holdings["MSFTX"], session, {0: "180", 600: "190"})
    return session


async def test_1d_draws_the_newest_session_every_holding_has_bars_for(conn, one_session):
    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1D", through=THROUGH
    )
    assert result.available, result.unavailable_reason
    assert result.resolution == "minute"
    # One session, so both ends of the window are that day and the minutes are on the points.
    assert result.start == result.end == one_session
    assert len(result.points) == 1440
    assert result.points[0].at is not None
    assert result.points[0].at.hour == 0
    assert result.points[-1].at is not None
    assert result.points[-1].at.hour == 23


async def test_a_price_is_carried_across_the_minutes_that_did_not_print(conn, one_session):
    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1D", through=THROUGH
    )
    by_minute = {p.at: p.unrealized for p in result.points}
    first = min(m for m in by_minute if m is not None)
    # 10 * (120 - 100) + 5 * (180 - 200) = 100, held until the 10:00 bars land.
    assert by_minute[first] == "100"
    assert by_minute[first + timedelta(minutes=599)] == "100"
    # 10 * (130 - 100) + 5 * (190 - 200) = 250, then carried to the end of the day.
    assert by_minute[first + timedelta(minutes=600)] == "250"
    assert by_minute[first + timedelta(minutes=1439)] == "250"


async def test_a_day_the_portfolio_did_not_exist_on_is_not_a_candidate(conn, two_holdings):
    """The regression this exists for drew 1,440 points of zero.

    A day before the first purchase holds nothing, so *every* holding trivially has a bar and
    the coverage check said "fully covered". `1D` then answered `available` with a flat zero
    line for a portfolio that did not exist yet -- exactly the reading "missing is not zero"
    forbids, and it was found by a test that was checking something else.
    """
    # Bars only on a day before the ledger's first transaction (FIRST is 2026-03-02).
    before = date(2026, 3, 1)
    await minutes(conn, two_holdings["AAPLX"], before, {0: "120"})
    await minutes(conn, two_holdings["MSFTX"], before, {0: "180"})

    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1D", through=THROUGH
    )
    assert result.available is False
    assert result.unavailable_kind == "intraday_session"


async def test_1d_walks_back_past_a_session_holding_a_transaction(conn, two_holdings):
    """`txn` has a trade date and no time, so a session with a trade in it is unstatable.

    Refusing outright would be defensible; walking back to the newest session that *can* be
    stated is more use, and the session drawn is on the wire so nothing is silent about which
    day it is. This is the branch the demo ledger can never reach -- its newest trade is
    months old -- so the state is made here rather than hoped for.
    """
    blocked, statable = date(2026, 3, 9), date(2026, 3, 6)
    for day in (blocked, statable):
        await minutes(conn, two_holdings["AAPLX"], day, {0: "120"})
        await minutes(conn, two_holdings["MSFTX"], day, {0: "180"})
    await buy(conn, two_holdings["AAPLX"], two_holdings["first"], "1", "300", day=blocked)

    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1D", through=THROUGH
    )
    assert result.available, result.unavailable_reason
    # The newest *statable* session, not the newest covered one.
    assert result.start == statable


async def test_every_session_holding_a_transaction_refuses_with_its_own_kind(
    conn, two_holdings
):
    """And when there is nowhere to walk back to, the refusal names that cause specifically.

    `session_unstatable` rather than `intraday_session`: one says the bars are missing and a
    backfill fixes it, the other says the bars are there and the ledger cannot support the
    question. Sending somebody to run a backfill for the second would waste their time.
    """
    session = date(2026, 3, 9)
    await minutes(conn, two_holdings["AAPLX"], session, {0: "120"})
    await minutes(conn, two_holdings["MSFTX"], session, {0: "180"})
    await buy(conn, two_holdings["AAPLX"], two_holdings["first"], "1", "300", day=session)

    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1D", through=THROUGH
    )
    assert result.available is False
    assert result.unavailable_kind == "session_unstatable"
    assert "no time of day" in (result.unavailable_reason or "")


async def test_a_daily_range_carries_no_instant_and_1d_carries_one(conn, one_session):
    """`at` is null for a daily point and set for a minute one, and `resolution` says which.

    Two fields rather than one that changes meaning: a daily point genuinely has no instant,
    because Alpaca gives a session start and no close time and inventing 20:00Z would be our
    clock wearing the provider's.
    """
    daily = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1W", through=THROUGH
    )
    session = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1D", through=THROUGH
    )
    assert daily.resolution == "daily"
    assert {p.at for p in daily.points} == {None}
    assert session.resolution == "minute"
    assert all(p.at is not None for p in session.points)
    # Every minute point still names the session it belongs to.
    assert {p.day for p in session.points} == {one_session}


async def test_1d_scoped_to_one_holding(conn, one_session, two_holdings):
    """The subject scope from Unit 21 works at this resolution too, with no extra code."""
    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1D", symbol="AAPLX", through=THROUGH
    )
    assert result.available, result.unavailable_reason
    assert result.symbol == "AAPLX"
    # 10 * (120 - 100) with no MSFTX in it.
    assert result.points[0].unrealized == "200"


async def test_1h_is_still_refused_and_says_a_backfill_will_not_help(conn, one_session):
    """The asymmetry Unit 21 put on the wire, now that its sibling is answered.

    With minute bars stored, `1H` must still refuse -- and for its own reason. If it started
    answering because the data arrived, the design refusal was never a design refusal.
    """
    result = await portfolio.get_period_pnl(
        conn, user_id=TEST_USER, range_name="1H", through=THROUGH
    )
    assert result.available is False
    assert result.unavailable_kind == "intraday_hour"
    assert "no backfill" in (result.unavailable_reason or "")
