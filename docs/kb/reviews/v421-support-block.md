# v4.21-clean：防守支援站上射门线（support blocking）

## 动机（shot-lane 审计，round 72）
`tools/shot_lane_audit.py`：对 6 场官方回放中可由「对手最后一脚触球」重建的 9 个丢球，
在对手起脚帧计算我方非门将到「球→实际过线点」射门走廊的距离：
- 只有 **1/9** 有非门将在 0.8m 走廊内；
- 最近防守者到球的中位距离 **1.49m**（人到了，但不在射门线上）；
- 门将走廊距离 0.27–1.29m（门将基本在线，但被近角/低平球打穿属执行层）。

根因定位到 v4.6 的 `support()` 防守分支：目标点 = 球→己方门连线 3.0m 处，再加 **1.5m 横向偏移**
（当时为了不挤球/不吃 M-05）。这个「主动让开」恰好把防守支援让出了射门线。

## 机制（只改一个参数）
`src/param.py`：`SUPPORT_DEF_LATERAL_M 1.5 → 0.35`（其余全部不动）。
- 为什么只改横向：`support()` 末尾有硬下限 `SUPPORT_MIN_BALL_SAFE_M=3.15m`（防 M-05 inactive），
  所以「收近距离」会被 3.15m 下限吃掉；只收横向偏移，支援点就在球→门连线附近，
  走廊距离从约 1.5m 降到约 0.4m，同时仍离球 ≥3.1m，**不引入任何激进的规则风险**。
- 预期收益：丢球前最近防守者 corridor 从 1.49m 降到 ≤0.8m，挡掉一部分远射/半单刀射门线。

## 验证
- 新增 `tools/support_tests.py`：合成 Context（ball (-3.0,0.6)、own goal (-7,0)、主攻队友 (-4.0,1.0)）
  调用真实 `Player.support()`，断言支援目标到射门走廊 ≤0.8m **且**离球 ≥3.1m →
  `support target=(-6.12,0.55) corridor=0.42m dist_ball=3.13m`，**PASS**。
- py_compile / check_names `CHECK_OK` / static_check `STATIC_CHECK_OK`。
- 4 场官方回放 replay 门禁（3 away + 1 home）：**4/4 PASS、0 异常**。
- 包 `build/candidates/v421-support-block.agent`：**862,392 B，sha256 `d3cc6d867792533aa9092174cbb17956faad142ebe000eccb35fe0a8fa1fc3d2`**；
  解包 marker：param 中含 `SUPPORT_DEF_LATERAL_M = 0.35`，无 space/retention/press/emergency。

## 上线条件（预注册）
- 排在 **v4.18 → v4.11 → v4.7b** 之后；单机制，不与其他候选同时上。
- 判据（2 场 treatment）：丢球前最近防守者 corridor 中位 ≤0.8m（基线 1.49m）；
  失球 ≤1.5/场；我方罚单 ≤1/场；不得出现 M-05/inactiveRobot。
- 回滚：单场失球 ≥4，或 ≥2 场「我方罚单≥2 且非胜」。
