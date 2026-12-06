"""Warm-up activity for the demo: the same requests the browser makes, through the app's single entry point.

Run by scripts/reset-demo.sh, INSIDE the user-service container (it has Python and `websockets`), so the
machine running the script needs only Docker:
    docker compose exec -T user-service python - < scripts/warmup.py
It calls http://frontend/api/<service>/... (the frontend's nginx, port 80, exactly like a browser at
http://<server>/), as the demo accounts. After it, every dashboard has data:
    - Alex and Sam search 4 times (search.performed, with the measured latency, as the search page sends it)
    - they open 5 listings (property.viewed, as the property page sends it)
    - Alex saves one listing
    - Sam keeps a live calendar open on a listing while Alex books free nights there (2 nights, about 10 weeks
      out); Sam's socket receives the change and reports its latency (availability.notified, like the page)
    - Alex asks the AI concierge twice and approves the first recommendation
Every value comes from a real response; nothing is written to a database directly.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, date, datetime, timedelta

import websockets

BASE = os.environ.get("WARMUP_BASE", "http://frontend")  # the frontend's nginx inside the Docker network
WS_BASE = BASE.replace("http", "ws", 1)
PASSWORD = "demo1234"


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def call(method: str, path: str, body=None, token: str | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def login(email: str) -> dict:
    status, body = call("POST", "/api/user/auth/login", {"email": email, "password": PASSWORD})
    if status != 200:
        raise SystemExit(f"Login failed for {email}: {status} {body}")
    return {"token": body["token"], "id": body["user"]["id"], "name": body["user"]["name"]}


def track(user: dict, event_type: str, entity_type: str, entity_id: str, payload: dict, trace_id: str | None = None) -> None:
    """The envelope the frontend's trackEvent sends to POST /events/ingest."""
    envelope = {
        "event_type": event_type, "trace_id": trace_id or str(uuid.uuid4()), "timestamp": now_iso(), "actor_id": user["id"],
        "entity": {"entity_type": entity_type, "entity_id": entity_id}, "payload": payload, "idempotency_key": str(uuid.uuid4()),
    }
    status, body = call("POST", "/api/analytics/events/ingest", envelope, user["token"])
    if status not in (200, 202):
        print(f"    (analytics did not accept {event_type}: {status} {body})")


def search(user: dict, location: str, guests: int, max_price: int) -> list[dict]:
    began = time.perf_counter()
    status, body = call("POST", "/api/property/properties/search",
                        {"location": location, "guest_count": guests, "max_price": max_price, "page": 1, "page_size": 12, "guest_id": user["id"]},
                        user["token"])
    latency = round((time.perf_counter() - began) * 1000)
    if status != 200:
        raise SystemExit(f"Search failed: {status} {body}")
    params = f"location={location.replace(' ', '+')}&guests={guests}&max_price={max_price}"
    track(user, "search.performed", "search", params, {"results": body["total"], "latency_ms": latency})
    print(f"  search   {user['name']}: {location}, {guests} guests, under ${max_price} -> {body['total']} stays ({latency} ms)")
    return body["items"]


def view(user: dict, property_id: str) -> dict:
    status, body = call("POST", "/api/property/properties/get", {"property_id": property_id, "guest_id": user["id"]}, user["token"])
    if status != 200:
        raise SystemExit(f"Opening {property_id} failed: {status} {body}")
    track(user, "property.viewed", "property", property_id, {})
    print(f"  view     {user['name']}: {property_id} {body['title']}")
    return body


def free_window(property_id: str, token: str) -> tuple[str, str]:
    """Two nights about 10 weeks out with no block on them (tries later weeks if those are taken)."""
    for weeks in range(10, 30):
        check_in = date.today() + timedelta(weeks=weeks)
        check_out = check_in + timedelta(days=2)
        status, body = call("POST", "/api/property/properties/availability",
                            {"property_id": property_id, "start_date": str(check_in), "end_date": str(check_out)}, token)
        blocks = body.get("blocks", body.get("items", [])) if status == 200 else None
        if blocks is not None and not any(b.get("status") != "available" for b in blocks):
            return str(check_in), str(check_out)
    raise SystemExit(f"No free nights found for {property_id}")


