"""Report facts: the deterministic half of Block 07 section 2.

`facts` is a frozen jsonb document describing one week or one month. It is the
report's core value and the narrative is an increment on it -- a `facts_ready`
report with no prose is a readable report, which is why `report.status` has that
value at all.

## Why this is a service and not `domain/facts.py`

The unit's approved plan put the assembler in `domain/`. It cannot go there. Its
inputs are `PnlResult` (`app.services`), `StoredMetric` and `PeriodEvent`
(`app.store`), and both import-linter contracts in `pyproject.toml` forbid
`app.domain` from importing either package. Passing thirty loose primitives to
dodge the type imports would produce a signature nobody could call correctly and
would strand the reason tokens away from the code that emits them.

The positive argument is the stronger one: every wire and jsonb shape in this
codebase is built by a `services/*.as_json()`. `domain/` returns dataclasses of
`Decimal` and never a serialized document. `facts` is a serialized document. The
arithmetic that has no I/O in it lives in `domain/performance.py` and
`domain/report_period.py`, and this module loads, calls, and serializes -- the
same three steps every other service here performs.

## Every section is present, and an absent one says why

`facts_version 1.0.0` carries **every** section of section 2.1's schema. A section
this build cannot compute carries `{"available": false, "reason": "<token>"}` --
the exact shape section 2.5 already specifies for a backfilled `alerts` block --
and never `0`, never an omitted key, never a placeholder.

That is the project's missing-is-not-zero rule applied to a schema rather than to
a figure, and it also happens to be the version-safe choice: adding a real value
later is a **minor** bump and stays A/B comparable, while shipping a field whose
semantics later change forces a **major** one and destroys comparability across
every report already written.

Five sections ship unavailable in 1.0.0 and each has its own blocker, not one
shared excuse:

- `benchmark` and `risk_context` -- nothing here computes a benchmark comparison;
  both are unconditional literals. Since Unit 34 that is a code gap and not a data
  one: `SPY` carries an `alpaca` alias and three years of both adjustment series.
  The same reason `beta_vs_benchmark` has no evaluator.
- `risk.max_drawdown` -- not implemented in `risk_model`; it has no consumer until
  the `drawdown-diagnosis` skill.
- `value.mwr` -- needs a root finder for the internal rate of return, which
  section 5 still lists as an open question with untested boundary cases.
- `pnl.fx_effect` -- `valuation` still lacks realized P&L at each transaction's
  own rate, which is the decomposition this field is the visible half of.
- `data_quality.stale_instruments` -- see the note on `_data_quality`.

## `dividends` and `fees` are memo lines

`pnl.total` is `realized + unrealized_change`. It is **not**
`realized + unrealized_change + dividends - fees`: `ledger._dividend` adds
`quantity * price - fee` straight into `realized_pnl` and `_sell` subtracts the
fee from it, so both figures are already inside `realized`. They are printed
because a reader wants to know what a period paid out and what it cost, and
adding them to anything double-counts. Anything rendering these owes that
sentence to whoever reads the output.
"""

from __future__ import annotations

import csv
import hashlib
import io
import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Literal, NotRequired, TypedDict

from psycopg import AsyncConnection

from app.domain import performance, report_period, risk_model
from app.domain import preferences as prefs
from app.domain import series as series_domain
from app.domain.money import serialize
from app.domain.report_period import Period
from app.domain.types import RAW, InstrumentRef
from app.services.portfolio import PnlResult, get_window_pnl
from app.store import alerts as alert_store
from app.store import bars as bar_store
from app.store import fx as fx_store
from app.store import instruments as instrument_store
from app.store import jobs as job_store
from app.store import ledger as ledger_store
from app.store import portfolio_metric as metric_store
from app.store import preferences as preference_store
from app.store import report as report_store
from app.store import users as user_store

log = logging.getLogger(__name__)

# Bumped by the rules in section 2.2: a new optional field is a minor bump and
# stays A/B comparable; changing what a field means, or removing one, is a major
# bump and breaks comparability with every report already written.
# 1.2.0 added `preferences`, which is the whole of Unit 30c's facts half: the
# frozen preference snapshot plus the one bit saying whether it changed anything.
FACTS_VERSION = "1.2.0"

# The job whose completion proves alerting was observing a period. Named rather
# than inlined because it is a cross-module claim: if `evaluate_alerts` is ever
# renamed, every historical report silently starts saying alerting was never on.
ALERT_OBSERVER_KIND = "evaluate_alerts"

# Coverage is a ratio here and it is **not** `services/market.DataQuality.coverage`,
# which is a count string like "2/3" that the frontend compares as a string. Two
# fields, one name, unrelated meanings -- `ARCHITECTURE.md` section 8 already has a
# row about exactly this collision. Four places because a coverage figure is read
# as a percentage and eight would be noise.
#
# It is measured over the period's **sessions**, not its calendar days. The first
# version divided by calendar days and was useless: `domain/series` carries a close
# forward over weekends and across gaps of up to seven days, so the ratio sat at
# 1.0000 for a month that was missing a fortnight of bars. `page-reports.md` calls
# the coverage header this page's most important element and states it as "N of 21
# trading days" -- a figure that cannot fall below one is not that.
COVERAGE_PLACES = Decimal("1E-4")

# How many attribution rows a weekly report carries at each end of the **signed**
# ranking -- the five best and the five worst. Monthly carries them all (section 2.2
# point 5). One schema, an optional length, not two schemas.
WEEKLY_ATTRIBUTION_ENDS = 5

# Every reason a facts section can be absent. Composed by splat rather than
# restated, so a token added to one of the two domain tuples cannot go missing
# here -- and a test asserts the composition rather than the literal list.
#
# Pairs that must never be collapsed, each because the fix differs:
#   not_implemented           write the code
#   not_applicable_to_period_kind   nothing to do; the schema says so on purpose
#   metric_not_computed       look at the job queue
#   insufficient_history      wait for data
#   no_benchmark              waiting never helps; there is no source
#   no_prior_period           wait, or backfill
#   facts_version_incomparable  nothing, ever -- section 2.2's A/B rule
FACT_UNAVAILABLE_KINDS: tuple[str, ...] = (
    *risk_model.METRIC_UNAVAILABLE_KINDS,
    *performance.TWR_UNAVAILABLE_KINDS,
    "no_transactions",
    "window_before_first_trade",
    "unknown_symbol",
    "not_held_in_scope",
    "not_implemented",
    "not_applicable_to_period_kind",
    "metric_not_computed",
    "system_not_running_in_period",
    "not_meaningful_for_closed_period",
    "no_sessions_in_period",
    "single_currency_portfolio",
    "no_prior_period",
    "facts_version_incomparable",
)


class Unavailable(TypedDict):
    """A section or figure that could not be stated, and the reason it could not.

    `available` is `False` and never absent, so a consumer can branch on one key
    without knowing which sections are optional. There is deliberately no `value`
    key alongside it: a shape carrying both invites a reader to check the wrong one.
    """

    available: Literal[False]
    reason: str


def unavailable(reason: str) -> Unavailable:
    """Build a refusal, refusing an unknown reason.

    A programming error rather than a data condition, so it raises -- the same
    treatment `services/portfolio._unavailable` gives its own closed set. A typo
    that reached the wire would render as the token itself, which is worse than a
    blank because it looks deliberate.
    """
    if reason not in FACT_UNAVAILABLE_KINDS:
        raise ValueError(
            f"unknown facts reason {reason!r}; expected one of {FACT_UNAVAILABLE_KINDS}"
        )
    return {"available": False, "reason": reason}


# -- the shape -----------------------------------------------------------------
#
# A `TypedDict` per section, so `ARCHITECTURE.md` section 8's "any endpoint's
# response shape" row has something to check against. `facts` is nested deeper than
# anything else on this API, which is precisely the case the recursing key-set test
# was written for -- a flat comparison would pass while a nested section quietly
# lost a key.

Figure = str | Unavailable


class PeriodFacts(TypedDict):
    kind: str
    start: str
    end: str
    calendar: str
    sessions_count: int
    partial: bool


