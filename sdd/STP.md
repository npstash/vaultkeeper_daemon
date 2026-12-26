# Software Test Plan (STP) — vaultkeeper_daemon

**SDD template version:** 2

## Terms

- **Vault:** an encrypted store of maya-creds. It holds systems with their secrets.
- **System:** one entry of a vault. It has a name, and it can have a url, authority information and secrets.
- **Caller:** the process that connects to the socket of the daemon and sends a request.
- **Admin command:** the command `maya-creds-vaultkeeper-daemon` of the package. It applies the configuration to the host and enrols the daemon in each vault.
- **Grant:** the permission of a caller to get the secrets of a whole vault. An entry of a grants file gives it.
- **Grants file:** the file `maya-creds-vaultkeeper-daemon-grants.yaml` or `maya-creds-vaultkeeper-daemon-grants.override.yaml` in the grants folder of a caller. It holds the grants of the caller.
- **Grants folder:** the folder that holds the grants files of a caller. The default is the compose working folder of the caller container.
- **Deploy root:** the folder that holds each grants folder.
- **Vault clone:** a git repository of the host that holds one encrypted vault and the encrypted clone key of the daemon.
- **Vault home:** the folder where the daemon reads a vault clone.
- **Clone key:** the key of one clone of a vault. It opens the vault after the approval of the enrolment.
- **Recipient:** the name of the clone key of the daemon. It is the same in each vault.
- **Key passphrase:** the passphrase that encrypts the clone key of the daemon.
- **`.cred` file:** the file of the systemd credential that holds the key passphrase, encrypted with the key of the host and the TPM.
- **Enrolment:** the steps that give the daemon a clone key in a vault: the request that the admin command makes, then the approval in another clone of the vault.
- **Credential store:** the API of the library maya-creds that reads the systems of the vaults.
- **Entry ID:** a keyed hash of the name of a system, which the credential store computes with a key of the vault. It does not show the name.
- **Path guard:** the check of a path by peercred-rpc: its kind, its owner, its write bits and the writable container mounts of it and of its parents.
- **Audit line:** one line `AUDIT <JSON object>` that the daemon writes for each request.

## Test environment

`./run.sh test` makes the virtual environment `.venv/`, installs the test dependencies and runs each automatic test
except the install test of the package. `.venv/bin/python -m pytest` runs the same tests without the coverage. The
install test runs only in the release workflow, for a release tag. A person does the manual tests on the target host.

No automatic test needs Docker, a TPM, root or the target host.

| Test double | File | Stands for |
| --- | --- | --- |
| Audit sink in memory | `tests/fakes.py` | The output of the audit lines to journald. It keeps the lines for the test |
| Fake path guard | `tests/fakes.py` | The path guard. It keeps each checked path and refuses the paths that the test gives |
| Fake call context | `tests/fakes.py` | One request of the server of peercred-rpc, with a fixed caller and fixed grants |
| Fake vault reader | `tests/test_secrets_get.py` | The vault reader, with one vault with one system, or a vault that does not open |
| Mock of the credential store | `tests/test_vault_reader.py` | The credential store. The test makes it from the real class of maya-creds |
| Fake command `creds` | `tests/test_admin.py` | The enrol command of maya-creds. It writes the key file and the files of the enrolment request |
| Fake host commands | `tests/test_admin.py` | `systemctl` and `systemd-tmpfiles` of the host |
| Test caller and test container mounts | `tests/daemons.py` | The caller that the kernel and the Docker Engine give, and the mounts of the containers. The test server of peercred-rpc takes them |
| Client of the protocol | `tests/daemons.py` | A client of the daemon: it sends JSON-RPC requests through the socket |

The integration tests and the QAS tests use the real credential store of maya-creds. The tests with a daemon use also the real server of peercred-rpc.

| Mark | Meaning |
| --- | --- |
| `forked` | The test runs in its own process, with pytest-forked. maya-creds allows one credential store in each process: each test that makes a vault reader has this mark. All daemons of one test use the same vault reader |

Test data: the tests make each vault, each grants file and each configuration themselves. `tests/vaults.py` makes
temporary vaults through `maya_creds.testing`, with a clone key that has no key passphrase and with the systems
`Example API 01` and `Example DB 01`. Each name and each value is an example. The tests use no data of another source,
no keyring and no real vault.

