#!/usr/bin/env python3
"""After each official round: classify conceded goals and recommend the next candidate.

Pre-registered rule (docs/kb/reviews/concede-classifier.md):
  A (own-restart lost) >= 1   -> ship v4.7  (space-kick, fixes our restart first touch)
  A == 0 and B (their restart) >= 1 -> ship v4.11 (counterpress, fixes transition2 defence)
  A == 0 and B == 0            -> keep v4.6 (open play only; study, do not churn)

Usage:
  python3 tools/decide_next_version.py --dir /tmp/official [--since-file mtime] [--json out.json]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time

CANDIDATES = {
    "v4.7b": "build/candidates/v47b-spacekick.agent",
    "v4.11": "build/candidates/v411-counterpress.agent",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--our-team", default="Robot")
    ap.add_argument("--window", type=float, default=25.0)
    ap.add_argument("--since-epoch", type=float, default=0.0,
                    help="only archives modified after this epoch (use the ship time to look at treatment era)")
    ap.add_argument("--match", default="", help="only this uuid prefix (e.g. the just-finished round)")
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    files = []
    for f in sorted(glob.glob(os.path.join(args.dir, "*-manifest.json"))):
        uuid = os.path.basename(f)[: -len("-manifest.json")]
        if args.match and not uuid.startswith(args.match):
            continue
        if args.since_epoch and os.path.getmtime(f) < args.since_epoch:
            continue
        files.append(f)
    if not files:
        print("no archived matches (dir=%s since=%s)" % (args.dir, args.since_epoch))
        return 2

    agg = {"A": 0, "B": 0, "C": 0}
    rows = []
    for f in files:
        uuid = os.path.basename(f)[: -len("-manifest.json")]
        r = subprocess.run([sys.executable, "tools/concede_classifier.py", "--dir", args.dir,
                            "--match", uuid[:8], "--our-team", args.our_team,
                            "--window", str(args.window), "--json", "/tmp/_cc.json"],
                           capture_output=True, text=True)
        try:
            data = json.load(open("/tmp/_cc.json"))
        except Exception:
            continue
        for m in data.get("matches", []):
            for g in m.get("goals", []):
                agg[g["cat"]] += 1
            rows.append({"match": uuid[:8], "side": m.get("side"), "goals": len(m.get("goals", []))})

    n = sum(agg.values())
    if n == 0:
        print("no conceded goals found; keep current version")
        rec, reason = "KEEP", "no concessions in window"
    elif agg["A"] >= 1:
        rec, reason = "v4.7b", "own-restart (A) concessions=%d -> space-kick first touch" % agg["A"]
    elif agg["B"] >= 1:
        rec, reason = "v4.11", "no own-restart losses; transition (B)=%d -> counterpress" % agg["B"]
    else:
        rec, reason = "KEEP", "all concessions open play (C=%d); keep v4.6 and study" % agg["C"]

    print("=== concede classifier (treatment window) ===")
    for r in rows:
        print("  %s side=%-4s goals=%d" % (r["match"], r["side"], r["goals"]))
    print("TOTAL conceded=%d  A=%d  B=%d  C=%d" % (n, agg["A"], agg["B"], agg["C"]))
    print("RECOMMEND: %s  (%s)" % (rec, reason))
    print("SHIP CMD : python3 tools/ship_now.py %s --display-name com.example.lqinternalmatch-%s"
          % (CANDIDATES.get(rec, "<keep-current>"), rec))
    if args.json:
        json.dump({"conceded": n, "A": agg["A"], "B": agg["B"], "C": agg["C"],
                   "recommend": rec, "reason": reason, "rows": rows},
                  open(args.json, "w"), indent=1)
        print("[decide_next_version] -> %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
