#!/usr/bin/env python3
"""Offline evaluation of the v4.7b space-kick first touch on our official restarts.

For every archived official match: take each of OUR set-play restarts whose ball is in
our own third (team-view x < -3.5), reconstruct the opponent layout at the placement
frame, then compare two first-touch plans:

  v4.6 fallback : forward-2m / lateral push (the shipped code before v4.7b)
  v4.7b space   : _space_kick_target (lane-clearance scored)

Metric: "lane clearance" = min distance from opponents to the kick lane, sampled at
40/70/100% of the ball->landing segment. A restart is "blocked" when clearance < 2.4 m.

Usage: python3 tools/spacekick_offline_eval.py --dir /tmp/official [--json out.json] [--md out.md]
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

import decision_tests as dt  # noqa: E402  (also stubs booster_agent_framework)
import replay_playcheck as rp  # noqa: E402
from src.main import _space_kick_target  # noqa: E402
from src.param import (  # noqa: E402
    SET_PLAY_SPACE_MIN_OPP_CLEAR_M,
    SET_PLAY_TARGET_MARGIN_M,
)

SETUP_TYPES = ("throw_in_setup", "goal_kick_setup", "corner_kick_setup")


def lane_clear(ball, target, opps):
    clear = math.inf
    for frac in (0.4, 0.7, 1.0):
        px = ball[0] + (target[0] - ball[0]) * frac
        py = ball[1] + (target[1] - ball[1]) * frac
        for ox, oy in opps:
            d = math.hypot(px - ox, py - oy)
            if d < clear:
                clear = d
    return clear


def v46_target(ball, half_l=7.0, half_w=4.5):
    bx, by = ball
    if bx > -2.0:
        push_y = by + (2.0 if by <= 0.0 else -2.0)
        return (bx, max(min(push_y, half_w - 1.2), -half_w + 1.2))
    side = 1.0 if by >= 0.0 else -1.0
    tx = min(max(bx + 2.0, -half_l + SET_PLAY_TARGET_MARGIN_M), half_l - 2.0)
    ty = max(min(by + side * 1.5, half_w - 1.2), -half_w + 1.2)
    return (tx, ty)


def to_team(p, side):
    x, y = p[0], p[1]
    return (x, y) if side == "home" else (-x, -y)


def eval_match(dirpath: str, uuid: str):
    mpath = os.path.join(dirpath, f"{uuid}-manifest.json")
    manifest = json.load(open(mpath))
    teams = manifest["match"]["teams"]
    our_side = None
    for side, info in teams.items():
        if "Robot" in (info.get("teamName") or ""):
            our_side = side
    if our_side is None:
        return []
    frames = rp.load_frames(uuid, manifest, Path(dirpath))
    times = [f.get("time", 0.0) for f in frames]
    events = manifest.get("events") or []
    rows = []
    for ev in events:
        if ev.get("type") not in SETUP_TYPES:
            continue
        actor = ev.get("actor") or {}
        if actor.get("side") != our_side:
            continue
        t = ev.get("simTime", 0.0)
        # placement complete event right after the setup
        compl = next((e for e in events
                      if e.get("type") == "ball_placement_complete" and e.get("simTime", 0) >= t), None)
        tt = (compl or ev).get("simTime", t)
        idx = min(range(len(times)), key=lambda i: abs(times[i] - tt))
        fr = frames[idx]
        ball = to_team(fr["ball"]["position"], our_side)
        if ball[0] >= -3.5:
            continue
        opps = []
        for r in fr.get("robots") or []:
            if r.get("side") == our_side:
                continue
            opps.append(to_team(r.get("basePosition") or (0.0, 0.0, 0.0), our_side))
        if not opps:
            continue
        ctx = dt.make_context(now=tt, ball=ball, teammates={},
                              opponents={100 + i: p for i, p in enumerate(opps)})
        got = _space_kick_target(ctx, ctx.ball)
        t47 = got[0] if got else None
        c46 = lane_clear(ball, v46_target(ball), opps)
        c47 = lane_clear(ball, t47, opps) if t47 else c46
        rows.append({"match": uuid[:8], "t": round(tt, 1), "ball": [round(v, 2) for v in ball],
                     "c46": round(c46, 2), "c47": round(c47, 2),
                     "space_found": t47 is not None,
                     "fixed": c46 < SET_PLAY_SPACE_MIN_OPP_CLEAR_M <= c47,
                     "still_blocked": c46 < SET_PLAY_SPACE_MIN_OPP_CLEAR_M and c47 < SET_PLAY_SPACE_MIN_OPP_CLEAR_M,
                     "regressed": c47 < c46 - 0.3,
                     "regressed_meaningful": (c47 < SET_PLAY_SPACE_MIN_OPP_CLEAR_M) and (c47 < c46 - 0.3)})
    return rows


def median(xs):
    xs = sorted(xs)
    if not xs:
        return 0.0
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--json", default="")
    ap.add_argument("--md", default="")
    args = ap.parse_args()
    all_rows = []
    for mpath in sorted(glob.glob(os.path.join(args.dir, "*-manifest.json"))):
        uuid = os.path.basename(mpath)[: -len("-manifest.json")]
        try:
            rows = eval_match(args.dir, uuid)
        except Exception as exc:  # noqa: BLE001
            print(f"[skip] {uuid[:8]}: {exc}")
            continue
        all_rows.extend(rows)
        print(f"{uuid[:8]}: {len(rows)} own-third restarts")
    n = len(all_rows)
    c46 = [r["c46"] for r in all_rows]
    c47 = [r["c47"] for r in all_rows]
    fixed = sum(r["fixed"] for r in all_rows)
    blocked = sum(r["still_blocked"] for r in all_rows)
    reg = sum(r["regressed"] for r in all_rows)
    regbad = sum(r["regressed_meaningful"] for r in all_rows)
    print("\n=== space-kick offline eval (own-third official restarts) ===")
    print(f"n={n}  v4.6 lane clear p50={median(c46):.2f} m  v4.7b p50={median(c47):.2f} m")
    print(f"fixed(blocked->clear>={SET_PLAY_SPACE_MIN_OPP_CLEAR_M})={fixed}  still_blocked={blocked}  regressed(>{0.3}m worse)={reg}  regressed_meaningful({blocked if False else ''}<2.4)={regbad}")
    blocks = [f"n={n}", f"v4.6 lane p50={median(c46):.2f}m", f"v4.7b lane p50={median(c47):.2f}m",
              f"fixed={fixed}", f"still_blocked={blocked}", f"regressed(all, incl both-clear)={reg}",
              f"regressed_meaningful(newly_blocked)={regbad}"]
    if args.json:
        json.dump({"n": n, "v46_p50": median(c46), "v47_p50": median(c47),
                   "fixed": fixed, "still_blocked": blocked, "regressed": reg,
                   "regressed_meaningful": regbad, "rows": all_rows},
                  open(args.json, "w"), indent=1)
        print(f"[spacekick_eval] -> {args.json}")
    if args.md:
        lines = ["# v4.7b space-kick offline evaluation", "",
                 "Own-third official restarts (own goal kick / throw-in / corner), opponent layout",
                 "taken from the placement-complete frame of each archived match.", "",
                 "| match | t(s) | ball(team) | v4.6 lane | v4.7b lane | fixed |",
                 "|---|---|---|---|---|---|"]
        for r in all_rows:
            lines.append("| %s | %.1f | (%.2f, %.2f) | %.2f | %.2f | %s |"
                         % (r["match"], r["t"], r["ball"][0], r["ball"][1],
                            r["c46"], r["c47"], "yes" if r["fixed"] else ""))
        lines += ["", "## Aggregate", "", "- " + "\n- ".join(blocks), ""]
        open(args.md, "w").write("\n".join(lines) + "\n")
        print(f"[spacekick_eval] -> {args.md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
