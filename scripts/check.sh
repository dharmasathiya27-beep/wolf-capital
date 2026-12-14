#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
uv run ruff check .
uv run mypy backend/app
uv run pytest
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
