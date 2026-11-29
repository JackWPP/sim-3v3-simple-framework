#!/usr/bin/env python3
"""One-match evaluation of a shipped candidate vs. the pre-ship baseline.

Reads the official replay archive (/tmp/official), runs the four audit tools
(metrics / touch / kick / restart-retention) into /tmp/eval/*.json, then
compares the target match (--uuid) with the baseline set of matches
(baseline = archived OFFICIAL matches finished BEFORE --since, default read
from /tmp/.ship-state.json shipped_at).

Prints a markdown table with baseline vs target deltas and PASS/FAIL against
the pre-registered thresholds in docs/kb/reviews/candidate-queue.md, plus a
suggested verdict: KEEP / ITERATE / ROLLBACK.

Usage:
  python3 tools/eval_candidate.py --uuid <match-uuid> [--since ISO] [--refresh]
                                  [--out docs/kb/reviews/eval-<short>.md]
"""
from __future__ import annotations

import argparse
import json
import os
import hashlib
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = Path("/tmp/official")
EVAL = Path("/tmp/eval")

AUDITS = {
    # name: (script, json name)
    "metrics": ("tools/official_metrics.py", "metrics.json"),
    "touch": ("tools/official_touch_audit.py", "touch.json"),
    "kick": ("tools/official_kick_audit.py", "kick.json"),
    "retention": ("tools/restart_retention.py", "retention.json"),
}


def _audit_stamp() -> str:
    h = hashlib.sha256()
    for name, (script, _) in AUDITS.items():
        st = (ROOT / script).stat()
        h.update(f"{name}:{script}:{st.st_mtime_ns}:{st.st_size}".encode())
    return h.hexdigest()[:16]


def run_audits(refresh: bool = False) -> dict:
    EVAL.mkdir(parents=True, exist_ok=True)
    stamp_path = EVAL / ".stamp"
    want = _audit_stamp()
    stale = (not stamp_path.exists()) or stamp_path.read_text().strip() != want
    out = {}
    for name, (script, jname) in AUDITS.items():
        jp = EVAL / jname
        if refresh or stale or not jp.exists():
            cmd = [sys.executable, str(ROOT / script), "--dir", str(ARCHIVE), "--json", str(jp)]
            subprocess.run(cmd, cwd=str(ROOT), check=True, capture_output=True, text=True)
        out[name] = json.loads(jp.read_text())
    if refresh or stale:
        stamp_path.write_text(want)
    return out


def index_by_uuid(audits: dict) -> dict:
    """Return {uuid: {metrics: row|None, kick: row|None, retention: row|None, touch: match|None}}."""
    idx: dict = {}
    for row in audits["metrics"]:
        idx.setdefault(row["uuid"], {})["metrics"] = row
    for row in audits["kick"]:
        idx.setdefault(row["match_id"], {})["kick"] = row
    for row in audits["retention"]["rows"]:
        idx.setdefault(row["uuid"], {})["retention"] = row
    for m in audits["touch"]["matches"]:
        idx.setdefault(m["match_id"], {})["touch"] = m
    return idx


def touch_stats(match: dict) -> dict:
    touches = match.get("touches") or []
    side = match.get("our_side")
    n = len(touches)
    if not n:
        return {"n": 0}
    shots = [t for t in touches if t.get("shot")]
    d_shots = [t["d_goal"] for t in shots]
    out = sum(1 for t in touches if str(t.get("outcome", "")).startswith("out"))
    lost = sum(1 for t in touches if t.get("outcome") == "lost")
    retained = sum(1 for t in touches if t.get("outcome") == "retained")
    opp3 = 0
    mid3 = 0
    for t in touches:
        x = t.get("x")
        if x is None:
            continue
        if side == "home":
            if x > 7 / 3:
                opp3 += 1
            elif x >= -7 / 3:
                mid3 += 1
        else:
            if x < -7 / 3:
                opp3 += 1
            elif x <= 7 / 3:
                mid3 += 1
    return {
        "n": n,
        "opp_third_pct": 100.0 * opp3 / n,
        "mid_third_pct": 100.0 * mid3 / n,
        "shot_share_pct": 100.0 * len(shots) / n,
        "median_shot_dist_m": statistics.median(d_shots) if d_shots else None,
        "out_share_pct": 100.0 * out / n,
        "lost_share_pct": 100.0 * lost / n,
        "retained_share_pct": 100.0 * retained / n,
    }


