import { describe, expect, it } from "vitest";

import {
  type Portfolio,
  type PositionRow,
  bannerKey,
  dateOnlyUtc,
  hasLastKnownPrice,
  priceAsOfLabel,
  rowTier,
  timeOfDayUtc,
  timestampUtc,
  staleLabelKey,
  totalIsAvailable,
  unvaluedSymbols,
  weightsWithheld,
} from "../lib/board";
import { MISSING, barWidth } from "../lib/money";

/**
 * The tier decision is the only logic on the board, so it is the only thing here
 * worth a test. Everything else on that page is a string the backend produced.
 *
 * The case these tests exist for is the one that reads as impossible: a row whose
 * price is **fresh** and whose market value is nevertheless absent. That happens when
 * the instrument prices in a currency with no FX rate, and valuation refuses instead
 * of converting at 1.0. A tier function that read `freshness` alone would render a
 * price, a null market value, and no explanation.
 */
function row(overrides: Partial<PositionRow> = {}): PositionRow {
  return {
    symbol: "AAPL",
    exchange: "XNAS",
    currency: "USD",
    quantity: "10",
    avg_cost: "100",
    cost_basis: "1000",
    realized_pnl: "0",
    total_fees: "0",
    first_acquired: "2026-01-02",
    last_txn_date: "2026-06-01",
    price: "190.5",
    price_as_of: "2026-08-17T12:00:00+00:00",
    price_source: "live",
    freshness: "fresh",
    market_value: "1905",
    unrealized: "905",
    unrealized_pct: "0.905",
    weight: "0.5",
    unavailable_reason: null,
    ...overrides,
  };
}

describe("rowTier", () => {
  it("is priced when the price is fresh and the value is there", () => {
    expect(rowTier(row())).toBe("priced");
  });

  it("is stale when the value came from a price past its threshold", () => {
    expect(rowTier(row({ freshness: "stale", unavailable_reason: "1847s old" }))).toBe("stale");
  });

  it("is unvalued whenever there is no market value, whatever the freshness", () => {
    // The three shapes the backend can send, and the third is the one a
    // freshness-only rule would get wrong.
    expect(rowTier(row({ freshness: "missing", price: null, market_value: null }))).toBe("unvalued");
    expect(rowTier(row({ freshness: "unavailable", market_value: null }))).toBe("unvalued");
    expect(
      rowTier(
        row({
          freshness: "fresh",
          currency: "HKD",
          market_value: null,
          unavailable_reason: "no HKD/USD rate",
        }),
      ),
    ).toBe("unvalued");
  });
});

describe("hasLastKnownPrice", () => {
  it("separates a feed that died from an instrument nobody ever streamed", () => {
    // Rule 1's third tier prints the last known price. One of these can and one
    // cannot, and collapsing them makes a dead feed look like a missing instrument.
    expect(hasLastKnownPrice(row({ freshness: "unavailable", market_value: null }))).toBe(true);
    expect(hasLastKnownPrice(row({ price: null, price_as_of: null, market_value: null }))).toBe(
      false,
    );
  });
});

function portfolioOf(rows: PositionRow[], overrides: Partial<Portfolio> = {}): Portfolio {
  return {
    as_of: null,
    data_quality: { coverage: `${rows.length}/${rows.length}`, stale: [], unresolved: [] },
    base_currency: "USD",
    coverage_by_cost: "1",
    total_value: "1000",
    total_cost: "1000",
    total_unrealized: "0",
    total_realized: "0",
    total_fees: "0",
    positions: rows,
    ...overrides,
  };
}

describe("weightsWithheld", () => {
  it("is true when a partly priced portfolio withholds every weight", () => {
    const portfolio = portfolioOf(
      [row({ weight: null }), row({ symbol: "BTCUSDT", market_value: null, weight: null })],
      { total_value: null },
    );
    expect(weightsWithheld(portfolio)).toBe(true);
  });

  it("is true for a closed ledger, where the total exists and is zero", () => {
    // The second cause, and the one `total_value === null` misses. Every position sold
    // to zero is fully valued -- nothing excluded, total "0", no banner -- and
    // `_with_weights` still returns every weight untouched, because there is no value
    // to take a share of. Without this branch the weight column is all em dashes with
    // nothing saying why, which is the exact defect the partial case had.
    const closed = row({ quantity: "0", market_value: "0", unrealized: "0", weight: null });
    const portfolio = portfolioOf([closed], { total_value: "0" });

    expect(totalIsAvailable(portfolio)).toBe(true);
    expect(unvaluedSymbols(portfolio)).toEqual([]);
    expect(weightsWithheld(portfolio)).toBe(true);
  });

  it("is false when a weight column has real weights in it", () => {
    // `some` rather than `every` would fire here: a closed position that is also
    // unpriced keeps a null weight beside neighbours that have real ones, and a
    // portfolio with a weight column is not one whose weights were withheld.
    const portfolio = portfolioOf([
      row({ weight: "0.7" }),
      row({ symbol: "CLOSED", quantity: "0", market_value: null, weight: null }),
    ]);
    expect(weightsWithheld(portfolio)).toBe(false);
  });

  it("is false for an empty ledger, which has its own rendering", () => {
    expect(weightsWithheld(portfolioOf([]))).toBe(false);
  });
});

