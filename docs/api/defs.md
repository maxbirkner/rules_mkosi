<!-- Generated with Stardoc: http://skydoc.bazel.build -->

Public API for rules_mkosi.

<a id="debian_snapshot"></a>

## debian_snapshot

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "debian_snapshot")

debian_snapshot(<a href="#debian_snapshot-name">name</a>, <a href="#debian_snapshot-architecture">architecture</a>, <a href="#debian_snapshot-codename">codename</a>, <a href="#debian_snapshot-component_package_records">component_package_records</a>, <a href="#debian_snapshot-component_packages">component_packages</a>,
                <a href="#debian_snapshot-distribution">distribution</a>, <a href="#debian_snapshot-format_version">format_version</a>, <a href="#debian_snapshot-inrelease">inrelease</a>, <a href="#debian_snapshot-lock_sha256">lock_sha256</a>, <a href="#debian_snapshot-metadata_digests">metadata_digests</a>, <a href="#debian_snapshot-package_files">package_files</a>,
                <a href="#debian_snapshot-package_names">package_names</a>, <a href="#debian_snapshot-package_records">package_records</a>, <a href="#debian_snapshot-packages_all_path">packages_all_path</a>, <a href="#debian_snapshot-packages_all_xz">packages_all_xz</a>, <a href="#debian_snapshot-packages_path">packages_path</a>,
                <a href="#debian_snapshot-packages_xz">packages_xz</a>, <a href="#debian_snapshot-release">release</a>, <a href="#debian_snapshot-release_gpg">release_gpg</a>, <a href="#debian_snapshot-release_metadata">release_metadata</a>, <a href="#debian_snapshot-snapshot">snapshot</a>, <a href="#debian_snapshot-snapshot_url">snapshot_url</a>)
</pre>

Materializes an authenticated local APT repository from a pinned Debian snapshot.

Declare it through the debian_tools.snapshot module extension, which generates these attributes from a lock.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="debian_snapshot-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="debian_snapshot-architecture"></a>architecture |  Debian package architecture of the lock, `amd64` or `arm64`.   | String | optional |  `"amd64"`  |
| <a id="debian_snapshot-codename"></a>codename |  Debian codename, such as `trixie`.   | String | optional |  `"trixie"`  |
| <a id="debian_snapshot-component_package_records"></a>component_package_records |  component\|architecture\|path\|sha256 records for component_packages.   | List of strings | optional |  `[]`  |
| <a id="debian_snapshot-component_packages"></a>component_packages |  Packages.xz indexes of components other than main, aligned with component_package_records.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |
| <a id="debian_snapshot-distribution"></a>distribution |  mkosi distribution name, `debian`.   | String | optional |  `"debian"`  |
| <a id="debian_snapshot-format_version"></a>format_version |  Repository layout contract version.   | String | optional |  `"debian-snapshot-v1"`  |
| <a id="debian_snapshot-inrelease"></a>inrelease |  Signed InRelease metadata.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="debian_snapshot-lock_sha256"></a>lock_sha256 |  SHA-256 of the lock that pins the repository and packages.   | String | required |  |
| <a id="debian_snapshot-metadata_digests"></a>metadata_digests |  SHA-256 of inrelease, release, release_gpg, packages_xz and packages_all_xz, keyed by those names.   | <a href="https://bazel.build/rules/lib/core/dict">Dictionary: String -> String</a> | required |  |
| <a id="debian_snapshot-package_files"></a>package_files |  Locked .deb files.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | required |  |
| <a id="debian_snapshot-package_names"></a>package_names |  Repository-local names of package_files, in order.   | List of strings | required |  |
| <a id="debian_snapshot-package_records"></a>package_records |  name\|version\|architecture\|filename\|size\|sha256\|local name records of the locked packages.   | List of strings | required |  |
| <a id="debian_snapshot-packages_all_path"></a>packages_all_path |  Repository path of packages_all_xz.   | String | optional |  `"dists/trixie/main/binary-all/Packages.xz"`  |
| <a id="debian_snapshot-packages_all_xz"></a>packages_all_xz |  main binary-all Packages.xz.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="debian_snapshot-packages_path"></a>packages_path |  Repository path of packages_xz.   | String | optional |  `"dists/trixie/main/binary-amd64/Packages.xz"`  |
| <a id="debian_snapshot-packages_xz"></a>packages_xz |  main Packages.xz of `architecture`.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="debian_snapshot-release"></a>release |  Numeric Debian release, such as `13`.   | String | optional |  `"13"`  |
| <a id="debian_snapshot-release_gpg"></a>release_gpg |  Detached Release.gpg signature.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="debian_snapshot-release_metadata"></a>release_metadata |  Release file of the snapshot, verified against inrelease.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="debian_snapshot-snapshot"></a>snapshot |  Immutable snapshot identifier, such as 20250814T000000Z.   | String | required |  |
| <a id="debian_snapshot-snapshot_url"></a>snapshot_url |  Immutable snapshot URL.   | String | required |  |


<a id="devicetree"></a>

## devicetree

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "devicetree")

devicetree(<a href="#devicetree-name">name</a>, <a href="#devicetree-src">src</a>, <a href="#devicetree-hdrs">hdrs</a>, <a href="#devicetree-defines">defines</a>, <a href="#devicetree-includes">includes</a>, <a href="#devicetree-overlays">overlays</a>)
</pre>

Builds a device tree blob, `<name>.dtb`, for `mkosi_image(devicetrees = ...)`.

It compiles `src` like the Linux kernel's build: `cpp -nostdinc -undef -x assembler-with-cpp -D__DTS__` with
`includes` and `defines`, so that sources can `#include` headers such as `<dt-bindings/gpio/gpio.h>` and use macros,
then `dtc`. `cpp`, `dtc` and `fdtoverlay` come from the pinned Debian tools and run without network; the output does
not depend on the build time, because `SOURCE_DATE_EPOCH` is 0 for `__DATE__` and `__TIME__`. With `overlays`, the base
is compiled with symbols (`dtc -@`) and `fdtoverlay` applies the overlays in order, failing if one does not apply.
The result must be a flattened device tree whose root node has a compatible string.

```starlark
devicetree(
    name = "board",
    src = "board.dts",
    hdrs = glob(["*.dtsi", "include/dt-bindings/**/*.h"]),
    includes = ["include"],
    overlays = ["display.dtso"],
    defines = ["BOARD_REVISION=2"],
)
```

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="devicetree-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="devicetree-src"></a>src |  The device tree source to compile, or a compiled `.dtb` to apply `overlays` to.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="devicetree-hdrs"></a>hdrs |  Files that `src` and the overlay sources include, with `#include` or dtc's `/include/`.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |
| <a id="devicetree-defines"></a>defines |  Preprocessor definitions, `NAME` or `NAME=VALUE`, for `src` and the overlay sources.   | List of strings | optional |  `[]`  |
| <a id="devicetree-includes"></a>includes |  Include directories, relative to this package, searched for `#include <...>` and `/include/`.<br><br>Each applies to the source and the generated files of the package. Quoted includes also search the including file's directory.   | List of strings | optional |  `[]`  |
| <a id="devicetree-overlays"></a>overlays |  Overlays to apply in order: sources with `/plugin/;`, compiled like `src`, or compiled `.dtbo` files. Overlays can refer to the base's labels, such as `&uart0`, and to paths, such as `&{/soc}`.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |


<a id="installer_addon"></a>

## installer_addon

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "installer_addon")

installer_addon(<a href="#installer_addon-name">name</a>, <a href="#installer_addon-erase_target">erase_target</a>)
</pre>

Builds a systemd-stub command-line addon that boots a release in install mode.

The addon is a PE/COFF binary with a `.cmdline` section and no kernel, built with ukify and the x86-64 addon stub of
the pinned Debian tools. installer_medium places it at `loader/addons/rules-mkosi-install.addon.efi` on the medium's ESP,
where systemd-stub loads it for every UKI that it boots and appends its command line to the UKI's own; with Secure
Boot, systemd-stub loads only an addon that the firmware verifies. The release's own disk image and the medium's
pristine ESP have no addon, so the installed release boots unchanged.

The command line is `rules_mkosi.install=require`, or `rules_mkosi.install=force` with erase_target, followed by
`systemd.volatile=overlay rd.systemd.mask=systemd-repart.service systemd.mask=systemd-repart.service systemd.mask=systemd-bless-boot.service systemd.unit=rules-mkosi-install.target`, which keep the medium unchanged while the installer runs.

Returns InstallerAddonInfo and DefaultInfo with the unsigned addon. Sign it like a UKI with
`secure_boot_signing_request(image = <this target>)` and secure_boot_import_response.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="installer_addon-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="installer_addon-erase_target"></a>erase_target |  Let the installer erase a target disk that is not empty (`rules_mkosi.install=force`) instead of stopping before it writes to one (`rules_mkosi.install=require`, the default).<br><br>A medium carries one addon, so a medium that erases is a separate medium with its own addon.   | Boolean | optional |  `False`  |


<a id="installer_medium"></a>

## installer_medium

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "installer_medium")

installer_medium(<a href="#installer_medium-name">name</a>, <a href="#installer_medium-addon">addon</a>, <a href="#installer_medium-image">image</a>, <a href="#installer_medium-target_devpaths">target_devpaths</a>)
</pre>

Writes an installation medium for a USB drive from a UEFI release disk image.

The medium is a copy of the image with three changes:

- A partition labelled `rules-mkosi-pristine-esp`, appended after the last partition, holds a block copy of the ESP as
  built, which the installer copies to the target. The target therefore gets no addon, counts its boot tries from the
  start, and gets no random seed that booting the medium wrote to the medium's own ESP. The partition has
  rules_mkosi's own type `d71184bb-51e4-4ece-9f9e-1eb46f515241` and GPT attribute bit 1, so firmware does not mount or
  boot it, and neither systemd-gpt-auto-generator nor systemd-repart acts on it.
- The ESP gets `rules-mkosi/installer.conf` with target_devpaths.
- The ESP gets the addon at `loader/addons/rules-mkosi-install.addon.efi`, so systemd-stub boots every UKI of the medium
  in install mode; the build fails with INSTALLER_MEDIUM_INVALID unless it is an addon whose command line sets
  `rules_mkosi.install=`.

The medium does not change the bytes that reach the target, so it does not change the release's version.

Returns InstallerMediumInfo, DefaultInfo with the disk image, its partition metadata and the selector file, and the
output group raw_image with only the disk image, but no MkosiImageInfo. qemu_ovmf_boot_test boots a medium like an
image.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="installer_medium-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="installer_medium-addon"></a>addon |  The install-mode addon that the medium boots the release with: an installer_addon for an unsigned image, or, for a secure_boot_signed_image, the secure_boot_import_response that signed the installer_addon with the certificate that signed the image's UKI.<br><br>An installer_addon with erase_target makes a medium that may erase the target disk.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="installer_medium-image"></a>image |  The release to install: an amd64 UEFI release mkosi_image with unified_kernel_image = "unsigned", verity = "hash" and self_installing = True, or a secure_boot_signed_image of one.<br><br>An image that derives its version with image_version_from_inputs and declares signing material must be passed as the secure_boot_signed_image that signs it as declared, and an unsigned image must not declare any, as for sysupdate_payload; see docs/sysupdate-ab.md#versions-derived-from-the-inputs.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="installer_medium-target_devpaths"></a>target_devpaths |  Glob patterns over udev's DEVPATH of the disk to install onto, such as `/devices/pci0000:00/0000:00:06.0/*` for the disk behind one PCI root port.<br><br>Each pattern starts with `/devices/` followed by a bus without wildcards, such as `pci0000:00`, and contains only letters, digits and the characters `/:._-+!,@~=*?[]^`, so that no pattern matches every disk. The medium's ESP holds them in `rules-mkosi/installer.conf`, one `TargetDevpath=` line each, so one release serves hardware with different disk layouts without a rebuild; the installer stops with INSTALLER_CONFIG_INVALID before it selects a disk if a line there, edited by hand, breaks these rules. Empty, the default, selects the only empty disk.   | List of strings | optional |  `[]`  |


<a id="mkosi_base"></a>

## mkosi_base

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "mkosi_base")

mkosi_base(<a href="#mkosi_base-name">name</a>, <a href="#mkosi_base-config_tree">config_tree</a>, <a href="#mkosi_base-debian_snapshot">debian_snapshot</a>, <a href="#mkosi_base-extra_packages">extra_packages</a>, <a href="#mkosi_base-release_seed">release_seed</a>,
           <a href="#mkosi_base-release_source_date_epoch">release_source_date_epoch</a>, <a href="#mkosi_base-rootfs_payloads">rootfs_payloads</a>)
</pre>

Builds the version-independent root and default initrd of a release image.

Packages are installed from the authenticated debian_snapshot and from extra_packages with the network blocked. The
base has no partitions, boot loader or UKI, so it does not depend on an image version: mkosi_image(base = ...)
finalizes it for one version, and a new version reuses the cached base.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="mkosi_base-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="mkosi_base-config_tree"></a>config_tree |  Configuration of the version-independent part of a release, such as Packages=, RemoveFiles= and mkosi.extra content. It is built with Format=tar and Bootable=no and must not set ImageVersion=.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="mkosi_base-debian_snapshot"></a>debian_snapshot |  Authenticated Debian snapshot; the package source of the network-blocked build, with extra_packages.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="mkosi_base-extra_packages"></a>extra_packages |  Debian binary packages (.deb files) to install in addition to the packages of the Debian snapshot, such as a patched kernel or a vendor's firmware.<br><br>The build serves them to APT as a local repository next to the snapshot mirror, so the configuration selects them with Packages= like snapshot packages, and dpkg installs them with their maintainer scripts. An extra package takes precedence over a snapshot package of the same name whatever their versions, so it can replace one, such as linux-image-amd64. Their dependencies must be in the snapshot or in extra_packages; APT resolves them offline and fails with PACKAGE_RESOLUTION_FAILURE otherwise. mkosi's default initrd is built from the same repositories.<br><br>Each file must be a Debian binary package for the snapshot's architecture or for all, and no two may have the same package name; the file name does not matter, so http_file's default `downloaded` works. The files are build inputs, so they are part of the cache key and of a version derived with image_version_from_inputs; pin downloaded files by hash, for example with http_file(sha256 = ...). The provider's extra_packages_metadata lists them.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |
| <a id="mkosi_base-release_seed"></a>release_seed |  Required fixed UUID matching the configuration's resolved Seed=.   | String | optional |  `""`  |
| <a id="mkosi_base-release_source_date_epoch"></a>release_source_date_epoch |  Required non-negative timestamp matching the configuration's resolved SourceDateEpoch=.   | Integer | optional |  `-1`  |
| <a id="mkosi_base-rootfs_payloads"></a>rootfs_payloads |  Version-independent mkosi_rootfs_payload targets installed into the image root.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |


<a id="mkosi_config_tree"></a>

## mkosi_config_tree

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "mkosi_config_tree")

mkosi_config_tree(<a href="#mkosi_config_tree-name">name</a>, <a href="#mkosi_config_tree-src">src</a>, <a href="#mkosi_config_tree-srcs">srcs</a>, <a href="#mkosi_config_tree-executable_paths">executable_paths</a>, <a href="#mkosi_config_tree-strip_prefix">strip_prefix</a>, <a href="#mkosi_config_tree-trees">trees</a>)
</pre>

Declares an mkosi configuration tree, or assembles one from src, srcs, and trees.

With only src, the directory is used as is. Otherwise one action copies every input into a new directory with
deterministic modes and timestamps: directories merge, while traversal, absolute paths, duplicate files, and files
that collide with directories fail, at analysis time where the paths are known.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="mkosi_config_tree-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="mkosi_config_tree-src"></a>src |  A configuration directory whose contents form the root of the tree.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |
| <a id="mkosi_config_tree-srcs"></a>srcs |  Files placed at their path relative to the package of the listed target, without strip_prefix, such as glob(["mkosi/**"]).<br><br>Bazel copies what a symlink points to, so the action rejects source files that are, or lie below, a symlink inside their package, such as a link that systemctl enable creates. Map such trees through trees with an mkosi_config_tree whose src keeps relative links and rejects absolute ones. The check only sees symlinks in local or sandboxed execution; remote execution, or a remote-cache hit for an action that ran remotely, may deliver a symlinked source as the content that it points to. Inside a fetched archive repository, a committed link that mimics Bazel's own layout may still be followed, as the archive can ship arbitrary content anyway.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |
| <a id="mkosi_config_tree-executable_paths"></a>executable_paths |  Relative configuration-tree paths that must be executable.   | List of strings | optional |  `[]`  |
| <a id="mkosi_config_tree-strip_prefix"></a>strip_prefix |  Normalized package-relative directory removed from every srcs path; srcs must all be below it.   | String | optional |  `""`  |
| <a id="mkosi_config_tree-trees"></a>trees |  Targets keyed by the normalized relative directory below which they are placed, such as "mkosi.extra" or "mkosi.initrd.conf/mkosi.extra"; a target may appear under several keys.<br><br>An mkosi_config_tree contributes its contents and executable_paths, and a single generated directory its contents. Any other target contributes its files at their path relative to its package. To place the contents of a source directory, wrap it in an mkosi_config_tree with src.   | Dictionary: String -> Label | optional |  `{}`  |


