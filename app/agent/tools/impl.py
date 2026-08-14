"""The tools themselves. Each one is a signature, a schema, and one call.

Two of them, over data that exists today. The portfolio tools the design is built
around -- `get_positions`, `get_period_pnl`, `get_risk_metrics` -- wait for
`domain/ledger.py`, `valuation.py` and `risk_model.py`, and building stand-ins for
them here would be exactly the calculation-in-a-tool the layering forbids.

Two is enough to be worth having rather than a placeholder. It exercises the whole
tool path with real data: schema generation, sorted definitions, the 32KB cap, the
`as_of` and `data_quality` envelope, argument errors coming back as results, and
the tool-loop signature detection. It also gives `numeric_verify` real numbers
from a real transcript to check model output against, which a fake tool could not.

## Descriptions are written for the model, not for us

Each description says **when to call it**, not only what it does. On the current
models a description that states its trigger condition measurably raises the
should-call rate, and the failure it prevents is the quiet one: a tool that exists,
works, and never gets reached for, so the model answers from context instead.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from psycopg import AsyncConnection
from redis.asyncio import Redis

from app.agent.tools.registry import Registry, ToolError, ToolSpec
from app.services import market

# The cap is on the tool's own argument, not just on the result. A request for
# four hundred symbols would be refused by the size cap after doing all the work;
# refusing it up front costs nothing and gives the model an actionable message.
MAX_SYMBOLS = 25


def _symbols_arg(args: Mapping[str, Any]) -> list[str]:
    raw = args.get("symbols")
    if raw is None:
        raise ToolError("missing required argument 'symbols'")
    if isinstance(raw, str):
        # A single string where a list belongs is the most common shape error a
        # model makes here. Accepting it is not laxity -- the intent is
        # unambiguous, and rejecting it burns a tool call and a turn to teach
        # nothing.
        raw = [raw]
    if not isinstance(raw, list) or not all(isinstance(s, str) for s in raw):
        raise ToolError("'symbols' must be a list of strings")
    symbols = [s.strip() for s in raw if s.strip()]
    if not symbols:
        raise ToolError("'symbols' was empty")
    if len(symbols) > MAX_SYMBOLS:
        raise ToolError(
            f"{len(symbols)} symbols requested, at most {MAX_SYMBOLS} per call; "
            f"split the request"
        )
    return symbols


def quote_tool(conn: AsyncConnection, client: Redis) -> ToolSpec:
    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        result = await market.get_quotes(conn, client, _symbols_arg(args))
        return result.as_json()

    return ToolSpec(
        name="get_quote",
        description=(
            "Get the latest known price for one or more instruments, by ticker "
            "symbol. Call this whenever the answer depends on a current price -- "
            "the user asks what something is trading at, how far it has moved, or "
            "whether a level has been reached -- rather than answering from "
            "memory. Every quote carries the timestamp it was observed at and a "
            "`stale` flag; a price with `price: null` means no quote is held, "
            "which is not the same as a price of zero. Prices are strings to "
            "preserve exact decimal values."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "symbols": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": MAX_SYMBOLS,
                    "description": (
                        "Ticker symbols as displayed, e.g. ['AAPL', 'BTCUSDT']. "
                        "Case-insensitive. Symbols that do not resolve come back "
                        "in data_quality.unresolved rather than failing the call."
                    ),
                }
            },
            "required": ["symbols"],
        },
        handler=handler,
    )


def alert_status_tool(conn: AsyncConnection, user_id: int) -> ToolSpec:
    async def handler(_args: Mapping[str, Any]) -> Mapping[str, Any]:
        result = await market.get_alert_status(conn, user_id)
        return result.as_json()

    return ToolSpec(
        name="get_alert_status",
        description=(
            "Get the current state of every price alert this user has configured. "
            "Call this when the user asks whether anything needs their attention, "
            "why they received a notification, or what is currently firing. "
            "`available: false` means no alert has ever been evaluated, which is "
            "different from every alert being quiet -- do not report the first as "
            "though it were the second. A state of INSUFFICIENT_DATA means that "
            "alert is frozen because its data is missing, not that it is calm."
        ),
        input_schema={
            "type": "object",
            "properties": {},
            # The user is taken from the run's own context, never from an
            # argument. A user id the model could pass is a user id the model
            # could get wrong, and a tool that reads another user's alerts on a
            # hallucinated integer is not a bug worth leaving reachable.
            "additionalProperties": False,
        },
        handler=handler,
    )


def default_registry(conn: AsyncConnection, client: Redis, user_id: int) -> Registry:
    """The toolset for one thread. Frozen from here on.

    Built per thread rather than once per process because the tools close over the
    connection and the user. The list of *names* is stable, which is what the
    prefix cache depends on; the bound objects are not shared.
    """
    return Registry([quote_tool(conn, client), alert_status_tool(conn, user_id)])
