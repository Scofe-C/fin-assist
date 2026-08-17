import { MISSING, fmtMoney, fmtSignedMoney } from "../../lib/money";
import { type Portfolio, unvaluedSymbols, weightsWithheld } from "../../lib/board";
import type { Translate } from "../../lib/i18n";

/**
 * The headline figures, ordered by what is knowable rather than by what is exciting.
 *
 * Cost basis, realized P&L and fees come out of the ledger and need no market, so
 * they are always true and are never `null`. Market value and unrealized P&L need
 * every position priced, and when one is not, both are withheld -- not summed over the
 * rows that worked.
 *
 * That is the decision this page is built on and it deserves its sentence here rather
 * than only in a docstring: a partial sum rendered as "market value" is read as the
 * portfolio's value by anyone who does not stop to check the banner, and the same
 * object is a tool result, so a partial sum would also be a figure a model could cite
 * inside a false sentence and have verified. The withheld cell says why, and every
 * priced row still states its own value in the table below.
 */
export function Kpis({ portfolio, t }: { portfolio: Portfolio; t: Translate }) {
  const currency = portfolio.base_currency;
  const unvalued = unvaluedSymbols(portfolio);

  return (
    <div>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-5">
        <Figure
          label={t("board.kpi.market_value")}
          value={portfolio.total_value === null ? MISSING : fmtMoney(portfolio.total_value, currency)}
          strong
        />
        <Figure
          label={t("board.kpi.unrealized")}
          value={
            portfolio.total_unrealized === null
              ? MISSING
              : fmtSignedMoney(portfolio.total_unrealized, currency)
          }
        />
        <Figure label={t("board.kpi.cost")} value={fmtMoney(portfolio.total_cost, currency)} />
        <Figure
          label={t("board.kpi.realized")}
          value={fmtSignedMoney(portfolio.total_realized, currency)}
        />
        <Figure label={t("board.kpi.fees")} value={fmtMoney(portfolio.total_fees, currency)} />
      </dl>

      {portfolio.total_value === null ? (
        <p className="text-secondary mt-3 text-sm">
          {t("board.kpi.withheld", {
            count: unvalued.length,
            total: portfolio.positions.length,
          })}
        </p>
      ) : weightsWithheld(portfolio) ? (
        // The other reason a weight column is all em dashes, and it is not a
        // withholding: a ledger sold down to zero really has no value for a position
        // to be a share of. Saying so beats reusing the sentence above, which would
        // claim a total was withheld when the total is right there and is zero.
        <p className="text-secondary mt-3 text-sm">{t("board.kpi.no_weights")}</p>
      ) : null}
    </div>
  );
}

function Figure({
  label,
  value,
  strong = false,
}: {
  label: string;
  value: string;
  strong?: boolean;
}) {
  return (
    <div>
      <dt className="label">{label}</dt>
      {/* `mono`, not `num`: right-alignment exists so a column of decimal points
          lines up, and these five figures are not a column. */}
      <dd className={`mono ${strong ? "text-lg" : "text-sm"} text-foreground`}>{value}</dd>
    </div>
  );
}
