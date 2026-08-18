/**
 * Which of the board's three renderings a holding gets, and which holdings the
 * coverage banner is about.
 *
 * This is the only real logic on the page, so it lives in a pure module with its own
 * tests rather than inside a component. It computes nothing: every figure is already
 * a string the backend produced, and these functions only choose between branches.
 *
 * ## Block 06's rule 1 has three tiers and `freshness` has four states
 *
 * The mapping is not one-to-one, and reading `freshness` alone would be wrong. A row
 * can be `fresh` and still have no `market_value` -- the price arrived a second ago
 * and the instrument prices in a currency with no FX rate, so valuation refuses
 * rather than converting at 1.0. So what decides whether the value columns are shown
 * is `market_value === null`, and `freshness` only decides whether the row is greyed.
 *
 *   priced    a value, and a price no older than its exchange's threshold
 *   stale     a value, from a price past that threshold -- shown, whole row greyed
 *   unvalued  no value at all, whatever the reason. The value columns are swallowed
 *
 * ## Greying is a property of the row
 *
 * Block 06 section 5, and the reason is arithmetic rather than aesthetic: market value and
 * unrealized P&L are both derived from that one price, so greying only the price cell
 * makes two figures that are exactly as old look current.
 */

import type { components } from "./api-types";

export type Portfolio = components["schemas"]["PortfolioOut"];
export type PositionRow = components["schemas"]["PositionRowOut"];

export type RowTier = "priced" | "stale" | "unvalued";

/** `domain/staleness.DISPLAY_FRESHNESS`, as the wire spells it. */
export const FRESH = "fresh";

/** `domain/types.DAILY_CLOSE`. A settled close is dated, not timed -- see below. */
const DAILY_CLOSE = "daily_close";

export function rowTier(row: PositionRow): RowTier {
  // Absence first. A row with no market value has nothing for the value columns to
  // show, and that is true whether the cause was a missing price, a price too old to
  // present, or a missing exchange rate -- `unavailable_reason` says which.
  if (row.market_value === null) return "unvalued";
  return row.freshness === FRESH ? "priced" : "stale";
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
 * A **second** cause, and asking `total_value === null` misses it. `_with_weights`
 * also returns every weight untouched when the total is *zero* -- a ledger where
 * every position has been sold to zero is fully valued, nothing is excluded, the
 * total is `"0"`, no banner fires, and every weight is an em dash with nothing saying
 * why. That is the same defect the partial case had, in the other branch of one
 * function, so the sentence is chosen by asking about weights rather than about the
 * total.
 *
 * Not `some`: a closed position that is *also* unpriced keeps a null weight while its
 * priced neighbours have real ones, and a portfolio with a real weight column is not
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

