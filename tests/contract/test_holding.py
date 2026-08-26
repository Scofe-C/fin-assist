"""`get_holding` and `get_holding_txns` against real Postgres and Redis.

Three things a pure test cannot see, and all three are the reason this unit exists.

**The detail row is the list row.** `get_holding` picks its position out of the whole
portfolio's valuation, so `weight` and `cost_share` carry portfolio-wide denominators. A
per-holding valuation would report both as 100% -- correct arithmetic over the wrong
denominator, and the failure would be invisible in every single-holding fixture. So the
assertion is made against `get_portfolio` over the same ledger, on a portfolio with two
holdings, because with one it is vacuous.

**The transaction table answers while the fold refuses.** `page-holding-detail.md`'s
acceptance criterion 2 requires a row shown as `no rule` on a page whose figures have been
replaced by the fold failure. The spec names `transfer_in`; since Unit 44 gave the transfers
rules the only kind that can play that part is `fee`. That is only true if the two reads have
independent failure modes, which a shared query would destroy -- and a test that never
inserts an unfoldable row would pass either way.

**The two subject refusals are different rows in the database.** `unknown_symbol` needs a
symbol no `instrument` row has; `not_held_in_scope` needs one that exists and is held in
another account. Both halves are asserted in both directions, because a filter that refused
everything would satisfy either one alone.

Own user, own accounts, own instruments, all rolled back -- user 1 carries the committed
demo portfolio and a test reading it depends on state it cannot see.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio

from app.domain import ledger
from app.services import portfolio
from app.services.ingest_poll import settled_utc_day
from app.store.bars import DailyBar, upsert_daily_bars

pytestmark = pytest.mark.asyncio

# Distinct from `test_period_pnl.py`'s 901 and `test_portfolio.py`'s: sharing an id would
# make two modules' rollbacks the only thing keeping them apart.
TEST_USER = 902

DAY = date(2026, 3, 2)


@pytest_asyncio.fixture
async def user(conn: psycopg.AsyncConnection) -> int:
    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
        VALUES (%s, 'holding-contract-test@localhost', '!', 'USD', 'UTC')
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
        VALUES ('crypto', 'CRYPTO', %s, 'USD', %s)
        RETURNING id
        """,
        (symbol, f"{symbol}, created and rolled back by a test"),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def txn(
    conn: psycopg.AsyncConnection,
    instrument_id: int,
    account_id: int,
    kind: str,
    *,
    quantity: str,
    price: str | None = None,
    fee: str = "0",
    day: date = DAY,
    reverses: int | None = None,
) -> int:
    cur = await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date, quantity,
                         price, fee, currency, source, reverses_txn_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'USD', 'manual', %s)
        RETURNING id
        """,
        (
            TEST_USER,
            account_id,
            instrument_id,
            kind,
            day,
            Decimal(quantity),
            None if price is None else Decimal(price),
            Decimal(fee),
            reverses,
        ),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


@pytest_asyncio.fixture
async def two_holdings(conn: psycopg.AsyncConnection, user: int) -> dict[str, int]:
    """HOLDA in one account, HOLDB in another, plus HOLDC that exists and is not held.

    Two *different* sizes on purpose: the shares this file checks are fractions, and two
    equal holdings would make a 50% share indistinguishable from several wrong answers.
    """
    first, second = await account(conn, "first"), await account(conn, "second")
    a, b = await instrument(conn, "HOLDA"), await instrument(conn, "HOLDB")
    unheld = await instrument(conn, "HOLDC")
    await txn(conn, a, first, "buy", quantity="10", price="100", fee="1")
    await txn(conn, b, second, "buy", quantity="5", price="60")
    return {"HOLDA": a, "HOLDB": b, "HOLDC": unheld, "first": first, "second": second}


# -- the shares are the portfolio's -------------------------------------------------


async def test_the_detail_row_is_byte_for_byte_the_row_the_list_page_renders(
    conn, redis_client, two_holdings
):
    """The claim the whole design rests on, asserted against the list endpoint itself.

    Not against an expected literal. A literal would be satisfied by a second computation
    that happened to agree today, and what is being claimed is that there **is** no second
    computation -- so the comparison has to be against the other consumer's own output.
    """
    whole = await portfolio.get_portfolio(conn, redis_client, user_id=TEST_USER)
    listed = {row.symbol: row for row in whole.positions}

    for symbol in ("HOLDA", "HOLDB"):
        detail = await portfolio.get_holding(
            conn, redis_client, user_id=TEST_USER, symbol=symbol
        )
        assert detail.available, symbol
        assert detail.position is not None
        assert detail.position.as_json() == listed[symbol].as_json(), symbol


async def test_cost_share_is_a_fraction_of_the_portfolio_and_not_of_the_holding(
    conn, redis_client, two_holdings
):
    """The defect a per-holding valuation would have shipped, named.

    HOLDA cost 1001 (10 at 100 plus a capitalised fee) against HOLDB's 300, so neither share
    is 1 and neither is 0.5. Valuing one holding alone would answer exactly 1 for both, which
    reads as "this is your whole portfolio" on a page about one position.
    """
    detail = await portfolio.get_holding(conn, redis_client, user_id=TEST_USER, symbol="HOLDA")
    assert detail.position is not None
    share = detail.position.cost_share
    assert share is not None
    assert Decimal(share) < Decimal("1")
    # 1001 / 1301, to the scale the serializer uses.
    assert Decimal(share) == (Decimal("1001") / Decimal("1301")).quantize(Decimal(share))


async def test_scoping_to_an_account_changes_the_denominator_and_says_so(
    conn, redis_client, two_holdings
):
    """Scoped to the account holding it alone, HOLDA really is the whole cost basis.

    So the 1 that would have been a defect above is the right answer here, and the pair is
    what shows the field is a share *of the scope asked about* rather than a constant.
    """
    scoped = await portfolio.get_holding(
        conn,
        redis_client,
        user_id=TEST_USER,
        symbol="HOLDA",
        account_id=two_holdings["first"],
    )
    assert scoped.position is not None
    assert scoped.position.cost_share == "1"


async def test_data_quality_is_about_this_holding_and_not_the_portfolio(
    conn, redis_client, two_holdings
):
    """A reader on HOLDA's page must not be told that HOLDB is unpriced.

    Neither is priced here -- there is no Redis key and no bar for either -- so the
    interesting half is the denominator: `1/1` or `0/1`, never `0/2`.
    """
    detail = await portfolio.get_holding(conn, redis_client, user_id=TEST_USER, symbol="HOLDA")
    assert detail.data_quality.as_json()["coverage"] in ("0/1", "1/1")
    assert detail.data_quality.requested == 1


# -- the two subject refusals -------------------------------------------------------


async def test_a_symbol_no_instrument_has_is_unknown_symbol(conn, redis_client, two_holdings):
    detail = await portfolio.get_holding(
        conn, redis_client, user_id=TEST_USER, symbol="NOSUCHTHING"
    )
    assert detail.available is False
    assert detail.unavailable_kind == "unknown_symbol"
    assert detail.position is None
    # Nothing is named, because there is nothing to name -- and the symbol that was asked
    # about goes into `unresolved`, which is what that field is for.
    assert detail.symbol is None
    assert detail.data_quality.unresolved == ("NOSUCHTHING",)


async def test_an_instrument_held_in_another_account_is_not_held_in_scope(
    conn, redis_client, two_holdings
):
    """The refusal that must not read as "no such symbol".

    Told that their HOLDB does not exist, a reader who has narrowed to `first` goes looking
    for a data defect. Told it is not held in this scope, they reach for the switcher.
    """
    detail = await portfolio.get_holding(
        conn,
        redis_client,
        user_id=TEST_USER,
        symbol="HOLDB",
        account_id=two_holdings["first"],
    )
    assert detail.available is False
    assert detail.unavailable_kind == "not_held_in_scope"
    # The instrument is real, so it is named. That is what lets the page say "HOLDB is not
    # held in this account" instead of "not found".
    assert detail.symbol == "HOLDB"
    assert detail.name is not None
    assert detail.exchange == "CRYPTO"


async def test_the_same_symbol_is_available_under_the_other_scope(
    conn, redis_client, two_holdings
):
    """The other direction, and without it the test above passes with everything refused."""
    detail = await portfolio.get_holding(
        conn,
        redis_client,
        user_id=TEST_USER,
        symbol="HOLDB",
        account_id=two_holdings["second"],
    )
    assert detail.available is True
    assert detail.unavailable_kind is None


async def test_an_instrument_that_exists_and_was_never_held_is_also_not_held_in_scope(
    conn, redis_client, two_holdings
):
    """Held nowhere is the same fact as held elsewhere, from this endpoint's position.

    Deliberately not a third kind. The reason string says "it may be held in another
    account", which is true of both and is a hedge rather than a claim -- and this service
    cannot tell them apart without reading a scope it was not given.
    """
    detail = await portfolio.get_holding(conn, redis_client, user_id=TEST_USER, symbol="HOLDC")
    assert detail.available is False
    assert detail.unavailable_kind == "not_held_in_scope"


async def test_the_symbol_is_matched_case_insensitively_and_echoed_as_stored(
    conn, redis_client, two_holdings
):
    """A URL gets typed by hand, so `/holdings/holda` has to work.

    Echoing the stored spelling matters for the same reason it does on `/v1/pnl`: a control
    marks itself active by comparing against this, and `holda` never matches `HOLDA`.
    """
    detail = await portfolio.get_holding(conn, redis_client, user_id=TEST_USER, symbol="holda")
    assert detail.available
    assert detail.symbol == "HOLDA"


# -- the ledger read -----------------------------------------------------------------


async def test_the_ledger_is_newest_first(conn, redis_client, two_holdings):
    """Reverse chronological, and the id breaks a same-day tie.

    The order is the opposite of the fold's, which is why this read has its own return type:
    handing a `list[LedgerEntry]` to `fold_positions` is a type error rather than a plausible
    wrong answer.
    """
    later = await txn(
        conn,
        two_holdings["HOLDA"],
        two_holdings["first"],
        "buy",
        quantity="1",
        price="150",
        day=date(2026, 4, 1),
    )
    same_day = await txn(
        conn, two_holdings["HOLDA"], two_holdings["first"], "buy", quantity="2", price="110"
    )

    result = await portfolio.get_holding_txns(conn, user_id=TEST_USER, symbol="HOLDA")
    assert result.available
    ids = [row["txn_id"] for row in result.txns]
    assert ids[0] == later
    # Two rows on `DAY`: the later-inserted one comes first, which `trade_date` alone cannot
    # decide and `id DESC` can.
    assert ids[1] == same_day


async def test_every_row_carries_the_effect_the_fold_would_have(conn, redis_client, two_holdings):
    """Six kinds, and the effect read off `domain/ledger` rather than restated here."""
    held, acct = two_holdings["HOLDA"], two_holdings["first"]
    await txn(conn, held, acct, "sell", quantity="-2", price="120")
    await txn(conn, held, acct, "dividend", quantity="10", price="0.5")
    await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date, quantity,
                         split_ratio, fee, currency, source)
        VALUES (%s, %s, %s, 'split', %s, 0, 2, 0, 'USD', 'manual')
        """,
        (TEST_USER, acct, held, DAY),
    )

    result = await portfolio.get_holding_txns(conn, user_id=TEST_USER, symbol="HOLDA")
    effects = {row["kind"]: row["fold_effect"] for row in result.txns}
    assert effects == {
        "buy": ledger.INCREASES,
        "sell": ledger.REDUCES,
        "dividend": ledger.INCOME_ONLY,
        "split": ledger.RESCALES,
    }
    assert all(row["stops_the_fold"] is False for row in result.txns)


