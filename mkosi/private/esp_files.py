"""Reads files from the EFI system partition of a release disk image with the pinned mtools."""

from __future__ import annotations

import json
import os
import re
import runpy
import shlex
import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

_load_sibling = runpy.run_path(str(Path(__file__).with_name("sibling_loader.py")))["load_sibling"]
if TYPE_CHECKING:
    from _typeshed import StrPath

    from mkosi.private import gpt_partitions as gpt
    from mkosi.private import launcher_tool
else:
    gpt = _load_sibling(__file__, "gpt_partitions")
    launcher_tool = _load_sibling(__file__, "launcher_tool")

_COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")
_CHUNK = 1 << 20
LOADER_CONF = "loader/loader.conf"
# Earliest FAT timestamp; used when the ESP holds no file to take a timestamp from.
_FAT_EPOCH = 315532800


def validate_esp_path(path: str) -> str:
    """Returns path if it is a relative ESP file path such as EFI/systemd/systemd-bootx64.efi; raises ValueError."""
    components = path.split("/")
    if len(path) > 255 or not all(_COMPONENT.fullmatch(component) for component in components):
        raise ValueError(
            "ESP path {!r} must be a relative path of letters, digits, '.', '_', '+' and '-' components".format(path)
        )
    return path


def esp_extent(partition_metadata: StrPath) -> tuple[int, int]:
    """Returns the byte offset and size of the only EFI system partition in the partition metadata file."""
    partitions = json.loads(Path(partition_metadata).read_text(encoding="utf-8"))["partitions"]
    esps = [partition for partition in partitions if partition["type_guid"] == gpt.ESP]
    if len(esps) != 1:
        raise ValueError("image must contain exactly one EFI system partition, found {}".format(len(esps)))
    return esps[0]["start_bytes"], esps[0]["size_bytes"]


def copy_range(
    source: StrPath,
    destination: StrPath,
    offset: int,
    size: int,
    destination_offset: int = 0,
    sparse: bool = True,
) -> None:
    """Copies size bytes at offset of source to destination_offset of destination.

    With sparse, zero blocks are skipped, which leaves holes in a new destination but keeps old bytes in an existing
    one, so overwriting existing data needs sparse=False.
    """
    with open(source, "rb") as reader, open(destination, "r+b" if Path(destination).exists() else "wb") as writer:
        reader.seek(offset)
        copied = 0
        while copied < size:
            block = reader.read(min(_CHUNK, size - copied))
            if not block:
                raise ValueError("{} ends before byte {}".format(source, offset + size))
            if not sparse or block.count(0) != len(block):
                writer.seek(destination_offset + copied)
                writer.write(block)
            copied += len(block)
        writer.truncate(max(writer.seek(0, 2), destination_offset + size))


def extract_esp(image: StrPath, partition_metadata: StrPath, destination: StrPath) -> int:
    """Copies the EFI system partition of image to the file destination and returns its offset in image."""
    offset, size = esp_extent(partition_metadata)
    Path(destination).unlink(missing_ok=True)
    copy_range(image, destination, offset, size)
    return offset


def extract_file(tool: StrPath, esp_image: StrPath, esp_path: str, output: StrPath) -> None:
    """Copies the file at esp_path of the FAT file system esp_image to output."""
    launcher_tool.run_tool(tool, "/usr/bin/mcopy", "-n", "-i", Path(esp_image), "::/" + esp_path, Path(output))


def run_script(tool: StrPath, scratch: StrPath, lines: Iterable[str], environment: Mapping[str, str]) -> None:
    """Runs shell lines, with environment exported, in the tools namespace in one call; paths are namespace paths."""
    script = Path(scratch) / "run.sh"
    exports = ["export {}={}".format(name, shlex.quote(value)) for name, value in sorted(environment.items())]
    script.write_text("\n".join(["set -eu", *exports, *lines]) + "\n")
    launcher_tool.run_tool(tool, "/bin/sh", script)


def copy_tree_command(tool: StrPath, esp_image: StrPath, tree: StrPath) -> str:
    """Returns the shell line that copies every file and directory of the FAT file system esp_image into tree."""
    return "/bin/mkdir -p {tree} && /usr/bin/mcopy -s -p -m -n -i {image} '::*' {tree}/".format(
        image=shlex.quote(launcher_tool.namespace_path(tool, esp_image)),
        tree=shlex.quote(launcher_tool.namespace_path(tool, tree)),
    )


