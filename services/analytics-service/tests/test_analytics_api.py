"""Analytics Service tests: ingest, the Kafka consumer, the four dashboards, journeys and the spec endpoints,
with the contract's access rules (docs/api/data-contract.md "Analytics & Logging Service")."""
import uuid
from datetime import timedelta

from xenia_shared.auth import sign_token
from xenia_shared.envelope import make_envelope
from xenia_shared.kafka import TOPICS, process_record, publish
from xenia_shared.mongo import get_mongo
from xenia_shared.timeutil import iso_millis, iso_seconds, utc_now

from analytics_service import consumers

SEED_TRACE_R001 = "5eed0000-0000-4000-8000-000000000001"


def auth(user_id, role):
    return {"Authorization": "Bearer " + sign_token(user_id, role, "x")}


ADMIN, ALEX, MAYA = auth("adm_001", "admin"), auth("g_001", "guest"), auth("h_001", "host")


def ui_event(event_type, entity_id, payload=None, trace=None, key=None):
    return make_envelope(event_type, trace or str(uuid.uuid4()), "g_001", "property", entity_id, payload or {}, key or str(uuid.uuid4()))


def drain(kafka):
    """Run the analytics consumer over everything waiting in Kafka."""
    consumer = kafka.consumer(list(TOPICS), consumers.GROUP)
    while (record := consumer.poll(0.01)) is not None:
        process_record(record, consumers.GROUP, consumers.handle, consumers.SERVICE, transport=kafka, commit=consumer.commit)
    consumer.close()


def error(response):
    return response.json()["error"]


# ---------------------------------------------------------------- ingest
def test_ingest_accepts_once_then_reports_the_duplicate(client, kafka):
    event = ui_event("property.viewed", "p_001")
    first = client.post("/events/ingest", json=event, headers=ALEX)
    assert first.status_code == 202 and first.json() == {"accepted": True, "duplicate": False}
    again = client.post("/events/ingest", json=event, headers=ALEX)
    assert again.status_code == 200 and again.json() == {"accepted": True, "duplicate": True}
    assert get_mongo().events.count_documents({"topic": "property.viewed"}) == 1
    assert [m["idempotency_key"] for m in kafka.messages("property.viewed")] == [event["idempotency_key"]]   # passed on to Kafka
    drain(kafka)  # the consumer gets it back from Kafka: still stored once
    assert get_mongo().events.count_documents({"topic": "property.viewed"}) == 1


def test_ingest_rejects_bad_envelopes_and_counts_them(client, kafka):
    bad = ui_event("property.viewed", "p_001")
    del bad["idempotency_key"]
    response = client.post("/events/ingest", json=bad, headers=ALEX)
    assert response.status_code == 400 and "idempotency_key" in error(response)["message"]
    unknown = client.post("/events/ingest", json=ui_event("booking.requested", "r_001"), headers=ALEX)
    assert unknown.status_code == 400 and "may only send" in error(unknown)["message"]
    assert client.post("/events/ingest", json=ui_event("property.viewed", "p_001")).status_code == 401
    platform = client.get("/analytics/platform/dashboard", headers=ADMIN).json()
    assert platform["rejected_envelopes"] == 2
    assert {d["reason"].split(":")[0] for d in platform["dead_letters"]} == {"Rejected envelope"}


