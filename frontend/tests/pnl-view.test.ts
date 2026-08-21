import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type { components } from "../lib/api-types";
import { baseline, divergingWidth, largestMagnitude } from "../lib/money";
import {
  DEFAULT_RANGE,
  PERMANENTLY_UNAVAILABLE,
  RANGES,
  UNAVAILABLE_KINDS,
  isMinuteResolution,
  isRange,
  parseRange,
  parseSymbol,
  pnlHref,
  showsContribution,
  unavailableKey,
  windowKey,
  withheldKey,
} from "../lib/pnl-view";

/**
 * The P&L block's two pure halves: which window is in force, and the geometry of the line.
 *
 * The geometry lives in `lib/money.ts` because a coordinate out of a decimal string is a
 * number, and these assertions are the reason that placement is testable at all --
 * `vitest.config.ts` is node-only, so an SVG built inside a component could not be checked.
 */

describe("parseRange", () => {
  it("defaults with no parameter", () => {
    expect(parseRange({})).toBe(DEFAULT_RANGE);
  });

  it("reads a known range and falls back on an unknown one", () => {
    expect(parseRange({ range: "1Y" })).toBe("1Y");
    expect(parseRange({ range: "3Y" })).toBe(DEFAULT_RANGE);
  });

  it("accepts the two ranges the backend refuses, because the control must offer them", () => {
    // An unavailable segment is a live control that answers with a reason. Dropping these
    // from the vocabulary would make the page unable to render the refusal at all.
    expect(isRange("1H")).toBe(true);
    expect(parseRange({ range: "1H" })).toBe("1H");
  });

  it("takes the first of a repeated parameter", () => {
    expect(parseRange({ range: ["1W", "1Y"] })).toBe("1W");
  });
});

describe("pnlHref", () => {
  it("writes nothing for the default range", () => {
    expect(pnlHref("/", null, DEFAULT_RANGE)).toBe("/");
  });

  it("writes the range and carries the scope", () => {
    expect(pnlHref("/", null, "1Y")).toBe("/?range=1Y");
    expect(pnlHref("/", 3, "1Y")).toBe("/?account=3&range=1Y");
    expect(pnlHref("/", 3, DEFAULT_RANGE)).toBe("/?account=3");
  });

  it("carries the subject beside the other two, in one fixed order", () => {
    // Shell, then subject, then presentation. The order is asserted because two controls
    // build these and a reader comparing two URLs should not have to sort the parameters.
    expect(pnlHref("/", 3, "1Y", "AAPL")).toBe("/?account=3&symbol=AAPL&range=1Y");
    expect(pnlHref("/", null, DEFAULT_RANGE, "AAPL")).toBe("/?symbol=AAPL");
  });

  it("keeps the subject when the range changes, and the range when the subject does", () => {
    // The defect this prevents is the one the Ask rail already paid for: a control that
    // resets another dimension silently changes what the figures are about. Here it would
    // be worse than losing a preference -- pressing `1Y` while looking at NVDA would
    // relabel the line as the whole portfolio with nothing on screen saying so.
    expect(pnlHref("/", 2, "1W", "NVDA")).toContain("symbol=NVDA");
    expect(pnlHref("/", 2, "1W", "NVDA")).toContain("range=1W");
    expect(pnlHref("/", 2, "1W", "NVDA")).toContain("account=2");
  });

  it("escapes a symbol rather than pasting it into a query string", () => {
    // `instrument.display_symbol` holds `6098.HK` today and nothing stops a later one
    // carrying a character with meaning in a URL.
    expect(pnlHref("/", null, DEFAULT_RANGE, "A&B")).toBe("/?symbol=A%26B");
  });
});

describe("parseSymbol", () => {
  it("is null with no parameter, and null for an empty one", () => {
    expect(parseSymbol({})).toBeNull();
    // `?symbol=` is a parameter carrying no scope, which is the portfolio. Passing `""`
    // to the backend would earn a refusal about nothing.
    expect(parseSymbol({ symbol: "" })).toBeNull();
    expect(parseSymbol({ symbol: "   " })).toBeNull();
  });

  it("does NOT validate against a known set, unlike parseRange", () => {
    // The asymmetry is the design and this is the assertion that pins it. A range is a
    // preference, so an unknown one falls back to the default. A scope is what the figures
    // are about, so an unknown one is passed through for the backend to refuse **by name**
    // -- it distinguishes "never existed" from "held in another account", and the frontend
    // cannot. Falling back here would draw the whole portfolio under a heading naming one
    // holding, which is the one outcome worse than an error.
    expect(parseSymbol({ symbol: "NOT-A-SYMBOL" })).toBe("NOT-A-SYMBOL");
    expect(parseRange({ range: "NOT-A-RANGE" })).toBe(DEFAULT_RANGE);
  });

  it("takes the first of a repeated parameter, like parseRange", () => {
    expect(parseSymbol({ symbol: ["AAPL", "MSFT"] })).toBe("AAPL");
  });
});

