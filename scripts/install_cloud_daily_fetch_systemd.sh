#!/usr/bin/env bash
set -euo pipefail

# 安裝 Linux systemd 版每日抓數排程。預設只排程，不立即執行抓數。
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
SYSTEMD_DIR="/etc/systemd/system"
SERVICE_NAME="mdreport-daily-fetch.service"
TIMER_NAME="mdreport-daily-fetch.timer"
SOURCE_SERVICE="${ROOT_DIR}/deploy/systemd/${SERVICE_NAME}"
SOURCE_TIMER="${ROOT_DIR}/deploy/systemd/${TIMER_NAME}"
TARGET_SERVICE="${SYSTEMD_DIR}/${SERVICE_NAME}"
TARGET_TIMER="${SYSTEMD_DIR}/${TIMER_NAME}"
MDREPORT_USER="${MDREPORT_SYSTEMD_USER:-ubuntu}"
MDREPORT_GROUP="${MDREPORT_SYSTEMD_GROUP:-ubuntu}"
API_CONFIG_PATH="${MDREPORT_API_CONFIG_PATH:-/home/${MDREPORT_USER}/MDreport/config/api_config.py}"

escape_sed_replacement() {
  printf '%s' "$1" | sed 's/[\/&]/\\&/g'
}

if [ "$(id -u)" -ne 0 ]; then
  echo "請用 sudo 執行：sudo bash scripts/install_cloud_daily_fetch_systemd.sh" >&2
  exit 1
fi

if [ ! -f "${SOURCE_SERVICE}" ] || [ ! -f "${SOURCE_TIMER}" ]; then
  echo "找不到 systemd 模板：${SOURCE_SERVICE} / ${SOURCE_TIMER}" >&2
  exit 1
fi

if [ ! -f "${API_CONFIG_PATH}" ]; then
  echo "找不到 API config：${API_CONFIG_PATH}" >&2
  exit 1
fi

install -d "${SYSTEMD_DIR}"
sed \
  -e "s/__MDREPORT_ROOT__/$(escape_sed_replacement "${ROOT_DIR}")/g" \
  -e "s/__MDREPORT_USER__/$(escape_sed_replacement "${MDREPORT_USER}")/g" \
  -e "s/__MDREPORT_GROUP__/$(escape_sed_replacement "${MDREPORT_GROUP}")/g" \
  -e "s/__MDREPORT_API_CONFIG_PATH__/$(escape_sed_replacement "${API_CONFIG_PATH}")/g" \
  "${SOURCE_SERVICE}" > "${TARGET_SERVICE}"
install -m 0644 "${SOURCE_TIMER}" "${TARGET_TIMER}"
chmod 0644 "${TARGET_SERVICE}" "${TARGET_TIMER}"

systemctl daemon-reload
systemctl enable "${TIMER_NAME}"
systemctl start "${TIMER_NAME}"

echo "已安裝 ${SERVICE_NAME}"
echo "已啟用 ${TIMER_NAME}"
echo "root=${ROOT_DIR}"
echo "api_config=${API_CONFIG_PATH}"
echo "schedule=每日 00:30；不會在安裝當下直接執行抓數"
