"""The facts vocabulary, and the sections that can be built without a database.

Almost every assertion here is negative. That is the point: the rule this schema
is built on is that a section which cannot be computed says so, and the way that
rule breaks is not a wrong number -- it is a helpful `0` appearing where a refusal
used to be. So the tests check that `fired` is **absent**, that a withheld return
is **not** zero, and that two absences with different fixes do not share a token.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.domain import performance, risk_model
from app.domain.report_period import period_containing, sessions_count, sessions_in
from app.services import portfolio as portfolio_service
from app.services.report import (
    FACT_UNAVAILABLE_KINDS,
    FACTS_VERSION,
    WEEKLY_ATTRIBUTION_ENDS,
    FactsV1,
    _attribution_length,
    _data_quality,
    _focus_of,
    _period_facts,
    _risk_facts,
    _trim_weekly,
    _value_facts,
    unavailable,
)
from app.store.portfolio_metric import StoredMetric

XNYS = "XNYS"
JULY = period_containing("monthly", date(2026, 7, 15), XNYS)
WEEK = period_containing("weekly", date(2026, 7, 15), XNYS)


def stored(metric: str, value: str | None, reason: str | None = None) -> StoredMetric:
    return StoredMetric(
        metric=metric,
        metric_date=date(2026, 7, 31),
        value=Decimal(value) if value is not None else None,
        unavailable_reason=reason,
        n_obs=250,
        n_holdings=8,
        window_days=365,
        computed_at=None,  # type: ignore[arg-type]
    )


# -- the token set ------------------------------------------------------------


def test_an_unknown_reason_is_a_programming_error():
    """A typo that reached the wire would render as the token itself, which looks
    deliberate -- worse than a blank, and impossible to spot in review."""
    with pytest.raises(ValueError, match="unknown facts reason"):
        unavailable("probably_fine")


def test_a_refusal_always_carries_both_keys():
    assert unavailable("not_implemented") == {"available": False, "reason": "not_implemented"}


def test_the_token_set_is_composed_from_the_domain_tuples_rather_than_restated():
    """The splat, asserted. A token added to either domain tuple must arrive here
    without anybody remembering to copy it, and this is what makes that true."""
    for reason in risk_model.METRIC_UNAVAILABLE_KINDS:
        assert reason in FACT_UNAVAILABLE_KINDS
    for reason in performance.TWR_UNAVAILABLE_KINDS:
        assert reason in FACT_UNAVAILABLE_KINDS


def test_every_series_refusal_this_schema_can_meet_has_a_token():
    """`PnlResult` speaks the page's vocabulary and facts speaks its own.

    The four a report window can actually produce must map, or `_series_refusal`
    silently substitutes a generic reason for a specific one -- which is the
    absence-borrowing-another-absence's-name failure Unit 23 already paid for.
    """
    reachable = {"no_transactions", "window_before_first_trade", "unknown_symbol",
                 "not_held_in_scope"}
    assert reachable <= set(portfolio_service.UNAVAILABLE_KINDS)
    assert reachable <= set(FACT_UNAVAILABLE_KINDS)


def test_no_token_is_a_duplicate():
    """Two tuples spliced together can collide, and a collision would silently
    reduce two distinct absences to one."""
    assert len(FACT_UNAVAILABLE_KINDS) == len(set(FACT_UNAVAILABLE_KINDS))


def test_the_version_is_a_three_part_number_because_the_major_carries_a_rule():
    parts = FACTS_VERSION.split(".")
    assert len(parts) == 3
    assert all(part.isdigit() for part in parts)


def test_the_schema_declares_every_section_section_two_one_names():
    """The key tree, compared against the design document's own literal list.

    `preferences` is the one key section 2.1's listing does not have, because it
    arrived with section 3.5 rather than with the schema. It is asserted here all
    the same: this list is what a reader checks the document against, and a section
    missing from it would read as undeclared rather than as later.
    """
    assert set(FactsV1.__annotations__) == {
        "facts_version",
        "period",
        "base_currency",
        "data_quality",
        "value",
        "pnl",
        "attribution",
        "benchmark",
        "risk",
        "risk_context",
        "alerts",
        "positions",
        "prev_period",
        "preferences",
    }


# -- the period frame ---------------------------------------------------------


JULY_SESSIONS = sessions_count(JULY)


def test_a_period_that_starts_before_any_history_is_partial():
    facts = _period_facts(JULY, date(2026, 7, 10), JULY_SESSIONS)
    assert facts["partial"] is True
    assert facts["start"] == "2026-07-01"
    assert facts["end"] == "2026-07-31"
    assert facts["calendar"] == XNYS


def test_a_ledger_with_nothing_in_it_makes_every_period_partial():
    assert _period_facts(JULY, None, JULY_SESSIONS)["partial"] is True


def test_a_period_wholly_inside_the_history_is_not_partial():
    assert _period_facts(JULY, date(2020, 1, 1), JULY_SESSIONS)["partial"] is False


def test_the_session_count_travels_with_the_period_so_the_boundary_is_auditable():
    facts = _period_facts(JULY, None, JULY_SESSIONS)
    assert facts["sessions_count"] > 0
    # Fewer sessions than days: the whole reason the count is stored separately
    # from the bounds rather than inferred from them.
    assert facts["sessions_count"] < 31


# -- risk, and three absences that are three different things -----------------


def test_a_metric_with_a_value_prints_it():
    risk = _risk_facts({"hhi": stored("hhi", "0.18420000")}, JULY)
    assert risk["hhi"] == "0.1842"


def test_a_metric_that_declined_carries_its_own_reason_and_not_a_generic_one():
    risk = _risk_facts(
        {"avg_pairwise_corr": stored("avg_pairwise_corr", None, "insufficient_history")}, JULY
    )
    assert risk["avg_pairwise_corr"] == {
        "available": False,
        "reason": "insufficient_history",
    }


def test_a_metric_that_was_never_computed_is_not_a_metric_that_declined():
    """Two absences, two fixes: one sends a reader to the job queue and the other
    to wait for data. Collapsing them sends somebody to fix a feed that was never
    the problem -- which `store/portfolio_metric`'s docstring exists to prevent."""
    risk = _risk_facts({}, JULY)
    assert risk["hhi"]["reason"] == "metric_not_computed"
    declined = _risk_facts({"hhi": stored("hhi", None, "insufficient_history")}, JULY)
    assert declined["hhi"]["reason"] == "insufficient_history"
    assert risk["hhi"] != declined["hhi"]


