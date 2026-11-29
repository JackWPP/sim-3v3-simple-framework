#!/usr/bin/env python3
"""Behavioural failure-rate audit: compare our team with leaderboard teams.

Unlike the touch/kick micro metrics (which do not separate us from top players),
this tool measures *decision-level* failure rates per 10 simulated minutes:

  A. missed_easy_loose : ball loose, our nearest <= 1.5 m at episode start,
                         yet no our touch within 3 s before any opponent touch
  B. restart_giveaway  : our set-play first touch, opponent touches within 3 s
  C. opp_third_out     : our touches in opponent third ending out of play (goal
                         line / touchline / corner)  -- waste in the box
  D. own_third_turnover: our touches in own third ending as opponent next touch
                         within 3 s
  E. exposed_frames    : % frames with ball in our defensive third and < 2 of
                         our robots (keeper excluded) within 3 m of the ball
  F. keeper_late_goal  : conceded goals where keeper lateral gap > 0.8 m at the
                         moment the ball crosses the goal line

CAVEAT: computes per match and aggregates; reads <uuid>.json (detail),
<uuid>-manifest.json, <uuid>-segments/ from an archive dir.

Usage:
  python3 tools/decision_audit.py --dir /tmp/official --team-name "Robot妙妙屋" [--json out]
  python3 tools/decision_audit.py --dir /tmp/bench --team-name "青狐"
"""
from __future__ import annotations

import argparse
import bisect
import gzip
import json
import math
import statistics
from pathlib import Path

GOAL_HALF_W = 1.3  # goal mouth half width ~1.3 (2.6 / 2)


def load_archive(d: Path):
    for man_p in sorted(d.glob("*-manifest.json")):
        uuid = man_p.name[: -len("-manifest.json")]
        det_p = d / f"{uuid}.json"
        seg = d / f"{uuid}-segments"
        if not det_p.exists() or not seg.exists():
            continue
        detail = json.loads(det_p.read_text())
        detail = detail.get("data") or detail
        yield uuid, detail, json.loads(man_p.read_text()), seg


def frames_of(manifest, seg_dir):
    for s in manifest.get("segments") or []:
        fp = seg_dir / Path(s.get("path") or "").name
        if not fp.exists():
            continue
        with gzip.open(fp, "rt") as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)


def side_of(detail, name):
    h = (detail.get("home_team") or {}).get("name")
    a = (detail.get("away_team") or {}).get("name")
    if name == h:
        return "home"
    if name == a:
        return "away"
    return None


