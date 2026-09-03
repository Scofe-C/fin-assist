"""app_user SQL. The first reader `base_currency` and `timezone` have ever had.

Migration 002 gave every user both columns and nothing has read them since, so the
one caller that needed them -- `scripts/try_agent_turn.py`, assembling an
`EnvironmentContext` -- hardcoded `"USD"` and `"America/New_York"`. Hardcoding is
fine in a script that also hardcodes its user; in a request handler it would be a
setting that looks configurable and is not.
"""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection


async def fetch(conn: AsyncConnection, *, user_id: int) -> dict[str, Any] | None:
    """One user's id, email, currency and timezone, or None if there is no such row.

    `email` joined the three original columns when reports acquired a mail. The
    alert path never needed it here -- `store/alerts` already carries
    `u.email AS user_email` on the rule fan-out, because a notification is about a
    rule and the fan-out is the read that resolves one. A report is about a user
    and a period, so there is no fan-out to hang it off.
    """
    cur = await conn.execute(
        "SELECT id, email, base_currency, timezone FROM app_user WHERE id = %s", (user_id,)
    )
    return await cur.fetchone()


async def set_email(conn: AsyncConnection, *, user_id: int, email: str) -> bool:
    """Write one user's address. True if a row was updated.

    The first write `app_user` has ever had outside migration 012's seed, and a plain
    `UPDATE` rather than an appended row: `app_user` is not on ARCHITECTURE section 6's
    append-only list, and the precedent is `account`, which is not append-only either --
    which is why closing one is an `UPDATE` and correcting a `txn` is a row.

    That difference is not arbitrary. A ledger correction has to stay visible because
    every figure derived from it changes; an address has no history anything computes
    from, and keeping the old one would be keeping a copy of somebody's personal data
    for no reader.

    False means no such user. The caller has already read the row, so in practice it
    means the user was removed between the two statements -- reported rather than
    assumed, the shape `deactivate_account` uses for the same race.
    """
    cur = await conn.execute(
        "UPDATE app_user SET email = %s WHERE id = %s RETURNING id", (email, user_id)
    )
    return await cur.fetchone() is not None


async def base_currencies(conn: AsyncConnection) -> set[str]:
    """Every currency a user reports in. The other half of the FX poller's pairs."""
    cur = await conn.execute("SELECT DISTINCT base_currency FROM app_user")
    return {row["base_currency"] for row in await cur.fetchall()}


async def all_ids(conn: AsyncConnection) -> list[int]:
    """Every user id, ascending. The scope of a per-user daily job.

    Not "every user who has an alert rule". `compute_portfolio_metric` writes rows
    that a report's risk section reads as well as an alert does, so scoping the
    computation to the users who happen to have a trend rule would make the report
    depend on the alerts somebody set up. Two consumers, one producer -- the same
    reason `services/market.price_points` is shared rather than duplicated.
    """
    cur = await conn.execute("SELECT id FROM app_user ORDER BY id")
    return [row["id"] for row in await cur.fetchall()]
