import type { components } from "../../lib/api-types";
import type { Translate } from "../../lib/i18n";
import { fmtMoney, plotSeries } from "../../lib/money";
import type { PlotMark } from "../../lib/money";
import type { Range } from "../../lib/pnl-view";
import {
  RANGES,
  isMinuteResolution,
  plotInput,
  tickLabel,
  tooShortKey,
  unavailableKey,
  windowKey,
  withheldKey,
} from "../../lib/pnl-view";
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
 * The geometry is `lib/money.plotSeries`, because turning a decimal string into a coordinate
 * is a number and that file is the only place allowed one. What arrives here is path text
 * and percentages. The alternative -- handing a charting library a `number[]` -- would put
 * every figure on the page outside the one module that can be reasoned about, and would make
 * this the first client component on `/`. `WeightBar` already records the rule for the bar,
 * and why the two libraries that were installed for this job were uninstalled unused.
 *
 * ## The axes are HTML, the plot is SVG
 *
 * `preserveAspectRatio="none"` stretches the viewBox to the container, which is what lets a
 * 720-unit path fill any width -- and it would stretch an SVG `<text>` with it, so the tick
 * labels would be horizontally distorted by exactly the amount the box was resized. They are
 * therefore HTML positioned at the percentages `plotSeries` returns, which is the same route
 * `WeightBar` takes: a proportional thing is a div.
 *
 * The x labels only render when the axis really is time. When a stamp fails its shape check
 * the series falls back to index positions and `plotSeries` returns no ticks at all -- a
 * label under an index axis would assert a spacing that is not there.
 *
 * ## Hue is correct here, and only here
 *
 * Above zero is a gain and below it is a loss, which is the direction of money -- the one
 * thing section 2 lets colour encode. The fill is clipped into two halves at the axis rather
 * than split into two polygons, because splitting means interpolating where the line crosses
 * zero, and an interpolated crossing is a value nobody measured drawn as if measured.
 *
 * With zero off the domain the fill changes meaning rather than disappearing. It closes on
 * the bottom of the box instead of on the axis, takes the single colour every value in the
 * window shares, and is **not clipped** -- there is no axis to clip it against. What it says
 * is "this whole window was a gain", which is true; what it no longer says is how far from
 * break-even, and the y labels are what keep that from being read into it.
 *
 * ## The chart carries its own numbers
 *
 * The extremes label the points that produced them, and a daily range has no heading. Both
 * were the same defect: text around a chart repeating what the chart now says. `low ...
 * high ...` in a footer asked a reader to match two numbers to two places by eye, and it
 * existed because there was no y axis; a heading reading `2026-07-25 to 2026-08-24` printed
 * the first and last x labels a second time. The minute view keeps its heading, because its
 * x labels are times of day and nothing else names the day.
 *
 * ## Three states, and none of them is an empty box
 *
 * A range this deployment cannot compute answers `available: false` with a reason, and the
 * segment stays pressable so it can say so. A window with too few stated points says that
 * instead of drawing a line through one of them. And points that could not be stated are
 * reported as a count with the symbols responsible, because a gap plotted as continuous
 * reads as a flat market and a gap plotted as zero reads as a crash.
 */
const WIDTH = 720;
const HEIGHT = 160;

/**
 * One extreme, marked and labelled on the point that produced it.
 *
 * The label is centred on the point's own y and extends away from the nearer vertical edge,
 * both decided in `lib/money.ts` -- which side to extend to is a comparison of a coordinate
 * against half the width, and a coordinate is a number.
 *
 * ## Why it is not the same treatment as a tick
 *
 * It was, and that was the defect: every string on this chart wore `.label`, so a figure
 * measured off the series looked exactly like the axis furniture beside it. Three things
 * separate them, and **none of them is hue** -- red and green mean gain and loss here more
 * literally than anywhere else in the product, and a green high beside a red low would say
 * this window's peak was a profit and its trough a loss. On a portfolio up all month both
 * are profits. The rule that forbids it is the same one freshness and alert state follow:
 * separate by structure, ink weight or a text label, never by colour.
 *
 * So: **ink weight** -- primary `--fg` against the axis's `--fg-muted`, which is the
 * page's existing furniture-versus-data distinction. **Case** -- `.label` is uppercase and
 * letter-spaced because it names things; this is a measured value and wears `mono` in its
 * natural case, like every other figure on the page. And **structure** -- a dot on the
 * point itself, so the label is anchored to something visible rather than floating at a
 * height a reader has to trust.
 *
 * The dot is HTML rather than an SVG `<circle>` for the reason the labels are: the plot
 * carries `preserveAspectRatio="none"`, and a circle inside it would be drawn as an
 * ellipse whose eccentricity is whatever the container width happens to be.
 */
