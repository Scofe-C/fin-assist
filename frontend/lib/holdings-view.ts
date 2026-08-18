/**
 * Which rows the holdings page shows and in what order, as a value read from the URL.
 *
 * `page-holdings.md` asks for two things that look contradictory: "sorting and filtering
 * are client-side" and "sort state and filter live in the URL so a view is shareable".
 * The URL is the half that survives. It is what makes a view shareable, it needs no
 * client JavaScript, and it is already how `?account=` works -- and "client-side" was
 * about not asking the API to re-sort, which a page re-rendering from its own fetch also
 * satisfies. So `HoldingsTable` stopped being a client component: the sort was the only
 * reason it was one.
 *
 * Here rather than in the page for the reason `board.ts` exists: a rendering decision
 * inside a component is a decision no test can see, and this project has paid for that
 * three times. `vitest.config.ts` is node-only, so a `useState` in JSX is untestable by
 * construction while this module is nine pure functions.
 *
 * ## Unknown values fall back rather than 404
 *
 * `?sort=nonsense` renders the default order. A hand-edited URL is not an error worth a
 * page for, and the alternative -- throwing -- turns a typo into a dead link that a
 * reader cannot tell from a broken page. The same tolerance `scopeFromParam` already
 * applies to an unknown account id.
 *
 * ## Only non-default state is written
 *
 * A default view produces a bare path, so the first thing a reader sees has no query
 * string and the shared link of a default view is the same link for everyone. Same
 * discipline as the `theme` and `panel-*` cookies, where the default is an absence.
 */

import {
  compareRows,
  rowState,
  type PositionRow,
  type SortColumn,
  type SortDirection,
} from "./board";

/** The freshness filter of `page-holdings.md`. `attention` is its `needs attention`. */
export const FILTERS = ["all", "priced", "attention"] as const;

export type Filter = (typeof FILTERS)[number];

export type HoldingsView = {
  column: SortColumn;
  direction: SortDirection;
  filter: Filter;
};

/**
 * Market value descending: the largest position first, which is the order a portfolio is
 * usually read in. `all` rather than `attention` even when coverage is incomplete -- that
 * is the page spec's own open question, and defaulting to a filter would hide holdings a
 * reader came to see without saying that it had.
 */
export const DEFAULT_VIEW: HoldingsView = {
  column: "market_value",
  direction: "desc",
  filter: "all",
};

/** The three query parameters this module owns. `account` belongs to the shell. */
export const SORT_PARAM = "sort";
export const DIR_PARAM = "dir";
export const FILTER_PARAM = "show";

const SORT_COLUMNS: readonly SortColumn[] = [
  "symbol",
  "quantity",
  "avg_cost",
  "price",
  "market_value",
  "unrealized",
];

type SearchParams = Record<string, string | string[] | undefined>;

/** The first value, because `?sort=a&sort=b` is a URL a person can type. */
function one(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export function isSortColumn(value: unknown): value is SortColumn {
  return typeof value === "string" && (SORT_COLUMNS as readonly string[]).includes(value);
}

export function isFilter(value: unknown): value is Filter {
  return typeof value === "string" && (FILTERS as readonly string[]).includes(value);
}

export function parseView(params: SearchParams): HoldingsView {
  const column = one(params[SORT_PARAM]);
  const direction = one(params[DIR_PARAM]);
  const filter = one(params[FILTER_PARAM]);
  return {
    column: isSortColumn(column) ? column : DEFAULT_VIEW.column,
    direction: direction === "asc" || direction === "desc" ? direction : DEFAULT_VIEW.direction,
    filter: isFilter(filter) ? filter : DEFAULT_VIEW.filter,
  };
}

/**
 * What pressing a column header means.
 *
 * The same column flips; a new one starts descending for a figure and ascending for the
 * symbol, which is what each is usually being asked. Lifted unchanged from the `useState`
 * this replaced, so the behaviour a reader is used to is the behaviour a test now covers.
 */
export function nextDirection(view: HoldingsView, column: SortColumn): SortDirection {
  if (view.column === column) return view.direction === "asc" ? "desc" : "asc";
  return column === "symbol" ? "asc" : "desc";
}

/**
 * The view as query parameters, defaults omitted.
 *
 * `account` is passed in rather than read from the view: the scope belongs to the shell
 * and is shared by every page, while these three are this page's own. Merging them into
 * one object would make the shell's switcher responsible for preserving a sort it knows
 * nothing about.
 */
export function viewQuery(scope: number | null, view: HoldingsView): string {
  const parts: string[] = [];
  if (scope !== null) parts.push(`account=${scope}`);
  if (view.column !== DEFAULT_VIEW.column) parts.push(`${SORT_PARAM}=${view.column}`);
  if (view.direction !== DEFAULT_VIEW.direction) parts.push(`${DIR_PARAM}=${view.direction}`);
  if (view.filter !== DEFAULT_VIEW.filter) parts.push(`${FILTER_PARAM}=${view.filter}`);
  return parts.length === 0 ? "" : `?${parts.join("&")}`;
}

export function viewHref(basePath: string, scope: number | null, view: HoldingsView): string {
  return basePath + viewQuery(scope, view);
}

/** Where a column header points: this column, with the direction a press would give it. */
export function sortHref(
  basePath: string,
  scope: number | null,
  view: HoldingsView,
  column: SortColumn,
): string {
  return viewHref(basePath, scope, {
    ...view,
    column,
    direction: nextDirection(view, column),
  });
}

/** Where a filter control points. The sort is carried, because it is a separate choice. */
export function filterHref(
  basePath: string,
  scope: number | null,
  view: HoldingsView,
  filter: Filter,
): string {
  return viewHref(basePath, scope, { ...view, filter });
}

/**
 * Whether a row survives the filter.
 *
 * `attention` is every row that is not `fresh` **including `no_fx_rate`**, which the page
 * spec's wording ("every non-`fresh` row") does not cover: that row's price is current, so
 * reading `freshness` alone would keep it out. It belongs in, because the filter's stated
 * purpose is "the fastest route to understanding a withheld total" and an unconvertible
 * position is exactly a cause of one. `rowState` is the five-state answer and is what this
 * asks, rather than the four-state wire field.
 *
 * `priced` is the complement of nothing -- it keeps the rows that have a figure, which is
 * not the same as the rows that have a price: a `no_fx_rate` row has a price and no figure.
 * So the two filters overlap on nothing and together they do not cover every row twice.
 */
export function keepsRow(row: PositionRow, filter: Filter): boolean {
  if (filter === "all") return true;
  if (filter === "priced") return row.market_value !== null;
  return rowState(row) !== "fresh";
}

/**
 * The rows a view shows, filtered then ordered.
 *
 * A copy, because `Array.prototype.sort` mutates and `portfolio.positions` is the fetched
 * response -- sorting it in place would reorder the object another block on the page reads.
 */
export function applyView(rows: readonly PositionRow[], view: HoldingsView): PositionRow[] {
  return rows.filter((row) => keepsRow(row, view.filter)).sort(compareRows(view.column, view.direction));
}
