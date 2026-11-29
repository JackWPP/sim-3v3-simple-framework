# SWISS 正式赛前 4 场丢球取证（2026-11-30 00:20）

我方 = Robot妙妙屋。已赛 4 场：1 胜 3 负（0:1 aqqqq、0:3 lyrics、0:2 林、2:1 误人子弟），进 2 失 6。
数据来源：官方公开 API（`/matches/{uuid}`、`realtime_replay.manifest_url`）+ 10Hz 回放帧（segments 已下载到 `/tmp/official/`）。

## 1. 丢球逐球取证（帧级）

| 场次 | 丢球时刻 | 球过线点 | 直接前因 | 我方最近者 |
|---|---|---|---|---|
| 890adfc4 | 321.0s | (7.13, 0.09) | **我方 goal kick** 摆球 (6.00,-2.00) 停留 5s；我方踢向 (4.19,-2.46)→(3.30,-1.49) 静态球，被对方 robot3 抢下射门 | robot4 距球 0.24m（未及时出脚） |
| 9f2616b3 | 202.3s | (7.10, 0.61) | **我方 goal kick** (6.00,-2.00)，我方踢到 (0.83,-3.52) 被对方 robot1 抢下，11 m/s 直射 | robot4 距球 0.31m（踢向中路） |
| 9f2616b3 | 710.2s | (7.03, 0.94) | **我方 throw-in** 摆球 (5.01,-4.45)，我方 robot6 距球 1.85m **4.6s 未靠近**；对方 robot1 抢下带球，我门将出击至 x=7.15→7.42（**越过门线**） | robot6 1.85m 静止 |
| 1cdb70c3 | 649.7s | (-7.30, 0.97) | 对方抢下我方半场静态球 (-4.08,-3.82)（我方 robot2 距 0.56m 未响应、对方 robot4 0.20m），带至 (-5.67,-0.99) 射门 | robot2 0.56m |
| 79ed9bb6 | 88/146/724s | — | 对方 throw-in 快发后 ≤8s 内被打进（segments 未单独逐帧，来自 events） | — |

共同点：
1. **丢球几乎都始于我方自己的重启（goal kick / throw-in）或我方半场静态球**；
2. 我方最近球员常已在 0.2–0.6m，却不触球（"到了不踢"）或把第一脚踢向中路/被对手站位处；
3. **门将问题**：球过线 y 与门将 y 差 0.7–1.5m（只按 ball.y*0.65 跟随，对高速远射预测失效），并出现门将跑出球门线后方；
4. 比赛碎片化：双方触球各约 30 次/场，throw-in 18–21、goal kick 11–13、ball_free 31–40；我方 attack episodes 6–7 vs 对手 7–10（唯一胜场 9:2，靠压制）。

## 2. 根因映射（代码层）

- **A. 我方重启第一脚踢向危险区**：`_set_play_kick_plan` 的队友短传/前推落点在强对手站位下正好被抢；goal kick 摆球点 (6,±2) 距边线近，短传中路=送球。
- **B. 静态球"到了不踢"**：`attack()` 的踢球触发有迟滞/朝向门控；重启后球静止且我方在球侧后 0.2–0.6m 时，未满足 `KICK_ENTER_M` 或朝向门控 → 5s 白等。
- **C. 门将**：`guard()` 直线跟随 ball.y*0.65（v4.5b），无速度预测、无门线钳制；`guard:clear` 出击后可能越过门线。
- **D. 前场拿不住**：面对强队压迫，第一脚传递被断 → attack episodes 少于对手。

## 3. 修复预案（未落代码，按优先级）

1. **P0 我方重启安全第一脚**：goal kick / throw-in / 间接任意球在己方半场时，落点=「远离最近对手 + 靠边路空当」；power 5.5–6.0；若 1.5m 内有对手贴身，改为沿边线向前推至少 3m。避免短传中路。
2. **P0 静态球立即出脚**：若球速<0.5 且我方最近者<0.9m 且球在场上（非摆放中），把 `KICK_ENTER_M` 的额外门控放宽为「直接踢」；并给 1.2s 超时看门狗（避免 5s 白等）。
3. **P1 门将**：加高速来球预测：`t=(goal_x-ball.x)/vx`，若 `t∈(0,1.5]` 且球速>4 → 目标 y=预测过线点，omni 横移；**x 钳制在门线前 0.25m，任何情况不得越线**；门将解围后 0.8s 内强制回线。
4. **P2 前场推进**：官方强队压迫下先保证不丢，再谈推进（v5 三杠杆是第二阶段）。

## 4. 生效条件

- 线上切代码需 champion 登录态（`/tmp/.champ_token`），当前已丢失且默认 profile/copied profile 均无 token → **需用户重新登录**；拿到 token 后 1 条命令即可 `online_submit.py` 上传新包并 set_default。
- 官方 SWISS 比赛免费，适合作为 P0/P1 补丁的验证场；预注册回滚：连 2 场 ≥2 策略罚单或 0 进球失 ≥6 球 → 回滚 v4.5b。

## 5. 登录后的 2 条命令 runbook（30 秒切代码）

```bash
# 1) 从已登录的 Chrome 取 token（Chrome 已用 /home/xgx/champ-profile + CDP 9222 打开）
python3 tools/champ_token.py

# 2) 上传预注册候选并设为默认（v5.0-final2, 866437B, sha 172da34d…）
python3 tools/online_submit.py build/candidates/v5.0-final2-172da34d.agent \
    --display-name com.example.lqinternalmatch-v5.0
```

回滚（线上下滑时）：

```bash
python3 tools/online_submit.py build/candidates/v4.5b-6fb30100.agent \
    --display-name com.example.lqinternalmatch-v4.5b-rollback
```

官方 SWISS 不消耗 credits；每次切默认代码后，用公开 API 复盘下一轮（无需登录）：
`GET https://api.booster.tech/api/v1/competition/matches?player_id=e60b5555-ca10-4ffc-a099-6bf925822fd2&source=OFFICIAL&ordering=-created_at`
