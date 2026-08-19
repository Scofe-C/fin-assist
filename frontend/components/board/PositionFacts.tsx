import {
  fxConversion,
  pnlToneClass,
  rowIsValued,
  rowState,
  staleLabelKey,
  type PositionRow,
} from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import { ageParts, fmtMoney, fmtPct, fmtQty, fmtSignedMoney } from "../../lib/money";
import { Card } from "../primitives/Card";
import { StatusToken } from "../primitives/StatusToken";

/**
 * One holding's position facts, and the method note that is never absent.
 *
 * `page-holding-detail.md` orders these four-then-two, and the split is the same one `Kpis`
 * makes for the portfolio: quantity, average cost, cost basis and realised P&L come out of
 * the ledger and are always true, while market value and unrealised P&L need a price. The two
 * that can fail keep their cards and take a dashed border -- a missing card reads as a
 * feature this product does not have rather than a figure it could not produce.
 *
 * ## The method note is the point of the block, not a footnote
 *
 * "Average cost. A sale does not change the average; it reduces the quantity." That one line
 * is the whole difference between average-cost and FIFO, and the spec's acceptance criterion
 * 1 requires it **in every state, including when every market figure failed** -- so it is
 * rendered outside the conditional and above nothing. It is the single most likely source of
 * a reader believing a number is wrong, and it belongs where the number is rather than in a
 * help page nobody opens.
 *
 * ## Buy fees are capitalised, and that is stated too
 *
 * `domain/ledger._buy` adds the fee into the cost, so the average cost on this page is
 * higher than the price that was paid per share. Without the note a reader reconciling
 * against a broker statement finds a discrepancy and has no way to learn it is deliberate.
 */
export function PositionFacts({
  row,
  currency,
  t,
}: {
  row: PositionRow;
  currency: string;
  t: Translate;
}) {
  const valued = rowIsValued(row);
  const fx = fxConversion(row);

  return (
    <div className="space-y-3">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        <Fact label={t("holding.fact.quantity")} value={fmtQty(row.quantity)} strong />
        {/* In the instrument's own currency, which is not the base currency on a foreign
            row. Labelled with that currency rather than the portfolio's, because an average
            cost converted at today's rate would be a figure no transaction happened at. */}
        <Fact
          label={t("holding.fact.avg_cost", { currency: row.currency })}
          value={fmtMoney(row.avg_cost, row.currency)}
        />
        <Fact label={t("holding.fact.cost_basis")} value={fmtMoney(row.cost_basis, currency)} />
        <Fact
          label={t("holding.fact.realized")}
          value={fmtSignedMoney(row.realized_pnl, currency)}
        />
      </dl>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Card dashed={!valued}>
          {valued ? (
            <Fact label={t("holding.fact.market_value")} value={fmtMoney(row.market_value, currency)} />
          ) : (
            <Unavailable row={row} t={t} />
          )}
        </Card>
        <Card dashed={!valued}>
          {valued ? (
            <div>
              <dt className="label">{t("holding.fact.unrealized")}</dt>
              <dd className={`num text-lg ${pnlToneClass(row)}`}>
                {fmtSignedMoney(row.unrealized, currency)}
                {row.unrealized_pct === null ? null : (
                  <span className="label ml-2">{fmtPct(row.unrealized_pct)}</span>
                )}
              </dd>
            </div>
          ) : (
            <Unavailable row={row} t={t} />
          )}
        </Card>
      </div>

      {/* Both fees and the conversion, when there is one. `fxConversion` carries the rate
          **and** its date, read off the conversion the arithmetic actually multiplied by --
          so this line cannot describe a different rate from the one the figures used. */}
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        <Fact label={t("holding.fact.fees")} value={fmtMoney(row.total_fees, currency)} />
        {row.first_acquired === null ? null : (
          <Fact label={t("holding.fact.first_acquired")} value={row.first_acquired} />
        )}
        {fx === null ? null : (
          <Fact
            label={t("holding.fact.fx", { currency: row.currency, base: currency })}
            value={t("board.fx.at", { rate: fx.rate, date: fx.date })}
          />
        )}
      </dl>

      {/* Acceptance criterion 1. Outside every conditional above, on purpose. */}
      <p className="text-xs text-fg-muted">{t("holding.method")}</p>
    </div>
  );
}

/**
 * A figure that could not be computed, with the state that explains it.
 *
 * Four causes reach here and they are not one sentence. `rowState` distinguishes them --
 * `unavailable` had a price and it is too old to present as current, `missing` never had
 * one, `no_fx_rate` has a current price in a currency nothing can convert -- and the
 * backend's own diagnostic goes into a `title`, where a number like "2847s old, past the
 * 600s threshold for XNAS" is one hover away without being English text in a Chinese UI.
 */
function Unavailable({ row, t }: { row: PositionRow; t: Translate }) {
  const state = rowState(row);
  return (
    <div>
      <dt className="label">{t("holding.fact.market_value")}</dt>
      <dd className="mt-0.5">
        <StatusToken
          kind={state === "missing" ? "no_price" : state === "no_fx_rate" ? "no_fx_rate" : "unavailable"}
          t={t}
          title={row.unavailable_reason ?? undefined}
        />
      </dd>
      {/* The third display tier: print the last known price and its age rather than only a
          token, so a feed that died is distinguishable from an instrument nobody streams. */}
      {row.price === null ? null : (
        <p className="label mt-1">
          {t("holding.last_price", {
            price: fmtMoney(row.price, row.currency),
            // The same `ageParts` split every other age on the product goes through: the
            // parts come out of `lib/money.ts` and the wording comes out of the catalogue,
            // because "47m old" has no Chinese form that is a translation of the English
            // string. A null age falls back to the source label -- a settled close is dated
            // rather than aged, so there is no number of seconds to state.
            age: describeAge(row, t),
          })}
        </p>
      )}
    </div>
  );
}

function describeAge(row: PositionRow, t: Translate): string {
  const age = ageParts(row.price_age_seconds);
  return age === null ? t(staleLabelKey(row)) : t(`token.age.${age.unit}`, { n: age.n });
}

function Fact({
  label,
  value,
  strong,
}: {
  label: string;
  value: string;
  strong?: boolean;
}) {
  return (
    <div>
      <dt className="label">{label}</dt>
      <dd className={`num ${strong ? "text-lg" : "text-sm"}`}>{value}</dd>
    </div>
  );
}