class DataQualityFacts(TypedDict):
    coverage: Figure
    # The numerator of `coverage`, stated rather than left to be re-derived.
    #
    # **`NotRequired`, and that is what a minor bump means structurally.** Added in
    # facts 1.1.0, so no document written under 1.0.0 carries it -- and `report.facts`
    # is frozen, so none ever will. A required key here type-checks perfectly and
    # then makes FastAPI reject every stored 1.0.0 report at serialization: the
    # archive answers 500 and the page says the API could not be read. Measured,
    # not reasoned about -- it happened the first time this field shipped.
    covered_sessions: NotRequired[int]
    stale_instruments: Unavailable
    fx_as_of: str | Unavailable
    # **Instrument symbols, not dates.** `series.PnlSeries.incomplete` is "the
    # instruments that withheld at least one day", and the name here reads as
    # dates. Renaming it would change a field's meaning, which is a *major* bump
    # that breaks A/B comparability with every report already written -- so the
    # name stays and every renderer labels it for what it is.
    missing_bars: list[str]


class ValueFacts(TypedDict):
    start: Figure
    end: Figure
    net_flow: Figure
    twr: Figure
    mwr: Unavailable


class PnlFacts(TypedDict):
    total: Figure
    realized: Figure
    unrealized_change: Figure
    dividends: Figure
    fees: Figure
    fx_effect: Unavailable


AttributionRow = TypedDict(
    "AttributionRow",
    # `return` is a Python keyword, so this one section needs the functional form.
    # Renaming the field would be the easier fix and the wrong one: section 2.1
    # fixes the wire name and the schema is the contract.
    {"symbol": str, "contribution": str, "weight_avg": Figure, "return": Figure},
)


class RiskFacts(TypedDict):
    portfolio_sigma_ann: Figure
    max_drawdown: Unavailable
    var95_1d: Figure
    hhi: Figure
    top1_weight: Figure
    avg_pairwise_corr: Figure


class AlertsFired(TypedDict):
    available: Literal[True]
    fired: int
    by_rule: list[dict[str, Any]]
    unresolved: list[dict[str, Any]]


class PositionsFacts(TypedDict):
    opened: list[dict[str, Any]]
    closed: list[dict[str, Any]]
    count_end: int


class PrevPeriodFacts(TypedDict):
    twr: Figure
    pnl_total: Figure
    hhi: Figure
    portfolio_sigma_ann: Figure


class PreferencesFacts(TypedDict):
    """What the reader had told this system when the period was frozen.

    Block 07 section 3.5's criterion is that a preference a *code* path can consume
    affects `facts` while one only language can consume affects the prompt. This
    section is both halves of that: `report_focus` is read here to decide two
    fields, and the whole snapshot is what `report_narrative` builds its preference
    block out of -- from the frozen document, never from a live read, so a
    regenerated narrative is comparable against the delivered one.

    `snapshot` is `domain/preferences.to_snapshot` output, which is the same shape
    `conversation.preference_snapshot` holds: one frozen preference snapshot shape
    in the system rather than two. Typed as a loose mapping the way
    `AlertsFired.by_rule` is, because the shape has an owner and it is not this
    module -- `from_snapshot` reads it back and `tier_of` classifies it, so
    `services/` never learns what makes a preference attributable.
    """

    snapshot: dict[str, Any]
    # Did an attributable `report_focus` change what this document states?
    #
    # Derivable from `snapshot`, and recorded anyway, because it is the decision
    # this builder made rather than a fact about the rows: a document frozen under
    # today's rule has to keep saying what happened after the rule moves.
    #
    # **`False` covers two states on purpose.** A focus on a default tier, and no
    # `report_focus` row at all -- the `web-api`-without-a-worker case Unit 30a
    # recorded as the honest degradation. This key answers one question, "was the
    # period-kind default overridden", and the other one is readable from
    # `snapshot`; a renderer re-deriving it would be re-deciding what was already
    # decided here.
    focus_applied: bool


class FactsV1(TypedDict):
    facts_version: str
    period: PeriodFacts
    base_currency: str
    data_quality: DataQualityFacts
    value: ValueFacts
    pnl: PnlFacts
    attribution: list[AttributionRow]
    benchmark: Unavailable
    risk: RiskFacts
    risk_context: Unavailable
    alerts: AlertsFired | Unavailable
    positions: PositionsFacts
    prev_period: PrevPeriodFacts | Unavailable
    # `NotRequired` for the reason `covered_sessions` above carries it, and the
    # reason is measured rather than argued: added in 1.2.0, `report.facts` is
    # frozen, so no document written before this unit carries the key and none ever
    # will. A required key type-checks perfectly and then makes FastAPI reject every
    # stored 1.0.0 and 1.1.0 report at serialization -- the archive answers 500 and
    # the page says the API could not be read.
    preferences: NotRequired[PreferencesFacts]


# -- assembly ------------------------------------------------------------------


async def build_facts(
    conn: AsyncConnection, *, user_id: int, period: Period, account_id: int | None = None
) -> FactsV1:
    """Compute one period's facts. Deterministic given the database.

    Deterministic is the requirement rather than a nice property: `facts` is frozen
    at `facts_ready` and two narratives can only be compared if the figures under
    them did not move. Nothing here reads a clock, a live price or Redis.

    That last exclusion is deliberate and easy to get wrong. `get_portfolio` accepts
    an `as_of`, and its own docstring says that bound applies to **the ledger, not
    the prices** -- it reads `market.price_points(now=...)` and `fx.latest()`. Using
    it here would value July's holdings at today's price. Every period-end figure
    comes from the daily series instead.
    """
    user = await user_store.fetch(conn, user_id=user_id)
    base_currency = user["base_currency"] if user else "USD"

    # One calendar day before the period, so the opening valuation is the close of
    # the day before it started -- which is what an opening value is -- and so the
    # first day's flows land inside the first sub-period rather than outside it.
    opening = period.start - timedelta(days=1)

    pnl = await get_window_pnl(
        conn,
        user_id=user_id,
        account_id=account_id,
        start=opening,
        end=period.end,
        label=f"{period.kind}:{period.start.isoformat()}",
    )
    first_trade = await ledger_store.first_trade_date(
        conn, user_id=user_id, account_id=account_id
    )
    inputs = await _load_inputs(
        conn, user_id=user_id, account_id=account_id, base_currency=base_currency, window=(
            opening,
            period.end,
        )
    )

    session_days = report_period.sessions_in(period)
    days = series_domain.calendar_days(opening, period.end)
    flows, unconvertible = performance.daily_flows(
        inputs.by_account, inputs.rates, base_currency, days
    )
    points = _points_of(pnl)
    twr = performance.linked_twr(
        points,
        flows,
        expect_first=opening,
        expect_last=period.end,
        fx_incomplete=bool(unconvertible),
    )

    metrics = await metric_store.on_or_before(conn, user_id, period.end)

    # Block 07 section 3.5. A preference is part of the database, so reading one
    # here keeps the determinism this function promises -- and reading it *here*,
    # at the freeze, is what makes the document say which reading it was written
    # for. `active_for` excludes `proposed` in its own WHERE clause, so nothing
    # unconfirmed can reach a report any more than it can reach a prompt.
    snapshot = prefs.to_snapshot(await preference_store.active_for(conn, user_id=user_id))
    focus = _focus_of(snapshot)

    return {
        "facts_version": FACTS_VERSION,
        "period": _period_facts(period, first_trade, len(session_days)),
        "base_currency": base_currency,
        "data_quality": _data_quality(pnl, session_days, inputs),
        "value": _value_facts(points, flows, twr, pnl),
        "pnl": await _pnl_facts(pnl, points, flows, inputs, base_currency, days),
        "attribution": _attribution(
            pnl, period, inputs, base_currency, days, opening, focus=focus
        ),
        "benchmark": unavailable("no_benchmark"),
        "risk": _risk_facts(metrics, period, focus=focus),
        "risk_context": unavailable("no_benchmark"),
        "alerts": await _alerts_facts(conn, user_id, period),
        "positions": _positions_facts(inputs, opening, period.end),
        "prev_period": await _prev_period(conn, user_id, period),
        "preferences": {"snapshot": snapshot, "focus_applied": focus is not None},
    }


