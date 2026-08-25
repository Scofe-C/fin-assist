"""Writing a transaction, against the constraints that really refuse one.

Contract rather than unit, and the reason is the whole point of the file. What is
under test is `migrations/versions/002_ledger.py`'s four CHECKs -- `sign_in`,
`sign_out`, `need_px`, `need_ratio` -- plus the unique index that makes the write
idempotent. A write that passes against a fake and fails against Postgres has told you
nothing, and every one of those constraints lives in the database and nowhere else.

`tests/unit/test_signed_quantity.py` asserts the Python mirror of the same rules. Two
suites on purpose: a rule that passes there and fails here is a mirror that has drifted
from the constraint it copies, which is the one failure this arrangement exists to see.

Every test rolls back -- the `conn` fixture does it -- so nothing here reaches the demo
ledger, which matters more than usual: `txn` is append-only and there is no delete.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest

from app.services.ledger import (
    WRITE_OUTCOMES,
    add_transaction,
    list_instruments,
    today_for,
)
from app.store.ledger import accounts_for, insert_txn

DEMO_USER = 1
# Instrument 1 is AAPL, seeded by migration 013 and held in two accounts by 020.
AAPL = 1


async def _account(conn: psycopg.AsyncConnection) -> int:
    accounts = await accounts_for(conn, user_id=DEMO_USER)
    assert accounts, "migration 020 seeds three accounts for the demo user"
    return accounts[0].account_id


def _external_id() -> str:
    """A fresh id per call. The unique index is `(user_id, source, external_id)` and
    `source` is `'manual'` for everything written here, so a shared constant would make
    the second test in the file a conflict rather than an insert."""
    return f"test-{uuid4()}"


# -- the four CHECKs, asserted directly ------------------------------------------


@pytest.mark.asyncio
async def test_a_buy_with_a_negative_quantity_is_refused_by_the_database(
    conn: psycopg.AsyncConnection,
):
    """`sign_in`. Asserted through the store function rather than through the service,
    because the service applies the sign and can therefore never produce this row --
    which is exactly why the constraint has to be checked separately from the code that
    satisfies it."""
    account_id = await _account(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        await insert_txn(
            conn,
            user_id=DEMO_USER,
            account_id=account_id,
            instrument_id=AAPL,
            kind="buy",
            trade_date=date(2026, 1, 5),
            quantity=Decimal("-3"),
            price=Decimal("100"),
            fee=Decimal("0"),
            currency="USD",
            split_ratio=None,
            external_id=_external_id(),
        )


@pytest.mark.asyncio
async def test_a_sell_with_a_positive_quantity_is_refused_by_the_database(
    conn: psycopg.AsyncConnection,
):
    """`sign_out`, and the mirror image of the one above. This is the row a frontend
    that applied its own sign convention would produce, so it is the constraint that
    keeps `signed_quantity` from being merely a convention."""
    account_id = await _account(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        await insert_txn(
            conn,
            user_id=DEMO_USER,
            account_id=account_id,
            instrument_id=AAPL,
            kind="sell",
            trade_date=date(2026, 1, 5),
            quantity=Decimal("3"),
            price=Decimal("100"),
            fee=Decimal("0"),
            currency="USD",
            split_ratio=None,
            external_id=_external_id(),
        )


@pytest.mark.asyncio
async def test_a_buy_with_no_price_is_refused_by_the_database(
    conn: psycopg.AsyncConnection,
):
    """`need_px`."""
    account_id = await _account(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        await insert_txn(
            conn,
            user_id=DEMO_USER,
            account_id=account_id,
            instrument_id=AAPL,
            kind="buy",
            trade_date=date(2026, 1, 5),
            quantity=Decimal("3"),
            price=None,
            fee=Decimal("0"),
            currency="USD",
            split_ratio=None,
            external_id=_external_id(),
        )


@pytest.mark.asyncio
async def test_a_split_with_no_ratio_is_refused_by_the_database(
    conn: psycopg.AsyncConnection,
):
    """`need_ratio`."""
    account_id = await _account(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        await insert_txn(
            conn,
            user_id=DEMO_USER,
            account_id=account_id,
            instrument_id=AAPL,
            kind="split",
            trade_date=date(2026, 1, 5),
            quantity=Decimal("0"),
            price=None,
            fee=Decimal("0"),
            currency="USD",
            split_ratio=None,
            external_id=_external_id(),
        )


# -- idempotency -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_same_external_id_writes_once_and_says_so(
    conn: psycopg.AsyncConnection,
):
    """The property the whole write path rests on.

    `insert_txn` returns an id on an insert and **None** on a conflict, and the second
    call has to be distinguishable from the first. At-least-once delivery plus an
    append-only table means a replay is a thing that happened, and an audit table
    claiming two entries where somebody typed one has no correcting record.
    """
    account_id = await _account(conn)
    external_id = _external_id()
    kwargs = {
        "user_id": DEMO_USER,
        "account_id": account_id,
        "instrument_id": AAPL,
        "kind": "buy",
        "trade_date": date(2026, 1, 5),
        "quantity": Decimal("3"),
        "price": Decimal("100"),
        "fee": Decimal("1"),
        "currency": "USD",
        "split_ratio": None,
        "external_id": external_id,
    }

    first = await insert_txn(conn, **kwargs)
    second = await insert_txn(conn, **kwargs)

    assert first is not None
    assert second is None

    cur = await conn.execute(
        "SELECT count(*) AS n FROM txn WHERE user_id = %s AND source = 'manual' "
        "AND external_id = %s",
        (DEMO_USER, external_id),
    )
    row = await cur.fetchone()
    assert row is not None and row["n"] == 1


@pytest.mark.asyncio
async def test_a_manual_row_cannot_collide_with_a_seeded_one(
    conn: psycopg.AsyncConnection,
):
    """`source` is part of the unique index, the column default is `'manual'` and the
    seed writes `'csv'`. So the same `external_id` in both channels is two rows, which
    is what makes hand entry safe to add to a table a broker sync also writes to."""
    account_id = await _account(conn)
    external_id = _external_id()
    await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date,
                         quantity, price, fee, currency, source, external_id)
        VALUES (%s, %s, %s, 'buy', %s, 1, 100, 0, 'USD', 'csv', %s)
        """,
        (DEMO_USER, account_id, AAPL, date(2026, 1, 5), external_id),
    )

    written = await insert_txn(
        conn,
        user_id=DEMO_USER,
        account_id=account_id,
        instrument_id=AAPL,
        kind="buy",
        trade_date=date(2026, 1, 5),
        quantity=Decimal("1"),
        price=Decimal("100"),
        fee=Decimal("0"),
        currency="USD",
        split_ratio=None,
        external_id=external_id,
    )
    assert written is not None