function ExtremeLabel({ mark, text }: { mark: PlotMark; text: string }) {
  return (
    <>
      <span
        aria-hidden="true"
        className="absolute h-1.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-fg"
        style={{ left: mark.left, top: mark.top }}
      />
      <span
        className={`mono absolute -translate-y-1/2 whitespace-nowrap text-[0.6875rem] text-fg ${
          mark.anchor === "start" ? "translate-x-2.5" : "translate-x-[calc(-100%-0.625rem)]"
        }`}
        style={{ left: mark.left, top: mark.top }}
      >
        {text}
      </span>
    </>
  );
}

export function PnlChart({
  pnl,
  range,
  hrefFor,
  showRange = true,
  t,
}: {
  pnl: Pnl;
  range: Range;
  hrefFor: (range: Range) => string;
  /**
   * Whether to render the range control, or leave it to whatever already carries one.
   *
   * The holding page merged this chart into the price block, and both charts read the same
   * `?range=`, so drawing both controls put two identical segmented controls in one panel
   * -- the same choice offered twice, where pressing either does the same thing.
   *
   * Dropping it costs nothing that is not said elsewhere: the pressed segment's `reasonKey`
   * is a second telling of the refusal the body already prints as a sentence, so the reason
   * survives without the control.
   */
  showRange?: boolean;
  t: Translate;
}) {
  // Only the pressed segment carries a reason, because it is the only one anything
  // authoritative has been said about. Nothing is pre-marked: `1H` was the sole member of
  // that list and is no longer offered at all, and `1D` left it in Unit 22 when minute bars
  // gave it something to answer from.
  const segments: readonly Segment[] = RANGES.map((value) => ({
    value,
    labelKey: `pnl.range.${value}`,
    reasonKey:
      value === range && !pnl.available ? unavailableKey(pnl.unavailable_kind) : undefined,
  }));

  const control = !showRange ? null : (
    <SegmentedControl
      segments={segments}
      value={range}
      hrefFor={(value) => hrefFor(value as Range)}
      t={t}
      label={t("pnl.range.label")}
    />
  );

  const geometry = pnl.available ? plotSeries(plotInput(pnl), WIDTH, HEIGHT) : null;
  const heading = windowKey(pnl);
  const last = pnl.points.at(-1);

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        {/* Only the minute view keeps a heading, and the asymmetry is the point: its x
            labels are times of day, so nothing else on the block says which day. On a
            daily range the first and last x labels *are* the window, and printing it again
            above the chart was the same two dates twice. */}
        <div className="label">
          {heading !== null && pnl.available && pnl.start !== null
            ? t(heading, { day: pnl.start })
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
          {t(unavailableKey(pnl.unavailable_kind), { symbol: pnl.symbol ?? "" })}
        </p>
      ) : geometry === null ? (
        <p className="border-l-2 border-fg-stale py-1 pl-3 text-sm text-fg-muted">
          {t(tooShortKey(pnl), { days: pnl.points.length })}
        </p>
      ) : (
        <>
          {/* The y labels sit in their own column rather than over the plot, so a long figure
              cannot land on the line. The plot keeps the rest of the row.

              The width is measured, not guessed: `.label` is 11px mono at 0.08em, so a
              thirteen-character `70,000.00 USD` needs about 97px, and these are positioned
              `absolute right-0` with nothing clipping them -- at 80px the overflow would
              have gone left, out of the card, silently. */}
          <div className="flex gap-2">
            <div className="relative w-28 shrink-0">
              {geometry.yTicks.map((tick) => (
                <span
                  key={tick.value}
                  className="label absolute right-0 -translate-y-1/2 whitespace-nowrap"
                  style={{ top: tick.top }}
                >
                  {fmtMoney(tick.value, pnl.base_currency)}
                </span>
              ))}
            </div>
            <div className="relative w-full">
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
              {geometry.zeroY === null ? null : (
                <defs>
                  {/* Two clips at the axis, so one path can fill in two colours. */}
                  <clipPath id="pnl-above">
                    <rect x="0" y="0" width={WIDTH} height={geometry.zeroY} />
                  </clipPath>
                  <clipPath id="pnl-below">
                    <rect x="0" y={geometry.zeroY} width={WIDTH} height={HEIGHT} />
                  </clipPath>
                </defs>
              )}
              {/* The grid is solid, because a dashed grid competes with the line for
                  attention and reads as data of its own -- and it wears `--grid`, which is
                  its own token. `--rule` and `--border` are both around 1.1-1.3:1 and both
                  measured as no grid at all across open space: recessive and invisible are
                  not the same thing, and four labels with no lines to sit on are numbers
                  floating beside a picture. */}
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
              {/* The clip is applied only when zero is on screen. With zero off the domain
                  exactly one area comes back, already entirely on its own side, and
                  clipping it against an axis that is not there would erase it. */}
              {geometry.areaAbove === null ? null : (
                <path
                  d={geometry.areaAbove}
                  className="fill-fill-up"
                  clipPath={geometry.zeroY === null ? undefined : "url(#pnl-above)"}
                />
              )}
              {geometry.areaBelow === null ? null : (
                <path
                  d={geometry.areaBelow}
                  className="fill-fill-down"
                  clipPath={geometry.zeroY === null ? undefined : "url(#pnl-below)"}
                />
              )}
              {/* The zero line is a step heavier than the grid, because it is the one line
                  on the chart that means something: the grid says how far apart the numbers
                  are, this says which side of nothing you are on. Absent when zero is
                  outside the domain, which is when it would be a rule at the edge of the box
                  claiming to be the axis. */}
              {geometry.zeroY === null ? null : (
                <line
                  x1="0"
                  x2={WIDTH}
                  y1={geometry.zeroY}
                  y2={geometry.zeroY}
                  className="stroke-fg-subtle"
                  strokeWidth="1"
                  vectorEffect="non-scaling-stroke"
                />
              )}
              <path
                d={geometry.path}
                fill="none"
                className="stroke-fg-muted"
                strokeWidth="1.5"
                vectorEffect="non-scaling-stroke"
              />
            </svg>
            {/* The extremes label the points that produced them. They used to be a footer
                row reading "low ... high ...", which made a reader match two numbers to two
                places on a line by eye -- and, with no y axis at the time, that was the only
                way to know the scale at all. The axis does that job now, so these can say
                *where* rather than merely *what*. HTML, not `<text>`, for the reason every
                other label here is. */}
            {geometry.extremes === null ? null : (
              <>
                <ExtremeLabel
                  mark={geometry.extremes.high}
                  text={t("pnl.high", { amount: fmtMoney(geometry.high, pnl.base_currency) })}
                />
                <ExtremeLabel
                  mark={geometry.extremes.low}
                  text={t("pnl.low", { amount: fmtMoney(geometry.low, pnl.base_currency) })}
                />
              </>
            )}
            </div>
          </div>

          {/* The x labels line up under the plot, so the empty box on the left matches the
              y column exactly. Each label is a stamp out of the series, not an interpolated
              one, and the ends are pulled inside the box so they cannot overhang it. */}
          {geometry.xTicks.length === 0 ? null : (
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
                    {tickLabel(pnl, tick.label)}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* The count is not decoration: one withheld day at the start of a year is a
              history that begins late and two hundred is a feed that is not there, and the
              symbols say which holding is responsible. It keeps its own line now that the
              extremes have left this row -- it is a caveat about the data, not a reading
              off the chart, and the two were sharing a row for no reason but symmetry. */}
          {pnl.withheld_days > 0 ? (
            <p className="label mt-1 text-fg-stale">
              {t(withheldKey(pnl), {
                days: pnl.withheld_days,
                symbols: pnl.incomplete.join(", "),
              })}
            </p>
          ) : null}
          {/* Said rather than implied. A flat stretch of an intraday line has two causes --
              a shut exchange and a minute nothing traded in -- and without `market_clock`
              nothing here can tell them apart. Neither is a gap, because in both cases the
              price is known, so `withheld_minutes` correctly stays at zero and the
              ambiguity has nowhere else to be stated. */}
          {isMinuteResolution(pnl) ? (
            <p className="label mt-1 text-fg-muted">{t("pnl.minute.note")}</p>
          ) : null}
        </>
      )}
    </div>
  );
}
