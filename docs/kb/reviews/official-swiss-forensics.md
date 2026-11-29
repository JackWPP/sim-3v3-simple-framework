# SWISS 正式赛前 4 场丢球取证（2026-11-30 00:20）

我方 = Robot妙妙屋。已赛 4 场：1 胜 3 负（0:1 aqqqq、0:3 lyrics、0:2 林、2:1 误人子弟），进 2 失 6。
数据来源：官方公开 API（`/matches/{uuid}`、`realtime_replay.manifest_url`）+ 10Hz 回放帧（segments 已下载到 `/tmp/official/`）。

## 1. 丢球逐球取证（帧级）

| 场次 | 丢球时刻 | 球过线点 | 直接前因 | 我方最近者 |
|---|---|---|---|---|
| 890adfc4 | 321.0s | (7.13, 0.09) | **我方 goal kick** 摆球 (6.00,-2.00) 停留 5s；我方踢向 (4.19,-2.46)→(3.30,-1.49) 静态球，被对方 robot3 抢下射门 | robot4 距球 0.24m（未及时出脚） |
| 9f2616b3 | 202.3s | (7.10, 0.61) | **我方 goal kick** (6.00,-2.00)，我方踢到 (0.83,-3.52) 被对方 robot1 抢下，11 m/s 直射 | robot4 距球 0.31m（踢向中路） |
| 9f2616b3 | 710.2s | (7.03, 0.94) | **我方 throw-in** 摆球 (5.01,-4.45)，我方 robot6 距球 1.85m **4.6s 未靠近**；对方 robot1 抢下带球，我门将出击至 x=7.15→7.42（**越过门线**） | robot6 1.85m 静止 |
| 1cdb70c3 | 649.7s | (-7.30, 0.97) | 对方抢下我方半场静态球 (-4.08,-3.82)（我方 robot2 距 0.56m 未响应、对方 robot4 0.20m），带至 (-5.67,-0.99) 射门 | robot2 0.56m |
| 79ed9bb6 | 88/146/724s | — | 对方 throw-in 快发后 ≤8s 内被打进（segments 未单独逐帧，来自 events） | — |

共同点：
1. **丢球几乎都始于我方自己的重启（goal kick / throw-in）或我方半场静态球**；
2. 我方最近球员常已在 0.2–0.6m，却不触球（"到了不踢"）或把第一脚踢向中路/被对手站位处；
3. **门将问题**：球过线 y 与门将 y 差 0.7–1.5m（只按 ball.y*0.65 跟随，对高速远射预测失效），并出现门将跑出球门线后方；
4. 比赛碎片化：双方触球各约 30 次/场，throw-in 18–21、goal kick 11–13、ball_free 31–40；我方 attack episodes 6–7 vs 对手 7–10（唯一胜场 9:2，靠压制）。

## 2. 根因映射（代码层）

- **A. 我方重启第一脚踢向危险区**：`_set_play_kick_plan` 的队友短传/前推落点在强对手站位下正好被抢；goal kick 摆球点 (6,±2) 距边线近，短传中路=送球。
- **B. 静态球"到了不踢"**：`attack()` 的踢球触发有迟滞/朝向门控；重启后球静止且我方在球侧后 0.2–0.6m 时，未满足 `KICK_ENTER_M` 或朝向门控 → 5s 白等。
- **C. 门将**：`guard()` 直线跟随 ball.y*0.65（v4.5b），无速度预测、无门线钳制；`guard:clear` 出击后可能越过门线。
- **D. 前场拿不住**：面对强队压迫，第一脚传递被断 → attack episodes 少于对手。

## 3. 修复预案（未落代码，按优先级）

