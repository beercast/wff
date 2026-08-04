#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${WFF_PROJECT_ROOT:-$(cd "${SCRIPT_DIR}/../../.." && pwd)}"
HOST_PROVISIONER="${WFF_HOST_PROVISIONER:-${PROJECT_ROOT}/scripts/host/provisioning/provision_host.sh}"
HOST_UNPROVISIONER="${WFF_HOST_UNPROVISIONER:-${PROJECT_ROOT}/scripts/host/provisioning/unprovision_host.sh}"
VM_DEPLOYER="${WFF_VM_DEPLOYER:-${PROJECT_ROOT}/scripts/host/vagrant/deploy_virtualbox.sh}"
APP_REINSTALLER="${WFF_APP_REINSTALLER:-${PROJECT_ROOT}/scripts/host/vagrant/reinstall_app.sh}"
VAGRANT_USER_ENV_FILE="${PROJECT_ROOT}/.deployment/host-vagrant-user.env"
VAGRANT_ENV_FILE="${PROJECT_ROOT}/.deployment/vagrant.env"
VAGRANT_MACHINE_DIR="${PROJECT_ROOT}/.vagrant/machines/default/virtualbox"
VAGRANT_CREATOR_UID_FILE="${VAGRANT_MACHINE_DIR}/creator_uid"
VAGRANT_MACHINE_ID_FILE="${VAGRANT_MACHINE_DIR}/id"

RUN_USER="${VAGRANT_RUN_USER:-meteo-vm}"
SHARED_GROUP="${SHARED_GROUP:-sviluppo}"
SHARED_DIR="${SHARED_DIR:-}"
SERVICE_NAME="${SERVICE_NAME:-meteo-vm.service}"
VM_NAME="${VM_NAME:-meteo-vagrant}"
ASSUME_YES="${ASSUME_YES:-0}"
CONTROL_TIMEOUT="${VM_CONTROL_TIMEOUT:-120}"

SUDO_BIN="${SUDO_BIN:-sudo}"
SYSTEMCTL_BIN="${SYSTEMCTL_BIN:-systemctl}"
VBOXMANAGE_BIN="${VBOXMANAGE_BIN:-VBoxManage}"
CURL_BIN="${CURL_BIN:-curl}"

CURRENT_USER="${WFF_CURRENT_USER:-$(id -un)}"
CREATOR_UID=""
CREATOR_USER=""
MACHINE_UUID=""
SERVICE_LOAD_STATE="not-found"
SERVICE_ENABLED_STATE="not-found"
SERVICE_ACTIVE_STATE="inactive"
MACHINE_STATE="missing"
CORE_ERRORS=0
declare -a VM_RECORDS=()

usage() {
  cat <<'USAGE'
Usage: scripts/host/vagrant/vm_environment.sh COMMAND

Commands:
  install      Provision the host and install a new VM environment.
  uninstall    Remove the project VM environment and host provisioning.
  update       Reinstall the application from the current checkout.
  status       Show host service, Vagrant, VirtualBox, and API state.
  start        Start the VM through the host systemd service.
  stop         Stop the VM through the host systemd service.
  restart      Restart the VM through the host systemd service.

Environment variables:
  VAGRANT_RUN_USER   Technical user that owns the VM. Default: meteo-vm
  SHARED_GROUP       Shared project group. Default: sviluppo
  SHARED_DIR         Optional shared project parent passed to host provisioning.
  SERVICE_NAME       Host systemd unit. Default: meteo-vm.service
  VM_NAME            VirtualBox VM name. Default: meteo-vagrant
  ASSUME_YES         Set to 1 for confirmed non-interactive operations.
USAGE
}

fail() {
  echo "[FAIL] $*" >&2
  exit 1
}

ok() {
  echo "[OK] $*"
}

warn() {
  echo "[WARNING] $*" >&2
}

