# System Administration Guide

This guide explains how to install, update, operate, and remove the Meteo
application. It covers both supported deployment types:

- a VirtualBox VM managed by Vagrant and a host systemd service;
- a direct installation on a Debian-based Linux host.

Commands in this guide assume that the repository is located at
`/wff/meteo`. If it is installed elsewhere, use the actual project path.

## Administration command

Update the app:

```bash
cd /wff/meteo
git switch main
git pull origin main
```

Run the administration script from the project directory as a normal user:

```bash
cd /wff/meteo
./admin.sh
```

Do not run the complete script with `sudo`. VM installation and lifecycle
commands request `sudo` only for operations that require root privileges.

The interactive menu is:

```text
Meteo application administration
================================

Installation
------------
  1) Install VM environment
  2) Uninstall VM environment
  3) Update application

VM control
----------
  4) Status
  5) Start VM
  6) Stop VM
  7) Restart VM

Other
-----
  0) Exit
```

Every menu action also has a direct command:

| Action | Direct command |
| --- | --- |
| Install the VM environment | `./admin.sh install` |
| Uninstall the VM environment | `./admin.sh uninstall` |
| Update the application inside the VM | `./admin.sh update` |
| Show VM environment status | `./admin.sh status` |
| Start the VM | `./admin.sh start` |
| Stop the VM | `./admin.sh stop` |
| Restart the VM | `./admin.sh restart` |
| Install directly on the host | `./admin.sh local` |

The direct `local` command is not an interactive-menu option because it is a
separate deployment type: it installs the application on the host instead of
inside a VM.

## VirtualBox VM deployment

Use this deployment type when the application must run in a dedicated VM. The
host controls the VM through Vagrant, VirtualBox, and `meteo-vm.service`.

### Host requirements

The host must provide:

- a Debian-based Linux distribution;
- VirtualBox;
- Vagrant;
- Python 3 for host-side smoke tests;
- a normal administrator account with `sudo` access.

Do not create or operate the VM manually as a personal user. The installation
creates or configures the technical account `meteo-vm`, which owns the Vagrant
and VirtualBox state.

### First installation

From the project directory, run:

```bash
./admin.sh
```

Select:

```text
1) Install VM environment
```

The equivalent direct command is:

```bash
./admin.sh install
```

The installation performs these operations:

1. inspects existing Vagrant, VirtualBox, systemd, and ownership state;
2. asks for confirmation before removing any existing or partial environment;
3. provisions the host with the required technical user, group permissions,
   and systemd unit;
4. creates and provisions the VM as `meteo-vm`;
5. waits for the API to become reachable;
6. runs the host-side smoke-test suite;
7. attaches the running VM to `meteo-vm.service` and validates the final state.

The script requests the administrator's sudo password when required. The
administrator does not log in as `meteo-vm` and does not run the complete
installation as root.

If an existing or incomplete VM environment is detected, the script reports:

- the Vagrant creator UID;
- the configured technical-user UID;
- VM owners and UUIDs;
- VirtualBox configuration paths;
- VM and host service states.

Review these values before confirming a clean installation. The script does
not remove an existing VM without confirmation.

### Data directory and model layout

The default host data directory is:

```text
/wff
```

The installer displays this value at the prompt. Press Enter to accept it, or
enter a different absolute path. The host directory is mounted inside the VM
at `/dati` by default.

With the default host data directory, model files must use this layout on the
host:

```text
/wff/{model}/model.json
/wff/{model}/data/mdata/{timestamp}.dat
```

The application sees the same files inside the VM as:

```text
/dati/{model}/model.json
/dati/{model}/data/mdata/{timestamp}.dat
```

For example:

```text
/wff/wrf/model.json
/wff/wrf/data/mdata/2026011600.dat
/wff/gfs/model.json
/wff/gfs/data/mdata/2026072200.dat
```

Every model requires a valid `model.json` capability manifest. The repository
contains initial manifests for WRF and GFS:

```text
model-configs/wrf/model.json
model-configs/gfs/model.json
```

Copy each manifest into the corresponding model directory before using that
model. A directory without a valid manifest or `data/mdata` directory is not
offered as an available model.

The WRF manifest enables all currently supported atmospheric operations. The
GFS manifest excludes `rain` because the required rain field is not available
for that model.

When `/wff` is used as the data root and the project is stored in `/wff/meteo`,
the application may log that `/dati/meteo` is not a valid model directory. This
message is expected: the project directory is inspected and ignored because it
does not have the required model-data structure.

### VM network configuration

The installer supports two network modes:

1. NAT with host port forwarding;
2. a static VM network.

The default is `Static VM network`. Press Enter at the network prompt to select
it.

Default static-network values are:

| Setting | Default |
| --- | --- |
| VM IP | `192.168.140.45` |
| Netmask | `255.255.255.0` |
| Gateway | `192.168.140.1` |
| DNS server | `192.168.110.11` |
| Host bridge interface | Automatic selection or Vagrant prompt |

With these defaults, the API URL is:

