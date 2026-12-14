FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.13 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_CACHE_DIR=/tmp/uv-cache

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend ./backend
COPY alembic.ini ./alembic.ini
RUN uv sync --frozen --no-dev --no-editable \
    && rm -rf /tmp/uv-cache \
    && useradd --create-home --uid 10001 wolfcapital \
    && mkdir -p /data/parquet && chown wolfcapital /data/parquet

# Run the installed environment directly: the non-root user needs no uv cache at runtime.
ENV PATH="/app/.venv/bin:$PATH"
USER wolfcapital
EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
