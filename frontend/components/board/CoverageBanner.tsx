import { fmtPct } from "../../lib/money";
import { type Portfolio, unvaluedSymbols } from "../../lib/board";
import type { Translate } from "../../lib/i18n";

/**
 * Block 06's rule 2: the completeness of the aggregates, stated once at the top.
 *
 * Independent of rule 1 and both are needed. Rule 1 is about one number's age -- a
 * price from twenty minutes ago, greyed but shown. This is about a sum that is not
 * there at all, and a reader scanning rows would have to notice an absence to infer
 * it. An absence is exactly what nobody notices.
 *
 * It names the symbols rather than counting them. "3 holdings could not be priced"
 * sends a reader hunting; "AAPL could not be priced" is the whole answer. And the
 * coverage it quotes is `coverage_by_cost`, not the count -- one unpriced position
 * that is 1% of the money and one that is 70% of it read identically on a count.
 */
export function CoverageBanner({ portfolio, t }: { portfolio: Portfolio; t: Translate }) {
  const symbols = unvaluedSymbols(portfolio);
  if (symbols.length === 0) return null;

  return (
    <div className="border-serious bg-surface border-l-2 px-3 py-2">
      <p className="text-secondary text-sm">
        {t("board.banner", {
          symbols: symbols.join(", "),
          coverage: fmtPct(portfolio.coverage_by_cost, 1),
        })}
      </p>
    </div>
  );
}
