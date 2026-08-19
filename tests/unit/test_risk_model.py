"""`domain/risk_model` -- the estimators, and every refusal each of them can make.

Two things this file is deliberately built around, both of them lessons this project has
paid for repeatedly.

**Every assertion has its boring half.** A test that only checks the refusal passes when
the function refuses *everything*, which is how a guard gets disabled without a red run.
So `MIN_VOL_OBS` is checked one below and one at the boundary, `weights_withheld` is
checked beside the metric that must survive it, and the closed sets are asserted to be
produced in full rather than merely to contain the member under test.

**No `float()` anywhere, and not only because the gate says so.** `check_no_float_money`
allowlists `app/domain/risk_model.py` and nothing else, this file included. Widening that
allowlist for a test file would weaken a gate ARCHITECTURE names by path -- and the
rewrite is a better test regardless: `Decimal.ln`, `Decimal.exp` and `Decimal.sqrt` are a
different code path from the `math` functions under test, so an expectation written with
them checks the arithmetic instead of restating it. Where the implementation's exact float
rounding is not the point, the assertion is a Decimal tolerance on the relationship the
fields are documented to have.

**The ordering tests have to be able to fail.** Unit 18 shipped an ordering test that
passed with the order reversed, because the case it used reached the same branch either
way. `garch_unavailable`'s precedence is only discriminated by a series that is *both*
too short and unimplemented, so that is the case used, and the comment says so.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from app.domain import risk_model as rm

# A day sequence long enough for every window floor in the module.
DAYS = [date(2025, 1, 1) + timedelta(days=i) for i in range(400)]


def series(values: list[Decimal], start: int = 0) -> list[tuple[date, Decimal]]:
    return list(zip(DAYS[start : start + len(values)], values, strict=True))


def wobble(n: int, scale: str = "0.01", *, seed: int = 0) -> list[Decimal]:
    """A deterministic alternating series with drift, so it varies without needing random."""
    step = Decimal(scale)
    return [step * Decimal((-1) ** (i + seed)) * (1 + Decimal(i % 7) / 10) for i in range(n)]


# --------------------------------------------------------------------------- log_returns


def test_n_closes_give_n_minus_one_returns() -> None:
    assert len(rm.log_returns([Decimal(x) for x in (100, 101, 102, 103)])) == 3
    assert rm.log_returns([Decimal(100)]) == []
    assert rm.log_returns([]) == []


def test_a_log_return_is_the_log_of_the_ratio() -> None:
    (got,) = rm.log_returns([Decimal(100), Decimal(110)])
    assert got == Decimal("1.1").ln().quantize(Decimal("1e-8"))


def test_log_returns_telescope_to_the_whole_window() -> None:
    """The property that makes log returns the right choice; asserted, not assumed."""
    closes = [Decimal(100) + Decimal(i) * Decimal("1.37") for i in range(50)]
    total = sum(rm.log_returns(closes))
    # `Decimal.ln` rather than `math.log`: a different code path from the one under test,
    # so this checks the arithmetic instead of restating it.
    whole = (closes[-1] / closes[0]).ln()
    assert abs(total - whole) < Decimal("1e-7")


@pytest.mark.parametrize("closes", [[Decimal(0), Decimal(10)], [Decimal(10), Decimal(0)],
                                    [Decimal(10), Decimal(-1)]])
def test_a_non_positive_close_is_refused_rather_than_skipped(closes: list[Decimal]) -> None:
    """Both positions, because skipping either splices two non-adjacent days into one move."""
    with pytest.raises(ValueError, match="positive"):
        rm.log_returns(closes)


# ---------------------------------------------------------------------------- ewma_sigma


def test_the_history_floor_is_checked_on_both_sides() -> None:
    """The boring half is the one that breaks: a floor set too high refuses everything."""
    assert rm.ewma_sigma(wobble(rm.MIN_VOL_OBS - 1)) is None
    assert rm.ewma_sigma(wobble(rm.MIN_VOL_OBS)) is not None


def test_a_constant_magnitude_series_has_that_magnitude_as_its_sigma() -> None:
    """Exact, because every squared return is equal so the recursion is a fixed point."""
    returns = [Decimal("0.01") * Decimal((-1) ** i) for i in range(60)]
    assert rm.ewma_sigma(returns) == Decimal("0.01000000")


def test_a_flat_series_has_no_sigma_rather_than_a_sigma_of_zero() -> None:
    """Section 6: a cannot-be-computed never shares a representation with zero."""
    assert rm.ewma_sigma([Decimal(0)] * 100) is None


def test_a_higher_lambda_weights_the_distant_past_more() -> None:
    """A calm series after a violent one: more memory must mean a higher estimate."""
    returns = [Decimal("0.08")] * 30 + [Decimal("0.001")] * 30
    patient = rm.ewma_sigma(returns, lam=0.99)
    forgetful = rm.ewma_sigma(returns, lam=0.80)
    assert patient is not None and forgetful is not None
    assert patient > forgetful


def test_annualise_scales_by_the_square_root_of_time() -> None:
    assert rm.annualise(Decimal("0.01")) == (Decimal("0.01") * Decimal(252).sqrt()).quantize(
        Decimal("1e-8")
    )


# --------------------------------------------------------------------------- estimate_vol


def test_a_healthy_series_reports_a_sigma_and_no_sigma_refusal() -> None:
    got = rm.estimate_vol(1, wobble(300))
    assert got.sigma_daily is not None
    assert got.sigma_unavailable is None
    assert got.estimator == rm.EWMA
    assert got.estimator in rm.ESTIMATORS
    assert got.n_obs == 300
    assert got.converged is True
    # Nothing fell back, so the column that would say what did stays empty. This is the
    # assertion that stops `fallback_from` being pressed into saying GARCH is absent.
    assert got.fallback_from is None
    assert got.model_version == rm.MODEL_VERSION


def test_garch_is_reported_unimplemented_even_when_the_series_is_also_too_short() -> None:
    """The only case that discriminates the precedence.

    A 300-point series is over `GARCH_MIN_OBS` and so reaches `not_implemented` under
    either ordering -- which is exactly the shape of the Unit 18 test that passed
    reversed. 40 points is both too short *and* unimplemented, so swapping the order
    changes this answer and only this answer.
    """
    short = rm.estimate_vol(1, wobble(40))
    assert short.n_obs < rm.GARCH_MIN_OBS
    assert short.garch_unavailable == "not_implemented"
    assert rm.estimate_vol(1, wobble(300)).garch_unavailable == "not_implemented"


def test_every_garch_reason_is_in_the_closed_set() -> None:
    for n in (0, rm.MIN_VOL_OBS, rm.GARCH_MIN_OBS, rm.GARCH_MIN_OBS + 1):
        assert rm.estimate_vol(1, wobble(n)).garch_unavailable in rm.GARCH_UNAVAILABLE_KINDS


def test_the_two_sigma_refusals_are_told_apart() -> None:
    """Different causes, different fixes: wait for data, or go and look at the feed."""
    thin = rm.estimate_vol(1, wobble(rm.MIN_VOL_OBS - 1))
    flat = rm.estimate_vol(1, [Decimal(0)] * 100)
    assert thin.sigma_unavailable == "insufficient_history"
    assert flat.sigma_unavailable == "no_variation"
    assert thin.sigma_unavailable != flat.sigma_unavailable
    for got in (thin, flat):
        assert got.sigma_daily is None
        assert got.sigma_annual is None
        assert got.converged is False
        assert got.sigma_unavailable in rm.SIGMA_UNAVAILABLE_KINDS


def test_a_vol_estimate_cannot_carry_a_sigma_and_a_reason_at_once() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        rm.VolEstimate(
            instrument_id=1,
            estimator=rm.EWMA,
            sigma_daily=Decimal("0.01"),
            sigma_annual=None,
            sigma_unavailable="no_variation",
            n_obs=100,
            converged=True,
            fallback_from=None,
            garch_unavailable="not_implemented",
        )


# -------------------------------------------------------------------------- percentile_of


def test_a_percentile_mid_ranks_ties_so_the_minimum_is_not_zero() -> None:
    sample = [Decimal(x) for x in (1, 2, 3, 4)]
    # The smallest member reads as half a rank, not as "nothing was ever this low".
    assert rm.percentile_of(Decimal(1), sample) == Decimal("0.12500000")
    assert rm.percentile_of(Decimal(4), sample) == Decimal("0.87500000")
    assert rm.percentile_of(Decimal(2), sample) == Decimal("0.37500000")


def test_a_percentile_over_nothing_is_absent_rather_than_zero() -> None:
    assert rm.percentile_of(Decimal(1), []) is None


# -------------------------------------------------------------------------------- anomaly


def test_the_reported_z_is_the_reported_return_over_the_reported_sigma() -> None:
    """`price_age_seconds`' rule: the figures shown must be the ones the maths used.

    A reader dividing the two fields by hand has to land on the third, or the row is three
    descriptions of one day that do not reconcile.
    """
    returns = wobble(300)
    vol = rm.estimate_vol(1, returns)
    got = rm.anomaly(1, returns, vol.sigma_daily)
    assert got.log_return is not None and got.sigma_daily is not None
    # A tolerance rather than an exact match, and deliberately: reproducing the
    # implementation's own float division would assert it against a copy of itself. What
    # matters is that the three reported figures reconcile to the last reported digit.
    assert got.z_score is not None
    assert abs(got.z_score - got.log_return / got.sigma_daily) <= Decimal("1e-8")


def test_the_reported_return_is_rounded_before_the_z_is_taken_from_it() -> None:
    """Found by mutation: the test above cannot see this, because `wobble` is 3dp already.

    Dropping the quantize left `z_score` divided by a seventeen-digit return while
    `log_return` reported the rounded one, and every existing test agreed with both. Only
    an input finer than `RATIO_PLACES` discriminates.
    """
    fine = Decimal("-0.0123456789012345")
    got = rm.anomaly(1, [*wobble(60), fine], Decimal("0.01"))
    assert got.log_return == Decimal("-0.01234568")
    assert got.log_return != fine
    assert got.z_score is not None
    assert abs(got.z_score - got.log_return / Decimal("0.01")) <= Decimal("1e-8")


def test_both_return_forms_are_carried_and_they_differ() -> None:
    returns = [*wobble(60), Decimal("-0.05")]
    got = rm.anomaly(1, returns, Decimal("0.01"))
    assert got.log_return == Decimal("-0.05000000")
    assert got.simple_return == (Decimal("-0.05").exp() - 1).quantize(Decimal("1e-8"))
    # The whole reason both exist: a log return of -0.05 is a 4.88% fall, not a 5% one.
    assert got.simple_return != got.log_return


def test_a_worst_ever_day_lands_at_the_bottom_of_its_own_history() -> None:
    returns = [*wobble(200), Decimal("-0.40")]
    got = rm.anomaly(1, returns, Decimal("0.01"))
    assert got.percentile is not None
    assert got.percentile < Decimal("0.01")
    assert got.z_score is not None and got.z_score < 0


def test_no_sigma_withholds_the_z_but_keeps_the_return_and_the_percentile() -> None:
    """Three fields, three independent availabilities -- one absence must not take the rest."""
    returns = wobble(40)
    got = rm.anomaly(1, returns, None)
    assert got.z_score is None
    assert got.log_return is not None
    assert got.percentile is not None
    assert got.n_obs == 40


def test_a_zero_sigma_cannot_produce_an_infinite_z() -> None:
    got = rm.anomaly(1, wobble(40), Decimal(0))
    assert got.z_score is None


def test_an_empty_series_reports_nothing_and_says_the_count_was_zero() -> None:
    got = rm.anomaly(1, [], Decimal("0.01"))
    assert (got.log_return, got.simple_return, got.z_score, got.percentile) == (
        None,
        None,
        None,
        None,
    )
    assert got.n_obs == 0
    # The sigma is passed through rather than blanked: it was computable, the day was not.
    assert got.sigma_daily == Decimal("0.01")


# -------------------------------------------------------------------------- common_window


def test_the_window_is_an_intersection_and_not_a_union() -> None:
    a = series(wobble(100))
    b = series(wobble(100, seed=1), start=40)
    assert len(rm.common_window({1: a, 2: b})) == 60


def test_one_instrument_with_no_returns_empties_the_window() -> None:
    """It cannot be quietly dropped from a figure it is part of."""
    assert rm.common_window({1: series(wobble(100)), 2: []}) == []


def test_disjoint_histories_share_no_window() -> None:
    a = series(wobble(50))
    b = series(wobble(50, seed=1), start=200)
    assert rm.common_window({1: a, 2: b}) == []


def test_an_empty_portfolio_has_an_empty_window() -> None:
    assert rm.common_window({}) == []


# ------------------------------------------------------------------------- portfolio_risk


def two_holdings(n: int = 300) -> dict[int, list[tuple[date, Decimal]]]:
    a = wobble(n)
    b = [Decimal("0.004") * Decimal((-1) ** (i // 2)) + a[i] / 2 for i in range(n)]
    return {1: series(a), 2: series(b)}


EVEN = {1: Decimal("0.6"), 2: Decimal("0.4")}


def test_the_metric_set_is_produced_in_full_and_without_repeats() -> None:
    """The closed-set assertion: a member with no producer is a null nobody explains."""
    got = rm.portfolio_risk(two_holdings(), EVEN, window_days=300)
    names = [m.metric for m in got.metrics]
    assert sorted(names) == sorted(rm.PORTFOLIO_METRICS)
    assert len(names) == len(set(names))


def test_every_metric_states_a_value_or_names_a_reason_and_never_both() -> None:
    for weights in (EVEN, None):
        for m in rm.portfolio_risk(two_holdings(), weights).metrics:
            assert (m.value is None) != (m.unavailable_kind is None)
            if m.unavailable_kind is not None:
                assert m.unavailable_kind in rm.METRIC_UNAVAILABLE_KINDS


def test_withheld_weights_take_the_five_weighted_metrics_and_leave_correlation_alone() -> None:
    """Unit 16's asymmetry, arriving here.

    The boring half is the load-bearing one: correlation needs no market value, so it must
    survive a withheld total. A predicate that refused everything would pass the first
    assertion on its own.
    """
    by_name = {m.metric: m for m in rm.portfolio_risk(two_holdings(), None).metrics}
    for name in ("hhi", "top1_weight", "portfolio_sigma_ann", "var95_1d", "es95_1d"):
        assert by_name[name].unavailable_kind == "weights_withheld", name
        assert by_name[name].value is None, name
    assert by_name["avg_pairwise_corr"].value is not None
    assert by_name["avg_pairwise_corr"].unavailable_kind is None


def test_a_single_holding_has_no_pair_but_still_has_a_concentration() -> None:
    """Two different absences: a pairwise statistic does not apply, a share of one does."""
    one = rm.portfolio_risk({1: series(wobble(300))}, {1: Decimal(1)})
    got = {m.metric: m for m in one.metrics}
    assert got["avg_pairwise_corr"].unavailable_kind == "not_enough_holdings"
    assert got["hhi"].value == Decimal("1.00000000")
    assert got["top1_weight"].value == Decimal("1.00000000")


def test_a_short_window_refuses_the_matrix_metrics_and_names_the_count() -> None:
    """A refusal without its count tells a reader nothing about how long to wait."""
    short = {k: v[: rm.MIN_CORR_OBS - 1] for k, v in two_holdings().items()}
    got = {m.metric: m for m in rm.portfolio_risk(short, EVEN).metrics}
    for name in ("avg_pairwise_corr", "portfolio_sigma_ann", "var95_1d", "es95_1d"):
        assert got[name].unavailable_kind == "insufficient_history", name
        assert got[name].n_obs == rm.MIN_CORR_OBS - 1, name
    # And the boring half: one more observation and the same call answers.
    exact = {k: v[: rm.MIN_CORR_OBS] for k, v in two_holdings().items()}
    assert {m.metric: m for m in rm.portfolio_risk(exact, EVEN).metrics}[
        "avg_pairwise_corr"
    ].value is not None


def test_a_weighted_holding_missing_from_the_matrix_refuses_rather_than_shrinking() -> None:
    """Dropping it would report a smaller portfolio's risk under this portfolio's name.

    The first version of this test **could not reach the branch it names**, which mutation
    testing found: it put an *empty* series in for the third holding, and an empty series
    empties `common_window`, so `not enough_history` refused one branch earlier and the
    test passed having exercised nothing. Third instance of that shape in this project
    after Unit 18's two. The holding has to be absent from `series` altogether while the
    window stays long, which is also the real case -- a position in an instrument the bar
    poller has never covered.
    """
    holdings = two_holdings()
    assert 3 not in holdings
    got = {m.metric: m for m in rm.portfolio_risk(holdings, {**EVEN, 3: Decimal("0.1")}).metrics}
    # The window is long, so this is not the history branch refusing for its own reason.
    assert rm.portfolio_risk(holdings, EVEN).common_days >= rm.MIN_CORR_OBS
    for name in ("portfolio_sigma_ann", "var95_1d", "es95_1d"):
        assert got[name].unavailable_kind == "insufficient_history", name
        assert got[name].value is None, name
    # And the boring half: with the phantom weight gone, the same call answers.
    assert {m.metric: m for m in rm.portfolio_risk(holdings, EVEN).metrics}[
        "portfolio_sigma_ann"
    ].value is not None


def test_the_benchmark_metrics_refuse_with_their_own_reason_and_no_count() -> None:
    """`no_benchmark` is not `insufficient_history`: no backfill produces a missing source."""
    got = {m.metric: m for m in rm.portfolio_risk(two_holdings(), EVEN).metrics}
    for name in ("beta_vs_benchmark", "benchmark_sigma_percentile"):
        assert got[name].unavailable_kind == "no_benchmark", name
        # None, not 0: there is no sample, so a count would describe a series never read.
        assert got[name].n_obs is None, name


def test_expected_shortfall_is_never_smaller_than_the_value_at_risk() -> None:
    """A mean of the tail cannot beat the tail's edge. True by construction, so it pins it."""
    got = {m.metric: m for m in rm.portfolio_risk(two_holdings(), EVEN).metrics}
    assert got["es95_1d"].value is not None and got["var95_1d"].value is not None
    assert got["es95_1d"].value >= got["var95_1d"].value


