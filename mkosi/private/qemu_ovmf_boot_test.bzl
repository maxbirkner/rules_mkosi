"""OVMF adapter for the serial boot lifecycle."""

load(":installer_medium.bzl", "InstallerMediumInfo")
load(":mkosi_image.bzl", "MkosiImageInfo")
load(
    ":qemu_boot_test.bzl",
    "QEMU_TOOLCHAIN_TYPE",
    "QemuBootConfigInfo",
    "adapter_attrs",
    "boot_config",
    "boot_config_outputs",
    "boot_test",
    "validate_deadlines",
    "validate_lifecycle",
)

_SECURE_BOOT_CODE = Label("@mkosi_ovmf_secure_boot//:OVMF_CODE_4M.secboot.fd")
_SECURE_BOOT_VARS = Label("@mkosi_ovmf_secure_boot//:OVMF_VARS_4M.fd")

# QEMU rejects virtio-9p mount tags longer than 31 bytes.
_MAX_MOUNT_TAG_LENGTH = 31
_MOUNT_TAG_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"

def _read_only_shares(shares):
    """Validates read_only_shares and returns (directory, mount tag) pairs sorted by tag."""
    validated = []
    tags = {}
    for target, mount_tag in shares.items():
        files = target[DefaultInfo].files.to_list()
        if len(files) != 1 or not files[0].is_directory:
            fail("read_only_shares key %s must provide exactly one directory" % target.label)
        if (not mount_tag or len(mount_tag) > _MAX_MOUNT_TAG_LENGTH or
            mount_tag.strip(_MOUNT_TAG_CHARACTERS)):
            fail(
                ("read_only_shares mount tag %r must be 1 to %d letters, digits, " +
                 "'.', '_' or '-'") % (mount_tag, _MAX_MOUNT_TAG_LENGTH),
            )
        if mount_tag in tags:
            fail("read_only_shares mount tag %r is used more than once" % mount_tag)
        tags[mount_tag] = True
        validated.append((mount_tag, files[0]))
    return [(directory, mount_tag) for mount_tag, directory in sorted(validated)]

_HTTP_PATH_CHARACTERS = _MOUNT_TAG_CHARACTERS

# systemd accepts credential names that are valid file names without ':'; '=' would end the name in the SMBIOS string.
_CREDENTIAL_NAME_CHARACTERS = _MOUNT_TAG_CHARACTERS + "@~+\\"
_MAX_CREDENTIAL_NAME_LENGTH = 255

def _credential_args(credentials):
    """Validates credentials and returns the QEMU arguments that pass them as SMBIOS Type 11 strings, sorted by name."""
    args = []
    for name, value in sorted(credentials.items()):
        if (not name or name in (".", "..") or len(name) > _MAX_CREDENTIAL_NAME_LENGTH or
            name.strip(_CREDENTIAL_NAME_CHARACTERS)):
            fail(
                ("credentials name %r must be 1 to %d letters, digits, or '.', '_', '-', '@', '~', '+', '\\' " +
                 "characters, and not '.' or '..'") % (name, _MAX_CREDENTIAL_NAME_LENGTH),
            )

        # QEMU reads ',,' as a literal comma within an option value.
        args += ["-smbios", "type=11,value=io.systemd.credential:%s=%s" % (name, value.replace(",", ",,"))]
    return args

def _http_shares(shares):
    """Validates http_shares and returns (URL path, files) pairs sorted by path."""
    validated = {}
    for target, path in shares.items():
        if not path or path.strip(_HTTP_PATH_CHARACTERS) or path in (".", ".."):
            fail("http_shares path %r must be letters, digits, '.', '_' or '-'" % path)
        if path in validated:
            fail("http_shares path %r is used more than once" % path)
        validated[path] = target[DefaultInfo].files.to_list()
        if not validated[path]:
            fail("http_shares key %s provides no files" % target.label)
    return sorted(validated.items())

