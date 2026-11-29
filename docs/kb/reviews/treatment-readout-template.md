# treatment 读取模板（每个新官方赛自动产出）

watcher（`tools/official_round_watch.py`）在每场新 FINISHED 官方赛后自动：
1. 归档回放 → 2. 生成 A/B 报告（`--ab-out` 文件，追加一节）→ 3. `round-<uuid>.md`（5 段复盘）→ 4. rating 快照。

## A/B 报告新增列（本轮加入）
| 列 | 含义 | 用途 |
|---|---|---|
| 触球 | 我方 ball_touch 次数 | 解释样本量 |
| retained% | 触球后 5s 内我方再触球比例（基线 1.0%） | v4.18 的主指标（目标 ≥5%） |
| lost% | 触球后 5s 内被对方下一脚拿走比例（基线 32.6%） | 目标 ≤25% |
另附「触球后果（附加观察，不计入判定）」小节，汇总 baseline vs treatment 的 retained/lost Δpp。

## 判定口径（预注册，不变）
- **ROLLBACK**：任一场失球 ≥4，或 ≥2 场「我方罚单 ≥2 且非胜」→ 自动回滚 v4.5b。
- **KEEP**：越线帧中位 ≤ 基线 31 的 50%，且罚单/进球中位不劣。
- **ITERATE**：无回归但门将未改善 → 下一版只改一处（A 类→v4.7b，B 类→v4.11）。
- 触球后果列**不参与自动化判定**，只作为 v4.18 是否继续的证据（避免再次「单指标定生死」）。

## 每场人工 30 秒检查清单
1. `tail -20 /tmp/round_watch*.out`：确认 `## 判定` 与 `SHIP CMD` 已打印；
2. 打开 `docs/kb/reviews/round-<uuid8>.md`：确认 5 段齐全、`触球后果` 数字合理（n≥15 才有参考性）；
3. 打开 AB 报告：treatment 行数是否等于「上线后已完赛数」（不等说明 shipped_at 或 seen 状态错位 → 重启 watcher 用 `--ab-since auto`）；
4. 若判定 ROLLBACK：确认自动回滚日志在 `/tmp/round_watch*.out`，并 `matchday_check` 复核默认代码 sha；
5. 记录一行到 `docs/kb/online-matches/records.md`（版本/对手/比分/罚单/触球后果/判定）。