def test_the_loss_quantiles_are_the_exact_figures_a_reader_could_check_by_hand() -> None:
    """Also found by mutation: `es >= var` holds for a wrong tail too, so it guards little.

    One holding at full weight makes the portfolio path the instrument's own returns, so
    the arithmetic is checkable without a matrix. 100 days, cut = floor(0.05 * 100) = 5:
    var95 is the 5th worst day and es95 the mean of the worst 5, both as positive losses.
    """
    losses = [Decimal("-0.10"), Decimal("-0.08"), Decimal("-0.06"), Decimal("-0.04"),
              Decimal("-0.02")]
    calm = [Decimal("0.001") * Decimal((-1) ** i) for i in range(95)]
    got = {
        m.metric: m
        for m in rm.portfolio_risk({1: series(losses + calm)}, {1: Decimal(1)}).metrics
    }
    assert got["var95_1d"].n_obs == 100
    assert got["var95_1d"].value == Decimal("0.02000000")
    assert got["es95_1d"].value == Decimal("0.06000000")  # mean of 10, 8, 6, 4, 2 percent


def test_concentration_is_bounded_by_its_own_arithmetic() -> None:
    got = {m.metric: m for m in rm.portfolio_risk(two_holdings(), EVEN).metrics}
    hhi = got["hhi"].value
    assert hhi is not None
    assert Decimal("0.5") <= hhi <= 1  # 1/n .. 1 for two equal-ish holdings
    assert got["top1_weight"].value == Decimal("0.60000000")


