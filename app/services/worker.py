"""worker —— Unit 1 是**心跳占位**，没有任何出队逻辑。

真实职责（Unit 2 起）：
  job queue 消费者：FOR UPDATE SKIP LOCKED 出队、reaper、出队后重新校验 payload
  每分钟入队 evaluate_alerts（入队而非直接执行，靠 idempotency_key 去重）
  outbox sender、poller（v1 只做 Frankfurter）、alert_engine、agent run

    python -m app.services.worker
"""

from __future__ import annotations

import asyncio

from app.services._runloop import run

if __name__ == "__main__":
    asyncio.run(run("worker"))
