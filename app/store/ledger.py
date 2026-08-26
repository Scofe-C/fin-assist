"""Read the `txn` ledger. The first thing in the codebase that does.

`txn` has existed since migration 002 and has had no reader and no writer. This
is the reader; `scripts/seed_demo_portfolio.py` is the first writer.

That sentence used to end "reads only, deliberately", on the grounds that the only
writer was a development seed script and an append-only write path with no product
behind it is a liability. Unit 39 gave it one: `insert_txn` is at the bottom, and it
is the first time anything a person operates has added a row to this table.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from psycopg import AsyncConnection

from app.domain.types import Account, Txn


async def txns_by_account(
    conn: AsyncConnection, *, user_id: int, as_of: date, account_id: int | None = None
) -> dict[int, list[Txn]]:
    """Transactions grouped by account, each group in the order to fold it.

    Grouped rather than flat, because the fold is per account: average cost belongs to
    the account holding the shares, and a sale realizes against that account's average
    and not against a blend with an untouched tranche elsewhere. `domain/ledger`'s
    `merge_positions` sums the results. Returning one flat list would make the caller's
    only cheap option the wrong one.

    `account_id` narrows to one account -- the scope switcher's per-account view. `None`
    means every account, which is the combined view and therefore several groups.

    The ordering guarantee is per group and is the same one `txns_for` documents at
    length: `(trade_date, id)`, because `trade_date` cannot separate a buy from a sell
    on the same day and `id` is the only sub-day ordering the schema carries.
    """
    cur = await conn.execute(
        """
        SELECT id, account_id, instrument_id, kind, trade_date, quantity, price, fee,
               currency, split_ratio, reverses_txn_id
        FROM txn
        WHERE user_id = %s AND trade_date <= %s
          AND (%s::bigint IS NULL OR account_id = %s)
        ORDER BY account_id, trade_date, id
        """,
        (user_id, as_of, account_id, account_id),
    )
    grouped: dict[int, list[Txn]] = {}
    for row in await cur.fetchall():
        grouped.setdefault(row["account_id"], []).append(
            Txn(
                instrument_id=row["instrument_id"],
                kind=row["kind"],
                trade_date=row["trade_date"],
                quantity=row["quantity"],
                price=row["price"],
                fee=row["fee"],
                currency=row["currency"],
                split_ratio=row["split_ratio"],
                txn_id=row["id"],
                reverses_txn_id=row["reverses_txn_id"],
            )
        )
    return grouped


async def txns_for(conn: AsyncConnection, *, user_id: int, as_of: date) -> list[Txn]:
    """Every transaction up to and including `as_of`, in the order to fold them.

    Kept beside `txns_by_account` rather than replaced by it. This one answers "the
    whole ledger as one sequence", which is what a per-instrument history or a CSV
    export wants; folding a portfolio wants the grouped read. Collapsing them would
    make the grouped shape the only shape and put a regrouping in every other caller.

    ## The sort is load-bearing, and the id is not a tiebreaker for tidiness

    `ORDER BY trade_date, id`. `trade_date` is a `date`, so a buy and a sell on
    the same day are indistinguishable by it -- and folded the wrong way round,
    the sell realizes against a cost basis that does not exist yet, reporting the
    entire proceeds as profit rather than the gain. `id` is `bigserial`, so it
    orders by the sequence the rows were actually recorded in, which is the only
    ordering information the schema carries below a day.

    `created_at` would be the more obvious choice and is worse: it defaults to
    `now()`, so a CSV import of a year of history gives every row the same
    timestamp to microsecond precision, and the tie is then broken arbitrarily.

    ## `as_of` filters here as well as in `fold_positions`

    Not redundant. Filtering here keeps the read small; filtering there keeps the
    pure function answerable without trusting its caller. Neither can be removed
    without the other losing something.

    ## The rows that are refused are still returned, and so are the corrected ones

    `fee`, `transfer_in` and `transfer_out` have no folding rule and `fold_positions`
    raises on them. This function does not filter them out, and that is the point: a
    store that quietly dropped them would turn a loud "there is no rule for this" into a
    silently smaller position, which is the failure the refusal exists to prevent,
    reintroduced one layer down.

    A **correction** now has a rule, and the rule is that the reversing row and the row
    it names are both removed. That removal still does not belong here. It is
    `domain/ledger.reversal_pairs`' job, for two reasons: it has to run over the whole
    sequence *before* `as_of` is applied, which is what makes it retroactive, and doing
    it here would put the same decision in this function, in `txns_by_account`, and in
    nothing that a pure test can reach. So both halves of every pair travel, carrying
    their ids, and the fold drops them.
    """
    cur = await conn.execute(
        """
        SELECT id, instrument_id, kind, trade_date, quantity, price, fee, currency,
               split_ratio, reverses_txn_id
        FROM txn
        WHERE user_id = %s AND trade_date <= %s
        ORDER BY trade_date, id
        """,
        (user_id, as_of),
    )
    return [
        Txn(
            instrument_id=row["instrument_id"],
            kind=row["kind"],
            trade_date=row["trade_date"],
            quantity=row["quantity"],
            price=row["price"],
            fee=row["fee"],
            currency=row["currency"],
            split_ratio=row["split_ratio"],
            txn_id=row["id"],
            reverses_txn_id=row["reverses_txn_id"],
        )
        for row in await cur.fetchall()
    ]


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """One `txn` row as a **reader** sees it, rather than as the fold consumes it.

    Not `domain.Txn`, and the difference is the two id columns. That type's docstring
    already says why: "the id itself is provenance for a human reading the table; what a
    fold needs to know is only that this row corrects another one". `/holdings/[symbol]`
    is that human, so it gets `txn_id` -- which a list of rows also needs as an identity,
    the lesson `key={row.symbol}` taught when a dual-listed symbol turned out to be two
    rows with one key -- and `reverses_txn_id`, so a correction can name the row it
    corrects instead of only admitting to being one.

    `account_id` travels because the combined view shows every account's rows in one
    table, and a reader looking at two `buy`s of the same instrument on the same day has
    no other way to tell a second purchase from a second account.
    """

    txn_id: int
    account_id: int
    instrument_id: int
    kind: str
    trade_date: date
    quantity: Decimal
    price: Decimal | None
    fee: Decimal
    currency: str
    split_ratio: Decimal | None
    reverses_txn_id: int | None

    @property
    def is_reversal(self) -> bool:
        return self.reverses_txn_id is not None


async def first_trade_date(
    conn: AsyncConnection, *, user_id: int, account_id: int | None = None
) -> date | None:
    """The earliest `trade_date` in scope, or None for a ledger with nothing in it.

    A read of its own rather than `min(txn.trade_date for ...)` off a loaded fold,
    because the caller that needs it most is the one whose fold **refused**. A
    report whose P&L came back `no_transactions` or `window_before_first_trade`
    still owes a `period` block, and `period.partial` -- whether the period starts
    before this user had any history at all -- is precisely what explains the
    refusal. Deriving it from the path that failed would leave the explanation
    unavailable exactly when it is wanted.

    Reversals are included, and since corrections are removed in pairs that claim is
    narrower than it looks. This answers **when this user's recorded history begins**,
    which a fully corrected first purchase does not move: the row was written, on that
    date, and `report`'s `period.partial` is asking whether the period starts before
    there was anything at all.

    The consequence is a state worth knowing about rather than a defect: a user whose
    only purchase has been reversed has a `first_trade_date` and no positions. That is
    the honest pair of answers -- there is history, and it nets to nothing held -- and
    deriving this from a fold instead would report no history for a ledger that has two
    rows in it.
    """
    cur = await conn.execute(
        """
        SELECT min(trade_date) AS first_trade
        FROM txn
        WHERE user_id = %s
          AND (%s::int IS NULL OR account_id = %s)
        """,
        (user_id, account_id, account_id),
    )
    row = await cur.fetchone()
    return row["first_trade"] if row else None


async def entries_for_instrument(
    conn: AsyncConnection,
    *,
    user_id: int,
    instrument_id: int,
    account_id: int | None = None,
) -> list[LedgerEntry]:
    """One instrument's ledger, **newest first**, for a person to read.

    ## This result is ordered for display and must never be folded

    `txns_by_account` and `txns_for` both sort `(trade_date, id)` ascending because that is
    the only order in which the fold is correct -- `trade_date` cannot separate a same-day
    buy from a sell, and folding the sell first realizes against a cost basis that does not
    exist yet. This one sorts the same pair **descending**, because
    `page-holding-detail.md` asks for reverse chronological, and a caller that handed it to
    `fold_positions` would get a plausible wrong answer rather than an error. Hence the
    separate return type: a `list[LedgerEntry]` does not fit `fold_positions`' signature,
    so the mistake is a type error rather than a silent misstatement.

    ## It is a second read rather than a filter of the first

    The detail page needs this table to answer **while the fold above it is refusing**:
    acceptance criterion 2 of `page-holding-detail.md` requires a `transfer_in` row shown
    as `no rule` on a page whose figures are replaced by the fold failure. One fetch
    serving both could not do that -- the 422 would take the explanation down with the
    symptom, which is the outcome that spec calls the worst available.

    Every row is returned, including the kinds with no folding rule and the reversals, for
    the reason `txns_for` documents at length: a store that filtered them would turn a loud
    "there is no rule for this" into a silently smaller position.
    """
    cur = await conn.execute(
        """
        SELECT id, account_id, instrument_id, kind, trade_date, quantity, price, fee,
               currency, split_ratio, reverses_txn_id
        FROM txn
        WHERE user_id = %s AND instrument_id = %s
          AND (%s::bigint IS NULL OR account_id = %s)
        ORDER BY trade_date DESC, id DESC
        """,
        (user_id, instrument_id, account_id, account_id),
    )
    return [
        LedgerEntry(
            txn_id=row["id"],
            account_id=row["account_id"],
            instrument_id=row["instrument_id"],
            kind=row["kind"],
            trade_date=row["trade_date"],
            quantity=row["quantity"],
            price=row["price"],
            fee=row["fee"],
            currency=row["currency"],
            split_ratio=row["split_ratio"],
            reverses_txn_id=row["reverses_txn_id"],
        )
        for row in await cur.fetchall()
    ]


async def accounts_for(conn: AsyncConnection, *, user_id: int) -> list[Account]:
    """This user's active accounts, in a stable order for a switcher to render.

    Ordered by name rather than by id so the control does not reshuffle when an account
    is added. `is_active` filters, because a closed account still owns its historical
    transactions -- the combined view must keep them and the switcher must not offer a
    scope nobody can add to. That is the same read/intent split `instruments.by_ids`
    draws by deliberately not filtering.
    """
    cur = await conn.execute(
        """
        SELECT id, name, kind, base_currency
        FROM account
        WHERE user_id = %s AND is_active
        ORDER BY name
        """,
        (user_id,),
    )
    return [
        Account(
            account_id=row["id"],
            name=row["name"],
            kind=row["kind"],
            base_currency=row["base_currency"].strip(),
        )
        for row in await cur.fetchall()
    ]


async def insert_txn(
    conn: AsyncConnection,
    *,
    user_id: int,
    account_id: int,
    instrument_id: int,
    kind: str,
    trade_date: date,
    quantity: Decimal,
    price: Decimal | None,
    fee: Decimal,
    currency: str,
    split_ratio: Decimal | None,
    external_id: str,
    reverses_txn_id: int | None = None,
    note: str | None = None,
) -> int | None:
    """Append one hand-entered transaction. Returns its id, or **None if it was already there**.

    ## The return is the point, not a courtesy

    `ON CONFLICT (user_id, source, external_id) DO NOTHING ... RETURNING id` gives back a
    row on an insert and nothing on a conflict, and the caller has to act on the
    difference. This runtime is at-least-once and `txn` is append-only, so "this was
    written" and "this was a replay" are two different things that happened, and there is
    no correcting record for an append-only table if they are conflated. It is the same
    shape `alert_engine.acknowledge` already has -- no `from_state` for a row that was
    already acked, and the caller appends an event only when something transitioned.

    Returning a bare `bool` would have done as much and is worse for one reason: the id
    is what a later reversal has to point `reverses_txn_id` at.

    ## `reverses_txn_id` is a parameter here and is validated nowhere near here

    The column is a self-referencing FK and that is all the database checks: it says the
    row exists, not that it is this user's, not that it is not itself a correction, and
    not that nothing already corrects it. Those three are `services/ledger` questions
    because two of them need a second read, and putting a partial version of them here
    would leave two places answering one question. What the schema does carry, since
    migration 027, is that **at most one row may name any given target** -- the backstop
    for two presses arriving at once, which no pre-check can win against.

    ## `source` is `'manual'`, and the collision was designed away in 2026

    The column's default is literally `'manual'` and the seed writes `'csv'`, so a
    hand-entered `external_id` can never collide with a seeded one inside
    `UNIQUE (user_id, source, external_id)`. That column was built for this and has been
    waiting since migration 002. It is written explicitly rather than left to the default,
    because a default is a property of the schema and this is a claim by the caller.

    ## `external_id` is required here even though the column is nullable

    NULLs do not conflict in a Postgres unique constraint, so a NULL `external_id` makes
    this statement an unconditional insert and the idempotency silently disappears -- the
    one failure mode that looks identical to working. The caller generates the id when it
    renders the form, so re-posting an already-rendered form is a no-op by construction.

    `txn` is not partitioned, so there is no `ensure_months` call to forget.
    """
    cur = await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date,
                         quantity, price, fee, currency, split_ratio,
                         source, external_id, reverses_txn_id, note)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'manual', %s, %s, %s)
        ON CONFLICT (user_id, source, external_id) DO NOTHING
        RETURNING id
        """,
        (
            user_id,
            account_id,
            instrument_id,
            kind,
            trade_date,
            quantity,
            price,
            fee,
            currency,
            split_ratio,
            external_id,
            reverses_txn_id,
            note,
        ),
    )
    row = await cur.fetchone()
    return None if row is None else row["id"]
