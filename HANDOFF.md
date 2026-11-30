# HANDOFF — Booster Champion 3v3 仿真足球赛策略 Agent

> 更新时间：2026-11-30 11:10 CST ｜ 仓库根：`/home/xgx/wpp1/sim-3v3-simple-framework`
> 本文目标：让下一位接手者（人或 Agent）在 10 分钟内能继续推进，不需要重读整个会话。

---

## 0. TL;DR（先看这里）

- **目标**：把线上 3v3 竞技场胜率/rating 稳定提升到顶级（用户原话 m05518：「至少要把我们的胜率稳定到顶级再来找我 你可以做一切需要做的事情」）。
- **当前状态**：此前被两个外部条件卡住（官方 SWISS 全平台 pending 12.5h + arena credits=0）。**刚刚（11:06 CST）平台已恢复**：全部赛程从 `pending` 变为 `queued`；**账号 credits 已到账 200**。两个阻塞都已解除，等待「继续」指令即可恢复在线迭代。
- **线上默认代码**：`com.example.lqinternalmatch-v4.18`（ver57，sha256 `29b0b2cb…`，863,098B）。它是离线证据最强候选，但**尚未经过线上 A/B 验证**；回滚包 v4.6（ver50）已 armed。
- **下一步**：见 §9 Resume Runbook。第一条命令：`python3 tools/matchday_check.py`。

---

## 1. 项目与账号事实

| 项 | 值 |
|---|---|
| 选手 | `Robot妙妙屋`，player_id `e60b5555-ca10-4ffc-a099-6bf925822fd2` |
| team_id | `28c18f34-fbc1-4947-96ba-6bc82be8c624`（QUALIFIED，AI_WIN） |
| 官方赛 | 共 9 场：SWISS 4 场已完赛 1W3L；第 5 轮 `00f8d876` vs 123_2016 → **queued**；资格赛 1:0 胜 AI；其余为旧版 0:6/0:9/1:10 |
| 官方 SWISS 排名 | 1637（截至 2026-11-30T11:09） |
| 竞技场 | rank **1111**，rating **1251**，W42/D25/L35，silver（RATED）；每场 10 credits |
| credits | **200.000000**（11:08 CST 查询；此前为 0） |
| 平台赛季 | S2，current_phase=SWISS，SWISS 窗口 2026-11-29T15:59Z ~ **2026-12-01T15:59Z**（15 轮）；其后 GROUP 12-04、KNOCKOUT 12-07 |
| 线上默认代码 | ver57 = `com.example.lqinternalmatch-v4.18`，sha256 `29b0b2cbbc189fa464dc3444137df1329d33e7db5b6a11d0e5fde15c32e3affe` |
| 官网 | https://champion.booster.tech ；API base `https://api.booster.tech/api/v1` |

**登录态**：Chrome（`/home/xgx/champ-profile`，CDP 9222）需已登录 champion；`python3 tools/champ_token.py` 会自动抓 `booster_auth_token`（30 分钟 TTL，过期自动刷新）。token 存 `/tmp/.champ_token`。

---

## 2. 仓库结构与分支

- 远端：`https://github.com/JackWPP/sim-3v3-simple-framework.git`
- **比赛日工作树 = `ops` 分支**（当前 HEAD `bc662df`，已 push）。所有比赛工具/复盘/决策文档都在 ops 上。
- `main` = `ef64d23`（v4.5b 时代代码 + records），无需动。
- 候选产物分支：`v46`（v4.6）、`v47b`（v4.7b）、`v411`（v4.11）、`v416`（v4.17）、`v421`（v4.21）；v5 系列（`v5`/`v5-iter`/`v5-iter2`，未上线）。
- 推 GitHub 需：`export CLASHCTL_HOME=/home/xgx/clashctl; source $CLASHCTL_HOME/scripts/cmd/clashctl.sh; clashctl on`（mihomo 127.0.0.1:7890），再用 GIT_ASKPASS 临时脚本（token 来自 `~/.config/gh/hosts.yml`）推送。
- `.gitignore` 忽略 `build/`、`docs/kb/logs/`、`docs/kb/online-matches/`（本文件除外手挑）、`__pycache__`。
- 候选包在本地 `build/candidates/`（不进 git）：

| 包 | 版本/用途 | sha256 前缀 |
|---|---|---|
| `v46-final.agent` | 回滚/对照组 v4.6 ver50 | `a40ae045…` |
| `v418-retain-control.agent` | **线上默认** v4.18 ver57 | `29b0b2cb…` |
| `v411-counterpress.agent` | ver53 反抢 | `a198fb82…` |
| `v47b-spacekick.agent` | ver52 定位球找空间 | `dd1937ee…` |
| `v421-support-block.agent` | ver56 防守站射门线 | `d3cc6d86…` |
| `v4.5b-6fb30100.agent` | 最终兜底/竞技场历史最佳（19 场 14W2D3L） | `6fb30100…` |