async def test_the_ledger_answers_while_the_fold_refuses(conn, redis_client, two_holdings):
    """Acceptance criterion 2, and the reason these are two endpoints.

    A `fee` has no folding rule, so the figures for this holding cannot be computed -- and
    the row that caused it has to be visible, flagged, on the same page. One read serving
    both would 422 and take the explanation down with the symptom, which
    `page-holding-detail.md` calls the worst possible outcome.

    The kind used to be `transfer_in` and is `fee` since Unit 44 gave the transfers rules.
    That is worth a sentence rather than a silent edit: this test needs *a* kind the fold
    refuses, and there is exactly one left. If `fee` ever gains a rule this test has no
    subject, and the honest response then is to delete the whole refusal path rather than to
    find another way to break the fold.
    """
    await txn(conn, two_holdings["HOLDA"], two_holdings["first"], "fee", quantity="3")

    with pytest.raises(ledger.UnfoldableTxnError):
        await portfolio.get_holding(conn, redis_client, user_id=TEST_USER, symbol="HOLDA")

    # And the same read that would have failed answers in full.
    result = await portfolio.get_holding_txns(conn, user_id=TEST_USER, symbol="HOLDA")
    assert result.available
    offending = [row for row in result.txns if row["kind"] == "fee"]
    assert len(offending) == 1
    assert offending[0]["stops_the_fold"] is True
    assert offending[0]["fold_effect"] == ledger.NO_RULE
    # The rows that do fold are still reported as folding, so the flag identifies the cause
    # rather than condemning the whole table.
    assert any(row["stops_the_fold"] is False for row in result.txns)


