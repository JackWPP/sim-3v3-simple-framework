#!/usr/bin/env python3
"""Verify what a built .agent package actually contains (zip of src modules).

We have several candidate branches whose .agent files differ in subtle ways;
before a match we must be sure which mechanisms the shipped package carries.
This tool unzips the package, finds main.py / player.py / param.py and greps a
fixed list of mechanism markers, printing a compact table.

Usage:
  python3 tools/verify_agent_pkg.py build/candidates/v49-kickgate.agent \
      [--expect intercept,line_recover] [--forbid omni_chase,space_kick]
Exit code 1 if any expected marker is missing or forbidden marker present.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

MARKERS = {
    # name: (module, needle)
    "line_recover": ("player.py", "guard:line_recover"),
    "intercept": ("player.py", "attack:intercept"),
    "omni_chase": ("player.py", "attack:omni_chase"),
    "force_kick_deadcode": ("main.py", "setplay:force_kick"),
    "emergency_kick": ("main.py", "setplay:emergency_kick"),
    "space_kick": ("main.py", "_space_kick_target"),
    "kick_gate_param": ("param.py", "KICK_CHASE_MAX_BALL_SPEED_MPS"),
    "omni_param": ("param.py", "CHASE_OMNI_DIST_M"),
}


def load(pkg: str) -> dict[str, str]:
    out: dict[str, str] = {}
    with zipfile.ZipFile(pkg) as z:
        for n in z.namelist():
            for mod in ("main.py", "player.py", "param.py"):
                if n.endswith("/" + mod) or n == mod:
                    out.setdefault(mod, z.read(n).decode("utf-8", "replace"))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pkg")
    ap.add_argument("--expect", default="", help="comma list of markers that must be present")
    ap.add_argument("--forbid", default="", help="comma list of markers that must be absent")
    args = ap.parse_args()

    p = Path(args.pkg)
    if not p.exists():
        sys.exit(f"package not found: {p}")
    raw = p.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    src = load(str(p))
    found = {name: (src.get(mod, "").find(needle) >= 0) for name, (mod, needle) in MARKERS.items()}

    print(f"pkg   : {p}")
    print(f"size  : {len(raw)} B")
    print(f"sha256: {sha}")
    print("markers:")
    for name, ok in found.items():
        print(f"  {'YES' if ok else 'no '}  {name}")

    missing = [m for m in args.expect.split(",") if m and not found.get(m)]
    forbidden = [m for m in args.forbid.split(",") if m and found.get(m)]
    if missing:
        print(f"FAIL missing expected markers: {missing}")
    if forbidden:
        print(f"FAIL forbidden markers present: {forbidden}")
    if missing or forbidden:
        sys.exit(1)
    print("VERIFY_OK")


if __name__ == "__main__":
    main()