<a id="mkosi_image"></a>

## mkosi_image

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "mkosi_image")

mkosi_image(<a href="#mkosi_image-name">name</a>, <a href="#mkosi_image-base">base</a>, <a href="#mkosi_image-config">config</a>, <a href="#mkosi_image-config_tree">config_tree</a>, <a href="#mkosi_image-debian_snapshot">debian_snapshot</a>, <a href="#mkosi_image-devicetrees">devicetrees</a>, <a href="#mkosi_image-extra_packages">extra_packages</a>, <a href="#mkosi_image-firmware">firmware</a>,
            <a href="#mkosi_image-image_id">image_id</a>, <a href="#mkosi_image-image_version">image_version</a>, <a href="#mkosi_image-image_version_file">image_version_file</a>, <a href="#mkosi_image-image_version_from_inputs">image_version_from_inputs</a>, <a href="#mkosi_image-manifest">manifest</a>, <a href="#mkosi_image-mode">mode</a>,
            <a href="#mkosi_image-release_seed">release_seed</a>, <a href="#mkosi_image-release_source_date_epoch">release_source_date_epoch</a>, <a href="#mkosi_image-rootfs_payloads">rootfs_payloads</a>, <a href="#mkosi_image-self_installing">self_installing</a>, <a href="#mkosi_image-source_trees">source_trees</a>,
            <a href="#mkosi_image-unified_kernel_image">unified_kernel_image</a>, <a href="#mkosi_image-verity">verity</a>, <a href="#mkosi_image-version_auto_enroll_keys">version_auto_enroll_keys</a>, <a href="#mkosi_image-version_inputs">version_inputs</a>,
            <a href="#mkosi_image-version_signing_certificates">version_signing_certificates</a>)
</pre>

Builds a raw disk image with the pinned mkosi and Debian toolchains.

Tracer mode is never cached and installs packages from the network, or from debian_snapshot with the network
blocked. Release mode installs packages only from an authenticated debian_snapshot with the network blocked, so its
outputs may be cached; with base, it finalizes a cached mkosi_base for one version instead. Builds run locally and
need the Linux namespace and mount capabilities of the host-kernel contract.

Select outputs through MkosiImageInfo; DefaultInfo contains every produced artifact. The raw_image output group
contains only the raw disk image, for `bazel build --output_groups=raw_image` or `filegroup(output_group = "raw_image")`.
The image_version output group contains the image_version_file and input_digest of MkosiImageInfo that are set.
With image_version_from_inputs, the image_version_inputs output group contains a JSON manifest that lists every input
that the version covers with its SHA-256, next to the version and the full digest; compare the manifests of two builds
to find the inputs that changed the version.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="mkosi_image-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="mkosi_image-base"></a>base |  mkosi_base to finalize for this image version instead of installing packages.<br><br>Requires release mode and uefi firmware. The base provides the Debian snapshot, Seed= and SourceDateEpoch=, so debian_snapshot, release_seed and release_source_date_epoch must be unset. The configuration must not install or remove packages and holds only version-dependent settings, such as mkosi.repart/, the boot loader, the UKI and the kernel command line.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |
| <a id="mkosi_image-config"></a>config |  A single mkosi configuration file. Set exactly one of config and config_tree; release mode requires config_tree.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |
| <a id="mkosi_image-config_tree"></a>config_tree |  A complete mkosi configuration tree from mkosi_config_tree.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |
| <a id="mkosi_image-debian_snapshot"></a>debian_snapshot |  Authenticated Debian snapshot to install packages from with the network blocked. Required in release mode unless base is set; optional in tracer mode.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |
| <a id="mkosi_image-devicetrees"></a>devicetrees |  Compiled device tree blobs (.dtb files) to embed in the image's UKI, for example from a board vendor or another Bazel rule.<br><br>Requires release mode and unified_kernel_image. The build checks that each file is a flattened device tree with a root compatible string, and hands it to ukify together with, and ahead of, the device trees that the configuration's Devicetrees= selects from packages. One device tree in total becomes the UKI's .dtb section, which systemd-stub always installs; several become .dtbauto sections, of which systemd-stub installs the one whose first compatible string matches the hardware. The files are never copied into the image tree, so they are only in the UKI, not in any partition or other output. File names must be unique and consist of letters, digits, and `.`, `_`, `+` and `-`. The files are build inputs, so a changed device tree changes the cache key and a version derived with image_version_from_inputs; the UKI metadata records their compatible strings and digests.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |
| <a id="mkosi_image-extra_packages"></a>extra_packages |  Debian binary packages (.deb files) to install in addition to the packages of the Debian snapshot, such as a patched kernel or a vendor's firmware.<br><br>The build serves them to APT as a local repository next to the snapshot mirror, so the configuration selects them with Packages= like snapshot packages, and dpkg installs them with their maintainer scripts. An extra package takes precedence over a snapshot package of the same name whatever their versions, so it can replace one, such as linux-image-amd64. Their dependencies must be in the snapshot or in extra_packages; APT resolves them offline and fails with PACKAGE_RESOLUTION_FAILURE otherwise. mkosi's default initrd is built from the same repositories.<br><br>Each file must be a Debian binary package for the snapshot's architecture or for all, and no two may have the same package name; the file name does not matter, so http_file's default `downloaded` works. The files are build inputs, so they are part of the cache key and of a version derived with image_version_from_inputs; pin downloaded files by hash, for example with http_file(sha256 = ...). The provider's extra_packages_metadata lists them.<br><br>Requires debian_snapshot and excludes base: set the extra packages of a two-stage release on its mkosi_base.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |
| <a id="mkosi_image-firmware"></a>firmware |  "uefi" (default) or "bios", a release-only x86-64 tier that boots with GRUB i386-pc from a GPT BIOS boot partition.   | String | optional |  `"uefi"`  |
| <a id="mkosi_image-image_id"></a>image_id |  os-release IMAGE_ID passed to mkosi as ImageId=, overriding the configuration.<br><br>Lowercase letters, digits, '.', '-' and '_' only. Make variables are expanded.   | String | optional |  `""`  |
| <a id="mkosi_image-image_version"></a>image_version |  os-release IMAGE_VERSION passed to mkosi as ImageVersion=, overriding the configuration.<br><br>Requires image_id and excludes image_version_file. Letters, digits and '.' only, so that systemd-sysupdate can split '<image_id>_<image_version>' and '+'/'-' stay free for systemd-boot boot counting. Make variables are expanded, e.g. image_version = "$(OS_VERSION)" with a TemplateVariableInfo target in `toolchains`.<br><br>With verity = "hash", the populated root and verity partitions must be labelled '<image_id>_<image_version>' and '<image_id>_<image_version>_verity' (repart Label=%M_%A and Label=%M_%A_verity), and inactive A/B slots '_empty', as sysupdate_transfers and sysupdate_payload expect. The verity label must fit the 36-character GPT partition name limit.   | String | optional |  `""`  |
| <a id="mkosi_image-image_version_file"></a>image_version_file |  File containing the os-release IMAGE_VERSION, for versions known only at execution time.<br><br>Use it for build-derived versions, such as a stamped genrule. Requires image_id and excludes image_version. The content must satisfy the image_version constraints, optionally followed by one newline; the actions that read the file enforce them. MkosiImageInfo then sets image_version_file instead of image_version.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |
| <a id="mkosi_image-image_version_from_inputs"></a>image_version_from_inputs |  Derive the os-release IMAGE_VERSION from everything that the image build action reads.<br><br>A preceding action hashes the inputs of the action that builds the image: the configuration, rootfs payloads, base or Debian snapshot, and the files of the mkosi and Debian tools toolchains, together with its command line, environment and execution requirements. It also hashes version_inputs and the ruleset scripts of sysupdate_payload and secure_boot_signed_image. The version is the first 16 lowercase hex characters of that SHA-256, so an unchanged image keeps its version and any change to the build gets a new one. Input paths are part of the hash, so renaming or moving the target also changes the version.<br><br>The version identifies the unsigned build and the declared signing material: signing happens after the version is fixed, so declare the signing certificates in version_signing_certificates and the Secure Boot keys in version_auto_enroll_keys. One version cannot tell differently signed artifacts of the same image apart, so build a separate mkosi_image for each variant that is signed with other certificates or keys, or not signed at all. The image's own raw_image and unsigned UKI cannot be checked; do not ship them from an image that declares signing material.<br><br>Requires image_id and release mode and excludes image_version and image_version_file. With verity = "hash", image_id may have at most 12 characters so that '<image_id>_<version>_verity' fits a GPT partition name. MkosiImageInfo sets image_version_file to the version and input_digest to the full digest.<br><br>Such versions do not sort by build order: install releases by explicit version and manage the default boot entry, as docs/sysupdate-ab.md describes.   | Boolean | optional |  `False`  |
| <a id="mkosi_image-manifest"></a>manifest |  Also output mkosi's JSON manifest of the installed packages as MkosiImageInfo.manifest.   | Boolean | optional |  `False`  |
| <a id="mkosi_image-mode"></a>mode |  "tracer" (default) is never cached and installs packages from the network, or from debian_snapshot with the network blocked; "release" installs packages only from debian_snapshot or base with the network blocked and may be cached. Both run locally only.   | String | optional |  `"tracer"`  |
| <a id="mkosi_image-release_seed"></a>release_seed |  Fixed UUID matching the configuration's resolved Seed=; required in release mode unless base is set.   | String | optional |  `""`  |
| <a id="mkosi_image-release_source_date_epoch"></a>release_source_date_epoch |  Non-negative timestamp matching the configuration's resolved SourceDateEpoch=; required in release mode unless base is set.   | Integer | optional |  `-1`  |
| <a id="mkosi_image-rootfs_payloads"></a>rootfs_payloads |  mkosi_rootfs_payload targets installed into the image root through mkosi.extra.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |
| <a id="mkosi_image-self_installing"></a>self_installing |  Add the installer that an installer_medium of this image starts to the image root, as rootfs payloads: `/usr/libexec/rules-mkosi-install`, `rules-mkosi-install.service`, `rules-mkosi-install.target` and a drop-in that skips systemd-firstboot.service in install mode, all below `/usr`.<br><br>Requires verity = "hash". The service runs only when the kernel command line has `rules_mkosi.install=`, which the medium's installer_addon adds, so the installed release never runs it. The installer copies the release from the medium onto the target disk that the medium selects with systemd-repart and powers off; see docs/design/0006-self-installing-images.md. It needs `systemd-repart`, `udev`, util-linux and the essential packages in the image and fails with INSTALLER_TOOL_MISSING before it writes to a disk if a tool is missing. A rootfs payload at one of its paths, or at a directory that contains one, fails the build.   | Boolean | optional |  `False`  |
| <a id="mkosi_image-source_trees"></a>source_trees |  mkosi_source_tree targets keyed by the normalized relative BuildSources= path, such as "src", at which their contents are staged.   | Dictionary: String -> Label | optional |  `{}`  |
| <a id="mkosi_image-unified_kernel_image"></a>unified_kernel_image |  "none" (default) or "unsigned" to build an unsigned UKI. Requires release mode and uefi firmware; sign it with secure_boot_signing_request.   | String | optional |  `"none"`  |
| <a id="mkosi_image-verity"></a>verity |  "none" (default) or "hash" to split the root into dm-verity data and hash partitions. Requires unified_kernel_image = "unsigned".   | String | optional |  `"none"`  |
| <a id="mkosi_image-version_auto_enroll_keys"></a>version_auto_enroll_keys |  The auto_enroll_keys of every secure_boot_signed_image of this image, which a version derived with image_version_from_inputs covers; requires image_version_from_inputs.<br><br>secure_boot_signed_image fails unless its auto_enroll_keys are exactly these files. The PK.auth, KEK.auth and db.auth of a secure_boot_ephemeral_test_fixture, whose throwaway keys change with every build, stand in for the files of those names, so the other auto_enroll_keys, such as a dbx.auth, must be exactly the remaining files. Rotating a key then gives a new version.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |
| <a id="mkosi_image-version_inputs"></a>version_inputs |  Other files that a version derived with image_version_from_inputs covers although the build does not read them; requires image_version_from_inputs.<br><br>Declare signing material in version_signing_certificates and version_auto_enroll_keys instead, which the consuming rules check. A sysupdate signing key needs no entry: the SHA256SUMS signature is not installed, and a public keyring that the image ships through rootfs_payloads is already a build input.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |
| <a id="mkosi_image-version_signing_certificates"></a>version_signing_certificates |  Certificate given to secure_boot_signing_request for each binary of this image that is signed, keyed by the request's esp_path: the empty string for the UKI, or an ESP path such as EFI/systemd/systemd-bootx64.efi. A version derived with image_version_from_inputs covers the certificates and their keys; requires image_version_from_inputs.<br><br>The version cannot distinguish consumers of one image, so the consumers must agree with this declaration exactly: sysupdate_payload fails unless it signs the UKI with the certificate declared for "", or is unsigned when none is declared, and secure_boot_signed_image fails unless its signed binaries use exactly the declared certificates. Binaries signed by a secure_boot_ephemeral_test_fixture are exempt, because its throwaway keys change with every build. Build a separate mkosi_image for each differently signed or unsigned variant.<br><br>The image's own raw_image and unsigned UKI cannot be checked; do not ship them from an image that declares signing material.   | Dictionary: String -> Label | optional |  `{}`  |


<a id="mkosi_reproducibility_manifest"></a>

## mkosi_reproducibility_manifest

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "mkosi_reproducibility_manifest")

mkosi_reproducibility_manifest(<a href="#mkosi_reproducibility_manifest-name">name</a>, <a href="#mkosi_reproducibility_manifest-image">image</a>)
</pre>

Writes a normalized JSON manifest of the content hashes of a release image's immutable outputs.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="mkosi_reproducibility_manifest-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="mkosi_reproducibility_manifest-image"></a>image |  Release image whose immutable outputs are hashed. The normalized manifests include the metadata of its extra_packages as extra_packages_metadata.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |


<a id="mkosi_rootfs_payload"></a>

## mkosi_rootfs_payload

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "mkosi_rootfs_payload")

mkosi_rootfs_payload(<a href="#mkosi_rootfs_payload-name">name</a>, <a href="#mkosi_rootfs_payload-src">src</a>, <a href="#mkosi_rootfs_payload-destination">destination</a>, <a href="#mkosi_rootfs_payload-executable_paths">executable_paths</a>)
</pre>

Declares a root-owned file or directory to install into an image.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="mkosi_rootfs_payload-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="mkosi_rootfs_payload-src"></a>src |  A single source or generated file or directory.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="mkosi_rootfs_payload-destination"></a>destination |  Normalized absolute path at which to install the file or the directory contents.   | String | required |  |
| <a id="mkosi_rootfs_payload-executable_paths"></a>executable_paths |  Relative paths in a directory to make executable; use [''] for an executable file.   | List of strings | optional |  `[]`  |


<a id="mkosi_source_tree"></a>

## mkosi_source_tree

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "mkosi_source_tree")

mkosi_source_tree(<a href="#mkosi_source_tree-name">name</a>, <a href="#mkosi_source_tree-src">src</a>, <a href="#mkosi_source_tree-executable_paths">executable_paths</a>)
</pre>

Marks a directory as an mkosi BuildSources= tree.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="mkosi_source_tree-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="mkosi_source_tree-src"></a>src |  A directory mounted for mkosi BuildSources=.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="mkosi_source_tree-executable_paths"></a>executable_paths |  Relative source-tree paths that must be executable.   | List of strings | optional |  `[]`  |


<a id="qemu_executable"></a>

## qemu_executable

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "qemu_executable")

qemu_executable(<a href="#qemu_executable-name">name</a>, <a href="#qemu_executable-qemu">qemu</a>, <a href="#qemu_executable-system_data">system_data</a>)
</pre>

Wraps a QEMU system emulator binary and its runtime data as an executable target.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="qemu_executable-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="qemu_executable-qemu"></a>qemu |  The QEMU system emulator binary.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_executable-system_data"></a>system_data |  QEMU runtime data files.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |


<a id="qemu_ovmf_boot_config"></a>

## qemu_ovmf_boot_config

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "qemu_ovmf_boot_config")

