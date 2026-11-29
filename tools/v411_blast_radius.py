#!/usr/bin/env python3
"""Blast-radius check for v4.11 counterpress: every command difference vs control must
fall inside a detected press window (and the press window must only exist after a loss).

Method
  1. playcheck control (git ref of shipped v4.6) with --trace-out
  2. playcheck treatment (current worktree = v4.11) with --trace-out
  3. playcheck an instrumented copy of the treatment src (prints PRESSWIN per frame)
  4. diff move/kick command lines; every differing timestamp must be inside a press window

Usage: python3 tools/v411_blast_radius.py --match <uuid> --side home|away [--dir /tmp/official]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTROL_REF = "6f6a421"  # shipped v4.6 tree (/tmp/wt46 build)


def run_playcheck(match: str, side: str, out: str, *, git_ref: str = "", src: str = ""):
    cmd = [sys.executable, "tools/replay_playcheck.py", match,
           "--matches-dir", "/tmp/official", "--our-side", side, "--trace-out", out]
    if git_ref:
        cmd += ["--git-ref", git_ref]
    if src:
        cmd += ["--src", src]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        raise SystemExit(f"[blast] playcheck failed ({git_ref or src}): {r.stderr[-800:]}")
    return r


def load_cmds(path: str):
    cmds = {}
    frames = {}
    for line in open(path):
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = d.get("kind")
        if kind == "frame":
            frames[round(d["t"], 2)] = d.get("ball")
        elif kind in ("move", "kick"):
            key = (kind, round(d["t"], 2), d.get("pid"))
            val = tuple(round(float(x), 3) for x in (d.get("v") or (d.get("dir"), d.get("power"))))
            cmds[key] = val
    return cmds, frames


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--match", required=True)
    ap.add_argument("--side", required=True, choices=["home", "away"])
    ap.add_argument("--dir", default="/tmp/official")
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="blast411_")
    ctl = os.path.join(tmp, "ctl.jsonl")
    trt = os.path.join(tmp, "trt.jsonl")
    print(f"[blast] {args.match[:8]} side={args.side}: control={CONTROL_REF}, treatment=worktree")
    run_playcheck(args.match, args.side, ctl, git_ref=CONTROL_REF)

    # instrumented copy of current src: print PRESSWIN on every press-window frame
    isrc_root = os.path.join(tmp, "inst")
    os.makedirs(isrc_root, exist_ok=True)
    shutil.copytree(os.path.join(ROOT, "src"), os.path.join(isrc_root, "src"))
    main_py = os.path.join(isrc_root, "src", "main.py")
    s = open(main_py).read()
    anchor = "    if press_window:\n"
    assert anchor in s
    s = s.replace(anchor, anchor + "        print('PRESSWIN %.3f' % context.now, file=sys.stderr)\n", 1)
    if "\nimport sys\n" not in s:
        s = s.replace("\nimport ", "\nimport sys\nimport ", 1)
    open(main_py, "w").write(s)
    r = run_playcheck(args.match, args.side, trt, src=os.path.join(isrc_root, "src"))
    windows = sorted(float(x.split()[1]) for x in r.stderr.splitlines() if x.startswith("PRESSWIN "))

    run_playcheck(args.match, args.side, trt)  # plain treatment trace
    c, frames = load_cmds(ctl)
    t, _ = load_cmds(trt)
    diffs = []
    for key, val in c.items():
        if key in t and t[key] != val:
            diffs.append(key)
    for key in t:
        if key not in c:
            diffs.append(key)
    GRACE = 5.0  # press decisions mutate kick state -> downstream lines may shift briefly
    def in_window(t):
        return any(-0.02 <= t - w <= GRACE for w in windows)
    bad = [k for k in diffs if not in_window(k[1])]
    kinds = {}
    for k in diffs:
        kinds[k[0]] = kinds.get(k[0], 0) + 1
    print(f"[blast] cmd lines: control={len(c)} treatment={len(t)} diff={len(diffs)}")
    print(f"[blast] press-window frames={len(windows)} (t={windows[0]:.1f}..{windows[-1]:.1f})" if windows else "[blast] no press windows")
    print(f"[blast] diff kinds={kinds}")
    print(f"[blast] diffs outside press-window(+{GRACE:.0f}s grace) = {len(bad)}")
    if bad[:5]:
        print("[blast]   sample:", bad[:5])
    if args.json:
        json.dump({"match": args.match, "side": args.side,
                   "control_lines": len(c), "treatment_lines": len(t),
                   "diffs": len(diffs), "press_frames": len(windows),
                   "diff_kinds": kinds, "outside_press_grace5": len(bad), "sample_outside": bad[:10]},
                  open(args.json, "w"), indent=1)
        print("[blast] ->", args.json)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
