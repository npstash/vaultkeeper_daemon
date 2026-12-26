# Quality Attribute Scenarios (QAS) — vaultkeeper_daemon

**SDD template version:** 2

## Terms

- **Vault:** an encrypted store of maya-creds. It holds systems with their secrets.
- **System:** one entry of a vault. It has a name, and it can have a url, authority information and secrets.
- **Deployer:** the person or the agent that writes the configuration and the grants files, runs the install steps and approves the enrolment of the daemon in each vault.
- **Vault clone:** a git repository of the host that holds one encrypted vault and the encrypted clone key of the daemon.
- **Clone key:** the key of one clone of a vault. It opens the vault after the approval of the enrolment.
- **Key passphrase:** the passphrase that encrypts the clone key of the daemon.
- **`.cred` file:** the file of the systemd credential that holds the key passphrase, encrypted with the key of the host and the TPM.
- **Enrolment:** the steps that give the daemon a clone key in a vault: the request that the admin command makes, then the approval in another clone of the vault.

---

## QAS-004 — Caller that is not a compose container

- **Quality attribute:** Security (authentication)
- **Source of stimulus:** A host process, a container with a label of `refused_labels`, or a container that runs as root or can get privileges
- **Stimulus:** Connects to the socket of the daemon and sends a request
- **Environment:** Normal operation
- **Artifact:** The socket of the daemon
- **Response:** The daemon refuses the request
- **Response measure:** 0 requests allowed

## QAS-005 — Copy of the disk

- **Quality attribute:** Confidentiality at rest
- **Source of stimulus:** An attacker with a copy of the disk or of a backup
- **Stimulus:** Tries to decrypt the key passphrase of the daemon on another machine
- **Environment:** The copy is outside the target host
- **Artifact:** The `.cred` file, the clone keys of the daemon
- **Response:** The decryption fails
- **Response measure:** 0 key passphrases decrypted without the TPM of the target host

## QAS-006 — Crash of the daemon

- **Quality attribute:** Confidentiality in memory
- **Source of stimulus:** A fault in the daemon
- **Stimulus:** The daemon crashes with a signal that usually writes a core dump
- **Environment:** Normal operation
- **Artifact:** The process of the daemon
- **Response:** No memory content of the daemon goes to disk
- **Response measure:** 0 core dump files and 0 core dumps in the journal

## QAS-007 — Vault update

- **Quality attribute:** Modifiability
- **Source of stimulus:** The deployer
- **Stimulus:** Updates a vault clone with `git pull`, with a new system and a changed system
- **Environment:** The daemon runs
- **Artifact:** The vault access of the daemon
- **Response:** The daemon uses the new `vault.json` without a restart
- **Response measure:** The next `secrets.get` after the pull gives the new system and the changed secrets

---

## Scenario register

| ID | Attribute | Measure |
| :-: | :-: | :-: |
| QAS-004 | Security (authentication) | 0 requests allowed |
| QAS-005 | Confidentiality at rest | 0 passphrases decrypted |
| QAS-006 | Confidentiality in memory | 0 core dumps |
| QAS-007 | Modifiability | New system available without restart |

## PRD map

| PRD entry | Scenarios |
| --- | --- |
| D-01 | QAS-004 |
| D-02 | QAS-004 |
| D-03 | none |
| D-04 | QAS-005 |
| D-05 | QAS-006 |
| D-06 | QAS-007 |
| C-01 | none |
| C-02 | none |
| C-03 | none |
| C-04 | none |
| C-05 | none |
| C-06 | none |

## Open issues

None.

## Default values

None.
