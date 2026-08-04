#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
RUN_USER="${1:?run user is required}"
SERVICE_NAME="${2:-meteo-vm.service}"
SERVICE_PATH="/etc/systemd/system/${SERVICE_NAME}"
VAGRANT_BIN="${VAGRANT_BIN:-$(command -v vagrant || true)}"
VAGRANT_CREATOR_UID_FILE="${PROJECT_ROOT}/.vagrant/machines/default/virtualbox/creator_uid"

fail() {
  echo "[FAIL] $*" >&2
  exit 1
}

ok() {
  echo "[OK] $*"
}

[[ "${EUID}" -eq 0 ]] || fail "This script must be run as root. Use sudo."
[[ -n "${VAGRANT_BIN}" ]] || fail "vagrant was not found in PATH"
[[ -x "${VAGRANT_BIN}" ]] || fail "vagrant is not executable: ${VAGRANT_BIN}"
id "${RUN_USER}" >/dev/null 2>&1 || fail "Run user does not exist: ${RUN_USER}"
[[ -f "${PROJECT_ROOT}/Vagrantfile" ]] || fail "Vagrantfile not found in project root: ${PROJECT_ROOT}"

if [[ -f "${VAGRANT_CREATOR_UID_FILE}" ]]; then
  creator_uid="$(<"${VAGRANT_CREATOR_UID_FILE}")"
  creator_uid="${creator_uid//[[:space:]]/}"
  run_user_uid="$(id -u "${RUN_USER}")"
  if [[ "${creator_uid}" != "${run_user_uid}" ]]; then
    fail "Existing Vagrant state was created by UID ${creator_uid}, but ${RUN_USER} uses UID ${run_user_uid}. Run ./admin.sh install as a normal user and choose the clean reinstall when prompted."
  fi
fi

cat > "${SERVICE_PATH}" <<EOF_SERVICE
[Unit]
Description=Meteo VirtualBox VM managed by Vagrant
After=network-online.target vboxdrv.service
Wants=network-online.target

[Service]
Type=oneshot
User=${RUN_USER}
WorkingDirectory=${PROJECT_ROOT}
ExecStart=${VAGRANT_BIN} up --no-provision
ExecStop=${VAGRANT_BIN} halt
RemainAfterExit=yes
TimeoutStartSec=600
TimeoutStopSec=180

[Install]
WantedBy=multi-user.target
EOF_SERVICE

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}"
ok "Installed and enabled host VM autostart service: ${SERVICE_NAME}"
ok "Service file: ${SERVICE_PATH}"
