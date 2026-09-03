import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  MAIN_INSET_PX,
  NAV_RAIL_PX,
  RAIL_COOKIE,
  RAIL_DEFAULT_PX,
  RAIL_MAX_PX,
  RAIL_MIN_PX,
  RAIL_STEP_PX,
  SECTION_INSET_PX,
  SHED_TIER_FITS_FROM_PX,
  SHELL_CHROME_PX,
  clampRailWidth,
  contentWidthAt,
  narrowestViewportFor,
  railWidthFrom,
  storedRailWidth,
} from "../lib/rail-width";
import { TIER_FULL_PX, TIER_TABLE_PX } from "../lib/table-widths";

/**
 * The chat rail's width, and the shell arithmetic that used to live in a comment.
 *
 * The defect this file exists for is not a wrong number, it is a number in a place where
 * being wrong is free: `tests/table-widths.test.ts` subtracted a 320px rail from the
 * viewport for as long as the rail was 420, and passed, because the error made its bound
 * looser. So the assertions below are mostly about **derivation** -- that the figures come
 * from the constant the shell actually renders -- rather than about the values.
 *
 * The two live measurements they are checked against, from
 * `measure_layout.py --url http://127.0.0.1:3100/holdings`:
 *
 * ```
 * 1280px  main=728 aside=420   table 731px in 670px
 * 1440px  main=888 aside=420   table 830px in 830px
 * 1340px  aside=420            table 731px in 730px
 * 1341px  aside=420            table 731px in 731px
 * 1440px  aside=560            table 731px in 690px   (--cookie rail-width=560)
 * ```
 */

const MESSAGES = ["en", "zh"].map((locale) => ({
  locale,
  keys: new Set(
    Object.keys(
      JSON.parse(
        readFileSync(join(__dirname, "..", "messages", `${locale}.json`), "utf8"),
      ) as Record<string, string>,
    ),
  ),
}));

describe("the shell arithmetic", () => {
  it("agrees with what the browser measured, at both widths", () => {
    // The whole point of the module. These two came off the running stack, and if the
    // subtraction below stops matching them one of the two is wrong -- which is exactly
    // the state this file found and could not previously have detected.
    expect(contentWidthAt(1280, RAIL_DEFAULT_PX)).toBe(670);
    expect(contentWidthAt(1440, RAIL_DEFAULT_PX)).toBe(830);
    // And at a width nobody ships: a stored cookie of 560 renders `aside=560` and a
    // 690px container, so the subtraction holds where the rail is a reader's choice and
    // not just at the default.
    expect(contentWidthAt(1440, 560)).toBe(690);
  });

  it("sums the chrome from its parts rather than carrying a total", () => {
    expect(SHELL_CHROME_PX).toBe(NAV_RAIL_PX + MAIN_INSET_PX + SECTION_INSET_PX);
  });

  it("inverts: the narrowest viewport for a width is the width put back", () => {
    for (const rail of [RAIL_MIN_PX, RAIL_DEFAULT_PX, RAIL_MAX_PX]) {
      const viewport = narrowestViewportFor(TIER_TABLE_PX, rail);
      expect(contentWidthAt(viewport, rail)).toBe(TIER_TABLE_PX);
    }
  });

  it("puts the scroll boundary where the browser put it, from both sides", () => {
    expect(SHED_TIER_FITS_FROM_PX).toBe(1341);
    expect(contentWidthAt(1341, RAIL_DEFAULT_PX)).toBeGreaterThanOrEqual(TIER_TABLE_PX);
    expect(contentWidthAt(1340, RAIL_DEFAULT_PX)).toBeLessThan(TIER_TABLE_PX);
  });

  it("derives the maximum from the full tier instead of picking a round number", () => {
    // A rail at the maximum still leaves every column at 1920. One pixel wider does not,
    // which is what makes it a derivation rather than a number that looks reasonable.
    expect(contentWidthAt(1920, RAIL_MAX_PX)).toBe(TIER_FULL_PX);
    expect(contentWidthAt(1920, RAIL_MAX_PX + 1)).toBeLessThan(TIER_FULL_PX);
  });
});

