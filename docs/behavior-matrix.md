# Public behavior coverage

Each maintained public behavior has a stable ID below.
[`mkosi/tests/behavior_matrix.tsv`](../mkosi/tests/behavior_matrix.tsv) maps every ID to its tests, and `//mkosi/tests:behavior_matrix_test` fails on missing, duplicate, malformed, or unmapped IDs.

| Layer | Meaning |
| --- | --- |
| `analysis`, `artifact` | Root-module tests of the ruleset. |
| `consumer` | The independent `e2e/smoke` module. |
| `runtime` | An executed launcher, image build, or VM boot. |
| `module-resolution` | A nested-module fixture under `e2e/module_resolution`. |
| `native-arm64` | A root-module test that runs only on Linux aarch64 execution platforms, in the native arm64 CI job. |

## Rules and attributes

<!-- behavior:BHV-IMAGE-MODE -->
`mkosi_image.mode` defaults to uncached `tracer`, accepts offline, cacheable `release`, and rejects other values.

<!-- behavior:BHV-IMAGE-FIRMWARE -->
`mkosi_image.firmware` defaults to `uefi`.
`bios` is release-only, requires an amd64 snapshot, uses GRUB i386-pc, and rejects UKI and Secure Boot settings.

<!-- behavior:BHV-IMAGE-CONFIG -->
Exactly one of `config` (one file) and `config_tree` is required; release mode requires `config_tree`.

<!-- behavior:BHV-IMAGE-SNAPSHOT -->
`debian_snapshot` is required in release mode and optional in tracer mode, where it replaces the network as the package source.

<!-- behavior:BHV-IMAGE-ARCHITECTURE -->
An image built from `debian_snapshot` has the snapshot's architecture, and its configuration must resolve `Architecture=` to it (`x86-64` for `amd64`, `arm64` for `arm64`).
If the Debian tools toolchain of the execution platform has another architecture, the image action registers the toolchain's user-mode emulator for the snapshot's architecture in a `binfmt_misc` instance private to the action, after checking that it runs a program of that architecture, and fails during analysis if the toolchain has none.
`MkosiImageInfo.architecture` reports the architecture, also for the `secure_boot_signed_image` of an image, and the partition, dm-verity and update payload metadata of a release image validate the root, verity and A/B slot partition types of that architecture.
Offline Secure Boot signing replaces the arm64 UKI and `systemd-bootaa64.efi` with signed binaries and adds the keys to enroll, as for amd64 images.

<!-- behavior:BHV-IMAGE-SEED -->
`release_seed` is required only in release mode and must match the resolved `Seed=`.

<!-- behavior:BHV-IMAGE-EXT4-HASH-SEED -->
Release builds that format partitions derive the ext4 directory hash seed from `release_seed`, unless the configuration sets `SYSTEMD_REPART_MKFS_OPTIONS_EXT4`.

<!-- behavior:BHV-IMAGE-DEVICETREES -->
A release build fails if a positive `Devicetrees=` pattern selects no device tree of the image's kernel, or if the patterns select none.
`mkosi_image.devicetrees` requires release mode and a UKI, rejects duplicate or unsafe file names, files that are not device trees and device trees without a root compatible string, and passes each one to ukify ahead of the device trees that `Devicetrees=` selects, without copying it into the image tree, so that it is only in the UKI, also without dm-verity; the device trees are inputs of the build and of a derived version.
An arm64 UKI booted on QEMU's `virt` machine without ACPI installs its `.dtbauto` section that is compatible with `linux,dummy-virt`, and Linux uses that device tree.
The UKI metadata lists each `.dtb` and `.dtbauto` section with its root compatible strings, size and SHA-256, and rejects a section that is not a device tree or a `.dtbauto` section without a compatible string.

