import {
  absentValueToken,
  fxConversion,
  ledgerToneClass,
  pnlToneClass,
  rowIsValued,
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
        {/* **In the instrument's currency, not the base currency**, and getting this
            wrong was a real defect this page shipped for one commit. `value_positions` puts
            `position.cost_basis` on the row untouched: `cost_in_base` exists inside that
            function and is never carried out, because a row whose currency has no rate must
            still be able to state what it cost. So a EUR holding's cost basis is EUR, and
            labelling it USD would be a figure off by the exchange rate under a label that
            looks right.

            The internal check that should have caught it immediately: cost basis is quantity
            times average cost, and the line above already labels average cost
            `row.currency`. Two adjacent figures in one derivation cannot be in two
            currencies. Same for realised P&L and fees below -- ARCHITECTURE's own note on
            `total_realized` / `total_fees` says they are summed **unconverted** and are exact
            only while one currency is in play. Only `market_value` and `unrealized` are in
            base, because only those two are what a rate was applied to. */}
        <Fact
          label={t("holding.fact.cost_basis")}
          value={fmtMoney(row.cost_basis, row.currency)}
        />
        {/* The one figure in this block that carries the money channel, and the only one
            that can. Quantity, average cost and cost basis are magnitudes; a realised
            figure is a gain or a loss, which is what the red/green pair is reserved for --
            and `ReportBody`'s `SIGNED_PNL` has been colouring the same figure since it was
            written, so this was one product with two answers about one number.

            `ledgerToneClass` and not `pnlToneClass`: that one greys a stale row, because
            everything derived from a stale price is stale. Nothing here came from a price.

            The portfolio-level `total_realized` on `Kpis` deliberately does **not** get
            this. ARCHITECTURE's `an instrument in a currency nobody held before` says that
            sum is taken **unconverted**, so it is exact only while one currency is in play
            -- and a direction of money asserted over a mixed-currency sum is a claim the
            arithmetic does not support. This row is in the instrument's own currency, which
            is what makes it safe here and not there. */}
        <Fact
          label={t("holding.fact.realized")}
          value={fmtSignedMoney(row.realized_pnl, row.currency)}
          tone={ledgerToneClass(row.realized_pnl, row.currency)}
        />
      </dl>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Card dashed={!valued}>
          {valued ? (
            <Fact
              label={t("holding.fact.market_value")}
              value={fmtMoney(row.market_value, currency)}
            />
          ) : (
            <Unavailable row={row} label={t("holding.fact.market_value")} lastKnown t={t} />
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
            // The label is a prop, because both cards render this and the withheld state is
            // where the two are hardest to tell apart. It said "Market value" on both until a
            // review caught it: an unpriced holding showed that figure's name twice, never
            // named unrealised P&L at all, and printed the last-known-price line under each.
            // Invisible to every check run here -- all ten demo instruments are priced, so
            // this branch never rendered, and `vitest.config.ts` is node-only. It is also the
            // one state `page-holding-detail.md`'s acceptance criterion 1 singles out by name.
            <Unavailable row={row} label={t("holding.fact.unrealized")} t={t} />
          )}
        </Card>
      </div>

      {/* Both fees and the conversion, when there is one. `fxConversion` carries the rate
          **and** its date, read off the conversion the arithmetic actually multiplied by --
          so this line cannot describe a different rate from the one the figures used. */}
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        <Fact label={t("holding.fact.fees")} value={fmtMoney(row.total_fees, row.currency)} />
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
function Unavailable({
  row,
  label,
  lastKnown,
  t,
}: {
  row: PositionRow;
  /** The figure this card would have held. Both cards render this component. */
  label: string;
  /**
   * Whether to print the last known price beneath the token.
   *
   * One card only, and it is the market value's. Both figures are missing for the same
   * reason, so pointing at the same price twice adds a line and says nothing -- and rendering
   * it revealed exactly that: `last known 48.25 USD, 2d old` under both cards. The price is
   * what market value is one multiplication away from, which makes that the card where it
   * explains something.
   */
  lastKnown?: boolean;
  t: Translate;
}) {
  // `board.absentValueToken`, not a ternary here. Three of the five renderings have no figure
  // and they take three different tokens; this component and the page's header chip were both
  // spelling that mapping out, which is the second-consumer point the cross-block table names
  // as the moment to move it.
  const token = absentValueToken(row);
  return (
    <div>
      <dt className="label">{label}</dt>
      <dd className="mt-0.5">
        {token === null ? null : (
          <StatusToken kind={token} t={t} title={row.unavailable_reason ?? undefined} />
        )}
      </dd>
      {/* The third display tier: print the last known price and its age rather than only a
          token, so a feed that died is distinguishable from an instrument nobody streams. */}
      {!lastKnown || row.price === null ? null : (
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
  tone = "",
}: {
  label: string;
  value: string;
  strong?: boolean;
  /** The ink class from `lib/board`, for the one fact that has a direction. Empty otherwise. */
  tone?: string;
}) {
  return (
    <div>
      <dt className="label">{label}</dt>
      <dd className={`num ${strong ? "text-lg" : "text-sm"} ${tone}`}>{value}</dd>
    </div>
  );
}
