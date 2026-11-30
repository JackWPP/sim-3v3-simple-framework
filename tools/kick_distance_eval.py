#!/usr/bin/env python3
"""Kick distance / stop-time vs power (replay-based).

Matches our kick sessions (commandIntents) to ball_touch events, then follows the
ball in real physics frames until it nearly stops (speed < 0.25 m/s) or 4 s pass.
Reports per power bucket: n, total travel (m), time-to-stop, travel@1.2s, and
P(stop<=1.2s), P(travel<=2.5m).

Usage: python3 tools/kick_distance_eval.py --dir /tmp/official [--json-out /tmp/kickdist.json]
"""
from __future__ import annotations
import argparse, glob, json, math, os, statistics, sys, bisect
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from official_kick_audit import OUR_TEAM_NAME, iter_frames, load, collect_kick_sessions, touch_events  # noqa: E402

DT = 0.1
STOP_SPEED = 0.25
MAX_FOLLOW_S = 4.0

def ball_xy(fr):
    b = fr.get("ball") or {}
    p = b.get("position") or b.get("pos")
    if isinstance(p, dict): return float(p.get("x", 0.0)), float(p.get("y", 0.0))
    if isinstance(p, (list, tuple)) and len(p) >= 2: return float(p[0]), float(p[1])
    return None

def process(root, uuid):
    data = load(os.path.join(root, uuid + ".json")); data = data.get("data") or data
    mani = load(os.path.join(root, uuid + "-manifest.json"))
    our_home = (data.get("home_team") or {}).get("name") == OUR_TEAM_NAME
    our_side = "home" if our_home else "away"; our_num = 1 if our_home else 2
    sessions = [s for s in collect_kick_sessions(mani, os.path.join(root, uuid + "-segments")) if s["team"] == our_num]
    frames = [fr for fr in iter_frames(mani, os.path.join(root, uuid + "-segments")) if fr.get("time") is not None]
    frames.sort(key=lambda f: float(f["time"])); times = [float(f["time"]) for f in frames]
    def at(t):
        i = bisect.bisect_left(times, t); cand = [j for j in (i-1, i) if 0 <= j < len(frames)]
        return frames[min(cand, key=lambda j: abs(times[j]-t))] if cand else None
    touches = [t for t, side in touch_events(mani) if side == our_side]
    rows = []
    for s in sessions:
        t0, t1, power = s["t0"], s["t1"], s["power"]
        cand = [t for t in touches if t0 - 0.3 <= t <= t1 + 1.2]
        if not cand: continue
        tt = min(cand, key=lambda t: abs(t - t0))
        f0 = at(tt)
        if f0 is None: continue
        p0 = ball_xy(f0)
        if p0 is None: continue
        prev = p0; prev_t = tt; travel = 0.0; stop_t = None; travel_12 = None
        started = False
        for f in frames:
            t = float(f["time"])
            if t <= tt: continue
            p = ball_xy(f)
            if p is None: continue
            dt = t - prev_t
            if dt <= 1e-6: continue
            seg = math.hypot(p[0]-prev[0], p[1]-prev[1]); v = seg / dt
            if not started:
                if v >= 0.5:
                    started = True
                    travel = 0.0
                prev, prev_t = p, t
                if started:
                    travel = 0.0
                    start_t = t
                    prev = p
                continue
            travel += seg
            if travel_12 is None and t - start_t >= 1.2:
                travel_12 = round(travel, 2)
            if started and v < STOP_SPEED and t - start_t > 0.2:
                stop_t = t - start_t; break
            if t - start_t > MAX_FOLLOW_S: break
            prev, prev_t = p, t
        rows.append({"uuid": uuid[:8], "power": round(power, 1), "travel": round(travel, 2),
                     "travel_12": travel_12, "stop_s": round(stop_t, 2) if stop_t is not None else None})
    return rows

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dir", default="/tmp/official"); ap.add_argument("--json-out", default="")
    a = ap.parse_args(); rows = []
    for d in sorted(glob.glob(os.path.join(a.dir, "*-segments"))):
        u = os.path.basename(d)[:-len("-segments")]
        if len(u) < 32: continue
        try: rows.extend(process(a.dir, u))
        except Exception as exc: print(f"[warn] {u[:8]}: {exc}")
    print(f"samples={len(rows)}")
    buckets = {}
    for r in rows:
        b = round(r["power"] * 2) / 2
        buckets.setdefault(b, []).append(r)
    for b in sorted(buckets):
        rs = buckets[b]
        stops = [r["stop_s"] for r in rs if r["stop_s"] is not None]
        t12 = [r["travel_12"] for r in rs if r["travel_12"] is not None]
        print(f"power~{b:4.1f}: n={len(rs):3d} travel_med={statistics.median(r['travel'] for r in rs):5.2f} "
              f"travel12_med={statistics.median(t12) if t12 else float('nan'):5.2f} "
              f"stop_s_med={statistics.median(stops) if stops else float('nan'):4.2f} "
              f"P(stop<=1.2s)={sum(1 for s in stops if s<=1.2)/len(stops) if stops else 0:.0%} "
              f"P(travel<=2.5m)={sum(1 for r in rs if r['travel']<=2.5)/len(rs):.0%}")
    if a.json_out: json.dump(rows, open(a.json_out, "w"), indent=2)

if __name__ == "__main__": main()
