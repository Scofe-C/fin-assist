"""The tools themselves. Each one is a signature, a schema, and one call.

Four of them, over data that exists today. `get_positions` arrived with
`domain/ledger.py` and `domain/valuation.py`; `get_period_pnl` and
`get_risk_metrics` still wait, on daily bars rather than on domain code, and
building stand-ins for them here would be exactly the calculation-in-a-tool the
layering forbids.

Every one is the same three lines -- validate, call a service, serialize -- and
that sameness is the property worth protecting. A tool that needed a fourth line
would mean `services/` was incomplete.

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

from app.agent.results import ResultSource, RetrievedCall, format_ref, parse_ref
from app.agent.tools.registry import Registry, ToolError, ToolSpec
from app.domain.ledger import UnfoldableTxnError
from app.services import market, portfolio

# The cap is on the tool's own argument, not just on the result. A request for
# four hundred symbols would be refused by the size cap after doing all the work;
# refusing it up front costs nothing and gives the model an actionable message.
MAX_SYMBOLS = 25

# The set `default_registry` builds, and it moves when that set does. It exists
# here for the reason `PROMPT_VERSION` exists in `prompts.py`: until Unit 6c
# there was no system prompt in `app/` and the only value that had ever existed
# was a literal in a test, which is the state this constant found the toolset in.
# "1" was the two-tool set; adding `context_retrieve` made it "2"; adding
# `get_positions` makes it "3".
#
# It has to move for a mechanical reason as well as a bookkeeping one: tool
# definitions render at the very front of the cached prefix, so a new tool
# invalidates every prefix, and an evaluation run against toolset 2 is not
# comparable with one against toolset 3.
TOOLSET_VERSION = "3"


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


def positions_tool(conn: AsyncConnection, client: Redis, user_id: int) -> ToolSpec:
    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        if "as_of" in args:
            # Refused rather than ignored. `get_portfolio` does accept an `as_of`
            # and it bounds the *ledger* only -- the price path still reads the
            # latest quote, because historical prices need `daily_bar` rows that do
            # not exist yet. So a past date would return a past holding at today's
            # price, which is a coherent answer to a question nobody asked. A model
            # told "not supported yet" reports that; a model whose argument was
            # silently dropped reports a valuation as of a date it was never given.
            raise ToolError(
                "'as_of' is not supported yet: historical valuation needs daily bars, "
                "which this deployment does not have. Call with no arguments for the "
                "current portfolio"
            )
        try:
            result = await portfolio.get_portfolio(conn, client, user_id=user_id)
        except UnfoldableTxnError as exc:
            # A ToolError, so the model can say what is wrong instead of the turn
            # dying as a fault. The message names the kind and the date, which is
            # exactly what a user would need to go and fix the row.
            raise ToolError(f"this portfolio cannot be computed: {exc}") from exc
        return result.as_json()

    return ToolSpec(
        name="get_positions",
        description=(
            "Get everything this user holds, with cost basis, market value and "
            "unrealized profit or loss in their base currency. Call this whenever the "
            "answer depends on what they own -- what their portfolio is worth, how a "
            "holding is doing, which position is largest, what they paid -- rather "
            "than answering from the conversation. Amounts are strings to preserve "
            "exact decimals. A null `market_value` means that position could not be "
            "priced and the reason is in `unavailable_reason`; it is not a value of "
            "zero, and `total_value` is null whenever any held position is unpriced "
            "rather than being a partial sum. `freshness` is one of fresh, stale, "
            "unavailable or missing: `unavailable` means the last known price is too "
            "old to quote as current, and `missing` means there is no price at all. "
            "`coverage_by_cost` says how much of the cost basis could be priced."
        ),
        input_schema={
            "type": "object",
            "properties": {},
            # Same rule as `get_alert_status`: the user comes from the run's own
            # context and never from an argument. A user id the model could pass is
            # a user id the model could hallucinate, and this tool returns holdings.
            "additionalProperties": False,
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


def context_retrieve_tool(source: ResultSource) -> ToolSpec:
    """Read back a tool result that compaction cleared out of the context.

    The one tool that does not wrap a service. It is written down as an exception
    in `registry.py` and in `ARCHITECTURE.md` precisely so nobody adds a second
    one by following its example: there is no calculation here either, only a
    lookup of something this same turn already fetched.

    The ref is a ref, never a run id and never a user id. `t4` means the fourth
    tool call of this run, and the run is fixed by the source the driver
    constructed -- so the worst a wrong ref can do is miss.
    """

    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        raw = args.get("ref")
        seq = parse_ref(raw)
        if seq is None:
            raise ToolError(
                f"{raw!r} is not a result_ref. A ref looks like 't4' and comes from "
                f"the `result_ref` field of a cleared tool result."
            )
        call = await source.fetch(seq)
        if call is None:
            # Explicit, and it names what does exist. An empty result would say
            # "there is nothing there" when the truth is "that is not where it
            # is", and the model cannot tell those apart.
            known = await source.refs()
            available = ", ".join(known) if known else "none yet"
            raise ToolError(
                f"no tool call {format_ref(seq)} in this conversation "
                f"(available: {available})"
            )
        return _retrieved(call)

    return ToolSpec(
        name="context_retrieve",
        description=(
            "Read back the full result of an earlier tool call in this "
            "conversation. Call this when a tool result has been replaced by a "
            "placeholder marked `cleared` and you need a value from it: pass the "
            "placeholder's `result_ref`, for example 't4'. A cleared result is "
            "not an empty one and not a failed one -- the data still exists and "
            "this returns it in full. What comes back is the data as it was when "
            "that call was made, with its original `as_of`; it has not been "
            "refreshed, so call the original tool again if you need a current "
            "figure rather than the one you saw earlier."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "ref": {
                    "type": "string",
                    "description": (
                        "The `result_ref` of a cleared tool result, such as 't4'."
                    ),
                }
            },
            "required": ["ref"],
            # The run is taken from the turn's own context, never from an
            # argument, so there is nothing else to accept here.
            "additionalProperties": False,
        },
        handler=handler,
    )


def _retrieved(call: RetrievedCall) -> Mapping[str, Any]:
    """The retrieved body, wearing the envelope every tool result wears.

    The stored result is **splatted at the top level**, not nested under a
    `result` key, for four reasons that all point the same way:

      * The size cap only works this way. `_drop_until_it_fits` looks for the
        longest *top-level* list; nested, there is none, so an over-cap
        retrieval would come back over-cap with `omitted_count: 0` -- the cap
        silently failing on the one tool whose body is the untruncated copy.
      * `as_of` and `data_quality` land at the top level for free, because every
        service DTO already puts them there.
      * The JSON paths stay the same, so `[t9:quotes.0.price]` on a retrieval
        and `[t4:quotes.0.price]` on the original name the same value.
      * There is nothing to invent.

    `as_of` is the original observation time and nothing here writes `now()` into
    it. Relabelling old data as fresh is the failure this whole tool exists to
    avoid: it is the legitimate path to an old number, and a legitimate path that
    lost the timestamp would be worse than no path at all. For the same reason
    there is no `retrieved_at` -- the wall clock adds nothing the run row does not
    already have, and it would make the tool non-deterministic under replay.
    """
    stored = dict(call.result or {})
    quality = dict(stored.get("data_quality") or {})
    quality.setdefault("coverage", "0/1" if call.result is None else "1/1")
    quality.setdefault("stale", [])
    quality.setdefault("unresolved", [])
    # Says plainly that this is a re-read. Without it the model has a result
    # carrying an old `as_of` and no reason to think it could have been refreshed.
    quality["refreshed"] = False

    body: dict[str, Any] = {
        **stored,
        "as_of": stored.get("as_of"),
        "data_quality": quality,
        "retrieved_from": {
            "ref": call.ref,
            "tool": call.tool,
            "args": dict(call.args),
        },
    }
    if call.error is not None:
        # That call failed, and saying so is not the same as this call failing.
        # Compaction never clears an error result, so reaching this means the
        # model asked for a ref it chose itself.
        body["original_error"] = call.error
    return body


def default_registry(
    conn: AsyncConnection, client: Redis, user_id: int, source: ResultSource
) -> Registry:
    """The toolset for one thread. Frozen from here on.

    Built per thread rather than once per process because the tools close over the
    connection and the user. The list of *names* is stable, which is what the
    prefix cache depends on; the bound objects are not shared.

    `context_retrieve` is registered whether or not compaction is configured, and
    that is not a convenience. Tools render at the very front of the cached
    prefix in sorted order, so a thread that gained a tool the first time
    compaction fired would rewrite its own prefix mid-conversation and pay for it
    on every remaining turn, with nothing in the diff to explain the miss.
    """
    return Registry(
        [
            quote_tool(conn, client),
            positions_tool(conn, client, user_id),
            alert_status_tool(conn, user_id),
            context_retrieve_tool(source),
        ]
    )
