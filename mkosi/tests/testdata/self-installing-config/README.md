# Self-installing release configuration fixture

This complete configuration tree builds the self-installing release that the install tests write onto an installation medium.
It has a compressed erofs root with dm-verity in A/B slots, whose inactive slot is labelled `_empty`, as [A/B updates](../../../../docs/sysupdate-ab.md#partition-layout) describe.
It installs `systemd-repart` and `udev`, which the installer needs besides the essential packages.
Booted without the install addon, it powers off once its root is up, so the boot tests of an installed disk wait for the default readiness marker.
