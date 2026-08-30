/**
 * Which of the board's renderings a holding gets, and which holdings the coverage
 * banner is about.
 *
 * Every figure arriving here is already a string the backend produced; these functions
 * only choose between branches. **They live in this module rather than inside a
 * component because `vitest.config.ts` is node-only, so a decision inside JSX is a
 * decision no test can reach** -- the rule `dependencies.md` states under "A rendering
 * decision inside a component", and the reason each function below is a function.
 *
 * **Five renderings, from four `freshness` states and one orthogonal refusal:**
 *
 *   fresh        a value, and a price inside its exchange's threshold
 *   stale        a value, from a price past that threshold -- shown, whole row greyed
 *   unavailable  a price too old to present as current: no figures, but the last
 *                known price and its age are still printable
 *   missing      there was never a price. Nothing to print at all
 *   no_fx_rate   priced, and not statable in the base currency
 *
 * Reading `freshness` alone would be wrong. `no_fx_rate` has no state of its own: it is
 * the row that is unvalued while `freshness` still says `fresh` or `stale`, which
 * happens when the price arrived a second ago and its currency has no rate. So the
 * discriminator is `freshness` crossed with `market_value`, and every branch is
 * reachable from the wire alone.
 *
 * **`unavailable_reason` is not consulted, ever.** It is prose, and it is present on
 * successfully valued *stale* rows too, so reading it as an "unpriced" flag would be
 * wrong twice over. It goes in a `title` and nowhere else.
 *
 * **Greying is a property of the row**, and the reason is arithmetic rather than
 * aesthetic: market value and unrealized P&L both come from that one price, so greying
 * the price cell alone makes two figures that are exactly as old look current.
 */

import type { TokenKind } from "../components/primitives/StatusToken";
import type { components } from "./api-types";
import {
  MISSING as NO_FIGURE,
  compareAmounts,
  fmtRate,
  fmtSignedMoney,
  sumAmounts,
} from "./money";

export type Portfolio = components["schemas"]["PortfolioOut"];
export type PositionRow = components["schemas"]["PositionRowOut"];

export type RowState = "fresh" | "stale" | "unavailable" | "missing" | "no_fx_rate";

/** `domain/staleness.DISPLAY_FRESHNESS`, as the wire spells it. */
export const FRESH = "fresh";
const STALE = "stale";
const UNAVAILABLE = "unavailable";
const MISSING = "missing";

/** `domain/types.DAILY_CLOSE`. A settled close is dated, not timed -- see below. */
const DAILY_CLOSE = "daily_close";

export function rowState(row: PositionRow): RowState {
  // `freshness` first, because two of its states are self-describing: valuation
  // refuses in both and they differ only in whether a price survived to be printed.
  if (row.freshness === UNAVAILABLE) return "unavailable";
  if (row.freshness === MISSING) return "missing";
  // What is left is a usable price. If there is still no value the cause can only be
  // the rate, which is the one refusal that leaves `freshness` alone.
  if (row.market_value === null) return "no_fx_rate";
  return row.freshness === FRESH ? "fresh" : "stale";
}

/**
 * Whether the whole row is greyed.
 *
 * Not the same question as "are the figures shown". A `no_fx_rate` row has a price
 * as fresh as any other and must not be greyed for a reason that is not about age;
 * an `unavailable` row is greyed and keeps a price. So the two decisions are two
 * functions, and collapsing them is what would put a lying label on a row.
 */
export function rowIsGreyed(row: PositionRow): boolean {
  const state = rowState(row);
  if (state === "no_fx_rate") return row.freshness !== FRESH;
  return state !== "fresh";
}

/** Whether the four price-derived columns have figures in them. */
export function rowIsValued(row: PositionRow): boolean {
  return row.market_value !== null;
}

/**
 * Whether a row can still name the last price it saw.
 *
 * The third tier of rule 1 is "do not show the number, show the last known price and
 * its time" -- which needs a price to print. An instrument that has never had one
 * cannot do that half, and saying so is the difference between a feed that died and
 * an instrument nobody streams.
 */
