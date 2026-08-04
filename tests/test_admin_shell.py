from __future__ import annotations

import os
from pathlib import Path
import subprocess

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ADMIN_SCRIPT = PROJECT_ROOT / "admin.sh"
VM_ENVIRONMENT_SCRIPT = (
    PROJECT_ROOT / "scripts" / "host" / "vagrant" / "vm_environment.sh"
)
TEST_UUID = "11111111-2222-3333-4444-555555555555"
SECOND_UUID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def _make_executable(path: Path, content: str) -> None:
    path.write_text(content)
    path.chmod(0o755)


def _run(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        env=merged_env,
        input=input_text,
        capture_output=True,
        text=True,
        check=False,
    )


def test_admin_menu_separates_installation_and_vm_control() -> None:
    result = _run(["bash", str(ADMIN_SCRIPT)], input_text="0\n")

    assert result.returncode == 0
    assert "Installation" in result.stdout
    assert "1) Install VM environment" in result.stdout
    assert "2) Uninstall VM environment" in result.stdout
    assert "3) Update application" in result.stdout
    assert "VM control" in result.stdout
    assert "4) Status" in result.stdout
    assert "5) Start VM" in result.stdout
    assert "6) Stop VM" in result.stdout
    assert "7) Restart VM" in result.stdout


def test_admin_help_documents_vm_installation_defaults() -> None:
    result = _run(["bash", str(ADMIN_SCRIPT), "help"])

    assert result.returncode == 0
    assert (
        "HOST_DATA_DIR      Host data directory mounted in the VM. Default: /wff."
        in result.stdout
    )
    assert (
        "VM_NETWORK_MODE    VM network mode: nat or static. Default: static"
        in result.stdout
    )


def test_virtualbox_deployment_prompts_use_requested_defaults() -> None:
    deploy_script = (
        PROJECT_ROOT / "scripts" / "host" / "vagrant" / "deploy_virtualbox.sh"
    ).read_text()

    assert 'read -r -p "Host data directory to mount in the VM [/wff]: "' in deploy_script
    assert 'HOST_DATA_DIR="${HOST_DATA_DIR:-/wff}"' in deploy_script
    assert 'read -r -p "Select an option [2]: "' in deploy_script
    assert 'selected_mode="${selected_mode:-2}"' in deploy_script


@pytest.mark.parametrize(
    ("target", "expected_command"),
    [
        ("install", "install"),
        ("uninstall", "uninstall"),
        ("update", "update"),
        ("status", "status"),
        ("start", "start"),
        ("stop", "stop"),
        ("restart", "restart"),
        ("virtualbox", "install"),
        ("vm-reinstall", "update"),
    ],
)
def test_admin_direct_targets_delegate_to_vm_manager(
    tmp_path: Path, target: str, expected_command: str
) -> None:
    log_path = tmp_path / "calls.log"
    fake_manager = tmp_path / "vm-manager"
    _make_executable(
        fake_manager,
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'printf \'%s\\n\' "$1" > "$FAKE_LOG"\n',
    )

    result = _run(
        ["bash", str(ADMIN_SCRIPT), target],
        env={
            "WFF_VM_ENVIRONMENT_SCRIPT": str(fake_manager),
            "FAKE_LOG": str(log_path),
        },
    )

    assert result.returncode == 0, result.stderr
    assert log_path.read_text().strip() == expected_command