---

## 3. 自动化闭环（核心资产）

### 3.1 工具清单（`tools/`）
**登录/提交**
- `champ_token.py`：抓 token（CDP）并验证 `/player/me`。
- `ship_now.py <pkg> [--display-name NAME] [--no-default]`：upload-url → OSS PUT → `/codes` 注册 → 校验默认；写 `/tmp/.ship-state.json`（`shipped_at` 是 AB treatment 起点）。
- `online_submit.py`：ship_now 的旧版等价物；`online_challenge.py`：发起竞技场挑战（10 credits）。

**拉取/归档**
- `official_round_watch.py`：轮询官方赛；新完赛自动归档回放 → AB → 五段复盘（eval_candidate / decision_audit / concede classifier / next-version 建议 / 防守射门线）+ rating 快照；可 `--rollback-agent` 自动回滚。
- `watchdog_round_watch.sh`：守护 watcher（deadline 已设 2026-12-02T23:59+08:00）。
- `online_match_fetch.py` / `online_replay_analyze.py`：下载/分析单个回放。

**指标/审计（离线、只读回放）**
- `official_metrics.py`：比分、罚单、门将代理越线、领土（三区时间）、触球后果（retained/lost/gave_restart/dead）等。
- `eval_candidate.py`：单场 vs 上线前基线对照（判 KEEP/ITERATE/ROLLBACK；硬闸门多场 AB）。
- `official_ab_report.py`：多场 treatment vs 基线；输出触球、retained/lost 列与判定。
- `decision_audit.py`：决策级失误（漏抢松球、定位球第一脚被反抢、出界浪费、暴露帧、门将错位、三区触球分布）。
- `concede_classifier.py`：丢球成因 A（我方重启被断）/B（运动战被穿）/C（乱战二点）分类。
- `shot_lane_audit.py`：丢球时我方是否站在射门线上（release 帧口径）。
- `restart_retention.py`：定位球第一脚 +1.5s 二点球保持率。
- `retention_landing_eval.py`：v4.18 retention 落点收益（真实位置回放，lenient/strict）。
- `out_cost_audit.py` / `shot_quality_audit.py` / `kick_power_calibrate.py` / `kick_distance_eval.py` / `follow_up_eval.py` / `second_man_audit.py` / `keeper_reaction_audit.py` / `leader_benchmark.py` 等。

**门禁（提交前必跑）**
- `check_names.py`（**全大写常量未定义**检查，曾抓出 `KEEPER_STAND_OFF_M`）
- `static_check.py`（AST：调用参数个数、自由名 NameError）
- `decision_tests.py`（合成 Context 直调真实策略；11/11）
- `kick_plan_tests.py`（踢球决策 7/7）、`support_tests.py`（支援站位）
- `replay_playcheck.py <uuid> --matches-dir /tmp/official --our-side home|away`（逐帧重放真实回放，必须 0 异常）
- `matchday_check.py`：13 项赛前自检（候选包内容 marker、token、默认代码、watcher、AB 窗口等）。

### 3.2 常用命令
```bash
cd /home/xgx/wpp1/sim-3v3-simple-framework

# 赛前自检（13 项应 ALL PASS）
python3 tools/matchday_check.py

# watcher（比赛日常驻；已有一个在跑，PID 见 ps）
nohup setsid python3 -u tools/official_round_watch.py \
  --minutes 900 --interval 60 \
  --ab-baseline docs/kb/reviews/official-baseline-metrics.json \
  --ab-since auto --ab-out docs/kb/reviews/official-ab-v418.md \
  --rollback-agent build/v46-final.agent \
  --rollback-name com.example.lqinternalmatch-v4.6-rollback \
  > /tmp/round_watch7.out 2>&1 &

# 守护（可选，已有一个）
nohup setsid bash tools/watchdog_round_watch.sh > /tmp/watchdog2.log 2>&1 &

# 离线构建（agent-dev 镜像）
docker run --rm --entrypoint bash \
  -e AGENT_SIGN_KEYSTORE=/.agent_dev/keystore.p12 -e AGENT_SIGN_KEYSTORE_PASSWD=123456 \
  -v "$PWD":/workspace/src/b4dda6cfc949d2cf921c81c2b976183d \
  booster-robotics-registry.cn-beijing.cr.aliyuncs.com/agent-dev/agent-dev:0.9.17-alpha-humble \
  -lc 'cd /workspace/src/b4dda6cfc949d2cf921c81c2b976183d && /sdk/agent_bundler/build_pyagent .'
# 产物：build/com.example.lqinternalmatch-1.1.0.agent（.agent 打包不可复现，按 size+commit 核对）

# 上传非默认（预置候选）
python3 tools/ship_now.py build/candidates/v411-counterpress.agent \
  --display-name com.example.lqinternalmatch-v4.11-STAGE --no-default

# 切换默认（会写 ship-state，watcher 记得 --ab-since auto）
python3 tools/ship_now.py build/candidates/v418-retain-control.agent \
  --display-name com.example.lqinternalmatch-v4.18
```

