import type { components } from "../../lib/api-types";
import type { Translate } from "../../lib/i18n";
import { fmtMoney } from "../../lib/money";
import { baseline } from "../../lib/money";
import type { Range } from "../../lib/pnl-view";
import { RANGES } from "../../lib/pnl-view";
import { SegmentedControl, type Segment } from "../primitives/SegmentedControl";

export type Pnl = components["schemas"]["PnlOut"];

/**
 * Unrealised P&L over the window, as a baseline series. `page-portfolio.md`'s v2 chart.
 *
 * **Unrealised P&L and not net worth**, which is the brief's decision and not a
 * simplification: average cost moves on every buy, so a net-worth line against a horizontal
 * cost line is wrong from the second purchase onward. Plotting the difference puts the thing
 * a reader wants -- am I up -- on the axis, with zero as the meaningful line.
 *
 * ## Server-rendered SVG, no chart library
 *
 * The geometry is `lib/money.baseline`, because turning a decimal string into a coordinate
 * is a number and that file is the only place allowed one. What arrives here is path text.
 * The alternative -- handing `lightweight-charts` a `number[]` -- would put every figure on
 * the page outside the one module that can be reasoned about, and would make this the first
 * client component on `/`. `WeightBar` already records the rule for the bar case.
 *
 * ## Hue is correct here, and only here
 *
 * Above zero is a gain and below it is a loss, which is the direction of money -- the one
 * thing section 2 lets colour encode. The fill is clipped into two halves at the axis rather
 * than split into two polygons, because splitting means interpolating where the line crosses
 * zero, and an interpolated crossing is a value nobody measured drawn as if measured.
 *
 * ## Three states, and none of them is an empty box
 *
 * A range this deployment cannot compute answers `available: false` with a reason, and the
 * segment stays pressable so it can say so. A window with too few stated days says that
 * instead of drawing a line through one point. And days that could not be stated are
 * reported as a count with the symbols responsible, because a gap plotted as continuous
 * reads as a flat market and a gap plotted as zero reads as a crash.
 */
const WIDTH = 720;
const HEIGHT = 160;

export function PnlChart({
  pnl,
  range,
  hrefFor,
  t,
}: {
  pnl: Pnl;
  range: Range;
  hrefFor: (range: Range) => string;
  t: Translate;
}) {
  const segments: readonly Segment[] = RANGES.map((value) => ({
    value,
    labelKey: `pnl.range.${value}`,
    // The reason lives with the answer: a segment is unavailable because the backend said
    // so for the range it was asked about, and only the pressed one carries prose. The
    // others get the generic key, which names what the range needs rather than guessing.
    reasonKey:
      value === range && !pnl.available
        ? "pnl.unavailable.pressed"
        : value === "1H" || value === "1D"
          ? "pnl.unavailable.intraday"
          : undefined,
  }));

  const control = (
    <SegmentedControl
      segments={segments}
      value={range}
      hrefFor={(value) => hrefFor(value as Range)}
      t={t}
      label={t("pnl.range.label")}
    />
  );

  const geometry = pnl.available ? baseline(pnl.points.map((p) => p.unrealized), WIDTH, HEIGHT) : null;
  const last = pnl.points.at(-1);

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="label">
          {pnl.available && pnl.start !== null && pnl.end !== null
            ? t("pnl.window", { start: pnl.start, end: pnl.end })
            : null}
        </div>
        {control}
      </div>

      {!pnl.available ? (
        // The backend's own sentence is English prose, so it goes in a `title` and the
        // visible copy is translated -- the rule `unavailable_reason` follows on a row.
        <p
          className="border-l-2 border-fg-stale py-1 pl-3 text-sm text-fg-muted"
          title={pnl.unavailable_reason ?? undefined}
        >
          {t("pnl.unavailable.body")}
        </p>
      ) : geometry === null ? (
        <p className="border-l-2 border-fg-stale py-1 pl-3 text-sm text-fg-muted">
          {t("pnl.too_short", { days: pnl.points.length })}
        </p>
      ) : (
        <>
          <svg
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
            className="h-40 w-full"
            preserveAspectRatio="none"
            role="img"
            aria-label={t("pnl.figure", {
              start: pnl.start ?? "",
              end: pnl.end ?? "",
              amount: fmtMoney(last?.unrealized ?? null, pnl.base_currency),
            })}
          >
            <defs>
              {/* Two clips at the axis, so one path can fill in two colours. */}
              <clipPath id="pnl-above">
                <rect x="0" y="0" width={WIDTH} height={geometry.zeroY} />
              </clipPath>
              <clipPath id="pnl-below">
                <rect x="0" y={geometry.zeroY} width={WIDTH} height={HEIGHT} />
              </clipPath>
            </defs>
            <path d={geometry.areaAbove} className="fill-fill-up" clipPath="url(#pnl-above)" />
            <path d={geometry.areaBelow} className="fill-fill-down" clipPath="url(#pnl-below)" />
            {/* The zero line, in the same hairline the tables use: it is a rule, not data. */}
            <line
              x1="0"
              x2={WIDTH}
              y1={geometry.zeroY}
              y2={geometry.zeroY}
              className="stroke-border"
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
            <path
              d={geometry.path}
              fill="none"
              className="stroke-fg-muted"
              strokeWidth="1.5"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
          <div className="mt-1 flex flex-wrap justify-between gap-2">
            <span className="label">
              {t("pnl.low", { amount: fmtMoney(geometry.low, pnl.base_currency) })}
            </span>
            {/* The count is not decoration: one withheld day at the start of a year is a
                history that begins late and two hundred is a feed that is not there, and the
                symbols say which holding is responsible. */}
            {pnl.withheld_days > 0 ? (
              <span className="label text-fg-stale">
                {t("pnl.withheld", {
                  days: pnl.withheld_days,
                  symbols: pnl.incomplete.join(", "),
                })}
              </span>
            ) : null}
            <span className="label">
              {t("pnl.high", { amount: fmtMoney(geometry.high, pnl.base_currency) })}
            </span>
          </div>
        </>
      )}
    </div>
  );
}
