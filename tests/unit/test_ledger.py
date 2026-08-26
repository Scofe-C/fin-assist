"""`fold_positions`: the six rules, the three invariants, and the one refusal.

Block 03 section 6 asks for property-based tests here and names three invariants that
have to hold for *any* transaction sequence. They are properties rather than
examples because the thing being claimed is universal -- "quantity is the signed
sum, whatever you throw at it" is not a statement about one ledger -- and because
the interesting sequences are the ones nobody thinks to write down: a split
between two buys, a sell that closes a position that a later buy reopens.

The table-driven cases beside them pin the arithmetic to numbers a reader can
check by hand, which a property test deliberately does not do.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.ledger import UnfoldableTxnError, fold_positions, merge_positions
from app.domain.types import InvalidTxnError, Txn

AAPL = 1
DAY = date(2026, 1, 5)
LATER = date(2026, 6, 5)


def buy(quantity: str, price: str, *, fee: str = "0", day: date = DAY) -> Txn:
    return Txn(AAPL, "buy", day, Decimal(quantity), Decimal(price), Decimal(fee), "USD")


def sell(quantity: str, price: str, *, fee: str = "0", day: date = LATER) -> Txn:
    return Txn(AAPL, "sell", day, Decimal(quantity), Decimal(price), Decimal(fee), "USD")


def split(ratio: str, *, day: date = LATER) -> Txn:
    return Txn(
        AAPL, "split", day, Decimal(0), None, Decimal(0), "USD", split_ratio=Decimal(ratio)
    )


def dividend(shares: str, per_share: str, *, fee: str = "0", day: date = LATER) -> Txn:
    return Txn(
        AAPL, "dividend", day, Decimal(shares), Decimal(per_share), Decimal(fee), "USD"
    )


def transfer_in(quantity: str, price: str, *, fee: str = "0", day: date = DAY) -> Txn:
    return Txn(AAPL, "transfer_in", day, Decimal(quantity), Decimal(price), Decimal(fee), "USD")


def transfer_out(quantity: str, price: str, *, fee: str = "0", day: date = LATER) -> Txn:
    return Txn(AAPL, "transfer_out", day, Decimal(quantity), Decimal(price), Decimal(fee), "USD")


def fold(*txns: Txn, as_of: date = date(2026, 12, 31)):
    return fold_positions(list(txns), as_of)


# -- the first four rules, by hand ---------------------------------------------


def test_a_buy_averages_the_cost_and_capitalizes_the_fee():
    """Two buys at different prices, and the fee lands inside `avg_cost`.

    10 at 100 with a 1 fee is 1001 for 10 shares, so 100.1 -- not 100. That is
    the whole of "the fee is capitalized", and it is why `total_fees` is carried
    separately: a reader shown 100.1 with no fee figure cannot reconstruct the
    price anything traded at.
    """
    position = fold(buy("10", "100", fee="1"), buy("10", "120", fee="1", day=LATER))[AAPL]

    assert position.quantity == Decimal("20")
    assert position.avg_cost == Decimal("110.1")  # (1001 + 1200 + 1) / 20
    assert position.total_fees == Decimal("2")
    assert position.realized_pnl == 0
    assert position.first_acquired == DAY
    assert position.last_txn_date == LATER


def test_a_sell_realizes_against_the_average_and_leaves_it_alone():
    """The average-cost/FIFO divergence, in one assertion.

    `avg_cost` after a partial sale is unchanged. Under FIFO it would move,
    because FIFO consumes specific lots; this is the line that makes a broker
    statement and this ledger disagree on a partially sold position, which
    `reconciliation.diff_class` has a `cost_basis_method` value for.
    """
    position = fold(buy("20", "110.1"), sell("-5", "130", fee="1"))[AAPL]

    assert position.quantity == Decimal("15")
    assert position.avg_cost == Decimal("110.1"), "a sale must not move the average"
    assert position.realized_pnl == Decimal("98.5")  # 5 * (130 - 110.1) - 1


def test_a_split_conserves_the_cost_basis():
    position = fold(buy("15", "110.1"), split("4"))[AAPL]

    assert position.quantity == Decimal("60")
    assert position.avg_cost == Decimal("27.525")
    assert position.cost_basis == Decimal("1651.5")  # unchanged by the split


def test_a_dividend_is_income_and_touches_neither_quantity_nor_cost():
    """The field-overload guard, and the reason it exists.

    A dividend row carries a non-zero `quantity` -- the share count it was paid
    on -- which is **not** a position delta. A later change that folded
    `quantity` uniformly across every kind would inflate the holding by that
    count, silently and in a number the model is then asked to reason about.
    This test is what fails when someone does that.
    """
    position = fold(buy("15", "100"), dividend("15", "0.25"))[AAPL]

    assert position.quantity == Decimal("15"), "a dividend is not 15 more shares"
    assert position.avg_cost == Decimal("100"), "a cash dividend is income, not capital"
    assert position.realized_pnl == Decimal("3.75")


def test_a_dividend_fee_is_withholding_and_comes_off_the_income():
    position = fold(buy("100", "10"), dividend("100", "0.5", fee="7.5"))[AAPL]

    assert position.realized_pnl == Decimal("42.5")  # 50 gross, 7.5 withheld
    assert position.total_fees == Decimal("7.5")


# -- the three property invariants Block 03 names -----------------------------

# Money-shaped Decimals: bounded, exact, and never so large that a
# quantize-to-18-places would need more than the division precision allows.
quantities = st.decimals(
    min_value=Decimal("0.001"), max_value=Decimal("10000"), places=3, allow_nan=False
)
prices = st.decimals(
    min_value=Decimal("0.01"), max_value=Decimal("100000"), places=2, allow_nan=False
)
fees = st.decimals(min_value=Decimal(0), max_value=Decimal("50"), places=2, allow_nan=False)
ratios = st.sampled_from([Decimal(2), Decimal(3), Decimal(4), Decimal(10)])


@st.composite
def buy_only_ledgers(draw) -> list[Txn]:
    """Buys alone, so quantity is a plain sum with nothing else moving it."""
    count = draw(st.integers(min_value=1, max_value=8))
    return [
        Txn(
            AAPL,
            "buy",
            DAY,
            draw(quantities),
            draw(prices),
            draw(fees),
            "USD",
        )
        for _ in range(count)
    ]


@given(buy_only_ledgers())
@settings(max_examples=200, deadline=None)
def test_quantity_is_the_signed_sum_of_every_transaction(txns: list[Txn]):
    """Invariant 1. Nothing in the fold may lose or invent a share."""
    position = fold_positions(txns, date(2026, 12, 31))[AAPL]

    assert position.quantity == sum(t.quantity for t in txns)


@given(quantities, prices, fees, ratios)
@settings(max_examples=200, deadline=None)
def test_a_split_conserves_quantity_times_average_cost(
    quantity: Decimal, price: Decimal, fee: Decimal, ratio: Decimal
):
    """Invariant 2, with a tolerance derived from both roundings that exist.

    This property has now found two errors in its own bound, which is the argument
    for writing it as a property rather than as three examples.

    **The division.** `avg_cost /= ratio` lands on the schema's eighteen-place
    scale, so it carries at most half a unit in the last place. That per-unit error
    is then multiplied by the **post**-split quantity to make the cost basis, so
    the bound scales with `after.quantity`. A bound written against
    `before.quantity` is short by exactly the split ratio: it passes a 2:1 and
    fails a 3:1 on a large position, which is what the first run reported.

    **The multiplication.** `cost_basis` is a quantity times an average cost, and
    Decimal multiplication is exact only while the result fits the context's 28
    significant digits. A position worth about ten million carried to eighteen
    places lands exactly on that limit, so the product rounds as well -- by four
    parts in 1e21 in the case this found, which was enough to exceed a bound
    derived from the division alone. `ledger._divide` now says so; it used to claim
    multiplication was exact.

    The consequence worth knowing, since the bound makes it visible: repeated
    splits accumulate. Block 03's flat "tolerance 1e-18" holds for one.
    """
    before = fold_positions([Txn(AAPL, "buy", DAY, quantity, price, fee, "USD")], LATER)[AAPL]
    after = fold_positions(
        [
            Txn(AAPL, "buy", DAY, quantity, price, fee, "USD"),
            Txn(AAPL, "split", LATER, Decimal(0), None, Decimal(0), "USD", split_ratio=ratio),
        ],
        LATER,
    )[AAPL]

    assert after.quantity == before.quantity * ratio

    from_division = Decimal("0.5E-18") * after.quantity
    # A safe over-estimate of half an ulp at 28 significant digits: the true ulp is
    # at most `x * 1E-27`, so half of it is at most `x * 5E-28`, and 1E-27 leaves a
    # factor of two rather than depending on where the leading digit falls.
    from_multiplication = abs(before.cost_basis) * Decimal("1E-27")

    assert abs(after.cost_basis - before.cost_basis) <= from_division + from_multiplication


@given(quantities, prices, prices)
@settings(max_examples=200, deadline=None)
def test_selling_out_zeroes_the_average_and_keeps_the_realized_result(
    quantity: Decimal, bought: Decimal, sold_at: Decimal
):
    """Invariant 3, and the asymmetry is the content.

    `avg_cost` goes to zero because the average cost of nothing is not a number.
    `realized_pnl` survives because the ledger still has a result to report --
    and because a closed position that forgot its realized P&L would make the
    year's gains disappear the moment the last share was sold.
    """
    position = fold_positions(
        [
            Txn(AAPL, "buy", DAY, quantity, bought, Decimal(0), "USD"),
            Txn(AAPL, "sell", LATER, -quantity, sold_at, Decimal(0), "USD"),
        ],
        LATER,
    )[AAPL]

    assert position.quantity == 0
    assert position.avg_cost == 0
    assert position.realized_pnl == quantity * (sold_at - bought)
    assert position.first_acquired == DAY, "a closed position still has a history"


# -- the two transfer rules ----------------------------------------------------


def test_a_transfer_in_averages_like_a_buy_and_realizes_nothing():
    """Shares arriving from another broker, at a cost basis the enterer supplied.

    Identical arithmetic to `_buy`, and that is the point: a share is a share once it is
    here, and the only thing a transfer lacks is a price the *market* set. Supplying one
    makes the fold's question answerable, which is why `check_entry` demands it.
    """
    position = fold(buy("10", "100"), transfer_in("10", "120", fee="2", day=LATER))[AAPL]

    assert position.quantity == 20
    # (100*10 + 120*10 + 2) / 20
    assert position.avg_cost == Decimal("110.1")
    assert position.realized_pnl == 0, "moving shares in is not a trading result"
    assert position.total_fees == 2


def test_a_transfer_out_reduces_the_position_without_realizing_anything():
    """The one assertion this whole unit exists for.

    `transfer_out` differs from `sell` in exactly one column, and it is the last one.
    Changing brokers is not a disposal, so folding it as a sale manufactures realized P&L
    out of a custody change -- the same failure class as folding a correction as a sale,
    and this test is written beside a `sell` over the same numbers so the difference is
    the assertion rather than a claim about it.
    """
    moved = fold(buy("10", "100"), transfer_out("-4", "150"))[AAPL]

    assert moved.quantity == 6
    assert moved.avg_cost == 100, "a transfer out leaves the average alone, like a sale"
    assert moved.realized_pnl == 0

    sold = fold(buy("10", "100"), sell("-4", "150"))[AAPL]
    assert sold.quantity == moved.quantity
    assert sold.avg_cost == moved.avg_cost
    assert sold.realized_pnl == Decimal("200"), "and the same sale does realize"


def test_a_transfer_out_that_empties_the_position_clears_the_average_cost():
    """`_sell`'s rule, for `_sell`'s reason: an average cost of nothing is not a number.

    The position is **kept**, because it still has a history -- and here it has no
    realized result either, which is the state no other kind can produce: a holding that
    existed, is gone, and never made or lost anything in this ledger.
    """
    position = fold(buy("10", "100"), transfer_out("-10", "150"))[AAPL]

    assert position.quantity == 0
    assert position.avg_cost == 0
    assert position.realized_pnl == 0
    assert position.first_acquired == DAY


def test_a_transfer_in_is_the_first_acquisition_it_can_be():
    """The date is this ledger's, not the other broker's, and that is a choice.

    The shares were really acquired wherever they came from, on a date nothing here
    knows. `first_acquired` therefore means "first in this ledger" -- the honest reading
    of the only data there is -- rather than `None`, which a renderer would show as
    "never acquired" for a holding somebody demonstrably holds.
    """
    position = fold(transfer_in("10", "100"))[AAPL]

    assert position.first_acquired == DAY


@pytest.mark.parametrize("kind", ["transfer_in", "transfer_out"])
def test_a_transfer_with_no_price_is_refused_rather_than_read_as_free(kind: str):
    """`need_px` does not cover the transfers, so the fold is the only thing that can.

    `check_entry` refuses one at the form; this is the backstop for the rows that never
    went through a form -- a seed file, a migration, a hand-written insert.

    **`transfer_out` is the half worth having.** It does not use the price arithmetically,
    so the natural implementation omits the check and every assertion about quantity and
    realized P&L still passes. What breaks is one seam downstream:
    `performance._flow_of` reads `quantity * price + fee`, so a priceless row accepted here
    reports a period flow of just the commission -- a withdrawal of several thousand read
    as a withdrawal of one, in a figure nothing else checks.
    """
    magnitude = Decimal("10") if kind == "transfer_in" else Decimal("-10")
    priceless = Txn(AAPL, kind, DAY, magnitude, None, Decimal(0), "USD")

    with pytest.raises(UnfoldableTxnError, match=kind):
        fold(priceless)


# -- the two refusals ---------------------------------------------------------


def test_the_one_kind_with_no_rule_refuses_and_names_itself():
    """Skipping would understate the holding, which is the worst available failure.

    One kind rather than three since the transfers gained rules. `fee` is the survivor
    and it is not waiting on a decision about cost basis -- a fee row carries no
    direction at all, and it is not a position event, so there is nothing for this
    module to do with it beyond saying so.
    """
    txn = Txn(AAPL, "fee", DAY, Decimal("5"), None, Decimal(0), "USD")

    with pytest.raises(UnfoldableTxnError, match="fee"):
        fold_positions([txn], LATER)


def test_a_matched_correction_removes_both_rows_rather_than_folding_either():
    """A correction is not a sale, and the fold's answer is removal.

    Folding a reversing sell as an ordinary sale would report realized P&L for a
    data-entry fix -- a number that looks like a trading result with no economic
    event behind it. So both rows go, and what is left is folded. The instrument
    disappears entirely, which is right: a corrected purchase is not a closed
    position, and a closed position is the thing this module keeps.
    """
    original = Txn(AAPL, "buy", DAY, Decimal("5"), Decimal("100"), Decimal(0), "USD", txn_id=1)
    correction = Txn(
        AAPL, "sell", LATER, Decimal("-5"), Decimal("100"), Decimal(0), "USD",
        txn_id=2, reverses_txn_id=1,
    )

    assert fold_positions([original, correction], LATER) == {}
    # And the pair is absent at every earlier date too, not only from the correction's
    # own. A purchase entered by mistake did not happen, so no historical day may show
    # its phantom holding -- which is what folding at `DAY` asserts.
    assert fold_positions([original, correction], DAY) == {}
    # The original alone still folds, or the assertion above would be vacuous.
    assert fold_positions([original], DAY)[AAPL].quantity == Decimal("5")


def test_a_correction_is_removed_whatever_order_it_arrives_in():
    """Order-independence is the property that made removal the rule.

    The module docstring's old objection to un-applying a correction was that it is
    order-dependent in a way the per-kind rules are not. A set of ids to drop is not, and a
    ledger read back in a different sequence must fold to the same thing.
    """
    original = Txn(AAPL, "buy", DAY, Decimal("5"), Decimal("100"), Decimal(0), "USD", txn_id=1)
    correction = Txn(
        AAPL, "sell", LATER, Decimal("-5"), Decimal("100"), Decimal(0), "USD",
        txn_id=2, reverses_txn_id=1,
    )

    assert fold_positions([correction, original], LATER) == fold_positions(
        [original, correction], LATER
    )


def test_a_correction_whose_target_is_missing_still_refuses():
    """The refusal did not go away; it narrowed to the case that cannot be paired.

    Nothing removes this row, so folding it would apply the very arithmetic the old
    refusal existed to prevent. The message names the id it could not find, because that
    is the only thing anybody can act on.
    """
    orphan = Txn(
        AAPL, "sell", DAY, Decimal("-5"), Decimal("100"), Decimal(0), "USD",
        txn_id=7, reverses_txn_id=404,
    )

    with pytest.raises(UnfoldableTxnError, match="not in this ledger"):
        fold_positions([orphan], LATER)


def test_a_dividend_with_no_price_refuses_rather_than_reading_as_no_income():
    txn = Txn(AAPL, "dividend", DAY, Decimal("15"), None, Decimal(0), "USD")

    with pytest.raises(UnfoldableTxnError, match="no price"):
        fold_positions([txn], LATER)


@pytest.mark.parametrize("ratio", ["0", "-2"])
def test_a_non_positive_split_ratio_refuses(ratio: str):
    with pytest.raises(UnfoldableTxnError, match="ratio must be positive"):
        fold_positions([split(ratio)], LATER)


def test_a_kind_the_database_would_reject_is_a_different_error():
    """`InvalidTxnError`, not `UnfoldableTxnError`, and they go to different files.

    One says this code has drifted from migration 002; the other says a
    legitimate kind has no rule yet. A single exception type would send whoever
    reads the traceback to the wrong place half the time.
    """
    with pytest.raises(InvalidTxnError, match="unknown txn kind"):
        Txn(AAPL, "rehypothecate", DAY, Decimal("1"), Decimal("1"), Decimal(0), "USD")


# -- ordering and scope -------------------------------------------------------


def test_as_of_excludes_later_transactions():
    """The filter is here as well as in the store, so the function stands alone."""
    txns = [buy("10", "100", day=date(2026, 1, 5)), buy("10", "200", day=date(2026, 9, 5))]

    early = fold_positions(txns, date(2026, 6, 1))[AAPL]
    late = fold_positions(txns, date(2026, 12, 1))[AAPL]

    assert early.quantity == Decimal("10")
    assert late.quantity == Decimal("20")


def test_a_same_day_buy_then_sell_folds_in_recorded_order():
    """Why `store/ledger.py` sorts by `(trade_date, id)` and not by date alone.

    `trade_date` is a `date`, so these two are indistinguishable by it. Folded
    the other way round the sell would realize against a cost basis that did not
    exist yet -- against zero, reporting the entire proceeds as profit.
    """
    same_day = date(2026, 3, 3)
    position = fold(
        buy("10", "100", day=same_day), sell("-4", "110", day=same_day)
    )[AAPL]

    assert position.quantity == Decimal("6")
    assert position.realized_pnl == Decimal("40"), "4 * (110 - 100), not 4 * 110"


def test_a_position_sold_to_zero_is_kept_not_dropped():
    positions = fold(buy("10", "100"), sell("-10", "120"))

    assert AAPL in positions, "a closed position still reports a realized result"
    assert positions[AAPL].quantity == 0
    assert positions[AAPL].realized_pnl == Decimal("200")


def test_positions_are_folded_per_instrument():
    btc = Txn(2, "buy", DAY, Decimal("0.5"), Decimal("60000"), Decimal("10"), "USD")
    positions = fold(buy("10", "100"), btc)

    assert set(positions) == {1, 2}
    assert positions[2].quantity == Decimal("0.5")


# -- merging accounts ----------------------------------------------------------
#
# `merge_positions` exists because average cost is per account. The interesting
# assertion is not that it adds correctly -- it is that it does NOT agree with
# concatenating two accounts' transactions and folding once, because that is the
# implementation somebody will reach for and it reports a realized figure that
# happened in no account.


def test_merging_accounts_sums_the_parts():
    taxable = fold(buy("100", "100"))
    retirement = fold(buy("100", "150"))

    merged = merge_positions([taxable, retirement])[AAPL]

    assert merged.quantity == Decimal(100 + 100)
    assert merged.cost_basis == Decimal(100 * 100 + 100 * 150)
    # Derived from the sums, never an average of the two averages -- that would weight
    # the accounts equally rather than by size, which is the classic form of this bug.
    assert merged.avg_cost == Decimal(125)


def test_merging_accounts_weights_by_size_and_not_by_account():
    # 10 shares at 100 beside 90 at 200 averages to 190, not to 150. Equal-sized
    # tranches could not tell the two apart, so these are deliberately lopsided.
    small = fold(buy("10", "100"))
    large = fold(buy("90", "200"))

    assert merge_positions([small, large])[AAPL].avg_cost == Decimal(190)


def test_merging_disagrees_with_refolding_the_two_ledgers_together():
    """The whole reason this function exists, asserted as a difference.

    Account A bought cheap and sold some of it; account B bought dearer and was left
    alone. A sale in A realizes against A's own average cost. Fold both ledgers as one
    and the sale is computed against the blend of them -- a number that describes no
    account, and 25% off in this fixture.
    """
    a = [buy("100", "100", day=DAY), sell("-40", "200", day=LATER)]
    b = [buy("100", "150", day=date(2026, 3, 1))]

    merged = merge_positions([fold_positions(a, LATER), fold_positions(b, LATER)])[AAPL]
    # Sorted, because one ledger holding both accounts' rows is what the alternative
    # actually is. Unsorted they happen to agree, which is how this could go unnoticed.
    refolded = fold_positions(sorted(a + b, key=lambda t: t.trade_date), LATER)[AAPL]

    assert merged.realized_pnl == Decimal(40) * (Decimal(200) - Decimal(100))
    assert refolded.realized_pnl == Decimal(40) * (Decimal(200) - Decimal(125))
    assert merged.realized_pnl != refolded.realized_pnl

    # And the remaining cost basis differs with it, so this is not only about a
    # historical figure -- the value of what is still held disagrees too.
    assert merged.cost_basis != refolded.cost_basis
    # Quantity is the one thing both get right, which is why a check on quantity alone
    # would have called the wrong implementation correct.
    assert merged.quantity == refolded.quantity


def test_a_position_closed_in_every_account_keeps_its_realized_result():
    # `Position`'s own asymmetry, preserved through the merge: an average cost of
    # nothing is not a number, while a realized result does not stop existing.
    a = fold(buy("10", "100", day=DAY), sell("-10", "150", day=LATER))
    b = fold(buy("5", "100", day=DAY), sell("-5", "120", day=LATER))

    merged = merge_positions([a, b])[AAPL]

    assert merged.quantity == 0
    assert merged.avg_cost == 0
    assert merged.realized_pnl == Decimal(10) * Decimal(50) + Decimal(5) * Decimal(20)


def test_an_instrument_in_one_account_only_survives_the_merge_untouched():
    # The common case, and the one a merge could quietly drop.
    only = fold(buy("7", "31.50"))

    merged = merge_positions([only, {}])

    assert set(merged) == {AAPL}
    assert merged[AAPL] == only[AAPL]


def test_merging_nothing_is_an_empty_portfolio_and_not_an_error():
    assert merge_positions([]) == {}
    assert merge_positions([{}, {}]) == {}


def test_the_earliest_acquisition_across_accounts_is_the_one_reported():
    # A holding bought in one account in January and another in June was first
    # acquired in January. Taking either account's own answer would be wrong for the
    # combined row, and taking the later one would be wrong in the direction that
    # makes a long-held position look new.
    early = fold(buy("10", "100", day=date(2025, 1, 2)))
    late = fold(buy("10", "100", day=date(2026, 7, 9)))

    merged = merge_positions([late, early])[AAPL]

    assert merged.first_acquired == date(2025, 1, 2)
    assert merged.last_txn_date == date(2026, 7, 9)


def test_a_split_in_two_accounts_is_two_rows_and_must_not_apply_twice():
    """The starkest form of the difference, and the one that is not a rounding matter.

    A split is an event on the *instrument*, so every account holding it carries its own
    row -- one row cannot adjust two accounts, and omitting it would leave the second
    account's tranche un-split and four times too expensive.

    Fold the two accounts' ledgers together and one running position meets both split
    rows, so the 4:1 is applied twice. That is not a slightly different average cost: it
    is four times the shares, at a quarter of the cost, with every figure internally
    consistent. The demo portfolio hit exactly this -- 1584 AAPL against a true 396.
    """
    taxable = [buy("100", "800", day=DAY), split("4", day=LATER)]
    retirement = [buy("24", "764.50", day=DAY), split("4", day=LATER)]

    merged = merge_positions(
        [fold_positions(taxable, LATER), fold_positions(retirement, LATER)]
    )[AAPL]
    together = fold_positions(
        sorted(taxable + retirement, key=lambda t: t.trade_date), LATER
    )[AAPL]

    assert merged.quantity == Decimal((100 + 24) * 4)
    assert together.quantity == Decimal((100 + 24) * 4 * 4)
    # The cost basis is conserved by a split, so both agree on it -- which is precisely
    # why the wrong answer looks right: every figure reconciles with every other one.
    assert merged.cost_basis == together.cost_basis
    assert merged.avg_cost == together.avg_cost * 4
