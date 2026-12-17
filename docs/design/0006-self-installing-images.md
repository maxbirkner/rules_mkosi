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
`installer_addon` builds the addon that starts it, with ukify and the x86-64 addon stub of the pinned Debian tools:

| `erase_target` | Extra command line |
| --- | --- |
| `False`, the default | `rules_mkosi.install=require` and the common arguments |
| `True` | `rules_mkosi.install=force` and the common arguments |

The common arguments are `systemd.volatile=overlay`, `rd.systemd.mask=systemd-repart.service`, `systemd.mask=systemd-repart.service`, `systemd.mask=systemd-bless-boot.service` and `systemd.unit=rules-mkosi-install.target`.
They keep the medium unchanged: the root stays read-only under a tmpfs overlay, systemd-repart creates no state partition on the medium, and the medium's boot entry is not blessed.

The installer itself is a POSIX shell script that uses only tools that a self-installing image must contain: `systemd-repart`, `udevadm`, `lsblk`, `wipefs` and coreutils.
Analysis cannot see the image's packages, so the boot test of every self-installing image checks them, and the script fails with `INSTALLER_TOOL_MISSING` before it touches a disk.

Consumer units that must not run while installing, for example a first-boot TPM enrollment or a unit that formats a data disk, add `ConditionKernelCommandLine=!rules_mkosi.install`.
The documentation lists this contract next to the addon.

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
2. Candidates are whole disks (`DEVTYPE=disk`) other than the source disk that are writable and at least as large as the release's partitions.
3. A disk is empty when neither it nor any of its partitions carries a partition table or a file system, LUKS, RAID, LVM or swap signature (`wipefs --no-act`), and nothing on it is mounted or held by another device.
   `systemd-repart --empty=require` alone only checks for a partition table and would overwrite a file system written directly onto the disk.
4. With `target_devpaths`, the target is the candidate whose `DEVPATH` matches a pattern.
   Without them, it is the only empty candidate.
5. If that gives exactly one disk, the installation continues unattended: onto an empty disk with `rules_mkosi.install=require`, onto any disk with `rules_mkosi.install=force`, and with `rules_mkosi.install=require` it stops with `INSTALLER_TARGET_NOT_EMPTY` before writing to a disk that is not empty.
   If it gives none or several, the installer lists every candidate with its size, model, serial number, `DEVPATH` and whether it is empty on the console and on the serial console, and the operator types the kernel name of the target.
   Choosing a disk that is not empty with `rules_mkosi.install=require` also needs `erase <name>` typed, which switches this installation to `--empty=force`.

The prompt is the only interactive step; a medium whose selector matches exactly one disk never waits for input.

## Copying the release

The installer writes one definition per partition to `/run/rules-mkosi-install/repart.d` and runs `systemd-repart --dry-run=no --empty=require|force --definitions=/run/rules-mkosi-install/repart.d <target>`:

| Source on the medium | Target partition |
| --- | --- |
| `rules-mkosi-pristine-esp` | The ESP, with the type, UUID, label and size of the medium's ESP |
| The root and verity partitions whose UUIDs the UKI's `roothash=` names | The same type, UUID, label, size and flags, copied with `CopyBlocks=` |
| Every root and verity partition labelled `_empty` | An empty partition with the same type, label, size and flags |

Each definition sets `UUID=`, `Label=` and equal `SizeMinBytes=` and `SizeMaxBytes=`, and the GPT attributes both as explicit `ReadOnly=`, `NoAuto=` and `GrowFileSystem=` values and as `Flags=` for the remaining bits.
Without the explicit values, systemd-repart applies its own defaults for the partition type, for example `GrowFileSystem=` on a root, on top of `Flags=`.
The target's partition table then matches the image's apart from the disk size and the backup GPT, which systemd-repart places at the end of the target.
The UUIDs must match because the UKI finds its root and verity partitions by the UUIDs that systemd-repart derived from the root hash.
The space after the last partition stays free for the release's own first-boot partitions, such as `var` from `/usr/lib/repart.d`.

After writing, the installer compares the SHA-256 digest of every copied partition with its source, prints `rules_mkosi: installed <image_id>_<image_version> on <DEVPATH>` and powers off.
It does not reboot: the medium and the target now carry the same partition UUIDs, so the medium must be removed before the target's first boot, which the final message asks for.

## Boot tests

A new `qemu_ovmf_install_test` covers the flow in QEMU, so that no physical device is needed to develop it.
The existing boot tests boot a read-only snapshot of one disk and only read the serial console, so the install test keeps writable copies of the target disks and of the UEFI variables across its phases and connects the serial console in both directions:

