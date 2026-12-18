#!/usr/bin/python3
"""Validate both GPT copies and emit normalized partition metadata."""

import argparse
import hashlib
import json
import os
import runpy
import struct
import uuid
import zlib
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, TypedDict

_load_sibling = runpy.run_path(str(Path(__file__).with_name("sibling_loader.py")))["load_sibling"]
if TYPE_CHECKING:
    from mkosi.private import gpt_partitions as gpt
else:
    gpt = _load_sibling(__file__, "gpt_partitions")

ALIGNMENT = 1024 * 1024
_HEADER_MIN = 92
_MAX_ARRAY_BYTES = 64 * 1024 * 1024
_MAX_ENTRIES = 1024 * 1024
_HASH_CHUNK_BYTES = 1024 * 1024
# The FAT specification makes a file system with fewer clusters FAT12 or FAT16, whatever its boot sector says, so UEFI
# firmware such as edk2's OVMF and AAVMF does not mount a FAT32 ESP with fewer clusters.
FAT32_MIN_CLUSTERS = 65525


class EspTooSmallError(ValueError):
    """An ESP is formatted as FAT32 with too few clusters for UEFI firmware to mount it."""


class _HeaderFields(TypedDict):
    """The location, geometry and partition-array fields of a GPT header."""

    array_crc: int
    backup: int
    count: int
    current: int
    entries_lba: int
    entry_size: int
    first_usable: int
    last_usable: int


class GptHeader(TypedDict):
    """A validated GPT header with its raw bytes and partition array."""

    array: bytes
    array_offset: int
    count: int
    disk_guid: bytes
    entry_size: int
    entries_lba: int
    first_usable: int
    header_offset: int
    header_size: int
    last_usable: int
    raw_header: bytes


class _Partition(TypedDict):
    """The normalized metadata of one populated GPT partition entry."""

    label: str
    number: int
    size_bytes: int
    start_bytes: int
    type_guid: str


class _SlotPartition(_Partition, total=False):
    """A partition of a versioned A/B image, which also records its unique partition GUID."""

    uuid: str


class GptEntry(TypedDict):
    """One used GPT partition entry with every field that a copy of the partition must reproduce."""

    attributes: int
    label: str
    number: int
    size_bytes: int
    start_bytes: int
    type_guid: str
    uuid: str


def _read_exact(image: IO[bytes], offset: int, size: int, image_size: int, description: str) -> bytes:
    if offset < 0 or size < 0 or offset > image_size or size > image_size - offset:
        raise ValueError("{} is outside the image".format(description))
    image.seek(offset)
    value = image.read(size)
    if len(value) != size:
        raise ValueError("{} is truncated".format(description))
    return value


def _require(checks: Iterable[tuple[bool, str]]) -> None:
    """Raises ValueError with the message of the first failed (passed, message) check."""
    for passed, message in checks:
        if not passed:
            raise ValueError(message)


def _check_header_bytes(raw: bytes, sector_size: int, description: str) -> int:
    """Validates the signature, revision, size, CRC and reserved bytes of one GPT header sector."""
    revision, header_size, header_crc = struct.unpack_from("<III", raw, 8)
    checked = bytearray(raw[:header_size])
    checked[16:20] = b"\0" * 4
    _require(
        (
            (raw[:8] == b"EFI PART", "{} has an invalid signature".format(description)),
            (revision == 0x00010000, "{} has unsupported revision".format(description)),
            (_HEADER_MIN <= header_size <= sector_size, "{} has invalid header size".format(description)),
            (zlib.crc32(checked) == header_crc, "{} header CRC mismatch".format(description)),
            (raw[20:24] == b"\0" * 4, "{} has nonzero reserved header bytes".format(description)),
        )
    )
    return header_size


def _check_header_geometry(
    fields: _HeaderFields, lba: int, expected_backup: int, last_lba: int, description: str
) -> None:
    """Validates header locations, the usable range and partition-array bounds before the array is read."""
    _require(
        (
            (
                fields["current"] == lba and fields["backup"] == expected_backup,
                "{} has invalid reciprocal header LBAs".format(description),
            ),
            (lba in (1, last_lba), "{} is not at an expected disk location".format(description)),
            (
                fields["first_usable"] <= fields["last_usable"] < last_lba,
                "{} has invalid usable range".format(description),
            ),
            (0 < fields["count"] <= _MAX_ENTRIES, "{} has hostile partition count".format(description)),
            (
                128 <= fields["entry_size"] <= 4096 and not fields["entry_size"] % 8,
                "{} has hostile partition entry size".format(description),
            ),
            (
                fields["count"] * fields["entry_size"] <= _MAX_ARRAY_BYTES,
                "{} partition array is oversized".format(description),
            ),
        )
    )


