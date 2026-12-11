#!/usr/bin/env bash
# 触发一次定时任务（供 cron 调用）。
# 不清求新建进程，而是请求常驻服务执行，避免重复建立平台长连接。
#
# 用法：run-job.sh <job_id>
#       run-job.sh list          # 列出可用任务
set -euo pipefail

JOB="${1:-}"
PORT="${WEB_CONSOLE_PORT:-8765}"
BASE="http://127.0.0.1:${PORT}"

if [ -z "$JOB" ]; then
  echo "usage: $0 <job_id> | list" >&2
  exit 64
fi

if [ "$JOB" = "list" ]; then
  curl -fsS "${BASE}/api/scheduler" \
    | tr ',' '\n' \
    | grep -oE '"id"[[:space:]]*:[[:space:]]*"[^"]+"' \
    | sed -E 's/.*"([^"]+)"$/\1/'
  exit 0
fi

echo "[$(date '+%F %T')] run ${JOB}"
curl -fsS -X POST \
  -H 'Content-Type: application/json' \
  -d "{\"job_id\":\"${JOB}\"}" \
  "${BASE}/api/scheduler/run" \
  || { echo "[$(date '+%F %T')] ${JOB} 调用失败（服务是否在运行？）" >&2; exit 1; }
echo
