#!/usr/bin/env python3
"""Benchmark our attack/execution metrics against arena leaderboard top players.

For each of the top-N arena players (requires a valid champion token for the
leaderboard endpoint), pick their most recent finished match that has a replay,
download it, and compute the same touch/kick metrics we compute for ourselves:

  touches, shot-proxy share (>=3.5 m/s within 0.45 s), median shot distance,
  retained share (next touch by same team within 4 s),
  kick sessions, kick hit rate (session matched to any touch of same team).

Our own baseline numbers are computed from /tmp/official archives (our side
detected by team name "Robot妙妙屋").

Usage:
  python3 tools/leader_benchmark.py [--top 5] [--cache /tmp/bench] [--out docs/kb/reviews/leader-benchmark.md]
"""
from __future__ import annotations

import argparse
import bisect
import gzip
import json
import math
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import opponent_scout as scout  # noqa: E402

API = "https://api.booster.tech/api/v1/competition"
OUR_TEAM_NAME = "Robot妙妙屋"
TOKEN_FILE = Path("/tmp/.champ_token")


def token() -> str:
    if not TOKEN_FILE.exists() or time.time() - TOKEN_FILE.stat().st_mtime > 25 * 60:
        subprocess.run([sys.executable, str(ROOT / "tools/champ_token.py")], capture_output=True)
    return TOKEN_FILE.read_text().strip()


def api_get(path: str, tok: str) -> dict:
    import subprocess as sp

    cmd = ["curl", "-s", "-m", "25", "-H", f"Authorization: Bearer {tok}", f"{API}{path}"]
    out = sp.run(cmd, capture_output=True, text=True).stdout
    return json.loads(out)


def frames(manifest: dict, seg_dir: Path):
    for seg in manifest.get("segments") or []:
        fp = seg_dir / Path(seg.get("path") or "").name
        if not fp.exists():
            continue
        with gzip.open(fp, "rt") as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)


def team_side(detail: dict, team_name: str) -> str | None:
    h = (detail.get("home_team") or {}).get("name")
    a = (detail.get("away_team") or {}).get("name")
    if h == team_name:
        return "home"
    if a == team_name:
        return "away"
    return None


