# fin-backend -- one image, four roles: web-api, streamer, worker, migrate.
#
# All three long-running roles share the entire domain codebase. Splitting them
# into three Dockerfiles would mean maintaining three dependency manifests,
# and they would certainly drift (Block 01 section 8). The role is selected by
# the compose `command`, not by an entrypoint script -- with no .sh file there
# is no surface for the CRLF `exec format error` trap to land on, so the first
# Windows-parity pitfall is sidestepped entirely.
#
# Budget: under 400MB.
# Note: exchange-calendars (market_clock, Unit 2) pulls in pandas and numpy,
# at which point this budget needs revisiting. The design doc attributes that
# cost to v2/AkShare; in reality it arrives in v1 with market_clock.

# Base images are digest-pinned, not tag-pinned: a tag can be repointed
# upstream, a digest cannot. The tag is kept in front purely for humans; what
# actually resolves is the @sha256.
# Refresh with: docker buildx imagetools inspect <tag> | awk '/^Digest:/{print $2}'
ARG PYTHON_IMAGE=python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.11.14@sha256:1025398289b62de8269e70c45b91ffa37c373f38118d7da036fb8bb8efc85d97

# -- builder ------------------------------------------------------------------
FROM ${UV_IMAGE} AS uv
FROM ${PYTHON_IMAGE} AS builder

COPY --from=uv /uv /usr/local/bin/uv

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /build

# Copy only the dependency manifests so this layer caches: editing application
# code does not reinstall dependencies.
COPY pyproject.toml uv.lock ./
# --frozen: error out if the lockfile and pyproject disagree, rather than
#   silently re-resolving.
# --no-dev: the runtime image carries no pytest / ruff / import-linter.
RUN uv sync --frozen --no-dev

# -- runtime ------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUTF8=1 \
    PATH="/opt/venv/bin:$PATH"

RUN useradd --create-home --uid 10001 app

COPY --from=builder --chown=app:app /opt/venv /opt/venv

WORKDIR /app
COPY --chown=app:app app/         ./app/
COPY --chown=app:app migrations/  ./migrations/
COPY --chown=app:app schemas/     ./schemas/
# Recorded tick files. Small, and the streamer's replay source reads them from
# inside the container.
COPY --chown=app:app fixtures/    ./fixtures/
COPY --chown=app:app alembic.ini  ./

USER app

# Default role is web-api; streamer, worker and migrate override this via the
# compose command.
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