def test_a_correlation_stays_within_its_own_bounds() -> None:
    got = {m.metric: m for m in rm.portfolio_risk(two_holdings(), EVEN).metrics}
    corr = got["avg_pairwise_corr"].value
    assert corr is not None
    assert Decimal(-1) <= corr <= Decimal(1)


def test_two_identical_series_correlate_at_one() -> None:
    same = series(wobble(300))
    got = {m.metric: m for m in rm.portfolio_risk({1: same, 2: same}, EVEN).metrics}
    assert got["avg_pairwise_corr"].value == Decimal("1.00000000")


def test_a_constant_pair_is_refused_rather_than_called_uncorrelated() -> None:
    """0/0 is not 0. Reporting zero would assert independence, which is a real claim."""
    flat = series([Decimal(0)] * 300)
    got = {m.metric: m for m in rm.portfolio_risk({1: flat, 2: flat}, EVEN).metrics}
    assert got["avg_pairwise_corr"].unavailable_kind == "insufficient_history"


def test_the_reported_window_is_the_shared_one_not_the_longest() -> None:
    holdings = two_holdings()
    holdings[2] = holdings[2][100:]
    got = rm.portfolio_risk(holdings, EVEN, window_days=300)
    assert got.common_days == 200
    assert got.window_days == 300


