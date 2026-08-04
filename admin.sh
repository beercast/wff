#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOST_PROVISIONER="${PROJECT_ROOT}/scripts/host/provisioning/provision_host.sh"
HOST_UNPROVISIONER="${PROJECT_ROOT}/scripts/host/provisioning/unprovision_host.sh"
VM_ENVIRONMENT="${WFF_VM_ENVIRONMENT_SCRIPT:-${PROJECT_ROOT}/scripts/host/vagrant/vm_environment.sh}"

usage() {
  cat <<'USAGE'
Usage: ./admin.sh [target]

Targets:
  install|virtualbox Guided host provisioning and VM installation.
  uninstall          Remove the project VM and host provisioning.
  update             Reinstall the app from the current checkout inside the VM.
  status             Show systemd, Vagrant, VirtualBox, and API state.
  start              Start the VM through the host systemd service.
  stop               Stop the VM through the host systemd service.
  restart            Restart the VM through the host systemd service.
  host-provision     Prepare the host for shared VM management. Must be run with sudo.
  host-unprovision   Remove host provisioning artifacts. Must be run with sudo.
  local              Deploy on the current Debian/Ubuntu/Linux Mint machine.
  help               Show this help message.

Common VirtualBox variables:
  HOST_DATA_DIR      Host data directory mounted in the VM. Default: /wff.
                     The selected value is saved in .deployment/vagrant.env.
  GUEST_DATA_DIR     Directory where host data are mounted in the VM. Default: /dati
  HOST_APP_PORT      Host port forwarded to guest port 5000. Default: 5000
  HOST_APP_IP        Host IP where the forwarded app port is exposed in NAT mode.
                     Default: 127.0.0.1. Use 0.0.0.0 to listen on all host IPs.
  VM_NETWORK_MODE    VM network mode: nat or static. Default: static
  VM_BRIDGE_INTERFACE
                     Optional host network interface used by Vagrant public_network.
  VM_STATIC_IP       Static VM IP used when VM_NETWORK_MODE=static.
                     Default: 192.168.140.45
  VM_STATIC_NETMASK  Static VM netmask. Default: 255.255.255.0
  VM_STATIC_GATEWAY  Static VM gateway. Default: 192.168.140.1
  VM_STATIC_DNS      Static VM DNS server. Default: 192.168.110.11
  RUN_SMOKE_TESTS    Run host-side smoke tests after VM deployment. Default: 1
                     Set to 0 to skip.
  API_READY_TIMEOUT_SECONDS
                     Maximum wait for the API before smoke tests. Default: 60
  API_READY_POLL_INTERVAL
                     API readiness polling interval in seconds. Default: 1

Examples:
  ./admin.sh install
  ./admin.sh uninstall
  ./admin.sh update
  ./admin.sh status
  ./admin.sh start
  ./admin.sh stop
  ./admin.sh restart
  ./admin.sh local
USAGE
}

fail() {
  echo "[FAIL] $*" >&2
  exit 1
}

ok() {
  echo "[OK] $*"
}

run_vm_environment() {
  [[ -x "${VM_ENVIRONMENT}" ]] || fail "VM environment manager not found or not executable: ${VM_ENVIRONMENT}"
  bash "${VM_ENVIRONMENT}" "$@"
}

run_target() {
  local target="$1"
  shift || true

  case "${target}" in
    host-provision|provision-host)
      bash "${HOST_PROVISIONER}" "$@"
      ;;
    host-unprovision|unprovision-host|host-clean)
      bash "${HOST_UNPROVISIONER}" "$@"
      ;;
    local)
      [[ $# -eq 0 ]] || fail "Target ${target} does not accept extra arguments"
      bash "${PROJECT_ROOT}/scripts/app/deployment/deploy_local.sh"
      ;;
    install|virtualbox|vm|vm-fresh|fresh-vm|fresh)
      [[ $# -eq 0 ]] || fail "Target ${target} does not accept extra arguments"
      run_vm_environment install
      ;;
    uninstall|vm-uninstall)
      [[ $# -eq 0 ]] || fail "Target ${target} does not accept extra arguments"
      run_vm_environment uninstall
      ;;
    update|vm-update|vm-reinstall|reinstall-vm|reinstall)
      [[ $# -eq 0 ]] || fail "Target ${target} does not accept extra arguments"
      run_vm_environment update
      ;;
    status|vm-status)
      [[ $# -eq 0 ]] || fail "Target ${target} does not accept extra arguments"
      run_vm_environment status
      ;;
    vm-start|start-vm|start)
      [[ $# -eq 0 ]] || fail "Target ${target} does not accept extra arguments"
      run_vm_environment start
      ;;
    vm-stop|stop-vm|stop)
      [[ $# -eq 0 ]] || fail "Target ${target} does not accept extra arguments"
      run_vm_environment stop
      ;;
    vm-restart|restart-vm|restart)
      [[ $# -eq 0 ]] || fail "Target ${target} does not accept extra arguments"
      run_vm_environment restart
      ;;
    -h|--help|help)
      usage
      exit 0
      ;;
    *)
      fail "Unknown deployment target: ${target}"
      ;;
  esac
}

show_menu() {
  cat <<'MENU'
Meteo application administration
================================

Installation
------------
  1) Install VM environment
     Provision the host when required, then deploy the VM as the configured
     technical user. Existing state is inspected before any removal.

  2) Uninstall VM environment
     Remove the project VM and host provisioning. Keep the checkout and
     meteorological data.

  3) Update application
     Reinstall the current checkout inside the existing VM. Git is not modified.

VM control
----------
  4) Status
     Show systemd, Vagrant, VirtualBox, ownership, and API state.

  5) Start VM
     Start the VM through the host systemd service.

  6) Stop VM
     Stop the VM through the host systemd service.

  7) Restart VM
     Restart the VM through the host systemd service without provisioning.

Other
-----
  0) Exit

MENU
}

if [[ $# -ge 1 ]]; then
  run_target "$@"
  exit 0
fi

show_menu
read -r -p "Select an option: " selection

case "${selection}" in
  1) run_target install ;;
  2) run_target uninstall ;;
  3) run_target update ;;
  4) run_target status ;;
  5) run_target start ;;
  6) run_target stop ;;
  7) run_target restart ;;
  0|q|Q) exit 0 ;;
  *) fail "Invalid selection: ${selection}" ;;
esac
