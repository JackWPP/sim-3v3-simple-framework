# 候选包清单 & 赛后决策树（round 30 预注册）

## 1) 候选包（本地 build/ 被 gitignore，清单入库）

| 版本 | 包 | 大小 | sha256(前16) | 机制标记 |
|---|---|---|---|---|
| v4.5b (control) | build/candidates/v4.5b-6fb30100.agent | 861653B | 6fb30100efdbca80 | emergency_kick,force_kick,intercept,line_recover,omni_chase,space_kick |
| v4.6 (shipping/default ver50) | build/v46-final.agent | 862109B | a40ae0456f18f943 | emergency_kick,force_kick,intercept,line_recover,omni_chase,space_kick |
| v4.7 space-kick | build/candidates/v47-spacekick.agent | 863658B | 69080d4aac76e90b | emergency_kick,force_kick,intercept,line_recover,omni_chase,space_kick |
| v4.8 attack-params | build/candidates/v48-attack.agent | 863793B | a9ab78b7af2c2590 | emergency_kick,force_kick,intercept,line_recover,omni_chase,space_kick |
| v4.9 kick-gate | build/candidates/v49-kickgate.agent | 863035B | f9be6e5bafb17a97 | emergency_kick,force_kick,intercept,line_recover,omni_chase,space_kick |
| v4.10 omni-chase | build/candidates/v410-omnichase.agent | 862926B | d3e5488108f5ea20 | emergency_kick,force_kick,intercept,line_recover,omni_chase,space_kick |
| v5.0-final2 (ver49 non-default) | build/candidates/v5.0-final2-172da34d.agent | 866437B | 172da34d7c826c84 | emergency_kick,force_kick,intercept,line_recover,omni_chase,space_kick |

完整 sha256：
- v4.5b (control): `6fb30100efdbca80d4dbf27661057ba2da231927107c8f3a4c084667c778bda2`
- v4.6 (shipping/default ver50): `a40ae0456f18f943d55655e9cb11e5febd8325123d1b58d331b4ed20eef8ea1b`
- v4.7 space-kick: `69080d4aac76e90bf52ae8fbe0a67dd5ec6d27bbc82685a229733104ee1dad2d`
- v4.8 attack-params: `a9ab78b7af2c2590fa865b5c95c07bfb0c9c20dce333debe65c0fea2b1066057`
- v4.9 kick-gate: `f9be6e5bafb17a97b93789cf0e9d2b27f8c32f9f799e090cad4ebec57244dfa6`
- v4.10 omni-chase: `d3e5488108f5ea20eadabb4b25103c5018b584c969cfb8707a2e7c9c625340ea`
- v5.0-final2 (ver49 non-default): `172da34d7c826c8440c10e3da3092e2c9734bfc03d9575801e78e6c154318338`

说明：v4.6 是当前线上默认（ver50）；其 `setplay:force_kick` 是死代码（条件自相矛盾），无害但不生效；`guard:line_recover` 有效。

## 2) 赛后 10 分钟决策树（自动复盘后按顺序判断）

输入：`docs/kb/reviews/round-<uuid8>.md`（eval_candidate + decision_audit）+ `docs/kb/reviews/official-ab-v46.md`（AB 判定）。

1. 纪律闸门：任一新场 `our_penalties ≥ 2` 或出现策略性罚单（R-06/R-07/M-02）→ 先修纪律，不上新版本。
2. 防守闸门：单场失球 ≥ 4 或 `nearest_goal_robot_behind_line_frames` > 基线中位（本次基线 26–130 帧/场）→ 回滚 v4.5b（`tools/ship_now.py build/candidates/v4.5b-6fb30100.agent --display-name com.example.lqinternalmatch-v4.5b-rollback`）。
3. 领土闸门（主指标）：`ball_own_third_pct` > 35% 或对方三区触球占比 < 20% → 上 **v4.8**（前场推进/落点参数），连打 2 场，若仍不改善则回滚。
4. 执行闸门：`kick_hit_pct` < 40% 或 kick 平均时长 < 1.0s → 上 **v4.9**（kick 球速门控）。
5. 抢球闸门：`decision_audit` 显示近距松球丢失 ≥ 4 次/场 → 上 **v4.10**（omni chase）。
6. 全 PASS（未输、无策略罚单、领土/执行均不低于基线）→ KEEP v4.6，换下一轮继续观察。
7. 任何新版本上线后，必须用同一条 watcher 命令继续跑，AB 判定自动出。

只允许「一版本一变量」：同一轮最多上 1 个候选；先修 bug 再谈机制。

## 3) 评估工具校准（round 32：6 场历史比赛当「假想 treatment」）

