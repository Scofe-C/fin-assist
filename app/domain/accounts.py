"""The rules a hand-created account has to satisfy. Pure, zero I/O.

The write door's pure half, the same shape as `ledger.check_entry`: each column
constraint is a question about a form, answered with a **token** rather than a raise,
so a bilingual page can word it and "that is not a valid account" is a 200 rather
than a 422.

Uniqueness and `is_active` are not here, because both need the table to answer.
`services/accounts` owns them. See `dependencies.md`, "An account somebody created
or closed".
"""

from __future__ import annotations

from app.domain.types import ACCOUNT_KINDS
from app.domain.venues import admissible_currencies

# A display bound, not the schema's: `account.name` is `text`, and `ScopeSwitcher`
# renders every name side by side in a fixed-width rail.
NAME_MAX = 60

# Why one hand-created account cannot be written, as a closed set a caller can switch
# on exhaustively. `unsupported_currency` means no venue this build has a provider for
# admits it, which is a different claim from `venues.WRONG_CURRENCY` and deliberately
# does not share its token -- an account is not on a venue.
INVALID_NAME = "invalid_name"
UNSUPPORTED_KIND = "unsupported_kind"
UNSUPPORTED_CURRENCY = "unsupported_currency"
ACCOUNT_REFUSALS = (INVALID_NAME, UNSUPPORTED_KIND, UNSUPPORTED_CURRENCY)


def normalise_name(name: str) -> str:
    """Trim, and nothing else.

    One function so the uniqueness check and the write normalise identically.
    Deliberately not case-folding: `services/accounts` applies `casefold()` where it
    compares, and storing what somebody typed keeps `Fidelity Roth IRA` capitalised.
    """
    return name.strip()


def check_account(*, name: str, kind: str, base_currency: str) -> str | None:
    """Which member of `ACCOUNT_REFUSALS` refuses this account, or None if none does.

    The only place the per-field write rules are written down. `name` is checked in its
    trimmed form, so the answer cannot depend on whether the caller normalised first.
    """
    trimmed = normalise_name(name)
    if not trimmed or len(trimmed) > NAME_MAX:
        return INVALID_NAME
    if kind not in ACCOUNT_KINDS:
        return UNSUPPORTED_KIND
    if base_currency not in admissible_currencies():
        return UNSUPPORTED_CURRENCY
    return None
