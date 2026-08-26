import "server-only";

import type { ReverseResult } from "../reverse-form";
import type { Catalogue, WriteResult } from "../txn-form";
import { type ApiResult, apiUrl, fetchJson, internalHeaders } from "./api";

/**
 * One read and two writes: the instrument catalogue a form is drawn from, the transaction it
 * posts, and the correction that takes one back.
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
/**
 * Correct one transaction, by id.
 *
 * ## The body is an id and nothing else, and that is deliberate at this layer too
 *
 * A caller here *could* assemble a mirrored row -- the target's fields are on the wire, in
 * `TxnRow` -- and it must not. Every field of the correction is derived by
 * `domain/ledger.mirror_of` from the stored row, so a client cannot write a correction that
 * disagrees with what it claims to correct. `ReverseBody` is `extra="forbid"`, so an attempt
 * is a 422 rather than a silently ignored claim; this function is simply the shape that
 * cannot make the attempt.
 *
 * ## No idempotency key, unlike `postTxn`
 *
 * A transaction needs a rendered `external_id` because two identical trades are two
 * legitimate rows. A correction's identity **is** the row it corrects -- the API derives
 * `reverse:{txn_id}` -- so a second press cannot write a second correction, and there is no
 * token that has to survive the round trip for that to hold. That asymmetry is the same one
 * `addInstrument` has against `addTransaction`, and for the same reason: the deduplication
 * lives in the data rather than in a key somebody generated.
 */
export async function postReversal(input: {
  txn_id: string;
  note: string | null;
}): Promise<ApiResult<ReverseResult>> {
  let response: Response;
  try {
    response = await fetch(apiUrl("/v1/txn/reverse"), {
      method: "POST",
      headers: internalHeaders({
        Accept: "application/json",
        "Content-Type": "application/json",
      }),
      body: JSON.stringify(input),
      // A cached write is a write that did not happen the second time somebody pressed the
      // button, and here the second press is the one that reports `already_reversed` --
      // which is the answer a reader needs rather than a stale copy of the first.
      cache: "no-store",
    });
  } catch (cause) {
    // 0 rather than a made-up 5xx: the request never got a status. Retrying is safe on this
    // endpoint by construction, which is what the page's own sentence says.
    return {
      ok: false,
      status: 0,
      detail: cause instanceof Error ? cause.message : String(cause),
    };
  }
  if (!response.ok) {
    return { ok: false, status: response.status, detail: response.statusText };
  }
  return { ok: true, data: (await response.json()) as ReverseResult };
}
