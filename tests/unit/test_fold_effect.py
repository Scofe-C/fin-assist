"""`domain.ledger.fold_effect`: what the fold does with one row, as a reader is shown it.

`page-holding-detail.md` puts an **Effect** column on the transaction table and flags a row
with no rule inline rather than hiding it, "because this table is the explanation for the
fold-failure state elsewhere, and hiding the cause while showing the symptom is the worst
possible outcome". This is that column's decision, and it lives in `domain/` for the reason
this project has now paid for four times: a rendering decision inside a component is a
decision no test can reach.

The thing worth guarding is not the six mappings -- it is that `fold_effect` and
`_refuse_unfoldable` cannot disagree. A wire field saying a row folds beside a fold that
raises on it would put the transaction table into direct contradiction with the page above
it.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain import ledger
from app.domain.types import TXN_KINDS, Txn


def txn(kind: str, *, is_reversal: bool = False) -> Txn:
    """A row of `kind` that the schema would accept.

    `price` and `split_ratio` are supplied for every kind rather than only the ones that
    need them, because this function is about the *kind*, and a `None` price would make a
    refusal ambiguous between "no rule" and "malformed".
    """
    return Txn(
        instrument_id=1,
        kind=kind,
        trade_date=date(2026, 7, 1),
        quantity=Decimal("10"),
        price=Decimal("100"),
        fee=Decimal("1"),
        currency="USD",
        split_ratio=Decimal("4"),
        is_reversal=is_reversal,
    )


def test_every_kind_the_database_allows_has_an_effect():
    """No kind falls through, which is what makes the set closed.

    `TXN_KINDS` mirrors the CHECK constraint, so this fails if the database gains a kind
    and this module is not told -- the same guard `FOLDABLE_KINDS` gets from the cross-block
    table, one layer down.
    """
    for kind in sorted(TXN_KINDS):
        assert ledger.fold_effect(txn(kind)) in ledger.FOLD_EFFECTS, kind


def test_the_four_kinds_with_a_rule_get_four_different_effects():
    """Not one `foldable` bucket. A reader wants to know which of the four happened.

    `income_only` matters most: a `dividend` row carries a non-zero `quantity` that is
    **not** a position delta, so reporting it as an increase would state on the page the
    exact defect `_dividend` is written to avoid.
    """
    effects = {kind: ledger.fold_effect(txn(kind)) for kind in sorted(ledger.FOLDABLE_KINDS)}
    assert effects == {
        "buy": ledger.INCREASES,
        "dividend": ledger.INCOME_ONLY,
        "sell": ledger.REDUCES,
        "split": ledger.RESCALES,
    }
    assert len(set(effects.values())) == 4


def test_the_three_kinds_with_no_rule_all_read_no_rule():
    for kind in ("fee", "transfer_in", "transfer_out"):
        assert ledger.fold_effect(txn(kind)) == ledger.NO_RULE, kind


def test_a_reversal_outranks_its_own_kind():
    """The ordering that is the whole correctness of the function.

    A correction to a purchase is itself a `buy`, so a version that asked about the kind
    first would report `increases_position` for a row `fold_positions` refuses outright --
    and the transaction table would then contradict the fold-failure replacement rendered
    directly above it.
    """
    assert ledger.fold_effect(txn("buy", is_reversal=True)) == ledger.REVERSAL
    assert ledger.fold_effect(txn("buy")) == ledger.INCREASES
    # And a reversal of a kind that had no rule anyway is still reported as a reversal,
    # because that is the fact a reader can act on: they wrote a correction.
    assert ledger.fold_effect(txn("fee", is_reversal=True)) == ledger.REVERSAL


def test_stops_the_fold_agrees_with_the_fold_on_every_kind():
    """The invariant this module exists to hold, checked against `fold_positions` itself.

    Not against a second list of kinds. `_refuse_unfoldable` reads `fold_effect`, so this
    would pass trivially if it only compared the two constants; it calls the real fold and
    asserts that it raises exactly when `stops_the_fold` says it will.
    """
    for kind in sorted(TXN_KINDS):
        for is_reversal in (False, True):
            row = txn(kind, is_reversal=is_reversal)
            expected = ledger.stops_the_fold(ledger.fold_effect(row))
            if expected:
                with pytest.raises(ledger.UnfoldableTxnError):
                    ledger.fold_positions([row], row.trade_date)
            else:
                # The boring half. Without it, a `stops_the_fold` that returned True for
                # everything would pass the loop above and this whole file.
                assert ledger.fold_positions([row], row.trade_date), (kind, is_reversal)


def test_the_two_reasons_a_row_stops_the_fold_are_two_tokens_and_two_sentences():
    """One says the kind is undecided; the other says the row corrects another one.

    Different fixes -- write a rule, versus nothing is wrong -- so they must not share a
    token. That is the same split Unit 21 made between `1H` and `1D`, and Unit 13 between
    `unknown_symbol` and `not_held_in_scope`.
    """
    assert ledger.NO_RULE != ledger.REVERSAL
    assert ledger.stops_the_fold(ledger.NO_RULE)
    assert ledger.stops_the_fold(ledger.REVERSAL)

    no_rule = _message(txn("fee"))
    reversal = _message(txn("buy", is_reversal=True))
    assert no_rule != reversal
    assert "no folding rule" in no_rule
    assert "reverses another" in reversal


def test_stops_the_fold_refuses_a_token_it_does_not_know():
    """So a new member of `FOLD_EFFECTS` cannot be quietly treated as foldable.

    The failure this prevents is the safe-looking default: `return effect in (NO_RULE,
    REVERSAL)` on an unrecognised token answers False, which says a row folds when nothing
    has decided whether it does.
    """
    with pytest.raises(ValueError, match="unknown fold effect"):
        ledger.stops_the_fold("probably_fine")


def _message(row: Txn) -> str:
    with pytest.raises(ledger.UnfoldableTxnError) as caught:
        ledger.fold_positions([row], row.trade_date)
    return str(caught.value)
