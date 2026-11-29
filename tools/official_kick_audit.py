#!/usr/bin/env python3
"""Audit our kick *attempts* in official 3v3 matches.

Why: replay ``ball_touch`` events are sparse, but replay frames carry
``commandIntents`` - the actual kick commands our strategy sent.  Comparing
kick sessions against ball touches reveals how often a kick attempt fails to
even touch the ball (approach / re-aim problems), which no metrics tool caught.

Input: archives from ``tools/official_round_watch.py``
(``<uuid>.json``, ``<uuid>-manifest.json``, ``<uuid>-segments/``).
No login needed.

Usage:
  python3 tools/official_kick_audit.py --dir /tmp/official \
      --json /tmp/official_kick_audit.json --md docs/kb/reviews/official-kick-audit.md
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import math
import os
import statistics

OUR_TEAM_NAME = "Robot妙妙屋"
TOUCH_MATCH_PRE_S = 0.30   # touch may be logged slightly before command
TOUCH_MATCH_POST_S = 1.20  # or shortly after the kick intent ends


def load(path):
    with open(path) as f:
        return json.load(f)


def iter_frames(manifest, base_dir):
    for seg in manifest.get("segments") or []:
        fp = os.path.join(base_dir, os.path.basename(seg.get("path") or ""))
        if not os.path.exists(fp):
            continue
        with gzip.open(fp, "rt") as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)


def team_numbers(manifest):
    """Return (our_team_number, home_number, away_number)."""
    home_no, away_no = 1, 2
    for fr in iter_frames(manifest, ""):  # noqa: F841  (teams only in first frames)
        break
    return home_no, away_no


def collect_kick_sessions(manifest, seg_dir):
    """Return (sessions, pos_by_time) where pos_by_time maps t -> (ball_xy, {robot: xy})."""
    sessions = {}
    frames_meta = []  # (t, ball_xy, {robot_name: (x, y, team_id)})
    for fr in iter_frames(manifest, seg_dir):
        t = fr.get("time")
        if t is None:
            continue
        ball = fr.get("ball") or {}
        bp = ball.get("position") or ball.get("pos")
        robots = {}
        for rb in fr.get("robots") or []:
            rbpos = rb.get("basePosition") or rb.get("position")
            if rbpos:
                robots[rb.get("name")] = (float(rbpos[0]), float(rbpos[1]), rb.get("teamNumber"))
        if bp:
            t_f = float(t)
            speed = None
            if frames_meta:
                pt, pbp = frames_meta[-1][0], frames_meta[-1][1]
                dt = t_f - pt
                if dt > 1e-6:
                    speed = math.hypot(float(bp[0]) - pbp[0], float(bp[1]) - pbp[1]) / dt
            frames_meta.append((t_f, (float(bp[0]), float(bp[1])), robots, speed))
        for rb in (fr.get("commandIntents") or {}).get("robots") or []:
            kick = rb.get("kick") or {}
            if not kick.get("active"):
                continue
            key = (rb.get("team_id"), rb.get("robot_name"), kick.get("session_id"))
            s = sessions.setdefault(key, {"t0": t, "powers": [], "dirs": []})
            s["t1"] = t
            s["powers"].append(float(kick.get("power") or 0.0))
            s["dirs"].append(float(kick.get("direction") or 0.0))
    frames_meta.sort(key=lambda f: f[0])

    def nearest_frame(t):
        import bisect
        xs = [f[0] for f in frames_meta]
        i = bisect.bisect_left(xs, t)
        cand = [frames_meta[j] for j in (i - 1, i) if 0 <= j < len(frames_meta)]
        return min(cand, key=lambda f: abs(f[0] - t)) if cand else None

    out = []
    for (team, robot, sid), s in sessions.items():
        fr = nearest_frame(s["t0"])
        d_start = None
        ball_speed_start = None
        if fr is not None:
            _, ball_xy, robots, bspd = fr
            ball_speed_start = bspd
            rb = robots.get(robot)
            if rb is not None:
                d_start = math.hypot(ball_xy[0] - rb[0], ball_xy[1] - rb[1])
        out.append({
            "team": team,
            "robot": robot,
            "session": sid,
            "t0": round(s["t0"], 2),
            "t1": round(s["t1"], 2),
            "dur": round(s["t1"] - s["t0"], 2),
            "power": round(statistics.median(s["powers"]) if s["powers"] else 0.0, 2),
            "d_start": round(d_start, 2) if d_start is not None else None,
            "ball_speed_start": round(ball_speed_start, 2) if ball_speed_start is not None else None,
        })
    out.sort(key=lambda r: r["t0"])
    return out


def touch_events(manifest):
    evs = [e for e in manifest.get("events") or [] if e.get("type") == "ball_touch"]
    evs.sort(key=lambda e: e.get("simTime") or 0.0)
    return [(float(e.get("simTime") or 0.0), (e.get("actor") or {}).get("side")) for e in evs]


def audit_match(detail, manifest, seg_dir):
    data = detail.get("data") or detail
    our_home = (data.get("home_team") or {}).get("name") == OUR_TEAM_NAME
    our_side = "home" if our_home else "away"
    our_team_no = 1 if our_home else 2

    sessions = collect_kick_sessions(manifest, seg_dir)
    touches = touch_events(manifest)
    our_touches = [t for t, s in touches if s == our_side]

    n_sess = n_match = 0
    unmatched_durs, matched_durs = [], []
    unmatched_d, matched_d = [], []
    unmatched_spd, matched_spd = [], []
    for s in sessions:
        if s["team"] != our_team_no:
            continue
        n_sess += 1
        hit = any(s["t0"] - TOUCH_MATCH_PRE_S <= t <= s["t1"] + TOUCH_MATCH_POST_S for t in our_touches)
        if hit:
            n_match += 1
            matched_durs.append(s["dur"])
            if s.get("d_start") is not None:
                matched_d.append(s["d_start"])
            if s.get("ball_speed_start") is not None:
                matched_spd.append(s["ball_speed_start"])
        else:
            unmatched_durs.append(s["dur"])
            if s.get("d_start") is not None:
                unmatched_d.append(s["d_start"])
            if s.get("ball_speed_start") is not None:
                unmatched_spd.append(s["ball_speed_start"])
    return {
        "match_id": data.get("matchId") or data.get("id"),
        "our_side": our_side,
        "score": f'{data.get("home_score")}:{data.get("away_score")}',
        "kick_sessions": n_sess,
        "touch_hits": sum(1 for s in sessions if s["team"] == our_team_no and s["robot"]),
        "matched": n_match,
        "our_touch_events": len(our_touches),
        "sessions": [s for s in sessions if s["team"] == our_team_no],
        "unmatched_med_dur": round(statistics.median(unmatched_durs), 2) if unmatched_durs else None,
        "matched_med_dur": round(statistics.median(matched_durs), 2) if matched_durs else None,
        "unmatched_med_d_start": round(statistics.median(unmatched_d), 2) if unmatched_d else None,
        "matched_med_d_start": round(statistics.median(matched_d), 2) if matched_d else None,
        "unmatched_med_ball_speed": (
            round(statistics.median(unmatched_spd), 2) if unmatched_spd else None
        ),
        "matched_med_ball_speed": (
            round(statistics.median(matched_spd), 2) if matched_spd else None
        ),
        "far_start_share": (
            round(sum(1 for d in unmatched_d if d > 1.4) / len(unmatched_d), 3)
            if unmatched_d else None
        ),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--json", default="/tmp/official_kick_audit.json")
    ap.add_argument("--md", default="")
    args = ap.parse_args()

    uuids = sorted({os.path.basename(p)[:-len("-manifest.json")]
                    for p in glob.glob(os.path.join(args.dir, "*-manifest.json"))})
    matches = []
    for u in uuids:
        detail_p = os.path.join(args.dir, u + ".json")
        manifest_p = os.path.join(args.dir, u + "-manifest.json")
        seg_dir = os.path.join(args.dir, u + "-segments")
        if not (os.path.exists(detail_p) and os.path.exists(manifest_p) and os.path.isdir(seg_dir)):
            continue
        matches.append(audit_match(load(detail_p), load(manifest_p), seg_dir))

    with open(args.json, "w") as f:
        json.dump(matches, f, ensure_ascii=False, indent=1)

    lines = ["# 官方赛「踢球执行率」审计", "",
             "数据源：官方回放的 `commandIntents`（我们实际下发的踢球指令，按 session 聚合）"
             "与 `ball_touch` 事件（实际触球）。一次 kick session 若在 [t0-0.3s, t1+1.2s] "
             "内出现我方 ball_touch 记为命中。", "",
             "| 场次 | 我方 | 比分 | kick sessions | 命中 | 命中率 | 我方触球事件 | 未命中时长 | 命中时长 | 未命中起始距球 | 命中起始距球 | 未命中起始球速 | 命中起始球速 |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    tot_s = tot_m = 0
    for m in matches:
        rate = 100.0 * m["matched"] / m["kick_sessions"] if m["kick_sessions"] else 0.0
        tot_s += m["kick_sessions"]
        tot_m += m["matched"]
        lines.append(f"| {m['match_id'][:8]} | {m['our_side']} | {m['score']} | "
                     f"{m['kick_sessions']} | {m['matched']} | {rate:.0f}% | "
                     f"{m['our_touch_events']} | {m['unmatched_med_dur']} | {m['matched_med_dur']} | "
                     f"{m['unmatched_med_d_start']} | {m['matched_med_d_start']} | "
                     f"{m['unmatched_med_ball_speed']} | {m['matched_med_ball_speed']} |")
    if tot_s:
        lines.append("")
        lines.append(f"**合计：{tot_m}/{tot_s} = {100.0*tot_m/tot_s:.0f}% 的踢球指令最终触到球。**")
    lines.append("")
    lines.append("## 判读")
    lines.append("- 命中率低说明「进入踢球模式→真正触到球」之间大量失败（追球/绕位/被撞/球已离开），"
                 "不是战术选择问题。")
    lines.append("- 未命中 session 的时长中位若明显 < 命中 session，说明我们过早结束踢球（球还没到脚下就撤了）。")
    md = "\n".join(lines) + "\n"
    if args.md:
        with open(args.md, "w") as f:
            f.write(md)
    print(md)


if __name__ == "__main__":
    main()
