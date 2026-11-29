#!/usr/bin/env python3
"""Fingerprint which code version actually played a replay.

The platform does not expose the agent code version of a finished match.
But replays store the historical robot poses and the *actual* kick commands
(`commandIntents.robots[].kick`), and `tools/replay_playcheck.py --git-ref`
can replay a given code version on those same poses and emit its kick trace.
Whichever ref reproduces the actual kicks best is the version that played.

Usage:
  python3 tools/match_version_fingerprint.py <uuid> \
      [--matches-dir /tmp/official] [--our-side home] \
      [--refs "v4.5b=ef64d23,v4.6=6f6a421"] [--json out.json]
Exit 0 on success (even if "ambiguous"), 2 on usage/data errors.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUR_ROBOT_NAMES = ("robot1", "robot2", "robot3")
DEFAULT_REFS = "v4.5b=ef64d23,v4.6=6f6a421"


def load_manifest(uuid: str, matches_dir: Path) -> dict:
    p = matches_dir / f"{uuid}-manifest.json"
    if not p.exists():
        raise SystemExit(f"manifest not found: {p}")
    return json.loads(p.read_text())


def actual_kicks(uuid: str, manifest: dict, matches_dir: Path) -> list[dict]:
    """Return kick-session starts of our robots: {t, robot, dir, power}."""
    seg_dir = matches_dir / f"{uuid}-segments"
    base = manifest.get("segments") or []
    files = []
    if seg_dir.is_dir():
        files = sorted(seg_dir.glob("*.jsonl.gz"))
    if not files:
        files = [Path(x.get("path", "")) for x in base]
    out: list[dict] = []
    last_session: dict[str, int] = {}
    for f in files:
        if not f.exists():
            continue
        with gzip.open(f, "rt") as fh:
            for line in fh:
                try:
                    frame = json.loads(line)
                except json.JSONDecodeError:
                    continue
                t = float(frame.get("time", 0.0))
                for r in ((frame.get("commandIntents") or {}).get("robots") or []):
                    name = r.get("robot_name")
                    if name not in OUR_ROBOT_NAMES:
                        continue
                    kick = r.get("kick") or {}
                    if not kick.get("active"):
                        continue
                    sid = int(kick.get("session_id") or 0)
                    if last_session.get(name) == sid:
                        continue
                    last_session[name] = sid
                    out.append({"t": t, "robot": name,
                                "dir": float(kick.get("direction") or 0.0),
                                "power": float(kick.get("power") or 0.0)})
    return out


def predicted_kicks(uuid: str, matches_dir: Path, our_side: str, ref: str) -> list[dict]:
    """Run replay_playcheck with --git-ref and collapse its raw kick trace."""
    with tempfile.NamedTemporaryFile("r", suffix=".jsonl", delete=False) as tf:
        trace_path = Path(tf.name)
    try:
        trace_path.write_text("")
        cmd = [sys.executable, "tools/replay_playcheck.py", uuid,
               "--matches-dir", str(matches_dir), "--our-side", our_side,
               "--git-ref", ref, "--trace-out", str(trace_path)]
        r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=3600)
        if r.returncode not in (0, 1):
            raise RuntimeError("playcheck failed: " + (r.stderr or r.stdout)[-300:])
        raw = []
        for line in trace_path.read_text().splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("kind") == "kick":
                raw.append(row)
    finally:
        trace_path.unlink(missing_ok=True)
    # Collapse the per-frame kick calls into kick *episodes* per robot.
    # The strategy calls kick() every frame while _kicking is True; a gap
    # > 0.15 s means it left and re-entered the kick window -> new episode.
    out: list[dict] = []
    last_t: dict[int, float] = {}
    for row in raw:
        pid = int(row.get("pid", 0))
        t = float(row.get("t", 0.0))
        prev = last_t.get(pid)
        if prev is None or t - prev > 0.15:
            out.append({"t": t, "pid": pid,
                        "dir": float(row.get("dir", 0.0)),
                        "power": float(row.get("power", 0.0))})
        last_t[pid] = t
    return out


def angdiff(a: float, b: float) -> float:
    d = (a - b) % (2 * math.pi)
    return min(d, 2 * math.pi - d)


def score(actual: list[dict], predicted: list[dict]) -> dict:
    """Align actual sessions with predicted episodes; graded strictness.

    hit_pct   : strict match (dt<=0.4s, angle<=0.20rad, power<=1.0)
    hit_loose : (dt<=0.6s, angle<=0.45rad, power<=2.0)
    med_ang   : median angle error (rad) over the nearest-in-time episode (dt<=0.6)
    """
    by_pid: dict[int, list[dict]] = {}
    for p in predicted:
        by_pid.setdefault(p["pid"], []).append(p)
    strict = loose = 0
    ang_errs: list[float] = []
    for a in actual:
        pid = int(a["robot"][-1])
        near = [p for p in by_pid.get(pid, []) if abs(p["t"] - a["t"]) <= 0.6]
        if not near:
            continue
        p = min(near, key=lambda x: abs(x["t"] - a["t"]))
        err = angdiff(p["dir"], a["dir"])
        ang_errs.append(err)
        dp = abs(p["power"] - a["power"])
        if err <= 0.20 and dp <= 1.0 and abs(p["t"] - a["t"]) <= 0.4:
            strict += 1
        if err <= 0.45 and dp <= 2.0:
            loose += 1
    n = max(1, len(actual))
    med = sorted(ang_errs)[len(ang_errs) // 2] if ang_errs else math.pi
    return {"actual": len(actual), "predicted_unique": len(predicted),
            "matched": strict, "hit_pct": round(100.0 * strict / n, 1),
            "hit_loose_pct": round(100.0 * loose / n, 1),
            "med_ang_rad": round(med, 3),
            "aligned": len(ang_errs)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("uuid")
    ap.add_argument("--matches-dir", default="/tmp/official")
    ap.add_argument("--our-side", choices=("home", "away"), default="home")
    ap.add_argument("--refs", default=DEFAULT_REFS, help='name=gitref[,name=gitref]')
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    matches_dir = Path(a.matches_dir)
    manifest = load_manifest(a.uuid, matches_dir)
    actual = actual_kicks(a.uuid, manifest, matches_dir)
    print(f"[fingerprint] {a.uuid[:8]} our_side={a.our_side} actual kick sessions={len(actual)}")
    results = {}
    for item in a.refs.split(","):
        if not item.strip():
            continue
        name, _, ref = item.partition("=")
        name, ref = name.strip(), ref.strip()
        print(f"[fingerprint] replaying {name} ({ref}) ...", flush=True)
        pred = predicted_kicks(a.uuid, matches_dir, a.our_side, ref)
        sc = score(actual, pred)
        results[name] = {"ref": ref, **sc}
        print(f"  {name:10s} actual={sc['actual']} predicted={sc['predicted_unique']} "
              f"matched={sc['matched']} hit={sc['hit_pct']}%")
    if results:
        best = max(results.items(), key=lambda kv: (kv[1]["hit_pct"],
                                                    -kv[1]["med_ang_rad"]))
        vals = sorted((v["hit_pct"], -v["med_ang_rad"]) for v in results.values())
        ambiguous = len(vals) > 1 and (vals[-1][0] - vals[-2][0]) < 6.0
        out = {"uuid": a.uuid, "our_side": a.our_side,
               "best": "ambiguous" if ambiguous else best[0], "results": results}
        print(f"[fingerprint] best={'ambiguous' if ambiguous else best[0]}"
              f" (strict-hit gap<6pp -> ambiguous)")
        if a.json:
            Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1))
            print(f"[fingerprint] -> {a.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
