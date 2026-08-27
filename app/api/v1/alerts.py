"""What the alert state machine is doing, and the one way a person answers it.

Three endpoints, the third a write: a state machine you can watch but not answer is a
monitoring dashboard rather than an alerting product.

**An alert is addressed by its natural key** --
`POST /v1/alerts/{rule_key}/instruments/{symbol}/ack` -- because `alert_state` has no
surrogate key at all: it is `UNIQUE NULLS NOT DISTINCT (alert_rule_id, instrument_id)`,
since a rule carries no `instrument_id` and fans out over the T1 watchlist. Adding a
`bigserial` is the worse alternative for a reason that is not REST aesthetics: resolving
a rule key **requires** a user id, so the scope is in the statement or the statement
does not run, while `WHERE id = %s` looks complete while being unscoped.

**The symbol is required and there is no sentinel for its absence.** An omitted `symbol`
meaning "the portfolio-scoped one" would make an absence carry a value, indistinguishable
from a client that forgot it. A portfolio-scoped rule gets its own route instead.

**Refusals are a 200 with a token**, on the reads and the write. A caller has to tell
`unknown_rule` from `not_paired_with_symbol`, and a branch answered with `problem+json`
is absent from `openapi.json` and reaches a client as `unknown`.

**`DEMO_USER`**, as in `positions.py` and `chat.py`. A `user_id` parameter is the one
change that removes the boundary while looking like a feature, and it is more tempting
on a write than on a read.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from app.api.deps import require_internal_token
from app.services.alerts import (
    ALERT_UNAVAILABLE_KINDS,
    AckOut,
    AlertDetailOut,
    AlertsOut,
    acknowledge_alert,
    get_alert_detail,
    get_alerts,
)
from app.store import alerts as alert_store
from app.store.db import get_pool
from app.tracing import current, new_traceparent

router = APIRouter(prefix="/v1", tags=["alerts"], dependencies=[Depends(require_internal_token)])

# Seeded by migration 012, and the only user these endpoints may answer for.
DEMO_USER = 1

# How many transitions the detail read returns. A bound rather than everything,
# because `alert_event` is append-only and a rule that has flapped for a month has
# thousands of rows -- and the timeline is read newest first, so the bound drops the
# oldest, which is the half a reader is least likely to want.
EVENT_LIMIT = 50

_RULE_KEY = Path(
    description="The rule's key, as written. Unique per user among current versions.",
    min_length=1,
    max_length=200,
)
_SYMBOL = Path(
    description=(
        "Display symbol, matched case-insensitively. The canonical spelling is echoed back."
    ),
    min_length=1,
    max_length=32,
)


@router.get(
    "/alerts",
    summary="Every alert rule, fanned out over the instruments it applies to",
)
async def alerts() -> AlertsOut:
    """The list. Rule-first, so a rule with no evaluator is a row rather than a gap.

    There is no `state` filter parameter. Ordering by attention is what
    `page-alerts.md` requires and it is unconditional, so it is a display decision
    that belongs in `frontend/lib/alerts-view.ts` where a test can reach it -- and a
    server-side filter would let a client ask for a subset and then read
    `data_quality.coverage`, which counts the whole set, as if it described the
    subset. That is the defect Unit 15's footer had to grow a second sentence for.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        result = await get_alerts(conn, DEMO_USER)
    return result.as_json()


