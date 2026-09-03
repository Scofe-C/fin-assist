import { wholeNumber } from "./money";
import { TIER_FULL_PX, TIER_TABLE_PX } from "./table-widths";

/**
 * How wide the chat rail is, and what the shell has left over when it is that wide.
 *
 * Split from the cookie read in `rail-width-server.ts` for the reason `panels.ts` is split
 * from `panels-server.ts`: anything reading a cookie imports `next/headers`, and
 * `vitest.config.ts` is node-only, so the arithmetic below could not otherwise have a test.
 *
 * ## The shell arithmetic lived only in a test, and it went stale there
 *
 * `tests/table-widths.test.ts` computed the tightest real container as
 * `1280 - 132 - 320 - 32 - 26` and asserted the shed column tier fits inside it. The rail
 * had been **420** since a reader reported 320 as too small to use; the test kept
 * subtracting 320 and stayed green, so the layout no longer satisfied the bound the test
 * existed to enforce and nothing said so. The constant's own docstring describes fixing
 * this exact defect once before, when the nav rail figure was 38 rather than 132.
 *
 * The fix is not a better literal. It is that the figures are **here**, the default rail
 * width is one of them, and the test derives the container from it -- so widening the rail
 * again moves the assertion rather than leaving it behind.
 *
 * ## Measured, not assumed
 *
 * `uv run python scripts/measure_layout.py --url http://127.0.0.1:3100/holdings --widths
 * 1280,1440` against the running stack reports `main=728 aside=420` and
 * `table 731px in 670px` at 1280, and a 830px container at 1440. `contentWidthAt` returns
 * 670 and 830 for those two, so the subtraction below is confirmed at two widths rather
 * than reasoned about. Re-measure with that command if the shell's padding changes.
 */

/** `NavRail`'s docked width from 1280 up (`xl:w-[132px]`). Below that the rail is not docked. */
export const NAV_RAIL_PX = 132;

/** `main`'s own `px-4`, both sides. */
export const MAIN_INSET_PX = 32;

/** The section wrapper's inset inside `main`, measured rather than read off a class. */
export const SECTION_INSET_PX = 26;

/** Everything between the viewport and the content column that is not the chat rail. */
export const SHELL_CHROME_PX = NAV_RAIL_PX + MAIN_INSET_PX + SECTION_INSET_PX;

/**
 * The rail's width when nobody has dragged it.
 *
 * 420 rather than the 320 it shipped with, because a reader reported the panel as too
 * small to use: a chat surface holds a paragraph of prose and a findings table, and at 320
 * an answer wrapped every six words.
 */
export const RAIL_DEFAULT_PX = 420;

/**
 * The narrowest the rail may be dragged, which is the width already measured as unusable.
 *
 * A bound is where the known-bad boundary goes, so 320 is the floor rather than a value
 * anybody should sit at. Declared, not derived: "the width at which prose stops being
 * readable" has no arithmetic behind it, only the report that produced the 420 default.
 */
export const RAIL_MIN_PX = 320;

/** The content column left over at a viewport, once the chrome and the rail are taken. */
export function contentWidthAt(viewportPx: number, railPx: number): number {
  return viewportPx - SHELL_CHROME_PX - railPx;
}

/** The narrowest viewport at which a container of `wantedPx` fits beside a rail. */
export function narrowestViewportFor(wantedPx: number, railPx: number): number {
  return wantedPx + SHELL_CHROME_PX + railPx;
}

/**
 * The widest the rail may be dragged: the point at which a 1920 viewport stops holding
 * every holdings column.
 *
 * Derived rather than picked, and 1920 is the choice inside it -- the widest common
 * desktop, and the width at which somebody is most likely to want a wide chat panel. The
 * alternative was a viewport-dependent maximum, which would make the bound something only
 * the client knows and hand back the first-paint problem the cookie exists to avoid.
 *
 * This does **not** mean every width below it keeps the table intact; see
 * `SHED_TIER_FITS_FROM_PX`.
 */
export const RAIL_MAX_PX = 1920 - SHELL_CHROME_PX - TIER_FULL_PX;

/**
 * The viewport from which the shed column tier stops scrolling, at the default rail.
 *
 * 1341, and measured: `--widths 1340,1341` reports `table 731px in 730px` and then
 * `731px in 731px`. Below it the holdings table is wider than its container and
 * `table-widths.ts`'s `min-width` turns that into a scrollbar rather than a collapsed
 * column -- which is the safety net working, not the absence of a cost.
 *
 * This is stated rather than prevented. Clamping the rail so the table always fits would
 * cap it near 359px at 1280 and undo the widening a reader asked for, so the trade is
 * taken deliberately: a wide enough chat panel, and a table that scrolls on the narrowest
 * screen that docks one.
 */
export const SHED_TIER_FITS_FROM_PX = narrowestViewportFor(TIER_TABLE_PX, RAIL_DEFAULT_PX);

/**
 * How far one arrow key moves the rail.
 *
 * 16 rather than 1: the bounds span 418px, so a single-pixel step would need four hundred
 * presses to cross them and the control would be keyboard-*reachable* without being
 * keyboard-*usable*, which is the more expensive half of the same defect.
 */
export const RAIL_STEP_PX = 16;

/** `rail-width`. Prefixed like `panel-*` so it collides with neither `theme` nor `locale`. */
export const RAIL_COOKIE = "rail-width";

/**
 * Whole pixels, inside the bounds. A fractional width rounds differently in the inline
 * style and in the cookie, so the two would disagree by a pixel after every drag.
 *
 * `px !== px` is true of NaN and of nothing else, which is the one input the clamp cannot
 * absorb: an infinity lands on a bound, but `Math.round(NaN)` is NaN and a NaN CSS length
 * is **silently ignored**, so the rail would keep its previous width with nothing on
 * screen saying the drag had stopped working. Written this way rather than with the
 * obvious predicate because that predicate names a global this file may not touch.
 */
export function clampRailWidth(px: number): number {
  if (px !== px) return RAIL_DEFAULT_PX;
  return Math.min(RAIL_MAX_PX, Math.max(RAIL_MIN_PX, Math.round(px)));
}

/**
 * The width a stored cookie means, with absence and nonsense both meaning the default.
 *
 * The same discipline `panels.isCollapsed` follows: the default is what an absent cookie
 * says, so it can change later without every stored value becoming a lie about what the
 * reader chose. A value outside the bounds is clamped rather than discarded -- it was a
 * real choice made when the bounds were different, and the nearest width the shell can
 * draw is closer to it than 420 is.
 */
export function railWidthFrom(cookieValue: string | undefined): number {
  const stored = wholeNumber(cookieValue);
  return stored === null ? RAIL_DEFAULT_PX : clampRailWidth(stored);
}

/**
 * What to write for a chosen width, or `null` to delete the cookie.
 *
 * `null` at exactly the default, for `panels.toggled`'s reason: a reader who dragged the
 * rail back to where it started has expressed no preference, and storing "420" would
 * pin them to today's default if it ever moves.
 */
export function storedRailWidth(px: number): string | null {
  const width = clampRailWidth(px);
  return width === RAIL_DEFAULT_PX ? null : String(width);
}