Isolation:

- Each test writes only into its temporary folder in `.local_assets/pytest/`. The package test builds the package there.
- A test with a daemon changes the working folder to its temporary folder. The socket is in that folder.
- The tests use only Unix sockets. No test uses the network.
- The caches of pytest and of mypy and the coverage report are in `.local_assets/`.

## 1. Unit tests

| Test | Description | Verifies |
| --- | --- | --- |
| `tests/test_secrets_get.py::test_parse_reads_vault_and_entry` | Reads the parameters `vault` and `entry`. Expects the query and no unknown parameter. Expects `InvalidParams` for a vault name with a space, an entry of 257 characters, a missing entry and an empty vault. | `secrets.get` |
| `tests/test_secrets_get.py::test_grant_entry_gives_exactly_one_vault` | Checks grant entries. Expects that `{vault: <name>}` is valid. Expects `InvalidGrant` for an entry with a system, an empty entry, a vault that is not a text and a vault name with a space. | `secrets.get` |
| `tests/test_secrets_get.py::test_granted_vault_gives_the_secrets_and_audits_vault_and_entry_id` | Calls the handler with a fake reader, a fake path guard and grants of two vaults. Expects the result with the url, the authority information as a list and the secrets of the reader, only the vault name and the entry ID in the audit details, and a check of the vault home and of the vault clone as folders that can be missing. | `secrets.get` |
| `tests/test_secrets_get.py::test_refused_vault_path_gives_a_refusal_without_a_read` | Calls the handler with a path guard that refuses the vault home, then the vault clone. Expects `NotGranted` and no read of the reader for each. | `secrets.get` |
| `tests/test_secrets_get.py::test_not_granted_and_unknown_give_the_same_refusal` | Calls the handler for a vault that is not granted. Expects `NotGranted`, no read of the reader, and the entry ID in the audit details. Calls it for an unknown system of a granted vault. Expects `NotGranted` without the system name in the detail. Calls it for a granted vault that is not configured. Expects `NotGranted`. | `secrets.get` |
| `tests/test_secrets_get.py::test_granted_vault_that_does_not_open_fails` | Calls the handler with a reader whose vault does not open. Expects `Failed` and an empty entry ID in the audit details for a granted vault, and `NotGranted` without a grant. | `secrets.get` |
| `tests/test_config.py::test_configuration_with_each_key_is_valid` | Reads a configuration with each key and each limit. Expects the recipient, the socket with systemd activation, the grants location, the vault with its path and clone, the five limits and the refused label of the configuration. | `DESIGN 8.1` |
| `tests/test_config.py::test_minimal_configuration_takes_the_defaults` | Reads a configuration with only the required keys. Expects systemd activation, the socket folder, the grants folder `{deploy_folder}`, the default limits, a vault without a clone whose enrolment home is its path, and the vault paths by name. | `DESIGN 8.1` |
| `tests/test_config.py::test_optional_keys` | Reads a configuration with bind activation, two limits and a refused label. Expects these values. | `DESIGN 8.1` |
| `tests/test_config.py::test_wrong_configuration_is_refused` | Changes one value of a valid configuration for each case: a bad recipient, no recipient, a relative socket path, a socket without a folder, a bad group, an unknown activation, a deploy root with `..`, an unknown field in the grants folder pattern, a path with a space, a path with a colon, a vault name with a space, an unknown vault key, an empty vault list, an unknown top key. Expects `ConfigError` for each. | `DESIGN 8.1` |
| `tests/test_config.py::test_wrong_lists_and_limits_are_refused` | Adds a vault name twice, a vault path twice, a limit of 0, a limit with a fraction, a boolean limit, an unknown limit and a refused label that is not a list. Expects `ConfigError` for each. | `DESIGN 8.1` |
| `tests/test_config.py::test_not_yaml_and_missing_file` | Reads a text that is not YAML and a file that does not exist. Expects `ConfigError` for each. | `DESIGN 8.1` |
| `tests/test_daemon.py::test_server_config_takes_the_values_of_the_configuration` | Makes the server configuration of peercred-rpc. Expects the name `maya-creds-vaultkeeper-daemon`, no socket path with systemd activation, the grants location, the limits, the refused labels and an audit sink. Expects the socket path with bind activation. | `DESIGN 5.1` |
| `tests/test_daemon.py::test_audit_line_has_exactly_the_fields_of_the_daemon` | Gives two server audit lines to the audit line component: a refusal with a caller, a vault, an entry ID and a reason, and a refusal without a caller and without details. Expects two lines with exactly `time`, `vault`, `function`, `entry_id`, `caller` (the container ID), `result` and `reason` in this order, the reason of each refusal, and empty values for the missing fields. Gives an allowed line with a reason. Expects an empty reason. Gives a line with a method that the daemon does not have. Expects the function `?`. | Audit line, `DESIGN 8.5` |
| `tests/test_daemon.py::test_server_line_that_is_not_json_gives_a_line_with_empty_fields` | Gives the audit line component a server line that is not JSON and a server line with a JSON list. Expects two lines with each key of the daemon, the function `?` and empty values, and no text of the server line. | Audit line, `DESIGN 8.5` |
| `tests/test_daemon.py::test_reason_loses_the_free_text_of_the_client_and_of_a_grants_file` | Cleans reasons with unknown parameters, unknown members, the error text of a grants file, a fixed text of the daemon and a long text. Expects only the prefix for the first three, the fixed text unchanged, and 300 characters at most. | Audit line, `DESIGN 8.5` |
| `tests/test_daemon.py::test_the_daemon_has_only_secrets_get` | Makes the methods of the daemon. Expects only `secrets.get` with the credential handler. | `secrets.get` |
| `tests/test_daemon.py::test_bound_socket_gets_the_group_and_mode_0660` | Binds a socket and gives it the group of the current user. Expects mode `0660` and that group. Expects `ConfigError` for a group that does not exist. | `DESIGN 5.1` |
| `tests/test_vault_reader.py::test_store_failure_does_not_open_and_gives_no_text_of_the_store` | Reads a system with a mock of the credential store that fails with an error of the store. Expects `VaultUnavailable` with a fixed text that has the name of the error type and no text of the store. | Vault reader |
| `tests/test_admin.py::test_service_dropin_binds_each_clone_and_loads_the_one_passphrase` | Makes the drop-in of the service unit for a vault with a clone and a vault without a clone. Expects one `LoadCredentialEncrypted=` of the recipient, one bind of the clone to the vault path, and the bind of the deploy root at its own path. | `configure`, `DESIGN 9.2` |
| `tests/test_admin.py::test_socket_dropin_and_tmpfiles_entry_give_the_host_values` | Makes the drop-in of the socket unit and the tmpfiles entry. Expects `ListenStream=` and `SocketGroup=` of the configuration, and the socket folder with root, the group and mode `0750`. Expects `ConfigError` for the socket drop-in with bind activation. | `configure`, `DESIGN 9.2` |
| `tests/test_admin.py::test_enrol_runs_the_enrol_command_for_each_vault_without_a_key` | Runs the enrolment with a fake command `creds` for a vault with a key and a vault without a key, with files of root. Expects one call `creds --vault-home <clone> enrol <recipient> --provider systemd-creds`, a key file of mode `0644`, the new files given to the owner of the vault clone, and one next step with the approval and the fingerprint. | `configure` |
| `tests/test_admin.py::test_enrol_with_an_approval_gives_only_the_push` | Runs the enrolment with a fake command `creds` that approves at once. Expects a step without an approval and with the push for each vault. | `configure` |
| `tests/test_admin.py::test_enrol_stops_when_the_enrol_command_fails` | Runs the enrolment with a fake command `creds` that fails. Expects an error with the vault and the exit code. | `configure` |
| `tests/test_admin.py::test_configure_writes_the_host_files_enrols_and_restarts_the_units` | Runs `configure` with a host layout in a temporary folder, a fake path guard and fake host commands. Expects the socket drop-in, the service drop-in and the tmpfiles entry at their paths with the content of the configuration. Expects the commands in this order: `systemd-tmpfiles --create`, two enrolments, `daemon-reload`, `enable`, the restart of the socket unit and of the service unit. Expects a check of each clone with its parents and of its `vault.json`. | `configure` |
| `tests/test_admin.py::test_configure_refuses_a_clone_before_a_change` | Runs `configure` with a path guard that refuses a clone, then with a clone without `vault.json`. Expects `ConfigError`, no command and no drop-in. Runs it with bind activation. Expects `ConfigError`. | `configure` |
| `tests/test_admin.py::test_add_vault_and_remove_vault_change_the_configuration` | Adds a vault. Expects the vault with the mount below `/run/maya-creds-vaultkeeper-daemon/vaults/` and its clone in the configuration, and its bind in the service drop-in. Expects `ConfigError` for a name that exists and for a clone without `vault.json`. Removes a vault. Expects the configuration without it, the clone unchanged and the other values kept. Expects `ConfigError` for a vault that is not configured and for the last vault. Expects two runs of `configure`. | `add-vault NAME CLONE_PATH`, `remove-vault NAME` |
| `tests/test_admin.py::test_status_shows_each_vault_and_the_units` | Runs `status` with a clone with a key and without an approval, and a clone without a key. Expects the states `request` and `no key`, `opens no`, and the state of the two units. Adds the approval. Expects `opens yes (approved)`. | `status` |
| `tests/test_admin.py::test_service_unit_has_the_hardening` | Reads the service unit. Expects root without capabilities, `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ProtectHome=tmpfs`, `PrivateTmp=yes`, the system call filter, no IP addresses, only Unix sockets, no core dump, `LimitMEMLOCK=infinity`, `MemoryMax=1G`, the start command with the configuration file, the socket unit as requirement, and no bind and no credential. | `DESIGN 9.2` |
| `tests/test_admin.py::test_socket_unit_has_no_host_values` | Reads the socket unit. Expects owner root, mode `0660`, no `Accept`, and no `ListenStream=` and `SocketGroup=`. | `DESIGN 9.2` |

