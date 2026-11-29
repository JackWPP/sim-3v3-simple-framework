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
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOK = Path("/tmp/.champ_token")
API = "https://api.booster.tech"
TEAM = "Robot妙妙屋"

EXPECTED_PACKAGES = {
    # name: (file, expected sha256 prefix or None, purpose)
    "v4.7b-spacekick": ("build/candidates/v47b-spacekick.agent", "dd1937ee", "A 类丢球：我方重启被断"),
    "v4.11-counterpress": ("build/candidates/v411-counterpress.agent", "a198fb82", "B 类丢球：运动战被穿"),
    "v4.5b-rollback": ("build/candidates/v4.5b-6fb30100.agent", None, "回滚/控制组"),
}

REQUIRED_TOOLS = [
    "tools/replay_playcheck.py", "tools/static_check.py", "tools/check_names.py",
    "tools/eval_candidate.py", "tools/decision_audit.py", "tools/concede_classifier.py",
    "tools/decide_next_version.py", "tools/ship_now.py", "tools/champ_token.py",
    "tools/official_round_watch.py", "tools/official_metrics.py",
]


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
        for name, (rel, sha_prefix, purpose) in EXPECTED_PACKAGES.items():
            p = ROOT / rel
            if not p.exists():
                self.add(f"候选包 {name}", False, f"缺失 {rel}")
                continue
            digest = sha256_file(p)
            ok = True if sha_prefix is None else digest.startswith(sha_prefix)
            self.add(f"候选包 {name}", ok, f"{p.stat().st_size}B sha={digest[:12]}… ({purpose})")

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
