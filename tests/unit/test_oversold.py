"""`domain.ledger.oversold_after_removal`: the refusal that stops a fabricated gain.

Removing a purchase whose shares a later sale consumed leaves that sale folding against an
average cost of **zero**, which reports the entire proceeds as profit. The number is large,
it looks exactly like a trading result, and nothing anywhere raises -- which puts it in the
same class as the `NO_SEQ = -1` comparison and the seeded reference price: a wrong figure
wearing a right one's clothes.

So the correction is refused at the write door, and this is the pure function that decides.
Two properties are the whole of it: the check is over the **trough** rather than the final
quantity, and it is a **difference** rather than a test, so a position already short is not
condemned for a state the correction did not cause.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.domain import ledger
from app.domain.types import Txn

AAPL = 1
MSFT = 2

JAN = date(2026, 1, 5)
FEB = date(2026, 2, 5)
MAR = date(2026, 3, 5)


def row(
    kind: str,
    *,
    txn_id: int,
    quantity: str,
    day: date,
    price: str | None = "100",
    ratio: str | None = None,
    instrument: int = AAPL,
) -> Txn:
    return Txn(
        instrument_id=instrument,
        kind=kind,
        trade_date=day,
        quantity=Decimal(quantity),
        price=None if price is None else Decimal(price),
        fee=Decimal(0),
        currency="USD",
        split_ratio=None if ratio is None else Decimal(ratio),
        txn_id=txn_id,
    )


def test_removing_a_purchase_a_later_sale_consumed_is_refused():
    """The case the whole function exists for, and the verification step in the plan.

    Buy ten, sell ten, then try to undo the purchase. What is left is a sale of ten shares
    that were never bought, folded against an average cost of nothing.
    """
    rows = [
        row("buy", txn_id=1, quantity="10", day=JAN),
        row("sell", txn_id=2, quantity="-10", day=FEB, price="120"),
    ]

    assert ledger.oversold_after_removal(rows, frozenset({1})) == (AAPL,)


def test_removing_a_transfer_in_a_later_sale_consumed_is_refused_the_same_way():
    """The new kind reaching an existing guard, which is what wanted checking.

    `_QUANTITY_KINDS` has held both transfers since Unit 42 -- it was deliberately not
    derived from `FOLDABLE_KINDS`, because "can I undo this row" is asked precisely when
    the fold has stopped working. So this needed no new code, and it needed a test: the
    guard was written when a transfer in could not be entered at all, and a guard nothing
    exercises on a path somebody can now reach is a guard on trust.

    Shares that arrived from another broker and were then sold are the same hazard as
    shares that were bought and then sold. Undoing the arrival leaves a sale of ten
    shares against an average cost of nothing.
    """
    rows = [
        row("transfer_in", txn_id=1, quantity="10", day=JAN),
        row("sell", txn_id=2, quantity="-10", day=FEB, price="120"),
    ]

    assert ledger.oversold_after_removal(rows, frozenset({1})) == (AAPL,)
    # And the other direction is safe, or the assertion above proves only that it fires.
    assert ledger.oversold_after_removal(rows, frozenset({2})) == ()


def test_removing_a_transfer_out_can_never_leave_a_ledger_short():
    """The asymmetry worth pinning: one of the two new kinds cannot trigger this at all.

    A transfer out only ever reduces a share count, so dropping one puts shares **back**.
    That is true of `sell` as well and it is stated here rather than there because the
    transfers are the pair a later reader will assume behave alike -- they do not, and
    the direction is the reason.
    """
    rows = [
        row("buy", txn_id=1, quantity="10", day=JAN),
        row("transfer_out", txn_id=2, quantity="-10", day=FEB, price="120"),
    ]

    assert ledger.oversold_after_removal(rows, frozenset({2})) == ()


def test_undoing_the_sale_instead_is_perfectly_safe():
    """The other half of the same ledger, or the assertion above proves only that it fires.

    Removing the sale leaves a purchase, which is a position. Nothing about the pair makes
    corrections dangerous -- it is specifically the row whose shares something later spent.
    """
    rows = [
        row("buy", txn_id=1, quantity="10", day=JAN),
        row("sell", txn_id=2, quantity="-10", day=FEB, price="120"),
    ]

    assert ledger.oversold_after_removal(rows, frozenset({2})) == ()


def test_a_ledger_that_ends_square_can_still_have_been_short_in_the_middle():
    """The trough, not the final quantity, and this is the case that proves it.

    Buy ten in January, sell ten in February, buy ten again in March. Undo the January
    purchase and the closing quantity is ten -- perfectly healthy -- while February held
    minus ten and booked its realized result against an average cost of zero. A function
    that folded to the end and looked once would wave this through.
    """
    rows = [
        row("buy", txn_id=1, quantity="10", day=JAN),
        row("sell", txn_id=2, quantity="-10", day=FEB, price="120"),
        row("buy", txn_id=3, quantity="10", day=MAR, price="130"),
    ]

    # The end state is fine, which is what makes the trough the load-bearing part.
    assert sum(
        r.quantity for r in rows if r.txn_id != 1 and r.kind in ("buy", "sell")
    ) == Decimal(0)
    assert ledger.oversold_after_removal(rows, frozenset({1})) == (AAPL,)


def test_a_position_that_was_already_short_is_not_condemned_for_it():
    """A difference, not a test, and the reason is scope.

    Nothing in `domain/ledger` refuses a sale larger than the holding -- `_sell` has no
    opinion about it and never has. Turning a correction into the first thing that does
    would refuse somebody's fix over a pre-existing state their fix did not create, and
    the sale they are trying to undo might be the very row that made it short.
    """
    rows = [
        row("sell", txn_id=1, quantity="-10", day=JAN, price="120"),
        row("buy", txn_id=2, quantity="4", day=FEB),
    ]

    # Short before and short after: the correction changed nothing about that.
    assert ledger.oversold_after_removal(rows, frozenset({2})) == ()


def test_an_unrelated_short_elsewhere_in_the_account_cannot_veto_the_correction():
    """Per instrument, because the fold's quantities are per instrument.

    The dry run reads the target's whole account -- the fold runs per account, so nothing
    smaller would be right -- and the answer then has to be narrowed. A boolean over the
    account would let a short MSFT position block a correction to an AAPL purchase, which
    is a refusal a reader could not act on.
    """
    rows = [
        row("buy", txn_id=1, quantity="10", day=JAN),
        row("sell", txn_id=2, quantity="-3", day=FEB, price="120", instrument=MSFT),
    ]

    # MSFT is already short and stays short; AAPL is untouched by removing its own buy
    # only in the sense that nothing sold it, so nothing is reported at all.
    assert ledger.oversold_after_removal(rows, frozenset({1})) == ()


def test_removing_nothing_reports_nothing():
    """The identity case. A non-empty answer here would mean the baseline is wrong."""
    rows = [
        row("buy", txn_id=1, quantity="10", day=JAN),
        row("sell", txn_id=2, quantity="-10", day=FEB, price="120"),
    ]

    assert ledger.oversold_after_removal(rows, frozenset()) == ()


def test_a_split_scales_the_running_quantity_rather_than_adding_to_it():
    """`quantity` on a split is not a position delta, and reading it as one inverts the test.

    Buy four, split four-for-one, sell sixteen. Undoing the purchase must be refused --
    and a scan that added the split's own `quantity` column instead of multiplying would
    compute a different trough and could reach the opposite verdict.
    """
    rows = [
        row("buy", txn_id=1, quantity="4", day=JAN),
        row("split", txn_id=2, quantity="0", day=FEB, price=None, ratio="4"),
        row("sell", txn_id=3, quantity="-16", day=MAR, price="30"),
    ]

    assert ledger.oversold_after_removal(rows, frozenset({1})) == (AAPL,)
    # And with the purchase intact the same ledger is square, so the split is being
    # applied rather than ignored.
    assert ledger.oversold_after_removal(rows, frozenset()) == ()


def test_a_kind_the_fold_refuses_does_not_stop_this_from_answering():
    """Deliberately tolerant, because of *when* this question gets asked.

    Somebody reaches for a correction precisely when a page has stopped working, and a
    `transfer_in` sitting in the ledger is one of the reasons it stops. A scan that raised
    on it would make the escape hatch unreachable from inside the state it exists for.
    `transfer_in` carries a signed quantity the schema pins, so its effect on a share
    count is knowable even though its cost basis is not.
    """
    rows = [
        row("transfer_in", txn_id=1, quantity="10", day=JAN, price=None),
        row("buy", txn_id=2, quantity="5", day=FEB),
        row("sell", txn_id=3, quantity="-12", day=MAR, price="120"),
    ]

    assert ledger.oversold_after_removal(rows, frozenset({1})) == (AAPL,)
    # And removing the sale instead is fine, so the scan is reading the transfer's
    # quantity rather than refusing everything in a ledger that contains one.
    assert ledger.oversold_after_removal(rows, frozenset({3})) == ()


def test_the_answer_is_sorted_so_two_reads_agree():
    rows = [
        row("buy", txn_id=1, quantity="10", day=JAN, instrument=MSFT),
        row("sell", txn_id=2, quantity="-10", day=FEB, price="120", instrument=MSFT),
        row("buy", txn_id=3, quantity="10", day=JAN),
        row("sell", txn_id=4, quantity="-10", day=FEB, price="120"),
    ]

    assert ledger.oversold_after_removal(rows, frozenset({1, 3})) == (AAPL, MSFT)


def test_a_correction_already_in_the_ledger_is_applied_to_both_scans():
    """The defect a live check found, and neither scan alone would have caught it.

    Buy five, sell five, then correct the sale. The sale is gone from every figure, so the
    purchase is now correctable -- and the first version of this function refused it, because
    the baseline scan still counted a sale that had already been undone. Nothing in the unit
    suite noticed: every case here held one pair at most, and the refusal it produced looked
    exactly like the one this function exists for.

    The question is what the **fold** would do afterwards, and the fold removes every matched
    pair. So both scans have to.
    """
    purchase = row("buy", txn_id=1, quantity="5", day=JAN)
    sale = row("sell", txn_id=2, quantity="-5", day=FEB, price="120")
    undo_the_sale = Txn(
        instrument_id=AAPL,
        kind="buy",
        trade_date=MAR,
        quantity=Decimal("5"),
        price=Decimal("120"),
        fee=Decimal(0),
        currency="USD",
        txn_id=3,
        reverses_txn_id=2,
    )
    rows = [purchase, sale, undo_the_sale]

    # With the sale undone, undoing the purchase leaves nothing behind it.
    assert ledger.oversold_after_removal(rows, frozenset({1})) == ()
    # And without that correction the same ledger still refuses, or this asserts nothing.
    assert ledger.oversold_after_removal([purchase, sale], frozenset({1})) == (AAPL,)