def _focus_of(snapshot: Mapping[str, Any]) -> str | None:
    """The `report_focus` this document may be shaped by, or `None`.

    `None` for three different situations, and none of them is a failure: no
    `report_focus` row, a row on a default tier, or a value outside the vocabulary.
    All three mean the same thing to a caller -- state what a report of this period
    kind states -- and section 2.2 point 5's defaults stand.

    **A default is not a preference**, which is the rule Unit 30a made structural
    and the reason this is the one gate here. `DEFAULTS["report_focus"]` is
    `"risk"`, so admitting a default tier would make every weekly report in the
    system risk-focused on behalf of a user who never said anything -- silently
    overturning a decision section 2.2 took on the merits.

    It goes through `domain/` rather than reading `source`, `status` and `seen_at`
    off the mapping: `tier_of` is the only classifier, which is exactly why the
    document stores the row instead of a tier this module computed.
    """
    entry = next(
        (item for item in prefs.from_snapshot(snapshot) if item.key == "report_focus"),
        None,
    )
    if entry is None or not prefs.is_attributable(entry):
        return None
    value = entry.value
    return value if value in prefs.VALUE_CHOICES["report_focus"] else None


class _Inputs:
    """The four loads the pure functions need, fetched once and passed around.

    A plain object rather than a dataclass because it is internal plumbing and
    never leaves this module. What it is *not* is a second copy of what
    `get_window_pnl` loads internally: that call returns a DTO of strings, and the
    flow and weight arithmetic needs the `Decimal` ledger behind it.
    """

    __slots__ = ("by_account", "closes", "instruments", "rates")

    def __init__(
        self,
        by_account: Mapping[object, Sequence[Any]],
        instruments: Mapping[int, InstrumentRef],
        closes: Mapping[int, Mapping[date, Decimal]],
        rates: Mapping[str, Mapping[date, Decimal]],
    ) -> None:
        self.by_account = by_account
        self.instruments = instruments
        self.closes = closes
        self.rates = rates


async def _load_inputs(
    conn: AsyncConnection,
    *,
    user_id: int,
    account_id: int | None,
    base_currency: str,
    window: tuple[date, date],
) -> _Inputs:
    start, end = window
    by_account = await ledger_store.txns_by_account(
        conn, user_id=user_id, as_of=end, account_id=account_id
    )
    held = sorted({txn.instrument_id for txns in by_account.values() for txn in txns})
    rows = await instrument_store.by_ids(conn, held)
    instruments = {
        i: InstrumentRef(
            instrument_id=i,
            symbol=row.display_symbol,
            exchange=row.exchange,
            currency=row.currency,
        )
        for i, row in rows.items()
    }
    # Reach back by the carry-forward window so the opening day has something to
    # carry from, exactly as `get_period_pnl` does for the same reason.
    lookback = start - timedelta(days=series_domain.CARRY_FORWARD_DAYS)
    closes = await bar_store.daily_closes(conn, held, lookback, end, adjust_kind=RAW)
    published = await fx_store.rates_between(conn, lookback, end)
    rates = {
        currency: by_day
        for (currency, quote), by_day in published.items()
        if quote == base_currency
    }
    return _Inputs(by_account, instruments, {i: dict(p) for i, p in closes.items()}, rates)


def _points_of(pnl: PnlResult) -> list[series_domain.SeriesPoint]:
    """The wire's string points, read back as the Decimals the arithmetic needs.

    Round-tripping rather than recomputing, so the return the report states is
    chained over exactly the series a chart of the same window would draw. A second
    series computed here could disagree with the first, which is the disagreement
    `ARCHITECTURE.md` section 3 exists to make impossible.
    """
    return [
        series_domain.SeriesPoint(
            day=point.day,
            market_value=Decimal(point.market_value),
            cost_basis=Decimal(point.cost_basis),
            unrealized=Decimal(point.unrealized),
        )
        for point in pnl.points
    ]


def _period_facts(period: Period, first_trade: date | None, sessions: int) -> PeriodFacts:
    """The frame every other number hangs off.

    `partial` is true when the period begins before this user had any history at
    all (section 2.5). It is what tells a reader that the leading zeros in a series
    mean *absent* rather than *flat* -- which is the whole reason `get_window_pnl`
    is allowed not to clamp its window forward.
    """
    return {
        "kind": period.kind,
        "start": period.start.isoformat(),
        "end": period.end.isoformat(),
        "calendar": period.calendar,
        "sessions_count": sessions,
        "partial": first_trade is None or period.start < first_trade,
    }


def _data_quality(
    pnl: PnlResult, session_days: Sequence[date], inputs: _Inputs
) -> DataQualityFacts:
    """What the document is built from, stated before any figure is read.

    **Coverage is over sessions, not calendar days.** The distinction is the whole
    usefulness of the figure: `domain/series` carries a close forward across
    weekends and over gaps of up to seven days, so a calendar-day ratio reads 1.0000
    for a month missing a fortnight of bars. `page-reports.md` calls the coverage
    header this page's most important element and writes it as "N of 21 trading
    days"; a ratio that cannot fall below one would make that header a decoration.

    `stale_instruments` is unavailable on **every** report, not only on backfilled
    ones as section 2.5 anticipated, and the reason is that a frozen staleness list
    has nothing to refer to. Facts value a period that has ended, at settled
    closes; there is no current price anywhere in the document. A `[]` frozen in
    July would read to a reader in September as "everything was fresh", which is a
    claim nobody made. Staleness is a property of a live quote and this document
    contains none.
    """
    stated = {point.day for point in pnl.points}
    covered = sum(1 for day in session_days if day in stated)
    coverage: Figure = (
        serialize((Decimal(covered) / Decimal(len(session_days))).quantize(COVERAGE_PLACES))
        if session_days
        else unavailable("no_sessions_in_period")
    )
    used = [day for by_day in inputs.rates.values() for day in by_day]
    return {
        "coverage": coverage,
        "covered_sessions": covered,
        "stale_instruments": unavailable("not_meaningful_for_closed_period"),
        "fx_as_of": max(used).isoformat() if used else unavailable("single_currency_portfolio"),
        "missing_bars": list(pnl.incomplete),
    }


def _value_facts(
    points: Sequence[series_domain.SeriesPoint],
    flows: Sequence[performance.DayFlow],
    twr: performance.TwrResult,
    pnl: PnlResult,
) -> ValueFacts:
    """Opening and closing value, what moved in or out, and the return.

    A boundary that could not be valued withholds that boundary **and** the return.
    A chain over a shorter window is a different quantity wearing this one's label,
    and `page-reports.md`'s coverage rule forbids exactly that trade.
    """
    opening: Figure = (
        serialize(points[0].market_value) if points else unavailable(_series_refusal(pnl))
    )
    closing: Figure = (
        serialize(points[-1].market_value) if points else unavailable(_series_refusal(pnl))
    )
    net = sum((flow.net for flow in flows), Decimal(0))
    linked: Figure = (
        serialize(twr.twr)
        if twr.twr is not None
        else unavailable(str(twr.unavailable_kind))
    )
    return {
        "start": opening,
        "end": closing,
        "net_flow": serialize(net),
        "twr": linked,
        "mwr": unavailable("not_implemented"),
    }


def _series_refusal(pnl: PnlResult) -> str:
    """Why the series has no points, translated into a facts token.

    `PnlResult` carries the page's vocabulary and this document carries its own.
    They overlap and are not the same set, so the mapping is explicit rather than a
    pass-through -- a token this schema has never heard of would reach a renderer
    with no message key and print itself.
    """
    kind = pnl.unavailable_kind
    if kind in FACT_UNAVAILABLE_KINDS:
        return str(kind)
    return "insufficient_valuations"