def _firmware(ctx, guest, architecture):
    """Returns the UEFI code and variable store files and the QEMU arguments that the firmware needs."""
    if (ctx.file.secure_boot_code == None) != (ctx.file.secure_boot_vars == None):
        fail("secure_boot_code and secure_boot_vars must be set together")
    if ctx.file.secure_boot_code == None:
        return guest.firmware_code, guest.firmware_vars, []
    if architecture != "amd64":
        fail("secure_boot = True boots only amd64 images; there is no pinned Secure Boot firmware for " + architecture)

    # The Secure Boot firmware keeps its authenticated variables in SMM-protected flash.
    return ctx.file.secure_boot_code, ctx.file.secure_boot_vars, [
        "-machine",
        "smm=on",
        "-global",
        "driver=cfi.pflash01,property=secure,value=on",
    ]

def _shares(ctx):
    """Returns the boot_test.py configuration of read_only_shares and http_shares, and the files they expose."""
    shares = _read_only_shares(ctx.attr.read_only_shares)
    http_shares = _http_shares(ctx.attr.http_shares)
    config = {
        "http_shares": [
            {"files": [file.short_path for file in files], "path": path}
            for path, files in http_shares
        ],
        "read_only_shares": [
            {"directory": directory.short_path, "mount_tag": mount_tag}
            for directory, mount_tag in shares
        ],
    }
    return config, [directory for directory, _ in shares] + [file for _, files in http_shares for file in files]

def _select_guest(ctx, info):
    """Returns the image's architecture and the QEMU toolchain's guest settings for it."""

    # MkosiImageInfo values constructed outside mkosi_image may lack the architecture.
    architecture = getattr(info, "architecture", None) or "amd64"
    guests = ctx.toolchains[QEMU_TOOLCHAIN_TYPE].qemu.guests
    if architecture not in guests:
        fail("the QEMU toolchain cannot boot %s images" % architecture)
    return architecture, guests[architecture]

def _require_raw_image(ctx):
    """Returns the provider of the image, an mkosi_image or installer_medium, and its raw disk image.

    Fails if the image has no raw disk image.
    """
    target = ctx.attr.image
    info = target[InstallerMediumInfo] if InstallerMediumInfo in target else target[MkosiImageInfo]
    if info.raw_image == None:
        fail("image must provide MkosiImageInfo.raw_image for the OVMF raw-disk adapter")
    return info, info.raw_image

def _make_firmware_config(ctx, info, image):
    """Returns the guest settings, the boot_test.py configuration with OVMF and credentials, and the firmware files."""
    architecture, guest = _select_guest(ctx, info)
    firmware_code, firmware_vars, firmware_args = _firmware(ctx, guest, architecture)
    config = boot_config(ctx, guest, image, firmware_args + [
        "-drive",
        "if=pflash,format=raw,readonly=on,file={firmware_code}",
        "-drive",
        "if=pflash,format=raw,file={firmware_vars}",
    ] + _credential_args(ctx.attr.credentials)) | {
        "allow_reboot": ctx.attr.allow_reboot,
        "firmware_code": firmware_code.short_path,
        "firmware_vars": firmware_vars.short_path,
    }
    return guest, config, [firmware_code, firmware_vars]

def _qemu_ovmf_boot_config_impl(ctx):
    info, image = _require_raw_image(ctx)
    validate_lifecycle(ctx)
    if any([not marker for marker in ctx.attr.progress_markers]):
        fail("progress_markers must contain only nonempty markers")
    if ctx.attr.progress_markers and ctx.attr.expected_failure_marker:
        fail("progress_markers cannot be combined with expected_failure_marker")
    share_config, share_files = _shares(ctx)
    validate_deadlines(ctx)

    guest, config, firmware_files = _make_firmware_config(ctx, info, image)
    config = config | share_config | {
        "expected_failure_marker": ctx.attr.expected_failure_marker,
        "progress_markers": ctx.attr.progress_markers,
        "stop_after_readiness": ctx.attr.stop_after_readiness,
    }
    return boot_config_outputs(
        ctx,
        guest,
        config,
        image,
        firmware_files = firmware_files,
        extra_files = share_files,
    )

