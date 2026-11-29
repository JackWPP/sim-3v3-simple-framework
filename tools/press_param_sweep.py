#!/usr/bin/env python3
"""Offline sensitivity sweep for v4.11 counter-press parameters.

For every "we lost the ball" event detected in official replay archives,
simulate the P1 chaser (straight-line chase of the *recorded* ball path)
at different PRESS_FIRST_SPEED values and count how often it would reach
the ball (<= contact radius) within the press window.

Also reports how often P1 is already inside various contact radii at the
moment of loss (i.e. `press:clear` would fire immediately).

No login, no platform writes.  Usage:
  python3 tools/press_param_sweep.py --dir /tmp/official
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from official_metrics import load_frames, load_json  # noqa: E402

TOUCH_NEAR_M = 0.75
LOSS_GAP_S = 6.0
WINDOW_S = 2.0
DT = 0.1


def side_of(detail: dict, our_team: str = "Robot妙妙屋") -> str:
    home = ((detail.get("home_team") or {}).get("name") or "")
    return "home" if home == our_team else "away"


def robots(frame: dict, side: str):
    for r in frame.get("robots") or []:
        if r.get("side") == side and r.get("basePosition"):
            yield r


def ball_xy(frame: dict):
    b = frame.get("ball") or {}
    p = b.get("position") or b.get("pos")
    if isinstance(p, dict):
        return float(p.get("x", 0.0)), float(p.get("y", 0.0))
    if isinstance(p, (list, tuple)) and len(p) >= 2:
        return float(p[0]), float(p[1])
    return None


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def load_match(base: str):
    detail = load_json(os.path.join(base, os.path.basename(base.rstrip("/")) + ".json")) \
        if os.path.exists(os.path.join(base, os.path.basename(base.rstrip("/")) + ".json")) else None
    return detail


def process(match_dir: str, our: str) -> dict:
    root = os.path.dirname(match_dir.rstrip("/"))
    uuid = os.path.basename(match_dir.rstrip("/"))[:-len("-segments")]
    detail_path = os.path.join(root, uuid + ".json")
    detail = load_json(detail_path)
    mani = load_json(os.path.join(root, uuid + "-manifest.json"))
    frames = list(load_frames(mani, match_dir))
    our_side = side_of(detail)
    opp_side = "away" if our_side == "home" else "home"

    events = []  # (t, side)
    for i, f in enumerate(frames):
        b = ball_xy(f)
        if b is None:
            continue
        t = float(f.get("time", i * DT))
        near_our = min((dist(b, (r["basePosition"][0], r["basePosition"][1]))
                        for r in robots(f, our_side)), default=9e9)
        near_opp = min((dist(b, (r["basePosition"][0], r["basePosition"][1]))
                        for r in robots(f, opp_side)), default=9e9)
        if near_our <= TOUCH_NEAR_M and near_our < near_opp:
            events.append((t, "our", i))
        elif near_opp <= TOUCH_NEAR_M and near_opp < near_our:
            events.append((t, "opp", i))

    losses = []
    last_our = None
    for t, who, i in events:
        if who == "our":
            last_our = (t, i)
        elif last_our and 0 < t - last_our[0] <= LOSS_GAP_S:
            losses.append((t, i))
            last_our = None

    results = {"speeds": {}, "radii": {}}
    for v in (1.5, 1.8, 2.1, 2.5):
        ok = 0
        used = 0
        for t0, i0 in losses:
            f0 = frames[i0]
            b0 = ball_xy(f0)
            if b0 is None:
                continue
            our = [(r["basePosition"][0], r["basePosition"][1]) for r in robots(f0, our_side)]
            if not our:
                continue
            p1 = min(our, key=lambda p: dist(p, b0))
            path = []
            for j in range(i0, min(len(frames), i0 + int(WINDOW_S / DT) + 1)):
                bj = ball_xy(frames[j])
                if bj is not None:
                    path.append(bj)
            if len(path) < 5:
                continue
            used += 1
            pos = p1
            hit = False
            for bj in path:
                step = v * DT
                d = dist(pos, bj)
                if d <= 0.55:
                    hit = True
                    break
                if d <= step:
                    pos = bj
                else:
                    pos = (pos[0] + (bj[0] - pos[0]) / d * step, pos[1] + (bj[1] - pos[1]) / d * step)
            ok += 1 if hit else 0
        results["speeds"][str(v)] = {"hit": ok, "n": used,
                                     "pct": round(100.0 * ok / used, 1) if used else None}
    for r in (0.4, 0.55, 0.7, 0.9):
        cnt = 0
        for t0, i0 in losses:
            f0 = frames[i0]
            b0 = ball_xy(f0)
            if b0 is None:
                continue
            our = [(rr["basePosition"][0], rr["basePosition"][1]) for rr in robots(f0, our_side)]
            if our and min(dist(p, b0) for p in our) <= r:
                cnt += 1
        results["radii"][str(r)] = {"hit": cnt, "n": len(losses)}
    results["losses"] = len(losses)
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--json-out", default="/tmp/press_param_sweep.json")
    args = ap.parse_args()
    dirs = sorted(d for d in glob.glob(os.path.join(args.dir, "*-segments"))
                  if os.path.isdir(d) and len(os.path.basename(d)) >= len("-segments") + 32)
    print("== press param sweep ==")
    agg_speed = {}
    tot = 0
    for d in dirs:
        uuid = os.path.basename(d)[:-len("-segments")]
        try:
            r = process(d, uuid)
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] {uuid[:8]}: {exc}")
            continue
        tot += r["losses"]
        print(f"{uuid[:8]}: losses={r['losses']} speeds={ {k: v['pct'] for k, v in r['speeds'].items()} }")
        for k, v in r["speeds"].items():
            a = agg_speed.setdefault(k, {"hit": 0, "n": 0})
            a["hit"] += v["hit"]
            a["n"] += v["n"]
    print(f"TOTAL losses={tot}")
    for k, a in sorted(agg_speed.items(), key=lambda kv: float(kv[0])):
        print(f"  speed {k} m/s -> reach {a['hit']}/{a['n']} ({100.0*a['hit']/a['n']:.1f}%)")
    with open(args.json_out, "w") as f:
        json.dump(agg_speed, f, indent=2)


if __name__ == "__main__":
    main()
