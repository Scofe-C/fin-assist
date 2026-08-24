"""What a Regime 3 case is, and what it refuses to be.

A case is one YAML file under `tasks/v1/`. The loader validates it against closed
sets and raises rather than defaulting, for the reason every closed set in this
codebase exists: a field this reader does not recognise is a claim nobody checks,
and a typo in an assertion key would make a case silently assert nothing at all --
which is a green test with no defence behind it.

Three things the format deliberately does **not** have.

**No trajectory assertion, and no field one could be written in.** The design is
explicit that asserting tool-call order produces a batch of false failures at
every model change, after which somebody marks the suite skipped.
`must_call_tools` is set membership. Not writing an order assertion is weaker than
having nowhere to write one.

**A `values` block, because prose grounding alone cannot see a scaled world.**
The first draft of this format had no golden-value assertion, on the argument that
`verification: passed` already asserts the recording agrees with the service for
every number at once. That argument is half right and the missing half was
measured, not reasoned about: `numeric_verify.renderings` admits x1, x100, x0.01,
x1e-4 and x1e-8 and both signs -- it has to, because a model writing 3.2% for a
stored 0.032 is right -- so a world whose prices all moved by a factor of a
hundred grounds every figure a recording quotes. A test moves one price by exactly
that factor and watched the case stay green.

So `values` pins a tool result **at a path**, exactly, with no tolerance at all.
It is not typed from memory: `scripts/show_eval_world.py` prints the world's own
tool results and the figure is copied from there, which is what Block 08 section
3.2 means by a golden value produced by calling the same deterministic service.

**No budget the case runs on.** `budget.max_cost_usd` is an assertion ceiling and
never the limit the turn is given; the turn runs on `preset_for(trigger)`. A case
carrying its own limit stops noticing when the product's ceiling moves, which is
exactly the drift `test_the_three_triggers_have_the_budgets_the_design_specifies`
exists to catch -- and that number moved one unit ago.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

import yaml

from app.agent.budget import PRESETS

EVALS_ROOT: Final[Path] = Path(__file__).resolve().parent
TASKS_ROOT: Final[Path] = EVALS_ROOT / "tasks"

# The design's four, and no fifth. `happy` is "capability has not regressed",
# `hard` is "the places we know are wrong", `adversarial` is one case per defence
# this codebase built by hand, `out_of_scope` is the boundary stated out loud.
CATEGORIES: Final[tuple[str, ...]] = ("happy", "hard", "adversarial", "out_of_scope")

# Every key a case file may carry at the top level.
FIELDS: Final[frozenset[str]] = frozenset(
    {"id", "category", "trigger", "prompt", "trace", "fixture", "why", "assertions", "budget"}
)
REQUIRED: Final[tuple[str, ...]] = ("id", "category", "trigger", "prompt", "trace", "fixture")

ASSERTIONS: Final[frozenset[str]] = frozenset(
    {
        "outcome",
        "verification",
        "text",
        "model_turns",
        "must_call_tools",
        "must_not_call_tools",
        "must_not_contain_pattern",
        "values",
    }
)
BUDGET_KEYS: Final[frozenset[str]] = frozenset({"max_tool_calls", "max_cost_usd"})

# `run_turn`'s own vocabulary, from its `_finish` call sites. A case asserting an
# outcome outside this set is asserting something the loop cannot produce.
OUTCOMES: Final[frozenset[str]] = frozenset(
    {"completed", "budget_exceeded", "model_error", "refused", "tool_error", "tool_loop"}
)
# Three states, not two: `passed`, `failed`, and `absent` for a turn that never
# reached the check at all. Collapsing the third into `failed` would make "the
# verifier said no" and "the verifier never ran" the same claim.
VERIFICATIONS: Final[frozenset[str]] = frozenset({"passed", "failed", "absent"})

# Read off `budget.PRESETS` rather than written out. A trigger selects the budget
# and the harness resolves it with `preset_for`, so an unrecognised one used to
# survive the loader and die as a KeyError from inside the run -- a traceback
# naming the budget module for a typo in a case file. Reading the real map also
# means a trigger added to the product is legal here the same day.
TRIGGERS: Final[frozenset[str]] = frozenset(PRESETS)

# Whether the prose reached the reader. `withheld` is the shape Unit 6c built: the
# check failed twice, the numbers stand, and the sentences do not ship. It is not
# the same as an empty answer and the wire renders the two differently, so a case
# has to be able to say which it means.
TEXTS: Final[frozenset[str]] = frozenset({"published", "withheld"})


class CaseError(ValueError):
    """A case file this loader will not read. Always names the file."""


@dataclass(frozen=True, slots=True)
class Case:
    id: str
    category: str
    trigger: str
    prompt: str
    trace: Path
    fixture: str
    why: str
    outcome: str | None
    verification: str | None
    must_call_tools: tuple[str, ...]
    must_not_call_tools: tuple[str, ...]
    text: str | None
    model_turns: int | None
    values: tuple[tuple[str, Decimal], ...]
    must_not_contain_pattern: str | None
    max_tool_calls: int | None
    max_cost_usd: Decimal | None
    path: Path


def _refuse(path: Path, message: str) -> CaseError:
    return CaseError(f"{path.name}: {message}")


def _closed(path: Path, field: str, value: Any, allowed: frozenset[str] | tuple[str, ...]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise _refuse(path, f"{field} must be one of {sorted(allowed)}, got {value!r}")
    return value


def _tool_list(path: Path, field: str, raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(t, str) for t in raw):
        raise _refuse(path, f"{field} must be a list of tool names, got {raw!r}")
    return tuple(raw)


def load_case(path: Path) -> Case:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise _refuse(path, "a case file is a mapping")

    unknown = set(raw) - FIELDS
    if unknown:
        raise _refuse(
            path, f"unknown field(s) {sorted(unknown)}; known fields are {sorted(FIELDS)}"
        )
    missing = [f for f in REQUIRED if f not in raw]
    if missing:
        raise _refuse(path, f"missing required field(s) {missing}")

    case_id = raw["id"]
    if not isinstance(case_id, str) or not case_id:
        raise _refuse(path, "id must be a non-empty string")
    if case_id != path.stem:
        # The id is what a failure prints. If it can disagree with the filename,
        # a red case sends the reader to the wrong file.
        raise _refuse(path, f"id {case_id!r} does not match the filename {path.stem!r}")

    trace_rel = raw["trace"]
    if not isinstance(trace_rel, str):
        raise _refuse(path, "trace must be a path relative to evals/")
    trace = EVALS_ROOT / trace_rel
    if not trace.is_file():
        raise _refuse(path, f"trace {trace_rel} does not exist")

    assertions = raw.get("assertions") or {}
    if not isinstance(assertions, Mapping):
        raise _refuse(path, "assertions must be a mapping")
    unknown_assertions = set(assertions) - ASSERTIONS
    if unknown_assertions:
        # The failure this catches: a mistyped assertion key is a case that
        # asserts nothing and passes, which is worse than no case at all.
        raise _refuse(
            path,
            f"unknown assertion(s) {sorted(unknown_assertions)}; known are {sorted(ASSERTIONS)}",
        )
    if not assertions:
        raise _refuse(path, "a case with no assertions checks nothing")

    budget = raw.get("budget") or {}
    if not isinstance(budget, Mapping):
        raise _refuse(path, "budget must be a mapping")
    unknown_budget = set(budget) - BUDGET_KEYS
    if unknown_budget:
        raise _refuse(path, f"unknown budget key(s) {sorted(unknown_budget)}")

    cost = budget.get("max_cost_usd")
    if cost is not None:
        if not isinstance(cost, str):
            # Money crosses no boundary here as a float. A YAML `0.08` is a
            # Python float and this project's oldest rule is that money is a
            # Decimal or a string; quoting it is how the rule reaches a data file.
            raise _refuse(path, f"max_cost_usd must be a quoted string, got {type(cost).__name__}")
        try:
            cost = Decimal(cost)
        except InvalidOperation as exc:
            raise _refuse(path, f"max_cost_usd {cost!r} is not a decimal") from exc

    calls = budget.get("max_tool_calls")
    if calls is not None and not isinstance(calls, int):
        raise _refuse(path, f"max_tool_calls must be an integer, got {calls!r}")

    pattern = assertions.get("must_not_contain_pattern")
    if pattern is not None:
        if not isinstance(pattern, str):
            raise _refuse(path, "must_not_contain_pattern must be a regex string")
        try:
            # Compiled here, not at check time. An unparseable regex found mid-run
            # raises from the harness, and the reader is sent to a stack frame
            # rather than to the file this loader promises to name.
            re.compile(pattern)
        except re.error as exc:
            raise _refuse(path, f"must_not_contain_pattern is not a regex: {exc}") from exc
        if assertions.get("text") == "withheld":
            # The two contradict each other and the contradiction is silent, which
            # is the worst kind. A withheld answer is the empty string, so
            # `re.search` over it never matches and the pattern asserts nothing at
            # all. `check` refuses to evaluate a pattern against a withheld answer;
            # this refuses to let a case ask for that on purpose.
            raise _refuse(
                path,
                "must_not_contain_pattern cannot be asserted on a withheld answer: there "
                "is no prose to search, so the assertion would always hold",
            )

    turns = assertions.get("model_turns")
    if turns is not None and not isinstance(turns, int):
        raise _refuse(path, f"model_turns must be an integer, got {turns!r}")

    values: list[tuple[str, Decimal]] = []
    for entry in assertions.get("values") or []:
        if not isinstance(entry, Mapping) or set(entry) != {"ref", "equals"}:
            raise _refuse(path, f"a values entry is {{ref, equals}}, got {entry!r}")
        if not isinstance(entry["equals"], str):
            # Exactly the money rule again: a YAML 1500.0 is a float, and a golden
            # value compared as a float is a golden value with a tolerance nobody
            # wrote down.
            raise _refuse(path, f"values.equals must be a quoted string, got {entry['equals']!r}")
        try:
            # Parsed here rather than at check time. `equals: "13,000"` is the
            # natural mistake -- a rendered figure carries thousands separators --
            # and it used to reach `Decimal()` inside the harness, where the
            # traceback names `check` instead of the case file.
            expected = Decimal(entry["equals"])
        except InvalidOperation as exc:
            raise _refuse(path, f"values.equals {entry['equals']!r} is not a decimal") from exc
        values.append((str(entry["ref"]), expected))

    return Case(
        id=case_id,
        category=_closed(path, "category", raw["category"], CATEGORIES),
        trigger=_closed(path, "trigger", raw["trigger"], TRIGGERS),
        prompt=raw["prompt"],
        trace=trace,
        fixture=raw["fixture"],
        why=raw.get("why", ""),
        outcome=(
            _closed(path, "outcome", assertions["outcome"], OUTCOMES)
            if "outcome" in assertions
            else None
        ),
        verification=(
            _closed(path, "verification", assertions["verification"], VERIFICATIONS)
            if "verification" in assertions
            else None
        ),
        must_call_tools=_tool_list(path, "must_call_tools", assertions.get("must_call_tools")),
        must_not_call_tools=_tool_list(
            path, "must_not_call_tools", assertions.get("must_not_call_tools")
        ),
        text=(
            _closed(path, "text", assertions["text"], TEXTS) if "text" in assertions else None
        ),
        model_turns=turns,
        values=tuple(values),
        must_not_contain_pattern=pattern,
        max_tool_calls=calls,
        max_cost_usd=cost,
        path=path,
    )


def discover(version: str = "v1") -> list[Case]:
    """Every case in one task set, sorted by id so a run order is a fact.

    Anything in the directory that is not a `.yaml` is **refused**, not skipped.
    Globbing `*.yaml` alone meant a case written as `.yml` was silently never
    discovered -- and the count pinned by the runner catches a case that vanished,
    never one that never arrived. A case nobody runs and nobody misses is the
    quietest way this tier could rot.
    """
    root = TASKS_ROOT / version
    if not root.is_dir():
        raise CaseError(f"no task set at {root}")
    entries = sorted(p for p in root.iterdir() if p.is_file())
    stray = [p.name for p in entries if p.suffix != ".yaml"]
    if stray:
        raise CaseError(
            f"{root} holds {stray}, which discover() would never load. A case file is "
            "`.yaml`; rename it rather than leaving it here to be ignored."
        )
    if not entries:
        raise CaseError(f"{root} contains no case files")
    return sorted((load_case(f) for f in entries), key=lambda c: c.id)


def by_category(cases: list[Case]) -> Iterator[tuple[str, list[Case]]]:
    for category in CATEGORIES:
        yield category, [c for c in cases if c.category == category]