# Attributes of the OVMF adapters that select the firmware and its variables, and the system credentials.
_FIRMWARE_ATTRS = {
    "allow_reboot": attr.bool(
        doc = """Keep QEMU running across guest reboots instead of treating a reboot as an exit.

The image snapshot and the copied OVMF variables persist across reboots for the lifetime of the test.
""",
    ),
    "credentials": attr.string_dict(
        doc = """systemd system credentials for the guest, keyed by credential name.

Each becomes the SMBIOS Type 11 string `io.systemd.credential:<name>=<value>`, which systemd imports at boot, also
with Secure Boot enabled. Do not escape commas or line breaks in values: each comma is doubled, which QEMU reads as
one literal comma, and line breaks reach the guest, so a value can hold a unit drop-in. For example,
`{"systemd.unit-dropin.multi-user.target": "[Unit]\\nWants=ready.service\\n"}` starts a readiness unit that the image
does not enable; see docs/secure-boot.md. Names are letters, digits, and `._-@~+\\`.""",
    ),
    "secure_boot_code": attr.label(
        allow_single_file = True,
        doc = "Secure Boot capable OVMF code that replaces the toolchain's OVMF; needs secure_boot_vars.",
    ),
    "secure_boot_vars": attr.label(
        allow_single_file = True,
        doc = "Variable store template for secure_boot_code.",
    ),
}

qemu_ovmf_boot_config = rule(
    implementation = _qemu_ovmf_boot_config_impl,
    doc = """Writes the configuration of a qemu_ovmf_boot_test, which declares it as `<name>_config`.

Use it directly only to inspect the validated deadlines through QemuBootConfigInfo.""",
    attrs = adapter_attrs(
        machine = None,
        shutdown_timeout_seconds = 30,
    ) | _FIRMWARE_ATTRS | {
        "expected_failure_marker": attr.string(
            doc = "Exact serial marker that makes an intentionally failing boot pass before readiness.",
        ),
        "http_shares": attr.label_keyed_string_dict(
            allow_files = True,
            doc = """Targets whose files the guest can download from http://10.0.2.100/<path>/, keyed to their path.

The files of a directory appear at the top of its path. The guest gets a virtio network interface on QEMU's user
network, which reaches only this server; configure it with the static address 10.0.2.15/24 or DHCP.

Successful file responses carry `Content-Digest: sha-256=:<base64>:` (RFC 9530) with the SHA-256 of the whole file,
also for a byte range. A single byte range of a GET or HEAD request gets 206 Partial Content, or 416 if it starts at
or after the end of the file or is `bytes=-0`; several ranges get the whole file.""",
        ),
        "image": attr.label(
            mandatory = True,
            providers = [[MkosiImageInfo], [InstallerMediumInfo]],
            doc = """mkosi_image or installer_medium whose raw_image is booted through a QEMU snapshot, leaving the
image unchanged.""",
        ),
        "progress_markers": attr.string_list(
            doc = "Exact serial markers that must appear in this order before readiness_marker.",
        ),
        "read_only_shares": attr.label_keyed_string_dict(
            allow_files = True,
            doc = "Directory targets exposed to the guest as read-only virtio-9p shares, keyed to their mount tags.",
        ),
        "stop_after_readiness": attr.bool(
            doc = "Terminate QEMU successfully as soon as readiness is observed.",
        ),
    },
    provides = [QemuBootConfigInfo],
    toolchains = [QEMU_TOOLCHAIN_TYPE],
)

def _secure_boot_firmware(secure_boot):
    """Returns the qemu_ovmf_boot_config attributes that select the Secure Boot firmware, which only then is fetched."""
    if not secure_boot:
        return {}
    return {"secure_boot_code": _SECURE_BOOT_CODE, "secure_boot_vars": _SECURE_BOOT_VARS}

def qemu_ovmf_boot_test(name, image, secure_boot = False, timeout = "moderate", tags = [], **kwargs):
    """Boots an image with OVMF and checks its serial lifecycle markers.

    The test waits for readiness_marker on the serial console and then for the guest to power off by itself.
    Multi-boot lifecycles, such as an A/B update followed by a reboot, set allow_reboot so that one QEMU process keeps
    the image snapshot and the firmware variables across guest reboots and list their ordered checkpoints in
    progress_markers; read_only_shares (virtio-9p) and http_shares (HTTP) expose update payloads to the guest.
    Firmware, serial, QEMU, and boot-evidence logs are written to the test's undeclared outputs.

    Args:
      name: Name of the test. The configuration target is `<name>_config`.
      image: mkosi_image or installer_medium to boot.
      secure_boot: Boot Debian's Secure Boot capable OVMF in Setup Mode instead of the toolchain's OVMF; see
        docs/secure-boot.md.
      timeout: Bazel timeout category of the test, passed to the configuration as test_timeout.
      tags: Tags of the test.
      **kwargs: Further attributes of qemu_ovmf_boot_config, such as readiness_marker or credentials. `testonly`
        applies to the test; `visibility`, `target_compatible_with`, and `exec_compatible_with` apply to the test
        and its configuration. The configuration is always testonly, so the image may be testonly, for example when
        it is signed by a secure_boot_ephemeral_test_fixture.
    """
    boot_test(
        name = name,
        config_rule = qemu_ovmf_boot_config,
        timeout = timeout,
        tags = tags,
        image = image,
        **(kwargs | _secure_boot_firmware(secure_boot))
    )