def test_a_missing_metric_is_never_zero():
    risk = _risk_facts({}, JULY)
    for name in ("portfolio_sigma_ann", "hhi", "top1_weight", "avg_pairwise_corr"):
        assert risk[name] != "0"
        assert isinstance(risk[name], dict)


def test_value_at_risk_is_withheld_from_a_weekly_report_by_choice_not_by_failure():
    """"We chose not to" and "we could not" send a reader to different places, so
    they get different tokens even though both render as a withheld figure."""
    weekly = _risk_facts({"var95_1d": stored("var95_1d", "0.0231")}, WEEK)
    monthly = _risk_facts({"var95_1d": stored("var95_1d", "0.0231")}, JULY)
    assert weekly["var95_1d"]["reason"] == "not_applicable_to_period_kind"
    assert monthly["var95_1d"] == "0.0231"


def test_max_drawdown_names_its_own_blocker():
    assert _risk_facts({}, JULY)["max_drawdown"]["reason"] == "not_implemented"


# -- section 3.5: which preference may change what the document states ---------
#
# The gates are the two places section 2.2 point 5 withheld something on a
# judgement about a reader's attention rather than on missing data. A reader who
# has said which one they read these for has answered that judgement -- and a
# reader who has said nothing has not, which is the whole of the tier rule below.


def snapshot(value: object, *, source: str = "form", seen: bool = True) -> dict:
    return {
        "report_focus": {
            "value": value,
            "source": source,
            "status": "active",
            "inference_strength": "stated" if source == "chat" else None,
            "seen_at": "2026-08-01T09:00:00+00:00" if seen else None,
            "evidence_quote": None,
        }
    }


def test_a_focus_the_reader_chose_is_the_one_that_counts():
    assert _focus_of(snapshot("performance")) == "performance"
    assert _focus_of(snapshot("risk", source="chat")) == "risk"


def test_a_default_is_not_a_preference_and_shapes_nothing():
    """`DEFAULTS["report_focus"]` is `"risk"`, so the other reading would make every
    weekly report in the system risk-focused on behalf of somebody who never said
    so -- overturning a decision section 2.2 took on the merits, invisibly."""
    assert _focus_of(snapshot("risk", source="default")) is None
    assert _focus_of(snapshot("risk", source="default", seen=False)) is None


def test_no_preference_at_all_is_not_an_error():
    """The `web-api`-without-a-worker case: a user with no rows still gets a report,
    and it states what a report of that period kind states."""
    assert _focus_of({}) is None
    assert _focus_of({"goals": snapshot("risk")["report_focus"] | {"value": "x"}}) is None


