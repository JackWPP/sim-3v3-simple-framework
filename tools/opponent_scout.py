#!/usr/bin/env python3
"""Public-data opponent scout (no login needed).

Fetch recent OFFICIAL matches of a player (uuid via `player_id` query), download
their replays (manifest + segments), and summarise: results, goals timeline,
penalties, restart mix, touch counts and ball-half occupancy.

Usage:
  python3 tools/opponent_scout.py --player-id <uuid> [--player-name NAME]
                                  [--limit 4] [--out docs/kb/reviews/scout-<name>.md]
"""
from __future__ import annotations

import argparse
import gzip
import json
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

API = "https://api.booster.tech/api/v1/competition"


def curl_json(url: str) -> dict:
    out = subprocess.run(
        ["curl", "-s", "-m", "40", "-H", "Accept: application/json", url],
        capture_output=True, text=True, check=False,
    ).stdout
    return json.loads(out)


def curl_download(url: str, dst: Path) -> bool:
    r = subprocess.run(["curl", "-sL", "-m", "120", "-o", str(dst), url], capture_output=True)
    return r.returncode == 0 and dst.exists() and dst.stat().st_size > 0


def fetch_matches(player_id: str, limit: int = 8) -> list[dict]:
    q = urllib.parse.urlencode(
        {"player_id": player_id, "source": "OFFICIAL", "page": 1,
         "page_size": max(limit * 3, 12), "ordering": "-created_at"}
    )
    data = curl_json(f"{API}/matches?{q}")
    rows = (data.get("data") or {}).get("list") or []
    return [m for m in rows if m.get("state") == "finished"][:limit]


def ensure_replay(match_uuid: str, cache: Path) -> dict | None:
    detail_path = cache / f"{match_uuid}.json"
    if detail_path.exists():
        detail = json.loads(detail_path.read_text())
    else:
        detail = curl_json(f"{API}/matches/{match_uuid}")
        detail_path.write_text(json.dumps(detail))
    data = detail.get("data") or detail
    replay = data.get("realtime_replay") or {}
    manifest_url = replay.get("manifest_url")
    if not manifest_url:
        return None
    manifest_path = cache / f"{match_uuid}-manifest.json"
    if not manifest_path.exists():
        if not curl_download(manifest_url, manifest_path):
            return None
    manifest = json.loads(manifest_path.read_text())
    base = manifest_url.rsplit("/", 1)[0]
    seg_dir = cache / f"{match_uuid}-segments"
    seg_dir.mkdir(exist_ok=True)
    for seg in manifest.get("segments") or []:
        name = seg.get("path")
        if not name:
            continue
        target = seg_dir / name
        if target.exists() and target.stat().st_size > 0:
            continue
        if not curl_download(f"{base}/{name}", target):
            return None
    return {"detail": data, "manifest": manifest, "seg_dir": seg_dir}


