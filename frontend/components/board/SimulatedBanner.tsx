import { anySimulated, type Portfolio } from "../../lib/board";
import type { Translate } from "../../lib/i18n";

/**
 * One page-level sentence naming every price that did not come from a market.
 *
 * The per-row chips are not enough on their own: a reader scanning nine of them does not
 * conclude "every figure here is a fixture", which is what was true of this page for its
 * whole existence until the provenance unit. `STREAM_SOURCE` defaults to `replay`, so this
 * is the state a fresh clone is in -- the normal case, not an edge one.
 *
 * Same shape as `CoverageBanner`: a left rule and no fill. It is not an error, and hue is
 * reserved for the direction of money.
 *
 * The symbol list comes from `data_quality.simulated`, which the backend filled from
 * `domain/types.MARKET_SOURCES`. The frontend must never re-derive it from a provider name:
 * that allowlist has one producer on purpose, because a denylist of the fake writers fails
 * toward calling an unrecognised feed real.
 *
 * A component rather than four lines in each page, because `/` and `/holdings` read the same
 * endpoint and therefore make the same statement -- and a rendering decision copied into a
 * second consumer is the shape this codebase has paid for four times.
 */
export function SimulatedBanner({ portfolio, t }: { portfolio: Portfolio; t: Translate }) {
  if (!anySimulated(portfolio)) return null;
  return (
    <p className="border-l-2 border-fg-stale py-1 pl-3 text-sm text-fg-muted">
      {t("board.simulated.banner", {
        symbols: portfolio.data_quality.simulated.join(", "),
      })}
    </p>
  );
}
