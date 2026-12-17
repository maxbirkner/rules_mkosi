"""systemd-stub command-line addons that boot a release in install mode."""

load(":mkosi_action.bzl", "mkosi_execution_requirements")
load(":python_action.bzl", "MKOSI_TOOLCHAIN_TYPE", "run_python")

# systemd-stub loads every \loader\addons\*.addon.efi of the ESP for each UKI that it boots.
INSTALLER_ADDON_ESP_PATH = "loader/addons/rules-mkosi-install.addon.efi"

# Keep the medium unchanged while it installs: a tmpfs overlay over the read-only root, no state partition from
# systemd-repart, and no blessing of the medium's boot entry.
_INSTALL_MODE_ARGUMENTS = [
    "systemd.volatile=overlay",
    "rd.systemd.mask=systemd-repart.service",
    "systemd.mask=systemd-repart.service",
    "systemd.mask=systemd-bless-boot.service",
    "systemd.unit=rules-mkosi-install.target",
]

InstallerAddonInfo = provider(
    doc = """An unsigned systemd-stub addon from installer_addon that boots a release in install mode.

Sign it with secure_boot_signing_request and secure_boot_import_response, or pass it to installer_medium unsigned.""",
    fields = {
        "architecture": "Debian architecture of the UKIs that the addon applies to, currently always `amd64`.",
        "cmdline": "The kernel command line that the addon appends to the UKI's own.",
        "erase_target": "Whether the installer may erase a target disk that is not empty.",
        "esp_path": "The ESP path at which installer_medium places the addon, `" + INSTALLER_ADDON_ESP_PATH + "`.",
        "format_version": "Contract version, currently mkosi-installer-addon-v1.",
        "unsigned_binary": "The unsigned addon PE/COFF binary, with a `.cmdline` section and no kernel.",
    },
)

def build_install_cmdline(erase_target):
    """Returns the kernel command line that boots a release in install mode.

    Args:
      erase_target: Whether the installer may erase a target disk that is not empty.

    Returns:
      The command line, with `rules_mkosi.install=force` when erasing and `rules_mkosi.install=require` otherwise.
    """
    mode = "force" if erase_target else "require"
    return " ".join(["rules_mkosi.install=" + mode] + _INSTALL_MODE_ARGUMENTS)

def _installer_addon_impl(ctx):
    cmdline = build_install_cmdline(ctx.attr.erase_target)
    output = ctx.actions.declare_file(ctx.label.name + ".addon.efi")
    args = ctx.actions.args()
    args.add(ctx.file._tool.path)
    args.add("--tools", ctx.executable._debian_tools.path)
    args.add("--cmdline", cmdline)
    args.add("--scratch", output.path + ".scratch")
    args.add("--output", output.path)
    run_python(
        ctx,
        arguments = [args],
        inputs = [
            ctx.file._tool,
            ctx.file._esp_files,
            ctx.file._gpt_partitions,
            ctx.file._launcher_tool,
            ctx.file._secure_boot,
            ctx.file._sibling_loader,
        ] + ctx.files._secure_boot_helpers,
        outputs = [output],
        mnemonic = "InstallerAddon",
        tools = [ctx.attr._debian_tools[DefaultInfo].files_to_run],
        # Without a sandbox, loading the helper modules must not write a __pycache__ into the sources.
        env = {"PYTHONDONTWRITEBYTECODE": "1"},
        execution_requirements = mkosi_execution_requirements(True, offline = True),
        progress_message = "Building the installer addon %{label}",
    )
    return [
        DefaultInfo(files = depset([output])),
        InstallerAddonInfo(
            architecture = "amd64",
            cmdline = cmdline,
            erase_target = ctx.attr.erase_target,
            esp_path = INSTALLER_ADDON_ESP_PATH,
            format_version = "mkosi-installer-addon-v1",
            unsigned_binary = output,
        ),
    ]

def _private_file(name):
    return attr.label(default = "//mkosi/private:" + name, allow_single_file = True, cfg = "exec")

installer_addon = rule(
    implementation = _installer_addon_impl,
    attrs = {
        "erase_target": attr.bool(
            doc = """Let the installer erase a target disk that is not empty (`rules_mkosi.install=force`) instead of
stopping before it writes to one (`rules_mkosi.install=require`, the default).

A medium carries one addon, so a medium that erases is a separate medium with its own addon.""",
        ),
        "_debian_tools": attr.label(default = "//mkosi/debian:launcher", executable = True, cfg = "exec"),
        "_esp_files": _private_file("esp_files.py"),
        "_gpt_partitions": _private_file("gpt_partitions.py"),
        "_launcher_tool": _private_file("launcher_tool.py"),
        "_secure_boot": _private_file("secure_boot.py"),
        "_secure_boot_helpers": attr.label_list(
            default = ["//mkosi/private:efi_auth.py", "//mkosi/private:file_hashing.py"],
            allow_files = True,
            cfg = "exec",
        ),
        "_sibling_loader": _private_file("sibling_loader.py"),
        "_tool": _private_file("installer_addon.py"),
    },
    doc = """Builds a systemd-stub command-line addon that boots a release in install mode.

The addon is a PE/COFF binary with a `.cmdline` section and no kernel, built with ukify and the x86-64 addon stub of
the pinned Debian tools. installer_medium places it at `""" + INSTALLER_ADDON_ESP_PATH + """` on the medium's ESP,
where systemd-stub loads it for every UKI that it boots and appends its command line to the UKI's own; with Secure
Boot, systemd-stub loads only an addon that the firmware verifies. The release's own disk image and the medium's
pristine ESP have no addon, so the installed release boots unchanged.

The command line is `rules_mkosi.install=require`, or `rules_mkosi.install=force` with erase_target, followed by
`""" + " ".join(_INSTALL_MODE_ARGUMENTS) + """`, which keep the medium unchanged while the installer runs.

Returns InstallerAddonInfo and DefaultInfo with the unsigned addon. Sign it like a UKI with
`secure_boot_signing_request(image = <this target>)` and secure_boot_import_response.""",
    toolchains = [MKOSI_TOOLCHAIN_TYPE],
)
