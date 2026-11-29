# 候选队列与上线/评估协议（预注册）

> 目的：官方 SWISS 剩余 ~11 轮，每轮只有 1 场比赛的验证机会。为避免「一次改多个变量」和赛后拍脑袋，
> 本文件预注册：上线顺序、每场必须跑的工具、KEEP/ITERATE/ROLLBACK 的判定阈值。
> 任何阈值调整必须在本文件里改并写明理由，不能赛后临时放宽。

## 1) 上线顺序（一次只证明一个变量）

| 顺序 | 候选 | 包 | sha256（前 8） | 预期改善 | 验证指标 |
|---|---|---|---|---|---|
| 1 | v4.9 kick 球速门控 | `build/candidates/v49-kickgate.agent` | `f9be6e5b` | 踢球空转（47% 命中率）减少 | `kick 命中率` |
| 2 | v4.8 前场力度/落点 | `build/candidates/v48-attack.agent`（round 27 重建，863793B） | `a9ab78b7`（旧包 dd994231 已丢失，.agent 打包不可复现） | 射门代理占比（7.2%）、射门距离（7.74m） | `射门代理占比`、`射门距离中位` |
| 3 | v4.7 定位球找空间 | `build/candidates/v47-spacekick.agent` | `69080d4a` | 重启二点保持率（54.7%） | `重启二点保持率` |
| — | v4.10 抢球全向（备份，已上传 ver51 非默认） | `build/candidates/v410-omnichase.agent` | `d3e54881` | 开放球争抢 | `kick/heuristics`（round 25 已降级：65% 争抢胜率说明不是瓶颈） |

基线：v4.6（当前线上默认，version 50，sha `a40ae045`）。

### 1.1 包内容核验（`tools/verify_agent_pkg.py`，round 26 实测）

| 包 | line_recover | intercept | omni_chase | emergency_kick | space_kick | 死代码 force_kick |
|---|---|---|---|---|---|---|
| v46-final（线上默认） | YES | no | no | no | no | **YES（v4.6 死代码，行为无影响）** |
| v49-kickgate | YES | **YES** | no | **YES** | no | no |
| v47-spacekick | YES | no | no | YES | **YES** | no |
| v410-omnichase | YES | no | **YES** | YES | no | no |
| v48-attack（round 27 重建） | YES | no | no | YES | **YES** | no |

⚠️ **注意**：v4.7/v4.9/v4.10 都带 `emergency_kick`（v4.6b 的定位球兜底），所以它们相对 v4.6 不是严格单变量：
- v4.9 实际 = v4.6b（去死代码 + emergency）+ kick 球速门控；
- v4.7 实际 = v4.6b + 找空间踢；
- v4.10 实际 = v4.6b + 抢球全向。
`emergency_kick` 只在「我方定位球开放 >1.5s 且非主罚已在 2.2m 内」时触发（原死锁场景），正常情况不改变行为，因此可接受。

### 1.2 校准（round 27）：我们的微观指标并不比 leaderboard 顶部差

用 `tools/leader_benchmark.py` 对 leaderboard 前 3（青狐 2051 / Fmvpasbrn 2040 / Yamen 2016）
各取 1 场近期回放，按同样的口算（我方 6 场官方基线）：

| 指标 | 我方基线 | 青狐 | Fmvpasbrn | Yamen |
|---|---|---|---|---|
| kick 命中率 % | 46.7 | 36.0 | 60.0 | 53.8 |
| 射门代理占比 % | 7.2 | 2.9 | 11.8 | 2.6 |
| 射门距离中位 m | 7.74 | 5.47 | 9.94 | 3.14 |
| retained%（4s 内同队再触） | 0.0 | 0.0 | 0.0 | 0.0 |
| 重启二点保持率 % | 54.7 | 23.1 | 12.5 | 33.3 |

