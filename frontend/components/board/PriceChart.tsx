import { SegmentedControl } from "../primitives/SegmentedControl";
import type { Bars, Baseline } from "../../lib/holding-view";
import { priceSeries } from "../../lib/holding-view";
import type { Translate } from "../../lib/i18n";
import { fmtMoney, plotSeries } from "../../lib/money";
import { RANGES, type Range } from "../../lib/pnl-view";

/**
 * What this instrument traded at, with the average cost drawn across it.
 *
 * The chart `page-holding-detail.md` asked for and the page carried a note about instead:
 * there was no bars endpoint, so the slot held the unrealised-P&L series, labelled as what
 * it was rather than dropped in under the price chart's heading. `GET /v1/bars` exists now
 * and both charts are on the page -- this one is not a replacement, because a price series
 * and a P&L series answer different questions and one is not the other rendered smaller.
 *
 * ## The series is raw, and the baseline is what pays for that
 *
 * `raw` is what the instrument traded at, which is what a price chart is. It is also
 * discontinuous across a split, and the demo ledger has a real one -- NVDA's 10:1 takes
 * the close from 1208.88 to 121.79 in a day. The average cost is post-split, so drawing it
 * across that window compares a post-split figure with pre-split prices and reads as eight
 * months deeply underwater that never happened.
 *
 * So `costBaseline` withholds the **line** and the chart still draws, which is the shape
 * this codebase uses everywhere: withhold the part that cannot be stated, not the whole.
 * The sentence under the chart says why, because a baseline that is simply absent looks
 * like a position with no cost.
 *
 * ## Geometry is `lib/money.ts` and hue is not a decision here
 *
 * `plotSeries` turns decimal strings into coordinates, because a coordinate is a number
 * and `lib/money.ts` is the only module allowed to make one. And this chart carries **no
 * up/down colour at all**: a price is not a direction of money -- a high price is not a
 * gain -- so the line is `--fg-muted` and the baseline is a dashed `--fg-subtle`. The
 * red/green pair means gain and loss, and using it for "above or below what I paid" would
 * be the second meaning that pair is not allowed to have.
 *
 * The axes are HTML at the percentages `plotSeries` returns, for the reason `PnlChart`
 * gives: `preserveAspectRatio="none"` stretches the viewBox, and it would stretch an SVG
 * `<text>` with it.
 */
const WIDTH = 720;
const HEIGHT = 160;