## 2. Component tests

None.

## 3. Functional tests

None.

## 4. Integration tests

| Test | Description | Verifies |
| --- | --- | --- |
| `tests/test_vault_reader.py::test_reads_each_secret_of_a_system` | Reads a system of a temporary vault through the credential store of maya-creds. Expects a `Credential` with each secret, the url `None` and no authority information. Expects `EntryNotFound` without the system name for an unknown system, and `EntryNotFound` for a vault that is not configured. | Vault reader |
| `tests/test_vault_reader.py::test_only_the_clone_key_of_the_recipient_opens_the_vault` | Makes a vault that only the clone key of another recipient opens. Expects `VaultUnavailable` without the system name for the recipient of the daemon. | Vault reader |
| `tests/test_vault_reader.py::test_the_clone_key_of_another_recipient_opens_its_vault` | Makes a vault that only the clone key of another recipient opens. Reads a system with a reader of that recipient. Expects the secrets. | Vault reader |
| `tests/test_vault_reader.py::test_entry_id_only_for_a_vault_that_opens` | Gets entry IDs from a vault that opens, a locked vault and a vault that is not configured. Expects the same ID of 32 characters for the same system, another ID for an unknown system, and no entry ID (`None`) for the locked vault and the vault that is not configured. Expects `VaultUnavailable` for a read of the locked vault. | Vault reader |
| `tests/test_vault_reader.py::test_missing_mount_does_not_open` | Configures a vault path that does not exist. Expects `VaultUnavailable`. | Vault reader |
| `tests/test_vault_reader.py::test_writes_no_access_log` | Reads a system. Expects no new line in `access.log` of the vault. | Vault reader |
| `tests/test_secrets_e2e.py::test_granted_vault_gives_the_secrets` | Sends two `secrets.get` requests for a granted vault on one connection. Expects the JSON-RPC result with the url `null`, an empty `authority_info` and each secret, and two audit lines `allowed` with exactly the keys `time`, `vault`, `function`, `entry_id`, `caller`, `result` and `reason`, an empty reason, two different entry IDs and the container ID of the caller. Expects no system name and no secret in the audit lines. | `secrets.get` |
| `tests/test_secrets_e2e.py::test_vault_that_is_not_granted_is_refused` | Grants only a second vault. Sends a request for the first vault, and a request of a caller without grants files. Expects `-32001` without a secret for both, the secrets of the second vault, and two refused audit lines with an entry ID. | `secrets.get` |
| `tests/test_secrets_e2e.py::test_unknown_system_and_vault_that_is_not_configured_are_refused` | Sends a request for an unknown system of a granted vault and for a granted vault that is not configured. Expects `-32001` for both, and no system name in the audit lines. | `secrets.get` |
| `tests/test_secrets_e2e.py::test_granted_vault_that_does_not_open_fails` | Makes a granted vault with an enrolment request of the daemon, a vault without a key of the daemon, and a mount without a vault. Expects `-32002` for each, `-32001` for a vault that is not granted, and an audit line `failed` with the vault name, an empty entry ID and without the system name. | `secrets.get` |
| `tests/test_secrets_e2e.py::test_invalid_params` | Sends a request without `entry`, without `vault`, with an unknown parameter, with a vault that is not a vault name, with an empty entry, with an entry of 257 characters and with an entry that is not a text. Expects `-32602` for each, and the secrets for the next request on the same connection. | `secrets.get` |
| `tests/test_secrets_e2e.py::test_no_audit_line_holds_a_system_name` | Runs the daemon for a caller with grants, a caller with a grants entry with a system, and a caller with a grants file that is not YAML and holds a system name. Sends for each a granted request, an unknown system, a locked vault, a vault that is not granted, a parameter named after a system, a vault parameter with a system name and a method named after a system. Then sends a request with a writable mount of the vault home. Expects in no audit line a system name, a secret name or a secret value, and the reasons of the grant, the unknown system, the locked vault, the unknown parameter, the file that is not valid and the writable mount. The end of each daemon of each integration test and QAS test does the same check on its audit lines. | `secrets.get` |
| `tests/test_secrets_e2e.py::test_writable_container_mount_is_refused` | Gives the test host a container with a writable mount of the vault home, of its parent or of the grants folder. Expects `-32001`. Gives it a read-only mount of the same path. Expects the secrets. | `secrets.get` |
| `tests/test_secrets_e2e.py::test_unknown_method_and_invalid_grants_file` | Sends an unknown method. Expects `-32601`. Sends a request of a caller whose grants entry gives a vault and a system. Expects `-32001`: the grants file is not valid. | `secrets.get` |
| `tests/test_ungranted_credential.py` | Runs the daemon with two temporary vaults and grants of one vault in the override file. Sends requests for a system of the other vault, for unknown systems of both vaults and for a vault that is not configured. Expects four equal `-32001` responses without a secret, four refused audit lines without a system name, and the secrets of the granted vault. | `secrets.get` |
| `tests/test_grants_tamper.py::test_grants_that_another_user_can_change_refuse_each_request` | Sends a granted request, then makes the grants folder writable for others, a grants file writable for others, the override file writable for others, or the grants file a link. Expects the secrets before the change and `-32001` for each request after the change. | `secrets.get` |
| `tests/test_grants_tamper.py::test_writable_container_mounts_refuse_each_request` | Gives the test host a container with a writable mount of the grants folder, the deploy root, each grants file, the vault home and the parent of the vault home, one at a time. Sends three granted requests for each. Expects `-32001` for each and 0 allowed requests. | `secrets.get` |

