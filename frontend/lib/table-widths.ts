/**
 * The holdings table's column budget, as data rather than as class strings.
 *
 * ## Why this module exists at all
 *
 * `page-holdings.md` asks for `table-fixed` plus a `<colgroup>` in `ch` units, sized to
 * the wider of the two locales, with the symbol column absorbing the remainder because
 * its content has no bound. All of that is right, and it shipped with one thing missing:
 * **nothing computed the sum.** The seven fixed allowances were grown by 2ch each to pay
 * for new cell padding, which took them from 107ch to 121ch -- and 121ch is 1016px, more
 * than the 954px container a 1440px viewport gives when both rails are docked. When the
 * fixed columns exceed the table, `table-fixed` honours them and hands the unspecified
 * column **zero**, so the symbol cell painted its contents on top of the quantity column:
 * 24 overlapping text boxes, on every screen narrower than about 1620px.
 *
 * The remainder can be negative. That is the whole lesson, and it is why the budget is a
 * value here instead of seven literals inside a `className`: `tests/table_widths.test.ts`
 * adds these numbers up and fails if they no longer fit. Growing seven columns by 2ch
 * again would now fail in node, in a second, before it could reach a browser.
 *
 * ## Every number below was measured, not chosen
 *
 * `uv run python scripts/measure_layout.py --fit "<selector>" --nowrap` binary-searches
 * the narrowest width at which a real cell stops overflowing, against the running stack.
 * Run per column in both locales, the answers were:
 *
 * ```
 * column          en    zh    wider
 * symbol          23    19    23    (wrapping allowed: 14)
 * quantity        10     6    10
 * avg cost        15    15    15
 * price           15    15    15
 * as of           10    10    10
 * market value    14    15    15    (21 and 25 before the FX note was allowed to wrap)
 * unrealized      21    21    21    (wrapping allowed: 11)
 * weight          16    16    16
 * ```
 *
 * Each figure includes that cell's own padding, because `table-fixed` with
 * `box-sizing: border-box` measures a declared width inclusive of it.
 *
 * Two of those numbers are worth reading twice. The symbol column is **narrower** in
 * Chinese, because the `simulated` chip is shorter there -- so "size to the wider locale"
 * does not mean "size to Chinese", and a per-column measurement is the only way to know
 * which way each one goes. And market value was the widest column in the table until the
 * FX note stopped being `whitespace-nowrap`; that one line, 21 characters of uppercase
 * 11px mono, was setting the budget for the entire column.
 */

/**
 * One `ch` at the table's `text-sm`, measured in the face the table actually renders in.
 *
 * `ch` resolves in the element's own font, and the table now carries `mono` so that the
 * face is the one the comment assumes. Measured at 8.40px both before and after that
 * change, because IBM Plex Sans and IBM Plex Mono put the zero glyph at the same 0.6em --
 * which is why the wrong font was invisible rather than wrong. Re-measure with
 * `--fit` if either face changes; do not derive it from the font size.
 */
export const CH_PX = 8.4;

/**
 * A column's allowance, and whether it survives a narrow container.
 *
 * `shed` marks the two columns `page-holdings.md` already drops on a narrow viewport,
 * with the reason that both are on the holding detail page. The change here is that the
 * trigger is the **container** rather than the viewport: the two rails and the collapse
 * cookie give one viewport several different content widths -- 1280px is a 794px
 * container with both rails docked and a 1112px container with the Ask rail put away --
 * and those two want different column sets.
 */
export type ColumnWidth = {
  readonly key: string;
  /** Allowance in `ch`, sized to whichever locale needs more. */
  readonly ch: number;
  /** Dropped when the container cannot hold every column. */
  readonly shed: boolean;
};

