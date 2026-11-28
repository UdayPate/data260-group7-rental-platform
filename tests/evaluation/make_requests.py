"""The 50 benchmark requests (spec 7.3.1), checked against the AI service's rule-based parser.

    python tests/evaluation/make_requests.py        # writes tests/evaluation/requests.json

Each request is written ONLY with phrasing the rule-based parser reads (see docs/reports/benchmark.md,
"What the parser understands"). This script runs the real parser (ai_service.scoring.parse_request) on
every text and stops if it reads anything other than what the request means, so the benchmark measures
ranking, not parsing. It also prints how many pool listings meet every stated requirement.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from ai_service.scoring import parse_request

HERE = Path(__file__).resolve().parent
POOL = json.loads((HERE / "pool.json").read_text())["properties"]
CITIES = sorted({p["city"] for p in POOL})

# (purpose, text, what the parser must read: guests, budget, rating, amenities, types, dates or None)
R = []


def add(purpose, text, guests=None, budget=None, rating=None, amenities=(), types=(), dates=None):
    R.append((purpose, text, {"guest_count": guests, "max_nightly_price": budget, "min_rating": rating,
                              "amenities": sorted(amenities), "property_types": sorted(types), "dates": dates}))


# ---- business trips: one traveller, wifi and a desk, often parking, short stays
add("business", "3 nights in Sunnyvale for 1, under $240, wifi, workspace", 1, 240, None, ["wifi", "workspace"])
add("business", "2 nights in Mountain View for 1, under $280, wifi, workspace", 1, 280, None, ["wifi", "workspace"])
add("business", "Business trip: 2027-01-12 to 2027-01-15 in Santa Clara for 1, under $230, wifi, desk", 1, 230, None, ["wifi", "workspace"], dates=["2027-01-12", "2027-01-15"])
add("business", "4 nights in San Jose for 1, under $250, wifi, workspace, rating at least 4.3", 1, 250, 4.3, ["wifi", "workspace"])
add("business", "2 nights in Campbell for 1, under $220, wifi, parking", 1, 220, None, ["wifi", "parking"])
add("business", "3 nights in Sunnyvale for 2, under $300, wifi, workspace, parking", 2, 300, None, ["wifi", "workspace", "parking"])
add("business", "Work trip: 2027-02-02 to 2027-02-05 in San Jose for 1, under $200, wifi, desk", 1, 200, None, ["wifi", "workspace"], dates=["2027-02-02", "2027-02-05"])
add("business", "1 night in Mountain View for 1, under $260, wifi, air conditioning", 1, 260, None, ["wifi", "air_conditioning"])
add("business", "2 nights in Santa Clara for 1, under $250, wifi, workspace, rating at least 4.2", 1, 250, 4.2, ["wifi", "workspace"])
add("business", "3 nights in Campbell for 2, under $260, wifi, workspace", 2, 260, None, ["wifi", "workspace"])
add("business", "2 nights in Sunnyvale for 1, under $250, wifi, parking, rating at least 4.0", 1, 250, 4.0, ["wifi", "parking"])
add("business", "5 nights in San Jose for 1, under $220, wifi, workspace, washer", 1, 220, None, ["wifi", "workspace", "washer"])
add("business", "2 nights in Mountain View for 2, under $320, wifi, workspace, parking", 2, 320, None, ["wifi", "workspace", "parking"])

# ---- family holidays: 4-6 guests, kitchen, often a washer, parking or a pool
add("family", "4 nights in San Jose for 4, under $400, kitchen, parking", 4, 400, None, ["kitchen", "parking"])
add("family", "3 nights in Sunnyvale for 4, under $420, kitchen, washer", 4, 420, None, ["kitchen", "washer"])
add("family", "Family holiday: 2027-03-20 to 2027-03-25 in Campbell for 5, under $420, kitchen", 5, 420, None, ["kitchen"], dates=["2027-03-20", "2027-03-25"])
add("family", "5 nights in Santa Clara for 4, under $400, kitchen, pool", 4, 400, None, ["kitchen", "pool"])
add("family", "3 nights in Mountain View for 4, under $450, kitchen, washer, rating at least 4.2", 4, 450, 4.2, ["kitchen", "washer"])
add("family", "4 nights in San Jose for 5, under $420, kitchen, washer, parking", 5, 420, None, ["kitchen", "washer", "parking"])
add("family", "2 nights in Campbell for 4, under $380, kitchen, parking", 4, 380, None, ["kitchen", "parking"])
add("family", "6 nights in Sunnyvale for 4, under $400, kitchen, air conditioning", 4, 400, None, ["kitchen", "air_conditioning"])
add("family", "3 nights in Santa Clara for 5, under $450, kitchen, washer", 5, 450, None, ["kitchen", "washer"])
add("family", "Family holiday: 2027-07-01 to 2027-07-06 in San Jose for 4, under $450, house, kitchen", 4, 450, None, ["kitchen"], ["house"], dates=["2027-07-01", "2027-07-06"])
add("family", "4 nights in Mountain View for 6, under $500, kitchen, parking", 6, 500, None, ["kitchen", "parking"])
add("family", "3 nights in Campbell for 4, under $400, kitchen, washer, heating", 4, 400, None, ["kitchen", "washer", "heating"])
add("family", "5 nights in Santa Clara for 4, under $420, kitchen, parking, rating at least 4.0", 4, 420, 4.0, ["kitchen", "parking"])

# ---- budget students: 1-2 guests, low budget, wifi
add("student", "3 nights in San Jose for 1, under $130, wifi", 1, 130, None, ["wifi"])
add("student", "2 nights in Santa Clara for 2, under $150, wifi, kitchen", 2, 150, None, ["wifi", "kitchen"])
add("student", "4 nights in Campbell for 1, under $120, wifi", 1, 120, None, ["wifi"])
add("student", "2 nights in Sunnyvale for 1, under $150, wifi, workspace", 1, 150, None, ["wifi", "workspace"])
add("student", "3 nights in Campbell for 2, under $150, wifi, kitchen", 2, 150, None, ["wifi", "kitchen"])
add("student", "5 nights in San Jose for 1, under $150, wifi, kitchen", 1, 150, None, ["wifi", "kitchen"])
add("student", "2 nights in Mountain View for 1, under $170, wifi, rating at least 4.0", 1, 170, 4.0, ["wifi"])
add("student", "Student trip: 2027-04-10 to 2027-04-13 in Sunnyvale for 2, under $160, wifi", 2, 160, None, ["wifi"], dates=["2027-04-10", "2027-04-13"])
add("student", "3 nights in Santa Clara for 1, under $140, wifi", 1, 140, None, ["wifi"])
add("student", "2 nights in San Jose for 2, under $140, wifi, parking", 2, 140, None, ["wifi", "parking"])
add("student", "4 nights in Mountain View for 1, under $180, wifi, kitchen", 1, 180, None, ["wifi", "kitchen"])
add("student", "3 nights in Campbell for 1, under $130, wifi, washer", 1, 130, None, ["wifi", "washer"])

# ---- long stays: 3-4 weeks with explicit dates, kitchen and washer
add("long_stay", "Long stay from 2027-01-04 to 2027-01-31 in San Jose for 1, under $200, kitchen, washer", 1, 200, None, ["kitchen", "washer"], dates=["2027-01-04", "2027-01-31"])
add("long_stay", "Long stay from 2027-02-01 to 2027-02-28 in Sunnyvale for 2, under $260, kitchen, washer", 2, 260, None, ["kitchen", "washer"], dates=["2027-02-01", "2027-02-28"])
add("long_stay", "Long stay from 2027-03-01 to 2027-03-21 in Santa Clara for 1, under $230, kitchen, washer", 1, 230, None, ["kitchen", "washer"], dates=["2027-03-01", "2027-03-21"])
add("long_stay", "Long stay from 2027-04-05 to 2027-05-02 in Mountain View for 2, under $300, kitchen, washer", 2, 300, None, ["kitchen", "washer"], dates=["2027-04-05", "2027-05-02"])
add("long_stay", "Long stay from 2027-05-10 to 2027-06-01 in Campbell for 3, under $280, kitchen, washer", 3, 280, None, ["kitchen", "washer"], dates=["2027-05-10", "2027-06-01"])
add("long_stay", "Long stay from 2027-06-07 to 2027-06-28 in San Jose for 1, under $220, kitchen, wifi, workspace", 1, 220, None, ["kitchen", "wifi", "workspace"], dates=["2027-06-07", "2027-06-28"])
add("long_stay", "Long stay from 2027-08-02 to 2027-08-30 in Sunnyvale for 2, under $300, kitchen, washer, air conditioning", 2, 300, None, ["kitchen", "washer", "air_conditioning"], dates=["2027-08-02", "2027-08-30"])
add("long_stay", "Long stay from 2027-09-06 to 2027-09-27 in Mountain View for 1, under $280, kitchen, washer, rating at least 4.2", 1, 280, 4.2, ["kitchen", "washer"], dates=["2027-09-06", "2027-09-27"])
add("long_stay", "Long stay from 2027-10-04 to 2027-10-25 in Santa Clara for 4, under $380, kitchen, washer", 4, 380, None, ["kitchen", "washer"], dates=["2027-10-04", "2027-10-25"])
add("long_stay", "Long stay from 2027-11-01 to 2027-11-29 in Campbell for 1, under $220, kitchen, washer, parking", 1, 220, None, ["kitchen", "washer", "parking"], dates=["2027-11-01", "2027-11-29"])
add("long_stay", "Long stay from 2027-01-11 to 2027-02-01 in San Jose for 3, under $300, kitchen, washer, parking", 3, 300, None, ["kitchen", "washer", "parking"], dates=["2027-01-11", "2027-02-01"])
add("long_stay", "Long stay from 2027-02-15 to 2027-03-08 in Sunnyvale for 1, under $240, kitchen, wifi, heating", 1, 240, None, ["kitchen", "wifi", "heating"], dates=["2027-02-15", "2027-03-08"])


def suitable(p, want, city):
    return (p["city"] == city and p["capacity"] >= (want["guest_count"] or 1)
            and (want["max_nightly_price"] is None or p["nightly_price"] <= want["max_nightly_price"])
            and (want["min_rating"] is None or p["rating"] >= want["min_rating"])
            and (not want["property_types"] or p["property_type"] in want["property_types"])
            and all(a in p["amenities"] for a in want["amenities"]))


def main() -> None:
    out, problems = [], []
    for i, (purpose, text, want) in enumerate(R, start=1):
        rid = f"q{i:02d}"
        got = parse_request(text, CITIES)
        city = next(c for c in CITIES if c in text)
        read = {"guest_count": got["guest_count"], "max_nightly_price": got["max_nightly_price"], "min_rating": got["min_rating"],
                "amenities": sorted(got["amenities"]), "property_types": sorted(got["property_types"]),
                "dates": None if got["dates_assumed"] else [got["check_in"], got["check_out"]]}
        if got["location"] != city or read != want:
            problems.append(f"{rid}: parser read {got['location']} {read}, expected {city} {want}")
        n = sum(suitable(p, want, city) for p in POOL)
        print(f"{rid} {purpose:9} {n:2} fully suitable  {text}")
        out.append({"request_id": rid, "purpose": purpose, "text": text})
    if problems:
        sys.exit("The parser does not read these as intended:\n" + "\n".join(problems))
    (HERE / "requests.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    counts = {p: sum(1 for r in out if r["purpose"] == p) for p in dict.fromkeys(r["purpose"] for r in out)}
    print(f"{len(out)} requests {counts} -> requests.json (every one read correctly by the parser)")


if __name__ == "__main__":
    main()
