# 决策记录：线上默认代码切换到 v4.18（2026-11-30T00:11:52Z）

## 触发情况
- SWISS 第 5 轮（`00f8d876` vs 123_2016，scheduled 2026-11-30T03:00Z）自 2026-11-29T14:42:18Z 建赛后**全平台 pending**：
  全局最近 100 场 OFFICIAL 全部 `state=pending`、`created_at` 同一批 14:42:18Z，平台运行器 10+ 小时未消化，后续轮次未生成。
- 竞技场：credits = 0，无免费练习入口（`/matches?source=PRACTICE/TRAINING` 均非法；arena 每场 10 credits）→ **线上唯一免费通道是官方 SWISS**。
- 结论：继续等 v4.6 的「第 5 轮 data point」价值≈0（该版本官方已 2W6L、且平台卡单）；而 SWISS 窗口 2026-12-01 15:59Z 结束，剩余轮次稀缺。

## 决策
- 默认代码：**v4.6 (ver50, sha a40ae045) → v4.18 (ver57, sha 29b0b2cb, 863098B)**，切换时间 2026-11-30T00:11:52Z。
- 依据：v4.18 是当前离线证据最强的候选——retention 落点 winnable **+16.4pp**（lenient）/ **+14.4pp**（strict，t+1.2s 与 t+2.0s 双帧），
  合成决策测试 **7/7**、replay 门禁 **4/4 PASS**、单机制（只改 `_coordinated_kick_plan` 的远程 fallback）、无新增规则风险。
- 回滚包：`build/v46-final.agent`（ver50）/ 兜底 `build/candidates/v4.5b-6fb30100.agent`（ver48）。

## 预注册回滚触发（任一命中即回滚 v4.6）
1. 单场失球 ≥4；
2. 连续 ≥2 场「我方罚单 ≥2 且非胜」；
3. watcher 的 AB 判定 = `ROLLBACK`（门将越线帧中位 > 基线 50% 等硬闸门）。

## 生效与验证
- `codes` 列表：`default_submission_id = 9544fad1…`，ver57 `com.example.lqinternalmatch-v4.18`，`is_default=true`。
- watcher 已重启对齐（PID 2329074）：`--minutes 900 --interval 60 --ab-since auto --ab-out docs/kb/reviews/official-ab-v418.md --rollback-agent build/v46-final.agent --rollback-name com.example.lqinternalmatch-v4.6-rollback`；
  每场比赛自动：archive → AB(vs 6 场 v4.5b 基线) → eval_candidate → decision_audit → concede classifier → next-version 建议 → **防守射门线段** → rating 快照。
- 守护 PID 2329078（`tools/watchdog_round_watch.sh`，deadline 2026-12-02T23:59+08:00，参数已同步 v4.18 版）。
- `tools/matchday_check.py`：13/13 **ALL PASS**（git=ops、候选包、token、默认=ver57、watcher、AB 窗口、文档）。
- AB treatment 口径：`finished_at > 2026-11-30T00:11:52Z`；第 5 轮 pending 场次一旦完赛将按 finished_at 计入 v4.18 treatment。

## 备注
- 若平台恢复后第 5 轮被取消/重排，本决策无副作用（默认代码随时可切回 ver50，一条 `ship_now.py`）。
- 队列顺延：**v4.11 → v4.7b → v4.21**，每个只在 v4.18 有 ≥2 场 treatment 数据后按判据上线。
