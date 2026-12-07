# JMeter on AWS: observations (2026-12-06, 23:40 PST = 2026-12-07 07:40 UTC)

Target: `http://35.155.125.149` (single EC2 server, 2 vCPUs, 7.6 GB RAM, port 80, `/api/<service>` paths).
JMeter 5.6.3 on Java 21, run from a laptop over the internet. Server-side numbers: `server-side.txt` next to this file.

## Mixed run

Command:
`JAVA_HOME=/opt/homebrew/opt/openjdk@21 JMETER=~/apache-jmeter-5.6.3/bin/jmeter THREADS=50 SEARCH_PCT=70 BOOKING_PCT=20 AI_PCT=10 bash scripts/run-jmeter-aws.sh 35.155.125.149`
(50 threads, 10 s ramp-up, 60 s, 70 % search / 20 % booking / 10 % AI request.)

`SEARCH_PCT=70` must be given: the script defaults it to 100, and the plan picks "search" whenever its random
number is below `search_pct`, so with the default no booking or AI request is ever sent. The first attempt without it
(`../20261206-233716/`) was therefore a 50-thread search-only run (410.9 req/s, average 111 ms, p95 238 ms, 0 % errors).

| Request | Count | Throughput | Average | p95 | p99 | Max | Errors |
|---|---|---|---|---|---|---|---|
| login (once per thread) | 50 | — | 3,031 ms | 5,479 ms | 5,535 ms | 5,535 ms | 0 % |
| search | 4,151 | 69.3 req/s | 562 ms | 886 ms | 999 ms | 1,129 ms | 0 % |
| booking (`POST /bookings/request`) | 1,192 | 20.0 req/s | 153 ms | 263 ms | 387 ms | 509 ms | 0 % |
| ai_request (`POST /ai/requests`) | 608 | 10.2 req/s | 160 ms | 314 ms | 482 ms | 602 ms | 0 % |
| **Total** | **6,001** | **99.3 req/s** | **460 ms** | **861 ms** | **1,022 ms** | **5,535 ms** | **0 %** |

Every HTTP answer was the expected one (search 200, booking 202, AI 202, login 200). JMeter's 0 % errors only
covers those HTTP answers. What happened after them (from MySQL and MongoDB, `server-side.txt`):

- **Bookings:** all 1,192 got a decision: 1,103 `pending`, 81 `failed DATE_CONFLICT`, 8 `failed DUPLICATE_BOOKING`
  (random dates, so some requests overlap; those are correct answers). But the booking worker took **21.4 s on average
  (max 29.3 s)** from `processing` to the decision, against tens of milliseconds when the server is quiet (min 21 ms).
- **AI debates:** only **46 of 608 (8 %)** reached a verdict. 509 failed with "The request could not be read in time"
  (the parser missed its deadline) and 53 with "None of the agents answered in time". The chair's deadlines worked as
  designed (each task ended with a clear message, nothing hung), but the agents cannot run 10 debates per second.

What we saw:
1. **The APIs stayed fast; the work behind Kafka queued up.** Booking and AI requests answer in ~150 ms because
   they only publish to Kafka. The booking worker and the AI agents then fell behind: Kafka held the backlog and
   nothing was lost (lag was back to 0 for every consumer group 9 minutes later, check.sh ALL PASS).
2. **Bookings slowed down under load. That is our documented limitation**, the booking service's database connection
   pool (`docs/reports/performance.md`, "Findings": the 20-connection pool and `db.next_id` inside the transaction). Here it
   showed up as the 21 s average wait for a decision, not as HTTP errors, because the API hands the work to the worker.
3. **AI at 10 requests/s is far beyond what this server can debate.** Our AI timings in `performance.md` use 5
   requests at a time. On 2 vCPUs, 10 new debates per second starve the parser, so most tasks time out safely. For the
   demo we run one to three debates at a time, which works (see the three-debates evidence).
4. **Search is 5× slower than in the search-only run** (562 ms vs 111 ms average), because it shares the 2 vCPUs with
   the booking worker, the agents and MongoDB. Logins were slow (3 s) for the same reason: they happen in the ramp-up,
   while the CPU is busiest, and password hashing needs CPU.

Files: `summary.txt`, `console.txt`, `results.jtl` (raw samples), `jmeter.log`, `report/index.html` (HTML dashboard),
`server-side.txt` (reservation and AI task outcomes from the server).
This run wrote about 1,200 reservations and 600 AI tasks into the server's data; `scripts/reset-demo.sh` removed them afterwards.