<!-- behavior:BHV-DEVICETREE-RULE -->
`devicetree` preprocesses its `.dts` source and overlay sources with `cpp -nostdinc -undef -x assembler-with-cpp` from the pinned Debian tools, with `includes` relative to the package and `defines`, compiles them with `dtc`, or takes a `.dtb`, and applies the overlays in order with `fdtoverlay`.
It rejects defines that are not C identifiers and include directories outside the package during analysis, and fails the build unless the result is a device tree whose root has a compatible string.

<!-- behavior:BHV-IMAGE-EPOCH -->
`release_source_date_epoch` is a non-negative value, required only in release mode, that must match the resolved `SourceDateEpoch=`.

<!-- behavior:BHV-IMAGE-IMMUTABLE -->
Unsigned UKI and hash-only dm-verity are release-only, and verity requires the UKI.
A `Verity=hash` repart definition without `SizeMinBytes=` or `Minimize=` is rejected.
The verity projection checks split artifacts against the GPT and recomputes the complete hash tree, rejecting truncation, mutation, and nonzero padding; a minimized root may cover only the start of its partition if the rest is zero.
Inactive `_empty` slots are excluded.

<!-- behavior:BHV-RELEASE-UKI-PROFILES -->
A release UKI gets the UKI profiles of `UnifiedKernelImageProfiles=` and `mkosi.uki-profiles/` after its default profile, each with the base command line, including `roothash=`, followed by its own `Cmdline=`.
Release mode builds the whole UKI with `SignExpectedPcr=no`, and rejects `SignExpectedPcr=yes`, a profile that sets `SignExpectedPcr=`, and a profile file outside the declared trees.
The UKI metadata lists the base sections and, for every profile, its index, ID, title, own sections and the command line that applies to it, and rejects a profile whose sections are not bootable or whose command line lacks the image's root hash.
`sysupdate_payload` publishes and Secure Boot signing signs the multi-profile UKI as one PE file, and Secure Boot capable OVMF boots its default profile.

<!-- behavior:BHV-IMAGE-SOURCES -->
`source_trees` stages typed trees at unique normalized relative paths and rejects traversal, aliases, collisions, and untyped values.

<!-- behavior:BHV-IMAGE-ROOTFS-PAYLOADS -->
`rootfs_payloads` installs typed files and trees at normalized absolute image paths, keeps declared executables and relative symlinks, and rejects aliases, collisions, traversal, and unsafe links.

<!-- behavior:BHV-IMAGE-IDENTITY -->
`image_id` and `image_version` expand Make variables, override `ImageId=` and `ImageVersion=`, and appear in `MkosiImageInfo` and the build metadata.
A version requires `image_id` and uses letters, digits, and `.` only.
`image_version_file` supplies the version at execution time with the same rule (plus one optional newline) and excludes `image_version`; it reaches mkosi, the slot-label check, the build metadata, and `sysupdate_payload`.
`image_version_from_inputs` requires `image_id` and release mode, excludes both, and derives a 16-character lowercase hex version from the SHA-256 of the image build action's inputs, command line, environment, and execution requirements; with `verity = "hash"` it limits `image_id` to 12 characters, and the derived file reaches the same consumers as `image_version_file`.
The hash also covers `version_inputs`, `version_signing_certificates` with the ESP path each certificate signs, and `version_auto_enroll_keys`, which the build does not read, and the ruleset scripts of `sysupdate_payload` and `secure_boot_signed_image`; the three attributes require `image_version_from_inputs`.
A payload or Secure Boot signed image of such an image fails when a signed binary's provider lacks `certificate_source`, or unless its certificates per ESP path, including an unsigned UKI, and its auto-enrollment keys equal the declarations; material of an ephemeral test fixture, identified by a private marker, is exempt.

<!-- behavior:BHV-IMAGE-BASE -->
`mkosi_base` installs a release configuration's packages offline from its snapshot, exposes the root archive and default initrd through `MkosiBaseInfo`, requires a seed and non-negative epoch, rejects `ImageVersion=` and kernel modules initrd settings, and has no version input.
`mkosi_image(base = ...)` requires release mode and UEFI, rejects snapshot, seed, epoch, and `source_trees` attributes, and rejects configurations that install packages, configure the default initrd, or override `BaseTrees=` or `Initrds=`.
Its `MkosiImageInfo` matches a one-stage release, and a second version reuses the cached base.

