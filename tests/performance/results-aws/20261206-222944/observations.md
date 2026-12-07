# JMeter on AWS: observations (2026-12-06, 22:29)

Target: `http://35.155.125.149` (single EC2 server, port 80, `/api/<service>` paths).
Command: `bash scripts/run-jmeter-aws.sh 35.155.125.149` with the script's defaults:
20 threads, 10 s ramp-up, 60 s, 100 % property search (no bookings or AI requests, so no data was written).
JMeter 5.6.3 on Java 21, run from a laptop over the internet.

| Request | Count | Throughput | Mean | p95 | p99 | Max | Errors |
|---|---|---|---|---|---|---|---|
| login (once per thread) | 20 | — | 174 ms | 249 ms | 250 ms | 250 ms | 0 % |
| search | 19,817 | 333.9 req/s | 55 ms | 88 ms | 126 ms | 285 ms | 0 % |
| **Total** | **19,837** | **330.6 req/s** | **55 ms** | **89 ms** | **129 ms** | **285 ms** | **0 %** |

What we saw:
- **No errors**: all 19,837 requests succeeded.
- **Fast and steady search**: average 55 ms, p95 89 ms, worst 285 ms. The fastest response was 29 ms, which is
  roughly the network round trip from the laptop, so the server itself adds only a few tens of milliseconds.
  The demo data is small and the Redis search cache is on, so repeated searches are served from the cache.
- **Throughput is limited by the client**: 20 threads × ~55 ms each gives about 360 req/s at most, close to the
  measured 330 req/s. The server was not the bottleneck at this load. More threads would be needed to find its limit.
- **Logins are slower** (about 175 ms) because of password hashing, but each thread logs in only once.
- **Not comparable with `docs/reports/performance.md`**: that report used 100 threads and a mix of 70 % search,
  20 % booking and 10 % AI requests. This run is a light, search-only check that the deployed server is healthy.

Files: `summary.txt`, `console.txt`, `results.jtl` (raw samples), `jmeter.log`, `report/index.html` (HTML dashboard).
