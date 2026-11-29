#!/usr/bin/env python3
"""Offline landing-point evaluation for the retention kick plan (v4.18) vs v4.6.

For every OUR ball_touch in the archived OFFICIAL replays where the ball is far
from the opponent goal (> PROGRESS_AHEAD_M), we compute the landing point both
plans would pick:

  v4.6  : ball + unit(goal-ball) * PROGRESS_AHEAD_M  (blind forward push)
  v4.18 : retention scan (radii/angles, score = opp clear + lane clear - self dist)

Then we look at the robots 1.2 s later (real historical positions) and ask:
would the landing point be reachable by US before the opponent would?
Metric: d_our (nearest teammate, kicker excluded) vs d_opp (nearest opponent);
"winnable" if d_our < d_opp.

This is the only offline signal that touches the real decision layer for
long balls: replays cannot re-simulate the flight, so we score the *target*,
not the outcome.

Usage:
  python3 tools/retention_landing_eval.py --out docs/kb/reviews/retention-landing-eval.md
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.replay_playcheck import load_frames, load_manifest  # noqa: E402
from src.param import (  # noqa: E402
    PROGRESS_AHEAD_M,
    RETENTION_KICK_ANGLE_DEG,
    RETENTION_KICK_ANGLE_STEP_DEG,
    RETENTION_KICK_POWER_BASE,
    RETENTION_KICK_POWER_MAX,
    RETENTION_KICK_POWER_PER_M,
    RETENTION_KICK_RADII_M,
    RETENTION_LANE_WEIGHT,
    RETENTION_MIN_FORWARD_M,
    RETENTION_OPP_WEIGHT,
    RETENTION_SELF_WEIGHT,
)

MATCHES = [
    ("890adfc4-92d1-4055-a251-d664a847ba48", "away"),
    ("79ed9bb6-7c3d-41a6-bd0e-4b7b496bae9d", "away"),
    ("9f2616b3-2e6c-4fe5-9c82-211bf6f6c10b", "away"),
    ("1cdb70c3-b8f1-4377-a013-54d7abab1976", "home"),
    ("3c91cebb-3f73-4def-95cc-0783bf1cdcb6", "home"),
    ("c19234dd-6bd4-4441-996c-2718dd1466cf", "home"),
]
HALF_L, HALF_W = 7.0, 4.5
MARGIN = 0.8
RECEIVER_DELAY = 1.2
STRICT_HORIZONS = (1.2, 2.0)


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def unit(dx, dy):
    n = math.hypot(dx, dy)
    return (0.0, 0.0) if n < 1e-9 else (dx / n, dy / n)


def frame_at(frames_by_t, times, t):
    # nearest frame time
    lo, hi = 0, len(times) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if times[mid] < t:
            lo = mid + 1
        else:
            hi = mid
    cand = [times[lo]]
    if lo > 0:
        cand.append(times[lo - 1])
    best = min(cand, key=lambda x: abs(x - t))
    return frames_by_t[best]


def robots_xy(frame, side):
    out = []
    for r in frame.get("robots") or []:
        if r.get("side") != side:
            continue
        p = r.get("basePosition") or []
        if len(p) >= 2:
            out.append((float(p[0]), float(p[1])))
    return out


def nearest_dist(point, xs):
    if not xs:
        return None
    return min(math.hypot(px - point[0], py - point[1]) for px, py in xs)


def lane_clear(ball, target, opps):
    """min distance from opponents to the kick lane (sampled 40/70/100%)."""
    if not opps:
        return 6.0
    best = 6.0
    for frac in (0.4, 0.7, 1.0):
        p = (ball[0] + (target[0] - ball[0]) * frac, ball[1] + (target[1] - ball[1]) * frac)
        d = nearest_dist(p, opps)
        if d is not None:
            best = min(best, d)
    return min(best, 6.0)


def v46_target(ball, goal):
    ux, uy = unit(goal[0] - ball[0], goal[1] - ball[1])
    return (clamp(ball[0] + ux * PROGRESS_AHEAD_M, -HALF_L + MARGIN, HALF_L - MARGIN),
            clamp(ball[1] + uy * PROGRESS_AHEAD_M, -HALF_W + MARGIN, HALF_W - MARGIN))


def v418_target(ball, goal, kicker, opps, radii=None):
    gx, gy = goal
    ux, uy = unit(gx - ball[0], gy - ball[1])
    base_ang = math.atan2(uy, ux)
    best = None
    lim = int(round(RETENTION_KICK_ANGLE_DEG))
    step = int(round(RETENTION_KICK_ANGLE_STEP_DEG))
    for deg in range(-lim, lim + 1, step):
        ang = base_ang + math.radians(deg)
        for r in (radii or RETENTION_KICK_RADII_M):
            tx = ball[0] + math.cos(ang) * r
            ty = ball[1] + math.sin(ang) * r
            if abs(tx) > HALF_L - MARGIN or abs(ty) > HALF_W - MARGIN:
                continue
            if tx < ball[0] + RETENTION_MIN_FORWARD_M:
                continue
            opp_clear = min(nearest_dist((tx, ty), opps) or 6.0, 6.0)
            lane = lane_clear(ball, (tx, ty), opps)
            self_d = math.hypot(tx - kicker[0], ty - kicker[1])
            score = RETENTION_OPP_WEIGHT * opp_clear + RETENTION_LANE_WEIGHT * lane - RETENTION_SELF_WEIGHT * self_d
            if best is None or score > best[0]:
                power = clamp(RETENTION_KICK_POWER_BASE + RETENTION_KICK_POWER_PER_M * r,
                              RETENTION_KICK_POWER_BASE, RETENTION_KICK_POWER_MAX)
                best = (score, (tx, ty), power)
    return best


def evaluate(uuid: str, our_side: str, matches_dir: Path, radii=None) -> dict:
    manifest = load_manifest(uuid, matches_dir)
    frames = load_frames(uuid, manifest, matches_dir)
    if not frames:
        return {"uuid": uuid, "error": "no frames"}
    frames = sorted(frames, key=lambda f: f["time"])
    times = [f["time"] for f in frames]
    fb = {f["time"]: f for f in frames}
    sign = 1.0 if our_side == "home" else -1.0
    goal = (HALF_L * 1.0, 0.0)

    events = [e for e in manifest.get("events") or [] if e.get("type") == "ball_touch"]
    rows = []
    for ev in events:
        actor = ev.get("actor") or {}
        if actor.get("side") != our_side:
            continue
        t = float(ev.get("simTime") or ev.get("t") or 0.0)
        f0 = frame_at(fb, times, t)
        ball_w = (f0.get("ball") or {}).get("position") or []
        if len(ball_w) < 2:
            continue
        ball = (sign * float(ball_w[0]), sign * float(ball_w[1]))
        if not (abs(ball[0]) <= HALF_L and abs(ball[1]) <= HALF_W):
            continue
        d_goal = math.hypot(goal[0] - ball[0], goal[1] - ball[1])
        if d_goal <= PROGRESS_AHEAD_M:
            continue  # v4.6 would shoot/reach directly, not a long push
        ours_now = [(sign * x, sign * y) for x, y in robots_xy(f0, our_side)]
        opps_now = [(sign * x, sign * y) for x, y in robots_xy(f0, "away" if our_side == "home" else "home")]
        kicker = None
        rid = actor.get("robotName")
        for r in f0.get("robots") or []:
            if r.get("name") == rid:
                p = r.get("basePosition") or []
                if len(p) >= 2:
                    kicker = (sign * float(p[0]), sign * float(p[1]))
        if kicker is None:
            kicker = ball

        t46 = v46_target(ball, goal)
        ret = v418_target(ball, goal, kicker, opps_now, radii)
        t418 = ret[1] if ret else t46

        f1 = frame_at(fb, times, t + RECEIVER_DELAY)
        ours_l = [(sign * x, sign * y) for x, y in robots_xy(f1, our_side)]
        opps_l = [(sign * x, sign * y) for x, y in robots_xy(f1, "away" if our_side == "home" else "home")]
        # exclude the kicker from "receivers" (use its future position if visible)
        kicker_f = None
        for r in f1.get("robots") or []:
            if r.get("name") == rid:
                p = r.get("basePosition") or []
                if len(p) >= 2:
                    kicker_f = (sign * float(p[0]), sign * float(p[1]))
        recv = [p for p in ours_l if kicker_f is None or math.hypot(p[0] - kicker_f[0], p[1] - kicker_f[1]) > 0.3]

        row = {"t": t, "d_goal": d_goal,
               "d46": (nearest_dist(t46, recv), nearest_dist(t46, opps_l)),
               "d418": (nearest_dist(t418, recv), nearest_dist(t418, opps_l)),
               "target46": t46, "target418": t418}
        # strict: our robot must be closer at every horizon (1.2s / 2.0s)
        strict = {}
        for variant, target in (("d46", t46), ("d418", t418)):
            ok = True
            for hz in STRICT_HORIZONS:
                fh = frame_at(fb, times, t + hz)
                ours_h = [(sign * x, sign * y) for x, y in robots_xy(fh, our_side)]
                opps_h = [(sign * x, sign * y) for x, y in robots_xy(fh, "away" if our_side == "home" else "home")]
                kfh = None
                for r in fh.get("robots") or []:
                    if r.get("name") == rid:
                        pp = r.get("basePosition") or []
                        if len(pp) >= 2:
                            kfh = (sign * float(pp[0]), sign * float(pp[1]))
                recv_h = [p for p in ours_h if kfh is None or math.hypot(p[0] - kfh[0], p[1] - kfh[1]) > 0.3]
                du, do = nearest_dist(target, recv_h), nearest_dist(target, opps_h)
                if not (du is not None and do is not None and du < do):
                    ok = False
                    break
            strict[variant] = ok
        row["strict46"] = strict["d46"]
        row["strict418"] = strict["d418"]
        rows.append(row)
    n = len(rows)
    def agg(key):
        win = sum(1 for r in rows if r[key][0] is not None and r[key][1] is not None and r[key][0] < r[key][1])
        our = [r[key][0] for r in rows if r[key][0] is not None]
        opp = [r[key][1] for r in rows if r[key][1] is not None]
        strict_win = None
        if key == "d46":
            strict_win = sum(1 for r in rows if r.get("strict46"))
        elif key == "d418":
            strict_win = sum(1 for r in rows if r.get("strict418"))
        return {"n": n, "winnable": win, "winnable_pct": round(100.0 * win / n, 1) if n else None,
                "strict_winnable": strict_win,
                "strict_pct": round(100.0 * strict_win / n, 1) if (n and strict_win is not None) else None,
                "our_med": round(statistics.median(our), 2) if our else None,
                "opp_med": round(statistics.median(opp), 2) if opp else None}
    return {"uuid": uuid, "our_side": our_side, "n": n, "v46": agg("d46"), "v418": agg("d418"), "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--matches-dir", default="/tmp/official")
    ap.add_argument("--out", default="docs/kb/reviews/retention-landing-eval.md")
    ap.add_argument("--json-out", default="/tmp/retention_landing_eval.json")
    ap.add_argument("--sweep", action="store_true", help="sweep retention radius sets")
    args = ap.parse_args()
    md = Path(args.matches_dir)
    if args.sweep:
        sets = [
            ("current 2.2/3.2/4.2", (2.2, 3.2, 4.2)),
            ("near 1.8/2.6", (1.8, 2.6)),
            ("near2 1.8/2.6/3.4", (1.8, 2.6, 3.4)),
            ("mid 2.0/3.0", (2.0, 3.0)),
            ("mid2 2.0/3.0/4.0", (2.0, 3.0, 4.0)),
            ("wide 2.2/3.2/4.2/5.2", (2.2, 3.2, 4.2, 5.2)),
        ]
        print("| radii set | lenient win | strict win |")
        print("|---|---|---|")
        for name, radii in sets:
            n = l = st = 0
            for uuid, side in MATCHES:
                try:
                    r = evaluate(uuid, side, md, radii)
                except Exception:
                    continue
                n += r["n"]
                l += r["v418"]["winnable"]
                st += r["v418"]["strict_winnable"] or 0
            print(f"| {name} | {l}/{n} ({100.0*l/n:.1f}%) | {st}/{n} ({100.0*st/n:.1f}%) |")
        return
    results = []
    for uuid, side in MATCHES:
        try:
            results.append(evaluate(uuid, side, md))
        except Exception as exc:  # noqa: BLE001
            results.append({"uuid": uuid, "error": str(exc)})
            print(f"[warn] {uuid[:8]}: {exc}")
    ok = [r for r in results if "error" not in r]
    tot = {"n": sum(r["n"] for r in ok),
           "v46_win": sum(r["v46"]["winnable"] for r in ok),
           "v418_win": sum(r["v418"]["winnable"] for r in ok)}
    lines = ["# 落点离线评估：v4.6 盲推 vs v4.18 retention", "",
             "对每次我方触球（球距对方门 > 3.0m）取当时球/机器人位置，计算两版计划的落点，",
             "再看 1.2s 后**真实历史位置**上：我方队友（除触球者）最近距离 vs 对方最近距离，",
             "`winnable` = 我方更近（即落点更可能被我们接到）。", "",
             "| 场次 | 样本 | v4.6 winnable | v4.18 winnable | 变化 |", "|---|---|---|---|---|"]
    for r in results:
        if "error" in r:
            lines.append(f"| {r['uuid'][:8]} | - | - | - | {r['error']} |")
            continue
        f = lambda x: "-" if x is None else f"{x}%"
        delta = (r["v418"]["winnable_pct"] or 0) - (r["v46"]["winnable_pct"] or 0)
        lines.append(f"| {r['uuid'][:8]}({r['our_side']}) | {r['n']} | "
                     f"{r['v46']['winnable']}/{r['n']} ({f(r['v46']['winnable_pct'])}) | "
                     f"{r['v418']['winnable']}/{r['n']} ({f(r['v418']['winnable_pct'])}) | {delta:+.1f}pp |")
    if tot["n"]:
        lines += ["", f"**合计**：v4.6 {tot['v46_win']}/{tot['n']} = "
                      f"{100.0*tot['v46_win']/tot['n']:.1f}% → v4.18 {tot['v418_win']}/{tot['n']} = "
                      f"{100.0*tot['v418_win']/tot['n']:.1f}%", ""]
    else:
        lines += ["", "**合计**：n=0（无符合条件的远距离触球）", ""]
    Path(args.out).write_text("\n".join(lines) + "\n")
    Path(args.json_out).write_text(json.dumps(results, indent=2, ensure_ascii=False))
    print("\n".join(lines))
    print(f"[retention_landing_eval] -> {args.out}")


if __name__ == "__main__":
    main()
