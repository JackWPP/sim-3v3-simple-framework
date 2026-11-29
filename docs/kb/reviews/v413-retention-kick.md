# v4.13 retention-kick（远距离推球：挑「踢完更容易再拿到」的落点）

## 1. 动机（来自 v4.5b 时代 6 场官方回放审计）
- 我方 193 次触球里 **retained（4s 内同队再触球）= 0/193**；射门代理仅 7.2%，距门中位 7.74m。
- 三区触球占比 己方 41% / 中 38% / 对方 21%；top 参照 对方三区 34–62%。
- 对方三区触球 77.5% 直接出界（40 次里 23 次变对方门球）→ 远距离「朝门方向短推」既难形成二次触球，也把球送出界。
- 结论：远距离默认踢法应从「推进 2.2m」改为「选一个我们更可能再拿到的落点」。

## 2. 机制（单点改动）
`src/player.py::_coordinated_kick_plan()` 的**最后 fallback 分支**（仅当：不在己方三区解围、未被贴身、不在边路倒三角区、不在前场三分区、距离对方门 > SHOOT_RANGE_M）：
- 以「球→对方门」方向为中心，±`RETENTION_KICK_ANGLE_DEG(90°)`、步长 15°、半径 2.2/3.2/4.2m 生成候选落点；
- 过滤：出界、`tx < ball.x + RETENTION_MIN_FORWARD_M(0.8m)`（**不允许回传自家方向**）；
- 评分 = `OPP_WEIGHT(1.2)*min(落点离最近对手,6) + LANE_WEIGHT(0.6)*min(球→落点通道最小净空,6) - SELF_WEIGHT(0.45)*我方到落点距离`；
- 力度 = clamp(3.2 + 0.35*radius, 3.2, 4.6)（低力度保持可控）；
- 动作标签 `attack:retain`（旧 `attack:progress` 仅在无候选时保留）。

参数（`src/param.py` 末尾）：`RETENTION_KICK_RADII_M=(2.2,3.2,4.2)`、`RETENTION_MIN_FORWARD_M=0.8`、`RETENTION_KICK_ANGLE_DEG=90`、`RETENTION_KICK_ANGLE_STEP_DEG=15`、`RETENTION_OPP_WEIGHT=1.2`、`RETENTION_LANE_WEIGHT=0.6`、`RETENTION_SELF_WEIGHT=0.45`、`RETENTION_KICK_POWER_BASE=3.2`、`RETENTION_KICK_POWER_PER_M=0.35`、`RETENTION_KICK_POWER_MAX=4.6`。

## 3. 验证
- 决策单测 `tools/decision_tests.py`：新增 3 项（正面有对手时必须避开 ≥35°；无人时不得朝本方门；贴边线落点必须场内）→ **14/14 PASS**。
- 静态门禁：py_compile OK、check_names CHECK_OK、static_check STATIC_CHECK_OK（7 文件）。
- 官方回放门禁 4/4 PASS（890adfc4 away / 79ed9bb6 away / 9f2616b3 away / 1cdb70c3 home，异常 0、冻结窗口均为历史卡球帧）。
- 包：`build/candidates/v413-retain.agent`，863807B，sha256 `c9fedbd9c1a260536b89343c4578883b353249a16e5578999e2ed06c46e2dfb4`；解包 marker：含 `attack:retain`、`_space_kick_target`；无 `press:first`/`setplay:emergency_kick`/`setplay:force_kick`。

## 4. 上线条件（预注册）
- 依赖：v4.13 基线是 **v4.7b（space-kick）**，因此先按决策树验证 v4.7b；v4.7b 被保留后再评估本包。
- 若 v4.7b 被回滚，则本机制需重建为 `v4.13-clean`（v4.6 基线 + retention）单独验证，不混用。
- 主指标：己方三区时间 ≤35%、对方三区触球 ≥20%、retention ≥55%；任一 A/B ≥2 场中位满足即可保留；回滚线：单场策略罚单 ≥2 或失球 ≥4。

## 5. 状态
- 分支 `v413`（自 `v47b`）；**未上线**，默认仍 v4.6(ver50)。
- 待办：ops 分支 `candidate-packages.md` 登记本包 sha/大小；待 v4.7b 结果后决定是否加入验证队列。
