#!/usr/bin/env python3
"""Ship an agent package as the account default code, in one command.

Steps: refresh token (Chrome/CDP) -> upload (upload-url -> OSS -> /codes) ->
verify new default version -> write /tmp/.ship-state.json for the watcher.

Usage:
    python3 tools/ship_now.py build/candidates/v49-kickgate.agent \
        --display-name com.example.lqinternalmatch-v4.9
Exit code 0 = default code switched and verified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(cmd: list[str]) -> str:
    out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    sys.stdout.write(out.stdout)
    if out.returncode != 0:
        sys.stderr.write(out.stderr)
        raise SystemExit(f"command failed ({out.returncode}): {' '.join(cmd)}")
    return out.stdout


def api_json(method: str, path: str, body: dict | None = None) -> dict:
    """Call the competition API from the logged-in champion tab (fetch + localStorage token).

    Needs tools/champ_token.py to have refreshed the browser token; the page context
    avoids the 30-minute token TTL problem entirely.
    """
    if path.startswith("/"):
        url = "https://api.booster.tech" + path
    else:
        url = path
    body_js = "null" if body is None else json.dumps(json.dumps(body))
    expr = (
        "(async()=>{"
        "const t=localStorage.getItem('booster_auth_token');"
        f"const r=await fetch({json.dumps(url)},{{method:{json.dumps(method)},"
        "headers:{'Content-Type':'application/json','Authorization':'Bearer '+(t||'')},"
        f"body:{body_js}}});"
        "return {status:r.status, body:await r.text()};})()"
    )
    out = run(["node", "/tmp/cdp2.js", "eval", expr])
    line = [ln for ln in out.splitlines() if ln.strip().startswith("{")]
    payload = json.loads(line[-1]) if line else {}
    value = payload.get("value") if isinstance(payload, dict) else None
    if not isinstance(value, dict):
        return {"status": None, "body": None, "raw": payload}
    return value


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("agent")
    ap.add_argument("--display-name", required=True)
    ap.add_argument("--no-default", action="store_true")
    args = ap.parse_args()

    agent = (ROOT / args.agent).resolve()
    if not agent.exists():
        raise SystemExit(f"missing agent: {agent}")
    size = agent.stat().st_size
    sha = hashlib.sha256(agent.read_bytes()).hexdigest()
    print(f"[ship] agent={agent.name} size={size} sha256={sha}")

    # 1) token (30 min TTL, refresh via CDP)
    run([sys.executable, "tools/champ_token.py"])
    token_file = Path("/tmp/.champ_token")
    if not token_file.exists() or not token_file.read_text().strip():
        raise SystemExit("no token after champ_token.py (not logged in?)")
    token = token_file.read_text().strip()

    # 2) upload-url
    up = api_json("POST", "/api/v1/competition/3v3/codes/upload-url",
                  {"filename": agent.name, "size": size})
    data = (up.get("body") or {})
    if isinstance(data, str):
        data = json.loads(data)
    d = data.get("data") or data
    file_key, upload_url = d.get("file_key"), d.get("upload_url")
    if not file_key or not upload_url:
        raise SystemExit(f"upload-url failed: {up}")
    headers = d.get("headers") or {"Content-Type": "application/octet-stream"}
    print(f"[ship] upload-url ok file_key={file_key[:24]}…")

    # 3) PUT to OSS presigned url
    hdrs: list[str] = []
    for k, v in headers.items():
        hdrs += ["-H", f"{k}: {v}"]
    res = subprocess.run(["curl", "-sS", "-m", "300", "-X", "PUT", *hdrs,
                          "--data-binary", f"@{agent}", upload_url],
                         capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit(f"PUT failed: {res.stderr[:300]}")

    # 4) register code
    body = {"code_file_key": file_key, "file_size": size, "sha256": sha,
            "display_name": args.display_name,
            "set_default": False if args.no_default else True}
    reg = api_json("POST", "/api/v1/competition/3v3/codes", body)
    print(f"[ship] register -> {json.dumps(reg, ensure_ascii=False)[:300]}")

    # 5) verify default
    time.sleep(1.0)
    codes = api_json("GET", "/api/v1/competition/3v3/codes")
    payload = codes.get("body") or codes
    if isinstance(payload, str):
        payload = json.loads(payload)
    payload = payload.get("data") or payload
    items = payload.get("items") or []
    default = next((it for it in items if it.get("is_default")), None)
    if args.no_default:
        print("[ship] --no-default: skip default verification")
        return 0
    if not default:
        raise SystemExit("no default code found after upload")
    if default.get("sha256") != sha:
        raise SystemExit(f"default sha mismatch: got {default.get('sha256')} want {sha}")
    state = {"agent": args.agent, "sha256": sha,
             "display_name": args.display_name,
             "version": default.get("version"),
             "shipped_at": default.get("create_time"),
             "verified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    Path("/tmp/.ship-state.json").write_text(json.dumps(state, ensure_ascii=False, indent=1))
    print(f"[ship] DEFAULT OK version={state['version']} sha={sha[:16]}… state=/tmp/.ship-state.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
