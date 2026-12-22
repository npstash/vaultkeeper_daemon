# Design — vaultkeeper_daemon

## 1. Overview

vaultkeeper_daemon is the credential daemon of maya-creds. It gives service containers the secrets of the vaults
that their grants give. A caller holds no secret: the kernel and Docker identify each caller.

## 2. Architectural drivers

- Functional requirements: the service variant has no SRS. Section 6 gives the required behaviour.
- Quality attributes: [QAS.md](QAS.md).
- Constraints:
  - Implement the server side of `secrets.openrpc.json` of maya-creds. Use only that document for the protocol.
  - Protect against a compromised service container. The deployer is trusted and has root-equivalent access.
  - Put no secret into a container: no token, no key and no vault file.
  - Keep grants out of the compose files. A grant change takes effect with a normal deploy.
  - Keep each host value in the configuration file: the socket, its group, the grants place and the vaults.
  - Use Python. Use only the public API of the libraries maya-creds and peercred-rpc.
  - Create no user, no group and no sudoers file. The host deployment does this.
  - Run the daemon as a host systemd unit, not as a container.

## 3. System context (C4 level 1)

System boundary: inside is the daemon. Near but outside are the libraries maya-creds and peercred-rpc, the vault
clones of the host, the grants files in the deploy folders, the Docker Engine and systemd.

```mermaid
flowchart TD
    C[Service container<br/><i>client of the credential store</i>] -->|secrets.get, JSON-RPC, Unix socket| S[vaultkeeper_daemon<br/><i>this system</i>]
    D[Deployer<br/><i>person or agent</i>] -->|configures, writes grants files, approves enrolment| S
    S -->|inspects containers, Engine API| E[Docker Engine<br/><i>external system</i>]
    S -->|reads encrypted vault, files| V[(Vault clones<br/><i>git repositories of the host</i>)]
    S -->|unseals key passphrase, credentials| Y[systemd and TPM<br/><i>external system</i>]
```

- **Service container:** a client of the credential store of maya-creds. It gives the socket path to the store.
- **Deployer:** writes the configuration and the grants files, runs the install steps and approves the enrolment
  of the daemon in each vault.
- **Docker Engine:** gives the state, the labels and the mounts of the callers.
- **Vault clones:** the vault homes on the host. They hold the encrypted vault, the recipients and the encrypted
  clone key of the daemon.
- **systemd and TPM:** systemd decrypts the key passphrase with the TPM at the start of the unit.

## 4. Containers (C4 level 2)

```mermaid
flowchart TD
    C[Service container] -->|secrets.get, JSON-RPC, socket of the configuration| K
    subgraph S[vaultkeeper_daemon]
        K[Daemon<br/><i>Python, systemd unit, root without capabilities</i>]
    end
    K -->|reads read-only| V[(Vault clones)]
    K -->|reads passphrase| R[(/run/credentials of the unit)]
    K -->|inspects containers, Engine API| E[Docker Engine]
    K -->|reads| G[(Grants files in the grants folders)]
    K -->|audit lines| J[(journald)]
```

- **Daemon:** identifies each caller, checks its grants and gives the secrets of the granted vaults. It runs as root
  with an empty capability set, so that it can read the Docker API.
- **Grants files:** `maya-creds-vaultkeeper-daemon-grants.yaml` and `maya-creds-vaultkeeper-daemon-grants.override.yaml`
  in the grants folder of each caller. See section 8.2.
- **Admin command:** `maya-creds-vaultkeeper-daemon`, a Python command of the package. An administrator or the
  package runs it on the host. It applies the configuration to the units and enrols the daemon. See flow 7.2.
- **Vault clones:** read-only bind mounts into the unit, at the paths of the configuration.

## 5. Components (C4 level 3)

### 5.1 Daemon

```mermaid
flowchart TD
    subgraph K[Daemon]
        SV[Server<br/><i>peercred-rpc</i>] --> CH[Credential handler]
        CH --> VR[Vault reader]
        SV --> AL[Audit line]
    end
    AL -->|AUDIT lines, stdout| J[(journald)]
    SV -->|inspect, events, Engine API| E[Docker Engine]
    SV -->|reads| G[(Grants files)]
    VR -->|credential store, vault source| CS[maya-creds]
    CS -->|reads| V[(Vault clones)]
    CS -->|reads| R[(/run/credentials of the unit)]
```

