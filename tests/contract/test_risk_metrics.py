"""`get_risk_metrics` against real Postgres and real Redis: the loading, not the arithmetic.

`domain/risk_model` owns every statistic and `tests/unit/test_risk_model.py` tests it with
no database. This owns what a pure test cannot see, and the list is short on purpose:

- that the `back` series is asked for first and the `raw` one only fills gaps, which is the
  one decision in this unit that lives in the service rather than the domain;
- that a return is dated by the day it *ends* on, because a whole-matrix off-by-one is
  invisible in a single series and only shows when two calendars are intersected;
- that the weights come from the portfolio's own valuation, so a concentration here cannot
  disagree with the weight `/holdings` renders;
- that a `numeric(12,8)` out of `ratio` crosses into JSON as a string rather than a float.

Every test builds its own user, accounts, instruments and bars inside the transaction and
rolls all of it back, for the reason `test_portfolio.py` records: user 1 carries the
committed demo portfolio, so a test that read it would depend on state it cannot see -- and
here that would be worse than usual, because the demo ledger's prices are meant to change.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio
from redis.asyncio import Redis

from app.domain import risk_model
from app.domain.ticks import Tick
from app.services import portfolio
from app.store import lastprice
from app.store.bars import DailyBar, upsert_daily_bars

pytestmark = pytest.mark.asyncio

# Not 1, not 900 and not 901: sharing an id with another module's fixtures would make the
# rollbacks the only thing keeping the two files apart.
TEST_USER = 902

# The window sits inside a single month so no partition has to be created, and it is long
# enough to clear `risk_model.MIN_CORR_OBS` -- which needs care, because a window shorter
# than 60 days makes every portfolio metric refuse and a test asserting a figure would then
# be asserting the refusal path instead.
THROUGH = date(2026, 3, 31)
SPAN = 120


@pytest_asyncio.fixture
async def user(conn: psycopg.AsyncConnection) -> int:
    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
        VALUES (%s, 'risk-contract@localhost', '!', 'USD', 'UTC')
        ON CONFLICT (id) DO NOTHING
        """,
        (TEST_USER,),
    )
    return TEST_USER


async def account(conn: psycopg.AsyncConnection, name: str) -> int:
    cur = await conn.execute(
        """
        INSERT INTO account (user_id, name, kind, base_currency)
        VALUES (%s, %s, 'brokerage', 'USD') RETURNING id
        """,
        (TEST_USER, name),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def instrument(
    conn: psycopg.AsyncConnection,
    symbol: str,
    *,
    asset_class: str = "equity",
    exchange: str = "XNAS",
) -> int:
    cur = await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES (%s, %s, %s, 'USD', 'created and rolled back by a test') RETURNING id
        """,
        (asset_class, exchange, symbol),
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
) -> None:
    await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date, quantity,
                         price, fee, currency, source)
        VALUES (%s, %s, %s, 'buy', %s, %s, %s, 0, 'USD', 'manual')
        """,
        (TEST_USER, account_id, instrument_id, THROUGH - timedelta(days=SPAN),
         Decimal(quantity), Decimal(price)),
    )


def price_path(*, first: str = "100", step: str = "1", days: int = SPAN) -> list[Decimal]:
    """The close series `bars` writes, as a value.

    A function rather than a loop inside `bars`, because a test asserting a sigma has to
    build the *same* series to know what to expect -- and the first version of that test
    rebuilt it from memory, got the amplitude wrong by a factor of two, and reported the
    service as reading the wrong adjustment series. The instrument was at fault, again.
    """
    out: list[Decimal] = []
    price = Decimal(first)
    for i in range(days):
        price = price + Decimal(step) * Decimal((-1) ** i)
        out.append(price)
    return out


