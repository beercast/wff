# System Administration Guide

This guide is for system administrators who need to install and operate the
application.

There are two installation scenarios:

1. VirtualBox / Vagrant installation;
2. local machine installation.

The main entrypoint is:

```bash
./admin.sh
```

## Deployment menu

Run the administration menu as your normal user:

```bash
./admin.sh
```

Do not run the entire script through `sudo`. The guided workflows request
`sudo` internally only for host provisioning and systemd operations.

The interactive VM menu separates installation from lifecycle control:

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

The local installation workflow remains available in direct mode:

```bash
./admin.sh local
```

## VirtualBox / Vagrant installation

Use the VirtualBox / Vagrant installation when the application must run inside a
VirtualBox VM managed through Vagrant.

Required host tools:

- VirtualBox;
- Vagrant;
- Python 3 for host-side smoke tests.

### Install VM environment

Select option 1 from `./admin.sh`, or use direct mode:

```bash
./admin.sh install
```

This is the only required first-installation command. It performs the operations
in the correct order:

1. inspect existing host, Vagrant, VirtualBox, and systemd state;
2. ask for confirmation;
3. provision the host through `sudo`;
4. return to the normal user context;
5. deploy the VM as the technical user, normally `meteo-vm`;
6. enable and activate `meteo-vm.service`;
7. validate ownership and runtime state;
8. run smoke tests.

The administrator does not log in as `meteo-vm`. The script switches to that
account only for Vagrant and VirtualBox operations.

If existing or partial state is found, the installer reports the Vagrant creator
UID, configured technical-user UID, VM UUIDs, owners, and systemd state. It asks
before removing anything. Installation never performs an unconditional cleanup.

If a VM was created before host provisioning, its creator UID will not match
`meteo-vm`. Select the clean reinstall when prompted. The installer also detects
same-name VM registrations belonging to the interactive and technical users.

The deployment asks for the host data directory. Example:

```text
/home/meteo/data
```

The selected host data directory is mounted inside the VM. By default, the guest
mount point is:

```text
/dati
```

The mounted directory is the application `DATA_DIR` root. Model data must use
this layout:

```text
/dati/{model}/model.json
/dati/{model}/data/mdata/{timestamp}.dat
```

Every model requires a valid `model.json` capability manifest. Ready-to-use
manifests for the initial WRF and GFS models are provided in:

```text
model-configs/wrf/model.json
model-configs/gfs/model.json
```

Copy each file to the corresponding model directory in the host data directory
before deploying. For a host data directory at `/home/meteo/data`:

```bash
cp model-configs/wrf/model.json /home/meteo/data/wrf/model.json
cp model-configs/gfs/model.json /home/meteo/data/gfs/model.json
```

A model directory without a valid manifest is ignored by the application. The
manifest is an allowlist: WRF supports all current atmospheric operations,
while GFS does not support `rain`.

In NAT mode, the API is exposed through host port forwarding. The default URL is:

```text
http://127.0.0.1:5000
```

### Uninstall VM environment

Select option 2, or use:

```bash
./admin.sh uninstall
```

The workflow lists every destructive target and asks for confirmation. It
removes only project-owned VM environment artifacts:

- `meteo-vm.service`;
- exact `meteo-vagrant` registrations identified by owner and UUID;
- their VirtualBox disks after confirmation;
- project `.vagrant` state;
- host provisioning state under `.deployment`.

The technical user is removed only after a separate confirmation, and only when
it owns no remaining VirtualBox VMs or processes.

Uninstall never removes:

- the Git checkout;
- `DATA_DIR` or meteorological data;
- unrelated VirtualBox VMs;
- unrelated services, users, or files.

### Update application

Update the Git checkout manually, then select option 3 or run:

```bash
./admin.sh update
```

This operation verifies the existing VM ownership, starts the VM through
systemd when required, reinstalls the application from the current checkout,
restarts the application services, and runs smoke tests.

It does not run `git fetch`, `git pull`, `git merge`, `git switch`, or modify the
working tree. The deployed local commit is reported when the checkout is a Git
repository.

## VM control

After installation, use the host systemd service for all VM lifecycle actions.
This keeps systemd state consistent with the real VirtualBox state.

### Status

```bash
./admin.sh status
```

Status is read-only and displays:

- project root and interactive user;
- technical user and UID;
- stored Vagrant creator UID and VM UUID;
- VirtualBox registration, owner, configuration path, and VM state;
- duplicate same-name VMs;
- systemd loaded, enabled, and active state;
- API reachability when the VM is running.

It exits with a non-zero status when the installation is inconsistent.

### Start VM

Select option 5, or run:

```bash
./admin.sh start
```

The command validates the installation, starts `meteo-vm.service`, and waits for
the VM to reach the running state.

