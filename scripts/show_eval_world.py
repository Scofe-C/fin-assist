"""Developer tool: seed an eval world and print what each tool returns in it.

Not a gate. It needs Postgres and Redis, it rolls everything back, and it exists
so a trace can be **authored against facts**. Block 08 section 3.2 argues that a
golden value must be produced by calling the same deterministic service rather
than typed from memory; this is the smallest thing that satisfies that literally.

Why authored rather than harvested. Measured over the 78 `agent_run` rows carrying
an `llm_trace`: 28 at `toolset_version` 6, 19 at 7, 4 at 5, 27 with none recorded,
and **none at all at the current one**. Every one of them was recorded against live
prices -- two report the same portfolio's herfindahl index as 0.16983727 and
0.16987977, minutes apart. A harvested trace gives you the wire format and the
failure *shape*; the numbers in it belong to the afternoon it ran. So a case takes
the shape from a real run and the figures from here.

Stated per version rather than as "at the current version", which is what stood here
and went false with no edit behind it.

    uv run python scripts/show_eval_world.py
    uv run python scripts/show_eval_world.py --world demo-2026-08 --tool get_positions
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402
from redis.asyncio import Redis  # noqa: E402

from app.agent.results import MemoryTurnStore  # noqa: E402
from app.agent.tools.impl import default_registry  # noqa: E402
from evals.harness import seed  # noqa: E402

# The same defaults the contract suite uses, and Redis database 15 for the same
# reason: writing `lp:*` into database 0 would wipe the last prices the streamer
# just wrote on a developer's live stack.
DEFAULT_DB = "postgresql://fin:fin@localhost:5432/fin"
DEFAULT_REDIS = "redis://localhost:6379/15"


async def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--world", default="demo-2026-08")
    ap.add_argument("--tool", action="append", help="repeatable; default is every read tool")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--redis", default=DEFAULT_REDIS)
    args = ap.parse_args(argv[1:])

    wanted = args.tool or ["get_quote", "get_positions", "get_risk_metrics", "get_alert_status"]

    conn = await psycopg.AsyncConnection.connect(args.db, row_factory=dict_row, autocommit=False)
    redis = Redis.from_url(args.redis, decode_responses=True)
    try:
        await redis.flushdb()
        world = await seed(conn, redis, args.world)
        print(f"world {world.id}: user {world.user_id}, now {world.now.isoformat()}")
        print(f"instruments {dict(world.instruments)}\n")

        registry = default_registry(conn, redis, world.user_id, MemoryTurnStore(), now=world.now)
        specs = dict(registry._specs)  # noqa: SLF001 -- a developer tool, not a gate
        for name in wanted:
            spec = specs.get(name)
            if spec is None:
                print(f"-- {name}: not a registered tool")
                continue
            args_for = {"symbols": list(world.instruments)} if name == "get_quote" else {}
            try:
                payload = await spec.handler(args_for)
            except Exception as exc:  # a developer tool reports, it does not raise
                print(f"-- {name} raised {type(exc).__name__}: {exc}")
                continue
            print(f"-- {name}")
            print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True))
            print()
    finally:
        # Never commits. The world exists for the length of this process.
        await conn.rollback()
        await conn.close()
        await redis.flushdb()
        await redis.aclose()
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        # psycopg3 refuses the ProactorEventLoop, which is the default on Windows.
        # Every async script in this directory carries this line; `backfill_reports.py`
        # records what it costs to omit it -- a 30-second PoolTimeout whose traceback
        # names psycopg rather than the missing policy.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    raise SystemExit(asyncio.run(main(sys.argv)))