def _create_fake_vm_environment(
    tmp_path: Path, *, creator_uid: int | None = None, duplicate: bool = False
) -> tuple[dict[str, str], Path, Path]:
    project_root = tmp_path / "project"
    deployment_dir = project_root / ".deployment"
    machine_dir = project_root / ".vagrant/machines/default/virtualbox"
    data_dir = project_root / "external-data"
    bin_dir = tmp_path / "bin"
    service_state = tmp_path / "service-state"
    vm_state = tmp_path / "vm-state"
    vm_registry_state = tmp_path / "vm-registry-state"
    command_log = tmp_path / "commands.log"

    deployment_dir.mkdir(parents=True)
    machine_dir.mkdir(parents=True)
    data_dir.mkdir()
    bin_dir.mkdir()
    (project_root / "Vagrantfile").write_text("# test Vagrantfile\n")
    (project_root / "admin.sh").write_text("#!/usr/bin/env bash\n")

    current_user = subprocess.run(
        ["id", "-un"], capture_output=True, text=True, check=True
    ).stdout.strip()
    current_uid = os.getuid()
    selected_creator_uid = current_uid if creator_uid is None else creator_uid
    (deployment_dir / "host-vagrant-user.env").write_text(
        f"VAGRANT_RUN_USER={current_user}\n"
    )
    (deployment_dir / "vagrant.env").write_text(
        f"HOST_DATA_DIR={data_dir}\n"
        "GUEST_DATA_DIR=/dati\n"
        "HOST_APP_IP=127.0.0.1\n"
        "HOST_APP_PORT=5000\n"
        "VM_NETWORK_MODE=nat\n"
    )
    (machine_dir / "creator_uid").write_text(str(selected_creator_uid))
    (machine_dir / "id").write_text(TEST_UUID)
    service_state.write_text("active")
    vm_state.write_text("running")
    registry_lines = [f'"meteo-vagrant" {{{TEST_UUID}}}']
    if duplicate:
        registry_lines.append(f'"meteo-vagrant" {{{SECOND_UUID}}}')
    vm_registry_state.write_text("\n".join(registry_lines) + "\n")

    fake_vbox = bin_dir / "VBoxManage"
    vbox_script = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "printf 'VBoxManage %s\\n' \"$*\" >> \"$COMMAND_LOG\"\n"
        "case \"$1\" in\n"
        "  list)\n"
        "    cat \"$VM_REGISTRY_STATE_FILE\"\n"
        "    ;;\n"
        "  showvminfo)\n"
        "    printf 'VMState=\"%s\"\\n' \"$(<\"$VM_STATE_FILE\")\"\n"
        "    printf 'CfgFile=\"%s\"\\n' \"$TEST_VM_CONFIG\"\n"
        "    ;;\n"
        "  controlvm)\n"
        "    [[ \"${3:-}\" == \"poweroff\" ]] && printf 'poweroff' > \"$VM_STATE_FILE\"\n"
        "    ;;\n"
        "  unregistervm)\n"
        "    grep -Fv \"{$2}\" \"$VM_REGISTRY_STATE_FILE\" > \"$VM_REGISTRY_STATE_FILE.tmp\" || true\n"
        "    mv \"$VM_REGISTRY_STATE_FILE.tmp\" \"$VM_REGISTRY_STATE_FILE\"\n"
        "    ;;\n"
        "esac\n"
    )
    _make_executable(
        fake_vbox,
        vbox_script,
    )

    fake_systemctl = bin_dir / "systemctl"
    _make_executable(
        fake_systemctl,
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "printf 'systemctl %s\\n' \"$*\" >> \"$COMMAND_LOG\"\n"
        "case \"$1\" in\n"
        "  show) printf 'loaded\\n' ;;\n"
        "  is-enabled) printf 'enabled\\n' ;;\n"
        "  is-active) cat \"$SERVICE_STATE_FILE\" ;;\n"
        "  start)\n"
        "    printf 'active' > \"$SERVICE_STATE_FILE\"\n"
        "    printf 'running' > \"$VM_STATE_FILE\"\n"
        "    ;;\n"
        "  stop)\n"
        "    printf 'inactive' > \"$SERVICE_STATE_FILE\"\n"
        "    printf 'poweroff' > \"$VM_STATE_FILE\"\n"
        "    ;;\n"
        "  restart)\n"
        "    printf 'active' > \"$SERVICE_STATE_FILE\"\n"
        "    printf 'running' > \"$VM_STATE_FILE\"\n"
        "    ;;\n"
        "  reset-failed) ;;\n"
        "esac\n",
    )

    fake_curl = bin_dir / "curl"
    _make_executable(fake_curl, "#!/usr/bin/env bash\nexit 0\n")
    fake_unprovision = tmp_path / "unprovision"
    _make_executable(
        fake_unprovision,
        "#!/usr/bin/env bash\n"
        "printf 'unprovision %s\\n' \"$*\" >> \"$COMMAND_LOG\"\n",
    )

    env = {
        "WFF_PROJECT_ROOT": str(project_root),
        "WFF_HOST_UNPROVISIONER": str(fake_unprovision),
        "SYSTEMCTL_BIN": str(fake_systemctl),
        "VBOXMANAGE_BIN": str(fake_vbox),
        "CURL_BIN": str(fake_curl),
        "SERVICE_STATE_FILE": str(service_state),
        "VM_STATE_FILE": str(vm_state),
        "VM_REGISTRY_STATE_FILE": str(vm_registry_state),
        "COMMAND_LOG": str(command_log),
        "TEST_VM_CONFIG": str(tmp_path / "meteo-vagrant.vbox"),
        "ASSUME_YES": "1",
        "VM_CONTROL_TIMEOUT": "2",
    }
    return env, project_root, command_log