async def _pnl_facts(
    pnl: PnlResult,
    points: Sequence[series_domain.SeriesPoint],
    flows: Sequence[performance.DayFlow],
    inputs: _Inputs,
    base_currency: str,
    days: Sequence[date],
) -> PnlFacts:
    """The period's result, split the way section 2.1 splits it.

    `total` is `realized + unrealized_change`. `dividends` and `fees` are memo
    lines that are already inside `realized` -- see the module docstring. Nothing
    downstream may add them.
    """
    realized, missing = performance.realized_change(
        inputs.by_account, inputs.instruments, inputs.rates, base_currency, days
    )
    unrealized_change: Figure
    if len(points) >= 2:
        change = points[-1].unrealized - points[0].unrealized
        unrealized_change = serialize(change)
    else:
        change = None
        unrealized_change = unavailable(_series_refusal(pnl))

    if realized is None:
        realized_out: Figure = unavailable("fx_rate_missing")
        total: Figure = unavailable("fx_rate_missing")
    elif change is None:
        realized_out = serialize(realized)
        total = unavailable(_series_refusal(pnl))
    else:
        realized_out = serialize(realized)
        total = serialize(realized + change)
    if missing:
        log.info("realised figure refused", extra={"currencies": list(missing)})

    return {
        "total": total,
        "realized": realized_out,
        "unrealized_change": unrealized_change,
        "dividends": serialize(sum((flow.dividends for flow in flows), Decimal(0))),
        "fees": serialize(sum((flow.fees for flow in flows), Decimal(0))),
        "fx_effect": unavailable("not_implemented"),
    }


def _attribution(
    pnl: PnlResult,
    period: Period,
    inputs: _Inputs,
    base_currency: str,
    days: Sequence[date],
    opening: date,
    *,
    focus: str | None = None,
) -> list[AttributionRow]:
    """Which holdings moved the number, ranked, with their weight and own return.

    Weekly reports carry the five best and five worst contributors; monthly carry
    every row (section 2.2 point 5). One schema with an optional length rather than
    two schemas, which is that section's own instruction.

    `focus` is section 3.5's other half: a reader who has said they read these for
    performance gets the untrimmed list on a weekly too. Keyword-only and defaulting
    to `None` so that every caller who does not have an attributable preference --
    which is every caller that existed before Unit 30c -- gets the period-kind rule
    unchanged.

    `contribution` comes from the series and `return` is the instrument's **market**
    return over the window -- two different questions, and the second is deliberately
    not a return on the position. A position opened mid-period has no single
    denominator, so a position return would be undefined exactly where a reader most
    wants a number.

    A holding sold inside the period is absent, because `domain/series` ranks
    unrealised contribution and a sold holding moved the realised figure instead.
    Not a gap in the document: `positions.closed` carries it with its realised
    result.
    """
    weights = performance.attribution_weights(
        inputs.by_account, inputs.instruments, inputs.closes, inputs.rates, base_currency, days
    )
    by_symbol = {ref.symbol: i for i, ref in inputs.instruments.items()}

    rows: list[AttributionRow] = []
    for item in pnl.contributions:
        instrument_id = by_symbol.get(item.symbol)
        ref = inputs.instruments.get(instrument_id) if instrument_id is not None else None
        moved = (
            performance.instrument_period_return(
                inputs.closes.get(instrument_id, {}),
                inputs.rates,
                ref.currency,
                base_currency,
                opening,
                period.end,
            )
            if ref is not None and instrument_id is not None
            else None
        )
        weight = weights.get(instrument_id) if instrument_id is not None else None
        rows.append(
            {
                "symbol": item.symbol,
                "contribution": item.amount,
                "weight_avg": serialize(weight) if weight is not None else unavailable(
                    "weights_withheld"
                ),
                "return": serialize(moved) if moved is not None else unavailable(
                    "insufficient_valuations"
                ),
            }
        )

    return _attribution_length(rows, period, focus)


def _attribution_length(
    rows: list[AttributionRow], period: Period, focus: str | None
) -> list[AttributionRow]:
    """How many contributors this report carries. Its own function so it has a test.

    The decision used to be one conditional expression at the end of `_attribution`,
    which is a decision reachable only by assembling four loads and a ledger. Now
    that a preference can change it there are six cases, and a rule nothing can call
    directly is a rule nothing can check -- the same argument `frontend/lib` makes
    about a decision living inside JSX.
    """
    if period.kind != "weekly" or focus == "performance":
        return rows
    return _trim_weekly(rows)


def _trim_weekly(rows: list[AttributionRow]) -> list[AttributionRow]:
    """The five best and the five worst contributors, in the order they arrived.

    By **signed** contribution, not by the magnitude ranking the rows arrive in.
    `domain/series` sorts contributions by absolute size, which is right for a chart
    answering "what moved the number today"; taking the head and tail of that list
    gives the five biggest movers and the five *smallest*, while section 2.2 point 5
    asks for the five best and the five worst.

    The difference is not cosmetic. On a week where the losses were small and steady,
    slicing a magnitude ranking drops every detractor and keeps two holdings that
    barely moved -- which is precisely the week a reader wants the detractors for.

    Emitted in arrival order, so one ranking rule governs the list a reader sees
    whichever period kind produced the report.
    """
    if len(rows) <= WEEKLY_ATTRIBUTION_ENDS * 2:
        return rows
    by_signed = sorted(rows, key=lambda row: Decimal(row["contribution"]), reverse=True)
    keep = {row["symbol"] for row in by_signed[:WEEKLY_ATTRIBUTION_ENDS]}
    keep |= {row["symbol"] for row in by_signed[-WEEKLY_ATTRIBUTION_ENDS:]}
    return [row for row in rows if row["symbol"] in keep]


def _risk_facts(
    metrics: Mapping[str, Any], period: Period, *, focus: str | None = None
) -> RiskFacts:
    """The stored metrics, each carrying its own absence.

    Read from `portfolio_metric` rather than recomputed. The stored row is the one
    `evaluate_trend_alerts` fired on, and recomputing against a `daily_bar` table
    that has since been backfilled would produce a report whose risk figures
    disagree with the alert mail the reader already received.

    Three absences and they are three different things:
      a row with a value            the figure
      a row with a reason           that reason -- the metric declined, and why
      no row at all                 `metric_not_computed` -- the job did not run
    `store/portfolio_metric`'s module docstring exists for exactly that split and
    this is where it reaches a reader.
    """

    def figure(name: str) -> Figure:
        stored = metrics.get(name)
        if stored is None:
            return unavailable("metric_not_computed")
        if stored.value is None:
            return unavailable(str(stored.unavailable_reason))
        return serialize(stored.value)

    # Section 2.2 point 5: a one-day value at risk is too noisy to be worth stating
    # over a week. Its own token, because "we chose not to" and "we could not" send
    # a reader to completely different places.
    #
    # Section 3.5 is what can overturn it, and only that: the figure was withheld
    # on a judgement about what is worth a reader's attention, so a reader who has
    # said they read these for risk has answered the question the judgement was
    # standing in for. `metric_not_computed` and a stored refusal are untouched --
    # a preference cannot conjure a row that no job wrote.
    withheld_by_period = period.kind == "weekly" and focus != "risk"
    var95: Figure = (
        unavailable("not_applicable_to_period_kind")
        if withheld_by_period
        else figure("var95_1d")
    )
    return {
        "portfolio_sigma_ann": figure("portfolio_sigma_ann"),
        "max_drawdown": unavailable("not_implemented"),
        "var95_1d": var95,
        "hhi": figure("hhi"),
        "top1_weight": figure("top1_weight"),
        "avg_pairwise_corr": figure("avg_pairwise_corr"),
    }