@router.get(
    "/alerts/{rule_key}/instruments/{symbol}",
    summary="One alert and its event timeline",
)
async def alert_detail(
    rule_key: Annotated[str, _RULE_KEY],
    symbol: Annotated[str, _SYMBOL],
    limit: Annotated[int, Query(ge=1, le=200)] = EVENT_LIMIT,
) -> AlertDetailOut:
    """The detail panel's read: the same row the list showed, plus its transitions.

    The row is picked out of `get_alerts`' own output rather than computed for one
    alert, which is the rule Unit 17 established when `HoldingOut.position` became
    the list's row: two computations of one figure can disagree, and a
    single-subject fixture cannot see it.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await get_alert_detail(
            conn, DEMO_USER, rule_key=rule_key, symbol=symbol, limit=limit
        )


@router.post(
    "/alerts/{rule_key}/instruments/{symbol}/ack",
    summary="Acknowledge a firing alert",
)
async def ack(
    rule_key: Annotated[str, _RULE_KEY],
    symbol: Annotated[str, _SYMBOL],
) -> AckOut:
    """FIRING -> ACKED. Idempotent, scoped by the statement, traced from the request.

    `traceparent` comes off the request rather than being minted here: an
    acknowledgement is a hop in the chain that starts with the tick that caused the
    firing and passes through the mail the reader is answering, and a fresh id would
    break the link at exactly the interesting hop.

    The state write, the `alert_event` append and the read-back all share one
    connection, so they commit together and the response describes committed state
    without a round trip that could observe a different one.
    """
    traceparent = current() or new_traceparent()
    pool = get_pool()
    async with pool.connection() as conn:
        rule = await alert_store.current_rule(conn, DEMO_USER, rule_key)
        if rule is None:
            return {
                "outcome": "unknown_rule",
                "reason": f"no current rule is called {rule_key!r}",
                "alert": None,
            }
        instrument_id = await alert_store.t1_instrument_id(conn, DEMO_USER, symbol)
        if instrument_id is None:
            return {
                "outcome": "not_paired_with_symbol",
                "reason": (
                    f"{symbol!r} is not a T1 instrument for this user, so no alert is "
                    f"evaluated on it"
                ),
                "alert": None,
            }

        result = await acknowledge_alert(
            conn,
            user_id=DEMO_USER,
            alert_rule_id=rule.alert_rule_id,
            instrument_id=instrument_id,
            rule_version=rule.version,
            traceparent=traceparent,
        )
        # The row is read back **after** the write, on the same connection, so the
        # response describes the state that was committed rather than the state the
        # domain computed. Those agree today; a response built from `result.status`
        # would keep agreeing after somebody added a trigger, and stop being true.
        detail = await get_alert_detail(conn, DEMO_USER, rule_key=rule_key, symbol=symbol, limit=1)

    return {"outcome": result.outcome, "reason": result.reason, "alert": detail["alert"]}


@router.get(
    "/alerts/{rule_key}/portfolio",
    summary="One portfolio-scoped alert and its event timeline",
)
async def portfolio_alert_detail(
    rule_key: Annotated[str, _RULE_KEY],
    limit: Annotated[int, Query(ge=1, le=200)] = EVENT_LIMIT,
) -> AlertDetailOut:
    """The detail panel for a rule that is about the portfolio rather than a holding.

    Its own path rather than the instrument route with a sentinel symbol.
    `/alerts/{key}/instruments/portfolio` would put "the whole portfolio" in the space
    of instrument symbols, so the absence of an instrument would be spelled the same way
    as an instrument -- and an instrument displayed as `PORTFOLIO` would address this
    rule. A second path costs one route.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await get_alert_detail(
            conn, DEMO_USER, rule_key=rule_key, symbol=None, limit=limit
        )


@router.post(
    "/alerts/{rule_key}/portfolio/ack",
    summary="Acknowledge a firing portfolio-scoped alert",
)
async def portfolio_ack(rule_key: Annotated[str, _RULE_KEY]) -> AckOut:
    """FIRING -> ACKED for a portfolio-scoped alert.

    The instrument ack's twin, minus the instrument resolution: a portfolio-scoped rule
    keeps exactly one `alert_state` row whether or not the watchlist has anything in it,
    so there is no `not_paired_with_symbol` outcome and `unknown_rule` is the only
    refusal this route produces before the domain gets its say.

    Everything else is identical: one connection, the traceparent off the request, and
    the row read back after the write rather than the response built from what the
    domain computed.
    """
    traceparent = current() or new_traceparent()
    pool = get_pool()
    async with pool.connection() as conn:
        rule = await alert_store.current_rule(conn, DEMO_USER, rule_key)
        if rule is None:
            return {
                "outcome": "unknown_rule",
                "reason": f"no current rule is called {rule_key!r}",
                "alert": None,
            }

        result = await acknowledge_alert(
            conn,
            user_id=DEMO_USER,
            alert_rule_id=rule.alert_rule_id,
            # None is the portfolio row. `acknowledge_alert` has taken
            # `int | None` since Unit 18; this is the first caller to pass None.
            instrument_id=None,
            rule_version=rule.version,
            traceparent=traceparent,
        )
        detail = await get_alert_detail(
            conn, DEMO_USER, rule_key=rule_key, symbol=None, limit=1
        )

    return {"outcome": result.outcome, "reason": result.reason, "alert": detail["alert"]}


# Re-exported so `tests/unit/test_gates.py` can assert the closed set without
# importing a service module, the same way `positions.py` re-exports
# `KNOWN_SCOPE_REFUSALS`.
KNOWN_ALERT_REFUSALS = ALERT_UNAVAILABLE_KINDS
