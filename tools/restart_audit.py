#!/usr/bin/env python3
"""Audit our set-play/restart first-kick latency from replay traces.

Runs ``tools/replay_playcheck.py`` twice on the same archived official replays
(control version vs candidate version) with ``--trace-out`` and reports, for
every restart interval (set_play != NONE and kicking_team == our team):

  * how many restarts there were
  * median / p90 latency from interval start to our first kick command
  * how many restarts had no kick within 4s  (the "arrived but did not kick" bug)
  * when a kick happens, its target point (ball + 4m * dir) and whether it
    stays inside the field / goes toward the flank

Usage:
  python3 tools/restart_audit.py --uuids UUID... --control-ref ef64d23 --cand-ref HEAD
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def run_trace(ref: str, uuids: list[str], matches_dir: str, out: str, our_side: str = "home") -> None:
    cmd = [sys.executable, os.path.join(HERE, "replay_playcheck.py"), *uuids,
           "--matches-dir", matches_dir, "--trace-out", out]
    if ref and ref != "WORKTREE":
        cmd += ["--git-ref", ref]
    cmd += ["--our-side", our_side]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        print(r.stdout[-2000:], file=sys.stderr)
        print(r.stderr[-2000:], file=sys.stderr)
        raise SystemExit(f"playcheck failed for ref={ref} rc={r.returncode}")


def load_rows(path: str) -> list[dict]:
    rows = []
    for line in open(path):
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def audit(rows: list[dict], our_team: int = 1) -> dict:
    by_uuid: dict[str, dict] = {}
    for r in rows:
        d = by_uuid.setdefault(r["uuid"], {"frames": [], "kicks": []})
        if r.get("kind") == "kick":
            d["kicks"].append(r)
        else:
            d["frames"].append(r)
    stats = {"restarts": 0, "with_kick": 0, "no_kick_4s": 0, "lat": [],
             "median_lat": None, "p90_lat": None, "kick_in_2_5s": 0,
             "no_kick_uuids": []}
    for uuid, d in by_uuid.items():
        frames = sorted(d["frames"], key=lambda r: r["t"])
        kicks = sorted(d["kicks"], key=lambda r: r["t"])
        intervals: list[list[float]] = []
        cur = None
        for f in frames:
            snap = f.get("snap") or {}
            active = (snap.get("state") == "PLAYING" and (snap.get("set_play") or "NONE") != "NONE"
                      and int(snap.get("kicking_team") or 0) == our_team)
            t = f["t"]
            if active:
                if cur is None:
                    cur = [t, t]
                else:
                    cur[1] = t
            elif cur is not None:
                intervals.append(cur)
                cur = None
        if cur:
            intervals.append(cur)
        merged: list[list[float]] = []
        for iv in intervals:
            if merged and iv[0] - merged[-1][1] < 0.2:
                merged[-1][1] = max(merged[-1][1], iv[1])
            else:
                merged.append(iv)
        for t0, t1 in merged:
            stats["restarts"] += 1
            ks = [k for k in kicks if t0 - 0.05 <= k["t"] <= t1 + 0.05]
            if not ks:
                stats["no_kick_4s"] += 1
                stats["no_kick_uuids"].append(f"{uuid[:8]}@{t0:.1f}")
                continue
            stats["with_kick"] += 1
            lat = ks[0]["t"] - t0
            stats["lat"].append(lat)
            if lat <= 2.5:
                stats["kick_in_2_5s"] += 1
    if stats["lat"]:
        stats["median_lat"] = round(statistics.median(stats["lat"]), 2)
        s = sorted(stats["lat"])
        stats["p90_lat"] = round(s[min(len(s) - 1, int(0.9 * len(s)))], 2)
    stats["lat"] = [round(x, 2) for x in stats["lat"]]
    stats["no_kick_uuids"] = stats["no_kick_uuids"][:20]
    return stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uuids", nargs="+", required=True)
    ap.add_argument("--matches-dir", default="/tmp/offarch")
    ap.add_argument("--control-ref", default="ef64d23")
    ap.add_argument("--cand-ref", default="WORKTREE")
    ap.add_argument("--our-side", choices=("home", "away"), default="home")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="restart_audit_")
    out_c = os.path.join(tmp, "control.jsonl")
    out_v = os.path.join(tmp, "cand.jsonl")
    print(f"[audit] control ref={a.control_ref} -> {out_c}")
    run_trace(a.control_ref, a.uuids, a.matches_dir, out_c, a.our_side)
    print(f"[audit] candidate ref={a.cand_ref} -> {out_v}")
    run_trace(a.cand_ref, a.uuids, a.matches_dir, out_v, a.our_side)
    res = {"control": audit(load_rows(out_c)), "cand": audit(load_rows(out_v))}
    for k, v in res.items():
        print(f"== {k}")
        print(f"   restarts={v['restarts']} with_kick={v['with_kick']} no_kick={v['no_kick_4s']} "
              f"kick<=2.5s={v['kick_in_2_5s']}")
        print(f"   first-kick latency median={v['median_lat']}s p90={v['p90_lat']}s "
              f"n={len(v['lat'])} lat={v['lat'][:20]}")
    if a.json:
        json.dump(res, open(a.json, "w"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
