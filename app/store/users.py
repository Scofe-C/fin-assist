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