qemu_ovmf_boot_config(<a href="#qemu_ovmf_boot_config-name">name</a>, <a href="#qemu_ovmf_boot_config-accelerator">accelerator</a>, <a href="#qemu_ovmf_boot_config-allow_reboot">allow_reboot</a>, <a href="#qemu_ovmf_boot_config-boot_timeout_seconds">boot_timeout_seconds</a>, <a href="#qemu_ovmf_boot_config-credentials">credentials</a>,
                      <a href="#qemu_ovmf_boot_config-diagnostic_bytes">diagnostic_bytes</a>, <a href="#qemu_ovmf_boot_config-expected_failure_marker">expected_failure_marker</a>, <a href="#qemu_ovmf_boot_config-http_shares">http_shares</a>, <a href="#qemu_ovmf_boot_config-image">image</a>, <a href="#qemu_ovmf_boot_config-machine_args">machine_args</a>,
                      <a href="#qemu_ovmf_boot_config-progress_markers">progress_markers</a>, <a href="#qemu_ovmf_boot_config-qmp_initialization_timeout_seconds">qmp_initialization_timeout_seconds</a>, <a href="#qemu_ovmf_boot_config-read_only_shares">read_only_shares</a>,
                      <a href="#qemu_ovmf_boot_config-readiness_marker">readiness_marker</a>, <a href="#qemu_ovmf_boot_config-secure_boot_code">secure_boot_code</a>, <a href="#qemu_ovmf_boot_config-secure_boot_vars">secure_boot_vars</a>, <a href="#qemu_ovmf_boot_config-shutdown_markers">shutdown_markers</a>,
                      <a href="#qemu_ovmf_boot_config-shutdown_timeout_seconds">shutdown_timeout_seconds</a>, <a href="#qemu_ovmf_boot_config-stop_after_readiness">stop_after_readiness</a>, <a href="#qemu_ovmf_boot_config-test_timeout">test_timeout</a>)
</pre>

Writes the configuration of a qemu_ovmf_boot_test, which declares it as `<name>_config`.

