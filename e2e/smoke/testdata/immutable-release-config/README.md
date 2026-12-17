# Immutable release configuration fixture

This complete configuration tree exercises unsigned UKI and hash-only dm-verity
through the public release mode.
Package-manager cache and log trees are removed because their transient state
is not part of the release artifact.

`mkosi_config_tree` adds `../shared-tree` to both `mkosi.extra/` and
`mkosi.initrd.conf/mkosi.extra/`. Its executable systemd generator prints a
serial marker when the default initrd starts, and the root keeps it executable.

`mkosi.uki-profiles/10-initrd-shell.conf` adds a second UKI profile after the default one, which starts an emergency shell in the initrd instead of mounting the root.
The boot tests boot the default profile, so they reach the dm-verity root only if systemd-boot and systemd-stub select it.
`mkosi.uki-profiles/20-install.conf` adds the "Install" profile that `installer_medium` boots by default; it only appends a marker to the command line.