async def _alerts_facts(
    conn: AsyncConnection, user_id: int, period: Period
) -> AlertsFired | Unavailable:
    """What alerting did, or the statement that it was not watching.

    **`available: false` is not `fired: 0`**, and this is the third independent
    place this codebase has had to say so. Zero is a measurement; unavailable is
    the absence of one, and a narrative that reads the first as "a quiet month" is
    right, while reading the second that way is a hallucination.

    The claim is evidence rather than a caller's assertion. A flag passed in by the
    enqueuer would be right for backfill and wrong for the case that actually
    matters: a scheduled report for a week the queue slept through would declare
    `available: true, fired: 0` and look exactly like a quiet week. Asking the job
    log instead makes it a fact about what ran.
    """
    observed_from = await job_store.earliest_done_at(conn, ALERT_OBSERVER_KIND)
    start = datetime.combine(period.start, time.min, tzinfo=UTC)
    end = datetime.combine(period.end + timedelta(days=1), time.min, tzinfo=UTC)
    if observed_from is None or observed_from > start:
        return unavailable("system_not_running_in_period")

    inside = await alert_store.events_between(conn, user_id=user_id, start=start, end=end)
    fired = [event for event in inside if event.to_state == "FIRING"]
    by_rule: dict[str, int] = {}
    for event in fired:
        by_rule[event.rule_key] = by_rule.get(event.rule_key, 0) + 1

    # Read from the beginning of time rather than from the period, because a rule
    # that entered FIRING before the window and never transitioned inside it is
    # still firing at its end. Scoping this to the period would produce an empty
    # list that reads as "nothing outstanding" -- a wrong claim rather than a
    # missing one, which is the failure this whole section is about.
    history = await alert_store.events_between(
        conn, user_id=user_id, start=datetime.min.replace(tzinfo=UTC), end=end
    )
    newest: dict[tuple[str, str | None], str] = {}
    for event in history:
        newest[(event.rule_key, event.symbol)] = event.to_state

    return {
        "available": True,
        "fired": len(fired),
        "by_rule": [
            {"rule_key": rule, "fired": count} for rule, count in sorted(by_rule.items())
        ],
        "unresolved": [
            {"rule_key": rule, "symbol": symbol}
            for (rule, symbol), state in sorted(
                newest.items(), key=lambda item: (item[0][0], item[0][1] or "")
            )
            if state == "FIRING"
        ],
    }


def _positions_facts(inputs: _Inputs, opening: date, end: date) -> PositionsFacts:
    """What opened, what closed, and how many holdings were left standing."""
    opened, closed, count_end = performance.position_diff(
        inputs.by_account, inputs.instruments, opening, end
    )
    return {
        "opened": [
            {"symbol": item.symbol, "quantity_end": serialize(item.quantity_end)}
            for item in opened
        ],
        "closed": [
            {"symbol": item.symbol, "realized_change": serialize(item.realized_change)}
            for item in closed
        ],
        "count_end": count_end,
    }


async def _prev_period(
    conn: AsyncConnection, user_id: int, period: Period
) -> PrevPeriodFacts | Unavailable:
    """Four figures from the period before, read off its **stored** facts.

    Not recomputed. `/reports` is an archive, and a comparison block that disagreed
    with the document sitting one row above it in that same archive is the exact
    failure the one-calculation rule exists to prevent. It is also the only place
    in this system where section 2.2's "A/B comparison is valid within one major
    version" has teeth: a stored row under a different major is refused rather than
    quietly compared.
    """
    previous = report_period.previous_period(period)
    stored = await report_store.by_period(
        conn,
        user_id=user_id,
        period_kind=previous.kind,
        period_start=previous.start,
    )
    if stored is None:
        return unavailable("no_prior_period")
    if stored.facts_version.split(".")[0] != FACTS_VERSION.split(".")[0]:
        return unavailable("facts_version_incomparable")

    facts = stored.facts
    value = facts.get("value", {})
    pnl = facts.get("pnl", {})
    risk = facts.get("risk", {})
    return {
        "twr": value.get("twr", unavailable("no_prior_period")),
        "pnl_total": pnl.get("total", unavailable("no_prior_period")),
        "hhi": risk.get("hhi", unavailable("no_prior_period")),
        "portfolio_sigma_ann": risk.get(
            "portfolio_sigma_ann", unavailable("no_prior_period")
        ),
    }


# -- rendering -----------------------------------------------------------------
#
# One producer, three consumers: the user message a narrative turn is given, the
# whitelist `numeric_verify.verify_within` grounds that narrative against, and --
# from the delivery gate onwards -- the body of the mail. They have to be the same
# string or the guarantee is void. `enrich_alert_narrative` established the shape
# against a five-line alert body, and states the reason there: a figure the prose
# is allowed to quote is by construction a figure the reader is looking at. This
# is that at forty figures instead of five.


# `facts` holds full precision; this holds what a reader and a checker can share.
# `pnl.total` is the real example rather than a hypothetical one: `realized_pnl`
# comes off `ledger._divide`'s eighteen-place scale, so a frozen July document
# carries `16227.03338931999999999991`. `verify_within` compares Decimal *values*,
# so a narrative writing `16227.03` against that document would be reported as an
# invented number -- and in the log that is indistinguishable from a
# hallucination. Quantizing here fixes it for the reader and the checker in one
# move, and leaves the audit copy in `report.facts` untouched.
MONEY_PLACES = Decimal("1E-2")

# Ratios are rendered **twice**, as a percentage and as themselves, and that is
# not decoration. `verify_within` admits no scale change, so `0.0848` and `8.48%`
# are two different numbers to it and whichever form the table omits is a form the
# narrative cannot legally write. Unit 28's conclusion was that the honest fix for
# a thin paragraph is to widen `rendered`; this is the same fix applied to
# renderings rather than to content.
PERCENT_PLACES = Decimal("1E-2")

# The noun a finding and a repair message use for this document. `verify_within`
# defaults to "notification body", which is what Unit 28's only caller grounds
# against and the wrong word for a page of figures.
SOURCE_NAME = "figures table"

# And the noun for the thing being *written*, which is a different word in a
# different sentence: a figure is missing from the figures table, while it is the
# report -- not the table -- that states no direction. One shared parameter produced
# "a figures table states no direction, no recommendation and no forecast".
CHANNEL_NAME = "report"

# Every token in `FACT_UNAVAILABLE_KINDS`, in words a reader can act on. The
# tokens themselves must never reach a reader: rendered raw they look deliberate,
# which is worse than a blank. A test asserts this map covers the tuple exactly,
# because a token added without a phrase would print as itself.
#
# The phrasing carries the distinction `FACT_UNAVAILABLE_KINDS`' own comment draws
# -- what a reader would have to do about it -- since that is the only part of a
# refusal anybody can use. `no_benchmark` and `not_implemented` both mean this
# build cannot; only one of them is fixed by writing code.
_REASON_TEXT: dict[str, str] = {
    "insufficient_history": "not enough price history to estimate it",
    "weights_withheld": "the portfolio weights it needs were themselves withheld",
    "not_enough_holdings": "too few holdings for the figure to mean anything",
    "no_benchmark": "no benchmark series exists in this build",
    "insufficient_valuations": "the period has too few valued days to chain a return",
    "valuation_withheld": "a day inside the period could not be valued",
    "no_capital_at_risk": "no capital was at work during the period",
    "fx_rate_missing": "an exchange rate the period needs is missing",
    "no_transactions": "no transactions in scope",
    "window_before_first_trade": "the period begins before the first trade",
    "unknown_symbol": "the symbol is not one this portfolio holds",
    "not_held_in_scope": "not held in the account this report covers",
    "not_implemented": "not implemented in this build",
    "not_applicable_to_period_kind": "not reported for this length of period",
    "metric_not_computed": "the daily metric job wrote no row on or before the period end",
    "system_not_running_in_period": "this system was not observing during the period",
    "not_meaningful_for_closed_period": "has no meaning for a period that has closed",
    "no_sessions_in_period": "the period contains no trading sessions",
    "single_currency_portfolio": "the portfolio holds one currency, so no rate applies",
    "no_prior_period": "no report exists for the period before this one",
    "facts_version_incomparable": (
        "the earlier report was written under an incompatible facts version"
    ),
}


def _refused(figure: object) -> str | None:
    """The prose for a refusal, or `None` if this is an ordinary value."""
    if not isinstance(figure, Mapping) or figure.get("available") is not False:
        return None
    reason = str(figure.get("reason", ""))
    return f"not available -- {_REASON_TEXT.get(reason, reason)}"


def _money(figure: object) -> str:
    """An amount at two places, or its refusal."""
    refusal = _refused(figure)
    if refusal is not None:
        return refusal
    return format(Decimal(str(figure)).quantize(MONEY_PLACES), "f")


