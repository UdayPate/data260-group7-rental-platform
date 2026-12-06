#!/usr/bin/env bash
# Load-test a deployed Xenia (e.g. the AWS server) through its single entry point, http://<host>/api/...
#
#   bash scripts/run-jmeter-aws.sh <host>         e.g. bash scripts/run-jmeter-aws.sh 54.201.10.20
#
# Uses the existing plan (tests/performance/xenia_load.jmx) with tests/performance/aws.properties (port 80,
# /api/<service> paths) and tests/performance/data-demo/ (logins, listings and searches of the demo data).
# Writes tests/performance/results-aws/<timestamp>/: results.jtl, jmeter.log, summary.txt and report/ (the
# HTML dashboard: open report/index.html). Prints throughput, average, p95 and error %.
#
# Settings (environment variables), defaults in brackets:
#   THREADS [20]  RAMP [10]  DURATION [60] seconds
#   SEARCH_PCT [100]  BOOKING_PCT [0]  AI_PCT [0]   bookings and AI requests write real data on that server
#   JMETER        the jmeter command, if it is not on PATH (Git Bash: /c/apache-jmeter-5.6.3/bin/jmeter.bat)
# Installing JMeter: tests/performance/README.md, "Install JMeter". Works in Windows Git Bash and in WSL.
set -euo pipefail
cd "$(dirname "$0")/.."

HOST="${1:?Usage: bash scripts/run-jmeter-aws.sh <host>   (the public IP or name of the server)}"
JM="${JMETER:-$(command -v jmeter || command -v jmeter.bat || true)}"
[ -n "$JM" ] || { echo "JMeter not found. Install it (tests/performance/README.md, \"Install JMeter\") or set JMETER=/path/to/jmeter"; exit 1; }

code=$(curl -s -m 10 -o /dev/null -w '%{http_code}' "http://$HOST/api/property/health" || true)
[ "$code" = "200" ] || { echo "http://$HOST/api/property/health answered '$code', not 200: is the app up and port 80 open?"; exit 1; }

OUT="tests/performance/results-aws/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT"
echo "JMeter against http://$HOST: ${THREADS:-20} threads, ${DURATION:-60} s, search/booking/ai = ${SEARCH_PCT:-100}/${BOOKING_PCT:-0}/${AI_PCT:-0} %"
"$JM" -n -t tests/performance/xenia_load.jmx -q tests/performance/aws.properties \
  -Jhost="$HOST" -Jdata_dir=tests/performance/data-demo \
  -Jthreads="${THREADS:-20}" -Jramp="${RAMP:-10}" -Jduration="${DURATION:-60}" \
  -Jsearch_pct="${SEARCH_PCT:-100}" -Jbooking_pct="${BOOKING_PCT:-0}" -Jai_pct="${AI_PCT:-0}" \
  -Jjmeter.save.saveservice.output_format=csv \
  -l "$OUT/results.jtl" -j "$OUT/jmeter.log" -e -o "$OUT/report" > "$OUT/console.txt"
grep "^summary =" "$OUT/console.txt" | tail -1 || true

# The key numbers, from the HTML report's statistics.json ("Total" row; times in ms, throughput per second).
stat() { tr -d '\n ' < "$OUT/report/statistics.json" | sed -n "s/.*\"Total\":{[^}]*\"$1\":\([0-9.]*\).*/\1/p"; }
{
  echo "Xenia JMeter run against http://$HOST ($(date '+%Y-%m-%d %H:%M'))"
  echo "threads ${THREADS:-20}, duration ${DURATION:-60} s, search/booking/ai ${SEARCH_PCT:-100}/${BOOKING_PCT:-0}/${AI_PCT:-0} %"
  echo "requests:    $(stat sampleCount)"
  printf 'throughput:  %.1f requests/s\n' "$(stat throughput)"
  printf 'average:     %.0f ms\n' "$(stat meanResTime)"
  printf 'p95:         %.0f ms\n' "$(stat pct2ResTime)"
  printf 'errors:      %.2f %%\n' "$(stat errorPct)"
  echo "HTML report: $OUT/report/index.html"
} | tee "$OUT/summary.txt"
