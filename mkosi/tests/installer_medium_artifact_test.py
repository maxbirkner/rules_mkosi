"""Checks the installation media of a release and of its Secure Boot signed image against the images themselves.

Each medium must have the image's partitions followed by a pristine ESP that holds the image's ESP byte for byte, and
an ESP that differs from the image's only by the target selector and the install addon. The addons of both install
modes must be addons, with the expected command line, and building one twice must give the same bytes.
"""

import hashlib
import json
import pathlib
import struct
import sys
import unittest
from typing import Any

import rules_mkosi_esp_manifest as esp_manifest

from mkosi.private import gpt_partitions, installer_addon, partition_metadata, secure_boot
from mkosi.tests.runfile_paths import resolve_runfile

_SLOT_LABEL = "rules-mkosi-profiles_1"
_ADDON = "loader/addons/rules-mkosi-install.addon.efi"
_INSTALLER_CONF = "rules-mkosi/installer.conf"
_INSTALL_MODE = (
    "systemd.volatile=overlay rd.systemd.mask=systemd-repart.service systemd.mask=systemd-repart.service "
    "systemd.mask=systemd-bless-boot.service systemd.unit=rules-mkosi-install.target"
)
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
    addon: pathlib.Path
    image: pathlib.Path
    medium_metadata: dict[str, Any]
    image_metadata: dict[str, Any]
    selector = _SELECTOR_COMMENT

    @classmethod
    def load(cls, paths: list[pathlib.Path]) -> None:
        cls.medium, medium_metadata, cls.addon, cls.image, image_metadata = paths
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
        # The image's ESP has no addon, so neither has the pristine ESP that the target gets.
        self.assertEqual(
            hash_range(self.image, esp["start_bytes"], esp["size_bytes"]),
            hash_range(self.medium, pristine["start_bytes"], pristine["size_bytes"]),
        )
        self.assertNotIn(_ADDON, read_esp_files(self.image))
        _, _, primary, _ = partition_metadata.read_gpt(self.medium)
        entry = (pristine["number"] - 1) * primary["entry_size"]
        self.assertEqual((1 << 1) | (1 << 63), struct.unpack_from("<Q", primary["array"], entry + 48)[0])

    def test_esp_differs_only_by_the_selector_and_the_addon(self) -> None:
        image_files = read_esp_files(self.image)
        medium_files = read_esp_files(self.medium)
        self.assertEqual(self.selector, medium_files.pop(_INSTALLER_CONF).decode())
        self.assertEqual(self.addon.read_bytes(), medium_files.pop(_ADDON))
        self.assertEqual(image_files, medium_files)

    def test_addon_appends_the_install_mode(self) -> None:
        addon = self.addon.read_bytes()
        self.assertEqual("rules_mkosi.install=require " + _INSTALL_MODE, installer_addon.read_addon_cmdline(addon))
        names = [name for name, _ in secure_boot.read_pe_sections(addon)]
        self.assertNotIn(".linux", names)
        self.assertIn(".sbat", names)


class SecureBootMediumTest(MediumTest):
    """Compares the medium of the Secure Boot signed image, which has a signed addon and no selector, with the image."""

    def test_keeps_secure_boot_enrollment(self) -> None:
        loader_conf = esp_manifest.read_esp_file(self.medium, "loader/loader.conf").decode().splitlines()
        self.assertIn("secure-boot-enroll force", loader_conf)
        self.assertEqual(esp_manifest.read_esp_manifest(self.image), esp_manifest.read_esp_manifest(self.medium))

    def test_addon_is_signed(self) -> None:
        secure_boot.parse_pe(self.addon.read_bytes(), True)


class AddonTest(unittest.TestCase):
    """Checks the addons of both install modes."""

    unsigned: pathlib.Path
    again: pathlib.Path
    erase: pathlib.Path

    def test_is_reproducible(self) -> None:
        self.assertEqual(self.unsigned.read_bytes(), self.again.read_bytes())

    def test_erase_addon_forces_the_installation(self) -> None:
        cmdline = installer_addon.read_addon_cmdline(self.erase.read_bytes())
        self.assertEqual("rules_mkosi.install=force " + _INSTALL_MODE, cmdline)


def main() -> None:
    paths = [resolve_runfile(path) for path in sys.argv[1:13]]
    MediumTest.load(paths[:5])
    MediumTest.selector = _SELECTOR
    SecureBootMediumTest.load(paths[5:10])
    SecureBootMediumTest.selector = _SELECTOR_COMMENT
    AddonTest.unsigned, AddonTest.again, AddonTest.erase = paths[2], paths[10], paths[11]
    unittest.main(argv=sys.argv[:1])


if __name__ == "__main__":
    main()
