"""Benchmark pool (spec 7.3.1): 240 available properties in 5 cities, generated with a fixed random seed.

    python tests/evaluation/make_pool.py            # writes tests/evaluation/pool.json and loads it into MySQL xenia_eval

The pool goes into its OWN MySQL database, `xenia_eval`, so the demo data in `xenia` is never touched.
The AI service reads it only when it is started with docker-compose.eval.yml (MYSQL_DATABASE=xenia_eval).
Every property is active and has no availability blocks, so every one is available on any date.

MySQL settings (the Docker stack started with docker-compose.ports.yml): MYSQL_HOST (localhost),
MYSQL_PORT (3307), MYSQL_ROOT_PASSWORD (rootpass). Rerunning gives exactly the same pool.
"""
from __future__ import annotations

import json
import os
import random
from pathlib import Path

import pymysql

SEED = 260
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATABASE = "xenia_eval"

# City: (state, price level: 1.0 = average)
CITIES = {"San Jose": 1.0, "Sunnyvale": 1.1, "Santa Clara": 1.05, "Mountain View": 1.2, "Campbell": 0.95}
PER_CITY = 48
HOSTS = 60

# type: (share, capacity range, base price per night)
TYPES = {
    "private_room": (0.15, (1, 2), 70),
    "guest_suite": (0.12, (1, 3), 95),
    "apartment": (0.25, (1, 4), 130),
    "condo": (0.18, (2, 6), 160),
    "townhouse": (0.12, (3, 8), 210),
    "house": (0.18, (4, 10), 260),
}
# amenity: how often a listing has it
AMENITY_SHARE = {
    "wifi": 0.95, "heating": 0.9, "kitchen": 0.8, "air_conditioning": 0.65, "parking": 0.7, "washer": 0.7,
    "dryer": 0.6, "workspace": 0.6, "ev_charger": 0.15, "pool": 0.2, "hot_tub": 0.1,
}
WORDS = ["Sunny", "Quiet", "Modern", "Garden", "Cozy", "Bright", "Classic", "Leafy", "Central", "Spacious", "Compact", "Hillside"]
NOUNS = {"private_room": "Private Room", "guest_suite": "Guest Suite", "apartment": "Apartment", "condo": "Condo", "townhouse": "Townhome", "house": "House"}
FIRST = ["Ana", "Ben", "Chloe", "Dev", "Elena", "Farid", "Grace", "Hiro", "Isla", "Jon", "Kira", "Luis", "Mei", "Noah", "Omar", "Priya"]
LAST = ["Alvarez", "Brooks", "Chen", "Diaz", "Evans", "Fischer", "Gupta", "Hughes", "Ito", "Jensen", "Kim", "Lopez", "Mehta", "Nguyen", "Okafor", "Patel"]


def make_hosts(rng: random.Random) -> list[dict]:
    hosts = []
    for i in range(1, HOSTS + 1):
        verification = rng.choices(["verified", "pending", "unverified"], [0.8, 0.12, 0.08])[0]
        hosts.append({
            "host_id": f"h_e{i:03d}",
            "name": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            "verification_status": verification,
            "response_rate": rng.choice([62, 70, 75, 85, 90, 95, 98, 100]),
            "response_time": rng.choice([10, 30, 60, 120, 240]),
            "access_level": "superhost" if rng.random() < 0.2 else "standard",
        })
    return hosts


