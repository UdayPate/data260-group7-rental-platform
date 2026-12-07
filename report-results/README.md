# Final results: AWS verification before the demo (2026-12-06/07)

Server `http://35.155.125.149` (EC2, 2 vCPUs, 7.6 GB RAM), `main` at `144572a`, whole stack in Docker Compose.
These are copies. The originals are in `tests/evidence/aws-demo-20261206/final-run/` and
`tests/performance/results-aws/20261206-234035/`.

- `final-run/`: every command output, the evidence scripts, the browser test (log and screenshots), and the reset. Start with `final-run/README.md`.
- `jmeter-mixed-run-20261206-234035/`: the mixed JMeter run. `observations.md` has the analysis, `server-side.txt` what happened behind
  the HTTP answers, and `report/index.html` is the HTML dashboard.
- `kafka-topics-and-messages.txt`: read-only, after the reset. All 20 topics with their 3 partitions each, every consumer group with
  its lag (all 0), and the last messages of `ai.requests` and `booking.requested` with their trace_id.

## Mandatory features: PASS / FAIL

| Feature (spec) | Result | Key number |
|---|---|---|
| Health check before the tests (`check.sh`) | PASS | ALL PASS, 19 containers, 7 services, 20 topics, lag 0 |
| Double booking (13.1) | PASS | 20 simultaneous requests: 1 pending, 19 DATE_CONFLICT |
| Availability conflict (13.3) | PASS | one 201, one 409 |
| Redis cache and invalidation (13.9) | PASS | HIT 4.5 ms vs MISS 8.3 ms median; search still 200 with Redis stopped |
| Three concurrent debates (13.11) | PASS | 3/3 finished, 0 cross-task events, one Kafka partition per trace_id |
| Agent timeout (13.10) | PASS | risk timed out after 8,072 ms (8,000 ms deadline); 289 ms normal vs 8,228 ms delayed |
| Invalid agent output (7.5.5) | PASS | 1 rejection, retry succeeded, nobody missing |
| Consumer recovery (13.2) | not rerun | already recorded in `tests/evidence/aws-demo-20261206/server-outputs.txt` |
| Live update in a second window (13.4) | PASS | nights marked taken without a refresh in **21 ms**; booking button disabled |
| Host dashboard | PASS | loads with real numbers (occupancy 6 %, avg price $231, response 22 min) |
| Reset (`reset-demo.sh --yes`) and health check after it | PASS | reset exit 0; ALL PASS |

## Mixed JMeter run (50 threads, 60 s, 70 % search / 20 % booking / 10 % AI, from a laptop)

| Request | Count | Throughput | Average | p95 | Errors |
|---|---|---|---|---|---|
| search | 4,151 | 69.3 req/s | 562 ms | 886 ms | 0 % |
| booking | 1,192 | 20.0 req/s | 153 ms | 263 ms | 0 % |
| ai_request | 608 | 10.2 req/s | 160 ms | 314 ms | 0 % |
| login (once per thread) | 50 | — | 3,031 ms | 5,479 ms | 0 % |
| **Total** | **6,001** | **99.3 req/s** | **460 ms** | **861 ms** | **0 %** |

Limits we saw (documented, not hidden):
- **Bookings slowed down under load:** every booking was answered (1,103 pending, 89 correct conflicts/duplicates), but the worker
  needed **21.4 s on average** to decide. This is our documented booking-service DB connection pool limitation
  (`docs/reports/performance.md`, Findings).
- **AI at 10 requests/s is beyond this 2-vCPU server:** only 46 of 608 debates reached a verdict. The rest ended
  safely with a timeout message (nothing hung, Kafka lag back to 0 afterwards). One to three debates at a time work (13.11 above).
- Search was 5× slower than in the search-only run at the same thread count (111 ms), because it shares the 2 vCPUs.
- The run needs `SEARCH_PCT=70`: the script defaults it to 100, so without it every request is a search.
