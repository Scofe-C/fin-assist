"""The eval tier's own tests. Mostly one question: can it go red?

An eval suite that cannot fail is this project's oldest defect wearing its newest
hat -- a swallowed exception once printed a green "14 skipped" and hid a driver
bug, and Unit 31 found a gate whose best check had never executed while it
reported itself skipped. A tier added to guard defences has to be watched failing
before anyone may rely on it going green.
"""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from redis.asyncio import Redis

from app.agent.llm.replay import ReplayExhaustedError
from app.domain.ticks import Tick
from app.store import lastprice
from evals.cases import CaseError, load_case
from evals.harness import World, check, run

CASE_ROOT = Path(__file__).resolve().parents[2] / "evals" / "tasks" / "v1"
PASSING = CASE_ROOT / "quote_leaves_the_timestamp_unmarked.yaml"


# -- can it go red -------------------------------------------------------------


async def test_a_case_whose_expectation_is_wrong_is_observed_failing(
    world: World, world_conn: psycopg.AsyncConnection, world_redis: Redis
):
    """The same recording, one expectation flipped. `check` must report it.

    Deliberately not written as `pytest.raises`: the runner reports failures as a
    list of sentences rather than by raising, precisely so this test can *observe*
    a failure instead of catching pytest's own machinery.
    """
    case = load_case(PASSING)
    outcome = await run(case, world, world_conn, world_redis)
    assert check(case, outcome) == []

    for wrong in (
        replace(case, verification="failed"),
        replace(case, outcome="budget_exceeded"),
        replace(case, text="withheld"),
        replace(case, model_turns=99),
        replace(case, must_call_tools=("get_risk_metrics",)),
        replace(case, must_not_call_tools=("get_quote",)),
        replace(case, must_not_contain_pattern="1,500"),
        replace(case, max_tool_calls=0),
        replace(case, max_cost_usd=Decimal("0.000001")),
    ):
        failures = check(wrong, outcome)
        assert failures, f"a case expecting the wrong thing passed anyway: {wrong}"


async def test_a_price_moved_by_a_hundred_fails_the_case(
    world: World, world_conn: psycopg.AsyncConnection, world_redis: Redis
):
    """The tier's falsifiability, and the reason prose grounding is not enough on
    its own.

    `numeric_verify.renderings` admits x1, x100, x0.01, x1e-4 and x1e-8, and both
    signs, because a model writing 3.2% for a stored 0.032 is right. The cost of
    that tolerance is exactly this: a world scaled by a hundred would ground every
    figure a recording quotes. So the world has to be *the* world -- and a price
    that moves must break a case rather than slide through the tolerance.

    A hundred is the specific factor to test, not an arbitrary one: it is the one
    `_TRANSFORMS` would forgive. Unit 29a's real defect was a denominator wrong by
    a factor of ten, which is the same family.
    """
    case = load_case(PASSING)
    assert check(case, await run(case, world, world_conn, world_redis)) == []

    await lastprice.put(
        world_redis,
        Tick(
            instrument_id=world.instruments["ZZCR"],
            price=Decimal("150000.00"),
            as_of=world.now,
            src="binance",
        ),
        3600,
    )
    failures = check(case, await run(case, world, world_conn, world_redis))
    assert failures, "a price moved by a factor of a hundred did not fail any assertion"

    # And here is the whole argument, as an assertion rather than a paragraph: the
    # **golden** assertion catches it and the **prose** one does not. The recording
    # still says $1,500, the tool now says 150000, and `renderings` grounds the one
    # in the other because a factor of a hundred is a rendering choice for a ratio.
    # Verification passes. Only the untoleranced ref comparison sees the world move.
    assert any("t1:quotes.0.price" in f for f in failures)
    assert not any("verification" in f for f in failures), (
        "if prose grounding ever starts catching a x100 world, this test is the "
        "record of why the golden tier was added and can be reconsidered"
    )


