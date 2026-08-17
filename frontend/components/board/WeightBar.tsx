import { MISSING, barWidth, fmtPct } from "../../lib/money";

/**
 * One position's share of the portfolio, as a bar and a figure.
 *
 * Not a chart, and not a chart library. Two holdings is not a donut -- a two-slice
 * donut is a worse bar -- and `lightweight-charts` and `recharts` arrive with the
 * first real series, which needs the daily history this database does not have yet.
 * A proportional bar is one `div` and it reads as the same thing.
 *
 * The width comes from `lib/money.ts`, because a percentage out of a decimal string is
 * the one place this page would otherwise be tempted into `Number()`. `barWidth`
 * returns null for an absent weight rather than "0%": a zero-width bar is
 * indistinguishable from a position that really is 0% of the portfolio, and the whole
 * reason the backend nulls every weight when coverage is incomplete is that a share of
 * a partial total is a false statement.
 */
export function WeightBar({ weight }: { weight: string | null }) {
  const width = barWidth(weight);
  if (width === null) return <span>{MISSING}</span>;

  return (
    <span className="inline-flex items-center gap-2">
      <span className="bg-border relative inline-block h-1.5 w-16 align-middle">
        <span className="bg-accent absolute inset-y-0 left-0" style={{ width }} />
      </span>
      {fmtPct(weight, 1)}
    </span>
  );
}
