"""Human-in-the-loop approval study (spec 7.3.2): 30 recommendations, each approved, edited or rejected in The Forum.

Runs against the normal demo stack (docker compose up -d), so the decisions also fill the AI dashboard's approvals.

    python tests/evaluation/approval/run_study.py generate   # 1. sends the 30 requests, writes approval_sheet.csv
    #  2. open each forum_url (logged in as Alex Chen), read the debate, press Approve / Edit / Reject with a reason
    python tests/evaluation/approval/run_study.py report     # 3. reads the decisions back, writes docs/reports/approval-study.md

Before step 2, read decision-guide.md so both reviewers apply the same rules. The requests are in requests_30.json
(8 business, 8 family, 7 budget student, 7 long stay), all in the demo's three cities and in phrasing the
rule-based parser reads. precheck: python tests/evaluation/approval/precheck.py (offline, no Docker).
"""
from __future__ import annotations

import csv
import json
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
USERS, AI, WEB = "http://localhost:8001", "http://localhost:8007", "http://localhost:5173"
GUEST = ("alex.chen@example.com", "demo1234")
SHEET = HERE / "approval_sheet.csv"
RAW = HERE / "approval_results.json"
REPORT = ROOT / "docs" / "reports" / "approval-study.md"


def http(method: str, url: str, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=headers), timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def login(who) -> tuple[str, str]:
    status, body = http("POST", f"{USERS}/auth/login", {"email": who[0], "password": who[1]})
    if status != 200:
        sys.exit(f"Login as {who[0]} failed ({status}). Is the Docker stack up (docker compose up -d)?")
    return body["token"], body["user"]["id"]


def generate() -> None:
    token, guest_id = login(GUEST)
    rows = []
    for r in json.loads((HERE / "requests_30.json").read_text()):
        status, created = http("POST", f"{AI}/ai/requests", {"guest_id": guest_id, "request_text": r["text"]}, token)
        if status != 202:
            sys.exit(f"{r['request_id']}: POST /ai/requests answered {status}: {created}")
        result = None
        for _ in range(240):
            status, body = http("GET", f"{AI}/ai/results/{created['task_id']}", token=token)
            if status == 200:
                result = body
                break
            time.sleep(0.5)
        rec = (result or {}).get("recommended") or {}
        rows.append({
            "request_id": r["request_id"], "purpose": r["purpose"], "request_text": r["text"],
            "task_id": created["task_id"], "trace_id": created["trace_id"],
            "forum_url": f"{WEB}/ai/tasks/{created['task_id']}",
            "recommended": f"{rec.get('title', '-')} (${rec.get('nightly_price', '-')})",
            "consensus": (result or {}).get("consensus"), "dissenting_agents": len((result or {}).get("dissent", [])),
            "risks": " | ".join(x["text"] for x in (result or {}).get("risks", [])),
            "reviewer": "", "notes": "",
        })
        print(f"  {r['request_id']}  {created['task_id']}  {rows[-1]['recommended']}")
    with SHEET.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nWrote {SHEET.relative_to(ROOT)}. Log in as Alex Chen at {WEB}, open each forum_url and decide (see decision-guide.md).")


def report() -> None:
    sheet = list(csv.DictReader(SHEET.open()))
    token, guest_id = login(GUEST)
    decided = []
    for row in sheet:
        status, result = http("GET", f"{AI}/ai/results/{row['task_id']}", token=token)
        d = (result or {}).get("human_decision") if status == 200 else None
        decided.append({**row, "decision": (d or {}).get("decision", "PENDING"), "reason": (d or {}).get("reason") or (d or {}).get("edited_rationale") or "",
                        "edited_property_id": (d or {}).get("edited_property_id"), "decided_datetime": (d or {}).get("decided_datetime")})
    RAW.write_text(json.dumps(decided, indent=1))
    pending = [r["request_id"] for r in decided if r["decision"] == "PENDING"]
    by = defaultdict(Counter)
    for r in decided:
        by[r["purpose"]][r["decision"]] += 1
        by["all"][r["decision"]] += 1

    def rate(c: Counter) -> str:
        n = sum(v for k, v in c.items() if k != "PENDING")
        return f"{c['approved'] / n:.0%}" if n else "-"

    lines = ["# Human-in-the-loop approval study (spec 7.3.2)", "",
             f"{len(decided)} recommendations from `tests/evaluation/approval/requests_30.json`, decided in The Forum by the two reviewers "
             "following `decision-guide.md`. Generated with `run_study.py generate`, read back with `run_study.py report` "
             f"(raw: `tests/evaluation/approval/approval_results.json`).", ""]
    if pending:
        lines += [f"**Still pending: {len(pending)}** ({', '.join(pending)}). Decide them in The Forum and rerun `report`.", ""]
    lines += ["## Approval rate by request type", "", "| Type | Approved as-is | Edited | Rejected | Approval rate |", "| --- | --- | --- | --- | --- |"]
    for k in ("business", "family", "student", "long_stay", "all"):
        c = by[k]
        lines.append(f"| {'**All**' if k == 'all' else k.replace('_', ' ')} | {c['approved']} | {c['edited']} | {c['rejected']} | {rate(c)} |")
    lines += ["", "## All decisions", "", "| # | Type | Request | Recommended | Decision | Reason | trace_id |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in decided:
        lines.append(f"| {r['request_id']} | {r['purpose'].replace('_', ' ')} | {r['request_text']} | {r['recommended']} | {r['decision']} | "
                     f"{r['reason'].replace('|', '/')} | `{r['trace_id']}` |")
    REPORT.write_text("\n".join(lines) + "\n")
    print(f"Wrote {REPORT.relative_to(ROOT)}  ({len(decided) - len(pending)} decided, {len(pending)} pending)")


if __name__ == "__main__":
    {"generate": generate, "report": report}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