# The disk controllers report the disk name as their serial number, which has at most 20 bytes, and QEMU IDs start with
# a letter.
_TARGET_DISK_NAME_CHARACTERS = "abcdefghijklmnopqrstuvwxyz0123456789-"
_MAX_TARGET_DISK_NAME_LENGTH = 20
_TARGET_DISK_INTERFACES = ["nvme", "virtio"]
_TARGET_DISK_KEYS = ["interface", "name", "pci_slot", "size_mib"]

# q35 keeps slot 0 of pcie.0 for its host bridge and slot 31 for the LPC, SATA and SMBus functions.
_MIN_PCI_SLOT = 1
_MAX_PCI_SLOT = 30

_PHASE_NAME_CHARACTERS = "abcdefghijklmnopqrstuvwxyz0123456789-"
_MAX_PHASE_NAME_LENGTH = 32
_PHASE_KEYS = [
    "boot_image",
    "expect_blank",
    "expect_partition_labels",
    "name",
    "progress_markers",
    "readiness_marker",
    "serial_input",
    "target_disks",
]

def _is_valid_name(value, characters, max_length):
    """Returns whether value is a string of 1 to max_length characters that starts with a letter."""
    return (type(value) == "string" and 0 < len(value) and len(value) <= max_length and
            not value.strip(characters) and value[0].isalpha())

def _validate_target_disks(disks):
    """Validates target_disks and returns their boot_test.py configuration, in their declared order."""
    if type(disks) != "list":
        fail("target_disks must be a list of dicts, got %r" % (disks,))
    validated = []
    slots = {}
    for disk in disks:
        if (type(disk) != "dict" or [key for key in ["name", "pci_slot", "size_mib"] if key not in disk] or
            [key for key in disk if key not in _TARGET_DISK_KEYS]):
            fail("each target_disks entry must have the keys name, pci_slot and size_mib, and optionally interface, " +
                 "got %r" % (disk,))
        name = disk["name"]
        if not _is_valid_name(name, _TARGET_DISK_NAME_CHARACTERS, _MAX_TARGET_DISK_NAME_LENGTH):
            fail("target disk name %r must be 1 to %d lowercase letters, digits or '-', starting with a letter" % (
                name,
                _MAX_TARGET_DISK_NAME_LENGTH,
            ))
        if name in [other["name"] for other in validated]:
            fail("target disk name %r is used more than once" % name)
        if type(disk["size_mib"]) != "int" or disk["size_mib"] <= 0:
            fail("target disk %r needs a positive size_mib, got %r" % (name, disk["size_mib"]))
        slot = disk["pci_slot"]
        if type(slot) != "int" or slot < _MIN_PCI_SLOT or slot > _MAX_PCI_SLOT:
            fail("target disk %r needs a pci_slot from %d to %d, got %r" % (name, _MIN_PCI_SLOT, _MAX_PCI_SLOT, slot))
        if slot in slots:
            fail("target disks %r and %r have the same pci_slot %d" % (slots[slot], name, slot))
        slots[slot] = name
        interface = disk.get("interface", "virtio")
        if interface not in _TARGET_DISK_INTERFACES:
            fail("target disk %r needs an interface of %s, got %r" % (name, _TARGET_DISK_INTERFACES, interface))
        validated.append({
            "interface": interface,
            "name": name,
            "pci_slot": slot,
            "size_bytes": disk["size_mib"] * 1024 * 1024,
        })
    return validated

def _validate_strings(phase_name, key, value, allow_empty = False):
    """Fails unless value is a list of nonempty strings, or of any strings if allow_empty; returns value."""
    if type(value) != "list" or any([type(item) != "string" or not (item or allow_empty) for item in value]):
        fail("phase %r: %s must be a list of nonempty strings, got %r" % (phase_name, key, value))
    return value