async def test_a_matched_correction_names_its_target_and_stops_nothing(
    conn, redis_client, two_holdings
):
    """The pair, read out of real DDL, with both effects and neither refusal.

    **The kind is `sell`, and the schema is what forces that.** `txn`'s `sign_in` CHECK ties
    the sign to the kind, so undoing a purchase cannot be recorded as a `buy` of minus one
    share -- it is a negative `sell` carrying `reverses_txn_id`. `domain/ledger.mirror_of`
    encodes that mapping and this is the test that builds it out of the real constraint
    rather than out of a literal.

    This assertion used to be that such a row **stopped the fold**, and its flipping is Unit
    42. What still stops the fold is a correction whose target is not in the ledger, which is
    the test below -- so the two causes still have two tokens, and a reader sent to write a
    folding rule for `sell` would still find one already there.
    """
    original = await txn(
        conn, two_holdings["HOLDA"], two_holdings["first"], "buy", quantity="1", price="100"
    )
    await txn(
        conn,
        two_holdings["HOLDA"],
        two_holdings["first"],
        "sell",
        quantity="-1",
        price="100",
        reverses=original,
    )

    result = await portfolio.get_holding_txns(conn, user_id=TEST_USER, symbol="HOLDA")
    correction = [row for row in result.txns if row["reverses_txn_id"] == original]
    undone = [row for row in result.txns if row["txn_id"] == original]
    assert len(correction) == 1
    assert len(undone) == 1
    assert correction[0]["fold_effect"] == ledger.REVERSAL
    assert undone[0]["fold_effect"] == ledger.REVERSED
    assert correction[0]["stops_the_fold"] is False
    assert undone[0]["stops_the_fold"] is False

    # And the fold that used to refuse now answers, with the corrected purchase absent: the
    # fixture's own 10 shares remain and the 1 that was undone does not.
    holding = await portfolio.get_holding(conn, redis_client, user_id=TEST_USER, symbol="HOLDA")
    assert holding.position is not None
    # A string, because every amount crosses this boundary serialized -- `PositionRow` is a
    # wire row and `Decimal` never reaches it.
    assert holding.position.quantity == "10"