describe("unvaluedSymbols", () => {
  it("names the rows the banner is about, without parsing the count string", () => {
    const portfolio = {
      as_of: null,
      data_quality: { coverage: "1/2", stale: [], unresolved: [] },
      base_currency: "USD",
      coverage_by_cost: "0.77",
      total_value: null,
      total_cost: "1300",
      total_unrealized: null,
      total_realized: "0",
      total_fees: "0",
      positions: [row(), row({ symbol: "BTCUSDT", market_value: null })],
    };

    expect(unvaluedSymbols(portfolio)).toEqual(["BTCUSDT"]);
    expect(totalIsAvailable(portfolio)).toBe(false);
    // The count string is never read as a number anywhere. Asserting it stays a
    // string is the cheapest guard against someone adding a Number() to derive the
    // same fact the rows already carry.
    expect(typeof portfolio.data_quality.coverage).toBe("string");
  });
});

describe("bannerKey", () => {
  it("quotes a percentage when the cost basis can be stated", () => {
    expect(bannerKey(portfolioOf([row({ market_value: null })]))).toBe("board.banner");
  });

  it("switches sentence when coverage itself is unknown", () => {
    // A holding priced in a currency with no rate is unpriced *and* missing from
    // total_cost, so the backend sends null rather than a ratio it knows is wrong.
    // The other sentence's grammar promises a figure, and fmtPct would fill the gap
    // with an em dash.
    const portfolio = portfolioOf([row({ market_value: null })], { coverage_by_cost: null });
    expect(bannerKey(portfolio)).toBe("board.banner.no_coverage");
  });
});

describe("timeOfDayUtc", () => {
  it("trims a UTC timestamp to a readable time", () => {
    expect(timeOfDayUtc("2026-08-17T17:02:25.128000+00:00")).toBe("17:02:25Z");
    expect(timeOfDayUtc("2026-08-17T17:02:25+00:00")).toBe("17:02:25Z");
    expect(timeOfDayUtc("2026-08-17T17:02:25Z")).toBe("17:02:25Z");
  });

  it("returns anything that is not plainly UTC whole", () => {
    // A long correct string beats a short wrong one: trimming an offset timestamp
    // would print 17:02 for a moment that is 09:02 UTC, and nothing on the page
    // would look wrong.
    expect(timeOfDayUtc("2026-08-17T17:02:25-08:00")).toBe("2026-08-17T17:02:25-08:00");
    expect(timeOfDayUtc("not a timestamp")).toBe("not a timestamp");
  });
});

describe("barWidth", () => {
  it("scales a ratio to a CSS percentage", () => {
    expect(barWidth("0.5")).toBe("50.0%");
    expect(barWidth("0.006")).toBe("0.6%");
    expect(barWidth("1")).toBe("100.0%");
  });

  it("returns null rather than a zero-width bar for an absent weight", () => {
    // A 0% bar and a missing weight look identical, and the backend nulls every
    // weight when coverage is incomplete precisely because a share of a partial
    // total is a false statement.
    expect(barWidth(null)).toBe(null);
    expect(barWidth("")).toBe(null);
    expect(barWidth("0")).toBe("0.0%");
    expect(barWidth("0")).not.toBe(barWidth(null));
    // And what the component renders in that case is visibly not a bar.
    expect(MISSING).not.toBe("");
  });

  it("clamps rather than breaking the layout", () => {
    expect(barWidth("2")).toBe("100.0%");
    expect(barWidth("-0.3")).toBe("0%");
  });
});

describe("staleLabelKey", () => {
  it("says which kind of not-live a greyed row is", () => {
    // Since the fourth pricing tier landed, most rows are close-priced whenever
    // the market is shut. Labelling a settled close "stale" trains a reader to
    // ignore the label, which is the one that matters on the rows that are late.
    expect(staleLabelKey(row({ price_source: "daily_close", freshness: "stale" }))).toBe(
      "board.source.daily_close",
    );
    expect(staleLabelKey(row({ price_source: "last_bar", freshness: "stale" }))).toBe(
      "board.source.last_bar",
    );
  });

  it("falls back to the generic label rather than a missing key", () => {
    // A new entry in domain/types.PRICE_SOURCES should read unspecific here, not
    // render the key itself into the page.
    expect(staleLabelKey(row({ price_source: "something_new" }))).toBe("board.stale");
    expect(staleLabelKey(row({ price_source: null }))).toBe("board.stale");
  });
});

describe("priceAsOfLabel", () => {
  it("dates a settled close instead of timing it", () => {
    // 23:59:59Z on a Monday morning is indistinguishable from a price 30 seconds
    // old. What a reader needs from a close is which session it is.
    const row_ = row({ price_source: "daily_close", price_as_of: "2026-08-17T23:59:59+00:00" });
    expect(priceAsOfLabel(row_)).toBe("2026-08-17");
  });

  it("keeps the time of day for a price that has one", () => {
    const row_ = row({ price_source: "live", price_as_of: "2026-08-17T17:02:25.128000+00:00" });
    expect(priceAsOfLabel(row_)).toBe("17:02:25Z");
  });

  it("returns null rather than an em dash, so money.ts owns how absence renders", () => {
    expect(priceAsOfLabel(row({ price_as_of: null }))).toBe(null);
  });

  it("returns a non-ISO string whole, like the two readers it is built on", () => {
    expect(dateOnlyUtc("not-a-timestamp")).toBe("not-a-timestamp");
  });
});

describe("timestampUtc", () => {
  it("carries the date, because the portfolio as_of has no source beside it", () => {
    expect(timestampUtc("2026-08-17T23:59:59+00:00")).toBe("2026-08-17 23:59:59Z");
  });

  it("leaves something it cannot read alone rather than gluing two fallbacks together", () => {
    expect(timestampUtc("2026-08-17T23:59:59+08:00")).toBe("2026-08-17T23:59:59+08:00");
  });
});