export function hasLastKnownPrice(row: PositionRow): boolean {
  return row.price !== null && row.price_as_of !== null;
}

/**
 * The holdings the coverage banner is about.
 *
 * Derived from the rows, never from `data_quality.coverage`. That field is a count
 * string ("1/2") which this frontend compares as a string on purpose, and turning it
 * into a predicate would mean parsing a number outside `lib/money.ts` -- the one
 * thing the whole money discipline is built to prevent. The rows carry the same fact
 * in a form that needs no parse.
 */
export function unvaluedSymbols(portfolio: Portfolio): string[] {
  return portfolio.positions.filter((row) => row.market_value === null).map((row) => row.symbol);
}

/**
 * Whether the aggregates can be stated at all.
 *
 * `total_value === null` is the backend's own answer and is what this reads. It is
 * not the same question as "is any row unvalued" -- they agree today, and they are
 * different claims, so the banner asks about rows and the KPI asks about the total.
 */
export function totalIsAvailable(portfolio: Portfolio): boolean {
  return portfolio.total_value !== null;
}

/**
 * Whether no row has a share of the total.
 *
 * Asked of the **weights** rather than of `total_value`, which misses a second cause:
 * `_with_weights` also returns every weight untouched when the total is *zero*, so a
 * ledger sold entirely to zero is fully valued, nothing is excluded, no banner fires and
 * every weight is an em dash with nothing saying why.
 *
 * `every`, not `some`: a closed position that is also unpriced keeps a null weight while
 * its priced neighbours have real ones, and a portfolio with a real weight column is not
 * one whose weights were withheld.
 */
export function weightsWithheld(portfolio: Portfolio): boolean {
  return portfolio.positions.length > 0 && portfolio.positions.every((row) => row.weight === null);
}

/**
 * An `as_of` reduced to a readable time, without parsing it.
 *
 * No `Date`, and no locale formatter. Both would put a second interpretation of a
 * timestamp in the frontend, and this codebase has already been bitten three times by
 * two definitions of the same thing -- `_known_entities` against `entity_of`, the two
 * staleness tables, `NO_SEQ` in Python and in Lua. A regex over a string the backend
 * promises is ISO 8601 needs no interpretation at all.
 *
 * A timestamp that is not plainly UTC is returned whole rather than trimmed. Every
 * `as_of` this system emits is UTC, but the failure mode of assuming it -- printing an
 * offset time as though it were UTC -- is a wrong time that looks right, and the
 * fallback is merely a long one that is correct.
 */
export function timeOfDayUtc(iso: string): string {
  const match = /^\d{4}-\d{2}-\d{2}T(\d{2}:\d{2}:\d{2})(?:\.\d+)?(?:Z|\+00:00)$/.exec(iso);
  return match === null ? iso : `${match[1]}Z`;
}

/**
 * Why a greyed row is greyed, as a message key.
 *
 * "stale" is right for a tick that arrived too long ago and wrong for a settled
 * daily close: a close is not late, it is the last price that session had. Since
 * Unit 11 most rows are close-priced whenever the market is shut, so labelling
 * them "stale" would train a reader to ignore the label that matters.
 *
 * An unrecognised source falls back to the generic label rather than producing a
 * missing key. A new entry in domain/types.PRICE_SOURCES is then merely
 * unspecific, not broken.
 */
const SOURCE_LABELS: Record<string, string> = {
  live: "board.source.live",
  last_bar: "board.source.last_bar",
  daily_close: "board.source.daily_close",
};

export function staleLabelKey(row: PositionRow): string {
  return (row.price_source && SOURCE_LABELS[row.price_source]) || "board.stale";
}

/**
 * Which of the banner's two sentences to render.
 *
 * `coverage_by_cost` can itself be null -- a holding priced in a currency with no
 * rate is absent from `total_cost`, so the share covered is unknown rather than
 * 100%. The two sentences differ in more than a number: one quotes a percentage,
 * the other has to say why there is none, and passing null through `fmtPct` would
 * print an em dash inside a sentence whose grammar promises a figure.
 *
 * Here rather than in the component so it is testable: `vitest.config.ts` is
 * node-only, so a branch inside a `.tsx` render has no test.
 */