1. **P0 我方重启安全第一脚**：goal kick / throw-in / 间接任意球在己方半场时，落点=「远离最近对手 + 靠边路空当」；power 5.5–6.0；若 1.5m 内有对手贴身，改为沿边线向前推至少 3m。避免短传中路。
2. **P0 静态球立即出脚**：若球速<0.5 且我方最近者<0.9m 且球在场上（非摆放中），把 `KICK_ENTER_M` 的额外门控放宽为「直接踢」；并给 1.2s 超时看门狗（避免 5s 白等）。
3. **P1 门将**：加高速来球预测：`t=(goal_x-ball.x)/vx`，若 `t∈(0,1.5]` 且球速>4 → 目标 y=预测过线点，omni 横移；**x 钳制在门线前 0.25m，任何情况不得越线**；门将解围后 0.8s 内强制回线。
4. **P2 前场推进**：官方强队压迫下先保证不丢，再谈推进（v5 三杠杆是第二阶段）。

## 4. 生效条件

- 线上切代码需 champion 登录态（`/tmp/.champ_token`），当前已丢失且默认 profile/copied profile 均无 token → **需用户重新登录**；拿到 token 后 1 条命令即可 `online_submit.py` 上传新包并 set_default。
- 官方 SWISS 比赛免费，适合作为 P0/P1 补丁的验证场；预注册回滚：连 2 场 ≥2 策略罚单或 0 进球失 ≥6 球 → 回滚 v4.5b。

## 5. 登录后的 2 条命令 runbook（30 秒切代码）

```bash
# 1) 从已登录的 Chrome 取 token（Chrome 已用 /home/xgx/champ-profile + CDP 9222 打开）
python3 tools/champ_token.py

# 2) 上传预注册候选并设为默认（v5.0-final2, 866437B, sha 172da34d…）
python3 tools/online_submit.py build/candidates/v5.0-final2-172da34d.agent \
    --display-name com.example.lqinternalmatch-v5.0
```

回滚（线上下滑时）：

```bash
python3 tools/online_submit.py build/candidates/v4.5b-6fb30100.agent \
    --display-name com.example.lqinternalmatch-v4.5b-rollback
```

官方 SWISS 不消耗 credits；每次切默认代码后，用公开 API 复盘下一轮（无需登录）：
`GET https://api.booster.tech/api/v1/competition/matches?player_id=e60b5555-ca10-4ffc-a099-6bf925822fd2&source=OFFICIAL&ordering=-created_at`

## 6. v4.6 候选（2026-11-30 00:47 构建，待登录上传）

基线 v4.5b + 3 处最小改动：

1. **我方定位球"到了不踢"兜底**（`src/main.py::_act_our_set_play`）：进入定位球阶段 >2.5s 且 taker 距球 ≤2.0m 时，直接按 `_set_play_kick_plan` 的方向/力度踢出（`setplay:force_kick`），不再绕到球后等完美站位。对应 890adfc4 / 9f2616b3 的 5s 白等。
2. **第一脚短传门限收紧**（`src/param.py`）：`SET_PLAY_PASS_OPP_CLEAR_M 1.6→2.4`（落点 2.4m 内不得有对手）、`SET_PLAY_PASS_MIN_DIST_M=2.5`（太近的短传一律不做）。对应 9f2616b3 的 202s 中场被抢断远射。
3. **门将门线保护**（`src/player.py::guard`）：任何情况下 `pose.x < -(half_l-0.05)` 时 `guard:line_recover` 以 omni 2.0m/s 回到 -(half_l-0.7)、y 限 ±1.0；不再允许停在门线后方（9f2616b3 711s 门将在 x=-7.4）。

验证（离线）：
- `py_compile` + `tools/check_names.py` CHECK_OK + `tools/static_check.py` STATIC_CHECK_OK；
- `tools/replay_playcheck.py` 对 4 场 SWISS 官方回放逐帧重放：**4/4 PASS、0 异常、冻结窗口 0**（/tmp/offarch）；
- 构建：`build/com.example.lqinternalmatch-1.1.0.agent`，862109B，sha256 `4d4785019863b32ce6bc0c31e74a97ec6cae8f8889e4bcac48dd30bdcc4b748d`（镜像 agent-dev:0.9.17-alpha-humble，已重新 pull）。