# -- the service's own refusals ---------------------------------------------------


@pytest.mark.asyncio
async def test_a_written_transaction_reports_its_id(conn: psycopg.AsyncConnection):
    account_id = await _account(conn)
    result = await add_transaction(
        conn,
        user_id=DEMO_USER,
        account_id=account_id,
        instrument_id=AAPL,
        kind="buy",
        trade_date=date(2026, 1, 5),
        magnitude=Decimal("3"),
        price=Decimal("100"),
        fee=Decimal("1"),
        split_ratio=None,
        external_id=_external_id(),
    )
    assert result["outcome"] == "written"
    assert result["txn_id"] is not None


@pytest.mark.asyncio
async def test_a_replay_is_not_a_write(conn: psycopg.AsyncConnection):
    """`already_written` carries **no** `txn_id`, deliberately.

    Returning the pre-existing id would make a replay indistinguishable from a write to
    anything that read only that field, which is the distinction the outcome set exists
    for.
    """
    account_id = await _account(conn)
    external_id = _external_id()
    kwargs = {
        "user_id": DEMO_USER,
        "account_id": account_id,
        "instrument_id": AAPL,
        "kind": "buy",
        "trade_date": date(2026, 1, 5),
        "magnitude": Decimal("3"),
        "price": Decimal("100"),
        "fee": Decimal("1"),
        "split_ratio": None,
        "external_id": external_id,
    }
    assert (await add_transaction(conn, **kwargs))["outcome"] == "written"

    replay = await add_transaction(conn, **kwargs)
    assert replay["outcome"] == "already_written"
    assert replay["txn_id"] is None


@pytest.mark.asyncio
async def test_the_sell_the_service_writes_satisfies_sign_out(
    conn: psycopg.AsyncConnection,
):
    """The magnitude goes in unsigned and the stored row is negative.

    This is the end-to-end form of the sign rule, and it is the one that would catch
    `signed_quantity` being bypassed in the service -- which the unit test cannot see,
    because it never reaches an INSERT.
    """
    account_id = await _account(conn)
    result = await add_transaction(
        conn,
        user_id=DEMO_USER,
        account_id=account_id,
        instrument_id=AAPL,
        kind="sell",
        trade_date=date(2026, 1, 5),
        magnitude=Decimal("2"),
        price=Decimal("150"),
        fee=Decimal("0"),
        split_ratio=None,
        external_id=_external_id(),
    )
    assert result["outcome"] == "written"

    cur = await conn.execute("SELECT quantity FROM txn WHERE id = %s", (result["txn_id"],))
    row = await cur.fetchone()
    assert row is not None and row["quantity"] == Decimal("-2")