def load_frames(seg_dir: Path):
    for path in sorted(seg_dir.glob("*.jsonl.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    yield json.loads(line)


def summarise(match: dict, replay: dict, our_team_id: str | None) -> dict:
    data = replay["detail"]
    manifest = replay["manifest"]
    home = (data.get("home_team") or {})
    away = (data.get("away_team") or {})
    result = data.get("result") or {}
    events = manifest.get("events") or []
    types: dict[str, int] = {}
    goals = []
    penalties = []
    touch = {"home": 0, "away": 0}
    for ev in events:
        t = ev.get("type")
        types[t] = types.get(t, 0) + 1
        if t == "goal":
            actor = ev.get("actor") or {}
            goals.append((ev.get("timing", {}).get("timeRemaining"), actor.get("side"),
                          ev.get("message", {}).get("fallback") or ev.get("message")))
        elif t == "penalty":
            actor = ev.get("actor") or {}
            evd = (ev.get("evidence") or {}).get("ruleId")
            penalties.append((ev.get("timing", {}).get("timeRemaining"), actor.get("side"), evd))
        elif t == "ball_touch":
            actor = ev.get("actor") or {}
            side = actor.get("side")
            if side in touch:
                touch[side] += 1
    # ball-half occupancy per frames
    home_half_frames = 0
    away_half_frames = 0
    total = 0
    for fr in load_frames(replay["seg_dir"]):
        ball = (fr.get("ball") or {}).get("position") or []
        if len(ball) < 2:
            continue
        total += 1
        if ball[0] <= 0:
            home_half_frames += 1
        else:
            away_half_frames += 1
    # which side is the scouted player
    side = None
    if our_team_id:
        for s, team in (("home", home), ("away", away)):
            if our_team_id in json.dumps(team):
                side = s
    return {
        "uuid": data.get("match_uuid") or data.get("id"),
        "created_at": data.get("created_at"),
        "home": home.get("name"), "away": away.get("name"),
        "home_score": result.get("home_score"), "away_score": result.get("away_score"),
        "winner": result.get("winner"),
        "our_side": side,
        "goals": goals,
        "penalties": penalties,
        "event_types": types,
        "touch": touch,
        "frames": total,
        "home_half_pct": round(100.0 * home_half_frames / total, 1) if total else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--player-id", required=True)
    ap.add_argument("--player-name", default="opponent")
    ap.add_argument("--limit", type=int, default=4)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    cache = Path(tempfile.gettempdir()) / "scout"
    cache.mkdir(parents=True, exist_ok=True)
    matches = fetch_matches(args.player_id, args.limit)
    print(f"[scout] {len(matches)} finished OFFICIAL matches")
    rows = []
    for m in matches:
        uuid = m.get("match_uuid") or m.get("id")
        if not uuid:
            continue
        replay = ensure_replay(uuid, cache)
        if not replay:
            print(f"[scout] {uuid}: replay unavailable")
            continue
        s = summarise(m, replay, args.player_id)
        s["score_from_opponent"] = (
            f"{s['home_score']}:{s['away_score']}" if s["our_side"] == "home" else f"{s['away_score']}:{s['home_score']}"
        )
        rows.append(s)
        print(f"[scout] {uuid} {s['created_at']} {s['home']} {s['home_score']}:{s['away_score']} {s['away']} side={s['our_side']}")

    lines = [f"# 对手侦察：{args.player_name}（player_id {args.player_id}）", ""]
    wins = draws = losses = 0
    gf = ga = 0
    for s in rows:
        if s["our_side"] == "home":
            hs, as_ = s["home_score"], s["away_score"]
        else:
            hs, as_ = s["away_score"], s["home_score"]
        gf += hs; ga += as_
        if hs > as_: wins += 1
        elif hs == as_: draws += 1
        else: losses += 1
    lines.append(f"- 近 {len(rows)} 场官方：**{wins}W {draws}D {losses}L**，进 {gf} 失 {ga}")
    lines.append("")
    lines.append("| 时间 | 对手 | 比分(他:对方) | 触球(主/客) | 球在主队半场 | 重启类事件 | 罚单 |")
    lines.append("|---|---|---|---|---|---|---|")
    for s in rows:
        restarts = {k: v for k, v in s["event_types"].items() if k.endswith("_setup")}
        pens = [p for p in s["penalties"] if p[1] == s["our_side"]]
        lines.append(
            f"| {s['created_at']} | {s['away'] if s['our_side']=='home' else s['home']} | "
            f"{s['score_from_opponent']} | {s['touch']['home']}/{s['touch']['away']} | {s['home_half_pct']}% | "
            f"{restarts} | {len(pens)} |"
        )
    lines.append("")
    lines.append("## 逐场进球/罚单")
    for s in rows:
        lines.append(f"### {s['uuid']}（{s['created_at']}，他={s['our_side']}）")
        lines.append(f"- 进球: {s['goals']}")
        lines.append(f"- 罚单: {s['penalties']}")
        lines.append(f"- 事件计数: {json.dumps(s['event_types'], ensure_ascii=False, sort_keys=True)}")
        lines.append("")
    out = Path(args.out) if args.out else Path(f"docs/kb/reviews/scout-{args.player_name}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines))
    print(f"[scout] -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
