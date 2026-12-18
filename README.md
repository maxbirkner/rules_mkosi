# rules_mkosi

Bazel rules for building bootable Linux OS images with [mkosi](https://github.com/systemd/mkosi) and testing them in QEMU.

- Pinned, checksum-verified toolchains: mkosi v27.1, a Debian 13 build-time userspace, QEMU, OVMF, and SeaBIOS.
  Image actions use no host executables.
- An uncached `tracer` mode for iteration and an offline, cacheable `release` mode built from an authenticated Debian snapshot.
- Unsigned UKIs, dm-verity, offline Secure Boot signing, and A/B updates with `systemd-sysupdate`.
- Boot tests that start an image under QEMU with UEFI or legacy BIOS firmware.
- amd64 and arm64 images, arm64 also cross-built on Linux x86-64 and natively on Linux aarch64.

## Requirements

| Requirement | Supported |
| --- | --- |
| Bazel | 8 and 9 (the current and previous LTS majors). The minimum is 8.8.2. |
| Host | Linux x86-64 or aarch64. With local execution, the host is the execution platform; rules_mkosi's default bootstrap platforms follow a Linux aarch64 host and are Linux x86-64 otherwise (see [static bootstrap toolchain](#static-bootstrap-toolchain)). |
| Execution platform | Linux x86-64 or aarch64, kernel 5.12 or newer, unprivileged user and mount namespaces under Bazel's Linux sandbox (see [host-kernel contract](docs/design/0004-host-kernel-contract.md)). |
| Bazel server | Any unprivileged user; neither sudo nor a server without supplementary groups is needed (see [supplementary groups](#supplementary-groups)). |
| Images | Debian 13 (trixie): amd64 and [arm64](#arm64-images) on Linux x86-64, where arm64 images need Linux 6.7 or newer; arm64 on Linux aarch64. |
| KVM | Optional; boot tests fall back to TCG, and guests of another architecture than the execution platform always use TCG. |

Image actions never run remotely (`no-remote-exec`).
mkosi runs with `MKOSI_FORCE_USERNS_FALLBACK=1`, so it creates its own unprivileged user namespace instead of asking the host's `systemd-nsresourced`, and builds behave the same on every host.
As a consequence, `ForeignUIDRange=yes` is not supported and fails the build.

| Toolchain | Version |
| --- | --- |
| mkosi | 27.1 (`systemd/mkosi@ecf7f5702bb2052b7a69cab3fe7d37bc3b9ad77b`) |
| Python for mkosi | 3.14, from rules_python |
| Debian tools and snapshot | Debian 13, snapshot `20261217T023426Z`, for amd64 and arm64, with a static python-build-standalone Python for each CPU |
| QEMU | 11.0.0.1, from [rules_qemu](https://github.com/hermeticbuild/rules_qemu); `qemu-system-x86_64`, `qemu-system-aarch64` and the static user-mode `qemu-aarch64` for Linux x86-64 hosts, and both system emulators for Linux aarch64 hosts, from the same [qemu-prebuilt](https://github.com/hermeticbuild/qemu-prebuilt) release |
| OVMF and AAVMF | `edk2-stable202611-r1` |
| SeaBIOS | `rel-1.17.0-0-gb52ca86e094d-prebuilt.qemu.org` |

Supported mkosi versions: 27.1 only, pinned to the commit above.
Release builds fail if mkosi differs from the version rules_mkosi was verified with, so newer mkosi releases need a rules_mkosi update.

## Setup

rules_mkosi is published to the [Bazel Central Registry](https://registry.bazel.build/modules/rules_mkosi).
Add to the root `MODULE.bazel`, using the latest version from the [releases](https://github.com/maxbirkner/rules_mkosi/releases):

```starlark
bazel_dep(name = "rules_mkosi", version = "0.0.2")

# QEMU binaries used by the mkosi toolchain repository.
bazel_dep(name = "rules_qemu", version = "0.4.0")
qemu = use_extension("@rules_qemu//qemu/extension:qemu.bzl", "qemu")
use_repo(
    qemu,
    "qemu_img_prebuilt_linux_amd64",
    "qemu_system_bin_prebuilt_linux_amd64_x86_64_softmmu",
    "qemu_system_data_prebuilt_linux_amd64",
    "qemu_system_toolchains",
    "qemu_user_toolchains",
)

# Optional: pin the mkosi version (default "27.1").
mkosi = use_extension("@rules_mkosi//mkosi:extensions.bzl", "mkosi")
mkosi.toolchain(version = "27.1")

# Built-in Debian snapshot and optional consumer-owned snapshots.
debian_tools = use_extension("@rules_mkosi//mkosi/debian:extensions.bzl", "debian_tools")
use_repo(debian_tools, "mkosi_debian_snapshot")
```

rules_mkosi registers its own mkosi, QEMU, and Debian tools toolchains.
Registering them downloads nothing: mkosi, QEMU, the firmware, and the Debian userspace are fetched only when a target uses one of these toolchains.
Its statically linked [bootstrap executables](#static-bootstrap-toolchain) use the musl C/C++ toolchain of the [`llvm` module](https://registry.bazel.build/modules/llvm) without any registration or module extension setup: your own C/C++ targets keep using your toolchains, and the LLVM toolchain and the musl and libc++ sources are downloaded only when a bootstrap executable is built.
Only [your own bootstrap or execution platforms](#static-bootstrap-toolchain) that name its constraints need a `bazel_dep` on `llvm`.
If you use the `llvm` module yourself, the bootstrap executables share its version, its `llvm.version(...)` choice, and your overrides of it.
Unsupported or conflicting mkosi versions fail during module resolution, and only the root module may set the toolchain `name`.

To use an unreleased commit, keep the `bazel_dep` and add an override:

```starlark
git_override(
    module_name = "rules_mkosi",
    commit = "<commit>",
    remote = "https://github.com/maxbirkner/rules_mkosi.git",
)
```

### Supplementary groups

Image builds run from a normally started Bazel server, including one whose user has supplementary groups such as `docker` or `adm`.
Bazel's Linux sandbox denies `setgroups`, so no action can drop these groups, and rules_mkosi's user namespaces keep them as unmapped IDs (the overflow GID, usually `nogroup`).
Unmapped groups cannot own files or be assigned to them, so they do not change image contents, and release builds stay offline and reproducible.
The Debian tools namespace detaches the host root, so there the groups only apply to the action's mounted inputs and outputs, which the Bazel server reads with the same groups.
Like any other Bazel action, the image action itself can read host files that the groups make readable.
For stricter isolation, start the server without supplementary groups, for example through `sudo setpriv --reuid="$(id -u)" --regid="$(id -g)" --clear-groups`.

## Quick start

`mkosi.conf`:

```ini
[Distribution]
Distribution=debian
Release=trixie
Snapshot=20261217T023426Z

[Output]
Format=disk

[Content]
Bootable=yes
Hostname=demo
KernelCommandLine=console=ttyS0 root=LABEL=root-x86-64 rootfstype=ext4 rw systemd.unit=poweroff.target
UnifiedKernelImages=no
Packages=linux-image-amd64 systemd systemd-sysv systemd-boot systemd-boot-efi
```

`BUILD.bazel`:

```starlark
load("@rules_mkosi//mkosi:defs.bzl", "mkosi_image", "qemu_ovmf_boot_test")

mkosi_image(
    name = "demo",
    config = "mkosi.conf",
)

qemu_ovmf_boot_test(
    name = "demo_boot_test",
    image = ":demo",
)
```

`bazel test :demo_boot_test` builds the image over the network (tracer mode), boots it with OVMF, waits on the serial console until the image switched from its initrd to its root file system, and expects the guest to power off by itself.
For a complete release configuration, with a locked Debian snapshot, UKI, dm-verity, A/B updates, and a boot test, see the [release example](e2e/smoke/example/README.md).

## Public API

Load everything from `@rules_mkosi//mkosi:defs.bzl`.
Files under `//mkosi/private` are not API.
The [API reference](docs/api/defs.md), generated with Stardoc, documents every attribute and provider field; the module extensions are documented in [`mkosi`](docs/api/mkosi_extension.md) and [`debian_tools`](docs/api/debian_tools_extension.md).

| Symbol | Purpose |
| --- | --- |
| `mkosi_image` | Builds a raw disk image. Returns `MkosiImageInfo`. |
| `mkosi_base` | Builds the version-independent part of a release. Returns `MkosiBaseInfo`. |
| `mkosi_config_tree`, `mkosi_source_tree` | Declare or assemble an mkosi configuration tree; mark a `BuildSources` tree. |
| `mkosi_rootfs_payload` | Installs a Bazel file or directory at an absolute image path. |
| `mkosi_reproducibility_manifest` | Normalized JSON projection of a release image for reproducibility comparisons. |
| `qemu_ovmf_boot_test`, `qemu_seabios_boot_test` | Boot an image under QEMU with UEFI (optionally [Secure Boot](docs/secure-boot.md#testing-enrollment-in-qemu)) or BIOS firmware. |
| `qemu_ovmf_install_test` | Installs a release from an installation medium onto a target disk under QEMU and boots it; see [installation media](#installation-media). |
| `sysupdate_transfers`, `sysupdate_payload` | A/B updates; see [A/B updates](docs/sysupdate-ab.md). |
| `sysupdate_signing_request`, `sysupdate_import_signature` | Offline OpenPGP signing of update payloads for HTTP updates; see [signed payloads](docs/sysupdate-ab.md#updates-over-http). |
| `secure_boot_signing_request`, `secure_boot_import_response` | Offline signing of UKIs and ESP boot binaries such as systemd-boot; see [Secure Boot](docs/secure-boot.md). |
| `secure_boot_signing_manifest` | Lists signing requests for an external signer such as the reference `@rules_mkosi//mkosi:secure_boot_signer`; see [signing in CI](docs/secure-boot.md#signing-in-ci). |
| `secure_boot_signed_image` | Disk image with signed boot binaries and Secure Boot key auto-enrollment; see [Secure Boot](docs/secure-boot.md#signed-disk-images-and-key-auto-enrollment). |
| `installer_addon`, `installer_medium` | Install-mode addon and installation medium for a USB drive, derived from a release image; see [installation media](docs/installation-media.md). Return `InstallerAddonInfo` and `InstallerMediumInfo`. |
| `managed_python_test` | Runs a Python test on rules_mkosi's managed interpreter with an empty `PATH`. |
| `MkosiToolchainInfo`, `MkosiQemuToolchainInfo`, `DebianToolsInfo`, `DebianSnapshotInfo` | Toolchain and snapshot providers for advanced integrations. |

Lower-level symbols used by the toolchain repositories and tests (`debian_snapshot`, `qemu_executable`, `qemu_ovmf_toolchain`, `qemu_ovmf_smoke_test`, the `*_boot_config` rules, `secure_boot_ephemeral_test_fixture`, and `sysupdate_ephemeral_test_fixture`) are exported but are not needed for normal use.

`@rules_mkosi//mkosi:esp_manifest` checks a disk image before install tooling writes it to a device: it prints the ESP manifest of a `secure_boot_signed_image`, or lists and extracts other ESP files, without mounting the image; see [reading the ESP manifest](docs/secure-boot.md#reading-the-esp-manifest-of-a-disk-image).

## Building images

`mkosi_image` takes exactly one of:

- `config`: a single mkosi configuration file (tracer mode only).
- `config_tree`: an `mkosi_config_tree` directory containing `mkosi.conf`; `mkosi.conf.d/`, `mkosi.profiles/`, and `mkosi.extra/` keep their relative paths.

```starlark
load("@rules_mkosi//mkosi:defs.bzl", "mkosi_config_tree", "mkosi_image", "mkosi_rootfs_payload", "mkosi_source_tree")

mkosi_config_tree(name = "os_config", src = "mkosi")

mkosi_source_tree(
    name = "project_sources",
    src = "src",
    executable_paths = ["mkosi.build"],
)

mkosi_rootfs_payload(
    name = "app",
    src = ":app_binary",
    destination = "/usr/local/bin/app",
    executable_paths = [""],  # [""] marks a single-file payload executable.
)

mkosi_image(
    name = "os",
    config_tree = ":os_config",
    source_trees = {"src": ":project_sources"},  # Paths as used by BuildSources=.
    rootfs_payloads = [":app"],
)
```

- Bazel does not preserve source mode bits; list scripts that must stay executable in `executable_paths`.
- `mkosi_config_tree` can also assemble a tree, see [Assembling configuration trees](#assembling-configuration-trees).
- `rootfs_payloads` install files as root-owned `0644` (`0755` if executable), directories `0755`, timestamps zero.
  Relative symlinks inside trees are kept.
  Use them for units (`/usr/lib/systemd/system`), sysusers and tmpfiles definitions, binaries, and `/etc/skel` content.
  Do not put secrets in payloads.
- Traversal, colliding or overlapping destinations, duplicate sources, and escaping symlinks fail before anything is staged.

The rule always produces an uncompressed raw disk image; configuration cannot change the output format or location.

### Assembling configuration trees

Instead of `src`, `mkosi_config_tree` can assemble a tree from `srcs`, placed at their path relative to the package of the listed target minus `strip_prefix`, and from `trees`, keyed by the directory to place them in.
A `trees` target may be listed under several keys, for example to share files between the image and mkosi's default initrd, which reads `mkosi.initrd.conf/`.
An `mkosi_config_tree` or a generated directory in `trees` contributes its contents, and the former also its `executable_paths`; other targets contribute their files at their package-relative paths.

```starlark
mkosi_config_tree(
    name = "boot_splash",
    srcs = glob(["splash/**"]),
    strip_prefix = "splash",
    executable_paths = ["usr/lib/systemd/system-generators/splash-generator"],
)

mkosi_config_tree(
    name = "os_config",
    srcs = glob(["mkosi/**"]),  # mkosi/mkosi.conf becomes mkosi.conf.
    strip_prefix = "mkosi",
    trees = {
        "mkosi.extra": ":boot_splash",
        "mkosi.initrd.conf/mkosi.extra": ":boot_splash",
    },
    executable_paths = ["mkosi.extra/usr/local/bin/tool"],
)
```

One action copies the inputs into a new directory; directories merge, while duplicate files fail.
Traversal, absolute paths, and collisions fail during analysis where the paths are known.
Bazel copies what a symlink points to, so the action rejects `srcs` and `trees` source files that are, or lie below, a symlink in their package, such as the links of `systemctl enable`.
Wrap a directory with symlinks in `mkosi_config_tree(src = ...)` and map it through `trees`; `src` keeps relative links and rejects absolute or escaping ones.
The check sees symlinks only when the action runs locally or sandboxed: under remote execution, or on a remote-cache hit for an action first run there, Bazel may deliver a symlinked source as the content that it points to.
Inside a fetched archive repository, a committed link that mimics Bazel's own layout may still be followed, as the archive can ship arbitrary content anyway.

## Tracer and release modes

| | `mode = "tracer"` (default) | `mode = "release"` |
| --- | --- | --- |
| Packages | Downloaded over the network, or only from `debian_snapshot` and `extra_packages` if set; network blocked | Only from `debian_snapshot` and `extra_packages`; network blocked |
| Caching | Never cached (`no-cache`) | Local, disk, and remote caches |
| Configuration | `config` or `config_tree` | `config_tree` only |
| Required attributes | — (`debian_snapshot` optional) | `debian_snapshot`, `release_seed`, `release_source_date_epoch` |
| `firmware = "bios"`, UKI, dm-verity | Not supported | Supported |

Set `debian_snapshot` on a tracer image to build it without network access, for example in CI.
It then installs packages only from the snapshot, so `Repositories=` may name only components that the snapshot contains.
Like release builds, it then uses fixed sandbox files (`passwd`, `group`, `hosts`, `nsswitch.conf`, and an apt configuration) instead of the host's.

```starlark
mkosi_image(
    name = "release",
    config_tree = ":release_config",
    mode = "release",
    debian_snapshot = "@mkosi_debian_snapshot//:repository",
    release_seed = "00000000-0000-4000-8000-000000000015",
    release_source_date_epoch = 1797474866,
)
```

A release configuration must resolve `Seed=` and `SourceDateEpoch=` to `release_seed` and `release_source_date_epoch`, and `Distribution=`, `Release=`, and `Snapshot=` to the snapshot's values.
It may reference only files inside its declared trees.
Release mode rejects these settings, which could import host state, a network package source, or key material:

- `[Match]` and `[TriggerMatch]` sections, `Incremental=`, and proxies;
- `ExtraTrees=` and lifecycle scripts (`mkosi.prepare`, `mkosi.build`, `mkosi.postinst`, and the other `*Scripts=` settings);
- host microcode and host kernel modules;
- signing and encryption keys: `SecureBootKey=`, `SecureBootCertificate=`, `VerityKey=`, `VerityCertificate=`, `SignExpectedPcrKey=`, `SignExpectedPcrCertificate=`, an engine or provider in their `*Source=` settings, `Passphrase=`, and `Key=`, also when they name files inside the declared trees, such as an `mkosi.key` or `mkosi.crt` that mkosi picks up from the configuration directory.
  Sign release images after the build with [Secure Boot](docs/secure-boot.md) and [sysupdate](docs/sysupdate-ab.md) signing requests instead.

Release images do not keep an APT source; build a new image from a new snapshot to update packages.
systemd-repart derives an ext4 file system's UUID from `Seed=`, but `mkfs.ext4` picks a random directory hash seed.
So release builds that format partitions pass `-E hash_seed=` with a UUID derived from `Seed=`, as systemd-repart derives UUIDs, through `SYSTEMD_REPART_MKFS_OPTIONS_EXT4`.
A configuration that sets `SYSTEMD_REPART_MKFS_OPTIONS_EXT4` with `Environment=` replaces these options and must pin `hash_seed` itself.
Use `rootfs_payloads` instead of scripts for extra content.

A `release_source_date_epoch` of `0` makes systemd-sysusers record a 1970 password change, which forces a password change on first login.
Use a real epoch, such as the snapshot time (`1797474866` for `20261217T023426Z`).

### Legacy BIOS

`firmware = "bios"` is an x86-64 compatibility tier for release images.
It uses GRUB i386-pc, requires one GPT BIOS boot partition of at least 1 MiB and an amd64 snapshot, and rejects UKIs, dm-verity, and Secure Boot.
It has no authenticated or measured boot chain.
Like the UEFI tier, it is qualified on physical hardware only as far as a release's [hardware qualification](docs/hardware-qualification.md) records it.

### Unsigned UKI and dm-verity

In release mode, `unified_kernel_image = "unsigned"` produces a UKI and `verity = "hash"` (which requires the UKI) produces a dm-verity protected root whose root hash is embedded in the UKI.
Both require UEFI.
Give the `Verity=hash` partition `SizeMinBytes=`, or `Minimize=` together with its data partition; the bundled `systemd-repart` reserves no default size for it, so release builds reject a hash partition without either.
To sign the UKI outside Bazel, see [Secure Boot](docs/secure-boot.md).

### UKI profiles

A release UKI can have [UKI profiles](https://uapi-group.org/specifications/specs/unified_kernel_image/#multi-profile-ukis), alternative command lines that systemd-boot offers as separate menu entries, from `UnifiedKernelImageProfiles=` or `mkosi.uki-profiles/*.conf` in the configuration tree:

```ini
[UKIProfile]
Profile=ID=factory-reset
        TITLE=Factory reset
Cmdline=systemd.unit=factory-reset.target
```

mkosi adds them after the UKI's default profile, `main`, which systemd-stub boots without a profile selector, and gives each the base command line, including `roothash=`, followed by its `Cmdline=`.
The profile files must be inside the configuration tree.
Release mode builds the whole UKI with `SignExpectedPcr=no`, because it has no key to sign expected PCRs with, and rejects `SignExpectedPcr=yes` and a profile that sets `SignExpectedPcr=`: mkosi 27.1 needs ukify 258 for a profile that disables it, and the Debian tools ship ukify 257.
The [UKI metadata](#providers) lists the UKI's base sections under `sections` and each profile under `profiles`, with its index, `ID=`, `TITLE=`, own sections and the command line that applies to it, its own or the base one; building it fails if any profile's command line lacks the image's `roothash=`.
`sysupdate_payload` and Secure Boot signing treat a multi-profile UKI like any other: one PE file, signed as a whole.

### Installation media

`installer_medium` turns an amd64 UEFI release image with a UKI, dm-verity and `self_installing = True`, or a `secure_boot_signed_image` of it, into a disk image for a USB drive that boots the release in install mode:

```starlark
mkosi_image(
    name = "os",
    self_installing = True,  # Adds the installer; needs the systemd-repart and udev packages in the image.
    verity = "hash",
    # Other attributes of a release image.
)

installer_addon(name = "install")  # erase_target = True for a medium that may erase the target disk.

installer_medium(
    name = "os_installer",
    addon = ":install",  # For a secure_boot_signed_image, the secure_boot_import_response that signed the addon.
    image = ":os",  # Or a secure_boot_signed_image of it.
    target_devpaths = ["/devices/pci0000:00/0000:00:06.0/*"],
)
```

`installer_addon` builds a systemd-stub addon, with ukify from the pinned Debian tools, whose command line starts with `rules_mkosi.install=require`, or `rules_mkosi.install=force` with `erase_target`.
The medium is the image with a partition labelled `rules-mkosi-pristine-esp` appended, which holds a block copy of the ESP as built, `rules-mkosi/installer.conf` on the ESP with one `TargetDevpath=` line per glob over udev's `DEVPATH` in `target_devpaths`, and the addon at `loader/addons/rules-mkosi-install.addon.efi` on the ESP, which systemd-stub applies to every UKI that the medium boots.
The pristine ESP, which the installer copies to the target, has no addon, so the installed release boots normally.
Sign the addon for a Secure Boot medium with `secure_boot_signing_request(image = ":install")` and `secure_boot_import_response`, with the certificate of the image's UKI; analysis fails for an unsigned addon on a signed image, a signed one on an unsigned image, another certificate, and an image that declares signing material unless it is the `secure_boot_signed_image` that signs it as declared, as for [`sysupdate_payload`](docs/sysupdate-ab.md#versions-derived-from-the-inputs).
Its `raw_image` output group holds only the disk image, and `qemu_ovmf_boot_test` boots it like an image.
In install mode, the release's installer finds the disk that the medium selects, copies the release's ESP as built, its root and verity partitions and its empty A/B slots onto it with systemd-repart, verifies the copies and powers off; remove the medium before the device boots again.
It writes only to an empty disk unless the addon erases; units that must not run while installing add `ConditionKernelCommandLine=!rules_mkosi.install`.
If the selector, or without one emptiness, gives no disk or several, it lists the candidate disks on every active console and asks for the target's kernel name there, so add `console=tty0` to the kernel command line to answer with a screen and keyboard besides the serial console; a disk that is not empty chosen there also needs `erase <name>`, even if the addon erases.
When it cannot install, for example after `abort` or 10 minutes without an answer, it prints a `rules_mkosi: install failed: <CODE>: <reason>` line on the consoles and powers off.
[Installation media](docs/installation-media.md) describes how to choose `target_devpaths`, write a medium to a USB drive and answer the installer, and [self-installing images](docs/design/0006-self-installing-images.md) the installer's design.

`qemu_ovmf_install_test` boots a medium as a USB drive with blank target disks behind PCI Express root ports in declared slots, checks that the expected disk holds the release and the other disks and the medium are unchanged, and boots the installed disk:

```starlark
qemu_ovmf_install_test(
    name = "os_installer_test",
    expected_target = "target",  # Or expected_failure = "INSTALLER_TARGET_NOT_EMPTY", for example.
    machine_args = ["-machine", "q35", "-m", "2048M"],
    medium = ":os_installer",
    target_disks = [
        {"interface": "nvme", "name": "target", "pci_slot": 6, "size_mib": 4096},
        {"interface": "nvme", "name": "spare", "pci_slot": 7, "size_mib": 4096},
    ],
)
```

`expect_prompt` types answers into the serial console, one each time the installer asks, such as `expect_prompt = ["{target}", "erase {target}"]`, where `{<disk name>}` stands for the kernel name that the guest gives that target disk.

### Compressed read-only roots

A dm-verity root is read-only, so it can be a compressed [erofs](https://erofs.docs.kernel.org/) file system instead of ext4, which shrinks the root to a fraction of its uncompressed size.
Set `Format=erofs` and `Compression=zstd` or `lzma`, optionally with `CompressionLevel=`, on the `Verity=data` partition, and `Minimize=best` on it and on its `Verity=hash` partition, so that the file system and the hash tree only cover the root's contents.
`lzma` gives the smallest root but decompresses slowest at run time; `zstd` reads faster for a slightly larger root.
Higher levels mostly cost build time: for the 274 MB root of the A/B test image, zstd level 3 gives 175 MiB in 2 s, level 15 170 MiB in 42 s, and lzma level 6 167 MiB in 12 s.
Already compressed files, such as Debian's xz-compressed kernel modules, gain nothing.
mkosi's default initrd loads the `erofs` and `dm-verity` modules; if you set `KernelInitrdModules=`, keep `default` or list both.
For A/B slots, update payloads and which outputs suit Bazel caches, see [compressed A/B roots](docs/sysupdate-ab.md#compressed-read-only-roots).

### Two-stage releases

`mkosi_base` installs packages from the snapshot once, without an image version.
`mkosi_image(base = ...)` then finalizes it for one version without the snapshot, so a new version does not repeat package installation.
See [two-stage releases](docs/sysupdate-ab.md#two-stage-releases).

### Extra packages

`extra_packages` installs Debian packages that the snapshot does not lock, such as a kernel with a patch that is not in Debian yet, a vendor's firmware, or a package that you build yourself:

```starlark
# MODULE.bazel
http_file = use_repo_rule("@bazel_tools//tools/build_defs/repo:http.bzl", "http_file")

http_file(
    name = "vendor_kernel_deb",
    sha256 = "...",
    urls = ["https://vendor.example/linux-image-6.12.0-vendor_6.12.0-1_amd64.deb"],
)

# BUILD.bazel
mkosi_base(
    name = "base",
    config_tree = ":base_config",  # Packages=linux-image-6.12.0-vendor ...
    debian_snapshot = "@my_debian//:repository",
    extra_packages = ["@vendor_kernel_deb//file"],
    release_seed = "00000000-0000-4000-8000-000000000015",
    release_source_date_epoch = 1797474866,
)
```

The build serves the files to APT as a local repository next to the snapshot mirror, so `Packages=` selects them by package name and dpkg runs their maintainer scripts, unlike `rootfs_payloads`.
APT prefers an extra package to a snapshot package of the same name whatever their versions, so an extra package can replace one, such as `linux-image-amd64`.
Dependencies must be in the snapshot lock or in `extra_packages`; otherwise the build fails with `PACKAGE_RESOLUTION_FAILURE`.
Each file must be a Debian binary package for the snapshot's architecture or `all`, and no two may have the same package name; the file name does not matter.
The packages stay out of the snapshot lock, so pin downloads by hash.
They are build inputs, so a changed package changes the cache key and a version derived with `image_version_from_inputs`.
mkosi's default initrd is built from the same repositories, so `InitrdPackages=` can select them too, and the kernel modules initrd of a finalized image takes the modules of the kernel in the base.

Set `extra_packages` on the `mkosi_base` of a two-stage release, or on an `mkosi_image` with `debian_snapshot`.
`extra_packages_metadata` of `MkosiBaseInfo` and `MkosiImageInfo` lists each package's name, version, architecture, size, and SHA-256, and `mkosi_reproducibility_manifest` records it next to the build metadata, which identifies the snapshot packages by the digest of their lock.

### arm64 images

An image has the architecture of its `debian_snapshot`.
Build an arm64 image from an arm64 snapshot, such as `@mkosi_debian_snapshot_arm64//:repository` or your own [arm64 lock](#debian-snapshots), and set `Architecture=arm64` in its configuration; a configuration that resolves `Architecture=` to another architecture than the snapshot's fails the build.

```ini
[Distribution]
Distribution=debian
Release=trixie
Snapshot=20261217T023426Z
Architecture=arm64
```

On a Linux x86-64 execution platform, the image is cross-built: the amd64 Debian tools assemble it, and only the image's own programs, such as package maintainer scripts, run under the Debian tools toolchain's pinned static `qemu-aarch64`.
The action registers the emulator in a `binfmt_misc` instance that only its own user namespaces see, which needs Linux 6.7 or newer but neither root nor a `binfmt_misc` registration on the host, and it ignores the host's registrations.
To qualify a host for arm64 images, run `bazel test --config=kernel_preflight //mkosi/private:binfmt_runner_host_test` from a rules_mkosi checkout.

On a Linux aarch64 execution platform, the image is built natively: the arm64 Debian tools, from the built-in arm64 lock with their own pinned archive digest, and a static aarch64 launcher and Python assemble it without an emulator.
That platform cannot build amd64 images; their analysis fails with a message that names the supported execution platforms.
Two cross builds, or two native builds, produce the same image, but a cross-built and a natively built image are not byte-identical, because they run different tool binaries.
Build the executables in `rootfs_payloads` for arm64 yourself, for example with `platform_transition_filegroup` from bazel_lib.
Release images of arm64 support the same UKI, dm-verity, A/B and update payload settings as those of amd64: their partitions use the `root-arm64` and `root-arm64-verity` types, the ESP holds `systemd-bootaa64.efi` and `BOOTAA64.EFI`, `MkosiImageInfo.architecture` is `arm64`, and their `sysupdate_transfers` need `architecture = "arm64"`.
Give the ESP at least 512 MiB: systemd-repart formats it as FAT32 with 4 KiB clusters, and the UEFI firmware does not mount a FAT32 file system with fewer than 65525 clusters.
`qemu_ovmf_boot_test` boots arm64 images with `qemu-system-aarch64` and AAVMF, including A/B update lifecycles: under TCG on Linux x86-64, and with KVM where available on Linux aarch64; see [boot tests](#boot-tests).
[Secure Boot signing](docs/secure-boot.md) works the same for arm64 images; sign `EFI/systemd/systemd-bootaa64.efi` instead of `EFI/systemd/systemd-bootx64.efi`.

### Device trees

Most embedded arm64 boards describe their hardware with a device tree instead of ACPI.
A release UKI can carry the device trees that a package in the image ships, such as Debian's arm64 kernel package or a vendor kernel from [`extra_packages`](#extra-packages), so that they are covered by the UKI's signature and measurement.
Select them with mkosi's [`Devicetrees=`](https://github.com/systemd/mkosi/blob/v27.1/mkosi/resources/man/mkosi.1.md): glob patterns, matched against the paths of the `.dtb` files below `/usr/lib/modules/<kver>/dtb/`, `/usr/lib/firmware/<kver>/device-tree/` and `/usr/lib/linux-image-<kver>/` of the image, where a pattern prefixed with `-` excludes and the last matching pattern wins.

```ini
[Content]
Devicetrees=vendor/board-*.dtb
```

One selected device tree becomes the UKI's `.dtb` section, which systemd-stub installs on every machine, replacing the device tree that the firmware provides.
Several become `.dtbauto` sections, and systemd-stub installs the first one whose first compatible string equals that of the firmware's device tree, or, if the firmware provides none, that of a matching `.hwids` section; otherwise the firmware's device tree, or ACPI, stays in effect.
Select several device trees for an image that boots on different boards, and a single one only for an image that must always replace the firmware's device tree.
mkosi selects them in sorted path order, so the sections do not depend on the file system.
A release build fails if a pattern without `-` selects no device tree of the image's kernel, or if the patterns select none, where mkosi only warns.
The [UKI metadata](#providers) (`MkosiImageInfo.uki_metadata`) lists each `.dtb` and `.dtbauto` section under `devicetrees`, with the root compatible strings, the size and the SHA-256 of the device tree, which equals the digest of the selected `.dtb` file; `mkosi_reproducibility_manifest` records the metadata.
Building it fails for a section that is not a device tree, or a `.dtbauto` section without a compatible string, which systemd-stub could never select.
Device tree overlays are not applied: systemd-stub does not apply `.dtbo` files, so merge them into the `.dtb` with the [`devicetree`](#compiling-device-trees) rule before it is installed.

A compiled device tree from anywhere else, such as a board vendor's download or another Bazel rule, goes into `devicetrees`:

```starlark
mkosi_image(
    name = "board_image",
    config_tree = ":board_config",
    debian_snapshot = "@my_debian_arm64//:repository",
    devicetrees = ["//board:board.dtb"],
    mode = "release",
    unified_kernel_image = "unsigned",
    # ...
)
```

The build checks that each file is a flattened device tree (magic `0xd00dfeed`) with a root compatible string, and hands it to ukify together with the device trees that `Devicetrees=` selects from packages, ahead of them and whatever their patterns exclude; the rules above decide between `.dtb` and `.dtbauto`.
The files are never copied into the image tree, so they are only in the UKI, not in the root file system, the ESP, or any other partition or output, with or without dm-verity.
`devicetrees` requires release mode and `unified_kernel_image`; file names must end with `.dtb`, be unique, and consist of letters, digits, `.`, `_`, `+` and `-`.
The files are build inputs, so a changed device tree changes the cache key and a version derived with `image_version_from_inputs`.

To boot a UKI with its device tree under QEMU, note that the firmware of the arm64 `virt` machine passes ACPI tables and no device tree, so systemd-stub selects no `.dtbauto` section.
With `machine_args = ["-machine", "virt,acpi=off", "-m", "1G"]` on `qemu_ovmf_boot_test`, it passes QEMU's device tree, whose compatible string is `linux,dummy-virt`, and a `.dtbauto` section with that first compatible string replaces it; `//mkosi/tests/arm64:uki_release_devicetree_boot_test` checks this with a modified copy of QEMU's device tree.

#### Compiling device trees

`devicetree` builds `<name>.dtb` from a board's `.dts` source, or from a compiled `.dtb`, and overlays, with `cpp`, `dtc` and `fdtoverlay` from the pinned Debian tools:

```starlark
load("@rules_mkosi//mkosi:defs.bzl", "devicetree")

devicetree(
    name = "board",
    src = "board.dts",
    hdrs = glob(["*.dtsi", "include/dt-bindings/**/*.h"]),
    includes = ["include"],
    defines = ["BOARD_REVISION=2"],
    overlays = ["display.dtso"],
)
```

Like the Linux kernel's build, it preprocesses each source with `cpp -nostdinc -undef -x assembler-with-cpp -D__DTS__`, so that sources can `#include` dt-bindings headers and use macros, then compiles it with `dtc`.
`hdrs` lists the files that sources include, and `includes` the directories, relative to the package, that `#include <...>` and `/include/` search.
With `overlays`, `.dts`/`.dtso` sources with `/plugin/;` or compiled `.dtbo` files, the base is compiled with symbols, so that overlays can refer to its labels, and `fdtoverlay` applies the overlays in order and fails if one does not apply.
The result must be a device tree whose root has a compatible string; pass it to `mkosi_image(devicetrees = ...)`.
The tools run without network and the output does not depend on the build time.

### Image identity

`image_id` and `image_version` (or `image_version_file` for versions only known at build time) set mkosi's `ImageId=` and `ImageVersion=` and expand Make variables.
`image_version_from_inputs = True` instead derives the version from a hash of everything that the image build reads and of the signing certificates and keys declared in `version_signing_certificates` and `version_auto_enroll_keys`, so an unchanged image keeps its version; see [versions derived from the inputs](docs/sysupdate-ab.md#versions-derived-from-the-inputs) for why such releases are installed by explicit version.
The `image_version_inputs` output group then holds a JSON manifest of every covered input with its SHA-256; diff the manifests of two builds to see why their versions differ.
`image_id` uses lowercase letters, digits, `.`, `_`, and `-`; a version uses letters, digits, and `.`.
See [image identity](docs/sysupdate-ab.md#image-identity) for A/B partition labels and their 36-character limit.

## Debian snapshots

`@mkosi_debian_snapshot//:repository` is the built-in snapshot: Debian 13, amd64, `main` only, with a small package set (the Debian tools closure).
`@mkosi_debian_snapshot_arm64//:repository` is the same package set for arm64, with `linux-image-arm64` and `grub-efi-arm64-bin` instead of the amd64 kernel and boot loaders, for [arm64 images](#arm64-images).
For other packages, components, or a different snapshot time, lock your own.

1. Write a JSON specification in the format of [`debian13.spec.json`](mkosi/debian/debian13.spec.json):

   ```json
   {
     "version": 1,
     "sources": [
       {
         "channel": "trixie main non-free-firmware",
         "url": "https://snapshot.debian.org/archive/debian/20261217T023426Z"
       }
     ],
     "archs": ["amd64"],
     "packages": ["amd64-microcode", "openssh-server"]
   }
   ```

   `channel` is the codename followed by its components; `main` is required.
   `archs` names the one architecture that the lock resolves, `["amd64"]` or `["arm64"]`; `all` packages are always included.
   For both architectures, keep two specifications and locks, such as `debian.amd64.spec.json` and `debian.arm64.spec.json`, with one `debian_lock` target and one `debian_tools.snapshot` each, because the dependency closures differ.

2. Declare the lock targets next to the specification in `os/BUILD.bazel`:

   ```starlark
   load("@rules_mkosi//mkosi:defs.bzl", "debian_lock")

   debian_lock(
       name = "debian_lock",
       spec = "debian.spec.json",
       lock = "debian.lock.json",
   )
   ```

   Then generate or refresh the lock with one command (it needs network access; extra arguments such as `--release` reach the generator):

   ```console
   bazel run //os:debian_lock.update
   ```

   The lock contains the `Pre-Depends`/`Depends` closure of the requested packages plus every `Essential` and `required` package.
   `Recommends` and `Suggests` are not followed.
   Name a provider explicitly when a virtual package is ambiguous.

   The lock records `spec_sha256`, the SHA-256 of the normalized specification.
   `//os:debian_lock_test` fails without network access when the lock does not match its specification and names the update command, so humans and bots such as Renovate refresh the lock with that single command after editing the specification.
   Locks generated before `spec_sha256` existed stay valid for builds but fail this test until they are regenerated once.
   Without the macro, run `bazel run @rules_mkosi//mkosi/debian:generate_lock -- --spec os/debian.spec.json --output os/debian.lock.json`; add `--check-spec` to only check it offline, or `--check` to regenerate it and compare.

3. Declare it in the root `MODULE.bazel`:

   ```starlark
   debian_tools.snapshot(
       name = "my_os_debian",
       lock = "//os:debian.lock.json",
       # lock_sha256 = "...",  # Optional: also pin the lock's digest.
   )
   use_repo(debian_tools, "my_os_debian")
   ```

   `name` must be unique across all modules and cannot be a built-in `mkosi_debian_*` name; `<name>_packages` is reserved too.

4. Use `@my_os_debian//:repository` as `debian_snapshot`, and select extra components with mkosi's `Repositories=`:

   ```ini
   [Distribution]
   Distribution=debian
   Release=trixie
   Snapshot=20261217T023426Z
   Repositories=non-free-firmware
   ```

The build verifies the snapshot's `InRelease` signature with Debian's archive keyring and every index and package against the lock.
A tampered lock, a missing package, or a `Repositories=` component that is not in the lock fails the build.

## Boot tests

```starlark
load("@rules_mkosi//mkosi:defs.bzl", "qemu_ovmf_boot_test", "qemu_seabios_boot_test")

qemu_ovmf_boot_test(
    name = "uefi_boot_test",
    image = ":demo",
)

qemu_seabios_boot_test(
    name = "bios_boot_test",
    image = ":bios_release",  # Requires firmware = "bios".
)
```

The test boots a read-only snapshot of `MkosiImageInfo.raw_image`, waits for the exact `readiness_marker` on the serial console, and requires a clean guest shutdown.
The default `readiness_marker`, `systemd[1]: initrd-switch-root.service: Deactivated successfully.`, is logged only by the systemd of the root file system after the switch from a systemd initrd, as mkosi builds it, so an image whose root cannot boot fails the test.
Lines such as `systemd[1]: Hostname set to <demo>.` also appear in the initrd and do not prove that.
The default is an info-level systemd message on the console, so an image whose kernel command line lowers systemd's console log level, for example with `quiet` or `systemd.log_level=notice`, does not print it and must set its own `readiness_marker`.

`qemu_ovmf_boot_test` picks QEMU, the UEFI firmware, the machine, and the serial console by `MkosiImageInfo.architecture`.
amd64 images boot with OVMF on a `q35` machine with 512 MiB; arm64 images boot with AAVMF on a `virt` machine with 1 GiB and the `max` CPU, and their serial console is `ttyAMA0` (`KernelCommandLine=console=ttyAMA0`).
512 MiB is too little for a UKI with a large initrd, such as the default mkosi initrd of about 120 MiB in this repository's Debian 13 release test images, with or without Secure Boot: the UKI's EFI stub logs `Failed to load initrd: 0x8000000000000009` and `Out of resources` on the serial console, and the test fails with `READINESS_TIMEOUT` and that serial log.
Give such guests more memory in `machine_args`, such as `["-machine", "q35", "-m", "2048M"]`, as this repository's release boot tests do.
Guests of another architecture than the execution platform, such as arm64 guests on Linux x86-64, always run under TCG, so a boot takes tens of seconds instead of a few; the default `moderate` timeout covers a single boot.
On Linux aarch64, arm64 guests are native: they use KVM where `/dev/kvm` is accessible, on a `virt` machine with the host's GIC version and the `max` CPU.
`secure_boot = True` supports only amd64 images.

Further attributes set the shutdown markers, QEMU machine arguments, the accelerator (KVM with a TCG fallback by default), the deadlines, and the retained log size; see [`qemu_ovmf_boot_config`](docs/api/defs.md#qemu_ovmf_boot_config) and [`qemu_seabios_boot_config`](docs/api/defs.md#qemu_seabios_boot_config).

`qemu_ovmf_boot_test` also supports multi-boot scenarios such as A/B updates:

- `allow_reboot = True` keeps one QEMU process, its writable image snapshot, and the UEFI variables across guest reboots;
- `progress_markers` must appear in order before `readiness_marker`;
- `read_only_shares` maps directory targets to virtio-9p mount tags (1 to 31 characters) that the guest mounts with `mount -t 9p -o trans=virtio,ro <tag> <path>`;
- `http_shares` maps targets to URL paths: the guest downloads their files, and the contents of their directories, from `http://10.0.2.100/<path>/` through a virtio network interface on QEMU's user network, which reaches nothing else.
  Give the guest the address `10.0.2.15/24`, statically or with DHCP.
  Successful responses for files carry a `Content-Digest: sha-256=:<base64>:` header (RFC 9530) and `Accept-Ranges: bytes`, so updaters can verify downloads by digest and fetch parts of files one range per request.
  A single byte range gets `206 Partial Content`, and a range that starts at or after the end of the file, or `bytes=-0`, gets `416` with `Content-Range: bytes */<size>`; a request for several ranges gets the whole file with `200`, which clients that require `multipart/byteranges`, such as zsync, reject.
  `Content-Digest` always describes the whole file, also in a `206` response, and `HEAD` requests honor `Range` like `GET`.

Firmware, serial, QEMU, and boot-evidence logs are written to the test's undeclared outputs.
QEMU runs with a seccomp filter that makes `io_uring_setup` fail, so that it waits for events with epoll: the io_uring main loop of QEMU 10.2 and later sometimes misses a wakeup, so a guest's reset request stays unhandled and the boot test fails with `READINESS_TIMEOUT` ([#292](https://github.com/maxbirkner/rules_mkosi/issues/292), [QEMU #4581](https://gitlab.com/qemu-project/qemu/-/work_items/4581)).
Membership in the `kvm` group grants KVM access.
A Bazel server started without supplementary groups needs a user ACL instead, such as `sudo setfacl -m "u:$USER:rw" /dev/kvm`.

## Providers

Select artifacts through provider fields, never by file name or `DefaultInfo` order; `DefaultInfo.files` of `mkosi_image` contains every artifact that is not `None`.
Without a custom rule, `filegroup(srcs = [":os"], output_group = "raw_image")` or `bazel build --output_groups=raw_image` selects only the raw disk image of `mkosi_image`, `secure_boot_signed_image` or `installer_medium`.
[`MkosiImageInfo`](docs/api/defs.md#MkosiImageInfo) has the raw image, build and partition metadata, and the UKI and dm-verity artifacts of release images, and [`MkosiBaseInfo`](docs/api/defs.md#MkosiBaseInfo) the output of `mkosi_base`.
The [API reference](docs/api/defs.md) lists the fields of every provider; for the update and signing providers see also [A/B updates](docs/sysupdate-ab.md#update-payloads) and [Secure Boot](docs/secure-boot.md).
`QemuOvmfBootConfigInfo` is a deprecated alias of `QemuBootConfigInfo`.

## Python

mkosi runs on a Bazel-managed CPython 3.14 resolved through `@rules_python//python:toolchain_type`, independent of your default Python version.
To supply your own interpreter, register a Python 3.14 toolchain whose runtime is an in-build interpreter with its complete files.
Host `interpreter_path` runtimes and other major/minor versions are rejected.

```starlark
register_toolchains("//toolchains:python_3_14")
```

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `KERNEL_CAPABILITY_FAILURE` | The host does not meet the [host-kernel contract](docs/design/0004-host-kernel-contract.md). Each `FAIL` line names its remediation; a `FAIL binfmt_misc` line concerns [arm64 images](#arm64-images) on Linux x86-64. Do not disable the Linux sandbox. |
| `TOOLCHAIN_FAILURE` | A registered toolchain is missing or could not start; check the toolchain setup above. |
| `NETWORK_FAILURE` | A tracer build could not download packages, although apt retries failed downloads. |
| `PACKAGE_RESOLUTION_FAILURE` | APT could not install a package or dependency offline; add it to your snapshot's lock or to `extra_packages`. |
| `EXTRA_PACKAGE_FAILURE` | A file in `extra_packages` is not a Debian binary package, repeats another one's package name, or is built for another architecture than the snapshot. |
| `Failed to connect to https://snapshot.debian.org/...` while fetching a snapshot | The service throttles; Bazel retries 7 times by default. Allow more attempts in your `.bazelrc`, for example `common --http_connector_attempts=12 --http_connector_retry_max_timeout=60s`. |
| `ASSEMBLY_FAILURE` | mkosi failed; its output is preserved in the action log. |
| `VM_FAILURE` | A boot test failed; inspect the retained serial, firmware, and QEMU logs. |
| `release configuration ... is not supported` or `must resolve to ...` | See [release mode](#tracer-and-release-modes). |
| `unable to find library -lc` or `libc of the specified target requires dynamic linking` | See [static bootstrap toolchain](#static-bootstrap-toolchain). |
| Boot tests are slow | QEMU fell back to TCG. The test log prints `QEMU accelerator: tcg`; grant `/dev/kvm` access. Guests of another architecture than the execution platform always use TCG. |
| `the Debian tools for arm64 execution platforms cannot build amd64 images` | Build amd64 images on a Linux x86-64 execution platform. |
| `no Debian tools for the CPU ...` | The launcher runs only on Linux x86-64 and aarch64. |

To qualify a host before building, run the preflight from a rules_mkosi checkout:

```console
bazel shutdown
bazel test --config=kernel_preflight //mkosi/private:kernel_preflight_host_test
bazel test --config=kernel_preflight //mkosi/private:binfmt_runner_host_test  # Only for arm64 images on x86-64.
# On Linux aarch64 hosts, add --config=linux_aarch64; the binfmt_misc test does not apply there.
```

### Static bootstrap toolchain

The Debian launcher and namespace runner must link fully static.
They are built for the platform selected by `@rules_mkosi//mkosi/toolchain:bootstrap_platform`; by default, that is a Linux aarch64 platform on Linux aarch64 hosts and a Linux x86-64 platform on every other host, such as one that executes remotely, with the `llvm` module's `@llvm//constraints/libc:musl` and `@llvm//constraints/pie:off` constraints (`@rules_mkosi//mkosi/toolchain/bootstrap_cc:linux_x86_64_musl` or `linux_aarch64_musl`), while their runfiles keep the current platform.
Their transition puts `@rules_mkosi//mkosi/toolchain/bootstrap_cc:all`, the `llvm` module's Linux x86-64 and aarch64 C/C++ toolchains, before every registered C/C++ toolchain with `--extra_toolchains`, so neither your registrations nor the order of your dependencies change them, and no registration is needed.
They match only Linux x86-64 and aarch64 platforms with `@llvm//constraints/libc:musl`, and only below the bootstrap executables; a Linux x86-64 execution platform can also cross-build for `linux_aarch64_musl`.
The transition also puts the platform selected by `@rules_mkosi//mkosi/toolchain:bootstrap_execution_platform` (default: the same static platform) first in `--extra_execution_platforms`, so that the toolchain's own helper tools, which are built for the execution platform, link statically against musl too, without a host C/C++ compiler or the `llvm` module's glibc runtime.
The first build compiles musl, libc++, and the compiler runtimes from source, once for the executables and once, optimized, for the helper tools.

The compile and link actions below the bootstrap executables run on that execution platform.
The default declares no `exec_properties`, so with remote execution they get only `--remote_default_exec_properties`.
To keep the `exec_properties` of your own execution platform, select a Linux x86-64 or aarch64 child of it with the musl and non-PIE constraints:

```starlark
# BUILD.bazel
platform(
    name = "rbe_bootstrap",
    parents = ["//:rbe"],
    constraint_values = [
        "@llvm//constraints/libc:musl",
        "@llvm//constraints/pie:off",
    ],
)
```

```console
# .bazelrc
common --@rules_mkosi//mkosi/toolchain:bootstrap_execution_platform=//:rbe_bootstrap
```

To select another bootstrap platform, give it the musl constraint, and `@llvm//constraints/pie:off` for executables without a dynamic section, which older `llvm` module versions otherwise link as static PIE; `parents = ["@rules_mkosi//mkosi/toolchain/bootstrap_cc:linux_x86_64_musl"]` inherits both:

```console
# .bazelrc
common --@rules_mkosi//mkosi/toolchain:bootstrap_platform=//platforms:my_static_platform
```

Naming the `@llvm//constraints/...` labels in your own platforms, as in the remote-execution example, requires your own `bazel_dep(name = "llvm", version = "0.8.27")` or newer, since a module can only use the repositories of its direct dependencies; inheriting them through `parents` does not.
The flags affect only the bootstrap executables.
For a bootstrap platform without the musl constraint, the first registered C/C++ toolchain that matches it builds the executables and must link them statically.
[`e2e/module_resolution/consumer_isolation`](e2e/module_resolution/consumer_isolation), with a first-priority glibc toolchain of another compiler and its own musl bootstrap platform, [`e2e/module_resolution/rules_cc_first`](e2e/module_resolution/rules_cc_first), with rules_cc's host toolchain ahead of rules_mkosi's registrations, and [`e2e/module_resolution/llvm_consumer`](e2e/module_resolution/llvm_consumer), which pins the `llvm` module and registers its toolchains for its own glibc targets, are working examples.
[`e2e/module_resolution`](e2e/module_resolution/README.md) describes what each module-resolution fixture checks.

## Further reading

- [Release example](e2e/smoke/example/README.md)
- [A/B updates and two-stage releases](docs/sysupdate-ab.md)
- [Secure Boot and offline signing](docs/secure-boot.md)
- [Installation media](docs/installation-media.md) and [testing an installation by hand](docs/manual-install-test.md)
- [Behavior catalog](docs/behavior-matrix.md)
- [Physical hardware qualification](docs/hardware-qualification.md)
- [Design records](docs/design/README.md)
- [Contributing](CONTRIBUTING.md) and [end-to-end tests](e2e/README.md)

## License

Apache-2.0.
mkosi, downloaded as a toolchain, is LGPL-2.1-or-later.
