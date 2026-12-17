"""ESP disk images for the Secure Boot tests."""

import json
import pathlib
import shutil
from collections.abc import Callable, Mapping

ESP_TYPE_GUID = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
# The ESP starts at 1 MiB and is followed by 1 MiB of nonzero bytes that must survive any ESP rewrite.
ESP_OFFSET = 1 << 20
TRAILER = b"\xa5" * (1 << 20)


def disk_with_esp(
    run_tool: Callable[..., object], tools: str, work: pathlib.Path, files: Mapping[str, pathlib.Path | bytes]
) -> tuple[pathlib.Path, pathlib.Path]:
    """Returns a disk whose FAT ESP holds files, keyed by ESP path, and its partition metadata.

    Values are source paths or bytes.
    """
    tree = work / "esp-tree"
    shutil.rmtree(tree, ignore_errors=True)
    for esp_path, source in files.items():
        (tree / esp_path).parent.mkdir(parents=True, exist_ok=True)
        (tree / esp_path).write_bytes(source if isinstance(source, bytes) else source.read_bytes())
    esp = work / "esp.img"
    esp.unlink(missing_ok=True)
    run_tool(tools, "/usr/sbin/mkfs.fat", "-C", "-i", "12345678", esp, "8192")
    for top in sorted(tree.iterdir()):
        run_tool(tools, "/usr/bin/mcopy", "-s", "-i", esp, top, "::/")
    disk = work / "disk.raw"
    disk.write_bytes(bytes(ESP_OFFSET) + esp.read_bytes() + TRAILER)
    metadata = work / "partitions.json"
    partition = {"start_bytes": ESP_OFFSET, "size_bytes": esp.stat().st_size, "type_guid": ESP_TYPE_GUID}
    metadata.write_text(json.dumps({"partitions": [partition]}))
    return disk, metadata
