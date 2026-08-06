/**
 * web-ui 的 liveness。compose 的 healthcheck 打这里。
 *
 * 与 FastAPI 的 /healthz 同样的语义：**不查任何依赖**。
 * 前端能渲染出错误页本身就是一种可用，它不该因为后端挂了而被判死并重启。
 */

export const dynamic = "force-dynamic";

export function GET(): Response {
  return Response.json({ status: "ok" });
}
