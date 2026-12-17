#!/usr/bin/python3
"""Builds a systemd-stub command-line addon with ukify and the addon stub of the pinned Debian tools.

The addon has the stub's sections and a `.cmdline` section, but no kernel, so systemd-stub only appends its command
line to that of the UKI it boots.
"""

import argparse
import json
import runpy
import shlex
import shutil
import struct
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

_load_sibling = runpy.run_path(str(Path(__file__).with_name("sibling_loader.py")))["load_sibling"]
if TYPE_CHECKING:
    from mkosi.private import esp_files, launcher_tool, secure_boot
else:
    esp_files = _load_sibling(__file__, "esp_files")
    launcher_tool = _load_sibling(__file__, "launcher_tool")
    secure_boot = _load_sibling(__file__, "secure_boot")

ADDON_STUB = "/usr/lib/systemd/boot/efi/addonx64.efi.stub"
INSTALL_ARGUMENT = "rules_mkosi.install="
# The sections that make a PE binary a UKI rather than an addon; systemd-stub ignores addons that carry them.
_KERNEL_SECTIONS = {".linux", ".initrd", ".osrel"}


def read_addon_cmdline(data: bytes) -> str:
    """Returns the command line of an install-mode addon after checking that it is one.

    Raises ValueError unless data is a PE/COFF binary with one `.cmdline` section that sets rules_mkosi.install= and
    no section of a kernel image.
    """
    try:
        sections = secure_boot.read_pe_sections(data)
    except (ValueError, struct.error) as error:
        raise ValueError("the addon is not a PE/COFF binary: {}".format(error)) from error
    names = [name for name, _ in sections]
    kernel = sorted(_KERNEL_SECTIONS.intersection(names))
    if kernel:
        raise ValueError("the addon has the kernel sections {}, so it is a UKI, not an addon".format(", ".join(kernel)))
    cmdlines = [content for name, content in sections if name == ".cmdline"]
    if len(cmdlines) != 1:
        raise ValueError("the addon must have one .cmdline section, found {}".format(len(cmdlines)))
    try:
        cmdline = cmdlines[0].rstrip(b"\0").decode("utf-8").strip()
    except UnicodeDecodeError as error:
        raise ValueError("the addon's command line is not UTF-8") from error
    if not any(argument.startswith(INSTALL_ARGUMENT) for argument in cmdline.split()):
        raise ValueError("the addon's command line {!r} does not set {}".format(cmdline, INSTALL_ARGUMENT))
    return cmdline


def build_addon(args: argparse.Namespace) -> None:
    """Builds the addon of args.cmdline at args.output and checks its sections."""
    scratch = Path(args.scratch)
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(mode=0o700, parents=True)
    output = Path(args.output)
    try:
        staged = scratch / "addon.efi"
        command = [
            "/usr/bin/ukify",
            "build",
            "--stub",
            ADDON_STUB,
            "--cmdline",
            args.cmdline,
            "--output",
            launcher_tool.namespace_path(args.tools, staged),
        ]
        esp_files.run_script(args.tools, scratch, [shlex.join(command)], {"SOURCE_DATE_EPOCH": "0", "TZ": "UTC"})
        cmdline = read_addon_cmdline(staged.read_bytes())
        if cmdline != args.cmdline:
            raise ValueError("the addon's command line is {!r}, not {!r}".format(cmdline, args.cmdline))
        output.unlink(missing_ok=True)
        shutil.copyfile(staged, output)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def report_errors(function: Callable[[argparse.Namespace], None], args: argparse.Namespace) -> None:
    """Calls function(args) and turns a failed tool or an invalid addon into an INSTALLER_ADDON_INVALID exit."""
    try:
        function(args)
    except (OSError, ValueError, subprocess.CalledProcessError, json.JSONDecodeError) as error:
        detail = getattr(error, "stderr", None)
        if isinstance(detail, bytes):
            detail = detail.decode(errors="replace")
        raise SystemExit("INSTALLER_ADDON_INVALID: {}".format(detail or error)) from error


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tools", "cmdline", "scratch", "output"):
        parser.add_argument("--" + name, required=True)
    report_errors(build_addon, parser.parse_args(argv))


if __name__ == "__main__":
    main()