describe("the bounds", () => {
  it("contains the default, which is the only width that ships", () => {
    expect(RAIL_MIN_PX).toBeLessThan(RAIL_DEFAULT_PX);
    expect(RAIL_DEFAULT_PX).toBeLessThan(RAIL_MAX_PX);
  });

  it("clamps both ends and rounds to whole pixels", () => {
    expect(clampRailWidth(RAIL_MIN_PX - 100)).toBe(RAIL_MIN_PX);
    expect(clampRailWidth(RAIL_MAX_PX + 100)).toBe(RAIL_MAX_PX);
    expect(clampRailWidth(420.6)).toBe(421);
  });

  it("answers the default for a width that is not a number at all", () => {
    // `NaN` reaches this from `startWidth + (startX - clientX)` if any of the three is
    // ever undefined. Falling through a clamp would put `NaN` into a CSS length, where it
    // is silently ignored and the rail keeps its last width -- a drag that stops working
    // with nothing on screen saying so.
    expect(clampRailWidth(0 / 0)).toBe(RAIL_DEFAULT_PX);
    // An infinity is not the same case: the clamp absorbs it, and landing on the bound is
    // the right answer for a drag that ran off the screen.
    expect(clampRailWidth(1 / 0)).toBe(RAIL_MAX_PX);
    expect(clampRailWidth(-1 / 0)).toBe(RAIL_MIN_PX);
  });

  it("moves far enough per key press to cross the range", () => {
    // Reachable is not usable: at one pixel a press this would take 418 of them.
    expect((RAIL_MAX_PX - RAIL_MIN_PX) / RAIL_STEP_PX).toBeLessThan(40);
  });
});

describe("what an absent cookie means", () => {
  it("reads absence, junk and an empty string as the default", () => {
    // Not "999999": that is digits, so it is a width, and the case below owns it.
    for (const value of [undefined, "", "wide", "42px", "-40", "3.5"]) {
      expect(railWidthFrom(value), `${String(value)}`).toBe(RAIL_DEFAULT_PX);
    }
  });

  it("clamps a stored width rather than discarding it", () => {
    // It was a real choice, made when the bounds may have been different. The nearest
    // width the shell can draw is closer to what they asked for than the default is.
    expect(railWidthFrom("500")).toBe(500);
    expect(railWidthFrom("100")).toBe(RAIL_MIN_PX);
    expect(railWidthFrom("9000")).toBe(RAIL_MAX_PX);
    expect(railWidthFrom("999999")).toBe(RAIL_MAX_PX);
  });

  it("stores nothing at the default, so the default can move later", () => {
    expect(storedRailWidth(RAIL_DEFAULT_PX)).toBeNull();
    expect(storedRailWidth(500)).toBe("500");
    // Clamped before the comparison, or a press at the ceiling would write a width the
    // reader cannot get back to by dragging.
    expect(storedRailWidth(RAIL_MAX_PX + 50)).toBe(String(RAIL_MAX_PX));
  });

  it("round-trips every width it is willing to store", () => {
    for (const width of [RAIL_MIN_PX, 400, 500, RAIL_MAX_PX]) {
      const stored = storedRailWidth(width);
      expect(railWidthFrom(stored ?? undefined)).toBe(width);
    }
  });

  it("names a cookie that collides with neither of the other two", () => {
    expect(RAIL_COOKIE).not.toBe("theme");
    expect(RAIL_COOKIE).not.toBe("locale");
    expect(RAIL_COOKIE.startsWith("panel-")).toBe(false);
  });
});

describe("the handle's label", () => {
  it("has copy in both catalogues", () => {
    // A `role="separator"` with no accessible name is a control a screen reader announces
    // as nothing at all, which is the same defect as a row that is a tab stop and does
    // nothing -- present, focusable, and unexplained.
    for (const { keys, locale } of MESSAGES) {
      expect(keys.has("nav.chat_width"), `${locale} nav.chat_width`).toBe(true);
    }
  });
});