trim_file_value() {
  local path="$1"
  local value=""

  [[ -f "${path}" ]] || return 1
  value="$(<"${path}")"
  value="${value//[[:space:]]/}"
  printf '%s\n' "${value}"
}

read_env_value() {
  local path="$1"
  local key="$2"
  local line=""

  [[ -f "${path}" ]] || return 1
  while IFS= read -r line || [[ -n "${line}" ]]; do
    [[ "${line}" == "${key}="* ]] || continue
    printf '%s\n' "${line#*=}"
    return 0
  done < "${path}"
  return 1
}

load_configured_run_user() {
  local configured_user=""

  configured_user="$(read_env_value "${VAGRANT_USER_ENV_FILE}" VAGRANT_RUN_USER || true)"
  if [[ -n "${configured_user}" ]]; then
    RUN_USER="${configured_user}"
  fi
}

run_root() {
  if [[ "${EUID}" -eq 0 ]]; then
    "$@"
  else
    "${SUDO_BIN}" -- "$@"
  fi
}

run_as_user() {
  local user="$1"
  shift

  if [[ "${user}" == "${CURRENT_USER}" ]]; then
    "$@"
    return
  fi

  if [[ "${EUID}" -eq 0 ]]; then
    local user_home=""
    user_home="$(getent passwd "${user}" | cut -d: -f6)"
    [[ -n "${user_home}" ]] || return 1
    runuser -u "${user}" -- env HOME="${user_home}" "$@"
    return
  fi

  "${SUDO_BIN}" -H -u "${user}" -- "$@"
}

service_property() {
  local property="$1"
  "${SYSTEMCTL_BIN}" show "${SERVICE_NAME}" --property="${property}" --value 2>/dev/null || true
}

load_service_state() {
  SERVICE_LOAD_STATE="$(service_property LoadState)"
  SERVICE_LOAD_STATE="${SERVICE_LOAD_STATE:-not-found}"
  SERVICE_ENABLED_STATE="$("${SYSTEMCTL_BIN}" is-enabled "${SERVICE_NAME}" 2>/dev/null || true)"
  SERVICE_ENABLED_STATE="${SERVICE_ENABLED_STATE:-not-found}"
  SERVICE_ACTIVE_STATE="$("${SYSTEMCTL_BIN}" is-active "${SERVICE_NAME}" 2>/dev/null || true)"
  SERVICE_ACTIVE_STATE="${SERVICE_ACTIVE_STATE:-inactive}"
}

add_candidate_user() {
  local user="$1"
  local existing=""

  [[ -n "${user}" ]] || return 0
  id "${user}" >/dev/null 2>&1 || return 0
  for existing in "${CANDIDATE_USERS[@]:-}"; do
    [[ "${existing}" == "${user}" ]] && return 0
  done
  CANDIDATE_USERS+=("${user}")
}

machine_info_value() {
  local user="$1"
  local uuid="$2"
  local key="$3"
  local info=""

  info="$(run_as_user "${user}" "${VBOXMANAGE_BIN}" showvminfo "${uuid}" --machinereadable 2>/dev/null || true)"
  sed -n "s/^${key}=\"\(.*\)\"$/\1/p" <<< "${info}" | head -n 1
}

collect_vm_records() {
  local user=""
  local line=""
  local prefix=""
  local uuid=""
  local state=""
  local config_path=""
  local record=""
  local existing=""
  declare -a CANDIDATE_USERS=()

  VM_RECORDS=()
  add_candidate_user "${CURRENT_USER}"
  add_candidate_user "${RUN_USER}"
  add_candidate_user "${CREATOR_USER}"
  prefix="\"${VM_NAME}\" {"

  for user in "${CANDIDATE_USERS[@]}"; do
    while IFS= read -r line; do
      [[ "${line}" == "${prefix}"*"}" ]] || continue
      uuid="${line#"${prefix}"}"
      uuid="${uuid%\}}"
      [[ "${uuid}" =~ ^[0-9a-fA-F-]{36}$ ]] || continue

      record="${user}|${uuid}"
      for existing in "${VM_RECORDS[@]:-}"; do
        [[ "${existing}" == "${record}|"* ]] && record="" && break
      done
      [[ -n "${record}" ]] || continue

      state="$(machine_info_value "${user}" "${uuid}" VMState)"
      config_path="$(machine_info_value "${user}" "${uuid}" CfgFile)"
      VM_RECORDS+=("${record}|${state:-unknown}|${config_path:-unknown}")
    done < <(run_as_user "${user}" "${VBOXMANAGE_BIN}" list vms 2>/dev/null || true)
  done
}

