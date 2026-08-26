"""`services.ledger.reverse_transaction` against real Postgres.

The product's first correction, and four of its seven outcomes cannot be reached without a
database: three of them are questions about a stored row and the fourth is the unique index
migration 027 added.

Three things a pure test cannot see, and each is why this file exists.

**The mirrored row satisfies the CHECKs.** `sign_in`, `sign_out` and `need_px` are the
database's opinion about what a transaction may look like, and `domain/ledger.mirror_of`
exists because of them -- undoing a purchase cannot be a `buy` of minus ten shares. A test
that built the mirror in Python would never meet the constraint that forced its shape.

**The read is scoped to its owner.** `txn_for_reversal` carries `user_id` in its `WHERE`,
which is the only thing between a surrogate id in a request body and somebody else's ledger.
Asserting that needs two users and a real query.

**The pre-check and the index are both load-bearing.** `reverse_transaction` answers with a
token, so a `UniqueViolation` raised mid-transaction would poison it rather than returning
one -- the pre-check is what turns a race into a sentence. The index is what makes the race
lose. Both are asserted, separately.

Own user, own accounts, own instruments, all rolled back -- user 1 carries the committed demo
portfolio and a test reading it depends on state it cannot see.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio

from app.domain import ledger as ledger_domain
from app.services import ledger as ledger_service
from app.services import portfolio
from app.store import ledger as ledger_store

pytestmark = pytest.mark.asyncio

# Distinct from every other contract module's, because sharing an id would make two
# modules' rollbacks the only thing keeping them apart.
TEST_USER = 906
OTHER_USER = 907

JAN = date(2026, 1, 5)
FEB = date(2026, 2, 5)


@pytest_asyncio.fixture
async def users(conn: psycopg.AsyncConnection) -> tuple[int, int]:
    """Two users, because the scoped read is one of the claims under test."""
    for user_id, email in ((TEST_USER, "reversal"), (OTHER_USER, "reversal-other")):
        await conn.execute(
            """
            INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
            VALUES (%s, %s, '!', 'USD', 'UTC')
            ON CONFLICT (id) DO NOTHING
            """,
            (user_id, f"{email}-contract-test@localhost"),
        )
    return TEST_USER, OTHER_USER


async def account(conn: psycopg.AsyncConnection, *, user_id: int, name: str) -> int:
    cur = await conn.execute(
        """
        INSERT INTO account (user_id, name, kind, base_currency)
        VALUES (%s, %s, 'brokerage', 'USD')
        RETURNING id
        """,
        (user_id, name),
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


async def txn(
    conn: psycopg.AsyncConnection,
    *,
    instrument_id: int,
    account_id: int,
    kind: str,
    quantity: str,
    user_id: int = TEST_USER,
    price: str | None = None,
    fee: str = "0",
    day: date = JAN,
    split_ratio: str | None = None,
    reverses: int | None = None,
) -> int:
    """Insert through real SQL, so the four CHECK constraints are part of the test."""
    cur = await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date, quantity,
                         price, fee, currency, split_ratio, source, reverses_txn_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'USD', %s, 'manual', %s)
        RETURNING id
        """,
        (
            user_id,
            account_id,
            instrument_id,
            kind,
            day,
            Decimal(quantity),
            None if price is None else Decimal(price),
            Decimal(fee),
            None if split_ratio is None else Decimal(split_ratio),
            reverses,
        ),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


# -- the write ------------------------------------------------------------------------


async def test_a_correction_is_written_as_the_mirror_of_its_target(conn, users):
    """The happy path, and the assertion is about the row that landed rather than the token.

    Every field is derived: the kind flips because `sign_out` requires a negative quantity
    for a `sell`, the quantity negates, the price carries across, and the fee negates so a
    reader adding up the column does not see the same commission twice. `currency` comes off
    the stored row, never off a caller.
    """
    coin = await instrument(conn, "REVA")
    holdings = await account(conn, user_id=TEST_USER, name="reversal a")
    original = await txn(
        conn,
        instrument_id=coin,
        account_id=holdings,
        kind="buy",
        quantity="10",
        price="100",
        fee="1.25",
    )

    result = await ledger_service.reverse_transaction(conn, user_id=TEST_USER, txn_id=original)

    assert result["outcome"] == ledger_service.WRITTEN
    assert result["txn_id"] is not None

    cur = await conn.execute(
        "SELECT kind, quantity, price, fee, currency, reverses_txn_id, source, external_id "
        "FROM txn WHERE id = %s",
        (result["txn_id"],),
    )
    row = await cur.fetchone()
    assert row is not None
    assert row["kind"] == "sell"
    assert row["quantity"] == Decimal("-10")
    assert row["price"] == Decimal("100")
    assert row["fee"] == Decimal("-1.25")
    assert row["currency"].strip() == "USD"
    assert row["reverses_txn_id"] == original
    # `manual` and a deterministic id: the correction's identity is the row it corrects, so
    # nothing has to survive a round trip for a second press to be safe.
    assert row["source"] == "manual"
    assert row["external_id"] == f"reverse:{original}"


