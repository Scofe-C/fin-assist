"""全局测试夹具。

**Windows parity 坑 #4**：psycopg3 的 async 模式不能跑在 ProactorEventLoop 上，
而 ProactorEventLoop 正是 Python 3.8+ 在 Windows 上的默认事件循环。
报错是 `InterfaceError: Psycopg cannot use the 'ProactorEventLoop'`，
只在 Windows 上出现，Linux CI 完全看不到。

生产不受影响（容器里是 Linux），但 CI 的 windows-latest 矩阵和本机开发会撞上。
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
