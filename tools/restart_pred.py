#!/usr/bin/env python3
"""Estimate v4.6b restart-kick latency from *historical* replay positions.

The replay gives us real robot positions (motion is history) and the actual
kick times under v4.5b.  v4.6b changes only the decision: after the set play
is open (stopped=False) for > EMERGENCY_S seconds, ANY non-keeper within
EMERGENCY_REACH_M of the ball kicks.  So we can replay the *positions* and ask:

    "under v4.6b, when would the first kick have happened?"

and compare with the actual (v4.5b) kick time from a playcheck trace.

Inputs: a `replay_playcheck --trace-out` JSONL file (frames with `tm` positions
+ kicks).  Our side / own-goal direction is inferred from the trace metadata if
present, else pass --our-goal-x.

Usage:
    python3 tools/restart_pred.py /tmp/tr_away.jsonl --our-goal-x 7.0
    python3 tools/restart_pred.py /tmp/tr_home.jsonl --our-goal-x -7.0
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys

EMERGENCY_S = 1.5
EMERGENCY_REACH_M = 2.2
RESTART_TYPES = {"THROW_IN", "GOAL_KICK", "CORNER_KICK", "DIRECT_FREE_KICK", "INDIRECT_FREE_KICK", "PENALTY_KICK"}


def load(path: str):
    frames, kicks = [], []
    for line in open(path):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        if r.get("kind") == "kick":
            kicks.append(r)
        else:
            frames.append(r)
    frames.sort(key=lambda f: f["t"])
    kicks.sort(key=lambda k: k["t"])
    return frames, kicks


def keeper_id(tm, our_goal_x: float) -> int | None:
    if not tm:
        return None
    return min(tm, key=lambda p: math.hypot(p[1] - our_goal_x, p[2]))[0]


def restart_intervals(frames):
    """Yield (t0, t1) where our set play is open (stopped=False)."""
    ivs = []
    cur = None
    for f in frames:
        s = f.get("snap") or {}
        act = (
            s.get("state") == "PLAYING"
            and not s.get("stopped")
            and (s.get("set_play") or "NONE") in RESTART_TYPES
            and int(s.get("kicking_team") or 0) == 1
        )
        t = f["t"]
        if act:
            cur = [t, t] if cur is None else [cur[0], t]
        elif cur is not None:
            ivs.append(tuple(cur))
            cur = None
    if cur:
        ivs.append(tuple(cur))
    # merge tiny gaps
    out = []
    for a, b in ivs:
        if out and a - out[-1][1] < 0.2:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("trace")
    ap.add_argument("--our-goal-x", type=float, required=True)
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    frames, kicks = load(a.trace)
    ivs = restart_intervals(frames)
    rows = []
    for t0, t1 in ivs:
        seg = [f for f in frames if t0 - 1e-6 <= f["t"] <= t1 + 1e-6]
        if not seg:
            continue
        actual = next((k["t"] for k in kicks if t0 - 0.05 <= k["t"] <= t1 + 0.5), None)
        pred = None
        for f in seg:
            elapsed = f["t"] - t0
            if elapsed <= EMERGENCY_S:
                continue
            tm = f.get("tm") or []
            kid = keeper_id(tm, a.our_goal_x)
            cand = [p for p in tm if p[0] != kid]
            if not cand:
                continue
            dmin = min(math.hypot(p[1] - f["ball"][0], p[2] - f["ball"][1]) for p in cand) if f.get("ball") else None
            if dmin is not None and dmin <= EMERGENCY_REACH_M:
                pred = f["t"]
                break
        rows.append(
            {
                "t0": round(t0, 2),
                "t1": round(t1, 2),
                "actual_kick": None if actual is None else round(actual - t0, 2),
                "pred_v46b_kick": None if pred is None else round(pred - t0, 2),
            }
        )
    have_both = [r for r in rows if r["actual_kick"] is not None and r["pred_v46b_kick"] is not None]
    gain = [r["actual_kick"] - r["pred_v46b_kick"] for r in have_both]
    out = {
        "trace": a.trace,
        "restarts": len(rows),
        "with_actual_kick": sum(1 for r in rows if r["actual_kick"] is not None),
        "with_pred": sum(1 for r in rows if r["pred_v46b_kick"] is not None),
        "median_actual_s": round(statistics.median(r["actual_kick"] for r in rows if r["actual_kick"] is not None), 2)
        if any(r["actual_kick"] is not None for r in rows)
        else None,
        "median_pred_s": round(statistics.median(r["pred_v46b_kick"] for r in rows if r["pred_v46b_kick"] is not None), 2)
        if any(r["pred_v46b_kick"] is not None for r in rows)
        else None,
        "median_gain_s": round(statistics.median(gain), 2) if gain else None,
        "rows": rows,
    }
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, ensure_ascii=False, indent=2))
    for r in rows:
        print(r)
    if a.json:
        json.dump(out, open(a.json, "w"), ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
