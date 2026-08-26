"""Fold a transaction ledger into net positions. Average-cost method, zero I/O.

Block 03 section 1 fixes four folding rules and this module is their transcription plus
the two Unit 44 added.
It is the first thing in `domain/` that has to answer "what do I hold", which is
the product's first question and until now had no code path at all.

## The six rules, and why each is the way it is

| kind | quantity | avg_cost | realized_pnl |
|---|---|---|---|
| `buy` | `+= q` | `(avg*q0 + px*q + fee) / (q0+q)` | unchanged |
| `sell` | `+= q` (q is negative) | **unchanged** | `+= |q|*(px - avg) - fee` |
| `split` | `*= ratio` | `/= ratio` | unchanged |
| `dividend` | **unchanged** | unchanged | `+= q*px - fee` |
| `transfer_in` | `+= q` | as `buy` | unchanged |
| `transfer_out` | `+= q` (q is negative) | **unchanged** | **unchanged** |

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

- **The transfers are those same two rules with one line taken out.** `transfer_in` is
  arithmetically a `buy`, because shares that arrive are shares that arrive and the cost
  basis the enterer supplied is the one a purchase would have carried. `transfer_out`
  differs from `sell` in exactly the last column: changing brokers is not a disposal, so
  folding it as a sale would manufacture realized P&L out of a custody change -- the same
  failure class as folding a correction as a sale. The kinds stay distinct anyway, because
  `performance._flow_of`, the Effect column and a broker statement all need to tell a
  purchase from a custody change even where this module does not.

`realized_pnl` therefore mixes realized capital gains with dividend income,
because Block 03's table puts both there and `Position` has one field. Worth
knowing when reading the number; changing it would be a design decision with a
gate in front of it, not a tidy-up.

## One refusal, and the price the two newest rules depend on

`txn.kind` allows seven values and the rules above cover six. `fee` is the one left, and
it is not waiting on a decision about cost basis the way the transfers were: a fee row
carries no direction the schema pins and it is not a position event at all.

A transaction this module cannot fold raises. It does not skip. Skipping a row that
moves shares would silently understate a holding, which is "missing treated as zero" in
the one place where it directly falsifies what the user owns -- and it would do so in a
number the model is then asked to reason about.

The transfers were refused for years because `need_px` does not require a price for them,
so a cost basis could not be invented -- and it still cannot. What changed is who supplies
it: `check_entry` demands one at the form, and both transfer rules call `_price_of`, so a
row that reached the table another way is refused rather than folded at a cost of zero.
`transfer_out` does not use the price arithmetically and calls it anyway, because
`performance._flow_of` reads `quantity * price + fee` and a priceless row there reports a
period flow of just the commission.

## Corrections, and why removal is the rule rather than a fifth rule

A correction is not a sale. Folding a reversing buy as a sell would manufacture
realized P&L out of a data-entry fix -- a plausible-looking number with no
economic event behind it -- so for a long time this module refused a reversing
row outright, on the grounds that un-applying one is order-dependent in a way
the per-kind rules are not.

`reversal_pairs` is the answer to that, and it is not a fifth rule: **the
reversing row and the row it names are both removed, and what is left is
folded.** Neither row's arithmetic is ever applied, which is why the mirrored
row's `price` and `quantity` exist only to satisfy `need_px`, `sign_in` and
`sign_out`. Order-independence comes for free -- a set of ids to drop does not
care what sequence they arrived in.

The removal is **retroactive**: the pair is absent at *every* `as_of`, not from
the correction's own date onwards. A transaction entered by mistake did not
happen, so a historical series must not show its phantom holding either. That is
implemented by pairing **before** `_in_scope` filters, and it is a decision
rather than a detail: the alternative -- a reversal that takes effect on its own
date -- would make the position between the two rows real, and it is not.

What still refuses is an **unmatched** reversal: a row naming a target that is
not in the ledger being folded. That is a different verdict from a matched one
and it keeps its own token, because folding it as an ordinary sale is exactly
the manufactured-P&L failure above.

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
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from app.domain.types import InvalidTxnError, Position, Txn

# The six kinds with a rule. `fee` is the seventh, named in `types.TXN_KINDS` and refused.
FOLDABLE_KINDS = frozenset({"buy", "sell", "split", "dividend", "transfer_in", "transfer_out"})

# What the fold does with one row, as a closed set a reader can be shown.
#
# `page-holding-detail.md` puts an **Effect** column on the transaction table -- "what the
# fold did with it" -- and flags a row with no rule inline rather than hiding it, because
# that table is the explanation for the fold-failure state elsewhere and hiding the cause
# while showing the symptom is the worst available outcome.
#
# It is a set of nine and not a boolean, because the things that can happen to one row are
# genuinely that many, and two of them **stop the fold for two different reasons**: a `fee`
# has no rule anybody has written, while an unmatched reversing row has a perfectly good rule
# that must not be applied. One says "this kind is undecided", the other says "this row
# corrects another one and I cannot find it". Collapsing them is the missing-versus-zero
# mistake applied to a refusal, which this project has now paid for on the two P&L ranges as
# well.
#
# `INCOME_ONLY` earns its own member for the hazard `_dividend` documents: a dividend row
# carries a non-zero `quantity` that is not a position delta, so an Effect column reading
# "increases the position" for it would state the exact defect the fold is written to avoid.
#
# `REVERSAL` and `REVERSED` are the two halves of one matched pair and both are needed. The
# correcting row is not the interesting one; the row that **was** corrected is, because
# without its own member a reader sees a `buy` labelled "adds to the position" that the fold
# did not add. An Effect column exists to say what happened to the row it sits on, and for
# half of every pair the answer is "nothing, it was undone".
#
# `REDUCES_UNREALIZED` is the ninth and it is the only member whose content is a
# *negative*: the position falls and no gain or loss is booked. `reduces_position` would be
# true of it and would read as a sale, and somebody reconciling a tax statement against this
# table needs to know which of the two rows that shrank their holding is the one that
# counts.
INCREASES = "increases_position"
REDUCES = "reduces_position"
RESCALES = "rescales_position"
INCOME_ONLY = "income_only"
NO_RULE = "no_rule"
REVERSAL = "reversal"
REVERSED = "reversed"
UNMATCHED_REVERSAL = "unmatched_reversal"
REDUCES_UNREALIZED = "reduces_without_realizing"
FOLD_EFFECTS = (
    INCREASES,
    REDUCES,
    RESCALES,
    INCOME_ONLY,
    NO_RULE,
    REVERSAL,
    REVERSED,
    UNMATCHED_REVERSAL,
    REDUCES_UNREALIZED,
)

# Every foldable kind's effect, and the two sets must have the same members -- pinned by
# `tests/unit/test_fold_effect.py`, because a kind present in one and absent from the other
# is not a crash. A kind in `FOLDABLE_KINDS` with no entry here reads as `NO_RULE` and is
# refused, which is the safe direction; the other way round is unreachable.
_EFFECT_BY_KIND = {
    "buy": INCREASES,
    "sell": REDUCES,
    "split": RESCALES,
    "dividend": INCOME_ONLY,
    "transfer_in": INCREASES,
    "transfer_out": REDUCES_UNREALIZED,
}


@dataclass(frozen=True, slots=True)
class Pairing:
    """Which rows a set of corrections takes out of the fold, over one ledger.

    `removed` holds **both** halves of every matched pair -- the reversing row's own
    `txn_id` and the `txn_id` it names -- because the fold drops them together. A caller
    asking "is this row still in play" therefore asks one question of one set, rather
    than asking whether it is a reversal and then whether something reverses it.

    `unmatched` holds every reversing row this function **declined to pair**, which is a
    wider set than "the target is missing" and deliberately so. Five things produce one: a
    target in another account, a target that was never written, a hand-built `Txn` whose
    target carries no `txn_id` to match, a target that is itself a correction, and a
    target that two rows both claim to correct. It is a tuple rather than part of
    `removed` because those rows are **not** removed -- they still stop the fold, and they
    need their own sentence.

    The last two are the ambiguous ones and they are the reason this collection is not
    just about absence. Both are refused at the write door and both are storable by hand,
    and in each case there is a plausible-looking net answer that is wrong: removing all
    three rows of a chain deletes a purchase that the last correction re-instated, and
    removing a target twice-claimed leaves the position short by whatever the second claim
    said. A wrong number with a `frozenset` behind it is worse than a refusal, so this
    refuses.
    """

    removed: frozenset[int]
    unmatched: tuple[int, ...]


def reversal_pairs(txns: Sequence[Txn]) -> Pairing:
    """Pair every correction in this ledger with the row it corrects.

    One pass to collect the ids present, one to resolve each reversal, and the result is
    a set of ids. **Order-independent by construction**, which is the whole reason
    corrections are handled by removal rather than by a fifth folding rule: the module
    docstring's old objection -- that un-applying a reversal is order-dependent in a way
    the per-kind rules are not -- was an objection to un-applying, not to removing.

    A row with no `txn_id` can never be a target. That is the conservative direction: an
    unidentified row stays in the fold rather than being dropped by a reversal that named
    some other row, and the reversal that named it comes back as `unmatched`.

    Chains are **not** walked, and the pointer that would have to be followed is refused
    instead. `services/ledger.reverse_transaction` will not correct a correction, so a
    chain can only be hand-written; walking one would be the graph traversal over a
    self-referencing FK with no cycle guard that removal was chosen to avoid, and *not*
    walking one while still pairing the outer row would delete the purchase the last
    correction put back. Refusing is the only one of the three that cannot be quietly
    wrong.

    A target claimed by two corrections is refused for the same reason and has a
    structural guard as well -- migration 027's partial unique index -- so reaching it
    means a row written before that index existed or written around it.
    """
    by_id = {txn.txn_id: txn for txn in txns if txn.txn_id is not None}
    claims: dict[int, int] = {}
    for txn in txns:
        if txn.reverses_txn_id is not None:
            claims[txn.reverses_txn_id] = claims.get(txn.reverses_txn_id, 0) + 1

    removed: set[int] = set()
    unmatched: list[int] = []

    for txn in txns:
        target_id = txn.reverses_txn_id
        if target_id is None:
            continue
        target = by_id.get(target_id)
        pairable = (
            target is not None
            and target.reverses_txn_id is None
            and claims[target_id] == 1
        )
        if pairable:
            removed.add(target_id)
            if txn.txn_id is not None:
                removed.add(txn.txn_id)
        elif txn.txn_id is not None:
            unmatched.append(txn.txn_id)
        # A reversing row with no id of its own cannot be named in either collection.
        # `fold_effect` still reports it as an unmatched reversal, because `_is_removed`
        # answers False for an unidentified row, so the fold refuses it anyway.

    return Pairing(removed=frozenset(removed), unmatched=tuple(sorted(unmatched)))


def fold_effect(txn: Txn, *, pairing: Pairing) -> str:
    """Which member of `FOLD_EFFECTS` describes what the fold does with this row.

    **The correction tests come first, and the order is the whole correctness of this
    function.** A reversing row carries an ordinary kind -- undoing a purchase is itself a
    `sell`, because `sign_out` leaves no other way to write it -- so asking about the kind
    first would report `reduces_position` for a row the fold never applies, and the
    transaction table would then contradict the page above it.

    **`pairing` is a required argument and cannot be defaulted.** Under pair removal a
    single row does not carry the answer: the same `buy` is `increases_position` in a
    ledger nothing corrects and `reversed` in one where a later row names it. A signature
    that let a caller omit the ledger would let it get the safe-looking wrong answer.

    This is still the one producer. `_refuse_unfoldable` reads it rather than repeating
    the tests, so a wire field saying a row is foldable and a fold that raises on it
    cannot disagree -- the shape ARCHITECTURE's cross-block table tracks four times, and
    cheaper to route through one function than to add a fifth row.
    """
    if txn.reverses_txn_id is not None:
        return REVERSAL if _is_removed(txn, pairing) else UNMATCHED_REVERSAL
    if _is_removed(txn, pairing):
        return REVERSED
    return _EFFECT_BY_KIND.get(txn.kind, NO_RULE)


def _is_removed(txn: Txn, pairing: Pairing) -> bool:
    return txn.txn_id is not None and txn.txn_id in pairing.removed


def stops_the_fold(effect: str) -> bool:
    """Whether a row with this effect makes `fold_positions` raise.

    Derived rather than stored beside the effect, so the two cannot disagree, and named
    after `page-holding-detail.md`'s own wording for the column it fills.

    Two members, and `REDUCES_UNREALIZED` is deliberately not a third: it is a
    *successful* fold whose content happens to be that one column did not move. An effect
    meaning "this worked" on the stopping side would take the whole portfolio down over a
    custody change.

    `REVERSAL` answers **false** now and used to answer true. That flip is the whole of
    this change as a reader of the page experiences it: a matched correction no longer
    takes the portfolio down, and `UNMATCHED_REVERSAL` is what carries the refusal
    `REVERSAL` used to. A change that moved the flip without splitting the token would
    have folded an unmatched reversal as an ordinary sale, which is the manufactured-P&L
    failure the refusal was written for.
    """
    if effect not in FOLD_EFFECTS:  # pragma: no cover - a programming error
        raise ValueError(f"unknown fold effect {effect!r}; expected one of {FOLD_EFFECTS}")
    return effect in (NO_RULE, UNMATCHED_REVERSAL)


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
# The column's CHECK allows seven; this module folds six and **raises** on the last. A
# `fee` written through a form would therefore put every page that folds this ledger into
# its whole-page refusal state -- one write breaking the product's main view, with the row
# itself perfectly legal. `fixtures/portfolio/demo_txns.jsonl` records the same hazard
# under `no_fee_rows`.
#
# So the form's vocabulary is `FOLDABLE_KINDS` and not the CHECK, and the two must not be
# merged: the CHECK says what may be stored, this says what may be entered, and the gap
# between them is now exactly the one kind nobody has decided the meaning of.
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

    Three kinds need a price `need_px` does not require -- the schema asks for one only
    on `buy` and `sell` -- and they get it by **falling through** to the same line rather
    than by a branch each, because the rule is one rule: a price this module reads and
    cannot get would be folded as zero, and zero is a claim. Only the claims differ.
    `_dividend` reads `quantity * price` as the cash received, so a priceless dividend
    folds as **zero income**; a `transfer_in` with no price folds at an average cost of
    **zero**, which reports the entire position as profit the moment it is valued; and a
    priceless `transfer_out` becomes a period flow of just the commission in
    `performance._flow_of`.

    For the two transfers the price also *means* two different things, which is a form's
    problem rather than this function's: on the way in it is the cost basis carried over
    from the other broker, and on the way out it is what the shares were worth as they
    left. `frontend/lib/txn-form.priceLabelKey` is where that distinction is drawn.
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
    with no rule: a quantity signed by guesswork is worse than a refusal. `fee` is the only
    kind left outside, and it is the one whose direction the schema genuinely does not pin
    -- there is no `sign_fee` CHECK, because a fee has no side.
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
    # Both kinds `sign_out` covers, read off the same CHECK that enforces it. A single
    # `== "sell"` here would have had the database refuse every transfer out -- the good
    # failure, but arriving as a constraint violation rather than as anything a reader
    # could act on.
    return -magnitude if kind in ("sell", "transfer_out") else magnitude


# Which rows a person may correct, and it is `FOLDABLE_KINDS` for the reason
# `ENTERABLE_KINDS` is: only the kinds a form can write are the kinds a form can undo.
#
# It is an **alias**, so widening `FOLDABLE_KINDS` widens this in the same statement -- a
# hazard as much as a convenience. `mirror_of` therefore keys its guard off `_MIRROR_KIND`
# rather than off this name: a kind that became reversible with no mirror entry would pass
# a guard written over this set and raise `KeyError` one line later, which is a 500 on a
# route where every other branch is a 200 with a token.
REVERSIBLE_KINDS = FOLDABLE_KINDS

# Why one correction cannot be written, as a closed set, in the same shape and for the
# same reasons as `ENTRY_REFUSALS`: a bilingual page needs a token, and a caller needs to
# switch on them exhaustively.
#
# These three are the ones `domain/` can answer. `services/ledger.REVERSE_OUTCOMES`
# splices them in beside the ones that need a database, so a rule added here cannot arrive
# there as an outcome nothing has a sentence for.
REVERSES_A_REVERSAL = "reverses_a_reversal"
UNSUPPORTED_TARGET_KIND = "unsupported_target_kind"
OVERSELLS_POSITION = "oversells_position"
REVERSAL_REFUSALS = (
    REVERSES_A_REVERSAL,
    UNSUPPORTED_TARGET_KIND,
    OVERSELLS_POSITION,
)

# The mirrored row's kind, per reversible kind.
#
# `buy` -> `sell` and not `buy` with a negative quantity, and the schema is what forces
# it: `sign_in` requires `quantity > 0` for a `buy`, so undoing a purchase cannot be
# written as a purchase of minus one share. `tests/contract/test_holding.py` asserts this
# shape against real DDL.
#
# `dividend` and `split` mirror onto themselves because neither carries a sign CHECK.
#
# The transfers mirror onto **each other**, for the reason `buy` and `sell` do, and it is
# the one entry where the mirrored row's kind is arguably a lie about what happened: undoing
# a transfer in did not move any shares back out. It is the only spelling `sign_out` admits,
# and the fold reads neither row of a matched pair, so the arithmetic is safe and the
# *label* is what the Effect column is there to correct.
_MIRROR_KIND = {
    "buy": "sell",
    "sell": "buy",
    "dividend": "dividend",
    "split": "split",
    "transfer_in": "transfer_out",
    "transfer_out": "transfer_in",
}


@dataclass(frozen=True, slots=True)
class MirrorRow:
    """The fields of the row that undoes another one.

    ## None of this arithmetic is ever applied

    `reversal_pairs` removes both halves of the pair, so the fold reads neither this
    row's quantity nor its price. They exist to satisfy `sign_in`, `sign_out` and
    `need_px`, and to make the ledger table read honestly -- a reader looking at a
    correction should see what was undone, in the columns it was entered in.

    That is worth stating because it is the thing a later change would get wrong: a
    "tidy-up" that gave the mirrored row a zero fee, or the same sign as its target,
    would pass every test in this module and would be visible only on the page.

    ## Every column is negated, including the fee

    A mirror negates. `quantity` flips, and so does `fee` -- a correction that left the
    commission positive would show the same cost twice in a column a reader can add up.
    `price` and `split_ratio` are carried across unchanged: they are rates rather than
    amounts, and a reciprocal ratio would introduce rounding into `numeric(12,8)` for a
    figure nothing computes with.
    """

    kind: str
    quantity: Decimal
    price: Decimal | None
    fee: Decimal
    split_ratio: Decimal | None


def mirror_of(target: Txn) -> MirrorRow:
    """The row that undoes `target`, derived from it and never submitted.

    Raises outside `REVERSIBLE_KINDS`, the same attitude `signed_quantity` takes: a
    correction whose kind was guessed at is worse than a refusal. Callers on the write
    path ask first and return `UNSUPPORTED_TARGET_KIND`; reaching the raise means a
    programming error rather than a form somebody filled in.

    Note what this does **not** call: `check_entry` and `signed_quantity` are both about
    a form, and a mirror is not one. The quantity here is already signed, because the
    sign it needs is the opposite of one that is already on a stored row rather than one
    a person left off.
    """
    # Keyed off the mapping and not off `REVERSIBLE_KINDS`, which is an alias of
    # `FOLDABLE_KINDS`: widening the fold makes a kind reversible in the same statement, so
    # a guard reading that name would pass and the lookup below would raise `KeyError`
    # instead of this sentence. Asking the table that has to answer cannot drift from it.
    if target.kind not in _MIRROR_KIND:
        raise UnfoldableTxnError(
            f"no mirror for txn kind {target.kind!r}; reversible kinds are "
            f"{sorted(_MIRROR_KIND)}"
        )
    return MirrorRow(
        kind=_MIRROR_KIND[target.kind],
        quantity=-target.quantity,
        price=target.price,
        fee=-target.fee,
        split_ratio=target.split_ratio,
    )


# Which kinds move a share count, for the solvency scan below and for nothing else.
#
# Deliberately **not** `FOLDABLE_KINDS`, and the reason inverted when the transfers gained
# rules. It used to be that this scan had to answer over a ledger the fold would refuse.
# It is now the other direction: `split` and `dividend` are foldable and belong nowhere
# here, because a dividend's `quantity` is the share count a payment was made on rather
# than a delta, and a split scales rather than adds. A set derived from the fold would read
# both as movements, and this scan's entire output is a share count.
_QUANTITY_KINDS = frozenset({"buy", "sell", "transfer_in", "transfer_out"})


def _quantity_troughs(txns: Iterable[Txn]) -> dict[int, Decimal]:
    """The lowest share count each instrument passes through, in recorded order.

    A share count only, not a fold: no cost basis, no realized result, no refusals. The
    lowest point rather than the final one, because a ledger can end square having been
    short in the middle -- buy, sell, buy again -- and it is the middle that would be
    reported against an average cost of zero.
    """
    running: dict[int, Decimal] = {}
    trough: dict[int, Decimal] = {}

    for txn in sorted(txns, key=lambda t: (t.trade_date, t.txn_id or 0)):
        quantity = running.get(txn.instrument_id, Decimal(0))
        if txn.kind in _QUANTITY_KINDS:
            quantity += txn.quantity
        elif txn.kind == "split" and txn.split_ratio is not None and txn.split_ratio > 0:
            quantity *= txn.split_ratio
        running[txn.instrument_id] = quantity
        previous = trough.get(txn.instrument_id)
        trough[txn.instrument_id] = quantity if previous is None else min(previous, quantity)

    return trough


def oversold_after_removal(txns: Sequence[Txn], candidates: frozenset[int]) -> tuple[int, ...]:
    """Instrument ids that removing `candidates` would drive short, and were not short before.

    The refusal the write path needs. Removing a purchase whose shares a later sale
    consumed leaves the sale folding against an `avg_cost` of zero, which reports the
    entire proceeds as profit -- a large, plausible, silently wrong number. Catching it at
    the write door is the difference between a sentence and a corrupted figure.

    Three properties, and all three are load-bearing:

    - **The trough, not the final quantity.** `_quantity_troughs` says why.
    - **A difference, not a test.** An instrument already short before the removal stays
      allowed. Nothing in this module refuses a sale larger than the holding today, and
      turning a correction into the first place that does would refuse a fix over a
      pre-existing state the fix did not cause.
    - **The corrections already in the ledger are applied to both sides.** This is the
      one that was wrong first, and only a live check found it: a ledger holding a buy, a
      sell, and a correction of that sell was refusing the buy's own correction, because
      the baseline scan still counted the sale that had already been undone. The question
      is what the *fold* would do afterwards, and the fold removes every matched pair --
      so this has to as well, on both scans, or the answer is about a ledger nobody has.

    `candidates` is the row a caller is proposing to correct, as a set, and the pair it
    would form is covered by construction: the correcting row does not exist yet, and
    once it does `reversal_pairs` removes it along with its target.

    Per instrument rather than per account, so an unrelated short elsewhere in the same
    account cannot veto the correction.
    """
    already = reversal_pairs(txns).removed
    before = _quantity_troughs(txn for txn in txns if txn.txn_id not in already)
    after = _quantity_troughs(
        txn for txn in txns if txn.txn_id not in already and txn.txn_id not in candidates
    )
    return tuple(
        sorted(
            instrument_id
            for instrument_id, trough in after.items()
            if trough < 0 <= before.get(instrument_id, Decimal(0))
        )
    )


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

    ## Corrections are removed before `as_of` is applied, and the order is the semantics

    `reversal_pairs` runs over the **whole** sequence, not over the part `as_of` keeps.
    That is what makes the removal retroactive: a purchase entered by mistake is absent
    from every historical date, not only from the day the correction was typed. Pairing
    after the scope filter would leave the phantom holding standing on every day between
    the two rows, and `series.positions_on` calls this once per day -- so the mistake
    would be invisible at the endpoints and wrong in the middle.
    """
    pairing = reversal_pairs(txns)
    running: dict[int, _Running] = {}

    for txn in _in_scope(_uncorrected(txns, pairing), as_of):
        _refuse_unfoldable(txn, pairing)
        state = running.setdefault(txn.instrument_id, _Running())
        _apply(state, txn)
        state.last_txn_date = txn.trade_date

    return {instrument_id: state.frozen(instrument_id) for instrument_id, state in running.items()}


