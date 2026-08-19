/**
 * Which window and which subject the P&L block shows, as values read from the URL.
 *
 * Same discipline as `holdings-view.ts` and for the same reason: a choice held in a
 * component is a decision no test can reach, and a choice held in the URL is a view somebody
 * can share. The range set is deliberately **not** re-derived from `api-types.ts` -- the
 * backend takes a free-form string so that an unknown range can answer with a reason rather
 * than a 422, so this module is the frontend's copy and `tests/pnl-view.test.ts` pins it
 * against the reasons the catalogue has.
 */

import type { components } from "./api-types";

type Pnl = components["schemas"]["PnlOut"];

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
export const SYMBOL_PARAM = "symbol";

/**
 * Every reason the backend can withhold a window, mirroring
 * `services/portfolio.UNAVAILABLE_KINDS`.
 *
 * This exists because the copy used to be chosen by testing `value === "1H" || value ===
 * "1D"` inside `PnlChart` -- backend knowledge re-derived in JSX, which is the fourth thing
 * this project has had to move into a pure function. It also collapsed two genuinely
 * different refusals into one sentence: `1D` needs minute bars that are obtainable and
 * uncollected, while `1H` needs a market trading in the hour and is refused by design.
 * Telling a reader "not collected yet" about the second promises a backfill that cannot fix
 * it, which is the missing-versus-zero mistake applied to a refusal.
 */
export const UNAVAILABLE_KINDS = [
  "unknown_range",
  "intraday_hour",
  "intraday_session",
  "unknown_symbol",
  "not_held_in_scope",
  "no_transactions",
  "window_before_first_trade",
] as const;

export type UnavailableKind = (typeof UNAVAILABLE_KINDS)[number];

export function isRange(value: unknown): value is Range {
  return typeof value === "string" && (RANGES as readonly string[]).includes(value);
}

function first(raw: string | string[] | undefined): string | undefined {
  return Array.isArray(raw) ? raw[0] : raw;
}

/**
 * The range in force. An unknown value falls back rather than erroring, the same tolerance
 * `scopeFromParam` and `parseView` apply -- a hand-edited URL is not worth a page.
 */
export function parseRange(params: Record<string, string | string[] | undefined>): Range {
  const value = first(params[RANGE_PARAM]);
  return isRange(value) ? value : DEFAULT_RANGE;
}

/**
 * The instrument subject in force, or `null` for the whole portfolio.
 *
 * **No fallback, and the asymmetry with `parseRange` is the point.** A range is a preference
 * about how to show a figure, so an unknown one is ignored. A subject is what the figure *is*,
 * so an unrecognised symbol is passed through to the backend, which refuses it by name --
 * quietly widening `?symbol=NVDA` to the whole portfolio would relabel a number rather than
 * lose a preference, and the frontend cannot tell "never existed" from "held in another
 * account" anyway. That is the rule `board.scopeHref` already follows for `account`.
 *
 * Only emptiness is normalised: `?symbol=` is a parameter carrying no subject, which is the
 * portfolio, and asking the backend about `""` would earn a refusal about nothing.
 */
export function parseSymbol(
  params: Record<string, string | string[] | undefined>
): string | null {
  const value = first(params[SYMBOL_PARAM])?.trim();
  return value ? value : null;
}

/**
 * Where a P&L control points, carrying every other part of the view.
 *
 * Only non-default state is written, so the first view of the page has a bare URL. The order
 * is shell, then subject, then presentation: `account` belongs to the shell and is shared by
 * every page, `symbol` is what the figures are about, and `range` is how much of them to
 * show. A control changing one must not drop the other two -- pressing `1Y` while looking at
 * NVDA would otherwise relabel the line as the whole portfolio with nothing on screen saying
 * so, which is the round-trip defect the Ask rail already paid for once, except worse: there
 * it lost a preference, here it would change what the number means.
 */
export function pnlHref(
  basePath: string,
  scope: number | null,
  range: Range,
  symbol: string | null = null
): string {
  const parts: string[] = [];
  if (scope !== null) parts.push(`account=${scope}`);
  if (symbol !== null) parts.push(`${SYMBOL_PARAM}=${encodeURIComponent(symbol)}`);
  if (range !== DEFAULT_RANGE) parts.push(`${RANGE_PARAM}=${range}`);
  return parts.length === 0 ? basePath : `${basePath}?${parts.join("&")}`;
}

/**
 * Whether the contribution block renders at all.
 *
 * **A one-row decomposition is a tautology that reads as information.** Scoped to a single
 * instrument, that instrument contributed the whole change by construction, so the bar is
 * full width and its figure equals the line's -- and a reader would take the agreement of
 * two blocks as corroboration when it is an identity. The backend still reports the
 * contribution, because the wire is honest about what it computed; deciding not to draw it
 * is a rendering question and belongs here rather than as a condition in `page.tsx`.
 */
export function showsContribution(pnl: Pnl): boolean {
  return pnl.available && pnl.symbol === null && pnl.contributions.length > 0;
}

/**
 * The catalogue key explaining a withheld window.
 *
 * Keyed off `unavailable_kind`, never off the range and never off the reason prose: the prose
 * is a backend diagnostic in English that belongs in a `title`, and the range is not what
 * decides the sentence. `1H` and `1D` are both intraday and get different copy; likewise
 * `unknown_symbol` and `not_held_in_scope` are both about a subject and get different copy,
 * because telling somebody who narrowed to one account that their holding does not exist
 * sends them to look for a data defect instead of at the account switcher.
 *
 * An unrecognised kind falls back to a generic sentence rather than rendering the key. A
 * missing message is worth failing loudly over in a test -- which is where the catalogue
 * assertion lives -- and is not worth showing a reader `pnl.unavailable.something_new`.
 */
export function unavailableKey(kind: string | null): string {
  return (UNAVAILABLE_KINDS as readonly string[]).includes(kind ?? "")
    ? `pnl.unavailable.${kind}`
    : "pnl.unavailable.body";
}
