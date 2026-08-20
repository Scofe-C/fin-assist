import { apiUrl, internalHeaders } from "../../../../../lib/server/api";

/**
 * The report file, piped through with a token the browser must never hold.
 *
 * The **second** route handler in this application, and it earns that against the
 * rule the first one's neighbours state: a read gets a Server Component and no
 * route, because a Server Component can call FastAPI directly. This one cannot use
 * that hop -- the response is a file the browser saves, not markup a component
 * renders, so the request has to be initiated by a `<a href>` click and answered
 * with a `Content-Disposition`.
 *
 * A direct link to `/v1/reports/{id}/csv` would either 401 or require shipping
 * `INTERNAL_API_TOKEN` to the client. `lib/server/api.ts` is `import "server-only"`
 * precisely so that token has one reader, and this route keeps it that way.
 *
 * ## It adds nothing else
 *
 * The CSV is serialized in Python -- `services/report.facts_csv` -- so the format
 * has a test that needs no browser and no running Next. Rendering it here would put
 * the one part of this feature a spreadsheet can break in the layer this project
 * tests least.
 *
 * The upstream status is passed through rather than normalised. `/v1/reports/{id}`
 * answers a missing report with a **200 and a token**, because a page has to tell
 * causes apart without reading prose; the CSV route answers **404**, because a
 * spreadsheet renders no token. That asymmetry is decided upstream and this handler
 * must not quietly repair it.
 */

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(
  _request: Request,
  context: { params: Promise<{ id: string }> },
): Promise<Response> {
  const { id } = await context.params;

  let upstream: Response;
  try {
    upstream = await fetch(apiUrl(`/v1/reports/${encodeURIComponent(id)}/csv`), {
      headers: internalHeaders({ Accept: "text/csv" }),
      cache: "no-store",
    });
  } catch (cause) {
    // 502, not 500: this process is fine and the one behind it did not answer.
    return new Response(
      JSON.stringify({
        title: "the report service could not be reached",
        detail: cause instanceof Error ? cause.message : String(cause),
        status: 502,
      }),
      { status: 502, headers: { "content-type": "application/problem+json" } },
    );
  }

  if (!upstream.ok) {
    return new Response(await upstream.text(), {
      status: upstream.status,
      headers: {
        "content-type":
          upstream.headers.get("content-type") ?? "application/problem+json",
      },
    });
  }

  // `Content-Disposition` is forwarded rather than rebuilt. The filename carries
  // the period, and the period is something only the upstream knows -- rebuilding
  // it here would need this handler to fetch the report as well, and the two names
  // would drift the first time either changed.
  const headers: Record<string, string> = {
    "content-type": upstream.headers.get("content-type") ?? "text/csv; charset=utf-8",
    "cache-control": "no-store",
  };
  const disposition = upstream.headers.get("content-disposition");
  if (disposition) headers["content-disposition"] = disposition;

  return new Response(await upstream.text(), { status: 200, headers });
}