def _uncorrected(txns: Iterable[Txn], pairing: Pairing) -> Iterable[Txn]:
    """Drop both halves of every matched pair. Neither row's arithmetic is applied."""
    return (txn for txn in txns if not _is_removed(txn, pairing))


def _in_scope(txns: Iterable[Txn], as_of: date) -> Iterable[Txn]:
    return (txn for txn in txns if txn.trade_date <= as_of)


def _refuse_unfoldable(txn: Txn, pairing: Pairing) -> None:
    """Raise unless the row has a rule, reading `fold_effect` for the verdict.

    Routed through that function rather than repeating its tests, so the effect a reader
    is shown on `/holdings/[symbol]` and the refusal the fold makes are one decision. The
    two sentences stay separate because the two causes are.

    A **matched** reversal never reaches here: `_uncorrected` has already dropped it, and
    so has the row it corrects. This is the backstop for the two that survive -- a kind
    nobody has written a rule for, and a correction whose target is not in this ledger.
    """
    effect = fold_effect(txn, pairing=pairing)
    if effect == UNMATCHED_REVERSAL:
        raise UnfoldableTxnError(
            f"txn for instrument {txn.instrument_id} on {txn.trade_date} reverses row "
            f"{txn.reverses_txn_id}, which is not in this ledger, so there is nothing to "
            f"remove it against. Folding it as an ordinary {txn.kind} would report "
            "realized P&L for a correction"
        )
    if effect == NO_RULE:
        raise UnfoldableTxnError(
            f"no folding rule for kind {txn.kind!r} (instrument {txn.instrument_id}, "
            f"{txn.trade_date}). Block 03 defines {sorted(FOLDABLE_KINDS)} and is silent on "
            "the rest; skipping this row would understate the position instead of saying so"
        )


