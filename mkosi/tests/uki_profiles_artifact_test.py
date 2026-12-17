"""Proves that a release UKI with a consumer profile describes both profiles with the root hash on their command lines,
and that its update payload and Secure Boot signed disk image carry it as one PE file.
"""

import hashlib
import json
import os
import pathlib
import sys
from typing import Any

import rules_mkosi_esp_manifest as esp_manifest

from mkosi.private import uki_metadata
from mkosi.tests.runfile_paths import resolve_runfile

_UKI_ESP_PATH = "EFI/Linux/rules-mkosi-profiles_1.efi"
_CONSUMER_ARGUMENT = "rules_mkosi.test_profile=consumer"


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_profiles(metadata: dict[str, Any], root_hash: str) -> None:
    """Checks that the default profile has the base command line and the consumer profile extends it."""
    assert metadata["format_version"] == "mkosi-uki-metadata-v3", metadata["format_version"]
    assert metadata["root_hash"] == root_hash, metadata["root_hash"]
    main, consumer = metadata["profiles"]
    assert (main["index"], main["id"], main["title"]) == (0, "main", None), main
    assert [section["name"] for section in main["sections"]] == [".profile"], main
    arguments = main["cmdline"].split()
    assert arguments == ["roothash=" + root_hash, "console=ttyS0", "systemd.unit=poweroff.target"], arguments
    assert (consumer["index"], consumer["id"], consumer["title"]) == (1, "rules-mkosi-consumer", "Consumer profile")
    assert [section["name"] for section in consumer["sections"]] == [".cmdline", ".profile"], consumer
    assert consumer["cmdline"].split() == [*arguments, _CONSUMER_ARGUMENT], consumer["cmdline"]
    assert [section["name"] for section in metadata["sections"]].count(".cmdline") == 1, metadata["sections"]


def check_signed_image(signed_image: pathlib.Path, signed_uki: bytes, unsigned: dict[str, Any]) -> None:
    """Checks that the signed disk image boots the signed UKI, which keeps every profile of the unsigned one."""
    assert esp_manifest.read_esp_file(signed_image, _UKI_ESP_PATH) == signed_uki
    manifest = esp_manifest.read_esp_manifest(signed_image)
    replaced = {entry["esp_path"]: entry for entry in manifest["replaced"]}
    assert replaced[_UKI_ESP_PATH]["signed_sha256"] == compute_sha256(signed_uki), replaced
    copy = pathlib.Path(os.environ["TEST_TMPDIR"]) / "signed.efi"
    copy.write_bytes(signed_uki)
    signed = uki_metadata.project(copy)["profiles"]
    assert isinstance(signed, list), signed
    assert [(p["id"], p["cmdline"], p["sections"]) for p in signed] == [
        (p["id"], p["cmdline"], p["sections"]) for p in unsigned["profiles"]
    ], signed


def main() -> None:
    raw_image, uki, metadata_path, root_hash_path, payload, signed_image = (
        resolve_runfile(path) for path in sys.argv[1:7]
    )
    # The signed import of the UKI is its .efi file and its metadata.
    [signed_uki] = [resolve_runfile(path) for path in sys.argv[7:] if path.endswith(".efi")]
    metadata = json.loads(metadata_path.read_text())
    uki_bytes = uki.read_bytes()
    check_profiles(metadata, root_hash_path.read_text().strip())
    assert metadata["sha256"] == compute_sha256(uki_bytes), metadata["sha256"]
    assert esp_manifest.read_esp_file(raw_image, _UKI_ESP_PATH) == uki_bytes
    assert (payload / "rules-mkosi-profiles_1.efi").read_bytes() == uki_bytes
    check_signed_image(signed_image, signed_uki.read_bytes(), metadata)


if __name__ == "__main__":
    main()
