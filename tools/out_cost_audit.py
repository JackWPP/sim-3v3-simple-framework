#!/usr/bin/env python3
"""Quantify the cost of our touches that hand the ball to the opponent via a restart.

For each of OUR ball touches in archived official matches:
  * if the next event is an opponent restart (throw-in / goal kick / corner)
    within 4 s, treat the touch as "gave restart" and classify the restart type,
    placement zone (own third / middle / opponent third) and the resulting threat
    (opponent touches in our defensive third + goals in the following 12 s);
  * otherwise classify the outcome as retained (our next touch) / lost
    (their next touch) and measure the same threat window.

Usage:
  python3 tools/out_cost_audit.py --dir /tmp/official --team "Robot妙妙屋" \
      --json /tmp/out_cost.json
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

THREAT_WINDOW_S = 12.0
RESTART_WINDOW_S = 4.0
SETUP_TYPES = {"throw_in_setup": "throw_in", "goal_kick_setup": "goal_kick",
               "corner_kick_setup": "corner"}


def load_ball_frames(dir_path: Path, uuid: str) -> list[tuple[float, float, float]]:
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


def ball_at(frames: list[tuple[float, float, float]], t: float) -> tuple[float, float] | None:
    # frames are 10 Hz and sorted; binary search by time
    lo, hi = 0, len(frames) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if frames[mid][0] < t:
            lo = mid + 1
        else:
            hi = mid
    best = None
    for idx in (lo - 1, lo):
        if 0 <= idx < len(frames):
            tt, x, y = frames[idx]
            if abs(tt - t) <= 0.25:
                best = (x, y)
    return best


def zone_of(x: float) -> str:
    if x < -7.0 / 3.0:
        return "own_third"
    if x > 7.0 / 3.0:
        return "opp_third"
    return "middle"


def load_kick_sessions(dir_path: Path, uuid: str, our_side: str) -> list[dict]:
    """(sid, start_t, end_t, power, direction, robot) for our kick sessions."""
    sessions: dict[tuple[str, int], dict] = {}
    for fn in sorted(glob.glob(str(dir_path / f"{uuid}*-segments" / "*.jsonl.gz"))):
        try:
            with gzip.open(fn, "rt") as fh:
                for line in fh:
                    fr = json.loads(line)
                    t = float(fr.get("time", 0.0))
                    ci = fr.get("commandIntents") or {}
                    for rob in (ci.get("robots") or []):
                        tid = int(rob.get("team_id") or 0)
                        side = "home" if tid == 1 else "away"
                        if side != our_side:
                            continue
                        kick = rob.get("kick") or {}
                        if not kick.get("active"):
                            continue
                        sid = int(kick.get("session_id") or 0)
                        if sid <= 0:
                            continue
                        key = (str(rob.get("robot_name")), sid)
                        cur = sessions.get(key)
                        if cur is None:
                            sessions[key] = {
                                "robot": str(rob.get("robot_name")),
                                "session_id": sid,
                                "start": t,
                                "end": t,
                                "power": float(kick.get("power") or 0.0),
                                "direction": float(kick.get("direction") or 0.0),
                            }
                        else:
                            cur["end"] = t
                            cur["power"] = float(kick.get("power") or cur["power"])
                            cur["direction"] = float(kick.get("direction") or cur["direction"])
        except OSError:
            continue
    return sorted(sessions.values(), key=lambda r: r["start"])


def analyze_match(dir_path: Path, uuid: str, team_name: str) -> list[dict]:
    detail = json.loads((dir_path / f"{uuid}.json").read_text())
    home_name = (detail.get("home_team") or {}).get("name")
    our_side = "home" if home_name == team_name else "away"
    opp_side = "away" if our_side == "home" else "home"
    manifest = json.loads((dir_path / f"{uuid}-manifest.json").read_text())
    events = sorted(manifest.get("events") or [], key=lambda e: float(e.get("simTime") or 0.0))
    frames = load_ball_frames(dir_path, uuid)
    kick_sessions = load_kick_sessions(dir_path, uuid, our_side)

    touches = [(float(e["simTime"]), e) for e in events if e.get("type") == "ball_touch"]
    setups = [(float(e["simTime"]), e) for e in events
              if e.get("type") in SETUP_TYPES]
    goals = [(float(e["simTime"]), e) for e in events if e.get("type") == "goal"]

    rows: list[dict] = []
    for t, ev in touches:
        if (ev.get("actor") or {}).get("side") != our_side:
            continue
        pos = ball_at(frames, t)
        # next restart by opponent?
        nxt = next((s for s in setups if t < s[0] <= t + RESTART_WINDOW_S
                    and (s[1].get("actor") or {}).get("side") == opp_side), None)
        outcome = None
        restart = None
        zone = None
        if nxt is not None:
            tt, se = nxt
            restart = SETUP_TYPES[se["type"]]
            sp = ball_at(frames, tt)
            zone = zone_of(sp[0]) if sp else (zone_of(pos[0]) if pos else None)
            outcome = "gave_restart"
        else:
            others = [(s[0], s[1]) for s in touches if t + 0.05 < s[0] <= t + 5.0]
            if others:
                nside = (others[0][1].get("actor") or {}).get("side")
                outcome = "retained" if nside == our_side else "lost"
            else:
                outcome = "dead"
        # threat in window
        opp_third = 0
        first_enter = None
        opp_goal = 0
        for gt, ge in goals:
            if t < gt <= t + THREAT_WINDOW_S and (ge.get("actor") or {}).get("side") == opp_side:
                opp_goal += 1
        for tt, te in touches:
            if tt <= t or tt > t + THREAT_WINDOW_S:
                continue
            if (te.get("actor") or {}).get("side") != opp_side:
                continue
            p = ball_at(frames, tt)
            if p and zone_of(p[0]) == "own_third":
                opp_third += 1
                if first_enter is None:
                    first_enter = tt - t
        kick = next(
            (k for k in kick_sessions
             if k["start"] - 0.05 <= t <= k["end"] + 0.20),
            None,
        )
        rows.append({
            "t": t,
            "outcome": outcome,
            "kick_power": (kick["power"] if kick else None),
            "kick_direction": (kick["direction"] if kick else None),
            "restart": restart,
            "zone": zone,
            "ball": pos,
            "opp_third_touches": opp_third,
            "first_enter_s": first_enter,
            "opp_goal": opp_goal,
        })
    return rows


def summarize(rows_by_match: dict[str, list[dict]]) -> str:
    all_rows = [r for rows in rows_by_match.values() for r in rows]
    lines = [f"matches={len(rows_by_match)} our_touches={len(all_rows)}"]
    by = defaultdict(list)
    for r in all_rows:
        key = r["outcome"] if r["outcome"] != "gave_restart" else f"gave_restart:{r['restart']}"
        by[key].append(r)
    lines.append("")
    lines.append("outcome | n | >=1 opp touch in our third (12s) | mean opp-third touches | opp goals | median t_first_enter")
    lines.append("--- | --- | --- | --- | --- | ---")
    for key in sorted(by, key=lambda k: -len(by[k])):
        g = by[key]
        n = len(g)
        hit = sum(1 for r in g if r["opp_third_touches"] > 0)
        mean3 = statistics.mean(r["opp_third_touches"] for r in g) if n else 0
        goals = sum(r["opp_goal"] for r in g)
        enters = [r["first_enter_s"] for r in g if r["first_enter_s"] is not None]
        med = f"{statistics.median(enters):.1f}s" if enters else "-"
        lines.append(f"{key} | {n} | {100.0*hit/n:.0f}% | {mean3:.2f} | {goals} | {med}")
    # restart type x zone
    lines.append("")
    lines.append("gave_restart by restart type")
    lines.append("restart | n | >=1 opp third touch | mean opp-third touches | goals")
    rby = defaultdict(list)
    for r in all_rows:
        if r["outcome"] == "gave_restart":
            rby[r["restart"]].append(r)
    for key in sorted(rby):
        g = rby[key]
        n = len(g)
        hit = sum(1 for r in g if r["opp_third_touches"] > 0)
        lines.append(f"{key} | {n} | {100.0*hit/n:.0f}% | "
                     f"{statistics.mean(r['opp_third_touches'] for r in g):.2f} | "
                     f"{sum(r['opp_goal'] for r in g)}")
    lines.append("")
    lines.append("gave_restart by placement zone")
    lines.append("zone | n | >=1 opp third touch | mean opp-third touches | goals")
    zby = defaultdict(list)
    for r in all_rows:
        if r["outcome"] == "gave_restart":
            zby[r["zone"]].append(r)
    for key in sorted(zby):
        g = zby[key]
        n = len(g)
        hit = sum(1 for r in g if r["opp_third_touches"] > 0)
        lines.append(f"{key} | {n} | {100.0*hit/n:.0f}% | "
                     f"{statistics.mean(r['opp_third_touches'] for r in g):.2f} | "
                     f"{sum(r['opp_goal'] for r in g)}")

    # ---- lost-rate by preceding kick power (does long kicking cause losses?) ----
    def bucket(power: float | None) -> str:
        if power is None:
            return "no-kick"
        if power < 3.0:
            return "<3.0"
        if power < 5.0:
            return "3.0-4.9"
        if power < 6.0:
            return "5.0-5.9"
        if power < 7.0:
            return "6.0-6.9"
        return ">=7.0"

    lines.append("kick power | n | lost% | gave_restart% | dead%")
    by_bucket: dict[str, list[dict]] = defaultdict(list)
    for r in all_rows:
        by_bucket[bucket(r.get("kick_power"))].append(r)
    for name in ["no-kick", "<3.0", "3.0-4.9", "5.0-5.9", "6.0-6.9", ">=7.0"]:
        g = by_bucket.get(name) or []
        n = len(g)
        if not n:
            continue
        lost = sum(1 for r in g if r["outcome"] == "lost") / n * 100.0
        gave = sum(1 for r in g if r["outcome"] == "gave_restart") / n * 100.0
        dead = sum(1 for r in g if r["outcome"] == "dead") / n * 100.0
        lines.append(f"{name} | {n} | {lost:.0f}% | {gave:.0f}% | {dead:.0f}%")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--team", default="Robot妙妙屋")
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)
    d = Path(args.dir)
    uuids = sorted(p.name[: -len(".json")] for p in d.glob("*.json")
                   if not p.name.endswith("-manifest.json"))
    rows_by_match: dict[str, list[dict]] = {}
    for uuid in uuids:
        if not (d / f"{uuid}-manifest.json").exists():
            continue
        rows_by_match[uuid] = analyze_match(d, uuid, args.team)
    text = summarize(rows_by_match)
    print(text)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        payload = {u: rows for u, rows in rows_by_match.items()}
        Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, indent=1))
        print(f"[out_cost_audit] -> {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