<!-- behavior:BHV-IMAGE-EXTRA-PACKAGES -->
`extra_packages` of `mkosi_base`, and of an `mkosi_image` that installs packages from `debian_snapshot`, serves `.deb` files to APT as a flat repository next to the snapshot mirror, pinned above the snapshot, so that the configuration's `Packages=` selects them, an extra package replaces a snapshot package of the same name whatever its version, and dpkg runs their maintainer scripts.
It rejects directories, `base`, images without a snapshot, files that are not Debian binary packages, duplicate package names, and architectures other than the snapshot's and `all`; a dependency that neither the snapshot lock nor `extra_packages` provide fails as a package resolution failure.
The packages are inputs of the build and of a derived image version, and `extra_packages_metadata` lists each one's name, version, architecture, size, and SHA-256 in `MkosiBaseInfo`, `MkosiImageInfo`, and the reproducibility manifest.

<!-- behavior:BHV-SYSUPDATE-TRANSFERS -->
`sysupdate_transfers` validates the image id, a non-negative `boot_attempts` (zero installs UKIs without a boot counter), and at least two `instances`, and installs root, verity, and UKI transfers for the partition types of its `architecture` that use `PathRelativeTo=explicit` or, with an `http://` or `https://` `url`, `url-file` sources with `Verify=yes`, root-hash UUIDs, accept plain or xz-compressed partition files, and protect the running version.

<!-- behavior:BHV-TREE-SRC -->
`mkosi_config_tree.src` and `mkosi_source_tree.src` each resolve to exactly one file or directory and produce their typed provider.

<!-- behavior:BHV-TREE-EXECUTABLES -->
Both tree rules accept normalized `executable_paths`, which staging preserves; escaping paths are rejected.

<!-- behavior:BHV-TREE-ASSEMBLY -->
`mkosi_config_tree` assembles `src`, `srcs` at their package-relative paths minus `strip_prefix`, and `trees` keyed by destination into one directory with one action; `src` alone is used as is.
A tree may be shared by several destinations, such as `mkosi.extra` and `mkosi.initrd.conf/mkosi.extra`, and an `mkosi_config_tree` tree adds its `executable_paths`.
Directories merge, and a symlink may point to a directory that its own tree contributes to a merge; traversal, absolute paths, files outside `strip_prefix` or the listing package, duplicate files, files colliding with directories, and unknown executables fail during analysis where paths are known, and otherwise before anything is staged.
Source files that are, or lie below, a symlink in their package and source directories in `srcs` or `trees` fail before anything is staged.

<!-- behavior:BHV-BOOT-IMAGE -->
Both boot adapters require `MkosiImageInfo.raw_image`; the SeaBIOS adapter also requires `firmware = "bios"`.

<!-- behavior:BHV-BOOT-MARKERS -->
`readiness_marker` and every `shutdown_markers` entry are nonempty exact serial markers that gate readiness and clean shutdown.
The default `readiness_marker` is the line that only the root file system's systemd logs after the switch from a systemd initrd, so a boot that fails in the initrd does not count as ready.

<!-- behavior:BHV-BOOT-MACHINE -->
`machine_args` precede the CPU model of the image's architecture and the adapter's firmware arguments: OVMF flash drives, or the SeaBIOS ROM and debug console.
`qemu_ovmf_boot_test` leaves `machine_args` empty by default, which selects the machine and memory of the image's architecture.

<!-- behavior:BHV-BOOT-ACCELERATOR -->
`accelerator` on both boot adapters and `qemu_ovmf_smoke_test` defaults to `auto` (KVM when `/dev/kvm` is accessible, else TCG), accepts `tcg`, and rejects other values.
The accelerator QEMU selected is logged and is the first line of the boot evidence.