- **Server:** the JSON-RPC server of peercred-rpc. It takes the socket of the socket unit, or binds the socket of
  the configuration. It identifies the caller, reads and checks the grants files, and gives the audit line of each
  request to the audit line component. peercred-rpc defines its behaviour and its limits.
- **Credential handler:** the method `secrets.get`. It checks the grant of the vault and the vault paths, and gives
  the url, the authority information and the secrets of the system. See flow 7.1.
- **Audit line:** an `AuditSink` of peercred-rpc. It writes the audit line of the daemon from the line of the server.
  See section 8.5.
- **Vault reader:** reads one system of a configured vault through the credential store of maya-creds. The store has
  only the vault source.
  - The configuration gives the vault home of each vault name. No other folder is searched.
  - Only the clone key of the recipient of the configuration opens a vault. The key passphrase comes from the
    `systemd-creds` provider of maya-creds.
  - The store writes no access log: the vault clone is read-only in the unit.
  - The store opens the vault at each request. Thus a `git pull` and a rotation of the master key take effect at
    the next request.
- **Assembly:** at the start, the daemon calls the process protection of peercred-rpc, reads the configuration and
  makes the server. With `socket.activation: bind`, it gives the socket the group of the configuration and mode
  `0660`.

## 6. Interfaces

### 6.1 Container interfaces

| Container | Operation | Description |
| --- | --- | --- |
| Daemon | `secrets.get` | Give the url, the authority information and each secret of one system of one vault. Parameters: `vault` (a vault name) and `entry` (a system name, up to `ENTRY_LENGTH_MAX` (256) characters). Result: `{"url": <url or null>, "authority_info": [<text>, ...], "secrets": {<key>: <value>}}`. The url is `null` and `authority_info` is empty if the system in the vault has none. A grant entry gives a whole vault. A vault that is not granted, a vault that is not configured and a system that does not exist give `-32001`. A granted vault that does not open gives `-32002`. A missing, unknown or wrong parameter gives `-32602`. See flow 7.1. |

- The daemon has no list method and no write method.
- The other errors of the protocol, the framing and the identification of the caller come from peercred-rpc.
- Each refusal gives the same error without detail.
- A container with a writable mount of the vault home or of the vault clone, or of a parent of them, gives `-32001`.
- A client gives the socket path to the credential store of maya-creds, e.g. in `CREDS_TRANSPORT_SOCKET`.
- A client needs maya-creds 0.0.6 or later. An earlier client refuses the result as a damaged response.
- Mount the socket folder read-only into the client container. Run the container as a user other than root, with a
  read-only root file system and `no-new-privileges`.

### 6.2 Component interfaces

| Component | Interface | Used by |
| --- | --- | --- |
| Credential handler | Read and check the parameters of `secrets.get`. Check a grant entry. Do a request | Server |
| Vault reader | Give the credential of (vault, system): the url, the authority information and the secrets. Or "not found", or "does not open" | Credential handler |
| Audit line | Write one audit line of the daemon for each line of the server | Server |
| Admin command | `configure`, `add-vault`, `remove-vault`, `status`. See flow 7.2 | Administrator, package install |

## 7. Key flows

### 7.1 secrets.get

```mermaid
sequenceDiagram
    participant C as Credential store in the container
    participant S as Server (peercred-rpc)
    participant H as Credential handler
    participant R as Vault reader
    C->>S: {"method": "secrets.get", "params": {"vault": "...", "entry": "..."}}
    S->>S: identify caller, read grants files
    S->>H: parameters, caller, grants
    alt the vault is not granted
        H-->>S: not granted
    else the vault is granted
        H->>R: read (vault, entry)
        R-->>H: credential, or not found, or does not open
    end
    H-->>S: result or error
    S-->>C: response
    S->>S: write audit line
```

