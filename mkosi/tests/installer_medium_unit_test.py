"""Tests of the installation medium's GPT and ESP changes and of the install addon check, on synthetic inputs."""

import argparse
import os
import pathlib
import struct
import tempfile
import unittest

from mkosi.private import gpt_partitions, installer_addon, installer_medium, partition_metadata
from mkosi.tests import partition_metadata_test as synthetic
from mkosi.tests import pe_fixture

_MIB_SECTORS = partition_metadata.ALIGNMENT // synthetic.SECTOR
# A 2 MiB ESP and a root up to the end of the usable range, so that the medium grows.
_ESP = (1, 2048, 2048 + 2 * _MIB_SECTORS - 1, gpt_partitions.ESP, "esp")
_ROOT = (2, 2048 + 2 * _MIB_SECTORS, synthetic.SECTORS - 2049, gpt_partitions.ROOT_X86_64, "root-x86-64")


def _write_image(path: pathlib.Path, root: synthetic.PartitionEntry = _ROOT) -> bytes:
    """Writes an image with a protective MBR, an ESP of random bytes and a root, and returns the ESP's bytes."""
    raw = synthetic.image([_ESP, root])
    struct.pack_into("<BBBBBBBBII", raw, 446, 0, 0, 2, 0, 0xEE, 0xFF, 0xFF, 0xFF, 1, synthetic.SECTORS - 1)
    raw[510:512] = b"\x55\xaa"
    esp = os.urandom((_ESP[2] - _ESP[1] + 1) * synthetic.SECTOR)
    raw[_ESP[1] * synthetic.SECTOR : _ESP[1] * synthetic.SECTOR + len(esp)] = esp
    path.write_bytes(raw)
    return esp


class AppendPristineEspTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.directory.name)
        self.image = self.root / "image.raw"
        self.medium = self.root / "medium.raw"
        self.esp = _write_image(self.image)
        installer_medium.append_pristine_esp(self.image, self.medium)

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_appends_pristine_esp_after_the_last_partition(self) -> None:
        _, before = partition_metadata.read_partitions(self.image, with_uuids=True)
        _, after = partition_metadata.read_partitions(self.medium, with_uuids=True)
        *kept, pristine = after
        self.assertEqual(before, kept)
        esp_bytes = len(self.esp)
        self.assertEqual(
            (3, gpt_partitions.PRISTINE_ESP, gpt_partitions.PRISTINE_ESP_LABEL, esp_bytes),
            (pristine["number"], pristine["type_guid"], pristine["label"], pristine["size_bytes"]),
        )
        self.assertEqual((_ROOT[2] + 1) * synthetic.SECTOR, pristine["start_bytes"])
        self.assertNotEqual(before[0]["uuid"], pristine["uuid"])
        medium = self.medium.read_bytes()
        self.assertEqual(self.esp, medium[pristine["start_bytes"] : pristine["start_bytes"] + esp_bytes])

    def test_moves_the_backup_gpt_to_the_new_end(self) -> None:
        size, sector_size, primary, backup = partition_metadata.read_gpt(self.medium)
        self.assertEqual(0, size % partition_metadata.ALIGNMENT)
        self.assertEqual(size - sector_size, backup["header_offset"])
        self.assertEqual(primary["array"], backup["array"])
        old_backup = synthetic.SECTORS * synthetic.SECTOR - 3 * synthetic.SECTOR
        self.assertNotIn(b"EFI PART", self.medium.read_bytes()[old_backup : size - sector_size])
        self.assertEqual(size // sector_size - 1, struct.unpack_from("<I", self.medium.read_bytes(), 446 + 12)[0])

    def test_hides_the_pristine_esp_from_firmware(self) -> None:
        _, _, primary, _ = partition_metadata.read_gpt(self.medium)
        attributes = struct.unpack_from("<Q", primary["array"], 2 * primary["entry_size"] + 48)[0]
        self.assertEqual((1 << 1) | (1 << 63), attributes)

    def test_keeps_free_space_after_the_last_partition(self) -> None:
        image, medium = self.root / "short.raw", self.root / "short-medium.raw"
        _write_image(image, (2, _ROOT[1], _ROOT[1] + _MIB_SECTORS - 1, _ROOT[3], _ROOT[4]))
        installer_medium.append_pristine_esp(image, medium)
        _, after = partition_metadata.read_partitions(medium)
        self.assertEqual(4 * partition_metadata.ALIGNMENT, after[-1]["start_bytes"])
        self.assertEqual(image.stat().st_size, medium.stat().st_size)

    def test_is_deterministic(self) -> None:
        again = self.root / "again.raw"
        installer_medium.append_pristine_esp(self.image, again)
        self.assertEqual(self.medium.read_bytes(), again.read_bytes())


def _build_addon(*sections: tuple[str, bytes]) -> bytes:
    return pe_fixture.build_pe([(".sbat", b"sbat,1\n"), *sections])


class AddonTest(unittest.TestCase):
    def test_reads_the_command_line_of_an_install_addon(self) -> None:
        addon = _build_addon((".cmdline", b"rules_mkosi.install=require systemd.volatile=overlay\0"))
        self.assertEqual(
            "rules_mkosi.install=require systemd.volatile=overlay", installer_addon.read_addon_cmdline(addon)
        )

    def test_rejects_binaries_that_are_not_install_addons(self) -> None:
        for name, data in (
            ("UKI", _build_addon((".linux", b"kernel"), (".cmdline", b"rules_mkosi.install=require"))),
            ("no .cmdline", _build_addon()),
            ("two .cmdline", _build_addon((".cmdline", b"rules_mkosi.install=require"), (".cmdline", b"quiet"))),
            ("other command line", _build_addon((".cmdline", b"rules_mkosi.installer=require quiet"))),
            ("not PE", b"MZ" + bytes(62)),
        ):
            with self.subTest(name), self.assertRaises(ValueError):
                installer_addon.read_addon_cmdline(data)

    def test_places_the_selector_and_the_addon_on_the_esp(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "tree/loader").mkdir(parents=True)
            addon, selector = root / "addon.efi", root / "installer.conf"
            addon.write_bytes(_build_addon((".cmdline", b"rules_mkosi.install=force")))
            selector.write_text("TargetDevpath=/devices/*\n")
            changes = installer_medium.collect_esp_changes(root / "tree", selector, addon, "loader/addons/a.addon.efi")
            self.assertEqual({"rules-mkosi/installer.conf": selector, "loader/addons/a.addon.efi": addon}, changes)
            addon.write_bytes(_build_addon((".cmdline", b"quiet")))
            with self.assertRaisesRegex(ValueError, "does not set rules_mkosi.install="):
                installer_medium.collect_esp_changes(root / "tree", selector, addon, "loader/addons/a.addon.efi")

    def test_reports_an_invalid_medium(self) -> None:
        def fail(_: argparse.Namespace) -> None:
            raise ValueError("the addon is not a PE/COFF binary")

        with self.assertRaisesRegex(SystemExit, r"^INSTALLER_MEDIUM_INVALID: the addon is not a PE/COFF binary"):
            installer_medium.report_errors(fail, argparse.Namespace())


if __name__ == "__main__":
    unittest.main()