<!-- behavior:BHV-BOOT-ARCHITECTURE -->
`qemu_ovmf_boot_test` boots an image with the QEMU system emulator, UEFI firmware, machine, memory, CPU model, and serial port of `MkosiImageInfo.architecture`: `qemu-system-x86_64`, OVMF, `q35` with 512 MiB, and an ISA serial port for amd64; `qemu-system-aarch64`, AAVMF, `virt` with 1 GiB, the `max` CPU, and the PL011 serial port for arm64.
`auto` selects TCG for a guest of another architecture than the execution platform.
On Linux aarch64 execution platforms, the QEMU toolchain's arm64 binaries boot arm64 guests as native guests, with KVM where available, on a `virt` machine with the host's GIC version and the `max` CPU, and amd64 guests under TCG.
`secure_boot = True` fails during analysis for arm64 images.

<!-- behavior:BHV-BOOT-DEADLINES -->
The QMP, boot, and shutdown deadlines are positive, and their sum plus cleanup fits the timeout category, boundary included.

<!-- behavior:BHV-BOOT-DIAGNOSTICS -->
`diagnostic_bytes` is positive and bounds retained failure diagnostics.

<!-- behavior:BHV-BOOT-TIMEOUT -->
The macro's `timeout` accepts `short`, `moderate`, and `long`, propagates to the test, and rejects other categories.

<!-- behavior:BHV-BOOT-LIFECYCLE -->
`progress_markers` are nonempty, must appear in order before readiness, and cannot be combined with `expected_failure_marker`.
`allow_reboot` keeps one QEMU process, its image snapshot, and firmware variables across reboots.
`read_only_shares` exposes directories as read-only virtio-9p shares with unique 1 to 31 character tags.
`http_shares` serves the files of targets at unique URL paths of `http://10.0.2.100/` on an otherwise isolated QEMU user network.
Successful file responses carry the SHA-256 `Content-Digest` of the whole file and answer a single byte range with `206`, an unsatisfiable one with `416`, and several ranges with the whole file.

<!-- behavior:BHV-BOOT-SECURE-BOOT -->
`qemu_ovmf_boot_test(secure_boot = True)` boots Debian's Secure Boot capable OVMF with SMM and secure flash and an empty variable store, so the firmware starts in Setup Mode; the default keeps the toolchain's OVMF, and only Secure Boot tests download the firmware.
The configuration rule rejects Secure Boot firmware code without its variable store.

