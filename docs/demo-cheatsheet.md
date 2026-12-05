# Demo cheat sheet (on the server)

Copy-paste commands for the live demo. Run them in the repo folder on the server
(`cd ~/data260-group7-rental-platform`); they work the same on a laptop with the Docker stack.
Kafka runs in the container `xenia-kafka`; its tools are in `/opt/kafka/bin`.

## Is everything up?

```bash
docker compose ps                              # every container "running" or "running (healthy)"
```

## Kafka

```bash
# Every topic
docker exec xenia-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --list

# Every consumer group, per partition: CURRENT-OFFSET, LOG-END-OFFSET and LAG (0 = all caught up)
docker exec xenia-kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092 --describe --all-groups

# Only the booking workers
docker exec xenia-kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092 --describe --group booking-workers

# Watch new booking requests arrive live (the key is the reservation id, then the envelope). Make a booking in the browser.
# Ctrl+C to stop. It is its own consumer group, so it takes nothing away from the booking workers.
docker exec -it xenia-kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 \
  --topic booking.requested --property print.key=true --property key.separator=" | "
```

Add `--from-beginning` to the console consumer to replay every booking request since the start.

## Logs per service

```bash
docker compose logs -f booking-worker          # Ctrl+C to stop following
docker compose logs -f booking-service
docker compose logs -f ai-chair                # the debate's chair; also ai-parser, ai-matcher, ai-risk, ai-fairness, ai-explanation
docker compose logs -f ai-service property-service analytics-service
docker compose logs --tail 50 frontend         # nginx: every request through port 80
```

## Spec 13.2: the consumer stops and recovers

```bash
docker compose stop booking-worker
```

1. In the browser, book a stay: it stays **"Processing…"** (the request waits in Kafka).
2. Show the waiting message: run the "Only the booking workers" command above. One partition shows **LAG 1**.

```bash
docker compose start booking-worker
```

3. Within seconds the booking becomes **pending** (once, no duplicate) and the group's LAG is back to **0**.

## AI dashboard: put the benchmark rows back

After a data reset the 50-request benchmark rows are gone from the AI dashboard. One command loads them again
from `tests/evaluation/results/` (no rerun):

```bash
docker compose run --rm benchmark-rows
```

## Never during the demo

`docker compose down -v` deletes every database. To restart something, use `docker compose restart <service>`,
or `docker compose up -d` (it starts whatever is stopped).
