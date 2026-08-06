"""The three dependency checks behind /readyz.

Liveness (/healthz) and readiness (/readyz) are split deliberately: /healthz
checks nothing. compose's depends_on: service_healthy rides on it, so if
liveness also checked Postgres, one Postgres blip would get web-api declared
dead and restarted -- amplifying a dependency failure into a restart cascade.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ALEMBIC_INI = REPO_ROOT / "alembic.ini"


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    ok: bool
    detail: str


def code_head_revision() -> str | None:
    """The migration head according to the code. None means "cannot tell",
    which is not the same as "the head is empty"."""
    if not ALEMBIC_INI.exists():
        return None
    script = ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))
    return script.get_current_head()


async def check_postgres() -> Check:
    from app.store.db import connection

    try:
        async with connection() as conn:
            cur = await conn.execute("SELECT 1 AS ok")
            await cur.fetchone()
        return Check("postgres", True, "SELECT 1 ok")
    except Exception as exc:  # noqa: BLE001
        return Check("postgres", False, f"{type(exc).__name__}: {exc}")


async def check_redis() -> Check:
    from app.store.redis import get_client

    try:
        await get_client().ping()
        return Check("redis", True, "PING ok")
    except Exception as exc:  # noqa: BLE001
        return Check("redis", False, f"{type(exc).__name__}: {exc}")


async def check_migrations() -> Check:
    from app.store.db import connection

    expected = code_head_revision()
    if expected is None:
        return Check("migrations", False, "cannot read alembic head (alembic.ini missing?)")
    try:
        async with connection() as conn:
            cur = await conn.execute("SELECT version_num FROM alembic_version")
            row = await cur.fetchone()
    except Exception as exc:  # noqa: BLE001
        return Check(
            "migrations", False, f"cannot read alembic_version: {type(exc).__name__}: {exc}"
        )

    if row is None:
        return Check("migrations", False, f"database has no version row, code head is {expected}")
    actual = row["version_num"]
    if actual != expected:
        return Check("migrations", False, f"database at {actual}, code head is {expected}")
    return Check("migrations", True, f"at head {expected}")


async def run_all() -> list[Check]:
    return [await check_postgres(), await check_redis(), await check_migrations()]
