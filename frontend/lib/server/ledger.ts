import "server-only";

import type { Catalogue, WriteResult } from "../txn-form";
import { type ApiResult, apiUrl, fetchJson, internalHeaders } from "./api";

/**
 * One read and one write: the instrument catalogue a form is drawn from, and the
 * transaction it posts.
 *
 * ## The read is issued beside the portfolio read, not instead of it
 *
 * `/holdings` already calls `readPortfolio`, and this is a second request rather than a
 * field added to that response. Two reasons. The catalogue is not scoped to an account,
 * so folding it into a scoped read would make it look as though it were. And a catalogue
 * failure must not take the holdings table down: a reader who cannot open the form can
 * still read their positions, which is the same failing-open direction `readPortfolio`
 * takes for the account list.
 *
 * ## The write is not `fetchJson`
 *
 * `fetchJson` sends no method and no body, and widening it would put the shape of a
 * write into every read site -- the argument `lib/server/preferences.ts` already makes.
 * What is shared is `internalHeaders`, so `INTERNAL_API_TOKEN` keeps exactly one reader
 * in this codebase.
 */

export type TxnInput = {
  account_id: string;
  instrument_id: string;
  kind: string;
  trade_date: string;
  quantity: string;
  price: string | null;
  fee: string;
  split_ratio: string | null;
  external_id: string;
  note: string | null;
};

export async function readInstruments(): Promise<ApiResult<Catalogue>> {
  return fetchJson<Catalogue>("/v1/instruments");
}

/**
 * Append one transaction.
 *
 * Every amount goes over as a **string**, unparsed. The action reads them out of
 * `FormData`, where they already are strings, and passes them straight through: the
 * moment one becomes a JS number it has been through a float, and `lib/money.ts` is the
 * only module in this frontend allowed one. The API's body model is `str` with a pattern
 * for the same reason, so a malformed amount is a 422 rather than a rounded number.
 */
export async function postTxn(input: TxnInput): Promise<ApiResult<WriteResult>> {
  let response: Response;
  try {
    response = await fetch(apiUrl("/v1/txn"), {
      method: "POST",
      headers: internalHeaders({
        Accept: "application/json",
        "Content-Type": "application/json",
      }),
      body: JSON.stringify(input),
      // A cached write is a write that did not happen the second time somebody pressed
      // the button -- and on this endpoint the second press is the one that matters,
      // because the idempotency key makes it safe and the reader has to be told which
      // of the two it was.
      cache: "no-store",
    });
  } catch (cause) {
    // 0 rather than a made-up 5xx: the request never got a status. On an append-only
    // ledger, "the write failed" and "the write may have succeeded and we did not hear"
    // are very different things to tell somebody -- and only the `external_id` makes
    // the second one safe to retry.
    return {
      ok: false,
      status: 0,
      detail: cause instanceof Error ? cause.message : String(cause),
    };
  }
  if (!response.ok) {
    return { ok: false, status: response.status, detail: response.statusText };
  }
  return { ok: true, data: (await response.json()) as WriteResult };
}