export function bannerKey(portfolio: Portfolio): string {
  return portfolio.coverage_by_cost === null ? "board.banner.no_coverage" : "board.banner";
}

/**
 * The label beside a price: a time of day, or a *date* for a settled close.
 *
 * A close carries `23:59:59` of its own session, so `timeOfDayUtc` renders one as
 * "23:59:59Z" -- which on a Monday morning is indistinguishable from a price thirty
 * seconds old, with only a label three columns away to say otherwise. That is the
 * failure this module's own docstring warns about: a wrong time that looks right.
 * What a reader needs from a close is which session it is, and the time carries no
 * information at all.
 *
 * `null` for an absent timestamp rather than an em dash, so the one place that knows
 * how absence renders stays `lib/money.ts`.
 */
export function priceAsOfLabel(row: PositionRow): string | null {
  if (row.price_as_of === null) return null;
  return row.price_source === DAILY_CLOSE
    ? dateOnlyUtc(row.price_as_of)
    : timeOfDayUtc(row.price_as_of);
}

/** The date out of an ISO timestamp, or the whole string if it is not one. */
export function dateOnlyUtc(iso: string): string {
  const match = /^(\d{4}-\d{2}-\d{2})T/.exec(iso);
  return match === null ? iso : match[1];
}

/**
 * A whole timestamp, for the one label that cannot know its own source.
 *
 * `PortfolioResult.as_of` is the *oldest* contributing price and carries no
 * `price_source`, so the trick `priceAsOfLabel` uses is unavailable: on a Monday
 * morning a portfolio priced entirely from Friday's closes would head itself
 * "as of 23:59:59Z". Deciding by "is this today" would need a clock in the
 * frontend, which this module refuses for the reason above, and the date costs
 * eleven characters in a header that has room.
 */
export function timestampUtc(iso: string): string {
  const time = timeOfDayUtc(iso);
  return time === iso ? iso : `${dateOnlyUtc(iso)} ${time}`;
}


/**
 * The sortable numeric columns, and how a row without one is ordered.
 *
 * Rows holding a status token sort to the **end of any numeric sort, in both directions,
 * grouped by token**, and both halves matter.
 *
 * *To the end in both directions*, because such a row is not a small number: sorted as
 * zero it would sit among the break-even holdings ascending and at the bottom
 * descending, and a reader would conclude the position was flat rather than unknown.
 * Missing-is-not-zero applied to an ordering.
 *
 * *Grouped by token*, because the three refusals are three different problems -- a dead
 * feed, an instrument nobody streams, a currency with no rate -- and interleaved they
 * read as one undifferentiated tail. The group order is fixed rather than following the
 * direction, so the tail does not reshuffle when a reader flips the arrow.
 */
const TAIL_ORDER: Record<RowState, number> = {
  fresh: 0,
  stale: 0,
  no_fx_rate: 1,
  unavailable: 2,
  missing: 3,
};

export type SortColumn = "symbol" | "quantity" | "avg_cost" | "price" | "market_value" | "unrealized";
export type SortDirection = "asc" | "desc";

/** Which wire field a column sorts on, or null for the one that is not a number. */
const FIELD: Record<Exclude<SortColumn, "symbol">, keyof PositionRow> = {
  quantity: "quantity",
  avg_cost: "avg_cost",
  price: "price",
  market_value: "market_value",
  unrealized: "unrealized",
};

/**
 * A comparator over rows. Never parses: amounts go through `compareAmounts`, which
 * is decimal.js's own three-way compare, and symbols through `localeCompare`.
 */
