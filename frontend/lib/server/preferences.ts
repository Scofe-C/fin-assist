import "server-only";

import type { components } from "../api-types";
import type { DecisionResult } from "../proposals-view";
import type { Preferences, WriteResult } from "../settings-view";
import { type ApiResult, apiUrl, fetchJson, internalHeaders } from "./api";

/**
 * One read and four writes: three that `/settings` needs and two that a proposal card
 * needs, on either of the two pages it appears on.
 *
 * ## The read comes first and the seen-write follows it
 *
 * `page-settings.md` section 3: the page renders from `readPreferences`, then tells
 * the API which cards it drew. Doing it the other way round would make the page
 * assert a tier that no chat turn in the system's history had ever had -- and would
 * make `default_unseen` unobservable on the one surface whose job is to display it.
 *
 * ## `markSeen` may fail without failing the page
 *
 * It is the only call in this frontend whose failure is deliberately swallowed, and
 * the reason is which way the degradation points. A preference that was displayed and
 * not recorded as displayed stays in the forbidden tier, so the assistant keeps
 * declining to cite it -- the cautious answer. A page that refused to render because
 * it could not write a timestamp would be the opposite trade.
 *
 * ## Since Unit 30d-2 the same two rules apply to a proposal card
 *
 * `markProposalSeen` is the id-addressed sibling of `markSeen` and is swallowed for
 * the same reason -- an unrecorded viewing leaves the card standing, which is the
 * cautious direction. `decideProposal` is not: it is the one write on this page whose
 * failure the reader has to be told about, because they pressed a button and the
 * answer to "did that work" cannot be silence.
 */

export type SeenResult = components["schemas"]["SeenOut"];
export type SeenProposal = components["schemas"]["ProposalSeenOut"];

export async function readPreferences(): Promise<ApiResult<Preferences>> {
  return fetchJson<Preferences>("/v1/preferences");
}

/**
 * Write one preference.
 *
 * `fetchJson` is a read helper and is deliberately not reused -- it sends no method
 * and no body, and widening it would make every read site carry the shape of a
 * write. What is shared is `internalHeaders`, so `INTERNAL_API_TOKEN` keeps exactly
 * one reader.
 *
 * The key is `encodeURIComponent`'d even though it comes from a closed set the
 * backend also validates. It arrives here from a form field, which means it arrives
 * from whatever was posted.
 */
export async function putPreference(
  key: string,
  value: string | string[] | null,
): Promise<ApiResult<WriteResult>> {
  return post<WriteResult>(`/v1/preferences/${encodeURIComponent(key)}`, "PUT", {
    value,
  });
}

/** Record that these cards were rendered. Failure is a value, and the caller ignores it. */
export async function markSeen(keys: string[]): Promise<ApiResult<SeenResult>> {
  return post<SeenResult>("/v1/preferences/seen", "POST", { keys });
}

/**
 * Record that one proposal card was rendered. Failure is a value, and the caller
 * ignores it -- `page-reports.md` and `page-settings.md` both say rendering is what
 * marks it, and a card that was drawn and not recorded as drawn simply gets asked
 * again.
 */
export async function markProposalSeen(id: number): Promise<ApiResult<SeenProposal>> {
  return post<SeenProposal>(`/v1/preferences/${id}/seen`, "POST", {});
}

/**
 * Confirm or decline one proposal.
 *
 * The id goes into the path as a number the wire gave us, not as text from a form:
 * the action reads the form field, checks it is digits, and passes it here. That check
 * is in `app/actions.ts` because it is about what was posted, and this function is
 * about what is sent.
 */
export async function decideProposal(
  id: string,
  accept: boolean,
): Promise<ApiResult<DecisionResult>> {
  return post<DecisionResult>(`/v1/preferences/${encodeURIComponent(id)}/decision`, "POST", {
    accept,
  });
}

async function post<T>(
  path: string,
  method: "PUT" | "POST",
  body: unknown,
): Promise<ApiResult<T>> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method,
      headers: internalHeaders({
        Accept: "application/json",
        "Content-Type": "application/json",
      }),
      body: JSON.stringify(body),
      // Redundant on a write and stated anyway, for the reason `postAck` gives: Next
      // caches `fetch` by default in some configurations, and a cached write is a
      // write that did not happen the second time somebody pressed the button.
      cache: "no-store",
    });
  } catch (cause) {
    // 0 rather than a made-up 5xx: the request never got a status. "The save failed"
    // and "the save may have succeeded and we did not hear" are different things to
    // tell somebody, and only one of them justifies pressing the button again.
    return {
      ok: false,
      status: 0,
      detail: cause instanceof Error ? cause.message : String(cause),
    };
  }
  if (!response.ok) {
    return { ok: false, status: response.status, detail: response.statusText };
  }
  return { ok: true, data: (await response.json()) as T };
}
