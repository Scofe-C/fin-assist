/**
 * Which window the P&L chart shows, as a value read from the URL.
 *
 * Same discipline as `holdings-view.ts` and for the same reason: a range held in a
 * component is a decision no test can reach, and a range held in the URL is a view somebody
 * can share. The set is deliberately **not** re-derived here -- `api-types.ts` cannot
 * enumerate it, since the backend takes a free-form string so that an unknown range can
 * answer with a reason rather than a 422, so this module is the frontend's copy and
 * `tests/pnl-view.test.ts` pins it against the reasons the catalogue has.
 */

/**
 * Every range the control offers, in the order `page-portfolio.md` lists them.
 *
 * `1H` and `1D` are included on purpose. The backend answers them with
 * `available: false` and a reason, and section 5's segmented control renders an
 * unavailable segment as a **live** control that reports why: "a `disabled` segment says
 * nothing -- a user pressing `1M` and getting no response cannot tell an empty `daily_bar`
 * from a broken page". Hiding them would be the same silence with fewer pixels.
 */
export const RANGES = ["1H", "1D", "1W", "1M", "1Y", "since"] as const;

export type Range = (typeof RANGES)[number];

/** Market value moves on a monthly view without the noise of a year. */
export const DEFAULT_RANGE: Range = "1M";

export const RANGE_PARAM = "range";

export function isRange(value: unknown): value is Range {
  return typeof value === "string" && (RANGES as readonly string[]).includes(value);
}

/**
 * The range in force. An unknown value falls back rather than erroring, the same tolerance
 * `scopeFromParam` and `parseView` apply -- a hand-edited URL is not worth a page.
 */
export function parseRange(params: Record<string, string | string[] | undefined>): Range {
  const raw = params[RANGE_PARAM];
  const value = Array.isArray(raw) ? raw[0] : raw;
  return isRange(value) ? value : DEFAULT_RANGE;
}

/**
 * Where a range segment points, carrying the account scope.
 *
 * Only non-default state is written, so the first view of the page has a bare URL. The
 * scope comes first for the same reason it does in `holdings-view`: it belongs to the shell
 * and is shared by every page, while the range belongs to this block.
 */
export function rangeHref(basePath: string, scope: number | null, range: Range): string {
  const parts: string[] = [];
  if (scope !== null) parts.push(`account=${scope}`);
  if (range !== DEFAULT_RANGE) parts.push(`${RANGE_PARAM}=${range}`);
  return parts.length === 0 ? basePath : `${basePath}?${parts.join("&")}`;
}
