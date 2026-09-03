import { allocation, type AllocationSlice, type Portfolio } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import { barWidth, fmtPct } from "../../lib/money";

/**
 * The eight categorical fills, in the order the validator passed them, plus the neutral the
 * folded tail wears. Assigned by position in the sorted slice list -- so a scope change that
 * changes which holdings are in the top eight does repaint them, which is the documented
 * cost of ranking by share rather than keying colour to a symbol. Keying to the symbol would
 * need a hash into eight slots and would collide, and a collision here is two segments the
 * legend claims are different.
 */
const FILLS = [
  "bg-cat-1",
  "bg-cat-2",
  "bg-cat-3",
  "bg-cat-4",
  "bg-cat-5",
  "bg-cat-6",
  "bg-cat-7",
  "bg-cat-8",
] as const;

const OTHER_FILL = "bg-fg-subtle";

function fillFor(slice: AllocationSlice, index: number): string {
  return slice.kind === "other" ? OTHER_FILL : FILLS[index % FILLS.length];
}

/**
 * Allocation by cost basis, as one composition bar and a legend.
 *
 * `page-portfolio.md`'s only v1 chart, and the reason it is the only one is that it needs no
 * market: it is a fold over the ledger, so it renders while the two market-dependent KPIs
 * read `unavailable` and while the P&L chart waits on daily history. The block is labelled
 * **by cost basis** because that spec forbids switching denominators silently -- allocation
 * by market value is a different question and would arrive as a second mode, not as a
 * quiet substitution.
 *
 * `bar.composition`, and explicitly **not a pie or a donut**: the spec's own reason is that
 * with a typical holding count a pie is a worse bar chart. No chart library either, for the
 * reason `WeightBar` records -- a proportional bar is a `div`, and the two libraries that
 * were installed for this drew to a canvas that cannot reach a print view or a mail body.
 *
 * ## Hue, and the one thing it may not mean
 *
 * This block used to cycle three neutral inks, on the reading that section 2 reserves
 * colour for the direction of money. With thirteen holdings that cycle put the same ink on
 * four different legend entries, so the swatch asserted a mapping that was not injective --
 * worse than hard to read, it was untrue. The rule now says what it always meant: **red and
 * green mean gain and loss and may mean nothing else**, and other hues may carry categorical
 * identity, which is not a claim about good or bad.
 *
 * The eight hues are validated rather than chosen: with the up/down pair excluded they clear
 * the lightness band, the chroma floor, colour-vision separation and the normal-vision floor
 * on the pairlist a stacked bar is read on, in **both** modes, against each mode's own
 * surface. Two of them fall below 3:1 contrast on white, which the validator calls relief-
 * required -- the legend beside the bar is that relief, and it carries the symbol and the
 * share as text.
 *
 * A ninth holding is never a ninth hue. `board.allocation` folds the tail into one `other`
 * slice in `--fg-subtle`, and the legend says how many it stands for.
 *
 * ## Every width comes from `lib/money.ts`
 *
 * `barWidth` is the one function allowed to turn a decimal string into a percentage, which
 * is what `page-portfolio.md`'s fifth acceptance criterion requires by name -- "no figure on
 * the page passes through anything but `lib/money.ts`, including the allocation bar widths".
 * A `null` width is impossible here, because `board.allocation` has already dropped the rows
 * that have no share, and the fallback is a rendering rather than a `0%`: a zero-width
 * segment is indistinguishable from one that failed to draw.
 */
export function AllocationBar({ portfolio, t }: { portfolio: Portfolio; t: Translate }) {
  const slices = allocation(portfolio);
  if (slices === null) {
    // Not silence. The block is specified for v1, so its absence needs the same treatment a
    // withheld total gets: say which figure could not be stated and why. This is the
    // `coverage_by_cost is null` case -- a holding whose cost basis has no rate.
    return (
      <p className="border-l-2 border-fg-stale py-1 pl-3 text-sm text-fg-muted">
        {t("board.allocation.withheld")}
      </p>
    );
  }

  return (
    <div>
      <div className="flex h-2.5 w-full overflow-hidden bg-rule" role="presentation">
        {slices.map((slice, index) => {
          const width = barWidth(slice.share);
          return width === null ? null : (
            <span
              key={sliceKey(slice)}
              // The hairline is a right border in the page colour rather than a gap, so the
              // segments still sum to the full width and the bar cannot look short.
              className={`${fillFor(slice, index)} border-r border-surface last:border-r-0`}
              style={{ width }}
              title={`${sliceLabel(slice, t)} ${fmtPct(slice.share, 1)}`}
            />
          );
        })}
      </div>
      {/* The legend is the accessible reading of the bar, which is why the bar itself is
          `role="presentation"`: a row of unlabelled `<span>`s announces nothing, and a
          screen reader gets the figures here in the same order. */}
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
        {slices.map((slice, index) => (
          <li
            key={sliceKey(slice)}
            className="mono flex items-center gap-1.5 text-xs"
          >
            <span
              aria-hidden="true"
              className={`${fillFor(slice, index)} inline-block h-2 w-2`}
            />
            <span className="text-fg">{sliceLabel(slice, t)}</span>
            <span className="text-fg-muted">{fmtPct(slice.share, 1)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The folded slice has no symbol, so it cannot share the identity key the others use. */
function sliceKey(slice: AllocationSlice): string {
  return slice.kind === "other" ? "other" : slice.exchange + ":" + slice.symbol;
}

/** A holding is its symbol; the tail is a sentence about how many holdings it hides. */
function sliceLabel(slice: AllocationSlice, t: Translate): string {
  return slice.kind === "other"
    ? t("board.allocation.other", { n: String(slice.count) })
    : slice.symbol;
}
