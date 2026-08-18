import {
  type Portfolio,
  type PositionRow,
  hasLastKnownPrice,
  rowTier,
  staleLabelKey,
  timeOfDayUtc,
} from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import { MISSING, fmtMoney, fmtPct, fmtQty, fmtSignedMoney } from "../../lib/money";
import { WeightBar } from "./WeightBar";

/**
 * Block 06's rule 1, which is where this page earns its keep.
 *
 * Three renderings, and the third is the one that matters:
 *
 *   priced    normal, with the price's own time beside it
 *   stale     the whole row greyed, every figure still shown, the age on hover
 *   unvalued  price, market value, unrealized and weight replaced by one cell
 *             saying the data is unavailable -- plus the last known price when
 *             there is one
 *
 * **The greying is on the `<tr>`, deliberately.** Market value and unrealized P&L are
 * both that one price times something, so they are exactly as old as it is; greying
 * only the price cell would leave two derived figures looking current.
 *
 * **The swallow is a `colSpan`, not four em dashes.** Four cells reading "--" invite
 * the reader to hunt for a number that is not missing but *uncomputable*: with no
 * usable price there is no market value to round, no P&L to sign and no weight to
 * draw, and the backend says so by sending null for all four together. One cell with
 * one sentence is the honest shape, and it has room for the reason.
 *
 * `unavailable_reason` is backend prose and therefore English in a Chinese UI. It goes
 * in a `title` attribute rather than the cell: the visible copy is translated, and the
 * diagnostic ("1847s old, past the 600s threshold for XNAS") is one hover away for
 * whoever needs the number.
 */
export function HoldingsTable({ portfolio, t }: { portfolio: Portfolio; t: Translate }) {
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="border-border border-b">
          <Th>{t("board.col.symbol")}</Th>
          <Th numeric>{t("board.col.quantity")}</Th>
          <Th numeric>{t("board.col.avg_cost")}</Th>
          <Th numeric>{t("board.col.price")}</Th>
          <Th numeric>{t("board.col.market_value")}</Th>
          <Th numeric>{t("board.col.unrealized")}</Th>
          <Th numeric>{t("board.col.weight")}</Th>
        </tr>
      </thead>
      <tbody>
        {portfolio.positions.map((row) => (
          // `instrument` is UNIQUE (exchange, display_symbol), so a dual-listed
          // symbol is two rows and the symbol alone is not an identity. The
          // wire row carries no `instrument_id` on purpose -- it would be a
          // field with no reader until a page links to one.
          <Row
            key={`${row.exchange}:${row.symbol}`}
            row={row}
            base={portfolio.base_currency}
            t={t}
          />
        ))}
      </tbody>
    </table>
  );
}

function Row({ row, base, t }: { row: PositionRow; base: string; t: Translate }) {
  const tier = rowTier(row);
  return (
    <tr
      className={`border-border border-b last:border-0 ${tier === "priced" ? "" : "row-stale"}`}
      title={row.unavailable_reason ?? undefined}
    >
      <td className="mono py-1.5">
        {row.symbol}
        <span className="label ml-2">{row.exchange}</span>
        {tier === "stale" ? (
          // Why it is greyed, not merely that it is: a settled close and a late
          // tick are both "stale" and call for different reading.
          <span className="label ml-2">{t(staleLabelKey(row))}</span>
        ) : null}
      </td>
      <td className="num py-1.5">{fmtQty(row.quantity)}</td>
      <td className="num py-1.5">{fmtMoney(row.avg_cost, row.currency)}</td>

      {tier === "unvalued" ? (
        // One cell for the four columns that depend on a usable price. See above.
        <td className="text-secondary py-1.5 pl-4 text-left" colSpan={4}>
          {t("common.unavailable")}
          {hasLastKnownPrice(row) ? (
            <span className="ml-2">
              {t("common.last_known", {
                price: fmtMoney(row.price, row.currency),
                at: timeOfDayUtc(row.price_as_of ?? ""),
              })}
            </span>
          ) : null}
        </td>
      ) : (
        <>
          <td className="num py-1.5">
            {fmtMoney(row.price, row.currency)}
            <span className="label ml-2">
              {row.price_as_of === null ? MISSING : timeOfDayUtc(row.price_as_of)}
            </span>
          </td>
          <td className="num py-1.5">{fmtMoney(row.market_value, base)}</td>
          <td className="num py-1.5">
            {fmtSignedMoney(row.unrealized, base)}
            <span className="label ml-2">{fmtPct(row.unrealized_pct, 1)}</span>
          </td>
          <td className="num py-1.5">
            <WeightBar weight={row.weight} />
          </td>
        </>
      )}
    </tr>
  );
}

function Th({ children, numeric = false }: { children: React.ReactNode; numeric?: boolean }) {
  return (
    <th className={`label py-1 font-normal ${numeric ? "text-right" : "text-left"}`}>{children}</th>
  );
}