Use it directly only to inspect the validated deadlines through QemuBootConfigInfo.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="qemu_ovmf_boot_config-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="qemu_ovmf_boot_config-accelerator"></a>accelerator |  QEMU accelerator: `auto` (default) or `tcg`.<br><br>`auto` uses KVM when the test can open `/dev/kvm` for reading and writing, and TCG software emulation otherwise; for a guest of another architecture than the execution platform, such as an arm64 image on Linux x86-64, it uses TCG. `tcg` always uses TCG. Both use the same guest CPU model. The test log records the accelerator QEMU used.   | String | optional |  `"auto"`  |
| <a id="qemu_ovmf_boot_config-allow_reboot"></a>allow_reboot |  Keep QEMU running across guest reboots instead of treating a reboot as an exit.<br><br>The image snapshot and the copied OVMF variables persist across reboots for the lifetime of the test.   | Boolean | optional |  `False`  |
| <a id="qemu_ovmf_boot_config-boot_timeout_seconds"></a>boot_timeout_seconds |  Seconds that QEMU may take after QMP is ready until readiness_marker appears on the serial console.   | Integer | optional |  `180`  |
| <a id="qemu_ovmf_boot_config-credentials"></a>credentials |  systemd system credentials for the guest, keyed by credential name.<br><br>Each becomes the SMBIOS Type 11 string `io.systemd.credential:<name>=<value>`, which systemd imports at boot, also with Secure Boot enabled. Do not escape commas or line breaks in values: each comma is doubled, which QEMU reads as one literal comma, and line breaks reach the guest, so a value can hold a unit drop-in. For example, `{"systemd.unit-dropin.multi-user.target": "[Unit]\nWants=ready.service\n"}` starts a readiness unit that the image does not enable; see docs/secure-boot.md. Names are letters, digits, and `._-@~+\`.   | <a href="https://bazel.build/rules/lib/core/dict">Dictionary: String -> String</a> | optional |  `{}`  |
| <a id="qemu_ovmf_boot_config-diagnostic_bytes"></a>diagnostic_bytes |  Bytes of the end of each log printed on failure; the retained test outputs are capped at 256 KiB.   | Integer | optional |  `65536`  |
| <a id="qemu_ovmf_boot_config-expected_failure_marker"></a>expected_failure_marker |  Exact serial marker that makes an intentionally failing boot pass before readiness.   | String | optional |  `""`  |
| <a id="qemu_ovmf_boot_config-http_shares"></a>http_shares |  Targets whose files the guest can download from http://10.0.2.100/<path>/, keyed to their path.<br><br>The files of a directory appear at the top of its path. The guest gets a virtio network interface on QEMU's user network, which reaches only this server; configure it with the static address 10.0.2.15/24 or DHCP.<br><br>Successful file responses carry `Content-Digest: sha-256=:<base64>:` (RFC 9530) with the SHA-256 of the whole file, also for a byte range. A single byte range of a GET or HEAD request gets 206 Partial Content, or 416 if it starts at or after the end of the file or is `bytes=-0`; several ranges get the whole file.   | <a href="https://bazel.build/rules/lib/core/dict">Dictionary: Label -> String</a> | optional |  `{}`  |
| <a id="qemu_ovmf_boot_config-image"></a>image |  mkosi_image or installer_medium whose raw_image is booted through a QEMU snapshot, leaving the image unchanged.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_boot_config-machine_args"></a>machine_args |  QEMU machine and memory arguments.<br><br>Empty, the default, selects the machine and memory of the image's architecture: `q35` with 512 MiB for amd64, `virt` with 1 GiB for arm64. The CPU model and the serial port of the architecture are added either way.   | List of strings | optional |  `[]`  |
| <a id="qemu_ovmf_boot_config-progress_markers"></a>progress_markers |  Exact serial markers that must appear in this order before readiness_marker.   | List of strings | optional |  `[]`  |
| <a id="qemu_ovmf_boot_config-qmp_initialization_timeout_seconds"></a>qmp_initialization_timeout_seconds |  Seconds that QEMU may take to accept QMP connections.   | Integer | optional |  `15`  |
| <a id="qemu_ovmf_boot_config-read_only_shares"></a>read_only_shares |  Directory targets exposed to the guest as read-only virtio-9p shares, keyed to their mount tags.   | <a href="https://bazel.build/rules/lib/core/dict">Dictionary: Label -> String</a> | optional |  `{}`  |
| <a id="qemu_ovmf_boot_config-readiness_marker"></a>readiness_marker |  Exact serial marker proving guest userspace readiness.<br><br>The default, `systemd[1]: initrd-switch-root.service: Deactivated successfully.`, is logged by the systemd of the root file system right after it took over from the systemd of the initrd, so it proves on every boot that the image switched to its root file system. It requires a systemd initrd, which mkosi builds by default. Lines such as `systemd[1]: Hostname set to <myhost>.` can also come from the initrd, so they do not prove a bootable root. The default is an info-level message on the console, so an image whose kernel command line lowers systemd's console log level, for example with `quiet` or `systemd.log_level=notice`, does not print it and must set its own marker.   | String | optional |  `"systemd[1]: initrd-switch-root.service: Deactivated successfully."`  |
| <a id="qemu_ovmf_boot_config-secure_boot_code"></a>secure_boot_code |  Secure Boot capable OVMF code that replaces the toolchain's OVMF; needs secure_boot_vars.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |
| <a id="qemu_ovmf_boot_config-secure_boot_vars"></a>secure_boot_vars |  Variable store template for secure_boot_code.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |
| <a id="qemu_ovmf_boot_config-shutdown_markers"></a>shutdown_markers |  Exact serial markers proving guest-initiated clean shutdown; one of them must appear.   | List of strings | optional |  `["systemd-shutdown[1]: Powering off.", "reboot: Power down"]`  |
| <a id="qemu_ovmf_boot_config-shutdown_timeout_seconds"></a>shutdown_timeout_seconds |  Seconds after readiness that the guest may take to power off by itself.   | Integer | optional |  `30`  |
| <a id="qemu_ovmf_boot_config-stop_after_readiness"></a>stop_after_readiness |  Terminate QEMU successfully as soon as readiness is observed.   | Boolean | optional |  `False`  |
| <a id="qemu_ovmf_boot_config-test_timeout"></a>test_timeout |  Bazel timeout category of the test: `short`, `moderate`, or `long`.<br><br>The QMP, boot and shutdown deadlines plus a 30 second cleanup margin must fit it (60, 300, or 900 seconds).   | String | optional |  `"moderate"`  |


<a id="qemu_ovmf_install_config"></a>

## qemu_ovmf_install_config

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "qemu_ovmf_install_config")

qemu_ovmf_install_config(<a href="#qemu_ovmf_install_config-name">name</a>, <a href="#qemu_ovmf_install_config-accelerator">accelerator</a>, <a href="#qemu_ovmf_install_config-allow_reboot">allow_reboot</a>, <a href="#qemu_ovmf_install_config-boot_timeout_seconds">boot_timeout_seconds</a>, <a href="#qemu_ovmf_install_config-credentials">credentials</a>,
                         <a href="#qemu_ovmf_install_config-diagnostic_bytes">diagnostic_bytes</a>, <a href="#qemu_ovmf_install_config-expect_prompt">expect_prompt</a>, <a href="#qemu_ovmf_install_config-expected_failure">expected_failure</a>, <a href="#qemu_ovmf_install_config-expected_target">expected_target</a>, <a href="#qemu_ovmf_install_config-image">image</a>,
                         <a href="#qemu_ovmf_install_config-install_timeout_seconds">install_timeout_seconds</a>, <a href="#qemu_ovmf_install_config-machine_args">machine_args</a>, <a href="#qemu_ovmf_install_config-qmp_initialization_timeout_seconds">qmp_initialization_timeout_seconds</a>,
                         <a href="#qemu_ovmf_install_config-readiness_marker">readiness_marker</a>, <a href="#qemu_ovmf_install_config-secure_boot_code">secure_boot_code</a>, <a href="#qemu_ovmf_install_config-secure_boot_vars">secure_boot_vars</a>, <a href="#qemu_ovmf_install_config-shutdown_markers">shutdown_markers</a>,
                         <a href="#qemu_ovmf_install_config-shutdown_timeout_seconds">shutdown_timeout_seconds</a>, <a href="#qemu_ovmf_install_config-target_disks">target_disks</a>, <a href="#qemu_ovmf_install_config-test_timeout">test_timeout</a>)
</pre>

Writes the configuration of a qemu_ovmf_install_test, which declares it as `<name>_config`.

The QMP and shutdown deadlines apply to both boots, install_timeout_seconds to the medium's and boot_timeout_seconds to
the installed disk's; together with the cleanup margin they must fit test_timeout.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="qemu_ovmf_install_config-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="qemu_ovmf_install_config-accelerator"></a>accelerator |  QEMU accelerator: `auto` (default) or `tcg`.<br><br>`auto` uses KVM when the test can open `/dev/kvm` for reading and writing, and TCG software emulation otherwise; for a guest of another architecture than the execution platform, such as an arm64 image on Linux x86-64, it uses TCG. `tcg` always uses TCG. Both use the same guest CPU model. The test log records the accelerator QEMU used.   | String | optional |  `"auto"`  |
| <a id="qemu_ovmf_install_config-allow_reboot"></a>allow_reboot |  Keep QEMU running across guest reboots instead of treating a reboot as an exit.<br><br>The image snapshot and the copied OVMF variables persist across reboots for the lifetime of the test.   | Boolean | optional |  `False`  |
| <a id="qemu_ovmf_install_config-boot_timeout_seconds"></a>boot_timeout_seconds |  Seconds that QEMU may take after QMP is ready until readiness_marker appears on the serial console.   | Integer | optional |  `180`  |
| <a id="qemu_ovmf_install_config-credentials"></a>credentials |  systemd system credentials for the guest, keyed by credential name.<br><br>Each becomes the SMBIOS Type 11 string `io.systemd.credential:<name>=<value>`, which systemd imports at boot, also with Secure Boot enabled. Do not escape commas or line breaks in values: each comma is doubled, which QEMU reads as one literal comma, and line breaks reach the guest, so a value can hold a unit drop-in. For example, `{"systemd.unit-dropin.multi-user.target": "[Unit]\nWants=ready.service\n"}` starts a readiness unit that the image does not enable; see docs/secure-boot.md. Names are letters, digits, and `._-@~+\`.   | <a href="https://bazel.build/rules/lib/core/dict">Dictionary: String -> String</a> | optional |  `{}`  |
| <a id="qemu_ovmf_install_config-diagnostic_bytes"></a>diagnostic_bytes |  Bytes of the end of each log printed on failure; the retained test outputs are capped at 256 KiB.   | Integer | optional |  `65536`  |
| <a id="qemu_ovmf_install_config-expect_prompt"></a>expect_prompt |  Answers to type into the serial console, in order, one each time the installer asks with a line that starts with `rules_mkosi: type`, which it does when the medium's selector, or without one emptiness, gives no disk or several. The default, no answers, expects an unattended installation.<br><br>`{<name>}` in an answer stands for the kernel name that the guest gives the target disk of that name, such as `nvme1n1` in `erase {spare}`, which the test reads from the DEVPATH below the disk's root port in the installer's list of disks; the guest's kernel names of several NVMe or virtio disks follow their probe order, which is not fixed. The medium's boot must ask at least as often as there are answers before it reports its result.   | List of strings | optional |  `[]`  |
| <a id="qemu_ovmf_install_config-expected_failure"></a>expected_failure |  Error code with which the installer must stop, such as `INSTALLER_TARGET_NOT_EMPTY`, instead of installing; excludes expected_target.<br><br>The medium's boot must then print `rules_mkosi: install failed: <expected_failure>: ` and power off, and every target disk and every partition of the medium except its ESP must be unchanged.   | String | optional |  `""`  |
| <a id="qemu_ovmf_install_config-expected_target"></a>expected_target |  Name of the target disk that the medium must install the release onto; excludes expected_failure.<br><br>The medium's boot must print `rules_mkosi: installed <release> on <DEVPATH>` with the DEVPATH below the disk's root port and power off. The disk must then have the release image's partition table, apart from the disk size, and the bytes of every partition not labelled `_empty`; every other blank target disk must still be blank, every other target disk unchanged, and every partition of the medium except its ESP unchanged. Then the disk alone, attached through virtio-blk, must boot to readiness_marker.   | String | optional |  `""`  |
| <a id="qemu_ovmf_install_config-image"></a>image |  installer_medium to boot as a USB drive; the test attaches a writable copy of its raw_image.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_install_config-install_timeout_seconds"></a>install_timeout_seconds |  Seconds that the medium may take after QMP is ready until the installer reports its result.   | Integer | optional |  `480`  |
| <a id="qemu_ovmf_install_config-machine_args"></a>machine_args |  QEMU machine and memory arguments.<br><br>Empty, the default, selects the machine and memory of the image's architecture: `q35` with 512 MiB for amd64, `virt` with 1 GiB for arm64. The CPU model and the serial port of the architecture are added either way.   | List of strings | optional |  `[]`  |
| <a id="qemu_ovmf_install_config-qmp_initialization_timeout_seconds"></a>qmp_initialization_timeout_seconds |  Seconds that QEMU may take to accept QMP connections.   | Integer | optional |  `15`  |
| <a id="qemu_ovmf_install_config-readiness_marker"></a>readiness_marker |  Exact serial marker proving guest userspace readiness.<br><br>The default, `systemd[1]: initrd-switch-root.service: Deactivated successfully.`, is logged by the systemd of the root file system right after it took over from the systemd of the initrd, so it proves on every boot that the image switched to its root file system. It requires a systemd initrd, which mkosi builds by default. Lines such as `systemd[1]: Hostname set to <myhost>.` can also come from the initrd, so they do not prove a bootable root. The default is an info-level message on the console, so an image whose kernel command line lowers systemd's console log level, for example with `quiet` or `systemd.log_level=notice`, does not print it and must set its own marker.   | String | optional |  `"systemd[1]: initrd-switch-root.service: Deactivated successfully."`  |
| <a id="qemu_ovmf_install_config-secure_boot_code"></a>secure_boot_code |  Secure Boot capable OVMF code that replaces the toolchain's OVMF; needs secure_boot_vars.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |
| <a id="qemu_ovmf_install_config-secure_boot_vars"></a>secure_boot_vars |  Variable store template for secure_boot_code.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |
| <a id="qemu_ovmf_install_config-shutdown_markers"></a>shutdown_markers |  Exact serial markers proving guest-initiated clean shutdown; one of them must appear.   | List of strings | optional |  `["systemd-shutdown[1]: Powering off.", "reboot: Power down"]`  |
| <a id="qemu_ovmf_install_config-shutdown_timeout_seconds"></a>shutdown_timeout_seconds |  Seconds after readiness that the guest may take to power off by itself.   | Integer | optional |  `30`  |
| <a id="qemu_ovmf_install_config-target_disks"></a>target_disks |  JSON list of the target disks, as for qemu_ovmf_phases_config.target_disks: dicts with `name`, `size_mib`, `pci_slot`, and optionally `interface`, `content` and `sector_size`.   | String | required |  |
| <a id="qemu_ovmf_install_config-test_timeout"></a>test_timeout |  Bazel timeout category of the test: `short`, `moderate`, or `long`.<br><br>The QMP, boot and shutdown deadlines plus a 30 second cleanup margin must fit it (60, 300, or 900 seconds).   | String | optional |  `"moderate"`  |


<a id="qemu_ovmf_smoke_test"></a>

## qemu_ovmf_smoke_test

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "qemu_ovmf_smoke_test")

qemu_ovmf_smoke_test(<a href="#qemu_ovmf_smoke_test-name">name</a>, <a href="#qemu_ovmf_smoke_test-accelerator">accelerator</a>)
</pre>

Starts a minimal QEMU/OVMF process and terminates through QMP.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="qemu_ovmf_smoke_test-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="qemu_ovmf_smoke_test-accelerator"></a>accelerator |  QEMU accelerator: `auto` (default) or `tcg`.<br><br>`auto` uses KVM when the test can open `/dev/kvm` for reading and writing, and TCG software emulation otherwise; for a guest of another architecture than the execution platform, such as an arm64 image on Linux x86-64, it uses TCG. `tcg` always uses TCG. Both use the same guest CPU model. The test log records the accelerator QEMU used.   | String | optional |  `"auto"`  |


<a id="qemu_ovmf_toolchain"></a>

## qemu_ovmf_toolchain

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "qemu_ovmf_toolchain")

qemu_ovmf_toolchain(<a href="#qemu_ovmf_toolchain-name">name</a>, <a href="#qemu_ovmf_toolchain-aarch64_qemu_sha256">aarch64_qemu_sha256</a>, <a href="#qemu_ovmf_toolchain-aarch64_qemu_source_url">aarch64_qemu_source_url</a>, <a href="#qemu_ovmf_toolchain-aarch64_qemu_system">aarch64_qemu_system</a>,
                    <a href="#qemu_ovmf_toolchain-aavmf_code">aavmf_code</a>, <a href="#qemu_ovmf_toolchain-aavmf_code_sha256">aavmf_code_sha256</a>, <a href="#qemu_ovmf_toolchain-aavmf_vars">aavmf_vars</a>, <a href="#qemu_ovmf_toolchain-aavmf_vars_sha256">aavmf_vars_sha256</a>, <a href="#qemu_ovmf_toolchain-execution_cpu">execution_cpu</a>,
                    <a href="#qemu_ovmf_toolchain-format_version">format_version</a>, <a href="#qemu_ovmf_toolchain-ovmf_code">ovmf_code</a>, <a href="#qemu_ovmf_toolchain-ovmf_code_sha256">ovmf_code_sha256</a>, <a href="#qemu_ovmf_toolchain-ovmf_integrity">ovmf_integrity</a>, <a href="#qemu_ovmf_toolchain-ovmf_sha256">ovmf_sha256</a>,
                    <a href="#qemu_ovmf_toolchain-ovmf_shell">ovmf_shell</a>, <a href="#qemu_ovmf_toolchain-ovmf_shell_sha256">ovmf_shell_sha256</a>, <a href="#qemu_ovmf_toolchain-ovmf_source_url">ovmf_source_url</a>, <a href="#qemu_ovmf_toolchain-ovmf_vars">ovmf_vars</a>, <a href="#qemu_ovmf_toolchain-ovmf_vars_sha256">ovmf_vars_sha256</a>,
                    <a href="#qemu_ovmf_toolchain-ovmf_version">ovmf_version</a>, <a href="#qemu_ovmf_toolchain-qemu_img">qemu_img</a>, <a href="#qemu_ovmf_toolchain-qemu_integrity">qemu_integrity</a>, <a href="#qemu_ovmf_toolchain-qemu_sha256">qemu_sha256</a>, <a href="#qemu_ovmf_toolchain-qemu_source_url">qemu_source_url</a>, <a href="#qemu_ovmf_toolchain-qemu_system">qemu_system</a>,
                    <a href="#qemu_ovmf_toolchain-qemu_version">qemu_version</a>, <a href="#qemu_ovmf_toolchain-seabios">seabios</a>, <a href="#qemu_ovmf_toolchain-seabios_sha256">seabios_sha256</a>, <a href="#qemu_ovmf_toolchain-seabios_version">seabios_version</a>, <a href="#qemu_ovmf_toolchain-system_data">system_data</a>,
                    <a href="#qemu_ovmf_toolchain-system_data_anchor">system_data_anchor</a>)
</pre>

Defines a Linux x86-64 or aarch64 QEMU and UEFI firmware test toolchain for amd64 and arm64 guests.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="qemu_ovmf_toolchain-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="qemu_ovmf_toolchain-aarch64_qemu_sha256"></a>aarch64_qemu_sha256 |  qemu-system-aarch64 SHA-256 hash.   | String | required |  |
| <a id="qemu_ovmf_toolchain-aarch64_qemu_source_url"></a>aarch64_qemu_source_url |  Immutable qemu-system-aarch64 URL.   | String | required |  |
| <a id="qemu_ovmf_toolchain-aarch64_qemu_system"></a>aarch64_qemu_system |  The qemu_executable target of qemu-system-aarch64, which boots arm64 guests.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_toolchain-aavmf_code"></a>aavmf_code |  AAVMF code firmware of arm64 guests.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_toolchain-aavmf_code_sha256"></a>aavmf_code_sha256 |  AAVMF code hash.   | String | required |  |
| <a id="qemu_ovmf_toolchain-aavmf_vars"></a>aavmf_vars |  AAVMF variable store template of arm64 guests.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_toolchain-aavmf_vars_sha256"></a>aavmf_vars_sha256 |  AAVMF variable store hash.   | String | required |  |
| <a id="qemu_ovmf_toolchain-execution_cpu"></a>execution_cpu |  CPU of the Linux execution platforms that run the QEMU binaries; guests of its architecture may use KVM.   | String | optional |  `"x86_64"`  |
| <a id="qemu_ovmf_toolchain-format_version"></a>format_version |  Output contract implemented by this toolchain.   | String | optional |  `"qemu-ovmf-v1"`  |
| <a id="qemu_ovmf_toolchain-ovmf_code"></a>ovmf_code |  OVMF_CODE firmware.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_toolchain-ovmf_code_sha256"></a>ovmf_code_sha256 |  OVMF_CODE hash.   | String | required |  |
| <a id="qemu_ovmf_toolchain-ovmf_integrity"></a>ovmf_integrity |  OVMF SRI integrity.   | String | required |  |
| <a id="qemu_ovmf_toolchain-ovmf_sha256"></a>ovmf_sha256 |  OVMF SHA-256 hash.   | String | required |  |
| <a id="qemu_ovmf_toolchain-ovmf_shell"></a>ovmf_shell |  UEFI shell executable.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_toolchain-ovmf_shell_sha256"></a>ovmf_shell_sha256 |  UEFI shell hash.   | String | required |  |
| <a id="qemu_ovmf_toolchain-ovmf_source_url"></a>ovmf_source_url |  Immutable OVMF URL.   | String | required |  |
| <a id="qemu_ovmf_toolchain-ovmf_vars"></a>ovmf_vars |  OVMF_VARS firmware.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_toolchain-ovmf_vars_sha256"></a>ovmf_vars_sha256 |  OVMF_VARS hash.   | String | required |  |
| <a id="qemu_ovmf_toolchain-ovmf_version"></a>ovmf_version |  Pinned OVMF version.   | String | required |  |
| <a id="qemu_ovmf_toolchain-qemu_img"></a>qemu_img |  The qemu-img executable.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_toolchain-qemu_integrity"></a>qemu_integrity |  QEMU SRI integrity.   | String | required |  |
| <a id="qemu_ovmf_toolchain-qemu_sha256"></a>qemu_sha256 |  QEMU SHA-256 hash.   | String | required |  |
| <a id="qemu_ovmf_toolchain-qemu_source_url"></a>qemu_source_url |  Immutable QEMU URL.   | String | required |  |
| <a id="qemu_ovmf_toolchain-qemu_system"></a>qemu_system |  The qemu_executable target of the QEMU system emulator.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_toolchain-qemu_version"></a>qemu_version |  Pinned QEMU version.   | String | required |  |
| <a id="qemu_ovmf_toolchain-seabios"></a>seabios |  Pinned SeaBIOS firmware.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_toolchain-seabios_sha256"></a>seabios_sha256 |  SeaBIOS firmware hash.   | String | required |  |
| <a id="qemu_ovmf_toolchain-seabios_version"></a>seabios_version |  Pinned SeaBIOS build identifier.   | String | required |  |
| <a id="qemu_ovmf_toolchain-system_data"></a>system_data |  QEMU runtime data files.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_ovmf_toolchain-system_data_anchor"></a>system_data_anchor |  QEMU runtime data directory.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |


<a id="qemu_seabios_boot_config"></a>

## qemu_seabios_boot_config

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "qemu_seabios_boot_config")

qemu_seabios_boot_config(<a href="#qemu_seabios_boot_config-name">name</a>, <a href="#qemu_seabios_boot_config-accelerator">accelerator</a>, <a href="#qemu_seabios_boot_config-boot_timeout_seconds">boot_timeout_seconds</a>, <a href="#qemu_seabios_boot_config-diagnostic_bytes">diagnostic_bytes</a>, <a href="#qemu_seabios_boot_config-image">image</a>,
                         <a href="#qemu_seabios_boot_config-machine_args">machine_args</a>, <a href="#qemu_seabios_boot_config-qmp_initialization_timeout_seconds">qmp_initialization_timeout_seconds</a>, <a href="#qemu_seabios_boot_config-readiness_marker">readiness_marker</a>,
                         <a href="#qemu_seabios_boot_config-shutdown_markers">shutdown_markers</a>, <a href="#qemu_seabios_boot_config-shutdown_timeout_seconds">shutdown_timeout_seconds</a>, <a href="#qemu_seabios_boot_config-test_timeout">test_timeout</a>)
</pre>

Writes the configuration of a qemu_seabios_boot_test, which declares it as `<name>_config`.

Use it directly only to inspect the validated deadlines through QemuBootConfigInfo.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="qemu_seabios_boot_config-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="qemu_seabios_boot_config-accelerator"></a>accelerator |  QEMU accelerator: `auto` (default) or `tcg`.<br><br>`auto` uses KVM when the test can open `/dev/kvm` for reading and writing, and TCG software emulation otherwise; for a guest of another architecture than the execution platform, such as an arm64 image on Linux x86-64, it uses TCG. `tcg` always uses TCG. Both use the same guest CPU model. The test log records the accelerator QEMU used.   | String | optional |  `"auto"`  |
| <a id="qemu_seabios_boot_config-boot_timeout_seconds"></a>boot_timeout_seconds |  Seconds that QEMU may take after QMP is ready until readiness_marker appears on the serial console.   | Integer | optional |  `180`  |
| <a id="qemu_seabios_boot_config-diagnostic_bytes"></a>diagnostic_bytes |  Bytes of the end of each log printed on failure; the retained test outputs are capped at 256 KiB.   | Integer | optional |  `65536`  |
| <a id="qemu_seabios_boot_config-image"></a>image |  mkosi_image whose raw_image is booted through a QEMU snapshot, leaving the image unchanged.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="qemu_seabios_boot_config-machine_args"></a>machine_args |  QEMU machine and memory arguments.   | List of strings | optional |  `["-machine", "pc", "-m", "512M"]`  |
| <a id="qemu_seabios_boot_config-qmp_initialization_timeout_seconds"></a>qmp_initialization_timeout_seconds |  Seconds that QEMU may take to accept QMP connections.   | Integer | optional |  `15`  |
| <a id="qemu_seabios_boot_config-readiness_marker"></a>readiness_marker |  Exact serial marker proving guest userspace readiness.<br><br>The default, `systemd[1]: initrd-switch-root.service: Deactivated successfully.`, is logged by the systemd of the root file system right after it took over from the systemd of the initrd, so it proves on every boot that the image switched to its root file system. It requires a systemd initrd, which mkosi builds by default. Lines such as `systemd[1]: Hostname set to <myhost>.` can also come from the initrd, so they do not prove a bootable root. The default is an info-level message on the console, so an image whose kernel command line lowers systemd's console log level, for example with `quiet` or `systemd.log_level=notice`, does not print it and must set its own marker.   | String | optional |  `"systemd[1]: initrd-switch-root.service: Deactivated successfully."`  |
| <a id="qemu_seabios_boot_config-shutdown_markers"></a>shutdown_markers |  Exact serial markers proving guest-initiated clean shutdown; one of them must appear.   | List of strings | optional |  `["systemd-shutdown[1]: Powering off.", "reboot: Power down"]`  |
| <a id="qemu_seabios_boot_config-shutdown_timeout_seconds"></a>shutdown_timeout_seconds |  Seconds after readiness that the guest may take to power off by itself.   | Integer | optional |  `60`  |
| <a id="qemu_seabios_boot_config-test_timeout"></a>test_timeout |  Bazel timeout category of the test: `short`, `moderate`, or `long`.<br><br>The QMP, boot and shutdown deadlines plus a 30 second cleanup margin must fit it (60, 300, or 900 seconds).   | String | optional |  `"moderate"`  |


<a id="secure_boot_ephemeral_test_fixture"></a>

## secure_boot_ephemeral_test_fixture

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "secure_boot_ephemeral_test_fixture")

secure_boot_ephemeral_test_fixture(<a href="#secure_boot_ephemeral_test_fixture-name">name</a>, <a href="#secure_boot_ephemeral_test_fixture-esp_paths">esp_paths</a>, <a href="#secure_boot_ephemeral_test_fixture-images">images</a>)
</pre>

For tests: signs the UKIs and ESP binaries of images with a throwaway db key and outputs its certificate
and auto-enrollment files for throwaway PK and KEK keys. No key leaves the action.

Use the fixture as both the certificate of secure_boot_signing_request and the signed_binary of
secure_boot_import_response; the import selects the fixture's binary that matches its request.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="secure_boot_ephemeral_test_fixture-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="secure_boot_ephemeral_test_fixture-esp_paths"></a>esp_paths |  ESP binaries of every image to sign as well, such as EFI/systemd/systemd-bootx64.efi.   | List of strings | optional |  `[]`  |
| <a id="secure_boot_ephemeral_test_fixture-images"></a>images |  UEFI release images whose unsigned UKIs, and esp_paths, the fixture signs, and installer_addon targets, whose addons it signs.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | required |  |


<a id="secure_boot_import_response"></a>

## secure_boot_import_response

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "secure_boot_import_response")

secure_boot_import_response(<a href="#secure_boot_import_response-name">name</a>, <a href="#secure_boot_import_response-request">request</a>, <a href="#secure_boot_import_response-signed_binary">signed_binary</a>)
</pre>

Imports an externally signed UKI or ESP boot binary.

The import fails unless the binary embeds an Authenticode signature by the requested certificate and is otherwise
equivalent to the requested unsigned binary.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="secure_boot_import_response-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="secure_boot_import_response-request"></a>request |  The secure_boot_signing_request that the signer answered.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="secure_boot_import_response-signed_binary"></a>signed_binary |  The signed binary: a single file or a secure_boot_ephemeral_test_fixture.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |


<a id="secure_boot_signed_image"></a>

## secure_boot_signed_image

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "secure_boot_signed_image")

secure_boot_signed_image(<a href="#secure_boot_signed_image-name">name</a>, <a href="#secure_boot_signed_image-auto_enroll_keys">auto_enroll_keys</a>, <a href="#secure_boot_signed_image-image">image</a>, <a href="#secure_boot_signed_image-secure_boot_enroll">secure_boot_enroll</a>, <a href="#secure_boot_signed_image-signed_binaries">signed_binaries</a>)
</pre>

Writes a copy of a UEFI release disk image whose ESP holds signed boot binaries and Secure Boot
auto-enrollment keys.

Only the files of the EFI system partition change. The ESP also gets /loader/rules_mkosi-secure-boot.json, a manifest
of the signed binaries, the auto-enrollment keys and their certificate fingerprints, so install tooling can inspect an
image before it writes it. The manifest describes the image as built: boot counting and systemd-sysupdate rename and
replace UKIs without updating it, and its keys are those offered for enrollment, not those that the firmware enrolled.

Returns DefaultInfo with the disk image and its JSON metadata, the image's MkosiImageInfo with raw_image replaced by the
signed disk image, and the output groups raw_image, with only the disk image, secure_boot_metadata, with only the
JSON metadata, and image_version and image_version_inputs, with the image's version files and input manifest as in
mkosi_image.

When the image derives its version with image_version_from_inputs, its version_signing_certificates must map exactly
the ESP paths of the signed binaries to their certificates, and its version_auto_enroll_keys must be exactly the
auto_enroll_keys. Binaries signed by a secure_boot_ephemeral_test_fixture are exempt, and its keys stand in for the
declared keys of the same names, so the other auto_enroll_keys must be exactly the remaining declared keys.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="secure_boot_signed_image-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="secure_boot_signed_image-auto_enroll_keys"></a>auto_enroll_keys |  PK.auth, KEK.auth, db.auth and optionally dbx.auth; a secure_boot_ephemeral_test_fixture can replace PK.auth, KEK.auth and db.auth.<br><br>The public, pre-signed authenticated variables that systemd-boot enrolls from /loader/keys/auto/ when the firmware is in Setup Mode. The build fails unless db trusts the signer of every signed *.efi file and boot loader entry binary on the ESP, including binaries that were already signed in the image.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | optional |  `[]`  |
| <a id="secure_boot_signed_image-image"></a>image |  UEFI release mkosi_image whose signing requests the signed_binaries answer.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="secure_boot_signed_image-secure_boot_enroll"></a>secure_boot_enroll |  systemd-boot's loader.conf secure-boot-enroll mode when auto_enroll_keys are set.<br><br>if-safe enrolls automatically only in a virtual machine; force also enrolls on hardware after a 15 second countdown; manual only adds a boot menu entry.   | String | optional |  `"if-safe"`  |
| <a id="secure_boot_signed_image-signed_binaries"></a>signed_binaries |  secure_boot_import_response targets for the image's UKI and ESP binaries.<br><br>Each replaces every ESP file with the bytes of its unsigned binary. The build fails if a PE/COFF binary on the ESP stays unsigned.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | required |  |


<a id="secure_boot_signing_manifest"></a>

## secure_boot_signing_manifest

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "secure_boot_signing_manifest")

secure_boot_signing_manifest(<a href="#secure_boot_signing_manifest-name">name</a>, <a href="#secure_boot_signing_manifest-requests">requests</a>)
</pre>

Lists signing requests for an external signer that needs no knowledge of Bazel providers.

Outputs `<name>.secure-boot-signing-manifest.json` (`mkosi-secure-boot-signing-manifest-v1`) together with every file
that it names, so `bazel build` materializes them. Each entry of its `requests` array, sorted by `signed_name`, holds the
execution-root-relative paths of the `request` JSON, its `request_digest`, the `unsigned_binary` and the normalized DER
`certificate`, the request's `esp_path` and `context`, the request's `label`, and `signed_name`, the file name under
which the signer returns the signed binary. `@rules_mkosi//mkosi:secure_boot_signer` signs every entry of a manifest.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="secure_boot_signing_manifest-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="secure_boot_signing_manifest-requests"></a>requests |  secure_boot_signing_request targets, each mapped to the file name of its signed binary, such as `{":os_signing_request": "os.efi"}`.<br><br>A name starts with a letter or digit and contains only letters, digits, '.', '_', '+' and '-'; names must be distinct.   | <a href="https://bazel.build/rules/lib/core/dict">Dictionary: Label -> String</a> | required |  |


