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
import sys

import pytest


@pytest.fixture(scope="session")
def event_loop_policy():
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.get_event_loop_policy()