async def test_a_correction_whose_target_is_absent_still_stops_the_fold(
    conn, redis_client, two_holdings
):
    """The refusal did not go away; it narrowed to the row that cannot be paired.

    Nothing removes this row, so folding it as an ordinary sale would report realized P&L
    for a correction -- which is what the refusal was written for. It keeps its own token,
    distinct from `no_rule`, because the two send a reader to different work: one needs a
    folding rule written, the other needs the row this points at found.

    The FK makes an unresolvable pointer awkward to build on purpose, so this uses the one
    shape the schema permits: a correction naming a row in **another account**, which the
    scoped read does not return.
    """
    elsewhere = await txn(
        conn, two_holdings["HOLDA"], two_holdings["second"], "buy", quantity="1", price="100"
    )
    await txn(
        conn,
        two_holdings["HOLDA"],
        two_holdings["first"],
        "sell",
        quantity="-1",
        price="100",
        reverses=elsewhere,
    )

    scoped = await portfolio.get_holding_txns(
        conn, user_id=TEST_USER, symbol="HOLDA", account_id=two_holdings["first"]
    )
    orphan = [row for row in scoped.txns if row["reverses_txn_id"] == elsewhere]
    assert len(orphan) == 1
    assert orphan[0]["fold_effect"] == ledger.UNMATCHED_REVERSAL
    assert orphan[0]["fold_effect"] != ledger.NO_RULE
    assert orphan[0]["stops_the_fold"] is True

    with pytest.raises(ledger.UnfoldableTxnError, match="not in this ledger"):
        await portfolio.get_holding(
            conn,
            redis_client,
            user_id=TEST_USER,
            symbol="HOLDA",
            account_id=two_holdings["first"],
        )

    # And the ledger read still answers, which is acceptance criterion 2 all over again:
    # the row that caused the refusal is visible on the page reporting it.
    assert scoped.available


async def test_the_ledger_read_is_scoped_to_the_account_asked_about(
    conn, redis_client, two_holdings
):
    """And the unscoped read sees both, or the filter could be dropping everything."""
    await txn(
        conn, two_holdings["HOLDA"], two_holdings["second"], "buy", quantity="4", price="105"
    )

    combined = await portfolio.get_holding_txns(conn, user_id=TEST_USER, symbol="HOLDA")
    scoped = await portfolio.get_holding_txns(
        conn, user_id=TEST_USER, symbol="HOLDA", account_id=two_holdings["first"]
    )
    assert len(combined.txns) == 2
    assert len(scoped.txns) == 1
    assert {row["account_id"] for row in scoped.txns} == {two_holdings["first"]}


