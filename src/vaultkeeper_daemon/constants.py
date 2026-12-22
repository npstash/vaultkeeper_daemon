"""The fixed names and values of the daemon. A host gives each host value in the configuration file."""
from pathlib import Path
from typing import Final

SERVER_NAME: Final[str] = "maya-creds-vaultkeeper-daemon"   # the audit lines and the grants files <name>-grants.yaml
METHOD: Final[str] = "secrets.get"               # the method of the protocol and its key in a grants file
NAME_PATTERN: Final[str] = r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"   # a vault name and a recipient name
ENTRY_LENGTH_MAX: Final[int] = 256               # characters: the longest system name of a request

# The files of the package on the host.
PACKAGE: Final[str] = "maya-creds-vaultkeeper-daemon"
CONFIG_FILE: Final[Path] = Path("/etc/maya-creds-vaultkeeper-daemon/config.yaml")
SERVICE_UNIT: Final[str] = f"{PACKAGE}.service"
SOCKET_UNIT: Final[str] = f"{PACKAGE}.socket"
UNITS_FOLDER: Final[Path] = Path("/etc/systemd/system")
TMPFILES_FOLDER: Final[Path] = Path("/etc/tmpfiles.d")
DROPIN_NAME: Final[str] = "host.conf"
VAULT_MOUNT_ROOT: Final[Path] = Path("/run/maya-creds-vaultkeeper-daemon/vaults")   # the mount of an added vault

# The systemd credential of the key passphrase of a recipient, as the systemd-creds provider of maya-creds names it.
ENCRYPTED_FOLDER: Final[Path] = Path("/etc/credstore.encrypted")
CREDENTIAL_PREFIX: Final[str] = "credstore."
ENROL_PROVIDER: Final[str] = "systemd-creds"
