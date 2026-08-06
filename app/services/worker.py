"""worker -- in Unit 1 this is a heartbeat placeholder with no dequeue logic.

Real responsibilities (from Unit 2):
  Job queue consumer: FOR UPDATE SKIP LOCKED dequeue, the reaper, and
  re-validating the payload after dequeue (never trust the shape you enqueued
  -- a version bump makes old payloads incompatible).
  Enqueues evaluate_alerts every minute -- enqueues rather than runs it
  directly, so the idempotency key does the deduplication.
  Also: outbox sender, poller (v1 does Frankfurter only), alert_engine, agent
  runs.

    python -m app.services.worker
"""

from __future__ import annotations

import asyncio

from app.services._runloop import run

if __name__ == "__main__":
    asyncio.run(run("worker"))