export function compareRows(
  column: SortColumn,
  direction: SortDirection,
): (a: PositionRow, b: PositionRow) => number {
  const flip = direction === "asc" ? 1 : -1;

  if (column === "symbol") {
    // A symbol is text, so it has an answer in every state and no tail. Sorting it
    // by anything but the visible string would be surprising.
    return (a, b) => flip * (a.symbol.localeCompare(b.symbol) || a.exchange.localeCompare(b.exchange));
  }

  const field = FIELD[column];
  return (a, b) => {
    const groupA = TAIL_ORDER[rowState(a)];
    const groupB = TAIL_ORDER[rowState(b)];
    // The tail is outside the flip on purpose: it keeps its place when the arrow
    // turns over, so only the figures move.
    if (groupA !== groupB) return groupA - groupB;

    const left = a[field];
    const right = b[field];
    // Inside a group a value can still be absent -- `price` is null on a `missing`
    // row and `quantity` never is -- so absence is ordered here rather than inside
    // `compareAmounts`, which has no business making a display decision.
    if (left === null && right === null) return 0;
    if (left === null) return 1;
    if (right === null) return -1;
    return flip * compareAmounts(left as string, right as string);
  };
}

/**
 * What the `As of` cell holds: an **age** once a price is past its display threshold, a
 * time while it is inside one, and two exceptions.
 *
 *   `date`  a settled close carries `23:59:59` of its own session, so a time makes
 *           Friday's close indistinguishable from a price thirty seconds old on Monday.
 *           Its age is no better -- "62h old" is true of every equity row over a
 *           weekend and says nothing about whether the feed is healthy.
 *   `none`  no price ever arrived, so there is no moment to name.
 *
 * Keyed on `price_source` and `freshness` rather than on the age, which is why
 * `price_age_seconds` being large does not by itself mean an age is what to print.
 */
export type AsOfKind = "time" | "age" | "date" | "none";

export function asOfKind(row: PositionRow): AsOfKind {
  if (row.price_as_of === null) return "none";
  if (row.price_source === DAILY_CLOSE) return "date";
  if (row.freshness === FRESH) return "time";
  // Past a threshold, so the age is the useful reading -- but only if we were given
  // one. A wire that sent an old price with no age still has a timestamp to show,
  // and printing nothing would lose information we hold.
  return row.price_age_seconds === null ? "time" : "age";
}

/**
 * Whether the portfolio-level `as_of` stands for every price behind it.
 *
 * `PortfolioOut.as_of` is the **oldest** contributing price and stays that way. What it
 * costs is a reading: a settled close is never `fresh`, so from the US close until the
 * next open a portfolio holding crypto and equities is priced from a live tick and
 * yesterday's close at once, and the header sits on yesterday while a row two lines
 * below is twelve seconds old. Nothing is wrong and the timestamp looks broken.
 *
 * So the header gets a second line naming the span, and only when there is one:
 *
 *   none     nothing was priced, so there is no envelope to qualify
 *   uniform  one kind of answer, or we cannot be sure -- the header stands alone
 *   mixed    more than one kind, so the span is worth printing
 *
 * Four decisions, in the order they can go wrong:
 *
 * **The contributing set mirrors the backend's.** `domain/valuation` collects a
 * `price_as_of` only from rows it actually marked, so a row with a price and no
 * `market_value` is absent from the reduction. Filtering on anything else describes a
 * different set from the one that produced the header's number.
 *
 * **Mixed is decided by kind, not by distance.** Two live ticks ten seconds apart are
 * one kind; a live tick beside a settled close is two. `newest !== oldest` would put the
 * second line on screen permanently, which is the same as not having it.
 *
 * **A timestamp that is not plainly UTC buys silence**, because the wrong time would be
 * presented as the newest price we hold.
 *
 * **The oldest is never recomputed.** The header renders `portfolio.as_of`, which has one
 * producer, but the two can disagree -- a row's `market_value` going null between the
 * backend's reduction and this one is enough -- and that renders as a header naming an
 * instant absent from the set the second line counts. So they are compared and a mismatch
 * falls back to `uniform`: a fixture test cannot fire in production and this branch can.
 */
export type AsOfMix =
  | { kind: "none" }
  | { kind: "uniform" }
  | { kind: "mixed"; total: number; newest: string };

const UNIFORM: AsOfMix = { kind: "uniform" };

