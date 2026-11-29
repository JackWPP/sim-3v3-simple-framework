# 官方赛「用哪个代码版本」的取证与归因协议（round 55）

## 1. 问题
第 5 轮（`00f8d876` vs 123_2016）在 `created_at=2026-11-29T14:42:17Z` 由平台整批生成，
而 v4.6 是 18:30:53Z 才设为默认。若平台「建赛时绑定代码」，这一轮跑的是 v4.5b；
若「开赛时取当前默认」，跑的是 v4.6。两种解释的复盘归因完全不同。

## 2. 公开数据里能查到什么（已逐项核对）
- `GET /matches/{uuid}`（我方视角）：只有 home/away 队名、player_id、比分、状态、stage、
  replay manifest、result；**没有任何 code/submission/agent/sha 字段**。
- `replay final.json / manifest`：`match.build.gitCommit` 是**仿真器 build**（577124e4…），
  不是我们的 agent；`match.teams.<side>` 只有 stats/fouls/score，无代码标识。
- `GET /matches/{uuid}/result-jsons`（仅 OFFICIAL 有）：顶层 `execution_id / match_id /
  reported_payload / status`；reported_payload 里同样只有比分与事件，**无代码标识**。
- 结论：平台不在公开数据中暴露「本场使用的我方 agent 版本」。

## 3. 归因协议（每场赛后执行）
用回放反推代码版本 —— replay 里保存了历史 `commandIntents`（move/kick 的 t/方向/力度），
而 `tools/replay_playcheck.py --git-ref <commit>` 能用**指定代码版本**在**历史帧位置**上
重放决策、导出 kick/move trace。于是：
1. 从回放提取我方实际 kick session（kick_audit 已有：t0、方向、力度）；
2. 对候选 ref 各跑一次 `replay_playcheck --git-ref`（v4.5b 基线 `ef64d23`、v4.6 `6f6a421`），
   得到各自「在这些历史位置上会发出哪些 kick」；
3. 对比两侧 kick 序列（时间 ±0.5s、方向 ±0.2rad、力度 ±1）的命中率，最高者即本场实际版本；
4. 若两版 trace 完全一致（差异机制未被触发），标记「版本不可判别」，用下一场继续；
5. 归因结果写入 `docs/kb/reviews/round-<uuid8>.md` 的标题行：`code=v4.5b|v4.6|ambiguous`。

## 4. 本轮决策
- 保持默认 **v4.6（ver50）** 不动：它是唯一同时含 `guard:line_recover` 与定位球落点避人、
  且离线门禁全绿的「已发布」版本；不冒险换成未线上验证的候选。
- 第 5 轮开赛前**不切换**：若平台在建赛时绑定代码，切了也无效；若开赛时取默认，
  v4.6 仍是我们当前最好的已知版本。
- 第 5 轮结果按「版本不可判别」为前提预登记：复盘时先跑第 3 节归因协议，再套决策树；
  只有确认是 v4.6 的干净数据点，才用它决定 v4.7b/v4.11 的取舍。

## 5. 后续
- 若归因协议可用，把它固化为 `tools/match_version_fingerprint.py` 并由 watcher 赛后自动跑；
- 每次切换默认代码后，记录 `shipped_at`（已有 `/tmp/.ship-state.json`），与后续场次的
  `created_at/scheduled_at` 对照，积累「绑定时刻」的经验证据。

## 6. 归因工具实现与实测（round 56）

新增 `tools/match_version_fingerprint.py <uuid> --refs "name=gitref,..."`：
- 从回放 `commandIntents.robots[].kick` 提取我方 kick session 起始（robot1-3、session_id 变化）；
- 用 `replay_playcheck --git-ref` 在**历史位姿**上重放候选版本，把逐帧 kick 调用折叠成 kick episode；
- 以「时间 ±0.4s、方向 ±0.20rad、力度 ±1.0」为严格匹配，输出严格/宽松命中率与中位角度误差。

实测（1cdb70c3，我方 home；该场实际是 v4.5b 时代）：
- 实际 84 个 kick session；v4.6 预测 87 episode、v4.13 预测 87 episode（**结构对齐良好**）；
- v4.6 严格命中 44.0%、宽松 51.2%、中位角误差 0.071 rad；
- v4.13 严格命中 39.3%、宽松 45.2%、中位角误差 0.079 rad；
- v4.5b 与 v4.6 两版预测在多数回放帧上一致（差异机制只影响门将回线与定位球第一脚，历史回放中极少触发）→ 判定 **ambiguous**。

结论：
1. 工具能对齐 kick 时序结构（预测 episode 数 ≈ 实际 session 数），但对**行为差异细微**的版本（v4.5b vs v4.6）无法自信归因；差 ≥6pp 才判 best。
2. 因此第 5 轮若开赛，结果默认标记 `code=ambiguous`，**不计入 v4.6 的 A/B treatment**；只用于「赢/输、失球类型」等策略层面判断（决策树第 1–2 闸门仍适用，第 3 闸门起需注明版本不可归因）。
3. 对行为差异大的候选（v4.11 反抢、v4.13 retention 在触发场景）本工具可给出可判别的分数，上线后用它验证「平台确实运行了新包」。
