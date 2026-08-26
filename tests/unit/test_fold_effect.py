"""`domain.ledger.fold_effect`: what the fold does with one row, as a reader is shown it.

`page-holding-detail.md` puts an **Effect** column on the transaction table and flags a row
with no rule inline rather than hiding it, "because this table is the explanation for the
fold-failure state elsewhere, and hiding the cause while showing the symptom is the worst
possible outcome". This is that column's decision, and it lives in `domain/` for the reason
this project has now paid for four times: a rendering decision inside a component is a
decision no test can reach.

The thing worth guarding is not the eight mappings -- it is that `fold_effect` and
`_refuse_unfoldable` cannot disagree. A wire field saying a row folds beside a fold that
raises on it would put the transaction table into direct contradiction with the page above
it.

Unit 42 made that harder rather than easier, which is why this file grew. The effect is no
longer a property of the row: the same `buy` is `increases_position` in a ledger nothing
corrects and `reversed` in one where a later row names it. So every assertion here has to
supply the ledger, and the one assertion that used to be trivially true -- a reversal stops
the fold -- is now false for exactly half the reversals there are.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain import ledger
from app.domain.types import TXN_KINDS, Txn

DAY = date(2026, 7, 1)


def txn(kind: str, *, txn_id: int | None = None, reverses: int | None = None) -> Txn:
    """A row of `kind` that the schema would accept.

    `price` and `split_ratio` are supplied for every kind rather than only the ones that
    need them, because this function is about the *kind*, and a `None` price would make a
    refusal ambiguous between "no rule" and "malformed".
    """
    return Txn(
        instrument_id=1,
        kind=kind,
        trade_date=DAY,
        quantity=Decimal("10"),
        price=Decimal("100"),
        fee=Decimal("1"),
        currency="USD",
        split_ratio=Decimal("4"),
        txn_id=txn_id,
        reverses_txn_id=reverses,
    )


def effect_of(row: Txn, ledger_rows: list[Txn] | None = None) -> str:
    """`fold_effect` over a ledger, defaulting to the one that holds only this row."""
    rows = [row] if ledger_rows is None else ledger_rows
    return ledger.fold_effect(row, pairing=ledger.reversal_pairs(rows))


def test_every_kind_the_database_allows_has_an_effect():
    """No kind falls through, which is what makes the set closed.

    `TXN_KINDS` mirrors the CHECK constraint, so this fails if the database gains a kind
    and this module is not told -- the same guard `FOLDABLE_KINDS` gets from the cross-block
    table, one layer down.
    """
    for kind in sorted(TXN_KINDS):
        assert effect_of(txn(kind)) in ledger.FOLD_EFFECTS, kind


def test_the_six_kinds_with_a_rule_get_five_effects_between_them():
    """Not one `foldable` bucket. A reader wants to know which of the rules happened.

    `income_only` matters most: a `dividend` row carries a non-zero `quantity` that is
    **not** a position delta, so reporting it as an increase would state on the page the
    exact defect `_dividend` is written to avoid.

    Five effects and not six, because `transfer_in` shares `increases_position` with
    `buy` -- deliberately. The sentence is accurate for both, and an Effect column exists
    to say what the fold *did*, which is the same thing in both cases; the `kind` column
    beside it is what says a purchase and an arrival are different events.

    `transfer_out` does **not** share with `sell`, and that asymmetry is the unit. The
    two rules differ in exactly one column and it is the one a reader reconciling a tax
    statement is looking for.
    """
    effects = {kind: effect_of(txn(kind)) for kind in sorted(ledger.FOLDABLE_KINDS)}
    assert effects == {
        "buy": ledger.INCREASES,
        "dividend": ledger.INCOME_ONLY,
        "sell": ledger.REDUCES,
        "split": ledger.RESCALES,
        "transfer_in": ledger.INCREASES,
        "transfer_out": ledger.REDUCES_UNREALIZED,
    }
    assert len(set(effects.values())) == 5


def test_every_foldable_kind_has_an_effect_entry_and_nothing_else_does():
    """Two literals that must hold the same members, and nothing else pins them.

    A kind in `FOLDABLE_KINDS` with no entry in `_EFFECT_BY_KIND` reads as `NO_RULE` and
    is refused -- the safe direction, but it makes a kind the fold claims to handle raise
    on every row. The other direction is dead code that reads as a decision. Reaching
    into the private mapping is the point: the pairing is the claim.
    """
    assert set(ledger._EFFECT_BY_KIND) == ledger.FOLDABLE_KINDS


def test_the_one_kind_with_no_rule_reads_no_rule():
    """One kind rather than three, since the transfers gained rules.

    `fee` is the survivor and it is not waiting on the same decision the transfers were:
    its cost basis is not unknown, it simply is not a position event.
    """
    assert effect_of(txn("fee")) == ledger.NO_RULE
    assert TXN_KINDS - ledger.FOLDABLE_KINDS == {"fee"}


def test_a_correction_outranks_its_own_kind():
    """The ordering that is the whole correctness of the function.

    Undoing a purchase is itself a `sell` -- `sign_out` leaves no other way to write it --
    so a version that asked about the kind first would report `reduces_position` for a row
    the fold never applies, and the transaction table would contradict the figures above
    it.
    """
    original = txn("buy", txn_id=1)
    correction = txn("sell", txn_id=2, reverses=1)
    pair = [original, correction]

    assert effect_of(correction, pair) == ledger.REVERSAL
    # The same row without the pointer, in a ledger nothing corrects. Its kind is the only
    # thing that changed answers, which is the ordering being asserted.
    plain = txn("sell", txn_id=2)
    assert effect_of(plain, [plain]) == ledger.REDUCES
    # A correction of a kind that had no rule anyway is still reported as a correction,
    # because that is the fact a reader can act on: this row was undone.
    unfoldable = txn("fee", txn_id=3)
    undo = txn("fee", txn_id=4, reverses=3)
    assert effect_of(undo, [unfoldable, undo]) == ledger.REVERSAL


def test_the_row_that_was_corrected_gets_its_own_effect():
    """`reversed`, and it is the member the page could not do without.

    Without it a reader sees a `buy` labelled "adds to the position and raises the average
    cost" in a table whose figures do not include it. The Effect column exists to say what
    happened to the row it sits on, and for half of every matched pair the answer is
    "nothing at all".
    """
    original = txn("buy", txn_id=1)
    pair = [original, txn("sell", txn_id=2, reverses=1)]

    assert effect_of(original, pair) == ledger.REVERSED
    assert effect_of(original, [original]) == ledger.INCREASES
    assert ledger.REVERSED != ledger.REVERSAL


def test_a_correction_whose_target_is_absent_is_not_the_same_effect():
    """`unmatched_reversal`, and it is the member that carries the old refusal.

    A row naming a target that is not in this ledger cannot be removed in a pair, and
    folding it as an ordinary sale is exactly the manufactured-P&L failure the refusal was
    written for. So the two reversals answer differently, and only one of them stops.
    """
    orphan = txn("sell", txn_id=9, reverses=404)

    assert effect_of(orphan) == ledger.UNMATCHED_REVERSAL
    assert ledger.stops_the_fold(ledger.UNMATCHED_REVERSAL)
    assert not ledger.stops_the_fold(ledger.REVERSAL)


def test_an_unidentified_row_can_never_be_silently_removed():
    """A `Txn` with no `txn_id` is not a candidate target, and the reversal reads unmatched.

    The conservative direction, and it is the one that matters: a hand-built row -- a
    fixture, an eval world, a literal in a test -- must not be dropped from a fold by a
    correction that named some other row. Being kept is the safe error; being removed is
    a silently smaller position.
    """
    anonymous = txn("buy")
    correction = txn("sell", txn_id=2, reverses=1)

    assert effect_of(anonymous, [anonymous, correction]) == ledger.INCREASES
    assert effect_of(correction, [anonymous, correction]) == ledger.UNMATCHED_REVERSAL


def test_stops_the_fold_agrees_with_the_fold_on_every_kind():
    """The invariant this module exists to hold, checked against `fold_positions` itself.

    Not against a second list of kinds. `_refuse_unfoldable` reads `fold_effect`, so this
    would pass trivially if it only compared the two constants; it calls the real fold and
    asserts that it raises exactly when `stops_the_fold` says it will.

    Three ledgers per kind, because the effect now depends on which one the row is in: the
    row alone, the row corrected, and a correction whose target is missing. The middle case
    is the one that would have been missed by keeping the old two-branch loop -- and it is
    also where a matched pair of an *unfoldable* kind turns out to fold cleanly, since
    neither row's arithmetic is ever read. No write path can produce that (`mirror_of`
    refuses outside `REVERSIBLE_KINDS`), but the seed can, and the fold tolerating it is
    the right answer rather than an accident.
    """
    for kind in sorted(TXN_KINDS):
        alone = txn(kind, txn_id=1)
        _fold_agrees([alone])

        orphan = txn(kind, txn_id=2, reverses=404)
        _fold_agrees([orphan])

        pair = [alone, txn(kind, txn_id=3, reverses=1)]
        _fold_agrees(pair)
        # Both halves gone, so there is no position left at all -- which is what makes a
        # corrected purchase different from a closed one. A closed position is kept.
        assert ledger.fold_positions(pair, DAY) == {}


def _fold_agrees(rows: list[Txn]) -> None:
    """`fold_positions` raises on this ledger exactly when `stops_the_fold` says it does."""
    pairing = ledger.reversal_pairs(rows)
    expected = any(ledger.stops_the_fold(ledger.fold_effect(row, pairing=pairing)) for row in rows)
    if expected:
        with pytest.raises(ledger.UnfoldableTxnError):
            ledger.fold_positions(rows, DAY)
    else:
        # The boring half. Without it, a `stops_the_fold` that returned True for
        # everything would pass the branch above and this whole file.
        ledger.fold_positions(rows, DAY)


def test_the_two_reasons_a_row_stops_the_fold_are_two_tokens_and_two_sentences():
    """One says the kind is undecided; the other says the target cannot be found.

    Different fixes -- write a rule, versus find the row this points at -- so they must not
    share a token. That is the same split Unit 21 made between `1H` and `1D`, and Unit 13
    between `unknown_symbol` and `not_held_in_scope`.
    """
    assert ledger.NO_RULE != ledger.UNMATCHED_REVERSAL
    assert ledger.stops_the_fold(ledger.NO_RULE)
    assert ledger.stops_the_fold(ledger.UNMATCHED_REVERSAL)

    no_rule = _message(txn("fee", txn_id=1))
    unmatched = _message(txn("sell", txn_id=2, reverses=404))
    assert no_rule != unmatched
    assert "no folding rule" in no_rule
    assert "not in this ledger" in unmatched
    # And the message names the row it could not find, which is the whole of what somebody
    # has to go and look up.
    assert "404" in unmatched


def test_stops_the_fold_refuses_a_token_it_does_not_know():
    """So a new member of `FOLD_EFFECTS` cannot be quietly treated as foldable.

    The failure this prevents is the safe-looking default: `return effect in (NO_RULE,
    UNMATCHED_REVERSAL)` on an unrecognised token answers False, which says a row folds
    when nothing has decided whether it does.
    """
    with pytest.raises(ValueError, match="unknown fold effect"):
        ledger.stops_the_fold("probably_fine")


def test_the_effect_set_is_nine_and_every_member_is_distinct():
    """A closed set with a duplicate is not closed, and the copy is silent.

    Two members spelled the same would make one of them unreachable, and a page reading
    the wire would render the survivor's sentence for both.
    """
    assert len(ledger.FOLD_EFFECTS) == 9
    assert len(set(ledger.FOLD_EFFECTS)) == 9


def test_only_the_two_broken_effects_stop_the_fold():
    """`reduces_without_realizing` is a *successful* fold, and the set has to say so.

    It is the member most likely to be mis-filed, because its whole content is that a
    column did not move -- which reads like an omission. An effect meaning "this worked"
    on the stopping side would take the portfolio down over a custody change, which is
    the state the transfers were in before they had rules.
    """
    stopping = {e for e in ledger.FOLD_EFFECTS if ledger.stops_the_fold(e)}
    assert stopping == {ledger.NO_RULE, ledger.UNMATCHED_REVERSAL}
    assert not ledger.stops_the_fold(ledger.REDUCES_UNREALIZED)


def _message(row: Txn) -> str:
    with pytest.raises(ledger.UnfoldableTxnError) as caught:
        ledger.fold_positions([row], row.trade_date)
    return str(caught.value)