1. It boots the medium as a USB drive (`usb-storage`) with blank target disks, each at a declared PCI address, and waits for the installed message and a clean power-off.
2. Before booting again, it compares the partition table of the expected target with the image's and the target's ESP with the image's ESP manifest, and checks that no other disk was written.
   After the target's first boot, first-boot partitions such as `var` legitimately change the partition table.
3. It boots the expected target disk alone with the same UEFI variables and waits for the release's `readiness_marker`.

`expect_prompt = True` sends the kernel name of a target to the serial console when the prompt appears, so the interactive path has a test too.
`secure_boot = True` runs both phases with the Secure Boot-capable OVMF in setup mode, so that the keys that the medium enrolls are the ones that the target boots with.

Physical hardware is qualified with the existing `uefi-removable-usb` class of the [hardware qualification](../hardware-qualification.md) procedure.

### Phases, USB media and target disks

The building blocks are private: `qemu_ovmf_phases_test` in `mkosi/private/qemu_ovmf_boot_test.bzl` and `_boot_phases` in `mkosi/private/boot_test.py`, which `qemu_ovmf_install_test` builds on.
`//mkosi/tests:target_disk_boot_test` exercises them with a release that copies itself from a USB drive onto a target disk, see [its configuration](../../mkosi/tests/testdata/target-disk-config/README.md).

- Each phase is its own QEMU process with its own readiness marker, and its logs are in a directory of its name in the test's undeclared outputs.
  The UEFI variable store and the target disks are copied or created once, in the test's scratch directory, and every phase uses them.
- A phase attaches the image or not, and any subset of the target disks.
  `image_interface = "usb"` attaches a writable snapshot of the image as a removable `usb-storage` drive on a `qemu-xhci` controller, which QEMU places in the first free slot of `pcie.0`.
- A target disk is a sparse file of the declared size behind a virtio-blk or NVMe controller, whose serial number is the disk's name, behind its own `pcie-root-port` in the declared slot of `pcie.0`.
  QEMU turns writes of zeros into holes, so the files only grow by what the guest writes.
  On a busy host, QEMU's default `qemu64` CPU and OVMF `edk2-stable202605` sometimes find no boot option on a bootable NVMe disk or hang before the boot manager, while virtio-blk disks boot reliably, so a phase that boots from a target disk uses virtio-blk.
  The root ports come before every device that QEMU places itself, so they always get their slots.
- After a phase, a host-side check reads each target disk: `expect_partition_labels` reads the GPT with `partition_metadata.read_partitions`, and `expect_blank` requires a disk to hold only zeros.
  A failed check ends the test with `TARGET_DISK_FAILURE` before the next phase.
- `serial_input` types a text into the serial console once a marker appears before readiness, through a FIFO that QEMU's serial character device reads (`input-path=`).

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
6. User documentation and a hardware qualification record of a physical installation.

## Out of scope

- Legacy BIOS images: installing relies on UEFI variables and a GPT ESP.
- Creating a UEFI boot entry for the target: firmware boots it from the removable-media path `EFI/BOOT/BOOTX64.EFI`, as it boots the image written by a disk duplicator today.
- Network installation (PXE or HTTP boot), installing onto several disks or RAID, and factory reset.
- arm64 images: nothing in the design is specific to x86-64, but only x86-64 is tested at first.

## Risks to verify during implementation

- `systemd.volatile=overlay` on a dm-verity root in the Debian 13 initrd, and that masking `systemd-repart.service` in the initrd and the root is enough to keep every write off the medium.
- ~~systemd-boot 257's entry IDs for UKI profiles (`<file name>@<profile ID>`) and the `default` pattern across repeated boots of the medium.~~
  Resolved: Debian 13's systemd-boot cannot select a profile of a boot-counted UKI, so install mode is an addon instead of a profile, as the rejected alternatives describe; `installer_medium_boot_test` checks that the medium's kernel command line ends with the addon's.
- systemd-repart 257 reproduces the type, UUID, label, size and every GPT attribute bit of each copied partition from the generated definitions.
- A target booted while the medium is still attached finds two partitions with each UUID; record which one the initrd picks, and fail the boot test if it can be the medium's.
- Firmware that keeps a stale boot entry of a previous operating system on the target falls back to the removable-media path.
- Secure Boot auto-enrollment already happens when a device in setup mode boots the medium, with the same keys that the target would enroll; confirm that the target then boots without enrolling again.
