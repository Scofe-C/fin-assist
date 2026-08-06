"""FastAPI 应用。只读 REST + chat SSE，**不跑任何定时任务**。

Unit 1 只有健康端点。/v1/* 与 SSE 是 Block 03 / 04 的事。

健康契约（本会话新定，需回写 docs/blocks/03-compute-api.md:258）：
  GET /healthz  200 {"status":"ok"}，不查任何依赖 —— liveness
  GET /readyz   依赖全通过 200；否则 503 + application/problem+json，列出失败项
  GET /metrics  推迟到 Unit 2（队列深度、DEFAULT 分区行数要等队列存在才有意义）
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from app.health.readiness import run_all
from app.store.db import close_pool, open_pool
from app.store.redis import close_client, open_client
from app.tracing import child_of, set_current, trace_id_of

PROBLEM_JSON = "application/problem+json"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await open_pool()
    await open_client()
    try:
        yield
    finally:
        await close_client()
        await close_pool()


app = FastAPI(
    title="fin-assist",
    version="0.1.0",
    lifespan=lifespan,
    # 骨架阶段不暴露交互式文档，openapi.json 由门禁脚本生成并提交
    docs_url=None,
    redoc_url=None,
)


@app.middleware("http")
async def traceparent_middleware(request: Request, call_next: Any) -> Response:
    """沿用上游 trace-id，换新 span。骨架验收要靠它 grep 出跨 6 进程的链路。"""
    traceparent = child_of(request.headers.get("traceparent"))
    set_current(traceparent)
    response: Response = await call_next(request)
    response.headers["traceparent"] = traceparent
    response.headers["X-Trace-Id"] = trace_id_of(traceparent)
    return response


def problem(
    status: int, title: str, detail: str, instance: str, **extra: Any
) -> JSONResponse:
    """RFC 9457 application/problem+json（CLAUDE.md Conventions）。"""
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": instance,
    }
    body.update(extra)
    return JSONResponse(status_code=status, content=body, media_type=PROBLEM_JSON)


@app.get("/healthz", summary="liveness：进程活着即 200，不查依赖")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz", summary="readiness：Postgres + Redis + migration head 全通过才 200")
async def readyz() -> Response:
    checks = await run_all()
    failed = [c for c in checks if not c.ok]
    payload = [{"name": c.name, "ok": c.ok, "detail": c.detail} for c in checks]
    if failed:
        return problem(
            status=503,
            title="Service Unavailable",
            detail="；".join(f"{c.name}: {c.detail}" for c in failed),
            instance="/readyz",
            checks=payload,
        )
    return JSONResponse(status_code=200, content={"status": "ready", "checks": payload})
