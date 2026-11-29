# 官方轮次复盘 9f2616b3
uuid: 9f2616b3-2e6c-4fe5-9c82-211bf6f6c10b

## eval_candidate

```
# 单场候选评估 `9f2616b3`

- baseline 场次数：5（finished_at < 2026-11-29T18:30:53Z）
- 比分：0:2（L）

| 指标 | baseline 中位 | 本场 | 判定 | 阈值 |
|---|---|---|---|---|
| 我方罚单/场 | 0 | 2 | FAIL | ≤ baseline+0.5 |
| 门将越线帧/场 | 12 | 62 | FAIL | ≤ 50% baseline（下限 2 帧） |
| kick 命中率 % | 46.67 | 49.14 | PASS | ≥ baseline（v4.9 目标 +5pp） |
| 对方三区触球占比 % | 19.51 | 17.24 | FAIL | 领土指标；top 基准 34–62%，我们 21% |
| 球在己方三区时间 %（越低越好） | 32.10 | 59.10 | FAIL | ≤ baseline−5pp；top 基准 15–27%，我们 40% |
| 重启二点保持率 % | 56.35 | 60.00 | PASS | ≥ baseline（v4.7 目标 +8pp） |
| 射门代理占比 % | 2.63 | 3.45 | PASS | ≥ baseline（v4.8 目标 +3pp） |
| 赛果（非负） | - | 0:2 | FAIL | 胜/平=KEEP 候选 |

**建议：ROLLBACK**（FAIL 5 项）

## 明细

- touch：n=29，out=68.97%，lost=20.69%，retained=0.00%（baseline out=42.11%）
- kick sessions=116，命中=49.14%
- 门将到线帧=126，越线帧=62
- 射门代理 3.45%，射门距离中位 14.05m（baseline 5.46m）


```
## decision_audit

```
1cdb70c3 home missed_loose= 0 restart_gv=0/18 opp3_out=4 own3_turn=1 exposed=65.5% keeper_late=0 ga=1
3c91cebb home missed_loose= 1 restart_gv=0/5 opp3_out=1 own3_turn=3 exposed=60.6% keeper_late=0 ga=0
79ed9bb6 away missed_loose= 5 restart_gv=1/14 opp3_out=1 own3_turn=7 exposed=71.8% keeper_late=1 ga=3
890adfc4 away missed_loose= 0 restart_gv=2/10 opp3_out=0 own3_turn=2 exposed=70.3% keeper_late=0 ga=1
9f2616b3 away missed_loose= 1 restart_gv=1/15 opp3_out=1 own3_turn=3 exposed=71.5% keeper_late=1 ga=2
c19234dd home missed_loose= 5 restart_gv=0/0 opp3_out=0 own3_turn=4 exposed=88.1% keeper_late=2 ga=10
AGG {"matches": 6, "missed_easy_loose_pm": 2.0, "restart_giveaway_pct": 6.5, "opp_third_out_pm": 1.17, "own_third_turnover_pm": 3.33, "exposed_pct": 70.9, "keeper_late_goals_pm": 0.67, "goals_against_pm": 2.83}
-> /tmp/decision_audit-9f2616b3.json

```
## concede classifier

```
9f2616b3-2e6c-4fe5-9c82-211bf6f6c10b-man side=away conceded=2  A=1 B=1 C=0
     203.5s  A  setup=goal_kick_setup(away) dt=22.87  touches=1/2
     711.6s  B  setup=throw_in_setup(home) dt=15.78  touches=2/2

TOTAL conceded=2  A=1 (50%)  B=1 (50%)  C=0 (0%)
[concede_classifier] -> /tmp/concede-9f2616b3.json

```
## next-version recommendation

```
=== concede classifier (treatment window) ===
  9f2616b3 side=away goals=2
TOTAL conceded=2  A=1  B=1  C=0
RECOMMEND: v4.7b  (own-restart (A) concessions=1 -> space-kick first touch)
SHIP CMD : python3 tools/ship_now.py build/candidates/v47b-spacekick.agent --display-name com.example.lqinternalmatch-v4.7b
[decide_next_version] -> /tmp/decide-9f2616b3.json

```
