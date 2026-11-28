"""What the Analytics Service stores (MongoDB, spec 3.2), and how.

Its own collections (created for it in infra/mongo/init.js):
    events          every Kafka message it consumes and every UI event sent to /events/ingest,
                    unique (topic, idempotency_key), so a redelivered message is stored once
    trace_steps     the journey steps every service publishes on `trace.steps` (spec 8)
    dead_letters    messages rejected anywhere (the `dead.letter` topic) and envelopes rejected by
                    /events/ingest
    consumer_lag    one row per consumer group per minute (sampled from Kafka, see lag.py)
    evaluation_results   the 50-request benchmark results, written by Rohini and Shashank's script

It READS (never writes) Himja's collections: ai_tasks, ai_events, ai_results (the debates) and reviews.

Times: each stored document keeps the envelope's ISO `timestamp` and a `ts` datetime (UTC, no
timezone) so time ranges can be queried.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from xenia_shared.mongo import get_mongo, is_duplicate
from xenia_shared.timeutil import parse_iso, utc_now

log = logging.getLogger("xenia.analytics.store")


def db() -> Any:
    return get_mongo()


def ensure_indexes() -> None:
    d = db()
    # Older volumes (infra/mongo/init.js) made idempotency_key ALONE unique. The envelope rule is "unique per
    # event", and the same event may be stored under two topics, so the key is unique per topic instead.
    try:
        d.events.drop_index("idempotency_key_1")
    except Exception:  # noqa: BLE001  (no such index: nothing to do)
        pass
    d.events.create_index([("topic", 1), ("idempotency_key", 1)], unique=True)
    d.events.create_index([("trace_id", 1), ("ts", 1)])
    d.events.create_index([("topic", 1), ("ts", -1)])
    d.trace_steps.create_index("step_key", unique=True)
    d.trace_steps.create_index([("trace_id", 1), ("ts", 1)])
    d.trace_steps.create_index([("ts", -1)])
    d.dead_letters.create_index("dead_key", unique=True)
    d.dead_letters.create_index([("ts", -1)])
    d.consumer_lag.create_index([("ts", -1)])


def to_ts(iso: str | None) -> datetime:
    """An ISO time as a UTC datetime without timezone (how MySQL and our queries compare times)."""
    try:
        return parse_iso(iso).replace(tzinfo=None) if iso else utc_now().replace(tzinfo=None)
    except ValueError:
        return utc_now().replace(tzinfo=None)


def store_event(topic: str, envelope: dict[str, Any], source: str) -> bool:
    """Store one event. Returns False if it was already stored (same topic and idempotency_key)."""
    document = {
        "topic": topic,
        "event_type": envelope["event_type"],
        "trace_id": envelope["trace_id"],
        "timestamp": envelope["timestamp"],
        "ts": to_ts(envelope["timestamp"]),
        "actor_id": envelope["actor_id"],
        "entity": envelope["entity"],
        "payload": envelope["payload"],
        "idempotency_key": envelope["idempotency_key"],
        "source": source,  # "kafka" or "ingest"
    }
    try:
        db().events.insert_one(document)
        return True
    except Exception as problem:  # noqa: BLE001
        if is_duplicate(problem):
            return False
        raise


def store_trace_step(envelope: dict[str, Any]) -> None:
    """One `trace.steps` message as the contract's TraceStep (spec 8)."""
    p = envelope["payload"]
    document = {
        "step_key": envelope["idempotency_key"],
        "trace_id": envelope["trace_id"],
        "event_type": p.get("step_event_type", "step"),
        "service": p.get("service", envelope["actor_id"]),
        "timestamp": envelope["timestamp"],
        "ts": to_ts(envelope["timestamp"]),
        "latency_ms": float(p.get("latency_ms") or 0),
        "status": p.get("status", "ok"),
        "error": p.get("error"),
    }
    try:
        db().trace_steps.insert_one(document)
    except Exception as problem:  # noqa: BLE001
        if not is_duplicate(problem):
            raise


def store_dead_letter(topic: str, reason: str, trace_id: str, timestamp: str, group: str, key: str) -> None:
    document = {"dead_key": key, "topic": topic, "reason": reason, "trace_id": trace_id, "timestamp": timestamp, "ts": to_ts(timestamp), "consumer_group": group}
    try:
        db().dead_letters.insert_one(document)
    except Exception as problem:  # noqa: BLE001
        if not is_duplicate(problem):
            raise
