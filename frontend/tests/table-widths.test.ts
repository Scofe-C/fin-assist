import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  CH_PX,
  FIXED_COLUMNS,
  SYMBOL_MIN_CH,
  TIER_FULL_PX,
  TIER_TABLE_PX,
  colWidth,
  columnsFor,
  fixedTotalCh,
  isShed,
  tableMinPx,
  tierMinPx,
} from "../lib/table-widths";
import {
  RAIL_DEFAULT_PX,
  SHED_TIER_FITS_FROM_PX,
  contentWidthAt,
} from "../lib/rail-width";

/**
 * The guard the original defect did not have.
 *
 * `fde96ec` grew seven column allowances by 2ch each, taking their total from 107ch to
 * 121ch -- which is 1016px, against a 954px container on a 1440px screen. `table-fixed`
 * honours declared widths and gives the unspecified column whatever is left, so the
 * symbol column became **zero** and painted its contents over the quantity column. 67
 * frontend tests passed. Nothing anywhere added the seven numbers up.
 *
 * So this is arithmetic and not a rendering test, which is also the only kind of test
 * that can exist here: `vitest.config.ts` is `environment: "node"` with no jsdom and no
 * component rendering, on purpose. `tests/tokens.test.ts` is the precedent -- it reads a
 * CSS file off disk and asserts over its contents, and the same trick is what lets this
 * check the container query against the module that the query's number came from.
 *
 * The measuring instrument is `scripts/measure_layout.py`, which drives a real browser.
 * That one cannot be a gate; this one cannot see a pixel. Between them the arithmetic is
 * guarded in CI and the rendering is checkable by hand, which is the split the unit
 * settled on rather than pretending either half does the other's job.
 */

/** The narrowest content column the layout is designed to put a table in. */
const NARROWEST_TABLE_CONTAINER_PX = TIER_TABLE_PX;

/**
 * The narrowest content column the shell can actually produce, at the one viewport
 * where it happens: 1280px, where **both** rails dock at once.
 *
 * The nav rail is 132px here, not the 38px this constant used to subtract. 38px is
 * section 7's icon rail for the 1024-1280 band, and Tailwind's `xl:` boundary is 1280
 * inclusive -- so at exactly 1280 the rail is already at full width while the Ask rail
 * has just appeared. Subtracting 38 modelled a width that never coincides with a docked
 * Ask rail, and it made this bound 94px looser than the layout.
 *
 * Since Unit 24 the Ask rail no longer docks below 1280 at all, so 1279px is a container
 * roughly 300px wider and this is unambiguously the tightest case.
 *
 * **Derived, because as a literal it went stale and this file did not notice.** The
 * subtraction used to be written out here with the Ask rail at 320, which stopped being
 * true when the rail became 420 -- and the assertion below went on passing, because it
 * was wrong in the direction that makes a bound looser. It now comes from
 * `lib/rail-width.ts`, whose default is the same constant `AppShell` renders, so the next
 * change to the rail moves this number instead of leaving it behind. Confirmed against
 * `measure_layout.py`, which reports a 670px container at 1280 and 830px at 1440.
 */
const TIGHTEST_REAL_CONTAINER_PX = contentWidthAt(1280, RAIL_DEFAULT_PX);

