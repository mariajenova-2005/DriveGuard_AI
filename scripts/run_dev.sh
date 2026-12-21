#!/usr/bin/env bash
# Backend on :8000 + Vite dev server on :5173 (hot reload). Ctrl-C stops both.
set -e
cd "$(dirname "$0")/.."
uvicorn backend.main:app --reload --port 8000 &
API=$!
trap "kill $API" EXIT
cd frontend && npm install --no-audit --no-fund && npm run dev
