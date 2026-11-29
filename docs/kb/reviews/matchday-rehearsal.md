# 赛后链路端到端演练（fake treatment，不写平台）

目的：官方第 5 轮长时间 pending 期间，验证「新比赛归档 → A/B 判定 → eval/decision 复盘 → 丢球分类 → 下一版建议（含 ship 命令）→ rating 快照」整条链，
且**不触发任何平台写操作**（不传代码、不发挑战）。

## 步骤（已在 2026-11-30 07:3x 执行）
1. 备份 `/tmp/.ship-state.json`、`/tmp/.official-seen.json`；
2. 把 ship 时间伪造成 `2026-11-29T10:00:00Z`（让 2 场历史官方赛进入 treatment 窗口）；
3. 从 seen 列表移除 `890adfc4`、`1cdb70c3`，让 watcher 重新归档它们；
4. 运行 `python3 -u tools/official_round_watch.py --once --ab-baseline docs/kb/reviews/official-baseline-metrics.json --ab-since auto --ab-out /tmp/rehearse-ab.md`（**不带** `--rollback-agent`，杜绝自动回滚）；
5. 恢复备份。

## 结果（链路全部跑通）
- 归档：2 场重新下载（73/74 segment），AB 报告生成：`baseline 6 场 / treatment 3 场`；
  - AB 表：1cdb70c3 W 2:1（越线 12）、79ed9bb6 L 0:3（越线 114）、9f2616b3 L 0:2（越线 62）；
  - 重启二点保持率：baseline 54.7% → treatment 58.3%（+3.6pp）；
  - **判定 ITERATE**，理由「无回归但门将改善不达标（越线中位 62 vs 31）」——与伪窗口里混入 2 场旧版比赛一致，逻辑正确。
- `_run_review` 产出 `round-<uuid>.md`：eval_candidate（含触球后果明细）、decision_audit、concede classifier、next-version recommendation、rating snapshot 五段齐全。
- `decide_next_version` 在 KEEP 时不再打印伪命令，输出 `<none> — keep current default`；新增 `--ab-md` 读取 A/B 判定，**ROLLBACK 优先级最高**（覆盖分类器建议）。
- rating snapshot 正常（token 自动刷新后 player/me 200）。

## 演练发现并修复的两个问题
1. `decide_next_version.py` 的 KEEP 分支曾经打印 `ship_now.py <keep-current>`（伪命令，照抄会报错）→ 改为明确「无需上传」。
2. 复盘文档里的「下一版建议」与 A/B 判定是两段独立输出，没有优先级说明 → 现在 `--ab-md` 会把 AB VERDICT 打印出来，并在 ROLLBACK 时覆盖建议；runbook §8 写清优先级：
   **AB=ROLLBACK > AB=ITERATE（只改一处，按分类器选 v4.7b/v4.11）> AB=KEEP（保持当前，不 ship）> 无 treatment（WAIT）**。

## 局限
- treatment 是伪造窗口，不代表真实上线后数据；本演练只证明链路可用、判定/建议逻辑自洽。
- 平台写操作（ship_now / 自动回滚）未在演练中执行；其命令已由 `matchday_check` 与 `ship_now --no-default` 预演验证（round 46）。