<!-- behavior:BHV-BOOT-CREDENTIALS -->
`credentials` passes each systemd credential to the OVMF guest as an SMBIOS Type 11 `io.systemd.credential:<name>=<value>` string after the firmware arguments, sorted by name and with commas escaped for QEMU; names outside letters, digits and `._-@~+\`, such as empty names or names with `/`, `:`, `=`, `,` or spaces, fail during analysis, including some that systemd would accept.

<!-- behavior:BHV-BOOT-COMMON-ATTRIBUTES -->
Both boot macros apply `visibility`, `target_compatible_with`, and `exec_compatible_with` to the test and its `<name>_config` target, and `testonly` to the test.
The configuration is always testonly, so testonly images boot without testonly on the macro; a test with `testonly = False` fails analysis.

<!-- behavior:BHV-MANAGED-PYTHON -->
`managed_python_test` requires one Python `src`, accepts optional `data`, and runs on the managed interpreter with isolated user-site state and an empty child `PATH`.

## Provider contracts

<!-- behavior:BHV-SECURE-BOOT-OFFLINE -->
Secure Boot uses no key by default.
Typed providers separate the unsigned binary (the UKI or a PE file read from the release image's ESP, such as systemd-boot), a digest-, path- and certificate-bound signing request, the externally signed binary, and its verified import.
Production keys never enter Bazel; the ephemeral test key stays inside one uncached action that never runs remotely.
Import checks the exact signer, the SHA-256 signature, and byte equivalence to the request; signed responses are not reproducible.

<!-- behavior:BHV-SECURE-BOOT-IMAGE -->
`secure_boot_signed_image` rewrites only the ESP of a copy of a UEFI release image: it replaces every copy of each requested unsigned binary with its verified signed binary, adds validated `.auth` files to `/loader/keys/auto/`, sets `secure-boot-enroll` in `loader.conf`, and writes a manifest of the keys, their certificate fingerprints and the signers to `/loader/rules_mkosi-secure-boot.json`.
Its `raw_image` output group holds only the disk image.
It rejects signed binaries without an unsigned copy, remaining unsigned PE files, missing PK, KEK or db files, malformed authenticated variables, and a db that does not trust the signer of every imported or already signed `*.efi` or boot entry binary on the ESP; the output is deterministic for the same inputs.

<!-- behavior:BHV-SECURE-BOOT-SIGNER -->
`secure_boot_signing_manifest` lists the execution-root-relative request, digest, unsigned binary and certificate paths of each request with a distinct signed file name, and rejects invalid or duplicate names.
`@rules_mkosi//mkosi:secure_boot_signer` runs outside Bazel actions; it rejects malformed manifests and requests, substituted binaries, another certificate, and a key file holding another certificate before signing anything, and writes no signed binary whose signature does not verify with the requested certificate.
With `--signing-time` or `SOURCE_DATE_EPOCH`, it rejects a signing time outside the certificate's validity, writes that time as the `signingTime` of every signature, and gives byte-identical signed binaries for the same manifest, key and signing time.

<!-- behavior:BHV-SECURE-BOOT-ESP-MANIFEST -->
`@rules_mkosi//mkosi:esp_manifest` and the `rules_mkosi_esp_manifest` module of `@rules_mkosi//mkosi:esp_manifest_lib` read the ESP manifest and any other ESP file of a raw disk image with only the Python standard library, on FAT12, FAT16 and FAT32 file systems with 512- or 4096-byte sectors, long and case-insensitive names, and fragmented files.
They reject an image without one ESP in a valid GPT, reads outside the image, an invalid FAT, looping or broken cluster chains, file sizes that disagree with their chains, directories that share clusters, and manifests of another format, and report a missing file separately; runs of long name slots and directory reads are bounded, so hostile images cannot make them slow.

<!-- behavior:BHV-INSTALLER-MEDIUM -->
`installer_medium` copies an amd64 UEFI release image with a UKI and dm-verity, or a `secure_boot_signed_image` of it, and appends a `rules-mkosi-pristine-esp` partition with its own type and GPT attribute bit 1 that holds the ESP as built byte for byte; the image's partitions stay unchanged.
The medium's ESP gets `rules-mkosi/installer.conf` with one `TargetDevpath=` line per `target_devpaths` glob, and the install addon at `loader/addons/rules-mkosi-install.addon.efi`, which the pristine ESP lacks.
It returns `InstallerMediumInfo` with the medium's partition metadata and no `MkosiImageInfo`, and `qemu_ovmf_boot_test` boots it with the addon's command line.
It rejects images that are not UEFI releases with a UKI and dm-verity or lack the installer of `self_installing`, unsigned images that declare signing material, a signed addon for an unsigned image, an unsigned addon for a signed image, a signed addon whose certificate is not that of the image's UKI or that is not an `installer_addon`, selectors that do not start with `/devices/`, contain other characters, or repeat, and, during the build, an addon that is a UKI or whose command line does not set `rules_mkosi.install=`.

<!-- behavior:BHV-INSTALLER-ADDON -->
`installer_addon` builds a systemd-stub addon with the pinned ukify and addon stub that has a `.cmdline` with `rules_mkosi.install=require`, or `rules_mkosi.install=force` with `erase_target`, followed by the install-mode arguments, and no kernel; building it twice gives the same bytes.
`secure_boot_signing_request` and `secure_boot_ephemeral_test_fixture` accept it, the request names the addon's ESP path on a medium, and a request with another `esp_path` is rejected.

