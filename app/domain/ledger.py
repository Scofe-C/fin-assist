"""Fold a transaction ledger into net positions. Average-cost method, zero I/O.

Block 03 section 1 fixes the four folding rules and this module is their transcription.
It is the first thing in `domain/` that has to answer "what do I hold", which is
the product's first question and until now had no code path at all.

## The four rules, and why each is the way it is

| kind | quantity | avg_cost | realized_pnl |
|---|---|---|---|
| `buy` | `+= q` | `(avg*q0 + px*q + fee) / (q0+q)` | unchanged |
| `sell` | `+= q` (q is negative) | **unchanged** | `+= |q|*(px - avg) - fee` |
| `split` | `*= ratio` | `/= ratio` | unchanged |
| `dividend` | **unchanged** | unchanged | `+= q*px - fee` |

- **A buy's fee is capitalized into the cost basis.** That matches most brokers
  and most tax treatments, and the cost is that `avg_cost` is then not the price
  anything traded at -- so `total_fees` is carried separately and a renderer that
  shows a cost basis without it is showing half the story.
- **A sell leaves `avg_cost` untouched.** This single line is the whole
  difference between average-cost and FIFO, and it is the reason a broker's
  statement and this ledger will disagree about cost basis on a partially sold
  position. `reconciliation.diff_class` has a `cost_basis_method` value for
  exactly that disagreement.
- **A split conserves `quantity * avg_cost`**, which is what makes it a
  non-event economically and what Block 03's second property invariant asserts
  directly.
- **A dividend does not reduce the cost basis.** Cash dividends are income, not
  a return of capital.

`realized_pnl` therefore mixes realized capital gains with dividend income,
because Block 03's table puts both there and `Position` has one field. Worth
knowing when reading the number; changing it would be a design decision with a
gate in front of it, not a tidy-up.

## Two refusals, both deliberate, both the same argument

`txn.kind` allows seven values and the rules above cover four. `fee`,
`transfer_in` and `transfer_out` have no rule, and `transfer_in` cannot be given
one by guessing: the schema's `need_px` CHECK does not require a price for it, so
its cost basis is *genuinely unknown* rather than merely unspecified.

A transaction this module cannot fold raises. It does not skip. Skipping a
`transfer_in` would silently understate a holding, which is "missing treated as
zero" in the one place where it directly falsifies what the user owns -- and it
would do so in a number the model is then asked to reason about.

The same applies to a **reversing** transaction. A correction is not a sale, so
folding a reversing buy as a sell would manufacture realized P&L out of a
data-entry fix -- a plausible-looking number with no economic event behind it.
Undoing a reversal properly means finding the row it reverses and un-applying it,
which is order-dependent in a way the four rules are not; it is a real design
question and this module does not pretend to answer it.

## The one field overload, and what guards it

For a `dividend` the schema's columns are reused: `quantity` is the share count
the dividend was paid on and `price` is the cash per share, so the cash received
is `quantity * price` less `fee` (withholding). That keeps both columns meaning
what their domains say -- `qty` is a share count, `px` is a price per unit -- and
it is the only reading under which `fee` has somewhere natural to go.

The hazard is precise: a `dividend` row carries a non-zero `quantity` that is
**not** a position delta. A later change that folded `quantity` uniformly across
every kind would inflate the holding by the dividend's share count, silently.
`test_ledger.py` asserts a dividend leaves quantity untouched for that reason,
and a dividend with no price is refused rather than read as zero income.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from app.domain.types import InvalidTxnError, Position, Txn

# The four kinds with a rule. The rest are named in `types.TXN_KINDS` and refused.
FOLDABLE_KINDS = frozenset({"buy", "sell", "split", "dividend"})

# What the fold does with one row, as a closed set a reader can be shown.
#
# `page-holding-detail.md` puts an **Effect** column on the transaction table -- "what the
# fold did with it" -- and flags a row with no rule inline rather than hiding it, because
# that table is the explanation for the fold-failure state elsewhere and hiding the cause
# while showing the symptom is the worst available outcome.
#
# It is a set of six and not a boolean, because **two independent things stop the fold and
# they need two different sentences**: a `fee` has no rule anybody has written, while a
# reversing `buy` has a perfectly good rule that must not be applied. One says "this kind is
# undecided", the other says "this row corrects another one". Collapsing them is the
# missing-versus-zero mistake applied to a refusal, which this project has now paid for on
# the two P&L ranges as well.
#
# `INCOME_ONLY` earns its own member for the hazard `_dividend` documents: a dividend row
# carries a non-zero `quantity` that is not a position delta, so an Effect column reading
# "increases the position" for it would state the exact defect the fold is written to avoid.
INCREASES = "increases_position"
REDUCES = "reduces_position"
RESCALES = "rescales_position"
INCOME_ONLY = "income_only"
NO_RULE = "no_rule"
REVERSAL = "reversal"
FOLD_EFFECTS = (INCREASES, REDUCES, RESCALES, INCOME_ONLY, NO_RULE, REVERSAL)

_EFFECT_BY_KIND = {
    "buy": INCREASES,
    "sell": REDUCES,
    "split": RESCALES,
    "dividend": INCOME_ONLY,
}


def fold_effect(txn: Txn) -> str:
    """Which member of `FOLD_EFFECTS` describes what the fold does with this row.

    **The reversal test comes first, and the order is the whole correctness of this
    function.** A reversing row carries an ordinary kind -- a correction to a purchase is
    itself a `buy` -- so asking about the kind first would report `increases_position` for a
    row `fold_positions` refuses outright, and the transaction table would then contradict
    the fold-failure page above it.

    This is the one producer: `_refuse_unfoldable` reads it rather than repeating the two
    tests, so a wire field saying a row is foldable and a fold that raises on it cannot
    disagree. That shape -- two definitions of one predicate drifting apart -- is tracked
    four times in ARCHITECTURE's cross-block table, and it is cheaper to route through one
    function than to add a fifth row.
    """
    if txn.is_reversal:
        return REVERSAL
    return _EFFECT_BY_KIND.get(txn.kind, NO_RULE)


def stops_the_fold(effect: str) -> bool:
    """Whether a row with this effect makes `fold_positions` raise.

    Derived rather than stored beside the effect, so the two cannot disagree, and named
    after `page-holding-detail.md`'s own wording for the column it fills.
    """
    if effect not in FOLD_EFFECTS:  # pragma: no cover - a programming error
        raise ValueError(f"unknown fold effect {effect!r}; expected one of {FOLD_EFFECTS}")
    return effect in (NO_RULE, REVERSAL)


# Why one hand-written entry cannot be folded, as a closed set.
#
# These are the database's own four CHECKs -- `sign_in`, `sign_out`, `need_px` and
# `need_ratio` (002_ledger.py) -- read as questions about a form rather than as
# constraints on a row. Mirrored here rather than invented in the route for the reason
# `TXN_KINDS` is mirrored: two validation schemes drift, and only one of them is the one
# that actually rejects a write.
#
# They are tokens rather than prose because the page that renders them is bilingual, and
# because a caller has to be able to switch on them exhaustively. Same shape as
# `preferences.WRITE_OUTCOMES` and for the same reason: "that is not a valid entry" is an
# answer about ledger rules, not about wire shape, so it is a 200 with a token rather than
# a 422.
UNSUPPORTED_KIND = "unsupported_kind"
INVALID_QUANTITY = "invalid_quantity"
MISSING_PRICE = "missing_price"
MISSING_RATIO = "missing_ratio"
INVALID_RATIO = "invalid_ratio"
ENTRY_REFUSALS = (
    UNSUPPORTED_KIND,
    INVALID_QUANTITY,
    MISSING_PRICE,
    MISSING_RATIO,
    INVALID_RATIO,
)

# Which of the seven kinds a person may type in, and it is deliberately narrower than
# `types.TXN_KINDS`.
#
# The column's CHECK allows seven; this module folds four and **raises** on the other
# three. A `transfer_in` written through a form would therefore put every page that folds
# this ledger into its whole-page refusal state -- one write breaking the product's main
# view, with the row itself perfectly legal. `fixtures/portfolio/demo_txns.jsonl` records
# the same hazard under `no_fee_transfer_rows`.
#
# So the form's vocabulary is `FOLDABLE_KINDS` and not the CHECK, and the two must not be
# merged: the CHECK says what may be stored, this says what may be entered, and the gap
# between them is exactly the three kinds nobody has decided the meaning of.
ENTERABLE_KINDS = FOLDABLE_KINDS


def check_entry(
    *,
    kind: str,
    magnitude: Decimal,
    price: Decimal | None,
    split_ratio: Decimal | None,
) -> str | None:
    """Which member of `ENTRY_REFUSALS` refuses this entry, or None if none does.

    Pure, and the only place the per-kind field requirements are written down on the
    write path. A route asking these questions itself would be a second copy of the four
    CHECKs, and the copy is the one that goes stale.

    `magnitude` is **unsigned** -- see `signed_quantity` for why the sign is not the
    caller's to apply -- so "greater than zero" is the whole of the quantity rule here,
    and `sign_in` / `sign_out` are satisfied downstream by construction rather than by
    validation.

    A `dividend` needs a price for a reason `need_px` does not enforce: the schema
    requires one only for `buy` and `sell`, but `_dividend` reads `quantity * price` as
    the cash received, so a dividend with no price folds as **zero income** rather than
    as an error. That is missing-treated-as-zero in a number a reader is shown, and it is
    refused here even though the database would accept it.
    """
    if kind not in ENTERABLE_KINDS:
        return UNSUPPORTED_KIND
    if kind == "split":
        # A split's quantity is not a position delta and the schema does not read it, so
        # the magnitude is not asked about at all. `need_ratio` is the whole rule.
        if split_ratio is None:
            return MISSING_RATIO
        if split_ratio <= 0:
            return INVALID_RATIO
        return None
    if magnitude <= 0:
        return INVALID_QUANTITY
    if price is None:
        return MISSING_PRICE
    return None


def signed_quantity(kind: str, magnitude: Decimal) -> Decimal:
    """Apply this ledger's sign convention to an unsigned magnitude.

    `Txn.quantity` is signed and the schema enforces it: `sign_in` requires
    `quantity > 0` for `buy` and `transfer_in`, `sign_out` requires `quantity < 0` for
    `sell` and `transfer_out`. The convention is this module's rule and those two CHECKs
    are its enforcer, so the negation belongs here.

    It matters where, because of who else could have done it. A form cannot: a quantity
    arrives as a decimal string and negating one is arithmetic, which in the frontend is
    confined to `lib/money.ts` by an eslint rule and a CI grep. A route could, and then
    the sign convention would live in two files -- `_sell`'s `quantity` handling and a
    route's minus sign -- with nothing tying them together.

    Raises outside `FOLDABLE_KINDS`, the same attitude `fold_effect` takes toward a kind
    with no rule: a quantity signed by guesswork is worse than a refusal, because
    `transfer_in`'s direction is knowable and `fee`'s is not.
    """
    if kind not in FOLDABLE_KINDS:
        raise UnfoldableTxnError(
            f"no sign convention for txn kind {kind!r}; enterable kinds are "
            f"{sorted(FOLDABLE_KINDS)}"
        )
    if magnitude < 0:
        raise InvalidTxnError(
            f"quantity magnitude must be unsigned; got {magnitude}. The sign is this "
            f"function's to apply, not the caller's"
        )
    return -magnitude if kind == "sell" else magnitude


# Quantities and prices are `numeric(38,18)` in Postgres, so eighteen places is
# the scale the rest of the system already works in.
_SCALE = Decimal("1E-18")

# Only used around a division, and generous on purpose. Eighteen places of scale
# on a value with a large integer part needs more significant digits than the
# default context's 28 -- and `quantize` raises rather than silently truncating
# when it cannot represent the result, which is the good failure but still a
# failure. Sixty covers any quantity or price this system could hold.
_DIVISION_PRECISION = 60


class UnfoldableTxnError(ValueError):
    """A legitimate transaction kind with no folding rule.

    Not `InvalidTxnError`: the row is well-formed and the database was right to
    accept it. What is missing is a decision about what it means, which is this
    project's to make and has not been made.
    """


def _divide(numerator: Decimal, denominator: Decimal) -> Decimal:
    """Divide and land on the 18-place scale the schema uses.

    The only *deliberate* rounding in this module, and the dominant one: half a
    unit in the eighteenth place, per division.

    It is not the only rounding, which an earlier version of this docstring
    claimed. Decimal addition and multiplication are exact only while the result
    fits the context's precision, which defaults to 28 significant digits -- and
    `Position.cost_basis` is a quantity times an average cost, so a portfolio
    around ten million with eighteen decimal places lands exactly on that limit
    and the product rounds too. The property test found it: the measured error
    exceeded a bound derived from the division alone by four parts in 1e21.

    Left as it is rather than widened. Twenty-eight significant digits over a
    scale of eighteen leaves ten digits of integer part, so money stays exact to
    four places until a position is worth more than 1e24, and raising the
    precision inside a property read in a loop would buy digits below the
    eighteenth place that no consumer can store.
    """
    with localcontext() as ctx:
        ctx.prec = _DIVISION_PRECISION
        return (numerator / denominator).quantize(_SCALE, rounding=ROUND_HALF_EVEN)


class _Running:
    """One instrument's state part-way through the fold. Mutable on purpose.

    `Position` is frozen because it is a result. Rebuilding a frozen dataclass
    once per transaction would allocate for no benefit and would make each rule
    read as a constructor call rather than as the arithmetic it is.
    """

    __slots__ = (
        "quantity",
        "avg_cost",
        "realized_pnl",
        "total_fees",
        "first_acquired",
        "last_txn_date",
    )

    def __init__(self) -> None:
        self.quantity = Decimal(0)
        self.avg_cost = Decimal(0)
        self.realized_pnl = Decimal(0)
        self.total_fees = Decimal(0)
        self.first_acquired: date | None = None
        self.last_txn_date: date | None = None

    def frozen(self, instrument_id: int) -> Position:
        return Position(
            instrument_id=instrument_id,
            quantity=self.quantity,
            avg_cost=self.avg_cost,
            realized_pnl=self.realized_pnl,
            total_fees=self.total_fees,
            first_acquired=self.first_acquired,
            last_txn_date=self.last_txn_date,
        )


def fold_positions(txns: Sequence[Txn], as_of: date) -> dict[int, Position]:
    """Net positions as of a date, keyed by instrument id.

    `txns` must already be in the order they were recorded -- `(trade_date, id)`
    is what `store/ledger.py` sorts by. Order matters and the id is the
    tiebreaker rather than a nicety: `trade_date` is a `date`, so a buy and a
    sell on the same day are indistinguishable by it, and folding the sell first
    would compute realized P&L against a cost basis that did not exist yet.

    `as_of` filters rather than being assumed to have been filtered already. The
    store does filter, and a pure function whose answer depends on its caller
    having done so is one that cannot be tested on its own.

    A position whose quantity has reached zero is **kept**. It still has a
    realized result and a first-acquired date, and dropping it would make a
    closed position indistinguishable from one that never existed.
    """
    running: dict[int, _Running] = {}

    for txn in _in_scope(txns, as_of):
        _refuse_unfoldable(txn)
        state = running.setdefault(txn.instrument_id, _Running())
        _apply(state, txn)
        state.last_txn_date = txn.trade_date

    return {instrument_id: state.frozen(instrument_id) for instrument_id, state in running.items()}


def _in_scope(txns: Sequence[Txn], as_of: date) -> Iterable[Txn]:
    return (txn for txn in txns if txn.trade_date <= as_of)


def _refuse_unfoldable(txn: Txn) -> None:
    """Raise unless the row has a rule, reading `fold_effect` for the verdict.

    Routed through that function rather than repeating its two tests, so the effect a
    reader is shown on `/holdings/[symbol]` and the refusal the fold makes are one
    decision. The two sentences stay separate because the two causes are.
    """
    effect = fold_effect(txn)
    if effect == REVERSAL:
        raise UnfoldableTxnError(
            f"txn for instrument {txn.instrument_id} on {txn.trade_date} reverses another "
            "row, and undoing a reversal has no rule yet. Folding it as an ordinary "
            f"{txn.kind} would report realized P&L for a correction"
        )
    if effect == NO_RULE:
        raise UnfoldableTxnError(
            f"no folding rule for kind {txn.kind!r} (instrument {txn.instrument_id}, "
            f"{txn.trade_date}). Block 03 defines {sorted(FOLDABLE_KINDS)} and is silent on "
            "the rest; skipping this row would understate the position instead of saying so"
        )


def _apply(state: _Running, txn: Txn) -> None:
    if txn.kind == "buy":
        _buy(state, txn)
    elif txn.kind == "sell":
        _sell(state, txn)
    elif txn.kind == "split":
        _split(state, txn)
    else:
        _dividend(state, txn)


def _price_of(txn: Txn) -> Decimal:
    """The price a rule needs, or a refusal naming the row.

    `need_px` guarantees this for `buy` and `sell`, so reaching the raise means
    either a `dividend` recorded without a per-share amount or a schema change.
    Either way there is no income figure to compute and zero would be a claim.
    """
    if txn.price is None:
        raise UnfoldableTxnError(
            f"a {txn.kind} for instrument {txn.instrument_id} on {txn.trade_date} has no "
            "price, so there is no amount to fold. For a dividend, `price` is the cash "
            "per share and `quantity` the shares it was paid on"
        )
    return txn.price


def _buy(state: _Running, txn: Txn) -> None:
    price = _price_of(txn)
    opening = state.quantity
    closing = opening + txn.quantity

    # The fee rides into the cost basis. `total_fees` keeps it visible so a
    # renderer can show what `avg_cost` already absorbed.
    spent = state.avg_cost * opening + price * txn.quantity + txn.fee
    state.quantity = closing
    state.avg_cost = _divide(spent, closing) if closing != 0 else Decimal(0)
    state.total_fees += txn.fee
    if state.first_acquired is None:
        state.first_acquired = txn.trade_date


def _sell(state: _Running, txn: Txn) -> None:
    price = _price_of(txn)
    # `quantity` is negative on a sell, so the size sold is its magnitude and the
    # position update is still an addition. Branching on the kind to subtract
    # would double the sign and is the mistake the signed convention prevents.
    sold = -txn.quantity

    state.realized_pnl += sold * (price - state.avg_cost) - txn.fee
    state.quantity += txn.quantity
    state.total_fees += txn.fee
    # avg_cost is deliberately not touched -- see the module docstring.
    if state.quantity == 0:
        state.avg_cost = Decimal(0)


def _split(state: _Running, txn: Txn) -> None:
    if txn.split_ratio is None:
        raise UnfoldableTxnError(
            f"a split for instrument {txn.instrument_id} on {txn.trade_date} has no ratio"
        )
    if txn.split_ratio <= 0:
        raise UnfoldableTxnError(
            f"split ratio must be positive, got {txn.split_ratio} for instrument "
            f"{txn.instrument_id} on {txn.trade_date}"
        )
    state.quantity *= txn.split_ratio
    state.avg_cost = _divide(state.avg_cost, txn.split_ratio)
    state.total_fees += txn.fee


def _dividend(state: _Running, txn: Txn) -> None:
    price = _price_of(txn)
    # `txn.quantity` here is the share count the dividend was paid on, NOT a
    # position delta, and the position is deliberately untouched. See the module
    # docstring; a test asserts this, because folding it would inflate a holding.
    state.realized_pnl += txn.quantity * price - txn.fee
    state.total_fees += txn.fee


def merge_positions(per_account: Iterable[Mapping[int, Position]]) -> dict[int, Position]:
    """Sum positions folded separately, keyed by instrument id.

    ## Why this exists rather than folding every account's transactions together

    Both produce a combined view and they do not agree. Average cost is per account,
    because that is where the shares are: selling 10 AAPL in a taxable account
    realizes against *that* account's average cost, not against a blend of it and an
    untouched retirement tranche. Concatenating both accounts' transactions and folding
    once computes the sale against the blend, and reports a realized figure that
    happened in no account.

    FRONTEND_BRIEF.md's open question 1 asked which of the two the combined scope
    should use and recommended this one, for the reason above: each account stays
    internally consistent, and the combined view is a sum of answers rather than an
    answer about a portfolio nobody holds.

    The difference is invisible until the same instrument is held in two accounts
    *and* one of them has a sale. That is exactly the state
    `fixtures/portfolio/demo_txns.jsonl` now constructs, so the demo can be looked at
    rather than reasoned about.

    ## What is summed, and the one field that is not

    `quantity`, `realized_pnl` and `total_fees` add. `cost_basis` adds -- it is what
    the remaining shares cost, and that is additive wherever they sit. `avg_cost` is
    then **derived** from the two, never averaged: averaging two averages weights the
    accounts equally instead of by size, which is the classic version of this mistake.

    `avg_cost` is zero when the merged quantity is zero, matching `Position`'s own rule
    that an average cost of nothing is not a number while a realized result survives.
    Every input's currency is the instrument's, so there is nothing to convert and no
    rate is needed -- which is why this can live in `domain/` at all.

    `first_acquired` takes the earliest and `last_txn_date` the latest across accounts.
    A holding acquired in 2024 in one account and 2026 in another was first acquired in
    2024; taking either account's answer alone would be wrong for the combined row.
    """
    merged: dict[int, Position] = {}

    for positions in per_account:
        for instrument_id, position in positions.items():
            existing = merged.get(instrument_id)
            merged[instrument_id] = position if existing is None else _add(existing, position)

    return merged


def _add(left: Position, right: Position) -> Position:
    quantity = left.quantity + right.quantity
    cost_basis = left.cost_basis + right.cost_basis
    return Position(
        instrument_id=left.instrument_id,
        quantity=quantity,
        # Derived from the sum, not averaged. A zero merged quantity has no average
        # cost, exactly as a single closed position does not.
        avg_cost=_divide(cost_basis, quantity) if quantity != 0 else Decimal(0),
        realized_pnl=left.realized_pnl + right.realized_pnl,
        total_fees=left.total_fees + right.total_fees,
        first_acquired=_earliest(left.first_acquired, right.first_acquired),
        last_txn_date=_latest(left.last_txn_date, right.last_txn_date),
    )


def _earliest(left: date | None, right: date | None) -> date | None:
    if left is None:
        return right
    return left if right is None else min(left, right)


def _latest(left: date | None, right: date | None) -> date | None:
    if left is None:
        return right
    return left if right is None else max(left, right)
