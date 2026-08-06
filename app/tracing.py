"""W3C traceparent。

CLAUDE.md Conventions：
    Trace：W3C traceparent；入队的 job payload 必须携带（DB 列非空强制）。
docs/blocks/03-compute-api.md:261：全部端点接受并转发 traceparent。

骨架的验收条件是「X-Trace-Id 可 grep 出跨 6 进程完整链路」，所以 trace id
必须在进程边界上原样传递，而不是每跳重新生成。

格式：00-<32 hex trace-id>-<16 hex parent-id>-<2 hex flags>
"""

from __future__ import annotations

import re
import secrets
from contextvars import ContextVar

TRACEPARENT_RE = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")

_current: ContextVar[str] = ContextVar("traceparent", default="")


def new_traceparent(trace_id: str | None = None, sampled: bool = True) -> str:
    tid = trace_id or secrets.token_hex(16)
    span = secrets.token_hex(8)
    return f"00-{tid}-{span}-{'01' if sampled else '00'}"


def parse(value: str | None) -> tuple[str, str, str] | None:
    """校验并拆解。不合法一律返回 None——上游给了坏值就当没给，不试图修补。"""
    if not value:
        return None
    m = TRACEPARENT_RE.match(value.strip())
    return (m.group(1), m.group(2), m.group(3)) if m else None


def child_of(incoming: str | None) -> str:
    """沿用上游的 trace-id，换一个新的 span-id；上游缺失或非法则新开一条 trace。"""
    parsed = parse(incoming)
    if parsed is None:
        return new_traceparent()
    trace_id, _, flags = parsed
    return f"00-{trace_id}-{secrets.token_hex(8)}-{flags}"


def trace_id_of(traceparent: str) -> str:
    parsed = parse(traceparent)
    return parsed[0] if parsed else ""


def set_current(traceparent: str) -> None:
    _current.set(traceparent)


def current() -> str:
    return _current.get()
