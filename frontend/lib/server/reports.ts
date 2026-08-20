import "server-only";

import type { Report, ReportList } from "../reports-view";
import { type ApiResult, fetchJson } from "./api";

/**
 * The two reads `/reports` needs, under the same two rules as `lib/server/alerts.ts`.
 *
 * **A read never throws.** `fetchJson` returns a discriminated union, so an
 * unreachable API is a value the page handles rather than an exception tempting a
 * `catch` that renders an empty archive. That failure would be particularly bad
 * here: "you have no reports yet" is a perfectly ordinary answer on this page, so a
 * swallowed error is indistinguishable from the truth.
 *
 * **There is no `Promise.all` here, and that is the difference from the alerts
 * page.** Those two reads are both needed for one paint, because the detail is a
 * docked panel beside the list. A report's list and a report's detail are two
 * routes, so each page issues exactly one read -- and issuing the list on the detail
 * page to render a back link would be a request for a value the link does not need.
 *
 * The CSV is deliberately absent from this module. It is not JSON and not a server
 * component's business: it is a `Content-Disposition` a browser has to receive, which
 * is `app/api/reports/[id]/csv/route.ts`.
 */

export async function readReports(kind?: string): Promise<ApiResult<ReportList>> {
  // Only a non-default value reaches the query string, the same rule
  // `holdings-view` follows for its sort: a URL carrying every default is a URL
  // that cannot be compared to another one by looking at it.
  const path = kind ? `/v1/reports?kind=${encodeURIComponent(kind)}` : "/v1/reports";
  return fetchJson<ReportList>(path);
}

/**
 * One report.
 *
 * The id is interpolated after `encodeURIComponent` even though it arrives typed as
 * a number: it comes off a URL segment, so on the way in it is a string that Next
 * hands over unvalidated, and a path built from unvalidated input is how a segment
 * containing a slash addresses a different route.
 */
export async function readReport(id: string): Promise<ApiResult<Report>> {
  return fetchJson<Report>(`/v1/reports/${encodeURIComponent(id)}`);
}