上线顺序（登录后）：先 v4.6（本轮取证修复，风险最小）→ 观察 2 轮（公开回放复盘）；若纪律/防守仍差再考虑 v5.0-final2（已上传 ver49）。回滚包：v4.5b-6fb30100.agent。

## 7. 登录后自动上线（autoship）与官方轮次监控（无需登录）

- `tools/autoship.py`：轮询 champion 登录态（`/tmp/.champ_token` 或 CDP 抓取），token 一出现就自动 `online_submit.py` 上传 v4.6 并校验 codes 列表默认版本，日志 `/tmp/autoship.log`。启动：
  ```bash
  nohup python3 tools/autoship.py --agent build/com.example.lqinternalmatch-1.1.0.agent \
      --display-name com.example.lqinternalmatch-v4.6 --sha256 4d4785019863b32ce6bc0c31e74a97ec6cae8f8889e4bcac48dd30bdcc4b748d \
      --minutes 720 > /tmp/autoship.out 2>&1 &
  ```
- `tools/official_round_watch.py`：只用公开 API 轮询官方比赛，发现新的 finished 场次就下载回放到 `/tmp/official/` 并追加一行到 `/tmp/official-rounds.md`（不需要登录）。SWISS 15 轮（截止 2026-12-01T15:59Z），每轮结束可自动取证。
- 登录窗口：`/home/xgx/champ-profile` 的 Chrome 已开在 champion 页面（CDP 9222），用户登录后 autoship 会自行完成上传，无需人工再操作。

## 8. 复盘门禁升级：side 映射 + 重启首脚延迟审计（2026-11-30 01:15）

官方 4 场里我们 **3 场是 away**（890adfc4 / 79ed9bb6 / 9f2616b3），此前 `replay_playcheck` 固定把 home 当我方，语义不对。已改：

- `tools/replay_playcheck.py --our-side {home,away}`：away 时把 away 机器人映射为我方、team 编号翻转（1↔2）、罚单按 as-away 查询。
- `tools/replay_playcheck.py --trace-out FILE`：逐帧落盘 `{kind:frame, snap{state,set_play,kicking_team,stopped,secondary_time}, ball}` 与 `{kind:kick, pid, dir, power, ball}`，供决策级 A/B。
- `tools/restart_audit.py --uuids ... --our-side away --control-ref ef64d23 --cand-ref WORKTREE`：对比两版在同一批回放上的「我方定位球首脚延迟」。

首轮审计（3 场 away + 1 场 home，共 54 段我方定位球）：

| 版本 | restarts | 有踢 | 无踢 | 首脚延迟 median | p90 |
|---|---|---|---|---|---|
| v4.5b (`ef64d23`) | 54 | 50 | 4 | **3.11s** | 8.39s |
| v4.6b (worktree) | 54 | 50 | 4 | **3.11s** | 8.39s |

→ 两版决策零差异：延迟由**机器人实际走位**决定（回放帧里机器人到 2.2m 才触发踢球），不是「到位却不踢」的判定。据此：
1. v4.6 的 `setplay:force_kick` 与 v4.6b 的「任意非门将 2.2m 内急诊踢」在这 4 场回放里**均未触发**，不能拿回放证明有效；
2. **v4.6b 降级为候选**（`build/com.example.lqinternalmatch-1.1.0.agent`，862572B，sha256 `e5a92030…`，commit 待定），不上线；上线仍按 v4.6（`4d478501…`）；
3. 4 段无踢的重启需要单独看（球员受罚/球被对方抢先），下一轮用 trace 定位。

真正能压首脚延迟的只有走位（approach 距离/绕后策略），需要在**能跑仿真**的地方验证，回放无法评估运动改动——这也解释了为什么 v4.6 的两处修复必须线上验证。

## 9. v4.6 的 force_kick 是死代码 → 改上 v4.6b（2026-11-30 01:32）

复盘门禁之外补了一层**离线决策单测** `tools/decision_tests.py`（stub 平台包 + 假 backend，构造合成 Context 直接调真实策略函数），第一次跑就抓到一个严重问题：

