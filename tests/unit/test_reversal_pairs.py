"""`domain.ledger.reversal_pairs` and `mirror_of`: the two halves of a correction.

`txn` is append-only, so correcting a mistake means writing another row. Two questions
follow from that and this file is about both: which rows a correction takes out of the
fold, and what the row that does the taking looks like.

The property worth guarding is **order-independence**. The module's own docstring used to
refuse corrections on the grounds that un-applying one is order-dependent in a way the four
folding rules are not, and removal is the answer to exactly that objection. If a ledger read
back in a different sequence folded differently, removal would have bought nothing and the
refusal should come back.
"""

from __future__ import annotations

import itertools
from datetime import date
from decimal import Decimal

import pytest

from app.domain import ledger
from app.domain.types import Txn

AAPL = 1
MSFT = 2
DAY = date(2026, 7, 1)
LATER = date(2026, 7, 10)


def row(
    kind: str,
    *,
    txn_id: int | None = None,
    reverses: int | None = None,
    quantity: str = "10",
    price: str | None = "100",
    fee: str = "0",
    ratio: str | None = None,
    day: date = DAY,
    instrument: int = AAPL,
) -> Txn:
    return Txn(
        instrument_id=instrument,
        kind=kind,
        trade_date=day,
        quantity=Decimal(quantity),
        price=None if price is None else Decimal(price),
        fee=Decimal(fee),
        currency="USD",
        split_ratio=None if ratio is None else Decimal(ratio),
        txn_id=txn_id,
        reverses_txn_id=reverses,
    )


# -- pairing -------------------------------------------------------------------


def test_a_matched_pair_puts_both_ids_in_removed():
    """Both halves, not just the correcting one.

    The fold drops the pair, so a caller asks one question of one set. A `removed` holding
    only the correction would leave the mistaken purchase in the fold, which is the
    original bug in its most direct form.
    """
    original = row("buy", txn_id=1)
    correction = row("sell", txn_id=2, quantity="-10", reverses=1, day=LATER)

    pairing = ledger.reversal_pairs([original, correction])

    assert pairing.removed == frozenset({1, 2})
    assert pairing.unmatched == ()


def test_the_result_does_not_depend_on_the_order_the_rows_arrive_in():
    """The property removal was chosen for. Every permutation, not just the reverse.

    Three rows is six orders, and the pairing has to be identical in all of them --
    including the ones where the correction is read before its target, which is what a
    display-ordered read produces.
    """
    rows = [
        row("buy", txn_id=1),
        row("sell", txn_id=2, quantity="-10", reverses=1, day=LATER),
        row("buy", txn_id=3, instrument=MSFT),
    ]
    answers = {ledger.reversal_pairs(list(order)) for order in itertools.permutations(rows)}
    assert len(answers) == 1
    assert next(iter(answers)).removed == frozenset({1, 2})


def test_a_correction_naming_a_row_that_is_not_here_is_unmatched_rather_than_removed():
    """Two different verdicts, and conflating them is how a fake sale gets folded.

    `removed` means "the pair cancels and neither is applied". This row cancels nothing,
    so applying it would report realized P&L for a correction. It has to come back in a
    collection the fold treats differently, not in the same one.
    """
    orphan = row("sell", txn_id=9, quantity="-10", reverses=404)

    pairing = ledger.reversal_pairs([orphan])

    assert pairing.removed == frozenset()
    assert pairing.unmatched == (9,)


def test_a_row_with_no_id_cannot_be_a_target():
    """The conservative direction, chosen deliberately.

    Hand-built rows -- fixtures, eval worlds, literals in tests -- have no id. Treating
    "no id" as matching anything would drop real rows from a fold on the strength of a
    pointer that could not have been aimed at them. Being kept is the safe error.
    """
    anonymous = row("buy")
    correction = row("sell", txn_id=2, quantity="-10", reverses=1)

    pairing = ledger.reversal_pairs([anonymous, correction])

    assert pairing.removed == frozenset()
    assert pairing.unmatched == (2,)


def test_an_empty_ledger_pairs_to_nothing_rather_than_raising():
    pairing = ledger.reversal_pairs([])
    assert pairing.removed == frozenset()
    assert pairing.unmatched == ()


