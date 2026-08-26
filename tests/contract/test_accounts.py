"""`services.accounts` against real Postgres, and what a closed account does to the ledger.

Four things a pure test cannot see, and each is why this file exists.

**The uniqueness rule is two rules.** `UNIQUE (user_id, name)` is case-sensitive, so the
constraint refuses an exact repeat and the service refuses a differently-cased one. Only
a real table can show that both halves fire and that they are two different mechanisms.

**Closing an account is the first thing in this build that sets `is_active = false`.**
Until Unit 43 nothing did, so `accounts_for`'s filter and `txns_by_account`'s absence of
one returned identical rows and the distinction was a claim rather than a behaviour.
Asserting it needs a closure and a ledger.

**Two existing write paths disagree about a closed account, on purpose.**
`add_transaction` validates against `accounts_for` and refuses; `reverse_transaction`
reads the account off the stored row and does not check. That pair of answers is a
decision -- history stays correctable, new entries do not go into a closed account -- and
without a test the next person will "tidy" one of them into the other.

**The last active account is refused.** Closing it would make every subsequent entry
answer `unknown_account`, and the count that stops it comes from a read.

Own user, own accounts, all rolled back -- user 1 carries the committed demo portfolio
and a test reading it depends on state it cannot see.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio

from app.domain import accounts as accounts_domain
from app.domain import ledger as ledger_domain
from app.services import accounts as accounts_service
from app.services import ledger as ledger_service
from app.store import ledger as ledger_store

pytestmark = pytest.mark.asyncio

# Distinct from every other contract module's, because sharing an id would make two
# modules' rollbacks the only thing keeping them apart.
TEST_USER = 908
OTHER_USER = 909

DAY = date(2026, 1, 5)


@pytest_asyncio.fixture
async def users(conn: psycopg.AsyncConnection) -> tuple[int, int]:
    for user_id, slug in ((TEST_USER, "accounts"), (OTHER_USER, "accounts-other")):
        await conn.execute(
            """
            INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
            VALUES (%s, %s, '!', 'USD', 'UTC')
            ON CONFLICT (id) DO NOTHING
            """,
            (user_id, f"{slug}-contract-test@localhost"),
        )
    return TEST_USER, OTHER_USER


async def create(conn, name: str, *, kind: str = "brokerage", currency: str = "USD"):
    return await accounts_service.create_account(
        conn, user_id=TEST_USER, name=name, kind=kind, base_currency=currency
    )


# -- creating ------------------------------------------------------------------


async def test_an_account_is_created_and_its_row_is_what_the_form_asked_for(conn, users):
    result = await create(conn, "  Fidelity Roth IRA  ", kind="retirement")

    assert result["outcome"] == accounts_service.CREATED
    assert result["account_id"] is not None

    cur = await conn.execute(
        "SELECT name, kind, base_currency, is_active FROM account WHERE id = %s",
        (result["account_id"],),
    )
    row = await cur.fetchone()
    assert row is not None
    # Trimmed by `normalise_name`, and not otherwise rewritten -- the capitals a person
    # typed are what gets stored.
    assert row["name"] == "Fidelity Roth IRA"
    assert row["kind"] == "retirement"
    assert row["base_currency"].strip() == "USD"
    # Created open. There is no way to create a closed account, because a closed one has
    # no reader and would be one more branch for every consumer.
    assert row["is_active"] is True


async def test_the_exact_same_name_is_refused_by_the_constraint(conn, users):
    first = await create(conn, "Main")
    second = await create(conn, "Main")

    assert first["outcome"] == accounts_service.CREATED
    assert second["outcome"] == accounts_service.ALREADY_EXISTS
    assert second["account_id"] is None
    cur = await conn.execute(
        "SELECT count(*) AS n FROM account WHERE user_id = %s AND name = 'Main'", (TEST_USER,)
    )
    row = await cur.fetchone()
    assert row is not None and row["n"] == 1


async def test_a_name_differing_only_in_case_is_refused_by_the_service(conn, users):
    """The half the constraint does not deliver, and migration 020's own comment wants it.

    "Two accounts with one name is a scope switcher a person cannot use" -- and
    `UNIQUE (user_id, name)` is case-sensitive, so `main` and `Main` both fit. This is the
    pre-check, and it is deliberately not a migration: a `lower(name)` index would have to
    decide whether a **closed** account's name may be reused, which the existing
    constraint already answers no and which is a lifecycle decision rather than a form
    rule.
    """
    await create(conn, "Main brokerage")

    for variant in ("main brokerage", "MAIN BROKERAGE", "  Main Brokerage  "):
        result = await create(conn, variant)
        assert result["outcome"] == accounts_service.ALREADY_EXISTS, variant

    cur = await conn.execute(
        "SELECT count(*) AS n FROM account WHERE user_id = %s", (TEST_USER,)
    )
    row = await cur.fetchone()
    assert row is not None and row["n"] == 1


async def test_a_closed_accounts_name_is_still_taken(conn, users):
    """Which is what the existing constraint says, and the panel is why that is bearable.

    `all_accounts` shows closed accounts, so `already_exists` for a name a reader can see
    is comprehensible. Answering it for a name nothing displayed would be baffling, which
    is the connection between this refusal and that read.
    """
    first = await create(conn, "Old broker")
    await create(conn, "Keeper")
    closed = await accounts_service.deactivate(
        conn, user_id=TEST_USER, account_id=first["account_id"]
    )
    assert closed["outcome"] == accounts_service.DEACTIVATED

    assert (await create(conn, "Old broker"))["outcome"] == accounts_service.ALREADY_EXISTS
    assert (await create(conn, "old broker"))["outcome"] == accounts_service.ALREADY_EXISTS


async def test_another_users_account_with_the_same_name_is_not_a_collision(conn, users):
    """`UNIQUE (user_id, name)` is per user, and the pre-check has to be too.

    A pre-check reading the whole table would make the first person to call an account
    `Main` the only one who could -- and it would do so as a refusal that reads exactly
    like a legitimate one.
    """
    await conn.execute(
        """
        INSERT INTO account (user_id, name, kind, base_currency)
        VALUES (%s, 'Main', 'brokerage', 'USD')
        """,
        (OTHER_USER,),
    )
    assert (await create(conn, "Main"))["outcome"] == accounts_service.CREATED


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("name", "   ", accounts_domain.INVALID_NAME),
        ("kind", "savings", accounts_domain.UNSUPPORTED_KIND),
        ("currency", "JPY", accounts_domain.UNSUPPORTED_CURRENCY),
    ],
)
async def test_a_pure_refusal_happens_before_any_lookup(conn, users, field, value, expected):
    """And nothing is written. The pure checks run first, so a bad field is refused
    without a query -- which keeps the cheapest refusal the fastest and keeps it
    independent of what the table happens to hold."""
    kwargs = {"kind": "brokerage", "currency": "USD"}
    name = "Somewhere"
    if field == "name":
        name = value
    else:
        kwargs[field] = value

    result = await create(conn, name, **kwargs)

    assert result["outcome"] == expected
    cur = await conn.execute("SELECT count(*) AS n FROM account WHERE user_id = %s", (TEST_USER,))
    row = await cur.fetchone()
    assert row is not None and row["n"] == 0


# -- closing -------------------------------------------------------------------


async def test_closing_removes_it_from_the_switcher_and_keeps_its_transactions(conn, users):
    """The claim `accounts_for`'s docstring has made since Unit 13, observed for the first
    time.

    Until this unit nothing could set `is_active = false`, so "a closed account still owns
    its historical transactions" was a design statement with no way to reach it. Both
    halves are asserted here, and both matter: the switcher must stop offering it, and
    every figure that included its rows must still include them.
    """
    closing = await create(conn, "Leaving")
    await create(conn, "Staying")
    instrument_id = await _instrument(conn, "ACCA")
    await _txn(conn, instrument_id=instrument_id, account_id=closing["account_id"])

    result = await accounts_service.deactivate(
        conn, user_id=TEST_USER, account_id=closing["account_id"]
    )
    assert result["outcome"] == accounts_service.DEACTIVATED

    # Gone from the scope list...
    scopes = await ledger_store.accounts_for(conn, user_id=TEST_USER)
    assert closing["account_id"] not in [row.account_id for row in scopes]
    # ...and still in the management read, or a mistaken closure has no way back.
    managed = await ledger_store.all_accounts(conn, user_id=TEST_USER)
    assert closing["account_id"] in [row.account_id for row in managed]
    assert [row.is_active for row in managed if row.account_id == closing["account_id"]] == [False]

    # And the ledger is untouched: the fold still sees the account's rows.
    by_account = await ledger_store.txns_by_account(conn, user_id=TEST_USER, as_of=date.max)
    assert closing["account_id"] in by_account
    assert len(by_account[closing["account_id"]]) == 1


async def test_closing_it_twice_is_already_inactive_and_not_unknown(conn, users):
    """The two tokens the one-read-one-write shape exists to keep apart.

    A single conditional `UPDATE` returns zero rows for three situations -- no such id,
    not this user's, already closed -- so a boolean would have forced these two into one
    sentence. That is the missing-versus-zero mistake applied to an outcome set.
    """
    closing = await create(conn, "Leaving")
    await create(conn, "Staying")

    first = await accounts_service.deactivate(
        conn, user_id=TEST_USER, account_id=closing["account_id"]
    )
    second = await accounts_service.deactivate(
        conn, user_id=TEST_USER, account_id=closing["account_id"]
    )

    assert first["outcome"] == accounts_service.DEACTIVATED
    assert second["outcome"] == accounts_service.ALREADY_INACTIVE
    assert second["outcome"] != accounts_service.UNKNOWN_ACCOUNT


async def test_another_users_id_is_unknown_and_nothing_is_closed(conn, users):
    """A scoped read, and the one answer that deliberately covers two situations.

    "No such account" and "not yours" come back identical, because distinguishing them
    would confirm the existence of a row the caller may not see -- the rule
    `txn_for_reversal` follows for the same reason.
    """
    cur = await conn.execute(
        """
        INSERT INTO account (user_id, name, kind, base_currency)
        VALUES (%s, 'Theirs', 'brokerage', 'USD') RETURNING id
        """,
        (OTHER_USER,),
    )
    row = await cur.fetchone()
    assert row is not None
    theirs = row["id"]

    result = await accounts_service.deactivate(conn, user_id=TEST_USER, account_id=theirs)
    absent = await accounts_service.deactivate(
        conn, user_id=TEST_USER, account_id=theirs + 10_000_000
    )

    assert result["outcome"] == accounts_service.UNKNOWN_ACCOUNT
    assert absent["outcome"] == accounts_service.UNKNOWN_ACCOUNT
    cur = await conn.execute("SELECT is_active FROM account WHERE id = %s", (theirs,))
    still = await cur.fetchone()
    assert still is not None and still["is_active"] is True


async def test_the_last_active_account_is_refused_and_the_entry_form_keeps_working(conn, users):
    """This unit's one real decision, asserted through the feature it protects.

    `add_transaction` validates against `accounts_for`, so closing the last open account
    would make every subsequent entry answer `unknown_account` -- a successful action that
    permanently breaks a different feature. So the second assertion is not about accounts
    at all: it is that a transaction can still be entered afterwards.
    """
    only = await create(conn, "The only one")

    result = await accounts_service.deactivate(
        conn, user_id=TEST_USER, account_id=only["account_id"]
    )

    assert result["outcome"] == accounts_service.LAST_ACTIVE_ACCOUNT
    instrument_id = await _instrument(conn, "ACCB")
    written = await ledger_service.add_transaction(
        conn,
        user_id=TEST_USER,
        account_id=only["account_id"],
        instrument_id=instrument_id,
        kind="buy",
        trade_date=DAY,
        magnitude=Decimal("1"),
        price=Decimal("10"),
        fee=Decimal(0),
        split_ratio=None,
        external_id="acc-last-active",
    )
    assert written["outcome"] == ledger_service.WRITTEN


async def test_a_closed_account_is_not_the_last_one_for_this_count(conn, users):
    """The count is of *active* accounts, or closing the second-to-last would be refused.

    Two closed accounts and two open ones: closing one of the open pair has to succeed,
    and would not if the count included the closed ones.
    """
    # One open account exists before the first closure, so no closure below is ever the
    # last-active case -- which is what this test needs to isolate from the one above.
    await create(conn, "Open one")
    for name in ("Closed A", "Closed B"):
        made = await create(conn, name)
        await accounts_service.deactivate(conn, user_id=TEST_USER, account_id=made["account_id"])

    await create(conn, "Open two")
    open_rows = [r for r in await ledger_store.all_accounts(conn, user_id=TEST_USER) if r.is_active]
    assert len(open_rows) == 2

    result = await accounts_service.deactivate(
        conn, user_id=TEST_USER, account_id=open_rows[0].account_id
    )
    assert result["outcome"] == accounts_service.DEACTIVATED


# -- what a closed account does to the two ledger write paths ------------------


async def test_an_entry_into_a_closed_account_is_refused_and_a_correction_is_not(conn, users):
    """The pair of answers this unit decides, and neither is an accident.

    `add_transaction` validates against `accounts_for`, which filters `is_active`, so a
    **new** entry into a closed account is refused. `reverse_transaction` reads the
    account off the stored row and does not check, so **history stays correctable** --
    which it must, because a mistake somebody is trying to fix may be the reason they
    closed the account.

    Without this test the next person will notice the asymmetry and unify it, and either
    direction is a loss: refusing the correction strands a wrong row forever, and allowing
    the entry makes "closed" mean nothing.
    """
    closing = await create(conn, "Closing soon")
    await create(conn, "Keeper")
    instrument_id = await _instrument(conn, "ACCC")
    original = await _txn(conn, instrument_id=instrument_id, account_id=closing["account_id"])

    await accounts_service.deactivate(conn, user_id=TEST_USER, account_id=closing["account_id"])

    refused = await ledger_service.add_transaction(
        conn,
        user_id=TEST_USER,
        account_id=closing["account_id"],
        instrument_id=instrument_id,
        kind="buy",
        trade_date=DAY,
        magnitude=Decimal("1"),
        price=Decimal("10"),
        fee=Decimal(0),
        split_ratio=None,
        external_id="acc-closed-entry",
    )
    assert refused["outcome"] == ledger_service.UNKNOWN_ACCOUNT

    corrected = await ledger_service.reverse_transaction(
        conn, user_id=TEST_USER, txn_id=original
    )
    assert corrected["outcome"] == ledger_service.WRITTEN
    # And the correction landed in the closed account, which is the only account the row
    # it corrects could be in.
    cur = await conn.execute(
        "SELECT account_id FROM txn WHERE id = %s", (corrected["txn_id"],)
    )
    row = await cur.fetchone()
    assert row is not None and row["account_id"] == closing["account_id"]
    # The pair cancels, so the closed account folds to nothing held.
    by_account = await ledger_store.txns_by_account(conn, user_id=TEST_USER, as_of=date.max)
    folded = ledger_domain.fold_positions(by_account[closing["account_id"]], date.max)
    assert folded == {}


# -- the form's prerequisites --------------------------------------------------


async def test_the_panel_read_carries_the_vocabularies_and_the_users_own_currency(conn, users):
    """One call, because a form cannot be drawn from two of them.

    `default_currency` is the user's reporting currency and not a literal: nothing reads
    `account.base_currency` yet, so making somebody choose it from scratch would ask a
    question this build cannot act on.
    """
    await create(conn, "Something")

    payload = await accounts_service.list_accounts(conn, user_id=TEST_USER)

    assert payload["kinds"] == sorted(accounts_domain.ACCOUNT_KINDS)
    assert payload["currencies"] == list(_admissible())
    assert payload["default_currency"] == "USD"
    assert [row["name"] for row in payload["accounts"]] == ["Something"]


async def test_the_panel_read_orders_open_accounts_before_closed_ones(conn, users):
    """Choices first, history second, and stable within each group.

    A closed account is history and an open one is a choice, so a panel that interleaved
    them by name would put a thing nobody can use between two things they can.
    """
    for name in ("Zulu", "Alpha", "Mike"):
        await create(conn, name)
    rows = await ledger_store.all_accounts(conn, user_id=TEST_USER)
    await accounts_service.deactivate(
        conn,
        user_id=TEST_USER,
        account_id=next(r.account_id for r in rows if r.name == "Alpha"),
    )

    payload = await accounts_service.list_accounts(conn, user_id=TEST_USER)

    assert [(row["name"], row["is_active"]) for row in payload["accounts"]] == [
        ("Mike", True),
        ("Zulu", True),
        ("Alpha", False),
    ]


# -- helpers -------------------------------------------------------------------


def _admissible() -> tuple[str, ...]:
    from app.domain.venues import admissible_currencies

    return admissible_currencies()


async def _instrument(conn: psycopg.AsyncConnection, symbol: str) -> int:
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


async def _txn(conn: psycopg.AsyncConnection, *, instrument_id: int, account_id: int) -> int:
    cur = await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date, quantity,
                         price, fee, currency, source)
        VALUES (%s, %s, %s, 'buy', %s, 3, 10, 0, 'USD', 'manual')
        RETURNING id
        """,
        (TEST_USER, account_id, instrument_id, DAY),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]