export function asOfMix(portfolio: Portfolio): AsOfMix {
  const contributing = portfolio.positions.filter(
    (row) => row.price_as_of !== null && row.market_value !== null,
  );
  if (contributing.length === 0) return { kind: "none" };

  const stamps = contributing.map((row) => row.price_as_of as string);
  // Sortable only because the shape is fixed: `YYYY-MM-DD HH:MM:SSZ` orders
  // lexically the way it orders in time. A stamp `timeOfDayUtc` did not recognise
  // comes back unchanged, and that is the one case where the ordering is a guess.
  if (stamps.some((iso) => timeOfDayUtc(iso) === iso)) return UNIFORM;

  const kinds = new Set(contributing.map(asOfKind));
  if (kinds.size < 2) return UNIFORM;

  let oldest = stamps[0];
  let newest = stamps[0];
  for (const iso of stamps) {
    if (timestampUtc(iso) < timestampUtc(oldest)) oldest = iso;
    if (timestampUtc(iso) > timestampUtc(newest)) newest = iso;
  }
  if (portfolio.as_of === null) return UNIFORM;
  if (timestampUtc(portfolio.as_of) !== timestampUtc(oldest)) return UNIFORM;

  return { kind: "mixed", total: contributing.length, newest };
}

/**
 * What the unrealized-P&L cell holds.
 *
 * Four answers, and the fourth is the one this function exists for. When the component
 * chose between them inline it collapsed `missing` into `unavailable` -- so a holding
 * that had never been priced printed the same token as one whose feed had died, which
 * is the single collapse FRONTEND_BRIEF.md section 6 forbids by name. Every test passed:
 * the choice was three lines of JSX and nothing pure could see it.
 *
 * A `missing` row gets an **em dash**, not a token. The `no price` token in the Last
 * column has already said the whole thing, and repeating a token in a second column
 * would claim there are two facts here when there is one. `unavailable` is different:
 * there the Last column shows a real price, so the P&L column has to be the thing that
 * says the price is too old to compute from.
 */
export type PnlCell = "figure" | "unavailable" | "no_fx_rate" | "none";

export function pnlCell(row: PositionRow): PnlCell {
  const state = rowState(row);
  if (state === "fresh" || state === "stale") return "figure";
  if (state === "no_fx_rate") return "no_fx_rate";
  // `unavailable` keeps a price, so this column carries the reason. `missing` has
  // already said it in the Last column.
  return state === "unavailable" ? "unavailable" : "none";
}

/**
 * Which way a row's unrealized figure reads: the direction of money, or no direction at
 * all because the price it came from is too old to quote.
 *
 * `stale` is not a fifth colour, it is the *absence* of the money channel -- a loss
 * computed from a 47-minute-old price is not a quotable loss. `flat` is zero, which is
 * neither a gain nor a loss; giving it one would make a flat position read as a small win.
 *
 * Asked of the **formatted** figure, so it agrees with what the cell beside it prints, and
 * therefore not symmetric below the displayed precision: `-0.0001` prints `-0.00` and
 * reads as a loss while `+0.0001` prints `+0.00` and reads as neither. The alternative is
 * a second rounding rule that would have to agree with `fmtSignedMoney` forever.
 *
 * This was two inline decisions in `HoldingsTable` until the card layout needed the same
 * answer, reproduced it from memory and got it backwards: every figure came out
 * `--fg-stale`, so a fresh gain and a two-hour-old loss looked identical and the channel
 * the brief reserves for the direction of money carried nothing.
 */
export type PnlTone = "up" | "down" | "flat" | "stale";

export function pnlTone(row: PositionRow): PnlTone {
  if (pnlCell(row) !== "figure" || row.unrealized === null) return "flat";
  // Everything in the row derives from one price, so a row that is not fresh has no
  // quotable direction -- the same reason the greying is on the whole row.
  if (rowState(row) !== FRESH) return "stale";
  const shown = fmtSignedMoney(row.unrealized, "").trim();
  if (shown.startsWith("-")) return "down";
  return shown === "+0.00" ? "flat" : "up";
}

/**
 * The one mapping from tone to ink. Both the table and the cards read it, so they cannot
 * disagree about what a gain looks like -- which they already did once.
 */
export function pnlToneClass(row: PositionRow): string {
  const tone = pnlTone(row);
  if (tone === "up") return "text-fg-up";
  if (tone === "down") return "text-fg-down";
  return tone === "stale" ? "text-fg-stale" : "";
}