```text
http://192.168.140.45:5000
```

To select NAT explicitly and expose guest port 5000 as host port 5001:

```bash
HOST_DATA_DIR=/wff \
VM_NETWORK_MODE=nat \
HOST_APP_PORT=5001 \
./admin.sh install
```

The corresponding API URL is:

```text
http://127.0.0.1:5001
```

Configuration can be supplied through these environment variables:

```text
HOST_DATA_DIR
GUEST_DATA_DIR
HOST_APP_PORT
HOST_APP_IP
VM_NETWORK_MODE
VM_BRIDGE_INTERFACE
VM_STATIC_IP
VM_STATIC_NETMASK
VM_STATIC_GATEWAY
VM_STATIC_DNS
RUN_SMOKE_TESTS
API_READY_TIMEOUT_SECONDS
API_READY_POLL_INTERVAL
```

Explicit environment variables take precedence over values saved in
`.deployment/vagrant.env`. Saved values take precedence over built-in defaults.

### Smoke tests and API readiness

VM installation runs host-side smoke tests by default. Before starting the
suite, the deployment polls the API `/commands` endpoint until it returns HTTP
200. This prevents the tests from starting while Flask is still opening its
listening port.

The default readiness settings are:

- timeout: 60 seconds;
- polling interval: 1 second.

Override them when the VM requires more startup time:

```bash
API_READY_TIMEOUT_SECONDS=120 \
API_READY_POLL_INTERVAL=2 \
./admin.sh install
```

If the timeout expires, installation reports the readiness URL and the last
connection error or HTTP status. The complete smoke-test suite is not started.

Disable smoke tests only when required for diagnosis:

```bash
RUN_SMOKE_TESTS=0 ./admin.sh install
```

Run them manually against a reachable API with:

```bash
BASE_URL=http://192.168.140.45:5000 python3 scripts/smoke_tests.py
```

## Updating the application in the VM

Updating consists of two separate operations:

1. update the Git checkout on the host;
2. reinstall that checkout inside the existing VM.

The administration script does not download source code and does not execute
Git commands. Run the following commands as the normal administrator user:

```bash
cd /wff/meteo
git status
git switch main
git pull origin main
./admin.sh
```

Before `git pull origin main`, verify that `git status` does not report local
changes that must be committed, preserved, or reviewed. Do not discard local
changes automatically.

After `./admin.sh` opens the menu, select:

```text
3) Update application
```

The non-interactive equivalent is:

```bash
cd /wff/meteo
git switch main
git pull origin main
./admin.sh update
```

`Update application` performs these operations:

1. validates VM ownership and installation state;
2. starts the VM through `meteo-vm.service` if necessary;
3. reinstalls the application from `/wff/meteo` inside the VM;
4. restarts `meteo-app.service` and `meteo-worker.service` in the guest;
5. runs the host-side smoke-test suite;
6. reports the deployed Git commit.

It does not recreate the VM, reprovision the operating system, or modify the
host Git checkout.

## VM lifecycle management

Use the administration commands rather than direct `vagrant` or `VBoxManage`
commands. This keeps the VM state synchronized with the host systemd service.

### Check status

Select menu option 4 or run:

```bash
./admin.sh status
```

This read-only command reports:

- the project and interactive user;
- the technical user and Vagrant creator UID;
- the Vagrant VM UUID and state;
- VirtualBox registrations, owners, UUIDs, and configuration paths;
- duplicate VMs with the configured name;
- `meteo-vm.service` load, enablement, and activity states;
- API reachability when the VM is running.

A non-zero exit status indicates missing or inconsistent installation state.

### Start the VM

Select menu option 5 or run:

```bash
./admin.sh start
```

The command starts `meteo-vm.service` and waits for the VM to reach the running
state. If the VM is already running outside systemd control, the command
attaches it to the host service without provisioning it again.

### Stop the VM

Select menu option 6 or run:

```bash
./admin.sh stop
```

The command stops `meteo-vm.service` and waits for the VM to halt. Running the
command when the VM is already stopped is safe.

### Restart the VM

Select menu option 7 or run:

```bash
./admin.sh restart
```

The command restarts the VM through `meteo-vm.service`. It does not reprovision
the VM or reinstall the application.

### Automatic start at host boot

Installation enables `meteo-vm.service`. At host boot, systemd runs Vagrant as
`meteo-vm` from the project directory and starts the existing VM without
provisioning it again.

Verify the host service with:

```bash
sudo systemctl is-enabled meteo-vm.service
sudo systemctl status meteo-vm.service --no-pager -l
```

## Uninstalling the VM environment

Select menu option 2 or run:

```bash
./admin.sh uninstall
```

The script displays the exact VM owners, UUIDs, states, and configuration paths
before asking for confirmation. It removes only the project VM environment:

- `meteo-vm.service`;
- matching `meteo-vagrant` VirtualBox registrations and disks;
- project `.vagrant` state;
- host deployment and provisioning state.

Removal of the technical user `meteo-vm` and its home directory requires a
separate confirmation. The user is not removed while it owns a registered VM
or running process.

