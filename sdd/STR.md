# System Test Report (STR) — vaultkeeper_daemon

**SDD template version:** 2

## 1. Test run

| Item | Value |
| --- | --- |
| Commit | 0192684eec3b |
| Version of `maya-creds-vaultkeeper-daemon` | 0.0.4 |
| Date of the test run | 2026-12-26 |

## 2. Results

| Test framework | Tests passed |
| --- | --- |
| pytest | 89 |

### 2.1 Failed tests

None.

### 2.2 Expected failures

None.

### 2.3 Skipped tests

| Test | Reason |
| --- | --- |
| `.github/workflows/release.yml`, job `install-test` | It runs only in the release workflow, for a release tag. |

## 3. Line coverage

| Scope | Line coverage |
| --- | --- |
| Project | 88 % |
| `src/` | 88 % |
| `src/vaultkeeper_daemon/` | 90 % |
| `src/main.py` | 0 % |
| `src/vaultkeeper_daemon/__init__.py` | 100 % |
| `src/vaultkeeper_daemon/admin.py` | 89 % |
| `src/vaultkeeper_daemon/audit.py` | 95 % |
| `src/vaultkeeper_daemon/config.py` | 98 % |
| `src/vaultkeeper_daemon/constants.py` | 100 % |
| `src/vaultkeeper_daemon/daemon.py` | 53 % |
| `src/vaultkeeper_daemon/secrets_get.py` | 100 % |
| `src/vaultkeeper_daemon/vault_reader.py` | 100 % |