def test_unmatched_is_sorted_so_two_reads_of_one_ledger_agree():
    """A tuple that depended on iteration order would make an equality assertion flaky."""
    first = row("sell", txn_id=9, quantity="-1", reverses=404)
    second = row("sell", txn_id=4, quantity="-1", reverses=405)

    assert ledger.reversal_pairs([first, second]).unmatched == (4, 9)
    assert ledger.reversal_pairs([second, first]).unmatched == (4, 9)


def test_a_chain_is_refused_rather_than_producing_a_plausible_net():
    """Depth two, and the answer is loud because both quiet answers are wrong.

    `services/ledger.reverse_transaction` refuses to correct a correction, so a chain can
    only be hand-written. Once one exists there are three things this could do and two of
    them are silently wrong. Walking the pointers is the graph traversal over a
    cycle-guardless self-referencing FK that removal was chosen to avoid. Pairing every
    reversal independently -- which is what the first version of this function did -- puts
    all three ids in `removed` and **deletes a purchase the last correction put back**, so
    the holding vanishes with no error anywhere.

    So the outer correction is declined, the fold refuses, and the page names the row. The
    inner pair still resolves, because it is unambiguous on its own.
    """
    original = row("buy", txn_id=1)
    correction = row("sell", txn_id=2, quantity="-10", reverses=1, day=LATER)
    undo_the_correction = row("buy", txn_id=3, reverses=2, day=LATER)
    chain = [original, correction, undo_the_correction]

    pairing = ledger.reversal_pairs(chain)

    assert pairing.removed == frozenset({1, 2})
    assert pairing.unmatched == (3,)
    assert ledger.fold_effect(undo_the_correction, pairing=pairing) == ledger.UNMATCHED_REVERSAL
    with pytest.raises(ledger.UnfoldableTxnError):
        ledger.fold_positions(chain, LATER)


def test_two_corrections_naming_one_row_are_refused_rather_than_applied_twice():
    """The state migration 027 makes unwritable, and this is the fold's own answer to it.

    Removing the target once and both claimants leaves the position short by whatever the
    second claim said it was undoing -- a wrong number with a `frozenset` behind it. The
    index stops this being written; this stops a row written before the index existed from
    being read as a smaller holding.
    """
    original = row("buy", txn_id=1)
    first = row("sell", txn_id=2, quantity="-10", reverses=1, day=LATER)
    second = row("sell", txn_id=3, quantity="-10", reverses=1, day=LATER)

    pairing = ledger.reversal_pairs([original, first, second])

    assert pairing.removed == frozenset()
    assert pairing.unmatched == (2, 3)
    assert ledger.fold_effect(original, pairing=pairing) == ledger.INCREASES


# -- the mirrored row ----------------------------------------------------------


def test_a_purchase_is_undone_by_a_sale_because_the_schema_leaves_no_choice():
    """`sign_in` requires `quantity > 0` for a `buy`, so a buy of minus ten is not writable.

    That is why the mirror flips the kind rather than only the number, and it is asserted
    here as well as against real DDL: a change that kept the kind would fail at the
    database, which is the loud failure, but only for the two kinds that carry a sign
    CHECK.
    """
    mirror = ledger.mirror_of(row("buy", txn_id=1, quantity="10", price="100", fee="1.25"))

    assert mirror.kind == "sell"
    assert mirror.quantity == Decimal("-10")
    assert mirror.price == Decimal("100")


def test_a_sale_is_undone_by_a_purchase():
    mirror = ledger.mirror_of(row("sell", txn_id=1, quantity="-4", price="90"))

    assert mirror.kind == "buy"
    assert mirror.quantity == Decimal("4")


def test_the_two_kinds_with_no_sign_check_mirror_onto_themselves():
    """A dividend and a split have no opposite kind, and neither needs one.

    `sign_in` and `sign_out` between them name the other four foldable kinds and these are
    not among them, so the mirror is the same kind with the quantity flipped. A split keeps
    its ratio unchanged: the reciprocal would round inside `numeric(12,8)` for a figure the
    fold never reads.
    """
    dividend = ledger.mirror_of(row("dividend", txn_id=1, quantity="10", price="0.24"))
    assert dividend.kind == "dividend"
    assert dividend.quantity == Decimal("-10")

    split = ledger.mirror_of(row("split", txn_id=2, price=None, ratio="4"))
    assert split.kind == "split"
    assert split.split_ratio == Decimal("4")


