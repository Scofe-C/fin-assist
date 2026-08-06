"""结构化日志。

CLAUDE.md：stdlib logging > print；JSON structured for prod；no secrets in logs。

每条日志带 trace_id。骨架的验收条件是「X-Trace-Id 可 grep 出跨 6 进程完整链路」，
所以 trace_id 必须是顶层字段而不是埋在消息文本里——埋在文本里就 grep 不出结构。
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

from app.tracing import current, trace_id_of

_RESERVED = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "trace_id": trace_id_of(current()),
        }
        for k, v in record.__dict__.items():
            if k not in _RESERVED:
                payload[k] = v
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
