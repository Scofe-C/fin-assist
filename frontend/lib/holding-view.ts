/**
 * The holding-detail page's decisions, as pure functions a node-only test can reach.
 * `vitest.config.ts` refuses DOM testing on purpose, so a new page's decisions start here
 * rather than moving here later.
 *
 * Four of them, each a decision rather than a formatting helper: where a row navigates,
 * what a screen reader hears when it lands on that row, which sentence a scope refusal
 * gets, and what the transaction table's Effect column says.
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
/**
 * The sentence saying an instrument is switched off, or `null`.
 *
 * A **label, not a refusal**, which is the whole decision. Nothing about a deactivated
 * instrument is uncomputable: the ledger still folds, the stored bars are still there,
 * and the last price is still the last price. Only new prices stop arriving. So the page
 * renders every figure it always did and adds a sentence, rather than joining
 * `SCOPE_REFUSALS` -- where it would hide a position, and make the `/holdings` row that
 * links here a link to a page denying the thing it came from exists.
 *
 * Three-valued input and two-valued output on purpose. `null` means there is no
 * instrument to say it about, which is the `unknown_symbol` refusal; treating that as
 * "not inactive" is right for the sentence and would be wrong for anything that asked
 * the flag a second question, so callers get the tri-state and this gets the answer.
 */
export function inactiveNoticeKey(active: boolean | null | undefined): string | null {
  return active === false ? "holding.inactive" : null;
}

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
 * On the wire rather than derived here, and the reason is stronger than it was. It used to
 * be that `FOLDABLE_KINDS` is a backend fact; it is now that the effect is **not a property
 * of the row at all**. The same `buy` is `increases_position` in a ledger nothing corrects
 * and `reversed` in one where a later row names it, so a frontend deriving the effect from
 * `kind` and `reverses_txn_id` would be computing it from the wrong two fields.
 *
 * This list therefore exists only to give the catalogue assertion something to iterate and
 * to make the type a union. A component reading `txn.fold_effect` straight into a template
 * string would be one typo away from a missing sentence nobody notices.
 *
 * Eight rather than six since Unit 42. `reversed` is the row that was corrected -- without
 * it a reader sees a `buy` labelled "adds to the position" in a table whose figures do not
 * include it -- and `unmatched_reversal` is a correction whose target is not in this
 * ledger, which is the only reversal-shaped row that still stops the fold.
 *
 * Nine since Unit 44, and the ninth is the one that has to be read carefully.
 * `reduces_without_realizing` is a **successful** fold whose entire content is that a
 * column did not move: shares left for another broker and no gain or loss was booked.
 * `reduces_position` would be true of it and would read as a sale, and somebody
 * reconciling a tax statement against this table needs to know which of the two rows that
 * shrank their holding is the one that counts. It is also the effect most likely to be
 * mistaken for bad news, which is why `stops_the_fold` travels beside it on the wire
 * rather than being guessed at from the token.
 */
export const FOLD_EFFECTS = [
  "increases_position",
  "reduces_position",
  "rescales_position",
  "income_only",
  "no_rule",
  "reversal",
  "reversed",
  "unmatched_reversal",
  "reduces_without_realizing",
] as const;

export type FoldEffect = (typeof FOLD_EFFECTS)[number];

/**
 * The five effects a row can have and still be correctable, mirroring
 * `domain/ledger.REVERSIBLE_KINDS`.
 *
 * Mirrored as **effects** rather than as kinds, because the effect answers all three
 * questions at once and the kind answers one. A row is correctable when the fold applied
 * it: that rules out `no_rule` (the backend refuses that kind), `reversed` (already
 * corrected, and migration 027 makes a second one unwritable), `reversal` (correcting a
 * correction is refused), and `unmatched_reversal`. A predicate written over `kind` would
 * offer the button on a row that has already been undone.
 *
 * This is the same one-directional mirror `txn-form.fieldsFor` is: it decides what to
 * *draw*, and `services/ledger.reverse_transaction` decides what to *accept*. Drawing a
 * button the backend refuses is a wasted press with a sentence at the end of it; hiding one
 * it would accept leaves somebody with no way to fix a mistake.
 *
 * `reduces_without_realizing` had to be added in the same edit as `FOLD_EFFECTS`, and the
 * failure of forgetting is the second of those two: `REVERSIBLE_KINDS` is an alias of the
 * backend's `FOLDABLE_KINDS`, so a transfer became correctable the moment it became
 * foldable, and this array is the only thing deciding whether the button is drawn. The
 * button would simply not appear, with nothing on the page saying why.
 */
