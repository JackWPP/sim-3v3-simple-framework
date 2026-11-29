"""Grab the champion.booster.tech JWT from the CDP-controlled Chrome and write /tmp/.champ_token.

Prereq: a Chrome with remote debugging on 127.0.0.1:9222, logged into champion.booster.tech.
  google-chrome --user-data-dir=/home/xgx/champ-profile --remote-debugging-port=9222 \
      --remote-allow-origins='*' https://champion.booster.tech
and /tmp/cdp2.js present (minimal CDP helper: node cdp2.js eval '<expr>').

Usage:  python3 tools/champ_token.py [--check]
  --check : only print current /tmp/.champ_token status and GET /player/me.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request

CDP = "/tmp/cdp2.js"
TOKEN_FILE = "/tmp/.champ_token"
API_ME = "https://api.booster.tech/api/v1/competition/player/me"


def fetch_from_browser() -> str | None:
    if not os.path.exists(CDP):
        print(f"[champ_token] missing {CDP}", file=sys.stderr)
        return None
    expr = 'localStorage.getItem("booster_auth_token")'
    try:
        out = subprocess.run(
            ["node", CDP, "eval", expr], capture_output=True, text=True, timeout=30,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[champ_token] cdp eval failed: {exc}", file=sys.stderr)
        return None
    if out.returncode != 0:
        print(f"[champ_token] cdp exit {out.returncode}: {out.stderr.strip()[:200]}", file=sys.stderr)
        return None
    try:
        payload = json.loads(out.stdout)
        tok = payload.get("value") if payload.get("type") == "string" else None
    except json.JSONDecodeError:
        tok = out.stdout.strip().strip('"')
    if not tok or not str(tok).startswith("ey"):
        print(f"[champ_token] no token in page localStorage (got {str(tok)[:40]!r})", file=sys.stderr)
        return None
    return str(tok)


def validate(tok: str) -> bool:
    req = urllib.request.Request(API_ME, headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read())
        print(f"[champ_token] player/me ok: {data.get('data', {}).get('nickname') or data.get('code')}")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[champ_token] validate failed: {exc}", file=sys.stderr)
        return False


def main() -> int:
    if "--check" in sys.argv:
        if os.path.exists(TOKEN_FILE):
            tok = open(TOKEN_FILE).read().strip()
            print(f"[champ_token] file token len={len(tok)}")
            return 0 if validate(tok) else 2
        print("[champ_token] no token file")
        return 2
    tok = fetch_from_browser()
    if not tok:
        print("NOT_LOGGED_IN: 请在 :99 的 Chrome 里登录 champion.booster.tech 后重试", file=sys.stderr)
        return 3
    if not validate(tok):
        return 2
    with open(TOKEN_FILE, "w") as f:
        f.write(tok)
    os.chmod(TOKEN_FILE, 0o600)
    print(f"[champ_token] saved {TOKEN_FILE} len={len(tok)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