type Pnl = components["schemas"]["PnlOut"];

// Typed against the generated wire shape rather than cast, so a field added to `PnlOut`
// fails this fixture instead of being silently absent from it. Shared by the three describe
// blocks below.
const pnl = (over: Partial<Pnl>): Pnl => ({
  range: "1M",
  symbol: null,
  resolution: "daily",
  available: true,
  unavailable_kind: null,
  unavailable_reason: null,
  base_currency: "USD",
  start: "2026-07-18",
  end: "2026-08-17",
  withheld_days: 0,
  incomplete: [],
  points: [],
  contributions: [{ symbol: "AAPL", exchange: "XNAS", amount: "-10", held_at_start: true }],
  ...over,
});

describe("showsContribution", () => {
  it("renders for the portfolio", () => {
    expect(showsContribution(pnl({}))).toBe(true);
  });

  it("is hidden for a single instrument, because that bar is a tautology", () => {
    // Scoped to one holding it contributed the whole change by construction: one full-width
    // bar whose figure equals the line's. A reader would read the agreement of two blocks
    // as corroboration when it is an identity.
    expect(showsContribution(pnl({ symbol: "AAPL" }))).toBe(false);
  });

  it("is hidden when the window itself was withheld, or when nothing contributed", () => {
    expect(showsContribution(pnl({ available: false }))).toBe(false);
    expect(showsContribution(pnl({ contributions: [] }))).toBe(false);
  });
});

describe("resolution", () => {
  const daily = pnl({});
  const minute = pnl({ resolution: "minute" });

  it("reads the backend's word rather than inferring it from the range", () => {
    // The same rule `unavailableKey` follows. A client deriving the resolution from
    // `range === "1D"` would be re-deriving a backend decision in the UI, and would be wrong
    // the first time a second intraday range exists.
    expect(isMinuteResolution(minute)).toBe(true);
    expect(isMinuteResolution(daily)).toBe(false);
    expect(isMinuteResolution(pnl({ range: "1D" }))).toBe(false);
  });

  it("labels a single session differently from a window", () => {
    // `1D` has start === end, so the window phrasing reads "2026-08-17 to 2026-08-17" --
    // true, and it reads like a bug.
    expect(windowKey(minute)).not.toBe(windowKey(daily));
  });

  it("counts withheld minutes as minutes, not as days", () => {
    expect(withheldKey(minute)).not.toBe(withheldKey(daily));
  });
});

describe("PERMANENTLY_UNAVAILABLE", () => {
  it("holds 1H and NOT 1D, because only one of them is refused by design", () => {
    // The assertion that would have caught the stale version of this list. `1D` was in it
    // until Unit 22 gave it minute bars to answer from; leaving it there would dash a working
    // control and assert a limitation that no longer holds.
    expect(PERMANENTLY_UNAVAILABLE["1H"]).toBeTruthy();
    expect(PERMANENTLY_UNAVAILABLE["1D"]).toBeUndefined();
  });

  it("names only ranges the control actually offers", () => {
    for (const value of Object.keys(PERMANENTLY_UNAVAILABLE)) {
      expect(isRange(value), value).toBe(true);
    }
  });
});

