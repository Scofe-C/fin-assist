/**
 * The single formatting entry point for money, ratios and quantities.
 *
 * Block 06:
 *   One entry point. Input is the string the backend sent, output is a display
 *   string. Uses decimal.js internally, never parseFloat / Number().
 *
 * This is the only file in the repository allowed to use Number() or
 * parseFloat, enforced by the no-restricted-globals rule in
 * eslint.config.mjs. In practice neither appears below -- the exemption exists
 * so that if decimal.js internals or some future need genuinely require one,
 * there is a single legal place for it rather than exemptions scattered
 * around.
 *
 * Why this deserves its own gate: a JS number is an IEEE 754 double, so
 * 0.1 + 0.2 !== 0.3. Any single parseFloat quietly demotes an amount the
 * backend computed with Decimal into a float, and the resulting error is a few
 * cents, appears only on particular values, and is invisible on inspection.
 *
 * The backend serializes money as strings at the JSON boundary (ARCHITECTURE.md
 * invariants) through one entry point, format(d.normalize(), 'f'). So what
 * arrives here is always a plain decimal string -- never scientific notation.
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
 * The geometry of a baseline series, as SVG path text.
 *
 * Here for the reason `barWidth` is here: turning a decimal string into a coordinate is a
 * number, and this file is the only place allowed one. Everything that leaves is **text** --
 * path data, a `y` attribute, formatted extremes -- so a component never holds a figure it
 * could accidentally do arithmetic on.
 *
 * ## Why a hand-written path rather than a chart library
 *
 * `lightweight-charts` and `recharts` are both installed and both unused, and this reverses
 * nothing that was decided: `WeightBar` records the rule as "a proportional bar is one div
 * and it reads as the same thing". The same argument reaches a line: a polyline is a `path`
 * string, it renders on the server with no client JavaScript, and the alternative would hand
 * a third-party library a `number[]` -- which is the one thing this codebase's number rule
 * exists to prevent, since those numbers then live outside any module that can be reasoned
 * about. `FRONTEND_BRIEF.md` names `series.baseline` as the template; the template is the
 * shape, and this produces that shape.
 *
 * ## The zero line is the point of a baseline chart
 *
 * The domain is padded to **include zero** even when every value is on one side of it, so
 * a month of gains is drawn as a band above the axis rather than as a line that happens to
 * be high. The padding is a *drawing* decision and stays one: `high` and `low` report the
 * series, not the padded domain, or a caller labelling them says a month's low was zero
 * when nothing in it ever was. Two areas come back rather than one, because above and below zero are the one
 * place hue is allowed to mean something: gain and loss.
 *
 * `null` when there is nothing to draw: fewer than two points. A single point is not a
 * series, and a straight line through one value would look like a flat month rather than
 * one observation.
 *
 * A malformed value **throws**, like every other function here -- `parse` constructs a
 * `Decimal` and decimal.js raises on input it cannot read. That is the right half of the
 * missing-versus-invalid distinction: absence is a rendering (`MISSING`, or `null`), while a
 * figure our own backend serialized wrongly is a defect and must not be drawn as a shape.
 */
export type Baseline = {
  /** The line itself, as `d`. */
  path: string;
  /** The line closed down to the zero axis, for the gain fill. */
  areaAbove: string;
  /** The same, for the loss fill. */
  areaBelow: string;
  /** Where zero sits, as a `y` attribute. */
  zeroY: string;
  /**
   * The highest and lowest values **actually in the series**, already formatted.
   *
   * Not the axis domain, and that distinction is the whole of this pair. The domain
   * is padded to include zero, so on a window that never crosses zero one end of it
   * is a value nobody measured -- and the only consumer prints these under the words
   * "high" and "low". It printed `low 0.00 USD` for a month whose smallest
   * unrealised P&L was 36,126.71: a figure on screen that no measurement produced,
   * which is the one thing this codebase's number rules exist to prevent. The
   * padding still happens; it is just internal to the scale now, where `zeroY` and
   * the two area paths are the observable evidence of it.
   */
  high: string;
  low: string;
};

export function baseline(
  values: readonly string[],
  width: number,
  height: number
): Baseline | null {
  const parsed: Decimal[] = [];
  for (const value of values) {
    const d = parse(value);
    if (d === null) return null;
    parsed.push(d);
  }
  if (parsed.length < 2) return null;

  let observedMin = parsed[0];
  let observedMax = parsed[0];
  for (const d of parsed) {
    if (d.lessThan(observedMin)) observedMin = d;
    if (d.greaterThan(observedMax)) observedMax = d;
  }
  // Zero is always inside the domain: a baseline chart whose baseline is off screen is a
  // line chart with a misleading axis. Kept separate from the observed pair above, because
  // the padded end is not a value anybody measured and the caller labels the observed one.
  const zero = new Decimal(0);
  const min = observedMin.greaterThan(zero) ? zero : observedMin;
  const max = observedMax.lessThan(zero) ? zero : observedMax;
  const span = max.minus(min);
  // A flat series -- every value identical, including all zeros -- has no span to scale
  // by. Drawing it down the middle is the honest reading: nothing moved.
  const scale = span.isZero() ? null : span;

  const y = (d: Decimal): Decimal =>
    scale === null
      ? new Decimal(height).dividedBy(2)
      : new Decimal(height).minus(d.minus(min).dividedBy(scale).times(height));
  const x = (index: number): Decimal =>
    new Decimal(index).dividedBy(parsed.length - 1).times(width);

  const points = parsed.map((d, index) => `${x(index).toFixed(2)},${y(d).toFixed(2)}`);
  const zeroLine = y(zero);
  const first = x(0).toFixed(2);
  const last = x(parsed.length - 1).toFixed(2);
  const axis = zeroLine.toFixed(2);

  return {
    path: `M${points.join("L")}`,
    // Both fills are the same closed shape; the SVG clips each to its own half. Computing
    // two separate polygons here would mean deciding where the line crosses zero, which is
    // interpolation -- a value nobody measured, drawn as if measured.
    areaAbove: `M${first},${axis}L${points.join("L")}L${last},${axis}Z`,
    areaBelow: `M${first},${axis}L${points.join("L")}L${last},${axis}Z`,
    zeroY: axis,
    high: observedMax.toFixed(2),
    low: observedMin.toFixed(2),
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
