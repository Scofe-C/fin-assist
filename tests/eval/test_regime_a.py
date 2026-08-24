"""Regime 3, replay mode A: every golden case, one test each.

Real tools, real context assembly, real budget arithmetic, real verification, and
a model that only replays what a model once said. This is the tier `ci.yml`'s
header has been waiting for, and Block 08 section 3's argument for it is that
`temperature=0` does not give determinism -- so reproducibility has to come from
holding the model still rather than from asking it to behave.

Its own directory rather than a file inside `tests/contract/`, for a reason this
project has paid for twice: if the eval tier hides inside `pytest tests/contract`,
an unreachable service reports one SKIP for the whole suite and the absence of the
eval tier is invisible. A tier that cannot be seen to have not run is a tier that
will one day not run.

Parametrized rather than a loop, so a red case prints its own id:
`test_case[an_ordinal_off_by_one_is_repaired]` sends the reader to one file.
"""

from __future__ import annotations

import psycopg
import pytest
from redis.asyncio import Redis

from evals.cases import Case, discover
from evals.harness import World, check, run

CASES = discover()


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
async def test_case(
    case: Case, world: World, world_conn: psycopg.AsyncConnection, world_redis: Redis
) -> None:
    assert case.fixture == world.id, (
        f"{case.id} asks for world {case.fixture!r}; this module seeds {world.id!r}. "
        "A second world is a second fixture, not a second value in this file."
    )
    outcome = await run(case, world, world_conn, world_redis)
    failures = check(case, outcome)
    assert not failures, f"{case.id}: " + "; ".join(failures)


def test_the_task_set_is_not_empty_and_every_category_is_named():
    """A parametrized test over zero cases passes silently, which is this project's
    oldest failure shape wearing its newest hat. The count is pinned so that a case
    file which stopped being discovered fails here rather than vanishing."""
    assert len(CASES) == 3, f"expected 3 cases, discovered {[c.id for c in CASES]}"
    assert {c.category for c in CASES} <= {"happy", "hard", "adversarial", "out_of_scope"}
    assert any(c.category == "adversarial" for c in CASES), (
        "an eval set with no adversarial case guards no defence"
    )
