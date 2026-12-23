# System Test Report (STR) — vaultkeeper_daemon

## 1. Test run

| Item | Value |
| --- | --- |
| Commit | 48c82ab099bf + changes |
| Version of `maya-creds-vaultkeeper-daemon` | 0.0.4 |
| Date of the test run | 2026-12-24 |

## 2. Results

Tests passed: 87

### 2.1 Failed tests

None.

### 2.2 Skipped tests

| Test | Reason |
| --- | --- |
| M-01 | Manual test. It needs the target host with the units and a compose container. |
| M-02 | Manual test. It needs the credential files of the target host. |
| M-03 | Manual test. It needs the daemon on the target host. |
| M-04 | Manual test. It needs the target host and a test vault. |
| `.github/workflows/release.yml`, job `install-test` | It runs only in the release workflow, for a release tag. |

## 3. Line coverage

| Scope | Line coverage |
| --- | --- |
| Project | 87 % |
| Server | Not measured: the server is the library peercred-rpc |
| Credential handler | 100 % |
| Audit line | 89 % |
| Vault reader | 94 % |
| Assembly | 43 % |
| Admin command | 89 % |
| Configuration | 98 % |
