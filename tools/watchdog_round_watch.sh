#!/usr/bin/env bash
# 比赛日守护：确保 official_round_watch.py 一直存活到指定截止时间。
# 用法: nohup setsid tools/watchdog_round_watch.sh >/tmp/watchdog.log 2>&1 &
# 截止时间默认 2026-11-30T13:00:00+08:00（第 5 轮结束+缓冲）。
set -u
DEADLINE="${WATCHDOG_DEADLINE:-2026-11-30T13:00:00+08:00}"
LOG="/tmp/round_watch6.out"
cd /home/xgx/wpp1/sim-3v3-simple-framework || exit 1
echo "[watchdog] start $(date '+%F %T') deadline=$DEADLINE"
while :; do
  now=$(date +%s)
  dl=$(date -d "$DEADLINE" +%s)
  if [ "$now" -ge "$dl" ]; then
    echo "[watchdog] deadline reached, exit $(date '+%F %T')"
    exit 0
  fi
  if ! pgrep -f "official_round_watch.py --minutes" >/dev/null 2>&1; then
    echo "[watchdog] watcher missing -> restart $(date '+%F %T')"
    nohup setsid python3 -u tools/official_round_watch.py \
      --minutes 400 --interval 60 \
      --ab-baseline docs/kb/reviews/official-baseline-metrics.json \
      --ab-since 2026-11-29T18:30:53Z \
      --ab-out docs/kb/reviews/official-ab-v46.md \
      --rollback-agent build/candidates/v4.5b-6fb30100.agent \
      --rollback-name com.example.lqinternalmatch-v4.5b-rollback \
      >> "$LOG" 2>&1 &
  fi
  sleep 60
done
