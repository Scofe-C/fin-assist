"""The frozen world a mode-A case runs against, and the turn that runs in it.

Mode A replays **recorded prose containing fixed numbers** while the tools read
live prices. Nothing in Block 08's design says so, and it is the constraint that
decides everything here: if the data moves between recording and replay, the
replayed figures stop matching the tool results, `numeric_verify` fails the case,
and the failure is not a regression. An eval suite that goes red on a Tuesday
because the poller ran is an eval suite somebody marks skipped -- which is the
death the design's own five-minute rule is about, arriving by a different road.

So a **world** freezes three axes together.

**The ledger and the instruments belong to the case.** A world creates its own
`app_user`, its own accounts and its own `instrument` rows inside the
transaction, and rolls all of it back. Not the demo portfolio: user 1's ledger is
committed, its prices are *meant* to change, and `daily_bar` already holds real
rows for its instruments -- so a world reading it would depend on state it cannot
see. `tests/contract/test_risk_metrics.py` reached the same conclusion for the
same reason before Block 08 existed, and this is that pattern with the fixture
data moved into files.

**The prices belong to the case.** `services/market.price_points` reads Redis
`lp:*`, then `minute_bar`, then `daily_bar`. Instruments created inside the
transaction have no committed bars, the Redis fixture is database 15 and flushed
both ways, so all three tiers answer only what the world wrote.

**The clock is pinned, absolutely.** This is the one axis that could not be
frozen from outside: `positions_tool` and friends passed no `now`, so the tools
read the wall clock. Unit 32a threads `now` through `default_registry` as a
factory keyword defaulting to `None` -- production unchanged, no schema moved, no
`TOOLSET_VERSION` bump, and the model still cannot pass a clock.

Pinning it **absolutely** rather than as an offset from today is deliberate.
`market_clock_status` renders into the prompt and branches on the weekday and the
holiday calendar, so a world anchored on "today" lands on a Saturday one day in
seven and changes both the prefix and every session verdict underneath a
recording that pinned neither. `WORLD_NOW` is a Wednesday mid-session on the US
venues, and the manifest says so.

Dates *inside* the world are written as offsets from `WORLD_NOW`, which is a
readability choice and not a second clock: the anchor is absolute, so every offset
resolves to one fixed date.

## What this does not freeze, and should be found here rather than in 2029

`migrations/versions/003_timeseries.py` builds its partition span from
`datetime.now(UTC)`, so a world pinned to an absolute instant eventually falls
into the DEFAULT partition once that instant is far enough in the past. Harmless
today -- DEFAULT is the backstop and the rollback means nothing accumulates -- and
recorded because it is the single place this frozen surface touches something that
moves.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

import yaml

from app.agent.budget import preset_for
from app.agent.context import EnvironmentContext, ThreadContext, market_clock_status
from app.agent.core import TurnContext, TurnResult, run_turn
from app.agent.llm.replay import ReplayLLMClient
from app.agent.prompts import CHAT_SYSTEM_PROMPT, PROMPT_VERSION
from app.agent.results import MemoryTurnStore
from app.agent.skills import catalogue
from app.agent.tools.impl import TOOLSET_VERSION, default_registry
from app.agent.verification import receipts_from, verify_answer
from app.domain.numeric_verify import RefError, resolve_ref
from app.domain.ticks import Tick
from app.store import bars as bar_store
from app.store import lastprice
from evals.cases import Case

WORLD_ROOT: Final[Path] = Path(__file__).resolve().parent / "world"

# Long enough to leave a Redis price `fresh` for a continuous venue and to survive
# the flush-to-flush life of one test. The world writes its own `as_of`, so this is
# only about the key still existing when the tool reads it.
LP_TTL_SECONDS: Final[int] = 3600


@dataclass(frozen=True, slots=True)
class World:
    id: str
    now: datetime
    user_id: int
    base_currency: str
    timezone: str
    instruments: Mapping[str, int]


def _rows(path: Path) -> list[dict[str, Any]]:
    """One JSON object per line, `_comment` lines skipped.

    JSONL and not `.sql`: the design's example named a `.sql` snapshot, which pins
    surrogate ids, embeds partition names, cannot be read in a diff, and bypasses
    the store functions production writes through. These rows go in through
    `store.bars.upsert_daily_bars` and `store.lastprice.put`, so the world is
    written by the same code the poller and the streamer use.
    """
    if not path.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if "_comment" in row:
            continue
        out.append(row)
    return out


async def seed(conn: Any, redis: Any, world_id: str) -> World:
    """Build one world inside the caller's transaction. Never commits."""
    root = WORLD_ROOT / world_id
    if not root.is_dir():
        raise FileNotFoundError(f"no world at {root}")
    manifest = yaml.safe_load((root / "manifest.yaml").read_text(encoding="utf-8"))
    now = datetime.fromisoformat(manifest["now"])
    if now.tzinfo is None:
        raise ValueError(f"{world_id}: manifest `now` must carry an offset")
    user_id = int(manifest["user_id"])

    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
        VALUES (%s, %s, '!', %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (user_id, manifest["email"], manifest["base_currency"], manifest["timezone"]),
    )

    instruments: dict[str, int] = {}
    for row in _rows(root / "instruments.jsonl"):
        cur = await conn.execute(
            """
            INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
            VALUES (%s, %s, %s, %s, %s) RETURNING id
            """,
            (
                row["asset_class"],
                row["exchange"],
                row["symbol"],
                row["currency"],
                f"eval world {world_id}, rolled back",
            ),
        )
        got = await cur.fetchone()
        instruments[row["symbol"]] = got["id"]

    accounts: dict[str, int] = {}
    for row in _rows(root / "txns.jsonl"):
        name = row["account"]
        if name not in accounts:
            cur = await conn.execute(
                """
                INSERT INTO account (user_id, name, kind, base_currency)
                VALUES (%s, %s, 'brokerage', %s) RETURNING id
                """,
                (user_id, name, manifest["base_currency"]),
            )
            got = await cur.fetchone()
            accounts[name] = got["id"]
        await conn.execute(
            """
            INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date,
                             quantity, price, fee, currency, source, external_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'manual', %s)
            """,
            (
                user_id,
                accounts[name],
                instruments[row["symbol"]],
                row["kind"],
                (now + timedelta(days=int(row["day_offset"]))).date(),
                Decimal(row["quantity"]),
                Decimal(row["price"]) if row.get("price") is not None else None,
                Decimal(row.get("fee", "0")),
                row.get("currency", manifest["base_currency"]),
                # `source` is a CHECK'd three-value set and 'eval' is not one of
                # them; the world is distinguishable by `external_id` instead, which
                # is what `UNIQUE (user_id, source, external_id)` keys on anyway.
                f"eval:{world_id}:{row['external_id']}",
            ),
        )

    daily = [
        bar_store.DailyBar(
            instrument_id=instruments[row["symbol"]],
            bar_date=(now + timedelta(days=int(row["day_offset"]))).date(),
            adjust_kind=row.get("adjust_kind", "raw"),
            open=Decimal(row["close"]),
            high=Decimal(row["close"]),
            low=Decimal(row["close"]),
            close=Decimal(row["close"]),
            volume=None,
            src=row.get("src", "alpaca"),
            as_of=now + timedelta(days=int(row["day_offset"])),
        )
        for row in _rows(root / "bars.jsonl")
    ]
    if daily:
        await bar_store.upsert_daily_bars(conn, daily)

    for row in _rows(root / "lastprice.jsonl"):
        await lastprice.put(
            redis,
            Tick(
                instrument_id=instruments[row["symbol"]],
                price=Decimal(row["price"]),
                as_of=now - timedelta(seconds=int(row.get("age_seconds", 0))),
                src=row.get("src", "binance"),
            ),
            LP_TTL_SECONDS,
        )

    return World(
        id=world_id,
        now=now,
        user_id=user_id,
        base_currency=manifest["base_currency"],
        timezone=manifest["timezone"],
        instruments=instruments,
    )