1. The server identifies the caller and reads its grants. A caller that is not identified gets `-32001`.
2. The handler reads `vault` and `entry`. A wrong parameter gives `-32602`.
3. The handler gets the entry ID of (vault, entry) from the credential store, before the grant check. The ID is
   empty if the vault is not configured or does not open. The handler adds the vault name and the entry ID to the
   audit line. It never adds the system name.
4. If no entry of `secrets.get` in the grants gives the vault, the handler refuses with `-32001`. It reads no vault.
5. The handler refuses a vault that the configuration does not name with `-32001`.
6. The handler checks the vault home and the vault clone with the path guard of peercred-rpc: a folder, not a link,
   not writable by another user, and no writable container mount of it or of a parent. A missing path is no refusal
   here. A refusal gives `-32001`.
7. The reader asks the credential store for the system. The kind of the miss of the vault source gives the result:
   - The store gives the credential. The response has its url, its authority information and its secrets.
   - `MISSING`: the vault has no such system: `-32001`.
   - `LOCKED`: no clone key of the recipient opens the vault, e.g. before the approval of the enrolment: `-32002`.
   - `ABSENT`: the vault home is not mounted or has no `vault.json`: `-32002`.

### 7.2 Admin command and enrolment

The deployer writes the configuration to `/etc/maya-creds-vaultkeeper-daemon/config.yaml`. The package runs
`configure` at the install only if the file exists and systemd runs. See section 9.5.

`configure` does these steps:

1. Read the configuration. Stop if it is not valid, or if `socket.activation` is not `systemd`.
2. Check each vault clone with the path guard of peercred-rpc: a folder with a `vault.json` of the same owner;
   each parent belongs to root or to that owner; no other user and no container can write them. If a check fails,
   stop before a change.
3. Write the drop-in of the socket unit, the drop-in of the service unit and the tmpfiles entry of the socket
   folder. See section 9.2. Run `systemd-tmpfiles --create` for the entry.
4. For each vault clone without a key of the recipient, run the enrol command of maya-creds:
   `creds --vault-home <clone> enrol <recipient> --provider systemd-creds`. Do not reimplement the enrolment.
   1. The command uses the systemd credential `credstore.<recipient>` in
      `/etc/credstore.encrypted/credstore.<recipient>.cred`. If the file does not exist, the command makes a random
      key passphrase and encrypts it with the key of the host and the TPM. It never replaces the file.
   2. The command writes the clone key, encrypted with the key passphrase.
   3. The command writes the enrolment request `recipients/<recipient>.pub` and `.inf`.
   4. `configure` sets mode `0644` on the key file. A root process without capabilities cannot read a file of mode
      `0600` of another user.
   5. `configure` gives the new files of root in the vault clone to the owner of the vault clone.
   6. `configure` does not commit and does not push. It gives the next steps and the fingerprint.
5. Reload systemd. Enable the socket unit and the service unit. Restart the socket unit, then the service unit.

One recipient serves each vault. Thus one systemd credential serves each vault. After `configure`, the owner of the
vault clone does these steps for each new enrolment:

1. Commit and push `recipients/<recipient>.pub` and `.inf` in the vault clone.
2. In another clone of the vault, pull. Run `creds approve-enrol <recipient>`. Compare the fingerprint with the output
   of `configure`.
3. Commit and push the approval. Pull the vault clone on the target host.
4. The daemon opens the vault at the next request. Do not restart it.

The other verbs:

- `add-vault NAME CLONE_PATH` adds `{name: NAME, path: /run/maya-creds-vaultkeeper-daemon/vaults/NAME, clone:
  CLONE_PATH}` to the configuration. It refuses a name that exists. It checks the new configuration and the clones,
  writes the file, then does `configure`.
- `remove-vault NAME` removes the vault from the configuration, then does `configure`. It does not change the vault
  clone. It refuses the last vault.
- `status` gives each vault (name, mount, clone, state of the enrolment from the files of the clone) and the state
  of the two units. The states are `no vault`, `no key`, `request` and `approved`. Only `approved` opens. The command
  does not open the vault: the key passphrase is only in the unit.
