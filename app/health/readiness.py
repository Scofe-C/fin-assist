"""readiness 的三项依赖检查。

liveness（/healthz）与 readiness（/readyz）刻意分开：
/healthz 不查任何依赖。compose 的 depends_on: service_healthy 用的是它——
如果 liveness 也查 Postgres，Postgres 抖一下会让 web-api 被判死并重启，
把一次依赖故障放大成级联重启。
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
    """代码侧的 migration head。取不到时返回 None（≠「head 是空」）。"""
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
        return Check("postgres", True, "SELECT 1 通过")
    except Exception as exc:  # noqa: BLE001
        return Check("postgres", False, f"{type(exc).__name__}: {exc}")


async def check_redis() -> Check:
    from app.store.redis import get_client

    try:
        await get_client().ping()
        return Check("redis", True, "PING 通过")
    except Exception as exc:  # noqa: BLE001
        return Check("redis", False, f"{type(exc).__name__}: {exc}")


async def check_migrations() -> Check:
    from app.store.db import connection

    expected = code_head_revision()
    if expected is None:
        return Check("migrations", False, "读不到 alembic head（alembic.ini 缺失？）")
    try:
        async with connection() as conn:
            cur = await conn.execute("SELECT version_num FROM alembic_version")
            row = await cur.fetchone()
    except Exception as exc:  # noqa: BLE001
        return Check("migrations", False, f"读 alembic_version 失败：{type(exc).__name__}: {exc}")

    if row is None:
        return Check("migrations", False, f"数据库无版本记录，代码 head 是 {expected}")
    actual = row["version_num"]
    if actual != expected:
        return Check("migrations", False, f"数据库在 {actual}，代码 head 是 {expected}")
    return Check("migrations", True, f"在 head {expected}")


async def run_all() -> list[Check]:
    return [await check_postgres(), await check_redis(), await check_migrations()]