export const REVERSIBLE_EFFECTS = [
  "increases_position",
  "reduces_position",
  "rescales_position",
  "income_only",
  "reduces_without_realizing",
] as const;

/** Whether this row is one a reader may correct. */
export function canReverse(row: TxnRow): boolean {
  return (REVERSIBLE_EFFECTS as readonly string[]).includes(row.fold_effect);
}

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
 * written a rule for needs a rule written; a correction whose target is not in this ledger
 * needs somebody to find the row it points at. `page-holding-detail.md` names the first
 * `no rule`; a reader sent to write a folding rule for `sell` because of the second would
 * find one already there.
 *
 * A **matched** correction gets no flag at all now, and that is the visible half of Unit 42.
 * It stops nothing, so flagging it would mark a row as a problem when the mechanism worked
 * exactly as intended -- and the Effect column plus the id it names already say what
 * happened. The flag is for rows that need something done about them.
 *
 * `stops_the_fold` is read rather than recomputed from the effect, so the flag and the
 * backend's own verdict cannot disagree -- and `domain/ledger` derives that field from the
 * effect, so there is exactly one producer across both languages.
 */
export function txnFlagKey(row: TxnRow): string | null {
  if (!row.stops_the_fold) return null;
  return row.fold_effect === "unmatched_reversal"
    ? "txn.flag.unmatched_reversal"
    : "txn.flag.no_rule";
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

export type Bars = components["schemas"]["BarsOut"];

/** Why the cost baseline is not drawn, or the figure to draw it at. */
export type Baseline =
  | { kind: "shown"; value: string }
  | { kind: "withheld"; reason: "split_in_window" }
  | { kind: "absent" };

/**
 * Whether a cost baseline may be drawn over a **raw** price series, and at what.
 *
 * `GET /v1/bars` serves `raw` -- what the instrument actually traded at -- and that is the
 * right series for a price chart. It also means the series is discontinuous across a
 * split, and the demo ledger has a real one: NVDA's 10:1 of 2024-06-10 takes the close
 * from 1208.88 to 121.79 in a single day.
 *
 * The average cost is **post-split**, because the fold divides it by the ratio. So drawing
 * 92.39 across a window containing that day compares a post-split average against
 * pre-split prices, and the picture says the position was catastrophically underwater for
 * eight months. It was not. Nothing about the prices is wrong and nothing about the
 * average is wrong; the comparison is.
 *
 * So the **baseline** is what is withheld, not the chart. That is this codebase's usual
 * shape -- withhold the part that cannot be stated rather than degrade the whole -- and it
 * is the same call `value_positions` makes when one holding cannot be priced, one level
 * down.
 *
 * The split is read out of the ledger the page already has rather than inferred from the
 * prices. A ratio test against the `back` series would also catch every dividend, and a
 * threshold that told them apart would be a magic number standing where an exact fact was
 * available.
 */
export function costBaseline({
  avgCost,
  quantity,
  txns,
  from,
}: {
  avgCost: string | null;
  quantity: string | null;
  txns: readonly TxnRow[];
  from: string | null;
}): Baseline {
  if (avgCost === null || from === null) return { kind: "absent" };
  // A closed position has an average cost of zero, and zero is not a price anything
  // traded at -- drawing it would put a line on the axis and the sentence under the chart
  // would read "your average cost is 0.00". Found on KO, the demo ledger's fully closed
  // holding, which is the row this case exists for.
  if (isZero(quantity)) return { kind: "absent" };
  const split = txns.some((row) => row.kind === "split" && row.trade_date >= from);
  return split ? { kind: "withheld", reason: "split_in_window" } : { kind: "shown", value: avgCost };
}

/** Whether a decimal string is zero, without parsing it as a number. */
function isZero(value: string | null): boolean {
  return value !== null && /^-?0*(\.0*)?$/.test(value.trim());
}

/**
 * The price series as `plotSeries` wants it.
 *
 * A separate function so the mapping has a test: `plotSeries` takes one `value` per point
 * and returns `null` below two of them, so a chart that silently drew nothing would be
 * indistinguishable from one whose field name was wrong.
 */
export function priceSeries(bars: Bars): { day: string; value: string }[] {
  return bars.points.map((point) => ({ day: point.day, value: point.close }));
}