@dataclass(frozen=True, slots=True)
class ReversalTarget:
    """The row a correction is about, and the two facts about it a rule needs.

    `txn` is the target itself, as `domain/ledger.mirror_of` consumes it. `account_id`
    travels beside rather than inside it, for the reason `domain.Txn` carries no account
    at all: the fold runs per account and is handed one account's rows, so the column is
    the caller's business and not the arithmetic's.

    `already_reversed` is the answer to a question no FK asks. `reverses_txn_id`
    references `txn(id)` and nothing more -- a second correction naming the same row was
    accepted until migration 027 -- and even with the index in place the pre-check has to
    exist: `reverse_transaction` answers refusals with a **token**, and a
    `UniqueViolation` raised mid-transaction poisons the transaction rather than returning
    one.
    """

    txn: Txn
    account_id: int
    already_reversed: bool


async def txn_for_reversal(
    conn: AsyncConnection, *, user_id: int, txn_id: int
) -> ReversalTarget | None:
    """One row by id, scoped to its owner, with whether anything already corrects it.

    Scoped by `user_id` in the statement rather than checked afterwards, which is the rule
    `services/ledger` follows for accounts and `api/v1/reports` for reports: a surrogate
    id in a request body is a number a caller chose, and the only safe read of one is a
    read that cannot return somebody else's row. `None` therefore means both "no such
    row" and "not yours", and the caller says `unknown_txn` to either -- distinguishing
    them would confirm the existence of a row the caller may not see.

    One statement rather than two. The `EXISTS` could be a second round trip and there is
    no reason for it to be: the two facts are read under one snapshot, so a correction
    landing between them cannot make the answer self-inconsistent.
    """
    cur = await conn.execute(
        """
        SELECT t.id, t.account_id, t.instrument_id, t.kind, t.trade_date, t.quantity,
               t.price, t.fee, t.currency, t.split_ratio, t.reverses_txn_id,
               EXISTS (
                 SELECT 1 FROM txn r
                 WHERE r.reverses_txn_id = t.id AND r.user_id = t.user_id
               ) AS already_reversed
        FROM txn t
        WHERE t.user_id = %s AND t.id = %s
        """,
        (user_id, txn_id),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    return ReversalTarget(
        txn=Txn(
            instrument_id=row["instrument_id"],
            kind=row["kind"],
            trade_date=row["trade_date"],
            quantity=row["quantity"],
            price=row["price"],
            fee=row["fee"],
            currency=row["currency"],
            split_ratio=row["split_ratio"],
            txn_id=row["id"],
            reverses_txn_id=row["reverses_txn_id"],
        ),
        account_id=row["account_id"],
        already_reversed=row["already_reversed"],
    )