def pen_total(v):
    """metrics rows keep penalties as int or {ruleId: count}."""
    if isinstance(v, dict):
        return int(sum(x for x in v.values() if isinstance(x, (int, float))))
    if isinstance(v, (int, float)):
        return int(v)
    return None


def m(row: dict | None, *keys, default=None):
    if not row:
        return default
    for k in keys:
        if k in row:
            return row[k]
    return default


def summarize(idx: dict, uuid: str) -> dict:
    e = idx.get(uuid) or {}
    mt = e.get("metrics") or {}
    kk = e.get("kick") or {}
    rt = e.get("retention") or {}
    tstats = touch_stats(e.get("touch") or {})
    sessions = kk.get("kick_sessions") or 0
    matched = kk.get("matched") or 0
    return {
        "uuid": uuid,
        "score": (mt.get("gf"), mt.get("ga"), mt.get("result")),
        "our_penalties": pen_total(mt.get("our_penalties")),
        "opp_penalties": pen_total(mt.get("opp_penalties")),
        "keeper_behind_frames": mt.get("nearest_goal_robot_behind_line_frames"),
        "keeper_line_frames": mt.get("nearest_goal_robot_at_line_frames"),
        "ball_own_third_pct": mt.get("ball_own_third_pct"),
        "ball_opp_third_pct": mt.get("ball_opp_third_pct"),
        "kick_hit_pct": 100.0 * matched / sessions if sessions else None,
        "kick_sessions": sessions,
        "retention_pct": rt.get("retention_1_5s_pct"),
        "our_touches": mt.get("our_touches"),
        "retained_per_touch": mt.get("retained_per_touch"),
        "lost_per_touch": mt.get("lost_per_touch"),
        "forward_pct": rt.get("forward_pct"),
        "touch": tstats,
    }


def med(vals):
    vals = [v for v in vals if isinstance(v, (int, float))]
    return statistics.median(vals) if vals else None