def test_a_focus_outside_the_vocabulary_changes_nothing():
    """A value this build does not recognise reads as no preference rather than as a
    reason to refuse: the reader still wants the report."""
    assert _focus_of(snapshot("everything")) is None


def test_a_risk_reader_gets_the_weekly_value_at_risk_the_period_kind_withheld():
    metrics = {"var95_1d": stored("var95_1d", "0.0231")}
    assert _risk_facts(metrics, WEEK, focus="risk")["var95_1d"] == "0.0231"
    assert _risk_facts(metrics, WEEK, focus="performance")["var95_1d"] == {
        "available": False,
        "reason": "not_applicable_to_period_kind",
    }


def test_a_preference_cannot_conjure_a_row_no_job_wrote():
    """The gate reopens a judgement, not a data absence. `metric_not_computed` and a
    metric's own refusal are untouched by any preference, or a reader would be told
    a figure exists because they asked for it."""
    assert _risk_facts({}, WEEK, focus="risk")["var95_1d"]["reason"] == "metric_not_computed"
    declined = {"var95_1d": stored("var95_1d", None, "insufficient_history")}
    assert (
        _risk_facts(declined, WEEK, focus="risk")["var95_1d"]["reason"] == "insufficient_history"
    )


def test_a_monthly_report_is_the_same_document_whatever_the_reader_prefers():
    """Both gates are weekly-only, because both defaults were about a week's noise.
    A preference that changed a monthly report would be changing something no
    judgement was standing in for."""
    metrics = {"var95_1d": stored("var95_1d", "0.0231")}
    plain = _risk_facts(metrics, JULY)
    for focus in ("risk", "performance", "allocation"):
        assert _risk_facts(metrics, JULY, focus=focus) == plain


def test_allocation_changes_no_field_and_that_is_deliberate():
    """`hhi` and `top1_weight` are stated on every report already. An
    allocation-only field would be a facts field with no producer, which is the
    thing section 2.5 refused to do for five other sections."""
    metrics = {"var95_1d": stored("var95_1d", "0.0231")}
    assert _risk_facts(metrics, WEEK, focus="allocation") == _risk_facts(metrics, WEEK)


def test_a_performance_reader_gets_every_contributor_on_a_weekly_too():
    assert _attribution_length(MOVERS, WEEK, "performance") == MOVERS
    assert _attribution_length(MOVERS, WEEK, None) == _trim_weekly(MOVERS)
    assert _attribution_length(MOVERS, WEEK, "risk") == _trim_weekly(MOVERS)
    assert _attribution_length(MOVERS, JULY, None) == MOVERS


# -- value --------------------------------------------------------------------


class _StubPnl:
    unavailable_kind = "no_transactions"
    incomplete: tuple[str, ...] = ()
    points: tuple[()] = ()
    contributions: tuple[()] = ()


def test_a_series_with_no_points_withholds_both_boundaries_rather_than_printing_zero():
    twr = performance.TwrResult(None, "insufficient_valuations", Decimal(0), 0)
    facts = _value_facts([], [], twr, _StubPnl())  # type: ignore[arg-type]
    assert facts["start"] == {"available": False, "reason": "no_transactions"}
    assert facts["end"] == {"available": False, "reason": "no_transactions"}
    assert facts["twr"]["reason"] == "insufficient_valuations"


def test_a_withheld_return_is_not_a_return_of_zero():
    """The claim `page-reports.md` makes about volatility, applied to the return:
    a figure computed from part of a window is a different number, not a rough one."""
    twr = performance.TwrResult(None, "valuation_withheld", Decimal("1000"), 0)
    facts = _value_facts([], [], twr, _StubPnl())  # type: ignore[arg-type]
    assert facts["twr"] != "0"
    assert facts["twr"]["reason"] == "valuation_withheld"
    # The flows are still known even when the return is not, so `net_flow` stands.
    assert facts["net_flow"] == "0"


def test_the_money_weighted_return_names_the_thing_that_is_missing():
    twr = performance.TwrResult(Decimal("0.021"), None, Decimal(0), 20)
    facts = _value_facts([], [], twr, _StubPnl())  # type: ignore[arg-type]
    assert facts["mwr"] == {"available": False, "reason": "not_implemented"}


# -- the weekly attribution trim ----------------------------------------------


def rows(*pairs: tuple[str, int]) -> list[dict]:
    """Rows in the order `domain/series` produces them: ranked by absolute size."""
    return [{"symbol": symbol, "contribution": str(amount)} for symbol, amount in pairs]