async def test_the_ledger_refuses_the_same_two_ways_the_holding_does(
    conn, redis_client, two_holdings
):
    """One vocabulary across both endpoints, asserted rather than assumed.

    An empty list would have been the easy answer for the second case and it is false: "this
    holding's ledger is empty" is not what is true of a symbol held in another account.
    """
    unknown = await portfolio.get_holding_txns(conn, user_id=TEST_USER, symbol="NOSUCHTHING")
    assert unknown.unavailable_kind == "unknown_symbol"
    assert unknown.txns == ()

    elsewhere = await portfolio.get_holding_txns(
        conn, user_id=TEST_USER, symbol="HOLDB", account_id=two_holdings["first"]
    )
    assert elsewhere.unavailable_kind == "not_held_in_scope"
    assert elsewhere.available is False
    assert elsewhere.txns == ()


async def test_every_refusal_uses_a_kind_the_closed_set_contains(conn, redis_client, two_holdings):
    """So a new refusal cannot ship without copy, on either endpoint.

    `unavailableKey` in the frontend falls back to a generic sentence rather than rendering
    the token, so a kind with no message is a vague sentence nobody wrote rather than a
    visible bug.
    """
    refusals = [
        await portfolio.get_holding(conn, redis_client, user_id=TEST_USER, symbol="NOPE"),
        await portfolio.get_holding(conn, redis_client, user_id=TEST_USER, symbol="HOLDC"),
    ]
    ledger_refusals = [
        await portfolio.get_holding_txns(conn, user_id=TEST_USER, symbol="NOPE"),
        await portfolio.get_holding_txns(conn, user_id=TEST_USER, symbol="HOLDC"),
    ]
    for result in (*refusals, *ledger_refusals):
        assert result.unavailable_kind in portfolio.SCOPE_UNAVAILABLE_KINDS
        assert result.unavailable_reason


# -- which figures are in which currency ---------------------------------------------


@pytest_asyncio.fixture
async def foreign_holding(conn: psycopg.AsyncConnection, user: int) -> dict[str, int]:
    """A EUR-priced instrument with a rate, beside the USD ones.

    The demo ledger has BTCEUR and a contract test may not read it, so this builds the state.
    Without a foreign row every currency question in this file is vacuous: converted and
    unconverted are the same number when the rate is 1.
    """
    acct = await account(conn, "foreign")
    cur = await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('crypto', 'CRYPTO', 'EURX', 'EUR', 'created and rolled back by a test')
        RETURNING id
        """
    )
    row = await cur.fetchone()
    assert row is not None
    instrument_id = row["id"]
    await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date, quantity,
                         price, fee, currency, source)
        VALUES (%s, %s, %s, 'buy', %s, 2, 1000, 0, 'EUR', 'manual')
        """,
        (TEST_USER, acct, instrument_id, DAY),
    )
    await conn.execute(
        """
        INSERT INTO fx_rate (base, quote, rate_date, rate, src, as_of)
        VALUES ('EUR', 'USD', %s, 1.25, 'frankfurter', now())
        ON CONFLICT DO NOTHING
        """,
        (DAY,),
    )
    return {"EURX": instrument_id, "account": acct}


async def test_the_ledger_figures_stay_in_the_instruments_currency(
    conn, redis_client, foreign_holding
):
    """**`cost_basis`, `realized_pnl` and `total_fees` are NOT converted, and must not be.**

    `value_positions` computes `cost_in_base` inside itself and never carries it out, because a
    row whose currency has no rate must still be able to state what it cost -- the same
    missing-versus-zero rule that keeps `total_cost` answerable. So a EUR holding's cost basis
    is EUR, while `market_value` and `unrealized` are in the base currency, and a renderer has
    to label the two groups differently.

    Pinned here because the frontend shipped the mistake for one commit: the detail page
    labelled all three with the base currency, which on the demo ledger's real EUR row printed
    "1,178.00 USD" beside a market value of "1,287.14 USD" -- a visible 9% gain on the same
    card as a stated -5.61%. Only rendering a foreign row found it, and this is what stops the
    opposite fix, converting `cost_basis` in the backend so the wrong label becomes right and
    every row with no rate loses a figure it could have stated.
    """
    result = await portfolio.get_holding(conn, redis_client, user_id=TEST_USER, symbol="EURX")
    assert result.available
    row = result.position
    assert row is not None

    # Unconverted: exactly quantity * avg_cost, in EUR. 2 * 1000.
    assert Decimal(row.cost_basis) == Decimal(row.quantity) * Decimal(row.avg_cost)
    assert Decimal(row.cost_basis) == Decimal("2000")
    assert row.currency == "EUR"
    # And the base currency is genuinely different, or none of the above discriminates.
    assert result.base_currency == "USD"


