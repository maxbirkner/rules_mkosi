#!/usr/bin/python3
"""Writes an installation medium: a copy of a release disk image whose ESP boots the release in install mode.

The image is copied sparsely, and three things change:

- A partition labelled rules-mkosi-pristine-esp is appended after the last partition, with a block copy of the ESP as
  built, and the backup GPT moves to the new end of the disk.
- rules-mkosi/installer.conf, the target disk selector, is written into the ESP with the pinned mtools.
- The install-mode addon is written into the ESP, where systemd-stub appends its command line to that of the UKI.

Every other byte of the image stays as built, so the result is deterministic for the same inputs.
"""

import argparse
import hashlib
import json
import os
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
    from mkosi.private import esp_files, installer_addon, partition_metadata
    from mkosi.private import gpt_partitions as gpt
else:
    esp_files = _load_sibling(__file__, "esp_files")
    gpt = _load_sibling(__file__, "gpt_partitions")
    installer_addon = _load_sibling(__file__, "installer_addon")
    partition_metadata = _load_sibling(__file__, "partition_metadata")

INSTALLER_CONF = "rules-mkosi/installer.conf"
# GPT attribute bit 1 asks the firmware not to produce a block I/O protocol for the partition, so it never mounts the
# copy's FAT or boots from it; edk2 skips such partitions. Bit 63 is the Discoverable Partitions "no-auto" flag.
PRISTINE_ESP_ATTRIBUTES = (1 << 1) | (1 << 63)
_CHUNK = 1 << 20


def collect_esp_changes(tree: Path, installer_config: Path, addon: Path, addon_esp_path: str) -> dict[str, Path]:
    """Returns the new ESP files, {ESP path: source file}: the selector and the install-mode addon.

    Raises ValueError if addon is not an install-mode addon.
    """
    installer_addon.read_addon_cmdline(addon.read_bytes())
    files = esp_files.tree_files(tree)
    return {
        esp_files.find_path(files, INSTALLER_CONF) or INSTALLER_CONF: installer_config,
        esp_files.find_path(files, addon_esp_path) or addon_esp_path: addon,
    }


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
        changes = collect_esp_changes(tree, Path(args.installer_config), Path(args.addon), args.addon_esp_path)
        esp_files.write_files(args.tools, scratch, esp_image, tree, changes)
        append_pristine_esp(Path(args.image), output)
        esp_files.copy_range(esp_image, output, 0, esp_image.stat().st_size, offset, sparse=False)
        metadata = json.loads(Path(args.partition_metadata).read_text(encoding="utf-8"))
        projected = project_medium(output, Path(args.image), metadata)
        Path(args.output_partition_metadata).write_text(json.dumps(projected, indent=2, sort_keys=True) + "\n")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def report_errors(function: Callable[[argparse.Namespace], None], args: argparse.Namespace) -> None:
    """Calls function(args) and turns an invalid input or a failed tool into an INSTALLER_MEDIUM_INVALID exit."""
    try:
        function(args)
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
        "installer-config",
        "addon",
        "addon-esp-path",
        "scratch",
        "output",
        "output-partition-metadata",
    ):
        parser.add_argument("--" + name, required=True)
    report_errors(write_medium, parser.parse_args(argv))


if __name__ == "__main__":
    main()
