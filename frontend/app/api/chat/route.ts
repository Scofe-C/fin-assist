import { apiUrl, internalHeaders } from "../../../lib/server/api";

/**
 * The one place the browser is allowed to start a turn.
 *
 * A route handler rather than a server-side fetch, because only the browser can
 * initiate this: it is a POST whose response streams. Reads elsewhere in this app
 * go straight from a Server Component to FastAPI, which is a hop this cannot use.
 *
 * The upstream body is passed through untouched -- no TransformStream, no
 * re-chunking. Re-chunking would buy nothing and would put a second buffer between
 * a progress event and the screen, which is the only thing this endpoint is for.
 *
 * ## A dropped client is not an error, and the turn is not cancelled to spite it
 *
 * When the browser goes away Next cancels this response, which cancels the fetch
 * below, which cancels the upstream request. The backend is built for exactly that:
 * the turn runs in its own task, commits its run row as soon as the id exists, and
 * salvage-commits on cancellation. So the answer survives without this pipe being
 * held open, and holding it open would keep one of four pool connections busy for
 * nobody. Recovery is `GET /api/chat/runs/{id}`, never a second POST.
 */

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const MAX_QUESTION = 2000;

export async function POST(request: Request): Promise<Response> {
  let question: unknown;
  let conversationId: unknown;
  try {
    const body: unknown = await request.json();
    question = (body as { question?: unknown } | null)?.question;
    conversationId = (body as { conversation_id?: unknown } | null)?.conversation_id;
  } catch {
    return problem(400, "the request body is not JSON");
  }

  // Validated here as well as upstream. A rejected question costs nothing; a turn
  // costs a model call, and the length cap is the one thing this side can check
  // without knowing anything about the domain.
  if (typeof question !== "string" || question.trim() === "") {
    return problem(422, "question must be a non-empty string");
  }
  if (question.length > MAX_QUESTION) {
    return problem(422, `question must be at most ${MAX_QUESTION} characters`);
  }

  let upstream: Response;
  try {
    upstream = await fetch(apiUrl("/v1/chat"), {
      method: "POST",
      headers: internalHeaders({
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      }),
      // Rebuilt rather than forwarded, which is why a new field has to be read
      // above as well: an unknown key on the way in is **silently dropped** here,
      // not refused, so a client that posted one would get a turn that ignored it
      // and no way to tell. Upstream `ChatRequest` sets `extra="forbid"` for the
      // other half of the same problem.
      body: JSON.stringify(
        conversationId === undefined || conversationId === null
          ? { question }
          : { question, conversation_id: conversationId },
      ),
      cache: "no-store",
    });
  } catch (cause) {
    return problem(503, cause instanceof Error ? cause.message : String(cause));
  }

  // A refusal upstream keeps its own status, because 401, 422 and 429 mean three
  // different things to the client and 429 in particular is the ordinary case
  // after a reconnect rather than a fault.
  if (!upstream.ok || upstream.body === null) {
    const detail = await detailOf(upstream);
    return problem(upstream.status, detail);
  }

  return new Response(upstream.body, {
    status: 200,
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      // Same reason the API sets it: a buffering proxy would hold every progress
      // event until the turn ended.
      "X-Accel-Buffering": "no",
    },
  });
}

async function detailOf(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "detail" in body) {
      return String((body as { detail: unknown }).detail);
    }
  } catch {
    /* fall through to the status text */
  }
  return response.statusText || "the request was refused";
}

function problem(status: number, detail: string): Response {
  // The same envelope the API uses, so the client has one error shape to read.
  return Response.json(
    { type: "about:blank", title: titleOf(status), status, detail, instance: "/api/chat" },
    { status, headers: { "Content-Type": "application/problem+json" } },
  );
}

function titleOf(status: number): string {
  const titles: Record<number, string> = {
    400: "Bad Request",
    401: "Unauthorized",
    422: "Unprocessable Entity",
    429: "Too Many Requests",
    503: "Service Unavailable",
  };
  return titles[status] ?? "Error";
}
