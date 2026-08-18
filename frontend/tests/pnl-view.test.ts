import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { baseline, divergingWidth, largestMagnitude } from "../lib/money";
import { DEFAULT_RANGE, RANGES, isRange, parseRange, rangeHref } from "../lib/pnl-view";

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

describe("rangeHref", () => {
  it("writes nothing for the default range", () => {
    expect(rangeHref("/", null, DEFAULT_RANGE)).toBe("/");
  });

  it("writes the range and carries the scope", () => {
    expect(rangeHref("/", null, "1Y")).toBe("/?range=1Y");
    expect(rangeHref("/", 3, "1Y")).toBe("/?account=3&range=1Y");
    expect(rangeHref("/", 3, DEFAULT_RANGE)).toBe("/?account=3");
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
    // axis, not a line that happens to be high.
    const geometry = baseline(["100", "200"], 100, 50);
    expect(geometry).not.toBeNull();
    expect(geometry?.low).toBe("0.00");
    expect(geometry?.high).toBe("200.00");
    expect(geometry?.zeroY).toBe("50.00");
  });

  it("puts zero inside the domain when every value is below it", () => {
    const geometry = baseline(["-100", "-50"], 100, 50);
    expect(geometry?.high).toBe("0.00");
    expect(geometry?.zeroY).toBe("0.00");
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
