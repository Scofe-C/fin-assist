import "server-only";

import type { ContactResult, Contact } from "../contact-view";
import { type ApiResult, apiUrl, fetchJson, internalHeaders } from "./api";

/**
 * Where notifications go, and the one write that changes it.
 *
 * Its own module rather than two more exports on `server/preferences.ts`, for the reason
 * the address is not a preference: that file's docstring is entirely about tiers, seen
 * timestamps and what a prompt may attribute, and none of it is true here.
 *
 * The write's failure is **not** swallowed, unlike `markSeen` next door. That one records
 * something the reader did not ask for and degrades in the cautious direction; this one is
 * a button somebody pressed, and the answer to "did that work" cannot be silence -- the
 * same call `decideProposal` makes.
 */

export async function readContact(): Promise<ApiResult<Contact>> {
  return fetchJson<Contact>("/v1/user/contact");
}

/**
 * Store one address.
 *
 * `fetchJson` is a read helper and is deliberately not reused: it sends no method and no
 * body, and widening it would make every read site carry the shape of a write. What is
 * shared is `internalHeaders`, so `INTERNAL_API_TOKEN` keeps exactly one reader.
 */
export async function putEmail(email: string): Promise<ApiResult<ContactResult>> {
  let response: Response;
  try {
    response = await fetch(apiUrl("/v1/user/contact"), {
      method: "PUT",
      headers: internalHeaders({
        Accept: "application/json",
        "Content-Type": "application/json",
      }),
      body: JSON.stringify({ email }),
      // Next caches `fetch` by default in some configurations, and a cached write is a
      // write that did not happen the second time somebody pressed the button.
      cache: "no-store",
    });
  } catch (cause) {
    // 0 rather than a made-up 5xx: the request never got a status. "The save failed" and
    // "the save may have succeeded and we did not hear" are different things to tell
    // somebody, and only one of them justifies pressing the button again.
    return {
      ok: false,
      status: 0,
      detail: cause instanceof Error ? cause.message : String(cause),
    };
  }
  if (!response.ok) {
    return { ok: false, status: response.status, detail: response.statusText };
  }
  return { ok: true, data: (await response.json()) as ContactResult };
}