<!-- behavior:BHV-SELF-INSTALLING -->
`mkosi_image(self_installing = True)` requires `verity = "hash"` and stages `/usr/libexec/rules-mkosi-install`, `rules-mkosi-install.service`, `rules-mkosi-install.target` and a drop-in that skips `systemd-firstboot.service` in install mode into the image root; `MkosiImageInfo.self_installing` reports it and `installer_medium` requires it.
Booted from a medium in install mode, the installer copies the ESP from the pristine ESP and the root and verity partitions that `roothash=` names, with their type, UUID, label, size and attributes, creates the `_empty` slots, verifies the copies' SHA-256 and powers off.
It stops with `INSTALLER_TOOL_MISSING` before it looks at a disk if the image lacks a tool that it needs, with `INSTALLER_TARGET_NOT_EMPTY` before writing to a disk that is not empty unless the addon erases, and with `INSTALLER_TARGET_AMBIGUOUS` if no disk can hold the release.
When the selector, or without one emptiness, gives no disk or several, it lists the candidates and excluded disks on the consoles and asks for the target's kernel name, rejects and asks again for any other name, such as an excluded disk, the medium or a partition, installs onto an empty candidate, overwrites a candidate that is not empty only after `erase <name>`, also when the addon erases, counts an end of file as an empty line, stops with `INSTALLER_ABORTED` after `abort` or a missing confirmation, and with `INSTALLER_PROMPT_UNAVAILABLE` at once when it cannot read any console.

<!-- behavior:BHV-BOOT-INSTALL -->
`qemu_ovmf_install_test` boots an `installer_medium` as a writable USB drive with target disks behind PCI Express root ports in declared slots, blank or with an empty GPT, and requires either the installed message for the disk of `expected_target` or the installer's `expected_failure` line, and a power-off.
The selected disk must then have the release image's partition table and partitions, the other disks and every partition of the medium except its ESP must be unchanged, and the installed disk alone, attached through virtio-blk, must boot to `readiness_marker`.
The medium's boot has its own deadline, `install_timeout_seconds`, and the deadlines of both boots must fit the test timeout.
`expect_prompt` types answers into the serial console, one per installer prompt, with `{<disk>}` replaced by the kernel name that the installer listed for that disk, and requires as many prompts.

<!-- behavior:BHV-SYSUPDATE-PAYLOAD -->
`sysupdate_payload` requires a versioned image with an unsigned UKI and dm-verity, optionally substitutes a signed UKI bound to that image, names root and verity artifacts by their root-hash UUIDs, trims them to the bytes that dm-verity covers, optionally compresses them deterministically with xz, rejects mismatching GPT UUIDs, writes `SHA256SUMS` of the shipped files, and exposes `SysupdatePayloadInfo`.

<!-- behavior:BHV-SYSUPDATE-SIGNING -->
`sysupdate_signing_request` binds the SHA-256 of an unsigned payload's `SHA256SUMS`, its files, and the fingerprint of exactly one public OpenPGP certificate, and rejects secret keys.
`sysupdate_import_signature` accepts only exactly one detached signature that sqv verifies over that `SHA256SUMS` with that certificate, and returns the payload's `SysupdatePayloadInfo` with `signature`; `sysupdate_ephemeral_test_fixture` signs in one uncached, local action and outputs only public data.

<!-- behavior:BHV-IMAGE-PROVIDER -->
`MkosiImageInfo` has a fixed `format_version`, exposes every artifact role as `File` or `None`, keeps `image` as an alias of `raw_image`, projects each present artifact once through `DefaultInfo` and `raw_image` alone through the `raw_image` output group, and exposes `architecture`, `firmware`, `self_installing`, `image_id`, `image_version`, `image_version_file`, `input_digest`, `version_inputs`, `version_signing_certificates`, and `version_auto_enroll_keys`, with `image_version_file` and `input_digest` also in the `image_version` output group.