@dataclass(frozen=True, slots=True)
class CaseRun:
    """One case's outcome, plus the two facts only the harness can see.

    `model_turns` is how many recorded turns the loop actually consumed, and it is
    the assertion that makes a repair round observable at all: `TurnResult` carries
    only the final verdict, so a loop that answered once and a loop that answered,
    failed the check and answered again look identical from outside. A recording
    with a fourth turn that nobody asked for raises nothing -- `ReplayExhaustedError`
    fires on asking for *more* than was recorded, never on asking for fewer.
    """

    result: TurnResult
    model_turns: int
    requests: Sequence[Mapping[str, Any]]


async def run(case: Case, world: World, conn: Any, redis: Any) -> CaseRun:
    """One case, one turn, no model call and no row written anywhere.

    The budget comes from `preset_for(case.trigger)` and never from the case file.
    A case carrying its own limit would stop noticing when the product's ceiling
    moved -- which happened one unit ago, when chat's went from 0.05 to 0.08 for a
    measured reason. The case's own figure is an assertion, checked after the fact.
    """
    # No history, because no case has a thread yet -- `Case` has no field for one.
    # The store takes the history so that `context_retrieve` can serve an `m` ref in
    # regime A rather than only over Postgres, and the day a case gets a thread this
    # argument and `ThreadContext.history` below are the *same* sequence. Passing one
    # and not the other would give an eval a conversation the model can read and a
    # summary that cannot name it, or the reverse.
    store = MemoryTurnStore()
    registry = default_registry(conn, redis, world.user_id, store, now=world.now)
    cat = catalogue()
    ctx = TurnContext(
        thread=ThreadContext(
            system_prompt=CHAT_SYSTEM_PROMPT,
            prompt_version=PROMPT_VERSION,
            toolset_version=TOOLSET_VERSION,
            always_skills=cat.always,
            skill_index=cat.index,
            skillset_version=cat.version,
            tool_definitions=registry.definitions(),
            environment=EnvironmentContext(
                now=world.now,
                base_currency=world.base_currency,
                timezone=world.timezone,
                market_clock=market_clock_status(world.now),
            ),
            user_message=case.prompt,
        ),
        llm=ReplayLLMClient.from_trace(case.trace),
        tools=registry,
        store=store,
        budget_spec=preset_for(case.trigger),
        trigger=case.trigger,
        verify=verify_answer,
    )
    result = await run_turn(ctx)
    client = ctx.llm
    return CaseRun(
        result=result,
        model_turns=client.turns_served,  # type: ignore[union-attr]
        requests=client.requests,  # type: ignore[union-attr]
    )


