# Target disk configuration fixture

This complete configuration tree builds the release that the multi-phase boot test copies onto a blank target disk.
It boots into `rules-mkosi-target-disk.target`, whose service runs `/usr/lib/rules-mkosi-test/target-disk` with the serial console as its terminal and powers off:

- Booted from a USB drive, it asks on the console before it copies its ESP and root with `systemd-repart --empty=require` onto the one disk whose `DEVPATH` is below the PCI Express root port in slot 6, and writes an EFI variable.
- Booted from that disk, it reports the disk and the EFI variable.

It prints the `DEVPATH` of every disk first.
The root is an uncompressed read-only erofs without dm-verity, so systemd-gpt-auto-generator mounts the root of whichever disk the system booted from.
