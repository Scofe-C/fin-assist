import { type Portfolio, unvaluedSymbols, weightsWithheld } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import { fmtMoney, fmtSignedMoney } from "../../lib/money";
import { Card } from "../primitives/Card";
import { StatusToken } from "../primitives/StatusToken";

/**
 * The headline figures, ordered by what is knowable rather than by what is exciting.
 *
 * Cost basis, realized P&L and fees come out of the ledger and need no market, so they
 * are always true and are never `null`. Market value and unrealized P&L need every
 * position priced, and when one is not, both are withheld -- not summed over the rows
 * that worked.
 *
 * **The order is fixed and market value does not come first.** page-portfolio.md is
 * explicit about it: a figure that is frequently `unavailable` must not hold the
 * position of most importance, because the first cell on the page is the one a reader
 * treats as the answer. So the three the ledger always answers lead, and the two that
 * can fail follow.
 *
 * That withholding is the decision this page is built on and it deserves its sentence
 * here rather than only in a docstring: a partial sum rendered as "market value" is
 * read as the portfolio's value by anyone who does not stop to check the banner, and
 * the same object is a tool result -- so a partial sum would also be a figure a model
 * could cite inside a false sentence and have verified. The withheld cards say why, and
 * every priced row still states its own value in the table below.
 *
 * **A withheld figure keeps its card and takes a dashed border.** It does not grey out
 * and it does not disappear: a missing card reads as a feature this product does not
 * have, rather than a number it could not produce. The dash is the same distinction the
 * `SegmentedControl` draws for a range with no data.
 */
export function Kpis({ portfolio, t }: { portfolio: Portfolio; t: Translate }) {
  const currency = portfolio.base_currency;
  const unvalued = unvaluedSymbols(portfolio);
  const withheld = portfolio.total_value === null;

  return (
    <div className="space-y-3">
      {/* The three the ledger always answers. Solid, and first. */}
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3">
        <Figure label={t("board.kpi.cost")} value={fmtMoney(portfolio.total_cost, currency)} strong />
        <Figure
          label={t("board.kpi.realized")}
          value={fmtSignedMoney(portfolio.total_realized, currency)}
        />
        <Figure label={t("board.kpi.fees")} value={fmtMoney(portfolio.total_fees, currency)} />
      </dl>

      {/* The two that need a market. On phones each takes a full row, because
          `unavailable` plus the reason underneath needs the width. */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Card dashed={withheld}>
          <Conditional
            label={t("board.kpi.market_value")}
            value={withheld ? null : fmtMoney(portfolio.total_value, currency)}
            t={t}
          />
        </Card>
        <Card dashed={portfolio.total_unrealized === null}>
          <Conditional
            label={t("board.kpi.unrealized")}
            value={
              portfolio.total_unrealized === null
                ? null
                : fmtSignedMoney(portfolio.total_unrealized, currency)
            }
            t={t}
          />
        </Card>
      </div>

      {withheld ? (
        <p className="mt-3 text-sm text-fg-muted">
          {t("board.kpi.withheld", {
            count: unvalued.length,
            total: portfolio.positions.length,
          })}
        </p>
      ) : weightsWithheld(portfolio) ? (
        // The other reason a weight column is all em dashes, and it is not a
        // withholding: a ledger sold down to zero really has no value for a position to
        // be a share of. Saying so beats reusing the sentence above, which would claim
        // a total was withheld when the total is right there and is zero.
        <p className="mt-3 text-sm text-fg-muted">{t("board.kpi.no_weights")}</p>
      ) : null}
    </div>
  );
}

function Conditional({
  label,
  value,
  t,
}: {
  label: string;
  value: string | null;
  t: Translate;
}) {
  return (
    <div>
      <dt className="label">{label}</dt>
      <dd className="mono text-lg text-fg">
        {value === null ? <StatusToken kind="unavailable" t={t} /> : value}
      </dd>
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
      {/* `mono`, not `num`: right-alignment exists so a column of decimal points lines
          up, and these are not a column. */}
      <dd className={`mono ${strong ? "text-lg" : "text-sm"} text-fg`}>{value}</dd>
    </div>
  );
}
