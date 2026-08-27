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
from datetime import datetime
from typing import Any

from psycopg import AsyncConnection
from redis.asyncio import Redis

from app.agent import skills
from app.agent.results import (
    MESSAGE_REF_PREFIX,
    ResultSource,
    RetrievedCall,
    RetrievedMessage,
    format_message_ref,
    format_ref,
    parse_any_ref,
)
from app.agent.tools.registry import Registry, ToolError, ToolSpec
from app.domain.ledger import UnfoldableTxnError
from app.services import alerts as alert_service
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
# `get_positions` makes it "3". "4" was not a new tool at all -- Unit 18 changed
# `get_alert_status`'s *shape*, making `state` nullable and adding `capability`, which
# is exactly as much of a break as an added name. "5" adds `get_risk_metrics`. "6" is
# another shape change to that same tool and not a new name: `var_confidence` joins the
# result, because the confidence level was reachable only through `var95_1d`'s *name* and
# a name is not a value -- a model writing the standard "1-day 95% value-at-risk" had the
# 95 reported as fabricated and a correct answer withheld.
#
# "7" adds `load_skill`, which is Block 05's tier 2 and the first tool that returns
# instructions rather than observations.
#
# Unit 32a threaded a `now` through `default_registry` and four of the six tools and
# deliberately did **not** move this. `now` is a keyword argument on the *factory*,
# defaulting to None, so no `input_schema` gains a property, no description changes,
# and the bytes at the front of the cached prefix are identical. It exists so an
# evaluation can pin the clock the way it already pins the prices; it must never
# become a model-visible argument, for the same reason `user_id` is not one -- a
# clock the model can pass is a clock the model can get wrong. A test asserts both
# halves of that: this constant, and the absence of `now` from every schema.
#
# It has to move for a mechanical reason as well as a bookkeeping one: tool
# definitions render at the very front of the cached prefix, so a new tool
# invalidates every prefix, and an evaluation run against toolset 2 is not
# comparable with one against toolset 3.
#
# "8" is Unit 49 and adds **no** tool. `context_retrieve` grew a second ref form,
# which is a changed description and a changed argument description on an existing
# definition -- and that is the same event as far as the prefix is concerned, so it
# moves for the mechanical reason even though the vocabulary in `tools/__init__.py`
# is unchanged. There is a product consequence worth naming rather than
# discovering: `domain/threads.resumable` refuses a later turn on a thread opened
# under a different `toolset_version`, so every thread that exists right now takes
# no further turns. That is the rule working, and it includes the development
# thread `MEMORY.md` keeps on purpose.
TOOLSET_VERSION = "8"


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
            f"{len(symbols)} symbols requested, at most {MAX_SYMBOLS} per call; split the request"
        )
    return symbols


def quote_tool(conn: AsyncConnection, client: Redis, *, now: datetime | None = None) -> ToolSpec:
    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        result = await market.get_quotes(conn, client, _symbols_arg(args), now=now)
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


def positions_tool(
    conn: AsyncConnection, client: Redis, user_id: int, *, now: datetime | None = None
) -> ToolSpec:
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
            result = await portfolio.get_portfolio(conn, client, user_id=user_id, now=now)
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


