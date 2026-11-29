# 官方赛基线指标（v4.5b / 线上默认 v48）——供 v4.6 上线后 A/B

目的：把「正式赛（OFFICIAL）」的公开回放量化成可对比指标，作为 v4.6 上线后的前后对照基线。
数据全部来自公开 API + CDN 回放，不需要登录；工具：`tools/official_metrics.py`。

## 数据与口径

- 归档来源：`/tmp/official/`（`tools/official_round_watch.py` 下载的 `<uuid>.json` + `<uuid>-manifest.json` + `<uuid>-segments/`）。
- 覆盖场次（6 场，全部官方回放）：
  - SWISS 窗口 2026-11-29：890adfc4 (0:1)、79ed9bb6 (0:3)、9f2616b3 (0:2)、1cdb70c3 (2:1 胜)
  - 资格赛：3c91cebb (1:0 胜)
  - 更早对 AI：c19234dd (1:10 负)
- `ours`：按 match detail 的 home_team/away_team 名称（Robot妙妙屋）判定；官方 4 场里 3 场我们是 away。
- `nearest_goal_robot`：每帧取「离我方球门中心最近的我方机器人」作为门将代理（通常是门将，但球在门前混战时也可能是回追的后卫——这是代理指标，不是身份标签）。
- `behind`：该代理机器人越过球门线（我方半场侧）的帧数（10Hz，1 帧=0.1s）。
- `no_press`：球在我方三区（x 超过 1/3 场长）时，我方任何机器人都距球 >2.5m 的帧数。
- `pen_our` / `pen_opp`：`penalty` 事件数（已按事件去重，不含 `penalty_started` 重复）。
- `restarts`：`*_setup` 事件总数（throw-in / goal-kick / corner 等）。
- 注意：回放帧是「历史机器人位置」，无法评估运动类改动；本表只用于**前后对照**（同口径、不同时间段）。

## 基线表

| match | 我方侧 | 比分 | 结果 | 我方罚单 | 对方罚单 | 门将代理最大越线(m) | 越线帧 | 到线帧 | 门将-球中位距(m) | 三区无人逼抢帧 | 重启数 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1cdb70c3 | home | 2:1 | W | 0 | 9 | 0.063 | 12 | 26 | 6.64 | 393/6632 | 33 |
| 3c91cebb | home | 1:0 | W | 1 | 0 | 0.412 | 50 | 65 | 7.13 | 319/5929 | 17 |
| 79ed9bb6 | away | 0:3 | L | 0 | 1 | 0.472 | 114 | 130 | 6.43 | 118/6721 | 31 |
| 890adfc4 | away | 0:1 | L | 2 | 1 | 0.052 | 12 | 58 | 5.35 | 962/6212 | 30 |
| 9f2616b3 | away | 0:2 | L | 2 | 1 | 0.443 | 62 | 126 | 4.70 | 664/6897 | 38 |
| c19234dd | home | 1:10 | L | 0 | 0 | -0.091 | 0 | 0 | 3.26 | 167/5425 | 0 |
| **合计/均值** | | 2W4L | | **5** | 12 | | **250** | 405 | 6.23 | 2623/37816 (6.9%) | 149 |

## 立即能读出的信号

1. **门将/最近球员越线几乎每场都有**：5/6 场出现（除旧 AI 场），最多 114 帧（11.4s），最大越线 0.472m。虽然球门线规则对机器人不直接罚（leaving_field 禁用），但越线后无法解围、球从线后穿过就是失球——与帧级取证中「门将跑到 x=7.15→7.42」一致。
2. **我方罚单集中在「定位球防守」**：890adfc4 与 9f2616b3 各 2 张（free_kick_avoidance / 类似 R-07 族），正是 v4.6 的 `SET_PLAY_PASS_*`、`force_kick` 试图间接缓解的链路；但这 4 张在 event 里看是**对方重启时我方防守球员距离过近**，v4.6 主要改我方重启第一脚——所以基线里「我方罚单」不一定会因此下降，要用线上 2 场验证。
3. **三区无人逼抢**：890adfc4 最高 962 帧（15.5%），9f2616b3 9.6%；两场 0:1/0:2 负，和「被压制→丢球」一致；v4.6 不直接改防守逼抢，这项预计持平。
4. **对比胜场 1cdb70c3**：对方 9 张罚单（我方施压产物），我方 0 罚，三区无人逼抢仅 5.9%——说明「少犯规 + 有人逼抢」是赢球画像。

## v4.6 上线后的 A/B 协议（自动/半自动）

1. 上线后（`tools/autoship.py` 会在登录后自动执行），等待 ≥2 场官方新回放（`official_round_watch.py` 自动下载）。
2. 重跑同口径：`python3 tools/official_metrics.py --dir /tmp/official --json /tmp/official_metrics_after.json`
3. 只看同口径变化，判定建议（2 场样本，先看方向）：
   - 保留 v4.6：`nearest_goal_robot_behind_line_frames` 每场 ≤ 基线中位数 50%（≤31 帧/场）且 `no_press` 不升 >1.5× 且失球 ≤ 对位基线；
   - 回滚：2 场里 ≥2 张我方策略罚单且输/平，或任一场失球 ≥ 4；
   - 灰色：样本不足 → 再等 1–2 场。
4. 人工复核：对「越线帧」抽 2–3 段回放看是否真是门将（用 `tools/replay_playcheck.py --trace-out` 拿 `tm` 位置 + 球），确认 v4.6 的 `guard:line_recover` 是否生效。

## 复现命令

```bash
# 1) 拉/更新官方回放（公开，无需登录）
python3 tools/official_round_watch.py --once
# 2) 指标
python3 tools/official_metrics.py --dir /tmp/official --json /tmp/official_metrics.json
# 3) 门禁（可选，逐帧重放）
python3 tools/replay_playcheck.py 890adfc4-92d1-4055-a251-d664a847ba48 --matches-dir /tmp/offarch --our-side away
```