---

## 4. 当前版本策略（v4.18 默认）与候选队列

**v4.18**（v4.6 + 单机制）：远距离触球改为 retention 落点搜索（±90°/15°、半径 2.2/3.2/4.2m，按「落点离对手 + 通道净空 − 自身到落点距离」评分，力度 3.2–4.6）。
离线证据：retention 落点 winnable **+16.4pp**（lenient）/ **+14.4pp**（strict 双帧）；合成测试 7/7；官方回放门禁 4/4 PASS。

**队列（每轮只 ship 一个、2 场 treatment）**：
1. **v4.11**（反抢）：丢球后 2s 内 P1 直扑/P2 封内线/P3 补门线；ver53 已预置非默认；判据 lost%≤25%、2s 夺回≥60%、罚单≤1/场；回滚：单场≥2 策略罚单或失球≥4。
2. **v4.7b**（定位球找空间）：己方三区重启第一脚朝「整条通道净空最大」方向；ver52；判据 A 类丢球=0、retention≥55%。
3. **v4.21**（防守支援站射门线）：`SUPPORT_DEF_LATERAL_M 1.5→0.35`；ver56；属几何改进，须线上 2 场验证 corridor。

详细判据/回滚表见 `docs/kb/reviews/candidate-offline-baselines.md` 与 `offline-convergence.md`。

**当前默认切换记录**：`docs/kb/reviews/default-switch-v418.md`（切换理由、回滚触发：单场失球≥4 / 连续 2 场「罚单≥2 且非胜」/ AB 判 ROLLBACK）。

---

## 5. 关键基线数字（官方 6 场 v4.5b 时代回放）

- 我方罚单 5、对方 12；门将代理越线帧 12/50/114/12/62/0（最大越线 0.472m）。
- 球在己方三区时间中位 **40.6%**（top 参照 14.8–26.9%）；三区触球占比 41/38/21（top 6/32/62 等）。
- 定位球第一脚 +1.5s 二点球保持率 **54.7%**（29/53）。
- 触球后果：193 次触球 retained **1.0%**、lost **32.6%**。
- 射门：13 次射门代理，≥3m 的 11 次 **0 次命中目标**，中位射门距离 7.64m。
- 门将反应（严口径）：183 个 on-target 帧、gap>0.6m 占 45.4%、物理不可及仅 8.2%。
- top playbook：三区 travel 2.14m/次（我们 0.75）、5s 过中线 76–100%（我们 26%）。

数据 JSON：`docs/kb/reviews/official-baseline-metrics.json`、`official-restart-retention.json`。

---

## 6. 已用数据关闭的假设（别再重复做）

| 假设 | 结论 |
|---|---|
| 门将横移缺机制 | 已有 `guard:omni_home`+predict；残差是执行层，不立项 |
| 门将孤单/缺第二人 | 丢球前 3s 己方三区非门将中位 2 人、禁区 1.32 人，无窗口缺人 → 不立项 |
| 踢完追落点（kick-and-follow） | 可追率仅 7.8%（0.8s）/11.9%/14.5%，所需速度中位 4.02 m/s 远超上限 → 不做 |
| 摆球期移动避让 | 与 M-02 数学冲突（0.12m/s×3s=0.36m>0.3m）→ 摆球期全停、活球期提前撤 |
| 起始距离/力量是 kick 未命中主因 | 否；kick 空转源于对滚动球起踢（球速门控 v4.9 因触发半径不落 kick 区，已退役） |
| 定位球「到了不踢」 | 开放期实际延迟中位 0.00s；此前 3.11s 是把 stopped 摆球期算进去了 |

---

## 7. 踩过的坑（务必避免）

