#!/usr/bin/env python3
"""Measure what a commanded kick power actually does to the ball (from replays).

Background: strategy code treats `power` as if it mapped to a distance
(e.g. base + per_m * r). This tool measures the real effect from archived
10 Hz replays: it pairs each kick-session start with the resulting ball
impulse and reports, per power level, the ball speed right after the kick
and how far the ball travelled before the next touch / 1.2 s.

Usage:
  python3 tools/kick_power_calibrate.py --dirs /tmp/official \
      --json docs/kb/reviews/kick-power-calibration.json
"""
from __future__ import annotations

import argparse
import collections
import glob
import gzip
import json
import math
import statistics
from pathlib import Path


def load_match(dir_paths: list[Path], uuid: str) -> list[dict]:
    pts: dict[float, dict] = {}
    for d in dir_paths:
        for fn in sorted(glob.glob(str(d / f"{uuid}*-segments" / "*.jsonl.gz"))):
            try:
                with gzip.open(fn, "rt") as fh:
                    for line in fh:
                        fr = json.loads(line)
                        b = fr.get("ball") or {}
                        p = b.get("position")
                        if p is None:
                            continue
                        t = round(float(fr.get("time", 0.0)), 3)
                        robots = {}
                        for rb in ((fr.get("commandIntents") or {}).get("robots") or []):
                            robots[rb.get("robot_name")] = rb
                        pose = {}
                        for rb in (fr.get("robots") or []):
                            bp = rb.get("basePosition")
                            if bp:
                                pose[rb.get("name")] = (float(bp[0]), float(bp[1]))
                        pts.setdefault(t, {"t": t, "x": float(p[0]), "y": float(p[1]),
                                           "cmd": robots, "pose": pose})
            except OSError:
                continue
    out = [pts[t] for t in sorted(pts)]
    for a, b in zip(out, out[1:]):
        dt = b["t"] - a["t"]
        b["v"] = math.hypot(b["x"] - a["x"], b["y"] - a["y"]) / dt if dt > 0 else None
    if out:
        out[0]["v"] = None
    return out


def kick_starts(pts: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    starts: list[dict] = []
    for idx, fr in enumerate(pts):
        for name, rb in fr["cmd"].items():
            k = rb.get("kick") or {}
            if not k.get("active"):
                continue
            key = (name, k.get("session_id"))
            if key in seen:
                continue
            seen.add(key)
            pos = fr["pose"].get(name)
            if pos is None:
                continue
            if math.hypot(pos[0] - fr["x"], pos[1] - fr["y"]) > 2.4:
                continue
            starts.append({"idx": idx, "t": fr["t"], "robot": name,
                           "power": float(k.get("power") or 0.0)})
    return starts


def impulses(pts: list[dict]) -> list[dict]:
    out = []
    for i in range(2, len(pts)):
        v = pts[i].get("v")
        prev = pts[i - 1].get("v")
        if v is None or v < 1.2:
            continue
        if v > max(1.2, (prev or 0.0) * 1.6 + 0.4):
            vmax = v
            j = i
            while j + 1 < len(pts) and pts[j + 1]["t"] - pts[i]["t"] <= 0.35:
                j += 1
                vv = pts[j].get("v")
                if vv is not None:
                    vmax = max(vmax, vv)
            out.append({"idx": i, "t": pts[i]["t"], "v": vmax})
    return out


def measure(pts: list[dict], imp_idx: int) -> dict:
    t0 = pts[imp_idx]["t"]
    x0, y0 = pts[imp_idx]["x"], pts[imp_idx]["y"]
    dist = 0.0
    end = None
    for j in range(imp_idx + 1, min(imp_idx + 25, len(pts))):
        f = pts[j]
        t = f["t"]
        v = f.get("v")
        dist = math.hypot(f["x"] - x0, f["y"] - y0)
        if v is not None and t - t0 > 0.2 and v > 0.6 and pts[j - 1].get("v") is not None:
            if v > pts[j - 1]["v"] * 1.8:   # another touch
                end = t
                break
        if t - t0 >= 1.2:
            end = t
            break
    return {"dist": dist, "dur": (end - t0) if end else None}


def collect(dir_paths: list[Path]) -> list[dict]:
    uuids: list[str] = []
    for d in dir_paths:
        for seg in sorted(Path(d).glob("*-segments")):
            uuids.append(seg.name[: -len("-segments")])
    recs: list[dict] = []
    used = 0
    for uuid in uuids:
        pts = load_match(dir_paths, uuid)
        if len(pts) < 200:
            continue
        used += 1
        starts = kick_starts(pts)
        imps = impulses(pts)
        for st in starts:
            if pts[st["idx"]].get("v") is None or pts[st["idx"]]["v"] > 0.8:
                continue
            cand = [im for im in imps if 0.0 <= im["t"] - st["t"] <= 3.0]
            if not cand:
                continue
            im = min(cand, key=lambda x: x["t"] - st["t"])
            if im["v"] < 1.2:
                continue
            m = measure(pts, im["idx"])
            recs.append({"power": st["power"], "v_after": im["v"],
                         "dist": m["dist"], "dur": m["dur"], "lag": im["t"] - st["t"]})
    return recs


def report(recs: list[dict]) -> str:
    by = collections.defaultdict(list)
    for r in recs:
        by[round(r["power"] * 2) / 2].append(r)
    lines = ["power |   n | v_after med | dist med | dist p90",
             "----- | --- | ----------- | -------- | --------"]
    for p in sorted(by):
        g = by[p]
        va = statistics.median([x["v_after"] for x in g])
        ds = sorted(x["dist"] for x in g)
        p90 = ds[min(len(ds) - 1, int(0.9 * len(ds)))]
        lines.append(f"{p:>5.1f} | {len(g):>3} | {va:>9.2f} | {statistics.median(ds):>6.2f} m | {p90:>6.2f} m")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dirs", nargs="+", default=["/tmp/official"])
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)
    dirs = [Path(d) for d in args.dirs]
    recs = collect(dirs)
    print(report(recs))
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"dirs": [str(d) for d in dirs], "records": recs}, fh,
                      ensure_ascii=False, indent=1)
        print(f"[kick_power_calibrate] {len(recs)} samples -> {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