export function PriceChart({
  bars,
  baseline,
  range,
  hrefFor,
  t,
}: {
  bars: Bars;
  baseline: Baseline;
  range: Range;
  hrefFor: (range: Range) => string;
  t: Translate;
}) {
  const control = (
    <SegmentedControl
      value={range}
      segments={RANGES.map((value) => ({ value, labelKey: `pnl.range.${value}` }))}
      hrefFor={(value) => hrefFor(value as Range)}
      t={t}
      label={t("pnl.range.label")}
    />
  );

  // The baseline is projected by `plotSeries` rather than re-derived from its ticks: it
  // is a number, so `lib/money.ts` is the only module allowed to turn it into a
  // coordinate, and the same scale as the line is the difference between exact and nearly.
  // Null only on a refusal, where `available` is already false -- but the type says
  // `string | null` and an axis of bare numbers with no currency on it is the missing-is-
  // not-zero trap in its most literal form, so it takes the same branch as a series too
  // short to draw rather than being defaulted to an empty string.
  const currency = bars.currency;
  const geometry = bars.available
    ? plotSeries(
        { kind: "daily", points: priceSeries(bars) },
        WIDTH,
        HEIGHT,
        baseline.kind === "shown" ? baseline.value : null,
      )
    : null;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="label">
          {bars.through === null ? null : t("holding.price.through", { day: bars.through })}
        </div>
        {control}
      </div>

      {!bars.available ? (
        <p
          className="border-l-2 border-fg-stale py-1 pl-3 text-sm text-fg-muted"
          title={bars.unavailable_reason ?? undefined}
        >
          {t(`holding.price.unavailable.${bars.unavailable_kind ?? "unknown"}`, {
            symbol: bars.symbol ?? "",
          })}
        </p>
      ) : geometry === null || currency === null ? (
        // Fewer than two points is not an empty chart: a line through one price is a
        // shape that asserts a trend nobody measured.
        <p className="border-l-2 border-fg-stale py-1 pl-3 text-sm text-fg-muted">
          {t("holding.price.too_short", { days: bars.points.length })}
        </p>
      ) : (
        <>
          <div className="flex gap-2">
            <div className="relative w-28 shrink-0">
              {geometry.yTicks.map((tick) => (
                <span
                  key={tick.value}
                  className="label absolute right-0 -translate-y-1/2 whitespace-nowrap"
                  style={{ top: tick.top }}
                >
                  {fmtMoney(tick.value, currency)}
                </span>
              ))}
            </div>
            <div className="relative w-full">
              <svg
                viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
                className="h-40 w-full"
                preserveAspectRatio="none"
                role="img"
                aria-label={t("holding.price.figure", {
                  symbol: bars.symbol ?? "",
                  low: geometry.low,
                  high: geometry.high,
                })}
              >
                {geometry.yTicks.map((tick) => (
                  <line
                    key={tick.value}
                    x1="0"
                    x2={WIDTH}
                    y1={tick.top}
                    y2={tick.top}
                    className="stroke-grid"
                    strokeWidth="1"
                    vectorEffect="non-scaling-stroke"
                  />
                ))}
                {/* No fill under this line. A filled area reads as a quantity -- the rule
                    `plotSeries`' own comment states -- and the area under a price is not
                    one: it is a region tint standing where an amount would be. */}
                <path
                  d={geometry.path}
                  fill="none"
                  className="stroke-fg-muted"
                  strokeWidth="1.5"
                  vectorEffect="non-scaling-stroke"
                />
                {geometry.markY === null ? null : (
                  <line
                    x1="0"
                    x2={WIDTH}
                    y1={geometry.markY}
                    y2={geometry.markY}
                    className="stroke-fg-subtle"
                    strokeWidth="1"
                    strokeDasharray="4 3"
                    vectorEffect="non-scaling-stroke"
                  />
                )}
              </svg>
            </div>
          </div>

          {/* The x labels, in their own row rather than overlaid on the plot, and with the
              two ends anchored to their edges.

              `-translate-x-1/2` on every tick is what the first version did, and the last
              label at `left: 100%` then extended half its width past the right edge --
              into the chat rail, which is where it was reported from. `measure_layout.py`
              cannot see it: absolutely positioned elements are excluded from its overlap
              check, because overlap is what position exists for. `PnlChart` had already
              solved this and the fix is its rule, copied rather than reinvented: the
              first tick is left-aligned, the last is right-aligned, and only the middle
              ones are centred on their point. */}
          <div className="flex gap-2">
            <div className="w-28 shrink-0" />
            <div className="relative h-4 w-full">
              {geometry.xTicks.map((tick, index) => (
                <span
                  key={tick.label}
                  className={`label absolute whitespace-nowrap ${
                    index === 0
                      ? ""
                      : index === geometry.xTicks.length - 1
                        ? "-translate-x-full"
                        : "-translate-x-1/2"
                  }`}
                  style={{ left: tick.left }}
                >
                  {tick.label}
                </span>
              ))}
            </div>
          </div>

          {/* The sentence has to match the picture. `plotSeries` drops a mark outside the
              window's own price range rather than clamping it to an edge, so an average
              cost below a year's low is a baseline with no line -- and "the dashed line is
              your average cost" then names something that is not there. Found on AAPL over
              1M, where 250.55 sits under the whole window. */}
          <p className="mt-6 text-sm text-fg-muted">
            {baseline.kind === "shown"
              ? t(
                  geometry.markY === null
                    ? "holding.price.baseline.off_window"
                    : "holding.price.baseline",
                  { amount: fmtMoney(baseline.value, currency) },
                )
              : baseline.kind === "withheld"
                ? t(`holding.price.baseline.${baseline.reason}`)
                : t("holding.price.baseline.absent")}
          </p>
        </>
      )}
    </div>
  );
}

