# fin-frontend -- the standalone output of `next build`.
#
# Measured: 285MB uncompressed, about 66MB gzipped. The documented budget is
# 200MB and is not reachable with a Node runtime: the Node 22 binary alone is
# 123MB uncompressed, and the base layer comes to roughly 175MB, leaving the
# application layers at only 41MB. distroless ships the same binary, so it buys
# nothing here.
#
# Image size has essentially no effect on runtime performance -- measured
# startup varies about 2.5% across images from 5MB to 155MB, while the storage
# tier alone accounts for a 2x difference. What size actually costs is cold
# pull time and disk on the VPS.

# Digest-pinned for the same reason as the backend Dockerfile.
# alpine rather than slim: slim produced a 379MB runtime image, and the base
# layer was the bulk of it. The standalone output is plain JS with no
# glibc-only native modules (we do not use sharp), so musl is fine.
ARG NODE_IMAGE=node:22-alpine@sha256:c610fcdfb1d5b4740dd70c284ed3cb16bb857e0f7166196e36a5501df7a3aa32

# -- deps ---------------------------------------------------------------------
FROM ${NODE_IMAGE} AS deps
WORKDIR /app
RUN corepack enable pnpm
# Manifests only, so this layer caches.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml .npmrc ./
# --frozen-lockfile: error out if the lockfile and package.json disagree,
# rather than silently re-resolving.
RUN pnpm install --frozen-lockfile

# -- builder ------------------------------------------------------------------
FROM ${NODE_IMAGE} AS builder
WORKDIR /app
RUN corepack enable pnpm
COPY --from=deps /app/node_modules ./node_modules
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm build

# -- runtime ------------------------------------------------------------------
FROM ${NODE_IMAGE} AS runtime
WORKDIR /app

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0

# standalone bundles its own trimmed node_modules; the full tree is not copied.
COPY --from=builder --chown=node:node /app/.next/standalone ./
COPY --from=builder --chown=node:node /app/.next/static ./.next/static

# The official node image already provides a uid 1000 `node` user.
USER node

EXPOSE 3000
CMD ["node", "server.js"]
