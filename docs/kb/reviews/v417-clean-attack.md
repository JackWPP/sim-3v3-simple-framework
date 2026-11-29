# v4.17-clean：受控踢球（射门只在 ≤3.5m，远程推进/解围变软）

## 为什么（三条审计证据）
1. **shot-quality-audit**：13 次射门代理里 0–3m 才有威胁（2 次 1 进 1 出底线），
   ≥3m 的 11 次 **0 次命中目标**（8 次直接出界/出边线，3 次被对方拿到）；
   射门距离中位 **7.64m** —— v4.6 的 `SHOOT_RANGE_M=6.5` / `FRONT_SHOOT_RANGE_M=6.5` 太远。
2. **out-cost-audit**：我方触球 33% 变成对方下一脚（lost），其中 29% 让对方 12s 内进我方三区；
   出界类重启（throw-in 4%/goal kick 16% 威胁）反而无害 → 重点是别「开放丢球」。
3. **kick-power-calibration**：power≥6.5 常滚 7–10m；power 3–4 才是 1.4–3.3m 可控短推；
   `FRONT_PUSH_POWER=7.0`、`KICK_POWER_DRIBBLE=4.2`/`PROGRESS_AHEAD_M=3.0` 会白送球权。

## 改了什么（单一机制：受控踢球，落在 v4.6 shipped 基线上）
| 参数 | v4.6 | v4.17 |
|---|---|---|
| `SHOOT_RANGE_M`（中前场射门阈值） | 6.5 | **3.5** |
| `FRONT_SHOOT_RANGE_M`（前场静态球射门阈值） | 6.5 | **3.5** |
| `PROGRESS_AHEAD_M`（推进距离） | 3.0 | **2.4** |
| `KICK_POWER_DRIBBLE`（推进力度） | 4.2 | **3.8** |
| `FRONT_PUSH_POWER`（前场推进力度） | 7.0 | **4.6** |
| 己方三区解围目标 | 中线 `(0, ±(half_w−1.2))` | **前场边线 `(half_l−2.2, ±(half_w−1.2))`** |

代码 diff：`src/param.py` 5 行常量 + `src/player.py::_coordinated_kick_plan` 己方三区解围目标。
其余机制（反抢/space-kick/retention/emergency）**一律不含**（单机制原则）。

## 验证
- 新增 `tools/kick_plan_tests.py`（合成 Context + 真实 Player，5 项）：
  - 4.0m 外（距门 3.25m）→ `attack:front_shoot`；
  - 中场（7.25m）→ `attack:progress`、power ≤3.8；
  - 前场 6.5m 静态球 → `attack:front_push`、power ≤4.6；
  - 己方三区 → `attack:own_third_clear` 且朝前场 +y 侧边线、power=KICK_POWER_CLEAR；
  - 己方半场被贴身 → `attack:clear` 朝前场。
  结果 **5/5 PASS**。
- `py_compile` OK；`tools/check_names.py` `CHECK_OK`；`tools/static_check.py` `STATIC_CHECK_OK（7 文件）`。
- 4 场官方回放 `replay_playcheck`：890adfc4(away)/79ed9bb6(away)/9f2616b3(away)/1cdb70c3(home) 全 **PASS**（0 异常）。
- 包：`build/candidates/v417-clean-attack.agent`，**862271 B，sha256 `4b1bd3cea91c0e4b4476db36aca4ffcd160e6107c85e87473a9149e607c68918`**；
  解包 marker：`SHOOT_RANGE_M = 3.5`、`FRONT_SHOOT_RANGE_M = 3.5`、`FRONT_PUSH_POWER = 4.6`、`(half_l - 2.2)`；
  无 `press:first`/`setplay:emergency_kick`/`_space_kick_target`/`attack:retain`。

## 上线条件（预注册）
- 队列：**v4.11（降 lost 的反抢）优先**，v4.17 次之；每次只 ship 一个，等 2 场 treatment 再动。
- v4.17 主指标：`lost_per_touch` <25%（基线 33%）、射门距离中位 ≤4m、≥7m 射门比例 <20%；
  守门/纪律不回退（越线帧 ≤ 基线 50%、我方策略罚单 ≤1/场）。
- 回滚：单场失球 ≥4、或 ≥2 场「我方罚单 ≥2 且非胜」→ 回滚 `v4.5b-6fb30100.agent`。

## 复现
```bash
git switch v416                      # 6f6a421 (shipped v4.6) + 受控踢球改动
python3 tools/kick_plan_tests.py     # 5/5 PASS
python3 tools/replay_playcheck.py <uuid> --matches-dir /tmp/official --our-side away
docker run --rm --entrypoint bash -e AGENT_SIGN_KEYSTORE=/.agent_dev/keystore.p12 \
  -e AGENT_SIGN_KEYSTORE_PASSWD=123456 -v "$PWD:/workspace/src/<id>" \
  booster-robotics-registry.cn-beijing.cr.aliyuncs.com/agent-dev/agent-dev:0.9.17-alpha-humble \
  -lc 'cd /workspace/src/<id> && /sdk/agent_bundler/build_pyagent .'
```
