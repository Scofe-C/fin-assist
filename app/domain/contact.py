"""The rules an address a person typed has to satisfy. Pure, zero I/O.

The same shape as `accounts.check_account` and `ledger.check_entry`: each rule is a
question about a form answered with a **token** rather than a raise, so a bilingual page
words it and a bad address is a 200 rather than a 422.

## What this deliberately does not try to do

It does not decide whether an address exists, and it does not implement RFC 5322. A
conforming address may contain quoted strings, comments and bracketed literals, so a
regular expression that accepts exactly the grammar is famously longer than this module
and still proves nothing: the only evidence an address works is a message arriving at it.

So the bar here is the one this build can actually justify -- refuse what is certainly a
mistake, accept the rest, and let delivery be the real test. Being generous is the safe
direction: a rejected good address is a person locked out of their own notifications by a
regular expression, while an accepted bad one is a bounce, which is visible and fixable.

`app_user.email` is `text NOT NULL` with no `CHECK` and no `UNIQUE`, so this module is the
only rule there is. It is not a preference: it never enters a prompt, it has no tier, and
`domain/preferences` has no key for it.
"""

from __future__ import annotations

# The longest address SMTP has to carry, from RFC 5321's path limit. A bound rather than a
# guess, unlike `accounts.NAME_MAX`, which is about what a rail can render.
EMAIL_MAX = 254

# Why one address cannot be stored, as a closed set a caller can switch on exhaustively.
# One member today, and it stays a tuple: `ACCOUNT_REFUSALS` and `WRITE_OUTCOMES` are the
# precedent, and a single string would have to become one the moment a second rule lands.
INVALID_EMAIL = "invalid_email"
EMAIL_REFUSALS = (INVALID_EMAIL,)


def normalise_email(raw: str) -> str:
    """Trim, and nothing else.

    One function so the comparison that answers `unchanged` and the value that gets
    written normalise identically -- `accounts.normalise_name`'s reason.

    **Deliberately not lower-cased.** The domain is case-insensitive and the local part is
    not: RFC 5321 leaves its interpretation to the receiving host, so folding case changes
    the address rather than tidying it. Storing what somebody typed is the only option
    that cannot be wrong, and it is the same call `normalise_name` makes for a different
    reason.
    """
    return raw.strip()


def check_email(email: str) -> str | None:
    """Which member of `EMAIL_REFUSALS` refuses this address, or None if none does.

    Checked in its trimmed form, so the answer cannot depend on whether the caller
    normalised first.

    The rules are the ones a typo fails and a real address does not: exactly one `@`, a
    non-empty local part, a domain with a dot in it and no leading, trailing or doubled
    dot, no whitespace anywhere, and within `EMAIL_MAX`. A bare hostname is refused
    because nothing this build can reach is addressable without a dot, and `dev@localhost`
    -- migration 012's seed -- is therefore an address this form would not accept. That is
    correct and worth saying out loud: the seed is a sink for MailHog, not a person's
    address, and the two should not be interchangeable.
    """
    trimmed = normalise_email(email)
    if not trimmed or len(trimmed) > EMAIL_MAX:
        return INVALID_EMAIL
    if any(character.isspace() for character in trimmed):
        return INVALID_EMAIL
    local, separator, domain = trimmed.partition("@")
    if not separator or "@" in domain:
        return INVALID_EMAIL
    if not local or not domain:
        return INVALID_EMAIL
    if "." not in domain or domain.startswith(".") or domain.endswith("."):
        return INVALID_EMAIL
    if ".." in domain:
        return INVALID_EMAIL
    return None
