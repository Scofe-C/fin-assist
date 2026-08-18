import type { Translate } from "../../lib/i18n";
import { divergingWidth, fmtSignedMoney, largestMagnitude } from "../../lib/money";
import type { Pnl } from "./PnlChart";

/**
 * Which holdings moved the window's unrealised P&L, as diverging bars.
 *
 * `page-portfolio.md`: ranked by **absolute contribution to the period's P&L, not percent
 * change** -- "a 2% holding up 8% outranks NVDA on a percent list and contributes nothing to
 * the answer *why did today move*". The ranking is the backend's, computed from the same
 * fold the line above it is drawn from, so the bars and the line cannot disagree.
 *
 * ## Hue, and the one case the spec's stale rule cannot reach here
 *
 * A contribution is a direction of money, so `--fg-up` and `--fg-down` are correct -- this
 * and the P&L figures are the only places section 2 allows them. The spec also says a
 * contributor whose price is **stale** renders in `--fg-stale`; that state cannot arise in
 * this block, because every point in the series is a settled daily close rather than a live
 * tick. Saying so is better than adding a field with no producer: `data_quality.stale` is
 * about the quotes on the KPI row above, and a bar drawn from yesterday's close is exactly
 * as old as the series it decomposes.
 *
 * ## A new position is not a move
 *
 * `held_at_start` is false for a holding bought inside the window, whose whole unrealised
 * figure is therefore its "contribution". A reader comparing two bars would otherwise read
 * an opening purchase as a rally, so those rows carry a label. It is a label rather than a
 * different colour, because hue is spoken for.
 *
 * No library: a diverging bar is two halves of a flex row, which is the same argument
 * `WeightBar` and `AllocationBar` already make.
 */
export function ContributionBars({ pnl, t }: { pnl: Pnl; t: Translate }) {
  if (!pnl.available || pnl.contributions.length === 0) return null;

  const largest = largestMagnitude(pnl.contributions.map((c) => c.amount));
  if (largest === null) return null;

  return (
    <ul className="space-y-1">
      {pnl.contributions.map((contribution) => {
        const width = divergingWidth(contribution.amount, largest);
        // Not a numeric comparison: the sign is the first character of the serialized
        // amount, and reading it is not parsing it. `fmtSignedMoney` renders the figure.
        const negative = contribution.amount.startsWith("-");
        return (
          <li
            key={contribution.exchange + ":" + contribution.symbol}
            className="flex items-center gap-2 text-sm"
          >
            <span className="mono w-20 shrink-0 truncate text-fg" title={contribution.symbol}>
              {contribution.symbol}
            </span>
            {/* The axis is the middle of this track, so a loss grows left and a gain right
                from one shared line -- which is what makes two bars comparable at a glance
                rather than requiring the labels to be read. */}
            <span className="relative flex h-2.5 min-w-0 flex-1 items-stretch">
              <span className="flex flex-1 justify-end">
                {negative && width !== null ? (
                  <span className="bg-fill-down border-r border-fg-down" style={{ width }} />
                ) : null}
              </span>
              <span className="bg-border w-px shrink-0" />
              <span className="flex flex-1">
                {!negative && width !== null ? (
                  <span className="bg-fill-up border-l border-fg-up" style={{ width }} />
                ) : null}
              </span>
            </span>
            <span
              className={
                "num mono w-32 shrink-0 " + (negative ? "text-fg-down" : "text-fg-up")
              }
            >
              {fmtSignedMoney(contribution.amount, pnl.base_currency)}
            </span>
            {/* A fixed slot rather than a conditional element, so the amounts stay in one
                column whether or not a row carries the label. */}
            <span className="label w-16 shrink-0">
              {contribution.held_at_start ? "" : t("pnl.contribution.new")}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
