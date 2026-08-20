import { fmtMoney, fmtPct, fmtSignedMoney } from "../../lib/money";
import { type Figure, figureFormat, figureState } from "../../lib/reports-view";
import type { Translate } from "../../lib/i18n";
import { StatusToken } from "../primitives/StatusToken";

/**
 * One figure from a facts document, or the token that replaces it.
 *
 * The whole of "missing is not zero" at its last boundary. A withheld figure
 * renders `StatusToken`, which is a two-word label in the column whose value it
 * replaces -- not a dash, not a blank, and not a zero. *Why* it is withheld is not
 * here: it is one line, it would be a sentence inside a cell, and there are up to
 * eleven of them on one report. `WithheldList` says it once per cause at the end.
 *
 * ## The formatter is chosen by `figureFormat` and never inline
 *
 * A ratio and an amount are both decimal strings on the wire, so nothing in the
 * type system separates them and the failure is silent: `0.0848` through the money
 * formatter reads `0.08 USD`, which is a very small amount of money rather than an
 * 8.48% return. That decision is a value in `lib/reports-view.ts` with a test, for
 * the reason the cross-block table gives -- `vitest.config.ts` is node-only, so a
 * choice made in JSX is a choice with no possible test.
 *
 * ## Hue only where the value is a direction of money
 *
 * `signed` is opt-in rather than derived from the sign, because most figures here
 * are not directions. An opening value, a concentration index and a session count
 * are all magnitudes, and colouring them would make the one rule this design has
 * about hue mean nothing.
 */
export function FigureValue({
  section,
  field,
  figure,
  currency,
  t,
  signed = false,
}: {
  section: string;
  field: string;
  figure: Figure;
  currency: string;
  t: Translate;
  signed?: boolean;
}) {
  const state = figureState(figure);
  if (state.kind === "unavailable") {
    return <StatusToken kind="unavailable" t={t} />;
  }

  const format = figureFormat(section, field);
  if (format === "count") return <span className="num">{state.value}</span>;
  if (format === "ratio") return <span className="num">{fmtPct(state.value)}</span>;
  return (
    <span className="num">
      {signed
        ? fmtSignedMoney(state.value, currency)
        : fmtMoney(state.value, currency)}
    </span>
  );
}
