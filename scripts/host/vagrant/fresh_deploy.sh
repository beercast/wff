#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
ASSUME_YES="${ASSUME_YES:-0}"
HOST_DEP_CHECK="${PROJECT_ROOT}/scripts/host/vagrant/check_dependencies.sh"
VAGRANT_ENV_FILE="${PROJECT_ROOT}/.deployment/vagrant.env"
VAGRANT_MACHINE_ID_FILE="${PROJECT_ROOT}/.vagrant/machines/default/virtualbox/id"
VAGRANT_RUNNER="${PROJECT_ROOT}/scripts/host/vagrant/run_vagrant_command.sh"
VAGRANT_USER_HELPER="${PROJECT_ROOT}/scripts/host/vagrant/vagrant_user.sh"
VIRTUALBOX_VM_NAME="meteo-vagrant"
VM_NETWORK_MODE="${VM_NETWORK_MODE:-}"

usage() {
  cat <<'USAGE'
Usage: scripts/host/vagrant/fresh_deploy.sh [options]

Destroy the existing Vagrant VM for this project, remove the local .vagrant
state directory, and run a new VirtualBox deployment from scratch.

Options:
  -y, --yes   Do not ask for confirmation.
  -h, --help  Show this help message.

Environment variables:
  HOST_DATA_DIR      Optional. If unset, deploy_virtualbox.sh asks for it or
                     reads it from .deployment/vagrant.env when compatible.
  VM_NETWORK_MODE    Optional. VM network mode: nat or static.
  HOST_APP_IP        Optional. NAT mode host IP for the forwarded app port.
  HOST_APP_PORT      Host port forwarded to guest port 5000. Default: 5000
  VM_STATIC_IP       Optional. Static VM IP used when VM_NETWORK_MODE=static.
  VM_STATIC_NETMASK  Optional. Static VM netmask.
  VM_STATIC_GATEWAY  Optional. Static VM gateway.
  VM_STATIC_DNS      Optional. Static VM DNS server.
  RUN_SMOKE_TESTS    Run host-side smoke tests after deployment. Default: 1
                     Set to 0 to skip.
  INSTALL_HOST_DEPS  Host dependency installation mode:
                       unset  ask interactively if something is missing
                       1      install missing host packages automatically
                       0      never install, fail if something is missing
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -y|--yes)
      ASSUME_YES=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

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

# shellcheck disable=SC1090
source "${VAGRANT_USER_HELPER}"

read_vagrant_vm_uuid() {
  local uuid=""

  [[ -f "${VAGRANT_MACHINE_ID_FILE}" ]] || return 1
  uuid="$(run_as_vagrant_user cat "${VAGRANT_MACHINE_ID_FILE}")"
  uuid="${uuid//[[:space:]]/}"
  uuid="${uuid#\{}"
  uuid="${uuid%\}}"

  [[ "${uuid}" =~ ^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$ ]] || return 1
  printf '%s\n' "${uuid}"
}

find_virtualbox_machine_by_name() {
  run_as_vagrant_user python3 - "${VIRTUALBOX_VM_NAME}" <<'PY'
from __future__ import annotations

import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


expected_name = sys.argv[1]
registry_dir = Path(
    os.environ.get("VBOX_USER_HOME", Path.home() / ".config" / "VirtualBox")
)
registry_path = registry_dir / "VirtualBox.xml"

if not registry_path.is_file():
    raise SystemExit(0)

root = ET.parse(registry_path).getroot()
matches: list[tuple[str, Path]] = []

for element in root.iter():
    if element.tag.rsplit("}", 1)[-1] != "MachineEntry":
        continue
    entry_uuid = element.attrib.get("uuid", "").strip("{}").lower()
    source = element.attrib.get("src", "")
    if not entry_uuid or not source:
        continue
    config_path = Path(source)
    if not config_path.is_absolute():
        config_path = registry_dir / config_path
    config_path = config_path.resolve(strict=False)
    if config_path.name != f"{expected_name}.vbox":
        continue
    if config_path.parent.name != expected_name:
        continue
    matches.append((entry_uuid, config_path))

if not matches:
    raise SystemExit(0)

if len(matches) != 1:
    raise SystemExit(
        f"Expected at most one VirtualBox registry entry for {expected_name}, "
        f"found {len(matches)}"
    )

machine_uuid, config_path = matches[0]
print(f"{machine_uuid}\t{config_path}")
PY
}