def _apply(state: _Running, txn: Txn) -> None:
    """Route one row to its rule. Every kind is named, and the fallthrough raises.

    The last branch used to be `_dividend`, which made this the quietest hazard in the
    module: widening `FOLDABLE_KINDS` without adding a branch here folded the new kind as
    **income** -- `realized_pnl` moving, the position not, and no exception anywhere.
    Measured while building this unit rather than reasoned about: a ten-share ledger with
    one `transfer_in` reported 1198 of realized P&L and a quantity of ten.

    `_refuse_unfoldable` answers first, so the raise below is unreachable through
    `fold_positions`. It is here so the *next* kind arrives as a crash instead of as a
    figure somebody believes.
    """
    if txn.kind in ("buy", "transfer_in"):
        # One rule for two kinds, and not a shortcut. Shares that arrive are shares that
        # arrive, and the cost basis the enterer supplied is the one a purchase would have
        # carried -- `_buy` calls `_price_of`, so a priceless transfer in is refused here
        # too. What keeps the kinds distinct is everything outside this module:
        # `performance._flow_of`, the Effect column, and a broker statement.
        _buy(state, txn)
    elif txn.kind == "sell":
        _sell(state, txn)
    elif txn.kind == "transfer_out":
        _transfer_out(state, txn)
    elif txn.kind == "split":
        _split(state, txn)
    elif txn.kind == "dividend":
        _dividend(state, txn)
    else:  # pragma: no cover - `_refuse_unfoldable` answers first
        raise UnfoldableTxnError(
            f"kind {txn.kind!r} is in FOLDABLE_KINDS and has no branch here (instrument "
            f"{txn.instrument_id}, {txn.trade_date}). Folding it as anything else would be "
            "a wrong number rather than a refusal"
        )