/**
 * The same channel for a figure that came out of the ledger rather than out of a price.
 *
 * Realised P&L is a gain or a loss, so it belongs in the money channel -- and `ReportBody`
 * has been putting it there since it was written, while the holding page printed it in the
 * ordinary ink. Two surfaces, one figure, two answers.
 *
 * **Not `pnlTone`, and the difference is the whole reason this exists.** That one reads
 * `row.unrealized` and answers `stale` for a row whose price is past its threshold, because
 * a loss computed from a 47-minute-old price is not a quotable loss. Nothing here comes
 * from a price: a realised figure is settled arithmetic over the ledger and cannot go
 * stale, so a greyed row must not grey it.
 *
 * Asked of the **formatted** string for the reason `pnlTone` gives -- the tone agrees with
 * the digits beside it or it is describing a different number. A figure that renders as
 * `NO_FIGURE` has no direction, which is the missing-is-not-zero rule in this channel: no
 * ink rather than the ink for zero. It is aliased at the import because this module has
 * its own `MISSING`, and that one is the `freshness` state -- comparing a formatted money
 * string against the string "missing" is a branch that can never be taken.
 *
 * The caller passes the currency it is about to print with. It changes no answer today and
 * passing something else would be a second formatting of one figure.
 */
export function ledgerTone(amount: string | null, currency: string): PnlTone {
  const shown = fmtSignedMoney(amount, currency).trim();
  if (shown === NO_FIGURE) return "flat";
  if (shown.startsWith("-")) return "down";
  return shown.startsWith("+0.00") ? "flat" : "up";
}

export function ledgerToneClass(amount: string | null, currency: string): string {
  const tone = ledgerTone(amount, currency);
  if (tone === "up") return "text-fg-up";
  return tone === "down" ? "text-fg-down" : "";
}

export type Account = components["schemas"]["AccountOut"];

/**
 * The `?account=` parameter, as a scope.
 *
 * Returns `null` for the combined view, which is both the default and what an
 * unparseable value falls back to. Deliberately permissive: a hand-edited or truncated
 * URL should show the whole portfolio rather than an error page, because the combined
 * view is the safe answer -- it omits nothing.
 *
 * The digits check is a `RegExp` and not a parse. `Number()` is banned outside
 * `lib/money.ts` and would be the wrong tool anyway: this is an opaque identifier that
 * happens to be written in digits, and the only questions asked of it are "is it one of
 * the accounts we were given" and "what goes in the next URL". Both are answered on the
 * string. Nothing arithmetic ever happens to it.
 */
export function scopeFromParam(
  raw: string | string[] | undefined,
  accounts: readonly Account[],
): number | null {
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (value === undefined || !/^[0-9]+$/.test(value)) return null;
  // Matched against the accounts we hold rather than trusted, so an id for another
  // user's account -- or a deleted one -- reads as the combined view instead of as an
  // empty portfolio that looks like a ledger with nothing in it. The API filters by
  // user as well; this is about what the page says, not about access.
  const match = accounts.find((account) => String(account.account_id) === value);
  return match ? match.account_id : null;
}

/** The account a scope names, for a heading. `null` is the combined view. */
export function scopeName(
  scope: number | null,
  accounts: readonly Account[],
): string | null {
  if (scope === null) return null;
  return accounts.find((account) => account.account_id === scope)?.name ?? null;
}

/**
 * The conversion a row's figures were computed with, or null when there was none.
 *
 * What it is for: a BTCEUR row rendered `55,690.50 EUR` in the price column and
 * `1,291.24 USD` in the value column with nothing saying the units changed mid-row, so a
 * reader multiplying quantity by price got 1,113.81 while the row said 1,291.24. The
 * arithmetic was right and the row did not reconcile on its face; the rate and its date
 * are what make it legible.
 *
 * Returns null for all three cases where the wire fields are null together -- a holding
 * already in the base currency, a row that could not be valued, and a row with no price.
 * None has a conversion to describe, and distinguishing *why* is what `rowState` and
 * `unavailable_reason` are for.
 *
 * The date passes through as the wire's own `YYYY-MM-DD`: a published reference date
 * rather than a timestamp, so there is no time to strip off it.
 */