load_vagrant_state() {
  CREATOR_UID="$(trim_file_value "${VAGRANT_CREATOR_UID_FILE}" || true)"
  MACHINE_UUID="$(trim_file_value "${VAGRANT_MACHINE_ID_FILE}" || true)"
  MACHINE_UUID="${MACHINE_UUID#\{}"
  MACHINE_UUID="${MACHINE_UUID%\}}"
  CREATOR_USER=""

  if [[ "${CREATOR_UID}" =~ ^[0-9]+$ ]]; then
    CREATOR_USER="$(getent passwd "${CREATOR_UID}" | cut -d: -f1)"
  fi
}

record_for_run_user_uuid() {
  local record=""
  local owner=""
  local uuid=""

  for record in "${VM_RECORDS[@]:-}"; do
    IFS='|' read -r owner uuid _ <<< "${record}"
    if [[ "${owner}" == "${RUN_USER}" && "${uuid,,}" == "${MACHINE_UUID,,}" ]]; then
      printf '%s\n' "${record}"
      return 0
    fi
  done
  return 1
}

refresh_state() {
  local linked_record=""

  load_configured_run_user
  load_vagrant_state
  load_service_state
  collect_vm_records
  linked_record="$(record_for_run_user_uuid || true)"
  if [[ -n "${linked_record}" ]]; then
    IFS='|' read -r _ _ MACHINE_STATE _ <<< "${linked_record}"
  else
    MACHINE_STATE="missing"
  fi
}

print_vm_records() {
  local record=""
  local owner=""
  local uuid=""
  local state=""
  local config_path=""

  if [[ "${#VM_RECORDS[@]}" -eq 0 ]]; then
    echo "VirtualBox VMs named ${VM_NAME}: none"
    return
  fi

  echo "VirtualBox VMs named ${VM_NAME}:"
  for record in "${VM_RECORDS[@]}"; do
    IFS='|' read -r owner uuid state config_path <<< "${record}"
    printf '  owner=%s uuid=%s state=%s config=%s\n' "${owner}" "${uuid}" "${state}" "${config_path}"
  done
}