- `configure`, `add-vault` and `remove-vault` need root.
- `add-vault` and `remove-vault` keep the values of the configuration. They do not keep its comments.
- `--config FILE` gives another configuration file. `--creds-command` gives another path of the command `creds`.

## 8. Data model

### 8.1 Configuration

A YAML file at `/etc/maya-creds-vaultkeeper-daemon/config.yaml`. Each unknown key is an error.

| Key | Required | Default | Content |
| --- | --- | --- | --- |
| `recipient` | yes | — | The clone key name of the daemon in each vault |
| `socket.path` | yes | — | The path of the socket. Its folder gets the group of `socket.group` |
| `socket.group` | yes | — | The group of the clients. The socket gets mode `0660` |
| `socket.activation` | no | `systemd` | `systemd`: the socket unit makes the socket. `bind`: the daemon makes the socket |
| `grants.deploy_root` | yes | — | The folder that holds each grants folder |
| `grants.folder` | no | `{deploy_folder}` | The pattern of the grants folder of a caller. peercred-rpc defines the fields |
| `vaults` | yes | — | The list of the vaults. It has one vault at least |
| `vaults[].name` | yes | — | The vault name of the requests |
| `vaults[].path` | yes | — | The vault home that the daemon reads |
| `vaults[].clone` | no | — | The vault clone of the target host. The unit binds it read-only to `path`. The enrolment writes into it. Without `clone`, the daemon reads the vault clone at `path` |
| `refused_labels` | no | empty | The labels of caller containers that the daemon refuses |
| `limits.request_size_max` | no | `REQUEST_SIZE_MAX` (65536 bytes) | See section 12 |
| `limits.connections_max` | no | `CONNECTIONS_MAX` (64 connections) | See section 12 |
| `limits.caller_connections_max` | no | `CALLER_CONNECTIONS_MAX` (16 connections) | See section 12 |
| `limits.idle_timeout_s` | no | `CONNECTION_IDLE_TIMEOUT_S` (60 s) | See section 12 |
| `limits.grants_file_size_max` | no | `GRANTS_FILE_SIZE_MAX` (1048576 bytes) | See section 12 |

Each path goes into a unit setting. Thus each path is absolute and normalized, with letters, digits and `._/@+-` only.

### 8.2 Grants files

The grants folder of a caller holds `maya-creds-vaultkeeper-daemon-grants.yaml` and
`maya-creds-vaultkeeper-daemon-grants.override.yaml`.
peercred-rpc adds the entries of both files. An entry has exactly the field `vault`:

```yaml
secrets.get:
  - {vault: <vault name>}
```

An entry with another field makes the complete file not valid. Then each request of the caller gets `-32001`.

- The default grants folder is the compose working folder of the caller container.
- A changed grants file takes effect at the next request.
- peercred-rpc refuses a grants file that another user can write, a link, and a folder with a writable container
  mount.
- The daemon has no capabilities. Give the deploy root and each grants folder `o+x`, and each grants file `o+r`.

### 8.3 Requests and responses

The schemas are in `secrets.openrpc.json` of maya-creds:

```json
{"jsonrpc": "2.0", "id": 1, "method": "secrets.get", "params": {"vault": "vault-example", "entry": "Example API 01"}}
{"jsonrpc": "2.0", "id": 1, "result": {"url": "https://api.example.com", "authority_info": ["Example authority"], "secrets": {"token": "example-token"}}}
{"jsonrpc": "2.0", "id": 1, "error": {"code": -32001, "message": "not granted"}}
```

### 8.4 Files on the target host