wait_for_vboxsvc_to_stop() {
  local attempt

  for attempt in {1..50}; do
    if ! run_as_vagrant_user pgrep -x VBoxSVC >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.1
  done

  return 1
}

recover_virtualbox_vm() {
  local uuid="$1"
  local config_path="$2"
  local vm_dir=""
  local running_vms=""
  local registered_vms=""

  [[ -n "${uuid}" ]] || fail "Cannot recover the failed VM destruction because its UUID was not available."
  [[ -n "${config_path}" ]] || fail "Cannot recover the failed VM destruction because its registered path was not available."

  vm_dir="$(dirname "${config_path}")"
  [[ "$(basename "${config_path}")" == "${VIRTUALBOX_VM_NAME}.vbox" ]] || fail "Unexpected VirtualBox configuration path: ${config_path}"
  [[ "$(basename "${vm_dir}")" == "${VIRTUALBOX_VM_NAME}" ]] || fail "Unexpected VirtualBox VM directory: ${vm_dir}"
  [[ "${vm_dir}" != "/" && "${vm_dir}" != "${HOME}" ]] || fail "Refusing to remove unsafe VirtualBox VM directory: ${vm_dir}"

  running_vms="$(run_as_vagrant_user VBoxManage list runningvms)" || fail "Could not list running VirtualBox VMs."
  if grep -Fq "{${uuid}}" <<< "${running_vms}"; then
    warn "The damaged VM is still running; forcing it to power off: ${uuid}"
    run_as_vagrant_user VBoxManage controlvm "${uuid}" poweroff || fail "Could not power off the damaged VM: ${uuid}"
    running_vms="$(run_as_vagrant_user VBoxManage list runningvms)" || fail "Could not verify running VirtualBox VMs."
  fi

  if [[ -n "${running_vms}" ]]; then
    printf '%s\n' "${running_vms}" >&2
    fail "Cannot restart VBoxSVC while other VirtualBox VMs are running. Stop them and retry."
  fi

  warn "Attempting scoped VirtualBox cleanup for ${VIRTUALBOX_VM_NAME} (${uuid})."
  run_as_vagrant_user pkill -x VBoxSVC >/dev/null 2>&1 || true
  wait_for_vboxsvc_to_stop || fail "VBoxSVC did not stop. Close VirtualBox and retry."

  registered_vms="$(run_as_vagrant_user VBoxManage list vms)" || fail "Could not list registered VirtualBox VMs."
  if grep -Fq "{${uuid}}" <<< "${registered_vms}"; then
    run_as_vagrant_user VBoxManage unregistervm "${uuid}" || fail "Could not unregister the damaged VM: ${uuid}"
  fi

  registered_vms="$(run_as_vagrant_user VBoxManage list vms)" || fail "Could not verify the VirtualBox VM registry."
  if grep -Fq "{${uuid}}" <<< "${registered_vms}"; then
    fail "The damaged VM is still registered after cleanup: ${uuid}"
  fi

  if run_as_vagrant_user test -e "${vm_dir}"; then
    run_as_vagrant_user rm -rf -- "${vm_dir}"
  fi
  run_as_vagrant_user test ! -e "${vm_dir}" || fail "Could not remove the damaged VM directory: ${vm_dir}"

  ok "Recovered damaged VirtualBox VM state: ${uuid}"
}

