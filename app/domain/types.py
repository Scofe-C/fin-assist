"""The value types `domain/` computes over, owned by `domain/`.

Block 03 sketched `fold_positions` and `value_positions` taking `Instrument` and
`Quote` directly. Those names now exist -- `Instrument` in `app/store/instruments.py`
and `Quote` in `app/services/market.py` -- and `app.domain` may import neither:
two import-linter contracts in `pyproject.toml` forbid `app.domain` from reaching
`app.store` or `app.services`, and `lint-imports` is a gate. The design predates
both types, so the resolution is not a workaround: the innermost layer defines
what it needs and the outer layers convert at the boundary.

That conversion is `services/portfolio.py`'s job and it is one function each way.
The gain is that `domain/` never learns what a database row or a Redis hash looks
like, which is the property the whole layering exists to have -- and the same
reason `fold_positions` can be tested with a list of literals and no fixtures.

## Column meanings are not repeated here, with one exception worth stating

These mirror `migrations/versions/002_ledger.py` and carry the same units. The
exception is `Txn` for a `dividend`, where the columns are reused for something
the schema does not spell out; `ledger.py` documents that and a test guards it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

# Every value `txn.kind`'s CHECK constraint allows (002_ledger.py). Mirrored so a
# kind the database would reject never reaches the fold, and so a kind the
# database gains without this list gaining it is caught here rather than becoming
# a silently skipped transaction.
TXN_KINDS = frozenset(
    {"buy", "sell", "dividend", "split", "fee", "transfer_in", "transfer_out"}
)

# Where a price came from, in descending immediacy. `live` is a tick out of
# Redis; `last_bar` is the close of the most recent `minute_bar`, which the
# display path degrades to when the Redis key ages out; `daily_close` is the last
# settled daily bar, which is what an instrument with no live feed prices from.
#
# The distinction is not cosmetic, and `daily_close` is the one that changes how a
# price must be judged: a tick's age in seconds is the right question and a
# session close's is not. See domain/staleness.freshness.
LIVE = "live"
LAST_BAR = "last_bar"
DAILY_CLOSE = "daily_close"
PRICE_SOURCES = frozenset({LIVE, LAST_BAR, DAILY_CLOSE})

# `daily_bar.adjust_kind`'s CHECK (003_timeseries.py), and part of that table's
# primary key. `raw` is the observed OHLC and is what valuation marks against;
# `back` is the whole series re-adjusted for corporate actions and is what
# returns, technical indicators and GARCH read. Every reader names one.
RAW = "raw"
BACK = "back"
ADJUST_KINDS = frozenset({RAW, BACK})


class InvalidTxnError(ValueError):
    """A transaction that the database's own constraints would have refused.

    Distinct from `ledger.UnfoldableTxnError`, and the distinction matters when
    one of them fires: this one says the data is malformed or this code has
    drifted from the schema, while that one says the kind is legitimate and has
    no folding rule yet. They send a reader to different files.
    """


@dataclass(frozen=True, slots=True)
class Txn:
    """One ledger entry, exactly as `txn` records it.

    `quantity` is **signed** -- positive for `buy`/`transfer_in`, negative for
    `sell`/`transfer_out` -- which is the schema's choice (the `sign_in` and
    `sign_out` CHECKs enforce it) rather than a side column. Anything folding
    these must add `quantity`, never branch on the kind to decide a direction.

    `price` and `split_ratio` are optional because the schema makes them so:
    `need_px` requires a price only for `buy`/`sell`, and `need_ratio` requires a
    ratio only for `split`.

    `is_reversal` is `reverses_txn_id IS NOT NULL` reduced to what a pure
    function can use. The id itself is provenance for a human reading the table;
    what a fold needs to know is only that this row corrects another one, and
    `ledger.py` explains at length why that means it refuses to fold it.
    """

    instrument_id: int
    kind: str
    trade_date: date
    quantity: Decimal
    price: Decimal | None
    fee: Decimal
    currency: str
    split_ratio: Decimal | None = None
    is_reversal: bool = False

    def __post_init__(self) -> None:
        if self.kind not in TXN_KINDS:
            raise InvalidTxnError(
                f"unknown txn kind {self.kind!r}; the database CHECK allows "
                f"{sorted(TXN_KINDS)}. Either the data is wrong or this module has "
                f"drifted from migration 002"
            )
        if len(self.currency) != 3 or not self.currency.isupper():
            raise InvalidTxnError(
                f"currency must be a three-letter uppercase code: {self.currency!r}"
            )


@dataclass(frozen=True, slots=True)
class InstrumentRef:
    """The four things valuation needs to know about an instrument.

    Deliberately not the whole of `store.Instrument`. `asset_class`, `name`,
    `is_active` and `board` are all real columns and none of them changes a
    number, so carrying them in would put fields into the pure layer that only
    a renderer reads.
    """

    instrument_id: int
    symbol: str
    exchange: str
    currency: str


@dataclass(frozen=True, slots=True)
class PricePoint:
    """A price, when it was true, and where it came from."""

    price: Decimal
    as_of: datetime
    source: str

    def __post_init__(self) -> None:
        if self.as_of.tzinfo is None:
            raise InvalidTxnError(f"price as_of must be tz-aware: {self.as_of!r}")
        if self.source not in PRICE_SOURCES:
            raise InvalidTxnError(
                f"unknown price source {self.source!r}; expected one of {sorted(PRICE_SOURCES)}"
            )


@dataclass(frozen=True, slots=True)
class Account:
    """One account a transaction can belong to.

    Here rather than in `store/` for the reason `InstrumentRef` is: `domain` may not
    import `app.store`, import-linter enforces it, and a pure function that groups a
    fold by account needs a name for the thing it is grouping by.

    `base_currency` is what the account is *denominated* in and is not the currency the
    portfolio is reported in -- that is the user's. The two are separate columns in the
    schema on purpose and this type keeps them separate too.
    """

    account_id: int
    name: str
    kind: str
    base_currency: str


@dataclass(frozen=True, slots=True)
class Position:
    """A net holding folded out of the ledger. Block 03's shape, unchanged.

    `quantity` may be zero and such a position is **kept**, not dropped: the
    ledger still has a realized result to report and a first-acquired date that
    a closed position does not stop having. `avg_cost` is zeroed when the
    quantity reaches zero because an average cost of nothing is not a number,
    while `realized_pnl` survives -- that asymmetry is one of Block 03's three
    property invariants and `ledger.py` asserts it.

    `avg_cost` is in the *instrument's* currency, not the user's base currency.
    Converting is valuation's job and needs a rate with a date on it.
    """

    instrument_id: int
    quantity: Decimal
    avg_cost: Decimal
    realized_pnl: Decimal
    total_fees: Decimal
    first_acquired: date | None
    last_txn_date: date | None

    @property
    def cost_basis(self) -> Decimal:
        """What the remaining quantity cost, in the instrument's currency.

        A derived property rather than a stored field so it cannot disagree with
        its two inputs.
        """
        return self.quantity * self.avg_cost