### Stop VM

Select option 6, or run:

```bash
./admin.sh stop
```

The command stops `meteo-vm.service` and waits for the VM to halt. It is
idempotent when the VM is already stopped.

### Restart VM

Select option 7, or run:

```bash
./admin.sh restart
```

The command restarts the VM through `meteo-vm.service`. It does not reprovision
the VM or reinstall the application.

## Privileges and shared administration

The installation uses a stable technical user, normally `meteo-vm`, so every
authorized administrator manages the same VirtualBox registration. There is no
hardcoded personal administrator account.

```bash
sudo -l -U USERNAME
```

An authorized administrator must be able to run commands as `meteo-vm`. A
direct verification from that user's session is:

```bash
sudo -H -u meteo-vm env id
sudo -H -u meteo-vm env vagrant --version
```

The shared project group defaults to:

```text
sviluppo
```

Group membership grants project file access but does not itself grant sudo
authorization. Host sudo policy remains under the system administrator's
control.

## VM network configuration

The VirtualBox deployment supports NAT and static network modes.

Common variables:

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
```

For a new deployment, the default host data directory is `/wff` and the
default VM network mode is `static`. Previously saved values and explicitly
provided environment variables take precedence over these defaults.

Example NAT deployment with a custom host port:

```bash
HOST_DATA_DIR=/home/meteo/data HOST_APP_PORT=5001 ./admin.sh install
```

The API is then reachable at:

```text
http://127.0.0.1:5001
```

Example static network deployment:

```bash
HOST_DATA_DIR=/home/meteo/data \
VM_NETWORK_MODE=static \
VM_STATIC_IP=192.168.140.45 \
./admin.sh install
```

With the static network example above, the API is reachable at:

```text
http://192.168.140.45:5000
```

## Smoke tests

VM deployment and VM app reinstall run host-side smoke tests by default.

During a new VM installation, deployment polls the API `/commands` endpoint
before starting the complete smoke-test suite. The suite starts only after the
endpoint returns HTTP 200. The readiness timeout defaults to 60 seconds and the
polling interval defaults to one second. They can be changed with:

```bash
API_READY_TIMEOUT_SECONDS=120 \
API_READY_POLL_INTERVAL=2 \
./admin.sh install
```

If the timeout expires, installation fails with the last readiness result and
the smoke-test suite is not started.

Disable them with:

```bash
RUN_SMOKE_TESTS=0 ./admin.sh install
RUN_SMOKE_TESTS=0 ./admin.sh update
```

Run smoke tests manually against a reachable API:

```bash
BASE_URL=http://192.168.140.45:5000 python scripts/smoke_tests.py
```

## Local machine installation

Use local installation when the application must run directly on the current
Debian, Ubuntu, or Linux Mint machine.

Use direct mode:

```bash
./admin.sh local
```

The local deployment installs the required system packages, prepares the
application, installs the `systemd` services, enables them at boot, and starts
them.

The installed application services are:

```text
meteo-app.service
meteo-worker.service
```

The deployment also uses the system Redis service:

```text
redis-server
```

After a successful local deployment, the API is available when the machine is
running and the services are active.

### Useful local service commands

Check service status:

```bash
systemctl status meteo-app
systemctl status meteo-worker
systemctl status redis-server
```

Restart the application services:

```bash
sudo systemctl restart meteo-app meteo-worker
```

Stop the application services:

```bash
sudo systemctl stop meteo-app meteo-worker
```

Show recent logs:

```bash
journalctl -u meteo-app -n 100 --no-pager
journalctl -u meteo-worker -n 100 --no-pager
```

Follow logs:

```bash
journalctl -u meteo-app -f
journalctl -u meteo-worker -f
```

## Local uninstall

For a local machine test deployment, the repository includes this uninstall
script:

```bash
sudo scripts/app/deployment/uninstall_native_linux.sh --yes
```

For disposable test machines only, runtime data and packages installed by the
local deployment can also be removed:

```bash
sudo scripts/app/deployment/uninstall_native_linux.sh --yes --remove-runtime-data --remove-system-deps
```

Do not remove Redis data on a machine where Redis may be used by other
applications.

## Troubleshooting

### The API is not reachable after local installation

Check:

```bash
systemctl status meteo-app
systemctl status meteo-worker
systemctl status redis-server
journalctl -u meteo-app -n 100 --no-pager
```

### The API is not reachable after VM installation

Check that the VM is running:

```bash
./admin.sh start
```

Then verify the configured URL and port. In NAT mode, check `HOST_APP_PORT` and
`HOST_APP_IP`. In static network mode, check `VM_STATIC_IP`.

### Jobs remain queued

The worker service is probably not running or cannot reach Redis. Check the
worker service logs on the machine where the application is installed.