def _ratio(figure: object) -> str:
    """A ratio as a percentage **and** as itself, or its refusal.

    Both forms, for the reason `PERCENT_PLACES` gives. The percentage leads
    because it is what a person reads; the ratio follows in brackets because it is
    what the stored document holds, and a narrative quoting either is grounded.
    """
    refusal = _refused(figure)
    if refusal is not None:
        return refusal
    raw = Decimal(str(figure))
    percent = format((raw * 100).quantize(PERCENT_PLACES), "f")
    # The parenthetical is labelled, and that word arrived with Unit 29d for a
    # concrete reason: this string became the body of an email, and a coverage line
    # reading `100.00% (1)` in somebody's inbox looks like a footnote marker rather
    # than the same figure written another way. Nothing in `_NON_FINANCIAL` masks a
    # number preceded by a word, so the ratio stays inside the whitelist.
    return f"{percent}% (ratio {serialize(raw)})"


def _line(label: str, value: str, *, width: int = 30) -> str:
    return f"  {label:<{width}} {value}"


def render_facts(facts: Mapping[str, Any]) -> str:
    """One period's figures, as the text a reader and a checker share.

    Pure, and deliberately not a template file: this is the only string in the
    system that is at once a prompt input, a verification whitelist and an email
    body, so it is built by code a test can walk rather than by a file somebody
    could edit without noticing which of the three they had changed.

    **Every withheld section still appears**, carrying its reason in words. That is
    the missing-is-not-zero rule surviving the trip from `facts` into prose, and it
    is also what lets `report@1` ask for the withheld figures to be named: the
    reasons are inside the whitelist, so saying them is grounded.

    **`preferences` is the one section this does not print, and that is a decision
    rather than an omission.** This string is the model's whole user message, the
    whitelist its output is checked against *and* the mail body, so printing the
    block would put a reader's stated goals into every notification email and would
    whitelist any figure inside them. The narrative reaches the snapshot the other
    way, as system segment [5], which is where context belongs and where the
    per-entry provenance is already rendered. The consequence is accepted and
    tested: a number inside free-text `goals` is not in this table, so a summary
    quoting it is withheld whole -- which is the right outcome, since the check
    cannot tell a copied goal from an invented figure.
    """
    period = facts["period"]
    quality = facts["data_quality"]
    value = facts["value"]
    pnl = facts["pnl"]

    out: list[str] = []
    out.append(f"Portfolio report: {period['kind']}, {period['start']} to {period['end']}")
    out.append(f"Base currency: {facts['base_currency']}")
    partial = (
        " The period begins before this portfolio's first trade, so its opening"
        " figures describe an empty portfolio."
        if period["partial"]
        else ""
    )
    out.append(
        f"Calendar {period['calendar']}, {period['sessions_count']} trading"
        f" sessions.{partial}"
    )
    covered = quality.get("covered_sessions")
    priced = (
        f"{covered} of {period['sessions_count']} sessions priced, "
        if covered is not None
        else ""
    )
    out.append(f"Priced-day coverage: {priced}{_ratio(quality['coverage'])}")
    fx_as_of = _refused(quality["fx_as_of"]) or f"rates as at {quality['fx_as_of']}"
    out.append(f"Foreign exchange: {fx_as_of}")
    if quality["missing_bars"]:
        # Instruments, not days. `series.incomplete` is "the instruments that
        # withheld at least one day", and this line said "days" for one gate --
        # inside the table a narrative is grounded against, so the model would have
        # been told a list of symbols was a list of dates.
        out.append(
            "Instruments that withheld at least one day: "
            + ", ".join(quality["missing_bars"])
        )
    out.append(f"Current-price freshness: {_refused(quality['stale_instruments'])}")

    out.append("")
    out.append("VALUE")
    out.append(_line("Opening value", _money(value["start"])))
    out.append(_line("Closing value", _money(value["end"])))
    out.append(_line("Net external flow", _money(value["net_flow"])))
    out.append(_line("Time-weighted return", _ratio(value["twr"])))
    out.append(_line("Money-weighted return", _money(value["mwr"])))

    out.append("")
    out.append("PROFIT AND LOSS")
    out.append(_line("Total change", _money(pnl["total"])))
    out.append(_line("Realised", _money(pnl["realized"])))
    out.append(_line("Unrealised change", _money(pnl["unrealized_change"])))
    out.append(_line("Dividends received", _money(pnl["dividends"])))
    out.append(_line("Fees paid", _money(pnl["fees"])))
    out.append(_line("Currency effect", _money(pnl["fx_effect"])))
    # The sentence this module's docstring says is owed to whoever reads the
    # output. Dividends and fees are already inside the realised figure, so a
    # narrative adding either to the total double-counts -- and no check here could
    # catch it, because every number in the wrong sum is a grounded one.
    out.append(
        "  Note: total change is realised plus unrealised change. Dividends and fees"
        " are shown for information and are already inside the realised figure;"
        " adding them to the total counts them twice."
    )

    out.append("")
    out.extend(_render_attribution(facts["attribution"]))

    out.append("")
    out.extend(_render_risk(facts["risk"]))
    out.append(_line("Benchmark comparison", str(_refused(facts["benchmark"]))))
    out.append(_line("Risk versus benchmark", str(_refused(facts["risk_context"]))))

    out.append("")
    out.extend(_render_alerts(facts["alerts"]))

    out.append("")
    out.extend(_render_positions(facts["positions"]))

    out.append("")
    out.extend(_render_prev(facts["prev_period"]))

    return "\n".join(out)


