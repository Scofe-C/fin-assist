"""`domain.accounts` and the account endpoints' wire shapes. Pure, no database.

Two halves in one file because they are one decision seen twice: which accounts a form
may create, and what the endpoint that draws that form is allowed to emit.

The thing worth guarding is that the two closed sets stay closed and stay **apart**.
`CREATE_OUTCOMES` and `DEACTIVATE_OUTCOMES` are two vocabularies over one `outcome`
string -- the three-way split the preference work landed on -- and a token appearing in
the wrong one renders a sentence about a different action.
"""

from __future__ import annotations

from typing import get_type_hints

import pytest

from app.domain import accounts
from app.domain.types import ACCOUNT_KINDS
from app.domain.venues import VENUES, admissible_currencies
from app.services.accounts import (
    CREATE_OUTCOMES,
    DEACTIVATE_OUTCOMES,
    AccountRowOut,
    AccountsOut,
    AccountWriteOut,
)

# -- the vocabularies ----------------------------------------------------------


def test_account_kinds_mirrors_migration_020s_check():
    """Read out of the migration rather than restated, so the mirror cannot drift.

    `ACCOUNT_KINDS` exists to keep a kind the database would reject from reaching a form,
    and the failure it prevents is silent in the useful direction: a value in the CHECK
    and not here is a kind nobody can enter, which nobody notices.
    """
    source = _migration("020")
    for kind in sorted(ACCOUNT_KINDS):
        assert f"'{kind}'" in source, kind
    # And the other direction, which is the one a new migration breaks: every value the
    # CHECK lists has to be here. Parsed off the constraint rather than hand-copied.
    listed = source.split("kind           text NOT NULL CHECK (kind IN", 1)[1]
    listed = listed.split(")", 1)[0]
    assert {value.strip().strip("'") for value in listed.strip(" \n(").split(",")} == ACCOUNT_KINDS


def test_account_kinds_has_no_narrower_enterable_subset():
    """Unlike `txn.kind`, and the difference is worth asserting rather than assuming.

    A transaction kind can be storable and have no folding rule, which is the whole gap
    `ENTERABLE_KINDS` names. An account kind changes no arithmetic -- it is a label on a
    scope -- so every value the column allows is one a form may offer, and there is no
    second set to keep in step.
    """
    assert not hasattr(accounts, "ENTERABLE_ACCOUNT_KINDS")
    assert set(_offered_kinds()) == ACCOUNT_KINDS


def test_admissible_currencies_is_derived_from_the_venues_and_not_written_down():
    """A fifth venue in a new currency has to reach the account form for free.

    Asserted against `VENUES` itself rather than against `("EUR", "USD")`: a literal here
    would pass while the function returned a stale hard-coded tuple, which is exactly the
    drift the derivation exists to prevent -- `STREAM_SRCS` is derived for the same
    reason one layer up.
    """
    expected = {currency for venue in VENUES.values() for currency in venue.currencies}
    assert set(admissible_currencies()) == expected
    # Sorted, so the wire bytes of the form's vocabulary do not depend on set iteration.
    assert list(admissible_currencies()) == sorted(expected)


# -- normalise_name ------------------------------------------------------------


def test_normalise_name_trims_and_changes_nothing_else():
    """Storing what somebody typed is the honest thing; comparison is a separate question.

    Case-folding here would rewrite `Fidelity Roth IRA` into something nobody typed. The
    case-insensitive rule is about *collision*, and `services/accounts` applies
    `casefold()` at the point it compares -- so this stays a trim and the comparison stays
    a comparison.
    """
    assert accounts.normalise_name("  Fidelity Roth IRA  ") == "Fidelity Roth IRA"
    assert accounts.normalise_name("Fidelity Roth IRA") == "Fidelity Roth IRA"
    # Inner whitespace survives, and so do capitals.
    assert accounts.normalise_name(" Main  brokerage ") == "Main  brokerage"


# -- check_account -------------------------------------------------------------


def ok(**over: str) -> str | None:
    fields = {"name": "Fidelity Roth IRA", "kind": "retirement", "base_currency": "USD"}
    fields.update(over)
    return accounts.check_account(**fields)  # type: ignore[arg-type]


def test_a_valid_account_is_refused_by_nothing():
    """The boring half. Without it a `check_account` that refused everything would pass
    every assertion below."""
    assert ok() is None


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_a_name_that_is_nothing_once_trimmed_is_refused(name: str):
    """And the answer cannot depend on whether the caller remembered to normalise.

    The check is written over the trimmed form, so `"   "` is `invalid_name` whether it
    arrived through `normalise_name` or not. A rule whose verdict changed with the
    caller's diligence would be a rule that passes in tests and fails in the route.
    """
    assert ok(name=name) == accounts.INVALID_NAME


def test_a_name_past_the_display_bound_is_refused():
    """A display rule, not a storage rule -- `account.name` is `text`.

    `ScopeSwitcher` renders every account's name side by side in a fixed-width rail, so
    the bound is about a control somebody can use. It lives beside the other form rules
    rather than in the migration for that reason.
    """
    assert ok(name="x" * accounts.NAME_MAX) is None
    assert ok(name="x" * (accounts.NAME_MAX + 1)) == accounts.INVALID_NAME


def test_a_kind_the_column_would_reject_is_refused():
    for kind in ("savings", "brokerage ", "Brokerage", ""):
        assert ok(kind=kind) == accounts.UNSUPPORTED_KIND, kind