用 `eval_candidate.py --uuid <历史场> --since <该场完赛时刻>` 逐场回放决策：
- 1:10 负 → ITERATE（只 FAIL「赛果」）；1:0 胜 → ITERATE（FAIL 罚单/门将越线）；
- 0:1、0:3、0:2 负 → ROLLBACK（FAIL 3–6 项）。
→ **单场 eval 的 ROLLBACK 噪声敏感**，不能单独用于上线/回滚；官方 A/B 必须 ≥2 场 treatment、按「多场中位 + 任一场失球 ≥4 硬闸门」判。kick 命中率/门将越线帧数与对手风格强相关（同版本 6 场 40–59%），只能同阶段比较。


## v4.7b clean rebuild (2026-11-30, branch v47b)

Old v4.7 candidate (`v47-spacekick.agent`, sha `69080d4a…`) was contaminated with
`setplay:emergency_kick` (built on the v4.6b tree) → superseded by
`build/candidates/v47b-spacekick.agent`, 863032 B,
sha256 `dd1937eec688365f9a43506880320e65a2e4ddd303b15771c10cff230e6d411e`,
single mechanism = space-kick only (details: `v47b-clean-spacekick.md` on branch v47b).

## 4. 预上传状态（离线验证 ship 管线）
- ver52 `com.example.lqinternalmatch-v4.7b-STAGE`（v4.7b clean，sha dd1937ee…，863032B）
- ver53 `com.example.lqinternalmatch-v4.11-STAGE`（v4.11 counterpress，sha a198fb82…，863779B）
- 线上默认 ver50 v4.6（a40ae045…）；v4.5b(ver48) 竞技场 19 场 14W2D3L（win_rate 0.7368）可作回滚/控制组参照。

## v4.13 retention-kick (2026-11-30, branch v413, 未上线)

基线 = v4.7b（space-kick）。只改 `_coordinated_kick_plan()` 最后 fallback：
远距离推球由「朝门方向推进 2.2m」改为候选落点扫描（±90°/步长15°/半径2.2-4.2m，
前向强制 ≥0.8m；评分 = 1.2×落点离最近对手 + 0.6×通道净空 − 0.45×我方到落点距离；
力度 3.2-4.6；标签 `attack:retain`）。动机：官方 6 场 193 次触球 retained=0、
对方三区触球 77.5% 直接出界（见 v413-retention-kick.md）。

- 包 `build/candidates/v413-retain.agent`，863807 B，sha256
  `c9fedbd9c1a260536b89343c4578883b353249a16e5578999e2ed06c46e2dfb4`
- 门禁：decision_tests **14/14 PASS**、replay 门禁 **4/4 PASS**、静态三件套 OK
- 包内容 marker：`attack:retain`+`_space_kick_target`；无 press/emergency/force
- 上线条件（预注册）：先按决策树验证 v4.7b；若 v4.7b 保留后再评估本包；
  若 v4.7b 被回滚 → 重建 v4.13-clean（v4.6 基线 + retention 单机制）单独验证。
- 主指标：己方三区 ≤35%、对方三区触球 ≥20%、retention ≥55%。

## 5. 踢球力量校准（round 57）
- 实测：power≤3 ≈ 1.4–2.6m 位移；power 5 ≈ 3m；power ≥6.5 中位 3.4–7.3m、p90 达 7–10m（561+ 样本，见
  `docs/kb/reviews/kick-power-calibration.md`）。
- 行动项：v4.7b 的 pass 半径上限由 5.5m 收敛到 3.0m（或对 >3m 落点改用 ≥6 power 并接受误差）；
  v4.13 的 r≤3.2 映射可用、r=4.2 略偏低。**待 v4.6 官方比赛数据回来后再决定是否重建候选包**。

## 6. 触球代价审计后的优先级修订（round 58）
- 数据（6 场 193 次我方触球）：`lost`（下一脚被对方接管）占 33%，其中 29% 在 12s 内被推进到我方三区、贡献 13/19 个「12s 内丢球」窗口；
  `gave_restart:throw_in` 只占 4% 威胁、0 进球；出到对方半场的 38 次完全无害；`retained` 仅 2/193。
- → 决策树第 3 闸门（领土）之后，**B 类（开放式丢球）优先于 A 类（自家重启被断）**：
  推荐顺序改为 `v4.11（反抢/降 lost）> v4.7b（A 类专项，仅当该场 A 类≥1 时）> v4.13（retention）`；
  射门质量（出底线的 `dead`）作为下一轮分析项。
- 新增验收指标：`lost_per_touch`（我方触球中被对方下一脚接管占比，基线 33%，目标 <25%）。