async def bars(
    conn: psycopg.AsyncConnection,
    instrument_id: int,
    *,
    adjust_kind: str,
    first: str = "100",
    step: str = "1",
    days: int = SPAN,
    src: str = "alpaca",
) -> None:
    """A moving series, so returns exist and a sigma can be stated.

    The prices alternate around a rising level rather than being constant: a flat series
    has no variation, `ewma_sigma` correctly refuses it, and a test built on one would
    assert the `no_variation` path while looking like it asserted the happy one.
    """
    rows = []
    for i, price in enumerate(price_path(first=first, step=step, days=days)):
        day = THROUGH - timedelta(days=days - 1 - i)
        rows.append(
            DailyBar(
                instrument_id=instrument_id,
                bar_date=day,
                adjust_kind=adjust_kind,
                open=price,
                high=price,
                low=price,
                close=price,
                volume=Decimal("1"),
                src=src,
                as_of=datetime(day.year, day.month, day.day, 4, 0, tzinfo=UTC),
            )
        )
    await upsert_daily_bars(conn, rows)


async def price_now(
    conn: psycopg.AsyncConnection, client: Redis, instrument_id: int, price: str
) -> None:
    """A live last price, so the row is priced and therefore carries a weight.

    `src="alpaca"` rather than `"test"`: an unrecognised writer lands in
    `data_quality.simulated`, and these tests assert over that field.
    """
    stored = await lastprice.put(
        client,
        Tick(
            instrument_id=instrument_id,
            price=Decimal(price),
            as_of=datetime.now(UTC),
            src="alpaca",
        ),
        300,
    )
    assert stored, "the CAS refused the tick"


@pytest_asyncio.fixture
async def two_equities(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
) -> dict[str, int]:
    """Two priced equities with a full `back` series each -- the ordinary case."""
    acct = await account(conn, "main")
    a = await instrument(conn, "RSKA")
    b = await instrument(conn, "RSKB")
    for i, symbol_id in ((0, a), (1, b)):
        await buy(conn, symbol_id, acct, "10", "100")
        await bars(conn, symbol_id, adjust_kind="back", first=str(100 + i * 50))
        await price_now(conn, redis_client, symbol_id, str(120 + i * 50))
    return {"RSKA": a, "RSKB": b, "account": acct}


async def test_the_ordinary_case_states_every_metric_it_can(conn, redis_client, two_equities):
    got = await portfolio.get_risk_metrics(
        conn, redis_client, user_id=TEST_USER, as_of=THROUGH, window_days=SPAN
    )
    assert got.as_of == THROUGH
    assert got.window_start == THROUGH - timedelta(days=SPAN)
    assert got.base_currency == "USD"
    assert len(got.instruments) == 2
    for row in got.instruments:
        assert row.vol.sigma_daily is not None, row.symbol
        assert row.vol.sigma_unavailable is None, row.symbol
        assert row.move.z_score is not None, row.symbol

    by_name = {m.metric: m for m in got.metrics}
    assert sorted(by_name) == sorted(risk_model.PORTFOLIO_METRICS)
    for name in ("avg_pairwise_corr", "hhi", "top1_weight", "portfolio_sigma_ann",
                 "var95_1d", "es95_1d"):
        assert by_name[name].value is not None, name
    # The two that cannot be answered by any amount of data in this deployment.
    assert by_name["beta_vs_benchmark"].unavailable_kind == "no_benchmark"
    assert by_name["benchmark_sigma_percentile"].unavailable_kind == "no_benchmark"


async def test_the_back_series_is_used_where_it_exists(conn, redis_client, two_equities):
    got = await portfolio.get_risk_metrics(
        conn, redis_client, user_id=TEST_USER, as_of=THROUGH, window_days=SPAN
    )
    assert {r.adjust_kind for r in got.instruments} == {"back"}
    assert got.unadjusted == ()


