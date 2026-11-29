#!/usr/bin/env python3
"""Loose-ball chase audit for official 3v3 replays (offline, no login).

For every "loose ball" episode (ball slow, nobody within 0.5 m) measure:
  - which side's nearest robot is closer at episode start,
  - who first touches the ball afterwards (within 5 s),
  - 1 s closing speed of our nearest robot.

Usage:
    python3 tools/official_chase_audit.py --dir /tmp/official --json /tmp/chase.json --md docs/kb/reviews/official-chase-audit.md
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import statistics
from pathlib import Path

OUR_TEAM_NAME = "Robot妙妙屋"
LOOSE_SPEED = 0.6
LOOSE_CLEAR_M = 0.5
EPISODE_GAP_S = 1.0
TOUCH_WINDOW_S = 5.0


def load_frames(manifest, seg_dir):
    rows = []
    for seg in manifest.get("segments") or []:
        fn = os.path.basename((seg.get("path") or "").replace("\\", "/"))
        fp = seg_dir / fn
        if not fp.exists():
            continue
        with gzip.open(fp, "rt") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    rows.sort(key=lambda r: r.get("time") or 0.0)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--json", default="/tmp/chase.json")
    ap.add_argument("--md", default="")
    args = ap.parse_args()

    root = Path(args.dir)
    out = []
    for man_path in sorted(root.glob("*-manifest.json")):
        uuid = man_path.name[: -len("-manifest.json")]
        det = json.loads((root / f"{uuid}.json").read_text())
        data = det.get("data") or det
        our_home = ((data.get("home_team") or {}).get("name") == OUR_TEAM_NAME)
        our_no = 1 if our_home else 2
        man = json.loads(man_path.read_text())
        frames = load_frames(man, root / f"{uuid}-segments")
        touches = [
            (float(e.get("simTime") or 0.0), (e.get("actor") or {}).get("side"))
            for e in man.get("events") or []
            if e.get("type") == "ball_touch"
        ]
        touches.sort()
        episodes = []
        in_ep = False
        ep_start = 0.0
        prev_ball = None
        for fr in frames:
            t = fr.get("time")
            bp = (fr.get("ball") or {}).get("position") or (fr.get("ball") or {}).get("pos")
            if t is None or not bp:
                continue
            t = float(t)
            bx, by = float(bp[0]), float(bp[1])
            speed = None
            if prev_ball is not None:
                pt, px, py = prev_ball
                dt = t - pt
                if dt > 1e-6:
                    speed = math.hypot(bx - px, by - py) / dt
            prev_ball = (t, bx, by)
            nearest = {1: math.inf, 2: math.inf}
            for rb in fr.get("robots") or []:
                pos = rb.get("basePosition") or rb.get("position")
                if not pos:
                    continue
                side = 1 if rb.get("teamNumber") == 1 else 2
                nearest[side] = min(nearest[side], math.hypot(bx - pos[0], by - pos[1]))
            loose = (speed is None or speed < LOOSE_SPEED) and min(nearest.values()) > LOOSE_CLEAR_M
            if loose and not in_ep:
                in_ep = True
                ep_start = t
                ep_data = {"t": t, "d_our": nearest.get(our_no, math.inf),
                           "d_opp": nearest.get(3 - our_no, math.inf)}
                episodes.append(ep_data)
            elif not loose and in_ep:
                in_ep = False
        for ep in episodes:
            t0 = ep["t"]
            nxt = [(tt, side) for tt, side in touches if t0 <= tt <= t0 + TOUCH_WINDOW_S]
            ep["first_side"] = nxt[0][1] if nxt else None
            ep["first_delay"] = round(nxt[0][0] - t0, 2) if nxt else None
        ours_ep = [e for e in episodes if math.isfinite(e["d_our"]) and math.isfinite(e["d_opp"])]
        closer = sum(1 for e in ours_ep if e["d_our"] < e["d_opp"])
        first = sum(1 for e in episodes if e["first_side"] == ("home" if our_home else "away"))
        out.append({
            "uuid": uuid[:8], "ours_home": our_home,
            "episodes": len(episodes), "closer": closer,
            "first_touch_ours": first,
            "median_gap": round(statistics.median([e["d_our"] - e["d_opp"] for e in ours_ep]), 2) if ours_ep else None,
        })
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if args.md:
        Path(args.md).write_text("# loose-ball chase audit\n\n```\n%s\n```\n" % json.dumps(out, ensure_ascii=False, indent=1))
    Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
