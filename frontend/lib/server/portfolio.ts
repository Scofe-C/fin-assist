import { scopeFromParam, type Account, type Portfolio } from "../board";
import { fetchJson, type ApiResult } from "./api";

/**
 * The two reads every portfolio page makes, and the order they have to be made in.
 *
 * `/` and `/holdings` both need the account list, the scope from the URL and the positions
 * for that scope, and they need them under the same three rules -- which is why this is a
 * module and not eleven lines copied into the second page. The rules are the interesting
 * part:
 *
 * **The accounts are read first and separately**, because the switcher has to be drawable
 * while the portfolio read is refusing. A 422 over an unfoldable transaction is exactly
 * when somebody wants to change scope to find out which account it is in, so the
 * fold-failure page keeps the switcher.
 *
 * **An accounts read that fails is not fatal.** The switcher disappears and the combined
 * view still renders: the scope is a filter, and its absence means "everything" rather
 * than "nothing". That is the failing-open direction here, and it is the opposite of the
 * positions read, where a failure must show that it failed and no figures at all.
 *
 * **The positions result is returned unresolved**, as an `ApiResult` rather than as data or
 * a throw. `fetchJson` returns a value for exactly this reason: a `catch` is where a zero
 * gets rendered. Each page then branches on the three failures itself, because what to draw
 * instead differs -- a 422 replaces the whole page and an unreachable API does not.
 */
export type PortfolioRead = {
  accounts: readonly Account[];
  /** The `?account=` in force, already validated against the list. */
  scope: number | null;
  result: ApiResult<Portfolio>;
};

export async function readPortfolio(
  accountParam: string | string[] | undefined,
): Promise<PortfolioRead> {
  const accountsResult = await fetchJson<Account[]>("/v1/accounts");
  const accounts = accountsResult.ok ? accountsResult.data : [];
  const scope = scopeFromParam(accountParam, accounts);
  const result = await fetchJson<Portfolio>(
    scope === null ? "/v1/positions" : `/v1/positions?account=${scope}`,
  );
  return { accounts, scope, result };
}