describe("unavailableKey", () => {
  it("gives 1H and 1D different sentences", () => {
    // The collapse this replaced: one shared `pnl.unavailable.intraday`, which told a
    // reader "not collected yet" about a refusal no backfill can lift. `1D` needs minute
    // bars that Alpaca serves; `1H` needs a market trading in the hour, and a portfolio
    // holding a 24-hour pair and a US equity cannot have one for both.
    expect(unavailableKey("intraday_hour")).not.toBe(unavailableKey("intraday_session"));
  });

  it("gives a missing instrument and one held elsewhere different sentences", () => {
    // Telling somebody who narrowed to one account that their holding does not exist sends
    // them to look for a data defect instead of at the account switcher.
    expect(unavailableKey("unknown_symbol")).not.toBe(unavailableKey("not_held_in_scope"));
  });

  it("falls back to a generic sentence rather than rendering a key", () => {
    // A message key on the page is worse than a vaguer sentence. The catalogue test below
    // is where an unknown kind is supposed to fail loudly.
    expect(unavailableKey("something_new")).toBe("pnl.unavailable.body");
    expect(unavailableKey(null)).toBe("pnl.unavailable.body");
  });

  it("names a distinct key for every kind, so no two collapse", () => {
    const keys = UNAVAILABLE_KINDS.map(unavailableKey);
    expect(new Set(keys).size).toBe(UNAVAILABLE_KINDS.length);
  });
});

describe("the catalogue covers every range", () => {
  const messages = (locale: string) =>
    JSON.parse(
      readFileSync(join(process.cwd(), "messages", `${locale}.json`), "utf8")
    ) as Record<string, string>;

  it("has a label for each one in both locales", () => {
    // The control renders `pnl.range.${value}`, and a missing key renders as the key --
    // visible, greppable, and not something to find by looking at the page.
    for (const locale of ["en", "zh"]) {
      const catalogue = messages(locale);
      for (const range of RANGES) {
        expect(catalogue[`pnl.range.${range}`], `${locale} ${range}`).toBeTruthy();
      }
    }
  });

  it("has a sentence for every refusal kind, in both locales", () => {
    // This is where a kind added to the backend's closed set has to be noticed. The
    // fallback in `unavailableKey` keeps a key off the page at runtime, which means a new
    // kind would otherwise ship as a vague sentence nobody meant to write -- so the
    // loudness lives here rather than there.
    for (const locale of ["en", "zh"]) {
      const catalogue = messages(locale);
      for (const kind of UNAVAILABLE_KINDS) {
        expect(catalogue[unavailableKey(kind)], `${locale} ${kind}`).toBeTruthy();
      }
      expect(catalogue["pnl.unavailable.body"], `${locale} fallback`).toBeTruthy();
      expect(catalogue["pnl.subject.label"], locale).toBeTruthy();
      expect(catalogue["pnl.subject.all"], locale).toBeTruthy();
      // Both resolutions' labels, and the caveat only the minute one renders.
      for (const key of ["pnl.window", "pnl.session", "pnl.withheld", "pnl.withheld.minutes", "pnl.minute.note"]) {
        expect(catalogue[key], `${locale} ${key}`).toBeTruthy();
      }
    }
  });

  it("keeps the {symbol} placeholder on the two sentences that name one", () => {
    // A refusal about a scope that does not say which scope is a refusal a reader cannot
    // act on. `check_message_catalogues.py` guards that the two locales agree on
    // placeholders; this guards that the placeholder is there at all.
    for (const locale of ["en", "zh"]) {
      const catalogue = messages(locale);
      for (const kind of ["unknown_symbol", "not_held_in_scope"]) {
        expect(catalogue[unavailableKey(kind)], `${locale} ${kind}`).toContain("{symbol}");
      }
    }
  });
});