def test_an_empty_portfolio_refuses_everything_and_invents_nothing() -> None:
    got = rm.portfolio_risk({}, {})
    assert got.common_days == 0
    assert all(m.value is None for m in got.metrics)
    by_name = {m.metric: m for m in got.metrics}
    assert by_name["hhi"].unavailable_kind == "not_enough_holdings"
    # Zero *holdings*, and no date count at all -- a concentration is a snapshot rather
    # than a statistic over a series, so a day count here would describe a window that
    # was never read.
    assert by_name["hhi"].n_holdings == 0
    assert by_name["hhi"].n_obs is None


def test_the_two_counts_never_share_a_field() -> None:
    """`n_obs` counts dates and `n_holdings` counts positions, and both go to a model.

    The first draft used one field for both, so `insufficient_history` carried a day count
    and `weights_withheld` carried a holding count on the next row, with nothing on the
    wire saying which -- and a reader comparing them would infer a window that never
    existed. Same rule as `PnlOut.resolution` and the same split as
    `log_return`/`simple_return`.
    """
    holdings = two_holdings()
    got = {m.metric: m for m in rm.portfolio_risk(holdings, EVEN).metrics}

    # A statistic over the series carries the date count; the concentration does not.
    for name in ("avg_pairwise_corr", "portfolio_sigma_ann", "var95_1d", "es95_1d"):
        assert got[name].n_obs == 300, name
        assert got[name].n_holdings == 2, name
    for name in ("hhi", "top1_weight"):
        assert got[name].n_obs is None, name
        assert got[name].n_holdings == 2, name
    # And the benchmark metrics read no series and weigh nothing, so neither count applies.
    for name in ("beta_vs_benchmark", "benchmark_sigma_percentile"):
        assert got[name].n_obs is None and got[name].n_holdings is None, name

    # The boring half, and the one that would break if the fields were merged again: the
    # two counts are different numbers here, so a single field could not carry both.
    assert got["avg_pairwise_corr"].n_obs != got["avg_pairwise_corr"].n_holdings


