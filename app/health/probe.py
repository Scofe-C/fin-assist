"""compose healthcheck 用的 exec 探针。

    python -m app.health.probe streamer
    python -m app.health.probe worker

退出码 0 = 健康，1 = 不健康，2 = 用法错误。
"""

from __future__ import annotations

import asyncio
import sys

from app.health.heartbeat import ROLES, age
from app.settings import get_settings
from app.store.redis import close_client, open_client


async def check(role: str) -> tuple[bool, str]:
    settings = get_settings()
    tolerance = settings.heartbeat_interval_seconds * settings.heartbeat_stale_factor
    try:
        client = await open_client()
        elapsed = await age(client, role)
    except Exception as exc:  # noqa: BLE001  探针不该因异常类型不同而行为不同
        return False, f"{role}: 无法读取心跳（{type(exc).__name__}: {exc}）"
    finally:
        await close_client()

    if elapsed is None:
        return False, f"{role}: 没有心跳记录（进程未启动，或已被 kill）"
    if elapsed.total_seconds() > tolerance:
        return False, f"{role}: 心跳已停滞 {elapsed.total_seconds():.0f}s，容忍上限 {tolerance}s"
    return True, f"{role}: 健康，上次心跳 {elapsed.total_seconds():.0f}s 前"


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ROLES:
        print(f"用法：python -m app.health.probe {{{'|'.join(ROLES)}}}", file=sys.stderr)
        return 2
    healthy, message = asyncio.run(check(argv[1]))
    print(message, file=sys.stdout if healthy else sys.stderr)
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