<a id="secure_boot_signing_request"></a>

## secure_boot_signing_request

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "secure_boot_signing_request")

secure_boot_signing_request(<a href="#secure_boot_signing_request-name">name</a>, <a href="#secure_boot_signing_request-certificate">certificate</a>, <a href="#secure_boot_signing_request-esp_path">esp_path</a>, <a href="#secure_boot_signing_request-image">image</a>, <a href="#secure_boot_signing_request-signature_algorithm">signature_algorithm</a>)
</pre>

Creates a request for an external signer to sign one PE/COFF binary of an image with the expected
certificate: the image's unsigned UKI, or a boot binary on its ESP such as systemd-boot.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="secure_boot_signing_request-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="secure_boot_signing_request-certificate"></a>certificate |  Expected signer certificate: a single file or a secure_boot_ephemeral_test_fixture.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="secure_boot_signing_request-esp_path"></a>esp_path |  Path of the PE/COFF binary to sign on the image's ESP, such as EFI/systemd/systemd-bootx64.efi.<br><br>Empty, the default, requests the image's unsigned UKI. Any other value requires a release image, whose ESP the request reads the binary from.   | String | optional |  `""`  |
| <a id="secure_boot_signing_request-image"></a>image |  UEFI release mkosi_image with an unsigned UKI, or an installer_addon, whose request has the ESP path of the addon on an installation medium and needs an empty esp_path.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="secure_boot_signing_request-signature_algorithm"></a>signature_algorithm |  Required embedded signature algorithm.   | String | optional |  `"authenticode-sha256"`  |


<a id="sysupdate_ephemeral_test_fixture"></a>

## sysupdate_ephemeral_test_fixture

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "sysupdate_ephemeral_test_fixture")

sysupdate_ephemeral_test_fixture(<a href="#sysupdate_ephemeral_test_fixture-name">name</a>, <a href="#sysupdate_ephemeral_test_fixture-payloads">payloads</a>)
</pre>

For tests: signs the SHA256SUMS of payloads with a throwaway OpenPGP key. No key leaves the action.

Use the fixture as both the public_key of sysupdate_signing_request and the signature of sysupdate_import_signature;
the import selects the fixture's signature that verifies. The output group 'keyring' holds a directory with the
certificate as import-pubring.gpg, which a test can share with a guest.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="sysupdate_ephemeral_test_fixture-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="sysupdate_ephemeral_test_fixture-payloads"></a>payloads |  Payloads whose SHA256SUMS the fixture signs.   | <a href="https://bazel.build/concepts/labels">List of labels</a> | required |  |


<a id="sysupdate_import_signature"></a>

## sysupdate_import_signature

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "sysupdate_import_signature")

sysupdate_import_signature(<a href="#sysupdate_import_signature-name">name</a>, <a href="#sysupdate_import_signature-request">request</a>, <a href="#sysupdate_import_signature-signature">signature</a>)
</pre>

Imports an externally created SHA256SUMS.gpg for a payload.

The import fails unless sqv verifies the signature over the requested SHA256SUMS with the requested certificate. It
returns the payload's SysupdatePayloadInfo with signature set; publish the payload directory and SHA256SUMS.gpg side
by side.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="sysupdate_import_signature-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="sysupdate_import_signature-request"></a>request |  The sysupdate_signing_request that the signer answered.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="sysupdate_import_signature-signature"></a>signature |  The detached signature returned by the signer (binary or ASCII-armored), or a sysupdate_ephemeral_test_fixture.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |


<a id="sysupdate_payload"></a>

## sysupdate_payload

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "sysupdate_payload")

sysupdate_payload(<a href="#sysupdate_payload-name">name</a>, <a href="#sysupdate_payload-compression">compression</a>, <a href="#sysupdate_payload-image">image</a>, <a href="#sysupdate_payload-signed_uki">signed_uki</a>)
</pre>

Projects a versioned mkosi_image into an update directory for sysupdate_transfers.

The directory contains '<id>_<version>.root.<uuid>.raw', '<id>_<version>.root-verity.<uuid>.raw',
'<id>_<version>.efi' and a SHA256SUMS manifest of the files as shipped. With compression = 'xz', the root and verity
file names end in '.xz'. The partition UUIDs are those derived from the dm-verity root
hash, which the UKI's roothash= locates at boot, and must match the image's GPT. The root and verity files hold only
the bytes that dm-verity covers, so a minimized read-only root (repart Minimize=best on both partitions) is not
padded to its slot size.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="sysupdate_payload-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="sysupdate_payload-compression"></a>compression |  Compression of the root and verity files: 'xz' appends '.xz' to their names.<br><br>systemd-sysupdate decompresses them while writing the slots; sysupdate_transfers accepts both forms. The UKI stays uncompressed.   | String | optional |  `"none"`  |
| <a id="sysupdate_payload-image"></a>image |  Versioned UEFI release image with an unsigned UKI and dm-verity.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="sysupdate_payload-signed_uki"></a>signed_uki |  Externally signed replacement for the image's unsigned UKI, from secure_boot_import_response.<br><br>The build fails with SYSUPDATE_INVALID unless its signing request was created for this image's unsigned UKI. When the image derives its version with image_version_from_inputs, the certificate must be the one that its version_signing_certificates declare for the UKI (""), unless it comes from a secure_boot_ephemeral_test_fixture; without a declared UKI certificate, the payload must be unsigned.   | <a href="https://bazel.build/concepts/labels">Label</a> | optional |  `None`  |


<a id="sysupdate_signing_request"></a>

## sysupdate_signing_request

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "sysupdate_signing_request")

sysupdate_signing_request(<a href="#sysupdate_signing_request-name">name</a>, <a href="#sysupdate_signing_request-payload">payload</a>, <a href="#sysupdate_signing_request-public_key">public_key</a>)
</pre>

Creates a request for an external signer to sign the SHA256SUMS of a payload with the expected key.

The outputs are SHA256SUMS, the normalized binary certificate signer.pgp, and request.json, which binds the SHA-256 of
SHA256SUMS, the payload files it lists, and the signer's fingerprint.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="sysupdate_signing_request-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="sysupdate_signing_request-payload"></a>payload |  The sysupdate_payload whose SHA256SUMS the signer signs.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |
| <a id="sysupdate_signing_request-public_key"></a>public_key |  Expected signer: one OpenPGP certificate (transferable public key, binary or ASCII-armored), or a sysupdate_ephemeral_test_fixture. Secret keys are rejected.   | <a href="https://bazel.build/concepts/labels">Label</a> | required |  |


<a id="sysupdate_transfers"></a>

## sysupdate_transfers

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "sysupdate_transfers")

sysupdate_transfers(<a href="#sysupdate_transfers-name">name</a>, <a href="#sysupdate_transfers-architecture">architecture</a>, <a href="#sysupdate_transfers-boot_attempts">boot_attempts</a>, <a href="#sysupdate_transfers-destination">destination</a>, <a href="#sysupdate_transfers-image_id">image_id</a>, <a href="#sysupdate_transfers-instances">instances</a>, <a href="#sysupdate_transfers-url">url</a>)
</pre>

Generates systemd-sysupdate transfer definitions for A/B root, verity and UKI updates.

Add the target to mkosi_image(rootfs_payloads = [...]) and apply updates with
`systemd-sysupdate --transfer-source=<payload directory> update`, or `systemd-sysupdate update` with url. The running
version is protected, and unless boot_attempts = 0, a release that never reaches boot-complete.target falls back to
the previous one.

**ATTRIBUTES**


| Name  | Description | Type | Mandatory | Default |
| :------------- | :------------- | :------------- | :------------- | :------------- |
| <a id="sysupdate_transfers-name"></a>name |  A unique name for this target.   | <a href="https://bazel.build/concepts/labels#target-names">Name</a> | required |  |
| <a id="sysupdate_transfers-architecture"></a>architecture |  Debian architecture of the image, which selects the GPT types of its root partitions.   | String | optional |  `"amd64"`  |
| <a id="sysupdate_transfers-boot_attempts"></a>boot_attempts |  systemd-boot boot-counting attempts (TriesLeft=) of a newly installed UKI; 0 disables boot counting.   | Integer | optional |  `3`  |
| <a id="sysupdate_transfers-destination"></a>destination |  Image directory receiving the transfer files.   | String | optional |  `"/usr/lib/sysupdate.d"`  |
| <a id="sysupdate_transfers-image_id"></a>image_id |  IMAGE_ID shared by every release of the image.   | String | required |  |
| <a id="sysupdate_transfers-instances"></a>instances |  Number of A/B slots (InstancesMax=).   | Integer | optional |  `2`  |
| <a id="sysupdate_transfers-url"></a>url |  HTTP(S) directory that holds the published payloads, such as 'https://updates.example.com/my-os'.<br><br>Empty, the default, installs from a directory given at run time. With a URL, the transfers download SHA256SUMS, SHA256SUMS.gpg and the files, and verify the signature against the device's /etc/systemd/import-pubring.gpg, or /usr/lib/systemd/import-pubring.gpg without it (Verify=yes). systemd expands specifiers such as %A (the running IMAGE_VERSION) in the URL; write %% for a literal %.   | String | optional |  `""`  |


<a id="DebianSnapshotInfo"></a>

## DebianSnapshotInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "DebianSnapshotInfo")

DebianSnapshotInfo(<a href="#DebianSnapshotInfo-architecture">architecture</a>, <a href="#DebianSnapshotInfo-codename">codename</a>, <a href="#DebianSnapshotInfo-components">components</a>, <a href="#DebianSnapshotInfo-distribution">distribution</a>, <a href="#DebianSnapshotInfo-format_version">format_version</a>, <a href="#DebianSnapshotInfo-inrelease">inrelease</a>,
                   <a href="#DebianSnapshotInfo-lock_sha256">lock_sha256</a>, <a href="#DebianSnapshotInfo-package_files">package_files</a>, <a href="#DebianSnapshotInfo-packages_metadata">packages_metadata</a>, <a href="#DebianSnapshotInfo-release">release</a>, <a href="#DebianSnapshotInfo-release_metadata">release_metadata</a>,
                   <a href="#DebianSnapshotInfo-repository">repository</a>, <a href="#DebianSnapshotInfo-snapshot">snapshot</a>, <a href="#DebianSnapshotInfo-snapshot_url">snapshot_url</a>)
</pre>

Authenticated, content-addressed Debian snapshot repository.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="DebianSnapshotInfo-architecture"></a>architecture |  Debian package architecture, such as `amd64`.    |
| <a id="DebianSnapshotInfo-codename"></a>codename |  Debian codename, such as `trixie`.    |
| <a id="DebianSnapshotInfo-components"></a>components |  Archive components staged in the repository, starting with main.    |
| <a id="DebianSnapshotInfo-distribution"></a>distribution |  mkosi distribution name, `debian`.    |
| <a id="DebianSnapshotInfo-format_version"></a>format_version |  Repository layout contract version.    |
| <a id="DebianSnapshotInfo-inrelease"></a>inrelease |  Authenticated InRelease metadata.    |
| <a id="DebianSnapshotInfo-lock_sha256"></a>lock_sha256 |  Digest of the package and repository lock.    |
| <a id="DebianSnapshotInfo-package_files"></a>package_files |  Locked package files staged in the repository.    |
| <a id="DebianSnapshotInfo-packages_metadata"></a>packages_metadata |  Authenticated Packages metadata of every staged component.    |
| <a id="DebianSnapshotInfo-release"></a>release |  Numeric Debian release, such as `13`.    |
| <a id="DebianSnapshotInfo-release_metadata"></a>release_metadata |  Authenticated Release metadata.    |
| <a id="DebianSnapshotInfo-repository"></a>repository |  TreeArtifact containing the local APT repository.    |
| <a id="DebianSnapshotInfo-snapshot"></a>snapshot |  Immutable snapshot identifier.    |
| <a id="DebianSnapshotInfo-snapshot_url"></a>snapshot_url |  Immutable snapshot URL.    |


<a id="DebianToolsInfo"></a>

## DebianToolsInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "DebianToolsInfo")

DebianToolsInfo(<a href="#DebianToolsInfo-architecture">architecture</a>, <a href="#DebianToolsInfo-archive_sha256">archive_sha256</a>, <a href="#DebianToolsInfo-codename">codename</a>, <a href="#DebianToolsInfo-components">components</a>, <a href="#DebianToolsInfo-distribution">distribution</a>, <a href="#DebianToolsInfo-extractor">extractor</a>,
                <a href="#DebianToolsInfo-format_version">format_version</a>, <a href="#DebianToolsInfo-launcher">launcher</a>, <a href="#DebianToolsInfo-launcher_script">launcher_script</a>, <a href="#DebianToolsInfo-lock_sha256">lock_sha256</a>, <a href="#DebianToolsInfo-provenance">provenance</a>, <a href="#DebianToolsInfo-python">python</a>,
                <a href="#DebianToolsInfo-python_files_to_run">python_files_to_run</a>, <a href="#DebianToolsInfo-python_version">python_version</a>, <a href="#DebianToolsInfo-release">release</a>, <a href="#DebianToolsInfo-required_components">required_components</a>, <a href="#DebianToolsInfo-snapshot">snapshot</a>,
                <a href="#DebianToolsInfo-snapshot_url">snapshot_url</a>, <a href="#DebianToolsInfo-tree">tree</a>, <a href="#DebianToolsInfo-tree_files_to_run">tree_files_to_run</a>, <a href="#DebianToolsInfo-tree_root">tree_root</a>, <a href="#DebianToolsInfo-tree_runfiles">tree_runfiles</a>, <a href="#DebianToolsInfo-user_mode_emulators">user_mode_emulators</a>)
</pre>

