#!/usr/bin/env python3
"""记录线上 rating / 排名 / 官方战绩快照，追加到 docs/kb/online-matches/rating-log.md。

用法:
    python3 tools/rating_log.py              # 拉取在线数据并追加一行
    python3 tools/rating_log.py --json-only  # 只打印 JSON（不改文件）
需要 /tmp/.champ_token（过期会自动用 tools/champ_token.py 刷新）。
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.booster.tech"
TOK = Path("/tmp/.champ_token")
PLAYER_NAME = "Robot妙妙屋"
LOG = ROOT / "docs/kb/online-matches/rating-log.md"


def run(cmd: list[str], timeout: int = 60) -> str:
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")


def token() -> str:
    def _refresh() -> None:
        run([sys.executable, "tools/champ_token.py"], timeout=90)

    if not TOK.exists():
        _refresh()
    if not TOK.exists():
        raise SystemExit("no champion token")
    tok = TOK.read_text().strip()
    probe = get("/api/v1/credits/balance", tok)
    if probe.get("code") != 0 or "data" not in probe:
        _refresh()
        if not TOK.exists():
            raise SystemExit("no champion token after refresh")
        tok = TOK.read_text().strip()
    return tok


def get(path: str, tok: str) -> dict:
    out = run(["curl", "-s", "-m", "25", "-H", f"Authorization: Bearer {tok}", API + path])
    try:
        return json.loads(out)
    except Exception:  # noqa: BLE001
        return {"_raw": out[:300]}


def official_record(tok: str) -> dict:
    """官方赛我方 W/D/L 与最近 3 场结果。"""
    res = {"wins": 0, "draws": 0, "losses": 0, "recent": []}
    for page in range(1, 4):
        d = get(f"/api/v1/competition/matches?player_id=e60b5555-ca10-4ffc-a099-6bf925822fd2"
                f"&source=OFFICIAL&page={page}&page_size=50&ordering=-created_at", tok)
        items = (d.get("data") or {}).get("list") or []
        if not items:
            break
        for m in items:
            if m.get("state") != "finished":
                continue
            home = (m.get("home_team") or {}).get("name")
            away = (m.get("away_team") or {}).get("name")
            hs, as_ = m.get("home_score"), m.get("away_score")
            winner = m.get("winner")
            ours_home = home == PLAYER_NAME
            if winner == "draw":
                res["draws"] += 1
            elif (winner == "home" and ours_home) or (winner == "away" and not ours_home):
                res["wins"] += 1
            else:
                res["losses"] += 1
            if len(res["recent"]) < 3:
                res["recent"].append({
                    "created_at": m.get("created_at"), "state": m.get("state"),
                    "home": home, "away": away, "score": f"{hs}:{as_}",
                    "result": "W" if ((winner == "home") == ours_home and winner != "draw")
                    else ("D" if winner == "draw" else "L"),
                })
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json-only", action="store_true")
    args = ap.parse_args()

    tok = token()
    snap: dict = {"at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}

    # arena
    q = urllib.parse.quote(PLAYER_NAME)
    d = get(f"/api/v1/competition/arenas/3v3/leaderboard?page=1&page_size=20&search={q}", tok)
    entry = None
    for it in ((d.get("data") or {}).get("list") or []):
        if it.get("name") == PLAYER_NAME:
            entry = it
            break
    if entry:
        snap["arena"] = {k: entry.get(k) for k in ("rank", "rating", "wins", "draws", "losses", "level", "placement_status")}

    # official standing + record
    st = get("/api/v1/competition/seasons/s2/teams/me/standing", tok)
    snap["official_standing"] = (st.get("data") or {})
    snap["official_record"] = official_record(tok)

    # credits + default code
    bal = get("/api/v1/credits/balance", tok)
    snap["credits"] = str(((bal.get("data") or {}).get("balance")))
    codes = get("/api/v1/competition/3v3/codes", tok)
    for it in (((codes.get("data") or {}).get("items")) or []):
        if it.get("is_default"):
            snap["default_code"] = {"version": it.get("version"), "name": it.get("display_name"),
                                    "sha256": str(it.get("sha256"))[:16]}
            break

    print(json.dumps(snap, ensure_ascii=False, indent=1))
    if args.json_only:
        return 0

    LOG.parent.mkdir(parents=True, exist_ok=True)
    header = ("# 线上 rating / 排名日志\n\n"
              "| 时间 | arena rank/rating | W/D/L | 官方 stage/rank | 官方 W/D/L | credits | 默认代码 |\n"
              "|---|---|---|---|---|---|---|\n")
    if not LOG.exists():
        LOG.write_text(header)
    a = snap.get("arena") or {}
    o = snap.get("official_record") or {}
    os_ = snap.get("official_standing") or {}
    dc = snap.get("default_code") or {}
    row = (f"| {snap['at']} | {a.get('rank')}/{a.get('rating')} | "
           f"{a.get('wins')}/{a.get('draws')}/{a.get('losses')} | "
           f"{os_.get('stage')}/{os_.get('rank')} | {o.get('wins')}/{o.get('draws')}/{o.get('losses')} | "
           f"{snap.get('credits')} | v{dc.get('version')} {dc.get('name')} |\n")
    with LOG.open("a") as f:
        f.write(row)
    print(f"[rating_log] appended -> {LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
