"""The rules a hand-created account has to satisfy. Pure, zero I/O.

`account` has had one writer since migration 020: that migration. It seeds three names
-- Main brokerage, Retirement, Crypto exchange -- which are demo data, and the only way
to be rid of them was to write another migration. So "which of my accounts is this
transaction in" was answerable only in somebody else's vocabulary.

This module is the write door's pure half, and it is deliberately the same shape as
`ledger.check_entry`: the column constraints read as questions about a form, answered
with a **token** rather than a raise. Two reasons, both of them `ledger.py`'s: the page
that renders the answer is bilingual so it needs a token rather than a sentence, and
"that is not a valid account" is a statement about account rules rather than about wire
shape, so it is a 200 with a token and not a 422.

## What is not here, and where it went instead

Nothing about **uniqueness**. `UNIQUE (user_id, name)` needs the table to answer and
`services/accounts` owns it, for the reason this module owns nothing that needs I/O.

Nothing about `is_active` either. Deactivating is not a shape question -- it is a
question about how many active accounts are left, which is again a read.
"""

from __future__ import annotations

from app.domain.types import ACCOUNT_KINDS
from app.domain.venues import admissible_currencies

# `account.name` is `text`, so the database has no opinion about length. This one is
# about a scope switcher: `ScopeSwitcher` renders every account's name side by side in a
# fixed-width rail, and a 400-character name is a control nobody can use. Sixty is
# generous for "Fidelity Roth IRA" and short enough to render.
#
# It is a display bound rather than a storage bound, which is why it lives here beside
# the other form rules and not in the migration.
NAME_MAX = 60

# Why one hand-created account cannot be written, as a closed set.
#
# Tokens rather than prose, the same shape as `ledger.ENTRY_REFUSALS` and
# `preferences.WRITE_OUTCOMES`, and for the same two reasons: the page is bilingual, and
# a caller has to be able to switch on them exhaustively.
#
# Three, and there is no fourth about the currency being *wrong for a venue* -- an
# account is not on a venue. `unsupported_currency` means no venue this build has a
# provider for admits it, which is a different claim from `venues.WRONG_CURRENCY` and
# deliberately does not share its token.
INVALID_NAME = "invalid_name"
UNSUPPORTED_KIND = "unsupported_kind"
UNSUPPORTED_CURRENCY = "unsupported_currency"
ACCOUNT_REFUSALS = (INVALID_NAME, UNSUPPORTED_KIND, UNSUPPORTED_CURRENCY)


def normalise_name(name: str) -> str:
    """Trim, and nothing else.

    Here rather than in the route for the reason `preferences.normalise` gives at
    length: a uniqueness comparison is only meaningful if both sides went through the
    same normalisation, so the normalisation has to be one function that both the check
    and the write call. A route doing its own `.strip()` is a second copy, and the copy
    is the one that goes stale.

    Deliberately **not** case-folding and not collapsing inner whitespace. Storing what
    somebody typed is the honest thing -- `Fidelity Roth IRA` should keep its capitals --
    and the case-insensitive question is about *comparison*, which `services/accounts`
    asks with `casefold()` at the point it compares. A rule that silently rewrote its
    input would not be a rule.
    """
    return name.strip()


def check_account(*, name: str, kind: str, base_currency: str) -> str | None:
    """Which member of `ACCOUNT_REFUSALS` refuses this account, or None if none does.

    The only place the per-field rules are written down on the write path, so a route
    asking them itself would be a second copy of migration 020's CHECK plus a length
    bound nobody else knows about.

    `name` is expected to have been through `normalise_name` already, and this asserts
    nothing about that: a name with surrounding whitespace is refused as
    `invalid_name` only if trimming it leaves nothing, which is what a caller who
    forgot to normalise would see for `"   "`. The check is written over the trimmed
    form so that the answer cannot depend on whether the caller remembered.
    """
    trimmed = normalise_name(name)
    if not trimmed or len(trimmed) > NAME_MAX:
        return INVALID_NAME
    if kind not in ACCOUNT_KINDS:
        return UNSUPPORTED_KIND
    if base_currency not in admissible_currencies():
        return UNSUPPORTED_CURRENCY
    return None
