"""Installation media derived from release disk images."""

load(":mkosi_action.bzl", "mkosi_execution_requirements")
load(":mkosi_image.bzl", "MkosiImageInfo")
load(":python_action.bzl", "MKOSI_TOOLCHAIN_TYPE", "run_python")
load(":secure_boot.bzl", "SecureBootSignedImageMarkerInfo", "check_version_signing")

InstallerMediumInfo = provider(
    doc = """An installation medium from installer_medium.

It is not an MkosiImageInfo, so a medium cannot be passed where a release image is expected.""",
    fields = {
        "architecture": "Debian architecture of the release, such as `amd64`.",
        "format_version": "Contract version, currently mkosi-installer-medium-v1.",
        "image": """MkosiImageInfo of the release image that the medium installs: the mkosi_image, or the
secure_boot_signed_image of it whose ESP, keys and signed binaries the target gets.""",
        "installer_config": """The target disk selector that the medium's ESP holds at `rules-mkosi/installer.conf`:
comment lines starting with `#`, and one `TargetDevpath=<glob>` line per target_devpaths pattern, in their order.""",
        "partition_metadata": """Validated, normalized GPT partition layout JSON of the medium, schema
mkosi-partition-metadata-v1: the release image's partitions followed by the pristine ESP.""",
        "raw_image": "The medium's raw disk image, for `dd` or `mkosi burn`.",
    },
)

_DEVPATH_PREFIX = "/devices/"

# Besides letters and digits, the characters of kernel device names, '/' and glob syntax; no whitespace, which would end
# a line of the selector.
_DEVPATH_SYMBOLS = "/:._-+!,@~=*?[]^"
_DEVPATH_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" + _DEVPATH_SYMBOLS

def _validate_target_devpaths(patterns):
    """Fails unless every pattern is a DEVPATH glob without whitespace, listed once."""
    seen = {}
    for pattern in patterns:
        if not pattern.startswith(_DEVPATH_PREFIX):
            fail("target_devpaths pattern %r must start with %s, like udev's DEVPATH" % (pattern, _DEVPATH_PREFIX))
        if pattern.strip(_DEVPATH_CHARACTERS):
            fail("target_devpaths pattern %r may contain only letters, digits and the characters %s" % (
                pattern,
                _DEVPATH_SYMBOLS,
            ))
        if pattern in seen:
            fail("target_devpaths lists %r more than once" % pattern)
        seen[pattern] = True

def _check_release(ctx, image):
    """Fails unless image is a UEFI release with a UKI and dm-verity, signed as its declarations require."""
    if image.firmware != "uefi" or None in (
        image.partition_metadata,
        image.uki_metadata,
        image.root_hash,
        image.verity_metadata,
    ):
        fail("image must be a UEFI release image with unified_kernel_image = \"unsigned\" and verity = \"hash\", or " +
             "a secure_boot_signed_image of one")

    # secure_boot_signed_image already checked its signing material against the image's declarations; the unsigned
    # image may ship only if it declares none.
    if SecureBootSignedImageMarkerInfo not in ctx.attr.image:
        check_version_signing(image, "installer_medium " + str(ctx.label), [], auto_enroll_keys = [])

def _write_installer_config(ctx):
    """Declares and writes the target disk selector of the medium's ESP."""
    _validate_target_devpaths(ctx.attr.target_devpaths)
    installer_config = ctx.actions.declare_file(ctx.label.name + ".installer.conf")
    lines = [
        "# rules_mkosi installation target: one glob over udev's DEVPATH per TargetDevpath= line.",
    ] + ["TargetDevpath=" + pattern for pattern in ctx.attr.target_devpaths]
    ctx.actions.write(installer_config, "\n".join(lines) + "\n")
    return installer_config

def _build_arguments(ctx, image, installer_config, medium, partition_metadata):
    """Returns the arguments of installer_medium.py that write medium and its partition_metadata."""
    args = ctx.actions.args()
    args.add(ctx.file._tool.path)
    args.add("--tools", ctx.executable._debian_tools.path)
    args.add("--image", image.raw_image.path)
    args.add("--partition-metadata", image.partition_metadata.path)
    args.add("--uki-metadata", image.uki_metadata.path)
    args.add("--installer-config", installer_config.path)
    args.add("--scratch", medium.path + ".scratch")
    args.add("--output", medium.path)
    args.add("--output-partition-metadata", partition_metadata.path)
    return args