Uninstall does not remove:

- the Git checkout at `/wff/meteo`;
- meteorological data under `HOST_DATA_DIR`;
- unrelated VirtualBox VMs;
- unrelated services, users, or files.

## Privileges for shared administrators

Every administrator uses their personal Linux account to run `./admin.sh`.
Vagrant and VirtualBox commands are executed internally as `meteo-vm`, ensuring
that all administrators operate the same VM registration.

There is no hardcoded personal administrator account.

Check a user's account and groups with:

```bash
getent passwd USERNAME
id USERNAME
getent group sviluppo
```

An administrator with sufficient privileges can inspect another user's sudo
authorization with:

```bash
sudo -l -U USERNAME
```

From the user's own session, verify that commands can be run as `meteo-vm`:

```bash
sudo -H -u meteo-vm env id
sudo -H -u meteo-vm env vagrant --version
```

Membership in the shared `sviluppo` group grants project file access. It does
not grant sudo privileges; sudo authorization is managed separately by the
host operating system.

## Direct installation on the host

Use this deployment type only when the application must run directly on a
Debian, Ubuntu, or Linux Mint machine instead of inside a VM.

Run:

```bash
cd /wff/meteo
./admin.sh local
```

This command installs system packages, creates the application environment,
installs and enables the application systemd units, and starts the services.

The host services are:

```text
meteo-app.service
meteo-worker.service
redis-server.service
```

Useful commands are:

```bash
systemctl status meteo-app meteo-worker redis-server
sudo systemctl restart meteo-app meteo-worker
sudo systemctl stop meteo-app meteo-worker
journalctl -u meteo-app -n 100 --no-pager
journalctl -u meteo-worker -n 100 --no-pager
```

To remove a direct host installation while keeping runtime data and installed
system dependencies:

```bash
sudo scripts/app/deployment/uninstall_native_linux.sh --yes
```

On a disposable test host, runtime data and packages installed by the local
deployment can also be removed:

```bash
sudo scripts/app/deployment/uninstall_native_linux.sh \
  --yes \
  --remove-runtime-data \
  --remove-system-deps
```

Do not remove Redis data or packages on a host where other applications use
Redis.

## Troubleshooting

### VM status is inconsistent

Run:

```bash
./admin.sh status
```

Do not create another VM manually. If the command reports a creator-UID
mismatch or duplicate `meteo-vagrant` registrations, run `./admin.sh install`,
review the reported owners and UUIDs, and confirm a clean installation only
after verifying the listed targets.

### The VM is running but the host service is inactive

Synchronize the running VM with systemd:

```bash
./admin.sh start
./admin.sh status
```

The final status should report both a running VM and an active host service.

### The API is not reachable after VM installation

Check host state first:

```bash
./admin.sh status
```

Then inspect services inside the VM:

```bash
bash scripts/host/vagrant/run_vagrant_command.sh ssh -c \
  'sudo systemctl status meteo-app.service meteo-worker.service redis-server.service --no-pager -l'

bash scripts/host/vagrant/run_vagrant_command.sh ssh -c \
  'sudo journalctl -u meteo-app.service -u meteo-worker.service -b --no-pager -n 150'
```

Verify the listening port inside the VM:

```bash
bash scripts/host/vagrant/run_vagrant_command.sh ssh -c \
  'sudo ss -lntp | grep -E "State|:5000"'
```

For a static network, also verify that the host can reach the configured
`VM_STATIC_IP`. For NAT, verify `HOST_APP_IP` and `HOST_APP_PORT` in
`.deployment/vagrant.env`.

### Installation stops at the API readiness check

The readiness failure reports the URL and the last connection or HTTP result.
Inspect the guest application services and logs using the commands above. If
the services are healthy but require more than 60 seconds to start, retry with
a larger timeout:

```bash
API_READY_TIMEOUT_SECONDS=120 ./admin.sh install
```

Do not disable smoke tests until the service failure has been investigated.

### Jobs remain queued

The RQ worker is not processing the queue or cannot reach Redis. Inspect the
guest services with:

```bash
bash scripts/host/vagrant/run_vagrant_command.sh ssh -c \
  'sudo systemctl status meteo-worker.service redis-server.service --no-pager -l'

bash scripts/host/vagrant/run_vagrant_command.sh ssh -c \
  'sudo journalctl -u meteo-worker.service -b --no-pager -n 100'
```

### Technical-user removal reports running `VBoxSVC`

`VBoxManage list vms` can briefly start a `VBoxSVC --auto-shutdown` process for
`meteo-vm`. Wait several seconds without running another `VBoxManage` command,
then check:

```bash
sudo pgrep -a -u meteo-vm
```

When no processes are listed, run `./admin.sh uninstall` again to complete the
technical-user removal.

### The API is not reachable after direct host installation

Inspect the local services and logs:

```bash
systemctl status meteo-app meteo-worker redis-server
journalctl -u meteo-app -n 100 --no-pager
journalctl -u meteo-worker -n 100 --no-pager
```
