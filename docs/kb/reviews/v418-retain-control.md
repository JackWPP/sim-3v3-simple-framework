# v4.18：受控踢球 v2（射门≤3.5m + 落点带 retention 选择）

## 为什么
- shot-quality：≥3m 的 11 次射门 0 次命中目标，射门距离中位 7.64m → 远射=送球权。
- out-cost：**力度不是丢球主因**——3.0–6.9 各力度桶 lost% 都在 34–36%（≥7 为 50%，<3 为 60%，n=10）；
  真正问题是「落点没有队友/自己接到」，193 次触球 retained 仅 2 次。
- kick-power：power 3.2–4.6 → 1.7–3.3m 可控；≥6.5 常滚 7–10m。

## 改了什么（两个相关子机制，同属「踢球目标选择」）
1. 受控射门（v4.17）：`SHOOT_RANGE_M`/`FRONT_SHOOT_RANGE_M` 6.5→3.5、`PROGRESS_AHEAD_M` 3.0→2.4、
   `KICK_POWER_DRIBBLE` 4.2→3.8、`FRONT_PUSH_POWER` 7.0→4.6、己方三区解围改朝前场边线 `(half_l−2.2, ±(half_w−1.2))`。
2. retention 落点选择（v4.13 逻辑）：远距离推进时，以球→门方向为中心 ±90°/15°、半径 2.2/3.2/4.2m
   搜索落点；评分 = 1.2×落点离最近对手 + 0.6×踢球通道净空 − 0.45×我方到落点距离；
   力度 = clamp(3.2+0.35r, 3.2, 4.6)；标签 `attack:retain`。
   - 只作用于「球在己方/中场且不在前场静态分支」的远距离球（前场静态分支仍用 front_push，独立）。
   - 没有可行落点时退回原 `attack:progress`。

## 验证
- `tools/kick_plan_tests.py` 扩到 **7/7 PASS**：近门射门、中场受控、前场 soft push、己方三区朝前场边线解围、
  被贴身朝前场解围、三面墙封直道时必须选横向出口、retention 落点永远在球前方。
- `check_names` CHECK_OK / `static_check` STATIC_CHECK_OK；4 场官方回放 replay 门禁 4/4 PASS。
- 包：`build/candidates/v418-retain-control.agent`，**863098 B，sha256 `29b0b2cbbc189fa464dc3444137df1329d33e7db5b6a11d0e5fde15c32e3affe`**
  （marker：`attack:retain`、`RETENTION_KICK_RADII_M`、`SHOOT_RANGE_M = 3.5`、`FRONT_PUSH_POWER = 4.6`；
  无 press/space/emergency）。

## 上线与回滚（预注册）
- 队列：**v4.18 第一**（直接治「没有接应」的根因）→ v4.11 第二（反抢）→ v4.7b 第三（A 类定位球）。
  每次只 ship 一个，等 2 场 treatment；v4.18 上线后 v4.13/v4.17 不再单独测。
- 主指标：`retained_per_touch` ≥8%（基线 1%）、`lost_per_touch` <25%（33%）、射门距离中位 ≤4m、
  ≥7m 射门比例 <20%；守门/纪律不回退（越线帧 ≤基线 50%、策略罚单 ≤1/场）。
- 回滚：单场失球 ≥4、或 ≥2 场「我方罚单 ≥2 且非胜」→ 回滚 `v4.5b-6fb30100.agent`。

## 复现
```bash
git switch v416   # commit 见下: v4.17 受控踢球 + retention 落点
python3 tools/kick_plan_tests.py          # 7/7
python3 tools/replay_playcheck.py <uuid> --matches-dir /tmp/official --our-side away
```

## 严格口径（多时域验证）
把 winnable 改成「t+1.2s 与 t+2.0s 两个时域上我方都更近」后（排除单帧假阳性）：
**v4.6 22.2%（34/153）→ v4.18 36.6%（56/153），+14.4pp** —— 结论对口径不敏感，机制有效。
