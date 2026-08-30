import "server-only";

import type { AlertDetail, Alerts } from "../alerts-view";
import type { components } from "../api-types";
import { type ApiResult, apiUrl, fetchJson, internalHeaders } from "./api";

/**
 * The three reads and one write `/alerts` needs, and the two rules they are made under.
 *
 * **The list and the detail are issued together, not in sequence.** Both are needed for one
 * paint at 1024 and above, where the detail is a docked panel beside the list, and the list
 * does not depend on the detail's answer -- so sequencing them would double the latency of a
 * page that shows both. `Promise.all` is also what keeps the failure modes independent: a
 * detail read that refuses with `unknown_rule` must not take the list down with it, which is
 * the same property `lib/server/holding.ts` needed for a different reason.
 *
 * **A read never throws.** `fetchJson` returns a discriminated union, so an unreachable API
 * is a value the page has to handle rather than an exception tempting a `catch` that renders
 * a zero. On this page in particular an empty list is the reassuring answer to "is anything
 * wrong", so a swallowed error would be the worst possible failure.
 */

export type AckResult = components["schemas"]["AckOut"];

export async function readAlerts(): Promise<ApiResult<Alerts>> {
  return fetchJson<Alerts>("/v1/alerts");
}

/**
 * One alert and its timeline, or the token saying why not.
 *
 * The path is built with `encodeURIComponent` on both segments. `rule_key` is free text a
 * user chose -- it is `text` in the database with no charset constraint -- so a key
 * containing a slash would otherwise address a different route entirely, and one containing
 * a `?` would turn the rest into a query string.
 */
/**
 * One alert's detail, for either shape of selection.
 *
 * It takes the `Selection` rather than a rule and a symbol because the two shapes
 * address two different paths -- `/instruments/{symbol}` and `/portfolio` -- and
 * choosing between them from a nullable symbol at the call site is how a sentinel
 * gets built by accident. The union already carries the discriminant; this reads it.
 */
export async function readAlertDetail(selection: {
  scope: "instrument" | "portfolio";
  rule: string;
  symbol?: string;
}): Promise<ApiResult<AlertDetail>> {
  const rule = encodeURIComponent(selection.rule);
  const path =
    selection.scope === "portfolio"
      ? `/v1/alerts/${rule}/portfolio`
      : `/v1/alerts/${rule}/instruments/${encodeURIComponent(selection.symbol ?? "")}`;
  return fetchJson<AlertDetail>(path);
}

/**
 * The one write, and the only `POST` this frontend makes outside the chat pipe.
 *
 * `fetchJson` is a read helper and is deliberately not reused: it sends no method and no
 * body, and widening it to take both would make every read site carry the shape of a write.
 * What is shared is `internalHeaders`, so `INTERNAL_API_TOKEN` still has exactly one reader
 * -- the property `import "server-only"` at the top of `api.ts` exists to keep.
 *
 * `cache: "no-store"` on a POST is redundant and stated anyway: Next caches `fetch` by
 * default in some configurations, and a cached acknowledgement is an acknowledgement that
 * did not happen the second time somebody pressed the button. The backend is idempotent, so
 * the failure would be invisible rather than harmful -- which is precisely why it is worth
 * being explicit about rather than trusting.
 */
/**
 * Acknowledge one alert. Same two paths as the detail read, for the same reason.
 *
 * `symbol` is optional rather than nullable so a portfolio ack is *written* as the
 * absence of a symbol rather than as a symbol that is absent. The two read alike in
 * a call and behave differently in a type.
 */
export async function postAck(
  rule: string,
  symbol?: string,
): Promise<ApiResult<AckResult>> {
  const key = encodeURIComponent(rule);
  const path =
    symbol === undefined
      ? `/v1/alerts/${key}/portfolio/ack`
      : `/v1/alerts/${key}/instruments/${encodeURIComponent(symbol)}/ack`;
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method: "POST",
      headers: internalHeaders({ Accept: "application/json" }),
      cache: "no-store",
    });
  } catch (cause) {
    // 0 rather than a made-up 5xx: the request never got a status. Same reasoning as
    // `fetchJson`, and it matters more here -- "the ack failed" and "the ack may have
    // succeeded and we did not hear" are different things to tell somebody.
    return {
      ok: false,
      status: 0,
      detail: cause instanceof Error ? cause.message : String(cause),
    };
  }

  if (!response.ok) {
    return { ok: false, status: response.status, detail: response.statusText };
  }
  return { ok: true, data: (await response.json()) as AckResult };
}

export type RuleResult = components["schemas"]["RuleWriteOut"];
export type RuleInput = components["schemas"]["RuleBody"];

/**
 * Write one alert rule.
 *
 * A body-carrying POST, where `postAck` carries none, so this is the first place in this
 * module a `Content-Type` is sent. Everything else about the shape is `postAck`'s and for
 * its reasons: `fetchJson` is not reused because it is a read helper, `internalHeaders` is
 * so that the token keeps one reader, and `cache: "no-store"` is stated on a POST that
 * Next would not cache anyway -- a cached create is a create that silently did not happen.
 *
 * Every field crosses as the API declared it, including the numbers as strings. A
 * `threshold` parsed here would be a number parsed outside `lib/money.ts`.
 */
export async function postRule(body: RuleInput): Promise<ApiResult<RuleResult>> {
  return writeRule("/v1/alerts", JSON.stringify(body));
}

/**
 * Take one rule out of service.
 *
 * `retire` and not `DELETE`, and the frontend spells it the way the API does rather than
 * softening it: `alert_event` rows point at the version that fired, so the rule stops
 * being evaluated and stops being listed while everything it has already done stays
 * readable. A button labelled "delete" would promise something this cannot do.
 */
export async function postRetire(rule: string): Promise<ApiResult<RuleResult>> {
  return writeRule(`/v1/alerts/${encodeURIComponent(rule)}/retire`, undefined);
}

async function writeRule(path: string, body: string | undefined): Promise<ApiResult<RuleResult>> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method: "POST",
      headers: internalHeaders(
        body === undefined
          ? { Accept: "application/json" }
          : { Accept: "application/json", "Content-Type": "application/json" },
      ),
      body,
      cache: "no-store",
    });
  } catch (cause) {
    // 0 rather than a made-up 5xx, as `postAck` explains: the request never got a status,
    // and "the rule was not written" is a different thing to say from "it may have been".
    return { ok: false, status: 0, detail: cause instanceof Error ? cause.message : String(cause) };
  }

  if (!response.ok) {
    return { ok: false, status: response.status, detail: response.statusText };
  }
  return { ok: true, data: (await response.json()) as RuleResult };
}
