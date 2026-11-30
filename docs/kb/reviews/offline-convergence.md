# 离线收敛页（比赛恢复后 5 分钟决策用）

比赛长期 pending 期间，三个候选已完成「机制实现 → 双门禁 → 离线证据 → 参数敏感性扫描」，
结论是**不加新机制、不再调参**，只等官方赛恢复做 2 场 treatment A/B。

## 一、当前线上状态
- 默认代码：**ver50 = v4.6**（`a40ae045…`，862,109B）；v4.6 = shipped v4.6（含 `guard:line_recover`）
- 预置非默认：**ver55 v4.18**（`29b0b2cb…`）、**ver53 v4.11**（`a198fb82…`）、**ver52 v4.7b**（`dd1937ee…`）
- 队列：**v4.18 → v4.11 → v4.7b**，每轮只 ship 一个
- 官方：SWISS 15 轮，已赛 5 轮 = 2W3L（`00f8d876` vs 123_2016 仍 pending）；rank 1637
- Arena：rating 1251 / rank 1105 / credits 0

## 二、上线判据（预注册，2 场 treatment）
| 候选 | 主指标（vs 基线） | 回滚条件 |
|---|---|---|
| v4.18 | retained ≥5%（基线 1.0%）、lost ≤25%（32.6%）、己方三区 ≤35%（40.6%）、门将越线 ≤50%、strict 落点不劣 | 单场失球≥4 或 ≥2 场「罚单≥2 且非胜」 |
| v4.11 | lost ≤25%、2s 夺回率 ≥60%（38%）、罚单 ≤1/场 | 单场≥2 策略罚单、失球≥4、lost 反升 >5pp |
| v4.7b | A 类丢球 = 0、restart retention ≥55%（54.7%） | 再出现 A 类且失球≥2 |

## 三、离线证据摘要
- **v4.18**：153 次远距离触球，落点 winnable 宽松 24.8%→41.2%（+16.4pp）、严格（1.2s+2.0s）22.2%→36.6%（+14.4pp）；
  半径敏感性 6 组差异 ≤1.3pp → 维持 2.2/3.2/4.2；爆炸半径 kick 命令 15.3%/28.4% 变化（必须线上验证）。
- **v4.11**：185 次真实丢球事件，P1 2s 可达球 81.6%（1.8 m/s，已达实际速度上限 p99 1.19）；爆炸半径 move 1.7%/0.3%、kick 仅 5 条。
- **v4.7b**：own-third 重启 n=27，通道净空 p50 1.92m→3.23m，12/17 被封变通畅、新增被封 0。
- **回放门禁**：4/4 PASS（4 场官方）；但回放只验证「不崩/不冻结」，机制触发靠合成单测 + 几何评估 + 爆炸半径。

## 四、比赛恢复后动作（按顺序）
1. `python3 tools/matchday_check.py --quick` → 若 FAIL 先修（token/git/pkg/watcher）；
2. `bash tools/watchdog_round_watch.sh` 已在跑 → 确认 watcher 日志有新场次；
3. 等新场 FINISHED → 看 `docs/kb/reviews/official-ab-v46.md` 与 `round-<uuid>.md` 五段；
4. 按 §二 判据：KEEP 则等下一场；ITERATE/ROLLBACK 则 ship 队列下一个；
5. `python3 tools/ship_now.py build/candidates/v418-retain-control.agent --display-name com.example.lqinternalmatch-v4.18`（或队列下一个）；
6. ship 后 `matchday_check.py --quick` 复核 + watcher 用 `--ab-since auto` 重启；
7. 记录 `docs/kb/online-matches/records.md` 一行。

## v4.21-clean（新增候选，2026-11-30 round 72）
- 机制：`SUPPORT_DEF_LATERAL_M 1.5→0.35`，防守支援从「主动让开」改为「站上球→门射门线」。
- 证据：shot-lane 审计 9 个丢球仅 1/9 有非门将在 0.8m 走廊内、最近防守者距球中位 1.49m；合成测试 corridor=0.42m 且 dist_ball=3.13m。
- 包：`build/candidates/v421-support-block.agent` sha256 `d3cc6d86…`（862,392B）；4 场官方回放门禁 4/4 PASS。
- 队列更新：**v4.18 → v4.11 → v4.7b → v4.21**（每个一轮、2 场 treatment）。

## 防守射门线（round 73）
- `tools/shot_lane_audit.py`（release 口径）已接入 watcher 复盘（每场自动一段）；9 个可匹配丢球 corridor≤0.8 仅 1/9，但球位集中在门口混战 → v4.21 属几何性改进，仍排最后、须线上 2 场验证。

## 2026-11-30T00:11Z 默认切换（round 74）
- 平台 SWISS 全平台 pending >10h + credits=0 → 等 v4.6 data point 无意义；按用户授权把默认切到离线证据最强的 **v4.18 (ver57, sha 29b0b2cb)**。
- 回滚包 ver50 v4.6 / ver48 v4.5b；watcher+守护已对齐（lanes/AB auto/auto-rollback）。
- 细节见 `docs/kb/reviews/default-switch-v418.md`。