- v4.6 的「到了不踢」兜底分支条件为
  `d > SET_PLAY_NEAR_BALL_M(2.2) and d <= SET_PLAY_FORCE_REACH_M(2.0)` → **永远不可能成立**，该分支自上線起就是死代码。
- 也就是说 v4.6 的定位球首脚修复**实际没生效**（keeper 的 `guard:line_recover` 是正常的，单测已覆盖）。
- v4.6b 的 emergency 分支（放开 >1.5s 后，任一非门将 ≤2.2m 直接踢）**没有这个矛盾**，单测证明可触发：`test_emergency_kick_fires_for_non_taker` PASS。

处理：
1. 删除死分支与 `SET_PLAY_FORCE_KICK_S/FRESH_REACH_M` 两个参数（`src/main.py`、`src/param.py`）。
2. 新增 `tools/decision_tests.py`（4 项：guard:line_recover 触发、emergency_kick 触发、普通主罚踢球、死代码回归）→ `4/4 passed`；纳入提交前门禁（与 py_compile / check_names / static_check / replay_playcheck 并列）。
3. **上线包改为 v4.6b**：`build/v46b-final.agent`，862365B，sha256 `dcc04a09b105a923891b508be744e3d0ba290da9da4768bc5ecc6080f1d38446`（含 `setplay:emergency_kick` + `guard:line_recover`，不含 `force_kick`）。
4. autoship 已改为上传该包；回滚包仍是 `build/candidates/v4.5b-6fb30100.agent`。

教训：**决策分支必须被单测覆盖才能上线**——回放只能验证「当时是否触发」，无法验证「给定条件下是否会触发」，死代码可以静默通过所有 replay 门禁。

## §9 更正（2026-11-30）：开放期首脚延迟 ≈ 0，v4.6b emergency 无收益

用 `tools/restart_pred.py` 在真实回放位置（`replay_playcheck --trace-out` 的逐帧 `tm`）上推演：

| 场次 | 重启段 | 有踢 | 开放期实际延迟 median | p90 | max | >1s |
|---|---|---|---|---|---|---|
| 79ed9bb6 (away) | 18 | 15 | **0.00s** | 5.15s | 5.41s | 4 |
| 1cdb70c3 (home) | 25 | 25 | **0.00s** | 2.86s | 5.74s | 3 |

结论：此前「定位球 median 3.11s 才踢」是把 `stopped=True` 的摆球期也算进去了，
而摆球期裁判要求全停（我们无从提速）。开放期（`stopped=False`）的决策是「立刻踢」。

→ 因此：
1. v4.6b 的 `emergency_kick` 分支（开放 >1.5s 且 2.2m 内直接踢）**没有实际收益，不上线**；
   上线包回退为 v4.6（`build/v46-final.agent`，sha256 `a40ae045…`）。
2. 保留 v4.6 的两处真实改动：定位球首脚落点避人（`SET_PLAY_PASS_OPP_CLEAR_M 1.6→2.4`、
   `SET_PLAY_PASS_MIN_DIST_M=2.5`）与门将 `guard:line_recover`。
3. 保留 `tools/decision_tests.py`（8/8）作为提交前门禁；回放无法验证运动类改动，
   该结论只能靠线上 A/B 证明。

## §10 上线后的自动判读闭环（login → ship → 回放 → 判定）

登录恢复后由三条命令组成闭环，无需人工取数：

1. `autoship.py`（已后台常驻）：等到 token 即上传 v4.6（`build/v46-final.agent`，sha `a40ae045…`）、
   设为默认、并启用回滚看门狗（2 场「我方罚单≥2 且非胜」或单场失球≥4 → 自动回滚 v4.5b）。
2. `official_round_watch.py --out-dir /tmp/official --ab-baseline docs/kb/reviews/official-baseline-metrics.json \
   --ab-since auto --ab-out docs/kb/reviews/official-ab-report.md`
   —— 新 FINISHED 官方场次自动下载回放，随即跑 `official_metrics.py` + `official_ab_report.py`，
   把「判定: KEEP/ITERATE/ROLLBACK/WAIT」一行打到日志。