validate_core_state() {
  local quiet="${1:-0}"
  local expected_uid=""

  CORE_ERRORS=0
  refresh_state

  if [[ ! -f "${VAGRANT_USER_ENV_FILE}" ]]; then
    [[ "${quiet}" == "1" ]] || warn "Technical Vagrant user configuration is missing: ${VAGRANT_USER_ENV_FILE}"
    ((CORE_ERRORS += 1))
  fi

  if ! id "${RUN_USER}" >/dev/null 2>&1; then
    [[ "${quiet}" == "1" ]] || warn "Configured technical user does not exist: ${RUN_USER}"
    ((CORE_ERRORS += 1))
  else
    expected_uid="$(id -u "${RUN_USER}")"
    if [[ -z "${CREATOR_UID}" ]]; then
      [[ "${quiet}" == "1" ]] || warn "Vagrant creator UID is missing."
      ((CORE_ERRORS += 1))
    elif [[ "${CREATOR_UID}" != "${expected_uid}" ]]; then
      [[ "${quiet}" == "1" ]] || warn "Vagrant creator UID ${CREATOR_UID} does not match ${RUN_USER} UID ${expected_uid}."
      ((CORE_ERRORS += 1))
    fi
  fi

  if [[ -z "${MACHINE_UUID}" ]]; then
    [[ "${quiet}" == "1" ]] || warn "Vagrant machine UUID is missing."
    ((CORE_ERRORS += 1))
  elif ! record_for_run_user_uuid >/dev/null; then
    [[ "${quiet}" == "1" ]] || warn "Vagrant machine UUID ${MACHINE_UUID} is not registered for ${RUN_USER}."
    ((CORE_ERRORS += 1))
  fi

  if [[ "${#VM_RECORDS[@]}" -gt 1 ]]; then
    [[ "${quiet}" == "1" ]] || warn "Duplicate VirtualBox VMs named ${VM_NAME} were detected."
    ((CORE_ERRORS += 1))
  fi

  if [[ "${SERVICE_LOAD_STATE}" != "loaded" ]]; then
    [[ "${quiet}" == "1" ]] || warn "Host VM service is not installed: ${SERVICE_NAME}"
    ((CORE_ERRORS += 1))
  fi

  if [[ "${SERVICE_ENABLED_STATE}" != "enabled" ]]; then
    [[ "${quiet}" == "1" ]] || warn "Host VM service is not enabled: ${SERVICE_NAME} (${SERVICE_ENABLED_STATE})"
    ((CORE_ERRORS += 1))
  fi

  [[ "${CORE_ERRORS}" -eq 0 ]]
}

api_base_url() {
  local mode=""
  local host_ip=""
  local host_port=""
  local static_ip=""

  mode="$(read_env_value "${VAGRANT_ENV_FILE}" VM_NETWORK_MODE || true)"
  case "${mode:-nat}" in
    static)
      static_ip="$(read_env_value "${VAGRANT_ENV_FILE}" VM_STATIC_IP || true)"
      [[ -n "${static_ip}" ]] && printf 'http://%s:5000\n' "${static_ip}"
      ;;
    nat)
      host_ip="$(read_env_value "${VAGRANT_ENV_FILE}" HOST_APP_IP || true)"
      host_port="$(read_env_value "${VAGRANT_ENV_FILE}" HOST_APP_PORT || true)"
      [[ -z "${host_ip}" || "${host_ip}" == "0.0.0.0" ]] && host_ip="127.0.0.1"
      printf 'http://%s:%s\n' "${host_ip}" "${host_port:-5000}"
      ;;
  esac
}

show_status() {
  local errors=0
  local base_url=""

  validate_core_state 0 || errors="${CORE_ERRORS}"

  echo
  echo "Project root: ${PROJECT_ROOT}"
  echo "Interactive user: ${CURRENT_USER}"
  echo "Technical user: ${RUN_USER}"
  echo "Vagrant creator UID: ${CREATOR_UID:-missing}"
  echo "Vagrant machine UUID: ${MACHINE_UUID:-missing}"
  echo "Vagrant machine state: ${MACHINE_STATE}"
  echo "Service load state: ${SERVICE_LOAD_STATE}"
  echo "Service enabled state: ${SERVICE_ENABLED_STATE}"
  echo "Service active state: ${SERVICE_ACTIVE_STATE}"
  print_vm_records

  if [[ "${SERVICE_ACTIVE_STATE}" == "active" && "${MACHINE_STATE}" != "running" ]]; then
    warn "The service is active but the VM is not running."
    ((errors += 1))
  elif [[ "${SERVICE_ACTIVE_STATE}" != "active" && "${MACHINE_STATE}" == "running" ]]; then
    warn "The VM is running outside the active systemd service."
    ((errors += 1))
  fi

  if [[ "${MACHINE_STATE}" == "running" ]]; then
    base_url="$(api_base_url || true)"
    if [[ -n "${base_url}" ]] && command -v "${CURL_BIN}" >/dev/null 2>&1; then
      if "${CURL_BIN}" --fail --silent --show-error --max-time 5 "${base_url}/commands" >/dev/null; then
        echo "API health: reachable (${base_url})"
      else
        warn "API health: unreachable (${base_url})"
        ((errors += 1))
      fi
    fi
  fi

  [[ "${errors}" -eq 0 ]]
}

