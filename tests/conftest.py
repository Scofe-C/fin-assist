"""Global test fixtures.

Windows parity trap #4: psycopg3's async mode cannot run on ProactorEventLoop,
which is exactly the default event loop on Windows since Python 3.8. The error
is `InterfaceError: Psycopg cannot use the 'ProactorEventLoop'`, it appears
only on Windows, and the Linux CI never sees it.

Production is unaffected (containers are Linux), but the windows-latest matrix
and local development both hit it.
"""

from __future__ import annotations

import asyncio
import socket
import sys
from typing import NoReturn
from urllib.parse import urlparse

import pytest

REQUIRE_SERVICES = "--require-services"

# Per address. Windows answers a closed localhost port only after SYN retries, so
# without a bound the probe waits ~2s for each of ::1 and 127.0.0.1.
PROBE_TIMEOUT_SECONDS = 1.0

_reachability: dict[tuple[str, int], str | None] = {}


def pytest_addoption(parser: pytest.Parser) -> None:
    """`--require-services`: an absent Postgres or Redis fails instead of skipping.

    The default has to stay "skip", because `tests/unit` must be green on a machine
    with nothing running and a developer without compose up should get SKIP rather
    than a wall of red. But a CI job that declares a service and then skips past it
    reports green over a tier that never ran -- which is this project's oldest defect
    wearing its fourth hat, and the one an exit code cannot express. So the strictness
    is a flag the caller sets, and CI is the caller that sets it.

    Deliberately narrower than "no skips at all". Three contract tests skip on a
    precondition CI structurally cannot provide -- no backfill, so no `daily_bar` to
    check the demo prices against, and no `evaluate_alerts` run, so a report's alert
    section has neither branch. Those skips are the honest answer and turning them
    into failures would put pressure on the guard rather than on the gap: the cheapest
    fix under time pressure is to delete the assertion, and the boundary goes with it.
    What this flag refuses is one specific conflation -- "the service is absent"
    reading as "the check passed".
    """
    parser.addoption(
        REQUIRE_SERVICES,
        action="store_true",
        default=False,
        help="fail rather than skip when Postgres or Redis is unreachable (CI)",
    )


def services_required(config: pytest.Config) -> bool:
    """Read the flag defensively: `getoption` with a default survives an invocation
    whose initial conftest is not this one, where the option is never registered."""
    return bool(config.getoption(REQUIRE_SERVICES, default=False))


def missing_service(config: pytest.Config, message: str) -> NoReturn:
    """One place decides what an unreachable service means, so the two fixtures that
    call it cannot drift into answering the same question differently.

    `NoReturn` and not `None`: both branches raise, and the callers rely on that --
    `db_available` does `await conn.close()` on the line after, which would read as a
    possibly-unbound local to anybody skimming. `pytest.skip` used to sit inline
    where its raising was obvious; moving it behind a helper is what made the
    annotation load-bearing rather than decorative.
    """
    if services_required(config):
        pytest.fail(message + f" ({REQUIRE_SERVICES} was passed)")
    pytest.skip(message)


def unreachable(url: str, default_port: int) -> str | None:
    """None if a TCP connection to the URL's host and port opens, else the error.

    Cached per (host, port) for the session, so a stopped service costs one probe.
    """
    parsed = urlparse(url)
    key = (parsed.hostname or "localhost", parsed.port or default_port)
    if key not in _reachability:
        try:
            socket.create_connection(key, timeout=PROBE_TIMEOUT_SECONDS).close()
            _reachability[key] = None
        except OSError as exc:
            _reachability[key] = f"{key[0]}:{key[1]}: {type(exc).__name__}: {exc}"
    return _reachability[key]


@pytest.fixture(scope="session")
def event_loop_policy():
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.get_event_loop_policy()