**结论：这三项微观指标我们并不落后（甚至重启保持率更高）。** 因此：
- 不要再用「kick 命中率 / 射门占比」单独作为上线依据；
- v4.9/v4.7 从「优先上线」降为「仅在赛后复盘指出对应症状时才上」；
- 首场比赛先用已上线的 v4.6 观察，赛后用 `eval_candidate.py` + 逐球复盘找**具体决策失误**
  （谁该抢没抢、谁该回没回、哪些丢球来自我方重启），再决定改哪里。
- 样本注意：top 玩家每项只有 1 场自由对战，口径仅作校准，不作绝对排名。

### 1.3 领土差距（round 28，`tools/decision_audit.py`）

三区触球占比：我们 **己方41% / 中38% / 对方21%**；青狐 6/32/**62%**、Fmvpasbrn 44/9/**47%**、Yamen 42/24/**34%**。
→ 真正的差距是「把球打到对方三区并留在那里」。主指标改为 **对方三区触球占比**（`eval_candidate.py` 已加：baseline 中位 17.2%/场，目标 34%+）。
v4.7（定位球）降级：我们定位球第一脚 3s 内被反抢率 6.5%，反而优于 top（21–37%）。

## 2) 每场固定动作（自动化程度）

比赛结束后 watcher（`tools/official_round_watch.py`）会自动：下载回放 → official_metrics → official_ab_report → 写 `## 判定`。
**新增（必须手工/半自动跑）**：

```bash
# 1) 单场扩展评估（kick 命中率/二点保持率/射门代理/门将越线 与 baseline 对比）
python3 tools/eval_candidate.py --uuid <uuid> --out docs/kb/reviews/eval-<uuid8>.md
```

`eval_candidate.py` 的 baseline 自动取「finished_at < /tmp/.ship-state.json 的 shipped_at」的归档场次。

## 3) 判定阈值（预注册）

| 指标 | 通过条件 | 说明 |
|---|---|---|
| 我方罚单/场 | ≤ baseline 中位 + 0.5 | 纪律不回归 |
| 门将越线帧/场 | ≤ max(2, baseline 中位 × 50%) | v4.6 的门线恢复 |
| kick 命中率 | ≥ baseline（v4.9 目标 +5pp） | 踢球是否真的执行 |
| 重启二点保持率 | ≥ baseline（v4.7 目标 +8pp） | 定位球第一脚质量 |
| 射门代理占比 | ≥ baseline（v4.8 目标 +3pp） | 触球是否形成射门 |
| 赛果 | 非负（胜/平） | 结果不劣化 |

**建议映射**：
- `KEEP`：全部指标 PASS 且赛果非负 → 保持该版本为默认，进入下一个候选。
- `ITERATE`：赛果非负但 1–3 项指标 FAIL → 保留版本再跑 1 场（小样本确认），或按 FAIL 指标微调后再上。
- `ROLLBACK`：赛果为负且 ≥2 项指标 FAIL，或出现 ≥2 张「策略类」罚单（R-06/R-07/M-02/inactive/fallen）：立即回滚到 v4.6 或 v4.5b-rollback，并归档复盘。

## 4) 上线 / 回滚命令（已验证）

```bash
# 上线（一键：token → upload-url → OSS → codes 注册 → 校验默认 sha → ship-state）
python3 tools/ship_now.py build/candidates/<pkg>.agent --display-name com.example.lqinternalmatch-<ver>

# 非默认上传（备份/预置，不参与比赛）
python3 tools/ship_now.py build/candidates/<pkg>.agent --display-name <name> --no-default

# 回滚
python3 tools/ship_now.py build/v46-final.agent --display-name com.example.lqinternalmatch-v4.6-rollback
```

## 5) 当前状态（round 26 记录）

- 线上默认：v4.6（version 50）。v4.10 已非默认上传（version 51）。
- 官方第 5 轮 vs 123_2016：scheduled `2026-11-30T03:00:00Z`（北京 11:00），watcher PID 2081019 在线。
- 赛后第一场：跑 `eval_candidate.py`，按上面协议决定是否切 v4.9。
