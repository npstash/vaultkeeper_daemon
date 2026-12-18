# Releases

## 0.0.3 — 2026-12-11 — 89683f99c4bd

### Functional changes
- The result of `secrets.get` is an object with `url`, `authority_info` and `secrets`.
- The daemon needs maya-auth 0.0.5. The audit line does not change.

## 0.0.2 — 2026-12-10 — c2cf03e6d60d

### Functional changes
- No change of the behaviour. The daemon needs maya-auth 0.0.2.

## 0.0.1 — 2026-12-10 — d9a17a1961ef

### Functional changes
- The daemon gives the secrets of a vault entry through the JSON-RPC method `secrets.get` on a Unix socket.
- A grant gives a whole vault to a caller container.
- The YAML configuration file sets the socket, the grants place and the vaults.
- The admin command has the verbs `configure`, `add-vault`, `remove-vault` and `status`.
- `configure` writes the systemd drop-ins, enrols the daemon in each vault and starts the units.
- The apt package `maya-auth-vaultkeeper-daemon` installs the daemon and the admin command.
- The daemon writes one audit line for each request, with the reason of a refusal.

### Quality attributes
- An ungranted or unknown entry gives the same error and no secret (QAS-001).
- A caller cannot change its own grants (QAS-003).
- Only a compose container can call the daemon (QAS-004).
- A copy of the disk does not decrypt a passphrase (QAS-005).
- The daemon writes no core dump (QAS-006).
- A new system in the vault is available without a restart (QAS-007).
