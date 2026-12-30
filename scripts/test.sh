#!/bin/sh
# Run the backend tests against a temporary PostgreSQL and Redis. Your own data is not touched.
# Each test file gets its own database. Three files run at a time, to suit a Docker with 2 GB of memory.
set -eu
cd "$(dirname "$0")/../backend"
name="property-assistant-test-$$"
logs="$(mktemp -d)"

cleanup() {
  docker rm -f "$name-database" "$name-redis" >/dev/null 2>&1 || true
  docker network rm "$name" >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

docker build -q -t property-management-assistant-backend . >/dev/null
docker network create "$name" >/dev/null
docker run -d --name "$name-database" --network "$name" --tmpfs /var/lib/postgresql/data \
  -e POSTGRES_PASSWORD=test postgres:17-alpine >/dev/null
docker run -d --name "$name-redis" --network "$name" redis:7-alpine >/dev/null
until docker exec "$name-database" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do sleep 1; done

number=0
for file in tests/test_*.py; do
  suite="$(basename "$file" .py)"
  number=$((number + 1))
  (
    docker run --rm --network "$name" \
      -e "TEST_DATABASE_URL=postgresql+psycopg://postgres:test@$name-database:5432/$suite" \
      -e "REDIS_URL=redis://$name-redis:6379/$number" \
      -e SESSION_SECRET=test-only-session-secret-0123456789abcdef \
      -e ENCRYPTION_KEY=MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE= \
      -e OWNER_EMAIL=owner@example.com -e OWNER_PASSWORD=test-only-password \
      property-management-assistant-backend \
      python -m pytest -q --tb=short -p no:cacheprovider "$file" >"$logs/$suite.log" 2>&1 \
      || touch "$logs/failed"
  ) &
  if [ $((number % 3)) -eq 0 ]; then wait; fi
done
wait

for log in "$logs"/*.log; do
  echo "$(basename "$log" .log): $(tail -1 "$log")"
done
if [ -e "$logs/failed" ]; then
  cat "$logs"/*.log
  exit 1
fi
