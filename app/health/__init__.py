"""健康语义。

web-api 用 HTTP（/healthz liveness、/readyz readiness）。
streamer / worker 是长驻循环，没有 HTTP 面，用 exec 探针：
    python -m app.health.probe streamer|worker
理由：不给这两个进程加 HTTP 服务器，内存预算不变；而且
01-infra-scheduling.md §1 把 streamer 独立成进程的理由之一就是不想让它掺 HTTP。
"""
