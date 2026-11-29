#!/usr/bin/env python3
"""Audit our own ball touches in official 3v3 matches.

Input: archives from ``tools/official_round_watch.py`` (``<uuid>.json`` match
detail, ``<uuid>-manifest.json`` + ``<uuid>-segments/`` replay).
No login needed.

For every ``ball_touch`` event of our team it reports:
  * ball position at the touch, distance to the opponent goal
  * ball speed right after the touch (shot vs push/pass proxy)
  * outcome within 4 s: goal for us, out of play, retained by us,
    lost to opponent, or still loose

It then aggregates by field third (own / middle / opponent) and prints a
markdown table, so we can see whether our touches actually create danger.

Usage:
  python3 tools/official_touch_audit.py --dir /tmp/official \
      --json /tmp/official_touch_audit.json --md docs/kb/reviews/official-attack-audit.md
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

OUR_TEAM_NAME = "Robot妙妙屋"
GOAL_X = 7.0          # field half length in replay coordinates
WINDOW_S = 4.0        # outcome window after a touch
SHOT_SPEED = 3.5      # m/s, ball speed right after touch counting as shot


def load_json(path):
    with open(path) as f:
        return json.load(f)


def load_frames(manifest, base_dir):
    for seg in manifest.get("segments") or []:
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


def frame_ball(frame):
    ball = frame.get("ball") or {}
    pos = ball.get("position") or ball.get("pos")
    if not pos:
        return None
    return (float(pos[0]), float(pos[1]))


def build_frame_index(frames):
    """Return sorted list of (time, ball_x, ball_y)."""
    rows = []
    for fr in frames:
        t = fr.get("time")
        p = frame_ball(fr)
        if t is None or p is None:
            continue
        rows.append((float(t), p[0], p[1]))
    rows.sort()
    return rows


def ball_at(rows, t):
    """Nearest ball position in time."""
    if not rows:
        return None
    lo, hi = 0, len(rows) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if rows[mid][0] < t:
            lo = mid + 1
        else:
            hi = mid
    cand = [rows[i] for i in (lo - 1, lo) if 0 <= i < len(rows)]
    return min(cand, key=lambda r: abs(r[0] - t))


def ball_speed_after(rows, t, span=0.45):
    pts = [r for r in rows if t <= r[0] <= t + span]
    if len(pts) < 2:
        return 0.0
    v = []
    for a, b in zip(pts, pts[1:]):
        dt = b[0] - a[0]
        if dt <= 0:
            continue
        v.append(math.hypot(b[1] - a[1], b[2] - a[2]) / dt)
    return max(v) if v else 0.0


def audit_match(detail, manifest, base_dir):
    data = detail.get("data") or detail
    home = (data.get("home_team") or {}).get("name")
    our_home = home == OUR_TEAM_NAME
    ours = "home" if our_home else "away"
    attack_x = GOAL_X if our_home else -GOAL_X

    rows = build_frame_index(load_frames(manifest, base_dir))
    events = sorted(manifest.get("events") or [], key=lambda e: e.get("simTime") or 0.0)

    touches = []
    for ev in events:
        if ev.get("type") != "ball_touch":
            continue
        actor = ev.get("actor") or {}
        if actor.get("side") != ours:
            continue
        t = float(ev.get("simTime") or 0.0)
        pos = ball_at(rows, t)
        if pos is None:
            continue
        bx, by = pos[1], pos[2]
        d_goal = math.hypot(attack_x - bx, by)
        spd = ball_speed_after(rows, t)

        # outcome scan
        outcome = "loose"
        for nxt in events:
            tn = float(nxt.get("simTime") or 0.0)
            if tn <= t + 1e-6:
                continue
            if tn > t + WINDOW_S:
                break
            etype = nxt.get("type")
            nactor = (nxt.get("actor") or {}).get("side")
            if etype == "goal" and nactor == ours:
                outcome = "goal"
                break
            if etype in ("goal_kick_setup", "throw_in_setup", "corner_kick_setup"):
                if nactor != ours:
                    outcome = {"goal_kick_setup": "out_goal_line",
                               "throw_in_setup": "out_touchline",
                               "corner_kick_setup": "out_corner"}[etype]
                else:
                    outcome = "out_forced"
                break
            if etype == "ball_touch":
                if nactor == ours:
                    outcome = "retained"
                else:
                    outcome = "lost"
                break
            if etype == "goal":
                outcome = "conceded"
                break

        touches.append({
            "t": round(t, 2),
            "x": round(bx, 2), "y": round(by, 2),
            "d_goal": round(d_goal, 2),
            "speed": round(spd, 2),
            "shot": spd >= SHOT_SPEED,
            "outcome": outcome,
        })

    return {
        "match_id": data.get("matchId") or data.get("id"),
        "our_side": ours,
        "score": f'{data.get("home_score")}:{data.get("away_score")}',
        "touches": touches,
    }


def third_of(x, attack_x):
    """Map x to our own / middle / opponent third relative to attack direction."""
    if attack_x > 0:
        z = x
    else:
        z = -x
    if z < -GOAL_X / 3.0:
        return "own"
    if z > GOAL_X / 3.0:
        return "opp"
    return "mid"


def summarize(matches):
    tot = {"own": 0, "mid": 0, "opp": 0}
    shots = 0
    agg = {
        "own": {"n": 0, "goal": 0, "out": 0, "lost": 0, "retained": 0, "restart_ours": 0},
        "mid": {"n": 0, "goal": 0, "out": 0, "lost": 0, "retained": 0, "restart_ours": 0},
        "opp": {"n": 0, "goal": 0, "out": 0, "lost": 0, "retained": 0, "restart_ours": 0},
    }
    shot_rows = []
    for m in matches:
        for t in m["touches"]:
            z = third_of(t["x"], GOAL_X if m["our_side"] == "home" else -GOAL_X)
            tot[z] += 1
            agg[z]["n"] += 1
            k = t["outcome"]
            if k not in agg[z]:
                k = "out" if str(k).startswith("out_") else "lost"
            agg[z][k] = agg[z].get(k, 0) + 1
            if t["shot"]:
                shots += 1
                shot_rows.append(t)
    return tot, shots, agg, shot_rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--json", default="/tmp/official_touch_audit.json")
    ap.add_argument("--md", default="")
    args = ap.parse_args()

    uuids = sorted({os.path.basename(p)[:-len("-manifest.json")] for p in glob.glob(os.path.join(args.dir, "*-manifest.json"))})
    matches = []
    for u in uuids:
        detail_p = os.path.join(args.dir, u + ".json")
        manifest_p = os.path.join(args.dir, u + "-manifest.json")
        seg_dir = os.path.join(args.dir, u + "-segments")
        if not (os.path.exists(detail_p) and os.path.exists(manifest_p) and os.path.isdir(seg_dir)):
            print(f"[touch_audit] skip {u}: incomplete archive", file=sys.stderr)
            continue
        matches.append(audit_match(load_json(detail_p), load_json(manifest_p), seg_dir))

    tot, shots, agg, shot_rows = summarize(matches)
    out = {"matches": matches, "thirds": tot, "shots": shots, "agg": agg}
    with open(args.json, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"[touch_audit] {len(matches)} matches -> {args.json}")

    lines = ["# 官方赛进攻触球审计", ""]
    lines.append("数据源：官方 SWIFT 回放（我方 ball_touch 事件 + 10Hz 帧）；"
                 "shot 定义：触球后 0.45s 内球速 ≥3.5 m/s；outcome 窗口 4s。")
    lines.append("")
    lines.append("## 逐场")
    for m in matches:
        c = {}
        for t in m["touches"]:
            c[t["outcome"]] = c.get(t["outcome"], 0) + 1
        lines.append(f"- {m['match_id'][:8]} ({m['our_side']}, {m['score']}): "
                     f"触球 {len(m['touches'])}，射门代理 {sum(1 for t in m['touches'] if t['shot'])}，"
                     f"outcome {c}")
    lines.append("")
    lines.append("## 按区域聚合（我方视角：own/mid/opp）")
    lines.append("")
    lines.append("| 区域 | 触球 | 射门代理 | goal | out | lost | retained | restart_ours |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for z in ("own", "mid", "opp"):
        g = agg[z]
        lines.append(f"| {z} | {g['n']} | - | {g.get('goal',0)} | {g.get('out',0)} | "
                     f"{g.get('lost',0)} | {g.get('retained',0)} | {g.get('restart_ours',0)} |")
    lines.append("")
    if shot_rows:
        ds = sorted(r["d_goal"] for r in shot_rows)
        lines.append(f"## 射门代理样本（{len(shot_rows)} 次）：距门中位 {statistics.median(ds):.2f} m，"
                     f"p10 {ds[max(0, len(ds)//10)]:.2f} m，p90 {ds[min(len(ds)-1, 9*len(ds)//10)]:.2f} m")
        by = {}
        for r in shot_rows:
            by[r["outcome"]] = by.get(r["outcome"], 0) + 1
        lines.append(f"射门代理 outcome 分布：{by}")
        lines.append("")
    md = "\n".join(lines) + "\n"
    if args.md:
        with open(args.md, "w") as f:
            f.write(md)
        print(f"[touch_audit] md -> {args.md}")
    else:
        print(md)


if __name__ == "__main__":
    main()
