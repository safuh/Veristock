# syntax=docker/dockerfile:1
FROM node:22-alpine AS web-builder
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.12.13 AS uv-builder
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_NO_DEV=1 \
    UV_LINK_MODE=copy \
    VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

COPY --from=uv-builder /uv /uvx /bin/

RUN addgroup --system app && adduser --system --ingroup app app
WORKDIR /app

COPY pyproject.toml uv.lock README.md alembic.ini ./
RUN uv sync --locked --no-dev --no-install-project --no-editable

COPY src ./src
COPY alembic ./alembic
COPY scripts ./scripts
COPY --from=web-builder /web/dist ./web-dist

RUN uv sync --locked --no-dev --no-editable \
    && chown -R app:app /app

COPY docker/entrypoint.sh /usr/local/bin/veristock-entrypoint
RUN chmod 755 /usr/local/bin/veristock-entrypoint

USER root
EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/veristock-entrypoint"]

CMD ["sh", "-c", "uvicorn veristock.app:create_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