def tree_files(tree: StrPath) -> list[str]:
    """Returns the ESP paths of the regular files below tree, sorted."""
    root = Path(tree)
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())


def find_path(tree_paths: Iterable[str], esp_path: str) -> str | None:
    """Returns the existing path that a case-insensitive FAT lookup of esp_path finds, or None."""
    return next((path for path in tree_paths if path.lower() == esp_path.lower()), None)


def set_loader_option(tree: StrPath, key: str, value: str) -> tuple[str, str]:
    """Returns the ESP path and content of the tree's loader.conf with exactly one `key value` line, the last one.

    Other lines stay in their order; a missing loader.conf is created.
    """
    existing = find_path(tree_files(tree), LOADER_CONF)
    lines = (Path(tree) / existing).read_text(encoding="utf-8").splitlines() if existing else []
    kept = [line for line in lines if line.split()[:1] != [key]]
    return existing or LOADER_CONF, "\n".join([*kept, "{} {}".format(key, value)]) + "\n"


def _list_missing_directories(tree: StrPath, changes: Iterable[str]) -> list[str]:
    """Returns the ESP directories that the changed files need and the ESP lacks, parents first."""
    root = Path(tree)
    existing = {str(path.relative_to(root)).lower() for path in root.rglob("*") if path.is_dir()}
    needed = {str(parent) for esp_path in changes for parent in Path(esp_path).parents if str(parent) != "."}
    return sorted((directory for directory in needed if directory.lower() not in existing), key=len)


def _write_commands(
    tool: StrPath, esp_image: StrPath, tree: StrPath, staged: Mapping[str, Path], renames: Mapping[str, str]
) -> list[str]:
    """Returns the mtools lines that rename files of esp_image and copy the staged files, {ESP path: file}, into it."""
    image = shlex.quote(launcher_tool.namespace_path(tool, esp_image))
    lines = [
        "/usr/bin/mmove -i {} {} {}".format(image, shlex.quote("::/" + source), shlex.quote("::/" + destination))
        for source, destination in sorted(renames.items())
    ]
    lines += [
        "/usr/bin/mmd -i {} {}".format(image, shlex.quote("::/" + directory))
        for directory in _list_missing_directories(tree, staged)
    ]
    lines += [
        "/usr/bin/mcopy -o -m -i {} {} {}".format(
            image, launcher_tool.namespace_path(tool, file), shlex.quote("::/" + esp_path)
        )
        for esp_path, file in sorted(staged.items())
    ]
    return lines


def write_files(
    tool: StrPath,
    scratch: StrPath,
    esp_image: StrPath,
    tree: StrPath,
    changes: Mapping[str, Path],
    renames: Mapping[str, str] | None = None,
) -> None:
    """Renames files of the FAT file system esp_image, whose files tree holds, and copies changes into it.

    renames maps existing ESP paths to new ones in the same directory; changes maps ESP paths to source files. Every
    copy gets the newest timestamp of the files in tree, so the result is deterministic for the same inputs.
    Raises ValueError unless every renamed and changed ESP file then holds the expected bytes.
    """
    scratch = Path(scratch)
    renames = renames or {}
    timestamps = [int((Path(tree) / path).stat().st_mtime) for path in tree_files(tree)]
    epoch = max(timestamps, default=_FAT_EPOCH)
    stage = scratch / "stage"
    stage.mkdir()
    staged = {}
    for index, (esp_path, source) in enumerate(sorted(changes.items())):
        staged[esp_path] = stage / str(index)
        shutil.copyfile(source, staged[esp_path])
        os.utime(staged[esp_path], (epoch, epoch))
    verify = scratch / "verify"
    lines = [*_write_commands(tool, esp_image, tree, staged, renames), copy_tree_command(tool, esp_image, verify)]
    run_script(tool, scratch, lines, {"SOURCE_DATE_EPOCH": str(epoch), "TZ": "UTC"})
    files = tree_files(verify)
    expected = {destination: Path(tree) / source for source, destination in renames.items()} | dict(changes)
    for esp_path, file in expected.items():
        found = find_path(files, esp_path)
        if found is None or (verify / found).read_bytes() != Path(file).read_bytes():
            raise ValueError("the rewritten ESP does not hold {}".format(esp_path))
    for renamed in renames:
        if find_path(files, renamed) is not None:
            raise ValueError("the rewritten ESP still holds {}".format(renamed))