def _check_array_location(
    fields: _HeaderFields, lba: int, last_lba: int, array_last_lba: int, description: str
) -> None:
    entries_lba = fields["entries_lba"]
    _require(
        (
            (
                entries_lba >= 2 and array_last_lba < last_lba,
                "{} has invalid partition-array location".format(description),
            ),
            (
                lba != 1 or array_last_lba < fields["first_usable"],
                "primary GPT partition array is not before the usable range",
            ),
            (
                lba != last_lba or entries_lba > fields["last_usable"],
                "backup GPT partition array is not after the usable range",
            ),
        )
    )


def _header_fields(raw: bytes) -> _HeaderFields:
    current, backup, first_usable, last_usable = struct.unpack_from("<QQQQ", raw, 24)
    entries_lba, count, entry_size, array_crc = struct.unpack_from("<QIII", raw, 72)
    return {
        "array_crc": array_crc,
        "backup": backup,
        "count": count,
        "current": current,
        "entries_lba": entries_lba,
        "entry_size": entry_size,
        "first_usable": first_usable,
        "last_usable": last_usable,
    }


def _header(
    image: IO[bytes], image_size: int, sector_size: int, lba: int, expected_backup: int, description: str
) -> GptHeader:
    raw = _read_exact(image, lba * sector_size, sector_size, image_size, description)
    header_size = _check_header_bytes(raw, sector_size, description)
    fields = _header_fields(raw)
    last_lba = image_size // sector_size - 1
    _check_header_geometry(fields, lba, expected_backup, last_lba, description)
    array_size = fields["count"] * fields["entry_size"]
    array_offset = fields["entries_lba"] * sector_size
    array = _read_exact(image, array_offset, array_size, image_size, description + " partition array")
    array_last_lba = fields["entries_lba"] + (array_size + sector_size - 1) // sector_size - 1
    _check_array_location(fields, lba, last_lba, array_last_lba, description)
    if zlib.crc32(array) != fields["array_crc"]:
        raise ValueError("{} partition-array CRC mismatch".format(description))
    return {
        "array": array,
        "array_offset": array_offset,
        "count": fields["count"],
        "disk_guid": raw[56:72],
        "entry_size": fields["entry_size"],
        "entries_lba": fields["entries_lba"],
        "first_usable": fields["first_usable"],
        "header_offset": lba * sector_size,
        "header_size": header_size,
        "last_usable": fields["last_usable"],
        "raw_header": raw,
    }


def _sector_size(image: IO[bytes], image_size: int) -> int:
    candidates = []
    for size in (512, 4096):
        if image_size % size == 0 and image_size >= size * 3:
            image.seek(size)
            if image.read(8) == b"EFI PART":
                candidates.append(size)
    if len(candidates) != 1:
        raise ValueError("image must contain one unambiguous 512- or 4096-byte GPT")
    return candidates[0]


def read_gpt(path: str | Path) -> tuple[int, int, GptHeader, GptHeader]:
    """Returns the image size, the sector size, and the primary and backup headers of the validated GPT of an image.

    Raises ValueError if a header or partition array is invalid or the two copies disagree.
    """
    image_size = os.path.getsize(path)
    with open(path, "rb") as image:
        sector_size = _sector_size(image, image_size)
        last_lba = image_size // sector_size - 1
        primary = _header(image, image_size, sector_size, 1, last_lba, "primary GPT")
        backup = _header(image, image_size, sector_size, last_lba, 1, "backup GPT")
    for field in (
        "disk_guid",
        "first_usable",
        "last_usable",
        "count",
        "entry_size",
    ):
        if primary[field] != backup[field]:
            raise ValueError("GPT copies disagree on {}".format(field))
    if primary["array"] != backup["array"]:
        raise ValueError("GPT partition arrays disagree")
    return image_size, sector_size, primary, backup


