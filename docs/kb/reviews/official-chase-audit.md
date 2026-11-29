# 官方赛 loose-ball 争抢审计（v4.10 立项依据）

数据：6 场官方归档（`/tmp/official`，10Hz 帧 + 事件时间线重建 game state）。
脚本：`tools/official_chase_audit.py`（基础版）；下面数字来自其扩展分析。

## 1) 开放比赛（playing & !stopped & setPlay==noSetPlay）的 loose ball

定义：球速 <0.6 m/s 且最近球员距球 >0.5 m。

| 指标 | 数值 |
|---|---|
| loose-ball episode 总数（6 场） | 353 |
| 我方（最近机器人）比对方更近的 episode | **54.1%** |
| 我方率先触球（episode 内 5s） | **~19–27%**（逐场 15–28%） |

→ 近一半的球我们「更近」，却大多数由对方先碰到。

## 2) 为什么抢不到：有效追球速度只有指令的一半

对 132 个 episode 逐帧对比「指令速度」与「实际位移」：

| 指标 | 数值 |
|---|---|
| 最近机器人平均指令速度 | 1.59 m/s |
| 0.5 s 实际位移 | **0.39 m**（≈0.78 m/s 有效） |
| 0.5 s 内与球距离缩短 | **0.16 m**（球本身 <0.6 m/s） |
| 与最近对手的中位距离 | 0.97 m（不是被对手卡住） |

`src/player.py::walk_to()` 在 `distance > OMNI_DIST(1.0)` 时走「远距分支」：先原地转身
`|angle_err|>TURN_THRESHOLD(0.5)`（MAX_ANGULAR=2.0 rad/s，最多 ~1.5s 零位移），再前进。
loose ball 典型距离 1.4 m，正好落在「要先转身」的区间。

## 3) 结论与候选

- 抢球瓶颈在**转向开销**，不是决策不出手（80% 的 episode 有 active move 指令）也不是被撞住。
- 候选 v4.10：`attack()` 在 `OMNI_DIST < d <= CHASE_OMNI_DIST_M(2.6)` 且球速 <1.2 m/s 时，
  用 `omni_move_toward(behind, speed=CHASE_OMNI_SPEED_MPS=1.7)` 全向平移追球（不转身）。
- 与 v4.9（快球不起 kick）互补：v4.9 处理「快球空转」，v4.10 处理「慢球追不上」。

## 4) 复现

```bash
python3 tools/official_chase_audit.py --dir /tmp/official --json /tmp/chase.json
```


## 5) 更正（同日复核，重要）

上面 §1 的「我方率先触球 ~19–27%」是**分母错误**：它把「5s 内无人触球」的 episode（滚出界/死球，
共 242/353）也算进了分母。只看「有人触球」的 episode（111 个）：

| 指标 | 数值 |
|---|---|
| 我方先触球 | **72** |
| 对方先触球 | **39** |
| 我方占先触比例 | **65%** |

逐场：1cdb70c3 0.92、3c91cebb 0.76、79ed9bb6 0.55、890adfc4 0.88、9f2616b3 1.00、c19234dd 0.23。
→ **只要是我们更近，我们基本能先触到**；race 失败集中在 1:10 那场（对手更强）。
因此 v4.10（抢球全向平移）**降为可选备份**，不优先上线；v4.9（kick 空转）、v4.7（重启保留率）、
v4.8（前场力度/落点）优先。
附：我方机器人实际速度分布（官方 6 场，113,373 帧）：p90 1.00 m/s、p99 1.19 m/s（指令中位 1.59），
即真实可达速度约 1.2 m/s，低于控制器上限（MAX_LINEAR=1.8）；但这属于平台运动学层面，
不宜再靠指令提速，故不采纳「加大 MAX_LINEAR」。


## 6) v4.10 已作为「非默认」预上传（不参与比赛）

`python3 tools/ship_now.py build/candidates/v410-omnichase.agent --display-name com.example.lqinternalmatch-v4.10 --no-default`
-> platform code **version 51**、sha d3e54881…、is_default=false。等 11:00 第 5 轮出结果后，用同一命令
（去掉 `--no-default`）即可一键切换默认代码（工具已验证：upload-url -> OSS PUT -> register -> verify default sha -> 写 /tmp/.ship-state.json）。
