#!/usr/bin/env python3
"""Classify every conceded goal from an official replay archive.

Categories (pre-registered, see docs/kb/reviews/concede-taxonomy.md):
  A  own-restart lost   : last set-play before the goal was OURS and <= WINDOW_S ago
  B  their-restart      : last set-play before the goal was THEIRS and <= WINDOW_S ago
  C  open play/scramble : no set-play within the window

Usage:
  python3 tools/concede_classifier.py --dir /tmp/official [--our-team Robot] [--window 25] [--json out.json]
  python3 tools/concede_classifier.py --dir /tmp/official --match 79ed9bb6              # single match
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

SETUP_TYPES = ("throw_in_setup", "goal_kick_setup", "corner_kick_setup", "kickoff_setup", "penalty_setup")


def _load_events(path: str):
    data = json.load(open(path))
    if isinstance(data, dict):
        data = data.get("data") or data
    return data.get("events") or [], data


def _our_side(events, our_team: str) -> str | None:
    for ev in events:
        actor = ev.get("actor") or {}
        name = str(actor.get("teamName") or "")
        if our_team and our_team in name:
            return actor.get("side")
    return None


def classify_match(path: str, our_team: str, window: float, our_side_arg: str | None = None):
    events, data = _load_events(path)
    side = our_side_arg or _our_side(events, our_team)
    if side is None:
        return None
    events = sorted([e for e in events if e.get("simTime") is not None], key=lambda e: e["simTime"])
    setups = [e for e in events if e.get("type") in SETUP_TYPES]
    goals = [e for e in events if e.get("type") == "goal"]
    conceded = [g for g in goals if (g.get("actor") or {}).get("side") != side]
    rows = []
    for g in conceded:
        t = g["simTime"]
        prev_setup = None
        for s in setups:
            if s["simTime"] < t:
                prev_setup = s
            else:
                break
        if prev_setup is None:
            cat, dt, stype, sside = "C", None, None, None
        else:
            dt = t - prev_setup["simTime"]
            stype = prev_setup.get("type")
            sside = (prev_setup.get("actor") or {}).get("side")
            if dt <= window and sside == side:
                cat = "A"
            elif dt <= window and sside != side:
                cat = "B"
            else:
                cat = "C"
        # buildup: touches by both sides within the window before the goal
        touches = [e for e in events if e.get("type") == "ball_touch" and t - window <= e["simTime"] <= t]
        ours = sum(1 for e in touches if (e.get("actor") or {}).get("side") == side)
        theirs = len(touches) - ours
        rows.append({
            "goal_t": round(t, 2),
            "cat": cat,
            "setup": stype,
            "setup_side": sside,
            "dt_setup": None if dt is None else round(dt, 2),
            "touches_window": len(touches),
            "touches_ours": ours,
            "touches_theirs": theirs,
        })
    return {"file": os.path.basename(path), "side": side, "goals": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--match", default=None, help="uuid prefix filter")
    ap.add_argument("--our-team", default="Robot")
    ap.add_argument("--our-side", default=None, choices=("home", "away"))
    ap.add_argument("--window", type=float, default=25.0)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.dir, "*-manifest.json")))
    # prefer `<uuid>.json` (match detail incl. events); fall back to manifest
    results = []
    for f in files:
        uuid = os.path.basename(f)[: -len("-manifest.json")]
        if args.match and not uuid.startswith(args.match):
            continue
        for cand in (os.path.join(args.dir, uuid + ".json"), f):
            if not os.path.exists(cand):
                continue
            try:
                evs, _ = _load_events(cand)
            except Exception:
                continue
            if not evs:
                continue
            r = classify_match(cand, args.our_team, args.window, args.our_side)
            if r is not None:
                results.append(r)
            break

    total = {"A": 0, "B": 0, "C": 0}
    for r in results:
        counts = {"A": 0, "B": 0, "C": 0}
        for g in r["goals"]:
            counts[g["cat"]] += 1
            total[g["cat"]] += 1
        print(f"{r['file'][:40]:40s} side={r['side']:4s} conceded={len(r['goals'])}  A={counts['A']} B={counts['B']} C={counts['C']}")
        for g in r["goals"]:
            print(f"   {g['goal_t']:7.1f}s  {g['cat']}  setup={g['setup']}({g['setup_side']}) dt={g['dt_setup']}  touches={g['touches_ours']}/{g['touches_theirs']}")
    n = sum(total.values())
    if n:
        print(f"\nTOTAL conceded={n}  A={total['A']} ({total['A']/n:.0%})  B={total['B']} ({total['B']/n:.0%})  C={total['C']} ({total['C']/n:.0%})")
    if args.json:
        json.dump({"window_s": args.window, "total": total, "matches": results}, open(args.json, "w"), indent=1)
        print(f"[concede_classifier] -> {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
