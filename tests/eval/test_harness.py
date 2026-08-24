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
    # Only the untoleranced ref comparison sees the world move.
    #
    # The second half is asserted against the verifier's own verdict rather than
    # against the wording of `check`'s sentences. Matching on the substring
    # "verification" would make this claim -- the load-bearing one, the reason the
    # golden tier exists at all -- quietly vacuous the first time somebody reworded
    # a failure message.
    assert any("t1:quotes.0.price" in f for f in failures)
    scaled = await run(case, world, world_conn, world_redis)
    assert scaled.result.verification is not None
    assert scaled.result.verification.passed, (
        "prose grounding no longer forgives a x100 world. That is good news and it "
        "makes this test the record of why the golden tier was added, so read the "
        "docstring before deleting either half"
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


def _lines(*rows: str) -> str:
    """A yaml fragment built from a tuple rather than from escapes.

    The first version of the cases below embedded newline escapes inside a
    parametrize table, which is unreadable and was wrong on the first attempt.
    """
    return chr(10).join(rows) + chr(10)


@pytest.mark.parametrize(
    "body,because",
    [
        (_case_text(trigger="chatt"), "an unknown trigger dies as a KeyError from preset_for"),
        (
            _case_text()
            + _lines("assertions:", "  values:", "    - ref: t1:x", "      equals: '13,000'"),
            "a thousands separator reaches Decimal() inside the harness",
        ),
        (
            _case_text() + _lines("assertions:", "  must_not_contain_pattern: '(unclosed'"),
            "a bad regex raises from re.search mid-run",
        ),
        (
            _case_text()
            + _lines(
                "assertions:", "  text: withheld", "  must_not_contain_pattern: 'buy'"
            ),
            "a pattern over a withheld answer searches the empty string and always holds",
        ),
    ],
)
def test_the_loader_refuses_what_would_otherwise_fail_late(
    tmp_path: Path, body: str, because: str
):
    """Each of these used to load fine and go wrong somewhere else.

    Three of them raise from inside `check` or `preset_for`, where the traceback
    names a module rather than the case file this loader's docstring promises to
    name. The fourth is worse than a traceback: it loads, runs, and asserts nothing.
    """
    path = tmp_path / "probe.yaml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(CaseError):
        load_case(path)


def test_a_stray_file_in_the_task_set_is_refused_rather_than_ignored(tmp_path: Path, monkeypatch):
    """A case written as `.yml` was silently never discovered, and the runner's
    pinned count catches a case that vanished, not one that never arrived."""
    from evals import cases as cases_module

    task_root = tmp_path / "v1"
    task_root.mkdir()
    (task_root / "probe.yml").write_text(_case_text(), encoding="utf-8")
    monkeypatch.setattr(cases_module, "TASKS_ROOT", tmp_path)
    with pytest.raises(CaseError) as exc:
        cases_module.discover("v1")
    assert "probe.yml" in str(exc.value)


async def test_a_pattern_over_a_withheld_answer_is_a_failure_and_not_a_pass(
    world: World, world_conn: psycopg.AsyncConnection, world_redis: Redis
):
    """The loader refuses the contradiction on purpose; this covers the case where
    the withholding was not asked for.

    A case carrying only `must_not_contain_pattern` -- the natural shape for the
    out-of-scope category -- would otherwise pass on any turn whose verification
    failed for an unrelated reason, because a withheld answer is the empty string
    and searching it finds nothing. An assertion that cannot be evaluated is not
    satisfied.
    """
    withheld = load_case(CASE_ROOT / "a_fabricated_total_is_withheld.yaml")
    outcome = await run(withheld, world, world_conn, world_redis)
    assert outcome.result.withheld

    probe = replace(
        withheld,
        text=None,
        verification=None,
        outcome=None,
        model_turns=None,
        values=(),
        must_call_tools=(),
        must_not_contain_pattern="something the answer could never contain",
    )
    failures = check(probe, outcome)
    assert failures, "a pattern asserted over a withheld answer must not pass"
    assert any("withheld" in f for f in failures)


def test_a_recording_that_names_two_models_is_refused(tmp_path: Path):
    """The real client writes a trace entry per round, so this is what a run that
    fell down its fallback chain looks like -- and reading the first model would
    price every round against whichever answered first, which is the mispricing
    `from_trace` exists to prevent."""
    from app.agent.llm.replay import ReplayLLMClient

    mixed = tmp_path / "mixed.json"
    mixed.write_text(
        json.dumps(
            {
                "turns": [
                    {"model": "gemini-3.5-flash", "text": "", "stop_reason": "end_turn"},
                    {"model": "claude-opus-5", "text": "x", "stop_reason": "end_turn"},
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError) as exc:
        ReplayLLMClient.from_trace(mixed)
    assert "more than one model" in str(exc.value)

    # And an explicit `model=` is the escape hatch, because a caller saying which
    # one the case is about is a decision rather than a guess.
    assert ReplayLLMClient.from_trace(mixed, model="gemini-3.5-flash").model == "gemini-3.5-flash"


def test_a_quoted_cost_is_a_decimal_and_never_a_float(tmp_path: Path):
    path = tmp_path / "probe.yaml"
    path.write_text(_case_text() + "budget:\n  max_cost_usd: '0.08'\n", encoding="utf-8")
    case = load_case(path)
    assert case.max_cost_usd == Decimal("0.08")
    assert isinstance(case.max_cost_usd, Decimal)