## 7. 射门质量审计后的参数修订（round 59）
- 实测 13 次射门：0–3m 2 次（1 进 1 出底线）；**≥3m 的 11 次 0 次命中目标**；≥7m 的 7 次里 4 次直接被对方拿到。
- 行动：射门距离阈值统一按 **3.0–3.5m** 设计——v5.0-final2 Z1 由 6.5→3.5，v4.8 `FRONT_SHOOT_RANGE_M` 5.5→3.5；
  3.5–7m 处理为「推进/传球」，射门只留给门前/box 内；box 内射门要保证按时出脚（终结稳定性）。
- 该修订纳入下一轮候选重建（不单独上线，避免与 v4.11 反抢同时引入）。

## 8. v4.17-clean（受控踢球）：登记（round 60）
- 包 `build/candidates/v417-clean-attack.agent`，862271B，sha256 `4b1bd3cea91c0e4b4476db36aca4ffcd160e6107c85e87473a9149e607c68918`；
  分支 `v416` commit `58be98e`（基线 = shipped v4.6 `6f6a421`）。
- 证据：shot-quality（≥3m 11 次射门 0 命中，中位 7.64m）、out-cost（lost 33%，自身三区出界 29% 威胁）、
  kick-power（power≥6.5 滚 7–10m）；改动 = 5 个踢球参数 + 己方三区解围改朝前场边线（单机制）。
- 验证：`tools/kick_plan_tests.py` 5/5、check_names/static_check 全绿、4 场官方回放 replay 门禁 4/4 PASS。
- **队列位置：v4.11 之后、v4.13 之前**；主指标 `lost_per_touch`<25%、射门距离中位≤4m、≥7m 射门<20%。
- 文档 `docs/kb/reviews/v417-clean-attack.md`；平台预置（非默认）见 §4 表。

## 9. round 61 优先级修订（out-cost 力度分层）
- 修正 our-side 过滤后重算：kick 力度 3.0–6.9 各桶 lost% 34–36% 基本持平；≥7 为 50%、<3 为 60%（n=10）。
  → **力度软化（v4.17）不会自动降低丢球**；根因是「落点没有队友接应」。
- 新顺序：**v4.13（retention：可被自家人接到）> v4.11（反抢）> v4.7b（A 类）> v4.17（合并测试）**。
- 验收：`retained_per_touch` 1%→≥8%，`lost_per_touch` 33%→<25%；v4.17 若上，必须与 v4.13 一起 A/B（同一 treatment 组内允许两机制，但需单版本测试）。

## 10. v4.18（受控踢球 v2 = v4.17 + retention）登记，取代 v4.13/v4.17 独立测试
- 包 `build/candidates/v418-retain-control.agent`，**863098B，sha256 `29b0b2cbbc189fa464dc3444137df1329d33e7db5b6a11d0e5fde15c32e3affe`**；
  分支 `v416` commit `d818890`（基线 6f6a421 = shipped v4.6）。
- 机制：射门≤3.5m + 远程推进改 retention 落点（±90°/15°、2.2-4.2m；落点净空+通道净空−自身距离），
  己方三区解围朝前场边线；两个子机制同属「踢球目标选择」，因比赛稀缺合并为一个候选（离线分别验证）。
- 验证：kick_plan_tests 7/7、check_names/static_check OK、4 场官方回放 replay 4/4 PASS、marker 干净。
- 上线顺序：**v4.18 第一 → v4.11 第二 → v4.7b 第三**；主指标 retained_per_touch≥8%、lost_per_touch<25%、
  射门距离中位≤4m、≥7m 射门<20%；回滚条件不变。

### v4.18 离线证据（2026-11-30 07:2x）
- 分支 `v416`（`d818890`，v4.17 受控踢球 + retention 落点）；包 863,098B / sha `29b0b2cb…`；平台 ver55 STAGE 非默认。
- 落点离线评估（153 次远距离触球）：winnable **24.8% → 41.2%（+16.4pp）**，5/6 场改善；详见 `docs/kb/reviews/v418-evidence.md`。
- 队列：v4.18 第一 → v4.11 第二 → v4.7b 第三；每轮只 ship 一个、2 场 treatment。

## §11 treatment 读取模板
- 每场新官方赛由 watcher 自动产出 A/B 报告（新增「触球 / retained% / lost%」列与「触球后果」小节）、5 段复盘、rating 快照。
- 判定口径预注册不变；触球后果为附加观察（v4.18 主指标目标：retained ≥5%、lost ≤25%）。
- 操作清单与 30 秒检查流程见 `docs/kb/reviews/treatment-readout-template.md`。

## §12 离线基线总表
- 三候选的离线证据、上线判据、回滚条件已统一登记：`docs/kb/reviews/candidate-offline-baselines.md`。
- v4.18 判据新增「strict 落点评估不劣于基线」；v4.11/v4.7b 判据同步 written down，比赛恢复后按表执行。

## §13 离线收敛页
- 比赛恢复后 5 分钟决策用：`docs/kb/reviews/offline-convergence.md`（线上状态/判据/证据/7 步动作）。
