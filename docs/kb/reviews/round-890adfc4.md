# 官方轮次复盘 890adfc4
uuid: 890adfc4-92d1-4055-a251-d664a847ba48

## eval_candidate

```
# 单场候选评估 `890adfc4`

- baseline 场次数：5（finished_at < auto）
- 比分：0:1（L）

| 指标 | baseline 中位 | 本场 | 判定 | 阈值 |
|---|---|---|---|---|
| 我方罚单/场 | 0 | 2 | FAIL | ≤ baseline+0.5 |
| 门将越线帧/场 | 50 | 12 | PASS | ≤ 50% baseline（下限 2 帧） |
| kick 命中率 % | 49.14 | 39.85 | FAIL | ≥ baseline（v4.9 目标 +5pp） |
| 对方三区触球占比 % | 19.51 | 6.45 | FAIL | 领土指标；top 基准 34–62%，我们 21% |
| 球在己方三区时间 %（越低越好） | 32.10 | 49.30 | FAIL | ≤ baseline−5pp；top 基准 15–27%，我们 40% |
| 重启二点保持率 % | 58.55 | 40.00 | FAIL | ≥ baseline（v4.7 目标 +8pp） |
| 射门代理占比 % | 2.63 | 29.03 | PASS | ≥ baseline（v4.8 目标 +3pp） |
| 赛果（非负） | - | 0:1 | FAIL | 胜/平=KEEP 候选 |

**建议：ROLLBACK**（FAIL 6 项）

## 明细

- touch：n=31，out=54.84%，lost=22.58%，retained=0.00%（baseline out=42.11%）
- kick sessions=133，命中=39.85%
- 门将到线帧=58，越线帧=12
- 射门代理 29.03%，射门距离中位 8.44m（baseline 5.46m）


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
-> /tmp/decision_audit-890adfc4.json

```
## concede classifier

```
890adfc4-92d1-4055-a251-d664a847ba48-man side=away conceded=1  A=1 B=0 C=0
     321.3s  A  setup=goal_kick_setup(away) dt=15.28  touches=1/2

TOTAL conceded=1  A=1 (100%)  B=0 (0%)  C=0 (0%)
[concede_classifier] -> /tmp/concede-890adfc4.json

```
## next-version recommendation

```
=== concede classifier (treatment window) ===
  890adfc4 side=away goals=1
TOTAL conceded=1  A=1  B=0  C=0
RECOMMEND: v4.7b  (own-restart (A) concessions=1 -> space-kick first touch)
SHIP CMD : python3 tools/ship_now.py build/candidates/v47b-spacekick.agent --display-name com.example.lqinternalmatch-v4.7b
[decide_next_version] -> /tmp/decide-890adfc4.json

```
## rating snapshot

```
{
 "at": "2026-11-30T06:18:50+08:00",
 "official_standing": {},
 "official_record": {
  "wins": 2,
  "draws": 0,
  "losses": 6,
  "recent": [
   {
    "created_at": "2026-11-29T12:42:41Z",
    "state": "finished",
    "home": "Robot妙妙屋",
    "away": "误人子弟小霸王",
    "score": "2:1",
    "result": "W"
   },
   {
    "created_at": "2026-11-29T10:42:45Z",
    "state": "finished",
    "home": "林",
    "away": "Robot妙妙屋",
    "score": "2:0",
    "result": "L"
   },
   {
    "created_at": "2026-11-29T08:44:29Z",
    "state": "finished",
    "home": "lyrics",
    "away": "Robot妙妙屋",
    "score": "3:0",
    "result": "L"
   }
  ]
 },
 "credits": "None"
}
[rating_log] appended -> /home/xgx/wpp1/sim-3v3-simple-framework/docs/kb/online-matches/rating-log.md

```
