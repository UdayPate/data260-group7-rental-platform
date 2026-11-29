"""Run the AI service's own scoring code over the evaluation pool WITHOUT the Docker stack.

Used by fairness/run_fairness.py and caching_routing.py (Rohini and Shashank). It imports the real
ai_service.scoring / ai_service.llm code and builds the listing Snapshot from tests/evaluation/pool.json
instead of MySQL, so no database, Kafka or model key is needed. The only stubs are the database and
Mongo helpers that these offline runs never call.

    python tests/evaluation/offline.py      # self-check: reproduces the benchmark's matcher-only row
"""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "tests" / "evaluation"
sys.path[:0] = [str(ROOT / "shared"), str(ROOT / "services" / "ai-service")]

# Stub the two modules that open real connections (pymysql / pymongo are not needed offline).
_db = types.ModuleType("xenia_shared.db")
_db.fetch_all = _db.get_db = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline: no MySQL"))
_db.json_column = lambda v: v if isinstance(v, list) else json.loads(v or "[]")
_db.jsonable = lambda v: v
sys.modules.setdefault("xenia_shared.db", _db)


class _FakeCollection:
    """In-memory stand-in for a Mongo collection (enough for llm.cache_lookup / cache_store / log_call)."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def insert_one(self, doc: dict) -> None:
        self.rows.append(dict(doc))

    def find(self, query: dict | None = None):
        query = query or {}
        return [r for r in self.rows if all(r.get(k) == v for k, v in query.items())]

    def create_index(self, *a, **k) -> None:
        pass


class _FakeDb:
    def __init__(self) -> None:
        self._c: dict[str, _FakeCollection] = {}

    def __getattr__(self, name: str) -> _FakeCollection:
        return self._c.setdefault(name, _FakeCollection())

    def reset(self) -> None:
        self._c.clear()


FAKE_MONGO = _FakeDb()
_store = types.ModuleType("ai_service.store")
_store.db = lambda: FAKE_MONGO
sys.modules.setdefault("ai_service.store", _store)

# agent_base imports protocol (Kafka publishing) at the top; the offline replay never publishes.
_protocol = types.ModuleType("ai_service.protocol")
_protocol.__getattr__ = lambda name: (lambda *a, **k: None)
sys.modules.setdefault("ai_service.protocol", _protocol)

from ai_service import scoring  # noqa: E402  (after the stubs)
from ai_service.listings import Snapshot  # noqa: E402

V1 = {"amenity_fit": 0.6, "price": 0.35, "rating": 0.1, "risk_penalty": 0, "review_count": 0.1}  # versions.py V1_WEIGHTS
V2 = {**V1, "review_count": 0}                                                                    # versions.py matcher-v2


def load_pool(path: Path = EVAL / "pool.json") -> Snapshot:
    pool = json.loads(path.read_text())
    return Snapshot(properties=pool["properties"], hosts={h["host_id"]: h for h in pool["hosts"]}, blocks=[])


def requests() -> list[dict]:
    return json.loads((EVAL / "requests.json").read_text())


def labels() -> dict[str, list[str]]:
    raw = json.loads((EVAL / "labels_adjudicated.json").read_text())["labels"]
    return {rid: [x["property_id"] for x in picks] for rid, picks in raw.items()}


def parse(snap: Snapshot, text: str) -> dict:
    return scoring.parse_request(text, snap.cities())


def matcher_ids(snap: Snapshot, req: dict, w: dict, n: int = 10) -> list[str]:
    pool = scoring.candidate_pool(snap, req)
    return [s["p"]["property_id"] for s in scoring.rank_matcher(snap, pool, req, w)[:n]]


def agent_ids(snap: Snapshot, req: dict, agent: str, n: int = 10) -> list[str]:
    pool = scoring.candidate_pool(snap, req)
    fn = scoring.risk_score if agent == "risk" else scoring.fairness_score
    return [s["p"]["property_id"] for s in scoring.rank_by([fn(snap, p, req) for p in pool])[:n]]


if __name__ == "__main__":
    snap, lab = load_pool(), labels()
    p_sum = r_sum = rank_sum = 0.0
    reqs = requests()
    for r in reqs:
        system, rel = matcher_ids(snap, parse(snap, r["text"]), V1), lab[r["request_id"]]
        hit = len(set(system) & set(rel))
        p_sum += hit / len(system)
        r_sum += hit / len(rel)
        rank_sum += system.index(rel[0]) + 1 if rel[0] in system else 11
    n = len(reqs)
    print(f"matcher-only offline: precision@10 {p_sum/n:.3f}  recall@10 {r_sum/n:.3f}  mean rank {rank_sum/n:.2f}  (benchmark: 0.744 / 0.847 / 3.56)")