describe("the column budget adds up", () => {
  it("fits every column, plus the symbol floor, inside its own tier threshold", () => {
    // The assertion the defect needed. Widening the allowances again pushes this over.
    expect(tierMinPx("full")).toBe(TIER_FULL_PX);
    expect((fixedTotalCh("full") + SYMBOL_MIN_CH) * CH_PX).toBeLessThanOrEqual(TIER_FULL_PX);
  });

  it("fits the shed set inside the narrowest container that still renders a table", () => {
    expect(tierMinPx("shed")).toBe(TIER_TABLE_PX);
    expect((fixedTotalCh("shed") + SYMBOL_MIN_CH) * CH_PX).toBeLessThanOrEqual(TIER_TABLE_PX);
  });

  it("says where the shed set stops fitting, rather than claiming it always does", () => {
    // Not a restatement of the test above. That one asks whether the arithmetic is
    // self-consistent; this one asks what it is *true of this layout*, by naming the
    // one viewport where the container is smallest -- 1280px, where the Ask rail docks.
    //
    // It used to assert the shed tier always fits, and that assertion has been false
    // since the rail widened to 420: 731px of table in a 670px container. It passed
    // because the container was written out with the old 320px rail. The claim is now
    // the true one and it is still an assertion -- the table scrolls at 1280, and the
    // viewport where it stops is a number this file owns rather than a surprise.
    expect(TIGHTEST_REAL_CONTAINER_PX).toBe(670);
    expect(TIER_TABLE_PX).toBeGreaterThan(TIGHTEST_REAL_CONTAINER_PX);
    expect(SHED_TIER_FITS_FROM_PX).toBe(1341);
    expect(contentWidthAt(SHED_TIER_FITS_FROM_PX, RAIL_DEFAULT_PX)).toBeGreaterThanOrEqual(
      TIER_TABLE_PX,
    );
    // One pixel narrower and it does not, which is what makes 1341 the boundary rather
    // than a width that merely happens to work.
    expect(contentWidthAt(SHED_TIER_FITS_FROM_PX - 1, RAIL_DEFAULT_PX)).toBeLessThan(
      TIER_TABLE_PX,
    );
  });

  it("keeps the shed tier genuinely narrower than the full tier", () => {
    // Otherwise the middle band is empty and shedding two columns buys nothing, which
    // would make the whole tier mechanism decorative.
    expect(TIER_TABLE_PX).toBeLessThan(TIER_FULL_PX);
  });

  it("never lets the symbol column go below its measured floor", () => {
    // 15.71ch (132px) measured by `--fit` in `en` against a settled market, taken as 16.
    // A value below it is the original defect in slower motion: not zero, but still too
    // narrow -- at 14 the freshness chip overlapped the quantity column at 1023, 1024 and
    // 1100, five pairs per width, with the overflow unreachable.
    //
    // The 13.33ch this replaces was measured on a crypto row, which carries no freshness
    // chip, and on the `simulated` label rather than the widest one. The cell holds symbol
    // + exchange + a chip whose English label runs from `stale` (5) to `last minute bar`
    // (15), so the floor is a function of the longest and had been set from a short one.
    expect(SYMBOL_MIN_CH).toBeGreaterThanOrEqual(16);
  });

  it("sizes the symbol floor from the locale that needs more, not from either one", () => {
    // `en` measured 132px = 15.71ch and `zh` 112px = 13.33ch for the same cell, and the
    // English overlap never appeared in Chinese. A floor set from the narrower locale is
    // a floor that is correct in one language, which is how this column got to 14.
    const EN_MEASURED_CH = 132 / CH_PX;
    const ZH_MEASURED_CH = 112 / CH_PX;
    expect(SYMBOL_MIN_CH).toBeGreaterThanOrEqual(Math.ceil(EN_MEASURED_CH));
    expect(EN_MEASURED_CH).toBeGreaterThan(ZH_MEASURED_CH);
  });

  it("declares a positive allowance for every fixed column", () => {
    for (const column of FIXED_COLUMNS) {
      expect(column.ch, column.key).toBeGreaterThan(0);
    }
  });

  it("has no duplicate column keys", () => {
    const keys = FIXED_COLUMNS.map((c) => c.key);
    expect(new Set(keys).size).toBe(keys.length);
  });
});

