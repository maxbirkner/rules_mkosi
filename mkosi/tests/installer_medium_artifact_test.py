"""Checks the installation media of a release and of its Secure Boot signed image against the images themselves.

Each medium must have the image's partitions followed by a pristine ESP that holds the image's ESP byte for byte, and
an ESP that differs from the image's only by the target selector, the loader.conf default of the "Install" profile, and
the UKI's file name without its boot counter.
"""

import hashlib
import json
import pathlib
import struct
import sys
import unittest
from typing import Any

import rules_mkosi_esp_manifest as esp_manifest

from mkosi.private import gpt_partitions, partition_metadata
from mkosi.tests.runfile_paths import resolve_runfile

_SLOT_LABEL = "rules-mkosi-installer_1"
_DEFAULT = "default rules-mkosi-installer_1.efi@rules-mkosi-install"
_UKI = "EFI/Linux/rules-mkosi-installer_1+3.efi"
_UNCOUNTED_UKI = "EFI/Linux/rules-mkosi-installer_1.efi"
_INSTALLER_CONF = "rules-mkosi/installer.conf"
_SELECTOR_COMMENT = "# rules_mkosi installation target: one glob over udev's DEVPATH per TargetDevpath= line.\n"
_SELECTOR = _SELECTOR_COMMENT + (
    "TargetDevpath=/devices/pci0000:00/0000:00:06.0/*\nTargetDevpath=/devices/pci0000:00/0000:00:1d.0/*\n"
)


def hash_range(path: pathlib.Path, offset: int, size: int) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        file.seek(offset)
        while size:
            chunk = file.read(min(1 << 20, size))
            assert chunk, path
            digest.update(chunk)
            size -= len(chunk)
    return digest.hexdigest()


def read_esp_files(image: pathlib.Path) -> dict[str, bytes]:
    return {entry.path: esp_manifest.read_esp_file(image, entry.path) for entry in esp_manifest.list_esp_files(image)}


class MediumTest(unittest.TestCase):
    """Compares a medium with the release image that it derives from."""

    medium: pathlib.Path
    image: pathlib.Path
    medium_metadata: dict[str, Any]
    image_metadata: dict[str, Any]
    selector = _SELECTOR_COMMENT

    @classmethod
    def load(cls, paths: list[pathlib.Path]) -> None:
        cls.medium, medium_metadata, cls.image, image_metadata = paths
        cls.medium_metadata = json.loads(medium_metadata.read_text(encoding="utf-8"))
        cls.image_metadata = json.loads(image_metadata.read_text(encoding="utf-8"))

    def test_partition_metadata_projects_the_medium(self) -> None:
        self.assertEqual(self.medium_metadata, partition_metadata.project_image(self.medium, slot_label=_SLOT_LABEL))

    def test_appends_the_pristine_esp(self) -> None:
        *partitions, pristine = self.medium_metadata["partitions"]
        self.assertEqual(self.image_metadata["partitions"], partitions)
        [esp] = [partition for partition in partitions if partition["type_guid"] == gpt_partitions.ESP]
        end = max(partition["start_bytes"] + partition["size_bytes"] for partition in partitions)
        alignment = partition_metadata.ALIGNMENT
        self.assertEqual(
            (gpt_partitions.PRISTINE_ESP_LABEL, gpt_partitions.PRISTINE_ESP, esp["size_bytes"], len(partitions) + 1),
            (pristine["label"], pristine["type_guid"], pristine["size_bytes"], pristine["number"]),
        )
        self.assertEqual(-(-end // alignment) * alignment, pristine["start_bytes"])
        self.assertEqual(
            hash_range(self.image, esp["start_bytes"], esp["size_bytes"]),
            hash_range(self.medium, pristine["start_bytes"], pristine["size_bytes"]),
        )
        _, _, primary, _ = partition_metadata.read_gpt(self.medium)
        entry = (pristine["number"] - 1) * primary["entry_size"]
        self.assertEqual((1 << 1) | (1 << 63), struct.unpack_from("<Q", primary["array"], entry + 48)[0])

    def test_esp_differs_only_by_the_selector_the_default_entry_and_the_uki_name(self) -> None:
        image_files = read_esp_files(self.image)
        medium_files = read_esp_files(self.medium)
        image_files[_UNCOUNTED_UKI] = image_files.pop(_UKI)
        self.assertEqual(self.selector, medium_files.pop(_INSTALLER_CONF).decode())
        loader_conf = image_files.pop("loader/loader.conf").decode().splitlines()
        expected = [line for line in loader_conf if line.split()[:1] != ["default"]] + [_DEFAULT]
        self.assertEqual(expected, medium_files.pop("loader/loader.conf").decode().splitlines())
        self.assertEqual(image_files, medium_files)


class SecureBootMediumTest(MediumTest):
    """Compares the medium of the Secure Boot signed image, which has no target selector, with that image."""

    def test_keeps_secure_boot_enrollment(self) -> None:
        loader_conf = esp_manifest.read_esp_file(self.medium, "loader/loader.conf").decode().splitlines()
        self.assertIn("secure-boot-enroll force", loader_conf)
        self.assertEqual(esp_manifest.read_esp_manifest(self.image), esp_manifest.read_esp_manifest(self.medium))


def main() -> None:
    paths = [resolve_runfile(path) for path in sys.argv[1:9]]
    MediumTest.load(paths[:4])
    MediumTest.selector = _SELECTOR
    SecureBootMediumTest.load(paths[4:])
    SecureBootMediumTest.selector = _SELECTOR_COMMENT
    unittest.main(argv=sys.argv[:1])


if __name__ == "__main__":
    main()
