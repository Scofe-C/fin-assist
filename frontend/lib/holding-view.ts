/**
 * The holding-detail page's decisions, as pure functions a node-only test can reach.
 *
 * `vitest.config.ts` refuses DOM testing on purpose, so anything decided inside a `.tsx`
 * render is decided where no test can see it. This project has paid for that three times --
 * the `missing`-versus-`unavailable` collapse that shipped as three lines of JSX, the sort
 * test that passed with the grouping disabled, and `signClass` reproduced from memory and
 * got backwards -- so a new page's decisions start here rather than moving here later.
 *
 * Four things live in this file, and each one is a decision rather than a formatting helper:
 * where a row navigates, what a screen reader hears when it lands on that row, which sentence
 * a scope refusal gets, and what the transaction table's Effect column says.
 */

import { rowState, scopeHref, type PositionRow, type RowState } from "./board";
import type { components } from "./api-types";
import type { Translate } from "./i18n";

export type Holding = components["schemas"]["HoldingOut"];
export type TxnList = components["schemas"]["TxnListOut"];
export type TxnRow = components["schemas"]["TxnRowOut"];

export const HOLDINGS_PATH = "/holdings";

/**
 * Where a holdings row navigates, carrying the scope it was read under.
 *
 * The scope has to travel or moving between two pages silently changes what the figures are
 * about -- the rule `scopeHref` already applies to the nav links, and the reason this calls
 * it rather than concatenating a query string of its own. A reader who narrowed to
 * Retirement and clicked a row must not land on a combined-view detail page showing a
 * quantity from three accounts.
 *
 * The symbol is encoded, because a display symbol is not guaranteed to be URL-safe: the
 * seeded set holds `6098.HK`, and `page-portfolio.md`'s own banner example names it.
 */
export function holdingHref(symbol: string, scope: number | null): string {
  return scopeHref(`${HOLDINGS_PATH}/${encodeURIComponent(symbol)}`, scope);
}

/**
 * What a screen reader hears on a holdings row.
 *
 * `page-holdings.md` asks for "an accessible name combining symbol, quantity, and data
 * state, so a screen reader hears *unavailable* without needing the visual column". That
 * last clause is the requirement: the data state is carried visually by a greyed row and a
 * token in one specific cell, and neither of those reaches a reader who is hearing the row
 * as a single link.
 *
 * It reads `rowState` rather than the wire's `freshness`, for the reason
 * `holdings-view`'s filter predicate does: the five renderings are not the four wire states,
 * and the one they differ by -- a current price with no FX rate -- is precisely a row whose
 * figures are absent for a reason nothing else on the row explains.
 */
export function rowAccessibleName(row: PositionRow, t: Translate): string {
  return t("holdings.row.label", {
    symbol: row.symbol,
    quantity: row.quantity,
    state: t(ROW_STATE_KEYS[rowState(row)]),
  });
}

/**
 * One catalogue key per display rendering, as a closed record.
 *
 * A `Record<RowState, string>` rather than a template, so adding a rendering to `RowState`
 * fails to compile until it has copy -- the same closed-set discipline `StatusToken.TokenKind`
 * uses. A missing sentence here would be heard rather than seen, which is the hardest kind
 * of gap to notice.
 */
export const ROW_STATE_KEYS: Record<RowState, string> = {
  fresh: "holdings.state.fresh",
  stale: "holdings.state.stale",
  unavailable: "holdings.state.unavailable",
  missing: "holdings.state.missing",
  no_fx_rate: "holdings.state.no_fx_rate",
};

/**
 * Why a subject could not be answered about, mirroring
 * `services/portfolio.SCOPE_UNAVAILABLE_KINDS`.
 *
 * Two members, and they must not be collapsed: `unknown_symbol` is an instrument this
 * deployment has never had, `not_held_in_scope` is one that exists and is held somewhere
 * else. Telling a reader who has narrowed to Retirement that their MSFT does not exist sends
 * them to hunt a data defect instead of to the account switcher.
 *
 * The same two tokens `/v1/pnl?symbol=` answers with, deliberately -- one fact, however many
 * endpoints are asked it. `tests/holding-view.test.ts` pins them against
 * `pnl-view.UNAVAILABLE_KINDS` so a third spelling cannot appear, and against both message
 * catalogues so a token cannot ship without copy.
 */
export const SCOPE_REFUSALS = ["unknown_symbol", "not_held_in_scope"] as const;

export type ScopeRefusal = (typeof SCOPE_REFUSALS)[number];

/**
 * The catalogue key for a refused subject, on this page's own wording.
 *
 * Separate keys from `pnl-view.unavailableKey`'s even though the tokens are shared, because
 * the sentences genuinely differ: there the subject of the refusal is a chart, here it is the
 * page. "The series could not be drawn for NVDA" is the wrong sentence on a page that is
 * *about* NVDA.
 *
 * An unrecognised kind falls back rather than rendering the token, so a new backend refusal
 * degrades to a vague sentence instead of showing a reader `holding.unavailable.something`.
 * The test is where that is caught loudly.
 */
export function holdingUnavailableKey(kind: string | null): string {
  return (SCOPE_REFUSALS as readonly string[]).includes(kind ?? "")
    ? `holding.unavailable.${kind}`
    : "holding.unavailable.body";
}

/**
 * `domain/ledger.FOLD_EFFECTS`, mirrored, in the order the fold considers them.
 *
 * On the wire rather than derived here, because `FOLDABLE_KINDS` is a backend fact -- so
 * this list exists only to give the catalogue assertion something to iterate and to make the
 * type a union. A component reading `txn.fold_effect` straight into a template string would
 * be one typo away from a missing sentence nobody notices.
 */
export const FOLD_EFFECTS = [
  "increases_position",
  "reduces_position",
  "rescales_position",
  "income_only",
  "no_rule",
  "reversal",
] as const;

export type FoldEffect = (typeof FOLD_EFFECTS)[number];

/** The Effect column's sentence for one row. */
export function foldEffectKey(row: TxnRow): string {
  return (FOLD_EFFECTS as readonly string[]).includes(row.fold_effect)
    ? `txn.effect.${row.fold_effect}`
    : "txn.effect.unknown";
}

/**
 * The inline flag beside a row's kind, or `null` for a row the fold applies.
 *
 * **Two flags, not one, because two independent things stop the fold.** A kind nobody has
 * written a rule for needs a rule written; a reversing row has a rule that must not be
 * applied and needs a decision about corrections instead. `page-holding-detail.md` names the
 * first `no rule`; a reader sent to write a folding rule for `sell` because of the second
 * would find one already there.
 *
 * `stops_the_fold` is read rather than recomputed from the effect, so the flag and the
 * backend's own verdict cannot disagree -- and `domain/ledger` derives that field from the
 * effect, so there is exactly one producer across both languages.
 */
export function txnFlagKey(row: TxnRow): string | null {
  if (!row.stops_the_fold) return null;
  return row.fold_effect === "reversal" ? "txn.flag.reversal" : "txn.flag.no_rule";
}

/**
 * Whether any row in this ledger is what stopped the fold.
 *
 * The page renders the fold-failure replacement above a transaction table that still
 * answered, and this is what lets it say *which* row -- acceptance criterion 2 wants the
 * cause visible, not merely present. Counted rather than found, because a ledger can hold
 * more than one and naming the first would imply fixing it is enough.
 */
export function offendingRows(txns: readonly TxnRow[]): TxnRow[] {
  return txns.filter((row) => row.stops_the_fold);
}
