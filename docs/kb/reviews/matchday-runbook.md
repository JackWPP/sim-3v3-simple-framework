# 比赛日 runbook（官方 SWISS 第 5 轮起）

目标：官方赛结束后 15 分钟内完成「归档 → 判定 → 该上哪版 → 上线/回滚 → 观察下一轮」，
全程不依赖人工判断；本文件是唯一操作口径。

## 0. 赛前 10 分钟
```bash
cd /home/xgx/wpp1/sim-3v3-simple-framework
git switch ops
python3 tools/matchday_check.py        # 全绿才继续；FAIL 项按提示修
```
必须全 PASS：token 有效、默认代码 v4.6(ver50, sha a40ae045…)、三个候选包 sha 正确、
watcher 在跑（PID 变化后需重启）、基线/决策文档齐全。

> 赛后管线已用历史场 `9f2616b3` 做过端到端 dry-run：产物 `docs/kb/reviews/round-9f2616b3.md`
> 含 4 段（eval_candidate / decision_audit / concede classifier / next-version recommendation），
> 推荐与 SHIP CMD 指向 v4.7b（非污染包 v4.7）。

## 1. 比赛窗口内（watcher 自动）
watcher 命令（已在跑则跳过）：
```bash
nohup setsid python3 -u tools/official_round_watch.py \
  --minutes 400 --interval 60 \
  --ab-baseline docs/kb/reviews/official-baseline-metrics.json \
  --ab-since 2026-11-29T18:30:53Z \
  --ab-out docs/kb/reviews/official-ab-v46.md \
  --rollback-agent build/candidates/v4.5b-6fb30100.agent \
  --rollback-name com.example.lqinternalmatch-v4.5b-rollback \
  > /tmp/round_watch6.out 2>&1 &
```
轮次落地后自动产出：
- `docs/kb/reviews/round-<uuid8>.md`（eval 指标 + 决策审计 + 丢球分类 + 下一版建议）
- `docs/kb/reviews/official-ab-v46.md`（AB 判定 KEEP/ITERATE/ROLLBACK）
- `/tmp/concede-<uuid8>.json`、`/tmp/decision_audit-<uuid8>.json`

## 1.5 已预上传（比赛日 0 等待）
两个候选已用 `ship_now.py --no-default` 预上传并校验（平台 code 列表可查）：
- version 52 = `com.example.lqinternalmatch-v4.7b-STAGE`，sha `dd1937ee…`，863032B
- version 53 = `com.example.lqinternalmatch-v4.11-STAGE`，sha `a198fb82…`，863779B
线上默认仍是 v4.6(ver50)。比赛日仍用 runbook §2 的 `ship_now.py` 一条命令上传并设为默认（约 10s，已验证两次）。

## 2. 赛后 15 分钟：按 §1 建议执行（每轮只上一个候选）
| 判定 | 结论 | 命令 |
|---|---|---|
| A 类丢球 ≥1（我方重启被断） | 上 v4.7b | `python3 tools/ship_now.py build/candidates/v47b-spacekick.agent --display-name com.example.lqinternalmatch-v4.7b` |
| A=0 且 B ≥1（运动战被穿） | 上 v4.11 | `python3 tools/ship_now.py build/candidates/v411-counterpress.agent --display-name com.example.lqinternalmatch-v4.11` |
| A=B=0 且 AB 判定 KEEP | 保持 v4.6 | 不操作 |
| AB 判定 ROLLBACK | 回滚 v4.5b | watcher 已自动执行；人工兜底：`python3 tools/ship_now.py build/candidates/v4.5b-6fb30100.agent --display-name com.example.lqinternalmatch-v4.5b-rollback` |

上线后立即验证：
```bash
python3 tools/matchday_check.py        # 看「线上默认代码」是否已变为新版本
```
并把 watcher 的 treatment 起点切到新上线时刻（重启用 `--ab-since auto`）：
```bash
pkill -f "official_round_watch.py --minutes" || true
sleep 1
nohup setsid python3 -u tools/official_round_watch.py --minutes 300 --interval 60 \
  --ab-baseline docs/kb/reviews/official-baseline-metrics.json --ab-since auto \
  --ab-out docs/kb/reviews/official-ab-next.md \
  --rollback-agent build/candidates/v4.5b-6fb30100.agent \
  --rollback-name com.example.lqinternalmatch-v4.5b-rollback \
  > /tmp/round_watch_next.out 2>&1 &
```