def metrics_for(detail: dict, manifest: dict, seg_dir: Path, team_name: str) -> dict | None:
    side = team_side(detail, team_name)
    if side is None:
        return None
    team_no = 1 if side == "home" else 2
    touches = sorted(
        (float(e.get("simTime") or 0), (e.get("actor") or {}).get("side"))
        for e in (manifest.get("events") or [])
        if e.get("type") == "ball_touch"
    )
    frames_meta = []
    sess: dict = {}
    for fr in frames(manifest, seg_dir):
        t = fr.get("time")
        if t is None:
            continue
        t = float(t)
        ball = fr.get("ball") or {}
        bp = ball.get("position") or ball.get("pos")
        spd = None
        if frames_meta and bp:
            pt, pbp = frames_meta[-1][0], frames_meta[-1][1]
            if pt is not None and t - pt > 1e-6:
                spd = math.hypot(float(bp[0]) - pbp[0], float(bp[1]) - pbp[1]) / (t - pt)
        if bp:
            frames_meta.append((t, (float(bp[0]), float(bp[1])), spd))
        for rb in (fr.get("commandIntents") or {}).get("robots") or []:
            kick = rb.get("kick") or {}
            if not kick.get("active"):
                continue
            if rb.get("team_id") != team_no:
                continue
            key = (rb.get("robot_name"), kick.get("session_id"))
            s = sess.setdefault(key, {"t0": t, "t1": t})
            s["t1"] = t
    frames_meta.sort(key=lambda x: x[0])
    ft = [x[0] for x in frames_meta]

    def ball_at(t):
        i = bisect.bisect_left(ft, t)
        best = None
        for j in (i - 1, i):
            if 0 <= j < len(frames_meta):
                cand = frames_meta[j]
                if best is None or abs(cand[0] - t) < abs(best[0] - t):
                    best = cand
        return best

    our_touch_times = [t for t, sd in touches if sd == side]
    shot, shotdist, retained = 0, [], 0
    for t in our_touch_times:
        nb = ball_at(t + 0.45)
        if nb is not None and nb[2] is not None and nb[2] >= 3.5:
            shot += 1
            cur = ball_at(t)
            if cur is not None:
                # home defends -x and attacks +x; away mirrors
                gx = 7.0 if side == "home" else -7.0
                d = math.hypot(gx - cur[1][0], 0.0 - cur[1][1])
                shotdist.append(d)
        nxt = next((x for x in touches if x[0] > t + 0.02), None)
        if nxt and nxt[1] == side and nxt[0] - t <= 4.0:
            retained += 1

    matched = 0
    for s in sess.values():
        ok = any(s["t0"] - 0.3 <= t <= s["t1"] + 1.2 for t in our_touch_times)
        matched += 1 if ok else 0
    n_touch = len(our_touch_times)
    return {
        "side": side,
        "score": f"{(detail.get('result') or {}).get('home_score')}:{(detail.get('result') or {}).get('away_score')}",
        "touches": n_touch,
        "shot_share_pct": round(100.0 * shot / n_touch, 1) if n_touch else None,
        "median_shot_dist_m": round(sorted(shotdist)[len(shotdist) // 2], 2) if shotdist else None,
        "retained_pct": round(100.0 * retained / n_touch, 1) if n_touch else None,
        "kick_sessions": len(sess),
        "kick_hit_pct": round(100.0 * matched / len(sess), 1) if sess else None,
    }


def our_baseline(archive: Path) -> dict:
    tot = {"touches": 0, "shot": 0, "ret": 0, "sess": 0, "hit": 0, "dist": []}
    for man_path in sorted(archive.glob("*-manifest.json")):
        u = man_path.name[: -len("-manifest.json")]
        detail_p = archive / f"{u}.json"
        if not detail_p.exists():
            continue
        detail = json.loads(detail_p.read_text())
        detail = detail.get("data") or detail
        m = metrics_for(detail, json.loads(man_path.read_text()), archive / f"{u}-segments", OUR_TEAM_NAME)
        if not m or not m["touches"]:
            continue
        tot["touches"] += m["touches"]
        tot["sess"] += m["kick_sessions"]
        tot["hit"] += round(m["kick_hit_pct"] or 0) * m["kick_sessions"] / 100.0
    return {
        "touches": tot["touches"],
        "kick_sessions": tot["sess"],
        "kick_hit_pct": round(100.0 * tot["hit"] / tot["sess"], 1) if tot["sess"] else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--cache", default="/tmp/bench")
    ap.add_argument("--out", default="docs/kb/reviews/leader-benchmark.md")
    args = ap.parse_args()
    cache = Path(args.cache)
    cache.mkdir(parents=True, exist_ok=True)

    tok = token()
    lb = api_get("/arenas/3v3/leaderboard?page=1&page_size=20", tok).get("data") or {}
    rows = []
    for ent in (lb.get("list") or [])[: args.top]:
        pid, name = ent.get("player_id"), ent.get("name")
        if not pid:
            continue
        res = api_get(f"/matches?player_id={pid}&page_size=8&ordering=-created_at", tok).get("data") or {}
        picked = None
        for mt in res.get("list") or []:
            if mt.get("state") != "finished":
                continue
            picked = mt
            break
        if not picked:
            rows.append({"name": name, "rating": ent.get("rating"), "note": "no finished match"})
            continue
        uuid = picked.get("match_uuid") or picked.get("id")
        try:
            rep = scout.ensure_replay(uuid, cache)
            if not rep:
                raise RuntimeError("no replay manifest")
            detail = rep["detail"] or {}
            m = metrics_for(detail, rep["manifest"], rep["seg_dir"], name)
        except Exception as exc:  # noqa: BLE001
            rows.append({"name": name, "rating": ent.get("rating"), "note": f"fetch failed: {exc}"})
            continue
        if m is None:
            rows.append({"name": name, "rating": ent.get("rating"), "note": "team name mismatch"})
            continue
        row = {"name": name, "rating": ent.get("rating"), "uuid": uuid[:8], **m}
        rows.append(row)

    base = our_baseline(Path("/tmp/official"))
    lines = ["# Leaderboard 顶部玩家执行指标 benchmark", ""]
    lines.append(f"- 我方基线（/tmp/official，6 场）：touches={base['touches']}，"
                 f"kick sessions={base['kick_sessions']}，kick 命中率 {base['kick_hit_pct']}%"
                 "（射门代理/retained 见 official-attack-audit.md）")
    lines.append("")
    lines.append("| 玩家 | rating | 比分 | touches | 射门代理% | 射门距离中位 m | retained% | kick sessions | kick 命中率% |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        if r.get("note"):
            lines.append(f"| {r['name']} | {r.get('rating')} | - | - | - | - | - | - | {r['note']} |")
        else:
            lines.append(
                f"| {r['name']} | {r.get('rating')} | {r.get('score')} | {r['touches']} | "
                f"{r.get('shot_share_pct')} | {r.get('median_shot_dist_m')} | {r.get('retained_pct')} | "
                f"{r['kick_sessions']} | {r.get('kick_hit_pct')} |"
            )
    body = "\n".join(lines) + "\n"
    Path(args.out).write_text(body)
    print(body)


if __name__ == "__main__":
    main()
