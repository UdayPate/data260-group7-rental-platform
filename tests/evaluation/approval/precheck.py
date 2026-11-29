"""Offline check of the 30 study requests against the demo listings (infra/mysql/03_seed.sql): no Docker needed.

    python tests/evaluation/approval/precheck.py

For each request: how many demo listings it can consider, how many meet every requirement, and the debate's pick as
the agents' own code computes it (cases/debate_offline.py). Demo reservations and host blocks are ignored here, so a
live pick can differ if those dates are taken.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "cases")]
import debate_offline as D  # noqa: E402

from ai_service import scoring  # noqa: E402
from ai_service.listings import Snapshot  # noqa: E402

SEED = (HERE.parents[2] / "infra" / "mysql" / "03_seed.sql").read_text()


def rows(table: str) -> list[dict]:
    i = SEED.index(f"INSERT INTO {table} (")
    cols = [c.strip() for c in SEED[SEED.index("(", i) + 1:SEED.index(")", i)].split(",")]
    body = SEED[SEED.index("VALUES", i) + 6:SEED.index(";\n", i)]
    body = re.sub(r"\bNULL\b", "None", re.sub(r"DATE_(SUB|ADD)\((?:[^()]|\([^()]*\))*\)", "None", body))
    return [dict(zip(cols, v)) for v in ast.literal_eval("[" + body.strip() + "]")]


def main() -> None:
    props = rows("properties")
    for p in props:
        p["amenities"] = json.loads(p["amenities"])
    snap = Snapshot(properties=props, hosts={h["host_id"]: h for h in rows("hosts")}, blocks=[])
    by_id = {p["property_id"]: p for p in props}
    for r in json.loads((HERE / "requests_30.json").read_text()):
        d = D.debate(r["text"], snap=snap)
        req, pool = d["requirements"], scoring.candidate_pool(snap, d["requirements"])
        suitable = [p for p in pool if not scoring.fit_of(snap, p, req)["failed"]]
        rec = by_id[d["recommended"]]
        print(f"{r['request_id']}  considers {len(pool):2}  fully suitable {len(suitable)}  pick {rec['property_id']} "
              f"{rec['title'][:30]:30} ${rec['nightly_price']}  consensus {d['consensus']}  misses {scoring.fit_of(snap, rec, req)['failed'] or '-'}")


if __name__ == "__main__":
    main()
