import { scopeFromParam, type Account } from "../board";
import type { Holding, TxnList } from "../holding-view";
import { fetchJson, type ApiResult } from "./api";

/**
 * The three reads `/holdings/[symbol]` makes, and why the two data reads are independent.
 *
 * **The ledger read must not share a failure mode with the holding read.**
 * `page-holding-detail.md`'s acceptance criterion 2 requires a `transfer_in` row visible on
 * the transaction table *while the figures above it are replaced by the fold failure*. Two
 * fetches is what makes that possible: `/v1/holdings/{symbol}` folds and can answer 422,
 * `/v1/txn?symbol=` folds nothing and cannot. Combining them -- or short-circuiting the
 * second when the first fails -- would take the explanation down with the symptom, which
 * that spec calls the worst possible outcome.
 *
 * They are therefore issued **together** rather than in sequence. Sequencing them would be
 * an invitation to add the early return that breaks the criterion, and it costs a round trip
 * for nothing.
 *
 * The accounts read is first and separate for the reason `readPortfolio` records: the
 * switcher has to be drawable while a data read is refusing, and a failed accounts read is
 * not fatal -- the scope is a filter, so its absence means everything rather than nothing.
 */
export type HoldingRead = {
  accounts: readonly Account[];
  scope: number | null;
  holding: ApiResult<Holding>;
  txns: ApiResult<TxnList>;
};

export async function readHolding(
  symbol: string,
  accountParam: string | string[] | undefined,
): Promise<HoldingRead> {
  const accountsResult = await fetchJson<Account[]>("/v1/accounts");
  const accounts = accountsResult.ok ? accountsResult.data : [];
  const scope = scopeFromParam(accountParam, accounts);

  // Encoded once here rather than by each caller: the seeded set holds `6098.HK`, and a
  // symbol reaching a URL unencoded is the kind of defect that only shows up on one
  // instrument.
  const encoded = encodeURIComponent(symbol);
  const scoped = scope === null ? "" : `account=${scope}`;
  const [holding, txns] = await Promise.all([
    // The symbol is a path segment on one and a query parameter on the other, which is what
    // the two endpoints are: one addresses a holding, the other filters a ledger.
    fetchJson<Holding>(`/v1/holdings/${encoded}${scoped ? `?${scoped}` : ""}`),
    fetchJson<TxnList>(`/v1/txn?symbol=${encoded}${scoped ? `&${scoped}` : ""}`),
  ]);
  return { accounts, scope, holding, txns };
}
