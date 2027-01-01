#!/usr/bin/env python3
"""Bring `published-runs.json` up to date with the public index.

A sweep publishes its archive and adds it to the index in the bucket. The
website reads the copy in this repository, so until that copy is updated the
new count does not exist for a reader. Between August and December 2026 that
was a manual step, and 125 published runs waited for it.

Writes the file only if the new index keeps every run exactly as it was.
Published runs never change.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

SOURCE = "https://storage.googleapis.com/agentcount-data/runs/index.json"
TARGET = Path("published-runs.json")
NEEDED = ("run_id", "chain", "started_at", "finished_at", "agent_count", "archive", "archive_sha256")


def check(old: list[dict], new: object) -> list[str]:
    """Reasons to refuse the new index. Empty means it is safe to use."""
    if not isinstance(new, list) or not new or not all(isinstance(r, dict) for r in new):
        return ["the new index is empty or is not a list of runs"]
    known = {r["run_id"]: r for r in old}
    found = {r.get("run_id"): r for r in new}
    reasons = []
    if len(found) != len(new):
        reasons.append("the new index lists a run twice")
    for run_id, row in known.items():
        if run_id not in found:
            reasons.append(f"run {run_id} is missing from the new index")
        elif found[run_id] != row:
            reasons.append(f"run {run_id} has changed, and published runs never change")
    for run_id, row in found.items():
        if run_id in known:
            continue
        missing = [f for f in NEEDED if row.get(f) in (None, "")]
        if missing:
            reasons.append(f"run {run_id} has no {', '.join(missing)}")
        elif not re.fullmatch(r"[0-9a-f]{64}", row["archive_sha256"]):
            reasons.append(f"run {run_id} has an invalid hash")
    return reasons


def main() -> int:
    old = json.loads(TARGET.read_text())
    with urllib.request.urlopen(SOURCE, timeout=30) as reply:
        raw = reply.read().decode()
    new = json.loads(raw)
    reasons = check(old, new)
    if reasons:
        print("REFUSED\n" + "\n".join(reasons))
        return 1
    known = {r["run_id"] for r in old}
    added = [r for r in new if r["run_id"] not in known]
    if not added:
        print("nothing new")
        return 0
    TARGET.write_text(json.dumps(new, indent=2) + "\n")
    print(f"{len(added)} new: " + ", ".join(f"{r['chain']} {r['finished_at'][:10]}" for r in added))
    return 0


if __name__ == "__main__":
    sys.exit(main())