Pinned Debian userspace tools and provenance.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="DebianToolsInfo-architecture"></a>architecture |  Debian package architecture, such as `amd64`.    |
| <a id="DebianToolsInfo-archive_sha256"></a>archive_sha256 |  SHA-256 digest of the flattened package archive.    |
| <a id="DebianToolsInfo-codename"></a>codename |  Debian codename, such as `trixie`.    |
| <a id="DebianToolsInfo-components"></a>components |  Checked-in required component manifest.    |
| <a id="DebianToolsInfo-distribution"></a>distribution |  mkosi distribution name, `debian`.    |
| <a id="DebianToolsInfo-extractor"></a>extractor |  Shared strict extraction implementation.    |
| <a id="DebianToolsInfo-format_version"></a>format_version |  Toolchain contract version.    |
| <a id="DebianToolsInfo-launcher"></a>launcher |  FilesToRunProvider for the root-isolated executable launcher.    |
| <a id="DebianToolsInfo-launcher_script"></a>launcher_script |  Click launcher implementation source retained for compatibility.    |
| <a id="DebianToolsInfo-lock_sha256"></a>lock_sha256 |  SHA-256 digest of the checked-in package lockfile.    |
| <a id="DebianToolsInfo-provenance"></a>provenance |  Checked-in package provenance metadata.    |
| <a id="DebianToolsInfo-python"></a>python |  Pinned static Python bootstrap interpreter.    |
| <a id="DebianToolsInfo-python_files_to_run"></a>python_files_to_run |  FilesToRunProvider for the static interpreter.    |
| <a id="DebianToolsInfo-python_version"></a>python_version |  Pinned static Python bootstrap version.    |
| <a id="DebianToolsInfo-release"></a>release |  Numeric Debian release, such as `13`.    |
| <a id="DebianToolsInfo-required_components"></a>required_components |  Initial tracer-required component names.    |
| <a id="DebianToolsInfo-snapshot"></a>snapshot |  Pinned snapshot identifier.    |
| <a id="DebianToolsInfo-snapshot_url"></a>snapshot_url |  Pinned snapshot URL.    |
| <a id="DebianToolsInfo-tree"></a>tree |  Flattened tar archive containing the installed package tree.    |
| <a id="DebianToolsInfo-tree_files_to_run"></a>tree_files_to_run |  FilesToRunProvider preserving tree mappings.    |
| <a id="DebianToolsInfo-tree_root"></a>tree_root |  Extracted Debian tools TreeArtifact.    |
| <a id="DebianToolsInfo-tree_runfiles"></a>tree_runfiles |  Runfiles for the package tree.    |
| <a id="DebianToolsInfo-user_mode_emulators"></a>user_mode_emulators |  Dict from a foreign Debian architecture, such as `arm64`, to the static user-mode emulator that runs programs of that architecture on the execution platform.    |


<a id="InstallerAddonInfo"></a>

## InstallerAddonInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "InstallerAddonInfo")

InstallerAddonInfo(<a href="#InstallerAddonInfo-architecture">architecture</a>, <a href="#InstallerAddonInfo-cmdline">cmdline</a>, <a href="#InstallerAddonInfo-erase_target">erase_target</a>, <a href="#InstallerAddonInfo-esp_path">esp_path</a>, <a href="#InstallerAddonInfo-format_version">format_version</a>, <a href="#InstallerAddonInfo-unsigned_binary">unsigned_binary</a>)
</pre>

An unsigned systemd-stub addon from installer_addon that boots a release in install mode.

Sign it with secure_boot_signing_request and secure_boot_import_response, or pass it to installer_medium unsigned.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="InstallerAddonInfo-architecture"></a>architecture |  Debian architecture of the UKIs that the addon applies to, currently always `amd64`.    |
| <a id="InstallerAddonInfo-cmdline"></a>cmdline |  The kernel command line that the addon appends to the UKI's own.    |
| <a id="InstallerAddonInfo-erase_target"></a>erase_target |  Whether the installer may erase a target disk that is not empty.    |
| <a id="InstallerAddonInfo-esp_path"></a>esp_path |  The ESP path at which installer_medium places the addon, `loader/addons/rules-mkosi-install.addon.efi`.    |
| <a id="InstallerAddonInfo-format_version"></a>format_version |  Contract version, currently mkosi-installer-addon-v1.    |
| <a id="InstallerAddonInfo-unsigned_binary"></a>unsigned_binary |  The unsigned addon PE/COFF binary, with a `.cmdline` section and no kernel.    |


<a id="InstallerMediumInfo"></a>

## InstallerMediumInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "InstallerMediumInfo")

InstallerMediumInfo(<a href="#InstallerMediumInfo-addon">addon</a>, <a href="#InstallerMediumInfo-architecture">architecture</a>, <a href="#InstallerMediumInfo-format_version">format_version</a>, <a href="#InstallerMediumInfo-image">image</a>, <a href="#InstallerMediumInfo-installer_config">installer_config</a>,
                    <a href="#InstallerMediumInfo-partition_metadata">partition_metadata</a>, <a href="#InstallerMediumInfo-raw_image">raw_image</a>)
</pre>

An installation medium from installer_medium.

It is not an MkosiImageInfo, so a medium cannot be passed where a release image is expected.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="InstallerMediumInfo-addon"></a>addon |  The install-mode addon that the medium's ESP holds at `loader/addons/rules-mkosi-install.addon.efi`: the installer_addon's unsigned binary, or the signed binary of secure_boot_import_response.    |
| <a id="InstallerMediumInfo-architecture"></a>architecture |  Debian architecture of the release, such as `amd64`.    |
| <a id="InstallerMediumInfo-format_version"></a>format_version |  Contract version, currently mkosi-installer-medium-v1.    |
| <a id="InstallerMediumInfo-image"></a>image |  MkosiImageInfo of the release image that the medium installs: the mkosi_image, or the secure_boot_signed_image of it whose ESP, keys and signed binaries the target gets.    |
| <a id="InstallerMediumInfo-installer_config"></a>installer_config |  The target disk selector that the medium's ESP holds at `rules-mkosi/installer.conf`: comment lines starting with `#`, and one `TargetDevpath=<glob>` line per target_devpaths pattern, in their order.    |
| <a id="InstallerMediumInfo-partition_metadata"></a>partition_metadata |  Validated, normalized GPT partition layout JSON of the medium, schema mkosi-partition-metadata-v1: the release image's partitions followed by the pristine ESP.    |
| <a id="InstallerMediumInfo-raw_image"></a>raw_image |  The medium's raw disk image, for `dd` or `mkosi burn`.    |


<a id="ManagedPythonTestInfo"></a>

## ManagedPythonTestInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "ManagedPythonTestInfo")

ManagedPythonTestInfo(<a href="#ManagedPythonTestInfo-source">source</a>, <a href="#ManagedPythonTestInfo-timeout">timeout</a>)
</pre>

Managed interpreter test launcher contract.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="ManagedPythonTestInfo-source"></a>source |  The Python script File that the test runs.    |
| <a id="ManagedPythonTestInfo-timeout"></a>timeout |  Bazel timeout category of the test.    |


<a id="MkosiBaseInfo"></a>

## MkosiBaseInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "MkosiBaseInfo")

MkosiBaseInfo(<a href="#MkosiBaseInfo-debian_snapshot">debian_snapshot</a>, <a href="#MkosiBaseInfo-extra_packages_metadata">extra_packages_metadata</a>, <a href="#MkosiBaseInfo-format_version">format_version</a>, <a href="#MkosiBaseInfo-initrd">initrd</a>, <a href="#MkosiBaseInfo-release_seed">release_seed</a>,
              <a href="#MkosiBaseInfo-release_source_date_epoch">release_source_date_epoch</a>, <a href="#MkosiBaseInfo-root_tree">root_tree</a>)
</pre>

Version-independent root and initrd of a release image, built by mkosi_base.

mkosi_image(base = ...) finalizes it for one image version.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="MkosiBaseInfo-debian_snapshot"></a>debian_snapshot |  DebianSnapshotInfo of the packages in root_tree and initrd.    |
| <a id="MkosiBaseInfo-extra_packages_metadata"></a>extra_packages_metadata |  JSON metadata of the extra_packages installed into root_tree and initrd, or None; see MkosiImageInfo.extra_packages_metadata.    |
| <a id="MkosiBaseInfo-format_version"></a>format_version |  Contract version, currently mkosi-base-v1.    |
| <a id="MkosiBaseInfo-initrd"></a>initrd |  mkosi's default initrd for root_tree, used as mkosi Initrds=.    |
| <a id="MkosiBaseInfo-release_seed"></a>release_seed |  Seed= UUID shared by the base and its finalization.    |
| <a id="MkosiBaseInfo-release_source_date_epoch"></a>release_source_date_epoch |  SourceDateEpoch= shared by the base and its finalization.    |
| <a id="MkosiBaseInfo-root_tree"></a>root_tree |  Reproducible tar archive of the installed root, used as mkosi BaseTrees=.    |


<a id="MkosiConfigTreeInfo"></a>

## MkosiConfigTreeInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "MkosiConfigTreeInfo")

MkosiConfigTreeInfo(<a href="#MkosiConfigTreeInfo-executable_paths">executable_paths</a>, <a href="#MkosiConfigTreeInfo-is_generated">is_generated</a>, <a href="#MkosiConfigTreeInfo-tree">tree</a>)
</pre>

An mkosi configuration directory.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="MkosiConfigTreeInfo-executable_paths"></a>executable_paths |  Relative paths that must keep their executable mode.    |
| <a id="MkosiConfigTreeInfo-is_generated"></a>is_generated |  Whether the tree is a generated TreeArtifact.    |
| <a id="MkosiConfigTreeInfo-tree"></a>tree |  The configuration directory artifact.    |


<a id="MkosiImageInfo"></a>

## MkosiImageInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "MkosiImageInfo")

MkosiImageInfo(<a href="#MkosiImageInfo-architecture">architecture</a>, <a href="#MkosiImageInfo-build_metadata">build_metadata</a>, <a href="#MkosiImageInfo-extra_packages_metadata">extra_packages_metadata</a>, <a href="#MkosiImageInfo-firmware">firmware</a>, <a href="#MkosiImageInfo-format_version">format_version</a>,
               <a href="#MkosiImageInfo-image">image</a>, <a href="#MkosiImageInfo-image_id">image_id</a>, <a href="#MkosiImageInfo-image_version">image_version</a>, <a href="#MkosiImageInfo-image_version_file">image_version_file</a>, <a href="#MkosiImageInfo-input_digest">input_digest</a>, <a href="#MkosiImageInfo-manifest">manifest</a>,
               <a href="#MkosiImageInfo-partition_metadata">partition_metadata</a>, <a href="#MkosiImageInfo-raw_image">raw_image</a>, <a href="#MkosiImageInfo-root_hash">root_hash</a>, <a href="#MkosiImageInfo-root_hash_image">root_hash_image</a>, <a href="#MkosiImageInfo-root_image">root_image</a>, <a href="#MkosiImageInfo-self_installing">self_installing</a>,
               <a href="#MkosiImageInfo-uki">uki</a>, <a href="#MkosiImageInfo-uki_metadata">uki_metadata</a>, <a href="#MkosiImageInfo-verity_metadata">verity_metadata</a>, <a href="#MkosiImageInfo-version_auto_enroll_keys">version_auto_enroll_keys</a>, <a href="#MkosiImageInfo-version_inputs">version_inputs</a>,
               <a href="#MkosiImageInfo-version_signing_certificates">version_signing_certificates</a>)
</pre>

Outputs of mkosi_image.

Select artifacts through these fields rather than DefaultInfo filenames. Every artifact field is a File or None,
and DefaultInfo contains every artifact that is not None. raw_image and build_metadata are always set, release
images add partition_metadata, and UEFI release images add their UKI, split dm-verity artifacts and metadata. The
version files image_version_file and input_digest are in the image_version output group instead of DefaultInfo.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="MkosiImageInfo-architecture"></a>architecture |  Debian architecture of the image, such as `amd64` or `arm64`: that of its debian_snapshot or base, or, for a tracer image that installs packages from the network, that of the Debian tools.    |
| <a id="MkosiImageInfo-build_metadata"></a>build_metadata |  JSON build metadata, schema mkosi-image-build-metadata-v3.<br><br>It records the mode and the output roles, the snapshot and its lock digest when the image is built from debian_snapshot or base, and the seed and source date epoch of release images.    |
| <a id="MkosiImageInfo-extra_packages_metadata"></a>extra_packages_metadata |  JSON metadata of the extra_packages that the image, or the base that it finalizes, installs, or None.<br><br>Schema mkosi-extra-packages-v1: the snapshot architecture and, sorted by name, each package's name, version, architecture, size, SHA-256 and file name in the build's repository.    |
| <a id="MkosiImageInfo-firmware"></a>firmware |  Firmware tier: uefi or bios.    |
| <a id="MkosiImageInfo-format_version"></a>format_version |  Contract version, currently mkosi-image-v3.    |
| <a id="MkosiImageInfo-image"></a>image |  Deprecated alias for raw_image.    |
| <a id="MkosiImageInfo-image_id"></a>image_id |  os-release IMAGE_ID set by the rule, or None.    |
| <a id="MkosiImageInfo-image_version"></a>image_version |  os-release IMAGE_VERSION set by the rule during analysis, or None.    |
| <a id="MkosiImageInfo-image_version_file"></a>image_version_file |  File holding the os-release IMAGE_VERSION set through image_version_file or derived with image_version_from_inputs, or None.<br><br>The content is letters, digits and '.', optionally followed by one newline. At most one of image_version and image_version_file is set. It is also in the image_version output group.    |
| <a id="MkosiImageInfo-input_digest"></a>input_digest |  File with the full lowercase hex SHA-256, followed by one newline, from which image_version_from_inputs derived image_version_file, or None.<br><br>It is also in the image_version output group.    |
| <a id="MkosiImageInfo-manifest"></a>manifest |  mkosi's JSON manifest of the installed packages, including those of a finalized base, when the rule sets manifest = True, or None.    |
| <a id="MkosiImageInfo-partition_metadata"></a>partition_metadata |  Validated, normalized GPT partition layout JSON of a release image, or None.    |
| <a id="MkosiImageInfo-raw_image"></a>raw_image |  The raw disk image.    |
| <a id="MkosiImageInfo-root_hash"></a>root_hash |  File with the lowercase hex dm-verity root hash when verity = "hash", or None.    |
| <a id="MkosiImageInfo-root_hash_image"></a>root_hash_image |  Split dm-verity hash partition when verity = "hash", or None.    |
| <a id="MkosiImageInfo-root_image"></a>root_image |  Split root filesystem partition when verity = "hash", or None.    |
| <a id="MkosiImageInfo-self_installing"></a>self_installing |  Whether the image contains the installer that an installation medium of it starts, from mkosi_image's self_installing.    |
| <a id="MkosiImageInfo-uki"></a>uki |  The unsigned Unified Kernel Image when unified_kernel_image = "unsigned", or None.    |
| <a id="MkosiImageInfo-uki_metadata"></a>uki_metadata |  Normalized JSON metadata of the UKI's PE sections, UKI profiles and device trees, or None.    |
| <a id="MkosiImageInfo-verity_metadata"></a>verity_metadata |  Normalized JSON linking the root and hash partitions to root_hash, or None.    |
| <a id="MkosiImageInfo-version_auto_enroll_keys"></a>version_auto_enroll_keys |  List of the files declared in version_auto_enroll_keys, or None without image_version_from_inputs.    |
| <a id="MkosiImageInfo-version_inputs"></a>version_inputs |  List of the files declared in version_inputs, which a version derived with image_version_from_inputs covers in addition to the build, or None without image_version_from_inputs.    |
| <a id="MkosiImageInfo-version_signing_certificates"></a>version_signing_certificates |  Dict from ESP path, or the empty string for the UKI, to the certificate File declared in version_signing_certificates, or None without image_version_from_inputs.    |


<a id="MkosiQemuToolchainInfo"></a>

## MkosiQemuToolchainInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "MkosiQemuToolchainInfo")

MkosiQemuToolchainInfo(<a href="#MkosiQemuToolchainInfo-execution_cpu">execution_cpu</a>, <a href="#MkosiQemuToolchainInfo-execution_os">execution_os</a>, <a href="#MkosiQemuToolchainInfo-format_version">format_version</a>, <a href="#MkosiQemuToolchainInfo-guests">guests</a>, <a href="#MkosiQemuToolchainInfo-ovmf_code">ovmf_code</a>,
                       <a href="#MkosiQemuToolchainInfo-ovmf_code_sha256">ovmf_code_sha256</a>, <a href="#MkosiQemuToolchainInfo-ovmf_integrity">ovmf_integrity</a>, <a href="#MkosiQemuToolchainInfo-ovmf_sha256">ovmf_sha256</a>, <a href="#MkosiQemuToolchainInfo-ovmf_shell">ovmf_shell</a>, <a href="#MkosiQemuToolchainInfo-ovmf_shell_sha256">ovmf_shell_sha256</a>,
                       <a href="#MkosiQemuToolchainInfo-ovmf_source_url">ovmf_source_url</a>, <a href="#MkosiQemuToolchainInfo-ovmf_vars">ovmf_vars</a>, <a href="#MkosiQemuToolchainInfo-ovmf_vars_sha256">ovmf_vars_sha256</a>, <a href="#MkosiQemuToolchainInfo-ovmf_version">ovmf_version</a>, <a href="#MkosiQemuToolchainInfo-qemu_files_to_run">qemu_files_to_run</a>,
                       <a href="#MkosiQemuToolchainInfo-qemu_img">qemu_img</a>, <a href="#MkosiQemuToolchainInfo-qemu_integrity">qemu_integrity</a>, <a href="#MkosiQemuToolchainInfo-qemu_runfiles">qemu_runfiles</a>, <a href="#MkosiQemuToolchainInfo-qemu_sha256">qemu_sha256</a>, <a href="#MkosiQemuToolchainInfo-qemu_source_url">qemu_source_url</a>,
                       <a href="#MkosiQemuToolchainInfo-qemu_system">qemu_system</a>, <a href="#MkosiQemuToolchainInfo-qemu_version">qemu_version</a>, <a href="#MkosiQemuToolchainInfo-seabios">seabios</a>, <a href="#MkosiQemuToolchainInfo-seabios_sha256">seabios_sha256</a>, <a href="#MkosiQemuToolchainInfo-seabios_version">seabios_version</a>,
                       <a href="#MkosiQemuToolchainInfo-system_data_anchor">system_data_anchor</a>, <a href="#MkosiQemuToolchainInfo-system_data_files">system_data_files</a>)
