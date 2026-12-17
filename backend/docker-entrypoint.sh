#!/bin/sh
# Container start-up: apply database migrations, optionally load demo data, then run the server.
set -e
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  echo "Applying database migrations..."
  alembic upgrade head
fi
if [ "${SEED_DEMO_DATA:-false}" = "true" ]; then
  echo "Loading demonstration data (development only)..."
  python -m app.cli seed
fi
exec "$@"
