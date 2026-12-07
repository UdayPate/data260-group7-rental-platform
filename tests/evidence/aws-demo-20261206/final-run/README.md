# Final AWS verification before the demo (2026-12-06 23:36 PST to 2026-12-07 00:05 PST)

Server: `http://35.155.125.149` (EC2, 2 vCPUs, 7.6 GB, whole stack in Docker Compose, project `xenia-app`).
Server repo: `main` at `144572a` (the `git pull` brought in only evidence files, so nothing was rebuilt). No code was changed.

| # | What | File(s) | Result |
|---|---|---|---|
| 0 | `bash scripts/check.sh` before the tests | `0-check-before.txt` | **ALL PASS** |
| 1 | Mixed JMeter run, 50 threads, 70/20/10 search/booking/AI | `tests/performance/results-aws/20261206-234035/` (`observations.md`) | 0 % HTTP errors; see the limits below |
| 2a | Double booking (13.1): 20 guests, the same nights of p_005 | `2a-double-booking.txt` | **PASS**: 1 pending, 19 DATE_CONFLICT, one set of nights |
| 2b | Availability conflict (13.3): two overlapping host blocks | `2b-availability-conflict.txt` | **PASS**: one 201, one 409 naming the winner |
| 2c | Redis cache and invalidation (13.9) | `2c-redis.txt` | **PASS**: MISS, HIT, MISS with the new price, HIT; HIT 4.5 ms vs MISS 8.3 ms median; INCR 0.055 ms. Search answered 200 with Redis stopped (that step by hand, at the end of the file) |
| 2d | Three concurrent debates (13.11) | `2d-three-debates.txt` | **PASS**: 3/3 finished, 0 foreign events, no seq gaps, one partition per trace_id |
| 2e | Agent timeout (13.10) | `2e-agent-timeout.txt` | **PASS**: risk timed out in round 2 after 8,072 ms (deadline 8,000); still a verdict; risk listed as missing; 289 ms normal vs 8,228 ms delayed |
| 2f | Invalid agent output (7.5.5) | `2f-invalid-agent-output.txt` | **PASS**: one rejection (matcher, round 0, retry) naming `ranked[0].property_id` and `ranked[0].score`, retry succeeded |
| — | Consumer recovery (13.2) | `../server-outputs.txt` (earlier run) | skipped here, already recorded |
| 3 | Two-window live update (13.4) and host dashboard, headless Chrome | `3-browser/` | **PASS**: Sam's page marked the nights taken without a refresh, **21 ms** (13 ms delivery + 8 ms rendering); Request to book disabled. Host dashboard loads with real numbers |
| 4 | `bash scripts/reset-demo.sh --yes`, then `check.sh` | `4a-reset-demo.txt`, `4b-check-after-reset.txt` | reset exit 0; **ALL PASS** |

How step 2 ran: `2-run-evidence.sh` (copied to the server's `/tmp`, removed afterwards) starts a throwaway `python:3.12`
container on the Compose network `xenia-app_default` with the repo mounted read-only, installs `pymysql redis confluent_kafka`
inside it and runs `tests/evidence/<name>/run.py` against the services by container name. No ports were published.

How step 3 ran: `3-browser/live-update.mjs` (playwright-core driving the laptop's Chrome, headless, from a scratch folder
outside the repo). Sam (one browser context) opens p_003 Rose Garden Bungalow with 2027-11-02 to 2027-11-04 picked. Alex (a second,
separate context) books those nights through the page. The log and the 4 screenshots are in `3-browser/`.

Odd things seen:
- The mixed JMeter run needs `SEARCH_PCT=70`: with only `BOOKING_PCT=20 AI_PCT=10` the script's default `SEARCH_PCT=100`
  makes every request a search (that run is `tests/performance/results-aws/20261206-233716/`, kept as a search-only result).
- Under the mixed load only 46 of 608 AI debates reached a verdict (the rest timed out safely), and bookings waited 21 s on
  average for the worker's decision. Details: the mixed run's `observations.md`.
- Before the reset, the host dashboard's funnel showed "Booking requests 12700%" (the JMeter bookings against one day of
  views). The percentages are not capped at 100 %. The reset removed that data.