# A week of five clear gains and seven small, steady losses -- the shape the trim
# gets wrong. In magnitude order every loss sorts below every gain, so slicing the
# head and tail of that ranking keeps the five gains and the five *mildest* losses
# and throws away the two worst.
MOVERS = rows(
    ("WINNER1", 900), ("WINNER2", 700), ("WINNER3", 500), ("WINNER4", 300),
    ("WINNER5", 100),
    ("WORST", -90), ("SECOND_WORST", -80),
    ("LOSER3", -70), ("LOSER4", -60), ("LOSER5", -50), ("LOSER6", -40),
    ("MILDEST", -30),
)


def test_a_weekly_report_keeps_the_five_best_and_the_five_worst():
    """Section 2.2 point 5 asks for top five and bottom five, and the list arrives
    ranked by **absolute** contribution -- right for the chart it was built for, and
    wrong for this.
    """
    kept = [row["symbol"] for row in _trim_weekly(MOVERS)]
    assert "WORST" in kept
    assert "SECOND_WORST" in kept
    assert "MILDEST" not in kept
    assert "LOSER6" not in kept
    assert len(kept) == WEEKLY_ATTRIBUTION_ENDS * 2


def test_the_naive_trim_would_have_dropped_the_two_worst_detractors():
    """The defect asserted directly, so a future simplification back to slicing the
    magnitude ranking fails here rather than in a report somebody reads.

    On this week it keeps the five gains and the five mildest losses, and loses the
    only two holdings a reader would have asked about.
    """
    naive = [row["symbol"] for row in MOVERS[:5] + MOVERS[-5:]]
    assert "WORST" not in naive
    assert "SECOND_WORST" not in naive
    assert "MILDEST" in naive
    assert naive != [row["symbol"] for row in _trim_weekly(MOVERS)]


def test_a_short_list_is_not_trimmed_at_all():
    """Ten rows or fewer already is the top five and the bottom five."""
    short = MOVERS[: WEEKLY_ATTRIBUTION_ENDS * 2]
    assert _trim_weekly(short) == short


def test_the_trim_keeps_the_arrival_order_so_one_ranking_rule_governs_the_list():
    """A reader meets the same ordering whichever period kind produced the report."""
    kept = _trim_weekly(MOVERS)
    symbols = {row["symbol"] for row in kept}
    assert [row["symbol"] for row in kept] == [
        row["symbol"] for row in MOVERS if row["symbol"] in symbols
    ]


# -- coverage is a trading-day ratio ------------------------------------------


class _PointsPnl:
    """A `PnlResult` stand-in carrying only the days that could be stated."""

    unavailable_kind = None
    incomplete: tuple[str, ...] = ()
    contributions: tuple[()] = ()

    def __init__(self, days: list[date]) -> None:
        self.points = [type("P", (), {"day": day})() for day in days]


def test_coverage_counts_sessions_and_not_calendar_days():
    """The bug this replaced: a calendar-day ratio cannot fall below one.

    `domain/series` carries a close forward over weekends and across gaps of up to
    seven days, so dividing stated days by calendar days reported `1.0000` for a
    month missing a fortnight of bars. `page-reports.md` calls the coverage header
    this page's most important element and writes it as "N of 21 trading days" -- a
    figure that cannot move is not that.
    """
    sessions = list(sessions_in(JULY))
    assert len(sessions) > 10

    half = sessions[: len(sessions) // 2]
    quality = _data_quality(_PointsPnl(half), sessions, _NoRates())
    assert Decimal(quality["coverage"]) < Decimal("0.6")

    full = _data_quality(_PointsPnl(sessions), sessions, _NoRates())
    assert Decimal(full["coverage"]) == Decimal(1)


def test_coverage_ignores_the_weekend_days_a_carried_close_would_have_filled():
    """A month valued on every calendar day but only half its sessions is still
    half covered. Weekends carry forward and must not be counted as evidence."""
    sessions = list(sessions_in(JULY))
    weekends = [
        day
        for day in (JULY.start + timedelta(days=n) for n in range(31))
        if day not in set(sessions)
    ]
    quality = _data_quality(_PointsPnl(weekends), sessions, _NoRates())
    assert Decimal(quality["coverage"]) == Decimal(0)
    # Zero coverage is a measurement here -- every session really was unstatable --
    # so it is a number and not a refusal.
    assert isinstance(quality["coverage"], str)


def test_a_period_the_market_never_opened_in_has_no_coverage_rather_than_zero():
    """Nothing to be a fraction of. Zero would claim every session was missed."""
    quality = _data_quality(_PointsPnl([]), [], _NoRates())
    assert quality["coverage"] == {"available": False, "reason": "no_sessions_in_period"}


class _NoRates:
    rates: dict = {}