def _price_of(txn: Txn) -> Decimal:
    """The price a rule needs, or a refusal naming the row.

    `need_px` guarantees this for `buy` and `sell` only, so three of the six kinds can
    reach the raise on real data: a `dividend` with no per-share amount, and either
    transfer written by something that is not the form. `check_entry` refuses all three at
    the write door, and this is the backstop for rows that never went through one -- a seed
    file, a migration, a hand-written insert.

    Zero would be a claim in each case, and a different claim each time: no income, a cost
    basis of nothing, or a period flow of just the commission.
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
        # For a `transfer_in` this means "first in *this* ledger", which is a decision and
        # not a consequence of sharing the branch. The shares were really acquired at the
        # other broker on a date nothing here holds; stamping the transfer date is the
        # honest reading of the only data there is, and leaving `None` would show a holding
        # somebody demonstrably owns as never acquired.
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


def _transfer_out(state: _Running, txn: Txn) -> None:
    """`_sell` with the realized line taken out, and that line is the whole difference.

    Shares leaving for another broker have not been disposed of, so nothing is booked.
    Folding this as a sale would report a gain or a loss for a custody change -- a
    plausible-looking number with no economic event behind it, which is the failure pair
    removal exists to avoid one table over.

    `avg_cost` is untouched for `_sell`'s reason and cleared at zero for `_sell`'s reason,
    so a position emptied by transfer reads exactly like one emptied by sale apart from the
    realized figure -- which is the one place the two genuinely differ.
    """
    # Called for its refusal, not for its value. `need_px` does not cover the transfers,
    # and `performance._flow_of` reads `quantity * price + fee` -- so a priceless row this
    # rule accepted would report a period flow of just the commission, one seam
    # downstream, in a figure nothing else checks.
    _price_of(txn)

    state.quantity += txn.quantity
    state.total_fees += txn.fee
    # realized_pnl is deliberately not touched. See the docstring; it is the assertion the
    # unit that added this rule was written around.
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