3. 人（或下一轮 goal round）读 `official-ab-report.md` 决定下一步：KEEP 继续观察；ITERATE 只改一处；
   ROLLBACK 已由 autoship 自动执行。

判定协议（预先登记，避免事后调参）：KEEP = treatment 门将越线帧/场中位 ≤ 基线中位（31 帧）的 50%，
且我方罚单不劣于基线中位（0.5/场）、进球中位不劣于基线（0.5/场）；ROLLBACK = 任一单场失球 ≥4，或
≥2 场「我方罚单 ≥2 且非胜」；其余为 ITERATE。基线 6 场明细见 `docs/kb/reviews/official-baseline-metrics.md`
与 `official-baseline-metrics.json`（可直接作为 `--ab-baseline` 输入）。

## §11 我方定位球「二点球控制率」基线（v4.5b，53 段重启）

`tools/restart_retention.py`（帧级，无需登录）：对每段我方定位球（goal kick / throw-in /
corner / free kick），取「我方第一脚触球使 set play 结束（ball_free）」时刻，查 +1.5s 时
离球最近的是哪一方机器人，作为「二点球控制」代理。

| 场次 | 我方 | 比分 | 重启段 | retention@1.5s | 前向踢占比 | 横向/后向 | 踢球距离中位 |
|---|---|---|---|---|---|---|---|
| 890adfc4 | away | 0:1 | 10 | **40.0%** | 90.0% | 0% | 1.42m |
| 79ed9bb6 | away | 0:3 | 14 | 57.1% | 57.1% | 7.1% | 0.78m |
| 9f2616b3 | away | 0:2 | 15 | 60.0% | 66.7% | 0% | 0.77m |
| 3c91cebb | home | 1:0 | 5 | 60.0% | 40.0% | 20% | 1.09m |
| 1cdb70c3 | home | 2:1 | 9 | 55.6% | 11.1% | 11.1% | 0.52m |
| **合计** | | | **53** | **54.7%** | | | |

读法：约 45% 的我方重启在 1.5s 时由对手更接近球——即第一脚踢出后二点球被对手拿走；
输得最惨的 890adfc4 正好是「90% 前向踢 + retention 40%」：落点朝中场、被对手直接顶回。
→ 上线后（v4.6）用同一脚本重跑，retention 变化作为「定位球首脚是否更安全」的客观指标，
并已接入 `tools/official_ab_report.py --retention-baseline/--retention-treatment` 自动对比
（KEEP 期望 retention 不低于基线、越多越好）。基线 JSON：`docs/kb/reviews/official-restart-retention.json`。

## §12 v4.7 候选（未上线）：己方三区定位球「找空间」第一脚

**数据依据**（§11 的 53 段我方重启，按落点对手距离切分二点球保留率）：

| 落点最近对手 | 保留率 | 说明 |
|---|---|---|
| < 1.5 m | **20.0%** (3/15) | 第一脚直接传到对手脚下 |
| ≥ 3.0 m | **75.0%** (9/12) | 到空当 |
| 前向直踢 | **36.7%** (11/30) | 朝中场顶，被对手顶回 |
| 横向/后向 | **78.3%** (18/23) | 短传/侧向更安全 |

**改动**（仅 `src/main.py` + `src/param.py`，基线 v4.6）：
- 新增 `_space_kick_target()`：己方三区（`ball.x < -3.5`）定位球没有安全队友可传时，
  在「相对进攻方向 ±100°、半径 2.5/4.0/5.5m」的候选点里选落点；评分 =
  沿整条踢球通道（40%/70%/100% 采样）的最近对手距离 + 0.12×前向坐标；
  通道打分是因为「只算终点」会挑中「终点空旷但中途 1.1m 贴着对手」的直塞线。