def _validate_ab_slots(partitions: Sequence[_Partition], slot_label: str, root_type: str, verity_type: str) -> None:
    """Requires one populated, versioned slot; other root/verity slots must be inactive."""
    expected = {root_type: slot_label, verity_type: slot_label + "_verity"}
    for type_guid, label in expected.items():
        candidates = [entry for entry in partitions if entry["type_guid"] == type_guid]
        populated = [entry for entry in candidates if entry["label"] != gpt.EMPTY_SLOT_LABEL]
        if len(populated) != 1 or populated[0]["label"] != label:
            raise ValueError(
                "A/B image requires exactly one populated {} partition labelled {!r}; found {!r}".format(
                    "root" if type_guid == root_type else "verity",
                    label,
                    sorted(entry["label"] for entry in candidates),
                )
            )
        inactive = [entry for entry in candidates if entry["label"] == gpt.EMPTY_SLOT_LABEL]
        if any(entry["size_bytes"] < populated[0]["size_bytes"] for entry in inactive):
            raise ValueError(
                "inactive {} slots must be at least as large as the populated slot".format(
                    "root" if type_guid == root_type else "verity"
                )
            )


def _check_entry_range(
    number: int, first: int, last: int, primary: GptHeader, previous: tuple[int, int, int] | None
) -> None:
    """Validates one partition extent against the usable range and the previous populated entry."""
    if first > last:
        raise ValueError("partition {} has an invalid range".format(number))
    if first < primary["first_usable"] or last > primary["last_usable"]:
        raise ValueError("partition {} is outside the usable range".format(number))
    if previous is None:
        return
    previous_first, previous_last, previous_number = previous
    if first < previous_first:
        raise ValueError("partition {} is out of order".format(number))
    if first <= previous_last:
        raise ValueError("partition {} overlaps partition {}".format(number, previous_number))


def _decode_label(entry: bytes, number: int) -> str:
    try:
        return entry[56:128].decode("utf-16-le").split("\0", 1)[0]
    except UnicodeDecodeError as error:
        raise ValueError("partition {} has an invalid label".format(number)) from error


def _project_entry(entry: bytes, number: int, first: int, last: int, sector_size: int) -> _SlotPartition:
    start_bytes = first * sector_size
    if start_bytes % ALIGNMENT:
        raise ValueError("partition {} is not 1 MiB aligned".format(number))
    return {
        "label": _decode_label(entry, number),
        "number": number,
        "size_bytes": (last - first + 1) * sector_size,
        "start_bytes": start_bytes,
        "type_guid": str(uuid.UUID(bytes_le=entry[:16])),
    }


def _validate_roots(partitions: Sequence[_Partition], slot_label: str | None, architecture: str) -> None:
    types = gpt.root_types(architecture)
    if slot_label is not None:
        _validate_ab_slots(partitions, slot_label, types.root, types.verity)
        return
    roots = [entry for entry in partitions if entry["type_guid"] == types.root]
    architecture_name = types.name.removeprefix("root-")
    if len(roots) != 1:
        raise ValueError("exactly one Linux {} root partition is required".format(architecture_name))
    if roots[0]["label"] != types.name:
        raise ValueError("Linux {} root partition label must be {}".format(architecture_name, types.name))