def fmt(v, nd=2):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uuid", required=True)
    ap.add_argument("--since", default="", help="ISO time; baseline = finished before this (default: ship-state)")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    if not args.since:
        st = Path("/tmp/.ship-state.json")
        if st.exists():
            args.since = json.loads(st.read_text()).get("shipped_at", "")
    if not args.since:
        sys.exit("need --since or /tmp/.ship-state.json shipped_at")

    audits = run_audits(refresh=args.refresh)
    idx = index_by_uuid(audits)

    target = summarize(idx, args.uuid)
    base_uuids = [
        u for u, e in idx.items()
        if u != args.uuid
        and (e.get("metrics") or {}).get("finished_at")
        and (e.get("metrics") or {})["finished_at"] < args.since
    ]
    # only matches we actually played (metrics has score)
    base = [summarize(idx, u) for u in base_uuids]
    base = [b for b in base if b["score"][0] is not None]

    def bmed(key, sub=None):
        vals = []
        for b in base:
            v = b.get(key) if sub is None else (b.get(key) or {}).get(sub)
            if isinstance(v, (int, float)):
                vals.append(v)
        return statistics.median(vals) if vals else None

    baseline = {
        "our_penalties": bmed("our_penalties"),
        "keeper_behind_frames": bmed("keeper_behind_frames"),
        "kick_hit_pct": bmed("kick_hit_pct"),
        "retention_pct": bmed("retention_pct"),
        "shot_share_pct": bmed("touch", "shot_share_pct"),
        "median_shot_dist_m": bmed("touch", "median_shot_dist_m"),
        "out_share_pct": bmed("touch", "out_share_pct"),
        "n_base": len(base),
    }

    t = target
    checks = []

    def add(name, b, a, ok, note=""):
        checks.append({"name": name, "baseline": b, "target": a, "pass": ok, "note": note})

    pen_b = baseline["our_penalties"]
    pen_ok = pen_b is None or (t["our_penalties"] is not None and t["our_penalties"] <= pen_b + 0.5)
    add("我方罚单/场", pen_b, t["our_penalties"], pen_ok, "≤ baseline+0.5")

    kb = baseline["keeper_behind_frames"]
    kt = t["keeper_behind_frames"]
    k_ok = kb is None or kt is None or kt <= max(2.0, kb * 0.5)
    add("门将越线帧/场", kb, kt, k_ok, "≤ 50% baseline（下限 2 帧）")

    hb = baseline["kick_hit_pct"]
    ht = t["kick_hit_pct"]
    h_ok = hb is None or ht is None or ht >= hb
    add("kick 命中率 %", hb, ht, h_ok, "≥ baseline（v4.9 目标 +5pp）")

    ob = bmed("touch", "opp_third_pct")
    ot = t["touch"].get("opp_third_pct")
    o_ok = ob is None or ot is None or ot >= ob - 1.0
    add("对方三区触球占比 %", ob, ot, o_ok, "领土指标；top 基准 34–62%，我们 21%")

    bb = bmed("ball_own_third_pct")
    bt = t.get("ball_own_third_pct")
    b_ok = bb is None or bt is None or bt <= bb - 5.0
    add("球在己方三区时间 %（越低越好）", bb, bt, b_ok, "≤ baseline−5pp；top 基准 15–27%，我们 40%")

    rb = baseline["retention_pct"]
    rt = t["retention_pct"]
    r_ok = rb is None or rt is None or rt >= rb
    add("重启二点保持率 %", rb, rt, r_ok, "≥ baseline（v4.7 目标 +8pp）")

    sb = baseline["shot_share_pct"]
    st = t["touch"].get("shot_share_pct")
    s_ok = sb is None or st is None or st >= sb
    add("射门代理占比 %", sb, st, s_ok, "≥ baseline（v4.8 目标 +3pp）")

    lost_ok = True
    gf, ga, res = t["score"]
    if isinstance(gf, int) and isinstance(ga, int):
        lost_ok = gf >= ga
    add("赛果（非负）", "-", f"{fmt(gf)}:{fmt(ga)}", lost_ok, "胜/平=KEEP 候选")

    n_fail = sum(1 for c in checks if not c["pass"])
    if not lost_ok and n_fail >= 2:
        verdict = "ROLLBACK"
    elif n_fail == 0 and lost_ok:
        verdict = "KEEP"
    elif not lost_ok:
        verdict = "ITERATE"
    else:
        verdict = "ITERATE"

    lines = []
    lines.append(f"# 单场候选评估 `{args.uuid[:8]}`")
    lines.append("")
    lines.append(f"- baseline 场次数：{baseline['n_base']}（finished_at < {args.since}）")
    lines.append(f"- 比分：{fmt(gf)}:{fmt(ga)}（{fmt(res)}）")
    lines.append("")
    lines.append("| 指标 | baseline 中位 | 本场 | 判定 | 阈值 |")
    lines.append("|---|---|---|---|---|")
    for c in checks:
        lines.append(
            f"| {c['name']} | {fmt(c['baseline'])} | {fmt(c['target'])} | "
            f"{'PASS' if c['pass'] else 'FAIL'} | {c['note']} |"
        )
    lines.append("")
    lines.append(f"**建议：{verdict}**（FAIL {n_fail} 项）")
    lines.append("")
    lines.append("## 明细")
    lines.append("")
    lines.append(f"- touch：n={t['touch'].get('n')}，out={fmt(t['touch'].get('out_share_pct'))}%，"
                 f"lost={fmt(t['touch'].get('lost_share_pct'))}%，retained={fmt(t['touch'].get('retained_share_pct'))}%"
                 f"（baseline out={fmt(baseline['out_share_pct'])}%）")
    lines.append(f"- kick sessions={t['kick_sessions']}，命中={fmt(ht)}%")
    lines.append(f"- 门将到线帧={fmt(t['keeper_line_frames'])}，越线帧={fmt(kt)}")
    lines.append(f"- 射门代理 {fmt(st)}%，射门距离中位 {fmt(t['touch'].get('median_shot_dist_m'))}m"
                 f"（baseline {fmt(baseline['median_shot_dist_m'])}m）")
    lines.append(f"- 触球后果（不计入判定）：n={fmt(t['our_touches'])}，"
                 f"retained={fmt(t['retained_per_touch'])}%（baseline 1.0%，目标 ≥5%）／"
                 f"lost={fmt(t['lost_per_touch'])}%（baseline 32.6%，目标 ≤25%）")
    body = "\n".join(lines) + "\n"

    if args.out:
        Path(args.out).write_text(body)
        print(f"[eval] -> {args.out}")
    print(body)


if __name__ == "__main__":
    main()
