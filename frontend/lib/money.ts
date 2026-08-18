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
