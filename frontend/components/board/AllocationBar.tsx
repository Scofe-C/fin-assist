import { allocation, type Portfolio } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import { barWidth, fmtPct } from "../../lib/money";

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
 * reason `WeightBar` records -- a proportional bar is a `div`, and `recharts` and
 * `lightweight-charts` wait for a real series.
 *
 * ## Ink weight, not hue
 *
 * A composition bar usually wants a palette, and this one may not have it: section 2
 * reserves colour for the direction of money, so ten differently-hued segments would spend
 * the page's one meaning-carrying channel on identity. The segments cycle three neutral
 * inks, separated by a hairline of `--surface`, and the legend carries which is which. That
 * is the same argument `WeightBar` makes about `--fg-interactive`: if a reader sees a hue
 * here, it should mean something.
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
const INKS = ["bg-fg", "bg-fg-muted", "bg-fg-subtle"] as const;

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
              key={slice.exchange + ":" + slice.symbol}
              // The hairline is a right border in the page colour rather than a gap, so the
              // segments still sum to the full width and the bar cannot look short.
              className={`${INKS[index % INKS.length]} border-r border-surface last:border-r-0`}
              style={{ width }}
              title={`${slice.symbol} ${fmtPct(slice.share, 1)}`}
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
            key={slice.exchange + ":" + slice.symbol}
            className="mono flex items-center gap-1.5 text-xs"
          >
            <span
              aria-hidden="true"
              className={`${INKS[index % INKS.length]} inline-block h-2 w-2`}
            />
            <span className="text-fg">{slice.symbol}</span>
            <span className="text-fg-muted">{fmtPct(slice.share, 1)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
