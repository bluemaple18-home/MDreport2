#!/usr/bin/env bash
set -o pipefail
set -u

# 每日偵測並逐日補抓 DSP / SSP 正規 API 缺漏資料。
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
LOG_DIR="${ROOT_DIR}/logs/daily_fetch"
LOCK_DIR="${TMPDIR:-/tmp}/mdreport_daily_fetch.lock"

mkdir -p "${LOG_DIR}"

if ! mkdir "${LOCK_DIR}" 2>/dev/null; then
  echo "另一個每日抓取程序仍在執行，略過本次排程。"
  exit 0
fi
trap 'rmdir "${LOCK_DIR}" 2>/dev/null || true' EXIT

if [ -f "${HOME}/ai-core/config/toolchain_paths.sh" ]; then
  # shellcheck disable=SC1091
  . "${HOME}/ai-core/config/toolchain_paths.sh"
fi

set_python_cmd() {
  if [ -x "${ROOT_DIR}/.venv/bin/python" ]; then
    PYTHON_CMD=("${ROOT_DIR}/.venv/bin/python")
    return
  fi
  if command -v uv >/dev/null 2>&1; then
    PYTHON_CMD=(uv run python)
    return
  fi
  PYTHON_CMD=(python3)
}

resolve_yesterday() {
  if [ -n "${MDREP_DAILY_FETCH_END_DATE:-}" ]; then
    printf '%s\n' "${MDREP_DAILY_FETCH_END_DATE}"
    return
  fi
  if TZ=Asia/Taipei date -v-1d +%F >/dev/null 2>&1; then
    TZ=Asia/Taipei date -v-1d +%F
    return
  fi
  TZ=Asia/Taipei date -d yesterday +%F
}

run_fetch() {
  local workflow="$1"
  local fetch_date="$2"
  local command_name="fetch-${workflow}-api"
  local env_args=()
  if [ -n "${MDREP_DAILY_FETCH_ENV:-}" ]; then
    env_args=(--env "${MDREP_DAILY_FETCH_ENV}")
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] start ${command_name} date=${fetch_date}"
  if [ "${#env_args[@]}" -gt 0 ]; then
    "${PYTHON_CMD[@]}" "${ROOT_DIR}/app/main.py" --root "${ROOT_DIR}" "${env_args[@]}" "${command_name}" --date "${fetch_date}"
  else
    "${PYTHON_CMD[@]}" "${ROOT_DIR}/app/main.py" --root "${ROOT_DIR}" "${command_name}" --date "${fetch_date}"
  fi
  if [ "$?" -eq 0 ]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ok ${command_name} date=${fetch_date}"
    return 0
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] fail ${command_name} date=${fetch_date}"
  return 1
}

run_ssp_ad_group_fetch() {
  local fetch_date="$1"
  local command_name="fetch-ssp-ad-group-api"
  local env_args=()
  if [ -n "${MDREP_DAILY_FETCH_ENV:-}" ]; then
    env_args=(--env "${MDREP_DAILY_FETCH_ENV}")
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] start ${command_name} date=${fetch_date} zone_group=all"
  if [ "${#env_args[@]}" -gt 0 ]; then
    "${PYTHON_CMD[@]}" "${ROOT_DIR}/app/main.py" --root "${ROOT_DIR}" "${env_args[@]}" "${command_name}" --date "${fetch_date}"
  else
    "${PYTHON_CMD[@]}" "${ROOT_DIR}/app/main.py" --root "${ROOT_DIR}" "${command_name}" --date "${fetch_date}"
  fi
  if [ "$?" -eq 0 ]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ok ${command_name} date=${fetch_date} zone_group=all"
    return 0
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] fail ${command_name} date=${fetch_date} zone_group=all"
  return 1
}

is_leap_year() {
  local year="$1"
  if (( (year % 4 == 0 && year % 100 != 0) || year % 400 == 0 )); then
    return 0
  fi
  return 1
}

