import { scopeName, type Account } from "../../lib/board";
import { foldEffectKey, txnFlagKey, type TxnRow } from "../../lib/holding-view";
import type { Translate } from "../../lib/i18n";
import { MISSING, fmtMoney, fmtQty } from "../../lib/money";

/**
 * The append-only ledger for one instrument, reverse chronological.
 *
 * `page-holding-detail.md`'s transaction table. Six columns, and the last one -- **Effect**,
 * "what the fold did with it" -- is the reason this block exists rather than being a raw dump
 * of `txn`: a reader arrives here because a figure elsewhere could not be produced, and the
 * row that caused it has to be identifiable.
 *
 * ## Rows with no folding rule are flagged, never hidden
 *
 * The spec is explicit: "Do not hide these rows -- this table is the explanation for the
 * fold-failure state elsewhere, and hiding the cause while showing the symptom is the worst
 * possible outcome." So a flagged row keeps its place in the chronology and gains an inline
 * token; it is not sorted to the top and not filtered out.
 *
 * **Two flags rather than one**, because two independent things stop the fold. `no rule` means
 * nobody has decided what this kind means, which is work somebody has to do. `reversal` means
 * the kind has a perfectly good rule that must not be applied to a correction, which is a
 * different decision entirely -- and a reader sent to write a folding rule for `sell` would
 * find one already there. `lib/holding-view.txnFlagKey` owns the choice, reading the
 * backend's `stops_the_fold` rather than recomputing it.
 *
 * ## There is no edit, delete or pencil anywhere on this table
 *
 * The ledger is append-only and a correction is a new reversing transaction. The spec asks the
 * UI to say so rather than offering an affordance that cannot exist, which is what the note
 * under the table is -- and it is why a reversing row shows the id it reverses: that is the
 * whole mechanism, made visible.
 *
 * ## Not `table-fixed`, unlike `HoldingsTable`
 *
 * That table's column budget exists because seven declared `ch` widths overflowed their
 * container and the one undeclared column collapsed to zero. This table has six short columns
 * and no weight bar, so it fits at every width the page has; declaring a budget here would be
 * adding the mechanism without the problem, and `lib/table-widths.ts` would then hold two
 * unrelated sets of numbers. It scrolls inside its own column below that, which is the floor
 * `page-holdings.md` settles on for the same reason.
 */
export function TxnTable({
  txns,
  accounts,
  scope,
  t,
}: {
  txns: readonly TxnRow[];
  accounts: readonly Account[];
  /** The `?account=` in force. Non-null means every row is that account's, so the column goes. */
  scope: number | null;
  t: Translate;
}) {
  // The account column exists only in the combined view, and only when it discriminates.
  // Under a scope every row carries the same account, so the column would be a constant --
  // and a column of one repeated value reads as information.
  const showAccount = scope === null && new Set(txns.map((row) => row.account_id)).size > 1;

  return (
    <div className="overflow-x-auto">
      <table className="mono w-full min-w-[36rem] text-sm">
        <thead>
          <tr className="border-border border-b">
            <Th labelKey="txn.col.date" t={t} />
            <Th labelKey="txn.col.kind" t={t} />
            {showAccount ? <Th labelKey="txn.col.account" t={t} /> : null}
            <Th labelKey="txn.col.quantity" t={t} align="right" />
            <Th labelKey="txn.col.price" t={t} align="right" />
            <Th labelKey="txn.col.fee" t={t} align="right" />
            <Th labelKey="txn.col.effect" t={t} />
          </tr>
        </thead>
        <tbody>
          {txns.map((row) => {
            const flag = txnFlagKey(row);
            return (
              // `txn_id` and not the index: the ledger is append-only, so the id is a real
              // identity, and `key={index}` on a list that can grow at the front reuses the
              // wrong node. `key={symbol}` not being an identity is a lesson this project
              // already paid for on the holdings table.
              <tr key={row.txn_id} className="border-border/60 border-b last:border-0">
                <td className="py-1.5 pl-3">{row.trade_date}</td>
                <td className="py-1.5 pl-3">
                  {t(`txn.kind.${row.kind}`)}
                  {/* Inline, in the kind's own cell, because the flag is about this row and
                      not about a figure in another column. Never a sentence spanning cells --
                      the brief forbids both, and a `colSpan` here would break the chronology
                      the table is read down. */}
                  {flag === null ? null : (
                    <span className="token ml-2" title={t("txn.flag.title")}>
                      {t(flag)}
                    </span>
                  )}
                </td>
                {showAccount ? (
                  <td className="py-1.5 pl-3 text-fg-muted">
                    {scopeName(row.account_id, accounts) ?? String(row.account_id)}
                  </td>
                ) : null}
                {/* A dividend's quantity is the share count it was paid on and not a
                    position delta, which is why the Effect column says `income_only` rather
                    than leaving a reader to infer it from a positive number here. */}
                <td className="num py-1.5 pl-3 text-right">{fmtQty(row.quantity)}</td>
                <td className="num py-1.5 pl-3 text-right">
                  {/* A split has no price by schema design and a transfer needs none, so
                      this is an em dash rather than a zero -- a share that traded at nothing
                      is a different claim from a row that records no price. A split states
                      its ratio instead, since that is the figure the row actually carries. */}
                  {row.split_ratio !== null
                    ? t("txn.ratio", { ratio: fmtQty(row.split_ratio) })
                    : row.price === null
                      ? MISSING
                      : fmtMoney(row.price, row.currency)}
                </td>
                <td className="num py-1.5 pl-3 text-right">{fmtMoney(row.fee, row.currency)}</td>
                <td className="py-1.5 pl-3 text-fg-muted">
                  {t(foldEffectKey(row))}
                  {row.reverses_txn_id === null ? null : (
                    <span className="label ml-2">
                      {t("txn.reverses", { id: String(row.reverses_txn_id) })}
                    </span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {/* Said rather than implied by the absence of buttons. A reader looking for the edit
          control needs to know there is not one and why, or they conclude the page is
          incomplete. */}
      <p className="mt-2 text-xs text-fg-muted">{t("txn.append_only")}</p>
    </div>
  );
}

function Th({
  labelKey,
  t,
  align,
}: {
  labelKey: string;
  t: Translate;
  align?: "right";
}) {
  return (
    <th className={`label py-1.5 pl-3 font-normal ${align === "right" ? "text-right" : "text-left"}`}>
      {t(labelKey)}
    </th>
  );
}
