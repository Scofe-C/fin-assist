"""Exec probe used by the compose healthcheck.

    python -m app.health.probe streamer
    python -m app.health.probe worker

The argument is the process *kind*, and the two streamer services in compose pass
the same one. Which streamer this container is comes from its own STREAM_SOURCE,
so `probe streamer-crypto` is a usage error rather than a second spelling -- see
check() and health.stream_status.instance_of.

Exit 0 = healthy, 1 = unhealthy, 2 = usage error.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime

from app.health.heartbeat import ROLES, STREAMER, age
from app.health.stream_status import instance_of, market_open, read, tick_fault
from app.settings import get_settings
from app.store.redis import close_client, open_client


async def check(role: str) -> tuple[bool, str]:
    """Two questions for the streamer, one for everything else.

    'The process is alive' and 'data is arriving' are separate failures with
    separate fixes, and a probe that only asks the first reports a streamer
    whose feed died an hour ago as healthy. So the streamer is also judged on
    tick age -- where the source promises continuity, and, for a source whose
    venues close, only while one of them is open. See health.stream_status.

    There is more than one streamer process, and this resolves which one it is
    from its OWN environment rather than from its argument. That is what keeps
    the compose healthcheck line byte-identical between the two streamer
    services and keeps `ROLES` a tuple of kinds: the caller says what kind of
    process this is, and the container's STREAM_SOURCE says which one.

    Inside the try on purpose. A STREAM_SOURCE that is not an instance is a
    probe *message* and an unhealthy verdict, not a traceback out of a
    healthcheck. (A value that is not in the Literal at all fails earlier, in
    get_settings, which is outside this block and predates this unit.)
    """
    settings = get_settings()
    tolerance = settings.heartbeat_interval_seconds * settings.heartbeat_stale_factor
    instance: str | None = None
    try:
        instance = instance_of(settings.stream_source) if role == STREAMER else None
        client = await open_client()
        elapsed = await age(client, role, instance=instance)
        # One predicate for both keys. These used to be decided separately -- the
        # heartbeat by the argument, the status by `role == "streamer"` -- so a
        # renamed role would have kept its heartbeat check and silently dropped
        # its tick check, which is the half that matters for a streamer.
        status = await read(client, instance) if instance is not None else None
    except Exception as exc:  # noqa: BLE001  a probe should not vary by error type
        return False, f"{role}: cannot read heartbeat ({type(exc).__name__}: {exc})"
    finally:
        await close_client()

    # The message names the instance, because it is the only string `docker
    # inspect` shows and with two streamers "streamer: heartbeat stalled 47s"
    # does not say which feed died.
    label = role if instance is None else f"{role}:{instance}"

    if elapsed is None:
        return False, f"{label}: no heartbeat recorded (not started, or killed)"
    if elapsed.total_seconds() > tolerance:
        stalled = f"{elapsed.total_seconds():.0f}"
        return False, f"{label}: heartbeat stalled {stalled}s, limit {tolerance}s"

    if status is not None:
        # The calendar is read here rather than inside `tick_fault`, which stays pure
        # so its branch table can be unit-tested without Redis or a clock.
        now = datetime.now(UTC)
        open_now, why = market_open(status.exchanges, now)
        fault = tick_fault(
            status, now, settings.stream_tick_max_age_seconds, open_now=open_now
        )
        if fault is not None:
            return False, f"{label}: {fault}"
        # A healthy verdict says which of the reasons it was, because "healthy"
        # over a shut venue and "healthy" over a venue nobody can speak for are
        # the same word for two situations, and only the second wants looking at.
        return True, f"{label}: healthy, last beat {elapsed.total_seconds():.0f}s ago ({why})"

    return True, f"{label}: healthy, last beat {elapsed.total_seconds():.0f}s ago"


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ROLES:
        print(f"usage: python -m app.health.probe {{{'|'.join(ROLES)}}}", file=sys.stderr)
        return 2
    healthy, message = asyncio.run(check(argv[1]))
    print(message, file=sys.stdout if healthy else sys.stderr)
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