describe("baseline", () => {
  it("needs at least two points", () => {
    expect(baseline([], 100, 50)).toBeNull();
    // One observation is not a series, and a straight line through it would read as a flat
    // window rather than as a single measurement.
    expect(baseline(["1"], 100, 50)).toBeNull();
  });

  it("throws on a malformed value rather than skipping it or drawing it", () => {
    // Two wrong answers avoided at once. Skipping the point would shift every later x
    // coordinate, drawing a line that does not correspond to the dates under it; treating
    // it as zero would draw a crash. A figure our own backend serialized wrongly is a
    // defect, and this module fails loudly on one -- `fmtMoney` behaves the same way, while
    // *absence* is a rendering rather than an error.
    expect(() => baseline(["1", "oops", "3"], 100, 50)).toThrow();
  });

  it("puts zero inside the domain even when every value is above it", () => {
    // The baseline is the point of a baseline chart: a month of gains is a band above the
    // axis, not a line that happens to be high. `zeroY` is the evidence -- at the bottom
    // edge of a 50px box, so the axis is on screen -- and it is the right assertion,
    // because the reported extremes are about the series rather than the drawing.
    const geometry = baseline(["100", "200"], 100, 50);
    expect(geometry).not.toBeNull();
    expect(geometry?.zeroY).toBe("50.00");
    expect(geometry?.low).toBe("100.00");
    expect(geometry?.high).toBe("200.00");
  });

  it("puts zero inside the domain when every value is below it", () => {
    const geometry = baseline(["-100", "-50"], 100, 50);
    expect(geometry?.zeroY).toBe("0.00");
    expect(geometry?.high).toBe("-50.00");
    expect(geometry?.low).toBe("-100.00");
  });

  it("reports the series extremes and never the padded end of the axis", () => {
    // The defect, pinned. `low` and `high` are printed under the words "low" and "high",
    // so the padded end is a figure on screen that no measurement produced: this reported
    // `low 0.00 USD` for a month whose smallest unrealised P&L was 36,126.71.
    const geometry = baseline(["36126.71", "44345.27"], 100, 50);
    expect(geometry?.low).toBe("36126.71");
    expect(geometry?.high).toBe("44345.27");
    // And the padding still happened, which is why the two cannot be the same value.
    expect(geometry?.zeroY).toBe("50.00");
  });

  it("reports one value twice for a flat series rather than zero and the value", () => {
    // A month that did not move is not a month whose low was zero.
    const geometry = baseline(["500", "500"], 100, 50);
    expect(geometry?.low).toBe("500.00");
    expect(geometry?.high).toBe("500.00");
  });

  it("spans the full width and inverts the y axis", () => {
    const geometry = baseline(["0", "100"], 100, 50);
    // First point at x=0, last at x=width; the larger value is nearer the top, which in SVG
    // is a *smaller* y.
    expect(geometry?.path).toBe("M0.00,50.00L100.00,0.00");
  });

  it("draws an unmoved gain as a flat band above the axis", () => {
    // Not down the middle: forcing zero into the domain gives this series a span, so the
    // line sits at the top and the axis at the bottom. That is the reading a baseline chart
    // is for -- "up this much, all window" rather than "flat".
    const geometry = baseline(["7", "7", "7"], 100, 50);
    expect(geometry?.path).toBe("M0.00,0.00L50.00,0.00L100.00,0.00");
    expect(geometry?.zeroY).toBe("50.00");
  });

  it("has no span only when every value is zero, and then draws down the middle", () => {
    // The one case with nothing to scale by, and it is a real one: a portfolio bought today
    // is exactly at its cost basis every day so far. Dividing by a zero span is the bug this
    // branch exists to avoid; drawing on the axis is the honest picture.
    const geometry = baseline(["0", "0"], 100, 50);
    expect(geometry?.path).toBe("M0.00,25.00L100.00,25.00");
    expect(geometry?.zeroY).toBe("25.00");
  });

  it("closes both areas onto the axis", () => {
    const geometry = baseline(["-10", "10"], 100, 50);
    expect(geometry?.areaAbove.startsWith("M0.00,25.00")).toBe(true);
    expect(geometry?.areaAbove.endsWith("Z")).toBe(true);
    // One shape, clipped twice by the component: splitting it here would mean interpolating
    // where the line crosses zero, and an interpolated crossing is a value nobody measured.
    expect(geometry?.areaAbove).toBe(geometry?.areaBelow);
  });
});

describe("divergingWidth", () => {
  it("measures against the largest magnitude, so a loss and a gain of one size match", () => {
    expect(divergingWidth("-100", "100")).toBe("100.0%");
    expect(divergingWidth("50", "100")).toBe("50.0%");
  });

  it("is null rather than zero when there is no denominator", () => {
    // A zero-width bar reads as a contribution of nothing, which is a different claim.
    expect(divergingWidth("5", "0")).toBeNull();
  });

  it("throws on a malformed amount, like the rest of this module", () => {
    expect(() => divergingWidth("oops", "100")).toThrow();
  });

  it("clamps rather than overflowing its track", () => {
    expect(divergingWidth("200", "100")).toBe("100.0%");
  });
});

describe("largestMagnitude", () => {
  it("ignores the sign", () => {
    expect(largestMagnitude(["10", "-300", "20"])).toBe("300");
  });

  it("is null for an empty set", () => {
    expect(largestMagnitude([])).toBeNull();
  });
});