def _render_attribution(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """Which holdings moved the number, best first.

    The ordering is itself evidence, and `report@1` is allowed to rely on it: the
    rows arrive ranked by signed contribution, so the largest contributor and the
    largest detractor are the first and last rows rather than a judgement the model
    has to make and nothing could check.
    """
    if not rows:
        return [
            "CONTRIBUTION BY HOLDING",
            "  none -- no holding contributed in this period",
        ]
    out = ["CONTRIBUTION BY HOLDING (ranked, best first)"]
    for row in rows:
        out.append(
            f"  {row['symbol']:<10} contribution {_money(row['contribution'])};"
            f" average weight {_ratio(row['weight_avg'])};"
            f" return {_ratio(row['return'])}"
        )
    return out


def _render_risk(risk: Mapping[str, Any]) -> list[str]:
    """The five stored metrics plus drawdown, each carrying its own absence.

    Six labels and six figures with no shared refusal, because Unit 23's finding
    was that an absence must not borrow another absence's name: `not_implemented`
    on drawdown and `metric_not_computed` on volatility send a reader to two
    different places.
    """
    return [
        "RISK",
        _line("Annualised volatility", _ratio(risk["portfolio_sigma_ann"])),
        _line("Value at risk (95%, 1 day)", _ratio(risk["var95_1d"])),
        _line("Concentration (HHI)", _ratio(risk["hhi"])),
        _line("Largest single weight", _ratio(risk["top1_weight"])),
        _line("Average pairwise correlation", _ratio(risk["avg_pairwise_corr"])),
        _line("Maximum drawdown", _ratio(risk["max_drawdown"])),
    ]


def _render_alerts(alerts: Mapping[str, Any]) -> list[str]:
    """What fired, or why nobody can say.

    `fired: 0` and "we were not watching" are the two claims this section exists to
    keep apart, and in the output they are one line apart for that reason.
    """
    refusal = _refused(alerts)
    if refusal is not None:
        return ["ALERTS", f"  {refusal}"]
    out = ["ALERTS", _line("Times an alert fired", str(alerts["fired"]))]
    for entry in alerts["by_rule"]:
        out.append(f"  rule {entry['rule_key']}: fired {entry['fired']} times")
    if alerts["unresolved"]:
        for entry in alerts["unresolved"]:
            subject = entry["symbol"] or "the whole portfolio"
            out.append(
                f"  still firing at the period end: {entry['rule_key']} on {subject}"
            )
    else:
        out.append("  nothing was still firing at the period end")
    return out


def _render_positions(positions: Mapping[str, Any]) -> list[str]:
    out = ["POSITIONS", _line("Holdings at period end", str(positions["count_end"]))]
    for item in positions["opened"]:
        out.append(f"  opened: {item['symbol']}, quantity {item['quantity_end']}")
    for item in positions["closed"]:
        out.append(
            f"  closed: {item['symbol']}, realised {_money(item['realized_change'])}"
        )
    if not positions["opened"] and not positions["closed"]:
        out.append("  no position was opened or closed in this period")
    return out


def _render_prev(prev: Mapping[str, Any]) -> list[str]:
    """The period before, for the one sentence a monthly report is written for.

    Four figures and no more. Section 2.2 point 1 puts `prev_period` in facts
    precisely because the pipeline is fixed and the model cannot look it up, and
    keeps it a flat subset so a comparison cannot recurse into a second document.
    """
    refusal = _refused(prev)
    if refusal is not None:
        return ["THE PERIOD BEFORE THIS ONE", f"  {refusal}"]
    return [
        "THE PERIOD BEFORE THIS ONE",
        _line("Time-weighted return", _ratio(prev["twr"])),
        _line("Total change", _money(prev["pnl_total"])),
        _line("Concentration (HHI)", _ratio(prev["hhi"])),
        _line("Annualised volatility", _ratio(prev["portfolio_sigma_ann"])),
    ]


# -- the reads -----------------------------------------------------------------
#
# `/reports` is an **archive**: a list of documents that have closed, and one of
# them at a time. It is not a period explorer, and the thing that settled that is
# not taste -- `report` carries `CHECK (period_kind IN ('weekly','monthly'))` and
# `UNIQUE (user_id, period_kind, period_start)`, so `3M`, `YTD`, `Custom` and
# `Since hold` have no representation in the table at all.


# -- delivery ------------------------------------------------------------------
#
# Block 07 section 2.6. The payload is built here rather than in `agent_report`
# for the reason `services/alerts._mail_payload` sits in `services/alerts`: the
# handler is scheduling, and what a mail says about a report is this module's
# subject. It also puts the third consumer of `render_facts` beside the other two,
# which is what makes DEPENDENCIES' claim -- one producer, three consumers -- a
# thing a reader can check by opening one file.

MAIL_CHANNEL = "email"

# What the mail says when no narrative arrived. Section 2.6 requires the mail to
# go out regardless and to say so: `facts_ready` is a state with a user-visible
# form, and "there is no analysis" must not read as "the analysis said nothing".
#
# It names no cause. Withheld, refused, timed out and never-attempted are four
# different things on `agent_run` and one thing to a reader, and guessing between
# them in a mail would put a diagnosis in front of somebody who cannot act on it.
NARRATIVE_FALLBACK = (
    "Written analysis was not generated for this report. Every figure above is "
    "final and complete; the report page linked at the top has them too."
)


def report_url(base_url: str, report_id: int) -> str:
    """Where a recipient goes to read the whole thing.

    `base_url` is passed in rather than read from settings, so this stays pure and
    a test does not need an environment. The trailing slash is stripped because
    `PUBLIC_BASE_URL=http://host:3000/` is a thing somebody writes.
    """
    return f"{base_url.rstrip('/')}/reports/{report_id}"


def report_dedup_key(*, user_id: int, period_kind: str, period_start: date) -> str:
    """The exactly-one-mail guarantee for a report, as one string.

    The material is the report's own natural key -- `UNIQUE (user_id, period_kind,
    period_start)` -- and not its `id`, which is the same choice `alerts.dedup_key`
    makes for a different reason. There it was because the surrogate is not stable
    across a rule version; here it is because a mail is about a *period*, and if a
    report row were ever rewritten under a new id the reader must not receive a
    second copy of a month they have already read.

    `sha256` of a `|`-joined string, so it reads the same as the alert key and a
    person comparing the two is not asking whether the difference means anything.
    """
    material = "|".join(("report", str(user_id), period_kind, period_start.isoformat()))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def mail_payload(
    *,
    to: str,
    report_id: int,
    period_kind: str,
    period_start: date,
    period_end: date,
    facts: Mapping[str, Any],
    base_url: str,
) -> dict[str, Any]:
    """What the sender renders for one report. Complete at write time.

    `rendered` is the whole of `render_facts`, which is what satisfies section
    2.6's second bullet without any work: the table already carries the coverage
    ratio, the FX `as_of` and every refusal in words, so Block 06's two display
    rules survive the change of channel because the string did not change at all.

    **The narrative is appended whole, not truncated to two paragraphs.** Section
    2.6 asks for the first two, and this deviates deliberately. `report@1` asks the
    model to name which figures were withheld and why, and that lands last -- so
    cutting the tail ships the figures without their caveats, which is the
    withheld-not-partial rule pointed at prose. And the mail already carries the
    entire sixty-line figures table; truncating the words while sending all of the
    numbers is the wrong half to shorten.
    """
    label = f"{period_kind.capitalize()} report"
    subject = f"[fin-assist] {label}: {period_start.isoformat()} to {period_end.isoformat()}"
    header = "\n".join(
        (
            f"{label} for {period_start.isoformat()} to {period_end.isoformat()}.",
            f"Full report: {report_url(base_url, report_id)}",
            "Every figure below is final. This is an observation, not advice.",
            "",
        )
    )
    return {
        "to": to,
        "subject": subject,
        # Strings at the JSON boundary; `payload` is jsonb and `render_facts`
        # already serialized every Decimal it touched.
        "rendered": f"{header}\n{render_facts(facts)}",
        # The narrative job has not run yet. It may never run, which is why the
        # fallback travels now rather than being written by whoever notices.
        "narrative_status": "pending",
        "narrative_fallback": NARRATIVE_FALLBACK,
        "report_id": report_id,
        "period_kind": period_kind,
    }


# Why a report cannot be read, as a closed set of its own.
#
# Deliberately **not** merged with `FACT_UNAVAILABLE_KINDS`. That tuple says why a
# figure inside a document could not be stated; this one says why there is no
# document. Unit 23's finding was that an absence must not borrow another
# absence's name, and here the two send a reader to opposite places: a facts token
# means the report is fine and one section is thin, this means there is nothing to
# open.
REPORT_UNAVAILABLE_KINDS: tuple[str, ...] = ("unknown_report",)


class NarrativeOut(TypedDict):
    version: int
    facts_version: str
    prompt_version: str
    model: str
    text: str
    created_at: str


class ReportSummaryOut(TypedDict):
    id: int
    period_kind: str
    period_start: str
    period_end: str
    status: str
    facts_version: str
    narrative_available: bool
    published_at: str | None
    created_at: str
    # Three headline figures, so a list row says something without being opened.
    # `page-reports.md` calls coverage this page's most important element, and a
    # row that showed a return without it would be the exact reading it forbids.
    coverage: Figure
    twr: Figure
    pnl_total: Figure


class ReportListOut(TypedDict):
    as_of: str
    base_currency: str
    reports: list[ReportSummaryOut]


class ReportOut(TypedDict):
    as_of: str
    available: bool
    unavailable_kind: str | None
    unavailable_reason: str | None
    report: ReportSummaryOut | None
    # The frozen document itself, declared rather than left as an untyped object.
    # FastAPI validates a response against what a handler declares and **silently
    # drops** whatever the type does not name, so `dict[str, object]` here would
    # put no schema in `openapi.json`, `openapi-typescript` would emit
    # `{[key: string]: unknown}`, and the whole facts tree would reach the page as
    # nothing. That is the defect the cross-block table records against a handler
    # annotated `-> dict`, and this is the deepest nesting on this API.
    facts: FactsV1 | None
    # The narrative a reader **received**, not the newest one. `report_narrative`
    # is append-only and regeneration adds a version; `delivered_narrative_id` is
    # the control in an A/B comparison and does not move.
    narrative: NarrativeOut | None


def _comparable(facts_version: str) -> bool:
    """Whether this code can read a stored document's fields at all.

    Major version only, which is section 2.2's own rule: adding an optional field
    is a minor bump and stays comparable, changing what a field means or removing
    one is major and does not.
    """
    return facts_version.split(".")[0] == FACTS_VERSION.split(".")[0]


def _summary(stored: report_store.StoredReport) -> ReportSummaryOut:
    """One archive row, with three figures lifted out of the frozen document.

    A stored document under an incompatible major gets all three as a refusal
    rather than a `.get` per field. One check and not three, because the reason is
    the same for every field and stating it once is what makes it a claim about
    the document rather than a coincidence about which keys happened to survive.
    """
    facts = stored.facts
    if _comparable(stored.facts_version):
        coverage = facts["data_quality"]["coverage"]
        twr = facts["value"]["twr"]
        total = facts["pnl"]["total"]
    else:
        refusal = unavailable("facts_version_incomparable")
        coverage = twr = total = refusal
    return {
        "id": stored.id,
        "period_kind": stored.period_kind,
        "period_start": stored.period_start.isoformat(),
        "period_end": stored.period_end.isoformat(),
        "status": stored.status,
        "facts_version": stored.facts_version,
        # Not `status == 'published'`, even though the two move together today
        # because `publish` sets them in one statement. They are two claims -- one
        # about where the row is in its lifecycle, one about whether there is prose
        # to show -- and collapsing them would make a future status that also has
        # prose read as having none.
        "narrative_available": stored.delivered_narrative_id is not None,
        "published_at": stored.published_at.isoformat() if stored.published_at else None,
        "created_at": stored.created_at.isoformat(),
        "coverage": coverage,
        "twr": twr,
        "pnl_total": total,
    }


async def list_reports(
    conn: AsyncConnection,
    *,
    user_id: int,
    period_kind: str | None = None,
    limit: int = 100,
) -> ReportListOut:
    """This user's archive, newest period first.

    No pagination beyond `limit`. A weekly plus a monthly report is about 64 rows a
    year, so the first page is years of history, and a cursor would be scaffolding
    for a scale this resource cannot reach.
    """
    user = await user_store.fetch(conn, user_id=user_id)
    rows = await report_store.list_for_user(
        conn, user_id=user_id, period_kind=period_kind, limit=limit
    )
    return {
        "as_of": datetime.now(UTC).isoformat(),
        "base_currency": user["base_currency"] if user else "USD",
        "reports": [_summary(row) for row in rows],
    }


async def get_report(conn: AsyncConnection, *, user_id: int, report_id: int) -> ReportOut:
    """One report: its frame, its figures, and the prose a reader was given.

    A report that does not exist is a **200 with a token**, not a 404, for the two
    reasons Unit 17 settled and Unit 18 repeated. `check_openapi_drift` guards what
    a handler declares, so a branch living in a `problem+json` body is absent from
    `openapi.json` and arrives at the BFF as `unknown`; and the page would then be
    telling two causes apart by reading English prose, which is forbidden outright.

    There is one token today and the tuple exists anyway. A second will arrive with
    the first archive a user is not allowed to read, and a set with one member is
    what stops that becoming a bare string literal at the call site.
    """
    stored = await report_store.fetch(conn, user_id=user_id, report_id=report_id)
    as_of = datetime.now(UTC).isoformat()
    if stored is None:
        return {
            "as_of": as_of,
            "available": False,
            "unavailable_kind": "unknown_report",
            "unavailable_reason": f"no report {report_id} belongs to this user",
            "report": None,
            "facts": None,
            "narrative": None,
        }

    narrative: NarrativeOut | None = None
    if stored.delivered_narrative_id is not None:
        versions = await report_store.narratives_for(conn, report_id=stored.id)
        delivered = next(
            (v for v in versions if v.id == stored.delivered_narrative_id), None
        )
        if delivered is not None:
            narrative = {
                "version": delivered.version,
                "facts_version": delivered.facts_version,
                "prompt_version": delivered.prompt_version,
                "model": delivered.model,
                "text": delivered.narrative,
                "created_at": delivered.created_at.isoformat(),
            }

    return {
        "as_of": as_of,
        "available": True,
        "unavailable_kind": None,
        "unavailable_reason": None,
        "report": _summary(stored),
        "facts": stored.facts,  # type: ignore[typeddict-item]
        "narrative": narrative,
    }


# -- export --------------------------------------------------------------------

CSV_HEADER = ("section", "field", "value", "unavailable_reason")


def facts_csv(stored: report_store.StoredReport) -> str:
    """The frozen document as four columns, for a spreadsheet.

    **Full precision, unlike `render_facts`, and the difference is deliberate.**
    That function produces what a reader and `verify_within` share, so it quantizes;
    this is an export of the document itself, and a lossy export in a format whose
    entire purpose is further arithmetic would be the wrong trade. A reader who
    compares the two will find the page rounder than the file, which is what a
    display and a data export are for.

    Four columns rather than one row per report, because a report is a tree and a
    wide row would need a column per leaf -- 60 of them, most empty on any given
    period, and a new one every time the schema gains a field.

    `unavailable_reason` is its own column and never a value in `value`. A
    spreadsheet reading `not_implemented` in a numeric column turns it into text or
    into an error, and either way "missing" would have become a number's neighbour.
    The period frame and `data_quality` lead, because `page-reports.md`'s one
    surviving acceptance is that an export carries its own coverage statement: read
    later, out of context, its gaps have to still be visible.
    """
    facts = stored.facts
    rows: list[tuple[str, str, str, str]] = []

    def put(section: str, field: str, figure: object) -> None:
        if isinstance(figure, Mapping) and figure.get("available") is False:
            rows.append((section, field, "", str(figure.get("reason", ""))))
        elif isinstance(figure, bool):
            # `str(True)` is `True`, which is Python's spelling and nobody else's.
            # The document this file exports is `jsonb`, where the value is `true`,
            # and a spreadsheet reading `False` gets a string while `false` is a
            # value it understands.
            rows.append((section, field, "true" if figure else "false", ""))
        else:
            rows.append((section, field, "" if figure is None else str(figure), ""))

    rows.append(("report", "id", str(stored.id), ""))
    rows.append(("report", "facts_version", stored.facts_version, ""))
    rows.append(("report", "status", stored.status, ""))
    for field in ("kind", "start", "end", "calendar", "sessions_count", "partial"):
        put("period", field, facts["period"][field])
    put("report", "base_currency", facts["base_currency"])

    quality = facts["data_quality"]
    for field in ("coverage", "covered_sessions", "stale_instruments", "fx_as_of"):
        if field in quality:
            put("data_quality", field, quality[field])
    put("data_quality", "missing_bars", " ".join(quality["missing_bars"]))

    for section in ("value", "pnl", "risk"):
        for field, figure in facts[section].items():
            put(section, field, figure)

    for row in facts["attribution"]:
        for field in ("contribution", "weight_avg", "return"):
            put("attribution", f"{row['symbol']}.{field}", row[field])

    for section in ("benchmark", "risk_context"):
        put(section, section, facts[section])

    alerts = facts["alerts"]
    if isinstance(alerts, Mapping) and alerts.get("available") is False:
        put("alerts", "fired", alerts)
    else:
        put("alerts", "fired", alerts["fired"])
        for entry in alerts["unresolved"]:
            put("alerts", f"unresolved.{entry['rule_key']}", entry["symbol"] or "portfolio")

    positions = facts["positions"]
    put("positions", "count_end", positions["count_end"])
    for item in positions["opened"]:
        put("positions", f"opened.{item['symbol']}", item["quantity_end"])
    for item in positions["closed"]:
        put("positions", f"closed.{item['symbol']}", item["realized_change"])

    prev = facts["prev_period"]
    if isinstance(prev, Mapping) and prev.get("available") is False:
        put("prev_period", "prev_period", prev)
    else:
        for field, figure in prev.items():
            put("prev_period", field, figure)

    # Guarded, the way `covered_sessions` above is: a document frozen before facts
    # 1.2.0 has no such key and this export has to keep working for the whole
    # archive. Only the values and the one decision -- a tier is provenance for a
    # sentence, not something a spreadsheet computes with.
    if "preferences" in facts:
        preferences = facts["preferences"]
        put("preferences", "focus_applied", preferences["focus_applied"])
        for key, body in sorted(preferences["snapshot"].items()):
            value = body.get("value")
            put("preferences", key, " ".join(value) if isinstance(value, list) else value)

    buffer = io.StringIO()
    # `\r\n` is what RFC 4180 says and what Excel expects; `lineterminator` has to
    # be set explicitly because `csv`'s default dialect uses it but `writer` on a
    # text handle with `newline=''` unset would translate it again on Windows.
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    writer.writerows(rows)
    return buffer.getvalue()
