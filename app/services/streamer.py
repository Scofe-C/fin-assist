"""streamer —— Unit 1 是**心跳占位**，没有任何 WS 逻辑。

真实职责（Unit 3）：
  Finnhub WS / Binance WS 长连接 → Redis lp:{instrument_id} + minute_bar
  唯一允许写 lp:* 的进程（01-infra-scheduling.md §4 单写者条款）
  健康语义是 last_tick_age，不是「进程活着」——「连接活着但 90 秒没收到 tick」
  是一种独立故障态，届时本进程的探针要从 hb: 换成 last_tick_age

    python -m app.services.streamer
"""

from __future__ import annotations

import asyncio

from app.services._runloop import run

if __name__ == "__main__":
    asyncio.run(run("streamer"))
