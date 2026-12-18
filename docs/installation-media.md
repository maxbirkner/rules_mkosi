# Installation media

A self-installing release installs itself from a USB drive onto a device's internal disk.
The USB drive holds an installation medium: the release's own disk image with an install-mode addon, a pristine copy of the ESP and a target selector.
Booting it installs the release, verifies the copy and powers off.
[Self-installing images](design/0006-self-installing-images.md) describes the design, and the [API reference](api/defs.md#installer_medium) every attribute.

## Building a medium

The release must be an amd64 UEFI release image with an unsigned UKI, dm-verity and `self_installing = True`, which adds the installer to its root.
Its packages must include `systemd-repart` and `udev`.
Analysis cannot see the image's packages: a `qemu_ovmf_install_test` of the medium catches a missing tool, and otherwise the installer stops with `INSTALLER_TOOL_MISSING` before it writes to any disk.

```starlark
load("@rules_mkosi//mkosi:defs.bzl", "installer_addon", "installer_medium", "mkosi_image")

mkosi_image(
    name = "os",
    mode = "release",
    self_installing = True,
    unified_kernel_image = "unsigned",
    verity = "hash",
    # config_tree, debian_snapshot, release_seed and the other attributes of a release image.
)

installer_addon(name = "install")

installer_medium(
    name = "os_installer",
    addon = ":install",
    image = ":os",
    target_devpaths = ["/devices/pci0000:00/0000:00:1b.0/*"],
)
```

`bazel build //:os_installer --output_groups=raw_image` builds only the medium's disk image, `bazel-bin/os_installer.raw`.
The image and the medium share the release's partitions, so a medium adds no image build, and several media with different selectors can share one release.
The [release example](../e2e/smoke/example/README.md) builds a complete medium and installs it in QEMU with `qemu_ovmf_install_test`.

## Choosing `target_devpaths`

`target_devpaths` are glob patterns over udev's `DEVPATH` of the disk to install onto.
With exactly one matching disk, the installation runs unattended; with none or several, the installer asks on the console.
Without `target_devpaths`, it installs onto the only empty disk.

Find a disk's `DEVPATH` on the device, from the release or any live Linux system:

```console
$ udevadm info -q path -n /dev/nvme0n1
/devices/pci0000:00/0000:00:1b.0/0000:02:00.0/nvme/nvme0/nvme0n1
```

Keep the PCI Express root port, `0000:00:1b.0` here, and replace the rest with `*`: `/devices/pci0000:00/0000:00:1b.0/*`.

- A root port is a fixed function of the CPU or chipset on bus 0, wired to one M.2 slot or bay, so its address is the same on every unit of a device model.
- Kernel names such as `nvme0n1` and `nvme1n1` follow the order in which the kernel probes the controllers, which can change between boots.
- `/dev/disk/by-path` names the PCI bus number of the disk's controller (`0000:02:00.0` above), which is assigned in enumeration order, so it changes when a card or disk appears in front of it.
- `/dev/disk/by-id` names the disk's model and serial number, which differ between units.

For a disk on a SATA controller, keep the controller and the port instead, for example `/devices/pci0000:00/0000:00:17.0/ata2/*`.
Patterns start with `/devices/` and a bus without wildcards, so that no pattern matches every disk.

### Example: two identical NVMe disks

A device with two identical NVMe disks, one on the mainboard and one in a hot-swap bay, reports:

```console
$ udevadm info -q path -n /dev/nvme0n1
/devices/pci0000:00/0000:00:1d.0/0000:03:00.0/nvme/nvme0/nvme0n1
$ udevadm info -q path -n /dev/nvme1n1
/devices/pci0000:00/0000:00:1b.0/0000:02:00.0/nvme/nvme1/nvme1n1
```

Check which root port the mainboard slot uses, for example by booting with the bay empty, and select it:

```starlark
installer_medium(
    name = "os_installer",
    addon = ":install",
    image = ":os",
    target_devpaths = ["/devices/pci0000:00/0000:00:1b.0/*"],  # The mainboard slot, never the hot-swap bay.
)
```

The installer then installs onto the mainboard disk whichever kernel name it gets.
If that slot is empty, no disk matches, and the installer asks instead of writing to the disk in the bay.

The medium keeps the selector in `rules-mkosi/installer.conf` on its ESP, one `TargetDevpath=` line per pattern, so you can adapt a written medium to another device model without a rebuild.
The installer checks every line like `installer_medium` does and stops with `INSTALLER_CONFIG_INVALID` before it selects a disk otherwise.

## Writing the medium to a USB drive

Find the USB drive, whose transport is `usb`, and make sure that it is the drive you want to overwrite:

```console
lsblk -d -o NAME,SIZE,TRAN,MODEL
```

Write the medium and read it back to its size:

```console
sha256sum bazel-bin/os_installer.raw
sudo dd if=bazel-bin/os_installer.raw of=/dev/sdX bs=4M conv=fsync status=progress
sudo head -c "$(stat -L -c %s bazel-bin/os_installer.raw)" /dev/sdX | sha256sum
```

Both digests must match.
The backup GPT stays where the image ends rather than at the end of a larger drive; the kernel logs a warning about it, which is harmless for the medium.
[`mkosi burn`](https://github.com/systemd/mkosi/blob/main/mkosi/resources/man/mkosi.1.md) writes only an image that mkosi built from its own configuration, with `systemd-repart --copy-from`, which moves the backup GPT but changes the drive's digest and is not tested with media; use `dd`.

## What the operator sees

Boot the device from the USB drive, through the firmware's boot menu if needed.
The installer prints its progress on every active console, such as the serial console and, with `console=tty0` on the kernel command line, the screen.

When the selector matches exactly one disk, nobody needs to type anything:

```text
rules_mkosi: installing from /dev/sda at /devices/pci0000:00/0000:00:14.0/usb2/2-1/2-1:1.0/host0/target0:0:0/0:0:0:0/block/sda
rules_mkosi: installing onto /dev/nvme1n1 at /devices/pci0000:00/0000:00:1b.0/0000:02:00.0/nvme/nvme1/nvme1n1
rules_mkosi: verified /dev/nvme1n1p1
rules_mkosi: verified /dev/nvme1n1p2
rules_mkosi: verified /dev/nvme1n1p3
rules_mkosi: remove the installation medium before the next boot, which must start from /devices/pci0000:00/0000:00:1b.0/0000:02:00.0/nvme/nvme1/nvme1n1
rules_mkosi: installed example-os_1 on /devices/pci0000:00/0000:00:1b.0/0000:02:00.0/nvme/nvme1/nvme1n1
```

Then the device powers off.
Remove the medium before the next boot: the medium and the installed disk carry the same partition UUIDs, so the release must not see both.

### The prompt

When the selector matches no disk or several, or without one no disk or several disks are empty, the installer lists the candidate disks and the disks it excludes, with their size, model, serial number, emptiness and `DEVPATH`, and asks for the target.
On a laptop whose only internal disk holds another operating system, a medium without `target_devpaths` shows:

```text
rules_mkosi: candidate disks of at least 1679818752 bytes with 512-byte sectors:
rules_mkosi:   /dev/nvme0n1: 512110190592 bytes, model Example NVMe 512GB, serial S0EXAMPLE, not empty, /devices/pci0000:00/0000:00:1d.0/0000:03:00.0/nvme/nvme0/nvme0n1
rules_mkosi: 0 candidate disks are empty
rules_mkosi: type the kernel name of the disk to install onto, one of: nvme0n1; or abort
nvme0n1
rules_mkosi: type 'erase nvme0n1' to erase /dev/nvme0n1, which is not empty, or anything else to abort
erase nvme0n1
rules_mkosi: installing onto /dev/nvme0n1 at /devices/pci0000:00/0000:00:1d.0/0000:03:00.0/nvme/nvme0/nvme0n1
```

- Type the kernel name exactly, such as `nvme1n1`, and press Enter, on the serial console or on the device's keyboard if the kernel command line has `console=tty0`.
- Any other answer, such as an excluded disk, the medium, a partition or an empty line, is rejected and asked again.
- `abort` stops the installation.
- A disk that is not empty also needs `erase <name>`, such as `erase nvme1n1`, typed exactly, also with an erasing medium; anything else stops the installation and leaves the disk unchanged.
- Nobody answering within 10 minutes stops the installation.

### Errors

When the installer cannot install, it prints one `rules_mkosi: install failed: <CODE>: <reason>` line and powers off.
Only `INSTALLER_WRITE_FAILED`, `INSTALLER_VERIFY_FAILED` and an `INSTALLER_TARGET_CHANGED` after writing leave a disk changed.

| Code | Meaning | What to do |
| --- | --- | --- |
| `INSTALLER_TOOL_MISSING` | The release lacks a tool that the installer needs. | Add the `systemd-repart` and `udev` packages to the release. |
| `INSTALLER_CONFIG_INVALID` | The medium's command line or `rules-mkosi/installer.conf` is invalid. | Rebuild the medium, or fix the hand-edited `TargetDevpath=` line. |
| `INSTALLER_SOURCE_AMBIGUOUS` | No disk or several disks look like the medium. | Attach only one medium, and boot it through systemd-boot. |
| `INSTALLER_SOURCE_INVALID` | The medium lacks a partition of the release or has an extra one. | Rewrite the medium and check its digest. |
| `INSTALLER_TARGET_AMBIGUOUS` | No disk can hold the release. | Check the reasons in the list: too small, read-only, or another sector size than the medium. |
| `INSTALLER_ABORTED` | The operator typed `abort` or did not confirm erasing a disk. | Boot the medium again. |
| `INSTALLER_PROMPT_UNAVAILABLE` | The installer must ask, but cannot read any console. | Add `console=tty0` to the kernel command line, or attach a serial console. |
| `INSTALLER_PROMPT_TIMEOUT` | Nobody answered within 10 minutes. | Boot the medium again and answer. |
| `INSTALLER_TARGET_BUSY` | The target or one of its partitions is in use, for example as swap or a RAID member. | Detach or wipe the disk elsewhere. |
| `INSTALLER_TARGET_NOT_EMPTY` | The selector found a disk that is not empty, and the medium does not erase. | Use an [erasing medium](#erasing-media), or wipe the disk elsewhere. |
| `INSTALLER_TARGET_CHANGED` | The selected disk was replaced before the installer wrote it. | Boot the medium again. |
| `INSTALLER_WRITE_FAILED` | systemd-repart failed; its last lines follow. | Check the disk; it may be partially written. |
| `INSTALLER_VERIFY_FAILED` | A copied partition differs from the medium. | Check the disk and the medium; do not boot the target. |

## Erasing media

An ordinary medium only installs onto an empty disk.
To reinstall a device, build a separate medium with an erasing addon:

```starlark
installer_addon(
    name = "install_erasing",
    erase_target = True,
)

installer_medium(
    name = "os_reinstaller",
    addon = ":install_erasing",
    image = ":os",
    target_devpaths = ["/devices/pci0000:00/0000:00:1b.0/*"],
)
```

It overwrites the disk that its selector identifies without asking.
Keep erasing media separate from ordinary ones and label them: an ordinary medium never erases anything, whichever boot entry the firmware or an operator picks, so a medium left in a device cannot destroy data.
At the prompt, even an erasing medium needs `erase <name>`, because the prompt only appears when the selector failed.

## Secure Boot

For a [`secure_boot_signed_image`](secure-boot.md#signed-disk-images-and-key-auto-enrollment), sign the addon with the certificate that signed the image's UKI, like a UKI, and pass the signed addon to the medium:

```starlark
secure_boot_signing_request(
    name = "install_signing_request",
    certificate = "db.crt",
    image = ":install",
)

secure_boot_import_response(
    name = "install_signed",
    request = ":install_signing_request",
    signed_binary = "signed/install.efi",
)

installer_medium(
    name = "os_installer",
    addon = ":install_signed",
    image = ":os_signed",  # The secure_boot_signed_image of :os.
    target_devpaths = ["/devices/pci0000:00/0000:00:1b.0/*"],
)
```

Add the addon's request to your [signing manifest](secure-boot.md#signing-in-ci).
Analysis fails for an unsigned addon on a signed image, a signed addon on an unsigned image, and an addon signed with another certificate.
systemd-stub only applies an addon that the firmware verifies, so a medium without a valid signature boots the release normally instead of installing it.

With `auto_enroll_keys` and a device in Setup Mode, systemd-boot enrolls the keys from the medium on its first boot, as it would from the installed disk, and resets; the medium then boots with Secure Boot enforced and installs.
The installed disk carries the same keys on its pristine ESP, which systemd-boot ignores once the firmware has left Setup Mode.
Neither of these steps is tested yet on hardware or in QEMU ([#292](https://github.com/maxbirkner/rules_mkosi/issues/292)).

## Units that must not run while installing

The medium boots the release itself, with a volatile root and `systemd.unit=rules-mkosi-install.target`.
Units that the installation target pulls in anyway, or that must never run on the medium, such as a first-boot TPM enrollment or a unit that formats a data disk, add:

```ini
[Unit]
ConditionKernelCommandLine=!rules_mkosi.install
```

## Limitations

- UEFI only: the installer relies on UEFI variables and a GPT ESP, so `firmware = "bios"` images cannot be installed this way.
- Only x86-64 is tested.
- Install mode is a command-line addon rather than a UKI profile, because Debian 13's systemd-boot cannot select a profile of a boot-counted UKI ([#297](https://github.com/maxbirkner/rules_mkosi/issues/297)).
- The installer creates no firmware boot entry: the firmware boots the installed disk from its removable-media path, `EFI/BOOT/BOOTX64.EFI`.
  Firmware that keeps a boot entry of a previous operating system on that disk should fall back to that path; the [hardware qualification](hardware-qualification.md) checks it.
- The target must have the same logical sector size as the USB drive, usually 512 bytes, for which mkosi builds the ESP by default: the installer excludes a disk with 4096-byte sectors, because firmware does not mount a FAT ESP of another sector size.
- The installer installs onto one disk; RAID, several disks, network installation and factory reset are out of scope.