| Path | Owner, mode | Content |
| --- | --- | --- |
| `/opt/maya-creds-vaultkeeper-daemon/src/`, `requirements.txt` | root, `0755` and `0644` | The code and the pinned Python dependencies. The package installs them |
| `/opt/maya-creds-vaultkeeper-daemon/.venv/` | root, not writable by others | The virtual environment with maya-creds and peercred-rpc. The postinst makes it |
| `/etc/maya-creds-vaultkeeper-daemon/config.yaml` | root, `0644` | The configuration. The deployer writes it. `add-vault` and `remove-vault` write it again |
| `/usr/bin/maya-creds-vaultkeeper-daemon` | root, `0755` | The admin command. It starts `src/main.py admin` with the Python of the virtual environment |
| `/usr/lib/systemd/system/maya-creds-vaultkeeper-daemon.service`, `.socket` | root, `0644` | The units. The package installs them |
| `/etc/systemd/system/maya-creds-vaultkeeper-daemon.service.d/host.conf` | root | The vault mounts, the key passphrase and the deploy root |
| `/etc/systemd/system/maya-creds-vaultkeeper-daemon.socket.d/host.conf` | root | The socket path and its group |
| `/etc/tmpfiles.d/maya-creds-vaultkeeper-daemon.conf` | root | The socket folder: root, the group of the clients, mode `0750` |
| `/etc/credstore.encrypted/credstore.<recipient>.cred` | root, `0600` | The key passphrase of the recipient, encrypted with the key of the host and the TPM |
| `<vault clone>/clone.<recipient>.key` | owner of the clone, `0644` | The clone key of the daemon, encrypted with the key passphrase. Gitignored in the vault |

The `.cred` file is useless without the TPM of the target host. Do not back it up. To recover, delete it and the
key files of the daemon, then run `configure`.

### 8.5 Audit line

One line on stdout for each request: `AUDIT <JSON object>`. systemd gives it to journald. Read the lines with
`journalctl -u maya-creds-vaultkeeper-daemon.service | grep AUDIT`. The object has exactly these keys, in this order:

| Key | Content |
| --- | --- |
| `time` | The UTC date and time of the server, e.g. `2026-12-09T10:00:00.000000Z` |
| `vault` | The vault name of the request, or empty |
| `function` | The method, e.g. `secrets.get`, or `?` for a method that the daemon does not have |
| `entry_id` | The entry ID of the system in the vault, also for a refusal. Empty if the vault does not open or the request has no vault. `creds --vault <vault> get-system <ID>` gives the system |
| `caller` | The container ID of the caller, or empty for a caller that is not identified |
| `result` | `allowed`, `refused` or `failed` |
| `reason` | Empty for `allowed`. Else the reason of the refusal or the failure: of peercred-rpc or of the daemon |

The line never has a secret, a secret name or a system name. The server of peercred-rpc gives its own line to the
audit line component, an `AuditSink`. The component writes only these keys. For the reason:

- The credential handler and the vault reader give only fixed texts, e.g. `no grant entry gives the vault` and
  `the vault does not open: no clone key of the recipient opens the vault`. They do not copy a text of maya-creds.
- The path guard and the grants check of peercred-rpc give paths, e.g. `<path> has a writable mount of ...`.
- The component removes each part that the client or a grants file gives: the names after `unknown params` and
  `unknown members`, and the error text after `<file> is not valid`. It cuts a reason after
  `AUDIT_REASON_LENGTH_MAX` (300) characters.

## 9. Deployment

### 9.1 Target environment

| Item | Value |
| --- | --- |
| Hardware | Intel Core Ultra 5 225H, 30 GiB RAM, TPM 2.0 (`/dev/tpm0`, `/dev/tpmrm0`) |
| Firmware | UEFI with Secure Boot on |
| OS | Ubuntu 26.04.1 LTS, kernel 7.0 |
| systemd | 259 |
| Container runtime | Docker 29.1.3, containerd image store, cgroup v2 with the systemd driver |
| Disk | No full-disk encryption. Unencrypted swap file. |
| `/proc` | Mounted without `hidepid` |

### 9.2 Units

| Unit | User | Main settings |
| --- | --- | --- |
| `maya-creds-vaultkeeper-daemon.service` | root | `CapabilityBoundingSet=` (empty), `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ProtectHome=tmpfs`, `PrivateTmp=yes`, `PrivateDevices=yes`, `RestrictAddressFamilies=AF_UNIX`, `SystemCallFilter=@system-service`, `IPAddressDeny=any`, `LimitCORE=0`, `LimitMEMLOCK=infinity`, `MemoryMax=` of `DAEMON_MEMORY_MAX` (1 GiB) |
| `maya-creds-vaultkeeper-daemon.socket` | — | `SocketUser=root`, `SocketMode=0660`. The socket stays when the daemon restarts |

