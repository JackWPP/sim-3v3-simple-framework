#!/usr/bin/env python3
"""Keeper lateral-tracking audit on official replay archives (no login).

For each match: locate our keeper (our robot closest to our own goal),
normalise coordinates so our own goal is at x=-7, and measure:
  * frames where ball is in our defensive third (x<-2.5) and |ball.y - keeper.y| > 0.8
  * median/p90 lateral gap and keeper effective lateral speed
  * "potential": same frames if keeper perfectly tracked ball.y (clamped +-1.05)

Usage: python3 tools/keeper_track_audit.py --dir /tmp/official
"""
from __future__ import annotations
import argparse, glob, json, math, os, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from official_metrics import load_frames, load_json  # noqa: E402
TEAM = "Robot妙妙屋"
DT = 0.1

def ball_xy(f):
    b = f.get("ball") or {}; p = b.get("position") or b.get("pos")
    if isinstance(p, dict): return float(p.get("x", 0.0)), float(p.get("y", 0.0))
    if isinstance(p, (list, tuple)) and len(p) >= 2: return float(p[0]), float(p[1])
    return None

def rob(f, side):
    for r in f.get("robots") or []:
        if r.get("side") == side and r.get("basePosition"):
            yield (r["basePosition"][0], r["basePosition"][1])

def process(root, uuid):
    det = load_json(os.path.join(root, uuid + ".json"))
    mani = load_json(os.path.join(root, uuid + "-manifest.json"))
    frames = list(load_frames(mani, os.path.join(root, uuid + "-segments")))
    our = "home" if ((det.get("home_team") or {}).get("name") == TEAM) else "away"
    sgn = -1.0 if our == "home" else 1.0  # own goal at -7*sgn? home defends -x
    # normalise so own goal is at x=-7: for home x stays; for away x -> -x
    flip = 1.0 if our == "home" else -1.0
    rows = []
    kx = []
    for f in frames:
        b = ball_xy(f)
        if b is None: continue
        bx, by = b[0] * flip, b[1] * flip
        rs = list(rob(f, our))
        if len(rs) < 3: continue
        keeper = min(rs, key=lambda p: (p[0] * flip))  # smallest normalised x = closest to -7
        kxx, kyy = keeper[0] * flip, keeper[1] * flip
        rows.append((bx, by, kxx, kyy))
        kx.append((kxx, kyy))
    if not rows: return None
    gaps = []
    danger = 0
    beatable = 0
    near_goal = 0
    beatable_small = 0
    for bx, by, kxx, kyy in rows:
        gap = abs(by - kyy)
        if bx < -2.5:
            danger += 1
            gaps.append(gap)
            if gap > 0.8:
                beatable += 1
        if bx < -5.0 and abs(by) <= 1.5:
            near_goal += 1
            if gap > 0.5:
                beatable_small += 1
    # keeper lateral speed
    speeds = []
    for (x1, y1), (x2, y2) in zip(kx, kx[1:]):
        speeds.append(abs(y2 - y1) / DT)
    speeds = [s for s in speeds if s < 5]
    return {
        "uuid": uuid, "our": our,
        "near_goal_frames": near_goal,
        "near_goal_gap_gt05": beatable_small,
        "near_goal_gap_pct": round(100.0 * beatable_small / near_goal, 2) if near_goal else None,
        "danger_frames": danger,
        "beatable_frames": beatable, "beatable_pct": round(100.0 * beatable / danger, 2) if danger else None,
        "gap_med": round(statistics.median(gaps), 2) if gaps else None,
        "gap_p90": round(sorted(gaps)[int(0.9 * len(gaps))], 2) if gaps else None,
        "lat_speed_med": round(statistics.median(speeds), 2) if speeds else None,
        "lat_speed_p90": round(sorted(speeds)[int(0.9 * len(speeds))], 2) if speeds else None,
        "frames": len(rows),
    }

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dir", default="/tmp/official"); ap.add_argument("--json-out", default="")
    a = ap.parse_args()
    root = a.dir
    out = []
    for d in sorted(glob.glob(os.path.join(root, "*-segments"))):
        uuid = os.path.basename(d)[:-len("-segments")]
        if len(uuid) < 32: continue
        try:
            r = process(root, uuid)
        except Exception as exc:
            print(f"[warn] {uuid[:8]}: {exc}"); continue
        if r:
            out.append(r)
            print(f"{uuid[:8]} {r['our']}: near_goal={r['near_goal_frames']} gap>0.5={r['near_goal_gap_pct']}% | danger={r['danger_frames']} beat={r['beatable_pct']}% gap_p50={r['gap_med']} latv p50={r['lat_speed_med']} p90={r['lat_speed_p90']}")
    n = sum(r["danger_frames"] for r in out); b = sum(r["beatable_frames"] for r in out)
    print(f"TOTAL: danger={n} beatable={b} ({100.0*b/n:.2f}%)")
    if a.json_out:
        json.dump(out, open(a.json_out, "w"), indent=2)

if __name__ == "__main__": main()