async def book_while_watched(guest: dict, viewer: dict, property_id: str) -> None:
    check_in, check_out = free_window(property_id, guest["token"])
    url = f"{WS_BASE}/api/property/properties/{property_id}/availability/stream?token={viewer['token']}"
    async with websockets.connect(url) as socket:
        await asyncio.sleep(1)  # the viewer is on the page
        request = {
            "property_id": property_id, "guest_id": guest["id"], "check_in": check_in, "check_out": check_out,
            "guest_count": 1, "guest_message": "Looking forward to the stay!", "idempotency_key": str(uuid.uuid4()),
        }
        for _attempt in range(3):  # right after a restart Kafka can be warming up: the API answers 503, try again
            status, created = call("POST", "/api/booking/bookings/request", request, guest["token"])
            if status != 503:
                break
            await asyncio.sleep(5)
        if status != 202:
            raise SystemExit(f"Booking request failed: {status} {created}")
        print(f"  booking  {guest['name']}: {property_id} {check_in} to {check_out} -> {created['status']} ({created['reservation_id']})")
        try:
            while True:
                event = json.loads(await asyncio.wait_for(socket.recv(), timeout=20))
                if event.get("event_type") == "availability.blocked":
                    break
        except TimeoutError:
            print("  live     no availability update arrived within 20 s (the booking may have failed)")
            event = None
        received = datetime.now(UTC)
    if event:
        latency = max(0, round((received - datetime.fromisoformat(event["timestamp"])).total_seconds() * 1000))
        track(viewer, "availability.notified", "property", property_id, {
            "event_type": event["event_type"], "availability_id": event["payload"]["block"]["availability_id"],
            "latency_ms": latency, "delivery_ms": latency, "render_ms": 0,
        }, event["trace_id"])
        print(f"  live     {viewer['name']}'s open page got the change in {latency} ms")
    for _ in range(60):
        status, reservation = call("POST", "/api/booking/bookings/get", {"reservation_id": created["reservation_id"]}, guest["token"])
        if status == 200 and reservation["status"] != "processing":
            print(f"  booking  {created['reservation_id']} is now {reservation['status']}")
            return
        await asyncio.sleep(0.5)
    print(f"  booking  {created['reservation_id']} is still processing")


def debate(guest: dict, text: str, approve: bool) -> None:
    for _attempt in range(3):  # 503 = Kafka still warming up: try again
        status, created = call("POST", "/api/ai/ai/requests", {"guest_id": guest["id"], "request_text": text}, guest["token"])
        if status != 503:
            break
        time.sleep(5)
    if status != 202:
        raise SystemExit(f"AI request failed: {status} {created}")
    for _ in range(240):
        status, result = call("GET", f"/api/ai/ai/results/{created['task_id']}", token=guest["token"])
        if status == 200:
            break
        time.sleep(0.5)
    else:
        raise SystemExit(f"{created['task_id']}: no verdict after 2 minutes")
    pick = (result.get("recommended") or {}).get("title", "nothing matched")
    print(f"  debate   {guest['name']}: \"{text}\" -> {created['task_id']} recommends {pick}")
    if approve and result.get("recommended"):
        status, _ = call("POST", f"/api/ai/ai/tasks/{created['task_id']}/approve", {"guest_id": guest["id"]}, guest["token"])
        print(f"  approve  {created['task_id']}: {'approved' if status == 200 else f'failed ({status})'}")


def main() -> None:
    alex, sam = login("alex.chen@example.com"), login("sam.rivera@example.com")
    print(f"Logged in through {BASE}/api/user as {alex['name']} and {sam['name']}")
    results = search(alex, "San Jose", 2, 250)
    search(alex, "Sunnyvale", 2, 300)
    search(sam, "San Jose", 1, 150)
    search(sam, "Mountain View", 3, 400)
    ids = [p["property_id"] for p in results][:4] or ["p_001", "p_002", "p_003", "p_004"]
    for pid in ids[:3]:
        view(alex, pid)
    for pid in ids[1:3]:
        view(sam, pid)
    status, _ = call("POST", "/api/property/properties/save", {"guest_id": alex["id"], "property_id": ids[0], "saved": True}, alex["token"])
    print(f"  save     {alex['name']}: {ids[0]} -> {'saved' if status == 200 else f'failed ({status})'}")
    asyncio.run(book_while_watched(alex, sam, ids[1]))
    debate(alex, "2 nights in San Jose for 2, under $250, parking, kitchen, rating 4.5", approve=True)
    debate(alex, "3 nights in Sunnyvale for 1, under $200, wifi, workspace", approve=False)
    print("Warm-up done: every dashboard has data.")


if __name__ == "__main__":
    main()