The units hold no host value. The host adds the host values:

- The drop-in of the socket unit gives `ListenStream=` and `SocketGroup=` from `socket` of the configuration.
- The drop-in of the service unit gives:
  - `BindReadOnlyPaths=<clone>:<path>` for each vault with a `clone`;
  - one `LoadCredentialEncrypted=credstore.<recipient>:/etc/credstore.encrypted/credstore.<recipient>.cred`;
  - `BindReadOnlyPaths=-<deploy root>`: the deploy root at its own path. The grants folders are at the paths of the
    compose labels, thus the path must not change.
- The tmpfiles entry makes the socket folder with the group of the clients and mode `0750`.

Other behaviour of the unit:

- `ProtectHome=tmpfs` gives the unit an empty `/home`. The unit sees only the binds of the drop-in.
- The unit has no capabilities. Thus it reads the grants files and the clone keys only through the mode bits for
  others.
- The daemon calls `protect_process()` of peercred-rpc before it reads a secret: no core dump, memory locked against
  swap. If the call fails, the daemon stops. `mlockall` needs `LimitMEMLOCK=infinity`.
- `mlockall` locks the complete stack of each thread. `DAEMON_MEMORY_MAX` (1 GiB) fits the default
  `CONNECTIONS_MAX` (64) of peercred-rpc with a margin.
- The containers mount the socket folder read-only. A read-only mount does not prevent a connection to a socket.

### 9.3 Dependencies

| Dependency | Container | Use |
| --- | --- | --- |
| Python 3, own virtual environment | Daemon | Runtime |
| peercred-rpc | Daemon, admin command | Server, peer identification, grants, path guard, process protection |
| maya-creds (library `maya_creds`) | Daemon | Vault access with the `systemd-creds` provider |
| maya-creds (command `creds`) | Admin command | Enrolment |
| `systemctl`, `systemd-tmpfiles` | Admin command | Units and socket folder |
| `systemd-creds`, TPM2 library (`libtss2-rc0t64`) | Daemon | Decryption of the key passphrase. Without the library, `systemd-analyze has-tpm2` gives `partial` |
| Docker Engine API | Daemon | Peer identification and grants check, through peercred-rpc |
| PyYAML (`safe_load` only) | Daemon | Configuration |

### 9.4 Test phases

`./run.sh test` makes the virtual environment `.venv/`, installs the dependencies and runs all phases except the
install test and the manual tests.

| Phase | Folder or tool |
| --- | --- |
| Static analysis | mypy in strict mode and the lint of `Any` on `src/` and `tests/` |
| Unit and component tests | `tests/` |
| Integration tests | `tests/test_secrets_e2e.py`, `tests/test_vault_reader.py` |
| QAS tests | `tests/qas/` |
| Install test of the package | `.github/workflows/release.yml`, job `install-test` |
| Manual tests | [STP.md](STP.md), section 6 |

### 9.5 Package

The apt package `maya-creds-vaultkeeper-daemon` installs the daemon. `packaging/build-deb.sh` builds it with
`dpkg-deb --root-owner-group` without root. The files are in section 8.4.

| Field | Value |
| --- | --- |
| Version | `packaging/VERSION` |
| Architecture | `all` |
| Depends | `python3 (>= 3.12)`, `python3 (<< 3.15)`, `python3-venv`, `maya-creds (>= 0.0.6)`, `systemd` |
| Recommends | `libtss2-rc0t64` |

The maintainer scripts:

| Script and argument | Steps |
| --- | --- |
| `postinst configure` | 1. Make `/opt/maya-creds-vaultkeeper-daemon/.venv` with `python3 -m venv`. Make it again if its Python version X.Y is not the version of `python3`. 2. Install `requirements.txt` with pip. If pip fails, stop with an error. 3. If systemd runs, reload it. 4. If the configuration exists and systemd runs, run `configure`. If `configure` fails, show a warning; the installation continues. 5. Without a configuration, keep the units disabled and show the next steps. |
| `prerm remove` | Stop the units if systemd runs. Disable the units. |
| `postrm remove` | Delete the virtual environment. Reload systemd if it runs. |
| `postrm purge` | Also delete the two drop-ins `host.conf` and the tmpfiles entry. Keep the configuration, the `.cred` file and the vault clones. |