@pytest.mark.asyncio
async def test_the_currency_comes_off_the_instrument_and_not_the_caller(
    conn: psycopg.AsyncConnection,
):
    """There is no currency parameter to get wrong, and the stored row proves where it
    came from. `domain/valuation` assumes every input's currency is the instrument's;
    a form field able to contradict that is a defect waiting for its first
    multi-currency portfolio."""
    account_id = await _account(conn)
    result = await add_transaction(
        conn,
        user_id=DEMO_USER,
        account_id=account_id,
        instrument_id=AAPL,
        kind="buy",
        trade_date=date(2026, 1, 5),
        magnitude=Decimal("1"),
        price=Decimal("100"),
        fee=Decimal("0"),
        split_ratio=None,
        external_id=_external_id(),
    )
    cur = await conn.execute(
        """
        SELECT t.currency AS txn_currency, i.currency AS instrument_currency
        FROM txn t JOIN instrument i ON i.id = t.instrument_id
        WHERE t.id = %s
        """,
        (result["txn_id"],),
    )
    row = await cur.fetchone()
    assert row is not None
    assert row["txn_currency"] == row["instrument_currency"]


@pytest.mark.asyncio
async def test_tomorrow_is_refused(conn: psycopg.AsyncConnection):
    """A trade that has not happened yet.

    The bound is today in the user's own timezone, so this test asks the same function
    the service does rather than hard-coding a date -- otherwise it would go red for a
    day every time the suite ran either side of a UTC midnight.
    """
    account_id = await _account(conn)
    cur = await conn.execute("SELECT timezone FROM app_user WHERE id = %s", (DEMO_USER,))
    row = await cur.fetchone()
    assert row is not None
    tomorrow = today_for(row["timezone"]) + timedelta(days=1)

    result = await add_transaction(
        conn,
        user_id=DEMO_USER,
        account_id=account_id,
        instrument_id=AAPL,
        kind="buy",
        trade_date=tomorrow,
        magnitude=Decimal("1"),
        price=Decimal("100"),
        fee=Decimal("0"),
        split_ratio=None,
        external_id=_external_id(),
    )
    assert result == {"outcome": "future_trade_date", "txn_id": None}


@pytest.mark.asyncio
async def test_today_is_accepted(conn: psycopg.AsyncConnection):
    """The other half, and the reason the bound is not `settled_utc_day()`: a trade made
    this morning has to be enterable this morning."""
    account_id = await _account(conn)
    cur = await conn.execute("SELECT timezone FROM app_user WHERE id = %s", (DEMO_USER,))
    row = await cur.fetchone()
    assert row is not None

    result = await add_transaction(
        conn,
        user_id=DEMO_USER,
        account_id=account_id,
        instrument_id=AAPL,
        kind="buy",
        trade_date=today_for(row["timezone"]),
        magnitude=Decimal("1"),
        price=Decimal("100"),
        fee=Decimal("0"),
        split_ratio=None,
        external_id=_external_id(),
    )
    assert result["outcome"] == "written"


@pytest.mark.asyncio
async def test_an_instrument_that_does_not_exist_is_a_token_and_not_a_foreign_key_error(
    conn: psycopg.AsyncConnection,
):
    account_id = await _account(conn)
    result = await add_transaction(
        conn,
        user_id=DEMO_USER,
        account_id=account_id,
        instrument_id=999999,
        kind="buy",
        trade_date=date(2026, 1, 5),
        magnitude=Decimal("1"),
        price=Decimal("100"),
        fee=Decimal("0"),
        split_ratio=None,
        external_id=_external_id(),
    )
    assert result == {"outcome": "unknown_instrument", "txn_id": None}


@pytest.mark.asyncio
async def test_an_account_belonging_to_nobody_is_refused_before_the_insert(
    conn: psycopg.AsyncConnection,
):
    """The scope check is against this user's own account list.

    `txn.account_id` has a foreign key, which says the account exists and nothing about
    whose it is. An unscoped write is the failure `api/v1/alerts.py` describes at
    length for a surrogate-id route, and it looks complete while being wrong.
    """
    result = await add_transaction(
        conn,
        user_id=DEMO_USER,
        account_id=999999,
        instrument_id=AAPL,
        kind="buy",
        trade_date=date(2026, 1, 5),
        magnitude=Decimal("1"),
        price=Decimal("100"),
        fee=Decimal("0"),
        split_ratio=None,
        external_id=_external_id(),
    )
    assert result == {"outcome": "unknown_account", "txn_id": None}