def audit(uuid, detail, manifest, seg_dir, team_name):
    side = side_of(detail, team_name)
    if side is None:
        return None
    our_no = 1 if side == "home" else 2
    our_goal_x = -7.0 if side == "home" else 7.0
    opp_goal_x = 7.0 if side == "home" else -7.0

    touches = sorted(
        (float(e.get("simTime") or 0), (e.get("actor") or {}).get("side"), (e.get("actor") or {}).get("robotName"))
        for e in (manifest.get("events") or [])
        if e.get("type") == "ball_touch"
    )
    goals = sorted(
        (
            float(e.get("simTime") or 0),
            (e.get("actor") or {}).get("side"),
        )
        for e in (manifest.get("events") or [])
        if e.get("type") == "goal"
    )
    t_list = [t for t, _, _ in touches]

    # frame index
    fr = []
    for f in frames_of(manifest, seg_dir):
        t = f.get("time")
        ball = f.get("ball") or {}
        bp = ball.get("position") or ball.get("pos")
        if t is None or not bp:
            continue
        robots = {}
        for rb in f.get("robots") or []:
            p = rb.get("basePosition") or rb.get("position")
            if p:
                robots[rb.get("name")] = (float(p[0]), float(p[1]), rb.get("teamNumber"))
        fr.append((float(t), (float(bp[0]), float(bp[1])), robots))
    fr.sort(key=lambda x: x[0])
    ft = [x[0] for x in fr]

    def nearest_frame(t):
        i = bisect.bisect_left(ft, t)
        best = None
        for j in (i - 1, i):
            if 0 <= j < len(fr):
                c = fr[j]
                if best is None or abs(c[0] - t) < abs(best[0] - t):
                    best = c
        return best

    # A. missed easy loose balls
    missed = 0
    prev = None
    in_ep = False
    for t, bp, robots in fr:
        spd = None
        if prev is not None:
            dt = t - prev[0]
            if dt > 1e-6:
                spd = math.hypot(bp[0] - prev[1][0], bp[1] - prev[1][1]) / dt
        prev = (t, bp)
        ours = [math.hypot(bp[0] - v[0], bp[1] - v[1]) for v in robots.values() if v[2] == our_no]
        opps = [math.hypot(bp[0] - v[0], bp[1] - v[1]) for v in robots.values() if v[2] != our_no]
        if not ours or not opps:
            continue
        loose = (spd is None or spd < 0.6) and min(ours) > 0.5 and min(opps) > 0.5
        if loose and not in_ep:
            in_ep = True
            if min(ours) <= 1.5:
                nxt = [(tt, sd) for tt, sd, _ in touches if t <= tt <= t + 3.0]
                if nxt and nxt[0][1] != side:
                    missed += 1
        elif not loose:
            in_ep = False

    # B. restart giveaways: our touch immediately after a setup event, opponent within 3s
    setup_side = []
    for e in manifest.get("events") or []:
        typ = e.get("type") or ""
        if typ.endswith("_setup"):
            a = (e.get("actor") or {})
            setup_side.append((float(e.get("simTime") or 0), a.get("side")))
    restart_giveaway = 0
    restart_total = 0
    for st, sside in setup_side:
        if sside != side:
            continue
        first = next(((tt, sd) for tt, sd, _ in touches if tt > st), None)
        if not first or first[1] != side:
            continue
        restart_total += 1
        nt = next(((tt, sd) for tt, sd, _ in touches if tt > first[0] + 0.05), None)
        if nt and nt[1] != side and nt[0] - first[0] <= 3.0:
            restart_giveaway += 1

    # C/D: our touches outcomes by zone
    opp_third_out = 0
    own_third_turnover = 0
    our_touch_points = []
    for t, sd, rb in touches:
        if sd != side:
            continue
        nf = nearest_frame(t)
        if nf is None:
            continue
        bx, by = nf[1]
        our_touch_points.append((t, bx, by))
        # zone by x relative to our side (home: opp third x>2.33)
        if side == "home":
            in_opp_third = bx > 7 / 3
            in_own_third = bx < -7 / 3
        else:
            in_opp_third = bx < -7 / 3
            in_own_third = bx > 7 / 3
        nt = next(((tt, sd2) for tt, sd2, _ in touches if tt > t + 0.05), None)
        if not nt:
            continue
        if in_opp_third and nt[1] != side:
            dt = nt[0] - t
            if dt <= 3.0:
                opp_third_out += 1
        if in_own_third and nt[1] != side and nt[0] - t <= 3.0:
            own_third_turnover += 1

    # E. exposed frames
    exposed = 0
    total_play = 0
    for t, bp, robots in fr:
        if side == "home":
            in_our_third = bp[0] < -7 / 3
        else:
            in_our_third = bp[0] > 7 / 3
        if not in_our_third:
            continue
        total_play += 1
        ours = [(math.hypot(bp[0] - v[0], bp[1] - v[1]), v[0]) for v in robots.values() if v[2] == our_no]
        # keeper = our robot closest to our own goal
        if not ours:
            continue
        keeper = min(ours, key=lambda d: abs(d[1] - our_goal_x))
        field_ours = [d for d in ours if d is not keeper]
        if sum(1 for d, _ in field_ours if d <= 3.0) < 2:
            exposed += 1

    # F. keeper late goals
    keeper_late = 0
    for gt, gside in goals:
        if gside == side:
            continue
        nf = nearest_frame(gt)
        if nf is None:
            continue
        bx, by = nf[1]
        ours = [(math.hypot(bx - v[0], by - v[1]), v[0], v[1]) for v in nf[2].values() if v[2] == our_no]
        if not ours:
            continue
        keeper = min(ours, key=lambda d: abs(d[1] - our_goal_x))
        if abs(keeper[2] - 0.0) > 0.8 and abs(keeper[2]) < 2.5:
            keeper_late += 1

    return {
        "uuid": uuid,
        "our_side": side,
        "duration_s": round(ft[-1] if ft else 0, 1),
        "missed_easy_loose": missed,
        "restart_total": restart_total,
        "restart_giveaway": restart_giveaway,
        "opp_third_out": opp_third_out,
        "opp_third_out_per10": round(opp_third_out / max(ft[-1] / 600.0, 1e-6), 2) if ft else None,
        "own_third_turnover": own_third_turnover,
        "own_third_turnover_per10": round(own_third_turnover / max(ft[-1] / 600.0, 1e-6), 2) if ft else None,
        "exposed_pct": round(100.0 * exposed / total_play, 1) if total_play else None,
        "keeper_late_goals": keeper_late,
        "goals_against": sum(1 for _, s in goals if s != side),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--team-name", default="Robot妙妙屋")
    ap.add_argument("--json", default="")
    ap.add_argument("--md", default="")
    a = ap.parse_args()
    rows = []
    for uuid, detail, man, seg in load_archive(Path(a.dir)):
        r = audit(uuid, detail, man, seg, a.team_name)
        if r:
            rows.append(r)
            print(
                f"{uuid[:8]} {r['our_side']:4s} missed_loose={r['missed_easy_loose']:2d} "
                f"restart_gv={r['restart_giveaway']}/{r['restart_total']} "
                f"opp3_out={r['opp_third_out']} own3_turn={r['own_third_turnover']} "
                f"exposed={r['exposed_pct']}% keeper_late={r['keeper_late_goals']} ga={r['goals_against']}"
            )
    if not rows:
        print("no archives")
        return
    n = len(rows)
    agg = {
        "matches": n,
        "missed_easy_loose_pm": round(sum(r["missed_easy_loose"] for r in rows) / n, 2),
        "restart_giveaway_pct": round(
            100.0 * sum(r["restart_giveaway"] for r in rows) / max(sum(r["restart_total"] for r in rows), 1), 1
        ),
        "opp_third_out_pm": round(sum(r["opp_third_out"] for r in rows) / n, 2),
        "own_third_turnover_pm": round(sum(r["own_third_turnover"] for r in rows) / n, 2),
        "exposed_pct": round(statistics.median([r["exposed_pct"] for r in rows if r["exposed_pct"] is not None]), 1),
        "keeper_late_goals_pm": round(sum(r["keeper_late_goals"] for r in rows) / n, 2),
        "goals_against_pm": round(sum(r["goals_against"] for r in rows) / n, 2),
    }
    print("AGG", json.dumps(agg, ensure_ascii=False))
    if a.json:
        Path(a.json).write_text(json.dumps({"rows": rows, "agg": agg}, ensure_ascii=False, indent=1))
        print("->", a.json)
    if a.md:
        lines = [f"# 决策级失误率 audit — {a.team_name}", "", "| 指标 | per match |", "|---|---|"]
        for k, v in agg.items():
            lines.append(f"| {k} | {v} |")
        Path(a.md).write_text("\n".join(lines) + "\n")
        print("->", a.md)


if __name__ == "__main__":
    main()
