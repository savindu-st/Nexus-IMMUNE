FROM node:22.24.0-alpine AS web

WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
RUN npm run build

FROM python:3.12.7-slim-bookworm AS builder

RUN python -m pip install --no-cache-dir uv==0.13.9
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

FROM python:3.12.7-slim-bookworm AS runtime

LABEL org.opencontainers.image.title="IMMUNE" \
      org.opencontainers.image.description="Digital immune system for inventory integrity" \
      org.opencontainers.image.source="https://github.com/savindu-st/Nexus-IMMUNE"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONHASHSEED=0 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1 \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --gid 10001 immune \
    && useradd --uid 10001 --gid immune --create-home --shell /usr/sbin/nologin immune \
    && mkdir -p /demo-data /tmp/immune /archive \
    && chown immune:immune /demo-data /tmp/immune /archive

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src /app/src
COPY --from=web /web/dist /app/src/immune/ui/static
COPY alembic.ini ./
COPY migrations ./migrations
COPY contracts ./contracts
COPY configs ./configs

USER immune
EXPOSE 8000
CMD ["uvicorn", "immune.adapters.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--log-level", "warning"]
