# Software Test Plan (STP) — vaultkeeper_daemon

**SDD template version:** 2

## Terms

None.

## Test environment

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

Each test with a temporary vault uses the real credential store of maya-creds. The tests with a daemon use also the real server of peercred-rpc.

Test data: the tests make each vault, each grants file and each configuration themselves. `tests/vaults.py` makes
temporary vaults through `maya_creds.testing`, with a clone key that has no key passphrase and with the systems
`Example API 01` and `Example DB 01`. Each name and each value is an example. The tests use no data of another source,
no keyring and no real vault.

Isolation:

- Each test writes only into its temporary folder in `.local_assets/pytest/`. The package test builds the package there.
- A test with a daemon changes the working folder to its temporary folder. The socket is in that folder.
- The tests use only Unix sockets. No test uses the network.
- The caches of pytest and of mypy and the coverage report are in `.local_assets/`.

## 1. Automatic tests

- **Framework:** pytest
- **Command:** `./run.sh test`. It makes the virtual environment `.venv/`, installs the test dependencies and runs the tests with the line coverage. `.venv/bin/python -m pytest` runs the same tests without the coverage.
- **Marks:** no mark selects tests. `forked`: the test runs in its own process, with pytest-forked. maya-creds allows one credential store in each process: each test that makes a vault reader has this mark. All daemons of one test use the same vault reader.
- **Needs:** `dpkg-deb` for `tests/test_package.py`. No test needs Docker, a TPM, root or the target host.

| Item | Tests |
| --- | --- |
| QAS-007 | `tests/qas/test_vault_update.py` |
| DESIGN 6.1 | `tests/test_daemon.py::test_the_daemon_has_only_secrets_get`, `tests/test_grants_tamper.py` |
| DESIGN 6.1: secrets.get | `tests/test_secrets_get.py`, `tests/test_secrets_e2e.py`, `tests/test_ungranted_credential.py`, `tests/test_vault_reader.py::test_entry_id_only_for_a_vault_that_opens` |
| DESIGN 6.1: Admin command | `tests/test_admin.py::test_service_dropin_binds_each_clone_and_loads_the_one_passphrase`, `tests/test_admin.py::test_socket_dropin_and_tmpfiles_entry_give_the_host_values`, `tests/test_admin.py::test_enrol_runs_the_enrol_command_for_each_vault_without_a_key`, `tests/test_admin.py::test_enrol_with_an_approval_gives_only_the_push`, `tests/test_admin.py::test_enrol_stops_when_the_enrol_command_fails`, `tests/test_admin.py::test_configure_writes_the_host_files_enrols_and_restarts_the_units`, `tests/test_admin.py::test_configure_refuses_a_clone_before_a_change`, `tests/test_admin.py::test_add_vault_and_remove_vault_change_the_configuration`, `tests/test_admin.py::test_status_shows_each_vault_and_the_units` |
| DESIGN 6.2 | `tests/test_secrets_get.py`, `tests/test_vault_reader.py::test_reads_each_secret_of_a_system`, `tests/test_vault_reader.py::test_only_the_clone_key_of_the_recipient_opens_the_vault`, `tests/test_vault_reader.py::test_the_clone_key_of_another_recipient_opens_its_vault`, `tests/test_vault_reader.py::test_missing_mount_does_not_open`, `tests/test_vault_reader.py::test_store_failure_does_not_open_and_gives_no_text_of_the_store`, `tests/test_daemon.py::test_audit_line_has_exactly_the_fields_of_the_daemon`, `tests/test_daemon.py::test_server_line_that_is_not_json_gives_a_line_with_empty_fields`, `tests/test_daemon.py::test_reason_loses_the_free_text_of_the_client_and_of_a_grants_file` |
| DESIGN 8.1 | `tests/test_config.py`, `tests/test_daemon.py::test_server_config_takes_the_values_of_the_configuration`, `tests/test_daemon.py::test_bound_socket_gets_the_group_and_mode_0660` |
| DESIGN 8.2 | `tests/test_secrets_get.py::test_grant_entry_gives_exactly_one_vault`, `tests/test_secrets_e2e.py::test_unknown_method_and_invalid_grants_file` |
| DESIGN 8.3 | `tests/test_secrets_e2e.py::test_granted_vault_gives_the_secrets`, `tests/test_secrets_e2e.py::test_vault_that_is_not_granted_is_refused` |
| DESIGN 8.4 | `tests/test_package.py::test_files_modes_and_owners`, `tests/test_package.py::test_wrapper_starts_the_admin_command_with_the_python_of_the_package`, `tests/test_admin.py::test_socket_dropin_and_tmpfiles_entry_give_the_host_values`, `tests/test_admin.py::test_enrol_runs_the_enrol_command_for_each_vault_without_a_key`, `tests/test_admin.py::test_configure_writes_the_host_files_enrols_and_restarts_the_units` |
| DESIGN 8.5 | `tests/test_daemon.py::test_audit_line_has_exactly_the_fields_of_the_daemon`, `tests/test_daemon.py::test_server_line_that_is_not_json_gives_a_line_with_empty_fields`, `tests/test_daemon.py::test_reason_loses_the_free_text_of_the_client_and_of_a_grants_file`, `tests/test_secrets_e2e.py::test_granted_vault_gives_the_secrets`, `tests/test_secrets_e2e.py::test_no_audit_line_holds_a_system_name` |
| DESIGN 9.2 | `tests/test_admin.py::test_service_dropin_binds_each_clone_and_loads_the_one_passphrase`, `tests/test_admin.py::test_socket_dropin_and_tmpfiles_entry_give_the_host_values`, `tests/test_admin.py::test_service_unit_has_the_hardening`, `tests/test_admin.py::test_socket_unit_has_no_host_values` |
| DESIGN 9.5 | `tests/test_package.py` |

