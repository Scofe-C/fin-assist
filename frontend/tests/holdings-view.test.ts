import { describe, expect, it } from "vitest";

import type { PositionRow } from "../lib/board";
import {
  DEFAULT_VIEW,
  FILTERS,
  applyView,
  filterHref,
  keepsRow,
  nextDirection,
  parseView,
  sortHref,
  viewHref,
} from "../lib/holdings-view";

/**
 * The holdings page's view state, which is a URL rather than a `useState`.
 *
 * `vitest.config.ts` is node-only on purpose, so the reason this module exists is that a
 * sort living in a component is a decision no test can reach. These are the assertions that
 * were not possible before it moved.
 *
 * Written to fail in the boring direction as well as the interesting one, which is the
 * lesson Unit 10 paid for twice: a test that passes for a reason unrelated to what it checks
 * is worse than one that fails.
 */

function row(overrides: Partial<PositionRow>): PositionRow {
  return {
    symbol: "AAPL",
    exchange: "XNAS",
    currency: "USD",
    quantity: "10",
    avg_cost: "100.00",
    cost_basis: "1000.00",
    realized_pnl: "0",
    total_fees: "0",
    first_acquired: "2024-01-02",
    last_txn_date: "2024-01-02",
    price: "110.00",
    price_as_of: "2026-08-18T21:00:00+00:00",
    price_age_seconds: 5,
    price_source: "live",
    price_provider: "binance",
    freshness: "fresh",
    market_value: "1100.00",
    unrealized: "100.00",
    unrealized_pct: "0.1",
    weight: "1",
    fx_rate: null,
    fx_rate_date: null,
    unavailable_reason: null,
    ...overrides,
  } as PositionRow;
}

const FRESH = row({ symbol: "FRESH" });
const STALE = row({ symbol: "STALE", freshness: "stale", price_age_seconds: 2820 });
const UNAVAILABLE = row({
  symbol: "GONE",
  freshness: "unavailable",
  market_value: null,
  unrealized: null,
  unrealized_pct: null,
  weight: null,
});
const MISSING = row({
  symbol: "NOPRICE",
  freshness: "missing",
  price: null,
  price_as_of: null,
  price_age_seconds: null,
  market_value: null,
  unrealized: null,
  unrealized_pct: null,
  weight: null,
});
// Current price, no conversion: `freshness` says fresh and there is still no figure. This
// is the row that makes `rowState` a five-state answer rather than four.
const NO_FX = row({
  symbol: "NOFX",
  currency: "EUR",
  market_value: null,
  unrealized: null,
  unrealized_pct: null,
  weight: null,
});

describe("parseView", () => {
  it("answers the default view for an empty query", () => {
    expect(parseView({})).toEqual(DEFAULT_VIEW);
  });

  it("reads all three parameters", () => {
    expect(parseView({ sort: "symbol", dir: "asc", show: "attention" })).toEqual({
      column: "symbol",
      direction: "asc",
      filter: "attention",
    });
  });

  it("falls back per parameter rather than discarding the whole view", () => {
    // A typo in one place must not silently reset the other two, or a shared link degrades
    // in a way its sender cannot see.
    expect(parseView({ sort: "nonsense", dir: "asc", show: "priced" })).toEqual({
      column: DEFAULT_VIEW.column,
      direction: "asc",
      filter: "priced",
    });
  });

  it("takes the first of a repeated parameter", () => {
    expect(parseView({ sort: ["symbol", "price"] }).column).toBe("symbol");
  });
});

describe("nextDirection", () => {
  it("flips the column already sorted", () => {
    expect(nextDirection({ ...DEFAULT_VIEW, direction: "desc" }, "market_value")).toBe("asc");
    expect(nextDirection({ ...DEFAULT_VIEW, direction: "asc" }, "market_value")).toBe("desc");
  });

  it("starts a figure descending and the symbol ascending", () => {
    expect(nextDirection(DEFAULT_VIEW, "unrealized")).toBe("desc");
    expect(nextDirection(DEFAULT_VIEW, "symbol")).toBe("asc");
  });
});

describe("the query string", () => {
  it("writes nothing at all for the default view", () => {
    // The boring half, and the one that breaks: a default view has to produce a bare path,
    // or every reader's first link carries three redundant parameters.
    expect(viewHref("/holdings", null, DEFAULT_VIEW)).toBe("/holdings");
  });

  it("writes only what differs from the default", () => {
    expect(viewHref("/holdings", null, { ...DEFAULT_VIEW, filter: "priced" })).toBe(
      "/holdings?show=priced",
    );
    expect(viewHref("/holdings", null, { ...DEFAULT_VIEW, direction: "asc" })).toBe(
      "/holdings?dir=asc",
    );
  });

  it("carries the account scope first, and carries it beside the view", () => {
    expect(viewHref("/holdings", 3, { ...DEFAULT_VIEW, column: "symbol" })).toBe(
      "/holdings?account=3&sort=symbol",
    );
  });

  it("round-trips through parseView", () => {
    const view = { column: "price", direction: "asc", filter: "attention" } as const;
    const href = viewHref("/holdings", null, view);
    const query = Object.fromEntries(new URLSearchParams(href.split("?")[1]));
    expect(parseView(query)).toEqual(view);
  });
});

