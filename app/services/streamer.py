"""streamer -- in Unit 1/2 this is a heartbeat placeholder with no WS logic.

Real responsibilities (Unit 3):
  Finnhub WS and Binance WS long connections -> Redis lp:{instrument_id} and
  minute_bar. The only process allowed to write lp:* (the single-writer clause
  in Block 01 section 4).

  Its health semantics are last_tick_age, not "the process is alive" --
  "connected but no tick for 90 seconds" is a distinct failure mode, so at that
  point this process's probe moves off the plain hb: heartbeat.

    python -m app.services.streamer
"""

from __future__ import annotations

import asyncio

from app.services._runloop import run

if __name__ == "__main__":
    asyncio.run(run("streamer"))