def _installer_medium_impl(ctx):
    image = ctx.attr.image[MkosiImageInfo]
    _check_release(ctx, image)
    installer_config = _write_installer_config(ctx)
    medium = ctx.actions.declare_file(ctx.label.name + ".raw")
    partition_metadata = ctx.actions.declare_file(ctx.label.name + ".partition-metadata.json")
    run_python(
        ctx,
        arguments = [_build_arguments(ctx, image, installer_config, medium, partition_metadata)],
        inputs = [
            ctx.file._tool,
            ctx.file._esp_files,
            ctx.file._gpt_partitions,
            ctx.file._launcher_tool,
            ctx.file._partition_metadata,
            ctx.file._sibling_loader,
        ] + [image.raw_image, image.partition_metadata, image.uki_metadata, installer_config],
        outputs = [medium, partition_metadata],
        mnemonic = "InstallerMedium",
        tools = [ctx.attr._debian_tools[DefaultInfo].files_to_run],
        # Without a sandbox, loading the helper modules must not write a __pycache__ into the sources.
        env = {"PYTHONDONTWRITEBYTECODE": "1"},
        execution_requirements = mkosi_execution_requirements(True, offline = True),
        progress_message = "Writing the installation medium %{label}",
    )
    return [
        DefaultInfo(files = depset([medium, partition_metadata, installer_config])),
        InstallerMediumInfo(
            architecture = image.architecture,
            format_version = "mkosi-installer-medium-v1",
            image = image,
            installer_config = installer_config,
            partition_metadata = partition_metadata,
            raw_image = medium,
        ),
        OutputGroupInfo(raw_image = depset([medium])),
    ]

def _private_file(name):
    return attr.label(default = "//mkosi/private:" + name, allow_single_file = True, cfg = "exec")

installer_medium = rule(
    implementation = _installer_medium_impl,
    attrs = {
        "image": attr.label(
            mandatory = True,
            providers = [MkosiImageInfo],
            doc = """The release to install: a UEFI release mkosi_image with unified_kernel_image = "unsigned" and
verity = "hash", or a secure_boot_signed_image of one.

Its UKI must have a profile with `ID=rules-mkosi-install`, which the medium boots by default; the build fails with
INSTALLER_PROFILE_MISSING otherwise. An image that derives its version with image_version_from_inputs and declares
signing material must be passed as the secure_boot_signed_image that signs it as declared, and an unsigned image must
not declare any, as for sysupdate_payload; see docs/sysupdate-ab.md#versions-derived-from-the-inputs.""",
        ),
        "target_devpaths": attr.string_list(
            doc = """Glob patterns over udev's DEVPATH of the disk to install onto, such as
`/devices/pci0000:00/0000:00:06.0/*` for the disk behind one PCI root port.

Each pattern starts with `/devices/` and contains only letters, digits and the characters `/:._-+!,@~=*?[]^`. The medium's ESP holds them
in `rules-mkosi/installer.conf`, so one release serves hardware with different disk layouts without a rebuild. Empty,
the default, selects the only empty disk.""",
        ),
        "_debian_tools": attr.label(default = "//mkosi/debian:launcher", executable = True, cfg = "exec"),
        "_esp_files": _private_file("esp_files.py"),
        "_gpt_partitions": _private_file("gpt_partitions.py"),
        "_launcher_tool": _private_file("launcher_tool.py"),
        "_partition_metadata": _private_file("partition_metadata.py"),
        "_sibling_loader": _private_file("sibling_loader.py"),
        "_tool": _private_file("installer_medium.py"),
    },
    doc = """Writes an installation medium for a USB drive from a UEFI release disk image.

The medium is a copy of the image with three changes:

- A partition labelled `rules-mkosi-pristine-esp`, appended after the last partition, holds a block copy of the ESP as
  built, which the installer copies to the target, so the target counts its boot tries from the start and gets no
  random seed that booting the medium wrote to the medium's own ESP. The partition has rules_mkosi's own type
  `d71184bb-51e4-4ece-9f9e-1eb46f515241` and GPT attribute bit 1, so firmware does not mount or boot it, and neither
  systemd-gpt-auto-generator nor systemd-repart acts on it.
- The ESP gets `rules-mkosi/installer.conf` with target_devpaths.
- The ESP's `loader/loader.conf` gets a `default` that matches the boot entry of the "Install" profile of the
  release's UKI, `<UKI file name>@rules-mkosi-install`, and the UKI loses its boot counter on the medium, such as
  `os_1+3.efi` becoming `os_1.efi`: systemd-boot 257.10 to 257.13, which Debian 13 ships, give every profile of a
  boot-counted UKI the same entry ID. A `LoaderEntryDefault` or `LoaderEntryOneShot` EFI variable takes precedence.

The medium does not change the bytes that reach the target, so it does not change the release's version.

Returns InstallerMediumInfo, DefaultInfo with the disk image, its partition metadata and the selector file, and the
output group raw_image with only the disk image, but no MkosiImageInfo. qemu_ovmf_boot_test boots a medium like an
image.""",
    toolchains = [MKOSI_TOOLCHAIN_TYPE],
)