installation_artifacts_exist() {
  refresh_state
  [[ -d "${PROJECT_ROOT}/.vagrant" ]] && return 0
  [[ -f "${VAGRANT_USER_ENV_FILE}" ]] && return 0
  [[ -f "${VAGRANT_ENV_FILE}" ]] && return 0
  [[ "${SERVICE_LOAD_STATE}" != "not-found" ]] && return 0
  [[ "${#VM_RECORDS[@]}" -gt 0 ]] && return 0
  return 1
}

confirm_default_yes() {
  local prompt="$1"
  local answer=""

  [[ "${ASSUME_YES}" == "1" ]] && return 0
  [[ -t 0 ]] || return 1
  read -r -p "${prompt} [Y/n]: " answer
  case "${answer}" in
    ""|y|Y|yes|YES|Yes) return 0 ;;
    *) return 1 ;;
  esac
}

confirm_default_no() {
  local prompt="$1"
  local answer=""

  [[ "${ASSUME_YES}" == "1" ]] && return 0
  [[ -t 0 ]] || return 1
  read -r -p "${prompt} [y/N]: " answer
  case "${answer}" in
    y|Y|yes|YES|Yes) return 0 ;;
    *) return 1 ;;
  esac
}

require_normal_user() {
  [[ "${EUID}" -ne 0 ]] || fail "Run ./admin.sh as a normal user. The script requests sudo only when required."
}

remove_vm_record() {
  local record="$1"
  local owner=""
  local uuid=""
  local state=""
  local config_path=""
  local attempt=""

  IFS='|' read -r owner uuid state config_path <<< "${record}"
  ok "Removing ${VM_NAME}: owner=${owner} uuid=${uuid}"

  if [[ "${state}" == "running" || "${state}" == "paused" ]]; then
    warn "Requesting an ACPI shutdown for ${uuid}."
    run_as_user "${owner}" "${VBOXMANAGE_BIN}" controlvm "${uuid}" acpipowerbutton || true
    for attempt in {1..30}; do
      state="$(machine_info_value "${owner}" "${uuid}" VMState)"
      [[ "${state}" != "running" && "${state}" != "paused" ]] && break
      sleep 1
    done
  fi

  if [[ "${state}" == "running" || "${state}" == "paused" ]]; then
    confirm_default_no "The VM ${uuid} did not stop. Force power off?" || fail "VM removal cancelled: ${uuid}"
    run_as_user "${owner}" "${VBOXMANAGE_BIN}" controlvm "${uuid}" poweroff
  fi

  run_as_user "${owner}" "${VBOXMANAGE_BIN}" unregistervm "${uuid}" --delete
  if run_as_user "${owner}" "${VBOXMANAGE_BIN}" list vms 2>/dev/null | grep -Fq "{${uuid}}"; then
    fail "VirtualBox VM is still registered after removal: owner=${owner} uuid=${uuid}"
  fi
  ok "Removed VirtualBox VM ${uuid} owned by ${owner}"
}

safe_remove_runtime_state() {
  local vagrant_state="${PROJECT_ROOT}/.vagrant"

  [[ -n "${PROJECT_ROOT}" && "${PROJECT_ROOT}" != "/" ]] || fail "Unsafe project root: ${PROJECT_ROOT}"
  if [[ -e "${vagrant_state}" ]]; then
    [[ "${vagrant_state}" == "${PROJECT_ROOT}/.vagrant" ]] || fail "Unsafe Vagrant state path: ${vagrant_state}"
    run_root rm -rf -- "${vagrant_state}"
    ok "Removed project Vagrant state: ${vagrant_state}"
  fi

  run_root rm -f -- "${VAGRANT_ENV_FILE}"
  if [[ -d "${PROJECT_ROOT}/.deployment/host-smoke-venv" ]]; then
    run_root rm -rf -- "${PROJECT_ROOT}/.deployment/host-smoke-venv"
  fi
  rmdir "${PROJECT_ROOT}/.deployment" 2>/dev/null || true
}

