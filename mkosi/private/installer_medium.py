#!/usr/bin/python3
"""Writes an installation medium: a copy of a release disk image that boots the release's "Install" UKI profile.

The image is copied sparsely, and three things change:

- A partition labelled rules-mkosi-pristine-esp is appended after the last partition, with a block copy of the ESP as
  built, and the backup GPT moves to the new end of the disk.
- rules-mkosi/installer.conf, the target disk selector, is written into the ESP with the pinned mtools.
- loader/loader.conf gets a `default` that matches the boot entry of the "Install" profile of the release's UKI, whose
  boot counter, if any, is removed from its file name on the medium.

Every other byte of the image stays as built, so the result is deterministic for the same inputs.

systemd-boot 257.0 to 257.9 and 258.0 name the entry of a UKI profile "<file name>@<profile ID>", with the boot
counter in the file name, 257.10 to 257.13 and 258.1 drop the counter and with it the profile suffix, so that every
profile of a boot-counted UKI has the same entry ID, and 259 names it "<file name without counter>@<profile ID>". Only
the entry of a UKI without a boot counter has the same ID "<file name>@<profile ID>" in all of them.
"""

import argparse
import hashlib
import json
import os
import re
import runpy
import shutil
import struct
import subprocess
import uuid
import zlib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

_load_sibling = runpy.run_path(str(Path(__file__).with_name("sibling_loader.py")))["load_sibling"]
if TYPE_CHECKING:
    from mkosi.private import esp_files, partition_metadata
    from mkosi.private import gpt_partitions as gpt
else:
    esp_files = _load_sibling(__file__, "esp_files")
    gpt = _load_sibling(__file__, "gpt_partitions")
    partition_metadata = _load_sibling(__file__, "partition_metadata")

INSTALL_PROFILE_ID = "rules-mkosi-install"
INSTALLER_CONF = "rules-mkosi/installer.conf"
# GPT attribute bit 1 asks the firmware not to produce a block I/O protocol for the partition, so it never mounts the
# copy's FAT or boots from it; edk2 skips such partitions. Bit 63 is the Discoverable Partitions "no-auto" flag.
PRISTINE_ESP_ATTRIBUTES = (1 << 1) | (1 << 63)
_ESP_MANIFEST = "loader/rules_mkosi-secure-boot.json"
_UKI_DIRECTORY = "efi/linux/"
# The "+LEFT" or "+LEFT-DONE" boot counter that systemd-boot parses at the end of a UKI's file name.
_BOOT_COUNTER = re.compile(r"\+[0-9]+(?:-[0-9]+)?$")
# The characters that systemd-boot's efi_fnmatch() treats as pattern syntax.
_PATTERN_SYNTAX = re.compile(r"([\\*?\[])")
_CHUNK = 1 << 20


class InstallerProfileMissingError(ValueError):
    """The release's UKI has no "Install" profile for the medium to boot."""


def check_install_profile(uki_metadata: Mapping[str, Any]) -> None:
    """Raises InstallerProfileMissingError unless the UKI metadata lists a profile with the ID INSTALL_PROFILE_ID.

    The profile must not be the UKI's default profile 0, whose boot entry has no profile suffix.
    """
    profiles = uki_metadata.get("profiles") or []
    if not any(profile.get("id") == INSTALL_PROFILE_ID and profile.get("index", 0) > 0 for profile in profiles):
        raise InstallerProfileMissingError(
            "the release's UKI has no profile with ID={} after its default profile; its profiles are [{}]".format(
                INSTALL_PROFILE_ID, ", ".join(str(profile.get("id")) for profile in profiles)
            )
        )


def strip_boot_counter(uki_name: str) -> str:
    """Returns the file name uki_name, such as "os_1+3.efi", without the boot counter that systemd-boot parses."""
    stem, suffix = uki_name[: -len(".efi")], uki_name[-len(".efi") :]
    counter = _BOOT_COUNTER.search(stem)
    return stem[: counter.start()] + suffix if counter else uki_name


