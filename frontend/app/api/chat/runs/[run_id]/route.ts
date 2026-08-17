import type { components } from "../../../../../lib/api-types";
import { fetchJson } from "../../../../../lib/server/api";

/**
 * Read a finished turn back. The other half of "a dropped connection must not
 * cost a second model call".
 *
 * A route handler rather than a Server Component read because the client polls it
 * after a stream drops, which is a browser-initiated request.
 *
 * `params` is a Promise in Next 15 and later.
 */

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type ChatAnswer = components["schemas"]["ChatAnswerOut"];

export async function GET(
  _request: Request,
  context: { params: Promise<{ run_id: string }> },
): Promise<Response> {
  const { run_id } = await context.params;

  // Validated as digits rather than parsed to a number: the frontend does not
  // parse numbers, and the API wants the value in a path segment anyway.
  if (!/^\d+$/.test(run_id)) {
    return Response.json(
      {
        type: "about:blank",
        title: "Unprocessable Entity",
        status: 422,
        detail: "run id must be a positive integer",
        instance: `/api/chat/runs/${run_id}`,
      },
      { status: 422, headers: { "Content-Type": "application/problem+json" } },
    );
  }

  const result = await fetchJson<ChatAnswer>(`/v1/chat/runs/${run_id}`);
  if (!result.ok) {
    return Response.json(
      {
        type: "about:blank",
        title: result.status === 404 ? "Not Found" : "Error",
        // 0 means the request never got a status at all -- unreachable rather
        // than refused. Reported as 503 here because a client can only act on
        // the distinction between "gone" and "not yet".
        status: result.status === 0 ? 503 : result.status,
        detail: result.detail,
        instance: `/api/chat/runs/${run_id}`,
      },
      {
        status: result.status === 0 ? 503 : result.status,
        headers: { "Content-Type": "application/problem+json" },
      },
    );
  }

  return Response.json(result.data, { headers: { "Cache-Control": "no-store" } });
}