<!-- behavior:BHV-TREE-PROVIDERS -->
`MkosiConfigTreeInfo` and `MkosiSourceTreeInfo` expose `tree` and normalized `executable_paths`.

<!-- behavior:BHV-SNAPSHOT-PROVIDER -->
`DebianSnapshotInfo` exposes the snapshot identity, components, lock digest, repository, metadata, and package records from authenticated inputs.

<!-- behavior:BHV-SNAPSHOT-CONSUMER -->
`//mkosi/debian:generate_lock` resolves a consumer specification into a deterministic multi-component lock.
The lock records the digest of its normalized specification, so a `debian_lock` test fails without network access when the specification changed since the last `<name>.update`.
`debian_tools.snapshot` turns it into a repository with a computed lock digest and rejects duplicate or reserved names.
Release images install from the components selected by `Repositories=` and reject components absent from the snapshot.

<!-- behavior:BHV-SNAPSHOT-ARCHITECTURE -->
A specification and its lock resolve exactly one architecture, `amd64` or `arm64`, plus `all` packages; other or several architectures are rejected.
The snapshot repository verifies and serves the `binary-<architecture>` and `binary-all` indexes of its lock's architecture, and `DebianSnapshotInfo.architecture` reports it.
`@mkosi_debian_snapshot_arm64` is the built-in snapshot's package set for arm64 at the same snapshot.

<!-- behavior:BHV-DEBIAN-TOOLS-PROVIDER -->
`DebianToolsInfo` exposes the Debian tools identity, archive, launcher and runfiles, provenance, component inventory, and the user-mode emulator of each foreign architecture that the execution platform can build images for.

<!-- behavior:BHV-NATIVE-ARM64 -->
Linux aarch64 execution platforms get the arm64 Debian tools, built from the built-in arm64 lock with a pinned archive digest, their static aarch64 launcher, namespace runner and Python, and the mkosi toolchain, so they build arm64 images natively without an emulator.
The arm64 tools lack only the BIOS boot loader modules of `grub-pc-bin`.
Any host can build and verify the arm64 archive and cross-build the static aarch64 executables.

<!-- behavior:BHV-MKOSI-TOOLCHAIN-PROVIDER -->
`MkosiToolchainInfo` exposes mkosi provenance, its runfiles, `pefile`, and the selected Python 3.14 runtime.

<!-- behavior:BHV-QEMU-TOOLCHAIN-PROVIDER -->
`MkosiQemuToolchainInfo` exposes QEMU, its system data, OVMF, SeaBIOS, and the QEMU system emulator, UEFI firmware and machine settings of each guest architecture in `guests`, with their provenance.

<!-- behavior:BHV-BOOT-PROVIDER -->
`QemuBootConfigInfo` exposes the validated timeout category, deadlines, and cleanup margin.

<!-- behavior:BHV-PARTITION-METADATA -->
Release `partition_metadata` validates both GPT copies, keeps slot numbers, and omits random disk and partition GUIDs.
It fails the build of a UEFI image with an image layout failure for a FAT32 ESP with fewer than 65525 clusters, which UEFI firmware such as OVMF and AAVMF does not mount, and names the minimum `SizeMinBytes=`.
Versioned dm-verity images require exactly one populated root and verity slot with `<id>_<version>` labels, allow larger-or-equal `_empty` slots, and record root-hash UUIDs.
BIOS images require one BIOS boot partition of at least 1 MiB.
Tracer images have no partition metadata.

<!-- behavior:BHV-REPRODUCIBILITY-PROJECTION -->
`mkosi_reproducibility_manifest` selects the raw image, build metadata, and partition metadata through `MkosiImageInfo` and embeds a normalized, content-addressed projection.

<!-- behavior:BHV-CANONICAL-DIGEST -->
The manifest's whole-image digest covers every byte except GPT disk and partition GUIDs and the checksums derived from them, and validates a versioned dm-verity image's A/B slot labels.

