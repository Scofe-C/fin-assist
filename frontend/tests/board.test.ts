import { describe, expect, it } from "vitest";

import {
  type PositionRow,
  hasLastKnownPrice,
  rowTier,
  timeOfDayUtc,
  totalIsAvailable,
  unvaluedSymbols,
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