# ------------------------------------------------------------------------------ properties


@given(
    st.lists(
        st.decimals(min_value="1", max_value="100000", places=4, allow_nan=False),
        min_size=2,
        max_size=60,
    )
)
@settings(max_examples=200, deadline=None)
def test_log_returns_always_telescope(closes: list[Decimal]) -> None:
    assume(all(c > 0 for c in closes))
    total = sum(rm.log_returns(closes))
    whole = (closes[-1] / closes[0]).ln()
    # The tolerance is the quantization: each of n-1 returns is rounded to 8 places.
    assert abs(total - whole) <= Decimal(len(closes)) * Decimal("1e-8")


@given(
    st.lists(
        st.decimals(min_value="-0.3", max_value="0.3", places=6, allow_nan=False),
        min_size=rm.MIN_VOL_OBS,
        max_size=120,
    )
)
@settings(max_examples=200, deadline=None)
def test_a_sigma_is_positive_or_absent_and_never_negative(returns: list[Decimal]) -> None:
    got = rm.ewma_sigma(returns)
    assert got is None or got > 0


@given(
    st.lists(
        st.decimals(min_value="-0.2", max_value="0.2", places=6, allow_nan=False),
        min_size=rm.MIN_CORR_OBS,
        max_size=90,
    ),
    st.decimals(min_value="0.01", max_value="0.99", places=2),
)
@settings(max_examples=100, deadline=None)
def test_expected_shortfall_dominates_value_at_risk_for_any_series(
    returns: list[Decimal], first: Decimal
) -> None:
    other = [r / 2 for r in returns]
    got = {
        m.metric: m
        for m in rm.portfolio_risk(
            {1: series(returns), 2: series(other)},
            {1: first, 2: Decimal(1) - first},
        ).metrics
    }
    var, es = got["var95_1d"].value, got["es95_1d"].value
    if var is not None and es is not None:
        assert es >= var