describe("the tiers are a partition", () => {
  it("keeps every column in the full tier", () => {
    expect(columnsFor("full")).toHaveLength(FIXED_COLUMNS.length);
  });

  it("drops exactly the columns marked shed, and drops at least one", () => {
    const shed = FIXED_COLUMNS.filter((c) => c.shed);
    expect(shed.length).toBeGreaterThan(0);
    expect(columnsFor("shed")).toHaveLength(FIXED_COLUMNS.length - shed.length);
    for (const column of shed) {
      expect(columnsFor("shed").map((c) => c.key)).not.toContain(column.key);
    }
  });

  it("sheds the two columns the page spec puts on the detail page, and only those", () => {
    // Named rather than counted. page-holdings.md drops `Wt` and `Avg` on a narrow
    // viewport with a stated reason -- both are on the holding detail page -- so this is
    // the spec's decision and not a width convenience. Shedding a third column would be
    // a design change and should fail here first.
    expect(FIXED_COLUMNS.filter((c) => c.shed).map((c) => c.key).sort()).toEqual([
      "avg_cost",
      "weight",
    ]);
  });

  it("answers isShed for both a shed and a kept column", () => {
    // Both directions. A test asserting only that `weight` sheds would pass against a
    // function that returned true for everything, which is the shape this project has
    // paid for three times.
    expect(isShed("weight")).toBe(true);
    expect(isShed("avg_cost")).toBe(true);
    expect(isShed("price")).toBe(false);
    expect(isShed("unrealized")).toBe(false);
    expect(isShed("symbol")).toBe(false);
  });

  it("reports the table's min-width as the tier's own requirement", () => {
    expect(tableMinPx("full")).toBe(TIER_FULL_PX);
    expect(tableMinPx("shed")).toBe(TIER_TABLE_PX);
  });

  it("emits a ch width for a column", () => {
    expect(colWidth({ key: "price", ch: 15, shed: false })).toBe("15ch");
  });
});

describe("the stylesheet and the budget agree", () => {
  const css = readFileSync(join(__dirname, "..", "app", "globals.css"), "utf8");

  it("declares the content column as a container query context", () => {
    // Without this the query below never matches and the table silently stays in one
    // tier -- which would look like the tiers working, at whichever tier was the default.
    expect(css).toMatch(/container-type:\s*inline-size/);
    expect(css).toMatch(/container-name:\s*content/);
  });

  it("uses the module's own threshold in the container query", () => {
    // The assertion that stops the two halves drifting. A round number in the query that
    // happens to be big enough is the original defect wearing a different hat: it would
    // be correct today, wrong after the next allowance change, and nothing would say so.
    //
    // Compared as a string, and not because `Number` is banned outside `lib/money.ts` --
    // though it is, and this file is not an exception. Comparing the text is the stronger
    // assertion: it fails on `975.0` and on `0975`, which parse equal and are not the
    // same stylesheet, and it says the query literally carries the module's own figure.
    const query = css.match(/@container\s+content\s*\(min-width:\s*(\d+)px\)/);
    expect(query, "no `@container content (min-width: Npx)` rule in globals.css").not.toBeNull();
    expect((query as RegExpMatchArray)[1]).toBe(String(TIER_FULL_PX));
  });

  it("takes the shed column's width to zero, which is what reclaims the space", () => {
    // Hiding content alone leaves the colgroup still holding the width, so the columns
    // would vanish and the table would be exactly as wide as before -- the mechanism
    // would look right on screen and reclaim nothing.
    expect(css).toMatch(/\.shed-col\s*\{\s*width:\s*0/);
  });

  it("hides the content and not the cell", () => {
    // The regression guard for the mistake this unit actually made. `display: none` on a
    // shed *cell* is the obvious implementation and it is wrong: a cell removed from its
    // row does not leave a gap, so every later cell shifts one column left. Measured, it
    // put the price under the avg-cost heading and the market value under quantity --
    // a table where every number is plausible and mis-labelled, which is worse than the
    // overlap it replaced and much harder to notice.
    //
    // So `.shed-inner` hides the content while the cell keeps its column slot. Asserted
    // in both directions, because only the negative half catches the regression.
    expect(css).toMatch(/\.shed-inner\s*\{\s*display:\s*none/);
    expect(css).not.toMatch(/\.shed-cell\s*\{[^}]*display:\s*none/);
  });

  it("moves the table's reserved width with the tier", () => {
    // Pinning `min-width` to the full tier made a shed table 992px wide inside a 930px
    // container: six columns that fitted, scrolling anyway. Both custom properties are
    // set by the component from the module, so this only checks that the stylesheet reads
    // the narrow one by default and the wide one inside the query.
    const beforeQuery = css.slice(0, css.search(/@container\s+content/));
    expect(beforeQuery).toMatch(/\.holdings-table\s*\{\s*min-width:\s*var\(--table-min-shed\)/);
    const inQuery = css.slice(css.search(/@container\s+content/));
    expect(inQuery).toMatch(/min-width:\s*var\(--table-min-full\)/);
  });
});
