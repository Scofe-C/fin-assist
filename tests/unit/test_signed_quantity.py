"""The sign convention, and the per-kind field rules a form is checked against.

Both are mirrors of `migrations/versions/002_ledger.py`'s four CHECKs -- `sign_in`,
`sign_out`, `need_px`, `need_ratio` -- so what these tests really assert is that the
mirror still matches. `tests/contract/test_txn_write.py` asserts the other half, that
the database agrees; a rule that passes here and fails there is a mirror that has
drifted, which is the only failure mode worth having two suites for.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.ledger import (
    ENTERABLE_KINDS,
    ENTRY_REFUSALS,
    FOLDABLE_KINDS,
    InvalidTxnError,
    UnfoldableTxnError,
    check_entry,
    signed_quantity,
)
from app.domain.types import TXN_KINDS


def test_the_two_kinds_sign_out_names_are_the_two_that_take_a_sign():
    """`sign_out` names `sell` and `transfer_out`, and both are enterable now.

    Written as "exactly these two" rather than as per-kind assertions because the
    mutations this guards against are both broadenings -- negating a `dividend`, or
    reverting to `== "sell"` and having the database refuse every transfer out at the
    constraint. A per-kind test would catch neither.
    """
    magnitude = Decimal("7.5")
    signed = {kind: signed_quantity(kind, magnitude) for kind in FOLDABLE_KINDS}

    assert signed["sell"] == Decimal("-7.5")
    assert signed["transfer_out"] == Decimal("-7.5")
    assert signed["transfer_in"] == Decimal("7.5")
    assert {kind for kind, value in signed.items() if value < 0} == {"sell", "transfer_out"}


def test_the_sign_survives_the_scale_the_schema_uses():
    """Crypto quantities carry eighteen places, and negation must not quantize."""
    assert signed_quantity("sell", Decimal("0.000000000000000001")) == Decimal(
        "-0.000000000000000001"
    )


def test_zero_keeps_its_sign_free_form():
    """Not a rule anybody needs, but `-0` is a real Decimal and it would reach the
    `sign_out` CHECK as a value that is not less than zero -- a refused write with no
    obvious cause. `check_entry` rejects a zero magnitude before this is reached; this
    pins that the arithmetic itself does not manufacture one."""
    assert signed_quantity("sell", Decimal("0")) == Decimal("0")


@pytest.mark.parametrize("kind", sorted(TXN_KINDS - FOLDABLE_KINDS))
def test_a_kind_with_no_folding_rule_has_no_sign_either(kind: str):
    """`fee` raises rather than defaulting to positive, and it is the last one left.

    Defaulting was the tempting bug while this parametrize held three kinds: two of the
    three genuinely were positive, and a function guessing right twice and wrong once
    would have understated a holding. `fee` is the residue, and it is the one whose
    direction nothing pins at all -- there is no `sign_fee` CHECK because a fee has no
    side. The parametrize stays derived from the set so a seventh kind arrives here.
    """
    with pytest.raises(UnfoldableTxnError):
        signed_quantity(kind, Decimal("1"))


def test_a_pre_signed_quantity_is_refused_rather_than_passed_through():
    """The caller submits a magnitude. A negative one means somebody applied the sign
    already, and letting it through would double-negate a sell into a buy of the same
    size -- a legal row, past every CHECK, describing the opposite transaction."""
    with pytest.raises(InvalidTxnError):
        signed_quantity("sell", Decimal("-1"))


def test_enterable_kinds_is_exactly_what_the_fold_understands():
    """The form's vocabulary and the fold's are one set, not two that agree today.

    A form offering a kind `fold_positions` raises on is a control whose successful use
    puts every page that folds this ledger into its whole-page refusal state.
    """
    assert ENTERABLE_KINDS == FOLDABLE_KINDS
    assert ENTERABLE_KINDS < TXN_KINDS


@pytest.mark.parametrize(
    ("kind", "magnitude", "price", "ratio", "expected"),
    [
        ("buy", Decimal("1"), Decimal("10"), None, None),
        ("sell", Decimal("1"), Decimal("10"), None, None),
        ("dividend", Decimal("100"), Decimal("0.24"), None, None),
        ("split", Decimal("0"), None, Decimal("4"), None),
        ("transfer_in", Decimal("10"), Decimal("95.50"), None, None),
        ("transfer_out", Decimal("10"), Decimal("95.50"), None, None),
        ("fee", Decimal("1"), Decimal("10"), None, "unsupported_kind"),
        # The transfers are the reason `check_entry` demands a price the schema does not:
        # `need_px` covers only `buy` and `sell`, so a priceless transfer in would fold at
        # an average cost of zero and report the whole position as profit.
        ("transfer_in", Decimal("10"), None, None, "missing_price"),
        ("transfer_out", Decimal("10"), None, None, "missing_price"),
        ("buy", Decimal("0"), Decimal("10"), None, "invalid_quantity"),
        ("sell", Decimal("-1"), Decimal("10"), None, "invalid_quantity"),
        ("buy", Decimal("1"), None, None, "missing_price"),
        ("split", Decimal("1"), None, None, "missing_ratio"),
        ("split", Decimal("1"), None, Decimal("0"), "invalid_ratio"),
        ("split", Decimal("1"), None, Decimal("-2"), "invalid_ratio"),
    ],
)
def test_check_entry_answers_each_rule_with_its_own_token(
    kind: str,
    magnitude: Decimal,
    price: Decimal | None,
    ratio: Decimal | None,
    expected: str | None,
):
    assert check_entry(kind=kind, magnitude=magnitude, price=price, split_ratio=ratio) == expected


def test_a_dividend_with_no_price_is_refused_even_though_the_schema_allows_it():
    """`need_px` covers `buy` and `sell` only, so the database would take this row.

    `_dividend` reads `quantity * price` as the cash received, so a NULL price folds as
    **zero income** -- a number a reader is shown, produced by an absence. That is the
    missing-is-not-zero rule on the write path, and it is why this refusal is stricter
    than the CHECK it mirrors rather than a copy of it.
    """
    assert (
        check_entry(kind="dividend", magnitude=Decimal("100"), price=None, split_ratio=None)
        == "missing_price"
    )


def test_a_split_is_not_asked_about_its_quantity():
    """A split's `quantity` is not a position delta and nothing reads it, so requiring a
    positive one would refuse a correctly-filled form."""
    assert (
        check_entry(kind="split", magnitude=Decimal("0"), price=None, split_ratio=Decimal("2"))
        is None
    )


def test_every_refusal_check_entry_can_return_is_in_the_closed_set():
    """The set is spliced into `services/ledger.WRITE_OUTCOMES` and mirrored in the
    frontend, so a token invented at a call site would reach a reader as a sentence
    nobody wrote."""
    cases = [
        ("fee", Decimal("1"), Decimal("1"), None),
        ("buy", Decimal("0"), Decimal("1"), None),
        ("buy", Decimal("1"), None, None),
        ("split", Decimal("1"), None, None),
        ("split", Decimal("1"), None, Decimal("0")),
    ]
    produced = {check_entry(kind=k, magnitude=m, price=p, split_ratio=r) for k, m, p, r in cases}
    assert produced == set(ENTRY_REFUSALS)