</pre>

Information used by tests to execute QEMU with OVMF.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="MkosiQemuToolchainInfo-execution_cpu"></a>execution_cpu |  Execution CPU constraint.    |
| <a id="MkosiQemuToolchainInfo-execution_os"></a>execution_os |  Execution operating system constraint.    |
| <a id="MkosiQemuToolchainInfo-format_version"></a>format_version |  String identifying the toolchain output contract.    |
| <a id="MkosiQemuToolchainInfo-guests"></a>guests |  Dict from the Debian architecture of a guest image, `amd64` or `arm64`, to a struct with the QEMU system emulator that boots it (`qemu_system`, `qemu_files_to_run`, `qemu_runfiles`, `qemu_source_url`, `qemu_sha256`), its UEFI firmware (`firmware_code`, `firmware_vars`, `firmware_code_sha256`, `firmware_vars_sha256`), and the QEMU arguments of its machine: `machine`, `memory`, `cpu_args`, `serial_args` (to attach the character device `serial0` as the first serial port), and `native`, whether KVM can run it on the execution platform. The other fields describe the amd64 guest.    |
| <a id="MkosiQemuToolchainInfo-ovmf_code"></a>ovmf_code |  OVMF_CODE firmware artifact.    |
| <a id="MkosiQemuToolchainInfo-ovmf_code_sha256"></a>ovmf_code_sha256 |  SHA-256 hash of OVMF_CODE.fd.    |
| <a id="MkosiQemuToolchainInfo-ovmf_integrity"></a>ovmf_integrity |  SRI integrity string of the OVMF artifact.    |
| <a id="MkosiQemuToolchainInfo-ovmf_sha256"></a>ovmf_sha256 |  SHA-256 integrity hash of the OVMF artifact.    |
| <a id="MkosiQemuToolchainInfo-ovmf_shell"></a>ovmf_shell |  UEFI shell executable used for readiness.    |
| <a id="MkosiQemuToolchainInfo-ovmf_shell_sha256"></a>ovmf_shell_sha256 |  SHA-256 hash of shell.efi.    |
| <a id="MkosiQemuToolchainInfo-ovmf_source_url"></a>ovmf_source_url |  Immutable OVMF artifact URL.    |
| <a id="MkosiQemuToolchainInfo-ovmf_vars"></a>ovmf_vars |  OVMF_VARS firmware artifact.    |
| <a id="MkosiQemuToolchainInfo-ovmf_vars_sha256"></a>ovmf_vars_sha256 |  SHA-256 hash of OVMF_VARS.fd.    |
| <a id="MkosiQemuToolchainInfo-ovmf_version"></a>ovmf_version |  Pinned OVMF release version.    |
| <a id="MkosiQemuToolchainInfo-qemu_files_to_run"></a>qemu_files_to_run |  FilesToRunProvider for the QEMU executable.    |
| <a id="MkosiQemuToolchainInfo-qemu_img"></a>qemu_img |  The qemu-img executable.    |
| <a id="MkosiQemuToolchainInfo-qemu_integrity"></a>qemu_integrity |  SRI integrity string of the QEMU system artifact.    |
| <a id="MkosiQemuToolchainInfo-qemu_runfiles"></a>qemu_runfiles |  Runfiles needed by the QEMU executable.    |
| <a id="MkosiQemuToolchainInfo-qemu_sha256"></a>qemu_sha256 |  SHA-256 integrity hash of the QEMU system artifact.    |
| <a id="MkosiQemuToolchainInfo-qemu_source_url"></a>qemu_source_url |  Immutable QEMU artifact URL.    |
| <a id="MkosiQemuToolchainInfo-qemu_system"></a>qemu_system |  The QEMU system executable.    |
| <a id="MkosiQemuToolchainInfo-qemu_version"></a>qemu_version |  Pinned QEMU prebuilt release version.    |
| <a id="MkosiQemuToolchainInfo-seabios"></a>seabios |  SeaBIOS x86 firmware artifact.    |
| <a id="MkosiQemuToolchainInfo-seabios_sha256"></a>seabios_sha256 |  SHA-256 hash of the SeaBIOS artifact.    |
| <a id="MkosiQemuToolchainInfo-seabios_version"></a>seabios_version |  Pinned SeaBIOS build identifier.    |
| <a id="MkosiQemuToolchainInfo-system_data_anchor"></a>system_data_anchor |  The QEMU share/qemu data directory.    |
| <a id="MkosiQemuToolchainInfo-system_data_files"></a>system_data_files |  Files in the QEMU data directory.    |


<a id="MkosiRootfsPayloadInfo"></a>

## MkosiRootfsPayloadInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "MkosiRootfsPayloadInfo")

MkosiRootfsPayloadInfo(<a href="#MkosiRootfsPayloadInfo-artifact">artifact</a>, <a href="#MkosiRootfsPayloadInfo-destination">destination</a>, <a href="#MkosiRootfsPayloadInfo-executable_paths">executable_paths</a>, <a href="#MkosiRootfsPayloadInfo-is_generated">is_generated</a>, <a href="#MkosiRootfsPayloadInfo-is_tree">is_tree</a>)
</pre>

A file or directory installed at an absolute destination in the image root.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="MkosiRootfsPayloadInfo-artifact"></a>artifact |  The file or directory artifact.    |
| <a id="MkosiRootfsPayloadInfo-destination"></a>destination |  Normalized absolute destination in the image root.    |
| <a id="MkosiRootfsPayloadInfo-executable_paths"></a>executable_paths |  Relative paths in a directory, or [''] for a file, that must be executable.    |
| <a id="MkosiRootfsPayloadInfo-is_generated"></a>is_generated |  Whether artifact is generated rather than a source artifact.    |
| <a id="MkosiRootfsPayloadInfo-is_tree"></a>is_tree |  Whether artifact is a directory whose contents are installed at destination.    |


<a id="MkosiSourceTreeInfo"></a>

## MkosiSourceTreeInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "MkosiSourceTreeInfo")

MkosiSourceTreeInfo(<a href="#MkosiSourceTreeInfo-executable_paths">executable_paths</a>, <a href="#MkosiSourceTreeInfo-is_generated">is_generated</a>, <a href="#MkosiSourceTreeInfo-tree">tree</a>)
</pre>

A directory mounted for mkosi BuildSources=.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="MkosiSourceTreeInfo-executable_paths"></a>executable_paths |  Relative paths that must keep their executable mode.    |
| <a id="MkosiSourceTreeInfo-is_generated"></a>is_generated |  Whether the tree is a generated TreeArtifact.    |
| <a id="MkosiSourceTreeInfo-tree"></a>tree |  The source directory artifact.    |


<a id="MkosiToolchainInfo"></a>

## MkosiToolchainInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "MkosiToolchainInfo")

MkosiToolchainInfo(<a href="#MkosiToolchainInfo-executable">executable</a>, <a href="#MkosiToolchainInfo-files_to_run">files_to_run</a>, <a href="#MkosiToolchainInfo-format_version">format_version</a>, <a href="#MkosiToolchainInfo-integrity">integrity</a>, <a href="#MkosiToolchainInfo-name">name</a>, <a href="#MkosiToolchainInfo-pefile">pefile</a>, <a href="#MkosiToolchainInfo-python">python</a>,
                   <a href="#MkosiToolchainInfo-python_files_to_run">python_files_to_run</a>, <a href="#MkosiToolchainInfo-python_runtime_files">python_runtime_files</a>, <a href="#MkosiToolchainInfo-python_version">python_version</a>,
                   <a href="#MkosiToolchainInfo-resolved_python_interpreter">resolved_python_interpreter</a>, <a href="#MkosiToolchainInfo-resolved_python_version">resolved_python_version</a>, <a href="#MkosiToolchainInfo-runfiles">runfiles</a>, <a href="#MkosiToolchainInfo-runfiles_files">runfiles_files</a>,
                   <a href="#MkosiToolchainInfo-script">script</a>, <a href="#MkosiToolchainInfo-source_sha256">source_sha256</a>, <a href="#MkosiToolchainInfo-source_url">source_url</a>, <a href="#MkosiToolchainInfo-version">version</a>)
</pre>

Information used to execute an mkosi image build.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="MkosiToolchainInfo-executable"></a>executable |  The Bazel-managed Python executable used to run mkosi.    |
| <a id="MkosiToolchainInfo-files_to_run"></a>files_to_run |  Compatibility alias for the managed Python FilesToRunProvider.    |
| <a id="MkosiToolchainInfo-format_version"></a>format_version |  String identifying the toolchain output contract.    |
| <a id="MkosiToolchainInfo-integrity"></a>integrity |  SRI integrity string for the mkosi source archive.    |
| <a id="MkosiToolchainInfo-name"></a>name |  Logical name of the selected toolchain.    |
| <a id="MkosiToolchainInfo-pefile"></a>pefile |  The pinned pefile module used by mkosi.    |
| <a id="MkosiToolchainInfo-python"></a>python |  The Bazel-managed Python executable used to run mkosi.    |
| <a id="MkosiToolchainInfo-python_files_to_run"></a>python_files_to_run |  FilesToRunProvider for the managed Python executable.    |
| <a id="MkosiToolchainInfo-python_runtime_files"></a>python_runtime_files |  Complete files from the managed Python runtime.    |
| <a id="MkosiToolchainInfo-python_version"></a>python_version |  Required Bazel-managed Python major/minor line.    |
| <a id="MkosiToolchainInfo-resolved_python_interpreter"></a>resolved_python_interpreter |  Original interpreter selected by Python toolchain resolution.    |
| <a id="MkosiToolchainInfo-resolved_python_version"></a>resolved_python_version |  Concrete version supplied by the selected Python toolchain.    |
| <a id="MkosiToolchainInfo-runfiles"></a>runfiles |  Runfiles object preserving mappings for mkosi and its dependencies.    |
| <a id="MkosiToolchainInfo-runfiles_files"></a>runfiles_files |  Complete mkosi source and dependency runfiles.    |
| <a id="MkosiToolchainInfo-script"></a>script |  The exact mkosi Python entrypoint script.    |
| <a id="MkosiToolchainInfo-source_sha256"></a>source_sha256 |  SHA-256 integrity hash of the mkosi source archive.    |
| <a id="MkosiToolchainInfo-source_url"></a>source_url |  Immutable URL used to fetch the mkosi source.    |
| <a id="MkosiToolchainInfo-version"></a>version |  Pinned mkosi version.    |


<a id="QemuBootConfigInfo"></a>

## QemuBootConfigInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "QemuBootConfigInfo")

QemuBootConfigInfo(<a href="#QemuBootConfigInfo-boot_timeout_seconds">boot_timeout_seconds</a>, <a href="#QemuBootConfigInfo-cleanup_margin_seconds">cleanup_margin_seconds</a>, <a href="#QemuBootConfigInfo-qmp_initialization_timeout_seconds">qmp_initialization_timeout_seconds</a>,
                   <a href="#QemuBootConfigInfo-shutdown_timeout_seconds">shutdown_timeout_seconds</a>, <a href="#QemuBootConfigInfo-test_timeout">test_timeout</a>)
</pre>

Validated lifecycle deadlines of a QEMU boot test configuration.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="QemuBootConfigInfo-boot_timeout_seconds"></a>boot_timeout_seconds |  Deadline for the readiness marker.    |
| <a id="QemuBootConfigInfo-cleanup_margin_seconds"></a>cleanup_margin_seconds |  Time reserved within the test timeout for cleanup.    |
| <a id="QemuBootConfigInfo-qmp_initialization_timeout_seconds"></a>qmp_initialization_timeout_seconds |  Deadline for QMP to become ready.    |
| <a id="QemuBootConfigInfo-shutdown_timeout_seconds"></a>shutdown_timeout_seconds |  Deadline for the clean shutdown.    |
| <a id="QemuBootConfigInfo-test_timeout"></a>test_timeout |  Bazel test timeout category.    |


<a id="QemuOvmfBootConfigInfo"></a>

## QemuOvmfBootConfigInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "QemuOvmfBootConfigInfo")

QemuOvmfBootConfigInfo(<a href="#QemuOvmfBootConfigInfo-boot_timeout_seconds">boot_timeout_seconds</a>, <a href="#QemuOvmfBootConfigInfo-cleanup_margin_seconds">cleanup_margin_seconds</a>,
                       <a href="#QemuOvmfBootConfigInfo-qmp_initialization_timeout_seconds">qmp_initialization_timeout_seconds</a>, <a href="#QemuOvmfBootConfigInfo-shutdown_timeout_seconds">shutdown_timeout_seconds</a>, <a href="#QemuOvmfBootConfigInfo-test_timeout">test_timeout</a>)
</pre>

Validated lifecycle deadlines of a QEMU boot test configuration.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="QemuOvmfBootConfigInfo-boot_timeout_seconds"></a>boot_timeout_seconds |  Deadline for the readiness marker.    |
| <a id="QemuOvmfBootConfigInfo-cleanup_margin_seconds"></a>cleanup_margin_seconds |  Time reserved within the test timeout for cleanup.    |
| <a id="QemuOvmfBootConfigInfo-qmp_initialization_timeout_seconds"></a>qmp_initialization_timeout_seconds |  Deadline for QMP to become ready.    |
| <a id="QemuOvmfBootConfigInfo-shutdown_timeout_seconds"></a>shutdown_timeout_seconds |  Deadline for the clean shutdown.    |
| <a id="QemuOvmfBootConfigInfo-test_timeout"></a>test_timeout |  Bazel test timeout category.    |


<a id="SecureBootEphemeralTestFixtureInfo"></a>

## SecureBootEphemeralTestFixtureInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "SecureBootEphemeralTestFixtureInfo")

SecureBootEphemeralTestFixtureInfo(<a href="#SecureBootEphemeralTestFixtureInfo-auto_enroll_keys">auto_enroll_keys</a>, <a href="#SecureBootEphemeralTestFixtureInfo-certificate">certificate</a>, <a href="#SecureBootEphemeralTestFixtureInfo-execution_requirements">execution_requirements</a>,
                                   <a href="#SecureBootEphemeralTestFixtureInfo-signed_binaries">signed_binaries</a>)
</pre>

Public outputs from one action-private ephemeral signing operation.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="SecureBootEphemeralTestFixtureInfo-auto_enroll_keys"></a>auto_enroll_keys |  PK.auth (self-signed), KEK.auth (signed by PK) and db.auth (signed by KEK) of the keys.    |
| <a id="SecureBootEphemeralTestFixtureInfo-certificate"></a>certificate |  Ephemeral public certificate.    |
| <a id="SecureBootEphemeralTestFixtureInfo-execution_requirements"></a>execution_requirements |  No-remote, no-cache action policy.    |
| <a id="SecureBootEphemeralTestFixtureInfo-signed_binaries"></a>signed_binaries |  Authenticode-signed test binaries, one per requested UKI and ESP file.    |


<a id="SecureBootSignedBinaryInfo"></a>

## SecureBootSignedBinaryInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "SecureBootSignedBinaryInfo")

SecureBootSignedBinaryInfo(<a href="#SecureBootSignedBinaryInfo-certificate">certificate</a>, <a href="#SecureBootSignedBinaryInfo-certificate_source">certificate_source</a>, <a href="#SecureBootSignedBinaryInfo-esp_path">esp_path</a>, <a href="#SecureBootSignedBinaryInfo-format_version">format_version</a>, <a href="#SecureBootSignedBinaryInfo-request">request</a>,
                           <a href="#SecureBootSignedBinaryInfo-signed_binary">signed_binary</a>, <a href="#SecureBootSignedBinaryInfo-verification_metadata">verification_metadata</a>)
