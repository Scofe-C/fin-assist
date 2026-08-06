# fin-frontend —— next build 的 standalone 产物。
# 预算：< 200MB（docs/blocks/01-infra-scheduling.md §8）。

# TODO(digest): CLAUDE.md 要求 base image 用 digest pin 而非 tag。
#   解析方式：docker buildx imagetools inspect node:22-slim
#   Docker Desktop 起来后回填，不凭记忆写 digest。
ARG NODE_IMAGE=node:22-slim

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
