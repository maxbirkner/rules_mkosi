# Design: self-installing images

- **Status:** Accepted
- **Date:** 2026-12-16
- **Issue:** [#265](https://github.com/maxbirkner/rules_mkosi/issues/265)

## Context

A release image updates itself through A/B slots, but only once it is on the device's disk.
Getting it there is out of scope today ([0002](0002-os-build-foundation.md) lists "no complete installer" as a risk of mkosi).
Writing `raw_image` with a disk duplicator before the drive is mounted works, but needs the drive out of the device, and an in-place reimage over SSH needs a running operating system that a new device does not have.

Devices that leave the factory with empty disks need a way to install a release from removable media, without a keyboard or screen in the common case.
Some of them have several identical disks, for example two M.2 NVMe drives of the same model, one of them in a hot-swap bay, and their kernel names (`nvme0n1`, `nvme1n1`) swap between boots.

## Decisions

- **The release installs itself.** There is no separate installer image: the release that runs on the device is also the installer, built and signed once.
  This is the "self-replicating" model that `CopyBlocks=auto` in [repart.d(5)](https://www.freedesktop.org/software/systemd/man/latest/repart.d.html) is meant for and that [ParticleOS](https://github.com/systemd/particleos) uses.
- **Install mode is a command-line addon that only the medium carries.** `installer_addon` builds a [systemd-stub addon](https://uapi-group.org/specifications/specs/unified_kernel_image/#addon-uki-format) whose `.cmdline` boots a volatile system that only runs the installer, and `installer_medium` places it at `loader/addons/rules-mkosi-install.addon.efi` on the medium's ESP.
  systemd-stub loads every `\loader\addons\*.addon.efi` for every UKI that it boots and appends its command line to the UKI's own, also when the UKI has an embedded `.cmdline`; with Secure Boot it loads the addon through the firmware's `LoadImage()`, so only an addon that the firmware verifies applies ([`load_all_addons()`](https://github.com/systemd/systemd/blob/v257.13/src/boot/stub.c#L1001-L1036) and [`load_addons()`](https://github.com/systemd/systemd/blob/v257.13/src/boot/stub.c#L537-L610) in v257.13).
  The release's UKI is unchanged and the target's ESP, copied from the pristine ESP, has no addon, so the installed release never boots in install mode.
  A Secure Boot medium carries the addon signed with the UKI's certificate through the existing signing-request flow, so installing needs no unsigned code.
- **An installation medium is a derived artifact.** `installer_medium` turns a release's disk image into a medium for a USB drive: the same partitions, a pristine copy of the ESP, the target selector, and the addon, so that every boot of the medium installs.
  Erasing a target that is not empty needs a separate medium with the addon of `installer_addon(erase_target = True)`; nothing on the boot menu of an ordinary medium erases.
- **systemd-repart writes the target.** The installer generates partition definitions at run time that copy the release's partitions block by block with their type, UUID, label, size and flags, checks that the target is empty itself, and runs `systemd-repart --empty=require` against the target, or `--empty=force` when erasing it.
- **The consumer selects the target disk by its hardware path.** `target_devpaths` are glob patterns over udev's `DEVPATH`, such as `/devices/pci0000:00/0000:00:06.0/*` for the disk behind one PCI root port.
  With exactly one matching disk the installation is unattended; otherwise the installer asks on the console.

Rejected alternatives:

- **A separate installer image** carrying the release as a file keeps the release free of installer code and the medium free of the release's partition UUIDs, but needs a second image build per release, a second kernel and initrd to qualify, and its own Secure Boot signature.
- **`systemd-repart --copy-from=<medium>`** copies every partition of the medium, including a pristine ESP that must not become a second ESP and any state partition that booting the medium in the normal profile created; generated definitions copy exactly the release's partitions.
- **"Install" UKI profiles in the release** would sign install mode into the release's UKI and let a medium select it with `default` in `loader.conf`.
  But systemd-boot 257.10 to 257.13, which Debian 13 ships, and 258.1 to 258.2 replace the entry ID of every profile of a UKI whose file name has a boot counter with the file name without the counter, so no `default`, `LoaderEntryDefault` or one-shot entry can tell the profiles apart, and the entries of profiles after the first sort before the default profile.
  A QEMU boot of a boot-counted multi-profile UKI confirmed that systemd-boot 257.13 then boots profile 1, not profile 0: a release with "Install" profiles would boot the installer on the target's first boot and on the first boot after every A/B update.
  systemd fixed it in [941b91600c](https://github.com/systemd/systemd/commit/941b91600cd57b19f4c6c8624459aec5a3e22014), released in 258.3 and 259 ([the faulty rewrite in v257.13](https://github.com/systemd/systemd/blob/v257.13/src/boot/boot.c#L1362-L1365), [the fix in v259](https://github.com/systemd/systemd/blob/v259/src/boot/boot.c#L2323-L2331)).
  UKI profiles stay available to consumers, but install mode does not depend on them.
- **`dd` of the whole image** leaves the backup GPT in the middle of a larger disk and has no notion of an empty target.
- **Kernel device names or `/dev/disk/by-path`** are not stable: kernel names follow probe order, and `by-path` names the PCI bus number of the endpoint, which changes when a card is added in front of it; a root port's address does not.

## UKI profiles

UKI profiles are useful on their own, so release images support `UnifiedKernelImageProfiles=` and `mkosi.uki-profiles/` from the consumer's configuration.
mkosi combines the base `.cmdline` with each profile's `Cmdline=`, so every profile keeps the release's `roothash=`.

- The UKI metadata describes the sections of every profile instead of the last section of each name, and requires `roothash=` in the `.cmdline` that applies to every profile.
- `sysupdate_payload`, `secure_boot_signing_request` and the ESP manifest treat a multi-profile UKI like any other UKI: one PE file, signed as a whole.
- A profile's `SignExpectedPcr=` is enabled by default, and mkosi 27.1 needs ukify 258 to build a profile that disables it, while the Debian 13 tools ship ukify 257.
  PCR signing needs a key, which release mode already rejects, so release mode sets `SignExpectedPcr=no` in the main configuration, which turns it off for the whole UKI, and leaves the profiles' setting at its default; validation rejects a profile that sets it.

## Install mode

`mkosi_image(self_installing = True)` adds the installer to the image's root through the existing `rootfs_payloads` mechanism; the release's UKI stays as it is.
It requires `verity = "hash"`, because the installer finds the release's root and verity partitions by the UUIDs that systemd-repart derives from `roothash=`, and `MkosiImageInfo.self_installing` reports it, so that `installer_medium` rejects an image without the installer during analysis.
The payloads are `/usr/libexec/rules-mkosi-install`, `rules-mkosi-install.service`, `rules-mkosi-install.target` and a drop-in that skips `systemd-firstboot.service` in install mode: an image without first-boot settings otherwise waits for a key press on the console before the installer starts.
`installer_addon` builds the addon that starts it, with ukify and the x86-64 addon stub of the pinned Debian tools:

| `erase_target` | Extra command line |
| --- | --- |
| `False`, the default | `rules_mkosi.install=require` and the common arguments |
| `True` | `rules_mkosi.install=force` and the common arguments |

The common arguments are `systemd.volatile=overlay`, `rd.systemd.mask=systemd-repart.service`, `systemd.mask=systemd-repart.service`, `systemd.mask=systemd-bless-boot.service` and `systemd.unit=rules-mkosi-install.target`.
They keep the medium unchanged: the root stays read-only under a tmpfs overlay, systemd-repart creates no state partition on the medium, and the medium's boot entry is not blessed.

The installer itself is a POSIX shell script that uses only tools that a self-installing image must contain: `systemd-repart`, `udevadm`, `lsblk`, `wipefs`, `mount` and coreutils, so a Debian image needs the `systemd-repart` and `udev` packages besides the essential ones.
Analysis cannot see the image's packages, so the boot test of every self-installing image checks them, and the script fails with `INSTALLER_TOOL_MISSING` before it touches a disk.

`rules-mkosi-install.service` runs only with `rules_mkosi.install=` on the kernel command line.
It is a `Type=exec` service, so its start job ends once the installer runs, and systemd does not print `Job ... running` status lines on the console over the prompt while the installer waits for an answer.
The installer prints its progress on every console in `/sys/class/tty/console/active`, so on the serial console and on the screen, and powers the device off when it has installed the release.
When it cannot, it prints one `rules_mkosi: install failed: <CODE>: <reason>` line and powers off as well, rather than halting: an unattended device then ends every installation switched off, and a boot test can wait for the power-off in both cases.

| Code | Reason |
| --- | --- |
| `INSTALLER_TOOL_MISSING` | The image lacks a tool that the installer needs. |
| `INSTALLER_CONFIG_INVALID` | The command line has no `rules_mkosi.install=require` or `force`, or no SHA-256 `roothash=`, or the medium's ESP has no valid `rules-mkosi/installer.conf`, for example a hand-edited `TargetDevpath=` with whitespace or a wildcard bus. |
| `INSTALLER_SOURCE_AMBIGUOUS` | No disk or several disks hold both the boot partition and a pristine ESP. |
| `INSTALLER_SOURCE_INVALID` | The source disk lacks the partitions of `roothash=`, or has a partition that is not part of the release or whose label the installer cannot write. |
| `INSTALLER_TARGET_AMBIGUOUS` | No disk can hold the release, so there is no candidate to ask for. |
| `INSTALLER_ABORTED` | The operator typed `abort` at the prompt, or did not confirm erasing a disk that is not empty. |
| `INSTALLER_PROMPT_UNAVAILABLE` | The installer must ask for the target, but no console is active or none of the active consoles can be opened. |
| `INSTALLER_PROMPT_TIMEOUT` | Nobody answered the prompt within 10 minutes. |
| `INSTALLER_TARGET_BUSY` | The target or one of its partitions is mounted, used as swap or held by another device. |
| `INSTALLER_TARGET_NOT_EMPTY` | The target is not empty and the addon does not erase it. |
| `INSTALLER_TARGET_CHANGED` | The disk at the target's `DEVPATH` has another disk sequence number or serial number than when the installer listed it as a candidate. |
| `INSTALLER_WRITE_FAILED` | systemd-repart failed; its last lines follow. |
| `INSTALLER_VERIFY_FAILED` | A copied partition is missing on the target or differs from its source. |

Consumer units that must not run while installing, for example a first-boot TPM enrollment or a unit that formats a data disk, add `ConditionKernelCommandLine=!rules_mkosi.install`.
[Installation media](../installation-media.md#units-that-must-not-run-while-installing) lists this contract for users.

The addon is a PE/COFF binary with a `.cmdline` section and no kernel.
`secure_boot_signing_request(image = <the installer_addon>)` requests its signature like that of a UKI, with the addon's ESP path on the medium, and `secure_boot_import_response` imports it.

## The installation medium

```starlark
load("@rules_mkosi//mkosi:defs.bzl", "installer_addon", "installer_medium", "mkosi_image")

mkosi_image(
    name = "os",
    self_installing = True,
    # Other attributes of a release image.
)

installer_addon(name = "install")

installer_medium(
    name = "os_installer",
    addon = ":install",  # For a secure_boot_signed_image, the secure_boot_import_response of the addon.
    image = ":os",  # Or a secure_boot_signed_image of it.
    target_devpaths = ["/devices/pci0000:00/0000:00:06.0/*"],
)
```

`installer_medium` copies the disk image and changes three things; the changes to the ESP use the tools that `secure_boot_signed_image` already uses:

- It appends a partition labelled `rules-mkosi-pristine-esp` that holds a block copy of the ESP as built.
  Booting the medium changes its ESP: systemd-boot counts down the tries in the UKI's file name and writes `loader/random-seed`, and the medium's ESP also holds the addon and the selector.
  The target gets the pristine copy, so its first boot counts its tries from the start, it has no addon, and no two devices share a random seed.
  The partition has its own type, `d71184bb-51e4-4ece-9f9e-1eb46f515241`, so it is neither a second ESP nor a generic Linux data partition that a `repart.d` definition of the release could adopt, and GPT attribute bit 1, which tells firmware not to produce a block I/O protocol for it; [edk2 skips such partitions](https://github.com/tianocore/edk2/blob/edk2-stable202411/MdeModulePkg/Universal/Disk/PartitionDxe/Gpt.c#L739-L744), so firmware never mounts or boots the copy.
- It writes `rules-mkosi/installer.conf` into the medium's ESP with the target selector, so that one release serves hardware with different disk layouts without a rebuild.
- It writes the addon to `loader/addons/rules-mkosi-install.addon.efi` on the medium's ESP, so every UKI that systemd-boot starts from the medium boots in install mode, whichever entry is the default.

The medium is a disk image for `dd` or [`mkosi burn`](https://github.com/systemd/mkosi/blob/main/mkosi/resources/man/mkosi.1.md); its output group `raw_image` matches `mkosi_image`.
It returns its own partition metadata, because the appended partition changes the image's, and no `MkosiImageInfo`, so that a medium cannot be passed where a release is expected.

`installer_medium` follows the signing-variant rules of [image versions](../sysupdate-ab.md#versions-derived-from-the-inputs): an image that declares signing material must be passed as the `secure_boot_signed_image` that signs it as declared, and an unsigned image must not declare any.
An unsigned image takes the unsigned addon, and a `secure_boot_signed_image` takes the addon signed with the certificate that signed its UKI, which the `certificate_source` of both signed binaries shows.
The medium does not change the bytes that reach the target, which are the image's partitions and its ESP as built, so it does not change the release's version; the installer script that ships in the image is a build input and is covered like any other.

## Selecting the target disk

1. The source disk is the one disk that holds both a partition with the UUID in the `LoaderDevicePartUUID` EFI variable and a `rules-mkosi-pristine-esp` partition.
   A device that already runs the release has its ESP UUID on its own disk too, so the UUID alone is ambiguous; if no disk or several disks qualify, the installer stops with `INSTALLER_SOURCE_AMBIGUOUS`.
   The root and verity sources are the partitions on that disk with the UUIDs from `roothash=`, never a lookup through `/dev/disk/by-partuuid`.
2. Candidates are whole disks (`DEVTYPE=disk`) other than the source disk that are writable, at least as large as the release's partitions, and have the source disk's logical block size: the ESP is a FAT file system for that sector size, which firmware does not mount from a disk with other sectors, although its copy verifies.
   The installer lists a disk that it excludes for its sector size with the reason.
3. A disk is empty when neither it nor any of its partitions carries a partition table or a file system, LUKS, RAID, LVM or swap signature (`wipefs --no-act`), and nothing on it is mounted or held by another device.
   `systemd-repart --empty=require` alone only checks for a partition table and would overwrite a file system written directly onto the disk.
4. With `target_devpaths`, the target is the candidate whose `DEVPATH` matches a pattern.
   Without them, it is the only empty candidate.
   `rules-mkosi/installer.conf` is on a FAT ESP that an operator may edit, so the installer checks every `TargetDevpath=` line like `installer_medium` checks `target_devpaths`, one glob per line, starting with `/devices/` and a bus without wildcards, and of letters, digits and `/:._-+!,@~=*?[]^` only, and stops with `INSTALLER_CONFIG_INVALID` otherwise.
   An edit such as `TargetDevpath=/devices/pci0000:00/0000:00:06.0/ *` therefore cannot become a `*` that matches every disk.
   `rules-mkosi-install --check-selector <file>` checks a selector the same way without touching a disk.
5. If that gives exactly one disk, the installation continues unattended: onto an empty disk with `rules_mkosi.install=require`, onto any disk with `rules_mkosi.install=force`, and with `rules_mkosi.install=require` it stops with `INSTALLER_TARGET_NOT_EMPTY` before writing to a disk that is not empty.
   If it gives none or several, the installer lists every candidate with its kernel name, size, model, serial number, whether it is empty and `DEVPATH`, and every excluded disk with the reason, on every active console, and the operator types the kernel name of the target, as [the prompt](#the-prompt) describes.
   Choosing a disk that is not empty also needs `erase <name>` typed, with either mode, which switches this installation to `--empty=force`.
   Without any candidate, it stops with `INSTALLER_TARGET_AMBIGUOUS` after the list.
   With either mode, it stops with `INSTALLER_TARGET_BUSY` before writing to a disk that is mounted or in use.

The prompt is the only interactive step; a medium whose selector matches exactly one disk never waits for input.

### The prompt

```text
rules_mkosi: candidate disks of at least 1444937728 bytes with 512-byte sectors:
rules_mkosi:   /dev/nvme0n1: 1610612736 bytes, model QEMU NVMe Ctrl, serial target, not empty, /devices/pci0000:00/0000:00:06.0/0000:01:00.0/nvme/nvme0/nvme0n1
rules_mkosi:   /dev/nvme1n1: 1610612736 bytes, model QEMU NVMe Ctrl, serial spare, empty, /devices/pci0000:00/0000:00:07.0/0000:02:00.0/nvme/nvme1/nvme1n1
rules_mkosi:   excluded /dev/vda: 4096-byte sectors, unlike the medium, /devices/pci0000:00/0000:00:08.0/0000:03:00.0/virtio2/block/vda
rules_mkosi: 0 candidate disks match TargetDevpath=/devices/pci0000:00/0000:00:1d.0/*
rules_mkosi: type the kernel name of the disk to install onto, one of: nvme0n1 nvme1n1; or abort
nvme0n1
rules_mkosi: type 'erase nvme0n1' to erase /dev/nvme0n1, which is not empty, or anything else to abort
erase nvme0n1
rules_mkosi: installing onto /dev/nvme0n1 at /devices/pci0000:00/0000:00:06.0/0000:01:00.0/nvme/nvme0/nvme0n1
```

- The installer reads the answer from every console in `/sys/class/tty/console/active` at once: it starts one reader per console that opens the console's tty and reads one line, prints the prompt once every reader has opened its tty, because a tty discards input while nobody has it open, takes the first line that any console delivers and stops the other readers.
  So the operator can answer on the serial console and on the screen and keyboard of the device alike, with the tty's own echo and line editing.
  An end of file, such as Ctrl+D, also after a partial line, counts as an empty line, which the installer rejects; it asks again at most once a second, so that a console that hung up and only returns ends of file cannot flood the others.
  If no console is active, or no reader can open its console within 5 seconds, nobody can answer, and the installer stops at once with `INSTALLER_PROMPT_UNAVAILABLE` instead of waiting for the deadline.
  A screen and keyboard are a console only when the kernel command line has `console=tty0`, or no `console=` at all; with only `console=ttyS0`, the installer neither prints on the screen nor reads the keyboard.
  Ctrl+C typed on the serial console in QEMU only reaches the prompt as an empty line, because no console is the installer's controlling terminal; the installer also ignores `SIGINT`, `SIGQUIT` and `SIGTSTP`, so that no key can interrupt it or systemd-repart while it writes even if a console became one, and `abort` stops it at the prompt.
- `StandardInput=tty` with `TTYPath=/dev/console` would read only from the last `console=` device, which is the serial console when the command line names both; reading the consoles one after another would block on the first one.
  `systemd-ask-password` and Plymouth are designed for passwords and boot splashes, not for a choice that the installer must validate.
- An answer is the first line's words without control characters, separated by single spaces.
  The installer accepts only the exact kernel name of a listed candidate, never an excluded disk, the medium or a partition; it says why it rejects any other name, including an empty line, and asks again.
  `abort` stops with `INSTALLER_ABORTED`.
- An empty candidate installs right after its name.
  A candidate that is not empty needs a second line that is exactly `erase <name>`, also with `rules_mkosi.install=force`; anything else stops with `INSTALLER_ABORTED`, and the disk stays as it was.
  An erasing medium overwrites the disk that its selector identifies without asking, but the prompt only appears when the selector failed, for example on a device with two identical NVMe disks, where one mistyped digit would otherwise erase the data disk.
- The questions share one deadline of 10 minutes from the first one, so that an unattended device whose selector does not match, or a noisy serial line that repeatedly sends invalid names, never keeps it waiting forever; the installer then stops with `INSTALLER_PROMPT_TIMEOUT` and powers off.
  The deadline is fixed: an operator at the device answers within minutes, and a longer one would only keep an unattended device on longer.
- The installer records each candidate's disk sequence number, `DEVPATH` and serial number when it lists them, so the check before writing stops with `INSTALLER_TARGET_CHANGED` if the operator swapped the disk while the prompt waited.

## Copying the release

The installer writes one definition per partition to `/run/rules-mkosi-install/repart.d` and runs `systemd-repart --dry-run=no --empty=require|force --definitions=/run/rules-mkosi-install/repart.d <target>`.
It names the target as `/dev/disk/by-diskseq/<DISKSEQ>` with the disk sequence number from its selection, also when it reads the copies back, and checks right before writing and before verifying that this is still the disk at the selected `DEVPATH` with the selected serial number, so that a disk swapped in the meantime is never written:

| Source on the medium | Target partition |
| --- | --- |
| `rules-mkosi-pristine-esp` | The ESP, with the type, UUID, label and size of the medium's ESP |
| The root and verity partitions whose UUIDs the UKI's `roothash=` names | The same type, UUID, label, size and flags, copied with `CopyBlocks=` |
| Every root and verity partition labelled `_empty` | An empty partition with the same type, UUID, label, size and flags |

Each definition sets `UUID=`, `Label=` and equal `SizeMinBytes=` and `SizeMaxBytes=`, and the GPT attributes both as explicit `ReadOnly=`, `NoAuto=` and `GrowFileSystem=` values and as `Flags=` with all 64 bits, which agree.
The `_empty` slots keep their UUIDs too, so that the whole partition table matches the image's.
The installer reads the partitions' fields from udev (`ID_PART_ENTRY_*`) and their sizes from sysfs, and stops with `INSTALLER_SOURCE_INVALID` for any other partition on the source disk than the ESP, the pristine ESP, the partitions of `roothash=` and `_empty` slots.
Without the explicit values, systemd-repart applies its own defaults for the partition type, for example `GrowFileSystem=` on a root, on top of `Flags=`.
The target's partition table then matches the image's apart from the disk size and the backup GPT, which systemd-repart places at the end of the target; the install tests found the same partition numbers and offsets too.
The UUIDs must match because the UKI finds its root and verity partitions by the UUIDs that systemd-repart derived from the root hash.
The space after the last partition stays free for the release's own first-boot partitions, such as `var` from `/usr/lib/repart.d`.

After writing, the installer compares the SHA-256 digest of every copied partition, read with direct I/O past the page cache, with its source, prints `rules_mkosi: installed <image_id>_<image_version> on <DEVPATH>`, with `IMAGE_ID` and `IMAGE_VERSION` from the release's `os-release` or else the root's label, and powers off.
It does not reboot: the medium and the target now carry the same partition UUIDs, so the medium must be removed before the target's first boot, which the final message asks for.

## Boot tests

A public `qemu_ovmf_install_test` covers the flow in QEMU, so that no physical device is needed to develop it.
The existing boot tests boot a read-only snapshot of one disk and only read the serial console, so the install test keeps writable copies of the target disks, of the medium and of the UEFI variables across its phases:

1. It boots a writable copy of the medium as a USB drive (`usb-storage`) with target disks, each behind a PCI Express root port in a declared slot, and waits for `rules_mkosi: installed <release> on <DEVPATH>` with the `DEVPATH` below the root port of `expected_target`, and a clean power-off, within `install_timeout_seconds`.
   A target disk is blank, has a protective MBR and a GPT without partitions (`content = "gpt"`), or a LUKS2 header and no partition table (`content = "luks2"`), like a data disk that `systemd-repart --empty=require` alone would overwrite; the installer must treat both as not empty.
   `sector_size = 4096` gives a disk 4096-byte sectors.
2. Before booting again, it compares the partition table of the expected target with the release image's, entry by entry with type, UUID, label, offset, size and attributes, and the bytes of every partition not labelled `_empty`, which include the ESP as built, with the image's.
   Every other blank disk must still hold only zeros and every other disk its bytes from before the boot, and the medium must have its partition table and every partition except its ESP unchanged, which shows that the volatile root and the masked systemd-repart kept every write off the medium.
   It reads the GPTs with `partition_metadata.read_table`, which validates the headers, CRCs and ranges and reports the actual error, but does not require mkosi's 1 MiB alignment.
   After the target's first boot, first-boot partitions such as `var` legitimately change the partition table, so the comparison happens before it.
3. It boots the expected target disk alone with the same UEFI variables, attached through virtio-blk behind the same root port because OVMF does not reliably boot from QEMU's NVMe disks ([#294](https://github.com/maxbirkner/rules_mkosi/issues/294)), and waits for the release's `readiness_marker`.

With `expected_failure`, such as `INSTALLER_TARGET_NOT_EMPTY`, the test instead waits for the installer's `rules_mkosi: install failed: <code>:` line and a power-off, requires every target disk and the medium apart from its ESP to be unchanged, and boots nothing else.
The medium's boot has its own deadline, so the deadlines of both boots are added up rather than one deadline counted twice.
`expect_prompt` lists answers that the test types into the serial console, one each time a line that starts with `rules_mkosi: type` appears, and requires as many prompts before the installer's result.
The guest's kernel names of several NVMe or virtio disks follow their probe order, so `{<disk name>}` in an answer stands for the kernel name of that target disk, which the test reads from the last `DEVPATH` below the disk's root port that the installer listed; `erase {target}` confirms erasing the disk named `target`.

The root module tests a medium that selects one of two NVMe disks, a medium that refuses a disk with a LUKS2 volume, an erasing medium that overwrites a disk with a GPT, a disk with 4096-byte sectors as the only disk, and an image without systemd-repart.
At the prompt, it installs onto the second of two empty disks without a selector after asking again for an end of file, overwrites a disk with a GPT with an erasing medium only after `erase <name>`, keeps a disk with a LUKS2 volume without it with either medium, and rejects an excluded disk with 4096-byte sectors, a partition of the medium and the medium before `abort`.
`installer_selector_test` tests the parsing of hand-edited selectors and `installer_prompt_test` the prompt's consoles and confirmations on the host; `e2e/smoke` installs its example release (`//example:example_os_install_test`) and aborts at the prompt of the same medium when no disk matches its selector (`//example:example_os_prompt_test`).
`secure_boot = True` will run both phases with the Secure Boot-capable OVMF in setup mode, so that the keys that the medium enrolls are the ones that the target boots with; it waits for the enrollment hang of [#292](https://github.com/maxbirkner/rules_mkosi/issues/292).

Physical hardware is qualified with the `install-from-usb` check of the existing `uefi-removable-usb` class of the [hardware qualification](../hardware-qualification.md#installing-from-a-usb-drive) procedure.
A test-only medium in `e2e/smoke/hardware_test` lets a maintainer [try the flow on a laptop](../manual-install-test.md).

### Phases, USB media and target disks

The building blocks are private: `qemu_ovmf_phases_test` in `mkosi/private/qemu_ovmf_boot_test.bzl` and `_boot_phases` in `mkosi/private/boot_test.py`, which `qemu_ovmf_install_test` builds on.
`//mkosi/tests:target_disk_boot_test` exercises them with a release that copies itself from a USB drive onto a target disk, see [its configuration](../../mkosi/tests/testdata/target-disk-config/README.md).

- Each phase is its own QEMU process with its own readiness marker, and its logs are in a directory of its name in the test's undeclared outputs.
  The UEFI variable store and the target disks are copied or created once, in the test's scratch directory, and every phase uses them.
- A phase attaches the image or not, and any subset of the target disks, optionally through another controller than their own (`disk_interfaces`), and may have its own `boot_timeout_seconds`.
  `image_interface = "usb"` attaches a writable snapshot of the image, or for the install test a writable copy, as a removable `usb-storage` drive on a `qemu-xhci` controller, which QEMU places in the first free slot of `pcie.0`.
- A target disk is a sparse file of the declared size behind a virtio-blk or NVMe controller, whose serial number is the disk's name, behind its own `pcie-root-port` in the declared slot of `pcie.0`.
  QEMU turns writes of zeros into holes, so the files only grow by what the guest writes.
  On a busy host, QEMU's default `qemu64` CPU and OVMF `edk2-stable202605` sometimes find no boot option on a bootable NVMe disk or hang before the boot manager, while virtio-blk disks boot reliably, so a phase that boots from a target disk uses virtio-blk.
  The root ports come before every device that QEMU places itself, so they always get their slots.
- After a phase, a host-side check reads each target disk: `expect_partition_labels` reads the GPT with `partition_metadata.read_table`, `expect_blank` requires a disk to hold only zeros, `expect_unchanged` its bytes from before the phase, and the install test's `expect_installed` and `expect_image_unchanged` compare a disk with the release image and the medium with the original.
  A failed check ends the test with `TARGET_DISK_FAILURE` before the next phase.
- `serial_input` types a text into the serial console once a marker appears before readiness, through a FIFO that QEMU's serial character device reads (`input-path=`).
  `serial_input_devpaths` maps placeholders to `DEVPATH` prefixes, and each `{placeholder}` in a text is typed as the kernel name at the end of the last `DEVPATH` below its prefix that the serial console showed before the marker; the test fails with `SERIAL_INPUT_FAILURE` without one.

On a `q35` machine with OVMF and Debian 13's kernel 6.12, the disks get these `DEVPATH`s in the guest:

| Device | `DEVPATH` |
| --- | --- |
| USB drive, the image | `/devices/pci0000:00/0000:00:01.0/usb2/2-1/2-1:1.0/host6/target6:0:0/6:0:0:0/block/sda` |
| virtio-blk disk behind the root port in slot 6, with an NVMe disk in slot 7 or alone | `/devices/pci0000:00/0000:00:06.0/0000:01:00.0/virtio0/block/vda` |
| NVMe disk behind the root port in slot 7, with a virtio-blk disk in slot 6 | `/devices/pci0000:00/0000:00:07.0/0000:02:00.0/nvme/nvme0/nvme0n1` |
| NVMe disks behind the root ports in slots 6 and 7 | `/devices/pci0000:00/0000:00:06.0/0000:01:00.0/nvme/nvme0/nvme0n1` and `/devices/pci0000:00/0000:00:07.0/0000:02:00.0/nvme/nvme1/nvme1n1` |

The bus number behind a root port follows the order of the root ports, and the names `nvmeN`, `virtioN` and `vdX` follow the order in which the kernel probes the controllers, which is not fixed with several of them.
So the fixture selects its target with `/devices/pci0000:00/0000:00:06.0/*` and reports it by its PCI function, and only the second phase, with a single disk, expects a full `DEVPATH`.
The UKI of a Debian 13 release with mkosi's default initrd is about 140 MB, too large for OVMF to load into the 512 MiB that boot tests give amd64 guests by default, so the fixture boots with 2 GiB.

## Implementation order

1. UKI profiles in release images: validation, per-profile metadata and roothash checks, signing.
2. Boot tests: extra blank disks at declared PCI addresses, USB media, and a second boot from a disk that the first boot wrote.
3. `installer_addon` and `installer_medium` with the pristine ESP, the selector file and the addon, with artifact tests of its partition table and ESP.
4. `self_installing` with the unattended installer, and `qemu_ovmf_install_test` in the root module and `e2e/smoke`.
5. The console prompt and `expect_prompt`.
6. [User documentation](../installation-media.md) and a hardware qualification record of a physical installation.

## Out of scope

- Legacy BIOS images: installing relies on UEFI variables and a GPT ESP.
- Creating a UEFI boot entry for the target: firmware boots it from the removable-media path `EFI/BOOT/BOOTX64.EFI`, as it boots the image written by a disk duplicator today.
- Network installation (PXE or HTTP boot), installing onto several disks or RAID, and factory reset.
- arm64 images: nothing in the design is specific to x86-64, but only x86-64 is tested at first.

## Risks to verify during implementation

- ~~`systemd.volatile=overlay` on a dm-verity root in the Debian 13 initrd, and that masking `systemd-repart.service` in the initrd and the root is enough to keep every write off the medium.~~
  Resolved: the install tests boot the medium's dm-verity root with a tmpfs overlay, and the medium's partition table and every partition except its ESP stay unchanged.
- ~~systemd-boot 257's entry IDs for UKI profiles (`<file name>@<profile ID>`) and the `default` pattern across repeated boots of the medium.~~
  Resolved: Debian 13's systemd-boot cannot select a profile of a boot-counted UKI, so install mode is an addon instead of a profile, as the rejected alternatives describe; `installer_medium_boot_test` checks that the medium's kernel command line ends with the addon's.
- ~~systemd-repart 257 reproduces the type, UUID, label, size and every GPT attribute bit of each copied partition from the generated definitions.~~
  Resolved: the install tests compare every entry of the target's partition table with the image's.
- A target booted while the medium is still attached finds two partitions with each UUID; record which one the initrd picks, and fail the boot test if it can be the medium's.
- Firmware that keeps a stale boot entry of a previous operating system on the target falls back to the removable-media path.
- Secure Boot auto-enrollment already happens when a device in setup mode boots the medium, with the same keys that the target would enroll; confirm that the target then boots without enrolling again.