def test_the_fee_is_negated_too():
    """Or a reader adding up the fee column sees the same commission twice.

    `amt` carries no sign CHECK, so a negative fee is storable, and it is the honest
    figure: the correction gives the commission back. Nothing computes with it -- the pair
    is removed -- which is exactly why this is asserted rather than left to be noticed on
    the page.
    """
    mirror = ledger.mirror_of(row("buy", txn_id=1, fee="1.25"))
    assert mirror.fee == Decimal("-1.25")


def test_the_one_kind_nobody_has_decided_the_meaning_of_has_no_mirror():
    """The same attitude `signed_quantity` takes: a guessed correction is worse than none.

    Pair removal would in fact work on `fee` -- neither row's arithmetic is read -- and
    that is the extension this deliberately does not take. The write path asks first and
    returns `unsupported_target_kind`, so reaching this raise is a programming error.
    """
    with pytest.raises(ledger.UnfoldableTxnError, match="no mirror"):
        ledger.mirror_of(row("fee", txn_id=1, price=None))


def test_the_mirror_guard_reads_the_mapping_rather_than_the_reversible_kinds():
    """The trap this unit walked into on purpose, pinned so nothing walks back.

    `REVERSIBLE_KINDS` is an **alias** of `FOLDABLE_KINDS`, so widening the fold makes a
    kind correctable in the same statement. A guard written over that name would have
    passed for `transfer_in` while `_MIRROR_KIND` had no entry, and the lookup one line
    later would raise `KeyError` -- a 500 on a route whose every other branch is a 200
    with a token. Keying the guard off the mapping makes the two impossible to separate.
    """
    assert set(ledger._MIRROR_KIND) == ledger.REVERSIBLE_KINDS - {"fee"}
    assert "fee" not in ledger.REVERSIBLE_KINDS


@pytest.mark.parametrize("kind", ["buy", "sell", "transfer_in", "transfer_out"])
def test_the_mirror_of_a_mirror_is_the_original_row(kind: str):
    """Not a feature -- correcting a correction is refused -- but it is the proof it mirrors.

    A mapping that was not an involution would mean one of the six entries was wrong, and
    the wrongness would show up as a correction that did not cancel what it claimed to.
    The two transfers are here because they are the pair added last and the only one whose
    mirrored *kind* is arguably a lie -- undoing an arrival did not send shares anywhere --
    so the arithmetic cancelling is the whole of what makes the label safe.
    """
    original = row(kind, txn_id=1, quantity="10", price="100", fee="1.25")
    once = ledger.mirror_of(original)
    twice = ledger.mirror_of(
        row(once.kind, txn_id=2, quantity=str(once.quantity), price="100", fee=str(once.fee))
    )

    assert (twice.kind, twice.quantity, twice.fee) == (
        original.kind,
        original.quantity,
        original.fee,
    )


def test_the_reversible_kinds_are_exactly_the_kinds_a_form_can_write():
    """`REVERSIBLE_KINDS` equals `ENTERABLE_KINDS`, and the mapping covers all of them.

    Two claims in one, because either alone would let the pair drift: a kind that can be
    entered and not corrected is a mistake with no way out, and a kind in the map that
    nothing can write is dead code that reads as a decision.
    """
    assert ledger.REVERSIBLE_KINDS == ledger.ENTERABLE_KINDS
    for kind in sorted(ledger.REVERSIBLE_KINDS):
        assert ledger.mirror_of(row(kind, txn_id=1, ratio="2")).kind in ledger.FOLDABLE_KINDS


def test_the_three_reversal_refusals_are_distinct_and_share_nothing_with_entry_refusals():
    """Three tokens, three fixes, and none of them is an entry refusal.

    `unsupported_kind` refuses a kind somebody chose in a form; `unsupported_target_kind`
    refuses the kind of a row already in the ledger. One sentence cannot say both, which
    is why the two closed sets are separate and why this asserts they do not overlap.
    """
    assert len(set(ledger.REVERSAL_REFUSALS)) == 3
    assert not set(ledger.REVERSAL_REFUSALS) & set(ledger.ENTRY_REFUSALS)
