"""The tool layer. Validate, call a service, serialize -- and nothing else.

`registry` owns registration, schema emission, invocation and the size cap.
`impl` holds the tools themselves, which are thin enough that the interesting
part of each one is its description: the description is what the model reads to
decide whether to call it, and a vague one is the most common cause of a tool
that never gets used.

Two names are exported for one reader that is not this package: the skill format
gate. Block 05 requires that every tool name and every result field a SKILL.md
mentions exists, because a skill naming a renamed tool sends the model to call
something that is not there -- and the model follows the skill, not the registry.

`TOOL_NAMES` is written out rather than derived because building a registry needs
a connection, a Redis client and a store, and a gate must not need any of them.
`tests/unit/test_tool_vocabulary.py` pins it against `default_registry`, which is
the same shape as every other mirrored closed set in this codebase.

`RESULT_FIELDS` is derived, recursively, from the TypedDicts the tool results are
annotated with, plus two closed sets whose members travel **as values** rather
than as keys: `PORTFOLIO_METRICS` and `METRIC_UNAVAILABLE_KINDS`. A skill that
tells the model which metric to read names `hhi`, and `hhi` is not a field of
anything -- it is what `metric` holds. Leaving them out would make the gate
refuse the one thing a methodology skill is for.

Two tool results are still `dict[str, object]` -- `get_quote` and
`get_alert_status` -- so their field names are deliberately **not** in this
vocabulary: a skill that needs to name one of those fields has to type that
result first, which is what section 8's "Any endpoint's response shape" row asks
for anyway. Absent from the vocabulary is a gate failure, which is the direction
that leaves a trace; the other direction is a skill quietly naming a field that
does not exist.
"""

from __future__ import annotations

from typing import Any, Final, get_args, get_type_hints

from app.domain.risk_model import METRIC_UNAVAILABLE_KINDS, PORTFOLIO_METRICS
from app.services.portfolio import PortfolioOut, RiskMetricsOut

# Sorted, because the gate prints it and a stable order makes a diff readable.
TOOL_NAMES: Final[tuple[str, ...]] = (
    "context_retrieve",
    "get_alert_status",
    "get_positions",
    "get_quote",
    "get_risk_metrics",
    "load_skill",
)

# The roots a tool result is annotated with today. `get_quote` and
# `get_alert_status` return `dict[str, object]` and so contribute nothing.
_RESULT_ROOTS: Final[tuple[Any, ...]] = (PortfolioOut, RiskMetricsOut)


def _is_typed_dict(obj: Any) -> bool:
    return isinstance(obj, type) and hasattr(obj, "__annotations__") and hasattr(obj, "__total__")


def _nested(annotation: Any) -> list[Any]:
    """Every TypedDict reachable from one annotation, at any depth."""
    found: list[Any] = []
    queue = [annotation]
    while queue:
        item = queue.pop()
        if _is_typed_dict(item):
            found.append(item)
            continue
        queue.extend(get_args(item))
    return found


def _field_names(*roots: Any) -> frozenset[str]:
    seen: set[Any] = set()
    names: set[str] = set()
    queue = list(roots)
    while queue:
        node = queue.pop()
        if node in seen:
            continue
        seen.add(node)
        for key, annotation in get_type_hints(node).items():
            names.add(key)
            queue.extend(_nested(annotation))
    return frozenset(names)


RESULT_FIELDS: Final[frozenset[str]] = (
    _field_names(*_RESULT_ROOTS)
    | frozenset(PORTFOLIO_METRICS)
    | frozenset(METRIC_UNAVAILABLE_KINDS)
)