def build_boot_entry_pattern(uki_name: str, profile_id: str) -> str:
    """Returns the loader.conf `default` pattern of the boot entry of profile_id of the UKI EFI/Linux/<uki_name>.

    uki_name must have no boot counter, so that every systemd-boot since 257 names the entry
    "<uki_name>@<profile_id>". systemd-boot matches the pattern with efi_fnmatch(), so its pattern syntax is escaped.
    """
    return "{}@{}".format(_PATTERN_SYNTAX.sub(r"\\\1", uki_name), profile_id)


def _compute_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while chunk := file.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def find_uki(tree: Path, uki_sha256: str) -> str:
    """Returns the ESP path below EFI/Linux of the UKI with the digest uki_sha256 or of its signed replacement.

    A secure_boot_signed_image records the digest of the signed UKI that replaced the unsigned one in its ESP manifest.
    """
    files = esp_files.tree_files(tree)
    digests = {uki_sha256}
    manifest = esp_files.find_path(files, _ESP_MANIFEST)
    if manifest:
        replaced = json.loads((tree / manifest).read_text(encoding="utf-8")).get("replaced", [])
        digests.update(entry["signed_sha256"] for entry in replaced if entry["unsigned_sha256"] == uki_sha256)
    found = [
        path
        for path in files
        if path.lower().startswith(_UKI_DIRECTORY)
        and path.lower().endswith(".efi")
        and "/" not in path[len(_UKI_DIRECTORY) :]
        and _compute_sha256(tree / path) in digests
    ]
    if len(found) != 1:
        raise ValueError("the ESP must hold the release's UKI once in EFI/Linux, found {}".format(found or "none"))
    return found[0]


def _collect_esp_changes(
    scratch: Path, tree: Path, uki_metadata: Mapping[str, Any], installer_config: Path
) -> tuple[dict[str, Path], dict[str, str]]:
    """Returns the new ESP files, {ESP path: source file}, and the renamed ones, {ESP path: new ESP path}.

    The new files are the selector and loader.conf with the default entry; the UKI loses its boot counter.
    """
    files = esp_files.tree_files(tree)
    uki = find_uki(tree, uki_metadata["sha256"])
    uncounted = str(Path(uki).with_name(strip_boot_counter(Path(uki).name)))
    if uncounted != uki and esp_files.find_path(files, uncounted):
        raise ValueError("the ESP holds both {} and {}".format(uki, uncounted))
    pattern = build_boot_entry_pattern(Path(uncounted).name, INSTALL_PROFILE_ID)
    loader_conf_path, content = esp_files.set_loader_option(tree, "default", pattern)
    loader_conf = scratch / "loader.conf"
    loader_conf.write_text(content, encoding="utf-8")
    changes = {
        loader_conf_path: loader_conf,
        esp_files.find_path(files, INSTALLER_CONF) or INSTALLER_CONF: installer_config,
    }
    return changes, {uki: uncounted} if uncounted != uki else {}


def _build_pristine_entry(primary: "partition_metadata.GptHeader", esp_number: int, first: int, last: int) -> bytes:
    """Returns the GPT entry of the pristine ESP, whose UUID is derived from the ESP's UUID."""
    size = primary["entry_size"]
    esp_uuid = primary["array"][(esp_number - 1) * size + 16 : (esp_number - 1) * size + 32]
    unique = uuid.UUID(bytes=hashlib.sha256(gpt.PRISTINE_ESP_LABEL.encode() + esp_uuid).digest()[:16], version=4)
    entry = uuid.UUID(gpt.PRISTINE_ESP).bytes_le + unique.bytes_le
    entry += struct.pack("<QQQ", first, last, PRISTINE_ESP_ATTRIBUTES) + gpt.PRISTINE_ESP_LABEL.encode("utf-16-le")
    return entry.ljust(size, b"\0")