uninstall_environment() {
  local already_confirmed="${1:-0}"
  local record=""
  local -a unprovision_args=()

  refresh_state
  echo "The following project VM environment will be removed:"
  echo "  service=${SERVICE_NAME}"
  echo "  Vagrant state=${PROJECT_ROOT}/.vagrant"
  print_vm_records
  echo "The project checkout and DATA_DIR will not be removed."

  if [[ "${already_confirmed}" != "1" ]]; then
    confirm_default_no "Remove this VM environment?" || fail "Uninstall cancelled."
  fi

  if [[ "${SERVICE_LOAD_STATE}" == "loaded" ]]; then
    run_root "${SYSTEMCTL_BIN}" stop "${SERVICE_NAME}" 2>/dev/null || warn "The service could not stop the VM cleanly; exact VM cleanup will continue."
  fi

  refresh_state
  for record in "${VM_RECORDS[@]:-}"; do
    remove_vm_record "${record}"
  done

  safe_remove_runtime_state

  if [[ -x "${HOST_UNPROVISIONER}" ]]; then
    unprovision_args=(
      bash "${HOST_UNPROVISIONER}"
      --run-user "${RUN_USER}"
      --service-name "${SERVICE_NAME}"
    )
    if [[ "${already_confirmed}" == "1" ]]; then
      unprovision_args+=(--keep-user --yes)
    fi
    run_root "${unprovision_args[@]}"
  else
    fail "Host unprovisioning script is missing or not executable: ${HOST_UNPROVISIONER}"
  fi

  ok "VM environment uninstall completed."
  ok "Project checkout kept: ${PROJECT_ROOT}"
  ok "Meteorological data were not modified."
}

install_environment() {
  local -a provision_args=()

  require_normal_user
  [[ -x "${HOST_PROVISIONER}" ]] || fail "Host provisioning script is missing or not executable: ${HOST_PROVISIONER}"
  [[ -x "${VM_DEPLOYER}" ]] || fail "VM deployment script is missing or not executable: ${VM_DEPLOYER}"

  if installation_artifacts_exist; then
    warn "An existing or partial VM environment was detected."
    show_status || true
    confirm_default_no "Remove the detected environment and perform a clean installation?" || fail "Installation cancelled."
    uninstall_environment 1
  else
    confirm_default_yes "Provision the host and install the VM environment?" || fail "Installation cancelled."
  fi

  provision_args=(
    bash "${HOST_PROVISIONER}"
    --run-user "${RUN_USER}"
    --shared-group "${SHARED_GROUP}"
    --install-autostart
    --service-name "${SERVICE_NAME}"
  )
  if [[ -n "${SHARED_DIR}" ]]; then
    provision_args+=(--shared-dir "${SHARED_DIR}")
  fi
  if [[ -n "${HOST_DATA_DIR:-}" ]]; then
    provision_args+=(--data-dir "${HOST_DATA_DIR}")
  fi

  ok "Provisioning the host. Sudo may request your password."
  run_root "${provision_args[@]}"

  ok "Deploying the VM as the configured technical user: ${RUN_USER}"
  bash "${VM_DEPLOYER}"

  ok "Synchronizing systemd state with the running VM."
  run_root "${SYSTEMCTL_BIN}" reset-failed "${SERVICE_NAME}" 2>/dev/null || true
  run_root "${SYSTEMCTL_BIN}" start "${SERVICE_NAME}"

  show_status || fail "Installation completed, but final state validation failed."
  ok "VM environment installation completed."
}