/**
 * The symbol column's floor.
 *
 * Measured at 13.33ch (112px) for `BTCUSDT` + `CRYPTO` + the `simulated` chip, with the
 * chip allowed onto a second line as the page already renders it. Taken as 14, the
 * measurement rounded up.
 *
 * It was 16, went to 14, and is 16 again -- and the round trip is the lesson rather than
 * an embarrassment, so it is written down. Unit 14 cut it to 14 because two extra `ch` put
 * the shed tier at 731px against the ~716px container a 1100px viewport then gave, so the
 * table scrolled in the middle of the brief's own icon-rail band. That measurement was
 * real. The inference was not: the floor was blamed for a container that was already too
 * narrow at **any** floor value, because the shed tier needs 714px and that band gave
 * 608-684px. Unit 24 undocked the Ask rail through 1024-1280, which is what actually
 * closed the band, and with the container no longer squeezed the floor can be what the
 * cell needs.
 *
 * 16 is `scripts/measure_layout.py --fit`'s own answer: **132px = 15.71ch**, taken as 16.
 * The 13.33ch it replaces was measured on a crypto row, which carries no freshness chip at
 * all, and on the `simulated` label (9 characters) rather than the widest one. The cell is
 * symbol + exchange + a chip whose English label is one of `stale` (5), `simulated` (9),
 * `live tick` (9), `settled close` (13) or `last minute bar` (15), so the floor is a
 * function of the longest and was set from a short one. In Chinese the same cell measures
 * 112px = 13.33ch and never overflowed, which is why `--fit` has to be run in both
 * locales and the wider answer taken per column.
 *
 * This is still a **floor** on a column that declares no width, so it absorbs everything
 * the fixed columns leave -- 553px of it at 1920 -- and a longer ticker at the floor
 * **wraps** rather than overflowing.
 *
 * What stops the column collapsing to zero is that the table carries a `min-width` of this
 * plus the fixed total, so a container narrower than that scrolls instead of crushing the
 * column out of existence. Worth knowing that this was measured **not** working in the
 * 1024-1100 band: the cell overflowed with `overflow-x: visible` and nothing scrolled. The
 * band is closed by the rail change rather than by this line, so that remains an open
 * question about the wrapper and not a claim this comment should make.
 */
export const SYMBOL_MIN_CH = 16;

/** In `<colgroup>` order. The symbol column is not here: it declares no width. */
export const FIXED_COLUMNS: readonly ColumnWidth[] = [
  { key: "quantity", ch: 10, shed: false },
  { key: "avg_cost", ch: 15, shed: true },
  { key: "price", ch: 15, shed: false },
  { key: "as_of", ch: 10, shed: false },
  { key: "market_value", ch: 15, shed: false },
  { key: "unrealized", ch: 21, shed: false },
  { key: "weight", ch: 16, shed: true },
];

/** Which columns render, given whether the container can hold all of them. */
export function columnsFor(tier: "full" | "shed"): readonly ColumnWidth[] {
  return tier === "full" ? FIXED_COLUMNS : FIXED_COLUMNS.filter((c) => !c.shed);
}

/**
 * Whether a column is one of the two that leave when the container is narrow.
 *
 * The component asks this rather than carrying its own list, so the set of shed columns
 * has one definition. Two copies is how the two staleness tables and the two definitions
 * of an entity each became a defect in this codebase; a header cell and a body cell
 * disagreeing about which columns exist would be the same shape.
 */
export function isShed(key: string): boolean {
  return FIXED_COLUMNS.some((column) => column.key === key && column.shed);
}

/** The fixed columns' total allowance in `ch`, which is the sum nothing was computing. */
export function fixedTotalCh(tier: "full" | "shed"): number {
  return columnsFor(tier).reduce((total, column) => total + column.ch, 0);
}

/** The narrowest container that holds a tier, in px: its columns plus the symbol floor. */
export function tierMinPx(tier: "full" | "shed"): number {
  return Math.ceil((fixedTotalCh(tier) + SYMBOL_MIN_CH) * CH_PX);
}

/**
 * The container width at or above which every column renders, and the one at or above
 * which the table renders at all. Below the second the page shows cards instead -- one
 * shape in every state, per FRONTEND_BRIEF.md section 7.
 *
 * These two numbers are the container-query thresholds in `app/globals.css`, and
 * `tests/table_widths.test.ts` reads that file and fails if they drift apart. A round
 * number in a query that happens to be big enough is how the original defect got in.
 */
export const TIER_FULL_PX = tierMinPx("full");
export const TIER_TABLE_PX = tierMinPx("shed");

/**
 * `min-width` for the table element, so a container too narrow for the current tier
 * produces a scrollbar rather than a collapsed column.
 *
 * This is the floor rather than the answer. The tiers are what should keep the table
 * inside its container; this is what makes being wrong visible instead of silent, and
 * silence is the worse half of the original defect -- the unrealized and weight columns
 * were painted outside the section with `overflow-x: visible`, so they existed, were off
 * screen, and nothing scrolled to them.
 */
export function tableMinPx(tier: "full" | "shed"): number {
  return tierMinPx(tier);
}

/** A `<col>`'s inline width. `ch` is kept as the unit so the measurement stays legible. */
export function colWidth(column: ColumnWidth): string {
  return `${column.ch}ch`;
}
