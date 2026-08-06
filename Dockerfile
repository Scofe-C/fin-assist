# fin-backend —— 一个镜像跑四种角色：web-api / streamer / worker / migrate。
#
# 三者共享全部 domain 代码，拆三个 Dockerfile 会让你维护三份依赖清单，
# 且它们一定会漂移（docs/blocks/01-infra-scheduling.md §8）。角色靠 compose 的
# command 区分，不靠 entrypoint 脚本——没有 .sh 就没有 CRLF 变 `exec format error`
# 的机会，Windows parity 的第一个坑直接绕过去。
#
# 预算：< 400MB。
# ⚠️ exchange-calendars（market_clock，Unit 2）会拖进 pandas + numpy，
#    届时这个预算要重新过账。文档把这笔账记在 v2/AkShare 上，实际上 v1 就会发生。

# Base image 用 digest pin 而非 tag（CLAUDE.md）：tag 会被上游重新指向，
# digest 不会。tag 保留在前面只是给人看的，解析真正认的是 @sha256。
# 更新方式：docker buildx imagetools inspect <tag> | awk '/^Digest:/{print $2}'
# [Verified: docker buildx imagetools inspect, 2026-08-05]
ARG PYTHON_IMAGE=python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.11.14@sha256:1025398289b62de8269e70c45b91ffa37c373f38118d7da036fb8bb8efc85d97

# ── builder ─────────────────────────────────────────────────────────────
FROM ${UV_IMAGE} AS uv
FROM ${PYTHON_IMAGE} AS builder

COPY --from=uv /uv /usr/local/bin/uv

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /build

# 只 copy 依赖清单，让这一层能被缓存：改业务代码不重装依赖
COPY pyproject.toml uv.lock ./
# --frozen：lockfile 与 pyproject 不一致就报错，不静默重解析
# --no-dev：运行时镜像不含 pytest / ruff / import-linter
RUN uv sync --frozen --no-dev

# ── runtime ─────────────────────────────────────────────────────────────
FROM ${PYTHON_IMAGE} AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

RUN useradd --create-home --uid 10001 app

COPY --from=builder --chown=app:app /opt/venv /opt/venv

WORKDIR /app
COPY --chown=app:app app/         ./app/
COPY --chown=app:app migrations/  ./migrations/
COPY --chown=app:app schemas/     ./schemas/
COPY --chown=app:app alembic.ini  ./

USER app

# 默认角色是 web-api；streamer / worker / migrate 由 compose 的 command 覆盖
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
