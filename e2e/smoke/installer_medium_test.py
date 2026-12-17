"""Checks a consumer's installation medium against the release image that it derives from.

The medium must have the image's partitions followed by a pristine copy of its ESP, and the target selector and the
install addon on its ESP.
"""

import json
import mmap
import pathlib
import sys

import rules_mkosi_esp_manifest as esp_manifest

_PRISTINE_ESP = ("rules-mkosi-pristine-esp", "d71184bb-51e4-4ece-9f9e-1eb46f515241")
_ESP_TYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
_SELECTOR = "TargetDevpath=/devices/pci0000:00/0000:00:06.0/*"
_ADDON = "loader/addons/rules-mkosi-install.addon.efi"


def compare_ranges(first: pathlib.Path, first_offset: int, second: pathlib.Path, second_offset: int, size: int) -> bool:
    """Returns whether size bytes at first_offset of first equal those at second_offset of second."""
    with (
        open(first, "rb") as one,
        open(second, "rb") as other,
        mmap.mmap(one.fileno(), 0, access=mmap.ACCESS_READ) as a,
        mmap.mmap(other.fileno(), 0, access=mmap.ACCESS_READ) as b,
    ):
        return a[first_offset : first_offset + size] == b[second_offset : second_offset + size]


def main() -> None:
    addon, medium, medium_metadata_path, image, image_metadata_path = map(pathlib.Path, sys.argv[1:6])
    medium_metadata = json.loads(medium_metadata_path.read_text(encoding="utf-8"))
    image_metadata = json.loads(image_metadata_path.read_text(encoding="utf-8"))
    *partitions, pristine = medium_metadata["partitions"]
    assert partitions == image_metadata["partitions"], medium_metadata
    [esp] = [partition for partition in partitions if partition["type_guid"] == _ESP_TYPE]
    assert (pristine["label"], pristine["type_guid"]) == _PRISTINE_ESP, pristine
    assert pristine["size_bytes"] == esp["size_bytes"], pristine
    assert compare_ranges(medium, pristine["start_bytes"], image, esp["start_bytes"], esp["size_bytes"])
    selector = esp_manifest.read_esp_file(medium, "rules-mkosi/installer.conf").decode().splitlines()
    assert selector[1:] == [_SELECTOR], selector
    assert esp_manifest.read_esp_file(medium, _ADDON) == addon.read_bytes()
    assert b"rules_mkosi.install=require " in addon.read_bytes()
    paths = [entry.path for entry in esp_manifest.list_esp_files(image)]
    assert _ADDON not in paths, paths


if __name__ == "__main__":
    main()
