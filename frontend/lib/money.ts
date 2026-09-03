/**
 * The single formatting entry point for money, ratios and quantities. Input is the string
 * the backend sent, output is a display string, and decimal.js does the arithmetic.
 *
 * **The only file allowed `Number()` or `parseFloat`**, enforced by a
 * no-restricted-globals rule and by a CI grep that reads comments too. The exemption
 * existed for years with nothing using it, so that a future need would have one legal
 * place rather than exemptions scattered around; `wholeNumber` below is the first, and it
 * is deliberately not about money at all.
 *
 * Why that deserves a gate: a JS number is an IEEE 754 double, so `0.1 + 0.2 !== 0.3`. A
 * single `parseFloat` demotes an amount the backend computed with `Decimal` into a float,
 * and the error is a few cents, on particular values only, invisible on inspection.
 *
 * What arrives is always a plain decimal string and never scientific notation, because
 * the backend serializes money through one entry point, `format(d.normalize(), 'f')`.
 */

import Decimal from "decimal.js";

/**
 * Absent and zero never share a representation (ARCHITECTURE.md invariant).
 * The backend sends null for anything it could not compute, and the frontend
 * must render that as something visibly different from 0.
 */
// U+2014 EM DASH, built from its codepoint so this file itself stays ASCII.
export const MISSING = String.fromCharCode(0x2014);

function parse(s: string | null | undefined): Decimal | null {
  if (s === null || s === undefined || s === "") return null;
  const d = new Decimal(s);
  return d.isFinite() ? d : null;
}