destroy_existing_vagrant_vm() {
  local state_uuid=""
  local registry_entry=""
  local registry_uuid=""
  local config_path=""

  state_uuid="$(read_vagrant_vm_uuid || true)"
  registry_entry="$(find_virtualbox_machine_by_name)" || fail "Could not inspect the VirtualBox registry for ${VIRTUALBOX_VM_NAME}."

  if [[ -n "${registry_entry}" ]]; then
    IFS=$'\t' read -r registry_uuid config_path <<< "${registry_entry}"
  fi

  if [[ -n "${state_uuid}" && -n "${registry_uuid}" && "${state_uuid,,}" != "${registry_uuid,,}" ]]; then
    fail "Vagrant state UUID ${state_uuid} does not match registered ${VIRTUALBOX_VM_NAME} UUID ${registry_uuid}."
  fi

  if [[ -z "${state_uuid}" && -n "${registry_uuid}" ]]; then
    warn "Found orphaned ${VIRTUALBOX_VM_NAME} without local Vagrant state."
    recover_virtualbox_vm "${registry_uuid}" "${config_path}"
    return 0
  fi

  if bash "${VAGRANT_RUNNER}" destroy -f; then
    return 0
  fi

  recover_virtualbox_vm "${state_uuid}" "${config_path}"
}

remove_vagrant_state_dir() {
  [[ -d "${PROJECT_ROOT}/.vagrant" ]] || return 0

  load_vagrant_run_user
  if vagrant_run_user_is_configured && [[ "$(id -un)" != "${VAGRANT_RUN_USER}" ]]; then
    ok "Removing local Vagrant state directory as ${VAGRANT_RUN_USER}"
    sudo -H -u "${VAGRANT_RUN_USER}" rm -rf "${PROJECT_ROOT}/.vagrant"
  else
    ok "Removing local Vagrant state directory"
    rm -rf "${PROJECT_ROOT}/.vagrant"
  fi
}

read_saved_value() {
  local key="$1"
  local line=""

  [[ -f "${VAGRANT_ENV_FILE}" ]] || return 1

  while IFS= read -r line || [[ -n "${line}" ]]; do
    [[ "${line}" == "${key}="* ]] || continue
    printf '%s\n' "${line#*=}"
    return 0
  done < "${VAGRANT_ENV_FILE}"

  return 1
}

saved_config_has_key() {
  local key="$1"
  [[ -f "${VAGRANT_ENV_FILE}" ]] || return 1
  grep -q "^${key}=" "${VAGRANT_ENV_FILE}"
}

confirm() {
  if [[ "${ASSUME_YES}" == "1" ]]; then
    return 0
  fi

  cat <<'WARNING'
This will destroy and recreate the Vagrant VM for this project.
The VM will be removed, then provisioned again from scratch.
WARNING
  read -r -p "Continue? [y/N]: " answer
  case "${answer}" in
    y|Y|yes|YES) return 0 ;;
    *) fail "Fresh deployment cancelled." ;;
  esac
}

ask_vm_network_mode() {
  local selected_mode=""

  if [[ -n "${VM_NETWORK_MODE}" ]]; then
    case "${VM_NETWORK_MODE}" in
      nat|static) return 0 ;;
      *) fail "Unsupported VM_NETWORK_MODE: ${VM_NETWORK_MODE}. Expected 'nat' or 'static'." ;;
    esac
  fi

  if [[ ! -t 0 ]]; then
    VM_NETWORK_MODE="nat"
    return 0
  fi

  cat <<'PROMPT'
How should the VM network be configured?

1) NAT with host port forwarding
2) Static VM network

PROMPT

  read -r -p "Select an option [1]: " selected_mode
  selected_mode="${selected_mode:-1}"

  case "${selected_mode}" in
    1)
      VM_NETWORK_MODE="nat"
      ;;
    2)
      VM_NETWORK_MODE="static"
      ;;
    *)
      fail "Invalid VM network mode option: ${selected_mode}"
      ;;
  esac
}