def _validate_disk_names(phase_name, key, names, disks):
    """Fails unless names lists declared target disks, each once; returns names."""
    _validate_strings(phase_name, key, names)
    for index, name in enumerate(names):
        if name not in disks:
            fail("phase %r: %s names %r, which is not one of the target_disks %r" % (phase_name, key, name, disks))
        if name in names[:index]:
            fail("phase %r: %s names %r more than once" % (phase_name, key, name))
    return names

def _validate_serial_input(phase_name, pairs):
    """Validates the (marker, text) pairs of a phase's serial_input and returns them."""
    if type(pairs) != "list" or any([
        type(pair) != "list" or len(pair) != 2 or type(pair[0]) != "string" or type(pair[1]) != "string" or
        not pair[0] or not pair[1]
        for pair in pairs
    ]):
        fail("phase %r: serial_input must be a list of [marker, text] pairs of nonempty strings, got %r" % (
            phase_name,
            pairs,
        ))
    return pairs

def _validate_phase(phase, disks, readiness_marker):
    """Validates one phase and returns its boot_test.py configuration."""
    if type(phase) != "dict" or "name" not in phase or [key for key in phase if key not in _PHASE_KEYS]:
        fail("each phases entry must be a dict with a name and only the keys %s, got %r" % (_PHASE_KEYS, phase))
    name = phase["name"]
    if not _is_valid_name(name, _PHASE_NAME_CHARACTERS, _MAX_PHASE_NAME_LENGTH):
        fail("phase name %r must be 1 to %d lowercase letters, digits or '-', starting with a letter" % (
            name,
            _MAX_PHASE_NAME_LENGTH,
        ))
    boot_image = phase.get("boot_image", True)
    if type(boot_image) != "bool":
        fail("phase %r: boot_image must be True or False, got %r" % (name, boot_image))
    target_disks = _validate_disk_names(name, "target_disks", phase.get("target_disks", disks), disks)
    if not boot_image and not target_disks:
        fail("phase %r attaches neither the image nor a target disk" % name)
    marker = phase.get("readiness_marker", readiness_marker)
    if type(marker) != "string" or not marker:
        fail("phase %r: readiness_marker must not be empty" % name)
    labels = phase.get("expect_partition_labels", {})
    if type(labels) != "dict":
        fail("phase %r: expect_partition_labels must map target disks to lists of labels, got %r" % (name, labels))
    _validate_disk_names(name, "expect_partition_labels", sorted(labels.keys()), disks)
    return {
        "boot_image": boot_image,
        "expect_blank": _validate_disk_names(name, "expect_blank", phase.get("expect_blank", []), disks),
        "expect_partition_labels": {
            disk: _validate_strings(name, "expect_partition_labels of " + disk, disk_labels, allow_empty = True)
            for disk, disk_labels in labels.items()
        },
        "name": name,
        "progress_markers": _validate_strings(name, "progress_markers", phase.get("progress_markers", [])),
        "readiness_marker": marker,
        "serial_input": _validate_serial_input(name, phase.get("serial_input", [])),
        "target_disks": target_disks,
    }

def _validate_phases(phases, disks, readiness_marker):
    """Validates phases and returns their boot_test.py configuration, in their declared order."""
    if type(phases) != "list" or not phases:
        fail("phases must be a nonempty list of dicts, got %r" % (phases,))
    validated = [_validate_phase(phase, disks, readiness_marker) for phase in phases]
    names = [phase["name"] for phase in validated]
    for index, name in enumerate(names):
        if name in names[:index]:
            fail("phase name %r is used more than once" % name)
    return validated

def _qemu_ovmf_phases_config_impl(ctx):
    info, image = _require_raw_image(ctx)
    validate_lifecycle(ctx)
    target_disks = _validate_target_disks(json.decode(ctx.attr.target_disks))
    phases = _validate_phases(json.decode(ctx.attr.phases), [disk["name"] for disk in target_disks], ctx.attr.readiness_marker)
    validate_deadlines(ctx, boots = len(phases))

    guest, config, firmware_files = _make_firmware_config(ctx, info, image)
    config = config | {
        "disk_interface": ctx.attr.image_interface,
        "phases": phases,
        "target_disks": target_disks,
    }
    return boot_config_outputs(ctx, guest, config, image, firmware_files = firmware_files)

