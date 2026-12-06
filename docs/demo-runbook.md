# Demo runbook (for whoever presents)

One page, in demo order, following the TA's checklist. Commands are run in a terminal on the server
(`cd ~/data260-group7-rental-platform`); the full list is in [demo-cheatsheet.md](demo-cheatsheet.md).
Every password is `demo1234`. **Alex** = `alex.chen@example.com` (guest), **Sam** = `sam.rivera@example.com`
(guest), **Maya** = `maya.ortiz@example.com` (host of Willow Glen Craftsman Cottage, `p_001`), **admin** = `admin@example.com`.

## Before the demo (30 minutes ahead)

- [ ] EC2 → Instances → `xenia` is **Running**; copy the **Public IPv4 address** (it changes after a stop).
- [ ] `bash scripts/check.sh` on the server: **ALL PASS**. If not, see "If something fails" below.
- [ ] Fresh, warmed-up data, about 2 minutes: `bash scripts/reset-demo.sh`, then type `yes`. It deletes everything and
      reseeds; skip it to keep rehearsal data. Afterwards every dashboard has data.
- [ ] JMeter results ready: on a laptop, `bash scripts/run-jmeter-aws.sh <public-ip>` and keep the folder it prints.
- [ ] Browser window 1 (normal): `http://<public-ip>`, logged in as **Alex**. Window 2 (a **second Chrome profile** or
      a private window: each window is its own session): logged in as **Sam**. Terminal: SSH to the server.
- [ ] Pick nights for the live booking: at least 3 weeks out, not booked yet (the calendar shows free nights).

## The demo

| # | TA checklist | Who / where | Click / say | Show in the terminal |
|---|---|---|---|---|
| 1 | Full flow on AWS | Window 1, Alex | Show the address bar (`http://<public-ip>`): the whole app runs on one EC2 server, all through port 80. **Search** San Jose, 2 guests → open **Willow Glen Craftsman Cottage**. | `docker compose ps` (every service running) |
| 2 | Kafka producers and consumers | Terminal | The Booking API produces `booking.requested`; the `booking-workers` group consumes it, and so does `analytics-consumers` (every topic). | Start the **live consumer on `booking.requested`** and leave it running |
| 3 | Booking + real time (13.4) | Window 2 Sam, then Window 1 Alex | Sam opens the same listing and picks the same nights. Alex picks the nights → **Request to book**: "Processing…" then "Request sent!". Sam's page turns the nights unavailable and blocks the button **without a refresh**. | The booking's message appears in the live consumer (key = reservation id) |
| 4 | Host side | Window 1: **Log out** → Maya | **Reservations** → Alex's request → **Approve**. **Dashboards**: the views → booking funnel. | `docker compose logs --tail 20 booking-worker` |
| 5 | Kafka topics, consumer groups, lag | Terminal | 20 topics, 3 partitions each; each service is its own consumer group; LAG 0 = caught up. Who produces what: see the table below. | **List topics**, then **describe all consumer groups** |
| 6 | Consumer failure and recovery (13.2) | Terminal + Window 2 (Sam) | Stop the worker, Sam books other free nights: it stays "Processing…". Show LAG 1. Start the worker: it becomes pending, once. | The **13.2** block of the cheat sheet |
| 7 | AI agents (debate) | Window 2, Sam | **AI Assistant** → type `2 nights in San Jose for 2, under $250, parking, kitchen, rating ≥ 4.5` → **Ask the agents**. Point at the rounds, the chair's challenge, the votes with reasons, the verdict and the dissent note. **Approve**. | `docker compose logs -f ai-chair` while it runs (Ctrl+C after) |
| 8 | Logs | Terminal | One request, followed across services by its `trace_id`. | `docker compose logs --tail 30 booking-service` and `analytics-service` |
| 9 | Dashboards (all features) | Window 1: Log out → admin | **Platform dashboard**: events by topic, consumer lag, throughput, latencies. Pick the booking in **Recent traces**: its journey across services. **AI dashboard**: debate timeline, votes, the 50-request benchmark (precision@10, recall@10), Versions panel. | |
| 10 | JMeter on AWS and results | Laptop | Either run it live (`bash scripts/run-jmeter-aws.sh <public-ip>`, about 1 minute) or open the prepared folder: `summary.txt` (throughput, average, p95, errors) and `report/index.html`. Then the full experiment results in `docs/reports/performance.md` (slide 5 bars). | |
| 11 | Troubleshooting | Terminal | How we diagnose: `bash scripts/check.sh`, `docker compose ps`, `docker compose logs <service>`, consumer lag, the dead-letter list on the Platform dashboard. | `bash scripts/check.sh` |

**Who produces and consumes what** (step 5):

| Topic | Producer → consumers |
|---|---|
| `booking.requested/approved/declined/cancelled/completed` | Booking API → `booking-workers`, `analytics-consumers` |
| `availability.blocked/released` | booking worker / Property Service → Property Service (WebSocket push to open pages), Analytics |
| `property.viewed`, `search.performed`, `availability.notified`, `property.saved` | browser via Analytics ingest / Property Service → Analytics |
| `review.created` | Review Service → `property-service-rating` (updates the listing's rating), Analytics |
| `ai.requests`, `debate.round.0/1/2`, `ai.results` | AI service and the six agents: each agent is its own group (`agent-parser`, `agent-matcher`, `agent-risk`, `agent-fairness`, `agent-explanation`, `ai-chair`) |
| `trace.steps`, `dead.letter` | every service → Analytics (journeys, dead-letter list) |

## If something fails mid-demo

Stay calm and narrate: the troubleshooting is part of what the TA checks.

| Symptom | Do this (in the terminal) |
|---|---|
| A page shows "Couldn't load …" | `bash scripts/check.sh` → the FAIL line names the service → `docker compose restart <service>`, wait 20 s, reload the page. |
| A booking stays "Processing…" (not during step 6) | `docker compose ps booking-worker`; if it is stopped, `docker compose start booking-worker`. It finishes by itself. |
| The debate stops or shows a timed-out agent | That is the designed behaviour (spec 13.10): the debate continues without it. Otherwise `docker compose restart ai-chair` and ask again. |
| Sam's page doesn't update live | Reload Sam's page (the calendar re-reads on reconnect) and show the booked nights; the live update works on the next booking. |
| The whole site doesn't load | Check the IP (it changes after a stop/start). `docker compose ps`; `docker compose up -d` starts whatever is stopped. |
| Login fails for everyone | `docker compose restart user-service`. |
| Nothing helps | Show the same step from the prepared screenshots or the evidence scripts' saved output (`tests/evidence/`), then continue with the next step. **Never** run `docker compose down -v` during the demo. |
