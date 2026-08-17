import "server-only";

/**
 * The only module that knows how to reach FastAPI, and the only one that reads
 * `INTERNAL_API_TOKEN`.
 *
 * `import "server-only"` is the first line for a reason: it turns "a client
 * component imported the module that holds the token" from something a reviewer
 * has to notice into a build error. A lint rule would be a second belt on a
 * buckle the bundler can fasten itself.
 *
 * Both variables are read *inside* the functions rather than at module scope. At
 * module scope, a value can be captured during the build; inside a request, it
 * cannot. The cost is a `process.env` lookup per call, which is nothing.
 *
 * ## Failure is a value, never an exception
 *
 * `fetchJson` returns a discriminated union. Block 06's failure table says an
 * unreachable API must show "service unavailable" and **not** cached numbers, and
 * a thrown error tempts a caller into a `catch` that renders a zero. A value has
 * to be handled to be read.
 *
 * `cache: "no-store"` for the same reason: a cached quote is a number presented as
 * current that nothing checked the age of.
 */

export type ApiResult<T> =
  | { ok: true; data: T }
  | { ok: false; status: number; detail: string };

function baseUrl(): string {
  return process.env.API_BASE_URL ?? "http://localhost:8000";
}

function token(): string {
  // Empty is left empty rather than defaulted: the API refuses an unconfigured
  // token, and inventing one here would turn "nobody configured this" into
  // "authentication failed", which sends the reader to the wrong place.
  return process.env.INTERNAL_API_TOKEN ?? "";
}

export const TOKEN_HEADER = "X-Internal-Token";

/** Headers for a server-to-server call. Exported for the SSE route handler. */
export function internalHeaders(extra: Record<string, string> = {}): Record<string, string> {
  return { [TOKEN_HEADER]: token(), ...extra };
}

export function apiUrl(path: string): string {
  return `${baseUrl()}${path}`;
}

/**
 * A read. RFC 9457 problem bodies are unwrapped to their `detail`, because that
 * is the only field a page has any use for.
 */
export async function fetchJson<T>(path: string): Promise<ApiResult<T>> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      headers: internalHeaders({ Accept: "application/json" }),
      cache: "no-store",
    });
  } catch (cause) {
    // Unreachable, DNS, refused. 0 rather than a made-up 5xx: the request never
    // got a status, and pretending otherwise would put a server error in a log
    // where a network error happened.
    return { ok: false, status: 0, detail: describe(cause) };
  }

  if (!response.ok) {
    return { ok: false, status: response.status, detail: await problemDetail(response) };
  }

  return { ok: true, data: (await response.json()) as T };
}

async function problemDetail(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "detail" in body) {
      return String((body as { detail: unknown }).detail);
    }
    return response.statusText;
  } catch {
    return response.statusText;
  }
}

function describe(cause: unknown): string {
  return cause instanceof Error ? cause.message : String(cause);
}
