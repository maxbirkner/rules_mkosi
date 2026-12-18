"""Installation media derived from release disk images."""

load(":installer_addon.bzl", "INSTALLER_ADDON_ESP_PATH", "InstallerAddonInfo")
load(":mkosi_action.bzl", "mkosi_execution_requirements")
load(":mkosi_image.bzl", "MkosiImageInfo")
load(":python_action.bzl", "MKOSI_TOOLCHAIN_TYPE", "run_python")
load(
    ":secure_boot.bzl",
    "SecureBootSignedBinaryInfo",
    "SecureBootSignedImageMarkerInfo",
    "check_version_signing",
)

InstallerMediumInfo = provider(
    doc = """An installation medium from installer_medium.

It is not an MkosiImageInfo, so a medium cannot be passed where a release image is expected.""",
    fields = {
        "addon": """The install-mode addon that the medium's ESP holds at `""" + INSTALLER_ADDON_ESP_PATH + """`: the
installer_addon's unsigned binary, or the signed binary of secure_boot_import_response.""",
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
# a line of the selector. The installer script accepts the same characters in a selector edited on a medium's ESP.
_DEVPATH_SYMBOLS = "/:._-+!,@~=*?[]^"
_DEVPATH_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" + _DEVPATH_SYMBOLS

def _validate_target_devpaths(patterns):
    """Fails unless every pattern is a DEVPATH glob below a literal bus without whitespace, listed once."""
    seen = {}
    for pattern in patterns:
        if not pattern.startswith(_DEVPATH_PREFIX):
            fail("target_devpaths pattern %r must start with %s, like udev's DEVPATH" % (pattern, _DEVPATH_PREFIX))
        if pattern.strip(_DEVPATH_CHARACTERS):
            fail("target_devpaths pattern %r may contain only letters, digits and the characters %s" % (
                pattern,
                _DEVPATH_SYMBOLS,
            ))
        bus = pattern[len(_DEVPATH_PREFIX):].split("/")[0]
        if not bus or [character for character in ["*", "?", "["] if character in bus]:
            fail("target_devpaths pattern %r must name a bus below %s without wildcards, such as pci0000:00" % (
                pattern,
                _DEVPATH_PREFIX,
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
    if not getattr(image, "self_installing", False):
        fail("image must be built with self_installing = True, which adds the installer that the medium starts")

    # secure_boot_signed_image already checked its signing material against the image's declarations; the unsigned
    # image may ship only if it declares none.
    if SecureBootSignedImageMarkerInfo not in ctx.attr.image:
        check_version_signing(image, "installer_medium " + str(ctx.label), [], auto_enroll_keys = [])

def _describe_certificate(source):
    return source.short_path if hasattr(source, "short_path") else "a secure_boot_ephemeral_test_fixture"

def _check_signed_addon(ctx, signed):
    """Fails unless signed is the addon of an installer_addon, signed with the certificate of the image's UKI."""
    if signed.esp_path != INSTALLER_ADDON_ESP_PATH:
        fail("addon must import the signed binary of an installer_addon, whose signing request names %s, not %r" % (
            INSTALLER_ADDON_ESP_PATH,
            signed.esp_path,
        ))
    expected = ctx.attr.image[SecureBootSignedImageMarkerInfo].uki_certificate_source
    actual = getattr(signed, "certificate_source", None)
    if actual == None or actual != expected:
        fail(("addon is signed with %s, but the image's UKI with %s; the firmware that boots the UKI must also " +
              "verify the addon") % (
            _describe_certificate(actual) if actual != None else "an unknown certificate",
            _describe_certificate(expected) if expected != None else "an unknown certificate",
        ))

def _select_addon(ctx, image):
    """Returns the addon binary for the image's signing variant: unsigned for an mkosi_image, signed for a signed one."""
    if image.architecture != "amd64":
        fail("installer_addon builds x86-64 addons only, so installer_medium supports amd64 images only")
    signed_image = SecureBootSignedImageMarkerInfo in ctx.attr.image
    if InstallerAddonInfo in ctx.attr.addon:
        if signed_image:
            fail("a secure_boot_signed_image needs the addon signed by secure_boot_import_response; Secure Boot " +
                 "firmware does not let systemd-stub load an unsigned addon")
        return ctx.attr.addon[InstallerAddonInfo].unsigned_binary
    if not signed_image:
        fail("an unsigned image takes the unsigned installer_addon; pass a secure_boot_signed_image of the image " +
             "to install a signed addon")
    signed = ctx.attr.addon[SecureBootSignedBinaryInfo]
    _check_signed_addon(ctx, signed)
    return signed.signed_binary

def _write_installer_config(ctx):
    """Declares and writes the target disk selector of the medium's ESP."""
    _validate_target_devpaths(ctx.attr.target_devpaths)
    installer_config = ctx.actions.declare_file(ctx.label.name + ".installer.conf")
    lines = [
        "# rules_mkosi installation target: one glob over udev's DEVPATH per TargetDevpath= line.",
    ] + ["TargetDevpath=" + pattern for pattern in ctx.attr.target_devpaths]
    ctx.actions.write(installer_config, "\n".join(lines) + "\n")
    return installer_config

def _build_arguments(ctx, image, files, medium, partition_metadata):
    """Returns the arguments of installer_medium.py that write medium and its partition_metadata.

    files is the (installer_config, addon) pair of the medium's ESP.
    """
    installer_config, addon = files
    args = ctx.actions.args()
    args.add(ctx.file._tool.path)
    args.add("--tools", ctx.executable._debian_tools.path)
    args.add("--image", image.raw_image.path)
    args.add("--partition-metadata", image.partition_metadata.path)
    args.add("--installer-config", installer_config.path)
    args.add("--addon", addon.path)
    args.add("--addon-esp-path", INSTALLER_ADDON_ESP_PATH)
    args.add("--scratch", medium.path + ".scratch")
    args.add("--output", medium.path)
    args.add("--output-partition-metadata", partition_metadata.path)
    return args

def _installer_medium_impl(ctx):
    image = ctx.attr.image[MkosiImageInfo]
    _check_release(ctx, image)
    addon = _select_addon(ctx, image)
    installer_config = _write_installer_config(ctx)
    medium = ctx.actions.declare_file(ctx.label.name + ".raw")
    partition_metadata = ctx.actions.declare_file(ctx.label.name + ".partition-metadata.json")
    run_python(
        ctx,
        arguments = [_build_arguments(ctx, image, (installer_config, addon), medium, partition_metadata)],
        inputs = [
            ctx.file._tool,
            ctx.file._esp_files,
            ctx.file._gpt_partitions,
            ctx.file._launcher_tool,
            ctx.file._partition_metadata,
            ctx.file._sibling_loader,
        ] + ctx.files._addon_tools + [image.raw_image, image.partition_metadata, installer_config, addon],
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
            addon = addon,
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
        "addon": attr.label(
            mandatory = True,
            providers = [[InstallerAddonInfo], [SecureBootSignedBinaryInfo]],
            doc = """The install-mode addon that the medium boots the release with: an installer_addon for an unsigned
image, or, for a secure_boot_signed_image, the secure_boot_import_response that signed the installer_addon with the
certificate that signed the image's UKI.

An installer_addon with erase_target makes a medium that may erase the target disk.""",
        ),
        "image": attr.label(
            mandatory = True,
            providers = [MkosiImageInfo],
            doc = """The release to install: an amd64 UEFI release mkosi_image with unified_kernel_image = "unsigned",
verity = "hash" and self_installing = True, or a secure_boot_signed_image of one.

An image that derives its version with image_version_from_inputs and declares signing material must be passed as the
secure_boot_signed_image that signs it as declared, and an unsigned image must not declare any, as for
sysupdate_payload; see docs/sysupdate-ab.md#versions-derived-from-the-inputs.""",
        ),
        "target_devpaths": attr.string_list(
            doc = """Glob patterns over udev's DEVPATH of the disk to install onto, such as
`/devices/pci0000:00/0000:00:06.0/*` for the disk behind one PCI root port.

Each pattern starts with `/devices/` followed by a bus without wildcards, such as `pci0000:00`, and contains only
letters, digits and the characters `/:._-+!,@~=*?[]^`, so that no pattern matches every disk. The medium's ESP holds
them in `rules-mkosi/installer.conf`, one `TargetDevpath=` line each, so one release serves hardware with different
disk layouts without a rebuild; the installer stops with INSTALLER_CONFIG_INVALID before it selects a disk if a line
there, edited by hand, breaks these rules. Empty, the default, selects the only empty disk.""",
        ),
        "_addon_tools": attr.label_list(
            default = [
                "//mkosi/private:efi_auth.py",
                "//mkosi/private:file_hashing.py",
                "//mkosi/private:installer_addon.py",
                "//mkosi/private:secure_boot.py",
            ],
            allow_files = True,
            cfg = "exec",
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
  built, which the installer copies to the target. The target therefore gets no addon, counts its boot tries from the
  start, and gets no random seed that booting the medium wrote to the medium's own ESP. The partition has
  rules_mkosi's own type `d71184bb-51e4-4ece-9f9e-1eb46f515241` and GPT attribute bit 1, so firmware does not mount or
  boot it, and neither systemd-gpt-auto-generator nor systemd-repart acts on it.
- The ESP gets `rules-mkosi/installer.conf` with target_devpaths.
- The ESP gets the addon at `""" + INSTALLER_ADDON_ESP_PATH + """`, so systemd-stub boots every UKI of the medium
  in install mode; the build fails with INSTALLER_MEDIUM_INVALID unless it is an addon whose command line sets
  `rules_mkosi.install=`.

The medium does not change the bytes that reach the target, so it does not change the release's version.

Returns InstallerMediumInfo, DefaultInfo with the disk image, its partition metadata and the selector file, and the
output group raw_image with only the disk image, but no MkosiImageInfo. qemu_ovmf_boot_test boots a medium like an
image.""",
    toolchains = [MKOSI_TOOLCHAIN_TYPE],
)
