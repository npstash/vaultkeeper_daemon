# vaultkeeper_daemon

The credential daemon of maya-auth. It gives service containers the secrets of the vaults that their grants give.

- A caller holds no secret. The kernel and Docker identify each caller.
- The protocol is [secrets.openrpc.json](https://github.com/npstash/maya-auth/blob/main/secrets.openrpc.json) of
  maya-auth: JSON-RPC 2.0 on a Unix socket, with the method `secrets.get`.
- The library peercred-rpc gives the socket server, the peer identification, the grants check and the audit log.
- The library maya-auth opens the vaults.
- The daemon has no host values. The configuration file gives the socket, its group, the grants place and the vaults.

The design is in [sdd/DESIGN.md](sdd/DESIGN.md). The test plan is in [sdd/STP.md](sdd/STP.md).

## Files

| Path | Content |
| --- | --- |
| `src/main.py` | Start of the daemon (`serve`) and of the admin command (`admin`). |
| `src/vaultkeeper_daemon/` | The code of the daemon. |
| `systemd/` | The service unit and the socket unit of the apt package `maya-auth-vaultkeeper-daemon`. |
| `config.example.yaml` | An example of the configuration file. |
| `packaging/` | The apt package: `VERSION`, `control.in`, the maintainer scripts and `build-deb.sh`. |
| `.github/workflows/release.yml` | The release of the apt package. |
| `run.sh` | The runtime in `.venv/` and the tests: `./run.sh test`. |

## Target host

Ubuntu 24.04 or 26.04 with systemd, Docker Engine and a TPM 2.0. The apt package installs these packages:

| Package | Relation | Use |
| --- | --- | --- |
| `python3` (3.12 to 3.14), `python3-venv` | Depends | The virtual environment of the daemon. |
| `maya-auth` (1.0.0 or later) | Depends | The command `auth`. The enrolment uses it. |
| `systemd` | Depends | The units, `systemd-tmpfiles` and `systemd-creds`. |
| `libtss2-rc0t64` | Recommends | `systemd-creds` uses the TPM with it. Without it, `systemd-analyze has-tpm2` gives `partial`. |

## Installation

1. Add the apt source and install the package:

   ```bash
   echo "deb [trusted=yes] https://npstash.github.io/apt stable main" | sudo tee /etc/apt/sources.list.d/npstash.list
   sudo apt update
   sudo apt install maya-auth-vaultkeeper-daemon
   ```

2. Write the configuration `/etc/maya-auth-vaultkeeper-daemon/config.yaml`. Start from
   `/usr/share/doc/maya-auth-vaultkeeper-daemon/config.example.yaml`. See [Configuration](#configuration).
3. Apply the configuration: `sudo maya-auth-vaultkeeper-daemon configure`. Then do the steps of
   [Enrolment](#enrolment).
4. Add each other vault: `sudo maya-auth-vaultkeeper-daemon add-vault vault-example /srv/example/vaults/vault-example`.

The package installs these files:

| Path | Content |
| --- | --- |
| `/opt/maya-auth-vaultkeeper-daemon/src/` | The code. |
| `/opt/maya-auth-vaultkeeper-daemon/requirements.txt` | The pinned Python dependencies. |
| `/usr/lib/systemd/system/maya-auth-vaultkeeper-daemon.service`, `.socket` | The units. |
| `/usr/bin/maya-auth-vaultkeeper-daemon` | The admin command. |
| `/usr/share/doc/maya-auth-vaultkeeper-daemon/config.example.yaml` | The example of the configuration. |

The maintainer scripts do these steps:

- Install and upgrade: make the virtual environment `/opt/maya-auth-vaultkeeper-daemon/.venv`, and install
  `requirements.txt` into it with pip. pip needs access to github.com and pypi.org. Then reload systemd. If the
  configuration exists, run `configure`. Else the units stay disabled, and the package shows the next steps.
- The package makes the virtual environment again when the Python version of `python3` changes.
- The package never starts the daemon without a configuration. Without a running systemd, e.g. in a container, the
  package changes no unit.
- Remove: stop and disable the units, then delete the virtual environment.
- Purge: also delete the drop-ins and the tmpfiles entry. The configuration, the systemd credential and the vault
  clones stay.

## Configuration

The daemon reads one YAML file. The units give it as `/etc/maya-auth-vaultkeeper-daemon/config.yaml`.
[config.example.yaml](config.example.yaml) shows each key:

```yaml
recipient: vaultkeeper-example
socket:
  path: /run/example-services/vaultkeeper.sock
  group: example-services
  activation: systemd
grants:
  deploy_root: /srv/example/containers
  folder: "{deploy_folder}"
vaults:
  - name: vault-example
    path: /run/maya-auth-vaultkeeper-daemon/vaults/vault-example
    clone: /srv/example/vaults/vault-example
refused_labels: []
limits:
  connections_max: 64
```

| Key | Required | Meaning |
| --- | --- | --- |
| `recipient` | yes | The name of the clone key of the daemon in each vault. |
| `socket.path` | yes | The path of the socket. Its folder gets the group too. |
| `socket.group` | yes | The group of the clients. The socket gets mode `0660`. |
| `socket.activation` | no | `systemd` (default): the socket unit makes the socket. `bind`: the daemon makes it. |
| `grants.deploy_root` | yes | Each grants folder must be in this folder. |
| `grants.folder` | no | The pattern of the grants folder of a caller. Default: `{deploy_folder}`. The fields are in the README of peercred-rpc. |
| `vaults[].name` | yes | The vault name of the requests. |
| `vaults[].path` | yes | The vault home that the daemon reads. |
| `vaults[].clone` | no | The vault clone of the host. The unit binds it read-only to `path`. The enrolment writes into it. Without `clone`, the daemon reads the vault clone at `path`. |
| `refused_labels` | no | The daemon refuses a caller container with one of these labels. |
| `limits` | no | The limits of peercred-rpc: `request_size_max`, `connections_max`, `caller_connections_max`, `idle_timeout_s`, `grants_file_size_max`. |

- Use paths with letters, digits and `._/@+-` only. A path goes into a unit setting.
- An unknown key is an error.

## Units

| Unit | Content |
| --- | --- |
| `maya-auth-vaultkeeper-daemon.socket` | The socket: owner root, mode `0660`. It stays when the daemon restarts. |
| `maya-auth-vaultkeeper-daemon.service` | The daemon: root without capabilities, read-only file system, empty `/home`, no core dump, memory locked against swap. |

The units have no host values. The admin command writes them from the configuration:

| File on the host | Content |
| --- | --- |
| `/etc/systemd/system/maya-auth-vaultkeeper-daemon.socket.d/host.conf` | `ListenStream=` and `SocketGroup=` |
| `/etc/systemd/system/maya-auth-vaultkeeper-daemon.service.d/host.conf` | `BindReadOnlyPaths=` of each vault clone, one `LoadCredentialEncrypted=` of the recipient, `BindReadOnlyPaths=` of the deploy root |
| `/etc/tmpfiles.d/maya-auth-vaultkeeper-daemon.conf` | The socket folder: root, the group of the clients, mode `0750` |

The admin command needs `socket.activation: systemd`.

## Admin command

The package installs the command `maya-auth-vaultkeeper-daemon`. It starts `src/main.py admin`:

```bash
sudo maya-auth-vaultkeeper-daemon configure                        # apply the configuration
sudo maya-auth-vaultkeeper-daemon add-vault vault-example /srv/example/vaults/vault-example
sudo maya-auth-vaultkeeper-daemon remove-vault vault-example
maya-auth-vaultkeeper-daemon status
```

| Verb | Action |
| --- | --- |
| `configure` | Check the configuration and each vault clone. Write the drop-ins and the tmpfiles entry. Make the socket folder. Enrol the daemon in each vault without a key of it. Reload systemd. Enable and restart the socket unit and the service unit. |
| `add-vault NAME CLONE_PATH` | Add the vault to the configuration, with the mount `/run/maya-auth-vaultkeeper-daemon/vaults/NAME`. Then `configure`. |
| `remove-vault NAME` | Remove the vault from the configuration. Then `configure`. The vault clone does not change. |
| `status` | Each vault: its name, its mount, its clone and if the daemon can open it. The state of the two units. |

- `configure`, `add-vault` and `remove-vault` need root.
- A vault clone must be a folder with a `vault.json`. The clone and each parent folder must belong to root or to the
  owner of the clone. No other user and no container can write them. Else the command stops before a change.
- `add-vault` and `remove-vault` write the configuration again. They keep the values, but not the comments.
- The configuration needs one vault at least. Thus `remove-vault` refuses the last vault.
- `status` reads the files of the vault clone: `no vault`, `no key`, `request` or `approved`. Only `approved` opens.
- `--config FILE` gives another configuration file. `--auth-command` gives another path of the command `auth`.

## Enrolment

The daemon has its own clone key in each vault. One systemd credential `credstore.<recipient>` holds the key
passphrase for each vault. `configure` enrols the daemon before the start of the units. For each vault clone without
`clone.<recipient>.key`, it runs `auth --vault-home <clone> enrol <recipient> --provider systemd-creds`:

1. The command uses the key passphrase in `/etc/credstore.encrypted/credstore.<recipient>.cred`. If the file does
   not exist, the command makes a random key passphrase. `systemd-creds` encrypts it with the key of the host and
   the TPM. The command never replaces the file.
2. The command makes the clone key, encrypted with the key passphrase.
3. The command writes the enrolment request `recipients/<recipient>.pub` and `.inf`.

Then `configure` sets mode `0644` on the key file: a root process without capabilities reads it only through the
mode bits for others. It gives the new files to the owner of the vault clone. It does not commit and does not push.

Then do these steps as the owner of the vault clone:

1. Commit and push `recipients/<recipient>.pub` and `.inf` in the vault clone.
2. In another clone of the vault, pull. Run `auth approve-enrol <recipient>`. Compare the fingerprint with the
   output of `configure`.
3. Commit and push the approval. Then pull the vault clone on the host.
4. The daemon opens the vault at the next request. A restart is not necessary.

Do not back up the `.cred` file. It is useless without the TPM of the host. To recover, delete the key file of the
daemon in each vault and the `.cred` file. Then run `configure` again.

## Grants files

The grants folder of a caller holds `maya-auth-vaultkeeper-daemon-grants.yaml` and
`maya-auth-vaultkeeper-daemon-grants.override.yaml`. The default grants folder is the compose working folder of
the caller container. A grant gives a whole vault:

```yaml
secrets.get:
  - {vault: vault-example}
```

- A changed grants file takes effect at the next request.
- peercred-rpc refuses a grants file that another user can write, a link, and a folder with a writable container
  mount. See its README.
- The daemon also refuses a request when a container has a writable mount of the vault clone or of a parent of it.
- The daemon runs without capabilities. Thus it reads a grants file only through the mode bits for others: give
  the deploy root and each grants folder `o+x`, and each grants file `o+r`.

## Clients

A client uses the credential store of maya-auth with the socket path, e.g. in `AUTH_TRANSPORT_SOCKET`. Mount the
socket folder read-only into the container. The container must run as a user other than root, with a read-only
root file system and `no-new-privileges`.

| Case | Error |
| --- | --- |
| The vault is not granted, not configured, or has no such system | `-32001` |
| A container can write the vault clone | `-32001` |
| The vault is granted and does not open | `-32002` |
| A parameter is missing, unknown or wrong | `-32602` |

## Operation

```bash
systemctl status maya-auth-vaultkeeper-daemon.service
journalctl -u maya-auth-vaultkeeper-daemon.service | grep AUDIT
```

Each request writes one audit line with exactly these keys, in this order:

```text
AUDIT {"time":"<UTC date-time>","vault":"<vault name>","function":"secrets.get","entry_id":"<entry ID>","caller":"<container ID>","result":"allowed | refused | failed","reason":"<reason>"}
```

- `entry_id` is the entry ID of the system in the vault, also for a refusal. It is empty if the vault does not
  open. `auth --vault <vault> get-system <ID>` gives the system with the passphrase.
- `vault` and `entry_id` are empty if the request did not reach `secrets.get`, e.g. for a caller that is not
  identified. `caller` is empty if the caller is not identified.
- `reason` is empty for an allowed request. Else it is the reason of the refusal or the failure, e.g.
  `no grant entry gives the vault`, `the vault does not open: no clone key of the recipient opens the vault` or
  `<path> has a writable mount of ...`.
- `function` is `?` for a method that the daemon does not have: the client gives the name.
- The line has no secret, no secret name and no system name. The reasons of the daemon are fixed texts. The
  daemon removes the parameter names of the client and the error text of a grants file from a reason.

## Development

```bash
./run.sh test        # makes .venv/, installs the dependencies, runs pytest, mypy in strict mode and the Any lint
```

- `run.sh` installs `requirements.txt`: maya-auth and peercred-rpc from the wheels of their GitHub releases.
- The tests make temporary vaults in `.local_assets/` with `maya_auth.testing`. They run the server of peercred-rpc
  with a test caller and test container mounts. They need no Docker, no TPM and no root.

## Release

```bash
packaging/build-deb.sh [OUT_DIR]     # builds maya-auth-vaultkeeper-daemon_<VERSION>_all.deb; default OUT_DIR: dist/
```

1. Set the new version in `packaging/VERSION`. Commit it.
2. Push the tag `maya-auth-vaultkeeper-daemon-v<VERSION>`.
3. The workflow [release.yml](.github/workflows/release.yml) tests, builds and installs the package. Then it creates
   the GitHub release. See section 9.5 of [sdd/DESIGN.md](sdd/DESIGN.md).
