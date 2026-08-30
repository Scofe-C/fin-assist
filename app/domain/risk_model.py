"""Volatility, anomaly and portfolio risk. Pure, zero I/O, and the one float zone.

Block 03 section 2's three components, with the insistence they were designed with:
**three components, zero prediction.** Nothing here forecasts a direction, a return or a
price. A sigma is a conditional volatility, an anomaly score is a z plus a historical
percentile, and the portfolio block is a correlation, a concentration and a historical
loss quantile. Every one is a description of what has already happened, which is what
makes them safe to put in front of a model.

## Why float is allowed here and nowhere else

`float` touching money is a defect, but a volatility is not money. Block 03 fixes the
line:

    Decimal   quantities, prices, amounts, cost basis, P&L, FX rates
    float     volatilities, z scores, correlations, quantiles

`scripts/check_no_float_money.py` allowlists this module and only this module -- it has
allowlisted this path since before the file existed. Two rules make the boundary real
rather than nominal:

- **Entry converts once**, at the top of each function, and the Decimal argument is never
  mixed back into the arithmetic afterwards.
- **Exit is `Decimal(repr(x))`, never `Decimal(x)`.** `Decimal(0.1)` is
  `0.1000000000000000055511151231257827`; `Decimal(repr(0.1))` is `0.1`. The first would
  put seventeen digits of binary residue into every `vol_estimate` row and every tool
  result, and a model quoting one back would be quoting noise.

Nothing float-typed leaves this module. Callers get `Decimal`, so `services/` can carry
these figures without the gate needing an exception for them.

## The estimates are rounded, and the reason is prior to the column type

Every exported figure is quantized to `RATIO_PLACES`. That happens to be the scale of the
`ratio` DOMAIN these values are stored in -- `numeric(12,8)` -- so a figure a model reads
and a figure a row holds are the same number rather than two roundings of one estimate.
But the honest reason comes first: a sigma estimated from 750 noisy observations does not
have seventeen significant digits, and printing them asserts a precision that does not
exist.

## GARCH is not here, and its absence has a name and an order

Block 03 specifies "EWMA baseline + GARCH(1,1)". EWMA is here; GARCH is not, and that is
a decision rather than an oversight. GARCH(1,1) is the only part of this module needing an
optimiser, `arch` costs a **measured 221MB** of image (numpy, scipy, pandas, statsmodels),
and this project already refused `exchange-calendars` at 198MB for having zero consumers.
EWMA needs no optimiser, and neither does anything else in here, so this module has no
third-party dependency at all.

What matters is how the absence is said. `vol_estimate.fallback_from` is the obvious place
and it would be a **lie**: `fallback_from='garch11'` asserts a GARCH fit was attempted and
fell back, and nothing was attempted. So `GARCH_UNAVAILABLE_KINDS` is a closed set of
three, because three independent things stop a GARCH estimate and each needs a different
fix:

    not_implemented       somebody has to write it
    insufficient_history  n_obs < GARCH_MIN_OBS -- wait for data
    not_converged         the fit ran and failed on this series

`not_implemented` and `not_converged` are the pair worth keeping apart. They are the sixth
instance of one split this codebase has paid for -- `no_rule` against `reversal`, `1H`
against `1D`, `no_evaluator` against `never_evaluated`, `unknown_symbol` against
`not_held_in_scope`, `no_type_evaluator` against `no_reference_evaluator`. One says wait
for somebody to write code; the other says this series defeated code that exists.

**The order is load-bearing, and getting it the wrong way round is the tempting mistake.**
`not_implemented` is reported even for a series with 40 returns, where
`insufficient_history` is also true. The reason is which constraint binds: no series gets
a GARCH estimate today whatever its length, so reporting `insufficient_history` sends a
reader to collect data that would change nothing. This is Unit 18's finding in a second
place -- capability is read before state, because the code-level refusal survives any
amount of data and the data-level one does not.

## Returns are logarithmic, and both forms are reported

Every statistic here is computed from **log** returns: they add over time, so annualising
by the square root of the horizon is exact rather than approximate, and a symmetric
distribution stays symmetric under them. But `-0.05` as a log return is not a 5% fall, and
a reader shown one number will read it as the other. So `Anomaly` carries `log_return`
**and** `simple_return`, with `z_score` documented as the log one divided by sigma. Two
fields because they are two quantities -- the rule that gave `PricePoint` a `source` and a
`provider`.

## What the caller must get right, because this module cannot check it

**The closes must be back-adjusted** (`adjust_kind='back'`). A raw series puts a
discontinuity at every split and every ex-dividend date, and a return series built from it
reports NVDA's 10:1 as a -90% day -- which does not merely dirty a sigma, it makes it
useless and drags every z score and every correlation with it. This module is handed
numbers and cannot tell which series produced them, so the requirement is stated here and
asserted in the service that loads them.

**Historical VaR is not a backtest.** `portfolio_risk` applies **today's** weights to a
historical return matrix, which is standard historical simulation and answers "how bad was
a day like the ones on record, for the portfolio as it stands now". It is deliberately not
the portfolio's realised path: that would be a P&L curve over time, and a returns backtest
is on this project's Do Not list. The distinction is that the weights are constant, which
is why this takes weights rather than a ledger.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

# RiskMetrics' decay factor for daily data. Fixed rather than fitted, which is the point
# of calling EWMA the *baseline*: a fitted lambda is a one-parameter GARCH and would need
# the optimiser this module does not have.
EWMA_LAMBDA = 0.94

# Trading days in a year, for annualising a daily sigma. A calendar count is wrong for
# equities and a per-exchange count needs `market_clock`, which does not exist; 252 is the
# conventional figure and is stated here rather than derived from anything.
TRADING_DAYS_PER_YEAR = 252

# Below this many returns an EWMA describes its own seed rather than the series: lambda
# 0.94 has a half-life near 11 observations, so by 20 the seed's weight has decayed to
# roughly a quarter. Fewer than this and the sigma is withheld, never approximated.
MIN_VOL_OBS = 20

# Block 03's floor for a GARCH fit. It does no work today beyond classifying why there is
# no GARCH estimate, and it is kept because that classification is what gets reported.
GARCH_MIN_OBS = 250

# Migration 011's own figure, quoted from its docstring: "With fewer than 60 days of
# history a correlation is meaningless, and writing NULL is better than computing a number
# from 12 points -- the latter silently manufactures a false signal."
MIN_CORR_OBS = 60

# The loss quantile. 0.95 gives var95/es95, matching `portfolio_metric`'s metric names.
VAR_CONFIDENCE = 0.95

# The scale every exported figure is quantized to. See the module docstring.
RATIO_PLACES = 8
_QUANTUM = Decimal(1).scaleb(-RATIO_PLACES)

# Bumped when the arithmetic changes in a way that makes two rows incomparable. Written
# into `vol_estimate.model_version`, so a row records which estimator produced it instead
# of leaving a reader to infer it from the date.
MODEL_VERSION = "ewma@1"

EWMA = "ewma"
GARCH11 = "garch11"
# `vol_estimate.estimator` carries a CHECK over exactly these two.
ESTIMATORS = (EWMA, GARCH11)

# Why there is no GARCH estimate. Three independent causes, three different fixes, and a
# deliberate order -- see the module docstring for both.
GARCH_UNAVAILABLE_KINDS = (
    "not_implemented",
    "insufficient_history",
    "not_converged",
)

# Why there is no sigma at all. Two causes, and the second is the one a zero would hide:
# a series that never moved produces a variance of exactly 0, which is arithmetically
# correct about the sample and a false claim about tomorrow -- a conditional volatility of
# zero says the price *cannot* move. A halted equity and a pegged pair both reach it, so
# this is reachable rather than theoretical, and section 6's rule is that a
# cannot-be-computed never shares a representation with zero. The two need different
# responses: one waits for data, the other means go and look at the feed.
SIGMA_UNAVAILABLE_KINDS = (
    "insufficient_history",
    "no_variation",
)

# Why a portfolio metric has no value. `portfolio_metric.value` is nullable and paired
# with `n_obs` for exactly this, and a null there must never read as a zero: a
# concentration of 0 and an unknown concentration are opposite statements.
METRIC_UNAVAILABLE_KINDS = (
    # Fewer than MIN_CORR_OBS dates on which every instrument has a return.
    "insufficient_history",
    # A weight is needed and the portfolio's weights are withheld, which happens
    # all-or-nothing whenever any holding could not be priced.
    "weights_withheld",
    # Fewer than two holdings, so a pairwise statistic has no pair. Distinct from
    # insufficient history: there is nothing to wait for, the question does not apply.
    "not_enough_holdings",
    # Nothing here computes a benchmark comparison. Distinct again, and the distinction
    # is what a reader should do about it: no amount of waiting and no backfill produces
    # one, because the gap is code rather than data. The series itself exists as of Unit
    # 34 -- `SPY`, an `alpaca` alias, three years of both adjustments.
    "no_benchmark",
)

# The metrics this module produces, which is `portfolio_metric`'s documented value set.
# That table deliberately carries no CHECK -- migration 011 says the constraint "lives in
# the application layer, alongside the metric_threshold rule parameter it is coupled to",
# and this is that layer.
PORTFOLIO_METRICS = (
    "avg_pairwise_corr",
    "hhi",
    "top1_weight",
    "portfolio_sigma_ann",
    "var95_1d",
    "es95_1d",
    "beta_vs_benchmark",
    "benchmark_sigma_percentile",
)


def _out(value: float) -> Decimal:
    """The one exit from the float zone. `repr` first, then quantize -- see the docstring."""
    return Decimal(repr(value)).quantize(_QUANTUM)


# The confidence level as something a caller may put on the wire, converted through the
# one exit above rather than by whoever needs it. It exists because the level was
# reachable only by reading `var95_1d`'s *name*: `VAR_CONFIDENCE` never left this module,
# so a tool result carried `var95_1d` and `es95_1d` with the 95 encoded in a key and
# nowhere in a value.
#
# That is not merely untidy. `numeric_verify` harvests leaf values, not key substrings, so
# a model writing "1-day 95% value-at-risk" -- the standard phrasing, and the phrasing this
# tool's own description invites -- wrote a number with no source and had a correct answer
# withheld. Every other parameter of the block (`window_days`, `common_days`, `n_obs`) is
# already an explicit field; this was the one that was not, and the fix is to make it one
# rather than to teach the verifier a special case.
VAR_CONFIDENCE_RATIO = _out(VAR_CONFIDENCE)


@dataclass(frozen=True, slots=True)
class VolEstimate:
    """One instrument's conditional volatility, or an explicit absence of one.

    `sigma_daily` is `None` rather than 0 whenever one cannot be stated, and
    `sigma_unavailable` says which of `SIGMA_UNAVAILABLE_KINDS` applies. `n_obs` is
    populated either way, because "we had 4 returns" is the answer to the question a null
    provokes.

    `converged` and `fallback_from` exist to fill `vol_estimate`'s NOT NULL columns
    honestly. An EWMA has nothing to converge -- it is a recursion, not a fit -- so
    `converged` is True exactly when a sigma was produced, and `fallback_from` stays
    `None` because nothing fell back. Why there is no GARCH row beside this one lives in
    `garch_unavailable` and never in `fallback_from`.

    So the row carries three separate absences and none of them is the others:
    `sigma_unavailable` is why this estimator produced nothing, `garch_unavailable` is why
    the other estimator has no row at all, and `fallback_from` would be which estimator
    handed over -- which is nobody, today.
    """

    instrument_id: int
    estimator: str
    sigma_daily: Decimal | None
    sigma_annual: Decimal | None
    sigma_unavailable: str | None
    n_obs: int
    converged: bool
    fallback_from: str | None
    garch_unavailable: str | None
    model_version: str = MODEL_VERSION

    def __post_init__(self) -> None:
        if (self.sigma_daily is None) == (self.sigma_unavailable is None):
            raise ValueError(
                "exactly one of sigma_daily and sigma_unavailable must be set, got "
                f"sigma={self.sigma_daily!r} kind={self.sigma_unavailable!r}"
            )


@dataclass(frozen=True, slots=True)
class Anomaly:
    """How unusual the most recent move was for this instrument, descriptively.

    `z_score` is `log_return / sigma_daily`, and is `None` exactly when the sigma is. The
    `percentile` is where `log_return` falls in this instrument's own history of log
    returns, in [0, 1], mid-ranked over ties -- so a bad day is a *low* percentile, and
    the figure answers "a move this size or worse has happened on this fraction of days".

    Both return forms are carried. See the module docstring: a log return of -0.05 is a
    4.88% fall, and a reader given one number will read it as the other.
    """

    instrument_id: int
    log_return: Decimal | None
    simple_return: Decimal | None
    sigma_daily: Decimal | None
    z_score: Decimal | None
    percentile: Decimal | None
    n_obs: int


@dataclass(frozen=True, slots=True)
class Metric:
    """One portfolio-level figure, or a named reason there is none.

    `value` and `unavailable_kind` are exclusive: exactly one is set, asserted in
    `__post_init__` because a row with both would let a renderer show a figure beside a
    sentence explaining its absence.

    **Two counts, because they are two quantities and one field cannot be both.**
    `n_obs` is a number of *observations* -- dates in the shared window -- and
    `n_holdings` is a number of *positions*. The first draft used `n_obs` for both,
    which put "41" meaning days on one row and "9" meaning holdings on the next, with
    nothing on the wire saying which; a model told `insufficient_history, n_obs=41`
    beside `weights_withheld, n_obs=9` would read the second as a window that never
    existed. This is `PnlOut.resolution`'s rule -- a field that sometimes means one
    thing and sometimes another forces a branch at every read site forever -- and the
    same split as `log_return` against `simple_return`.

    Either may be `None`, and that is a third state rather than a zero: a concentration
    is a snapshot with **no** observation count, because it is not computed from a
    series at all, and a benchmark-relative metric has neither.

    Both are populated on a refusal wherever they are known, because the count is what
    makes a refusal actionable -- `insufficient_history` with `n_obs=41` says how much
    longer to wait and a bare null does not.
    """

    metric: str
    value: Decimal | None
    unavailable_kind: str | None
    n_obs: int | None
    n_holdings: int | None
    window_days: int | None

    def __post_init__(self) -> None:
        if (self.value is None) == (self.unavailable_kind is None):
            raise ValueError(
                f"{self.metric}: exactly one of value and unavailable_kind must be set, "
                f"got value={self.value!r} kind={self.unavailable_kind!r}"
            )


@dataclass(frozen=True, slots=True)
class PortfolioRisk:
    """The portfolio block: the metrics, and the window every one of them was computed on.

    `common_days` is the number of dates on which *every* instrument has a return, and it
    is the denominator of every multi-instrument figure here. It is reported because it is
    almost never the length of the longest series: one instrument listed last year caps the
    whole matrix, and a reader comparing this month's correlation with last month's needs to
    know the window moved.
    """

    metrics: tuple[Metric, ...]
    common_days: int
    window_days: int | None


def log_returns(closes: Sequence[Decimal]) -> list[Decimal]:
    """Consecutive log returns, oldest first. `n` closes give `n - 1` returns.

    A non-positive close is refused rather than skipped. It cannot be a real price, so it
    is a data defect -- and skipping it would splice two non-adjacent days into one
    return, which reads as a single enormous move and is indistinguishable from a real one
    afterwards.
    """
    out: list[Decimal] = []
    for previous, current in zip(closes, closes[1:], strict=False):
        if previous <= 0 or current <= 0:
            raise ValueError(
                f"a close must be positive to take a return: got {previous} -> {current}"
            )
        out.append(_out(math.log(float(current) / float(previous))))
    return out


def ewma_sigma(returns: Sequence[Decimal], lam: float = EWMA_LAMBDA) -> Decimal | None:
    """Next-period conditional daily sigma by EWMA, or `None` when one cannot be stated.

    `None` covers both of `SIGMA_UNAVAILABLE_KINDS`; `estimate_vol` is what tells them
    apart, because only it needs to report which. A variance of exactly zero returns
    `None` rather than `Decimal(0)` -- see `SIGMA_UNAVAILABLE_KINDS` for why a flat series
    is a refusal and not a measurement of no risk.

    `sigma^2_t = lam * sigma^2_{t-1} + (1 - lam) * r^2_{t-1}`, seeded with the mean squared
    return over the whole sample and iterated forward through it. Two conventions worth
    stating rather than leaving to be inferred:

    - **The mean is assumed zero.** Squared returns, not squared deviations. That is the
      RiskMetrics convention and it is right for daily data, where one day's drift is
      orders of magnitude below the noise; estimating a mean from 750 points and
      subtracting it adds more error than it removes.
    - **The seed is the unconditional variance**, so the estimate is well defined from the
      first observation rather than starting at zero and climbing into place. With a
      half-life near 11 observations the seed's influence is negligible by the time
      `MIN_VOL_OBS` is reached, which is where that floor comes from.
    """
    if len(returns) < MIN_VOL_OBS:
        return None
    squares = [float(r) ** 2 for r in returns]
    variance = sum(squares) / len(squares)
    for square in squares:
        variance = lam * variance + (1.0 - lam) * square
    if variance <= 0.0:
        return None
    return _out(math.sqrt(variance))


def annualise(sigma_daily: Decimal, days: int = TRADING_DAYS_PER_YEAR) -> Decimal:
    """Scale a daily sigma to a yearly one by the square root of time."""
    return _out(float(sigma_daily) * math.sqrt(days))


def garch_unavailable(n_obs: int) -> str:
    """Which of the three reasons there is no GARCH estimate, in the binding order.

    `not_implemented` wins unconditionally today, including for a series that is also too
    short. See the module docstring: no series gets a GARCH estimate whatever its length,
    so `insufficient_history` would send a reader to collect data that changes nothing.
    The `n_obs` argument is taken rather than ignored because the day GARCH lands this
    function becomes an ordering over all three and the call sites should not have to
    change -- and because a reviewer can see from the signature that the length was
    considered and deliberately not decisive.
    """
    del n_obs  # See the docstring: not decisive while nothing is implemented.
    return "not_implemented"


def estimate_vol(instrument_id: int, returns: Sequence[Decimal]) -> VolEstimate:
    """The EWMA estimate, plus a named reason there is no GARCH one beside it.

    The GARCH reason is decided independently of whether the EWMA succeeded, because it is
    a fact about this deployment rather than about this series.

    The sigma reason is decided by the length first, since a series too short to estimate
    from was never asked whether it varied -- so `insufficient_history` and `no_variation`
    cannot both be reported, and the one that names the fix a reader can actually apply
    comes first.
    """
    sigma = ewma_sigma(returns)
    unavailable = None
    if sigma is None:
        unavailable = (
            "insufficient_history" if len(returns) < MIN_VOL_OBS else "no_variation"
        )
    return VolEstimate(
        instrument_id=instrument_id,
        estimator=EWMA,
        sigma_daily=sigma,
        sigma_annual=annualise(sigma) if sigma is not None else None,
        sigma_unavailable=unavailable,
        n_obs=len(returns),
        # Nothing to converge in a recursion; see VolEstimate's docstring. False when no
        # sigma was produced, so the pair never reads as "converged on nothing".
        converged=sigma is not None,
        fallback_from=None,
        garch_unavailable=garch_unavailable(len(returns)),
    )


def percentile_of(value: Decimal, sample: Sequence[Decimal]) -> Decimal | None:
    """Where `value` falls in `sample`, in [0, 1], mid-ranked over ties.

    Mid-ranking matters at the edges: a value equal to the sample minimum would otherwise
    report 0.0, which reads as "nothing has ever been this low" about the very day that
    was. Half the ties puts it at half a rank, which is the honest reading.
    """
    if not sample:
        return None
    target = float(value)
    below = sum(1 for s in sample if float(s) < target)
    equal = sum(1 for s in sample if float(s) == target)
    return _out((below + equal / 2.0) / len(sample))


def anomaly(
    instrument_id: int,
    returns: Sequence[Decimal],
    sigma_daily: Decimal | None,
) -> Anomaly:
    """Score the most recent return in `returns` against the rest of the series.

    The percentile is taken over the **whole** series including the day being scored. The
    alternative -- excluding it -- makes the sample differ per call, so a reader's "1st
    percentile" would carry a different denominator each day.

    The series is quantized on the way in, which is a no-op for anything `log_returns`
    produced and is not a tidying-up for anything else: `z_score` is documented as
    `log_return / sigma_daily`, so the divisor has to be the number that gets reported
    rather than a longer one it was rounded from. That is `price_age_seconds`' rule -- a
    figure a reader sees must be the figure the arithmetic used -- and without it a reader
    dividing the two fields by hand gets a different answer from the one in `z_score`.
    """
    if not returns:
        return Anomaly(
            instrument_id=instrument_id,
            log_return=None,
            simple_return=None,
            sigma_daily=sigma_daily,
            z_score=None,
            percentile=None,
            n_obs=0,
        )
    values = [r.quantize(_QUANTUM) for r in returns]
    latest = values[-1]
    z = None
    if sigma_daily is not None and sigma_daily > 0:
        z = _out(float(latest) / float(sigma_daily))
    return Anomaly(
        instrument_id=instrument_id,
        log_return=latest,
        # expm1 rather than exp(x) - 1, on principle rather than for an observable gain:
        # the subtraction loses its leading digits to cancellation for small x, but the
        # error peaks near 1.1e-16, which `RATIO_PLACES` rounds away seven orders of
        # magnitude before it could show. Measured, and recorded because a comment
        # claiming a fix nothing can observe is worse than no comment -- a later reader
        # would write a test for it, watch it pass either way, and trust it. Correct by
        # construction, and the right function to already be using if that scale grows.
        simple_return=_out(math.expm1(float(latest))),
        sigma_daily=sigma_daily,
        z_score=z,
        percentile=percentile_of(latest, values),
        n_obs=len(values),
    )


def common_window(series: Mapping[int, Sequence[tuple[date, Decimal]]]) -> list[date]:
    """The dates on which every instrument has a return, oldest first.

    An intersection rather than a union, and that is the whole correctness of the portfolio
    block: a covariance over a union pairs a real return for one instrument against a hole
    for another, and filling the hole with zero states the price did not move on a day
    nobody observed it. An instrument with no returns at all empties the window, which is
    correct -- it cannot be quietly left out of a portfolio figure it is part of.
    """
    if not series:
        return []
    shared: set[date] | None = None
    for points in series.values():
        days = {day for day, _ in points}
        shared = days if shared is None else (shared & days)
    return sorted(shared or set())


def _aligned(
    series: Mapping[int, Sequence[tuple[date, Decimal]]],
    days: Sequence[date],
) -> dict[int, list[float]]:
    """Each instrument's returns on exactly `days`, in `days` order, as floats."""
    out: dict[int, list[float]] = {}
    for instrument_id, points in series.items():
        by_day = {day: value for day, value in points}
        out[instrument_id] = [float(by_day[day]) for day in days]
    return out


