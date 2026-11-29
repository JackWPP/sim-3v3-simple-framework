#!/usr/bin/env python3
"""Auto-scout our next official opponent (token + public replays).

Called by tools/official_round_watch.py before each round. Reads
/seasons/s2/teams/me/next-match, and if the opponent (or their match uuid)
changed since last time, fetches their recent OFFICIAL replays via
tools/opponent_scout.py and writes docs/kb/reviews/scout-<name>.md.

State: /tmp/.scout-state.json  (per opponent name -> player_id/match_uuid/out/at)

Usage:
  python3 tools/auto_scout_next.py [--out-dir docs/kb/reviews] [--limit 4]
                                   [--force] [--check]
Exit 0 unless scout download fails.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.booster.tech/api/v1/competition"
TOK = Path("/tmp/.champ_token")
STATE = Path("/tmp/.scout-state.json")


def _curl_json(url: str, tok: str | None = None, timeout: int = 25) -> dict:
    cmd = ["curl", "-s", "-m", str(timeout)]
    if tok:
        cmd += ["-H", f"Authorization: Bearer {tok}"]
    cmd.append(url)
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except Exception:  # noqa: BLE001
        return {}


def _refresh_token() -> None:
    subprocess.run([sys.executable, "tools/champ_token.py"], cwd=str(ROOT),
                   capture_output=True, text=True, timeout=120)


def _token() -> str:
    if not TOK.exists():
        _refresh_token()
    if not TOK.exists():
        raise SystemExit("no champion token")
    tok = TOK.read_text().strip()
    if _curl_json(f"{API}/player/me", tok).get("code") != 0:
        _refresh_token()
        if not TOK.exists():
            raise SystemExit("no champion token after refresh")
        tok = TOK.read_text().strip()
    return tok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="docs/kb/reviews")
    ap.add_argument("--limit", type=int, default=4)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--check", action="store_true", help="print decision, do not download")
    a = ap.parse_args()

    tok = _token()
    data = (_curl_json(f"{API}/seasons/s2/teams/me/next-match", tok).get("data") or {})
    if not data or data.get("state") == "finished":
        print("no next match")
        return 0
    opp = data.get("opponent") or {}
    name = opp.get("name") or ""
    pid = opp.get("player_id") or ""
    uuid = data.get("match_uuid") or ""
    scheduled = data.get("scheduled_at") or ""
    if not pid:
        print("no opponent player_id")
        return 0

    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    prev = state.get(name) or {}
    out = Path(a.out_dir) / ("scout-" + (re.sub(r"[^\w.-]+", "_", name)[:40] or pid[:8]) + ".md")
    up_to_date = (prev.get("match_uuid") == uuid and prev.get("out") == str(out)
                  and out.exists())
    if up_to_date and not a.force:
        print(f"already scouted {name} for {uuid[:8]}")
        return 0
    print(f"[scout] {name} ({pid[:8]}) match={uuid[:8]} scheduled={scheduled} -> {out}")
    if a.check:
        print("[scout] check mode: skip download")
        return 0

    r = subprocess.run(
        [sys.executable, "tools/opponent_scout.py", "--player-id", pid,
         "--player-name", name, "--limit", str(a.limit), "--out", str(out)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=1800,
    )
    if r.returncode != 0:
        print("[scout] failed: " + (r.stderr or r.stdout)[-300:])
        return 1
    state[name] = {"player_id": pid, "match_uuid": uuid, "out": str(out),
                   "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    print(f"[scout] done -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