</pre>

Authenticode-verified, firmware-consumable PE/COFF binary: a UKI or a boot binary from an image's ESP.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="SecureBootSignedBinaryInfo-certificate"></a>certificate |  DER certificate that signed the binary.    |
| <a id="SecureBootSignedBinaryInfo-certificate_source"></a>certificate_source |  The certificate file given to secure_boot_signing_request, which version_signing_certificates of an image deriving its version must declare, or a private marker for a secure_boot_ephemeral_test_fixture.    |
| <a id="SecureBootSignedBinaryInfo-esp_path"></a>esp_path |  ESP path of the binary, or the empty string for a UKI.    |
| <a id="SecureBootSignedBinaryInfo-format_version"></a>format_version |  Provider schema, mkosi-secure-boot-signed-binary-v3.    |
| <a id="SecureBootSignedBinaryInfo-request"></a>request |  Verified request.    |
| <a id="SecureBootSignedBinaryInfo-signed_binary"></a>signed_binary |  Verified signed PE/COFF binary.    |
| <a id="SecureBootSignedBinaryInfo-verification_metadata"></a>verification_metadata |  Verification and equivalence metadata.    |


<a id="SecureBootSigningRequestInfo"></a>

## SecureBootSigningRequestInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "SecureBootSigningRequestInfo")

SecureBootSigningRequestInfo(<a href="#SecureBootSigningRequestInfo-certificate">certificate</a>, <a href="#SecureBootSigningRequestInfo-certificate_source">certificate_source</a>, <a href="#SecureBootSigningRequestInfo-esp_path">esp_path</a>, <a href="#SecureBootSigningRequestInfo-format_version">format_version</a>, <a href="#SecureBootSigningRequestInfo-request">request</a>,
                             <a href="#SecureBootSigningRequestInfo-request_digest">request_digest</a>, <a href="#SecureBootSigningRequestInfo-signature_algorithm">signature_algorithm</a>, <a href="#SecureBootSigningRequestInfo-unsigned_binary">unsigned_binary</a>)
</pre>

Typed immutable request for an external Secure Boot signer.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="SecureBootSigningRequestInfo-certificate"></a>certificate |  Expected public signer certificate.    |
| <a id="SecureBootSigningRequestInfo-certificate_source"></a>certificate_source |  The certificate file given to the request, which version_signing_certificates of an image deriving its version must declare, or a private marker for a secure_boot_ephemeral_test_fixture.    |
| <a id="SecureBootSigningRequestInfo-esp_path"></a>esp_path |  ESP path of the requested binary, or the empty string for the image's UKI.    |
| <a id="SecureBootSigningRequestInfo-format_version"></a>format_version |  Request schema, mkosi-secure-boot-signing-request-v3.    |
| <a id="SecureBootSigningRequestInfo-request"></a>request |  Canonical JSON request.    |
| <a id="SecureBootSigningRequestInfo-request_digest"></a>request_digest |  Canonical request SHA-256.    |
| <a id="SecureBootSigningRequestInfo-signature_algorithm"></a>signature_algorithm |  Required embedded Authenticode algorithm.    |
| <a id="SecureBootSigningRequestInfo-unsigned_binary"></a>unsigned_binary |  Exact unsigned PE/COFF binary bound by the request.    |


<a id="SysupdateEphemeralTestFixtureInfo"></a>

## SysupdateEphemeralTestFixtureInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "SysupdateEphemeralTestFixtureInfo")

SysupdateEphemeralTestFixtureInfo(<a href="#SysupdateEphemeralTestFixtureInfo-execution_requirements">execution_requirements</a>, <a href="#SysupdateEphemeralTestFixtureInfo-keyring">keyring</a>, <a href="#SysupdateEphemeralTestFixtureInfo-public_key">public_key</a>, <a href="#SysupdateEphemeralTestFixtureInfo-signatures">signatures</a>)
</pre>

Public outputs from one action-private ephemeral OpenPGP signing operation.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="SysupdateEphemeralTestFixtureInfo-execution_requirements"></a>execution_requirements |  No-remote, no-cache action policy.    |
| <a id="SysupdateEphemeralTestFixtureInfo-keyring"></a>keyring |  Directory holding the certificate as import-pubring.gpg, for a guest's systemd keyring.    |
| <a id="SysupdateEphemeralTestFixtureInfo-public_key"></a>public_key |  Binary OpenPGP certificate of the ephemeral key.    |
| <a id="SysupdateEphemeralTestFixtureInfo-signatures"></a>signatures |  Detached signatures of the payloads' SHA256SUMS.    |


<a id="SysupdatePayloadInfo"></a>

## SysupdatePayloadInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "SysupdatePayloadInfo")

SysupdatePayloadInfo(<a href="#SysupdatePayloadInfo-directory">directory</a>, <a href="#SysupdatePayloadInfo-image_id">image_id</a>, <a href="#SysupdatePayloadInfo-image_version">image_version</a>, <a href="#SysupdatePayloadInfo-image_version_file">image_version_file</a>, <a href="#SysupdatePayloadInfo-signature">signature</a>)
</pre>

A directory of versioned update artifacts accepted by sysupdate_transfers definitions.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="SysupdatePayloadInfo-directory"></a>directory |  TreeArtifact with the root, verity and UKI artifacts plus SHA256SUMS.    |
| <a id="SysupdatePayloadInfo-image_id"></a>image_id |  os-release IMAGE_ID of the payload.    |
| <a id="SysupdatePayloadInfo-image_version"></a>image_version |  os-release IMAGE_VERSION string of the payload when known during analysis, or None.    |
| <a id="SysupdatePayloadInfo-image_version_file"></a>image_version_file |  File holding the payload's os-release IMAGE_VERSION when the image selected it through mkosi_image.image_version_file, or None. Exactly one of image_version and image_version_file is set.    |
| <a id="SysupdatePayloadInfo-signature"></a>signature |  Verified detached OpenPGP signature of the directory's SHA256SUMS, to publish as SHA256SUMS.gpg next to it, from sysupdate_import_signature; None for an unsigned payload.    |


<a id="SysupdateSigningRequestInfo"></a>

## SysupdateSigningRequestInfo

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "SysupdateSigningRequestInfo")

SysupdateSigningRequestInfo(<a href="#SysupdateSigningRequestInfo-format_version">format_version</a>, <a href="#SysupdateSigningRequestInfo-manifest">manifest</a>, <a href="#SysupdateSigningRequestInfo-payload">payload</a>, <a href="#SysupdateSigningRequestInfo-public_key">public_key</a>, <a href="#SysupdateSigningRequestInfo-request">request</a>)
</pre>

Request for an external signer to sign the SHA256SUMS manifest of a sysupdate payload.

**FIELDS**

| Name  | Description |
| :------------- | :------------- |
| <a id="SysupdateSigningRequestInfo-format_version"></a>format_version |  Request schema, mkosi-sysupdate-signing-request-v1.    |
| <a id="SysupdateSigningRequestInfo-manifest"></a>manifest |  Exact SHA256SUMS to sign.    |
| <a id="SysupdateSigningRequestInfo-payload"></a>payload |  SysupdatePayloadInfo of the unsigned payload.    |
| <a id="SysupdateSigningRequestInfo-public_key"></a>public_key |  Expected signer certificate as a binary OpenPGP transferable public key.    |
| <a id="SysupdateSigningRequestInfo-request"></a>request |  JSON request binding the manifest digest to the signer fingerprint.    |


<a id="debian_lock"></a>

## debian_lock

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "debian_lock")

debian_lock(<a href="#debian_lock-name">name</a>, <a href="#debian_lock-spec">spec</a>, <a href="#debian_lock-lock">lock</a>, <a href="#debian_lock-tags">tags</a>, <a href="#debian_lock-visibility">visibility</a>)
</pre>

Declares `<name>.update`, which regenerates `lock` from `spec`, and `<name>_test`, which fails when it is stale.

`bazel run :<name>.update` resolves `spec` with network access and rewrites `lock` in the source tree; further
arguments such as `--release` reach the generator. `<name>_test` runs offline and fails unless `lock` records
the SHA-256 of the normalized `spec`, so any change to the snapshot, components, or packages needs an update.


**PARAMETERS**


| Name  | Description | Default Value |
| :------------- | :------------- | :------------- |
| <a id="debian_lock-name"></a>name |  Prefix of the generated targets.   |  none |
| <a id="debian_lock-spec"></a>spec |  Debian package specification JSON in the main repository.   |  none |
| <a id="debian_lock-lock"></a>lock |  Lock JSON in the main repository; it need not exist before the first update.   |  none |
| <a id="debian_lock-tags"></a>tags |  Tags of both targets.   |  `[]` |
| <a id="debian_lock-visibility"></a>visibility |  Visibility of both targets.   |  `None` |


<a id="managed_python_test"></a>

## managed_python_test

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "managed_python_test")

managed_python_test(<a href="#managed_python_test-name">name</a>, <a href="#managed_python_test-src">src</a>, <a href="#managed_python_test-args">args</a>, <a href="#managed_python_test-data">data</a>, <a href="#managed_python_test-timeout">timeout</a>, <a href="#managed_python_test-tags">tags</a>, <a href="#managed_python_test-kwargs">**kwargs</a>)
</pre>

Tests the Python script src with rules_mkosi's managed interpreter, independent of the consumer's Python.

**PARAMETERS**


| Name  | Description | Default Value |
| :------------- | :------------- | :------------- |
| <a id="managed_python_test-name"></a>name |  Test name.   |  none |
| <a id="managed_python_test-src"></a>src |  Python script to run.   |  none |
| <a id="managed_python_test-args"></a>args |  Arguments passed to src.   |  `[]` |
| <a id="managed_python_test-data"></a>data |  Files available to the test at run time.   |  `[]` |
| <a id="managed_python_test-timeout"></a>timeout |  Bazel test timeout category.   |  `"moderate"` |
| <a id="managed_python_test-tags"></a>tags |  Test tags.   |  `[]` |
| <a id="managed_python_test-kwargs"></a>kwargs |  Common attributes of the test, such as testonly or visibility.   |  none |


<a id="qemu_ovmf_boot_test"></a>

## qemu_ovmf_boot_test

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "qemu_ovmf_boot_test")

qemu_ovmf_boot_test(<a href="#qemu_ovmf_boot_test-name">name</a>, <a href="#qemu_ovmf_boot_test-image">image</a>, <a href="#qemu_ovmf_boot_test-secure_boot">secure_boot</a>, <a href="#qemu_ovmf_boot_test-timeout">timeout</a>, <a href="#qemu_ovmf_boot_test-tags">tags</a>, <a href="#qemu_ovmf_boot_test-kwargs">**kwargs</a>)
</pre>

Boots an image with OVMF and checks its serial lifecycle markers.

The test waits for readiness_marker on the serial console and then for the guest to power off by itself.
Multi-boot lifecycles, such as an A/B update followed by a reboot, set allow_reboot so that one QEMU process keeps
the image snapshot and the firmware variables across guest reboots and list their ordered checkpoints in
progress_markers; read_only_shares (virtio-9p) and http_shares (HTTP) expose update payloads to the guest.
Firmware, serial, QEMU, and boot-evidence logs are written to the test's undeclared outputs.


**PARAMETERS**


| Name  | Description | Default Value |
| :------------- | :------------- | :------------- |
| <a id="qemu_ovmf_boot_test-name"></a>name |  Name of the test. The configuration target is `<name>_config`.   |  none |
| <a id="qemu_ovmf_boot_test-image"></a>image |  mkosi_image or installer_medium to boot.   |  none |
| <a id="qemu_ovmf_boot_test-secure_boot"></a>secure_boot |  Boot Debian's Secure Boot capable OVMF in Setup Mode instead of the toolchain's OVMF; see docs/secure-boot.md.   |  `False` |
| <a id="qemu_ovmf_boot_test-timeout"></a>timeout |  Bazel timeout category of the test, passed to the configuration as test_timeout.   |  `"moderate"` |
| <a id="qemu_ovmf_boot_test-tags"></a>tags |  Tags of the test.   |  `[]` |
| <a id="qemu_ovmf_boot_test-kwargs"></a>kwargs |  Further attributes of qemu_ovmf_boot_config, such as readiness_marker or credentials. `testonly` applies to the test; `visibility`, `target_compatible_with`, and `exec_compatible_with` apply to the test and its configuration. The configuration is always testonly, so the image may be testonly, for example when it is signed by a secure_boot_ephemeral_test_fixture.   |  none |


<a id="qemu_ovmf_install_test"></a>

## qemu_ovmf_install_test

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "qemu_ovmf_install_test")

qemu_ovmf_install_test(<a href="#qemu_ovmf_install_test-name">name</a>, <a href="#qemu_ovmf_install_test-medium">medium</a>, <a href="#qemu_ovmf_install_test-target_disks">target_disks</a>, <a href="#qemu_ovmf_install_test-timeout">timeout</a>, <a href="#qemu_ovmf_install_test-tags">tags</a>, <a href="#qemu_ovmf_install_test-kwargs">**kwargs</a>)
</pre>

Boots an installation medium as a USB drive with target disks, checks what it installs, and boots the result.

The medium's boot runs the installer of the self-installing release without Secure Boot, unattended or with the
answers of expect_prompt typed into the serial console when it asks for the target disk: it must install onto
expected_target, or stop with expected_failure. The test then checks the target disks and the medium
on the host, and boots the installed disk alone with the same UEFI variables until the release's readiness_marker.
Each disk is a sparse file behind its own PCI Express root port in its declared slot, so that the medium's
`target_devpaths` select it by DEVPATH as on a device; with two NVMe disks behind root ports in slots 6 and 7,
`/devices/pci0000:00/0000:00:06.0/*` selects the first. The logs of the two boots are written to the directories
`install` and `installed` of the test's undeclared outputs.


**PARAMETERS**


| Name  | Description | Default Value |
| :------------- | :------------- | :------------- |
| <a id="qemu_ovmf_install_test-name"></a>name |  Name of the test. The configuration target is `<name>_config`.   |  none |
| <a id="qemu_ovmf_install_test-medium"></a>medium |  installer_medium of a release built with self_installing = True.   |  none |
| <a id="qemu_ovmf_install_test-target_disks"></a>target_disks |  List of dicts, each with `name` (1 to 20 lowercase letters, digits or `-`, starting with a letter, also the disk's serial number), `size_mib`, `pci_slot` (1 to 30), and optionally `interface` (`virtio`, the default, or `nvme`), `content` (`blank`, the default, `gpt` for a disk with an empty GPT, or `luks2` for one with a LUKS2 header and no partition table, neither of which is empty to the installer) and `sector_size` (512, the default, or 4096 bytes).   |  none |
| <a id="qemu_ovmf_install_test-timeout"></a>timeout |  Bazel timeout category of the test, passed to the configuration as test_timeout.   |  `"long"` |
| <a id="qemu_ovmf_install_test-tags"></a>tags |  Tags of the test.   |  `[]` |
| <a id="qemu_ovmf_install_test-kwargs"></a>kwargs |  Further attributes of qemu_ovmf_install_config: expected_target or expected_failure, and for example expect_prompt, readiness_marker, install_timeout_seconds or machine_args.   |  none |


<a id="qemu_seabios_boot_test"></a>

## qemu_seabios_boot_test

<pre>
load("@rules_mkosi//mkosi:defs.bzl", "qemu_seabios_boot_test")

qemu_seabios_boot_test(<a href="#qemu_seabios_boot_test-name">name</a>, <a href="#qemu_seabios_boot_test-image">image</a>, <a href="#qemu_seabios_boot_test-timeout">timeout</a>, <a href="#qemu_seabios_boot_test-tags">tags</a>, <a href="#qemu_seabios_boot_test-kwargs">**kwargs</a>)
</pre>

Boots a BIOS image with the pinned SeaBIOS and checks its serial lifecycle markers.

The test waits for readiness_marker on the serial console and then for the guest to power off by itself.


**PARAMETERS**


| Name  | Description | Default Value |
| :------------- | :------------- | :------------- |
| <a id="qemu_seabios_boot_test-name"></a>name |  Name of the test. The configuration target is `<name>_config`.   |  none |
| <a id="qemu_seabios_boot_test-image"></a>image |  mkosi_image with `firmware = "bios"` to boot.   |  none |
| <a id="qemu_seabios_boot_test-timeout"></a>timeout |  Bazel timeout category of the test, passed to the configuration as test_timeout.   |  `"moderate"` |
| <a id="qemu_seabios_boot_test-tags"></a>tags |  Tags of the test.   |  `[]` |
| <a id="qemu_seabios_boot_test-kwargs"></a>kwargs |  Further attributes of qemu_seabios_boot_config, such as readiness_marker. `testonly` applies to the test; `visibility`, `target_compatible_with`, and `exec_compatible_with` apply to the test and its configuration. The configuration is always testonly, so the image may be testonly.   |  none |


