"""What the alert state machine is doing, and the one way a person answers it.

Three endpoints, and the third is the first **write** this API has. `ARCHITECTURE.md`
described `web-api` as read-only, which was true of every resource before this one and
is not a property worth keeping: `page-alerts.md` says outright that there is no
read-only version of this page worth shipping, because a state machine you can watch
but not answer is a monitoring dashboard rather than an alerting product.

## Why an alert is addressed by its natural key

`POST /v1/alerts/{rule_key}/instruments/{symbol}/ack`, not `/v1/alerts/{id}/ack`.

The page spec asked for the second and there is no such id. `alert_state` has no
surrogate key at all -- it is `UNIQUE NULLS NOT DISTINCT (alert_rule_id,
instrument_id)`, because a rule carries no `instrument_id` and **fans out** over the
T1 watchlist, so one rule is many alerts. The spec's `{id}` presumed an identity the
data model does not have.

Adding a `bigserial` was the obvious alternative and it is the worse one, for a reason
that has nothing to do with REST aesthetics. `alert_rule` is `UNIQUE (user_id,
rule_key) WHERE is_current`, so **resolving a rule key requires a user id**: the scope
is in the statement or the statement does not run. A surrogate id needs no such thing,
so `WHERE id = %s` looks complete while being unscoped, and the boundary would become
something a reviewer has to notice rather than something the schema enforces. That is
the same property `test_the_positions_endpoint_cannot_be_pointed_at_another_user`
exists to hold.

## The symbol is required, and there is no sentinel for its absence

A portfolio-scoped rule has one `alert_state` row with a NULL instrument. An omitted
`symbol` meaning "the portfolio-scoped one" would make an absence carry a value --
indistinguishable from a client that simply forgot it, which is the dual of
missing-is-not-zero this project has paid for twice, once in Python and once in the
Lua that Redis runs. So the path requires a symbol and there is no encoding for the
portfolio case at all. Nothing is lost today: the only portfolio-scoped type is
`metric_threshold`, which has no evaluator, so no such row can reach `FIRING`. When it
gains one it gets its own route, and the absence still never becomes a value.

## Refusals are a 200 with a token

Both reads and the write. Two reasons, and neither is REST aesthetics -- they are the
same two Unit 17 settled for `/v1/holdings/{symbol}`. The page has to tell `unknown_rule`
from `not_paired_with_symbol`, and a 404 carrying that only in `detail` puts the
frontend on English prose, which is forbidden outright. And `check_openapi_drift` guards
what a handler **declares**, so a branch living in a `problem+json` body is absent from
`openapi.json` and arrives at the BFF as `unknown`.

The ack's outcome set is the same shape: `acknowledged`, `already_acknowledged` and
`not_firing`, decided in `domain/alert_engine.acknowledge` so that the transition table
stays in one module. Acking twice is `already_acknowledged` and writes nothing -- at
least-once delivery is a project invariant and `alert_event` is append-only, so a
second row would be an audit log asserting two acknowledgements where a reader pressed
once, and there is no correcting record for an audit table.

## The data boundary

`DEMO_USER`, exactly as `positions.py` and `chat.py`. A `user_id` parameter would be
the one change that removes it while looking like a feature, and it is more tempting on
a write than on a read.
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

    `traceparent` comes off the request rather than being minted here, because
    `alert_event.trace_id` is NOT NULL so that one `X-Trace-Id` greps out the whole
    chain -- and an acknowledgement is a hop in the chain that starts with the tick
    that caused the firing and passes through the mail the reader is answering. A
    fresh id would break that link at exactly the interesting hop. The middleware
    has already set one; `new_traceparent()` is the fallback for a request that
    somehow arrived without it, and it is a new chain rather than a NULL.

    The state write and the `alert_event` append share one `async with`, so they
    commit together or not at all -- the same property that makes Postgres the
    outbox, applied to the one write a person makes rather than to the one a job
    makes. There is deliberately no second connection anywhere in this handler: the
    read-back below runs on the same one, so it sees the write even before the
    commit, which is what lets the response describe committed state without a
    round trip that could observe a different one.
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

    Its own path rather than the instrument route with a sentinel symbol. A path
    like `/alerts/{key}/instruments/portfolio` would make "the whole portfolio" a
    value in the space of instrument symbols, so an instrument that happened to be
    displayed as `PORTFOLIO` would address this rule -- and, more importantly, the
    absence of an instrument would be spelled the same way as an instrument. That is
    the sentinel hazard this codebase has paid for twice, and a second path costs
    one route.

    The service already answers this: `get_alert_detail` takes `symbol: str | None`
    and matches the NULL-instrument row when it is None. Only the route was
    missing, which is why a portfolio rule has been renderable on `/alerts` since
    Unit 18 and not selectable.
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

    The instrument ack's twin, minus the instrument resolution. There is no
    `t1_instrument_id` lookup and no `not_paired_with_symbol` outcome, because there
    is nothing to pair: a portfolio-scoped rule keeps exactly one `alert_state` row
    whether or not the watchlist has anything in it. So `unknown_rule` is the only
    refusal this route can produce before the domain gets its say.

    Everything else is deliberately identical -- one connection, the traceparent off
    the request so the chain from the metric job through the mail to the button
    survives, and the row read back after the write rather than the response being
    built from what the domain computed.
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