export type FxNote = { rate: string; date: string };

export function fxConversion(row: PositionRow): FxNote | null {
  if (row.fx_rate === null || row.fx_rate_date === null) return null;
  const rate = fmtRate(row.fx_rate);
  if (rate === null) return null;
  return { rate, date: row.fx_rate_date };
}

/**
 * The symbols whose price did not come from a market, as the backend reported them.
 *
 * Reads `data_quality.simulated` rather than re-deriving from each row's
 * `price_provider`. That is deliberate and it is the whole design of this field: the
 * judgement is an allowlist in `domain/types.MARKET_SOURCES`, and a second copy of it
 * here would be a second producer of one fact. `data_quality.stale` already had two
 * producers that disagreed -- a portfolio holding a two-hour-old price reported
 * `stale: []` while a quote for the same instrument listed it -- and that is the defect
 * this shape exists to avoid repeating.
 *
 * A `Set` because `HoldingsTable` asks once per row. Keyed on `symbol`, which is not a
 * unique identity for a dual-listed instrument; `stale` has the same limitation and the
 * same reason, and the wire row carries no `instrument_id` yet.
 */
export function simulatedSymbols(portfolio: Portfolio): Set<string> {
  return new Set(portfolio.data_quality.simulated);
}

/**
 * Whether any figure on the page came from something other than a market.
 *
 * The page-level statement, and the reason it exists is that the per-row marker is not
 * enough on its own: a reader scanning nine chips does not conclude "the whole board is
 * a fixture", which is what was actually true for every previous look at this page.
 */
export function anySimulated(portfolio: Portfolio): boolean {
  return portfolio.data_quality.simulated.length > 0;
}

/**
 * The address of one scope on the page you are already on.
 *
 * A pure function rather than a template literal inside the component, and this one
 * shipped wrong before it was one.
 *
 * It was `href="/"` and `` href={`/?account=${id}`} `` hard-coded. That was invisible while
 * the switcher lived only on the board, and became a defect the moment the nav rail put it
 * on every page: from `/chat`, picking an account navigated to the holdings table. The
 * scope is a lens on the current view, not a way to leave it.
 *
 * `null` is the combined view, which is the **absence** of the parameter rather than a
 * value for it -- `?account=` or `?account=all` would both be strings `scopeFromParam` has
 * to have an opinion about, and the opinion would have to be "not an account", which is
 * what leaving it out already says.
 */
export function scopeHref(basePath: string, accountId: number | null): string {
  return accountId === null ? basePath : `${basePath}?account=${accountId}`;
}

/** One holding's slice of the cost basis. `share` is a decimal string, never a number. */
export type AllocationSlice = {
  symbol: string;
  exchange: string;
  share: string;
  /** `other` is the folded tail and carries how many holdings it stands for. */
  kind: "holding" | "other";
  count: number;
};

/**
 * How many holdings get a hue of their own.
 *
 * Eight because that is where a categorical palette stops being readable, not
 * because eight is a round number. Measured with the data-viz validator: with red
 * and green excluded -- they mean gain and loss here and may mean nothing else --
 * the eight hues clear every hard gate on the pairlist a **stacked** bar is read
 * on, which is adjacent segments. They do not clear it on all 28 pairs, and no
 * eight-hue set does; the reference palette that includes red and green caps out
 * at three. So the ninth holding is never a generated colour: it folds into one
 * neutral `other` slice, which is also the only honest thing a legend can say
 * about a tail of five.
 */
export const ALLOCATION_SLOTS = 8;

/**
 * The allocation block's slices, or `null` when there is no allocation to show.
 *
 * Sorted descending, and **withheld whole** when any row's `cost_share` is null: the
 * backend nulls them together, because `total_cost` is then short by an amount nothing
 * can state. So the check is not per row -- reading only the non-null rows would produce
 * exactly the false statement the backend withheld the field to prevent.
 *
 * Zero shares are dropped. A closed position genuinely is 0% of the cost basis, which is
 * why the backend sends `"0"` rather than null, and a zero-width segment is invisible
 * while its label is not -- so it would read as a holding whose slice failed to draw.
 */
