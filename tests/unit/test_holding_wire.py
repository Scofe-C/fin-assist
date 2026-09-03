"""`HoldingOut` and `TxnListOut` must declare exactly what their serializers produce.

Same argument as `test_portfolio_wire.py` and `test_chat_wire.py`: FastAPI validates a
response against the declared type and **silently drops** keys the type does not name, so an
undeclared field stops arriving while the endpoint keeps answering 200. Both of these nest,
so both are walked to the bottom -- `HoldingOut` carries a whole `PositionRowOut`, which is
nineteen further keys, and a top-level check would have guarded eleven of thirty.

What this file adds beyond key sets is the pair of claims the two endpoints are built on:
that a refusal is a shape and not an error, and that the detail row is the **same object**
the list row is -- since if it ever stops being, the frontend's five display renderings are
reading a shape they were not written for.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import get_type_hints

import pytest

from app.domain import ledger as domain_ledger
from app.services.market import DataQuality, DataQualityOut
from app.services.portfolio import (
    SCOPE_UNAVAILABLE_KINDS,
    UNAVAILABLE_KINDS,
    HoldingOut,
    HoldingResult,
    PositionRowOut,
    TxnListOut,
    TxnListResult,
    TxnRowOut,
    _as_txn,
    _scope_refusal,
    _txn_row,
)
from app.store.ledger import LedgerEntry


def refused_holding(kind: str) -> HoldingOut:
    return HoldingResult(
        symbol="AAPL" if kind == "not_held_in_scope" else None,
        name="Apple Inc." if kind == "not_held_in_scope" else None,
        exchange="XNAS" if kind == "not_held_in_scope" else None,
        asset_class="equity" if kind == "not_held_in_scope" else None,
        # True where there is an instrument, null where there is not. `unknown_symbol`
        # has no row to be switched off, and False there would be a claim about one.
        instrument_active=True if kind == "not_held_in_scope" else None,
        available=False,
        unavailable_kind=kind,
        unavailable_reason="because",
        as_of=None,
        base_currency="USD",
        data_quality=DataQuality(requested=1, answered=0),
        position=None,
    ).as_json()


def entry(kind: str, **over) -> LedgerEntry:
    fields = {
        "txn_id": 7,
        "account_id": 2,
        "instrument_id": 1,
        "kind": kind,
        "trade_date": date(2026, 7, 1),
        "quantity": Decimal("10"),
        "price": Decimal("100"),
        "fee": Decimal("1.25"),
        "currency": "USD",
        "split_ratio": None,
        "reverses_txn_id": None,
    }
    fields.update(over)
    return LedgerEntry(**fields)


def wire(target: LedgerEntry, *, ledger: list[LedgerEntry] | None = None) -> TxnRowOut:
    """`_txn_row` over a ledger, defaulting to the one that holds only this row.

    The pairing is an argument because the effect is not a property of the row: the same
    `buy` serializes as `increases_position` where nothing corrects it and `reversed`
    where a later row names it. A helper that computed the pairing from the single row
    would make every assertion below about a ledger with no corrections in it, which is
    the half of the behaviour that already worked.
    """
    entries = [target] if ledger is None else ledger
    rows = [_as_txn(item) for item in entries]
    pairing = domain_ledger.reversal_pairs(rows)
    index = entries.index(target)
    return _txn_row(target, rows[index], pairing)


def test_the_holding_wire_type_declares_exactly_what_as_json_produces():
    assert set(refused_holding("unknown_symbol")) == set(get_type_hints(HoldingOut))


def test_a_refused_holding_carries_every_key_a_held_one_does():
    """A refusal is the same shape with nulls, not a smaller object.

    The failure this prevents is a client having to test for a key's *presence* to know
    whether the holding was found -- which is the union-typed payload
    `test_portfolio_wire` refuses for rows, one level up.
    """
    for kind in SCOPE_UNAVAILABLE_KINDS:
        payload = refused_holding(kind)
        assert set(payload) == set(get_type_hints(HoldingOut)), kind
        assert payload["available"] is False
        assert payload["position"] is None
        # And it still declares a base currency, because the page picks its number
        # formatting from that before it knows whether there are any numbers.
        assert payload["base_currency"] == "USD"


def test_the_holding_still_declares_its_data_quality_envelope_when_refusing():
    assert set(refused_holding("unknown_symbol")["data_quality"]) == set(
        get_type_hints(DataQualityOut)
    )


def test_the_position_on_a_holding_is_the_wire_row_the_list_page_reads():
    """The claim that makes this endpoint cheap, asserted rather than assumed.

    `HoldingOut.position` is annotated `PositionRowOut | None`, so a detail-page variant of
    the row -- a subset, a superset, a renamed field -- would fail here. That matters because
    `frontend/lib/board.ts` decides all five display renderings from this shape, and a second
    shape would need a second copy of those decisions: the exact thing ARCHITECTURE's
    cross-block table tracks four times.
    """
    declared = get_type_hints(HoldingOut)["position"]
    assert PositionRowOut in getattr(declared, "__args__", ()), declared


def test_the_txn_list_wire_type_declares_exactly_what_as_json_produces():
    payload = TxnListResult(
        symbol="AAPL",
        available=True,
        unavailable_kind=None,
        unavailable_reason=None,
        txns=(wire(entry("buy")),),
    ).as_json()
    assert set(payload) == set(get_type_hints(TxnListOut))
    assert set(payload["txns"][0]) == set(get_type_hints(TxnRowOut))


def test_every_txn_kind_serializes_the_same_key_set():
    """Including the kinds with no rule and a reversal.

    Those rows are the reason this endpoint exists, and they are the ones whose optional
    columns are null -- a `transfer_in` has no price the schema requires and a `split` has
    no price at all -- so they are where a serializer is most likely to emit a shorter
    object.
    """
    declared = set(get_type_hints(TxnRowOut))
    original = entry("buy", txn_id=3)
    correction = entry("sell", txn_id=4, quantity=Decimal("-10"), reverses_txn_id=3)
    rows = [
        wire(entry("buy")),
        wire(entry("sell", quantity=Decimal("-4"))),
        wire(entry("split", price=None, split_ratio=Decimal("10"))),
        wire(entry("dividend")),
        wire(entry("fee", price=None, quantity=Decimal(0))),
        wire(entry("transfer_in", price=None)),
        wire(entry("transfer_out", price=None, quantity=Decimal("-4"))),
        # Both halves of a matched pair, and an unmatched correction. Three of the four
        # correction-shaped rows there are, and the fourth -- an unidentified row -- has no
        # `LedgerEntry` form, because a stored row always has an id.
        wire(original, ledger=[original, correction]),
        wire(correction, ledger=[original, correction]),
        wire(entry("sell", quantity=Decimal("-4"), reverses_txn_id=404)),
    ]
    for row in rows:
        assert set(row) == declared, row["kind"]


def test_a_row_with_no_price_serializes_null_and_not_zero():
    """`_maybe` is one `or 0` away from turning a required-absence into a figure.

    A `split` has no price by schema design (`need_px` demands one only for buy and sell),
    and a zero there would be read as a share having traded at nothing.
    """
    row = wire(entry("split", price=None, split_ratio=Decimal("10")))
    assert row["price"] is None
    assert row["split_ratio"] == "10"
    # The mirror image: a `buy` has no ratio, and that null must not become a 1 -- a
    # ratio of 1 is a real split that changed nothing.
    buy = wire(entry("buy"))
    assert buy["split_ratio"] is None
    assert buy["price"] == "100"


def test_both_halves_of_a_matched_pair_name_each_other_and_stop_nothing():
    """A correction that admits only to being one sends a reader nowhere.

    The pointer is what makes the mechanism visible on the page: one row says which row it
    corrects, and the other says it was corrected. Neither stops the fold -- that is the
    flip this unit is, and asserting it here rather than only in `domain/` is what keeps
    the wire and the fold from disagreeing.
    """
    original = entry("buy", txn_id=3)
    correction = entry("sell", txn_id=4, quantity=Decimal("-10"), reverses_txn_id=3)
    pair = [original, correction]

    undone = wire(original, ledger=pair)
    undoing = wire(correction, ledger=pair)

    assert undoing["reverses_txn_id"] == 3
    assert undoing["fold_effect"] == "reversal"
    assert undone["reverses_txn_id"] is None
    assert undone["fold_effect"] == "reversed"
    assert undoing["stops_the_fold"] is False
    assert undone["stops_the_fold"] is False
    # And each kind is still reported truthfully. The rows *are* a buy and a sell; what
    # they are not is a buy and a sell the fold applies.
    assert (undone["kind"], undoing["kind"]) == ("buy", "sell")


def test_a_correction_with_no_target_in_this_ledger_stops_the_fold():
    """The one reversal-shaped row that still refuses, and it must say so on the wire.

    This is the row the page's fold-failure state is now about. If it serialized as
    `reversal` with `stops_the_fold` false, the table would report a correction that had
    been applied while the figures above it were missing -- the exact contradiction two
    tokens exist to prevent.
    """
    row = wire(entry("sell", quantity=Decimal("-4"), reverses_txn_id=404))

    assert row["fold_effect"] == "unmatched_reversal"
    assert row["stops_the_fold"] is True
    assert row["reverses_txn_id"] == 404


def test_the_two_scope_refusals_are_spelled_once_for_the_whole_service():
    """Two endpoints, one vocabulary.

    `/v1/pnl?symbol=` already answered with these two tokens, and a second endpoint
    inventing `symbol_unknown` or `not_held` would be one concept with two spellings --
    which is the shape this codebase has paid for with `data_quality.stale`,
    `_known_entities`, `NO_SEQ` and the two staleness tables. The frontend keys its copy off
    the token, so a second spelling is a sentence nobody wrote.
    """
    for kind in SCOPE_UNAVAILABLE_KINDS:
        assert kind in UNAVAILABLE_KINDS, kind


def test_a_refusal_outside_the_closed_set_is_refused_at_the_source():
    with pytest.raises(ValueError, match="unknown scope refusal"):
        _scope_refusal("nearly_right", "because")