def alert_status_tool(
    conn: AsyncConnection, user_id: int, *, now: datetime | None = None
) -> ToolSpec:
    async def handler(_args: Mapping[str, Any]) -> Mapping[str, Any]:
        result = await alert_service.get_alert_status(conn, user_id, now=now)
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
    tool call of this run and `m7` the seventh message of this conversation, and
    both scopes are fixed by the source the driver constructed -- so the worst a
    wrong ref can do is miss.

    ## Two scopes, one tool

    Unit 49 gave layer 3 its other half: `m7` reaches a `message` row, which is
    what makes a turn layer 2 replaced with a summary readable again. It is the
    same tool rather than a second one because it is the same question -- "the
    context no longer holds this, give it back" -- and because a second tool would
    be a second definition at the very front of the cached prefix, bought to
    express a distinction the ref already carries.

    The two answers are deliberately **not** the same shape. A tool result comes
    back splatted with its `as_of` and its `data_quality`, because it is data. A
    message comes back as `role` and `content`, because it is not: it is what
    somebody said, and dressing it in an evidence envelope would invite exactly the
    quotation `numeric_verify` would then refuse. `_retrieved_message` says so in
    the payload as well as in this docstring, because the model reads one and not
    the other.
    """

    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        raw = args.get("ref")
        parsed = parse_any_ref(raw)
        if parsed is None:
            raise ToolError(
                f"{raw!r} is not a ref. A ref looks like 't4' for a cleared tool "
                f"result -- from its `result_ref` field -- or 'm7' for an earlier "
                f"message of this conversation, from the summary block."
            )
        kind, seq = parsed
        if kind == MESSAGE_REF_PREFIX:
            message = await source.fetch_message(seq)
            if message is None:
                known = await source.message_refs()
                available = (
                    ", ".join(known)
                    if known
                    else "none -- this turn has no earlier conversation to read"
                )
                raise ToolError(
                    f"no message {format_message_ref(seq)} in this conversation "
                    f"(available: {available})"
                )
            return _retrieved_message(message)
        call = await source.fetch(seq)
        if call is None:
            # Explicit, and it names what does exist. An empty result would say
            # "there is nothing there" when the truth is "that is not where it
            # is", and the model cannot tell those apart.
            known = await source.refs()
            available = ", ".join(known) if known else "none yet"
            raise ToolError(
                f"no tool call {format_ref(seq)} in this conversation (available: {available})"
            )
        return _retrieved(call)

    return ToolSpec(
        name="context_retrieve",
        description=(
            "Read back something this conversation no longer holds in context. "
            "Two kinds of ref. A ref like 't4' is an earlier tool call of this "
            "turn whose result was replaced by a placeholder marked `cleared`: "
            "pass the placeholder's `result_ref` and the full result comes back "
            "as it was when that call was made, with its original `as_of`. It has "
            "not been refreshed, so call the original tool again if you need a "
            "current figure rather than the one you saw earlier. A ref like 'm7' "
            "is an earlier message of this conversation, named in the summary "
            "block when earlier turns were summarized; it returns what was said, "
            "and it is not a source for a figure -- any number in it is somebody's "
            "words rather than a tool's answer, so fetch the number from a tool."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "ref": {
                    "type": "string",
                    "description": (
                        "The `result_ref` of a cleared tool result, such as 't4', or "
                        "the ref of an earlier message, such as 'm7'."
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


def _retrieved_message(message: RetrievedMessage) -> Mapping[str, Any]:
    """What comes back for an `m` ref, and why it wears no envelope.

    Four keys, and the absent ones are the argument. There is no `as_of`, because a
    message has no observation time -- it has a moment somebody typed it, which is
    not the same claim and would be read as the second. There is no `data_quality`,
    because coverage and staleness are properties of a fetch and this is not one.

    `is_evidence: false` is the one field here that exists purely to be read by the
    model, and it is the payload half of a property the code already guarantees:
    `numeric_verify.harvest` admits a leaf only when the whole leaf parses as a
    number, so a price inside a sentence is not whitelisted by being retrieved and
    quoting it would fail verification. The flag turns "you will be refused" into
    "do not do this", which costs one round trip less. Naming it in the negative --
    a field that is always `false` -- is deliberate: a retrieval that ever *is*
    evidence would have to add a value here rather than remove a key, and adding is
    the change somebody notices.

    ## The size cap, and why the argument next door does not apply here

    `_retrieved` spends a bullet on the top-level splat being what makes
    `_drop_until_it_fits` work: it looks for the longest top-level **list**, and a
    nested body has none, so an over-cap retrieval would come back over-cap with
    `omitted_count: 0`. This body has no list at all, so it sits in exactly that
    position -- a `content` over `MAX_RESULT_BYTES` would be reported as truncated
    and not be.

    It is unreachable rather than handled, and the bound is on the writers rather
    than here. A `user` row is capped at 2000 characters by `ChatRequest.question`;
    an `assistant` row is capped by the provider's `MAX_OUTPUT_TOKENS`, the largest
    of which is 16,384 and none of which produces 32KB of ASCII prose. If either
    bound moves -- a longer question field, or a provider whose ceiling is raised --
    this is the second place to look, because nothing here would say so.
    """
    return {
        "ref": message.ref,
        "role": message.role,
        "content": message.content,
        "is_evidence": False,
    }


def risk_metrics_tool(
    conn: AsyncConnection, client: Redis, user_id: int, *, now: datetime | None = None
) -> ToolSpec:
    """Volatility, the latest move per holding, and the portfolio-level block.

    The description is long because every one of this result's absences is a distinct
    claim and a model that collapses two of them says something false. There are four,
    and `numeric_verify` cannot catch any of them: they are not fabricated numbers, they
    are correct numbers described wrongly.
    """

    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        if "as_of" in args:
            # Refused rather than ignored, the same way `get_positions` refuses it and for
            # a sharper reason: the service does accept an `as_of` and would answer, but
            # the *weights* come from a valuation priced at the latest quote, so a past
            # date would weight a historical return matrix by today's portfolio and label
            # the result with the past date. Silently dropping the argument would report a
            # figure as of a date it never used.
            raise ToolError(
                "'as_of' is not supported yet: the window ends at the last settled "
                "session and the weights are today's. Call with no arguments"
            )
        try:
            result = await portfolio.get_risk_metrics(conn, client, user_id=user_id, now=now)
        except UnfoldableTxnError as exc:
            raise ToolError(f"this portfolio cannot be computed: {exc}") from exc
        return result.as_json()

    return ToolSpec(
        name="get_risk_metrics",
        description=(
            "Get descriptive risk statistics for this user's portfolio: each holding's "
            "recent volatility and how unusual its latest move was, plus portfolio-level "
            "correlation, concentration and historical loss quantiles. Call this for "
            "questions about risk, volatility, concentration or how unusual a move is. "
            "Every figure describes what has already happened -- none of it forecasts a "
            "direction, a return or a price, and it must not be presented as doing so. "
            "All numbers are strings to preserve exact decimals. `sigma_daily` and "
            "`sigma_annual` are standard deviations of log returns, as fractions: 0.02 is "
            "2 percent. `z_score` is the latest log return divided by `sigma_daily`, and "
            "`percentile` says what fraction of this instrument's own history was at or "
            "below that move, so a bad day is a LOW percentile. `log_return` and "
            "`simple_return` are the same move two ways -- quote `simple_return` when "
            "writing a percentage, because a log return of -0.05 is a 4.88 percent fall "
            "and not a 5 percent one. `var95_1d` and `es95_1d` are POSITIVE fractions of "
            "loss, so 0.02 means a 2 percent loss. `var_confidence` is the confidence "
            "level both are taken at, as a fraction: quote it from there when writing a "
            "phrase like '1-day 95% value-at-risk', because the 95 in the metric names is "
            "part of a name and not a figure this result states anywhere else. Four "
            "different absences, which must "
            "never be treated as the same thing or as zero: `sigma_unavailable` says why "
            "an instrument has no volatility (`insufficient_history` means wait for data, "
            "`no_variation` means its price never moved in the window); "
            "`garch_unavailable` is always `not_implemented` and means only that a second, "
            "more refined estimator has not been written -- the EWMA figure beside it is "
            "real and usable, so do not report the volatility as unavailable; a metric "
            "with a null `value` carries an `unavailable_kind` saying why "
            "(`weights_withheld` means some holding could not be priced so a "
            "concentration would describe only part of the money, and `no_benchmark` "
            "means no benchmark series exists in this deployment and no amount of waiting "
            "will produce one); and `unadjusted` lists symbols whose returns came from "
            "unadjusted prices because no split-adjusted series exists for them, which is "
            "exact for instruments with no corporate actions. `common_days` is the number "
            "of dates every holding had a return on and is the window every "
            "portfolio-level figure uses -- it is normally smaller than any one "
            "instrument's `n_obs`. On a metric, `n_obs` counts dates and `n_holdings` "
            "counts positions: those are different units, so never compare one against "
            "the other, and a null in either means the count does not apply to that "
            "metric rather than being zero -- a concentration has no date count at all, "
            "because it is a snapshot and not a statistic over time."
        ),
        input_schema={
            "type": "object",
            "properties": {},
            # The user comes from the run's own context, never from an argument. Same rule
            # as `get_positions` and `get_alert_status`, and the same reason: a user id the
            # model could pass is a user id the model could hallucinate, and this result
            # describes a real portfolio.
            "additionalProperties": False,
        },
        handler=handler,
    )


def load_skill_tool(cat: skills.Catalogue) -> ToolSpec:
    """Block 05 tier 2: the full body of one `on_demand` skill.

    The **second** tool that wraps no service, and the second written-down
    exception to the result envelope: `as_of` and `data_quality` describe an
    observation, and this returns instructions. A skill body has no `as_of`
    because it is not about the market; giving it one would be a timestamp a
    model could quote as a figure.

    `body` is one string and must stay one string. `numeric_verify.harvest` walks
    a result for leaves it can parse as numbers, and a markdown document is not
    parseable as one -- so a skill contributes nothing to the whitelist. Split it
    into lines or sections and every example figure inside a SKILL.md becomes a
    value the model may cite as though a tool had returned it.

    An unknown name answers with the available list rather than an empty result,
    which is the design's own instruction: a model that mistyped a name can
    correct itself inside the same round rather than spending a repair loop.
    `always` skills are absent from that list, because their text is already in
    the prefix.
    """

    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        name = args.get("name")
        body = cat.body_of(name) if isinstance(name, str) else None
        if body is None:
            available = ", ".join(cat.on_demand_names()) or "none"
            raise ToolError(f"no skill named {name!r} (available: {available})")
        return {"name": name, "body": body}

    return ToolSpec(
        name="load_skill",
        description=(
            "Load the full text of one of the skills listed in your instructions. "
            "Call this when a listed skill's description matches what the user is "
            "asking for, before answering: what comes back is a method to follow, "
            "not data. It contains no figures about this portfolio, so every "
            "number in your answer still has to come from a tool result. This call "
            "counts in the tool numbering like any other: if it is your first call, "
            "the next tool you call returns t2, not t1."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "The skill's name, exactly as listed in your instructions.",
                }
            },
            "required": ["name"],
            "additionalProperties": False,
        },
        handler=handler,
    )


def default_registry(
    conn: AsyncConnection,
    client: Redis,
    user_id: int,
    source: ResultSource,
    *,
    now: datetime | None = None,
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
            quote_tool(conn, client, now=now),
            positions_tool(conn, client, user_id, now=now),
            risk_metrics_tool(conn, client, user_id, now=now),
            alert_status_tool(conn, user_id, now=now),
            context_retrieve_tool(source),
            load_skill_tool(skills.catalogue()),
        ]
    )