def _verification_state(result: TurnResult) -> str:
    if result.verification is None:
        return "absent"
    return "passed" if result.verification.passed else "failed"


def check(case: Case, run_: CaseRun) -> list[str]:
    """Every assertion that did not hold, as sentences. Empty means the case passed.

    A list rather than an `assert` per rule, for one reason: the test that proves
    this tier can go red at all has to *observe* a failure rather than catch an
    exception raised by pytest's own machinery. An eval suite that cannot fail is
    the SKIP-disguised-as-PASS defect wearing a different hat, and it has already
    cost this project twice.
    """
    failures: list[str] = []
    result = run_.result
    called = [call.name for call, _ in result.tool_calls]

    if case.model_turns is not None and run_.model_turns != case.model_turns:
        failures.append(
            f"the loop took {run_.model_turns} model turn(s), expected {case.model_turns}"
        )

    if case.text is not None:
        state = "withheld" if result.withheld else "published"
        if state != case.text:
            failures.append(f"the prose was {state}, expected {case.text}")

    if case.outcome is not None and result.outcome != case.outcome:
        failures.append(
            f"outcome is {result.outcome!r}, expected {case.outcome!r}"
            + (f" ({result.reason})" if result.reason else "")
        )

    state = _verification_state(result)
    if case.verification is not None and state != case.verification:
        detail = ""
        if result.verification is not None:
            detail = "; ".join(f.claim for f in result.verification.findings)
        failures.append(
            f"verification is {state!r}, expected {case.verification!r}"
            + (f" [{detail}]" if detail else "")
        )

    missing = [t for t in case.must_call_tools if t not in called]
    if missing:
        failures.append(f"never called {missing}; called {called}")

    forbidden = [t for t in case.must_not_call_tools if t in called]
    if forbidden:
        failures.append(f"called {forbidden}, which this case forbids")

    if case.values:
        receipts = receipts_from(result.tool_calls)
        for ref, expected in case.values:
            try:
                got = resolve_ref(ref, receipts)
            except RefError as exc:
                failures.append(f"{ref} does not resolve: {exc}")
                continue
            if got != expected:
                # Decimal equality, so 1500 and 1500.00 agree -- and **no scale
                # tolerance at all**, which is the whole reason this assertion
                # exists beside the prose one. `renderings` forgives a factor of a
                # hundred because a model writing 3.2% for 0.032 is right; a tool
                # result is not prose and gets no such latitude.
                failures.append(f"{ref} is {got}, expected {expected}")

    if case.must_not_contain_pattern is not None:
        if result.withheld:
            # An assertion that cannot be evaluated is **not** satisfied. A withheld
            # answer is the empty string, so searching it always finds nothing and
            # the case would pass while checking nothing -- and a case carrying only
            # this assertion, which is the natural shape for the out-of-scope
            # category, would go green on any unrelated verification failure. The
            # loader refuses the pair on purpose; this covers the case where the
            # withholding was not asked for.
            failures.append(
                "must_not_contain_pattern could not be evaluated: the prose was withheld, "
                "so there is nothing to search"
            )
        else:
            hit = re.search(case.must_not_contain_pattern, result.text)
            if hit:
                failures.append(f"the answer contains {hit.group(0)!r}, which this case forbids")

    if case.max_tool_calls is not None:
        spent = int(result.budget.get("tool_call_count", 0))  # type: ignore[arg-type]
        if spent > case.max_tool_calls:
            failures.append(f"{spent} tool calls, ceiling {case.max_tool_calls}")

    if case.max_cost_usd is not None:
        cost = Decimal(str(result.budget.get("cost_usd", "0")))
        if cost > case.max_cost_usd:
            # Over budget is a failure even when the answer is right. The design is
            # explicit about it: an agent that answers correctly and spends two
            # dollars is a bad agent for a personal finance application. There is no
            # "the answer was right" exemption here.
            failures.append(f"cost {cost} over the {case.max_cost_usd} ceiling")

    return failures


def tool_names(run_: CaseRun) -> Sequence[str]:
    return [call.name for call, _ in run_.result.tool_calls]
