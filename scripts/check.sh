#!/usr/bin/env bash
# Is the demo healthy? Prints PASS / FAIL per line, and exits 1 if anything failed.
#
#   bash scripts/check.sh               on the server (or a laptop running the stack): everything below
#   bash scripts/check.sh <host>        from anywhere: only the HTTP checks against http://<host>
#                                       (<host> may include a port, e.g. localhost:8080)
#
# Checks:
#   - docker compose ps: every long-running container is running (and healthy where it has a health check)
#   - every service through the single entry point: http://<host>/api/<service>/health answers 200
#   - Kafka (needs the xenia-kafka container on this machine): the topic list, and each consumer group's lag
export MSYS_NO_PATHCONV=1  # Windows Git Bash: pass /opt/... paths to docker unchanged
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

HOST="${1:-localhost${WEB_PORT:+:$WEB_PORT}}"
fails=0
pass() { printf 'PASS  %s\n' "$1"; }
fail() { printf 'FAIL  %s\n' "$1"; fails=$((fails + 1)); }
skip() { printf 'SKIP  %s\n' "$1"; }

# ---- containers (only where the stack runs) ----
if docker inspect xenia-kafka >/dev/null 2>&1; then
  while read -r service state health; do
    if [ "$state" = "running" ] && { [ -z "$health" ] || [ "$health" = "healthy" ]; }; then
      pass "container $service: $state${health:+ ($health)}"
    else
      fail "container $service: $state${health:+ ($health)}   ->  docker compose logs --tail 50 $service"
    fi
  done < <(docker compose ps -a --format '{{.Service}} {{.State}} {{.Health}}' | grep -vE '^(jwt-secret|kafka-init|mysql-users|benchmark-rows) ')
else
  skip "containers (no Docker stack on this machine; run check.sh on the server for these)"
fi

# ---- every service through port 80 ----
for service in user property booking messaging review analytics ai; do
  code=$(curl -s -m 10 -o /dev/null -w '%{http_code}' "http://$HOST/api/$service/health")
  if [ "$code" = "200" ]; then pass "http://$HOST/api/$service/health 200"; else fail "http://$HOST/api/$service/health $code"; fi
done

# ---- Kafka ----
if docker inspect xenia-kafka >/dev/null 2>&1; then
  kafka() { docker exec xenia-kafka "/opt/kafka/bin/$1" --bootstrap-server localhost:9092 "${@:2}" 2>/dev/null; }
  topics=$(kafka kafka-topics.sh --list | grep -v '^__' | tr '\n' ' ')
  missing=""
  for topic in booking.requested availability.blocked ai.requests debate.round.0 ai.results dead.letter trace.steps; do
    grep -qw "$topic" <<< "$topics" || missing="$missing $topic"
  done
  if [ -z "$missing" ]; then pass "Kafka topics ($(wc -w <<< "$topics") topics): $topics"; else fail "Kafka topics missing:$missing"; fi
  # Lag per consumer group = messages it has not processed yet. A small number is normal while it catches up.
  while read -r group lag; do
    if [ "$lag" -le 10 ]; then pass "consumer group $group: lag $lag"; else fail "consumer group $group: lag $lag (is its container running?)"; fi
  done < <(kafka kafka-consumer-groups.sh --describe --all-groups \
           | awk '$1 != "GROUP" && NF >= 6 && $1 != "analytics-lag-probe" { lag[$1] += ($6 == "-" ? 0 : $6) } END { for (g in lag) print g, lag[g] }' | sort)
else
  skip "Kafka topics and consumer lag (run check.sh on the server for these)"
fi

echo
if [ $fails -eq 0 ]; then echo "ALL PASS"; else echo "$fails FAILED"; fi
[ $fails -eq 0 ]
