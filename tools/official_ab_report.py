#!/usr/bin/env python3
"""A/B readout for official 3v3 matches, using the v4.5b baseline table.

Compares ``official_metrics.py --json`` rows of a *treatment* window (matches
started after the strategy ship time) against the baseline rows (v4.5b era,
``docs/kb/reviews/official-baseline-metrics.md``).

Decision protocol (pre-registered in the baseline doc):
  * KEEP    : treatment keeper-behind-line frames/match median <= 50% of baseline
              median AND our-penalty total not worse AND goals-for not worse;
  * ROLLBACK: any treatment match with ga >= 4, or >= 2 treatment matches with
              (our_penalties_total >= 2 and result != "W");
  * ITERATE : no regression but no clear keeper improvement -> adjust next
              version (one change);
  * WAIT    : no treatment matches in the window yet.

Usage:
  python3 tools/official_ab_report.py \
      --baseline /tmp/official_metrics_baseline.json \
      --treatment /tmp/official_metrics.json \
      --since 2026-11-30T02:00:00Z \
      --out docs/kb/reviews/official-ab-report.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import statistics
import sys

OUR_NAME = "Robot妙妙屋"


def load_rows(path: str) -> list[dict]:
    rows = json.load(open(path))
    return rows if isinstance(rows, list) else rows.get("rows", [])


def pen_total(row: dict) -> int:
    return sum((row.get("our_penalties") or {}).values())


def behind(row: dict) -> int:
    return int(row.get("nearest_goal_robot_behind_line_frames") or 0)


def load_dates(archive_dir: str) -> dict[str, str]:
    out = {}
    if not archive_dir or not os.path.isdir(archive_dir):
        return out
    for name in os.listdir(archive_dir):
        if not name.endswith(".json") or name.endswith("-manifest.json"):
            continue
        try:
            d = json.load(open(os.path.join(archive_dir, name)))
            uid = d.get("match_uuid") or d.get("id")
            finished = ((d.get("result") or {}).get("finished_at")) or d.get("finished_at") or d.get("created_at")
            if uid and finished:
                out[uid] = finished
        except Exception:
            continue
    return out


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 3) if xs else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--treatment", required=True)
    ap.add_argument("--since", default="", help="ISO time; treatment = matches created at/after this")
    ap.add_argument("--archive-dir", default="/tmp/official")
    ap.add_argument("--retention-baseline", default="")
    ap.add_argument("--retention-treatment", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    base = load_rows(a.baseline)
    rows = load_rows(a.treatment)
    dates = load_dates(a.archive_dir)
    since = None
    if a.since:
        s = a.since.replace("Z", "+00:00")
        since = dt.datetime.fromisoformat(s)
    treat = []
    for r in rows:
        uid = r.get("uuid") or ""
        when = dates.get(uid)
        if since and when:
            t = dt.datetime.fromisoformat(when.replace("Z", "+00:00"))
            if t < since:
                continue
        treat.append(r)

    base_behind = med([behind(r) for r in base])
    base_pen = med([pen_total(r) for r in base])
    base_gf = med([r.get("gf") for r in base])

    lines = []
    lines.append("# 官方赛 A/B 报告（自动生成）\n")
    lines.append(f"- baseline: {len(base)} 场（v4.5b），treatment: {len(treat)} 场（since={a.since or 'ALL'}）")
    lines.append(f"- baseline 门将越线帧中位 {base_behind} / 场，我方罚单中位 {base_pen}，进球中位 {base_gf}\n")
    lines.append("| uuid | 我方 | 日期 | 比分 | 结果 | 我方罚单 | 对方罚单 | 越线帧 | 最大越线m | 门将-球中位m | 三区无人逼抢% | 触球 | retained% | lost% |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in treat:
        uid = (r.get("uuid") or "")[:8]
        frames = r.get("frames") or 0
        np_ = r.get("our_third_no_press_frames") or r.get("no_press_frames") or 0
        pct = round(100.0 * np_ / frames, 1) if frames else 0
        lines.append(
            f"| {uid} | {r.get('ours')} | {dates.get(r.get('uuid'),'?')[:16]} | {r.get('gf')}:{r.get('ga')} | "
            f"{r.get('result')} | {pen_total(r)} | {int(r.get('opp_penalties') or 0)} | {behind(r)} | "
            f"{r.get('nearest_goal_robot_max_depth_m')} | {r.get('nearest_goal_robot_median_ball_gap_m')} | {pct} | "
            f"{r.get('our_touches')} | {r.get('retained_per_touch')} | {r.get('lost_per_touch')} |"
        )

    verdict, why = "WAIT", "treatment 窗口内还没有官方比赛"
    if treat:
        rollback = [r for r in treat if (r.get("ga") or 0) >= 4]
        bad = [r for r in treat if pen_total(r) >= 2 and r.get("result") != "W"]
        t_behind = med([behind(r) for r in treat])
        t_pen = med([pen_total(r) for r in treat])
        t_gf = med([r.get("gf") for r in treat])
        if rollback:
            verdict, why = "ROLLBACK", f"有单场失球>=4（{ (rollback[0].get('uuid') or '')[:8] }）"
        elif len(bad) >= 2:
            verdict, why = "ROLLBACK", f"{len(bad)} 场同时「我方罚单>=2 且非胜」"
        elif (
            t_behind is not None
            and base_behind
            and t_behind <= base_behind * 0.5
            and (t_pen is None or base_pen is None or t_pen <= base_pen)
            and (t_gf is None or base_gf is None or t_gf >= base_gf)
        ):
            verdict, why = "KEEP", f"越线帧中位 {t_behind} <= 基线 {base_behind} 的 50%，罚单/进球不劣"
        else:
            verdict, why = "ITERATE", (
                f"无回归但门将改善不达标：越线帧中位 {t_behind} vs 基线 {base_behind}；"
                "下一版只动一处（门将线深/解围方向）"
            )

    # optional restart-retention comparison
    if a.retention_baseline and a.retention_treatment:
        try:
            def _agg(path, apply_since=False):
                d = json.load(open(path))
                rows = d.get("rows") or d.get("list") or []
                if apply_since and since is not None:
                    kept = []
                    for r in rows:
                        ca = r.get("created_at")
                        if not ca:
                            kept.append(r)
                            continue
                        try:
                            if dt.datetime.fromisoformat(ca.replace("Z", "+00:00")) >= since:
                                kept.append(r)
                        except Exception:
                            kept.append(r)
                    rows = kept
                n = sum(r.get("restart_kicks", 0) for r in rows)
                k = sum(r.get("retention_1_5s", 0) for r in rows)
                return (n, k, round(100.0 * k / n, 1) if n else None)
            bn, bk, bp = _agg(a.retention_baseline)
            tn, tk, tp = _agg(a.retention_treatment, apply_since=True)
            lines.append(f"\n## 重启后1.5s控球权（restart retention）\n")
            lines.append(f"- baseline: {bk}/{bn} = {bp}%")
            lines.append(f"- treatment: {tk}/{tn} = {tp}%")
            if bp is not None and tp is not None:
                lines.append(f"- Δ = {round(tp - bp, 1)} pp（正=比基线更能抢回/控制二点球）")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"\n(restart-retention 部分失败: {exc})")

    # touch-outcome comparison (informational; not part of the pre-registered verdict)
    try:
        def _touches(rows):
            n = sum(int(r.get("our_touches") or 0) for r in rows)
            ret = sum(int(r.get("retained_touches") or 0) for r in rows)
            lost = sum(int(r.get("lost_touches") or 0) for r in rows)
            return n, ret, lost
        bn, bret, blost = _touches(base)
        tn, tret, tlost = _touches(treat)
        if bn and tn:
            lines.append("\n## 触球后果（附加观察，不计入判定）\n")
            lines.append(f"- baseline: {bn} 触球，retained {bret}（{round(100.0*bret/bn,1)}%），lost {blost}（{round(100.0*blost/bn,1)}%）")
            lines.append(f"- treatment: {tn} 触球，retained {tret}（{round(100.0*tret/tn,1)}%），lost {tlost}（{round(100.0*tlost/tn,1)}%）")
            lines.append(f"- retained Δ = {round(100.0*tret/tn - 100.0*bret/bn, 1)} pp；lost Δ = {round(100.0*tlost/tn - 100.0*blost/bn, 1)} pp")
    except Exception as exc:  # noqa: BLE001
        lines.append(f"\n(触球后果部分失败: {exc})")

    lines.append(f"\n## 判定: **{verdict}**\n")
    lines.append(f"- 理由: {why}\n")
    lines.append("## 处置\n")
    lines.append("- KEEP: 保持该版本为默认，继续观察下一轮；")
    lines.append("- ITERATE: 下一版只改一处（按本轮证据选门将线深或解围方向），其余不动；")
    lines.append("- ROLLBACK: autoship 自动回滚 v4.5b（`--rollback-agent` 已配置）。\n")

    text = "\n".join(lines) + "\n"
    print(text)
    if a.out:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out, "a") as f:
            f.write("\n---\n\n" + text)
        print(f"[official_ab_report] appended -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
