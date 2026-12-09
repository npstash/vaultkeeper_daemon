# Quality Attribute Scenarios

## QAS-001 — Ungranted credential

- **Quality attribute:** Confidentiality
- **Source of stimulus:** A compromised service container
- **Stimulus:** Sends `secrets.get` for a vault that its grants do not give, or for a system that does not exist
- **Environment:** Normal operation
- **Artifact:** Daemon, credential handler
- **Response:** The daemon refuses the request and writes an audit line
- **Response measure:** The response contains no secret. The responses for a known system, for an unknown system and for a vault that is not configured are the same.
- **Related ADR:** n/a
- **Verification (test):** See [STP.md](STP.md), section 5.

## QAS-003 — Change of own grants

- **Quality attribute:** Integrity
- **Source of stimulus:** A user other than the owner, or a container with a writable mount, can change a grants folder, a grants file or a vault clone
- **Stimulus:** The client of that grants folder sends a request
- **Environment:** Normal operation
- **Artifact:** Daemon, grants check of peercred-rpc
- **Response:** The daemon refuses each request of that grants folder
- **Response measure:** 0 requests allowed while another user or a container can change the grants
- **Related ADR:** n/a
- **Verification (test):** See [STP.md](STP.md), section 5.

## QAS-004 — Caller that is not a compose container

- **Quality attribute:** Security (authentication)
- **Source of stimulus:** A host process, a container with a label of `refused_labels`, or a container that runs as root or can get privileges
- **Stimulus:** Connects to the socket of the daemon and sends a request
- **Environment:** Normal operation
- **Artifact:** Daemon, peer identification of peercred-rpc
- **Response:** The daemon refuses the request
- **Response measure:** 0 requests allowed
- **Related ADR:** n/a
- **Verification (test):** See [STP.md](STP.md), section 6.

## QAS-005 — Copy of the disk

- **Quality attribute:** Confidentiality at rest
- **Source of stimulus:** An attacker with a copy of the disk or of a backup
- **Stimulus:** Tries to decrypt the key passphrase of the daemon on another machine
- **Environment:** The copy is outside the target host
- **Artifact:** The `.cred` file, the clone keys of the daemon
- **Response:** The decryption fails
- **Response measure:** 0 key passphrases decrypted without the TPM of the target host
- **Related ADR:** n/a
- **Verification (test):** See [STP.md](STP.md), section 6.

## QAS-006 — Crash of the daemon

- **Quality attribute:** Confidentiality in memory
- **Source of stimulus:** A fault in the daemon
- **Stimulus:** The daemon crashes with a signal that usually writes a core dump
- **Environment:** Normal operation
- **Artifact:** Service unit of the daemon
- **Response:** No memory content of the daemon goes to disk
- **Response measure:** 0 core dump files and 0 core dumps in the journal
- **Related ADR:** n/a
- **Verification (test):** See [STP.md](STP.md), section 6.

## QAS-007 — Vault update

- **Quality attribute:** Modifiability
- **Source of stimulus:** The deployer
- **Stimulus:** Updates a vault clone with `git pull`, with a new system and a changed system
- **Environment:** The daemon runs
- **Artifact:** Vault reader
- **Response:** The daemon uses the new `vault.json` without a restart
- **Response measure:** The next `secrets.get` after the pull gives the new system and the changed secrets
- **Related ADR:** n/a
- **Verification (test):** See [STP.md](STP.md), section 5.

---

## Scenario register

| ID | Attribute | Measure | ADR | Test |
| :-: | :-: | :-: | :-: | :-: |
| QAS-001 | Confidentiality | No secret, same error for unknown and ungranted | n/a | `tests/qas/test_ungranted_credential.py` |
| QAS-003 | Integrity | 0 requests allowed | n/a | `tests/qas/test_grants_tamper.py` |
| QAS-004 | Security (authentication) | 0 requests allowed | n/a | M-01 |
| QAS-005 | Confidentiality at rest | 0 passphrases decrypted | n/a | M-02 |
| QAS-006 | Confidentiality in memory | 0 core dumps | n/a | M-03 |
| QAS-007 | Modifiability | New system available without restart | n/a | `tests/qas/test_vault_update.py` |

## Default values

None. The values are in [DESIGN.md](DESIGN.md), section 12.
