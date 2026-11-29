#!/usr/bin/env python3
"""Watch OFFICIAL matches of our player via the public API (no login needed).

Polls ``/competition/matches?player_id=...&source=OFFICIAL`` every ``--interval``
seconds, and for every newly *finished* match downloads its replay
(final.json + segments via curl) into ``--out-dir`` so the analyst can review it.
Also prints a one-line summary per new match and appends it to
``--log`` (default /tmp/official-rounds.md).

Usage:
  python3 tools/official_round_watch.py --once
  python3 tools/official_round_watch.py --minutes 120 --interval 60
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

API = "https://api.booster.tech/api/v1/competition"
PLAYER_ID = "e60b5555-ca10-4ffc-a099-6bf925822fd2"
STATE = "/tmp/.official-seen.json"
LOG = "/tmp/official-rounds.md"


def get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def curl(url: str, path: str) -> bool:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    r = subprocess.run(["curl", "-sSL", "-m", "300", "-o", path, url], capture_output=True)
    return r.returncode == 0 and os.path.exists(path) and os.path.getsize(path) > 0


def load_seen() -> list[str]:
    try:
        return json.load(open(STATE))
    except Exception:  # noqa: BLE001
        return []


def save_seen(ids: list[str]) -> None:
    json.dump(ids[-500:], open(STATE, "w"))


def fmt(m: dict) -> str:
    home = (m.get("home_team") or {}).get("name")
    away = (m.get("away_team") or {}).get("name")
    our_home = home == "Robot妙妙屋"
    gf, ga = (m.get("home_score"), m.get("away_score"))
    if not our_home:
        gf, ga = ga, gf
    return (f"{m.get('created_at','')[5:16]} | {'W' if (gf or 0) > (ga or 0) else ('D' if gf == ga else 'L')} "
            f"| {gf}:{ga} | vs {away if our_home else home} | {m.get('match_uuid') or m.get('id')}")


def archive(uuid: str, out_dir: str) -> bool:
    detail = get_json(f"{API}/matches/{uuid}")
    data = detail.get("data") or {}
    os.makedirs(out_dir, exist_ok=True)
    json.dump(data, open(os.path.join(out_dir, f"{uuid}.json"), "w"), ensure_ascii=False)
    manifest_url = ((data.get("realtime_replay") or {}).get("manifest_url"))
    if not manifest_url:
        return False
    manifest = get_json(manifest_url)
    json.dump(manifest, open(os.path.join(out_dir, f"{uuid}-manifest.json"), "w"), ensure_ascii=False)
    base = manifest_url.rsplit("/", 1)[0] + "/"
    seg_dir = os.path.join(out_dir, f"{uuid}-segments")
    os.makedirs(seg_dir, exist_ok=True)
    ok = 0
    for seg in manifest.get("segments") or []:
        path = seg.get("path") or seg.get("url")
        if path and curl(base + path, os.path.join(seg_dir, os.path.basename(path))):
            ok += 1
    print(f"  archived {uuid}: {ok} segments -> {seg_dir}")
    return ok > 0


def once(out_dir: str, log: str) -> int:
    seen = load_seen()
    url = f"{API}/matches?player_id={PLAYER_ID}&source=OFFICIAL&page_size=50&ordering=-created_at"
    items = (get_json(url).get("data") or {}).get("list") or []
    new = [m for m in items if (m.get("match_uuid") or m.get("id")) not in seen]
    new.reverse()  # oldest first
    for m in new:
        uuid = m.get("match_uuid") or m.get("id")
        if m.get("state") != "finished":
            print(f"  new but not finished: {fmt(m)} (state={m.get('state')})")
            continue
        line = fmt(m)
        print(line)
        archive(uuid, out_dir)
        with open(log, "a") as f:
            f.write("- " + line + "\n")
        seen.append(uuid)
        save_seen(seen)
    if not new:
        print("no new official matches")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--minutes", type=float, default=0)
    ap.add_argument("--interval", type=float, default=60)
    ap.add_argument("--out-dir", default="/tmp/official")
    ap.add_argument("--log", default=LOG)
    a = ap.parse_args()
    once(a.out_dir, a.log)
    if a.once or a.minutes <= 0:
        return 0
    end = time.time() + a.minutes * 60
    while time.time() < end:
        time.sleep(a.interval)
        try:
            once(a.out_dir, a.log)
        except Exception as exc:  # noqa: BLE001
            print(f"[watch] error: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
