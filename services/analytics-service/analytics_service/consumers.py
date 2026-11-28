"""The Analytics Service's Kafka side.

1. One consumer group, `analytics-consumers`, reads EVERY topic from the beginning (spec 8: the dashboards
   combine database records with Kafka events). Each message goes to one collection (store.py):
       trace.steps   -> trace_steps     (journey steps)
       dead.letter   -> dead_letters    (rejected messages, with the original topic and reason)
       anything else -> events          (counted per topic, used for views, searches, latencies, journeys)
   The shared consumer (shared/xenia_shared/kafka.py) validates every envelope, skips duplicates, retries
   and commits the offset only after the message is stored.
2. A lag sampler: every LAG_SAMPLE_SECONDS it records each consumer group's lag (messages not yet
   committed) in `consumer_lag`, for the Platform dashboard's chart (team decision A7a).
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from xenia_shared.config import env_flag, env_int, env_str
from xenia_shared.kafka import TOPICS, MemoryTransport, current_topic, get_transport, start_consumer_thread
from xenia_shared.timeutil import iso_millis, utc_now

from . import store

log = logging.getLogger("xenia.analytics.consumers")
SERVICE = "analytics-service"
GROUP = "analytics-consumers"


def handle(envelope: dict[str, Any], _conn: Any) -> None:
    topic = current_topic() or envelope["event_type"]
    if topic == "trace.steps":
        store.store_trace_step(envelope)
    elif topic == "dead.letter":
        p = envelope["payload"]
        store.store_dead_letter(
            p.get("original_topic", "unknown"), p.get("reason", ""), envelope["trace_id"], envelope["timestamp"],
            p.get("consumer_group", ""), envelope["idempotency_key"],
        )
    else:
        store.store_event(topic, envelope, "kafka")


# ------------------------------------------------------------------ consumer lag (A7a)
def lag_by_group() -> dict[str, int]:
    """Every consumer group's lag right now: messages in its topics it has not committed yet."""
    transport = get_transport()
    if isinstance(transport, MemoryTransport):  # tests and no-Docker runs
        groups = {group for (group, _topic, _partition) in transport._committed}
        return {g: sum(transport.lag(g, t) for t in TOPICS if any(k[0] == g and k[1] == t for k in transport._committed)) for g in groups}
    return _kafka_lag(env_str("KAFKA_BOOTSTRAP", "localhost:9092"))


def _kafka_lag(bootstrap: str) -> dict[str, int]:
    from confluent_kafka import Consumer, TopicPartition
    from confluent_kafka.admin import AdminClient

    # Keep the client in a variable until the answer is in: a client that is thrown away early cancels its request.
    admin = AdminClient({"bootstrap.servers": bootstrap})
    groups = [g.group_id for g in admin.list_consumer_groups(request_timeout=10).result().valid]
    probe = Consumer({"bootstrap.servers": bootstrap, "group.id": "analytics-lag-probe", "enable.auto.commit": False})
    try:
        ends = {}
        for topic in TOPICS:
            for partition in range(3):
                _low, high = probe.get_watermark_offsets(TopicPartition(topic, partition), timeout=5)
                ends[(topic, partition)] = high
    finally:
        probe.close()
    lags: dict[str, int] = {}
    for group in groups:
        if group == "analytics-lag-probe":
            continue
        # A consumer with the group's id can READ the group's committed offsets without joining it.
        reader = Consumer({"bootstrap.servers": bootstrap, "group.id": group, "enable.auto.commit": False})
        try:
            committed = reader.committed([TopicPartition(t, p) for (t, p) in ends], timeout=10)
        finally:
            reader.close()
        lags[group] = sum(max(ends[(tp.topic, tp.partition)] - tp.offset, 0) for tp in committed if tp.offset >= 0)
    return lags


def sample_lag_once() -> int:
    """Record one lag sample per group. Returns how many groups were sampled."""
    now = utc_now()
    lags = lag_by_group()
    if lags:
        store.db().consumer_lag.insert_many([{"ts": now.replace(tzinfo=None), "timestamp": iso_millis(now), "group": g, "lag": int(v)} for g, v in lags.items()])
    return len(lags)


def start_lag_sampler(stop: threading.Event) -> threading.Thread:
    interval = env_int("LAG_SAMPLE_SECONDS", 60)

    def loop() -> None:
        while not stop.is_set():
            try:
                sample_lag_once()
            except Exception:  # noqa: BLE001  (Kafka briefly unreachable: try again next time)
                log.exception("consumer lag sample failed")
            stop.wait(interval)

    thread = threading.Thread(target=loop, name="lag-sampler", daemon=True)
    thread.start()
    return thread


def start() -> list[threading.Event]:
    """Start the consumer and the lag sampler (switch off with RUN_CONSUMERS=off, e.g. in tests)."""
    if not env_flag("RUN_CONSUMERS", True):
        return []
    _thread, stop = start_consumer_thread(list(TOPICS), GROUP, handle, SERVICE)
    lag_stop = threading.Event()
    start_lag_sampler(lag_stop)
    return [stop, lag_stop]


def wait_until(predicate, seconds: float) -> bool:  # small helper for tests
    deadline = time.time() + seconds
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()