/** An amount. `currency` is an ISO 4217 three-letter code. */
export function fmtMoney(s: string | null | undefined, currency: string): string {
  const d = parse(s);
  if (d === null) return MISSING;
  const [whole, frac = ""] = d.toFixed(2).split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${grouped}.${frac} ${currency}`;
}

/** A ratio. The backend stores decimals (0.05 = 5%); display as a percentage. */
export function fmtPct(s: string | null | undefined, dp = 2): string {
  const d = parse(s);
  if (d === null) return MISSING;
  return `${d.times(100).toFixed(dp)}%`;
}

/**
 * A quantity. Crypto quantities can have many decimal places; trailing zeros
 * are dropped but significant digits are never rounded away -- a rounded
 * quantity makes the position stop reconciling.
 */
export function fmtQty(s: string | null | undefined): string {
  const d = parse(s);
  if (d === null) return MISSING;
  return d.toFixed().replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
}

/**
 * A ratio as a CSS length, for a proportional bar.
 *
 * Here rather than in the component because a bar's width is the one place a page
 * genuinely needs a *number* out of a money-shaped string, and the eslint rules mean
 * the only legal place to get one is this file. It never actually produces a number:
 * decimal.js scales and rounds, and what comes out is the percentage as text, which
 * is what a `style` attribute wants anyway.
 *
 * Clamped to [0, 100]. A weight outside that range is not a rendering decision but a
 * backend bug, and a bar 400% wide would break the layout instead of reporting it --
 * the row's own figure is right there beside it and is what a reader should trust.
 *
 * `null` for anything unrenderable, so a caller has to decide what absence looks like
 * rather than getting a zero-width bar that reads as "this position is 0%".
 */
export function barWidth(s: string | null | undefined): string | null {
  const d = parse(s);
  if (d === null) return null;
  const pct = d.times(100);
  if (pct.isNegative()) return "0%";
  return `${(pct.greaterThan(100) ? new Decimal(100) : pct).toFixed(1)}%`;
}

/**
 * The geometry of a P&L series: the line, its fills, and the ticks its axes need.
 *
 * Here because turning a decimal string into a coordinate is a number and this file is
 * the only place allowed one. Everything that leaves is **text**: path data, percentages,
 * unformatted tick values a component runs through `fmtMoney`.
 *
 * **Daily and minute are two entry points, not a field.** `PnlPointOut.at` is `null` at
 * daily resolution, because inventing 20:00Z for a day would be our clock wearing the
 * provider's clothes. So `at ?? day` is not available: it would fail the shape check and
 * put every daily chart back on index positions, or force one name to be sometimes a date
 * and sometimes an instant. The union makes a daily point carrying an `at`
 * unrepresentable.
 *
 * **x is time, and says so when it is not.** Positions are projected from the stamps --
 * day ordinals for a daily series, real intervals for a minute one -- so a withheld day
 * leaves a gap instead of being closed up. A stamp that fails the shape check degrades
 * the series to index positions **and returns no x ticks**, because labels under an axis
 * that is no longer time assert a spacing that is not there.
 *
 * **The domain fits the data, so a fill means two different things.** Anchored at zero, a
 * fill's height is a **quantity** -- how far from break-even, split at the axis so the two
 * colours are gain and loss. Anchored at the bottom of the box it is a **region tint**:
 * this whole window was a gain, or a loss. Both are true statements and the caller has to
 * know which it has, which is what `zeroY` being `null` says, and it decides whether the
 * caller clips at the axis.
 *
 * The tint is only honest beside a **labelled** y axis: a reader has to see that the floor
 * is 55,000 rather than nothing, or the band's size reads as a magnitude it does not have.
 *
 * `high` and `low` are the values **in the series**, never the ends of the domain. The one
 * consumer prints them under the words "high" and "low", and it once printed
 * `low 0.00 USD` for a month whose smallest P&L was 36,126.71.
 *
 * `null` when there are fewer than two points. A malformed value throws: absence is a
 * rendering, while a figure our own backend serialized wrongly is a defect and must not be
 * drawn as a shape.
 */
export type PlotInput =
  | { kind: "daily"; points: readonly { day: string; value: string }[] }
  | { kind: "minute"; points: readonly { at: string; value: string }[] };

/** Where a label attaches to a point, and which way it may extend from it. */
export type PlotMark = { left: string; top: string; anchor: "start" | "end" };

export type Plot = {
  /** The line itself, as `d`. */
  path: string;
  /**
   * The line closed downward, in two halves.
   *
   * With zero in the domain these are the **same** shape and the caller clips each to its
   * own side of `zeroY`. With zero outside it, exactly one of them is present -- the one
   * matching the sign every value shares -- closed onto the bottom of the box, and the
   * caller must not clip it.
   */
  areaAbove: string | null;
  areaBelow: string | null;
  /** Where zero sits, as a `y` attribute; `null` when it is off screen. */
  zeroY: string | null;
  /** Whether x carries time. `"index"` means the stamps were unreadable. */
  xScale: "time" | "index";
  /** Labels are stamps out of the series itself, never interpolated. Empty on `"index"`. */
  xTicks: { label: string; left: string }[];
  /** `value` is unformatted: the caller owns the currency, this file owns the position. */
  yTicks: { value: string; top: string }[];
  /**
   * Where `mark` sits, as a `y`, or `null` -- no mark asked for, or one outside the drawn
   * domain.
   *
   * Projected by the same scale as the line rather than interpolated from the ticks, which
   * is the difference between exact and nearly. Outside the domain it is dropped rather
   * than clamped: a line pinned to the top of the box says the mark was the highest value
   * of the window, which is a claim nobody made.
   */
  markY: string | null;
  /** The extremes **of the series**, already formatted. Not the domain. */
  high: string;
  low: string;
  /**
   * Where those two values sit, so they can be labelled on the point that produced them
   * rather than in a footer. `null` for a flat series, where they are one value at one
   * place and two labels would be one label drawn twice.
   */
  extremes: { high: PlotMark; low: PlotMark } | null;
};

const DAY_SHAPE = /^\d{4}-\d{2}-\d{2}$/;
const INSTANT_SHAPE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$/;

const MS_PER_DAY = 86400000;
const MS_PER_MINUTE = 60000;

/** How much of the series span to leave clear above and below it. */
const PLOT_PAD = 0.08;

/** How many x labels to aim for, how many horizontal grid lines, and a hard ceiling. */
const X_TICKS = 5;
const Y_TICKS = 3;
const MAX_Y_TICKS = 8;

/** A day string as an epoch-day ordinal, or `null` if it is not a day string. */
function dayOrdinal(day: string): number | null {
  if (!DAY_SHAPE.test(day)) return null;
  const ms = Date.parse(`${day}T00:00:00Z`);
  // Date.parse accepts 2026-02-30 and answers 2026-03-02, so the round trip is the check.
  if (!Number.isFinite(ms)) return null;
  return new Date(ms).toISOString().slice(0, 10) === day ? ms / MS_PER_DAY : null;
}

/** An instant as epoch minutes, or `null` if it is not one. */
function instantOrdinal(at: string): number | null {
  if (!INSTANT_SHAPE.test(at)) return null;
  const ms = Date.parse(at);
  return Number.isFinite(ms) ? ms / MS_PER_MINUTE : null;
}

/**
 * A grid step a reader can add up in their head: 1, 2 or 5 times a power of ten.
 *
 * Found by stepping rather than by a logarithm. `log10` on a Decimal introduces a rounding
 * regime, and the one thing a grid step must be is exact -- 999.9999 as a step lands every
 * tick just off the round value its own label claims.
 *
 * Rounded to the **nearest** candidate rather than up to the next one, which is the
 * difference between a grid and two lines. The ceiling form overshoots on every span whose
 * quotient lands just above a candidate: a real month of 55,539 to 72,869 asks for a step of
 * 5,025, misses 5,000 by half a percent, takes 10,000 instead and draws two grid lines on a
 * box 160 units tall. The midpoints below let it take 5,000 and draw four.
 */
function niceStep(rough: Decimal): Decimal {
  if (rough.lessThanOrEqualTo(0)) return new Decimal(1);
  let power = new Decimal(1);
  while (power.times(10).lessThanOrEqualTo(rough)) power = power.times(10);
  while (power.greaterThan(rough)) power = power.dividedBy(10);
  for (const [below, multiple] of [
    [1.5, 1],
    [3, 2],
    [7, 5],
  ]) {
    if (rough.lessThan(power.times(below))) return power.times(multiple);
  }
  return power.times(10);
}

/** A coordinate as a percentage of the box, for an HTML label over a stretched SVG. */
function pct(coordinate: Decimal, extent: number): string {
  return `${coordinate.dividedBy(extent).times(100).toFixed(3)}%`;
}

export function plotSeries(
  input: PlotInput,
  width: number,
  height: number,
  markValue?: string | null,
): Plot | null {
  const values: Decimal[] = [];
  for (const point of input.points) {
    const value = parse(point.value);
    if (value === null) return null;
    values.push(value);
  }
  if (values.length < 2) return null;
  const stamps =
    input.kind === "daily"
      ? input.points.map((point) => point.day)
      : input.points.map((point) => point.at);

  const ordinals: number[] = [];
  for (const stamp of stamps) {
    const ordinal = input.kind === "daily" ? dayOrdinal(stamp) : instantOrdinal(stamp);
    if (ordinal === null) {
      ordinals.length = 0;
      break;
    }
    ordinals.push(ordinal);
  }
  // Every stamp identical is not a time axis either: it projects the series onto one x, and
  // dividing by that span is the defect the flat-series branch avoids in y.
  const xSpan = ordinals.length === 0 ? 0 : ordinals[ordinals.length - 1] - ordinals[0];
  const byTime = xSpan > 0;

  let observedMin = values[0];
  let observedMax = values[0];
  let minAt = 0;
  let maxAt = 0;
  values.forEach((value, index) => {
    if (value.lessThan(observedMin)) {
      observedMin = value;
      minAt = index;
    }
    if (value.greaterThan(observedMax)) {
      observedMax = value;
      maxAt = index;
    }
  });
  const pad = observedMax.minus(observedMin).times(PLOT_PAD);
  const min = observedMin.minus(pad);
  const max = observedMax.plus(pad);
  const span = max.minus(min);
  // A flat series -- every value identical -- has no span to scale by. Down the middle is
  // the honest picture, and the y label beside it says which value it is flat at.
  const scale = span.isZero() ? null : span;

  const y = (value: Decimal): Decimal =>
    scale === null
      ? new Decimal(height).dividedBy(2)
      : new Decimal(height).minus(value.minus(min).dividedBy(scale).times(height));
  const x = (index: number): Decimal =>
    byTime
      ? new Decimal(ordinals[index] - ordinals[0]).dividedBy(xSpan).times(width)
      : new Decimal(index).dividedBy(values.length - 1).times(width);

  const points = values.map((value, index) => `${x(index).toFixed(2)},${y(value).toFixed(2)}`);

  // A horizontal reference the caller wants drawn across the plot -- a cost basis, today.
  // Named `markValue` because `mark` is already the extreme-label helper below, and a
  // parameter shadowing it silently broke every importer of this module.
  // Inside `min`..`max` rather than inside the observed range, so a mark sitting in the
  // padding is still drawn: the padding is part of the picture and clipping there would
  // drop a baseline a hair above the high.
  const marked = markValue === undefined || markValue === null ? null : parse(markValue);
  const markY =
    marked === null || scale === null || marked.lessThan(min) || marked.greaterThan(max)
      ? null
      : y(marked).toFixed(2);

  const zero = new Decimal(0);
  const zeroInside =
    scale !== null && min.lessThanOrEqualTo(zero) && max.greaterThanOrEqualTo(zero);
  const axis = zeroInside ? y(zero).toFixed(2) : null;
  const first = x(0).toFixed(2);
  const last = x(values.length - 1).toFixed(2);
  // The floor the fill closes onto: zero when zero is on screen, and the bottom of the box
  // when it is not. Those are two different claims and the caller has to know which it
  // got, which is what `zeroY` being `null` says. Anchored at zero the fill's height is a
  // quantity -- how far from break-even -- and the two halves are clipped apart at the
  // axis. Anchored at the frame it is a region tint: this whole window was a gain, or this
  // whole window was a loss. That is only honest beside a **labelled** y axis, because the
  // reader has to be able to see that the floor is 55,000 and not nothing; before this
  // chart had ticks the same fill would have been a band whose size meant nothing.
  const floor = axis ?? new Decimal(height).toFixed(2);
  const closed = `M${first},${floor}L${points.join("L")}L${last},${floor}Z`;
  // Which side the window is on, when zero is not on screen to split it. A series that is
  // flat at exactly zero is neither, and gets no fill: it is break-even, not a gain of
  // nothing and not a loss of nothing.
  const allGain = observedMin.greaterThanOrEqualTo(zero) && observedMax.greaterThan(zero);
  const allLoss = observedMax.lessThanOrEqualTo(zero) && observedMin.lessThan(zero);

  const yTicks: { value: string; top: string }[] = [];
  if (scale === null) {
    yTicks.push({ value: observedMax.toFixed(), top: pct(y(observedMax), height) });
  } else {
    const step = niceStep(span.dividedBy(Y_TICKS));
    let value = min.dividedBy(step).ceil().times(step);
    // Bounded: a step that failed to advance would spin here, and a grid is worth rendering
    // short rather than not at all.
    for (let drawn = 0; value.lessThanOrEqualTo(max) && drawn < MAX_Y_TICKS; drawn += 1) {
      yTicks.push({ value: value.toFixed(), top: pct(y(value), height) });
      value = value.plus(step);
    }
  }

  const xTicks: { label: string; left: string }[] = [];
  if (byTime) {
    const wanted = Math.min(X_TICKS, values.length);
    const stride = (values.length - 1) / (wanted - 1);
    let previous = -1;
    for (let slot = 0; slot < wanted; slot += 1) {
      const index = Math.round(slot * stride);
      if (index === previous) continue;
      previous = index;
      xTicks.push({ label: stamps[index], left: pct(x(index), width) });
    }
  }

  // Vertically centred on the point, extending away from the nearer edge, so neither label
  // can leave the box: the domain's own padding keeps the extreme at least 8% of the height
  // from the frame, which is more than half a label.
  const mark = (index: number): PlotMark => ({
    left: pct(x(index), width),
    top: pct(y(values[index]), height),
    anchor: x(index).times(2).lessThan(width) ? "start" : "end",
  });

  return {
    path: `M${points.join("L")}`,
    // Both fills are the same closed shape; the SVG clips each to its own half. Two polygons
    // would mean deciding where the line crosses zero, which is a value nobody measured.
    areaAbove: zeroInside || allGain ? closed : null,
    areaBelow: zeroInside || allLoss ? closed : null,
    zeroY: axis,
    markY,
    xScale: byTime ? "time" : "index",
    xTicks,
    yTicks,
    high: observedMax.toFixed(2),
    low: observedMin.toFixed(2),
    extremes: scale === null ? null : { high: mark(maxAt), low: mark(minAt) },
  };
}

/**
 * A diverging bar's width, as a share of the widest magnitude in the set.
 *
 * The comparison is against the largest **absolute** amount, so a loss and a gain of the
 * same size are the same length in opposite directions. `null` when there is no magnitude to
 * measure against, rather than a zero-width bar that would read as a contribution of
 * nothing; a malformed amount throws, as everywhere else in this module.
 */
export function divergingWidth(amount: string, largest: string): string | null {
  const value = parse(amount);
  const max = parse(largest);
  if (value === null || max === null || max.isZero()) return null;
  const share = value.abs().dividedBy(max.abs()).times(100);
  return `${(share.greaterThan(100) ? new Decimal(100) : share).toFixed(1)}%`;
}

/** The largest absolute amount in a set, as text, for `divergingWidth`'s denominator. */
export function largestMagnitude(amounts: readonly string[]): string | null {
  let max: Decimal | null = null;
  for (const amount of amounts) {
    const d = parse(amount);
    if (d === null) continue;
    if (max === null || d.abs().greaterThan(max)) max = d.abs();
  }
  return max === null ? null : max.toFixed();
}

/** A signed amount, for profit and loss. */
export function fmtSignedMoney(s: string | null | undefined, currency: string): string {
  const d = parse(s);
  if (d === null) return MISSING;
  const sign = d.isNegative() ? "" : "+";
  return `${sign}${fmtMoney(s, currency)}`;
}

/**
 * The classes that carry tabular alignment.
 *
 * Brief section 4 puts these here because formatting and alignment are one
 * decision: a figure formatted by this module and aligned by whatever class a
 * component happened to type is two decisions that can disagree, and the symptom
 * is a column whose decimal points do not line up -- which is the entire reason
 * the figures are monospace.
 *
 * `NUM` right-aligns and `MONO` does not. A money column takes `NUM`; a symbol, a
 * state or a timestamp takes `MONO`, because those are data that reads left to
 * right. Both are defined in `app/globals.css` as Tailwind utilities.
 */
export const NUM = "num";
export const MONO = "mono";

/**
 * How old a price is, split into a magnitude and a unit.
 *
 * Returns the parts rather than a finished string, because the finished string is
 * different in every locale -- "47m old" against a Chinese form that puts the unit
 * and the tense elsewhere -- and copy lives in the catalogue. The caller reads
 * `token.age.{unit}` and interpolates `n`.
 *
 * The input is `price_age_seconds` from the wire: already an integer, so nothing is
 * parsed here. It is the same integer the backend's freshness verdict was made
 * from, which is what stops a cell reading "47m old" beside a reason string that
 * says something else.
 *
 * `null` in, `null` out. An age of zero is a price that arrived this instant and is
 * a real answer; absence means there was never a price to be the age of, and the
 * two must not collapse.
 *
 * The unit is chosen by magnitude and never rounds up into the next one: 3599
 * seconds is "59m", not "1h", because a reader comparing it against a 3600s
 * threshold needs the number on the same side of the boundary as the verdict.
 */
export type Age = { n: string; unit: "s" | "m" | "h" | "d" };

export function ageParts(seconds: number | null | undefined): Age | null {
  if (seconds === null || seconds === undefined) return null;
  const d = new Decimal(seconds);
  if (!d.isFinite() || d.isNegative()) return null;
  if (d.lessThan(60)) return { n: d.toFixed(0), unit: "s" };
  if (d.lessThan(3600)) return { n: d.dividedBy(60).floor().toFixed(0), unit: "m" };
  if (d.lessThan(86400)) return { n: d.dividedBy(3600).floor().toFixed(0), unit: "h" };
  return { n: d.dividedBy(86400).floor().toFixed(0), unit: "d" };
}

/**
 * Whole seconds from an ISO instant to a millisecond epoch, and back the other way.
 *
 * Here rather than in `lib/alerts-view.ts` because `Date.parse` produces a JS **number** and
 * signals failure with `NaN`, so detecting that needs `Number.isNaN` -- which the eslint rule
 * blocks everywhere except this file. That is not a rule to route around: this module is the
 * one place a JS number is allowed and therefore the one place a number's failure mode gets
 * reviewed. `ageParts` already sits here and already takes a `number`, so a duration is
 * already this module's business.
 *
 * `null` for an instant that will not parse, never `0`. A zero would say "right now" for a
 * timestamp the backend sent and this code could not read -- a countdown reading "0s left"
 * for a malformed field, which is indistinguishable from a window that has genuinely elapsed.
 *
 * **Not clamped, and deliberately signed.** A negative answer is real information: a deadline
 * in the past means the window elapsed and nothing has re-evaluated yet, which the caller has
 * a sentence for. Clamping here would delete that distinction before anybody could decide
 * what to do with it, and the decision belongs where a test can see it.
 *
 * `Math.round` rather than truncation, so a value 0.6s away reads as 1s rather than 0s. At
 * this resolution the difference is only visible on the last tick of a countdown, which is
 * precisely the tick a reader is watching.
 */
export function secondsUntil(iso: string, nowMs: number): number | null {
  const target = Date.parse(iso);
  if (Number.isNaN(target)) return null;
  return Math.round((target - nowMs) / 1000);
}

export function secondsSince(iso: string, nowMs: number): number | null {
  const past = Date.parse(iso);
  if (Number.isNaN(past)) return null;
  return Math.round((nowMs - past) / 1000);
}

/**
 * Order two decimal strings, for a client-side sort.
 *
 * The only legal way to sort a money column: `Number(a) - Number(b)` is what both
 * the eslint rule and the CI grep exist to stop, and it is wrong as well as
 * banned -- two amounts that differ below the double's precision would compare
 * equal and the column would settle into an order that is not an order.
 *
 * `comparedTo` is decimal.js's own three-way answer, so no float is created at any
 * point. It returns `-1 | 0 | 1`, which is exactly what `Array.prototype.sort`
 * wants, and never `NaN`.
 *
 * Absence is not handled here on purpose. "Which of these two amounts is larger"
 * has no answer when one of them does not exist, and a comparator that quietly put
 * nulls first or last would be making a display decision inside an arithmetic
 * function. `lib/board.ts` owns that decision, where it is visible and tested.
 */
export function compareAmounts(a: string, b: string): number {
  return new Decimal(a).comparedTo(new Decimal(b));
}

/**
 * The sum of decimal strings, as a decimal string.
 *
 * Here and not in `lib/board.ts` for the same reason `compareAmounts` is: `Decimal`
 * arithmetic is arithmetic, and this file is the only one allowed to do it. The
 * caller that needed it folds the tail of an allocation into one slice, and a
 * hand-rolled `+` over those strings would be the float this whole discipline
 * exists to keep out.
 *
 * An empty list sums to `"0"`, which is a real answer -- nothing has no share --
 * and not `null`. The caller decides whether a zero is worth rendering; that is a
 * display question and it lives in `board.ts`.
 */
export function sumAmounts(amounts: readonly string[]): string {
  return amounts.reduce((acc, a) => acc.plus(new Decimal(a)), new Decimal(0)).toFixed();
}

/**
 * An exchange rate, as a bare figure with no currency suffix.
 *
 * Not `fmtMoney`: a rate is not an amount of anything, so appending a code would
 * read as one. The pair it converts is already visible in the row -- the price
 * carries the instrument's currency and the value carries the base -- so the
 * figure alone is what is missing.
 *
 * Six significant digits rather than a fixed two or four, because the plausible
 * range spans four orders of magnitude: EUR/USD is 1.1576 and a JPY or IDR rate is
 * 0.00671. `toFixed(4)` would print the second as `0.0067` and a smaller one as
 * `0.0000`, which is a rate rounded into saying nothing. Trailing zeros come off,
 * so a rate stored as `1.15760000` by the `ratio` DOMAIN reads `1.1576`.
 *
 * `null` in, `null` out. A row in the base currency has no conversion, and a rate
 * of `1` printed there would assert one that did not happen.
 */
export function fmtRate(s: string | null | undefined): string | null {
  const d = parse(s);
  if (d === null) return null;
  return d.toSignificantDigits(6).toFixed();
}

/**
 * A run of digits as a whole number, or `null` for anything else.
 *
 * The first use of this file's exemption, and the honest case it was left open for: a
 * width in whole pixels, read out of a cookie by `lib/rail-width.ts`. It is not money,
 * never becomes money, and no `Decimal` would improve it -- but it is still a string that
 * has to become a JS number somewhere, and the whole point of the rule is that
 * "somewhere" is one file a reviewer can read.
 *
 * Deliberately not the built-in integer parser, which reads a **prefix**: `"420px"` and
 * `"42 shares"` would both succeed and the caller could not tell a width from a mistake.
 * All digits or nothing, so a corrupted cookie is refused rather than half-believed --
 * the same shape as `scopeFromParam` testing an id against a pattern before trusting it.
 */
export function wholeNumber(raw: string | null | undefined): number | null {
  if (raw === null || raw === undefined || !/^[0-9]+$/.test(raw)) return null;
  return Number(raw);
}
