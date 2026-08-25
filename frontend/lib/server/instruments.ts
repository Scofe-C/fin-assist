import "server-only";

import type { CreateResult, Venues } from "../instrument-form";
import { type ApiResult, apiUrl, fetchJson, internalHeaders } from "./api";

/**
 * The venue catalogue and the create.
 *
 * `readVenues` is a second request beside `readInstruments`, not a field on it. The
 * backend split them for a reason the frontend inherits: a catalogue of instruments and a
 * catalogue of admissible markets are different resources, and folding the second into
 * the first would have changed a response shape shipped one gate earlier for a payload
 * the transaction form never reads.
 *
 * `postInstrument` is not `fetchJson`, for the reason `lib/server/preferences.ts` gives:
 * that helper sends no method and no body, and widening it would put the shape of a write
 * into every read site.
 */

export type InstrumentInput = {
  exchange: string;
  display_symbol: string;
  asset_class: string;
  currency: string;
  name: string | null;
  streamed: boolean;
};

export async function readVenues(): Promise<ApiResult<Venues>> {
  return fetchJson<Venues>("/v1/venues");
}

/**
 * Create one instrument.
 *
 * There is no idempotency key and none is needed: `(exchange, display_symbol)` is the
 * instrument's identity, so the table itself is the deduplication and a second press
 * answers `already_exists`. That is the opposite of the transaction form, where two
 * identical trades are two legitimate rows and only a rendered key can tell a repeat
 * submission from a second purchase.
 */
export async function postInstrument(
  input: InstrumentInput,
): Promise<ApiResult<CreateResult>> {
  let response: Response;
  try {
    response = await fetch(apiUrl("/v1/instruments"), {
      method: "POST",
      headers: internalHeaders({
        Accept: "application/json",
        "Content-Type": "application/json",
      }),
      body: JSON.stringify(input),
      cache: "no-store",
    });
  } catch (cause) {
    // 0 rather than a made-up 5xx: the request never got a status. Retrying is safe here
    // whatever happened, because the identity is in the body rather than in a key -- but
    // "the create failed" and "the create may have succeeded" are still different things
    // to tell somebody.
    return {
      ok: false,
      status: 0,
      detail: cause instanceof Error ? cause.message : String(cause),
    };
  }
  if (!response.ok) {
    return { ok: false, status: response.status, detail: response.statusText };
  }
  return { ok: true, data: (await response.json()) as CreateResult };
}
