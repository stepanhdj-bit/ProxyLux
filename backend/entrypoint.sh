#!/bin/sh
# Entrypoint: ожидание БД + автоматические миграции (только если RUN_MIGRATIONS=1).
set -e

if [ "$RUN_MIGRATIONS" = "1" ]; then
  echo "Waiting for PostgreSQL and running migrations..."
  n=0
  until alembic upgrade head; do
    n=$((n + 1))
    if [ "$n" -ge 15 ]; then
      echo "ERROR: database not ready after 15 attempts" >&2
      exit 1
    fi
    echo "Database not ready yet, retrying ($n/15)..."
    sleep 3
  done
  echo "Migrations applied."
fi

exec "$@"
