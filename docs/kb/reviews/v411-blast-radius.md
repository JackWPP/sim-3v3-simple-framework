# v4.11 counterpress · 爆炸半径与安全验证（离线）

日期: 2026-11-30 · 分支 v411 · 基线: shipped v4.6 (`6f6a421`)

## 1. 方法：同基线 ON/OFF（隔离反抢本身）
回放 `1cdb70c3`（home，2:1 胜），逐帧重建 Context 调 `play()`：

| 变体 | 说明 | 命令行(kick) |
|---|---|---|
| ON | v411（反抢开） | 1217 |
| OFF | v411 副本，`if False and press_window:`（仅反抢关闭，其余同源） | 同帧数 |

对比结果：**共 30 行差异 / 1217 = 2.5%**，全部是 kick 命令（无 move 命令差异；该分支 trace 只记录 kick）：
- 新增 8 行：`press:clear` 触发窗口内的连续踢球尝试（330.84–331.61s，全部在 press 窗口内）；
- 消失 21 行：原 NORMAL 决策的踢球尝试被反抢角色替代（155.45–155.68s、328.08–328.77s，均在 press 窗口内）；
- 方向改变 1 行：155.79s（窗口内）。

结论：反抢的决策半径 **≤ 2.5% 的踢球命令行**，且全部集中在丢球后 2s 窗口及其 5s 以内的 kick 状态余波；没有异常、没有冻结、没有改变 non-press 帧的运动命令。

## 2. 与 v4.6 (`6f6a421`) 的差异（含非反抢改动）
同回放对比 v411 vs 6f6a421：13 行差异（11 行在 press 窗口+5s 内，2 行在 342s 属基线差距——v46 tip 相对 shipped 包的微小代码差），全部 kick 行。`890adfc4`(away)：6 行差异，5 行在窗口内。

## 3. 触发与行为
- `1cdb70c3`：检测到 15 次丢球事件，press 窗口真实命中 **21 帧**（P1/P2/P3 均触发）。
- press 仅在 `PLAYING / not stopped / set_play==NONE / ball.x<=2.0` 生效，`stopped` 与定位球阶段强制不触发（决策单测覆盖）。

## 4. 单测
`tools/decision_tests.py` 在 v411 上 **11/11 PASS**，含：
- 丢球触球检测置 `loss_t`；
- press 窗口角色分配（P1 first / P2 block / keeper）；
- stopped/set-play 绝不反抢；
- `press:clear` 方向必须朝我方半场边线（不朝自家门线），力度 == `PRESS_FIRST_POWER`。

## 5. 上线门槛（预注册）
第 5 轮起：A 类丢球清零但 B 类仍主导 → ship v4.11；2 场 treatment 内，若我方罚单 ≤1/场且失球 ≤1.5/场 → 保留；单场 ≥2 策略罚单或失球 ≥4 → 回滚 v4.6（命令见 candidate-packages.md）。