qemu_ovmf_phases_config = rule(
    implementation = _qemu_ovmf_phases_config_impl,
    doc = """Writes the configuration of a qemu_ovmf_phases_test, which declares it as `<name>_config`.

The deadlines apply to every phase, and all phases together with the cleanup margin must fit test_timeout.""",
    attrs = adapter_attrs(
        machine = None,
        shutdown_timeout_seconds = 30,
    ) | _FIRMWARE_ATTRS | {
        "image_interface": attr.string(
            default = "virtio",
            values = ["usb", "virtio"],
            doc = "How the phases attach the image: as a virtio disk, or as a removable USB drive on an xHCI controller.",
        ),
        "phases": attr.string(
            mandatory = True,
            doc = """JSON list of the phases, booted in order, each a dict with these keys:

- `name`: 1 to 32 lowercase letters, digits or `-`, starting with a letter.
- `boot_image`: Whether the phase attaches the image, through `image_interface`; default true.
- `target_disks`: Names of the target disks that the phase attaches; default all of them.
- `readiness_marker`: Exact serial marker of the phase; default the test's readiness_marker.
- `progress_markers`: Exact serial markers that must appear in this order before readiness_marker.
- `serial_input`: `[marker, text]` pairs; once a marker appears after the previous pair's marker, and before
  readiness, its text is typed into the serial console.
- `expect_partition_labels`: Target disk names mapped to the labels that the partitions of their GPT must have, in
  table order, after the phase.
- `expect_blank`: Names of the target disks that must still hold only zeros after the phase.""",
        ),
        "target_disks": attr.string(
            default = "[]",
            doc = """JSON list of blank, sparse target disks, each a dict with these keys:

- `name`: 1 to 20 lowercase letters, digits or `-`, starting with a letter; also the disk's serial number.
- `size_mib`: Size in MiB.
- `pci_slot`: Slot, 1 to 30, of the PCI Express root port on the root bus behind which the disk's controller sits, so
  that its udev DEVPATH starts with `/devices/pci0000:00/0000:00:<pci_slot in hex>.0/`.
- `interface`: The disk's controller, `virtio` (the default) for virtio-blk or `nvme`. OVMF does not reliably read
  QEMU's NVMe disks on a busy host, so a phase that boots from a target disk needs `virtio`.""",
        ),
    },
    provides = [QemuBootConfigInfo],
    toolchains = [QEMU_TOOLCHAIN_TYPE],
)

def qemu_ovmf_phases_test(name, image, phases, target_disks = [], secure_boot = False, timeout = "moderate", tags = [], **kwargs):
    """Boots an image and the target disks that it writes in several phases with OVMF, one QEMU process each.

    The phases share blank, writable target disks and the UEFI variables, so a later phase can boot from a disk that
    an earlier one wrote, without the image. Each phase waits for its readiness marker and then for the guest to power
    off by itself, and its check of the target disks runs on the host after it. The logs of each phase are written to a
    directory of its name in the test's undeclared outputs.

    Args:
      name: Name of the test. The configuration target is `<name>_config`.
      image: mkosi_image whose raw_image the phases with `boot_image` attach as a writable snapshot.
      phases: List of dicts, as qemu_ovmf_phases_config.phases documents them.
      target_disks: List of dicts, as qemu_ovmf_phases_config.target_disks documents them.
      secure_boot: Boot Debian's Secure Boot capable OVMF in Setup Mode instead of the toolchain's OVMF.
      timeout: Bazel timeout category of the test, passed to the configuration as test_timeout.
      tags: Tags of the test.
      **kwargs: Further attributes of qemu_ovmf_phases_config, such as image_interface, machine_args or credentials.
    """
    boot_test(
        name = name,
        config_rule = qemu_ovmf_phases_config,
        timeout = timeout,
        tags = tags,
        image = image,
        phases = json.encode(phases),
        target_disks = json.encode(target_disks),
        scripts = [
            "@rules_mkosi//mkosi/private:gpt_partitions.py",
            "@rules_mkosi//mkosi/private:partition_metadata.py",
        ],
        **(kwargs | _secure_boot_firmware(secure_boot))
    )