def _build_gpt_header(primary: "partition_metadata.GptHeader", lbas: tuple[int, int, int, int], array: bytes) -> bytes:
    """Returns primary's header with the (current, backup, last usable, partition array) LBAs and array's CRC."""
    current, backup, last_usable, entries_lba = lbas
    header = bytearray(primary["raw_header"])
    struct.pack_into("<QQ", header, 24, current, backup)
    struct.pack_into("<Q", header, 48, last_usable)
    struct.pack_into("<Q", header, 72, entries_lba)
    struct.pack_into("<I", header, 88, zlib.crc32(array))
    struct.pack_into("<I", header, 16, 0)
    struct.pack_into("<I", header, 16, zlib.crc32(header[: primary["header_size"]]))
    return bytes(header)


def _resize_protective_mbr(mbr: bytes, last_lba: int) -> bytes:
    """Returns mbr with its protective 0xEE partition covering LBA 1 to last_lba, as far as 32 bits reach."""
    result = bytearray(mbr)
    for offset in range(446, 510, 16):
        if result[offset + 4] == 0xEE:
            struct.pack_into("<I", result, offset + 12, min(last_lba, 0xFFFFFFFF))
    return bytes(result)


def write_gpt(path: Path, sector_size: int, primary: "partition_metadata.GptHeader", entry: tuple[int, bytes]) -> None:
    """Writes the GPT of primary with the (number, bytes) entry added, with its backup at the end of path."""
    number, entry_bytes = entry
    size = primary["entry_size"]
    array = bytearray(primary["array"])
    array[(number - 1) * size : number * size] = entry_bytes
    last_lba = os.path.getsize(path) // sector_size - 1
    backup_entries = last_lba - -(-len(array) // sector_size)
    with open(path, "r+b") as image:
        mbr = image.read(512)
        image.seek(0)
        image.write(_resize_protective_mbr(mbr, last_lba))
        image.seek(primary["header_offset"])
        image.write(_build_gpt_header(primary, (1, last_lba, backup_entries - 1, primary["entries_lba"]), bytes(array)))
        image.seek(primary["array_offset"])
        image.write(array)
        image.seek(backup_entries * sector_size)
        image.write(array)
        image.seek(last_lba * sector_size)
        image.write(_build_gpt_header(primary, (last_lba, 1, backup_entries - 1, backup_entries), bytes(array)))


def _align_up(value: int) -> int:
    return -(-value // partition_metadata.ALIGNMENT) * partition_metadata.ALIGNMENT


def append_pristine_esp(image: Path, output: Path) -> None:
    """Copies image to output with a pristine ESP partition appended, which holds a block copy of the image's ESP."""
    image_size, sector_size, primary, backup = partition_metadata.read_gpt(image)
    _, partitions = partition_metadata.read_partitions(image)
    [esp] = [partition for partition in partitions if partition["type_guid"] == gpt.ESP]
    number = max(partition["number"] for partition in partitions) + 1
    if number > primary["count"]:
        raise ValueError("the GPT has no free entry for the pristine ESP")
    start = _align_up(max(partition["start_bytes"] + partition["size_bytes"] for partition in partitions))
    array_bytes = -(-primary["count"] * primary["entry_size"] // sector_size) * sector_size
    medium_size = max(image_size, _align_up(start + esp["size_bytes"] + array_bytes + sector_size))
    output.unlink(missing_ok=True)
    esp_files.copy_range(image, output, 0, image_size)
    with open(output, "r+b") as medium:
        medium.seek(backup["array_offset"])
        medium.write(bytes(image_size - backup["array_offset"]))
        medium.truncate(medium_size)
    esp_files.copy_range(image, output, esp["start_bytes"], esp["size_bytes"], start)
    first = start // sector_size
    entry = _build_pristine_entry(primary, esp["number"], first, first + esp["size_bytes"] // sector_size - 1)
    write_gpt(output, sector_size, primary, (number, entry))


def _hash_range(path: Path, offset: int, size: int) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        file.seek(offset)
        while size:
            chunk = file.read(min(_CHUNK, size))
            if not chunk:
                raise ValueError("{} ends before byte {}".format(path, offset + size))
            digest.update(chunk)
            size -= len(chunk)
    return digest.hexdigest()


def _find_slot_label(metadata: Mapping[str, Any]) -> str | None:
    """Returns the label of the populated root slot of a versioned A/B image's partition metadata, or None."""
    partitions = metadata["partitions"]
    if not all("uuid" in partition for partition in partitions):
        return None
    root = gpt.root_types(metadata["architecture"]).root
    return next((p["label"] for p in partitions if p["type_guid"] == root and p["label"] != gpt.EMPTY_SLOT_LABEL), None)


def project_medium(output: Path, image: Path, metadata: Mapping[str, Any]) -> dict[str, Any]:
    """Returns the partition metadata of the medium after checking that it extends the image's by the pristine ESP."""
    projected = partition_metadata.project_image(
        output, metadata["firmware"], _find_slot_label(metadata), metadata["architecture"]
    )
    *partitions, pristine = projected["partitions"]
    [esp] = [partition for partition in metadata["partitions"] if partition["type_guid"] == gpt.ESP]
    if partitions != metadata["partitions"] or (pristine["label"], pristine["type_guid"], pristine["size_bytes"]) != (
        gpt.PRISTINE_ESP_LABEL,
        gpt.PRISTINE_ESP,
        esp["size_bytes"],
    ):
        raise ValueError("the medium's partitions are not the image's followed by the pristine ESP")
    if _hash_range(output, pristine["start_bytes"], esp["size_bytes"]) != _hash_range(
        image, esp["start_bytes"], esp["size_bytes"]
    ):
        raise ValueError("the pristine ESP does not hold the bytes of the image's ESP")
    return projected


def write_medium(args: argparse.Namespace) -> None:
    """Writes the medium and its partition metadata from the release image of args."""
    uki_metadata = json.loads(Path(args.uki_metadata).read_text(encoding="utf-8"))
    check_install_profile(uki_metadata)
    scratch = Path(args.scratch)
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(mode=0o700, parents=True)
    output = Path(args.output)
    try:
        esp_image = scratch / "esp.img"
        offset = esp_files.extract_esp(args.image, args.partition_metadata, esp_image)
        tree = scratch / "tree"
        esp_files.run_script(
            args.tools, scratch, [esp_files.copy_tree_command(args.tools, esp_image, tree)], {"TZ": "UTC"}
        )
        changes, renames = _collect_esp_changes(scratch, tree, uki_metadata, Path(args.installer_config))
        esp_files.write_files(args.tools, scratch, esp_image, tree, changes, renames)
        append_pristine_esp(Path(args.image), output)
        esp_files.copy_range(esp_image, output, 0, esp_image.stat().st_size, offset, sparse=False)
        metadata = json.loads(Path(args.partition_metadata).read_text(encoding="utf-8"))
        projected = project_medium(output, Path(args.image), metadata)
        Path(args.output_partition_metadata).write_text(json.dumps(projected, indent=2, sort_keys=True) + "\n")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def report_errors(function: Callable[[argparse.Namespace], None], args: argparse.Namespace) -> None:
    """Calls function(args) and turns a missing "Install" profile or another invalid input into a classified exit."""
    try:
        function(args)
    except InstallerProfileMissingError as error:
        raise SystemExit(
            "INSTALLER_PROFILE_MISSING: {}; add a UKI profile with ID={} to the release".format(
                error, INSTALL_PROFILE_ID
            )
        ) from error
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, json.JSONDecodeError) as error:
        detail = getattr(error, "stderr", None)
        if isinstance(detail, bytes):
            detail = detail.decode(errors="replace")
        raise SystemExit("INSTALLER_MEDIUM_INVALID: {}".format(detail or error)) from error


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "tools",
        "image",
        "partition-metadata",
        "uki-metadata",
        "installer-config",
        "scratch",
        "output",
        "output-partition-metadata",
    ):
        parser.add_argument("--" + name, required=True)
    report_errors(write_medium, parser.parse_args(argv))


if __name__ == "__main__":
    main()
