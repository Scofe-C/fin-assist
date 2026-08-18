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
    """One user's id, currency and timezone, or None if there is no such row."""
    cur = await conn.execute(
        "SELECT id, base_currency, timezone FROM app_user WHERE id = %s", (user_id,)
    )
    return await cur.fetchone()


async def base_currencies(conn: AsyncConnection) -> set[str]:
    """Every currency a user reports in. The other half of the FX poller's pairs."""
    cur = await conn.execute("SELECT DISTINCT base_currency FROM app_user")
    return {row["base_currency"] for row in await cur.fetchall()}