def make_properties(rng: random.Random, hosts: list[dict]) -> list[dict]:
    props = []
    n = 0
    type_names = list(TYPES)
    shares = [TYPES[t][0] for t in type_names]
    for city, level in CITIES.items():
        for _ in range(PER_CITY):
            n += 1
            ptype = rng.choices(type_names, shares)[0]
            _share, (cap_lo, cap_hi), base = TYPES[ptype]
            capacity = rng.randint(cap_lo, cap_hi)
            bedrooms = max(1, capacity // 2) if ptype not in ("private_room", "guest_suite") else 1
            amenities = [a for a, share in AMENITY_SHARE.items() if rng.random() < share]
            price = round(base * level * rng.uniform(0.75, 1.3) + 12 * max(0, capacity - 2))
            rating = round(rng.uniform(3.6, 5.0), 2)
            props.append({
                "property_id": f"pe_{n:03d}",
                "host_id": rng.choice(hosts)["host_id"],
                "title": f"{rng.choice(WORDS)} {city} {NOUNS[ptype]}",
                "property_type": ptype,
                "city": city,
                "state": "CA",
                "capacity": capacity,
                "bedrooms": bedrooms,
                "bathrooms": 1.0 if capacity <= 3 else 2.0,
                "amenities": amenities,
                "nightly_price": price,
                "cleaning_fee": round(price * 0.25),
                "status": "active",
                "rating": rating,
                "review_count": rng.randint(0, 220),
            })
    return props


def schema_statements() -> list[str]:
    """infra/mysql/01_schema.sql split into statements (it has no procedures or triggers)."""
    text = "\n".join(line for line in (ROOT / "infra/mysql/01_schema.sql").read_text().splitlines() if not line.strip().startswith("--"))
    return [s.strip() for s in text.split(";") if s.strip()]


def load_mysql(hosts: list[dict], props: list[dict]) -> None:
    conn = pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "localhost"), port=int(os.environ.get("MYSQL_PORT", "3307")),
        user="root", password=os.environ.get("MYSQL_ROOT_PASSWORD", "rootpass"), autocommit=True,
    )
    with conn.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {DATABASE}")
        cur.execute(f"CREATE DATABASE {DATABASE} CHARACTER SET utf8mb4")
        cur.execute(f"USE {DATABASE}")
        for statement in schema_statements():
            cur.execute(statement)
        for h in hosts:
            cur.execute(
                "INSERT INTO hosts (host_id, name, email, verification_status, response_rate, response_time, host_since, access_level) "
                "VALUES (%s, %s, %s, %s, %s, %s, '2022-01-01', %s)",
                (h["host_id"], h["name"], f"{h['host_id']}@eval.example.com", h["verification_status"], h["response_rate"], h["response_time"], h["access_level"]),
            )
        for p in props:
            cur.execute(
                "INSERT INTO properties (property_id, host_id, title, description, property_type, address, city, state, zip_code, capacity, bedrooms, "
                "bathrooms, amenities, nightly_price, cleaning_fee, status, rating, review_count, created_datetime) "
                "VALUES (%s, %s, %s, '', %s, '', %s, %s, '', %s, %s, %s, %s, %s, %s, %s, %s, %s, '2026-01-01 00:00:00')",
                (p["property_id"], p["host_id"], p["title"], p["property_type"], p["city"], p["state"], p["capacity"], p["bedrooms"], p["bathrooms"],
                 json.dumps(p["amenities"]), p["nightly_price"], p["cleaning_fee"], p["status"], p["rating"], p["review_count"]),
            )
        # The AI service's SELECT-only user may read the same tables here as in xenia (infra/mysql/02_users.sql).
        for table in ("properties", "hosts", "availability_blocks", "availability_nights", "reservations"):
            cur.execute(f"GRANT SELECT ON {DATABASE}.{table} TO 'ai_reader'@'%'")
    conn.close()


def main() -> None:
    rng = random.Random(SEED)
    hosts = make_hosts(rng)
    props = make_properties(rng, hosts)
    (HERE / "pool.json").write_text(json.dumps({"seed": SEED, "hosts": hosts, "properties": props}, indent=1) + "\n")
    load_mysql(hosts, props)
    print(f"{len(props)} properties ({PER_CITY} in each of {len(CITIES)} cities) and {len(hosts)} hosts -> pool.json and MySQL {DATABASE}")


if __name__ == "__main__":
    main()
