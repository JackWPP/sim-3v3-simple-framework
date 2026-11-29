#!/usr/bin/env python3
"""Auto-ship a prepared .agent the moment a champion login becomes available.

Polls every ``--interval`` seconds for a valid token (``/tmp/.champ_token`` or
by scraping the CDP-controlled Chrome via ``tools/champ_token.py``).  As soon as
one is available it uploads the requested package with ``tools/online_submit.py``
and verifies that the new code version is the default one.

This lets the team ship a hotfix without any manual step after the user logs in.

Usage:
  python3 tools/autoship.py --agent build/com.example.lqinternalmatch-1.1.0.agent \
      --display-name com.example.lqinternalmatch-v4.6 --minutes 720
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

API = "https://api.booster.tech/api/v1/competition/3v3/codes"
TOKEN = "/tmp/.champ_token"
LOG = "/tmp/autoship.log"


def log(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def read_token() -> str:
    try:
        t = open(TOKEN).read().strip()
        return t if len(t) > 100 else ""
    except Exception:  # noqa: BLE001
        return ""


def check_token(tok: str) -> bool:
    req = urllib.request.Request(
        "https://api.booster.tech/api/v1/competition/player/me",
        headers={"Authorization": "Bearer " + tok, "User-Agent": "Mozilla/5.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode()).get("status") == 200
    except Exception:  # noqa: BLE001
        return False


def list_codes(tok: str) -> list[dict]:
    req = urllib.request.Request(API, headers={"Authorization": "Bearer " + tok, "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read().decode())
    return ((d.get("data") or {}).get("list")) or []


def our_results(tok: str, player_id: str) -> list[dict]:
    url = (f"https://api.booster.tech/api/v1/competition/matches?player_id={player_id}"
           "&source=OFFICIAL&page_size=20&ordering=-created_at")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        items = ((json.loads(r.read().decode()).get("data") or {}).get("list")) or []
    out = []
    for m in items:
        if m.get("state") != "finished":
            continue
        home = (m.get("home_team") or {}).get("name")
        hold = (m.get("home_team") or {}).get("id") == player_id
        gf, ga = m.get("home_score"), m.get("away_score")
        if not hold:
            gf, ga = ga, gf
        out.append({"uuid": m.get("match_uuid") or m.get("id"), "created_at": m.get("created_at"),
                    "gf": gf, "ga": ga, "win": (gf or 0) > (ga or 0)})
    return out


def watch_and_maybe_rollback(tok: str, a) -> int:
    log(f"watching official matches for {a.watch_matches_minutes} min (rollback armed)")
    end = time.time() + a.watch_matches_minutes * 60
    start_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 300))
    seen: set[str] = set()
    while time.time() < end:
        try:
            res = [r for r in our_results(tok, a.player_id) if (r["created_at"] or "") >= start_at]
        except Exception as exc:  # noqa: BLE001
            log(f"match poll failed: {exc}")
            time.sleep(120)
            continue
        new = [r for r in res if r["uuid"] not in seen]
        for r in new:
            seen.add(r["uuid"])
            log(f"official {r['uuid'][:8]} {r['gf']}:{r['ga']} {'W' if r['win'] else 'L/D'}")
        losses = [r for r in res if not r["win"] and (r["gf"] or 0) == 0]
        if len(losses) >= 2 and len(res) >= 2:
            log(f"ROLLBACK triggered: {len(losses)} goalless non-wins / {len(res)} matches")
            rr = subprocess.run(
                [sys.executable, "tools/online_submit.py", a.rollback_agent,
                 "--display-name", a.rollback_name or "rollback-v4.5b"],
                capture_output=True, text=True, timeout=300,
            )
            log(f"rollback submit rc={rr.returncode} out={rr.stdout.strip()[-300:]}")
            return 0 if rr.returncode == 0 else 1
        time.sleep(120)
    log("match watch timeout; no rollback")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True)
    ap.add_argument("--display-name", required=True)
    ap.add_argument("--minutes", type=float, default=720)
    ap.add_argument("--interval", type=float, default=30)
    ap.add_argument("--sha256", default="")
    ap.add_argument("--watch-matches-minutes", type=float, default=0)
    ap.add_argument("--rollback-agent", default="")
    ap.add_argument("--rollback-name", default="")
    ap.add_argument("--player-id", default="e60b5555-ca10-4ffc-a099-6bf925822fd2")
    a = ap.parse_args()
    if a.sha256:
        import hashlib
        h = hashlib.sha256(open(a.agent, "rb").read()).hexdigest()
        if h != a.sha256:
            log(f"ABORT sha mismatch {h} != {a.sha256}")
            return 2
    end = time.time() + a.minutes * 60
    log(f"waiting for login ({a.agent} -> {a.display_name})")
    while time.time() < end:
        tok = read_token()
        if not tok or not check_token(tok):
            subprocess.run([sys.executable, "tools/champ_token.py"], capture_output=True, timeout=90)
            tok = read_token()
        if tok and check_token(tok):
            log("token valid -> shipping")
            r = subprocess.run(
                [sys.executable, "tools/online_submit.py", a.agent, "--display-name", a.display_name],
                capture_output=True, text=True, timeout=300,
            )
            log(f"submit rc={r.returncode} out={r.stdout.strip()[-400:]} err={r.stderr.strip()[-200:]}")
            try:
                codes = list_codes(tok)
                for c in codes[:5]:
                    log(f"code ver={c.get('version')} name={c.get('display_name')} default={c.get('is_default')} sha={str(c.get('sha256'))[:16]}")
            except Exception as exc:  # noqa: BLE001
                log(f"verify failed: {exc}")
            if r.returncode != 0:
                return 1
            try:
                import datetime as _dt, json as _json, hashlib as _hl
                _sha = _hl.sha256(open(a.agent, "rb").read()).hexdigest()
                _json.dump(
                    {"agent": a.agent, "sha256": _sha, "display_name": a.display_name,
                     "shipped_at": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
                    open("/tmp/.ship-state.json", "w"),
                )
                log("ship-state written -> /tmp/.ship-state.json")
            except Exception as exc:  # noqa: BLE001
                log(f"ship-state failed: {exc}")
            if a.watch_matches_minutes > 0 and a.rollback_agent:
                return watch_and_maybe_rollback(tok, a)
            return 0
        time.sleep(a.interval)
    log("timeout, no login")
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
