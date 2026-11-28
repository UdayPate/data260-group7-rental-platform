"""Adjudicate the two labeling passes and write the agreement report (spec 7.3.1).

    python tests/evaluation/adjudicate.py       # labels_a.json + labels_b.json -> labels_adjudicated.json, agreement.md

Rule (automatic, no judgment): per request,
  1. the listings BOTH labelers picked come first, by their average rank;
  2. then the listings only one labeler picked, by average rank (a missing pick counts as rank 11);
  3. ties: the lower property id. The list keeps the longer labeler's length (at most 10).
Disagreement per request = 1 - |A ∩ B| / |A ∪ B| (0 = same set); ties broken by a different #1, then the
total rank difference of the shared picks. The 10 highest are listed in agreement.md.
Agreement ceiling = each labeler's list scored against the adjudicated list with the benchmark's metrics.
"""
from __future__ import annotations

import json
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
REQUESTS = json.loads((HERE / "requests.json").read_text())


def picks(labeler: str) -> dict[str, list[str]]:
    data = json.loads((HERE / f"labels_{labeler}.json").read_text())["labels"]
    return {rid: [x["property_id"] for x in data[rid]] for rid in data}


def rank(lst: list[str], pid: str) -> int:
    return lst.index(pid) + 1 if pid in lst else 11


def adjudicate(a: list[str], b: list[str]) -> list[str]:
    both = sorted(set(a) & set(b), key=lambda p: ((rank(a, p) + rank(b, p)) / 2, p))
    one = sorted(set(a) ^ set(b), key=lambda p: ((rank(a, p) + rank(b, p)) / 2, p))
    return (both + one)[: min(10, max(len(a), len(b)))]


def score(system: list[str], relevant: list[str]) -> tuple[float, float, int]:
    """The benchmark's metrics (run_benchmark.score): precision@10, recall@10, rank of the top labeled choice."""
    hits = len(set(system[:10]) & set(relevant))
    return hits / len(system[:10]), hits / len(relevant), rank(system[:10], relevant[0])


def main() -> None:
    a, b = picks("a"), picks("b")
    texts = {r["request_id"]: r for r in REQUESTS}
    adjudicated, disputes = {}, []
    reasons = {x: json.loads((HERE / f"labels_{x}.json").read_text())["labels"] for x in ("a", "b")}
    for r in REQUESTS:
        rid = r["request_id"]
        final = adjudicate(a[rid], b[rid])
        why = {x["property_id"]: x["reason"] for x in reasons["b"][rid]} | {x["property_id"]: x["reason"] for x in reasons["a"][rid]}
        adjudicated[rid] = [{"property_id": p, "rank_a": rank(a[rid], p), "rank_b": rank(b[rid], p), "reason": why[p]} for p in final]
        shared = set(a[rid]) & set(b[rid])
        union = set(a[rid]) | set(b[rid])
        disputes.append({
            "request_id": rid, "disagreement": round(1 - len(shared) / len(union), 2), "shared": len(shared), "a": len(a[rid]), "b": len(b[rid]),
            "same_top": a[rid][:1] == b[rid][:1], "rank_gap": sum(abs(rank(a[rid], p) - rank(b[rid], p)) for p in shared),
        })
    (HERE / "labels_adjudicated.json").write_text(json.dumps({"rule": "both labelers' picks first, by average rank; then single picks (missing = rank 11)", "labels": adjudicated}, indent=1, ensure_ascii=False) + "\n")

    final = {rid: [x["property_id"] for x in v] for rid, v in adjudicated.items()}
    ceiling = {}
    for name, lab in (("a", a), ("b", b)):
        s = [score(lab[rid], final[rid]) for rid in final]
        ceiling[name] = (mean(x[0] for x in s), mean(x[1] for x in s), mean(x[2] for x in s))
    avg = tuple(mean(ceiling[x][i] for x in ceiling) for i in range(3))
    top = sorted(disputes, key=lambda d: (-d["disagreement"], d["same_top"], -d["rank_gap"], d["request_id"]))[:10]
    same_top = sum(d["same_top"] for d in disputes)

    lines = [
        "# Labeler agreement (spec 7.3.1)", "",
        "**Labeling was automated with the TA's approval.** Two independent labeling passes (labelers `a` and `b`) were made by",
        "two separate AI subagents. Each saw only `pool.json`, `requests.json` and [the labeling guide](../../docs/reports/labeling-guide.md),",
        "never the system's output, the Matcher's formula or the other pass, and picked up to 10 suitable listings per request,",
        "best first, with a one-line reason each (`labels_a.json`, `labels_b.json`). The labels were made before any benchmark run.", "",
        "## Adjudication", "",
        "Automatic (`adjudicate.py`): listings both labelers picked come first, ordered by average rank; then listings only one",
        "picked, by average rank (a missing pick counts as 11); the list keeps the longer labeler's length, at most 10.",
        "Result: `labels_adjudicated.json` (each pick with both ranks and a reason).", "",
        "## Human agreement ceiling", "",
        "Each labeler's list scored against the adjudicated list with the benchmark's metrics (see `run_benchmark.py`).", "",
        "| Labeler | precision@10 | recall@10 | mean rank of top labeled choice |", "|---|---|---|---|",
        *[f"| {x} | {ceiling[x][0]:.3f} | {ceiling[x][1]:.3f} | {ceiling[x][2]:.2f} |" for x in ("a", "b")],
        f"| **Ceiling (average)** | **{avg[0]:.3f}** | **{avg[1]:.3f}** | **{avg[2]:.2f}** |", "",
        (f"**Top-1 agreement: both labelers chose the same #1 in {same_top} of {len(disputes)} requests.** Average set overlap (Jaccard): "
         f"{mean(1 - d['disagreement'] for d in disputes):.2f}."), "",
        "The precision/recall ceiling is high because relevance is defined by hard requirements (city, guests, budget, rating,",
        "type, amenities), so both labelers start from the same suitable set and mainly differ on its order and on the cut at 10.", "",
        "## The 10 most disputed requests", "",
        "| Request | Purpose | Text | Shared / A / B picks | Same #1 | Disagreement |", "|---|---|---|---|---|---|",
        *[(f"| {d['request_id']} | {texts[d['request_id']]['purpose']} | {texts[d['request_id']]['text']} | {d['shared']} / {d['a']} / {d['b']} | "
           f"{'yes' if d['same_top'] else 'no'} | {d['disagreement']:.2f} |") for d in top], "",
        "## Limitations", "",
        "- The two passes are AI subagents of the same model, not two people, so they share biases and agree more than two humans",
        "  would; the ceiling is probably optimistic.",
        "- The ceiling is measured against an adjudicated list built from the same two passes, which also raises it.",
        "- Suitability is defined by the request's stated requirements (the guide); preferences a guest did not state are only",
        "  reflected through the travel purpose.",
        "- When more than 10 listings are suitable, the cut-off at 10 is where most disagreement comes from; when fewer are,",
        "  both labelers list the same suitable set and only the order can differ.",
    ]
    (HERE / "agreement.md").write_text("\n".join(lines) + "\n")
    print(f"labels_adjudicated.json and agreement.md written; ceiling P={avg[0]:.3f} R={avg[1]:.3f} rank={avg[2]:.2f}")


if __name__ == "__main__":
    main()