## 5. QAS tests

| Test | Description | Verifies |
| --- | --- | --- |
| `tests/qas/test_vault_update.py` | Replaces the files of the temporary vault with a vault with a new system and a changed secret while the daemon runs, as a git pull after a rotation of the master key does. Expects `-32001` for the new system before the change, and the new system and the new secret after the change. | QAS-007 |

## 6. Manual tests

| Test | Description | Verifies |
| --- | --- | --- |
| M-01 | Preconditions: the units are installed on the target host; a test container of a compose project runs as a user other than root, with a read-only root file system, `no-new-privileges` and the socket folder mounted read-only; its grants give a test vault. 1. Run `docker exec` in the test container to send a granted `secrets.get` through the read-only mount. Expected: the secrets. 2. Send the same request from a host shell. Expected: `-32001`. 3. Send it from a container with a label of `refused_labels`. Expected: `-32001`. 4. Send it from a container that runs as root. Expected: `-32001`. | QAS-004 |
| M-02 | Preconditions: a copy of `/etc/credstore.encrypted/` and `/var/lib/systemd/credential.secret` on another machine. 1. Run `systemd-creds decrypt` for the `.cred` file on the other machine. Expected: the decryption fails. | QAS-005 |
| M-03 | Preconditions: the daemon runs on the target host. 1. Send `SIGSEGV` to the main process of the daemon. Expected: the unit restarts. 2. Run `coredumpctl list` and look in `/var/lib/systemd/coredump/`. Expected: no dump of the daemon. | QAS-006 |
| M-04 | Preconditions: a test vault on the target host; the configuration names it with a clone; the daemon has no key in it. 1. Run `sudo maya-creds-vaultkeeper-daemon configure`. Expected: a request with a fingerprint, a key file of mode `0644` that belongs to the owner of the clone, and one `.cred` file. 2. Send a granted `secrets.get`. Expected: `-32002`. 3. Approve the request in another clone, push, pull on the host. Send the request again. Expected: the secrets, without a restart. 4. Run `maya-creds-vaultkeeper-daemon status`. Expected: the vault with `opens yes (approved)`, and both units enabled and active. | `secrets.get`, `configure`, `status` |