describe("sortHref", () => {
  it("points a fresh column at its own first direction", () => {
    expect(sortHref("/holdings", null, DEFAULT_VIEW, "symbol")).toBe(
      "/holdings?sort=symbol&dir=asc",
    );
  });

  it("points the active column at the other direction", () => {
    expect(sortHref("/holdings", null, DEFAULT_VIEW, "market_value")).toBe("/holdings?dir=asc");
  });

  it("keeps the filter, because a sort is not a filter", () => {
    const view = { ...DEFAULT_VIEW, filter: "attention" } as const;
    expect(sortHref("/holdings", null, view, "symbol")).toContain("show=attention");
  });
});

describe("filterHref", () => {
  it("keeps the sort, because a filter is not a sort", () => {
    const view = { column: "symbol", direction: "asc", filter: "all" } as const;
    const href = filterHref("/holdings", null, view, "priced");
    expect(href).toContain("sort=symbol");
    expect(href).toContain("dir=asc");
    expect(href).toContain("show=priced");
  });
});

describe("keepsRow", () => {
  it("keeps everything under all", () => {
    for (const row of [FRESH, STALE, UNAVAILABLE, MISSING, NO_FX]) {
      expect(keepsRow(row, "all")).toBe(true);
    }
  });

  it("keeps only the rows that have a figure under priced", () => {
    expect(keepsRow(FRESH, "priced")).toBe(true);
    // Stale is priced. Its figure is old, which is a display question and not this one.
    expect(keepsRow(STALE, "priced")).toBe(true);
    expect(keepsRow(UNAVAILABLE, "priced")).toBe(false);
    expect(keepsRow(MISSING, "priced")).toBe(false);
    // A price and no conversion: this is the row a `freshness`-only filter gets wrong.
    expect(keepsRow(NO_FX, "priced")).toBe(false);
  });

  it("selects every non-fresh row under attention, including the unconvertible one", () => {
    expect(keepsRow(FRESH, "attention")).toBe(false);
    expect(keepsRow(STALE, "attention")).toBe(true);
    expect(keepsRow(UNAVAILABLE, "attention")).toBe(true);
    expect(keepsRow(MISSING, "attention")).toBe(true);
    // `freshness` is "fresh" on this row, so reading the wire field would drop it -- and it
    // is exactly a cause of the withheld total the filter exists to explain.
    expect(NO_FX.freshness).toBe("fresh");
    expect(keepsRow(NO_FX, "attention")).toBe(true);
  });

  it("has a filter for every value the parser accepts", () => {
    // So a new filter cannot be added to the URL vocabulary without a predicate.
    for (const filter of FILTERS) {
      expect(typeof keepsRow(FRESH, filter)).toBe("boolean");
    }
  });
});

describe("applyView", () => {
  const rows = [MISSING, FRESH, UNAVAILABLE, STALE, NO_FX];

  it("filters and orders in that order", () => {
    const shown = applyView(rows, { ...DEFAULT_VIEW, filter: "priced" });
    expect(shown.map((r) => r.symbol)).toEqual(["FRESH", "STALE"]);
  });

  it("does not mutate the array it was given", () => {
    const before = rows.map((r) => r.symbol);
    applyView(rows, { ...DEFAULT_VIEW, column: "symbol", direction: "asc" });
    // The fetched response is read by other blocks on the page; sorting it in place would
    // reorder theirs too.
    expect(rows.map((r) => r.symbol)).toEqual(before);
  });

  it("tails the unpriced rows in both directions", () => {
    // Fed in an order where a stable sort would reproduce the expected tail by accident if
    // the grouping were disabled -- the mistake a previous sort test made and passed with.
    const desc = applyView(rows, DEFAULT_VIEW);
    const asc = applyView(rows, { ...DEFAULT_VIEW, direction: "asc" });
    const unpriced = new Set(["GONE", "NOPRICE", "NOFX"]);
    for (const ordered of [desc, asc]) {
      const tail = ordered.slice(-3).map((r) => r.symbol);
      expect(new Set(tail)).toEqual(unpriced);
    }
  });
});