async def test_the_pair_disappears_from_the_portfolio_and_stays_in_the_ledger(conn, users):
    """The whole feature in one assertion, and both halves matter.

    The figures must move and the history must not. A correction that hid its own rows would
    be a delete wearing an append's clothes, which is the thing an append-only table exists
    to prevent.
    """
    coin = await instrument(conn, "REVB")
    holdings = await account(conn, user_id=TEST_USER, name="reversal b")
    kept = await txn(
        conn, instrument_id=coin, account_id=holdings, kind="buy", quantity="7", price="50"
    )
    mistake = await txn(
        conn,
        instrument_id=coin,
        account_id=holdings,
        kind="buy",
        quantity="10",
        price="100",
        day=FEB,
    )

    await ledger_service.reverse_transaction(conn, user_id=TEST_USER, txn_id=mistake)

    by_account = await ledger_store.txns_by_account(conn, user_id=TEST_USER, as_of=date.max)
    positions = ledger_domain.fold_positions(by_account[holdings], date.max)
    assert positions[coin].quantity == Decimal("7")
    # And the ledger still holds all three rows, one of them naming another.
    listing = await portfolio.get_holding_txns(conn, user_id=TEST_USER, symbol="REVB")
    assert len(listing.txns) == 3
    assert {row["txn_id"] for row in listing.txns} >= {kept, mistake}
    assert any(row["reverses_txn_id"] == mistake for row in listing.txns)


async def test_the_correction_carries_its_targets_date_and_not_today(conn, users):
    """Because `trade_date` decides visibility, not only what a table prints.

    This was today's date until a live check found what it costs. Every windowed read
    filters on `trade_date` in SQL, and `services/portfolio`'s series reads end at
    `settled_utc_day()` -- yesterday -- so a correction dated today was absent from the rows
    the series folded. The pair never formed, and the mistaken holding stood on every
    intermediate day of a chart whose endpoints were both right.

    So the pair carries one date and travels as a unit through every filter. `created_at`
    is the honest record of when the correction was typed, and it is still `now()`.
    """
    coin = await instrument(conn, "REVC")
    holdings = await account(conn, user_id=TEST_USER, name="reversal c")
    original = await txn(
        conn, instrument_id=coin, account_id=holdings, kind="buy", quantity="1", price="10"
    )

    result = await ledger_service.reverse_transaction(conn, user_id=TEST_USER, txn_id=original)

    cur = await conn.execute(
        "SELECT trade_date, created_at FROM txn WHERE id = %s", (result["txn_id"],)
    )
    row = await cur.fetchone()
    assert row is not None
    assert row["trade_date"] == JAN
    assert row["trade_date"] != ledger_service.today_for("UTC")
    # And when the correction was made is still recorded, on the column whose job that is.
    assert row["created_at"].date() >= JAN


async def test_the_pair_survives_a_read_that_ends_before_the_correction_was_typed(conn, users):
    """The defect above, asserted as the shape rather than as the date.

    A read bounded at the target's own day must return **both** rows, or the fold pairs
    nothing and reports a holding the ledger has retracted. This is what a per-day series
    does thirty-one times over, and it is the one assertion that fails if the date decision
    is quietly reverted.
    """
    coin = await instrument(conn, "REVM")
    holdings = await account(conn, user_id=TEST_USER, name="reversal m")
    original = await txn(
        conn, instrument_id=coin, account_id=holdings, kind="buy", quantity="6", price="10"
    )
    await ledger_service.reverse_transaction(conn, user_id=TEST_USER, txn_id=original)

    windowed = await ledger_store.txns_by_account(conn, user_id=TEST_USER, as_of=JAN)
    rows = windowed[holdings]
    assert len(rows) == 2
    assert ledger_domain.fold_positions(rows, JAN) == {}


# -- the refusals ---------------------------------------------------------------------


async def test_an_id_that_is_not_this_users_is_unknown_rather_than_forbidden(conn, users):
    """The scoped read, and the one answer that deliberately covers two situations.

    `txn_for_reversal` carries `user_id` in its `WHERE`, so "no such row" and "not yours"
    come back identical -- and they have to, because distinguishing them would confirm the
    existence of a row the caller may not see. Nothing is written on either.
    """
    coin = await instrument(conn, "REVD")
    theirs = await account(conn, user_id=OTHER_USER, name="somebody else")
    not_mine = await txn(
        conn,
        instrument_id=coin,
        account_id=theirs,
        kind="buy",
        quantity="5",
        price="20",
        user_id=OTHER_USER,
    )

    result = await ledger_service.reverse_transaction(conn, user_id=TEST_USER, txn_id=not_mine)
    absent = await ledger_service.reverse_transaction(
        conn, user_id=TEST_USER, txn_id=not_mine + 10_000_000
    )

    assert result["outcome"] == ledger_service.UNKNOWN_TXN
    assert absent["outcome"] == ledger_service.UNKNOWN_TXN
    assert result["txn_id"] is None
    # And nothing was appended to the other user's ledger.
    cur = await conn.execute(
        "SELECT count(*) AS n FROM txn WHERE reverses_txn_id = %s", (not_mine,)
    )
    row = await cur.fetchone()
    assert row is not None and row["n"] == 0