def test_a_currency_no_venue_admits_is_refused_with_its_own_token():
    """And it must not borrow `venues.WRONG_CURRENCY`.

    That token means "this venue does not trade in this currency", which is a claim about
    a market. This one means "no venue this build has a provider for admits it", which is
    a claim about the build -- an account denominated in it is a scope no instrument can
    go into. Two different fixes, so two different tokens.
    """
    assert ok(base_currency="JPY") == accounts.UNSUPPORTED_CURRENCY
    assert ok(base_currency="usd") == accounts.UNSUPPORTED_CURRENCY
    for currency in admissible_currencies():
        assert ok(base_currency=currency) is None, currency


def test_the_refusals_are_a_closed_set_of_three_with_no_duplicates():
    assert len(accounts.ACCOUNT_REFUSALS) == 3
    assert len(set(accounts.ACCOUNT_REFUSALS)) == 3


def test_the_refusal_order_puts_the_name_first():
    """Which is what a form with three wrong fields reports, and it is a choice.

    The name is the field a person typed freely; the other two came from controls this
    build drew, so a wrong one is a bug in the form rather than a mistake in the input.
    Reporting the typed field first sends them to the thing they can fix.
    """
    assert ok(name="", kind="nonsense", base_currency="JPY") == accounts.INVALID_NAME


# -- the outcome sets ----------------------------------------------------------


def test_the_two_outcome_sets_share_nothing():
    """Two vocabularies over one `outcome` string, and the overlap has to be empty.

    `already_exists` is a create's answer and `already_inactive` is a closure's, and
    neither action can produce the other's. A shared set would make the frontend pick
    between two sentences for one token -- the split `WRITE_OUTCOMES`,
    `PROPOSAL_OUTCOMES` and `DECISION_OUTCOMES` already make three ways.
    """
    assert not set(CREATE_OUTCOMES) & set(DEACTIVATE_OUTCOMES)
    assert len(CREATE_OUTCOMES) == 5
    assert len(DEACTIVATE_OUTCOMES) == 4


def test_the_domain_refusals_are_spliced_into_the_create_set_rather_than_restated():
    """So a rule added to `domain/accounts` cannot arrive as an outcome with no sentence.

    The arrangement `services/ledger.WRITE_OUTCOMES` has with `ENTRY_REFUSALS`, and the
    reason it is asserted is that restating the three would pass every other test in this
    file while going stale on the next refusal.
    """
    assert set(accounts.ACCOUNT_REFUSALS) < set(CREATE_OUTCOMES)


def test_last_active_account_belongs_only_to_the_closure_set():
    """It is a decision rather than a constraint the database carries.

    `add_transaction` validates against `accounts_for`, which filters `is_active`, so
    closing the last open account makes every subsequent entry answer `unknown_account`
    -- a successful action that permanently breaks a different feature.
    """
    assert "last_active_account" in DEACTIVATE_OUTCOMES
    assert "last_active_account" not in CREATE_OUTCOMES


# -- the wire shapes -----------------------------------------------------------


def test_the_accounts_wire_type_declares_exactly_what_the_service_produces():
    """FastAPI validates a response against the declared type and **silently drops** keys
    the type does not name, so an undeclared field stops arriving while the endpoint keeps
    answering 200. The same argument `test_holding_wire.py` and `test_chat_wire.py` make.

    Walked to the bottom, not checked at the top: `AccountsOut` nests a list of
    `AccountRowOut`, which is five further keys, and a top-level check would have guarded
    four of nine.
    """
    payload: AccountsOut = {
        "accounts": [
            {
                "account_id": 1,
                "name": "Main brokerage",
                "kind": "brokerage",
                "base_currency": "USD",
                "is_active": True,
            }
        ],
        "kinds": sorted(ACCOUNT_KINDS),
        "currencies": list(admissible_currencies()),
        "default_currency": "USD",
    }
    assert set(payload) == set(get_type_hints(AccountsOut))
    assert set(payload["accounts"][0]) == set(get_type_hints(AccountRowOut))


def test_is_active_is_on_the_row_because_it_is_the_whole_point_of_this_endpoint():
    """`GET /v1/accounts` filters closed accounts out; this one must not.

    A panel that could not show a closed account would leave a mistaken closure with no
    way back -- the question Unit 42 learned to ask before shipping a write. So the field
    has to be declared, and a shape test that only counted keys would not say why.
    """
    assert "is_active" in get_type_hints(AccountRowOut)


def test_the_write_response_declares_both_of_its_keys():
    payload: AccountWriteOut = {"outcome": "created", "account_id": 7}
    assert set(payload) == set(get_type_hints(AccountWriteOut))
    # `account_id` is null on every branch that made no row, including `already_exists`.
    # Returning the colliding id there would make the two branches indistinguishable to
    # anything reading only this field, which is the distinction the outcome set is for.
    refused: AccountWriteOut = {"outcome": "already_exists", "account_id": None}
    assert set(refused) == set(get_type_hints(AccountWriteOut))


# -- helpers -------------------------------------------------------------------


def _offered_kinds() -> list[str]:
    """What `list_accounts` puts on the wire, without a database.

    Reaching into the service for the literal would be circular; this reproduces the one
    expression it uses, and the assertion above is that it equals the mirrored set.
    """
    return sorted(ACCOUNT_KINDS)


def _migration(prefix: str) -> str:
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent.parent / "migrations" / "versions"
    matches = sorted(root.glob(f"{prefix}_*.py"))
    assert len(matches) == 1, matches
    return matches[0].read_text(encoding="utf-8")