wait_for_machine_state() {
  local expected="$1"
  local elapsed=0
  local state=""

  while ((elapsed < CONTROL_TIMEOUT)); do
    state="$(machine_info_value "${RUN_USER}" "${MACHINE_UUID}" VMState)"
    case "${expected}" in
      running)
        [[ "${state}" == "running" ]] && return 0
        ;;
      stopped)
        [[ -z "${state}" || "${state}" == "poweroff" || "${state}" == "saved" || "${state}" == "aborted" ]] && return 0
        ;;
    esac
    sleep 2
    ((elapsed += 2))
  done
  return 1
}

require_valid_environment() {
  validate_core_state 0 || {
    print_vm_records
    fail "The VM environment is missing or inconsistent. Run Install VM environment."
  }
}

control_vm() {
  local action="$1"

  require_valid_environment
  case "${action}" in
    start)
      run_root "${SYSTEMCTL_BIN}" reset-failed "${SERVICE_NAME}" 2>/dev/null || true
      if [[ "${SERVICE_ACTIVE_STATE}" == "active" && "${MACHINE_STATE}" != "running" ]]; then
        warn "The service is active but the VM is stopped; restarting the service to recover consistent state."
        run_root "${SYSTEMCTL_BIN}" restart "${SERVICE_NAME}"
      else
        run_root "${SYSTEMCTL_BIN}" start "${SERVICE_NAME}"
      fi
      wait_for_machine_state running || fail "The VM did not reach the running state within ${CONTROL_TIMEOUT} seconds."
      ;;
    stop)
      if [[ "${SERVICE_ACTIVE_STATE}" != "active" && "${MACHINE_STATE}" == "running" ]]; then
        warn "The VM is running outside systemd control; attaching it to the service before stopping."
        run_root "${SYSTEMCTL_BIN}" start "${SERVICE_NAME}"
      fi
      run_root "${SYSTEMCTL_BIN}" stop "${SERVICE_NAME}"
      wait_for_machine_state stopped || fail "The VM did not stop within ${CONTROL_TIMEOUT} seconds."
      ;;
    restart)
      run_root "${SYSTEMCTL_BIN}" reset-failed "${SERVICE_NAME}" 2>/dev/null || true
      run_root "${SYSTEMCTL_BIN}" restart "${SERVICE_NAME}"
      wait_for_machine_state running || fail "The VM did not return to the running state within ${CONTROL_TIMEOUT} seconds."
      ;;
    *)
      fail "Unsupported VM control action: ${action}"
      ;;
  esac

  refresh_state
  ok "VM ${action} completed: state=${MACHINE_STATE}, service=${SERVICE_ACTIVE_STATE}"
}

update_application() {
  require_valid_environment
  control_vm start
  [[ -x "${APP_REINSTALLER}" ]] || fail "Application reinstall script is missing or not executable: ${APP_REINSTALLER}"
  bash "${APP_REINSTALLER}"
  if command -v git >/dev/null 2>&1 && git -C "${PROJECT_ROOT}" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    ok "Deployed checkout commit: $(git -C "${PROJECT_ROOT}" rev-parse HEAD)"
  fi
  ok "Application update completed without modifying the Git checkout."
}

main() {
  local command="${1:-}"
  [[ $# -le 1 ]] || fail "Only one command is accepted."
  [[ -f "${PROJECT_ROOT}/Vagrantfile" ]] || fail "Vagrantfile not found in project root: ${PROJECT_ROOT}"
  load_configured_run_user

  case "${command}" in
    install) install_environment ;;
    uninstall) uninstall_environment ;;
    update) update_application ;;
    status) show_status ;;
    start|stop|restart) control_vm "${command}" ;;
    -h|--help|help|"") usage ;;
    *) fail "Unknown VM environment command: ${command}" ;;
  esac
}

main "$@"
