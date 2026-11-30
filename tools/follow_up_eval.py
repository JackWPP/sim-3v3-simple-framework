#!/usr/bin/env python3
"""Kick-and-follow potential: after our touch, could a teammate reach the ball
landing point (+0.8s) faster than the opponent?

Offline, replay-based.  For every our-side ball_touch:
  * ball position at touch and at +0.8 s (actual physics from frames)
  * our robots (excluding the one nearest the ball at touch, i.e. the toucher)
  * nearest opponent
  * required speed to reach landing point in 0.8 s
winnable = our best required speed <= 1.6 m/s AND better than opponent's.

Usage: python3 tools/follow_up_eval.py --dir /tmp/official [--json-out /tmp/follow.json]
"""
from __future__ import annotations
import argparse, glob, json, math, os, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from official_kick_audit import OUR_TEAM_NAME, iter_frames, load, touch_events  # noqa: E402

HORIZON = 0.8  # default; overridden by --horizon
OUR_SPEED_MAX = 1.6      # p99 actual speed ~1.19 m/s, allow margin
OPP_SPEED_MAX = 1.6
DT = 0.1

def robot_xy(fr):
    out = []
    for rb in fr.get("robots") or []:
        p = rb.get("basePosition") or rb.get("position")
        if p and len(p) >= 2:
            out.append((rb.get("name"), rb.get("teamNumber"), float(p[0]), float(p[1])))
    return out

def ball_xy(fr):
    b = fr.get("ball") or {}
    p = b.get("position") or b.get("pos")
    if isinstance(p, dict):
        return float(p.get("x", 0.0)), float(p.get("y", 0.0))
    if isinstance(p, (list, tuple)) and len(p) >= 2:
        return float(p[0]), float(p[1])
    return None

def process(root, uuid):
    data = load(os.path.join(root, uuid + ".json"))
    data = data.get("data") or data
    mani = load(os.path.join(root, uuid + "-manifest.json"))
    our_home = (data.get("home_team") or {}).get("name") == OUR_TEAM_NAME
    our_side = "home" if our_home else "away"
    our_num = 1 if our_home else 2
    frames = [fr for fr in iter_frames(mani, os.path.join(root, uuid + "-segments")) if fr.get("time") is not None]
    frames.sort(key=lambda f: float(f["time"]))
    times = [float(f["time"]) for f in frames]
    import bisect
    def at(t):
        i = bisect.bisect_left(times, t)
        cand = [j for j in (i - 1, i) if 0 <= j < len(frames)]
        return frames[min(cand, key=lambda j: abs(times[j] - t))] if cand else None
    evs = [(t, side) for t, side in touch_events(mani)]
    rows = []
    for t, side in evs:
        if side != our_side:
            continue
        f0, f1 = at(t), at(t + HORIZON)
        if f0 is None or f1 is None:
            continue
        b0, b1 = ball_xy(f0), ball_xy(f1)
        if b0 is None or b1 is None:
            continue
        rob = robot_xy(f0)
        ours = [(n, x, y) for n, tn, x, y in rob if tn == our_num]
        opps = [(n, x, y) for n, tn, x, y in rob if tn != our_num]
        if len(ours) < 2:
            continue
        toucher = min(ours, key=lambda r: math.hypot(r[1] - b0[0], r[2] - b0[1]))
        mates = [r for r in ours if r is not toucher]
        def req_speed(ps):
            return min(math.hypot(r[1] - b1[0], r[2] - b1[1]) for r in ps) / HORIZON if ps else math.inf
        our_req = req_speed(mates)
        opp_req = req_speed(opps)
        winnable = our_req <= OUR_SPEED_MAX and our_req < opp_req
        zone = "own" if b0[0] < -2.33 else ("opp" if b0[0] > 2.33 else "mid")
        rows.append({"uuid": uuid[:8], "t": round(t, 1), "zone": zone,
                     "our_req_speed": round(our_req, 2) if math.isfinite(our_req) else None,
                     "opp_req_speed": round(opp_req, 2) if math.isfinite(opp_req) else None,
                     "winnable": bool(winnable)})
    return rows

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dir", default="/tmp/official"); ap.add_argument("--json-out", default=""); ap.add_argument("--horizon", type=float, default=0.8)
    a = ap.parse_args(); global HORIZON
    HORIZON = a.horizon
    rows = []
    for d in sorted(glob.glob(os.path.join(a.dir, "*-segments"))):
        u = os.path.basename(d)[:-len("-segments")]
        if len(u) < 32: continue
        try: rows.extend(process(a.dir, u))
        except Exception as exc: print(f"[warn] {u[:8]}: {exc}")
    n = len(rows)
    if not n: print("NO_TOUCHES"); return
    win = sum(1 for r in rows if r["winnable"])
    print(f"TOUCHES={n} WINNABLE={win} ({100*win/n:.1f}%)")
    for z in ("own", "mid", "opp"):
        zs = [r for r in rows if r["zone"] == z]
        if zs:
            w = sum(1 for r in zs if r["winnable"])
            print(f"  zone {z}: n={len(zs)} winnable={w} ({100*w/len(zs):.1f}%)")
    req = [r["our_req_speed"] for r in rows if r["our_req_speed"] is not None]
    if req: print(f"  our_required_speed median={statistics.median(req):.2f} m/s")
    if a.json_out: json.dump(rows, open(a.json_out, "w"), indent=2)

if __name__ == "__main__": main()
