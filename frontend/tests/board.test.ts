import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import {
  ALLOCATION_SLOTS,
  absentValueToken,
  allocation,
  anySimulated,
  asOfKind,
  asOfMix,
  bannerKey,
  compareRows,
  dateOnlyUtc,
  fxConversion,
  hasLastKnownPrice,
  pnlCell,
  pnlTone,
  ledgerTone,
  ledgerToneClass,
  pnlToneClass,
  priceAsOfLabel,
  rowIsGreyed,
  rowIsValued,
  rowState,
  scopeFromParam,
  scopeHref,
  shouldRefresh,
  simulatedSymbols,
  staleLabelKey,
  timeOfDayUtc,
  timestampUtc,
  totalIsAvailable,
  type Portfolio,
  type PositionRow,
  unvaluedSymbols,
  weightsWithheld,
} from "../lib/board";
import { MISSING, ageParts, barWidth, compareAmounts, fmtRate } from "../lib/money";

/**
 * The state decision is the only logic on the board, so it is the only thing here
 * worth a test. Everything else on that page is a string the backend produced.
 *
 * The case these tests exist for is the one that reads as impossible: a row whose
 * price is **fresh** and whose market value is nevertheless absent. That happens when
 * the instrument prices in a currency with no FX rate, and valuation refuses instead
 * of converting at 1.0. A state function that read `freshness` alone would render a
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
    // A real feed, so this row is not in `data_quality.simulated`.
    price_provider: "finnhub_ws",
    price_age_seconds: 12,
    freshness: "fresh",
    market_value: "1905",
    unrealized: "905",
    unrealized_pct: "0.905",
    weight: "0.5",
    cost_share: "0.5",
    unavailable_reason: null,
    // A base-currency holding, so no conversion. The default row is USD in a USD
    // portfolio and `fxConversion` must answer null for it.
    fx_rate: null,
    fx_rate_date: null,
    ...overrides,
  };
}

describe("rowState", () => {
  it("is fresh when the price is inside its threshold and the value is there", () => {
    expect(rowState(row())).toBe("fresh");
  });

  it("is stale when the value came from a price past its threshold", () => {
    expect(rowState(row({ freshness: "stale", unavailable_reason: "1847s old" }))).toBe("stale");
  });

  it("tells a dead feed from an instrument nobody streams", () => {
    // The distinction the whole state system exists for. `unavailable` had a price
    // and can print it; `missing` never had one and cannot. Collapsing them makes a
    // broken streamer look like an unstreamed symbol, and the fixes differ.
    expect(
      rowState(row({ freshness: "unavailable", market_value: null, price_age_seconds: 7200 })),
    ).toBe("unavailable");
    expect(
      rowState(
        row({
          freshness: "missing",
          price: null,
          price_as_of: null,
          price_source: null,
          price_age_seconds: null,
          market_value: null,
        }),
      ),
    ).toBe("missing");
  });

  it("names the rate as the cause when a usable price still yields no value", () => {
    // Reachable at two freshnesses, and both must land on the same state: the cause
    // is the missing rate, not the age. A branch keyed on `freshness` would call the
    // second of these `stale` and render a figure that does not exist.
    for (const freshness of ["fresh", "stale"]) {
      expect(
        rowState(
          row({
            freshness,
            currency: "HKD",
            market_value: null,
            unrealized: null,
            unavailable_reason: "no HKD/USD rate",
          }),
        ),
      ).toBe("no_fx_rate");
    }
  });

  it("never reads unavailable_reason, which a valued stale row also carries", () => {
    // `domain/valuation` sets that field on a successfully valued stale row, so it
    // is not an "unpriced" flag. A row with a reason AND a value is `stale`.
    const valuedButStale = row({
      freshness: "stale",
      unavailable_reason: "2847s old, past the 600s threshold for XNAS",
    });
    expect(rowState(valuedButStale)).toBe("stale");
    expect(rowIsValued(valuedButStale)).toBe(true);
  });
});

describe("rowIsGreyed", () => {
  it("greys for age and not for a missing rate", () => {
    // The two decisions are separate: a `no_fx_rate` row whose price arrived a second
    // ago is not old, and greying it would say it was.
    const freshNoRate = row({ freshness: "fresh", market_value: null, currency: "HKD" });
    expect(rowState(freshNoRate)).toBe("no_fx_rate");
    expect(rowIsGreyed(freshNoRate)).toBe(false);

    // ...but the same refusal on top of an old price is still old.
    expect(rowIsGreyed(row({ freshness: "stale", market_value: null, currency: "HKD" }))).toBe(true);
  });

  it("greys every state that is not fresh", () => {
    expect(rowIsGreyed(row())).toBe(false);
    expect(rowIsGreyed(row({ freshness: "stale" }))).toBe(true);
    expect(rowIsGreyed(row({ freshness: "unavailable", market_value: null }))).toBe(true);
    expect(rowIsGreyed(row({ freshness: "missing", price: null, market_value: null }))).toBe(true);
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
    data_quality: {
      coverage: `${rows.length}/${rows.length}`,
      stale: [],
      unresolved: [],
      simulated: [],
    },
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
      data_quality: { coverage: "1/2", stale: [], unresolved: [], simulated: [] },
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
    // string is the cheapest guard against someone adding a `Number` call to derive the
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


describe("ageParts", () => {
  it("keeps absence distinct from an age of zero", () => {
    // Zero is a real answer -- the price arrived this instant. Absence means there
    // was never a price to be the age of, which is a different row entirely.
    expect(ageParts(null)).toBeNull();
    expect(ageParts(undefined)).toBeNull();
    expect(ageParts(0)).toEqual({ n: "0", unit: "s" });
  });

  it("never rounds up across a unit boundary", () => {
    // 3599 is "59m", not "1h". A reader comparing an age against the 3600s
    // unavailable mark needs the printed number on the same side of that boundary as
    // the verdict, or the row appears to contradict its own state.
    expect(ageParts(59)).toEqual({ n: "59", unit: "s" });
    expect(ageParts(60)).toEqual({ n: "1", unit: "m" });
    expect(ageParts(3599)).toEqual({ n: "59", unit: "m" });
    expect(ageParts(3600)).toEqual({ n: "1", unit: "h" });
    expect(ageParts(86399)).toEqual({ n: "23", unit: "h" });
    expect(ageParts(86400)).toEqual({ n: "1", unit: "d" });
  });

  it("refuses a negative age rather than printing one", () => {
    // Clock skew between the provider and us. "-3s old" is not a thing to show a
    // reader, and null falls back to the em dash the rest of the row already uses.
    expect(ageParts(-3)).toBeNull();
  });
});

describe("compareAmounts", () => {
  it("orders amounts a float would call equal", () => {
    // The reason sorting may not go through the `Number` global: these two differ, and as
    // doubles they do not. A column sorted on floats would settle into an order
    // that is not an order, and nothing on screen would look wrong.
    expect(compareAmounts("0.1", "0.2")).toBe(-1);
    expect(compareAmounts("9007199254740993", "9007199254740992")).toBe(1);
    expect(compareAmounts("1.50", "1.5")).toBe(0);
  });
});

describe("compareRows", () => {
  const priced = (symbol: string, unrealized: string) =>
    row({ symbol, unrealized, market_value: "1000" });
  const noRate = row({ symbol: "BTCEUR", currency: "EUR", market_value: null, unrealized: null });
  const dead = row({ symbol: "MSFT", freshness: "unavailable", market_value: null, unrealized: null });
  const never = row({
    symbol: "SOLUSDT",
    freshness: "missing",
    price: null,
    price_as_of: null,
    price_source: null,
    price_age_seconds: null,
    market_value: null,
    unrealized: null,
  });

  const symbols = (rows: PositionRow[], direction: "asc" | "desc") =>
    [...rows].sort(compareRows("unrealized", direction)).map((r) => r.symbol);

  // **Deliberately in the reverse of the expected group order.** With the three
  // token rows fed in as no-rate/dead/never, `Array.sort` is stable and every one of
  // them compares equal on a null amount, so a comparator that did NO grouping at all
  // would emit them in that same order and the tail assertion below would pass. It
  // did: disabling `TAIL_ORDER` entirely left all 36 tests green, which is the
  // "passes for a reason unrelated to what it checks" shape this project has paid for
  // twice. Feeding them in backwards is what makes the grouping the only thing that
  // could produce the expected order.
  const all = [never, priced("AAPL", "-50"), dead, priced("NVDA", "900"), noRate];

  it("puts every token row after every figure, in both directions", () => {
    // Not "sorts as zero". An unpriced holding is not a flat one, and if it sorted
    // by value it would sit among the break-even rows ascending -- which reads as a
    // position that did nothing rather than one nobody could price.
    expect(symbols(all, "asc").slice(0, 2)).toEqual(["AAPL", "NVDA"]);
    expect(symbols(all, "desc").slice(0, 2)).toEqual(["NVDA", "AAPL"]);
  });

  it("keeps the tail grouped and in the same order whichever way the arrow points", () => {
    // Three different problems -- no rate, dead feed, never streamed -- so they are
    // three groups. Fixed order, so flipping the sort moves only the figures above;
    // a tail that reshuffled would look like data changing.
    const tail = ["BTCEUR", "MSFT", "SOLUSDT"];
    expect(symbols(all, "asc").slice(2)).toEqual(tail);
    expect(symbols(all, "desc").slice(2)).toEqual(tail);
  });

  it("sorts the figures themselves, which is the boring half", () => {
    // The half that a grouping bug would leave passing: assert it explicitly rather
    // than inferring it from the tail assertions above.
    expect(symbols([priced("A", "1"), priced("B", "3"), priced("C", "2")], "asc")).toEqual([
      "A",
      "C",
      "B",
    ]);
  });

  it("breaks a symbol tie on the exchange, because the symbol is not an identity", () => {
    // `instrument` is UNIQUE (exchange, display_symbol), so a dual-listed holding is
    // two rows sharing a symbol. Without the tiebreak their order is whatever the
    // sort happened to do.
    const hk = row({ symbol: "0700", exchange: "XHKG" });
    const sh = row({ symbol: "0700", exchange: "XSHG" });
    expect([sh, hk].sort(compareRows("symbol", "asc")).map((r) => r.exchange)).toEqual([
      "XHKG",
      "XSHG",
    ]);
  });
});

describe("asOfKind", () => {
  it("shows a time while the price is inside its threshold", () => {
    expect(asOfKind(row())).toBe("time");
  });

  it("shows an age once it is past one", () => {
    expect(asOfKind(row({ freshness: "stale", price_age_seconds: 2847 }))).toBe("age");
    expect(asOfKind(row({ freshness: "unavailable", price_age_seconds: 7200 }))).toBe("age");
  });

  it("dates a settled close instead of ageing it", () => {
    // A close is never `fresh`, so the age branch would catch it and print "62h old"
    // for every equity row all weekend -- true, and silent about whether anything is
    // wrong. The session is the information.
    expect(
      asOfKind(row({ freshness: "stale", price_source: "daily_close", price_age_seconds: 223200 })),
    ).toBe("date");
  });

  it("says nothing when no price ever arrived", () => {
    expect(
      asOfKind(row({ freshness: "missing", price: null, price_as_of: null, price_age_seconds: null })),
    ).toBe("none");
  });

  it("falls back to the timestamp rather than losing an old price's moment", () => {
    // An old price with no age still has a time, and printing neither would discard
    // something we were given.
    expect(asOfKind(row({ freshness: "stale", price_age_seconds: null }))).toBe("time");
  });
});

describe("pnlCell", () => {
  it("shows a figure whenever the row is valued", () => {
    expect(pnlCell(row())).toBe("figure");
    expect(pnlCell(row({ freshness: "stale" }))).toBe("figure");
  });

  it("does not collapse missing into unavailable", () => {
    // The one collapse the brief forbids by name, and the defect that shipped in the
    // component before this decision was pulled out where a test could reach it. A
    // dead feed and an instrument nobody streams are different problems.
    const dead = row({ freshness: "unavailable", market_value: null, unrealized: null });
    const never = row({
      freshness: "missing",
      price: null,
      price_as_of: null,
      price_source: null,
      price_age_seconds: null,
      market_value: null,
      unrealized: null,
    });

    expect(pnlCell(dead)).toBe("unavailable");
    // An em dash, not a token: the `no price` token in Last has already said it, and a
    // second token would claim two facts where there is one.
    expect(pnlCell(never)).toBe("none");
    expect(pnlCell(dead)).not.toBe(pnlCell(never));
  });

  it("names the rate when that is the cause", () => {
    expect(
      pnlCell(row({ currency: "HKD", market_value: null, unrealized: null })),
    ).toBe("no_fx_rate");
  });

  it("gives all four states a distinct answer", () => {
    // The boring half: four inputs, four outputs, no two alike. A future edit that
    // merged any pair would pass every assertion above except this one.
    const answers = [
      pnlCell(row()),
      pnlCell(row({ freshness: "unavailable", market_value: null })),
      pnlCell(row({ freshness: "missing", price: null, market_value: null })),
      pnlCell(row({ currency: "HKD", market_value: null })),
    ];
    expect(new Set(answers).size).toBe(4);
  });
});

describe("fxConversion", () => {
  it("reports the rate and its date for a converted row", () => {
    const note = fxConversion(
      row({ currency: "EUR", fx_rate: "1.1576", fx_rate_date: "2026-08-18" }),
    );
    expect(note).toEqual({ rate: "1.1576", date: "2026-08-18" });
  });

  it("answers null for a holding already in the base currency", () => {
    // The identity is not a rate anybody published, so there is nothing to show. A
    // `1` here would assert a conversion that did not happen.
    expect(fxConversion(row())).toBeNull();
  });

  it("answers null when the row could not be valued", () => {
    // Naming a rate beside a value that does not exist attaches a figure to nothing.
    expect(
      fxConversion(row({ freshness: "missing", market_value: null, price: null })),
    ).toBeNull();
  });

  it("needs both fields, because one without the other cannot be rendered", () => {
    // Neither half is useful alone: a rate with no date is undatable and a date with
    // no rate describes nothing. This guards a half-done wire change.
    expect(fxConversion(row({ fx_rate: "1.1576", fx_rate_date: null }))).toBeNull();
    expect(fxConversion(row({ fx_rate: null, fx_rate_date: "2026-08-18" }))).toBeNull();
  });
});

describe("fmtRate", () => {
  it("drops the trailing zeros the ratio domain stores", () => {
    expect(fmtRate("1.15760000")).toBe("1.1576");
  });

  it("keeps a small rate readable instead of rounding it to nothing", () => {
    // toFixed(4) would print 0.0067 and a smaller rate 0.0000, which is a rate
    // rounded into saying nothing. The plausible range spans four orders of
    // magnitude, so significant digits are the right unit.
    expect(fmtRate("0.00671234")).toBe("0.00671234");
    expect(fmtRate("0.000012345")).toBe("0.000012345");
  });

  it("does not append a currency, because a rate is not an amount of anything", () => {
    expect(fmtRate("1.1576")).not.toContain("USD");
  });

  it("answers null rather than a dash for an absent rate", () => {
    // The caller decides whether to render anything at all; an em dash here would
    // put a placeholder in a cell that should have no second line.
    expect(fmtRate(null)).toBeNull();
    expect(fmtRate(undefined)).toBeNull();
  });
});

describe("simulated provenance", () => {
  const fake = (symbols: string[], rows = [row({ symbol: "AAPL" })]) =>
    portfolioOf(rows, {
      data_quality: {
        coverage: `${rows.length}/${rows.length}`,
        stale: [],
        unresolved: [],
        simulated: symbols,
      },
    });

  it("reads the backend's list rather than re-deriving the allowlist", () => {
    // The judgement is `domain/types.MARKET_SOURCES`. A second copy here would be a
    // second producer of one fact, which is exactly how `data_quality.stale` came to
    // disagree with itself.
    expect(simulatedSymbols(fake(["AAPL", "BTCUSDT"]))).toEqual(new Set(["AAPL", "BTCUSDT"]));
  });

  it("says nothing when every price came from a market", () => {
    expect(anySimulated(fake([]))).toBe(false);
    expect(simulatedSymbols(fake([])).size).toBe(0);
  });

  it("flags the page when any single row is simulated", () => {
    // Half real and half fake is the case that actually occurs -- it is what the stack
    // produced the moment one feed was live and the other was not.
    expect(anySimulated(fake(["BTCUSDT"]))).toBe(true);
  });

  it("does not infer provenance from price_provider on the row", () => {
    // A row whose provider is a fixture but which the backend did not list must not be
    // flagged here, because that would mean this module had an opinion about the
    // allowlist. The wire is the authority.
    const p = fake([], [row({ symbol: "AAPL", price_provider: "replay" })]);
    expect(anySimulated(p)).toBe(false);
    expect(simulatedSymbols(p).has("AAPL")).toBe(false);
  });
});

describe("scopeHref", () => {
  it("keeps you on the page you are on", () => {
    // The defect: these were hard-coded to "/", so changing scope from /chat navigated to
    // the holdings table. Invisible while the switcher lived only on the board, and a real
    // bug the moment the nav rail put it on every page.
    expect(scopeHref("/chat", 2)).toBe("/chat?account=2");
    expect(scopeHref("/chat", null)).toBe("/chat");
    expect(scopeHref("/", 2)).toBe("/?account=2");
  });

  it("omits the parameter entirely for the combined view", () => {
    // Absence, not a value. `?account=` or `?account=all` would each be a string
    // `scopeFromParam` needs an opinion about, and the opinion would be "not an account" --
    // which is what leaving it out already says.
    expect(scopeHref("/", null)).toBe("/");
    expect(scopeHref("/", null)).not.toContain("account");
  });

  it("round-trips through scopeFromParam", () => {
    // The two halves have to agree, or a link the switcher renders marks a different
    // segment active than the one that was clicked.
    const accounts = [{ account_id: 2, name: "Retirement", kind: "retirement", base_currency: "USD" }];
    const href = scopeHref("/", 2);
    const param = new URL(href, "http://x").searchParams.get("account");
    expect(scopeFromParam(param ?? undefined, accounts)).toBe(2);
    expect(scopeFromParam(undefined, accounts)).toBeNull();
  });
});

describe("pnlTone: the direction of money, and when there is none", () => {
  // Extracted from a `signClass` local to HoldingsTable plus a second inline condition
  // beside it. The card layout needed the same answer, wrote its own, and put every
  // figure in --fg-stale -- so a fresh gain and a stale loss looked the same and the one
  // channel reserved for the direction of money carried nothing. Rendering it is what
  // found that, which is why the decision now lives somewhere a test can reach.
  it("colours a fresh gain up and a fresh loss down", () => {
    expect(pnlTone(row({ unrealized: "1200.00" }))).toBe("up");
    expect(pnlTone(row({ unrealized: "-1200.00" }))).toBe("down");
  });

  it("gives a stale row no direction at all, whichever way it went", () => {
    // Both signs, because the bug being guarded is a branch that ignores the sign and a
    // branch that ignores the freshness, and only testing both can tell them apart.
    const stale = { freshness: "stale", price_age_seconds: 2820 } as const;
    expect(pnlTone(row({ ...stale, unrealized: "1200.00" }))).toBe("stale");
    expect(pnlTone(row({ ...stale, unrealized: "-1200.00" }))).toBe("stale");
  });

  it("gives zero neither colour", () => {
    // A flat position must not read as a small win.
    expect(pnlTone(row({ unrealized: "0" }))).toBe("flat");
    expect(pnlTone(row({ unrealized: "0.00" }))).toBe("flat");
  });

  it("gives a row with no figure no colour", () => {
    expect(pnlTone(row({ unrealized: null, market_value: null, freshness: "missing" }))).toBe(
      "flat",
    );
  });

  it("maps each tone to one class, and the up and down classes differ", () => {
    // The mapping is the thing the two components share, so it is asserted rather than
    // assumed. Distinctness is the half that matters: a mapping returning one class for
    // both directions would satisfy every test above.
    expect(pnlToneClass(row({ unrealized: "1200.00" }))).toBe("text-fg-up");
    expect(pnlToneClass(row({ unrealized: "-1200.00" }))).toBe("text-fg-down");
    expect(pnlToneClass(row({ unrealized: "0" }))).toBe("");
    expect(
      pnlToneClass(row({ freshness: "stale", price_age_seconds: 2820, unrealized: "-5.00" })),
    ).toBe("text-fg-stale");
  });
});

describe("ledgerTone: the same channel for a figure no price can stale", () => {
  it("colours a realised gain up and a realised loss down", () => {
    expect(ledgerTone("1200.00", "USD")).toBe("up");
    expect(ledgerTone("-1200.00", "USD")).toBe("down");
  });

  it("keeps the direction on a row whose price is stale, which is where it differs", () => {
    // The whole reason this is not `pnlTone`. That one answers `stale` here, correctly,
    // because its figure came from the price. A realised figure is settled arithmetic over
    // the ledger, so a greyed row must not take its direction away -- and this assertion is
    // the one that fails if somebody "simplifies" the two functions into one.
    const stale = row({ freshness: "stale", price_age_seconds: 2820, realized_pnl: "-1200.00" });
    expect(pnlToneClass(stale)).toBe("text-fg-stale");
    expect(ledgerToneClass(stale.realized_pnl, stale.currency)).toBe("text-fg-down");
  });

  it("gives zero neither colour, at either spelling", () => {
    expect(ledgerTone("0", "USD")).toBe("flat");
    expect(ledgerTone("0.00", "USD")).toBe("flat");
  });

  it("gives an absent figure no colour rather than the colour for zero", () => {
    // Missing is not zero, in this channel too. The branch this guards compares the
    // formatted string against a sentinel, and `lib/board` has a second constant spelled
    // `MISSING` that means a `freshness` state -- reading that one makes this branch
    // unreachable and an absent figure comes out green.
    expect(ledgerTone(null, "USD")).toBe("flat");
    expect(ledgerToneClass(null, "USD")).toBe("");
  });

  it("maps up and down to two different classes", () => {
    expect(ledgerToneClass("1200.00", "USD")).toBe("text-fg-up");
    expect(ledgerToneClass("-1200.00", "USD")).toBe("text-fg-down");
    expect(ledgerToneClass("0", "USD")).toBe("");
  });
});

describe("allocation", () => {
  const slice = (symbol: string, share: string | null) =>
    ({ ...row({}), symbol, exchange: "XNAS", cost_share: share }) as PositionRow;

  it("orders descending and drops nothing that has a share", () => {
    const portfolio = {
      ...portfolioOf([slice("SMALL", "0.1"), slice("BIG", "0.6"), slice("MID", "0.3")]),
    };
    expect(allocation(portfolio)?.map((s) => s.symbol)).toEqual(["BIG", "MID", "SMALL"]);
  });

  it("withholds the whole block when any share is null, rather than showing the rest", () => {
    // The backend nulls every share together, so one null means the denominator is short.
    // Rendering the non-null rows would produce exactly the false statement it withheld the
    // field to prevent.
    const portfolio = portfolioOf([slice("A", "0.5"), slice("B", null)]);
    expect(allocation(portfolio)).toBeNull();
  });

  it("drops a zero share rather than drawing an invisible segment", () => {
    const portfolio = portfolioOf([slice("HELD", "1"), slice("CLOSED", "0")]);
    expect(allocation(portfolio)?.map((s) => s.symbol)).toEqual(["HELD"]);
  });

  it("answers null when every holding is closed", () => {
    // Not an empty bar: there is no composition, which is a different statement from a
    // composition of nothing.
    expect(allocation(portfolioOf([slice("CLOSED", "0")]))).toBeNull();
  });

  it("gives every holding its own slice while they fit the palette", () => {
    const rows = Array.from({ length: ALLOCATION_SLOTS }, (_, i) =>
      slice(`S${i}`, "0.1"),
    );
    const slices = allocation(portfolioOf(rows));
    expect(slices).toHaveLength(ALLOCATION_SLOTS);
    expect(slices?.every((s) => s.kind === "holding")).toBe(true);
  });

  it("folds the tail into one `other` slice once the palette runs out", () => {
    // A ninth holding is never a ninth hue: the validated palette stops at eight, so the
    // rest become one neutral segment that says how many it stands for.
    const rows = [
      slice("A", "0.2"),
      ...Array.from({ length: ALLOCATION_SLOTS + 2 }, (_, i) => slice(`S${i}`, "0.05")),
    ];
    const slices = allocation(portfolioOf(rows));
    expect(slices).toHaveLength(ALLOCATION_SLOTS + 1);
    const other = slices?.[ALLOCATION_SLOTS];
    expect(other?.kind).toBe("other");
    expect(other?.count).toBe(3);
    expect(other?.symbol).toBe("");
  });

  it("keeps the tail's share, so the bar still sums to the whole", () => {
    // The fold is a rename, not a truncation. Dropping the tail would shorten the bar and
    // nothing on screen would say a fifth of the portfolio had gone missing.
    const rows = [
      ...Array.from({ length: ALLOCATION_SLOTS }, (_, i) => slice(`S${i}`, "0.1")),
      slice("T1", "0.05"),
      slice("T2", "0.03"),
    ];
    const slices = allocation(portfolioOf(rows));
    expect(slices?.[ALLOCATION_SLOTS].share).toBe("0.08");
  });

  it("folds by share and not by the order the wire happened to use", () => {
    const rows = [
      slice("TINY", "0.01"),
      ...Array.from({ length: ALLOCATION_SLOTS }, (_, i) => slice(`S${i}`, "0.1")),
    ];
    const slices = allocation(portfolioOf(rows));
    expect(slices?.slice(0, ALLOCATION_SLOTS).map((s) => s.symbol)).not.toContain("TINY");
    expect(slices?.[ALLOCATION_SLOTS].count).toBe(1);
  });

  it("has the folded slice's label in both catalogues", () => {
    // The `other` slice is the only legend entry whose text is a sentence rather than a
    // symbol, so it is the only one a missing key would render as `board.allocation.other`.
    for (const locale of ["en", "zh"]) {
      const catalogue = JSON.parse(
        readFileSync(new URL(`../messages/${locale}.json`, import.meta.url), "utf8"),
      ) as Record<string, string>;
      expect(catalogue["board.allocation.other"], locale).toContain("{n}");
    }
  });

  it("compares shares as decimals and not as text", () => {
    // "0.9" sorts above "0.1" either way; "0.09" against "0.1" is what a string comparison
    // gets wrong, and it is a realistic pair of holdings.
    const portfolio = portfolioOf([slice("NINE", "0.09"), slice("TEN", "0.1")]);
    expect(allocation(portfolio)?.map((s) => s.symbol)).toEqual(["TEN", "NINE"]);
  });
});

describe("absentValueToken", () => {
  it("gives the three stateless renderings three different tokens", () => {
    // The collapse FRONTEND_BRIEF.md section 6 forbids by name. `unavailable` had a price and
    // it is too old to quote as current; `no_price` never had one; `no_fx_rate` has a current
    // price nothing can convert. Three different fixes, so three different tokens.
    const unavailable = absentValueToken(
      row({ freshness: "unavailable", market_value: null, unrealized: null }),
    );
    const missing = absentValueToken(
      row({ freshness: "missing", price: null, market_value: null, unrealized: null }),
    );
    const noFx = absentValueToken(row({ freshness: "fresh", market_value: null, unrealized: null }));

    expect(unavailable).toBe("unavailable");
    expect(missing).toBe("no_price");
    expect(noFx).toBe("no_fx_rate");
    expect(new Set([unavailable, missing, noFx]).size).toBe(3);
  });

  it("answers null when there is a figure, so nothing replaces one", () => {
    // The boring half, and the one that would have shipped a token over a real number. A
    // stale row has a value -- greyed, but present -- and a token in its place would say the
    // figure could not be computed when it could.
    expect(absentValueToken(row({ freshness: "fresh" }))).toBeNull();
    expect(absentValueToken(row({ freshness: "stale", price_age_seconds: 4000 }))).toBeNull();
  });

  it("never answers `age`, which is not a substitute for a missing figure", () => {
    // `age` qualifies a figure that is present. Returning it here would put an age where a
    // reader expects an amount.
    for (const freshness of ["fresh", "stale", "unavailable", "missing"]) {
      expect(absentValueToken(row({ freshness, market_value: null }))).not.toBe("age");
    }
  });
});

/**
 * The header's second line, and every way it could be wrong.
 *
 * The envelope itself is not tested here -- it is `portfolio.as_of`, a string the backend
 * produced. What is decided in this repository is whether that one instant is allowed to
 * stand alone, and the failure this exists for is the quiet one: a second line that is on
 * the screen every minute of every day says nothing, and one that names a newest price
 * from a set the header does not belong to is worse than none.
 */