# ---------------------------------------------------------------- the Kafka consumer
def test_consumer_stores_events_steps_and_dead_letters_by_topic(client, kafka):
    trace = str(uuid.uuid4())
    publish("booking.requested", make_envelope("booking.requested", trace, "g_001", "reservation", "r_900", {}, f"{trace}:booking.requested"))
    publish("trace.steps", make_envelope("trace.step", trace, "booking-worker", "trace", trace, {"service": "booking-worker", "step_event_type": "booking.requested", "latency_ms": 12.5, "status": "retried", "error": "deadlock"}), key=trace)
    publish("dead.letter", make_envelope("dead.letter", trace, "booking-workers", "message", "x", {"original_topic": "booking.requested", "reason": "Gave up after retries", "consumer_group": "booking-workers"}, "dead:1"))
    # The AI chair sends round.started to two topics (different keys): counted under each topic
    publish("ai.requests", make_envelope("round.started", trace, "chair", "ai_task", "task_001", {"round": 0}, "task_001:chair:round.started:r0"))
    publish("debate.round.1", make_envelope("round.started", trace, "chair", "ai_task", "task_001", {"round": 2}, "task_001:chair:round.started:r2"))
    drain(kafka)
    drain(kafka)  # a second pass (as after a restart) changes nothing
    d = get_mongo()
    assert d.events.count_documents({}) == 3
    assert sorted(e["topic"] for e in d.events.find({"event_type": "round.started"})) == ["ai.requests", "debate.round.1"]
    step = d.trace_steps.find_one({"trace_id": trace})
    assert step["service"] == "booking-worker" and step["status"] == "retried" and step["latency_ms"] == 12.5
    assert d.dead_letters.find_one({"trace_id": trace})["topic"] == "booking.requested"
    platform = client.get("/analytics/platform/dashboard", headers=ADMIN).json()
    topics = {t["topic"]: t["count"] for t in platform["events_by_topic"]}
    assert topics["booking.requested"] == 1 and topics["trace.steps"] == 1 and topics["dead.letter"] == 1
    assert {"service": "booking-worker", "errors": 0, "retries": 1} in platform["errors_retries"]


def test_consumer_lag_is_sampled(client, kafka):
    publish("booking.requested", make_envelope("booking.requested", str(uuid.uuid4()), "g_001", "reservation", "r_901", {}, "lag-1"))
    publish("booking.requested", make_envelope("booking.requested", str(uuid.uuid4()), "g_001", "reservation", "r_902", {}, "lag-2"))
    worker = kafka.consumer(["booking.requested"], "booking-workers")
    worker.commit(worker.poll(0.1))   # the worker has done one of the two
    worker.close()
    assert consumers.sample_lag_once() >= 1
    platform = client.get("/analytics/platform/dashboard?days=7", headers=ADMIN).json()
    assert "booking-workers" in platform["consumer_groups"]
    assert platform["consumer_lag"][-1]["booking-workers"] == 1
    assert len(platform["consumer_lag"]) == 7 and platform["sources"]["kafka"]["kind"] == "computed"


# ---------------------------------------------------------------- Guest
def test_guest_dashboard_from_the_database(client, kafka):
    response = client.get("/analytics/guest/dashboard?guest_id=g_001&days=30", headers=ALEX)
    assert response.status_code == 200
    body = response.json()
    assert len(body["bookings_per_day"]) == 30 and [s["status"] for s in body["status_summary"]] == ["processing", "pending", "approved", "completed", "declined", "cancelled", "failed"]
    assert sum(s["count"] for s in body["status_summary"]) > 0   # Alex has seed reservations
    assert len(body["saved_per_week"]) == 5 and all(v["kind"] == "computed" for v in body["sources"].values())
    assert client.get("/analytics/guest/dashboard?guest_id=g_002", headers=ALEX).status_code == 403     # someone else's
    assert client.get("/analytics/guest/dashboard?guest_id=g_001", headers=MAYA).status_code == 403     # a host
    assert client.get("/analytics/guest/dashboard?guest_id=g_001&days=12", headers=ALEX).status_code == 400
    assert client.get("/analytics/guest/dashboard?guest_id=g_001").status_code == 401


# ---------------------------------------------------------------- Host
def test_host_dashboard_counts_real_views(client, kafka):
    for _ in range(3):
        client.post("/events/ingest", json=ui_event("property.viewed", "p_001"), headers=ALEX)   # Maya's listing
    client.post("/events/ingest", json=ui_event("property.viewed", "p_003"), headers=ALEX)       # Daniel's
    body = client.get("/analytics/host/dashboard?host_id=h_001", headers=MAYA).json()
    funnel = {s["step"]: s["count"] for s in body["funnel"]}
    assert funnel["views"] == 3          # A6a: real views only, no sample baseline
    assert len(body["revenue_by_month"]) == 12 and len(body["rating_by_month"]) == 12
    assert 0 <= body["occupancy_rate"] <= 1 and body["average_nightly_price"] > 0
    assert body["sources"]["funnel"]["kind"] == "computed"
    assert client.get("/analytics/host/dashboard?host_id=h_002", headers=MAYA).status_code == 403
    assert client.get("/analytics/host/dashboard?host_id=h_001", headers=ADMIN).status_code == 403