saved_config_is_compatible() {
  local saved_mode=""

  [[ -f "${VAGRANT_ENV_FILE}" ]] || return 1

  saved_mode="$(read_saved_value VM_NETWORK_MODE || true)"

  case "${VM_NETWORK_MODE}" in
    nat)
      # Backward compatibility: older saved configurations without
      # VM_NETWORK_MODE are considered NAT configurations.
      if [[ -z "${saved_mode}" || "${saved_mode}" == "nat" ]]; then
        saved_config_has_key HOST_DATA_DIR || return 1
        saved_config_has_key HOST_APP_PORT || return 1
        return 0
      fi
      return 1
      ;;
    static)
      [[ "${saved_mode}" == "static" ]] || return 1
      saved_config_has_key HOST_DATA_DIR || return 1
      saved_config_has_key VM_STATIC_IP || return 1
      saved_config_has_key VM_STATIC_NETMASK || return 1
      saved_config_has_key VM_STATIC_GATEWAY || return 1
      saved_config_has_key VM_STATIC_DNS || return 1
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

handle_saved_vagrant_env() {
  local answer=""
  local mode_label=""

  if [[ ! -f "${VAGRANT_ENV_FILE}" ]]; then
    return 0
  fi

  case "${VM_NETWORK_MODE}" in
    nat) mode_label="NAT with host port forwarding" ;;
    static) mode_label="Static VM network" ;;
    *) fail "Unsupported VM_NETWORK_MODE: ${VM_NETWORK_MODE}" ;;
  esac

  if ! saved_config_is_compatible; then
    ok "Saved Vagrant configuration is not compatible with selected mode: ${mode_label}"
    ok "Deleting saved Vagrant deployment configuration"
    rm -f "${VAGRANT_ENV_FILE}"
    return 0
  fi

  if [[ "${ASSUME_YES}" == "1" ]]; then
    ok "Reusing compatible saved Vagrant deployment configuration: ${VAGRANT_ENV_FILE}"
    return 0
  fi

  cat <<EOF_PROMPT
A compatible saved Vagrant deployment configuration was found for:
  ${mode_label}

Configuration file:
  ${VAGRANT_ENV_FILE}

How should the fresh deployment proceed?

1) Reuse the saved configuration for this mode
2) Delete the saved configuration and ask again

EOF_PROMPT

  read -r -p "Select an option [1]: " answer
  answer="${answer:-1}"

  case "${answer}" in
    1)
      ok "Reusing compatible saved Vagrant deployment configuration: ${VAGRANT_ENV_FILE}"
      ;;
    2)
      ok "Deleting saved Vagrant deployment configuration"
      rm -f "${VAGRANT_ENV_FILE}"
      ;;
    *)
      fail "Invalid saved configuration option: ${answer}"
      ;;
  esac
}

[[ -f "${PROJECT_ROOT}/Vagrantfile" ]] || fail "Vagrantfile not found in project root: ${PROJECT_ROOT}"
[[ -x "${HOST_DEP_CHECK}" ]] || fail "Host dependency check script not found or not executable: ${HOST_DEP_CHECK}"
[[ -x "${VAGRANT_RUNNER}" ]] || fail "Vagrant runner script not found or not executable: ${VAGRANT_RUNNER}"

bash "${HOST_DEP_CHECK}" --virtualbox --no-smoke-tests
confirm

cd "${PROJECT_ROOT}"

ok "Stopping existing VirtualBox VM before fresh deployment, if any"
bash "${VAGRANT_RUNNER}" halt || true

ok "Destroying existing Vagrant VM, if any"
destroy_existing_vagrant_vm

remove_vagrant_state_dir

ask_vm_network_mode
handle_saved_vagrant_env

ok "Running fresh VirtualBox deployment"
VM_NETWORK_MODE="${VM_NETWORK_MODE}" bash "${PROJECT_ROOT}/scripts/host/vagrant/deploy_virtualbox.sh"