def _pearson(left: Sequence[float], right: Sequence[float]) -> float | None:
    n = len(left)
    mean_l = sum(left) / n
    mean_r = sum(right) / n
    cov = sum((a - mean_l) * (b - mean_r) for a, b in zip(left, right, strict=True))
    var_l = sum((a - mean_l) ** 2 for a in left)
    var_r = sum((b - mean_r) ** 2 for b in right)
    if var_l <= 0.0 or var_r <= 0.0:
        # A constant series has no correlation with anything: the coefficient is 0/0, not
        # 0. Returning 0 would assert independence, which is a different claim entirely.
        return None
    return cov / math.sqrt(var_l * var_r)


def _covariance(left: Sequence[float], right: Sequence[float]) -> float:
    n = len(left)
    mean_l = sum(left) / n
    mean_r = sum(right) / n
    # Sample covariance, n-1. At MIN_CORR_OBS and above the difference from n is under 2%,
    # but the estimator should be the unbiased one regardless of when it stops mattering.
    return sum((a - mean_l) * (b - mean_r) for a, b in zip(left, right, strict=True)) / (n - 1)


def _var_es(path: Sequence[float], confidence: float = VAR_CONFIDENCE) -> tuple[float, float]:
    """Historical VaR and Expected Shortfall as **positive** fractions of loss.

    Both are magnitudes, so a var95 of 0.023 means "a 2.3% loss". Signing them would put
    the direction of money into a field whose entire content is a loss, and a reader
    meeting -0.023 in one place and 0.023 in another cannot tell a convention from a gain.

    The cut index is floored, so var95 over 100 days is the 5th worst day rather than an
    interpolation between the 5th and 6th, and it is clamped to at least one observation so
    a short path cannot take the mean of an empty tail. ES is the mean of the tail up to
    and including the VaR point rather than strictly beyond it, which keeps it defined when
    the tail holds a single day.
    """
    ordered = sorted(path)
    cut = max(1, math.floor((1.0 - confidence) * len(ordered)))
    tail = ordered[:cut]
    var = -ordered[cut - 1]
    shortfall = -(sum(tail) / len(tail))
    # `ES >= VaR` follows from the definitions -- every day in the tail is at least as
    # bad as the cut, so their mean is -- and it is a property of the *definitions*
    # rather than of this arithmetic. Float division does not preserve it. On a flat
    # tail, where every observation equals the cut, `sum(tail) / len(tail)` can land
    # one ulp on the wrong side, and `_out` then quantizes the two to neighbouring
    # eight-place decimals: 0.11499942 against 0.11499943, an expected shortfall
    # smaller than the loss it is the mean of.
    #
    # `max` rather than a wider quantum or a tolerance in the caller. The two values
    # are equal to within the error, so this restores the property instead of
    # inventing a number, and it does it where the invariant is stated rather than
    # asking every reader of the pair to know about it.
    #
    # Found by the property test, not by a report -- hypothesis had to reach a
    # constant series before the tail was flat enough to expose it.
    return var, max(shortfall, var)