<!-- behavior:BHV-REPRODUCIBILITY-INDEPENDENCE -->
A one-stage release, a compressed erofs release with its update payload, and a two-stage base and finalization are built twice in clean, uncached output roots, and their manifests and digests must match.
Before the second build, its output root runs the Debian tools launcher outside the sandbox and restarts its server, like a reused CI runner, so the results must not depend on what ran in an output base.

## Actions, toolchains, and failures

<!-- behavior:BHV-IMAGE-ACTIONS -->
An image target registers staging when needed, one `MkosiImage` action, and normalized metadata; outputs are uncompressed raw disks.

<!-- behavior:BHV-RELEASE-RUNTIME -->
Release builds use only the authenticated snapshot, block the network, remove APT sources, reject host-dependent configuration and signing or encryption keys, and record reproducibility and snapshot metadata.

<!-- behavior:BHV-SYSUPDATE-LIFECYCLE -->
A versioned UEFI image updates itself from a read-only payload into its `_empty` slots, boots the new release from its compressed erofs verity root, and blesses it at `boot-complete.target`.
A release whose health check fails falls back to the previous release.
A cross-built arm64 release downloads, boots and blesses its successor under TCG the same way.

<!-- behavior:BHV-RELEASE-EXAMPLE -->
The [release example](../e2e/smoke/example/README.md) builds a release image with UKI, dm-verity, an erofs root, A/B partitions, and transfers from a consumer-owned locked snapshot, together with its update payload, and boots it.

<!-- behavior:BHV-TRACER-RUNTIME -->
Tracer builds use the pinned mkosi and Debian tools with local execution and no caching, and produce a valid raw image.
They need network access, unless `debian_snapshot` is set: then they install packages only from the snapshot with the network blocked.

<!-- behavior:BHV-TOOLCHAIN-PATHS -->
mkosi, Python, Debian tools, QEMU, and firmware come from registered toolchains, never from host executables.

<!-- behavior:BHV-EXTENSION-VALIDATION -->
The `mkosi` extension selects the default or one supported version, honors one root override, and rejects unsupported, conflicting, multiple-name, or dependency-owned-name requests.

<!-- behavior:BHV-CONSUMER-ISOLATION -->
rules_mkosi's Python 3.14 tools work regardless of the consumer's default Python version.
The bootstrap executables follow the `bootstrap_platform` flag without changing consumer targets, including with a first-priority C/C++ toolchain that cannot link statically.
Without the flag they are built for the Linux musl platform of the host's CPU, aarch64 on Linux aarch64 hosts and x86-64 on every other host, and a Linux x86-64 execution platform cross-builds them as static aarch64 executables for `linux_aarch64_musl`.
rules_mkosi's static musl toolchain, the `llvm` module's C/C++ toolchain, matches only the bootstrap executables and outranks every registered C/C++ toolchain for them, including the consumer's own registration of the `llvm` module's toolchains, and the LLVM toolchain and runtime sources are downloaded only when one is built.

<!-- behavior:BHV-ACTION-FAILURES -->
Failures keep tool output and are classified as kernel capability, toolchain, network, package resolution, extra package, assembly, image layout, or VM failures with one remediation.
SeaBIOS failures distinguish a missing boot sector, GRUB failure, kernel or initrd failure, readiness timeout, and shutdown failure, and boot logs are kept as test outputs.

<!-- behavior:BHV-STAGING-FAILURES -->
Staging rejects collisions, duplicate sources, absolute or traversing destinations, escaping links, and invalid file roles before writing output.

<!-- behavior:BHV-SNAPSHOT-FAILURES -->
Snapshot staging rejects bad signatures, mismatched hashes, incomplete or misplaced indexes, malformed or duplicate records, unsafe paths, and digest mismatches.

## Why line coverage is not a target

Bazel does not produce coverage for Starlark, so `.bzl` files yield no meaningful LCOV.
This catalog is the coverage contract until that changes; see [Starlark coverage status](starlark-coverage.md).
