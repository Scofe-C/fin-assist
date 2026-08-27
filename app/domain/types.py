"""The value types `domain/` computes over, owned by `domain/`.

`Instrument` lives in `app/store/instruments.py` and `Quote` in
`app/services/market.py`, and `app.domain` may import neither: two import-linter
contracts in `pyproject.toml` forbid it. So the innermost layer defines what it needs
and `services/portfolio.py` converts at the boundary, one function each way -- which
is also why `fold_positions` can be tested with a list of literals and no fixtures.

Column meanings are not repeated here; these mirror
`migrations/versions/002_ledger.py` and carry the same units. The exception is `Txn`
for a `dividend`, where the columns are reused for something the schema does not
spell out, documented in `ledger.py` and guarded by a test.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

# Every value `txn.kind`'s CHECK allows (002_ledger.py). Mirrored so a kind the
# database would reject never reaches the fold, and a kind the database gains without
# this list gaining it is caught here rather than silently skipped.
TXN_KINDS = frozenset(
    {"buy", "sell", "dividend", "split", "fee", "transfer_in", "transfer_out"}
)

# Every value `account.kind`'s CHECK allows (020_account.py), mirrored for the reason
# `TXN_KINDS` is. Unlike it there is no narrower enterable subset: an account kind is a
# label on a scope and changes nothing about how anything is computed.
ACCOUNT_KINDS = frozenset({"brokerage", "retirement", "exchange", "manual"})

# Where a price came from, in descending immediacy. `live` is a tick out of Redis;
# `last_bar` is the close of the most recent `minute_bar`, which the display path
# degrades to when the Redis key ages out; `daily_close` is the last settled daily bar.
#
# `daily_close` is the one that changes how a price must be judged -- a tick's age in
# seconds is the right question and a session close's is not. See
# `domain/staleness.freshness`.
LIVE = "live"
LAST_BAR = "last_bar"
DAILY_CLOSE = "daily_close"
PRICE_SOURCES = frozenset({LIVE, LAST_BAR, DAILY_CLOSE})

# Which *writers* got their data from an actual market. Deliberately not merged into
# the tier above: that says how immediate a price is, this says where it came from.
#
# An allowlist rather than a denylist of synthetic writers, because a denylist fails in
# the direction that hides the defect -- a new test writer or a typo in a provider's
# name would be absent from it and read as real. It also removes the need to enumerate
# synthetic names, which is impossible: `ReplayTickSource` takes the `src` a fixture
# file claims, so a recording captured from Finnhub replays carrying `finnhub_ws`.
# See `dependencies.md`, "Where a price came from".
#
# Every value here is a provider's `name` or the `src` a poller writes. Adding a
# provider means adding it here.
MARKET_SOURCES = frozenset({"finnhub_ws", "binance", "binance_rest", "frankfurter", "alpaca"})


def is_simulated(provider: str | None) -> bool:
    """Whether this price did not come from a market we recognise.

    `None` answers **True**: not knowing where a price came from is not evidence that
    it came from an exchange.
    """
    return provider not in MARKET_SOURCES

# `daily_bar.adjust_kind`'s CHECK (003_timeseries.py), and part of that table's primary
# key. `raw` is the observed OHLC and is what valuation marks against; `back` is the
# series re-adjusted for corporate actions and is what returns, technical indicators
# and GARCH read. Every reader names one.
RAW = "raw"
BACK = "back"
ADJUST_KINDS = frozenset({RAW, BACK})


class InvalidTxnError(ValueError):
    """A transaction the database's own constraints would have refused.

    Distinct from `ledger.UnfoldableTxnError`: this one says the data is malformed or
    this code has drifted from the schema, that one says the kind is legitimate and has
    no folding rule yet. They send a reader to different files.
    """


@dataclass(frozen=True, slots=True)
class Txn:
    """One ledger entry, exactly as `txn` records it.

    `quantity` is **signed** -- positive for `buy`/`transfer_in`, negative for
    `sell`/`transfer_out`, enforced by the `sign_in` and `sign_out` CHECKs -- so
    anything folding these adds `quantity` and never branches on the kind to decide a
    direction. `price` and `split_ratio` are optional because `need_px` requires a
    price only for `buy`/`sell` and `need_ratio` a ratio only for `split`.

    `txn_id` is this row's own key and `reverses_txn_id` the row it corrects; undoing a
    correction means finding that row, which is why `is_reversal` is a property over
    the id rather than a field of its own. Both are optional because a caller building
    one by hand has no ids, and a `Txn` with no `txn_id` can never be the target of a
    pairing -- the conservative direction, since it stays in the fold rather than being
    removed by a reversal that named some other row. See `dependencies.md`, "A
    transaction somebody corrected".
    """

    instrument_id: int
    kind: str
    trade_date: date
    quantity: Decimal
    price: Decimal | None
    fee: Decimal
    currency: str
    split_ratio: Decimal | None = None
    txn_id: int | None = None
    reverses_txn_id: int | None = None

    @property
    def is_reversal(self) -> bool:
        """Whether this row corrects another one, whatever the fold then does about it."""
        return self.reverses_txn_id is not None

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

    Deliberately not the whole of `store.Instrument`: `asset_class`, `name`,
    `is_active` and `board` are real columns that change no number, so carrying them
    would put renderer-only fields into the pure layer.
    """

    instrument_id: int
    symbol: str
    exchange: str
    currency: str


@dataclass(frozen=True, slots=True)
class PricePoint:
    """A price, when it was true, which tier it came from, and who wrote it.

    `source` is the tier, one of `PRICE_SOURCES`; `provider` is the writer -- the `src`
    on the Redis hash, the `minute_bar` row or the `daily_bar` row. Two facts,
    deliberately two fields, because a replayed fixture and a real exchange tick
    otherwise arrive identically. See `dependencies.md`, "Where a price came from".

    `provider` is optional because a caller building a point by hand may not have one,
    and `is_simulated(None)` is True, so the absence is the unsafe case rather than
    waved through.
    """

    price: Decimal
    as_of: datetime
    source: str
    provider: str | None = None

    def __post_init__(self) -> None:
        if self.as_of.tzinfo is None:
            raise InvalidTxnError(f"price as_of must be tz-aware: {self.as_of!r}")
        if self.source not in PRICE_SOURCES:
            raise InvalidTxnError(
                f"unknown price source {self.source!r}; expected one of {sorted(PRICE_SOURCES)}"
            )

    @property
    def simulated(self) -> bool:
        return is_simulated(self.provider)


@dataclass(frozen=True, slots=True)
class Account:
    """One account a transaction can belong to.

    `base_currency` is what the account is *denominated* in and is not the currency the
    portfolio is reported in, which is the user's. Two columns in the schema on purpose,
    and two here.
    """

    account_id: int
    name: str
    kind: str
    base_currency: str


@dataclass(frozen=True, slots=True)
class Position:
    """A net holding folded out of the ledger. Block 03's shape, unchanged.

    `quantity` may be zero and such a position is **kept**: the ledger still has a
    realized result and a first-acquired date to report. `avg_cost` is zeroed at zero
    quantity because an average cost of nothing is not a number, while `realized_pnl`
    survives -- an asymmetry `ledger.py` asserts as a property invariant.

    `avg_cost` is in the *instrument's* currency, not the user's base currency.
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

        Derived rather than stored so it cannot disagree with its two inputs.
        """
        return self.quantity * self.avg_cost
