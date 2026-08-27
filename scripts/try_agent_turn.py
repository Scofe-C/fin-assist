"""Run one real agent turn against the running stack. The first driver.

    uv run python scripts/try_agent_turn.py "how is BTC doing"

THIS IS NOT A GATE. It calls a model, spends free-tier quota and needs Postgres
and Redis up, so it is never added to check_all.py or to CI.

Each driver assembles a `TurnContext` and persists in its own way; this is the
smallest one that is real, so it is where the assembly is written down for the
others to follow.

It runs as the seeded demo user from migration 012, and that is the rule rather
than a convenience: tool results carry holdings and alerts into the prompt. See
ARCHITECTURE.md, "Product boundaries", for whose data may reach which provider.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

# A model answer is not ASCII, and this console is not UTF-8. On a Chinese Windows
# box `sys.stdout` encodes as GBK, so printing an answer containing U+2212 -- the
# true minus sign, which DeepSeek writes where Gemini writes a hyphen -- raised
# `UnicodeEncodeError` from the *reporting* code after a turn had completed,
# verified and committed. A paid-for successful run looked like a crash, and the
# traceback pointed at `print`.
#
# `errors="replace"` rather than a hard switch to UTF-8: a console that cannot
# render a glyph should show a placeholder rather than lose the run report.
for stream in (sys.stdout, sys.stderr):
    with suppress(AttributeError, ValueError):
        stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

from psycopg import AsyncConnection  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402
from redis.asyncio import Redis  # noqa: E402

from app.agent import skills  # noqa: E402
from app.agent.budget import preset_for  # noqa: E402
from app.agent.compaction import estimate_tokens, threshold_for  # noqa: E402
from app.agent.context import EnvironmentContext, ThreadContext  # noqa: E402
from app.agent.core import TurnContext, run_turn  # noqa: E402
from app.agent.llm.factory import build_client  # noqa: E402
from app.agent.prompts import CHAT_SYSTEM_PROMPT, PROMPT_VERSION  # noqa: E402
from app.agent.summarize import compact_context  # noqa: E402
from app.agent.tools.impl import TOOLSET_VERSION, default_registry  # noqa: E402
from app.agent.verification import verify_answer  # noqa: E402
from app.services.agent_runs import PostgresTurnStore  # noqa: E402
from app.settings import get_settings  # noqa: E402
from app.store import agent_runs as run_store  # noqa: E402
from app.tracing import new_traceparent  # noqa: E402

# Seeded by migration 012, and the only user this script may run as.
DEMO_USER = 1


def _host_url(env_name: str, settings_value: str, fallback: str) -> str:
    """Where to reach a service *from the host*, which is not what .env says.

    Inside compose, `DATABASE_URL` names `postgres` and `REDIS_URL` names `redis`;
    neither resolves from a developer's shell. Same answer as
    `tests/contract/conftest.py`: `TEST_DATABASE_URL` / `TEST_REDIS_URL` with a
    localhost default.
    """
    from os import environ
    from urllib.parse import urlsplit

    override = environ.get(env_name)
    if override:
        return override
    # Compose service names, which exist only on the compose network.
    if urlsplit(settings_value).hostname in ("postgres", "redis"):
        return fallback
    return settings_value


async def one_turn(question: str, *, trigger: str) -> int:
    settings = get_settings()
    # The trigger this script was asked for, not a fixed one. It has always parsed
    # `--trigger` and, until Unit 25, built a client that ignored it -- so `--trigger
    # report` ran a report's budget against chat's provider.
    client = build_client(settings, trigger=trigger)

    conn = await AsyncConnection.connect(
        _host_url("TEST_DATABASE_URL", settings.database_url,
                  "postgresql://fin:fin@localhost:5432/fin"),
        row_factory=dict_row,
        autocommit=False,
    )
    redis = Redis.from_url(
        _host_url("TEST_REDIS_URL", settings.redis_url, "redis://localhost:6379/0"),
        # Not optional. `store.lastprice.get` reads `stored["price"]` off the
        # hash, and without decoding the keys come back as bytes -- so the field
        # is missing, the KeyError is caught by the registry as "invalid
        # arguments", and a client bug is reported to the model as its own
        # mistake. `app/store/redis.py` sets this for the same reason.
        decode_responses=True,
    )
    try:
        catalogue = skills.catalogue()
        store = PostgresTurnStore(
            conn,
            user_id=DEMO_USER,
            trigger=trigger,
            trace_id=new_traceparent(),
            prompt_version=PROMPT_VERSION,
            toolset_version=TOOLSET_VERSION,
            skillset_version=catalogue.version,
            # The client's model, not the setting. `LLM_MODEL` is now optional --
            # empty means the provider's default chain -- so reading the setting
            # would write an empty string into the column that says who answered.
            # `client.model` is also the truer answer: it is the model the turn
            # opens with, and a degrade records the rest on `llm_trace`.
            model=client.model,
            model_params=client.model_params,
        )
        # One object, twice: the loop records every call through it and
        # `context_retrieve` reads them back out of it, over the same connection
        # and inside the same transaction. A second connection here would make
        # this turn's own calls invisible to a retrieval.
        registry = default_registry(conn, redis, DEMO_USER, store)

        ctx = TurnContext(
            thread=ThreadContext(
                system_prompt=CHAT_SYSTEM_PROMPT,
                prompt_version=PROMPT_VERSION,
                toolset_version=TOOLSET_VERSION,
                always_skills=catalogue.always,
                skill_index=catalogue.index,
                skillset_version=catalogue.version,
                tool_definitions=registry.definitions(),
                environment=EnvironmentContext(
                    now=datetime.now(UTC),
                    base_currency="USD",
                    timezone="America/New_York",
                ),
                user_message=question,
            ),
            llm=client,
            tools=registry,
            store=store,
            budget_spec=preset_for(trigger),
            trigger=trigger,
            count_tokens=estimate_tokens,
            compact_threshold=threshold_for(client),
            compact=compact_context,
            verify=verify_answer,
        )

        result = await run_turn(ctx)

        # The trace is the client's, not the loop's, so the driver writes it --
        # which is what keeps a provider concept out of the `TurnStore` Protocol.
        if result.run_id is not None:
            await run_store.set_llm_trace(conn, run_id=result.run_id, trace=client.trace)
        await conn.commit()
    except BaseException:
        # Keep whatever the turn managed to record. The connection is not in
        # autocommit, so closing without this discards the open transaction -- the
        # `agent_run` row, every `agent_tool_call`, and any evidence that a turn ran
        # at all. An open row with a NULL outcome says truthfully that it started and
        # never finished. Guarded, because a database fault is one of the ways to
        # arrive here and by then the transaction is already aborted.
        with suppress(Exception):
            await conn.commit()
        raise
    finally:
        await conn.close()
        await redis.aclose()

    _report(result, question)
    return 0 if result.completed else 1


def _report(result, question: str) -> None:
    print(f"\nQ: {question}")
    print(f"\noutcome    : {result.outcome}{'  (partial)' if result.partial else ''}")
    print(f"run_id     : {result.run_id}")
    if result.reason:
        print(f"reason     : {result.reason}")

    verdict = result.verification
    if verdict is None:
        print("verified   : not checked")
    else:
        coverage = verdict.annotation_coverage
        print(
            f"verified   : {'passed' if verdict.passed else 'FAILED'} "
            f"({verdict.numbers_checked} numbers, "
            f"coverage {coverage if coverage is not None else 'n/a'})"
        )
        for finding in verdict.findings:
            print(f"  [{finding.severity}] {finding.claim}: {finding.detail}")

    print(f"tools      : {[call.name for call, _ in result.tool_calls]}")
    print(f"budget     : {result.budget}")

    if result.withheld:
        # Not an empty answer. The prose failed verification and was deliberately
        # not published; the numbers and the rejected text are on the run row.
        print("\nanswer     : WITHHELD -- the prose did not verify and was not published")
    else:
        print(f"\n{result.text}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("question", nargs="?", default="How is BTCUSDT doing today?")
    ap.add_argument("--trigger", default="chat", choices=("chat", "report", "eval"))
    args = ap.parse_args(argv)

    if sys.platform == "win32":
        # psycopg3 cannot run on the ProactorEventLoop, which is the Windows
        # default. `tests/conftest.py` does the same thing for the same reason;
        # a script is a second entry point and inherits the same constraint.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    return asyncio.run(one_turn(args.question, trigger=args.trigger))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