- 新增参数：`SET_PLAY_SPACE_MARGIN_M=1.0`、`SET_PLAY_SPACE_MIN_OPP_CLEAR_M=2.4`、
  `SET_PLAY_SPACE_RADII_M=(2.5,4.0,5.5)`、`SET_PLAY_SPACE_ANGLE_DEG=100`、
  `SET_PLAY_SPACE_ANGLE_STEP_DEG=20`、`SET_PLAY_SPACE_POWER_BASE=3.2`、
  `SET_PLAY_SPACE_POWER_PER_M=0.45`、`SET_PLAY_SPACE_POWER_MAX=6.0`。
- 力度按落点距离插值（3.2→6.0），不再固定「向前 2m 轻推」。

**验证**：
- `tools/decision_tests.py` 新增 2 项（10/10 PASS）：①前向通道被三名对手封住时，
  选中通道的净空必须比直塞方向好 ≥0.5m 且 ≥1.5m；②任何情况下落点不得指向己方门线。
- 回放门禁（4 场官方 SWISS 回放、`--our-side` 正确映射）正在跑；
- 构建候选 `build/candidates/v47-spacekick.agent`，863658B，sha256
  `69080d4aac76e90bf52ae8fbe0a67dd5ec6d27bbc82685a229733104ee1dad2d`（未上线）。

**上线门槛（预注册）**：先 ship v4.6，跑 1–2 场官方赛；若 `restart_retention` 的
retention@1.5s 仍 ≤ 55%（基线 54.7%），或 v4.6 仍出现「定位球第一脚被断」导致失球，
再 ship v4.7；否则保持 v4.6 不引入额外变量。

## §13 第 5 轮对手侦察（123_2016，公开回放，2026-11-30 02:35）

用新工具 `tools/opponent_scout.py`（纯公开 API，可复用给任意 player_id）拉取对手近 4 场官方赛并整理：

- 战绩 **1W 0D 3L，进 2 失 7**（唯一胜场 2:1 我不姓毛好不好）。
- **罚单极多**：4 场共 **24 张**（3/1/8/12），其中 `fallenRobot` 合计 18 张（M-04：倒地 10s 未起身），`illegalPosition` 6 张。对 lok 一场 12 张全是 fallenRobot。
- **无效进球 11 次**（`goal_disallowed_indirect` 3/1/3/4）：说明其定位球（开球/界外球/球门球）经常直接打门，被规则判无效。
- 比赛同样碎片化：`throw_in_setup` 17–40 场、`goal_kick_setup` 10–20 场、`ball_touch` 59–83。

**结论/赛前策略**：
1. 对手纪律极差、频繁倒地，30s 少打人窗口多 → 我们应**保持纪律、别送对方定位球**，把比赛拉进正常对抗即可获得优势。
2. 对手定位球直接射门会被判无效（规则 G-05 族），我们防守对方定位球时不必过度冒进，保持 1.45m 避让即可。
3. 我们自身近期 0 罚单趋势要保持；v4.6 的定位球落点避人 + 门将越线回场正是针对自己送机会的问题，方向一致。
4. 不因对手弱而临时换 v4.7：保持 v4.6 单一变量，等这场回放出来再按 A/B 协议判定。

**A/B 窗口口径修正（02:50）**：官方轮次会提前建赛（第 5 轮 `created_at=11-29T14:42Z`，早于 v4.6 上线 18:30Z），
但 `result.finished_at=11-30T03:1xZ` 在 ship 之后。`official_ab_report.py` 的 treatment 过滤已改为
「`finished_at` 优先、`created_at` 兜底」，`official_metrics.py` 行内新增 `finished_at`。
已用归档回归验证：since=14:00Z → 1cdb70c3 计入（我方 0 罚单/对方 9 罚单/越线 12 帧）；since=18:30Z → 0 场 WAIT。

## §14 备用版本 v5.0-final2 的官方回放门禁（2026-11-30 02:55）