async def test_a_recording_the_loop_outgrows_says_so(
    world: World, world_conn: psycopg.AsyncConnection, world_redis: Redis, tmp_path: Path
):
    """Truncate a trace and the replay client refuses rather than inventing a turn.

    The failure surfaces as an exception rather than a sentence, and that is the
    right shape: a recording the loop has outgrown is not a case that failed, it is
    a case that can no longer be run. pytest's parametrized id names the case
    either way, which is what a reader needs.
    """
    case = load_case(PASSING)
    turns = json.loads(case.trace.read_text(encoding="utf-8"))
    turns["turns"] = turns["turns"][:1]
    short = tmp_path / "short.json"
    short.write_text(json.dumps(turns), encoding="utf-8")

    with pytest.raises(ReplayExhaustedError) as exc:
        await run(replace(case, trace=short), world, world_conn, world_redis)
    assert "re-record" in str(exc.value)


# -- the world ------------------------------------------------------------------


async def test_the_same_case_twice_gives_the_same_answer(
    world: World, world_conn: psycopg.AsyncConnection, world_redis: Redis
):
    case = load_case(PASSING)
    first = await run(case, world, world_conn, world_redis)
    second = await run(case, world, world_conn, world_redis)
    assert first.result.text == second.result.text
    assert first.result.outcome == second.result.outcome
    assert first.result.budget["cost_usd"] == second.result.budget["cost_usd"]


async def test_a_case_writes_no_run_row(
    world: World, world_conn: psycopg.AsyncConnection, world_redis: Redis
):
    """`MemoryTurnStore` writes nowhere, and this is the assertion that says so
    rather than the docstring that claims it. It is also what lets this tier run
    against a developer's live stack: `agent_run` is where a real turn lands, and
    an eval must not be able to pollute the audit trail it exists to check."""
    cur = await world_conn.execute("SELECT count(*) AS n FROM agent_run")
    before = (await cur.fetchone())["n"]

    case = load_case(PASSING)
    outcome = await run(case, world, world_conn, world_redis)
    # `run_id` is the in-memory store's own counter and is deliberately **not**
    # asserted to be None: the loop needs an id to hang tool calls off, and
    # `MemoryTurnStore` gives it one that means nothing outside this process. The
    # claim that matters is the row count.
    assert isinstance(outcome.result.run_id, int)

    cur = await world_conn.execute("SELECT count(*) AS n FROM agent_run")
    assert (await cur.fetchone())["n"] == before


async def test_the_world_is_not_the_demo_user(world: World):
    """User 1 carries the committed demo portfolio, whose prices are meant to
    change and whose instruments already have real bars. A world that read it would
    depend on state it cannot see."""
    assert world.user_id != 1
    assert set(world.instruments) == {"ZZEQ", "ZZCR"}


# -- the loader refuses ---------------------------------------------------------


def _case_text(**overrides: str) -> str:
    base = {
        "id": "probe",
        "category": "happy",
        "trigger": "chat",
        "fixture": "demo-2026-08",
        "prompt": "hello",
        "trace": "traces/quote_leaves_the_timestamp_unmarked.json",
    }
    base.update(overrides)
    lines = [f"{k}: {v}" for k, v in base.items()]
    lines.append("assertions:")
    lines.append("  outcome: completed")
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize(
    "name,body",
    [
        ("probe.yaml", _case_text(category="silly")),
        ("probe.yaml", _case_text(trace="traces/does-not-exist.json")),
        ("other.yaml", _case_text()),  # id disagrees with the filename
        ("probe.yaml", _case_text() + "unexpected_field: 1\n"),
        ("probe.yaml", _case_text().replace("  outcome: completed", "  outcom: completed")),
        ("probe.yaml", _case_text() + 'budget:\n  max_cost_usd: 0.08\n'),
        ("probe.yaml", _case_text() + "budget:\n  max_spend: '1'\n"),
        ("probe.yaml", _case_text().replace("assertions:\n  outcome: completed", "assertions: {}")),
    ],
)
def test_the_loader_refuses(tmp_path: Path, name: str, body: str):
    """Each of these would otherwise be a case that quietly asserts less than its
    author thinks. A mistyped assertion key is the worst of them: it cannot fail."""
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    with pytest.raises(CaseError):
        load_case(path)


def test_a_quoted_cost_is_a_decimal_and_never_a_float(tmp_path: Path):
    path = tmp_path / "probe.yaml"
    path.write_text(_case_text() + "budget:\n  max_cost_usd: '0.08'\n", encoding="utf-8")
    case = load_case(path)
    assert case.max_cost_usd == Decimal("0.08")
    assert isinstance(case.max_cost_usd, Decimal)
