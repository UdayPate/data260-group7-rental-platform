# One-page cheat sheet: what each command shows and what to say

On the server: `cd ~/data260-group7-rental-platform`. `K` below means `docker exec xenia-kafka /opt/kafka/bin`.
Real outputs from 2026-12-06 are in `server-outputs.txt` next to this file.

| Command | What you see | What to say |
|---|---|---|
| `bash scripts/check.sh` | One PASS/FAIL line per container, per service health URL, for the 20 Kafka topics and per consumer group's lag. Ends with **ALL PASS**. | "This is our one-command health check: every container is up, every API answers through port 80, all 20 topics exist, and no consumer is behind." |
| `docker compose ps` | Each service and its status, e.g. `Up 18 minutes (healthy)`. | "The whole system runs as Docker containers on one EC2 server. *healthy* means its own health check passes." |
| `$K/kafka-topics.sh --bootstrap-server localhost:9092 --list` | The 20 topic names (plus `__consumer_offsets`, Kafka's own bookkeeping). | "Each kind of event has its own topic: bookings, availability, AI debate rounds, tracing, dead letters." |
| `$K/kafka-topics.sh ... --describe --topic booking.requested` | `PartitionCount: 3`, `ReplicationFactor: 1`. | "Each topic has 3 partitions so work can be spread out. Replication is 1 because there is one broker on one server." |
| `$K/kafka-consumer-groups.sh ... --describe --all-groups` | A table per group: TOPIC, PARTITION, CURRENT-OFFSET (what the group has read), LOG-END-OFFSET (what has been written), **LAG** (the difference). `-` means nothing was ever read on that partition. | "Each service is its own consumer group, so every service gets its own copy of each event. LAG 0 everywhere means everything is caught up." |
| `$K/kafka-consumer-groups.sh ... --describe --group booking-workers` | Only the booking worker's group. | "The booking worker is the consumer that turns a request into a pending reservation." |
| `docker exec -it xenia-kafka .../kafka-console-consumer.sh --topic booking.requested --property print.key=true ...` | Waits; when someone books, one line appears: `r_067 \| {"event_type":"booking.requested","trace_id":...}`. Ctrl+C to stop. | "The key is the reservation id, so all events for one reservation go to the same partition, in order. The value is our shared envelope with a trace_id." |

## Spec 13.2: the consumer stops and recovers (tested, works)

| Step | Command / action | What you see | What to say |
|---|---|---|---|
| 1 | `docker compose stop booking-worker` | `Container xenia-booking-worker Stopped` | "I'm simulating a consumer crash." |
| 2 | Sam books in the browser | It stays **Processing…** (we saw status `processing` 5 s later). | "The API accepted the request and put it in Kafka, but nobody is processing it. Nothing is lost." |
| 3 | `--describe --group booking-workers` | `Consumer group 'booking-workers' has no active members.` | "No worker is connected; the message is waiting in Kafka." |
| 4 | `docker compose start booking-worker` | Started; its log says `consumer group 'booking-workers' started`. | "The worker comes back and continues from its last saved position." |
| 5 | Look at the booking again | **pending**, exactly once (we checked: 1 reservation, no duplicate). Group LAG is 0. | "It caught up by itself, and the booking was created once, not twice." |

**Watch out (seen in our run):** the runbook says "one partition shows LAG 1", but our run did **not** show it.
The booking went to a partition the group had never read before, and Kafka doesn't list such a partition while the group
is stopped. Only partition 1 appeared, with LAG 0. If this happens live, say: "The group has no active members, and the
booking is still *processing*: the message waits in Kafka." The status in the browser is the proof. (Partitions 1 and 2
now have saved positions, so LAG 1 will show if the booking lands there; partition 0 still has none.)

## Other things that look scary but are fine

- `docker compose logs --tail 20 booking-worker` may show many `Connect to ... kafka:19092 failed: Connection refused`
  lines. They are from when the server booted and the worker started before Kafka was ready. The client retries,
  and the next lines say `started`.
- The console consumer with `--timeout-ms` ends with `ERROR ... TimeoutException`. That only means "no more messages
  arrived in time"; it is not a failure. In the live demo (without `--timeout-ms`) you stop it with Ctrl+C.
- `docker compose start booking-worker` also prints the jwt-secret, kafka-init and database containers. Compose
  checks the worker's dependencies first; it doesn't restart them.
- After `docker compose restart` (everything), the stack needed about 40 s before check.sh was ALL PASS. Reload open
  browser tabs afterwards.

**Never** run `docker compose down -v`: it deletes every database.
