#!/usr/bin/env python3
"""Compute per-match objective metrics for our official 3v3 matches.

Works on the archives produced by ``tools/official_round_watch.py``
(``<uuid>.json`` = match detail, ``<uuid>-manifest.json`` + ``<uuid>-segments/``
= replay).  No login needed; purely public data.

Metrics per match:
  * score for/against, result
  * our penalties by rule id, opponent penalties
  * goal-line discipline (proxy): our robot nearest to our own goal (usually the
    keeper) beyond / at the goal line, max depth, median gap to the ball
  * defensive access: frames with ball in our third where nearest of our
    players is > 2.5 m (i.e. nobody is pressing the ball)
  * restart count by setPlay type (from replay events)

Usage:
  python3 tools/official_metrics.py --dir /tmp/official --json /tmp/official_metrics.json
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import math
import os
import statistics
import sys


def load_json(path: str):
    with open(path) as f:
        return json.load(f)


def load_frames(manifest: dict, base_dir: str):
    segs = manifest.get("segments") or []
    for seg in segs:
        p = seg.get("path") or seg.get("url")
        if not p:
            continue
        fp = os.path.join(base_dir, os.path.basename(p))
        if not os.path.exists(fp):
            continue
        with gzip.open(fp, "rt") as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)


def metrics(detail: dict, manifest: dict, base_dir: str) -> dict:
    data = detail.get("data") or detail
    home = data.get("home_team") or {}
    away = data.get("away_team") or {}
    our_home = (home.get("name") == "Robot妙妙屋")
    ours = "home" if our_home else "away"
    gf = data.get("home_score") if our_home else data.get("away_score")
    ga = data.get("away_score") if our_home else data.get("home_score")
    our_goal_x = -7.0 if our_home else 7.0

    # events / penalties / restarts
    events = manifest.get("events") or []
    pen_our: dict[str, int] = {}
    pen_opp = 0
    restarts: dict[str, int] = {}
    for ev in events:
        etype = ev.get("type")
        actor = ev.get("actor") or {}
        side = actor.get("side")
        ev_sub = (ev.get("evidence") or {}).get("subRuleId") or (ev.get("evidence") or {}).get("ruleId") or ""
        if etype == "penalty":
            if side == ours:
                pen_our[str(ev_sub)] = pen_our.get(str(ev_sub), 0) + 1
            else:
                pen_opp += 1
        if etype and etype.endswith("_setup"):
            restarts[etype] = restarts.get(etype, 0) + 1

    # ---- touch outcomes (keep the same convention as tools/out_cost_audit.py) ----
    touches = sorted(
        (float(e.get("simTime") or 0.0), e)
        for e in events if e.get("type") == "ball_touch"
    )
    setup_events = [(float(e.get("simTime") or 0.0), e)
                    for e in events if str(e.get("type", "")).endswith("_setup")]
    our_touches = lost_touches = retained_touches = gave_restart_touches = dead_touches = 0
    for idx, (t, ev) in enumerate(touches):
        if (ev.get("actor") or {}).get("side") != ours:
            continue
        our_touches += 1
        restart = next(
            (se for st, se in setup_events
             if t < st <= t + 4.0 and (se.get("actor") or {}).get("side") not in (None, ours)),
            None,
        )
        if restart is not None:
            gave_restart_touches += 1
            continue
        nxt = next(
            ((nt, ne) for nt, ne in touches if t + 0.05 < nt <= t + 5.0),
            None,
        )
        if nxt is None:
            dead_touches += 1
        elif (nxt[1].get("actor") or {}).get("side") == ours:
            retained_touches += 1
        else:
            lost_touches += 1

    keeper_depths = []
    keeper_gaps = []
    no_press_frames = 0
    frames = 0
    own3 = mid3 = opp3 = 0
    keeper_behind_frames = 0
    keeper_strict_behind = 0
    for fr in load_frames(manifest, base_dir):
        frames += 1
        ball = (fr.get("ball") or {}).get("position")
        robots = fr.get("robots") or []
        ours_r = [(r.get("playerNumber"), r.get("basePosition")) for r in robots if r.get("side") == ours]
        if ball:
            bx = ball[0] if our_home else -ball[0]
            if bx > 7.0 / 3.0:
                opp3 += 1
            elif bx < -7.0 / 3.0:
                own3 += 1
            else:
                mid3 += 1
        if not ball or len(ours_r) < 3:
            continue
        keeper = min(ours_r, key=lambda t: math.hypot(t[1][0] - our_goal_x, t[1][1]))
        kx, ky = keeper[1][0], keeper[1][1]
        depth = (our_goal_x - kx) if our_home else (kx - our_goal_x)  # >0 means behind line
        keeper_depths.append(depth)
        if depth > -0.05:
            keeper_behind_frames += 1
        if depth > 0.02:
            keeper_strict_behind += 1
        keeper_gaps.append(math.hypot(kx - ball[0], ky - ball[1]))
        # ball in our third?
        bx = ball[0]
        in_our_third = (bx < -7.0 / 3.0) if our_home else (bx > 7.0 / 3.0)
        if in_our_third:
            dmin = min(math.hypot(p[0] - ball[0], p[1] - ball[1]) for _, p in ours_r)
            if dmin > 2.5:
                no_press_frames += 1
    detail_finished = (data.get("result") or {}).get("finished_at")
    return {
        "uuid": manifest.get("matchId") or "",
        "created_at": data.get("created_at"),
        # 官方轮次会提前建赛(created_at 早于 ship 时间),A/B 窗口必须用完赛时间。
        "finished_at": detail_finished
        or data.get("finished_at")
        or data.get("created_at"),
        "ours": ours,
        "gf": gf, "ga": ga,
        "result": "W" if (gf or 0) > (ga or 0) else ("D" if gf == ga else "L"),
        "our_penalties": pen_our, "opp_penalties": pen_opp,
        "restarts": restarts,
        "frames": frames,
        "nearest_goal_robot_max_depth_m": round(max(keeper_depths), 3) if keeper_depths else None,
        "nearest_goal_robot_at_line_frames": keeper_behind_frames,
        "nearest_goal_robot_behind_line_frames": keeper_strict_behind,
        "keeper_median_ball_gap": round(statistics.median(keeper_gaps), 2) if keeper_gaps else None,
        # alias kept for official_ab_report.py 的历史字段名
        "nearest_goal_robot_median_ball_gap_m": round(statistics.median(keeper_gaps), 2) if keeper_gaps else None,
        "our_third_no_press_frames": no_press_frames,
        "ball_own_third_pct": round(100.0 * own3 / frames, 1) if frames else None,
        "ball_mid_third_pct": round(100.0 * mid3 / frames, 1) if frames else None,
        "ball_opp_third_pct": round(100.0 * opp3 / frames, 1) if frames else None,
        "our_touches": our_touches,
        "retained_touches": retained_touches,
        "lost_touches": lost_touches,
        "gave_restart_touches": gave_restart_touches,
        "dead_touches": dead_touches,
        "retained_per_touch": round(100.0 * retained_touches / our_touches, 1) if our_touches else None,
        "lost_per_touch": round(100.0 * lost_touches / our_touches, 1) if our_touches else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    rows = []
    for detail_path in sorted(glob.glob(os.path.join(a.dir, "*-manifest.json"))):
        pass
    for detail_path in sorted(glob.glob(os.path.join(a.dir, "*.json"))):
        name = os.path.basename(detail_path)
        if name.endswith("-manifest.json") or name in ("test.json",):
            continue
        uuid = name[:-5]
        manifest_path = os.path.join(a.dir, f"{uuid}-manifest.json")
        seg_dir = os.path.join(a.dir, f"{uuid}-segments")
        if not os.path.exists(manifest_path):
            continue
        data = load_json(detail_path)
        if not data.get("realtime_replay"):
            continue
        try:
            row = metrics(load_json(detail_path), load_json(manifest_path), seg_dir)
        except Exception as exc:  # noqa: BLE001
            print(f"skip {uuid}: {exc}", file=sys.stderr)
            continue
        rows.append(row)
        print(f"{row['uuid'][:8]} {row['ours']:>4} {row['gf']}:{row['ga']} {row['result']} "
              f"pen_our={sum(row['our_penalties'].values())} pen_opp={row['opp_penalties']} "
              f"keeper_depth={row['nearest_goal_robot_max_depth_m']} behind={row['nearest_goal_robot_at_line_frames']} "
              f"median_gap={row['keeper_median_ball_gap']} no_press={row['our_third_no_press_frames']}/{row['frames']} "
              f"territory(own/mid/opp)={row.get('ball_own_third_pct')}/{row.get('ball_mid_third_pct')}/{row.get('ball_opp_third_pct')}")
    if a.json:
        json.dump(rows, open(a.json, "w"), ensure_ascii=False, indent=1)
        print(f"[official_metrics] -> {a.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
