#!/usr/bin/env bash
# Runs the Playwright end-to-end suite against a real stack on an isolated database.
#   scripts/e2e.sh            (re)create the e2e database, start API + web, run tests, stop servers
# Environment: E2E_DATABASE_URL (default: local assessify_e2e database), E2E_API_PORT (8001), E2E_WEB_PORT (5174)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_PORT="${E2E_API_PORT:-8001}"
WEB_PORT="${E2E_WEB_PORT:-5174}"
export DATABASE_URL="${E2E_DATABASE_URL:-postgresql+psycopg://assessify:assessify_dev_pw@localhost:5432/assessify_e2e}"
export RATE_LIMIT_ENABLED=false
export ENVIRONMENT=test
export LOG_JSON=false
PY="$ROOT/backend/.venv/bin/python"
[ -x "$PY" ] || PY=python3

cd "$ROOT/backend"
"$PY" - <<'PY'
import os
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
url = make_url(os.environ["DATABASE_URL"])
admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
with admin.connect() as c:
    c.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
    c.execute(text(f'CREATE DATABASE "{url.database}"'))
print(f"Fresh database {url.database}")
PY
"$PY" -m alembic upgrade head
"$PY" -m app.cli seed

"$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" > "${TMPDIR:-/tmp}/assessify-e2e-api.log" 2>&1 &
API_PID=$!
cd "$ROOT/frontend"
VITE_API_PROXY="http://127.0.0.1:$API_PORT" npx vite --host 127.0.0.1 --port "$WEB_PORT" --strictPort > "${TMPDIR:-/tmp}/assessify-e2e-web.log" 2>&1 &
WEB_PID=$!
trap 'kill $API_PID $WEB_PID 2>/dev/null || true' EXIT

for _ in $(seq 1 60); do
  if curl -sf "http://127.0.0.1:$WEB_PORT/api/health" >/dev/null; then break; fi
  sleep 1
done
E2E_BASE_URL="http://127.0.0.1:$WEB_PORT" npx playwright test --trace off "$@"
