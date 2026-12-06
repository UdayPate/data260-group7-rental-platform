#!/usr/bin/env bash
# Reset the demo to a clean, warmed-up state: fresh seed data, the benchmark rows, and a little real activity
# so every dashboard has data. Needs only Docker (runs on the AWS server, WSL or Windows Git Bash).
#
#   bash scripts/reset-demo.sh          asks before deleting anything
#   bash scripts/reset-demo.sh --yes    no question (for scripts)
#
# Steps:
#   1. docker compose down -v           DELETES every database of this Compose project (bookings, debates...)
#   2. docker compose up -d             fresh seed data (builds the images if they are missing)
#   3. waits until http://localhost/api/<service>/health answers 200 for all 7 services
#   4. docker compose run --rm benchmark-rows   the 50-request benchmark rows on the AI dashboard
#   5. scripts/warmup.py, run inside the user-service container: searches, listing views, one saved listing,
#      one booking watched live by a second guest, two Forum debates (one approved), as the demo accounts
# The Compose project is xenia-app (docker-compose.yml) unless COMPOSE_PROJECT_NAME says otherwise.
# WEB_PORT: the app's port if it isn't 80 (same variable as docker-compose.yml).
export MSYS_NO_PATHCONV=1  # Windows Git Bash: pass /opt/... paths to docker unchanged
set -euo pipefail
cd "$(dirname "$0")/.."

PROJECT="${COMPOSE_PROJECT_NAME:-xenia-app}"
WEB="http://localhost${WEB_PORT:+:$WEB_PORT}"
SERVICES=(user property booking messaging review analytics ai)

if [ "${1:-}" != "--yes" ]; then
  echo "This DELETES all data of the Docker Compose project '$PROJECT' (bookings, debates, dashboards) and starts from the seed."
  read -r -p "Type yes to continue: " answer
  [ "$answer" = "yes" ] || { echo "Nothing changed."; exit 1; }
fi

echo "== 1/5 docker compose down -v (project $PROJECT) =="
docker compose down -v

echo "== 2/5 docker compose up -d =="
docker compose up -d

echo "== 3/5 waiting for every service through $WEB/api/<service>/health =="
deadline=$((SECONDS + 600))
for service in "${SERVICES[@]}"; do
  until [ "$(curl -s -o /dev/null -w '%{http_code}' "$WEB/api/$service/health")" = "200" ]; do
    if [ $SECONDS -gt $deadline ]; then
      echo "FAIL: /api/$service/health did not answer 200 within 10 minutes. See: docker compose ps; docker compose logs --tail 50 $service-service"
      exit 1
    fi
    sleep 3
  done
  echo "  /api/$service/health 200"
done
sleep 15  # let the Kafka consumer groups settle, so the first booking and debate don't wait on a rebalance

echo "== 4/5 benchmark rows =="
docker compose run --rm benchmark-rows

echo "== 5/5 warm-up activity (scripts/warmup.py) =="
docker compose exec -T user-service python - < scripts/warmup.py

echo
echo "Reset and warm-up done. Open $WEB and log in with a demo account (password demo1234)."