days_in_month() {
  local year="$1"
  local month="$2"
  case "${month}" in
    01|03|05|07|08|10|12) echo 31 ;;
    04|06|09|11) echo 30 ;;
    02)
      if is_leap_year "${year}"; then
        echo 29
      else
        echo 28
      fi
      ;;
    *) echo 0 ;;
  esac
}

is_month_end() {
  local day="$1"
  local year="${day:0:4}"
  local month="${day:5:2}"
  local day_of_month="${day:8:2}"
  local month_days
  month_days="$(days_in_month "${year}" "${month}")"
  [ "$((10#${day_of_month}))" -eq "${month_days}" ]
}

run_monthly_closed_month() {
  local end_day="$1"
  local month="${end_day:0:7}"
  local start_day="${month}-01"
  local env_args=()
  if [ -n "${MDREP_DAILY_FETCH_ENV:-}" ]; then
    env_args=(--env "${MDREP_DAILY_FETCH_ENV}")
  fi

  echo "[$(date '+%Y-%m-%d %H:%M:%S')] start fetch-monthly-ssp-api month=${month}"
  if [ "${#env_args[@]}" -gt 0 ]; then
    "${PYTHON_CMD[@]}" "${ROOT_DIR}/app/main.py" --root "${ROOT_DIR}" "${env_args[@]}" fetch-monthly-ssp-api --start-day "${start_day}" --end-day "${end_day}"
  else
    "${PYTHON_CMD[@]}" "${ROOT_DIR}/app/main.py" --root "${ROOT_DIR}" fetch-monthly-ssp-api --start-day "${start_day}" --end-day "${end_day}"
  fi
  if [ "$?" -ne 0 ]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] fail fetch-monthly-ssp-api month=${month}"
    return 1
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] ok fetch-monthly-ssp-api month=${month}"

  echo "[$(date '+%Y-%m-%d %H:%M:%S')] start monthly-media-cost-analysis month=${month}"
  if [ "${#env_args[@]}" -gt 0 ]; then
    "${PYTHON_CMD[@]}" "${ROOT_DIR}/app/main.py" --root "${ROOT_DIR}" "${env_args[@]}" monthly-media-cost-analysis --month "${month}"
  else
    "${PYTHON_CMD[@]}" "${ROOT_DIR}/app/main.py" --root "${ROOT_DIR}" monthly-media-cost-analysis --month "${month}"
  fi
  if [ "$?" -ne 0 ]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] fail monthly-media-cost-analysis month=${month}"
    return 1
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] ok monthly-media-cost-analysis month=${month}"

  echo "[$(date '+%Y-%m-%d %H:%M:%S')] start monthly-dimension-summary month=${month}"
  if [ "${#env_args[@]}" -gt 0 ]; then
    "${PYTHON_CMD[@]}" "${ROOT_DIR}/app/main.py" --root "${ROOT_DIR}" "${env_args[@]}" monthly-dimension-summary --month "${month}" --limit 20
  else
    "${PYTHON_CMD[@]}" "${ROOT_DIR}/app/main.py" --root "${ROOT_DIR}" monthly-dimension-summary --month "${month}" --limit 20
  fi
  if [ "$?" -ne 0 ]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] fail monthly-dimension-summary month=${month}"
    return 1
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] ok monthly-dimension-summary month=${month}"
  return 0
}

run_frontend_sync() {
  local baseline_arg="--no-include-baseline"
  local sandbox_id
  case "${MDREP_FRONTEND_SYNC_INCLUDE_BASELINE:-0}" in
    1|true|True|TRUE|yes|Yes|YES|on|On|ON|enabled|Enabled|ENABLED)
      baseline_arg="--include-baseline"
      ;;
  esac

  set -- "${ROOT_DIR}/scripts/sync_frontend_runtime_db.py" --root "${ROOT_DIR}" "${baseline_arg}"
  for sandbox_id in ${MDREP_FRONTEND_SYNC_SANDBOXES:-}; do
    set -- "$@" --sandbox "${sandbox_id}"
  done
  "${PYTHON_CMD[@]}" "$@"
}