## 7. Other tests

| Test | Description | Verifies |
| --- | --- | --- |
| `tests/test_types.py::test_mypy_strict` | Static type check of `src/`, `tests/` and `conftest.py` with mypy in strict mode. No explicit `Any`. | `none` |
| `tests/test_types.py::test_no_explicit_any` | Reads each Python file of the project. Expects no name token `Any`. | `none` |
| `tests/test_package.py::test_control_fields` | Builds the package with `packaging/build-deb.sh` into a temporary folder in `.local_assets/`. Expects the file name with the version of `packaging/VERSION`, the package name, the version, the architecture `all`, the maintainer, the dependencies `python3 (>= 3.12)`, `python3 (<< 3.15)`, `python3-venv`, `maya-creds (>= 0.0.6)` and `systemd` in this order, the recommendation `libtss2-rc0t64` and an installed size. | `DESIGN 9.5` |
| `tests/test_package.py::test_files_modes_and_owners` | Reads the file list of the package. Expects exactly the code, `requirements.txt`, the two units in `/usr/lib/systemd/system/`, the admin command and the copyright file, and no link. Expects owner and group root for each entry, mode `0755` for each folder and the admin command, and mode `0644` for each other file. | `DESIGN 9.5` |
| `tests/test_package.py::test_shipped_files_are_the_files_of_the_project` | Compares `requirements.txt`, `src/main.py` and the two units of the package with the files of the project. Expects equal content. | `DESIGN 9.5` |
| `tests/test_package.py::test_wrapper_starts_the_admin_command_with_the_python_of_the_package` | Reads the admin command of the package. Expects a `sh` script with one command: `src/main.py admin` with each argument, through the Python of the virtual environment with `-B`. | `DESIGN 9.5` |
| `tests/test_package.py::test_maintainer_scripts` | Extracts the control archive. Expects `postinst`, `prerm` and `postrm` with mode `0755`, a `sh` script line and a valid syntax. Expects the pip install with `--no-input --disable-pip-version-check` and the check for a running systemd in `postinst`. | `DESIGN 9.5` |
| `.github/workflows/release.yml`, job `install-test` | Runs for a release tag in an `ubuntu:24.04` and an `ubuntu:26.04` container without a running systemd. Installs the `maya-creds` package of its latest GitHub release, then the package with its recommendations. Expects a successful installation. Runs the admin command with `--help`. Expects exit code 0. Runs `status` without a configuration. Expects exit code 1, the error line of the missing configuration and no traceback. Expects that the virtual environment imports maya-creds, peercred-rpc, PyYAML and docker, that `libtss2-rc0t64` is installed, and no bytecode cache in `src/`. Purges the package. Expects no folder `/opt/maya-creds-vaultkeeper-daemon`. | `DESIGN 9.5` |
| `tests/test_admin.py::test_files_have_no_host_names` | Reads the README, `run.sh`, the SDD documents except the ADL, the code, the tests and the units. Expects no word of a list of forbidden names, given as SHA-256 hashes, and no private LAN address. | `none` |

## 8. Open issues

None.
