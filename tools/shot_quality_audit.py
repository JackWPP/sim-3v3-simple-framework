#!/usr/bin/env python3
"""Shooting quality audit for archived official matches.

For every one of OUR ball touches, estimate post-touch ball speed from the
10 Hz replay (0.2-0.45 s after the touch).  Touches with speed >= 3.5 m/s are
treated as shot proxies; for each of them we follow the ball until the next
event and classify:

  on_target  : ball crosses the opponent goal line (x = +-7.0) with |y| < 1.3
  goal       : a goal event is attributed to that touch window
  wide       : crosses the goal line outside the posts (1.3 <= |y| < 4.5)
  out_touchline : crosses |y| > 4.5 before reaching the goal line
  blocked/lost  : next touch is the opponent / ball stalls / 2.5 s window ends

Also reports distance & angle to goal at release, and on-target rate by
distance bucket.

Usage:
  python3 tools/shot_quality_audit.py --dir /tmp/official --team "Robot妙妙屋" \
      --json /tmp/shot_quality.json
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

HALF_L = 7.0
GOAL_HALF_Y = 1.3
TOUCHLINE = 4.5
SHOT_SPEED = 3.5
BALL_R = 0.11


def load_frames(dir_path: Path, uuid: str) -> list[tuple[float, float, float]]:
    pts: dict[float, tuple[float, float]] = {}
    for fn in sorted(glob.glob(str(dir_path / f"{uuid}*-segments" / "*.jsonl.gz"))):
        try:
            with gzip.open(fn, "rt") as fh:
                for line in fh:
                    fr = json.loads(line)
                    b = fr.get("ball") or {}
                    p = b.get("position")
                    if p is None:
                        continue
                    pts.setdefault(round(float(fr.get("time", 0.0)), 2),
                                   (float(p[0]), float(p[1])))
        except OSError:
            continue
    return [(t, x, y) for t, (x, y) in sorted(pts.items())]


def speed_after(frames, t: float, win=(0.2, 0.45)) -> float | None:
    """max ball speed measured in the given window after t"""
    best = None
    for i in range(1, len(frames)):
        tt, x, y = frames[i]
        if tt < t + win[0]:
            continue
        if tt > t + win[1]:
            break
        tp, xp, yp = frames[i - 1]
        dt = tt - tp
        if dt <= 0:
            continue
        v = math.hypot(x - xp, y - yp) / dt
        if best is None or v > best:
            best = v
    return best


def follow(frames, t0: float, t_end: float, attack_x: float):
    """return first crossing of goal line / touchline with info, or None"""
    for i in range(1, len(frames)):
        t, x, y = frames[i]
        if t <= t0:
            continue
        if t > t_end:
            return None
        # crossing of touchline
        if abs(y) > TOUCHLINE:
            return ("out_touchline", t - t0, x, y)
        # crossing of opponent goal line
        if attack_x > 0 and x > HALF_L:
            return ("goal_line", t - t0, x, y)
        if attack_x < 0 and x < -HALF_L:
            return ("goal_line", t - t0, x, y)
    return None


def analyze(dir_path: Path, uuid: str, team_name: str) -> dict:
    detail = json.loads((dir_path / f"{uuid}.json").read_text())
    home = (detail.get("home_team") or {}).get("name")
    our_side = "home" if home == team_name else "away"
    attack_x = 1.0 if our_side == "home" else -1.0
    manifest = json.loads((dir_path / f"{uuid}-manifest.json").read_text())
    events = sorted(manifest.get("events") or [], key=lambda e: float(e.get("simTime") or 0.0))
    frames = load_frames(dir_path, uuid)

    touches = [(float(e["simTime"]), e) for e in events if e.get("type") == "ball_touch"]
    goals = [(float(e["simTime"]), e) for e in events if e.get("type") == "goal"]
    shots = []
    for idx, (t, ev) in enumerate(touches):
        if (ev.get("actor") or {}).get("side") != our_side:
            continue
        v = speed_after(frames, t)
        if v is None or v < SHOT_SPEED:
            continue
        # next event boundaries
        nxt_touch = next((tt for tt, _ in touches if tt > t + 0.05), None)
        nxt_goal = next((gt for gt, ge in goals
                         if t < gt <= t + 6.0 and (ge.get("actor") or {}).get("side") == our_side), None)
        # ball position at release
        rel = min(frames, key=lambda f: abs(f[0] - t))
        dist_goal = math.hypot(attack_x * HALF_L - rel[1], rel[2])
        # lateral angle: how far off the straight line to the goal centre
        dy = abs(rel[2] - 0.0)
        ang = math.degrees(math.asin(max(0.0, min(1.0, dy / max(1e-6, dist_goal)))))
        res = follow(frames, t, (nxt_touch if nxt_touch else t + 2.5) + 0.0, attack_x)
        kind = "other"
        cross_y = None
        if res:
            name, dt, cx, cy = res
            if name == "out_touchline":
                kind = "out_touchline"
            else:
                cross_y = cy
                if abs(cy) < GOAL_HALF_Y - BALL_R:
                    kind = "on_target"
                else:
                    kind = "wide"
        if nxt_goal is not None:
            kind = "goal"
        elif kind == "other":
            # did opponent touch the ball first?
            first_touch = next(((tt, e) for tt, e in touches if tt > t + 0.05), None)
            if first_touch and (first_touch[1].get("actor") or {}).get("side") != our_side:
                kind = "lost"
            else:
                kind = "stalled"
        shots.append({
            "t": t,
            "speed": v,
            "dist_goal": dist_goal,
            "angle_deg": ang,
            "kind": kind,
            "cross_y": cross_y,
        })
    return {"uuid": uuid, "our_side": our_side, "shots": shots}


def summarize(results: list[dict]) -> str:
    lines = []
    all_shots = [s for r in results for s in r["shots"]]
    lines.append(f"matches={len(results)} shots={len(all_shots)}")
    lines.append("")
    lines.append("kind | n | pct")
    for k, n in Counter(s["kind"] for s in all_shots).most_common():
        lines.append(f"{k} | {n} | {100.0*n/max(1,len(all_shots)):.0f}%")
    lines.append("")
    lines.append("distance bucket | n | on_target+goal | wide | out_touchline | lost/stalled")
    buckets = [(0, 3), (3, 5), (5, 7), (7, 20)]
    for lo, hi in buckets:
        g = [s for s in all_shots if lo <= s["dist_goal"] < hi]
        if not g:
            continue
        on = sum(1 for s in g if s["kind"] in ("on_target", "goal"))
        lines.append(f"{lo}-{hi}m | {len(g)} | {on} | "
                     f"{sum(1 for s in g if s['kind']=='wide')} | "
                     f"{sum(1 for s in g if s['kind']=='out_touchline')} | "
                     f"{sum(1 for s in g if s['kind'] in ('lost','stalled','other'))}")
    if all_shots:
        ds = [s["dist_goal"] for s in all_shots]
        ans = [s["angle_deg"] for s in all_shots]
        lines.append("")
        lines.append(f"distance median={statistics.median(ds):.2f}m p25={statistics.quantiles(ds, n=4)[0]:.2f} p75={statistics.quantiles(ds, n=4)[2]:.2f}")
        lines.append(f"angle median={statistics.median(ans):.1f}deg")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--team", default="Robot妙妙屋")
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)
    d = Path(args.dir)
    uuids = sorted(p.name[: -len(".json")] for p in d.glob("*.json")
                   if not p.name.endswith("-manifest.json") and (d / f"{p.name[:-5]}-manifest.json").exists())
    results = []
    for uuid in uuids:
        results.append(analyze(d, uuid, args.team))
    print(summarize(results))
    if args.json:
        Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=1))
        print(f"[shot_quality_audit] -> {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
