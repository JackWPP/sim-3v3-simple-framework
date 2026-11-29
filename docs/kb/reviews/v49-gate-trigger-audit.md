# v4.9 kick 球速门控：离线触发率实测（round 35）

目的：v4.9（对「球速 > 1.2 m/s 且距球 > 0.8m」的滚动球不进入 kick、改为预判点走位拦截）
在真实回放里到底触发多少次、影响多大。此前只能靠 kick session 事后统计，本轮直接在被测代码里
加临时计数跑回放门禁（不改仓库代码，patch 只在 /tmp/wt49chk 里）。

## 方法

```bash
git worktree add -f /tmp/wt49chk v49
# 在 /tmp/wt49chk/src/player.py 的 gate 分支前临时写 /tmp/gate_hits.txt（已丢弃，不入库）
python3 tools/replay_playcheck.py 1cdb70c3-b8f1-4377-a013-54d7abab1976 \
  --matches-dir /tmp/offarch2 --our-side home --src /tmp/wt49chk/src \
  --limit-frames 2500 --json /tmp/P49chk.json
```

## 结果（1cdb70c3 前 2500 帧 ≈ 250s）

- gate 每帧评估一次（未在 kick 中时）：**243 次评估**；
- 满足触发条件（球速 > 1.2 且 d > 0.8）：**55 次 = 22.6%**（其中球速 > 2.0 的 35 次）；
- 触发示例：t=46.85 球速 5.53 m/s 距 4.27m；t=72.01 球速 2.01 距 2.23。

## 为什么 kick trace 看不出差异（工具盲区）

对比 v46/v48/v49 三版 kick trace（同回放、2500 帧）：v48 有 206/536 条 kick 指令的力度/方向不同（参数改动可见），
**v49 的 kick 指令 0 差异**——因为 v4.9 的改动发生在「还没进入 kick」的阶段：它把一次
`walk_to 追球` 换成 `walk_to 预判拦截点`，两者都**不产生 kick 指令**。→ playcheck 的
`--trace-out` 目前只记录 kick、不记录 move 指令，无法用来验证运动类改动。后续应给 trace
增加「move 命令」行（backend.set_velocity 调用），否则运动类候选只能等线上验证。

## 判读

- 触发率 22.6% 比 kick 会话统计的 42% 低（后者把「已经 kicked 之后继续跟随」也算进去了）；
- 触发时刻球速中高（2–5.5 m/s），属于「追不上」的典型场景；
- 该门控不会阻止必要的慢球踢球；但仍需线上数据证明「拦截 > 硬踢」——按候选队列协议，
  在官方赛 kick 命中率 < 40% 时才上线 v4.9。

## 追加结论（round 36，move 级 trace 交叉验证后）

给 `replay_playcheck.py` 的 `--trace-out` 增加 move 行（backend.set_velocity 去重后逐次记录）后重跑：

- v46 vs v49（1cdb70c3，前 1200 帧）：move 行 1271 对 1271，**只有 23 帧不同，且差异全在 `vyaw`（转向）**，
  平移速度 `(vx,vy)` 完全相同。
- 检查 55 次 gate 触发时刻的 `d_ball`：**全部落在 2.2–4.0 m，没有一次在 kick 进入半径（≤2.0m）以内**。
- 即：v4.9 的「快球不进 kick」在实际回放里**从未阻止过一次 kick 进入**，仅在远距离追球时改变了朝向，
  平移轨迹几乎不变。

→ **v4.9 判定为事实上的 no-op（不产生预期的踢球抑制）**：按候选队列协议**退役 v4.9，不再作为上线候选**。
真正的「kick 空转」问题需要新思路（例如：进入 kick 后若球在远离且距离增长→主动 release 追逐；
或对滚动球按相对速度决定 ENTER 半径），不再靠「入口球速门控」这一招。

## 工具改进

`replay_playcheck.py --trace-out` 现在同时输出两类行：
- `{"kind":"kick", "t","pid","dir","power","ball","snap","ball_xy"}`（原有）
- `{"kind":"move", "t","pid","v":[vx,vy,vyaw]}`（新增，仅在命令变化时记录，去重）

这样运动类候选（v4.9/v4.10 等）也能离线做行为 diff，不再只依赖线上验证。
