# fin-frontend —— next build 的 standalone 产物。
# 预算：< 200MB（docs/blocks/01-infra-scheduling.md §8）。

# digest pin，理由同后端 Dockerfile。
# [Verified: docker buildx imagetools inspect, 2026-08-05]
#
# 用 alpine 而非 slim：slim 版实测出来的 runtime 镜像 379MB，超 200MB 预算近一倍，
# 而其中大头就是 base layer 本身。Next 的 standalone 产物是纯 JS，
# 不依赖 glibc-only 的原生模块（我们没用 sharp），alpine 的 musl 够用。
ARG NODE_IMAGE=node:22-alpine@sha256:c610fcdfb1d5b4740dd70c284ed3cb16bb857e0f7166196e36a5501df7a3aa32

# ── deps ────────────────────────────────────────────────────────────────
FROM ${NODE_IMAGE} AS deps
WORKDIR /app
RUN corepack enable pnpm
# 只 copy 清单，让这一层可缓存
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml .npmrc ./
# --frozen-lockfile：lockfile 与 package.json 不一致就报错，不静默重解析
RUN pnpm install --frozen-lockfile

# ── builder ─────────────────────────────────────────────────────────────
FROM ${NODE_IMAGE} AS builder
WORKDIR /app
RUN corepack enable pnpm
COPY --from=deps /app/node_modules ./node_modules
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm build

# ── runtime ─────────────────────────────────────────────────────────────
FROM ${NODE_IMAGE} AS runtime
WORKDIR /app

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0

# standalone 自带裁剪过的 node_modules，不需要整个搬过来
COPY --from=builder --chown=node:node /app/.next/standalone ./
COPY --from=builder --chown=node:node /app/.next/static ./.next/static

# node 官方镜像自带 uid 1000 的 node 用户
USER node

EXPOSE 3000
CMD ["node", "server.js"]
