# mkosi internals in release mode

Release builds, and tracer builds with `debian_snapshot`, run mkosi in-process.
Where mkosi has no option for a release constraint, [`release_patches.py`](../mkosi/private/mkosi_runner/release_patches.py) replaces or wraps an mkosi function.
[`mkosi_contract.py`](../mkosi/private/mkosi_runner/mkosi_contract.py) pins each of these functions for every supported mkosi version, and release mode fails before it patches a different mkosi.

## Patched internals

| mkosi internal | Patch | Why | Upstream alternative in 27.1 |
| --- | --- | --- | --- |
| `mkosi.config:parse_config` | `_FirstConfiguration.parse_config` | Validates the resolved release configuration (seed, epoch, snapshot, architecture, declared paths, unsupported settings), and the architecture of tracer builds from a snapshot. Sets `SignExpectedPcr=no` for the main image, because mkosi 27.1 needs ukify 258 for a UKI profile that disables it, and the Debian tools ship ukify 257. Writes the mirror's APT sources for `Release=` and the `Repositories=` components. | Partial. [`ConfigureScripts=`](https://github.com/systemd/mkosi/blob/v27.1/mkosi/resources/man/mkosi.1.md#L2582-L2591) runs in a sandbox, separately for each image, after `[Match]` is evaluated. `mkosi summary --json` would parse the configuration a second time. |
| `mkosi.config:parse_ini` | `_ConfigurationValidator.parse_ini` | Rejects the host-dependent `[Match]` and `[TriggerMatch]` sections and a UKI profile's `SignExpectedPcr=` in declared files, and a UKI profile file outside them. | None. The sections are gone once the configuration is resolved, and a parsed UKI profile keeps neither its file's path nor whether it set `SignExpectedPcr=`. |
| `mkosi.config:make_simple_config_parser` | `_ConfigurationValidator.parse_ini` (relies on it) | Reads each `UnifiedKernelImageProfiles=` file with `parse_ini(path, only_sections=["UKIProfile"])`, which is how the patch recognizes a UKI profile file. The contract pins it, because the checks of UKI profiles depend on that. | Not patched. |
| `mkosi.context:Context.__init__`, `Context.repository` | `_patch_context_repository` | Serves the snapshot mirror as mkosi's local package repository. [The Debian bootstrap](https://github.com/systemd/mkosi/blob/v27.1/mkosi/distribution/debian.py#L183-L192) maps deb paths back to host paths only below `/var/cache` and `/repository`. | Partial. [`LocalMirror=`](https://github.com/systemd/mkosi/blob/v27.1/mkosi/resources/man/mkosi.1.md#L578-L585) mounts the mirror at its long Bazel path, which APT then embeds in index file names that are limited to 255 bytes. |
| `mkosi.installer:PackageManager.mounts` | `_patch_mounts` | Mounts the mirror at `/repository` read-only instead of read-write. | None. |
| `mkosi.distribution.debian:install_apt_sources` | `_remove_apt_sources` | Leaves the image without APT sources, because the mirror exists only during the build. | Partial. [`RemoveFiles=`](https://github.com/systemd/mkosi/blob/v27.1/mkosi/resources/man/mkosi.1.md#L978-L980) runs near the end of the build, and it would also remove sources that users add. |
| `mkosi:install_sandbox_trees` | `_install_sandbox_trees` | Copies no host `/etc/passwd`, `/etc/group` or resolver files into the sandbox. | None. mkosi copies the host files after it applies `SandboxTrees=`, and `ToolsTreeCertificates=` covers only certificates. |
| `mkosi:make_tar` | `deterministic_make_tar` | Makes the base root archive independent of the file system's directory order. | None. mkosi's tar has no `--sort=name`. |
| `mkosi.manifest:Manifest.record_deb_packages` | `include_base_packages_in_manifest` | Lists the base tree's packages in the manifest of a finalized image. mkosi omits them for `BaseTrees=`. | None. |
| `mkosi:filter_devicetrees` | `require_selected_devicetrees` | Fails the build when a `Devicetrees=` pattern selects no device tree of the image's kernel, or when the patterns select none. mkosi only warns when none is selected and drops a pattern that matches nothing, so a typo or a kernel package that moved its device trees would build a UKI without them. It also returns the device trees of `mkosi_image(devicetrees = ...)`, for which `_ConfigurationValidator` appends `rules-mkosi-label:` entries to `Devicetrees=`, as absolute paths ahead of the selection. | None. mkosi only selects device trees below directories named after the kernel version in the image tree, which is unknown before packages are installed, and anything copied there could reach partitions or outputs that mkosi builds from the tree. |
| `mkosi:build_uki` | `require_selected_devicetrees` (relies on it) | Reads each path that `filter_devicetrees` returns at `context.root / path`, so an absolute path outside the image tree is read as it is. The contract pins it, because the device trees of `mkosi_image(devicetrees = ...)` depend on that. | Not patched. |

The contract also pins:

- the callers through which each patch takes effect;
- the parameters of the mkosi helpers that the replacements call;
- the `Config` fields that the replacements and the validation read.

The mirror's APT sources use a documented mkosi behaviour instead of a patch.
mkosi [does not overwrite](https://github.com/systemd/mkosi/blob/v27.1/mkosi/resources/man/mkosi.1.md#debian-and-other-deb-based-distributions) a `/etc/apt/sources.list.d/mkosi.sources` that the sandbox tree provides.
`//mkosi/tests:mkosi_contract_test` checks this behaviour against the pinned mkosi.

The `extra_packages` of a build need no patch either.
They form a flat repository in the mirror copy, which the same sources file lists before the snapshot, and an APT preferences file in the sandbox tree pins that repository's `Release` label to priority 1100, so that an extra package replaces a snapshot package of the same name.
The `MkosiExtraPackages` action writes only that repository's `Packages` and `Release` index; the build action reads the `.deb` files as its own inputs and copies each next to the index under the file name that the index lists for its SHA-256, so a large package such as a kernel is copied once per build rather than also into the output tree.
mkosi's own [`PackageDirectories=`](https://github.com/systemd/mkosi/blob/v27.1/mkosi/resources/man/mkosi.1.md) would not work: it indexes the whole local repository, the snapshot included, with `apt-ftparchive` and pins every package of a `file:` source.

[Issue #90](https://github.com/maxbirkner/rules_mkosi/issues/90) tracks the upstream changes that would make patches unnecessary.

## Upgrading mkosi

1. Add the new version to `MKOSI_VERSIONS` in `mkosi/versions.bzl` and make it `DEFAULT_MKOSI_VERSION`, so that the tests run the new mkosi.
2. Run `bazel test //mkosi/tests:mkosi_contract_test`.
   A version without a contract is compared with the newest contract.
   For each internal that changed, the test prints its new source fingerprint, the patch that replaces or wraps it, and what to re-verify.
3. Read the upstream diff of each listed internal, for example `git diff v27.1 v28 -- mkosi/config.py`, and adapt its patch.
4. Copy the newest entry of `CONTRACTS` in `mkosi_contract.py` under the new version, and update the fingerprints, parameters and fields that you reviewed.
   The test passes once the contract matches.
5. Check the release notes for an option that makes a patch unnecessary.
   Remove the patch only if release images stay byte-identical.
6. Run `ci/verify-release-reproducibility.sh`, `ci/verify-two-stage-cache.sh`, and the complete test suite.