async def test_the_market_figures_are_in_the_base_currency(conn, redis_client, foreign_holding):
    """The other half, so the test above cannot pass with nothing ever converted.

    Without a price there is nothing to convert and both assertions would hold trivially, so
    this seeds a close and checks the rate was applied -- and that `fx_rate` reports it, which
    is what lets a page say which conversion produced the figure it shows.
    """
    # **The close has to be recent, and a skip here would be a vacuous guard.** A
    # `daily_close` is judged by `staleness.close_within_window`, a day rule -- so a bar dated
    # `DAY` (five months back, chosen elsewhere in this file to stay inside one partition) is
    # refused for display and every assertion below became unreachable. The first version of
    # this test skipped on exactly that and reported green, which is the guard-with-a-vacuous-
    # test shape ARCHITECTURE tracks repeatedly. `settled_utc_day()` is one UTC day back
    # and its month has a partition, because the backfill wrote into it.
    recent = settled_utc_day()
    await upsert_daily_bars(
        conn,
        [
            DailyBar(
                instrument_id=foreign_holding["EURX"],
                bar_date=recent,
                adjust_kind="raw",
                open=Decimal("1100"),
                high=Decimal("1100"),
                low=Decimal("1100"),
                close=Decimal("1100"),
                volume=Decimal("1"),
                src="binance_rest",
                as_of=datetime(recent.year, recent.month, recent.day, 23, 59, tzinfo=UTC),
            )
        ],
    )
    # The rate has to be published on or before the close's date, or `latest` has nothing to
    # apply and the row comes back refused for the *other* reason.
    #
    # **And this pair has to be the fixture's alone.** `value_positions` reads the *latest*
    # EUR/USD rate, not the one dated with the close -- so once `daily_fx` had run against the
    # real Frankfurter endpoint, today's published rate outranked the 1.25 inserted here and
    # this test failed reporting a perfectly correct 2567.18. That is the shape Unit 8's demo
    # data caused six times over: a test reading state another process writes depends on
    # something it cannot see. The delete is inside the rolled-back transaction, so it owns the
    # pair for the length of this test and gives it straight back.
    await conn.execute("DELETE FROM fx_rate WHERE base = 'EUR' AND quote = 'USD'")
    await conn.execute(
        """
        INSERT INTO fx_rate (base, quote, rate_date, rate, src, as_of)
        VALUES ('EUR', 'USD', %s, 1.25, 'frankfurter', now())
        """,
        (recent,),
    )
    result = await portfolio.get_holding(conn, redis_client, user_id=TEST_USER, symbol="EURX")
    row = result.position
    assert row is not None
    # Asserted, never skipped: if there is no market value the fixture is wrong and this test
    # has to say so rather than pass having checked nothing.
    assert row.market_value is not None, row.unavailable_reason

    # 2 * 1100 EUR at 1.25 = 2750 USD, against a cost of 2000 EUR = 2500 USD.
    assert Decimal(row.market_value) == Decimal("2750")
    assert Decimal(row.unrealized) == Decimal("250")
    # **And `cost_basis` is still EUR on the priced row**, which is the assertion that has
    # teeth. `value_positions` takes two different branches and only this one computes
    # `cost_in_base` at all -- so the test above, whose EURX has no price, cannot see a change
    # that converts it. Found by mutation: adding `base["cost_basis"] = cost_in_base` beside
    # the unrealised arithmetic left that test green, because it never reaches the line.
    assert Decimal(row.cost_basis) == Decimal("2000")
    assert Decimal(row.cost_basis) != Decimal(row.market_value) - Decimal(row.unrealized), (
        "cost_basis has been converted into the base currency; the detail page labels it with "
        "the instrument's currency and would now be wrong by the exchange rate"
    )
    # The rate that was used, with the date it was published for -- read off the conversion the
    # arithmetic multiplied by rather than looked up again.
    assert row.fx_rate == "1.25"
    assert row.fx_rate_date == recent
