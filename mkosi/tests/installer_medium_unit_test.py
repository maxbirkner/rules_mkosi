"""Tests of the installation medium's GPT, boot entry pattern and checks of the release, on synthetic inputs."""

import argparse
import fnmatch
import hashlib
import json
import os
import pathlib
import struct
import tempfile
import unittest

from mkosi.private import gpt_partitions, installer_medium, partition_metadata
from mkosi.tests import partition_metadata_test as synthetic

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


class BootEntryPatternTest(unittest.TestCase):
    def test_strips_the_boot_counter(self) -> None:
        for name in ("os_1+3.efi", "os_1+2-1.efi", "os_1+0-3.efi", "os_1.efi"):
            self.assertEqual("os_1.efi", installer_medium.strip_boot_counter(name), name)
        self.assertEqual("os_1+git.efi", installer_medium.strip_boot_counter("os_1+git.efi"))

    def test_matches_only_the_install_profile(self) -> None:
        pattern = installer_medium.build_boot_entry_pattern("os_1.efi", "rules-mkosi-install")
        self.assertEqual("os_1.efi@rules-mkosi-install", pattern)
        # systemd-boot names entries "<file name>@<profile ID>" and globs like fnmatch for these characters.
        self.assertTrue(fnmatch.fnmatchcase("os_1.efi@rules-mkosi-install", pattern))
        for entry_id in ("os_1.efi", "os_1.efi@rules-mkosi-install-erase", "os_1.efi@2"):
            self.assertFalse(fnmatch.fnmatchcase(entry_id, pattern), entry_id)

    def test_escapes_pattern_syntax(self) -> None:
        self.assertEqual(r"a\[1]\*\?.efi@id", installer_medium.build_boot_entry_pattern("a[1]*?.efi", "id"))


class InstallProfileTest(unittest.TestCase):
    def test_accepts_a_release_with_an_install_profile(self) -> None:
        installer_medium.check_install_profile(
            {"profiles": [{"index": 0, "id": "main"}, {"index": 1, "id": "rules-mkosi-install"}]}
        )

    def test_rejects_a_release_without_one(self) -> None:
        for profiles in (None, [{"index": 0, "id": "main"}], [{"index": 0, "id": "rules-mkosi-install"}]):
            with self.assertRaises(installer_medium.InstallerProfileMissingError):
                installer_medium.check_install_profile({"profiles": profiles})

    def test_reports_the_missing_profile(self) -> None:
        def fail(_: argparse.Namespace) -> None:
            installer_medium.check_install_profile({"profiles": [{"index": 0, "id": "main"}]})

        with self.assertRaisesRegex(SystemExit, r"^INSTALLER_PROFILE_MISSING: .*profiles are \[main\]"):
            installer_medium.report_errors(fail, argparse.Namespace())


class FindUkiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.tree = pathlib.Path(self.directory.name)
        (self.tree / "EFI/Linux").mkdir(parents=True)
        (self.tree / "EFI/BOOT").mkdir(parents=True)
        (self.tree / "EFI/BOOT/BOOTX64.EFI").write_bytes(b"boot loader")

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_finds_the_unsigned_uki_by_its_digest(self) -> None:
        (self.tree / "EFI/Linux/os_1+3.efi").write_bytes(b"uki")
        (self.tree / "EFI/Linux/other.efi").write_bytes(b"other")
        self.assertEqual(
            "EFI/Linux/os_1+3.efi", installer_medium.find_uki(self.tree, hashlib.sha256(b"uki").hexdigest())
        )

    def test_finds_the_signed_uki_through_the_esp_manifest(self) -> None:
        (self.tree / "EFI/Linux/os_1+3.efi").write_bytes(b"signed")
        (self.tree / "loader").mkdir()
        replaced = {
            "unsigned_sha256": hashlib.sha256(b"uki").hexdigest(),
            "signed_sha256": hashlib.sha256(b"signed").hexdigest(),
        }
        (self.tree / "loader/rules_mkosi-secure-boot.json").write_text(json.dumps({"replaced": [replaced]}))
        self.assertEqual("EFI/Linux/os_1+3.efi", installer_medium.find_uki(self.tree, replaced["unsigned_sha256"]))

    def test_rejects_an_esp_without_the_uki(self) -> None:
        with self.assertRaisesRegex(ValueError, "found none"):
            installer_medium.find_uki(self.tree, hashlib.sha256(b"boot loader").hexdigest())


if __name__ == "__main__":
    unittest.main()
