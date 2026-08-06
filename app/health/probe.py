"""Exec probe used by the compose healthcheck.

    python -m app.health.probe streamer
    python -m app.health.probe worker

Exit 0 = healthy, 1 = unhealthy, 2 = usage error.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime

from app.health.heartbeat import ROLES, age
from app.health.stream_status import read, tick_fault
from app.settings import get_settings
from app.store.redis import close_client, open_client


async def check(role: str) -> tuple[bool, str]:
    """Two questions for the streamer, one for everything else.

    'The process is alive' and 'data is arriving' are separate failures with
    separate fixes, and a probe that only asks the first reports a streamer
    whose feed died an hour ago as healthy. So the streamer is also judged on
    tick age -- but only where the source promises continuity; see
    health.stream_status.
    """
    settings = get_settings()
    tolerance = settings.heartbeat_interval_seconds * settings.heartbeat_stale_factor
    try:
        client = await open_client()
        elapsed = await age(client, role)
        status = await read(client) if role == "streamer" else None
    except Exception as exc:  # noqa: BLE001  a probe should not vary by error type
        return False, f"{role}: cannot read heartbeat ({type(exc).__name__}: {exc})"
    finally:
        await close_client()

    if elapsed is None:
        return False, f"{role}: no heartbeat recorded (not started, or killed)"
    if elapsed.total_seconds() > tolerance:
        stalled = f"{elapsed.total_seconds():.0f}"
        return False, f"{role}: heartbeat stalled {stalled}s, limit {tolerance}s"

    if status is not None:
        fault = tick_fault(status, datetime.now(UTC), settings.stream_tick_max_age_seconds)
        if fault is not None:
            return False, f"{role}: {fault}"

    return True, f"{role}: healthy, last beat {elapsed.total_seconds():.0f}s ago"


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ROLES:
        print(f"usage: python -m app.health.probe {{{'|'.join(ROLES)}}}", file=sys.stderr)
        return 2
    healthy, message = asyncio.run(check(argv[1]))
    print(message, file=sys.stdout if healthy else sys.stderr)
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
