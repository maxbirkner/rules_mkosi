#!/usr/bin/python3
"""Project deterministic UKI section metadata and verify its root-hash linkage."""

import argparse
import hashlib
import json
import runpy
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import pefile

_load_sibling = runpy.run_path(str(Path(__file__).with_name("sibling_loader.py")))["load_sibling"]
if TYPE_CHECKING:
    from mkosi.private import devicetree
else:
    devicetree = _load_sibling(__file__, "devicetree")

# ukify embeds one device tree as .dtb, which systemd-stub always installs, or several as .dtbauto, of which it installs
# the one whose root compatible string matches the hardware.
_DEVICETREE_SECTIONS = (".dtb", ".dtbauto")
_REQUIRED_SECTIONS = frozenset({".linux", ".initrd", ".cmdline", ".osrel"})


@dataclass
class _SectionGroup:
    """The sections of a UKI before its first .profile section (the base profile), or those that one .profile starts."""

    sections: list[dict[str, str | int]] = field(default_factory=list)
    data: dict[str, bytes] = field(default_factory=dict)


def project(uki_path: str | Path, root_hash_path: str | Path | None = None) -> dict[str, object]:
    """Returns the metadata of the UKI at uki_path: its base sections and the sections of each of its profiles.

    The .profile sections of a multi-profile UKI each start a profile, and systemd-stub combines the sections of the
    selected profile with the base sections of other names. Each profile, or the base of a UKI without profiles, must
    have the sections of a bootable UKI and, if root_hash_path names the dm-verity root hash, a .cmdline with
    roothash=<root hash>. Raises ValueError otherwise.
    """
    data = Path(uki_path).read_bytes()
    pe = pefile.PE(data=data, fast_load=True)
    base = _SectionGroup()
    profiles: list[_SectionGroup] = []
    devicetrees: list[dict[str, object]] = []
    for section in pe.sections:
        name = section.Name.rstrip(b"\0").decode("ascii")
        content = section.get_data()
        if name == ".profile":
            profiles.append(_SectionGroup())
        group = profiles[-1] if profiles else base
        group.sections.append({"name": name, "sha256": hashlib.sha256(content).hexdigest(), "size": len(content)})
        group.data[name] = content
        if name in _DEVICETREE_SECTIONS:
            devicetrees.append(describe_devicetree_section(name, content))
    root_hash = read_root_hash(root_hash_path) if root_hash_path else None
    if not profiles:
        check_command_line(base.data, root_hash, "UKI")
    return {
        "devicetrees": devicetrees,
        "format_version": "mkosi-uki-metadata-v3",
        "profiles": [describe_profile(index, profile, base, root_hash) for index, profile in enumerate(profiles)],
        "root_hash": root_hash,
        "sections": sorted(base.sections, key=lambda item: item["name"]),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def read_root_hash(path: str | Path) -> str:
    """Returns the lowercase hexadecimal dm-verity root hash in the file at path; raises ValueError otherwise."""
    root_hash = Path(path).read_text().strip().lower()
    if not root_hash or any(c not in "0123456789abcdef" for c in root_hash):
        raise ValueError("dm-verity root hash is not lowercase hexadecimal")
    return root_hash


def check_command_line(sections: dict[str, bytes], root_hash: str | None, subject: str) -> str:
    """Returns the .cmdline of sections after checking that they make a bootable UKI that links root_hash.

    subject names the UKI or profile in the ValueError that this raises for missing sections or a .cmdline without
    roothash=<root_hash>.
    """
    missing = sorted(_REQUIRED_SECTIONS - sections.keys())
    if missing:
        raise ValueError("{} is missing required sections: {}".format(subject, ", ".join(missing)))
    cmdline = sections[".cmdline"].rstrip(b"\0").decode("utf-8")
    if root_hash is not None and "roothash={}".format(root_hash) not in cmdline.split():
        raise ValueError("{} .cmdline does not link the declared dm-verity root hash".format(subject))
    return cmdline


def describe_profile(
    index: int, profile: _SectionGroup, base: _SectionGroup, root_hash: str | None
) -> dict[str, object]:
    """Returns the ID, title, own sections and effective command line of the profile with the given index.

    The profile's own sections replace the base sections of the same name. Raises ValueError if the combined sections
    are not bootable or their .cmdline does not link root_hash.
    """
    fields = parse_profile_fields(profile.data[".profile"])
    profile_id = fields.get("ID")
    subject = "UKI profile @{}{}".format(index, " ({})".format(profile_id) if profile_id else "")
    return {
        "cmdline": check_command_line(base.data | profile.data, root_hash, subject),
        "id": profile_id,
        "index": index,
        "sections": sorted(profile.sections, key=lambda item: item["name"]),
        "title": fields.get("TITLE"),
    }


def parse_profile_fields(content: bytes) -> dict[str, str]:
    """Returns the KEY=value fields of a .profile section, which uses the os-release syntax, without their quotes."""
    fields = {}
    for line in content.rstrip(b"\0").decode("utf-8").splitlines():
        key, separator, value = line.strip().partition("=")
        if not separator:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        fields[key] = value
    return fields


def describe_devicetree_section(name: str, content: bytes) -> dict[str, object]:
    """Returns the root compatible strings, size and SHA-256 of the device tree in a UKI section.

    The digest covers the device tree's own bytes, without the section's padding, so it equals the digest of the .dtb
    file that ukify embedded. Raises ValueError for a blob that is not a device tree, or a .dtbauto section that
    systemd-stub could never select because its root node has no compatible string.
    """
    try:
        tree = devicetree.parse_device_tree(content)
    except devicetree.DeviceTreeError as error:
        raise ValueError("UKI {} section: {}".format(name, error)) from error
    if name == ".dtbauto" and not tree.compatible:
        raise ValueError("UKI .dtbauto section has no root compatible string, so systemd-stub never selects it")
    blob = content[: tree.size]
    return {
        "compatible": list(tree.compatible),
        "section": name,
        "sha256": hashlib.sha256(blob).hexdigest(),
        "size": tree.size,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--uki", required=True)
    parser.add_argument("--root-hash")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        metadata = project(args.uki, args.root_hash)
    except (OSError, UnicodeError, ValueError, pefile.PEFormatError) as error:
        raise SystemExit("UKI_METADATA_INVALID: {}".format(error)) from error
    Path(args.output).write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