## 2. Install test of the package

- **Framework:** GitHub Actions
- **Command:** the job `install-test` of `.github/workflows/release.yml`. A release tag starts the workflow.
- **Marks:** none
- **Needs:** an `ubuntu:24.04` container and an `ubuntu:26.04` container without a running systemd, and the `maya-creds` package of its latest GitHub release.

| Item | Tests |
| --- | --- |
| DESIGN 9.5 | `.github/workflows/release.yml` |

## 3. Manual tests

- **Framework:** manual
- **Needs:** the target host.

### M-01 — Caller that is not a compose container

Preconditions: the units are installed on the target host; a test container of a compose project runs as a user other than root, with a read-only root file system, `no-new-privileges` and the socket folder mounted read-only; its grants give a test vault.

1. Run `docker exec` in the test container to send a granted `secrets.get` through the read-only mount. Expected: the secrets.
2. Send the same request from a host shell. Expected: `-32001`.
3. Send it from a container with a label of `refused_labels`. Expected: `-32001`.
4. Send it from a container that runs as root. Expected: `-32001`.

### M-02 — Copy of the disk

Preconditions: a copy of `/etc/credstore.encrypted/` and `/var/lib/systemd/credential.secret` on another machine.

1. Run `systemd-creds decrypt` for the `.cred` file on the other machine. Expected: the decryption fails.

### M-03 — Crash of the daemon

Preconditions: the daemon runs on the target host.

1. Send `SIGSEGV` to the main process of the daemon. Expected: the unit restarts.
2. Run `coredumpctl list` and look in `/var/lib/systemd/coredump/`. Expected: no dump of the daemon.

### M-04 — Enrolment on the target host

Preconditions: a test vault on the target host; the configuration names it with a clone; the daemon has no key in it.

1. Run `sudo maya-creds-vaultkeeper-daemon configure`. Expected: a request with a fingerprint, a key file of mode `0644` that belongs to the owner of the clone, and one `.cred` file.
2. Send a granted `secrets.get`. Expected: `-32002`.
3. Approve the request in another clone, push, pull on the host. Send the request again. Expected: the secrets, without a restart.
4. Run `maya-creds-vaultkeeper-daemon status`. Expected: the vault with `opens yes (approved)`, and both units enabled and active.

| Item | Tests |
| --- | --- |
| QAS-004 | M-01 |
| QAS-005 | M-02 |
| QAS-006 | M-03 |
| DESIGN 6.1: secrets.get | M-04 |
| DESIGN 6.1: Admin command | M-04 |

## Open issues

None.