def _fat32_geometry(boot_sector: bytes) -> tuple[int, int, int] | None:
    """Returns the cluster bytes, cluster count and minimum bytes for 65525 clusters of a FAT32 boot sector.

    Returns None for a boot sector of another FAT type or of no FAT file system, which other checks report.
    """
    sector_bytes, cluster_sectors, reserved, fats, root_entries, total16, _, fat16_sectors = struct.unpack_from(
        "<HBHBHHBH", boot_sector, 11
    )
    total32, fat_sectors = struct.unpack_from("<II", boot_sector, 32)
    # mkfs.fat stores a sector count that fits 16 bits, such as that of a 192 MiB file system of 4096-byte sectors, in
    # the 16-bit field and 0 in the 32-bit one.
    total_sectors = total16 or total32
    is_fat = boot_sector[510:512] == b"\x55\xaa" and sector_bytes in (512, 1024, 2048, 4096) and cluster_sectors
    if not is_fat or fat16_sectors or root_entries or not fats or not fat_sectors:
        return None
    clusters = (total_sectors - reserved - fats * fat_sectors) // cluster_sectors
    # The FAT of 65525 clusters has an entry of 4 bytes for each cluster and for the two reserved entries.
    minimum_fat_sectors = -(-(FAT32_MIN_CLUSTERS + 2) * 4 // sector_bytes)
    minimum_sectors = reserved + fats * minimum_fat_sectors + FAT32_MIN_CLUSTERS * cluster_sectors
    return cluster_sectors * sector_bytes, clusters, minimum_sectors * sector_bytes


def _validate_esps(path: str | Path, partitions: Sequence[_Partition], firmware: str) -> None:
    """Raises EspTooSmallError if an ESP of a UEFI image is FAT32 with fewer clusters than UEFI firmware mounts.

    GRUB i386-pc reads the ESP of a BIOS image whatever its cluster count.
    """
    if firmware != "uefi":
        return
    with open(path, "rb") as image:
        for partition in partitions:
            if partition["type_guid"] != gpt.ESP or partition["size_bytes"] < 512:
                continue
            image.seek(partition["start_bytes"])
            geometry = _fat32_geometry(image.read(512))
            if geometry is None or geometry[1] >= FAT32_MIN_CLUSTERS:
                continue
            cluster_bytes, clusters, minimum_bytes = geometry
            raise EspTooSmallError(
                "ESP partition {} is FAT32 with {} clusters of {} bytes, but UEFI firmware such as OVMF and AAVMF "
                "mounts FAT32 only with at least {} clusters; set SizeMinBytes= of its mkosi.repart definition to at "
                "least {}M".format(
                    partition["number"], clusters, cluster_bytes, FAT32_MIN_CLUSTERS, -(-minimum_bytes // ALIGNMENT)
                )
            )


def _validate_firmware(partitions: Sequence[_Partition], firmware: str) -> None:
    if firmware == "uefi":
        return
    if firmware != "bios":
        raise ValueError("firmware must be either uefi or bios")
    bios_boot = [entry for entry in partitions if entry["type_guid"] == gpt.BIOS_BOOT]
    if len(bios_boot) != 1:
        raise ValueError("BIOS firmware requires exactly one GPT BIOS boot partition")
    if bios_boot[0]["size_bytes"] < ALIGNMENT:
        raise ValueError("GPT BIOS boot partition must be at least 1 MiB")


def read_partitions(path: str | Path, with_uuids: bool = False) -> tuple[int, list[_SlotPartition]]:
    """Returns the sector size and the used entries of the validated GPT of an image, in table order.

    Raises ValueError if the GPT copies are invalid or disagree, or an entry is out of range, out of order,
    overlapping, not 1 MiB aligned, or has a label that is not UTF-16.
    """
    _, sector_size, primary, _ = read_gpt(path)
    partitions: list[_SlotPartition] = []
    for number, entry, first, last in _used_entries(primary):
        partitions.append(_project_entry(entry, number, first, last, sector_size))
        if with_uuids:
            partitions[-1]["uuid"] = str(uuid.UUID(bytes_le=entry[16:32]))
    return sector_size, partitions


def _used_entries(primary: GptHeader) -> Iterator[tuple[int, bytes, int, int]]:
    """Yields the number, bytes, first and last LBA of each used entry, after checking that it is in range and order."""
    entry_size = primary["entry_size"]
    previous: tuple[int, int, int] | None = None
    # One linear scan over the entry array; hostile tables can declare up to _MAX_ENTRIES entries.
    for slot in range(primary["count"]):
        entry = primary["array"][slot * entry_size : (slot + 1) * entry_size]
        if entry[:16] == b"\0" * 16:
            continue
        number = slot + 1
        first, last = struct.unpack_from("<QQ", entry, 32)
        _check_entry_range(number, first, last, primary, previous)
        previous = (first, last, number)
        yield number, entry, first, last


def read_table(path: str | Path) -> tuple[int, list[GptEntry]]:
    """Returns the sector size and the used entries of the validated GPT of a disk, in table order.

    Unlike read_partitions, it returns every field of an entry, including the unique partition GUID and the attribute
    bits, and does not require 1 MiB alignment, which a disk that another tool partitioned need not have. Raises
    ValueError if the GPT copies are invalid or disagree, or an entry is out of range, out of order, overlapping, or has
    a label that is not UTF-16.
    """
    _, sector_size, primary, _ = read_gpt(path)
    return sector_size, [
        {
            "attributes": struct.unpack_from("<Q", entry, 48)[0],
            "label": _decode_label(entry, number),
            "number": number,
            "size_bytes": (last - first + 1) * sector_size,
            "start_bytes": first * sector_size,
            "type_guid": str(uuid.UUID(bytes_le=entry[:16])),
            "uuid": str(uuid.UUID(bytes_le=entry[16:32])),
        }
        for number, entry, first, last in _used_entries(primary)
    ]


def project_image(
    path: str | Path, firmware: str = "uefi", slot_label: str | None = None, architecture: str = "amd64"
) -> dict[str, Any]:
    """Returns the validated partition metadata of an image of the Debian architecture."""
    sector_size, partitions = read_partitions(path, with_uuids=slot_label is not None)
    _validate_roots(partitions, slot_label, architecture)
    _validate_firmware(partitions, firmware)
    _validate_esps(path, partitions, firmware)
    return {
        "architecture": architecture,
        "firmware": firmware,
        "format_version": "mkosi-partition-metadata-v1",
        "partitions": partitions,
        "sector_size": sector_size,
    }


def _canonical_header(header: GptHeader, array_crc: int) -> bytes:
    result = bytearray(header["raw_header"])
    result[16:20] = b"\0" * 4
    result[56:72] = b"\0" * 16
    struct.pack_into("<I", result, 88, array_crc)
    struct.pack_into("<I", result, 16, zlib.crc32(result[: header["header_size"]]))
    return bytes(result)


def _hash_bytes(image: IO[bytes], digest: "hashlib._Hash", size: int) -> None:
    """Feeds the next size bytes of image into digest in bounded chunks."""
    while size:
        chunk = image.read(min(_HASH_CHUNK_BYTES, size))
        if not chunk:
            raise ValueError("raw image is truncated while hashing")
        digest.update(chunk)
        size -= len(chunk)


def _hash_with_patches(path: str | Path, image_size: int, patches: Iterable[tuple[int, bytes]]) -> str:
    digest = hashlib.sha256()
    cursor = 0
    with open(path, "rb") as image:
        for offset, replacement in sorted(patches):
            if offset < cursor:
                raise ValueError("canonical GPT patches overlap")
            _hash_bytes(image, digest, offset - cursor)
            image.seek(len(replacement), os.SEEK_CUR)
            digest.update(replacement)
            cursor = offset + len(replacement)
        _hash_bytes(image, digest, image_size - cursor)
    return digest.hexdigest()


def canonical_image_sha256(path: str | Path, slot_label: str | None = None, architecture: str = "amd64") -> str:
    """Hashes every image byte after normalizing only GPT identity and CRC fields.

    slot_label is the expected label of a versioned A/B image's populated root slot, as for project_image.
    """
    project_image(path, slot_label=slot_label, architecture=architecture)
    image_size, _, primary, backup = read_gpt(path)
    normalized = bytearray(primary["array"])
    for slot in range(primary["count"]):
        offset = slot * primary["entry_size"]
        normalized[offset + 16 : offset + 32] = b"\0" * 16
    array = bytes(normalized)
    array_crc = zlib.crc32(array)
    patches = [
        (primary["header_offset"], _canonical_header(primary, array_crc)),
        (primary["array_offset"], array),
        (backup["array_offset"], array),
        (backup["header_offset"], _canonical_header(backup, array_crc)),
    ]
    return _hash_with_patches(path, image_size, patches)


def _image_version_from_file(path: str, slot_label_image_id: str) -> str:
    """Returns the validated version in path using the sibling image_version.py helper.

    The helper is loaded only here, so modules that import this one for GPT projection do not need it.
    """
    image_version = _load_sibling(__file__, "image_version")
    try:
        return image_version.read_image_version(path, slot_label_image_id)
    except (OSError, ValueError) as error:
        raise SystemExit("IMAGE_VERSION_INVALID: {}".format(error)) from None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--firmware", choices=("uefi", "bios"), default="uefi")
    parser.add_argument("--architecture", choices=gpt.ARCHITECTURES, default="amd64")
    slot = parser.add_mutually_exclusive_group()
    slot.add_argument("--slot-label")
    slot.add_argument(
        "--slot-label-image-id",
        help="image id of the populated slot label '<image id>_<version>', with the --image-version-file version",
    )
    parser.add_argument("--image-version-file")
    args = parser.parse_args()
    if (args.slot_label_image_id is None) != (args.image_version_file is None):
        parser.error("--slot-label-image-id and --image-version-file must be given together")
    slot_label = args.slot_label
    if args.slot_label_image_id is not None:
        image_version = _image_version_from_file(args.image_version_file, args.slot_label_image_id)
        slot_label = "{}_{}".format(args.slot_label_image_id, image_version)
    try:
        metadata = project_image(args.image, args.firmware, slot_label, args.architecture)
    except EspTooSmallError as error:
        _load_sibling(__file__, "diagnostics").fail("IMAGE_LAYOUT_FAILURE", str(error))
    Path(args.output).write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