export function allocation(portfolio: Portfolio): AllocationSlice[] | null {
  const slices: AllocationSlice[] = [];
  for (const row of portfolio.positions) {
    if (row.cost_share === null) return null;
    if (compareAmounts(row.cost_share, "0") === 0) continue;
    slices.push({
      symbol: row.symbol,
      exchange: row.exchange,
      share: row.cost_share,
      kind: "holding",
      count: 1,
    });
  }
  if (slices.length === 0) return null;
  slices.sort((a, b) => compareAmounts(b.share, a.share));
  if (slices.length <= ALLOCATION_SLOTS) return slices;

  // The tail keeps its total and loses its names -- it is one segment and one
  // legend entry. Folding at the exact palette size rather than one short of it:
  // a ninth holding is what makes the tail exist, so nine rows produce eight
  // hues and an `other` of one, which is a truthful if slightly silly answer and
  // is still better than a ninth colour nobody can name.
  const head = slices.slice(0, ALLOCATION_SLOTS);
  const tail = slices.slice(ALLOCATION_SLOTS);
  head.push({
    symbol: "",
    exchange: "",
    share: sumAmounts(tail.map((slice) => slice.share)),
    kind: "other",
    count: tail.length,
  });
  return head;
}

/**
 * Which status token replaces an absent figure, or `null` when there is a figure.
 *
 * Three of the five renderings have no value to show and they take three **different**
 * tokens: `unavailable` means we had a price and it is too old to present as current,
 * `no_price` means there was never one, and `no_fx_rate` means the price is current and
 * nothing can convert it. Collapsing any two is forbidden by name.
 *
 * The return type is the primitive's own `TokenKind` union, imported as a type, so this
 * cannot answer with something `StatusToken` does not accept -- the closed set stays
 * closed across the seam rather than at each end of it.
 *
 * `age` is not among the answers. It is not a substitute for an absent figure; it is what
 * a *present* stale figure is qualified by, and a caller wanting it asks `ageParts`.
 */
export function absentValueToken(row: PositionRow): TokenKind | null {
  const state = rowState(row);
  if (state === "missing") return "no_price";
  if (state === "no_fx_rate") return "no_fx_rate";
  if (state === "unavailable") return "unavailable";
  // `fresh` and `stale` both have a figure, so there is nothing to replace.
  return null;
}

/**
 * How often a page re-renders itself, in seconds.
 *
 * Here rather than in `components/shell/AutoRefresh.tsx`, and it is not a style choice: a
 * server component importing a non-component value from a `"use client"` module gets a
 * client **reference** rather than the value. `LiveDuration`'s docstring records that
 * exact defect -- iterating one threw "keys is not iterable" -- so every value shared
 * with an island lives in `lib/`.
 *
 * Sixty because a minute bar is the finest thing that moves: the streamer writes one a
 * minute, the alert engine evaluates once a minute, and the poller is slower than both.
 * Refreshing faster would re-render the same numbers; slower would leave a page behind
 * the data it is showing for longer than the freshness label admits.
 */
export const REFRESH_SECONDS = 60;

/**
 * Whether a tick may re-render the page.
 *
 * A pure function rather than two conditions inside the island, because `vitest.config.ts`
 * is node-only on purpose: a decision left in a component is a decision with no possible
 * test, which is what ARCHITECTURE section 8 says about a rendering decision inside JSX.
 * The island reads the DOM and asks this.
 *
 * Both answers are false for a reason that has happened rather than one that could.
 * A hidden tab refreshing means a dozen forgotten tabs polling the API once a minute for
 * a reader who is not looking. A focused form refreshing means a re-render underneath
 * somebody typing -- and `/holdings` and `/alerts` both carry forms now, so this is the
 * data loss that cannot be reported usefully: they typed, it went, and nothing anywhere
 * recorded a failure.
 */
export function shouldRefresh({
  visible,
  typing,
}: {
  visible: boolean;
  typing: boolean;
}): boolean {
  return visible && !typing;
}