async def test_a_back_series_is_preferred_even_when_a_raw_one_is_also_present(
    conn, redis_client, user
):
    """The load-bearing half, and the one a single-series fixture cannot see.

    Both series exist and they differ, so reading the wrong one gives a different sigma.
    That is the real shape: Unit 19 fetches `raw` and `back` together for every equity, so
    in production both rows are always there and "ask for back" is the only thing keeping
    a split out of the returns.
    """
    acct = await account(conn, "main")
    one = await instrument(conn, "RSKC")
    await buy(conn, one, acct, "10", "100")
    # Deliberately different scales: a raw series ten times as volatile as the adjusted one.
    await bars(conn, one, adjust_kind="back", first="100", step="1")
    await bars(conn, one, adjust_kind="raw", first="100", step="10")
    await price_now(conn, redis_client, one, "120")

    got = await portfolio.get_risk_metrics(
        conn, redis_client, user_id=TEST_USER, as_of=THROUGH, window_days=SPAN
    )
    (row,) = got.instruments
    assert row.adjust_kind == "back"
    assert got.unadjusted == ()
    # And the figure itself has to come from the quieter series, so this cannot pass by
    # reading either one. The raw series steps by 10 on a level near 100 and the back one
    # by 1, so their sigmas differ by roughly an order of magnitude -- computed here from
    # the same domain function rather than hard-coded, since the point is which series was
    # loaded and not what EWMA does to it.
    assert row.vol.sigma_daily is not None
    back_scale = risk_model.ewma_sigma(risk_model.log_returns(price_path(step="1")))
    raw_scale = risk_model.ewma_sigma(risk_model.log_returns(price_path(step="10")))
    assert back_scale is not None and raw_scale is not None and raw_scale > back_scale * 5
    assert row.vol.sigma_daily == back_scale


async def test_an_instrument_with_no_back_series_falls_back_to_raw_and_says_so(
    conn, redis_client, user
):
    """The crypto case. The substitution is exact for an instrument with no corporate
    actions, and it is still reported -- a reader comparing two sigmas is entitled to know
    they came from differently-provenanced series."""
    acct = await account(conn, "main")
    equity = await instrument(conn, "RSKD")
    coin = await instrument(conn, "RSKCOIN", asset_class="crypto", exchange="CRYPTO")
    for symbol_id in (equity, coin):
        await buy(conn, symbol_id, acct, "10", "100")
        await price_now(conn, redis_client, symbol_id, "120")
    await bars(conn, equity, adjust_kind="back")
    await bars(conn, coin, adjust_kind="raw", src="binance_rest")

    got = await portfolio.get_risk_metrics(
        conn, redis_client, user_id=TEST_USER, as_of=THROUGH, window_days=SPAN
    )
    kinds = {r.symbol: r.adjust_kind for r in got.instruments}
    assert kinds == {"RSKD": "back", "RSKCOIN": "raw"}
    assert got.unadjusted == ("RSKCOIN",)
    # The boring half: the equity is not swept into the report just because one row was.
    assert "RSKD" not in got.unadjusted
    # And a sigma is still stated for both, because the fallback is a substitution and not
    # a refusal.
    assert all(r.vol.sigma_daily is not None for r in got.instruments)


async def test_a_return_is_dated_by_the_day_it_ends_on(conn, redis_client, user):
    """A whole-matrix off-by-one is invisible in one series and fatal across two.

    Two instruments whose bar ranges are offset by one day must share exactly the overlap
    minus one return, not the overlap: if returns were dated by the *earlier* close, every
    series would shift one session and the intersection would silently move.
    """
    acct = await account(conn, "main")
    a = await instrument(conn, "RSKE")
    b = await instrument(conn, "RSKF")
    for symbol_id in (a, b):
        await buy(conn, symbol_id, acct, "10", "100")
        await price_now(conn, redis_client, symbol_id, "120")
    await bars(conn, a, adjust_kind="back", days=SPAN)
    await bars(conn, b, adjust_kind="back", days=SPAN - 10)

    got = await portfolio.get_risk_metrics(
        conn, redis_client, user_id=TEST_USER, as_of=THROUGH, window_days=SPAN
    )
    # The shorter instrument has SPAN-10 bars, so SPAN-11 returns, and the longer one
    # covers all of those days. The shared window is therefore the shorter return count.
    assert got.common_days == SPAN - 11
    assert {r.vol.n_obs for r in got.instruments} == {SPAN - 1, SPAN - 11}


