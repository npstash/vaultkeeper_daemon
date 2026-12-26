# Product Requirements Document (PRD) — vaultkeeper_daemon

**SDD template version:** 2/Service

## Terms

- **Vault:** an encrypted store of maya-creds. It holds systems with their secrets.
- **System:** one entry of a vault. It has a name, and it can have a url, authority information and secrets.
- **Service container:** a container of a compose project that is a client of the credential store of maya-creds.
- **Credential store:** the API of the library maya-creds that reads the systems of the vaults.
- **Caller:** the process that connects to the socket of the daemon and sends a request.
- **Deployer:** the person or the agent that writes the configuration and the grants files, runs the install steps and approves the enrolment of the daemon in each vault.
- **Admin command:** the command `maya-creds-vaultkeeper-daemon` of the package. It applies the configuration to the host and enrols the daemon in each vault.
- **Grant:** the permission of a caller to get the secrets of a whole vault. An entry of a grants file gives it.
- **Grants file:** the file `maya-creds-vaultkeeper-daemon-grants.yaml` or `maya-creds-vaultkeeper-daemon-grants.override.yaml` in the grants folder of a caller. It holds the grants of the caller.
- **Grants folder:** the folder that holds the grants files of a caller. The default is the compose working folder of the caller container.
- **Vault clone:** a git repository of the host that holds one encrypted vault and the encrypted clone key of the daemon.
- **Clone key:** the key of one clone of a vault. It opens the vault after the approval of the enrolment.
- **Key passphrase:** the passphrase that encrypts the clone key of the daemon.
- **Enrolment:** the steps that give the daemon a clone key in a vault: the request that the admin command makes, then the approval in another clone of the vault.

## 1. Goal and context

- **Problem:** Service containers need the secrets of the vaults of maya-creds. A container must hold no secret: no token, no key and no vault file.
- **Vision:** vaultkeeper_daemon is the credential daemon of maya-creds. It gives service containers the secrets of the vaults that their grants give.

## 4. Scope

### In scope

- The daemon: it identifies each caller, checks its grants and gives the secrets of the granted vaults through the method `secrets.get`.
- The admin command `maya-creds-vaultkeeper-daemon`: it applies the configuration to the host and enrols the daemon in each vault.
- The apt package `maya-creds-vaultkeeper-daemon`.

### Out of scope (non-goals)

- Protection against the deployer. The deployer is trusted and has root-equivalent access.
- A list method and a write method.
- The users, the groups and the sudoers files of the host. The host deployment makes them.

## 6. Drivers

- **D-01** — Protect against a compromised service container.
- **D-02** — Put no secret into a container. A caller holds no secret: the kernel and Docker identify each caller.
- **D-03** — A grant change takes effect with a normal deploy.
- **D-04** — A copy of the disk or of a backup gives no key passphrase of the daemon.
- **D-05** — No memory content of the daemon goes to disk.
- **D-06** — An update of a vault clone takes effect without a restart of the daemon.

## 7. Constraints

- **C-01** — Implement the server side of `secrets.openrpc.json` of maya-creds. Use only that document for the protocol.
- **C-02** — Keep grants out of the compose files.
- **C-03** — Keep each host value in the configuration file: the socket, its group, the grants place and the vaults.
- **C-04** — Use Python. Use only the public API of the libraries maya-creds and peercred-rpc.
- **C-05** — Create no user, no group and no sudoers file.
- **C-06** — Run the daemon as a host systemd unit, not as a container.

## 8. Open issues

None.