async def test_a_row_that_has_already_been_corrected_is_refused_by_the_pre_check(conn, users):
    """The pre-check, and it is not made redundant by the index.

    This function answers refusals with a **token**, and a `UniqueViolation` raised inside
    the transaction would poison it rather than returning one. So the read that asks "does
    anything already correct this" is what turns the second press into a sentence.
    """
    coin = await instrument(conn, "REVE")
    holdings = await account(conn, user_id=TEST_USER, name="reversal e")
    original = await txn(
        conn, instrument_id=coin, account_id=holdings, kind="buy", quantity="2", price="30"
    )

    first = await ledger_service.reverse_transaction(conn, user_id=TEST_USER, txn_id=original)
    second = await ledger_service.reverse_transaction(conn, user_id=TEST_USER, txn_id=original)

    assert first["outcome"] == ledger_service.WRITTEN
    assert second["outcome"] == ledger_service.ALREADY_REVERSED
    assert second["txn_id"] is None
    cur = await conn.execute(
        "SELECT count(*) AS n FROM txn WHERE reverses_txn_id = %s", (original,)
    )
    row = await cur.fetchone()
    assert row is not None and row["n"] == 1


async def test_the_unique_index_refuses_a_second_correction_the_pre_check_never_saw(conn, users):
    """Migration 027, asserted directly, because the pre-check cannot win a race.

    Two requests reading the table at the same instant both find nothing correcting the row
    and both proceed. The index is what makes one of them lose. Written straight through SQL
    rather than through the service, because the point is that the **database** refuses.
    """
    coin = await instrument(conn, "REVF")
    holdings = await account(conn, user_id=TEST_USER, name="reversal f")
    original = await txn(
        conn, instrument_id=coin, account_id=holdings, kind="buy", quantity="2", price="30"
    )
    await txn(
        conn,
        instrument_id=coin,
        account_id=holdings,
        kind="sell",
        quantity="-2",
        price="30",
        day=FEB,
        reverses=original,
    )

    with pytest.raises(psycopg.errors.UniqueViolation):
        await txn(
            conn,
            instrument_id=coin,
            account_id=holdings,
            kind="sell",
            quantity="-2",
            price="30",
            day=FEB,
            reverses=original,
        )


async def test_the_index_is_partial_so_ordinary_rows_do_not_collide(conn, users):
    """The boring half, and without it the index above could be a plain unique on the column.

    Every ordinary row has `reverses_txn_id IS NULL`. NULLs do not conflict in a Postgres
    unique index, so a plain one would work too -- but a reader has to be able to see that
    two uncorrected purchases are legal, and that is what this asserts.
    """
    coin = await instrument(conn, "REVG")
    holdings = await account(conn, user_id=TEST_USER, name="reversal g")
    first = await txn(
        conn, instrument_id=coin, account_id=holdings, kind="buy", quantity="1", price="10"
    )
    second = await txn(
        conn, instrument_id=coin, account_id=holdings, kind="buy", quantity="1", price="10"
    )
    assert first != second


async def test_correcting_a_correction_is_refused(conn, users):
    """Chains are declined at the write door, not resolved.

    Allowing them turns pair removal from one scan into a graph walk over a self-referencing
    FK with no cycle guard, and order-independence is the whole benefit removal bought. What
    a reader wants instead is in the message: enter the original again.
    """
    coin = await instrument(conn, "REVH")
    holdings = await account(conn, user_id=TEST_USER, name="reversal h")
    original = await txn(
        conn, instrument_id=coin, account_id=holdings, kind="buy", quantity="4", price="25"
    )
    first = await ledger_service.reverse_transaction(conn, user_id=TEST_USER, txn_id=original)
    assert first["txn_id"] is not None

    result = await ledger_service.reverse_transaction(
        conn, user_id=TEST_USER, txn_id=first["txn_id"]
    )

    assert result["outcome"] == ledger_domain.REVERSES_A_REVERSAL
    assert result["txn_id"] is None