async def test_an_unpriced_holding_withholds_every_weighted_metric_and_no_other(
    conn, redis_client, user
):
    """The condition is the board's, and it is all-or-nothing.

    The third instrument gets bars but no price, so `value_positions` withholds every
    weight -- and the correlation, which needs no market value, must survive that. A
    predicate that refused everything would pass the first half of this on its own.
    """
    acct = await account(conn, "main")
    a = await instrument(conn, "RSKG")
    b = await instrument(conn, "RSKH")
    for symbol_id in (a, b):
        await buy(conn, symbol_id, acct, "10", "100")
        await bars(conn, symbol_id, adjust_kind="back")
    await price_now(conn, redis_client, a, "120")
    # b is deliberately never priced.

    got = await portfolio.get_risk_metrics(
        conn, redis_client, user_id=TEST_USER, as_of=THROUGH, window_days=SPAN
    )
    by_name = {m.metric: m for m in got.metrics}
    for name in ("hhi", "top1_weight", "portfolio_sigma_ann", "var95_1d", "es95_1d"):
        assert by_name[name].unavailable_kind == "weights_withheld", name
    assert by_name["avg_pairwise_corr"].value is not None


async def test_a_position_sold_to_zero_is_not_in_the_risk_block(conn, redis_client, user):
    """It has no weight and no risk to describe, and leaving it in would drag the window
    back to whenever it was sold."""
    acct = await account(conn, "main")
    kept = await instrument(conn, "RSKI")
    gone = await instrument(conn, "RSKJ")
    for symbol_id in (kept, gone):
        await buy(conn, symbol_id, acct, "10", "100")
        await bars(conn, symbol_id, adjust_kind="back")
        await price_now(conn, redis_client, symbol_id, "120")
    await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date, quantity,
                         price, fee, currency, source)
        VALUES (%s, %s, %s, 'sell', %s, -10, 120, 0, 'USD', 'manual')
        """,
        (TEST_USER, acct, gone, THROUGH),
    )
    got = await portfolio.get_risk_metrics(
        conn, redis_client, user_id=TEST_USER, as_of=THROUGH, window_days=SPAN
    )
    assert [r.symbol for r in got.instruments] == ["RSKI"]
    assert got.data_quality.requested == 1
    # And `data_quality` describes the same row set. The valuation still produces a row for
    # the closed position, and passing its stale/simulated lists straight through named a
    # symbol that appears nowhere else in the payload -- found by invoking the tool against
    # the demo ledger, where KO is sold to zero and was being reported as a stale symbol of
    # a result that had no KO row.
    assert "RSKJ" not in got.data_quality.stale
    assert "RSKJ" not in got.data_quality.simulated
    assert all(s in {"RSKI"} for s in got.data_quality.stale)


async def test_a_holding_with_no_bars_at_all_states_neither_a_sigma_nor_a_provenance(
    conn, redis_client, user
):
    """Three absences at once, and none of them may be a zero or an invented label."""
    acct = await account(conn, "main")
    priced = await instrument(conn, "RSKK")
    barren = await instrument(conn, "RSKL")
    for symbol_id in (priced, barren):
        await buy(conn, symbol_id, acct, "10", "100")
        await price_now(conn, redis_client, symbol_id, "120")
    await bars(conn, priced, adjust_kind="back")

    got = await portfolio.get_risk_metrics(
        conn, redis_client, user_id=TEST_USER, as_of=THROUGH, window_days=SPAN
    )
    rows = {r.symbol: r for r in got.instruments}
    assert rows["RSKL"].vol.sigma_daily is None
    assert rows["RSKL"].vol.sigma_unavailable == "insufficient_history"
    assert rows["RSKL"].vol.n_obs == 0
    # No series, so no provenance to claim. An empty string rather than "back" or "raw",
    # because naming one would assert where figures that do not exist came from.
    assert rows["RSKL"].adjust_kind == ""
    assert rows["RSKL"].symbol in got.data_quality.unresolved
    # It also empties the shared window, which is correct: it cannot be quietly dropped
    # from a portfolio figure it is part of.
    assert got.common_days == 0
    assert got.data_quality.as_json()["coverage"] == "1/2"
    # And the refusal names the right problem. Before the service passed bar-less holdings
    # through to the domain, this said `not_enough_holdings` for a two-holding portfolio --
    # which sends a reader to look at the ledger instead of at the bars.
    by_name = {m.metric: m for m in got.metrics}
    assert by_name["avg_pairwise_corr"].unavailable_kind == "insufficient_history"
    assert by_name["portfolio_sigma_ann"].unavailable_kind == "insufficient_history"


async def test_every_number_crosses_into_json_as_a_string(conn, redis_client, two_equities):
    """The `ratio` DOMAIN is `numeric(12,8)`; psycopg gives a Decimal and JSON must not
    see a float. Checked on the serialized bytes rather than on the DTO, because the
    conversion is what is under test."""
    got = await portfolio.get_risk_metrics(
        conn, redis_client, user_id=TEST_USER, as_of=THROUGH, window_days=SPAN
    )
    payload = json.loads(json.dumps(got.as_json()))
    for row in payload["instruments"]:
        for field in ("sigma_daily", "sigma_annual", "log_return", "simple_return",
                      "z_score", "percentile"):
            assert row[field] is None or isinstance(row[field], str), (row["symbol"], field)
    for metric in payload["metrics"]:
        assert metric["value"] is None or isinstance(metric["value"], str), metric["metric"]
    # And the counts stay integers -- a count is not money and a string would be worse.
    assert isinstance(payload["common_days"], int)
    # The confidence level is a fraction and so goes out as a string like the rest of
    # them, which is the whole reason it can be harvested at all.
    assert payload["var_confidence"] == "0.95"
    assert all(isinstance(r["n_obs"], int) for r in payload["instruments"])


async def test_the_tool_is_registered_and_answers_through_the_registry(
    conn, redis_client, two_equities
):
    """The 32KB cap trims the longest **top-level** list, so `instruments` and `metrics`
    have to sit at the top rather than nested inside an object."""
    from app.agent.results import MemoryTurnStore
    from app.agent.tools.impl import TOOLSET_VERSION, default_registry

    registry = default_registry(conn, redis_client, TEST_USER, MemoryTurnStore())
    assert "get_risk_metrics" in {d["name"] for d in registry.definitions()}
    # Bumped to 8 by Unit 49's second ref form, with no new name. The unit-level
    # guard in `test_context_retrieve.py` compares the names and the version as one
    # tuple; this line only needs the tool set this test was written against to be
    # current.
    assert TOOLSET_VERSION == "8"

    outcome = await registry.invoke("get_risk_metrics", {})
    assert not outcome.is_error, outcome.payload
    body = json.loads(json.dumps(outcome.payload))
    assert isinstance(body["instruments"], list)
    assert isinstance(body["metrics"], list)
    assert body["as_of"]
    assert "coverage" in body["data_quality"]


async def test_the_tool_refuses_an_as_of_rather_than_dropping_it(
    conn, redis_client, two_equities
):
    """A silently dropped argument makes the model report a figure as of a date it never
    used. `get_positions` refuses the same argument for the same reason."""
    from app.agent.results import MemoryTurnStore
    from app.agent.tools.impl import default_registry

    registry = default_registry(conn, redis_client, TEST_USER, MemoryTurnStore())
    outcome = await registry.invoke("get_risk_metrics", {"as_of": "2026-01-01"})
    assert outcome.is_error
    assert "as_of" in json.dumps(outcome.payload)
