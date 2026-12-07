#!/usr/bin/env bash
# Runs on the server, from ~/data260-group7-rental-platform. One throwaway python:3.12 container on the Compose
# network runs each evidence script (no ports opened). Usage: bash run-evidence.sh <script-name> [...]
set -uo pipefail
cd ~/data260-group7-rental-platform
NET=$(docker inspect xenia-mysql -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}')
for name in "$@"; do
  echo "===== $name  ($(date -u '+%Y-%m-%dT%H:%M:%SZ'), network $NET) ====="
  docker run --rm --network "$NET" -v "$PWD:/repo:ro" -w /repo \
    -e PIP_DISABLE_PIP_VERSION_CHECK=1 -e PYTHONDONTWRITEBYTECODE=1 \
    -e USER_API=http://user-service:8001 -e PROPERTY_API=http://property-service:8002 \
    -e BOOKING_API=http://booking-service:8003 -e AI_API=http://ai-service:8007 \
    -e MYSQL_HOST=mysql -e MYSQL_PORT=3306 -e MYSQL_USER=xenia -e MYSQL_PASSWORD=xenia -e MYSQL_DATABASE=xenia \
    -e KAFKA_BOOTSTRAP=kafka:19092 -e REDIS_URL=redis://redis:6379/0 \
    python:3.12 bash -c "pip install -q --root-user-action=ignore pymysql redis confluent_kafka >/dev/null 2>&1 && python tests/evidence/$name/run.py"
  echo "===== $name exit code $? ====="
  echo
done
