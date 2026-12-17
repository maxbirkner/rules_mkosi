"""Focused tests for raw GPT validation and normalized projection."""

import ast
import contextlib
import inspect
import io
import json
import os
import struct
import sys
import tempfile
import unittest
import uuid
import zlib
from collections.abc import Callable
from typing import Any
from unittest import mock

from mkosi.private import gpt_partitions, partition_metadata

SECTOR = 512
SECTORS = 32768
COUNT = 8
ENTRY_SIZE = 128
# A partition table entry as (slot, first LBA, last LBA, type GUID, label).
PartitionEntry = tuple[int, int, int, str, str]


def _header(current: int, backup: int, entries_lba: int, array: bytes | bytearray, **overrides: int) -> bytearray:
    values = {
        "revision": 0x10000,
        "header_size": 92,
        "first_usable": 2048,
        "last_usable": SECTORS - 2049,
        "count": COUNT,
        "entry_size": ENTRY_SIZE,
    }
    values.update(overrides)
    result = bytearray(SECTOR)
    result[:8] = b"EFI PART"
    struct.pack_into(
        "<IIIIQQQQ16sQIII",
        result,
        8,
        values["revision"],
        values["header_size"],
        0,
        0,
        current,
        backup,
        values["first_usable"],
        values["last_usable"],
        uuid.UUID("12345678-1234-5678-9abc-def012345678").bytes_le,
        entries_lba,
        values["count"],
        values["entry_size"],
        zlib.crc32(array),
    )
    struct.pack_into("<I", result, 16, zlib.crc32(result[: values["header_size"]]))
    return result


def image(
    entries: list[PartitionEntry] | None = None,
    primary_overrides: dict[str, int] | None = None,
    backup_overrides: dict[str, int] | None = None,
) -> bytearray:
    array = bytearray(COUNT * ENTRY_SIZE)
    if entries is None:
        entries = [(2, 2048, 4095, gpt_partitions.ROOT_X86_64, "root-x86-64")]
    for slot, first, last, type_guid, label in entries:
        offset = (slot - 1) * ENTRY_SIZE
        array[offset : offset + 16] = uuid.UUID(type_guid).bytes_le
        array[offset + 16 : offset + 32] = uuid.uuid4().bytes_le
        struct.pack_into("<QQQ", array, offset + 32, first, last, 0)
        encoded = label.encode("utf-16-le")
        array[offset + 56 : offset + 56 + len(encoded)] = encoded
    raw = bytearray(SECTORS * SECTOR)
    primary_lba = 2
    backup_lba = SECTORS - 3
    raw[primary_lba * SECTOR : primary_lba * SECTOR + len(array)] = array
    raw[backup_lba * SECTOR : backup_lba * SECTOR + len(array)] = array
    raw[SECTOR : 2 * SECTOR] = _header(1, SECTORS - 1, primary_lba, array, **(primary_overrides or {}))
    raw[-SECTOR:] = _header(SECTORS - 1, 1, backup_lba, array, **(backup_overrides or {}))
    return raw


def _recrc_header(raw: bytearray, offset: int) -> None:
    header = bytearray(raw[offset : offset + SECTOR])
    header[16:20] = b"\0" * 4
    struct.pack_into("<I", raw, offset + 16, zlib.crc32(header[:92]))


def _rewrite_arrays(raw: bytearray, mutate: Callable[[bytearray], object]) -> None:
    for array_offset in (2 * SECTOR, (SECTORS - 3) * SECTOR):
        array = bytearray(raw[array_offset : array_offset + COUNT * ENTRY_SIZE])
        mutate(array)
        raw[array_offset : array_offset + len(array)] = array
        header_offset = SECTOR if array_offset == 2 * SECTOR else (SECTORS - 1) * SECTOR
        struct.pack_into("<I", raw, header_offset + 88, zlib.crc32(array))
        _recrc_header(raw, header_offset)


class ProjectionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.directory.name, "image.raw")

    def tearDown(self) -> None:
        self.directory.cleanup()

    def project(self, raw: bytes | bytearray) -> dict[str, Any]:
        with open(self.path, "wb") as output:
            output.write(raw)
        return partition_metadata.project_image(self.path)

    def digest(self, raw: bytes | bytearray) -> str:
        with open(self.path, "wb") as output:
            output.write(raw)
        return partition_metadata.canonical_image_sha256(self.path)

    def test_canonical_digest_covers_partition_payload(self) -> None:
        original = image()
        changed = bytearray(original)
        changed[2048 * SECTOR + 123] ^= 1
        self.assertNotEqual(self.digest(original), self.digest(changed))

    def test_canonical_digest_normalizes_only_gpt_identity_and_crcs(self) -> None:
        original = image()
        changed = bytearray(original)
        replacement_disk_guid = uuid.uuid4().bytes_le
        for header_offset in (SECTOR, (SECTORS - 1) * SECTOR):
            changed[header_offset + 56 : header_offset + 72] = replacement_disk_guid
            _recrc_header(changed, header_offset)
        replacement_partition_guid = uuid.uuid4().bytes_le
        _rewrite_arrays(
            changed,
            lambda array: array.__setitem__(
                slice(ENTRY_SIZE + 16, ENTRY_SIZE + 32),
                replacement_partition_guid,
            ),
        )
        self.assertEqual(self.digest(original), self.digest(changed))

    def test_canonical_digest_preserves_partition_semantics(self) -> None:
        original = image()
        mutations = {
            "attributes": lambda array: struct.pack_into("<Q", array, ENTRY_SIZE + 48, 1),
            "lba": lambda array: struct.pack_into("<QQ", array, ENTRY_SIZE + 32, 4096, 6143),
        }
        for name, mutation in mutations.items():
            with self.subTest(name=name):
                changed = bytearray(original)
                _rewrite_arrays(changed, mutation)
                self.assertNotEqual(self.digest(original), self.digest(changed))

        invalid_mutations = {
            "type_guid": lambda array: array.__setitem__(
                slice(ENTRY_SIZE, ENTRY_SIZE + 16),
                uuid.UUID("0fc63daf-8483-4772-8e79-3d69d8477de4").bytes_le,
            ),
            "label": lambda array: array.__setitem__(
                slice(ENTRY_SIZE + 56, ENTRY_SIZE + 80),
                "not-the-root".encode("utf-16-le"),
            ),
        }
        for name, mutation in invalid_mutations.items():
            with self.subTest(name=name):
                changed = bytearray(original)
                _rewrite_arrays(changed, mutation)
                with self.assertRaises(ValueError):
                    self.digest(changed)

    def write_dense_image(self, count: int) -> None:
        sectors = 2048 * (count + 2)
        array = bytearray(count * ENTRY_SIZE)
        for slot in range(count):
            offset = slot * ENTRY_SIZE
            array[offset : offset + 16] = uuid.UUID(
                gpt_partitions.ROOT_X86_64 if slot == 0 else "0fc63daf-8483-4772-8e79-3d69d8477de4"
            ).bytes_le
            first = 2048 * (slot + 1)
            struct.pack_into("<QQ", array, offset + 32, first, first + 2047)
            label = ("root-x86-64" if slot == 0 else "data-{}".format(slot)).encode("utf-16-le")
            array[offset + 56 : offset + 56 + len(label)] = label
        array_sectors = (len(array) + SECTOR - 1) // SECTOR
        backup_array_lba = sectors - 1 - array_sectors
        primary = _header(
            1,
            sectors - 1,
            2,
            array,
            count=count,
            first_usable=2048,
            last_usable=sectors - 2049,
        )
        backup = _header(
            sectors - 1,
            1,
            backup_array_lba,
            array,
            count=count,
            first_usable=2048,
            last_usable=sectors - 2049,
        )
        with open(self.path, "wb") as output:
            output.truncate(sectors * SECTOR)
            output.seek(SECTOR)
            output.write(primary)
            output.seek(2 * SECTOR)
            output.write(array)
            output.seek(backup_array_lba * SECTOR)
            output.write(array)
            output.seek((sectors - 1) * SECTOR)
            output.write(backup)

    def test_sparse_slots_and_identifier_normalization(self) -> None:
        projected = self.project(image())
        self.assertEqual(2, projected["partitions"][0]["number"])
        self.assertNotIn("disk_guid", projected)
        self.assertNotIn("unique_guid", projected["partitions"][0])

    def test_bios_firmware_requires_bios_boot_partition(self) -> None:
        entries = [
            (1, 2048, 4095, gpt_partitions.BIOS_BOOT, "BIOS Boot"),
            (2, 4096, 6143, gpt_partitions.ROOT_X86_64, "root-x86-64"),
        ]
        with open(self.path, "wb") as output:
            output.write(image(entries=entries))
        projected = partition_metadata.project_image(self.path, "bios")
        self.assertEqual("bios", projected["firmware"])
        self.assertEqual(gpt_partitions.BIOS_BOOT, projected["partitions"][0]["type_guid"])

        with open(self.path, "wb") as output:
            output.write(image())
        with self.assertRaisesRegex(ValueError, "BIOS boot partition"):
            partition_metadata.project_image(self.path, "bios")

    def test_dense_table_uses_one_linear_entry_scan(self) -> None:
        self.write_dense_image(512)
        projected = partition_metadata.project_image(self.path)
        self.assertEqual(512, len(projected["partitions"]))

        tree = ast.parse(inspect.getsource(partition_metadata._used_entries))
        slot_loop = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.For) and isinstance(node.target, ast.Name) and node.target.id == "slot"
        )
        nested_loops = [
            node
            for statement in slot_loop.body
            for node in ast.walk(statement)
            if isinstance(node, (ast.For, ast.While))
        ]
        self.assertEqual([], nested_loops)

    def test_each_header_and_array_copy_is_checked(self) -> None:
        for offset in (SECTOR + 24, (SECTORS - 1) * SECTOR + 24, 2 * SECTOR, (SECTORS - 3) * SECTOR):
            with self.subTest(offset=offset):
                raw = image()
                raw[offset] ^= 1
                with self.assertRaisesRegex(ValueError, "CRC"):
                    self.project(raw)

    def test_consistent_crc_protected_copies_are_required(self) -> None:
        raw = image()
        backup_array = (SECTORS - 3) * SECTOR
        raw[backup_array + 56] ^= 1
        struct.pack_into(
            "<I",
            raw,
            (SECTORS - 1) * SECTOR + 88,
            zlib.crc32(raw[backup_array : backup_array + COUNT * ENTRY_SIZE]),
        )
        _recrc_header(raw, (SECTORS - 1) * SECTOR)
        with self.assertRaisesRegex(ValueError, "arrays disagree"):
            self.project(raw)

        raw = image()
        raw[(SECTORS - 1) * SECTOR + 56] ^= 1
        _recrc_header(raw, (SECTORS - 1) * SECTOR)
        with self.assertRaisesRegex(ValueError, "disk_guid"):
            self.project(raw)

    def test_truncation_and_non_divisible_size(self) -> None:
        for raw in (image()[:-SECTOR], image()[:-1]):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                self.project(raw)

    def test_hostile_count_entry_size_and_array_location(self) -> None:
        cases = [
            {"count": partition_metadata._MAX_ENTRIES + 1},
            {"entry_size": 8192},
        ]
        for overrides in cases:
            with self.subTest(overrides=overrides), self.assertRaisesRegex(ValueError, "hostile|oversized"):
                self.project(image(primary_overrides=overrides))
        raw = image()
        struct.pack_into("<Q", raw, SECTOR + 72, SECTORS - 1)
        _recrc_header(raw, SECTOR)
        with self.assertRaisesRegex(ValueError, "outside|location"):
            self.project(raw)

    def test_reciprocal_and_usable_bounds(self) -> None:
        for overrides in (
            {"first_usable": SECTORS},
            {"last_usable": SECTORS - 1},
        ):
            with self.subTest(overrides=overrides), self.assertRaisesRegex(ValueError, "usable"):
                self.project(image(primary_overrides=overrides))
        raw = image()
        struct.pack_into("<Q", raw, SECTOR + 32, 7)
        _recrc_header(raw, SECTOR)
        with self.assertRaisesRegex(ValueError, "reciprocal"):
            self.project(raw)

    def test_partition_rules(self) -> None:
        wrong = "0fc63daf-8483-4772-8e79-3d69d8477de4"
        cases = [
            ([], "exactly one"),
            ([(2, 2049, 4095, gpt_partitions.ROOT_X86_64, "root-x86-64")], "aligned"),
            ([(2, 1024, 4095, gpt_partitions.ROOT_X86_64, "root-x86-64")], "usable"),
            ([(2, 2048, 4095, wrong, "root-x86-64")], "exactly one"),
            ([(2, 2048, 4095, gpt_partitions.ROOT_X86_64, "wrong")], "label"),
            (
                [
                    (2, 2048, 4095, gpt_partitions.ROOT_X86_64, "root-x86-64"),
                    (5, 3072, 5119, wrong, "data"),
                ],
                "overlaps",
            ),
            (
                [
                    (2, 4096, 6143, gpt_partitions.ROOT_X86_64, "root-x86-64"),
                    (5, 2048, 4095, wrong, "data"),
                ],
                "out of order",
            ),
        ]
        for entries, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.project(image(entries=entries))

    def test_table_reader_returns_every_entry_field_without_requiring_alignment(self) -> None:
        raw = image(entries=[(2, 2049, 4095, gpt_partitions.ROOT_X86_64, "root-x86-64")])
        _rewrite_arrays(
            raw, lambda array: array.__setitem__(slice(128 + 48, 128 + 56), (1 << 60).to_bytes(8, "little"))
        )
        with open(self.path, "wb") as output:
            output.write(raw)
        sector_size, [entry] = partition_metadata.read_table(self.path)
        self.assertEqual(512, sector_size)
        self.assertEqual(
            (2, "root-x86-64", gpt_partitions.ROOT_X86_64, 2049 * 512, 2047 * 512, 1 << 60),
            (
                entry["number"],
                entry["label"],
                entry["type_guid"],
                entry["start_bytes"],
                entry["size_bytes"],
                entry["attributes"],
            ),
        )
        self.assertEqual(
            str(uuid.UUID(bytes_le=bytes(raw[2 * SECTOR + 128 + 16 : 2 * SECTOR + 128 + 32]))), entry["uuid"]
        )
        with open(self.path, "wb") as output:
            output.write(
                image(
                    entries=[
                        (2, 2048, 4095, gpt_partitions.ROOT_X86_64, "root-x86-64"),
                        (5, 3072, 5119, gpt_partitions.ROOT_X86_64, "data"),
                    ]
                )
            )
        with self.assertRaisesRegex(ValueError, "^partition 5 overlaps partition 2$"):
            partition_metadata.read_table(self.path)

    def project_slots(self, entries: list[PartitionEntry], slot_label: str = "ab_1") -> dict[str, Any]:
        with open(self.path, "wb") as output:
            output.write(image(entries=entries))
        return partition_metadata.project_image(self.path, slot_label=slot_label)

    def ab_entries(
        self, root_label: str = "ab_1", verity_label: str = "ab_1_verity", inactive_root_last: int = 8191
    ) -> list[PartitionEntry]:
        verity = gpt_partitions.ROOT_X86_64_VERITY
        return [
            (2, 2048, 4095, gpt_partitions.ROOT_X86_64, root_label),
            (3, 4096, 6143, verity, verity_label),
            (4, 6144, inactive_root_last, gpt_partitions.ROOT_X86_64, "_empty"),
            (5, 10240, 12287, verity, "_empty"),
        ]

    def test_versioned_slots_record_partition_uuids(self) -> None:
        projected = self.project_slots(self.ab_entries())
        self.assertEqual(
            ["ab_1", "ab_1_verity", "_empty", "_empty"],
            [partition["label"] for partition in projected["partitions"]],
        )
        uuids = [uuid.UUID(partition["uuid"]) for partition in projected["partitions"]]
        self.assertEqual(4, len(set(uuids)))

    def test_unversioned_projection_omits_partition_uuids(self) -> None:
        projected = self.project(image())
        self.assertNotIn("uuid", projected["partitions"][0])

    def test_versioned_slot_rules(self) -> None:
        cases = [
            (self.ab_entries(root_label="ab_2"), "populated root partition labelled 'ab_1'"),
            (self.ab_entries(verity_label="ab_1-verity"), "populated verity partition labelled 'ab_1_verity'"),
            (self.ab_entries(root_label="root-x86-64"), "populated root partition"),
            (
                [*self.ab_entries()[:2], (4, 6144, 8191, gpt_partitions.ROOT_X86_64, "ab_0")],
                "exactly one populated root",
            ),
            (self.ab_entries()[:1], "exactly one populated verity"),
            (self.ab_entries(inactive_root_last=7167), "inactive root slots must be at least as large"),
        ]
        for entries, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.project_slots(entries)

    def test_arm64_images_have_arm64_root_partitions(self) -> None:
        arm64 = [(2, 2048, 4095, gpt_partitions.ROOT_ARM64, "root-arm64")]
        with open(self.path, "wb") as output:
            output.write(image(entries=arm64))
        projected = partition_metadata.project_image(self.path, architecture="arm64")
        self.assertEqual("arm64", projected["architecture"])
        self.assertEqual(gpt_partitions.ROOT_ARM64, projected["partitions"][0]["type_guid"])
        with self.assertRaisesRegex(ValueError, "exactly one Linux x86-64 root partition"):
            partition_metadata.project_image(self.path)
        with open(self.path, "wb") as output:
            output.write(image())
        self.assertEqual("amd64", partition_metadata.project_image(self.path)["architecture"])
        with self.assertRaisesRegex(ValueError, "exactly one Linux arm64 root partition"):
            partition_metadata.project_image(self.path, architecture="arm64")
        with self.assertRaisesRegex(ValueError, "unsupported image architecture 'armhf'"):
            partition_metadata.project_image(self.path, architecture="armhf")

    def test_arm64_slots_use_the_arm64_root_and_verity_types(self) -> None:
        entries = [
            (2, 2048, 4095, gpt_partitions.ROOT_ARM64, "ab_1"),
            (3, 4096, 6143, gpt_partitions.ROOT_ARM64_VERITY, "ab_1_verity"),
            (4, 6144, 8191, gpt_partitions.ROOT_ARM64, "_empty"),
        ]
        with open(self.path, "wb") as output:
            output.write(image(entries=entries))
        projected = partition_metadata.project_image(self.path, slot_label="ab_1", architecture="arm64")
        self.assertEqual(3, len(projected["partitions"]))
        self.assertEqual(64, len(partition_metadata.canonical_image_sha256(self.path, "ab_1", "arm64")))
        with self.assertRaisesRegex(ValueError, "populated root partition labelled 'ab_1'"):
            partition_metadata.project_image(self.path, slot_label="ab_1")

    def test_inactive_slots_are_optional(self) -> None:
        projected = self.project_slots(self.ab_entries()[:2])
        self.assertEqual(2, len(projected["partitions"]))

    def test_canonical_digest_validates_versioned_slots(self) -> None:
        with open(self.path, "wb") as output:
            output.write(image(entries=self.ab_entries()))
        self.assertEqual(64, len(partition_metadata.canonical_image_sha256(self.path, slot_label="ab_1")))
        with self.assertRaisesRegex(ValueError, "exactly one Linux x86-64 root partition"):
            partition_metadata.canonical_image_sha256(self.path)
        with self.assertRaisesRegex(ValueError, "populated root partition labelled 'ab_2'"):
            partition_metadata.canonical_image_sha256(self.path, slot_label="ab_2")

    def run_main(
        self, version_content: bytes, entries: list[PartitionEntry] | None = None, image_id: str = "ab"
    ) -> dict[str, Any]:
        with open(self.path, "wb") as output:
            output.write(image(entries=entries or self.ab_entries()))
        version_file = os.path.join(self.directory.name, "version.txt")
        with open(version_file, "wb") as output:
            output.write(version_content)
        metadata = os.path.join(self.directory.name, "partitions.json")
        argv = [
            "partition_metadata.py",
            "--image",
            self.path,
            "--output",
            metadata,
            "--slot-label-image-id",
            image_id,
            "--image-version-file",
            version_file,
        ]
        with mock.patch.object(sys, "argv", argv):
            partition_metadata.main()
        with open(metadata, encoding="utf-8") as projected:
            return json.load(projected)

    def test_slot_label_version_is_read_from_file(self) -> None:
        projected = self.run_main(b"1\n")
        self.assertEqual(
            ["ab_1", "ab_1_verity", "_empty", "_empty"],
            [partition["label"] for partition in projected["partitions"]],
        )
        with self.assertRaisesRegex(ValueError, "populated root partition labelled 'ab_2'"):
            self.run_main(b"2")

    def test_version_file_label_beyond_gpt_limit_is_rejected(self) -> None:
        # 'ab_<version>_verity' is 37 characters, one more than a GPT partition name holds.
        with self.assertRaisesRegex(
            SystemExit,
            "IMAGE_VERSION_INVALID: invalid image_version_file .*'ab_123456789012345678901234567_verity' is 37 "
            "characters, but GPT partition names are limited to 36",
        ):
            self.run_main(b"123456789012345678901234567\n")

    def test_invalid_version_file_is_rejected(self) -> None:
        for content in (b"", b"\n", b"1-2\n", b"1\n\n", b" 1"):
            with (
                self.subTest(content=content),
                self.assertRaisesRegex(SystemExit, "IMAGE_VERSION_INVALID: invalid image_version_file"),
            ):
                self.run_main(content)


