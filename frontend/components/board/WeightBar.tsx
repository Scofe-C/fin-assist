import { MISSING, barWidth, fmtPct } from "../../lib/money";

/**
 * One position's share of the portfolio, as a bar and a figure.
 *
 * Not a chart, and not a chart library. Two holdings is not a donut -- a two-slice
 * donut is a worse bar -- and a proportional bar is one `div` that reads as the same
 * thing.
 *
 * `lightweight-charts` and `recharts` were dependencies here for a year, kept on the
 * reasoning that they would arrive with the first real series. The series arrived --
 * `daily_bar` holds three years and this page now draws two line charts -- and they were
 * still not used, because the reasoning was wrong about which way the requirement ran.
 * Both draw to a `<canvas>`, and this project's charts have to survive
 * `/reports/[id]/print`, a PDF and a mail body, none of which a canvas reaches. Server
 * rendered SVG is not the cheap substitute; it is the only one of the two that works
 * here. Uninstalled rather than left as an option nobody was going to take.
 *
 * The width comes from `lib/money.ts`, because a percentage out of a decimal string is
 * the one place this page would otherwise reach for the `Number` global. `barWidth`
 * returns null for an absent weight rather than "0%": a zero-width bar is
 * indistinguishable from a position that really is 0% of the portfolio, and the whole
 * reason the backend nulls every weight when coverage is incomplete is that a share of
 * a partial total is a false statement.
 *
 * The fill is a **neutral ink, not the interactive colour** it used to be.
 * FRONTEND_BRIEF.md section 3 reserves `--fg-interactive` for controls, links and
 * focus rings, and says outright that it must never appear inside a data cell or a
 * chart: if a reader sees that blue, something is pressable. This bar is not. A weight
 * is also not a direction of money, so it takes no hue at all -- the proportion is
 * carried by the length, which is the channel a bar actually has.
 */
export function WeightBar({ weight }: { weight: string | null }) {
  const width = barWidth(weight);
  if (width === null) return <span>{MISSING}</span>;

  return (
    <span className="inline-flex items-center gap-2">
      <span className="bg-rule relative inline-block h-1.5 w-16 align-middle">
        <span className="bg-fg-muted absolute inset-y-0 left-0" style={{ width }} />
      </span>
      {fmtPct(weight, 1)}
    </span>
  );
}
