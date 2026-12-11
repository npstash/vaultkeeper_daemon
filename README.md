# vaultkeeper_daemon

The credential daemon of maya-auth. It gives service containers the secrets of the vaults that their grants give.
A caller holds no secret: the kernel and Docker identify each caller.

- Design, configuration, installation and operation: [sdd/DESIGN.md](sdd/DESIGN.md)
- Configuration keys: [sdd/DESIGN.md, section 8.1](sdd/DESIGN.md#81-configuration)
- Installation: [sdd/DESIGN.md, section 9.6](sdd/DESIGN.md#96-installation)
- Quality attributes: [sdd/QAS.md](sdd/QAS.md)
- Test plan: [sdd/STP.md](sdd/STP.md)
- Decision log: [sdd/ADL.md](sdd/ADL.md)
