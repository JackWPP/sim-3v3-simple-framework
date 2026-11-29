# 官方轮次复盘 1cdb70c3
uuid: 1cdb70c3-b8f1-4377-a013-54d7abab1976

## eval_candidate

```
# 单场候选评估 `1cdb70c3`

- baseline 场次数：5（finished_at < 2026-11-29T18:30:53Z）
- 比分：2:1（W）

| 指标 | baseline 中位 | 本场 | 判定 | 阈值 |
|---|---|---|---|---|
| 我方罚单/场 | 1 | 0 | PASS | ≤ baseline+0.5 |
| 门将越线帧/场 | 50 | 12 | PASS | ≤ 50% baseline（下限 2 帧） |
| kick 命中率 % | 49.14 | 40.48 | FAIL | ≥ baseline（v4.9 目标 +5pp） |
| 对方三区触球占比 % | 17.24 | 66.67 | PASS | 领土指标；top 基准 34–62%，我们 21% |
| 球在己方三区时间 %（越低越好） | 49.30 | 19.30 | PASS | ≤ baseline−5pp；top 基准 15–27%，我们 40% |
| 重启二点保持率 % | 58.55 | 55.60 | FAIL | ≥ baseline（v4.7 目标 +8pp） |
| 射门代理占比 % | 2.63 | 8.33 | PASS | ≥ baseline（v4.8 目标 +3pp） |
| 赛果（非负） | - | 2:1 | PASS | 胜/平=KEEP 候选 |

**建议：ITERATE**（FAIL 2 项）

## 明细

- touch：n=24，out=54.17%，lost=25.00%，retained=0.00%（baseline out=42.11%）
- kick sessions=84，命中=40.48%
- 门将到线帧=26，越线帧=12
- 射门代理 8.33%，射门距离中位 1.71m（baseline 8.04m）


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
-> /tmp/decision_audit-1cdb70c3.json

```
## concede classifier

```
1cdb70c3-b8f1-4377-a013-54d7abab1976-man side=home conceded=1  A=0 B=0 C=1
     653.7s  C  setup=throw_in_setup(away) dt=193.57  touches=2/2

TOTAL conceded=1  A=0 (0%)  B=0 (0%)  C=1 (100%)
[concede_classifier] -> /tmp/concede-1cdb70c3.json

```