- systemd runs if `/run/systemd/system` exists. In a container or a chroot it does not run: then no script changes
  a unit, and no script fails because of it.
- The admin command starts Python with `-B`: it writes no bytecode cache into `/opt`.
- The requirements pin the wheels of maya-creds and peercred-rpc by the URL of their GitHub release, and the other
  packages by version. The releases are immutable.
- pip in `postinst` needs access to github.com and pypi.org.
- `packaging/build-deb.sh [OUT_DIR]` writes `maya-creds-vaultkeeper-daemon_<VERSION>_all.deb` into `OUT_DIR`. The
  default `OUT_DIR` is `dist/`.

The release:

1. Set the new version in `packaging/VERSION`. Commit it.
2. Push the tag `maya-creds-vaultkeeper-daemon-vX.Y.Z`. The tag starts `.github/workflows/release.yml`.
3. The workflow runs the tests on Python 3.12 and 3.14, checks the tag against `packaging/VERSION` and builds the
   package. It installs the package in Ubuntu 24.04 and 26.04 containers and runs the smoke commands. Then it
   creates the GitHub release with the package and `SHA256SUMS`.

### 9.6 Installation

The target host needs Ubuntu 24.04 or 26.04 with systemd, Docker Engine and a TPM 2.0.

1. Add the apt source and install the package:

   ```bash
   echo "deb [trusted=yes] https://npstash.github.io/apt stable main" | sudo tee /etc/apt/sources.list.d/npstash.list
   sudo apt update
   sudo apt install maya-creds-vaultkeeper-daemon
   ```

2. Write the configuration with the keys of section 8.1.
3. Run `sudo maya-creds-vaultkeeper-daemon configure`. Do the enrolment steps of flow 7.2.
4. Add each other vault: `sudo maya-creds-vaultkeeper-daemon add-vault <name> <clone path>`.
5. Check the vaults and the units with `maya-creds-vaultkeeper-daemon status` and
   `systemctl status maya-creds-vaultkeeper-daemon.service`.

## 10. Architecture decisions

- maya-creds defines the credential store and the JSON-RPC daemons. Each daemon has its own repository and package.
- The decisions of this project are in [ADL.md](ADL.md).

## 11. Open issues

- Verify after the installation:
  - The daemon with `ProtectHome=tmpfs` reads the grants files through the bind of the deploy root.
  - The memory of the daemon stays below `DAEMON_MEMORY_MAX` (1 GiB) with `CONNECTIONS_MAX` (64) connections.
- Known limits:
  - The checks of the owner and the write bits do not read POSIX ACLs. Do not set ACLs on the grants folders and
    the grants files.
  - `status` reads the files of the vault clones. It does not open a vault: the key passphrase is only in the unit.

## 12. Default values

| Name | Default | Unit | Configuration key | Meaning |
| --- | --- | --- | --- | --- |
| `ENTRY_LENGTH_MAX` | 256 | characters | n/a (constant) | Longest system name of a request |
| `AUDIT_REASON_LENGTH_MAX` | 300 | characters | n/a (constant) | Longest reason in an audit line |
| `DAEMON_MEMORY_MAX` | 1073741824 | bytes | `MemoryMax=` of the unit | Memory limit of the unit |
| `REQUEST_SIZE_MAX` | 65536 | bytes | `limits.request_size_max` | Largest request line |
| `CONNECTIONS_MAX` | 64 | connections | `limits.connections_max` | Connections at the same time |
| `CALLER_CONNECTIONS_MAX` | 16 | connections | `limits.caller_connections_max` | Connections of one caller container at the same time |
| `CONNECTION_IDLE_TIMEOUT_S` | 60 | s | `limits.idle_timeout_s` | Time limit of one request line |
| `GRANTS_FILE_SIZE_MAX` | 1048576 | bytes | `limits.grants_file_size_max` | Largest grants file |