async def test_a_kind_the_fold_has_no_rule_for_cannot_be_corrected_here(conn, users):
    """`unsupported_target_kind`, and it is a different sentence from `unsupported_kind`.

    One refuses a kind somebody chose from a list of six; this refuses the kind of a row
    already in the ledger, which nobody chose at all. Pair removal would work on it -- that
    is the deliberate non-extension -- so the refusal has to be explicit rather than
    incidental.

    The subject was `transfer_in` until Unit 44 gave it a rule, and `fee` is the only kind
    left that this refusal can be demonstrated on. Which makes the path narrow rather than
    dead: `_MIRROR_KIND` is what the guard reads, so a kind entering `FOLDABLE_KINDS`
    without an entry there lands here instead of raising `KeyError` in `mirror_of`.
    """
    coin = await instrument(conn, "REVI")
    holdings = await account(conn, user_id=TEST_USER, name="reversal i")
    charged = await txn(
        conn, instrument_id=coin, account_id=holdings, kind="fee", quantity="0", price="9"
    )

    result = await ledger_service.reverse_transaction(
        conn, user_id=TEST_USER, txn_id=charged
    )

    assert result["outcome"] == ledger_domain.UNSUPPORTED_TARGET_KIND
    assert result["txn_id"] is None


async def test_undoing_a_purchase_a_later_sale_consumed_is_refused_with_its_own_token(
    conn, users
):
    """The dedicated refusal, and the reason the write path folds before it writes.

    Removing this purchase would leave a sale of ten shares that were never bought, folding
    against an average cost of zero and reporting the whole proceeds as profit -- a large,
    plausible, silently wrong figure. It is refused rather than written, and nothing lands.
    """
    coin = await instrument(conn, "REVJ")
    holdings = await account(conn, user_id=TEST_USER, name="reversal j")
    purchase = await txn(
        conn, instrument_id=coin, account_id=holdings, kind="buy", quantity="10", price="100"
    )
    await txn(
        conn,
        instrument_id=coin,
        account_id=holdings,
        kind="sell",
        quantity="-10",
        price="120",
        day=FEB,
    )

    result = await ledger_service.reverse_transaction(conn, user_id=TEST_USER, txn_id=purchase)

    assert result["outcome"] == ledger_domain.OVERSELLS_POSITION
    assert result["txn_id"] is None
    cur = await conn.execute(
        "SELECT count(*) AS n FROM txn WHERE reverses_txn_id = %s", (purchase,)
    )
    row = await cur.fetchone()
    assert row is not None and row["n"] == 0

    # And the sale itself can still be undone, or this would refuse every correction on a
    # closed position rather than the one that manufactures a gain.
    sale = await ledger_service.reverse_transaction(
        conn,
        user_id=TEST_USER,
        txn_id=(
            await ledger_store.entries_for_instrument(
                conn, user_id=TEST_USER, instrument_id=coin
            )
        )[0].txn_id,
    )
    assert sale["outcome"] == ledger_service.WRITTEN


async def test_an_unrelated_short_in_the_same_account_does_not_veto_the_correction(conn, users):
    """The dry run reads the whole account and the answer is narrowed to one instrument.

    The fold runs per account, so nothing smaller than the account would be a correct
    simulation -- and a boolean over that account would let a short position in one
    instrument block a correction to another. A refusal a reader cannot act on is worse than
    no refusal.
    """
    holdings = await account(conn, user_id=TEST_USER, name="reversal k")
    short, healthy = await instrument(conn, "REVK"), await instrument(conn, "REVL")
    await txn(
        conn,
        instrument_id=short,
        account_id=holdings,
        kind="sell",
        quantity="-5",
        price="10",
    )
    purchase = await txn(
        conn, instrument_id=healthy, account_id=holdings, kind="buy", quantity="3", price="10"
    )

    result = await ledger_service.reverse_transaction(conn, user_id=TEST_USER, txn_id=purchase)

    assert result["outcome"] == ledger_service.WRITTEN


# -- the outcome vocabulary -----------------------------------------------------------


async def test_every_outcome_this_module_reached_is_in_the_closed_set(conn, users):
    """The set the frontend mirrors, asserted against what the service actually answers.

    A token returned but absent from `REVERSE_OUTCOMES` would render as the unreachable
    sentence -- "the API did not reply" for a call that answered, which is the one thing that
    copy must never say.
    """
    reached = {
        ledger_service.WRITTEN,
        ledger_service.ALREADY_REVERSED,
        ledger_service.UNKNOWN_TXN,
        ledger_domain.REVERSES_A_REVERSAL,
        ledger_domain.UNSUPPORTED_TARGET_KIND,
        ledger_domain.OVERSELLS_POSITION,
    }
    assert reached <= set(ledger_service.REVERSE_OUTCOMES)
    # `already_written` is the seventh and is only reachable under concurrency, which is
    # what the unique index test above stands in for.
    assert set(ledger_service.REVERSE_OUTCOMES) - reached == {
        ledger_service.ALREADY_WRITTEN
    }
