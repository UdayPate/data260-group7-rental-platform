# JMeter on AWS: observations (2026-12-06, 23:37 PST)

Command: `THREADS=50 BOOKING_PCT=20 AI_PCT=10 bash scripts/run-jmeter-aws.sh 35.155.125.149` (JMeter 5.6.3, Java 21, from a laptop).

This was meant as the mixed run, but it sent **only searches**: the script defaults `SEARCH_PCT` to 100, and the plan
picks "search" whenever its random number is below `search_pct`, so bookings and AI requests never come up.
It is kept as a 50-thread search-only result. The real mixed run (with `SEARCH_PCT=70`) is `../20261206-234035/`.

| Request | Count | Throughput | Average | p95 | Max | Errors |
|---|---|---|---|---|---|---|
| login (once per thread) | 50 | — | 292 ms | 793 ms | 978 ms | 0 % |
| search | 24,630 | 414.6 req/s | 111 ms | 238 ms | 701 ms | 0 % |
| **Total** | **24,680** | **410.9 req/s** | **111 ms** | **238 ms** | **978 ms** | **0 %** |

Compared with the 20-thread search-only run (`../20261206-222944/`: 330.6 req/s, 55 ms): 2.5× the threads gave
only 1.24× the throughput, and the average doubled, so at 50 threads the server (2 vCPUs) is now the limit, not the client.
