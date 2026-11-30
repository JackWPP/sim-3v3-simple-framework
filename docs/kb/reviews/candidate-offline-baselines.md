# 候选离线基线总表（v4.7b / v4.11 / v4.18）

比赛长时间 pending 期间，把三个候选的离线证据与「上线判据/回滚条件」统一登记，避免比赛恢复后临时翻文档。

## v4.7b（space-kick，A 类「我方重启被断」专项）
- 证据：own-third restarts n=27；通道净空 p50 **1.92m → 3.23m**；原被封 17 个中 **12 个变通畅**，仍封 5；**新增被封 0**（3 个「净空少 >0.3m」样本本就有 6–7.8m 净空）。
- 包：`build/candidates/v47b-spacekick.agent` 863,032B / sha `dd1937ee…`；平台 ver52 STAGE。
- 上线判据（2 场 treatment）：A 类丢球 = 0，且 restart retention ≥55%（基线 54.7%）。
- 回滚：出现 ≥1 次 A 类丢球且失球 ≥2，或单场失球 ≥4。

## v4.11（counterpress，B 类「运动战被穿」专项）
- 证据（同回放 v4.6 vs v4.11，2 场）：kick 命令 1859→1824 / 1231→1217（仅 5 条变化，基本不动进攻）；
  move 命令差异 **191/11280（1.7%）** 与 **22/7219（0.3%）**，集中在丢球后 2s 窗口；插桩统计丢球 15 次、press 命中 21 帧。
- 包：`build/candidates/v411-counterpress.agent` 863,779B / sha `a198fb82…`；平台 ver53 STAGE。
- 上线判据（2 场 treatment）：lost_per_touch ≤25%（基线 32.6%）、2s 内夺回率 ≥60%（playbook 基线 38%）、我方罚单 ≤1/场。
- 回滚：单场 ≥2 张策略罚单，或单场失球 ≥4，或 lost_per_touch 反升 >5pp。

## v4.18（受控踢球 v2，本次主候选）
- 证据：153 次远距离触球，落点「winnable」宽松 **24.8%→41.2%（+16.4pp）**、严格（1.2s+2.0s 双时域）**22.2%→36.6%（+14.4pp）**；
  爆炸半径：kick 命令帧方向变化 15.3%/28.4%、力度 18.9%/30.3%（确有行为变化，必须线上 A/B）。
- 包：`build/candidates/v418-retain-control.agent` 863,098B / sha `29b0b2cb…`；平台 ver55 STAGE。
- 上线判据（2 场 treatment）：retained_per_touch ≥5%（基线 1.0%）、lost_per_touch ≤25%（基线 32.6%）、
  球在己方三区 ≤35%（基线 40.6%）、门将越线帧 ≤基线 50%、策略罚单 ≤1/场；
  **strict 落点评估不劣于基线**（离线口径保持 +10pp 以上）。
- 回滚：单场失球 ≥4，或 ≥2 场「我方罚单 ≥2 且非胜」，或 retained 无改善且 lost 反升。

## 队列与预算
- 顺序：**v4.18 → v4.11 → v4.7b**，每轮只 ship 一个、2 场 treatment。
- credits=0，无法主动打竞技场；官方赛恢复后由 watcher 自动归档/判定/回滚，Lead 只做最终确认。

## v4.18 半径敏感性（round 67）
- 6 半径组合扫描（n=153）：strict winnable 32.7%–37.9%，发布版 2.2/3.2/4.2 为 36.6%，与最优 mid2 仅差 1.3pp（≈2 样本）→ 维持不变，mid2 留作 ITERATE 微调备选。

## v4.11 反抢参数敏感性（round 68）
- 185 次真实丢球事件模拟：P1 2s 可达球比例 78.4%(1.5) / 81.6%(1.8，现值) / 84.9%(2.1) / 89.2%(2.5)。
- 实测机器人实际速度 p90 1.00 / p99 1.19 m/s → 1.8 命令已饱和，**不上调**；详见 `docs/kb/reviews/press-param-sensitivity.md`。

## 门将横移执行层（未立项）
- 初审：`docs/kb/reviews/keeper-track-audit.md`（6 场；latv p50≈0、p90 0.15–0.64 m/s；口径待收紧）。
- 决定：暂不立项，比赛恢复并消化 v4.18/v4.11 后再作为第一优先。

## 门将严口径复核（round 70）
- 只统计正朝我方门飞来的球（t≤0.8s、|predicted y|<1.3）：183 帧 on-target，gap>0.6m 占 45.4%，**物理不可及仅 8.2%**。
- v4.6 guard 已含 predict+omni 横移，残差为执行层；**不立项 v4.19**，加回归测试锁行为（`test_guard_lateral_omni_tracks_ball`）。

## 「第二人/门将孤单」假设（round 71，已否定）
- 事件级统计 17 个丢球前 3s：己方三区非门将中位 **2 人**、禁区中位 **1.32 人**、无任何窗口缺人 → 假设不成立。
- 不立项 v4.20；详见 `docs/kb/reviews/defensive-second-man-audit.md`。

## 已否决方向（round 75）
- **v4.22 kick-and-follow（踢完追落点）不做**：193 次触球可追率仅 7.8%（0.8s）/11.9%（1.2s）/14.5%（1.6s），
  0.8s 窗口所需速度中位 4.02 m/s 远超机器人上限（p99 1.19 m/s）。retained=1% 的根因是球被踢太远，不是没人跑。
  详见 `docs/kb/reviews/follow-up-eval.md`。
