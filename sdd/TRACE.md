# Requirement Trace (TRACE) — vaultkeeper_daemon

**SDD template version:** 2/Service

## Terms

None.

## 1. Requirements

| DESIGN item | Container | Component | Module |
| --- | --- | --- | --- |
| DESIGN 6.1: secrets.get | Daemon | Server | — |
| DESIGN 6.1: secrets.get | Daemon | Credential handler | `src/vaultkeeper_daemon/secrets_get.py` |
| DESIGN 6.1: secrets.get | Daemon | Vault reader | `src/vaultkeeper_daemon/vault_reader.py` |
| DESIGN 6.1: Admin command | Admin command | — | `src/vaultkeeper_daemon/admin.py` |
| DESIGN 6.2 | Daemon | Credential handler | `src/vaultkeeper_daemon/secrets_get.py` |
| DESIGN 6.2 | Daemon | Vault reader | `src/vaultkeeper_daemon/vault_reader.py` |
| DESIGN 6.2 | Daemon | Audit line | `src/vaultkeeper_daemon/audit.py` |
| DESIGN 8.1 | Daemon | — | `src/vaultkeeper_daemon/config.py` |
| DESIGN 8.1 | Daemon | — | `src/vaultkeeper_daemon/daemon.py` |
| DESIGN 8.1 | Admin command | — | `src/vaultkeeper_daemon/admin.py` |
| DESIGN 8.2 | Daemon | Server | — |
| DESIGN 8.2 | Daemon | Credential handler | `src/vaultkeeper_daemon/secrets_get.py` |
| DESIGN 8.3 | Daemon | Server | — |
| DESIGN 8.3 | Daemon | Credential handler | `src/vaultkeeper_daemon/secrets_get.py` |
| DESIGN 8.4 | Daemon | — | `packaging/` |
| DESIGN 8.4 | Daemon | — | `systemd/` |
| DESIGN 8.4 | Admin command | — | `src/vaultkeeper_daemon/admin.py` |
| DESIGN 8.5 | Daemon | Audit line | `src/vaultkeeper_daemon/audit.py` |

## 2. Open issues

None.