def portfolio_risk(
    series: Mapping[int, Sequence[tuple[date, Decimal]]],
    weights: Mapping[int, Decimal] | None,
    *,
    window_days: int | None = None,
) -> PortfolioRisk:
    """Every portfolio-level metric, each either stated or refused with a named reason.

    `weights` is `None` when the portfolio's weights are withheld -- which happens
    all-or-nothing whenever any holding could not be priced, the rule `value_positions`
    already applies -- and every weight-dependent metric then reports `weights_withheld`
    rather than being computed from a partial book. That is Unit 16's asymmetry between
    `weight` and `cost_share` arriving here: a concentration of a subset of the money is
    not the portfolio's concentration, and reporting one as the other is worse than
    reporting nothing.

    `beta_vs_benchmark` and `benchmark_sigma_percentile` are always `no_benchmark`. There
    is deliberately **no benchmark parameter**: nothing computes either figure, so a
    parameter for one would be an abstraction with no implementation behind it, and the
    branch reading it would be untestable. The unit that writes the comparison adds the
    parameter, which is a smaller change than a dead branch is a liability. Note the
    *data* stopped being the blocker in Unit 34, when `SPY` gained an `alpaca` alias and
    three years of both adjustments -- so what remains is a day's work rather than a
    day's wait, and saying which is the difference this comment exists to keep true.
    """
    days = common_window(series)
    common = len(days)
    metrics: list[Metric] = []

    def refuse(name: str, kind: str, n_obs: int | None, n_holdings: int | None) -> None:
        if kind not in METRIC_UNAVAILABLE_KINDS:  # pragma: no cover - programming error
            raise ValueError(f"unknown metric unavailable kind {kind!r}")
        metrics.append(
            Metric(
                metric=name,
                value=None,
                unavailable_kind=kind,
                n_obs=n_obs,
                n_holdings=n_holdings,
                window_days=window_days,
            )
        )

    def state(name: str, value: Decimal, n_obs: int | None, n_holdings: int | None) -> None:
        metrics.append(
            Metric(
                metric=name,
                value=value,
                unavailable_kind=None,
                n_obs=n_obs,
                n_holdings=n_holdings,
                window_days=window_days,
            )
        )

    held = sorted(series)
    aligned = _aligned(series, days) if common else {}
    enough_history = common >= MIN_CORR_OBS
    matrix_metrics = ("portfolio_sigma_ann", "var95_1d", "es95_1d")

    # -- average pairwise correlation ---------------------------------------------------
    if len(held) < 2:
        refuse("avg_pairwise_corr", "not_enough_holdings", common, len(held))
    elif not enough_history:
        refuse("avg_pairwise_corr", "insufficient_history", common, len(held))
    else:
        pairs = [
            c
            for i, left in enumerate(held)
            for right in held[i + 1 :]
            if (c := _pearson(aligned[left], aligned[right])) is not None
        ]
        if pairs:
            state("avg_pairwise_corr", _out(sum(pairs) / len(pairs)), common, len(held))
        else:
            # Every pair was undefined, which means every series is constant over the
            # window. Not enough *history* is the honest reading: more days would fix it.
            refuse("avg_pairwise_corr", "insufficient_history", common, len(held))

    # -- concentration, which needs weights and no history at all ----------------------
    if weights is None:
        # No observation count at all: a concentration is a snapshot, not a statistic
        # over a series, so a day count here would describe a window it never read.
        refuse("hhi", "weights_withheld", None, len(held))
        refuse("top1_weight", "weights_withheld", None, len(held))
    elif not weights:
        refuse("hhi", "not_enough_holdings", None, 0)
        refuse("top1_weight", "not_enough_holdings", None, 0)
    else:
        shares = [float(w) for w in weights.values()]
        state("hhi", _out(sum(s * s for s in shares)), None, len(shares))
        state("top1_weight", _out(max(shares)), None, len(shares))

    # -- portfolio sigma and the loss quantiles, which need both -----------------------
    if weights is None:
        for name in matrix_metrics:
            refuse(name, "weights_withheld", common, len(held))
    elif not enough_history:
        for name in matrix_metrics:
            refuse(name, "insufficient_history", common, len(held))
    elif any(i not in aligned for i in weights):
        # A weighted holding absent from the return matrix cannot be part of a portfolio
        # statistic, and dropping it would report a smaller portfolio's risk under this
        # one's name. The window is what is short, so the kind is the history one.
        for name in matrix_metrics:
            refuse(name, "insufficient_history", common, len(weights))
    else:
        ids = sorted(weights)
        w = [float(weights[i]) for i in ids]
        variance = sum(
            w[a] * w[b] * _covariance(aligned[ids[a]], aligned[ids[b]])
            for a in range(len(ids))
            for b in range(len(ids))
        )
        # A tiny negative can only come from float cancellation on a near-singular matrix.
        # Clamping at zero is right because a variance cannot be negative, and the
        # alternative is a domain error out of sqrt.
        state(
            "portfolio_sigma_ann",
            _out(math.sqrt(max(variance, 0.0) * TRADING_DAYS_PER_YEAR)),
            common,
            len(ids),
        )
        path = [sum(w[k] * aligned[ids[k]][t] for k in range(len(ids))) for t in range(common)]
        var_value, es_value = _var_es(path)
        state("var95_1d", _out(var_value), common, len(ids))
        state("es95_1d", _out(es_value), common, len(ids))

    # -- the two benchmark-relative metrics --------------------------------------------
    # Both counts are None rather than the portfolio's figures: no benchmark series was
    # read, so either count would describe something that was never consulted.
    refuse("beta_vs_benchmark", "no_benchmark", None, None)
    refuse("benchmark_sigma_percentile", "no_benchmark", None, None)

    return PortfolioRisk(metrics=tuple(metrics), common_days=common, window_days=window_days)