@pytest.mark.asyncio
async def test_a_split_writes_one_row_in_the_account_it_was_given(
    conn: psycopg.AsyncConnection,
):
    """`fold_positions` runs per account, so a split is one row per account holding the
    instrument -- `a_split_needs_a_row_per_account` in the demo fixture records this
    after one row folded 396 shares into 1584.

    This asserts the *narrow* behaviour deliberately: the write does not fan out. Which
    accounts a corporate action touched is not a decision this code makes on somebody's
    behalf, and the form's copy says so instead.
    """
    accounts = await accounts_for(conn, user_id=DEMO_USER)
    assert len(accounts) > 1, "migration 020 seeds three accounts"
    target = accounts[0].account_id

    result = await add_transaction(
        conn,
        user_id=DEMO_USER,
        account_id=target,
        instrument_id=AAPL,
        kind="split",
        trade_date=date(2026, 1, 5),
        magnitude=Decimal("0"),
        price=None,
        fee=Decimal("0"),
        split_ratio=Decimal("4"),
        external_id=_external_id(),
    )
    assert result["outcome"] == "written"

    cur = await conn.execute(
        "SELECT account_id, split_ratio FROM txn WHERE id = %s", (result["txn_id"],)
    )
    row = await cur.fetchone()
    assert row is not None
    assert row["account_id"] == target
    assert row["split_ratio"] == Decimal("4")


@pytest.mark.asyncio
async def test_every_outcome_this_path_can_produce_is_in_the_closed_set(
    conn: psycopg.AsyncConnection,
):
    """The set is mirrored in the frontend and pinned against both message catalogues,
    so an outcome invented at a call site reaches a reader as a sentence nobody wrote."""
    account_id = await _account(conn)
    common = {
        "user_id": DEMO_USER,
        "account_id": account_id,
        "instrument_id": AAPL,
        "trade_date": date(2026, 1, 5),
        "fee": Decimal("0"),
    }
    cases = [
        {"kind": "buy", "magnitude": Decimal("1"), "price": Decimal("1"), "split_ratio": None},
        {"kind": "fee", "magnitude": Decimal("1"), "price": Decimal("1"), "split_ratio": None},
        {"kind": "buy", "magnitude": Decimal("0"), "price": Decimal("1"), "split_ratio": None},
        {"kind": "buy", "magnitude": Decimal("1"), "price": None, "split_ratio": None},
        {"kind": "split", "magnitude": Decimal("1"), "price": None, "split_ratio": None},
        {
            "kind": "split",
            "magnitude": Decimal("1"),
            "price": None,
            "split_ratio": Decimal("0"),
        },
    ]
    for case in cases:
        result = await add_transaction(conn, **common, **case, external_id=_external_id())
        assert result["outcome"] in WRITE_OUTCOMES


# -- the catalogue the form renders from ------------------------------------------


@pytest.mark.asyncio
async def test_the_catalogue_offers_only_kinds_the_fold_understands(
    conn: psycopg.AsyncConnection,
):
    """The three kinds with no folding rule must not reach a selector. One of them
    written through this form puts every page that folds this ledger into its whole-page
    refusal state -- a legal row and a broken product."""
    catalogue = await list_instruments(conn, user_id=DEMO_USER)
    assert catalogue["kinds"] == ["buy", "dividend", "sell", "split"]


@pytest.mark.asyncio
async def test_the_catalogue_carries_each_instruments_currency(
    conn: psycopg.AsyncConnection,
):
    """So the form can display it beside the price field without asking for it. The
    displayed currency and the stored one are then the same value read twice, rather
    than two claims that can disagree."""
    catalogue = await list_instruments(conn, user_id=DEMO_USER)
    assert catalogue["instruments"], "migration 013 seeds instruments"
    for row in catalogue["instruments"]:
        assert len(row["currency"]) == 3
        assert row["currency"].isupper()


@pytest.mark.asyncio
async def test_the_catalogue_is_ordered_by_symbol(conn: psycopg.AsyncConnection):
    """A selector that reshuffles when an instrument is added is a control a reader
    cannot build a habit with -- the same rule `accounts_for` follows."""
    catalogue = await list_instruments(conn, user_id=DEMO_USER)
    symbols = [row["display_symbol"] for row in catalogue["instruments"]]
    assert symbols == sorted(symbols)