- 分支 `v5`（HEAD `c337abc`，即已上传 version 49 的 v5.0 机制集）在 4 场官方 SWISS 回放上
  用 `tools/replay_playcheck.py --our-side` 逐帧重放：**4/4 PASS、0 异常**
  （890adfc4 away 6212 帧 / 79ed9bb6 away 6721 帧 / 9f2616b3 away 6897 帧 / 1cdb70c3 home 6632 帧）。
- 结论：v5.0-final2 在官方赛对手与场景下不会因异常冻结；作为「v4.6/v4.7 都未通过验收」时的
  第三级备选（version 49 已在平台，`is_default=false`）。正式切换仍需 ≥2 场 A/B 证据，
  当前官方每轮间隔数小时，SWISS 结束前不轻易跳大版本。

## §16 踢球执行率审计（v4.9 立项依据，未上线）

新工具 `tools/official_kick_audit.py`：从回放 `commandIntents` 还原我们实际下发的踢球指令（按 kick session 聚合），与 `ball_touch` 事件比对，衡量「进入踢球模式→真正触到球」的成功率。

| 场次 | 我方 | 比分 | kick sessions | 命中 | 命中率 | 未命中时长中位 | 命中时长中位 |
|---|---|---|---|---|---|---|---|
| 1cdb70c3 | home | 2:1 | 84 | 34 | 40% | 0.79s | 2.06s |
| 3c91cebb | home | 1:0 | 65 | 38 | 58% | 3.30s | 6.27s |
| 79ed9bb6 | away | 0:3 | 150 | 70 | 47% | 0.21s | 1.52s |
| 890adfc4 | away | 0:1 | 133 | 53 | 40% | 0.35s | 0.59s |
| 9f2616b3 | away | 0:2 | 116 | 57 | 49% | 0.24s | 1.52s |
| c19234dd | home | 1:10 | 32 | 19 | 59% | 2.06s | 1.41s |

**合计 271/580 = 47%**（注意：replay 的 ball_touch 事件有 1s 去重，命中率为下限）。

判读：
1. 一半以上的踢球指令没有触到球——主要发生在**远距离进入踢球模式后被中途撤销**（未命中 session 时长中位 0.21–0.79s，明显短于命中的 1.5–6.3s）。即：机器人从 2.0m 外开始 kick 任务 → 还没走到球前就因距离/球移动/对手干扰被 attack() 撤销 → 再进入、再撤销，形成「kick 抖动」。
2. 这不是战术选择问题，而是执行层：与 top 队「每次触球 travel 2.14m」的差距，部分来自我们浪费了大量 kick session。
3. **v4.9 候选（待 v4.6/v4.8 官方验证后再定）**：
   - `KICK_ENTER_M` 2.0→1.4、`KICK_EXIT_M` 2.5→2.8（进入更近、退出更晚，减少抖动）；
   - 启动 kick 后设 0.6s 最短承诺期（`attack:commit`），期间即使距离>2.5 也不 release；仅对手在球侧且更近时提前放弃；
   - 若连续 3 次 kick 未触球（用 `_kicking` 起始时间判断）→ 退到球后侧 0.6m 再重启 kick。
   - 验收（线上 2 场）：kick 命中率 ≥70%、每场 kick sessions ≤80（home）/≤110（away）。

**§16 追加（round 22 复核）：起点距离不是主因。** 工具升级后统计每个 kick session 起始帧的「机器人-球距离」：
未命中 session 起始距球中位 1.11/1.76/1.61/1.52/1.26/0.53m，命中 1.19/1.60/1.37/1.23/1.36/0.45m（按 1cdb70c3/3c91cebb/79ed9bb6/890adfc4/9f2616b3/c19234dd 顺序）——两者几乎相同，且 c19234dd 的未命中 session 起始距球只有 0.53m（更近）。
→ **不采纳「KICK_ENTER 2.0→1.4」这一改法**（数据不支持）；未命中更可能来自对抗中球被带走/踢球姿态未成立/回放触球事件去重，需线上用 kick 命中率指标复核后再定。v4.9 暂缓，不在官方赛前改动。