def _fat_boot_sector(size_bytes: int, sector_bytes: int = 4096, fat16: bool = False) -> bytes:
    """Returns the boot sector of a FAT file system with one sector per cluster and two FATs that fit the clusters.

    systemd-repart formats ESPs as FAT32 with 4096-byte sectors and clusters.
    """
    reserved = 32
    total_sectors = size_bytes // sector_bytes
    fat_sectors = -(-(total_sectors + 2) * (2 if fat16 else 4) // sector_bytes)
    sector = bytearray(SECTOR)
    struct.pack_into(
        "<HBHBHHBH",
        sector,
        11,
        sector_bytes,
        1,
        reserved,
        2,
        512 if fat16 else 0,
        0,
        0xF8,
        fat_sectors if fat16 else 0,
    )
    # mkfs.fat stores a sector count that fits 16 bits in the 16-bit field.
    struct.pack_into("<H", sector, 19, total_sectors if total_sectors < 0x10000 else 0)
    struct.pack_into("<II", sector, 32, 0 if total_sectors < 0x10000 else total_sectors, 0 if fat16 else fat_sectors)
    sector[510:512] = b"\x55\xaa"
    return bytes(sector)


class EspClusterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = os.path.join(self.directory.name, "image.raw")

    def write_image(self, boot_sector: bytes) -> None:
        raw = image(
            entries=[
                (1, 2048, 4095, gpt_partitions.ESP, "esp"),
                (2, 4096, 6143, gpt_partitions.ROOT_X86_64, "root-x86-64"),
            ]
        )
        raw[2048 * SECTOR : 2049 * SECTOR] = boot_sector
        with open(self.path, "wb") as output:
            output.write(raw)

    def test_rejects_a_fat32_esp_that_uefi_firmware_does_not_mount(self) -> None:
        self.write_image(_fat_boot_sector(256 * 1024 * 1024))
        with self.assertRaisesRegex(
            partition_metadata.EspTooSmallError, "ESP partition 1 is FAT32 with 65374 clusters of 4096 bytes.*257M"
        ):
            partition_metadata.project_image(self.path)

    def test_reads_a_16_bit_sector_count(self) -> None:
        # 192 MiB of 4096-byte sectors, the ESP of rules_mkosi's BIOS images.
        self.write_image(_fat_boot_sector(192 * 1024 * 1024))
        with self.assertRaisesRegex(partition_metadata.EspTooSmallError, "FAT32 with 49022 clusters of 4096 bytes"):
            partition_metadata.project_image(self.path)

    def test_leaves_the_esp_of_bios_images_to_grub(self) -> None:
        raw = image(
            entries=[
                (1, 2048, 4095, gpt_partitions.BIOS_BOOT, "bios"),
                (2, 4096, 6143, gpt_partitions.ESP, "esp"),
                (3, 6144, 8191, gpt_partitions.ROOT_X86_64, "root-x86-64"),
            ]
        )
        raw[4096 * SECTOR : 4097 * SECTOR] = _fat_boot_sector(192 * 1024 * 1024)
        with open(self.path, "wb") as output:
            output.write(raw)
        self.assertEqual("bios", partition_metadata.project_image(self.path, "bios")["firmware"])

    def test_accepts_fat32_esps_with_enough_clusters(self) -> None:
        for megabytes in (257, 512):
            with self.subTest(megabytes=megabytes):
                self.write_image(_fat_boot_sector(megabytes * 1024 * 1024))
                self.assertEqual("esp", partition_metadata.project_image(self.path)["partitions"][0]["label"])

    def test_leaves_other_esp_contents_to_the_firmware(self) -> None:
        for boot_sector in (_fat_boot_sector(32 * 1024 * 1024, sector_bytes=512, fat16=True), bytes(SECTOR)):
            with self.subTest(boot_sector=boot_sector[:16]):
                self.write_image(boot_sector)
                self.assertEqual("esp", partition_metadata.project_image(self.path)["partitions"][0]["label"])

    def test_the_build_fails_with_an_image_layout_failure(self) -> None:
        self.write_image(_fat_boot_sector(256 * 1024 * 1024))
        argv = ["partition_metadata.py", "--image", self.path, "--output", self.path + ".json"]
        stderr = io.StringIO()
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
            partition_metadata.main()
        self.assertIn("IMAGE_LAYOUT_FAILURE: ESP partition 1 is FAT32 with 65374 clusters", stderr.getvalue())
        self.assertIn("Action: enlarge the partition", stderr.getvalue())
        self.assertFalse(os.path.exists(self.path + ".json"))


if __name__ == "__main__":
    unittest.main()