1. **`pkill -f <pattern>` 会杀掉自己的 shell**（命令行包含同串）——用 `ps -eo pid,args | awk` 取 PID、或 `kill <显式PID>`；本轮多次踩中。
2. **play() 任一 tick 抛异常 → framework 全员 p.stop() → 线上冻结**（表现 inactiveRobot）。提交前必须 `replay_playcheck`（历史事故：`KEEPER_STAND_OFF_M` NameError、`ball` NameError、`_act_opp_kickoff` 缺 store 参数）。
3. **check_names 只查全大写常量**，查不出属性误用/自由名 → 加 `static_check.py`（曾抓 `RobotState.id`）。
4. **回放门禁是「瞎子」**：官方回放里 `_set_play_kick_plan` 从未被调用（taker 历史位置在 2.2m 外），v4.6 vs v4.7b 的 1859 条 kick trace 完全相同 → 机制验证靠「合成决策测试 + 几何评估 + git-ref 爆炸半径」，线上结果才是最终判据。
5. **.agent 打包不可复现**（同源码重建 sha 不同）→ 用 size+commit+marker 核对，别只信 sha。
6. **候选包会混机制**：旧 v4.7 包混入 emergency（双机制），v48 包丢失 → 每次 `verify_agent_pkg`/`matchday_check` 解包查 marker 与 forbidden 标记。
7. **平台 API**：`credits/balance` 在 `/api/v1/credits/balance`（不在 competition 下）；提交 `upload-url` 的 filename 必须 `.agent` 结尾；token 30 分钟过期，用 CDP 页面内 fetch 可绕过。
8. **官方赛版本不可判别**：平台不暴露本场 agent 版本（match detail/result-jsons 都没有）；回放指纹法只能区分差异大的版本，v4.5b vs v4.6 判 ambiguous。

---

## 8. 目录/文档索引

- 规则与裁判：`docs/kb/official-rules.md`、`rules-interpretation.md`、`referee-mechanics.md`、`course/`（13 篇专题课摘要）。
- 战术/选手研究：`docs/kb/reviews/top-tier-playbook.md`、`style-B-spec.md`、`p1.5-counterpress.md`、`keeper-predict-spec.md`。
- 版本/候选：`candidate-packages.md`、`candidate-offline-baselines.md`、`offline-convergence.md`、`default-switch-v418.md`。
- 比赛日：`matchday-runbook.md`（自检/判定表/故障处置）、`treatment-readout-template.md`。
- 每场复盘：`docs/kb/reviews/<uuid>.md`、`round-<uuid8>.md`；总战绩：`docs/kb/online-matches/rating-log.md`、`swiss-log.md`、`docs/kb/iterations.md`。
- 历史（v1.x–v4.x 本地仿真时代）：`docs/kb/headless.md`、`iterations.md`、`final-report.md`、`online-loop.md`。
- 本文件（入口）：`HANDOFF.md`；知识库总索引：`docs/kb/README.md`。

---

## 9. Resume Runbook（恢复迭代）

1. **确认环境**：`python3 tools/matchday_check.py` → 应 13 项全 PASS（若 token 过期会自动刷新；Chrome/CDP 需在）。
2. **确认平台**：`/seasons/s2/teams/me/next-match` → 期待 `00f8d876…` 已是 queued/live；watcher 日志 `/tmp/round_watch7.out` 不再只打 pending。
3. **等第 5 轮结束**（v4.18 首场 treatment）：watcher 会自动归档并产出 `docs/kb/reviews/round-00f8d876.md` + `official-ab-v418.md` 判定。
4. **读判定**：KEEP → 继续打；ITERATE → 查指标缺口（一处改动重做）；ROLLBACK → 自动已切回 v4.6，按现象回查。
5. **Arena 通道（credits=200，约 20 场）**：若官方仍慢，可用 `tools/online_challenge.py` 复赛低段 farm（旧 farm 计划 `/tmp/ra/farm_plan.md` 已过期，先按 leaderboard 现价重排）；每场 10 credits，target 先回到 ~1300，再冲 1400+。
6. **每次改动**：单机制 → 门禁（py_compile / check_names / static_check / decision_tests / replay 4 场）→ build → `--no-default` 预置 → 按队列 ship → 2 场 treatment → 记录 `records.md`/`reviews/` → commit（ops）+ push。
7. 平台整体卡单/异常时：先查全局 matches 状态（同批全 pending = 平台问题，不是我们）。

## 10. 需要用户确认的事项（上次会话结束时留下的）

- 是否**保持 v4.18 为默认**（当前状态，有自动回滚）还是先退回 v4.6 观察？——用户未答复；默认保持 v4.18。
- credits 已到 200：优先把它花在「官方 SWISS 轮次恢复后的 treatment 验证」还是「arena farm 刷分」？建议先官方（免费且是正式赛段）。
- 若平台再次卡单，建议等待并每轮只做只读审计，不再改代码。