# ---------------------------------------------------------------- Platform: latencies
def test_workflow_latencies_are_measured(client, kafka):
    client.post("/events/ingest", json=ui_event("search.performed", "all", {"results": 6, "latency_ms": 40}), headers=ALEX)
    client.post("/events/ingest", json=ui_event("search.performed", "all", {"results": 6, "latency_ms": 60}), headers=ALEX)
    client.post("/events/ingest", json=ui_event("availability.notified", "p_005", {"latency_ms": -12}), headers=ALEX)  # clocks: never below 0
    trace = str(uuid.uuid4())
    sent = utc_now()
    publish("booking.requested", make_envelope("booking.requested", trace, "g_001", "reservation", "r_903", {}, f"{trace}:booking.requested", timestamp=iso_millis(sent)))
    publish("trace.steps", make_envelope("trace.step", trace, "booking-worker", "trace", trace, {"service": "booking-worker", "step_event_type": "booking.requested", "latency_ms": 9, "status": "ok", "error": None}, timestamp=iso_millis(sent + timedelta(milliseconds=250))), key=trace)
    drain(kafka)
    rows = {r["workflow"]: r for r in client.get("/analytics/platform/dashboard", headers=ADMIN).json()["workflow_latency"]}
    assert set(rows) == {"Property search", "Booking request → stored", "AI request → verdict", "Dates taken → other viewers’ pages"}   # A3a: no "host notified"
    assert rows["Property search"]["avg_ms"] == 50
    assert rows["Booking request → stored"]["avg_ms"] == 250
    assert rows["Dates taken → other viewers’ pages"]["avg_ms"] == 0
    assert client.get("/analytics/platform/dashboard", headers=ALEX).status_code == 403


# ---------------------------------------------------------------- AI
def add_debate(task_id, trace_id, guest="g_001", score=0.33, decision="approved", dissent=True):
    d = get_mongo()
    created = utc_now().replace(microsecond=0) - timedelta(hours=1)   # whole seconds, like the AI service
    d.ai_tasks.insert_one({"task_id": task_id, "trace_id": trace_id, "guest_id": guest, "request_text": "2 nights in San Jose for 2", "created_datetime": iso_seconds(created), "status": "completed"})
    events = [("parser", "requirements.parsed", {}), ("chair", "disagreement.detected", {"round": 0, "score": score}),
              ("chair", "challenge.issued", {"round": 1}), ("chair", "challenge.issued", {"round": 1}),
              ("matcher", "vote.cast", {"round": 2, "vote": "keep"}), ("fairness", "vote.cast", {"round": 2, "vote": "switch"}),
              ("harness", "agent.timed_out", {"agent": "risk", "round": 2, "reason": "late"}), ("chair", "result.published", {})]
    for seq, (actor, kind, payload) in enumerate(events, start=1):
        d.ai_events.insert_one({"task_id": task_id, "trace_id": trace_id, "seq": seq, "event_type": kind, "actor_id": actor, "payload": payload,
                                "timestamp": iso_millis(created + timedelta(seconds=seq * 2)), "entity": {"entity_type": "ai_task", "entity_id": task_id}})
    d.ai_results.insert_one({"task_id": task_id, "recommended": {"score": 0.8}, "dissent_note": "x" if dissent else None,
                             "human_decision": {"decision": decision} if decision else None})