PYTHON_CMD=()
set_python_cmd
END_DATE="$(resolve_yesterday)"
RUN_STAMP="$(date '+%Y%m%d_%H%M%S')"
RUN_LOG="${LOG_DIR}/daily_fetch_${RUN_STAMP}.log"
LATEST_LOG="${LOG_DIR}/latest.log"
TASK_FILE="${LOG_DIR}/tasks_${RUN_STAMP}.tsv"
STATUS=0

{
  detect_args=(--root "${ROOT_DIR}" --end-day "${END_DATE}")
  if [ -n "${MDREP_DAILY_FETCH_ENV:-}" ]; then
    detect_args+=(--env "${MDREP_DAILY_FETCH_ENV}")
  fi
  if [ -n "${MDREP_DAILY_FETCH_START_DATE:-}" ]; then
    detect_args+=(--start-day "${MDREP_DAILY_FETCH_START_DATE}")
  fi

  echo "root=${ROOT_DIR}"
  echo "python=${PYTHON_CMD[*]}"
  echo "end_date=${END_DATE}"
  echo "start_date=${MDREP_DAILY_FETCH_START_DATE:-auto}"
  echo "runtime_env=${MDREP_DAILY_FETCH_ENV:-prod}"

  if ! "${PYTHON_CMD[@]}" "${ROOT_DIR}/scripts/detect_missing_fetch_days.py" "${detect_args[@]}" > "${TASK_FILE}"; then
    echo "缺漏日期偵測失敗，略過本次抓取與前台 DB 同步。"
    STATUS=1
  fi
  echo "task_file=${TASK_FILE}"
  echo "task_count=$(wc -l < "${TASK_FILE}" | tr -d ' ')"

  if [ "${STATUS}" -eq 0 ] && [ ! -s "${TASK_FILE}" ]; then
    echo "沒有偵測到缺漏日期。"
  fi

  if [ "${STATUS}" -eq 0 ]; then
    while IFS=$'\t' read -r workflow fetch_date; do
      [ -n "${workflow}" ] || continue
      [ -n "${fetch_date}" ] || continue
      run_fetch "${workflow}" "${fetch_date}" || STATUS=1
    done < "${TASK_FILE}"

    run_ssp_ad_group_fetch "${END_DATE}" || STATUS=1

    if [ "${STATUS}" -eq 0 ]; then
      case "${MDREP_MONTHLY_FETCH_ENABLED:-1}" in
        0|false|False|FALSE|no|No|NO|off|Off|OFF|disabled|Disabled|DISABLED)
          echo "略過月報閉月抓取：MDREP_MONTHLY_FETCH_ENABLED=${MDREP_MONTHLY_FETCH_ENABLED}"
          ;;
        *)
          if is_month_end "${END_DATE}"; then
            run_monthly_closed_month "${END_DATE}" || STATUS=1
          else
            echo "非月底資料日，略過月報閉月抓取：end_date=${END_DATE}"
          fi
          ;;
      esac
    fi
  fi

  if [ "${STATUS}" -eq 0 ]; then
    case "${MDREP_FRONTEND_SYNC_ENABLED:-1}" in
      0|false|False|FALSE|no|No|NO|off|Off|OFF|disabled|Disabled|DISABLED)
        echo "略過前台 test/sandbox DB 同步：MDREP_FRONTEND_SYNC_ENABLED=${MDREP_FRONTEND_SYNC_ENABLED}"
        ;;
      *)
        run_frontend_sync
        ;;
    esac
  else
    echo "有抓取任務失敗，略過前台 DB 同步。"
  fi

  echo "status=${STATUS}"
  exit "${STATUS}"
} 2>&1 | tee "${RUN_LOG}"

PIPE_STATUS="${PIPESTATUS[0]}"
cp "${RUN_LOG}" "${LATEST_LOG}"
exit "${PIPE_STATUS}"