def test_vm_status_accepts_a_consistent_environment(tmp_path: Path) -> None:
    env, _, _ = _create_fake_vm_environment(tmp_path)

    result = _run(["bash", str(VM_ENVIRONMENT_SCRIPT), "status"], env=env)

    assert result.returncode == 0, result.stderr
    assert "Vagrant machine state: running" in result.stdout
    assert "Service active state: active" in result.stdout
    assert "API health: reachable" in result.stdout


def test_vm_status_rejects_creator_uid_mismatch(tmp_path: Path) -> None:
    env, _, _ = _create_fake_vm_environment(tmp_path, creator_uid=99999)

    result = _run(["bash", str(VM_ENVIRONMENT_SCRIPT), "status"], env=env)

    assert result.returncode != 0
    assert "does not match" in result.stderr


def test_vm_status_detects_duplicate_named_vms(tmp_path: Path) -> None:
    env, _, _ = _create_fake_vm_environment(tmp_path, duplicate=True)

    result = _run(["bash", str(VM_ENVIRONMENT_SCRIPT), "status"], env=env)

    assert result.returncode != 0
    assert "Duplicate VirtualBox VMs" in result.stderr


@pytest.mark.parametrize(
    ("action", "expected_state", "expected_service"),
    [
        ("start", "running", "active"),
        ("stop", "poweroff", "inactive"),
        ("restart", "running", "active"),
    ],
)
def test_vm_control_uses_systemd(
    tmp_path: Path, action: str, expected_state: str, expected_service: str
) -> None:
    env, _, command_log = _create_fake_vm_environment(tmp_path)

    result = _run(["bash", str(VM_ENVIRONMENT_SCRIPT), action], env=env)

    assert result.returncode == 0, result.stderr
    commands = command_log.read_text()
    assert f"systemctl {action}" in commands
    assert f"state={expected_state}" in result.stdout
    assert f"service={expected_service}" in result.stdout


def test_uninstall_removes_vm_state_but_keeps_checkout_and_data(
    tmp_path: Path,
) -> None:
    env, project_root, command_log = _create_fake_vm_environment(tmp_path)
    data_dir = project_root / "external-data"

    result = _run(
        ["bash", str(VM_ENVIRONMENT_SCRIPT), "uninstall"], env=env
    )

    assert result.returncode == 0, result.stderr
    assert project_root.is_dir()
    assert (project_root / "Vagrantfile").is_file()
    assert data_dir.is_dir()
    assert not (project_root / ".vagrant").exists()
    commands = command_log.read_text()
    assert f"unregistervm {TEST_UUID} --delete" in commands
    assert "unprovision" in commands


def test_update_workflow_contains_no_git_network_or_merge_commands() -> None:
    content = VM_ENVIRONMENT_SCRIPT.read_text()

    forbidden = ("git fetch", "git pull", "git merge", "git switch")
    for command in forbidden:
        assert command not in content