def test_ai_dashboard_from_the_debate_records(client, kafka):
    add_debate("task_001", "t-1")
    add_debate("task_002", "t-2", score=0, decision="rejected", dissent=False)
    body = client.get("/analytics/ai/dashboard", headers=ADMIN).json()
    assert body["debates"] == 2 and body["timeline"]["task_id"] == "task_002"
    assert {b["bucket"]: b["debates"] for b in body["disagreement_histogram"]} == {"0": 1, "0.33": 1, "0.67": 0}
    assert body["average_challenges"] == 2 and body["dissent_rate"] == 0.5
    assert {v["vote"]: v["count"] for v in body["votes"]} == {"keep": 2, "switch": 2, "abstain": 0, "timeout": 2}
    assert body["approvals"] == {"approved": 1, "edited": 0, "rejected": 1}
    assert body["sources"]["evaluation"]["kind"] == "sample" and len(body["evaluation"]) == 5   # A5a until the benchmark runs
    get_mongo().evaluation_results.insert_one({"configuration": "Full debate with Bias Auditor", "precision_at_10": 0.6, "recall_at_10": 0.7, "mean_rank": 3.0})
    later = client.get("/analytics/ai/dashboard?trace_id=t-1", headers=ADMIN).json()
    assert later["sources"]["evaluation"]["kind"] == "computed" and later["evaluation"][0]["precision_at_10"] == 0.6
    assert later["trace_id"] == "t-1" and later["debates"] == 1
    timeline = later["timeline"]["points"]
    assert timeline[0]["agent"] == "parser" and any(p["agent"] == "risk" and p["event_type"] == "agent.timed_out" for p in timeline)
    guest = client.get("/analytics/guest/dashboard?guest_id=g_001", headers=ALEX).json()
    assert guest["average_match_score"] == 0.8 and guest["recommendation_approvals"]["approved"] == 1
    verdict = {r["workflow"]: r for r in client.get("/analytics/platform/dashboard", headers=ADMIN).json()["workflow_latency"]}
    assert verdict["AI request → verdict"]["avg_ms"] == 16000


# ---------------------------------------------------------------- journeys
def test_journeys_merge_history_kafka_and_steps(client, kafka):
    seed = client.get(f"/analytics/traces/{SEED_TRACE_R001}", headers=ADMIN).json()
    assert seed["kind"] == "booking" and seed["entity_id"] == "r_001" and seed["steps"][0]["event_type"] == "status → completed"
    assert seed["steps"][0]["service"] == "seed data" and seed["source"]["kind"] == "computed"
    publish("booking.approved", make_envelope("booking.approved", SEED_TRACE_R001, "h_001", "reservation", "r_001", {}, f"{SEED_TRACE_R001}:booking.approved"))
    drain(kafka)
    again = client.get(f"/analytics/traces/{SEED_TRACE_R001}", headers=ADMIN).json()
    assert [s["event_type"] for s in again["steps"]][-1] == "booking.approved" and again["step_count"] == 2
    add_debate("task_003", "t-3")
    listed = client.get("/analytics/traces?limit=5", headers=ADMIN).json()["items"]
    assert len(listed) == 5 and listed[0]["kind"] == "ai" and listed[0]["trace_id"] == "t-3" and listed[0]["has_problem"] is True
    assert client.get("/analytics/traces/nope", headers=ADMIN).status_code == 404
    assert client.get("/analytics/traces?limit=500", headers=ADMIN).status_code == 400
    assert client.get("/analytics/traces", headers=MAYA).status_code == 403


# ---------------------------------------------------------------- spec endpoints
def test_top_funnel_geo(client, kafka):
    top = client.get("/analytics/properties/top?limit=3", headers=ADMIN).json()["items"]
    assert len(top) == 3 and top[0]["bookings"] >= top[1]["bookings"]
    geo = {g["city"]: g for g in client.get("/analytics/geo", headers=ADMIN).json()["items"]}
    assert set(geo) == {"San Jose", "Sunnyvale", "Mountain View"} and sum(g["listings"] for g in geo.values()) == 30
    mine = client.get("/analytics/funnel?host_id=h_001", headers=MAYA)
    assert mine.status_code == 200 and [s["step"] for s in mine.json()["funnel"]] == ["views", "saves", "requests", "approved"]
    assert client.get("/analytics/funnel?host_id=h_002", headers=MAYA).status_code == 403
    assert client.get("/analytics/funnel", headers=ADMIN).json()["host_id"] is None
    assert client.get("/analytics/funnel?host_id=h_999", headers=ADMIN).status_code == 404
