#!/usr/bin/env python3
"""比赛日开赛前/开赛后的一键自检（不修改线上状态，只读 + 本地进程检查）。

用法:
    python3 tools/matchday_check.py            # 全量检查
    python3 tools/matchday_check.py --quick    # 跳过网络（token/官方赛状态）
退出码 0 = 全部通过/可执行；1 = 有 FAIL。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import datetime
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOK = Path("/tmp/.champ_token")
API = "https://api.booster.tech"
TEAM = "Robot妙妙屋"

EXPECTED_PACKAGES = {
    "v4.18": {
        "path": "build/candidates/v418-retain-control.agent",
        "size": 863098,
        "sha256": "29b0b2cbbc189fa464dc3444137df1329d33e7db5b6a11d0e5fde15c32e3affe",
        "required": ["attack:retain", "RETENTION_KICK_RADII_M", "SHOOT_RANGE_M = 3.5"],
        "forbidden": ["press:first", "setplay:emergency_kick", "_space_kick_target"],
    },
    # name: (file, expected sha256 prefix or None, purpose, required markers, forbidden markers)
    "v4.7b-spacekick": ("build/candidates/v47b-spacekick.agent", "dd1937ee",
                        "A 类丢球：我方重启被断", ["_space_kick_target"],
                        ["press:first", "setplay:emergency_kick", "setplay:force_kick"]),
    "v4.11-counterpress": ("build/candidates/v411-counterpress.agent", "a198fb82",
                           "B 类丢球：运动战被穿", ["press:first", "press:lane"],
                           ["_space_kick_target", "setplay:emergency_kick", "setplay:force_kick"]),
    "v4.5b-rollback": ("build/candidates/v4.5b-6fb30100.agent", None,
                       "回滚/控制组", [],
                       ["press:first", "_space_kick_target", "setplay:emergency_kick"]),
    "v4.13-retain": ("build/candidates/v413-retain.agent", "c9fedbd9",
                     "远距离推球 retention（依赖 v4.7b 先验证）",
                     ["attack:retain", "_space_kick_target"],
                     ["press:first", "setplay:emergency_kick", "setplay:force_kick"]),
}

REQUIRED_TOOLS = [
    "tools/replay_playcheck.py", "tools/static_check.py", "tools/check_names.py",
    "tools/eval_candidate.py", "tools/decision_audit.py", "tools/concede_classifier.py",
    "tools/decide_next_version.py", "tools/ship_now.py", "tools/champ_token.py",
    "tools/official_round_watch.py", "tools/official_metrics.py",
]


def parse_iso(ts: str) -> float:
    """ISO8601 -> epoch；容错 Z 后缀与微秒。"""
    if not ts:
        return 0.0
    t = ts.strip().replace("Z", "+00:00")
    try:
        return datetime.datetime.fromisoformat(t).timestamp()
    except Exception:  # noqa: BLE001
        return 0.0


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as exc:  # noqa: BLE001
        return 99, f"{type(exc).__name__}: {exc}"


def curl_json(path: str, token: str) -> dict:
    cmd = ["curl", "-s", "-m", "20", "-H", f"Authorization: Bearer {token}", API + path]
    rc, out = run(cmd)
    if rc != 0:
        return {"_error": f"curl rc={rc}"}
    try:
        return json.loads(out)
    except Exception:  # noqa: BLE001
        return {"_error": out[:300]}


def package_markers(pkg: Path) -> str:
    """把 .agent（zip）里的 src 模块文本拼起来，用于机制标记检查。"""
    try:
        with zipfile.ZipFile(pkg) as z:
            chunks = []
            for n in z.namelist():
                if n.endswith(("main.py", "player.py", "param.py")):
                    try:
                        chunks.append(z.read(n).decode("utf-8", "ignore"))
                    except Exception:  # noqa: BLE001
                        continue
            return "\n".join(chunks)
    except Exception:  # noqa: BLE001
        return ""


class Checker:
    def __init__(self, quick: bool) -> None:
        self.quick = quick
        self.results: list[tuple[str, bool, str]] = []

    def add(self, name: str, ok: bool, detail: str = "") -> None:
        self.results.append((name, ok, detail))

    def run(self) -> int:
        self.git_branch()
        self.tools_present()
        self.candidates()
        if not self.quick:
            self.token()
            self.online_default()
            self.next_match()
        self.watcher()
        self.ab_window()
        self.artifacts()
        self.report()
        return 0 if all(ok for _, ok, _ in self.results) else 1

    # --- checks -----------------------------------------------------------
    def git_branch(self) -> None:
        rc, out = run(["git", "branch", "--show-current"])
        br = out.strip()
        self.add("git 分支=ops（比赛日工作树）", rc == 0 and br == "ops", br or out.strip())

    def tools_present(self) -> None:
        missing = [t for t in REQUIRED_TOOLS if not (ROOT / t).exists()]
        self.add("赛后/提交工具齐全", not missing, "缺失: " + ", ".join(missing) if missing else "ok")

    def candidates(self) -> None:
        for name, spec in EXPECTED_PACKAGES.items():
            rel, sha_prefix, purpose, req, forbid = spec
            p = ROOT / rel
            if not p.exists():
                self.add(f"候选包 {name}", False, f"缺失 {rel}")
                continue
            digest = sha256_file(p)
            ok = True if sha_prefix is None else digest.startswith(sha_prefix)
            markers = package_markers(p)
            miss = [m for m in req if m not in markers]
            bad = [m for m in forbid if m in markers]
            ok = ok and not miss and not bad
            detail = f"{p.stat().st_size}B sha={digest[:12]}… ({purpose})"
            if miss:
                detail += f" MISSING={miss}"
            if bad:
                detail += f" UNEXPECTED={bad}"
            self.add(f"候选包 {name}", ok, detail)

    def token(self) -> None:
        def validate() -> tuple[bool, str]:
            if not TOK.exists():
                return False, "no token file"
            data = curl_json("/api/v1/competition/player/me", TOK.read_text().strip())
            ok = isinstance(data, dict) and data.get("code") == 0
            return ok, str(data)[:120]

        ok, detail = validate()
        if ok:
            self.add("champion token 有效", True, detail)
            return
        rc, out = run([sys.executable, "tools/champ_token.py"], timeout=90)
        ok2, detail2 = validate()
        self.add("champion token 有效（自动刷新）", ok2, detail2 if ok2 else (detail + " | " + out.strip()[-120:]))

    def online_default(self) -> None:
        if not TOK.exists():
            self.add("线上默认代码读取", False, "no token")
            return
        data = curl_json("/api/v1/competition/3v3/codes", TOK.read_text().strip())
        items = (data.get("data") or {}).get("items") or []
        default = next((x for x in items if x.get("is_default")), None)
        if default is None:
            self.add("线上默认代码读取", False, str(data)[:160])
            return
        self.add("线上默认代码", True,
                 f"ver={default.get('version')} name={default.get('display_name')} "
                 f"sha={str(default.get('sha256'))[:12]}… size={default.get('file_size')}")

    def next_match(self) -> None:
        if not TOK.exists():
            self.add("下一场官方赛", False, "no token")
            return
        data = curl_json("/api/v1/competition/seasons/s2/teams/me/next-match", TOK.read_text().strip())
        payload = data.get("data") if isinstance(data, dict) else None
        if not payload:
            self.add("下一场官方赛", True, f"无排期（{str(data)[:100]}）")
            return
        self.add("下一场官方赛", True,
                 f"state={payload.get('state')} scheduled={payload.get('scheduled_at')} "
                 f"uuid={payload.get('match_uuid') or payload.get('uuid')}")

    def watcher(self) -> None:
        rc, out = run(["pgrep", "-af", "official_round_watch.py"])
        pids = [ln for ln in out.splitlines() if ln.strip()]
        self.add("官方轮次 watcher 在跑", bool(pids), pids[0][:140] if pids else "未运行")

    def ab_window(self) -> None:
        """watching 的 AB treatment 起点必须不早于最新一次上线（否则旧场次混进 treatment）。"""
        state_p = Path("/tmp/.ship-state.json")
        if not state_p.exists():
            self.add("AB 窗口=最新上线", False, "无 /tmp/.ship-state.json")
            return
        try:
            shipped = json.loads(state_p.read_text()).get("shipped_at", "")
        except Exception:  # noqa: BLE001
            self.add("AB 窗口=最新上线", False, "ship-state 解析失败")
            return
        rc, out = run(["pgrep", "-af", "official_round_watch.py --minutes"])
        m = re.search(r"--ab-since\s+(\S+)", out)
        if not m:
            self.add("AB 窗口=最新上线", False, "watcher 未运行或缺少 --ab-since")
            return
        since = m.group(1)
        if since == "auto":
            self.add("AB 窗口=最新上线", True, f"auto（ship-state={shipped}）")
            return
        # 允许 15 分钟误差：watcher 的 since 通常取 code create_time（略早于上传完成时间），
        # 只要同一次上线的两个时间戳即可；跨版本则差数小时，会被抓出。
        ok = bool(shipped) and parse_iso(since) >= parse_iso(shipped) - 900
        self.add("AB 窗口=最新上线", ok,
                 f"watcher since={since} ship-state={shipped}" + ("" if ok else " -> 需用 --ab-since auto 重启 watcher"))

    def artifacts(self) -> None:
        need = [
            "docs/kb/reviews/official-baseline-metrics.json",
            "docs/kb/reviews/official-restart-retention.json",
            "docs/kb/reviews/candidate-packages.md",
            "docs/kb/reviews/matchday-runbook.md",
        ]
        missing = [n for n in need if not (ROOT / n).exists()]
        self.add("基线/决策文档齐全", not missing, "缺失: " + ", ".join(missing) if missing else "ok")

    def report(self) -> None:
        print("== matchday check ==")
        for name, ok, detail in self.results:
            print(("PASS " if ok else "FAIL ") + name + ("  |  " + detail if detail else ""))
        bad = [n for n, ok, _ in self.results if not ok]
        print("RESULT: " + ("ALL PASS" if not bad else f"{len(bad)} FAIL"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="跳过网络检查")
    args = ap.parse_args()
    return Checker(args.quick).run()


if __name__ == "__main__":
    raise SystemExit(main())