## 3. 观察与下一轮
- 新版本上线后 2 场为 treatment 窗口：若我方罚单 ≤1/场且失球 ≤1.5/场 → 保留；单场 ≥2 策略罚单或失球 ≥4 → 回滚。
- 每场结束 24h 内更新 `docs/kb/online-matches/swiss-log.md` 与 `docs/kb/reviews/trend.md`。
- rating/rank 每轮记录一次：赛后复盘自动追加 `docs/kb/online-matches/rating-log.md`
  （arena rank/rating、官方 stage/rank、官方 W/D/L、credits、默认代码版本；工具 `tools/rating_log.py`）。

## 3.5 守护（已启动）
`tools/watchdog_round_watch.sh` 每分钟检查 watcher 是否存活，缺失则自动按 §1 参数重启；
当前守护到 **SWISS 结束 `2026-12-01T23:59+08:00`**（`WATCHDOG_DEADLINE` 可覆盖；watcher 每 400 分钟退出后由守护自动重启，seen 状态不重复处理），日志 `/tmp/watchdog.log`。
启动：`nohup setsid tools/watchdog_round_watch.sh >/tmp/watchdog.log 2>&1 &`

## 4. 故障处置
- token 过期（AB 报告出现 401/40009）：`python3 tools/champ_token.py` 刷新。
- watcher 死：按 §1 重启；已归档场次不会重复处理（`/tmp/.official-seen.json`）。
- 平台卡单（全部 pending）：不重复发起任何提交，只等；用 `/tmp/round_watch*.out` 观察。
- **不要**同时 ship 两个版本；每轮最多 1 个候选。

## 6. 自动对手侦察（round 54 起，watcher 内置）

watcher 每轮会调用 `tools/auto_scout_next.py`（每小时节流一次）：
- 读 `/seasons/s2/teams/me/next-match`；
- 若对手（或其 match uuid）与上次不同，自动下载对手近 4 场官方回放并生成
  `docs/kb/reviews/scout-<对手名>.md`（比分/触球/罚单/重启类型/goal timeline/建议）；
- 状态在 `/tmp/.scout-state.json`；已侦察过的同一场不会重复下载；
- 手动试跑：`python3 tools/auto_scout_next.py --check` 只打印决策不下载。

## 7. 赛后代码版本归因（round 55）

公开 API 不含本场 agent 版本标识，复盘前先跑归因协议（见 `code-binding-note.md` §3）：
`replay_playcheck --git-ref ef64d23`（v4.5b 基线）与 `--git-ref 6f6a421`（v4.6）各跑一次，
把预测 kick trace 与实际回放 commandIntents 比对；最高命中率即本场版本。
结果标记在 `round-<uuid8>.md` 标题：`code=v4.5b|v4.6|ambiguous`。
`ambiguous` 时不得把该场计入 v4.6 的 A/B treatment（round 56 实测：v4.5b/v4.6 在回放里
行为差异过小，通常只能判 ambiguous，见 code-binding-note.md §6）。

## 1.6 预置代码版本（截至 round 60）
| version | display_name | sha256 | 状态 |
|---|---|---|---|
| 50 | com.example.lqinternalmatch-v4.6 | a40ae0456f18… | **线上默认** |
| 52 | …-v4.7b-STAGE | dd1937eec688… | 非默认，候选（A 类定位球） |
| 53 | …-v4.11-STAGE | a198fb82db4c… | 非默认，候选（B 类反抢） |
| 54 | …-v4.17-STAGE | 4b1bd3cea91c… | 非默认，候选（受控踢球，已被 v4.18 取代单独测试） |
| 55 | …-v4.18-STAGE | 29b0b2cbbc18… | 非默认，**首选候选**（受控踢球 v2：射门≤3.5m + retention 落点） |

切换命令（只切一个，等 2 场 treatment）：
```bash
python3 tools/ship_now.py build/candidates/<pkg>.agent --display-name com.example.lqinternalmatch-<ver>
```

## §8 决策优先级与演练记录
- 优先级：**AB=ROLLBACK**（自动回滚 v4.5b）> **AB=ITERATE**（只改一处：A 类→v4.7b，B 类→v4.11）> **AB=KEEP**（保持当前默认，不上传）> 无 treatment（WAIT）。
- `decide_next_version.py --ab-md <report>` 会打印 `AB VERDICT` 并在 ROLLBACK 时覆盖分类器建议；KEEP 时输出「无需上传」。
- 完整演练记录与链路验证见 `docs/kb/reviews/matchday-rehearsal.md`（fake treatment，不写平台）。
- 任一「待官方赛恢复」期间建议每小时跑一次 `matchday_check --quick` + `tail /tmp/round_watch*.out`，确认 watcher/守护/token 三条生命线。