describe("asOfMix", () => {
  const LIVE = "2026-08-25T02:32:11+00:00";
  const CLOSE = "2026-08-24T20:00:00+00:00";

  function closeRow(overrides: Partial<PositionRow> = {}): PositionRow {
    return row({
      symbol: "AAPL",
      price_source: "daily_close",
      price_as_of: CLOSE,
      price_age_seconds: 23_400,
      freshness: "stale",
      ...overrides,
    });
  }

  function liveRow(overrides: Partial<PositionRow> = {}): PositionRow {
    return row({ symbol: "BTCUSDT", price_as_of: LIVE, ...overrides });
  }

  it("is uniform when every contributing price is the same kind of answer", () => {
    // Two live ticks are two different instants and one kind of answer. Deciding on the
    // instants instead would put the second line on the screen for ever.
    const portfolio = portfolioOf(
      [liveRow(), liveRow({ symbol: "ETHUSDT", price_as_of: "2026-08-25T02:31:00+00:00" })],
      { as_of: "2026-08-25T02:31:00+00:00" },
    );
    expect(asOfMix(portfolio).kind).toBe("uniform");
  });

  it("is uniform for a portfolio priced entirely from settled closes", () => {
    const portfolio = portfolioOf([closeRow(), closeRow({ symbol: "MSFT" })], { as_of: CLOSE });
    expect(asOfMix(portfolio).kind).toBe("uniform");
  });

  it("is mixed when a live tick and a settled close are both marking positions", () => {
    const portfolio = portfolioOf([closeRow(), liveRow()], { as_of: CLOSE });
    expect(asOfMix(portfolio)).toEqual({ kind: "mixed", total: 2, newest: LIVE });
  });

  it("counts only the rows the backend's own reduction counted", () => {
    // A price with no market value never reached `min()`, so it is not in the set the
    // header names -- and a row that is older than the envelope proves it, because the
    // envelope would have been that row's if it had contributed.
    const portfolio = portfolioOf(
      [
        closeRow(),
        liveRow(),
        row({
          symbol: "6098.HK",
          price_as_of: "2026-08-20T08:00:00+00:00",
          market_value: null,
          unrealized: null,
        }),
      ],
      { as_of: CLOSE },
    );
    expect(asOfMix(portfolio)).toEqual({ kind: "mixed", total: 2, newest: LIVE });
  });

  it("is none when nothing was priced at all", () => {
    const portfolio = portfolioOf([
      row({ price: null, price_as_of: null, market_value: null, freshness: "missing" }),
    ]);
    expect(asOfMix(portfolio).kind).toBe("none");
  });

  it("says nothing rather than guess when a timestamp is not plainly UTC", () => {
    // `timeOfDayUtc` hands such a string back whole, so its lexical order against the
    // others is a guess -- and the guess would be published as the newest price we hold.
    const portfolio = portfolioOf([closeRow(), liveRow({ price_as_of: "2026-08-25T10:32:11+08:00" })], {
      as_of: CLOSE,
    });
    expect(asOfMix(portfolio).kind).toBe("uniform");
  });

  it("says nothing when the envelope is not the oldest row it can see", () => {
    // The two reductions can disagree -- a `market_value` going null between them is
    // enough -- and the disagreement renders as a header naming an instant that is not in
    // the set the second line counts. A fixture cannot fire in production; the branch can.
    const portfolio = portfolioOf([closeRow(), liveRow()], {
      as_of: "2026-08-19T20:00:00+00:00",
    });
    expect(asOfMix(portfolio).kind).toBe("uniform");
  });

  it("says nothing when the backend withheld the envelope", () => {
    const portfolio = portfolioOf([closeRow(), liveRow()], { as_of: null });
    expect(asOfMix(portfolio).kind).toBe("uniform");
  });

  it("keeps both of this unit's keys in both catalogues, with the same placeholders", () => {
    // A missing key renders as the key itself, and a placeholder only one catalogue has is
    // left verbatim on the page -- neither of which any type can catch.
    for (const locale of ["en", "zh"]) {
      const catalogue = JSON.parse(
        readFileSync(new URL(`../messages/${locale}.json`, import.meta.url), "utf8"),
      ) as Record<string, string>;
      for (const key of ["board.as_of.mixed", "holding.as_of"]) {
        expect(catalogue[key], `${locale} ${key}`).toBeTruthy();
      }
      expect([...catalogue["board.as_of.mixed"].matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort()).toEqual([
        "at",
        "total",
      ]);
      expect([...catalogue["holding.as_of"].matchAll(/\{(\w+)\}/g)].map((m) => m[1])).toEqual(["at"]);
    }
  });
});

describe("shouldRefresh", () => {
  it("refreshes a visible page nobody is typing into", () => {
    expect(shouldRefresh({ visible: true, typing: false })).toBe(true);
  });

  it("leaves a hidden tab alone", () => {
    // A dozen forgotten tabs would otherwise poll the API once a minute each, for a
    // reader who is not looking at any of them.
    expect(shouldRefresh({ visible: false, typing: false })).toBe(false);
  });

  it("never re-renders underneath somebody typing", () => {
    // `/holdings` and `/alerts` both carry forms. This is the data loss that cannot be
    // reported usefully: they typed, it went, and nothing recorded a failure.
    expect(shouldRefresh({ visible: true, typing: true })).toBe(false);
    expect(shouldRefresh({ visible: false, typing: true })).toBe(false);
  });
});
