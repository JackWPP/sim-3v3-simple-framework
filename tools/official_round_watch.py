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
import re
import os
import subprocess
import pathlib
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


AB_METRICS_JSON = "/tmp/official_metrics.json"
AB_RETENTION_JSON = "/tmp/restart_retention.json"
RETENTION_BASELINE_DEFAULT = "docs/kb/reviews/official-restart-retention.json"


def _run_ab(out_dir: str, baseline: str, since: str, out_md: str, retention_baseline: str = RETENTION_BASELINE_DEFAULT) -> None:
    """After a new replay: recompute metrics and append the A/B readout."""
    try:
        subprocess.run(
            [sys.executable, "tools/official_metrics.py", "--dir", out_dir, "--json", AB_METRICS_JSON],
            check=False, capture_output=True, text=True, timeout=1800,
        )
        subprocess.run(
            [sys.executable, "tools/restart_retention.py", "--dir", out_dir, "--json", AB_RETENTION_JSON],
            check=False, capture_output=True, text=True, timeout=1800,
        )
        cmd = [sys.executable, "tools/official_ab_report.py",
               "--baseline", baseline, "--treatment", AB_METRICS_JSON,
               "--retention-baseline", retention_baseline or "",
               "--retention-treatment", AB_RETENTION_JSON,
               "--archive-dir", out_dir]
        if since == "auto":
            try:
                st = json.load(open("/tmp/.ship-state.json"))
                since = st.get("shipped_at") or ""
                print(f"  [ab] using ship time {since} from /tmp/.ship-state.json")
            except Exception:  # noqa: BLE001
                since = ""
        if since:
            cmd += ["--since", since]
        if out_md:
            cmd += ["--out", out_md]
        r = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=300)
        verdict = [ln for ln in r.stdout.splitlines() if ln.startswith("## 判定")]
        print("  [ab] " + (verdict[0] if verdict else "report failed"))
    except Exception as exc:  # noqa: BLE001
        print(f"  [ab] skipped: {exc}", file=sys.stderr)


def _latest_verdict(ab_out: str) -> str:
    """Read the newest verdict line (## 判定: **X**) from the AB markdown."""
    try:
        text = open(ab_out).read()
    except OSError:
        return ""
    matches = re.findall(r"## 判定: \*\*(\w+)\*\*", text)
    return matches[-1] if matches else ""


def apply_rollback(rollback_agent: str, rollback_name: str) -> bool:
    """Refresh champion token (CDP) and upload the rollback package as default."""
    token = subprocess.run([sys.executable, "tools/champ_token.py"], capture_output=True, text=True)
    if token.returncode != 0 or "saved" not in (token.stdout + token.stderr):
        print("  [rollback] token refresh failed, skip: " + (token.stderr or token.stdout)[-160:])
        return False
    up = subprocess.run(
        [sys.executable, "tools/online_submit.py", rollback_agent, "--display-name", rollback_name],
        capture_output=True, text=True,
    )
    ok = up.returncode == 0 and "is_default" in up.stdout
    print(f"  [rollback] {'uploaded' if ok else 'FAILED'} {rollback_agent} -> {rollback_name}")
    if not ok:
        print("  [rollback] " + (up.stderr or up.stdout)[-300:])
    return ok



def _lane_section(uuid: str, out_dir: str) -> str:
    """New-match defensive shot-lane snapshot (isolated temp dir with symlinks)."""
    import tempfile, shutil
    tmp = os.path.join(tempfile.gettempdir(), "shotlane_tmp")
    try:
        if os.path.isdir(tmp):
            shutil.rmtree(tmp)
        os.makedirs(tmp)
        for name in (uuid + ".json", uuid + "-manifest.json"):
            src = os.path.join(out_dir, name)
            if os.path.exists(src):
                os.symlink(src, os.path.join(tmp, name))
        seg = os.path.join(out_dir, uuid + "-segments")
        if os.path.isdir(seg):
            os.symlink(seg, os.path.join(tmp, uuid + "-segments"))
        r = subprocess.run([sys.executable, "tools/shot_lane_audit.py", "--dir", tmp,
                            "--json-out", f"/tmp/shotlane-{uuid[:8]}.json"],
                           check=False, capture_output=True, text=True, timeout=300)
        return "## 防守射门线（shot-lane）\n\n```\n" + ((r.stdout or "") + (r.stderr or ""))[-3000:] + "\n```"
    except Exception as exc:  # noqa: BLE001
        return "## 防守射门线（shot-lane）\n\n失败: %s" % exc


