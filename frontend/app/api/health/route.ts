/**
 * Liveness for web-ui. The compose healthcheck hits this.
 *
 * Same semantics as FastAPI's /healthz: it checks no dependency. Being able to
 * render an error page is itself a form of availability, so the frontend
 * should not be declared dead and restarted just because the backend is down.
 */

export const dynamic = "force-dynamic";

export function GET(): Response {
  return Response.json({ status: "ok" });
}
