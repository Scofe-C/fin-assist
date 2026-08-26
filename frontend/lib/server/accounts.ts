import "server-only";

import type { AccountPanel, AccountWriteResult } from "../account-form";
import { type ApiResult, apiUrl, fetchJson, internalHeaders } from "./api";

/**
 * One read and two writes: every account the panel manages, and the two things it can do.
 *
 * ## The read is not the one the switcher uses
 *
 * `readPortfolio` already carries the scope list, and this is a different request rather
 * than a field on it. `GET /v1/accounts` answers "which scopes may I look at" and filters
 * closed accounts out; `GET /v1/accounts/all` answers "which accounts do I have" and must
 * not, because a panel that could not show a closed one would leave a mistaken closure
 * with no way back. Folding them into one response would make the switcher's list the
 * wider one, which is the failure `store/ledger.all_accounts` documents.
 *
 * It is also issued **only when the panel is open**, like `readInstruments`: a second
 * request on every paint of `/holdings` would be paid by every reader who never opens it.
 *
 * ## The writes are not `fetchJson`
 *
 * `fetchJson` sends no method and no body, and widening it would put the shape of a write
 * into every read site -- the argument `lib/server/preferences.ts` and
 * `lib/server/ledger.ts` both make. What is shared is `internalHeaders`, so
 * `INTERNAL_API_TOKEN` keeps exactly one reader in this codebase.
 */

export async function readAccounts(): Promise<ApiResult<AccountPanel>> {
  return fetchJson<AccountPanel>("/v1/accounts/all");
}

async function post(path: string, body?: unknown): Promise<ApiResult<AccountWriteResult>> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method: "POST",
      // No `Content-Type` when there is no body, because there is nothing to declare the
      // type of. The closure endpoint takes no body at all -- the id is in its path -- and
      // sending `{}` with a JSON content type would be describing a document that is not
      // there.
      headers: internalHeaders(
        body === undefined
          ? { Accept: "application/json" }
          : { Accept: "application/json", "Content-Type": "application/json" },
      ),
      body: body === undefined ? undefined : JSON.stringify(body),
      // A cached write is a write that did not happen the second time somebody pressed
      // the button -- and on both of these the second press is the informative one, since
      // it reports `already_exists` or `already_inactive`.
      cache: "no-store",
    });
  } catch (cause) {
    // 0 rather than a made-up 5xx: the request never got a status, and "the write failed"
    // and "the write may have succeeded and we did not hear" are different things to tell
    // somebody. Both are safe to retry here -- an account's identity is its name and a
    // closure is idempotent -- which is what the unreachable sentence says.
    return {
      ok: false,
      status: 0,
      detail: cause instanceof Error ? cause.message : String(cause),
    };
  }
  if (!response.ok) {
    return { ok: false, status: response.status, detail: response.statusText };
  }
  return { ok: true, data: (await response.json()) as AccountWriteResult };
}

/**
 * Create one account.
 *
 * No idempotency key, and the asymmetry with `postTxn` is the point: two identical trades
 * are two legitimate rows and only a key can tell a repeated submission from a second
 * purchase, while an account's identity **is** `(user_id, name)` -- so the table is the
 * deduplication and a second press answers `already_exists`. Same shape as
 * `postInstrument`.
 */
export async function postAccount(input: {
  name: string;
  kind: string;
  base_currency: string;
}): Promise<ApiResult<AccountWriteResult>> {
  return post("/v1/accounts", input);
}

/**
 * Close one account.
 *
 * The id is in the **path**, which is the house style for an action on a surrogate id --
 * `POST /v1/preferences/{id}/decision`. What keeps it safe is not the path shape but the
 * scoped read behind it: a caller trying somebody else's id gets `unknown_account` rather
 * than a 404 that would confirm the row exists. So this sends no body at all; there is
 * nothing about a closure to describe.
 */
export async function postAccountClosure(
  accountId: string,
): Promise<ApiResult<AccountWriteResult>> {
  return post(`/v1/accounts/${encodeURIComponent(accountId)}/deactivate`);
}