def _run_review(uuid: str, out_dir: str, since: str = "", ab_out: str = "") -> str:
    """Run eval_candidate + decision_audit for a new match; return a markdown path."""
    import datetime as _dt
    short = uuid[:8]
    md_path = f"docs/kb/reviews/round-{short}.md"
    parts = [f"# 官方轮次复盘 {short}", f"uuid: {uuid}", ""]
    try:
        cmd = [sys.executable, "tools/eval_candidate.py", "--uuid", uuid]
        if since:
            cmd += ["--since", since]
        r = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=420)
        parts.append("## eval_candidate\n\n```\n" + (r.stdout or "")[-8000:] + "\n```")
        if r.returncode != 0:
            parts.append("(eval_candidate rc=%d stderr=%s)" % (r.returncode, (r.stderr or "")[-1500:]))
    except Exception as exc:  # noqa: BLE001
        parts.append("eval_candidate failed: %s" % exc)
    try:
        r = subprocess.run([sys.executable, "tools/decision_audit.py", "--dir", out_dir,
                            "--team-name", "Robot妙妙屋", "--json", f"/tmp/decision_audit-{short}.json"],
                           check=False, capture_output=True, text=True, timeout=420)
        parts.append("## decision_audit\n\n```\n" + (r.stdout or "")[-8000:] + "\n```")
    except Exception as exc:  # noqa: BLE001
        parts.append("decision_audit failed: %s" % exc)
    try:
        r = subprocess.run([sys.executable, "tools/concede_classifier.py", "--dir", out_dir,
                            "--match", short, "--json", f"/tmp/concede-{short}.json"],
                           check=False, capture_output=True, text=True, timeout=180)
        parts.append("## concede classifier\n\n```\n" + (r.stdout or "")[-4000:] + "\n```")
        if r.returncode != 0:
            parts.append("(concede_classifier rc=%d)" % r.returncode)
    except Exception as exc:  # noqa: BLE001
        parts.append("concede_classifier failed: %s" % exc)
    try:
        cmd = [sys.executable, "tools/decide_next_version.py", "--dir", out_dir,
               "--match", short, "--json", f"/tmp/decide-{short}.json"]
        if ab_out:
            cmd += ["--ab-md", ab_out]
        r = subprocess.run(cmd,
                           check=False, capture_output=True, text=True, timeout=180)
        parts.append("## next-version recommendation\n\n```\n" + (r.stdout or "")[-3000:] + "\n```")
    except Exception as exc:  # noqa: BLE001
        parts.append("decide_next_version failed: %s" % exc)
    try:
        parts.append(_lane_section(uuid, out_dir))
    except Exception as exc:  # noqa: BLE001
        parts.append("shot_lane failed: %s" % exc)
    try:
        r = subprocess.run([sys.executable, "tools/rating_log.py"], check=False,
                           capture_output=True, text=True, timeout=180)
        parts.append("## rating snapshot\n\n```\n" + (r.stdout or "")[-4000:] + "\n```")
        if r.returncode != 0:
            parts.append("(rating_log rc=%d stderr=%s)" % (r.returncode, (r.stderr or "")[-800:]))
    except Exception as exc:  # noqa: BLE001
        parts.append("rating_log failed: %s" % exc)
    try:
        pathlib.Path("docs/kb/reviews").mkdir(parents=True, exist_ok=True)
        pathlib.Path(md_path).write_text("\n".join(parts) + "\n")
        print(f"  [review] -> {md_path}")
    except Exception as exc:  # noqa: BLE001
        print(f"  [review] write failed: {exc}")
    return md_path

SCOUT_STAMP = "/tmp/.scout-last"


def _maybe_scout() -> None:
    """Scout the next opponent once per opponent match (dedup in auto_scout_next)."""
    try:
        stamp = pathlib.Path(SCOUT_STAMP)
        if stamp.exists() and time.time() - stamp.stat().st_mtime < 3600:
            return
        stamp.touch()
        r = subprocess.run([sys.executable, "tools/auto_scout_next.py"],
                           capture_output=True, text=True, timeout=1900)
        for ln in (r.stdout or "").splitlines():
            if ln.startswith("[scout]") or ln.startswith("already") or ln.startswith("no next"):
                print("  " + ln)
    except Exception as exc:  # noqa: BLE001
        print(f"  [scout] skipped: {exc}", file=sys.stderr)


def once(out_dir: str, log: str, ab_baseline: str = "", ab_since: str = "", ab_out: str = "",
         rollback_agent: str = "", rollback_name: str = "") -> int:
    _maybe_scout()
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
        if archive(uuid, out_dir) and ab_baseline:
            _run_ab(out_dir, ab_baseline, ab_since, ab_out)
            _run_review(uuid, out_dir, ab_since, ab_out)
            if rollback_agent:
                verdict = _latest_verdict(ab_out)
                print("  [ab] verdict=" + (verdict or "?"))
                if verdict == "ROLLBACK":
                    apply_rollback(rollback_agent, rollback_name or "rollback")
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
    ap.add_argument("--ab-baseline", default="", help="official_metrics JSON of the baseline era")
    ap.add_argument("--ab-since", default="", help="ISO time when the treatment version started")
    ap.add_argument("--ab-out", default="", help="markdown file to append the A/B report to")
    ap.add_argument("--rollback-agent", default="", help="package to auto-upload when verdict=ROLLBACK")
    ap.add_argument("--rollback-name", default="com.example.lqinternalmatch-rollback", help="display name for rollback upload")
    a = ap.parse_args()
    once(a.out_dir, a.log, a.ab_baseline, a.ab_since, a.ab_out, a.rollback_agent, a.rollback_name)
    if a.once or a.minutes <= 0:
        return 0
    end = time.time() + a.minutes * 60
    while time.time() < end:
        time.sleep(a.interval)
        try:
            once(a.out_dir, a.log, a.ab_baseline, a.ab_since, a.ab_out, a.rollback_agent, a.rollback_name)
        except Exception as exc:  # noqa: BLE001
            print(f"[watch] error: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
