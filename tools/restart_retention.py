#!/usr/bin/env python3
"""Restart retention for our official 3v3 matches (frame-based, no login).

The replay event stream tells us *when* each of our set plays became "ball free"
(i.e. our first kick was taken); the replay frames tell us where everybody is.
So we can ask, for each of our restarts:

  * at kick+1.5s, which team's robot is nearest to the ball?  (retention proxy)
  * was the kick played forward (attacking direction) or backward/sideways?

Baseline (v4.5b) numbers are recorded in
``docs/kb/reviews/official-swiss-forensics.md`` §11; rerun after shipping a new
version and compare.

Usage:
  python3 tools/restart_retention.py --dir /tmp/official
  python3 tools/restart_retention.py --dir /tmp/official --json /tmp/restart_retention.json
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import math
import os
import statistics

OUR_NAME = "Robot妙妙屋"
SETUP_SUFFIX = "_setup"
CHECK_AFTER_S = (0.5, 1.5, 3.0)


def load_frames(manifest: dict, base_dir: str) -> list[dict]:
    frames = []
    for seg in manifest.get("segments") or []:
        path = os.path.join(base_dir, os.path.basename(seg.get("path") or seg.get("url") or ""))
        if not os.path.exists(path):
            continue
        with gzip.open(path, "rt") as f:
            for line in f:
                line = line.strip()
                if line:
                    frames.append(json.loads(line))
    frames.sort(key=lambda x: x["time"])
    return frames


def nearest_robot(frame: dict, ours: str):
    ball = frame["ball"]["position"]
    best = None
    for r in frame["robots"]:
        p = r["basePosition"]
        d = math.hypot(p[0] - ball[0], p[1] - ball[1])
        if best is None or d < best[0]:
            best = (d, "ours" if r["side"] == ours else "opp", r["name"])
    return best


def analyse(uuid: str, detail: dict, manifest: dict, base_dir: str, team_name: str = OUR_NAME) -> dict | None:
    home_name = (detail.get("home_team") or {}).get("name")
    away_name = (detail.get("away_team") or {}).get("name")
    if team_name not in (home_name, away_name):
        return None
    ours = "home" if home_name == team_name else "away"
    attack_sign = 1.0 if ours == "home" else -1.0
    spans = {}
    for seg in manifest.get("segments") or []:
        t0 = seg.get("startTime")
        if t0 is not None and seg.get("path"):
            spans[os.path.basename(seg["path"])] = t0
    frames = load_frames(manifest, base_dir)
    if not frames:
        return None
    ev = sorted((manifest.get("events") or []), key=lambda e: e.get("simTime") or 0.0)
    kicks, used = [], set()
    for i, e in enumerate(ev):
        if not str(e.get("type", "")).endswith(SETUP_SUFFIX):
            continue
        if (e.get("actor") or {}).get("side") != ours:
            continue
        for f in ev[i + 1 :]:
            if f.get("type") == "ball_free":
                t = round(f.get("simTime") or 0.0, 2)
                if t not in used:
                    used.add(t)
                    kicks.append((e["type"], t))
                break
            if str(f.get("type", "")).endswith(SETUP_SUFFIX):
                break
    kicks.sort(key=lambda k: k[1])
    rows = []
    for typ, tk in kicks:
        i0 = min(range(len(frames)), key=lambda i: abs(frames[i]["time"] - tk))
        f0 = frames[i0]
        ball0 = f0["ball"]["position"]
        row = {"type": typ.replace("_setup", ""), "t": tk}
        # kick direction: ball displacement from t to t+0.6s
        i1 = min(range(len(frames)), key=lambda i: abs(frames[i]["time"] - (tk + 0.6)))
        if i1 > i0:
            db = (frames[i1]["ball"]["position"][0] - ball0[0], frames[i1]["ball"]["position"][1] - ball0[1])
            dist = math.hypot(*db)
            row["kick_dist_m"] = round(dist, 2)
            row["forward"] = dist > 0.3 and db[0] * attack_sign > abs(db[1])
            row["backward"] = dist > 0.3 and db[0] * attack_sign < -abs(db[1])
        for after in CHECK_AFTER_S:
            j = min(range(len(frames)), key=lambda i: abs(frames[i]["time"] - (tk + after)))
            nr = nearest_robot(frames[j], ours)
            row[f"nearest_{after}s"] = nr[1]
            row[f"nearest_dist_{after}s"] = round(nr[0], 2)
        rows.append(row)
    if not rows:
        return None
    ret15 = [r for r in rows if r.get("nearest_1.5s") == "ours"]
    fwd = [r for r in rows if r.get("forward")]
    bwd = [r for r in rows if r.get("backward")]
    out = {
        "uuid": uuid,
        "ours": ours,
        "score": f"{detail.get('home_score')}:{detail.get('away_score')}",
        "created_at": detail.get("created_at"),
        "restart_kicks": len(rows),
        "retention_1_5s": len(ret15),
        "retention_1_5s_pct": round(100.0 * len(ret15) / len(rows), 1),
        "forward_pct": round(100.0 * len(fwd) / len(rows), 1),
        "backward_pct": round(100.0 * len(bwd) / len(rows), 1),
        "median_kick_dist_m": round(statistics.median([r["kick_dist_m"] for r in rows if "kick_dist_m" in r]), 2),
        "rows": rows,
    }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--json", default=None)
    ap.add_argument("--team-name", default=OUR_NAME)
    a = ap.parse_args()
    rows = []
    for mp in sorted(glob.glob(os.path.join(a.dir, "*-manifest.json"))):
        uuid = os.path.basename(mp)[: -len("-manifest.json")]
        dp = os.path.join(a.dir, uuid + ".json")
        if not os.path.exists(dp):
            continue
        try:
            detail = json.load(open(dp))
            detail = detail.get("data") or detail
            manifest = json.load(open(mp))
        except Exception:
            continue
        base = os.path.join(a.dir, f"{uuid}-segments")
        r = analyse(uuid, detail, manifest, base, a.team_name)
        if r:
            rows.append(r)
            print(
                f"{uuid[:8]} our={r['ours']} {r['score']} restarts={r['restart_kicks']} "
                f"retention@1.5s={r['retention_1_5s_pct']}% fwd={r['forward_pct']}% bwd={r['backward_pct']}% "
                f"kick_dist_med={r['median_kick_dist_m']}m"
            )
    if rows:
        n = sum(r["restart_kicks"] for r in rows)
        k = sum(r["retention_1_5s"] for r in rows)
        print(f"=> TOTAL restarts {n}, retention@1.5s {round(100.0 * k / n, 1)}%")
        if a.json:
            json.dump({"rows": rows}, open(a.json, "w"), ensure_ascii=False, indent=1)
            print(f"[restart_retention] -> {a.json}")
    else:
        print("no archives found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
