import { asOfMix, timestampUtc, type Portfolio } from "../../lib/board";
import type { Translate } from "../../lib/i18n";

/**
 * The one timestamp that stands for a whole page of figures, and what it says when it
 * cannot stand for all of them.
 *
 * `PortfolioOut.as_of` is the oldest contributing price -- see `asOfMix` for why that is
 * right and stays right. Overnight it sits on the US close while crypto is live, so the
 * header reads as broken while being exactly correct. The second line is what makes the
 * first one legible: it says the header is a minimum, over how many priced holdings, and
 * where the other end of the span is.
 *
 * A component rather than the same four lines in two pages: `/` and `/holdings` read the
 * same endpoint and therefore make the same statement, and a rendering decision copied
 * into a second consumer is the shape this codebase has paid for four times over. The
 * holding detail page deliberately does **not** use it -- one row's price is not an
 * envelope, and it renders that row's own moment instead.
 *
 * No hue and no fill. Freshness separates by structure, and this is one more line.
 */
export function AsOfEnvelope({ portfolio, t }: { portfolio: Portfolio; t: Translate }) {
  if (portfolio.as_of === null) return null;
  const mix = asOfMix(portfolio);
  return (
    <div className="flex flex-col items-end">
      <span className="label">{t("board.as_of", { at: timestampUtc(portfolio.as_of) })}</span>
      {mix.kind === "mixed" ? (
        <span className="label">
          {t("board.as_of.mixed", {
            total: String(mix.total),
            at: timestampUtc(mix.newest),
          })}
        </span>
      ) : null}
    </div>
  );
}
