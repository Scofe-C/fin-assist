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

/** A signed amount, for profit and loss. */
export function fmtSignedMoney(s: string | null | undefined, currency: string): string {
  const d = parse(s);
  if (d === null) return MISSING;
  const sign = d.isNegative() ? "" : "+";
  return `${sign}${fmtMoney(s, currency)}`;
}
