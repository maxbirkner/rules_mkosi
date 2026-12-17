"""Deterministic serial-console boot lifecycle used by Bazel boot tests."""

from __future__ import annotations

import json
import os

os.environ["PATH"] = ""

import contextlib
import ctypes
import dataclasses
import errno
import functools
import pathlib
import runpy
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import TYPE_CHECKING, Any, BinaryIO, NoReturn, TypeAlias

_load_sibling = runpy.run_path(str(pathlib.Path(__file__).with_name("sibling_loader.py")))["load_sibling"]
if TYPE_CHECKING:
    from _typeshed import StrPath

    from mkosi.private import diagnostics, partition_metadata
else:
    diagnostics = _load_sibling(__file__, "diagnostics")

# A file or directory, or a mapping of a directory's relative file names to files when only a runfiles manifest lists
# them.
_ShareSource: TypeAlias = str | dict[str, str]


class QmpHandshakeError(RuntimeError):
    """QEMU did not complete its management initialization handshake."""


def _resolve_runfile(path: str) -> str:
    if os.path.isabs(path):
        return path
    manifest = os.environ.get("RUNFILES_MANIFEST_FILE")
    if manifest and os.path.isfile(manifest):
        with open(manifest, encoding="utf-8") as entries:
            for line in entries:
                logical, physical = line.rstrip("\n").split(" ", 1)
                if logical in (path, "../" + path, "external/" + path):
                    return physical
    root = os.environ.get("RUNFILES_DIR", sys.argv[0] + ".runfiles")
    candidates = (
        os.path.join(root, path),
        os.path.join(root, "_main", path),
        os.path.join(root, path.removeprefix("external/")),
        os.path.join(root, "_main", path.removeprefix("external/")),
    )
    for candidate in candidates:
        if os.path.exists(candidate):
            return candidate
    diagnostics.fail(
        "TOOLCHAIN_FAILURE",
        "required Bazel runfile is unavailable: {}".format(path),
    )


def _read_log(path: StrPath) -> bytes:
    try:
        return pathlib.Path(path).read_bytes()
    except OSError:
        return b"<log unavailable>\n"


def _bounded_content(data: bytes, limit: int) -> bytes:
    if len(data) <= limit:
        return data
    marker = b"\n--- bounded log: middle omitted ---\n"
    if limit <= len(marker):
        return data[:limit]
    remaining = max(0, limit - len(marker))
    head = remaining // 2
    return data[:head] + marker + data[-(remaining - head) :]


def _actual_boot_evidence(
    firmware: bytes, serial: bytes, limit: int, markers: Iterable[str] = (), accelerator: str | None = None
) -> bytes:
    stages = (
        ("firmware", firmware, (b"SeaBIOS", b"Booting from Hard Disk", b"Booting from 0000:7c00")),
        (
            "serial",
            serial,
            (
                b"GRUB",
                b"Linux version",
                b"systemd[1]: Hostname set to",
                b"systemd-shutdown[1]: Powering off.",
                b"reboot: Power down",
                *(marker.encode() for marker in markers if marker),
            ),
        ),
    )
    output = [b"[qemu] accelerator: " + (accelerator or "unknown").encode()]
    for source, content, stage_markers in stages:
        for line in content.splitlines():
            if any(marker in line for marker in stage_markers):
                output.append(b"[" + source.encode() + b"] " + line)
    return _bounded_content(b"\n".join(output) + b"\n", limit)


def _export_boot_logs(files: _BootFiles, markers: Iterable[str] = (), accelerator: str | None = None) -> None:
    """Writes bounded copies of the logs of one boot to files.outputs in the test's undeclared outputs."""
    output_directory = os.environ.get("TEST_UNDECLARED_OUTPUTS_DIR")
    if not output_directory:
        return
    destination = pathlib.Path(output_directory) / files.outputs
    try:
        destination.mkdir(parents=True, exist_ok=True)
        limit = min(files.diagnostic_bytes, 256 * 1024)
        serial = _read_log(files.serial_log)
        firmware = _read_log(files.firmware_log)
        for name, content in (
            ("guest-serial.log", serial),
            ("firmware.log", firmware),
            ("qemu.log", _read_log(files.qemu_log)),
            ("boot-evidence.log", _actual_boot_evidence(firmware, serial, limit, markers, accelerator)),
        ):
            (destination / name).write_bytes(_bounded_content(content, limit))
        # http_share.py logs the requests of http_shares next to the serial log.
        http_log = files.scratch / HTTP_LOG
        if http_log.exists():
            (destination / HTTP_LOG).write_bytes(_bounded_content(_read_log(http_log), limit))
    except OSError as error:
        print("unable to export bounded boot logs: {}".format(error), file=sys.stderr)


def _diagnose(
    kind: str,
    message: str,
    serial_log: StrPath,
    qemu_log: StrPath,
    diagnostic_bytes: int,
    firmware_log: StrPath | None = None,
) -> NoReturn:
    diagnostics.report("VM_FAILURE", "{}: {}".format(kind, message))
    logs = [("serial log", serial_log)]
    if firmware_log:
        logs.append(("firmware log", firmware_log))
    logs.append(("QEMU log", qemu_log))
    for title, path in logs:
        print("%s (%s):" % (title, path), file=sys.stderr)
        print(
            _read_log(path)[-diagnostic_bytes:].decode(errors="replace"),
            file=sys.stderr,
        )
    raise SystemExit(1)


def _read_qmp_message(reader: BinaryIO, description: str) -> object:
    line = reader.readline()
    if not line:
        raise QmpHandshakeError("{} was empty".format(description))
    try:
        return json.loads(line)
    except json.JSONDecodeError as error:
        raise QmpHandshakeError("{} was not valid JSON".format(description)) from error


def _perform_qmp_handshake(connection: socket.socket, timeout: float) -> str:
    connection.settimeout(timeout)
    reader = connection.makefile("rb")
    try:
        greeting = _read_qmp_message(reader, "QMP greeting")
        if not isinstance(greeting, dict) or "QMP" not in greeting:
            raise QmpHandshakeError("QMP greeting was missing")

        connection.sendall(b'{"execute":"qmp_capabilities"}\r\n')
        response = _read_qmp_message(reader, "QMP capabilities response")
        if not isinstance(response, dict) or "return" not in response:
            raise QmpHandshakeError("QMP capabilities command failed")

        connection.sendall(b'{"execute":"query-kvm"}\r\n')
        while True:
            reply = _read_qmp_message(reader, "QMP query-kvm response")
            # Asynchronous QMP events may precede the command reply.
            if not isinstance(reply, dict) or "event" not in reply:
                return _accelerator_from_query_kvm(reply)
    except TimeoutError as error:
        raise QmpHandshakeError("QMP handshake timed out") from error
    finally:
        reader.close()


def _accelerator_from_query_kvm(reply: object) -> str:
    """Returns the accelerator QEMU selected, "kvm" or "tcg", from a QMP query-kvm reply."""
    result = reply.get("return") if isinstance(reply, dict) else None
    enabled = result.get("enabled") if isinstance(result, dict) else None
    if not isinstance(enabled, bool):
        raise QmpHandshakeError("QMP query-kvm command failed")
    return "kvm" if enabled else "tcg"


def _qmp_handshake(
    process: subprocess.Popen[bytes],
    socket_path: str,
    timeout: float,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Completes the QMP handshake and returns the accelerator QEMU selected."""
    deadline = monotonic() + timeout
    last_error = "QMP socket was not ready"
    while monotonic() < deadline:
        if process.poll() is not None:
            raise QmpHandshakeError(
                "QEMU exited with status %d before QMP initialization" % process.returncode,
            )
        connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            connection.settimeout(max(0.1, deadline - monotonic()))
            connection.connect(socket_path)
            return _perform_qmp_handshake(connection, max(0.1, deadline - monotonic()))
        except (OSError, QmpHandshakeError) as error:
            last_error = str(error)
        finally:
            connection.close()
        sleep(0.05)
    raise QmpHandshakeError(last_error)


def _ordered_progress(serial: bytes, markers: Sequence[str]) -> tuple[int, int | None]:
    """Returns the offset after the last ordered progress marker and the first missing marker index."""
    offset = 0
    for index, marker in enumerate(markers):
        found = serial.find(marker.encode(), offset)
        if found < 0:
            return offset, index
        offset = found + len(marker.encode())
    return offset, None


def _resolve_runfile_directory(path: str) -> _ShareSource:
    """Returns a runfiles directory, or a mapping of its relative file names when only a manifest lists them."""
    manifest = os.environ.get("RUNFILES_MANIFEST_FILE")
    if manifest and os.path.isfile(manifest):
        files: dict[str, str] = {}
        prefixes = (path, "../" + path, "external/" + path)
        with open(manifest, encoding="utf-8") as entries:
            for line in entries:
                logical, physical = line.rstrip("\n").split(" ", 1)
                for prefix in prefixes:
                    if logical == prefix and os.path.isdir(physical):
                        return physical
                    if logical.startswith(prefix + "/"):
                        files[logical[len(prefix) + 1 :]] = physical
        if files:
            return files
    return _resolve_runfile(path)


def _link_or_copy(source: StrPath, destination: pathlib.Path) -> None:
    """Hard-links or copies source to destination, failing if a share already provides a file of that name."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, destination)
    except FileExistsError:
        raise FileExistsError(errno.EEXIST, "more than one share source provides", str(destination)) from None
    except OSError:
        with open(source, "rb") as original, open(destination, "xb") as copy:
            shutil.copyfileobj(original, copy)


def _materialize_share(source: _ShareSource, destination: pathlib.Path) -> None:
    """Recreates a share as regular files, hard-linking them where possible.

    Bazel may present tree artifacts as directories of symlinks into the output base, or only list their files
    in a runfiles manifest. QEMU's 9p server would expose host symlinks verbatim, so the guest needs a tree of
    regular files instead. source is a directory or a mapping from relative file names to files. Several sources
    merge into one destination, but none may provide a file that another one provides.
    """
    destination.mkdir(parents=True, exist_ok=True)
    if isinstance(source, dict):
        for relative, physical in sorted(source.items()):
            _link_or_copy(os.path.realpath(physical), destination / relative)
        return
    for entry in sorted(os.listdir(source)):
        path = os.path.realpath(os.path.join(source, entry))
        if os.path.isdir(path):
            _materialize_share(path, destination / entry)
        else:
            _link_or_copy(path, destination / entry)


def _virtfs_arguments(shares: Iterable[tuple[_ShareSource, str]], scratch: pathlib.Path) -> list[str]:
    """Returns QEMU arguments exposing each (directory, mount tag) pair as a read-only virtio-9p share."""
    arguments: list[str] = []
    for directory, mount_tag in shares:
        materialized = scratch / "shares" / mount_tag
        shutil.rmtree(materialized, ignore_errors=True)
        _materialize_share(directory, materialized)
        arguments += [
            "-virtfs",
            "local,path={},mount_tag={},security_model=none,readonly=on".format(
                str(materialized).replace(",", ",,"),
                mount_tag,
            ),
        ]
    return arguments


# QEMU's user network forwards guest connections to this address to http_share.py, and nothing else to the host.
HTTP_ADDRESS = "10.0.2.100"
HTTP_LOG = "http-share.log"


def _http_arguments(shares: Sequence[tuple[str, Iterable[_ShareSource]]], scratch: pathlib.Path) -> list[str]:
    """Returns QEMU arguments serving each (URL path, sources) pair at http://HTTP_ADDRESS/<path>/.

    A source is a directory, whose files appear at the top of its path, a manifest mapping of one, or a file.
    """
    if not shares:
        return []
    root = scratch / "http"
    shutil.rmtree(root, ignore_errors=True)
    for path, sources in shares:
        (root / path).mkdir(parents=True)
        for source in sources:
            if isinstance(source, dict) or os.path.isdir(source):
                _materialize_share(source, root / path)
            else:
                _link_or_copy(os.path.realpath(source), root / path / os.path.basename(source))
    # QEMU runs the command in its own working directory, and __file__ may be relative.
    server = pathlib.Path(os.path.abspath(__file__)).with_name("http_share.py")
    command = shlex.join([sys.executable, "-I", str(server), str(root), str(scratch / HTTP_LOG)])
    return [
        "-netdev",
        "user,id=http,restrict=on,guestfwd=tcp:{}:80-cmd:{}".format(HTTP_ADDRESS, command.replace(",", ",,")),
        "-device",
        "virtio-net-pci,netdev=http,romfile=",
    ]


def _guest_started(serial: bytes) -> bool:
    return b"Linux version" in serial or b"systemd[" in serial


def _classify_pre_readiness_failure(serial: bytes, firmware: bytes, firmware_kind: str) -> str:
    combined = serial + b"\n" + firmware
    if _guest_started(serial):
        return "GUEST_FAILURE"
    if firmware_kind == "seabios":
        if any(
            marker in combined
            for marker in (
                b"Boot failed: not a bootable disk",
                b"No bootable device",
                b"Could not read from Boot Medium",
            )
        ):
            return "MISSING_BOOT_SECTOR"
        if b"GRUB" in combined:
            return "GRUB_FAILURE"
    return "FIRMWARE_FAILURE"


def _classify_process_exit(
    qemu_initialized: bool,
    serial: bytes,
    returncode: int | None,
    firmware: bytes = b"",
    firmware_kind: str = "",
) -> str:
    del returncode
    if not qemu_initialized:
        return "QEMU_INITIALIZATION_FAILURE"
    return _classify_pre_readiness_failure(serial, firmware, firmware_kind)


def _qemu_environment(scratch: pathlib.Path) -> dict[str, str]:
    return {
        "HOME": str(scratch),
        "LANG": "C.UTF-8",
        "PATH": "",
        "TMPDIR": str(scratch),
    }


# QEMU 10.2 and later wait for events in their main loop with io_uring where the kernel allows it, and that loop
# sometimes misses a wakeup: a guest's reset request, such as the one after systemd-boot enrolls Secure Boot keys, then
# stays unhandled until an unrelated event, such as a QMP command, wakes the loop. If io_uring_setup fails, QEMU falls
# back to its epoll main loop. io_uring_setup has the same number on x86-64 and arm64, the supported execution
# platforms.
_IO_URING_SETUP = 425
_PR_SET_NO_NEW_PRIVS = 38
_PR_SET_SECCOMP = 22
_SECCOMP_MODE_FILTER = 2
_SECCOMP_RET_ALLOW = 0x7FFF0000
_SECCOMP_RET_ERRNO = 0x00050000
_BPF_LD_W_ABS = 0x20
_BPF_JEQ_K = 0x15
_BPF_RET_K = 0x06


def _build_io_uring_filter() -> bytes:
    """Returns a classic BPF seccomp program that fails io_uring_setup with ENOSYS and allows every other call."""
    instructions = (
        # Load seccomp_data.nr.
        (_BPF_LD_W_ABS, 0, 0, 0),
        (_BPF_JEQ_K, 0, 1, _IO_URING_SETUP),
        (_BPF_RET_K, 0, 0, _SECCOMP_RET_ERRNO | errno.ENOSYS),
        (_BPF_RET_K, 0, 0, _SECCOMP_RET_ALLOW),
    )
    return b"".join(struct.pack("=HBBI", *instruction) for instruction in instructions)


class _SockFprog(ctypes.Structure):
    _fields_ = (("len", ctypes.c_ushort), ("filter", ctypes.c_void_p))


def _deny_io_uring() -> None:
    """Makes io_uring_setup fail with ENOSYS in this process and the programs it executes, so that QEMU uses epoll.

    Runs in the child process before it executes QEMU. A failure is written to standard error, which is the QEMU log,
    and raised as OSError.
    """
    code = _build_io_uring_filter()
    program = ctypes.create_string_buffer(code, len(code))
    fprog = _SockFprog(len(code) // 8, ctypes.addressof(program))
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl.argtypes = (ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong)
    libc.prctl.restype = ctypes.c_int
    # An unprivileged process may install a seccomp filter only once it cannot gain privileges.
    if (
        libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0
        or libc.prctl(_PR_SET_SECCOMP, _SECCOMP_MODE_FILTER, ctypes.addressof(fprog), 0, 0) != 0
    ):
        error = ctypes.get_errno()
        os.write(2, "cannot deny io_uring to QEMU with a seccomp filter: {}\n".format(os.strerror(error)).encode())
        raise OSError(error, os.strerror(error))


def _has_clean_shutdown(serial_log: StrPath, markers: Iterable[str]) -> bool:
    serial = _read_log(serial_log)
    return all(marker.encode() in serial for marker in markers)


def _stop_process(process: subprocess.Popen[bytes], timeout: float = 5) -> bool:
    if process.poll() is not None:
        return True
    process.terminate()
    try:
        process.wait(timeout=timeout)
        return True
    except subprocess.TimeoutExpired:
        process.kill()
        try:
            process.wait(timeout=timeout)
            return True
        except subprocess.TimeoutExpired:
            return False


@dataclasses.dataclass(frozen=True)
class _BootFiles:
    """Scratch files of one boot and the bounded diagnostics that report them.

    The UEFI variables and the target disks live in state, which several boots of one test share, and default to
    scratch. The logs of the boot go to the subdirectory outputs of the test's undeclared outputs.
    """

    scratch: pathlib.Path
    diagnostic_bytes: int
    state: pathlib.Path | None = None
    outputs: str = ""

    @property
    def vars_copy(self) -> pathlib.Path:
        return (self.state or self.scratch) / "firmware-vars.fd"

    def target_disk(self, name: str) -> pathlib.Path:
        return (self.state or self.scratch) / "disks" / (name + ".raw")

    @property
    def serial_log(self) -> pathlib.Path:
        return self.scratch / "guest-serial.log"

    @property
    def serial_input(self) -> pathlib.Path:
        return self.scratch / "guest-serial.in"

    @property
    def qemu_log(self) -> pathlib.Path:
        return self.scratch / "qemu.log"

    @property
    def firmware_log(self) -> pathlib.Path:
        return self.scratch / "firmware.log"

    def fail(self, kind: str, message: str, include_firmware_log: bool = True) -> NoReturn:
        _diagnose(
            kind,
            message,
            self.serial_log,
            self.qemu_log,
            self.diagnostic_bytes,
            self.firmware_log if include_firmware_log else None,
        )


_QMP_SOCKET = "qmp.sock"


def _absolute_or_none(path: str | None) -> str | None:
    return os.path.abspath(path) if path else path


@dataclasses.dataclass(frozen=True)
class _BootOptions:
    """Firmware, QEMU arguments, serial markers, and deadlines of one boot."""

    qemu_args: tuple = ()
    machine_args: tuple = ()
    firmware_code: str | None = None
    firmware_vars: str | None = None
    firmware: str | None = None
    firmware_kind: str = ""
    # The interface of the booted image: a QEMU -drive interface such as virtio, or usb for a removable USB drive on an
    # xHCI controller.
    disk_interface: str = "virtio"
    accelerator_args: tuple = ()
    # Attach the character device serial0 as the guest's first serial port: an ISA port on amd64, the default PL011 on
    # arm64.
    serial_args: tuple = ("-serial", "none", "-device", "isa-serial,chardev=serial0")
    kernel_preflight: str | None = None
    readiness_marker: str = ""
    progress_markers: tuple = ()
    # (marker, text) pairs: once marker appears on the serial console after the previous pair's marker, and before
    # readiness, text is typed into it.
    serial_input: tuple[tuple[str, str], ...] = ()
    expected_failure_marker: str = ""
    stop_after_readiness: bool = False
    allow_reboot: bool = False
    read_only_shares: Sequence[tuple[_ShareSource, str]] = ()
    http_shares: Sequence[tuple[str, Sequence[_ShareSource]]] = ()
    shutdown_markers: tuple = ()
    boot_timeout_seconds: float = 180
    qmp_initialization_timeout_seconds: float = 15
    shutdown_timeout_seconds: float = 30
    diagnostic_bytes: int = 65536


@dataclasses.dataclass(frozen=True)
class _BootHost:
    """Process, QMP, and clock operations of the boot lifecycle, which unit tests replace."""

    process_factory: Callable = subprocess.Popen
    qmp_handshake: Callable = _qmp_handshake
    monotonic: Callable = time.monotonic
    sleep: Callable = time.sleep


_HOST = _BootHost()


@dataclasses.dataclass(frozen=True)
class _TargetDisk:
    """A blank, writable disk behind its own PCI Express root port in a declared slot of the root bus pcie.0.

    The root port's address, 0000:00:<slot>.0, is the stable part of the disk's udev DEVPATH; the bus number of the
    disk behind it depends on the other bridges. interface is the disk's controller, virtio or nvme.
    """

    name: str
    size_bytes: int
    pci_slot: int
    interface: str = "virtio"


@dataclasses.dataclass(frozen=True)
class _Phase:
    """One boot of a multi-phase test, which keeps the target disks and the UEFI variables of the boots before it.

    check runs on the host after the guest powered off, with the paths of all target disks by name, and raises
    ValueError or OSError if they are not as expected.
    """

    name: str
    options: _BootOptions
    boot_image: bool = True
    target_disks: tuple[str, ...] = ()
    check: Callable[[Mapping[str, pathlib.Path]], None] | None = None


def _escape_option(value: str) -> str:
    """Returns value for a QEMU option list, in which ',,' is a literal comma."""
    return value.replace(",", ",,")


_DISK_CONTROLLERS = {"nvme": "nvme", "virtio": "virtio-blk-pci"}


def _build_target_disk_arguments(files: _BootFiles, disks: Iterable[_TargetDisk]) -> list[str]:
    """Returns the QEMU arguments that attach each disk through its controller behind its own root port.

    The controller reports the disk's name as its serial number. The guest's writes of zeros become holes, so that
    the disk files stay sparse.
    """
    arguments: list[str] = []
    for disk in disks:
        arguments += [
            "-device",
            "pcie-root-port,id={0}-port,bus=pcie.0,chassis={1},addr={1:02x}.0".format(disk.name, disk.pci_slot),
            "-drive",
            "if=none,id={},format=raw,discard=unmap,detect-zeroes=unmap,file={}".format(
                disk.name, _escape_option(str(files.target_disk(disk.name)))
            ),
            "-device",
            "{0},drive={1},bus={1}-port,serial={1}".format(_DISK_CONTROLLERS[disk.interface], disk.name),
        ]
    return arguments


def _build_image_arguments(image: str | None, disk_interface: str) -> list[str]:
    """Returns the QEMU arguments that attach a writable snapshot of image, which leaves the file unchanged."""
    if image is None:
        return []
    if disk_interface == "usb":
        return [
            "-device",
            "qemu-xhci,id=xhci",
            "-drive",
            "if=none,id=image,format=raw,snapshot=on,file=%s" % image,
            "-device",
            "usb-storage,bus=xhci.0,drive=image,removable=on",
        ]
    return ["-drive", "if=%s,format=raw,snapshot=on,file=%s" % (disk_interface, image)]


def _build_serial_chardev(files: _BootFiles, options: _BootOptions) -> str:
    """Returns the character device serial0, which logs to a file and reads the input of serial_input from a FIFO."""
    chardev = "file,id=serial0,path=%s" % files.serial_log
    if options.serial_input:
        chardev += ",input-path=%s" % _escape_option(str(files.serial_input))
    return chardev


def _qemu_command(
    files: _BootFiles,
    image: str | None,
    qemu: str,
    system_data: str,
    options: _BootOptions,
    device_arguments: list[str],
) -> list[str]:
    """Returns the QEMU command line; options carries absolute firmware paths.

    device_arguments come first, so that devices in declared PCI slots get them before QEMU places the image.
    """
    expanded_arguments = [
        argument.replace("{firmware_code}", options.firmware_code or "")
        .replace("{firmware_vars}", str(files.vars_copy))
        .replace("{firmware}", options.firmware or "")
        .replace("{firmware_log}", str(files.firmware_log))
        for argument in options.qemu_args or options.machine_args
    ]
    return (
        [
            qemu,
            "-L",
            system_data,
        ]
        + expanded_arguments
        + list(options.accelerator_args)
        + [
            "-nodefaults",
            "-nographic",
        ]
        + ([] if options.allow_reboot else ["-no-reboot"])
        + device_arguments
        + ["-chardev", _build_serial_chardev(files, options)]
        + list(options.serial_args)
        + ["-qmp", "unix:%s,server=on,wait=off" % _QMP_SOCKET]
        + _build_image_arguments(image, options.disk_interface)
    )


def _share_arguments(files: _BootFiles, options: _BootOptions) -> list[str]:
    try:
        return _virtfs_arguments(options.read_only_shares, files.scratch) + _http_arguments(
            options.http_shares, files.scratch
        )
    except OSError as error:
        files.fail("SHARE_FAILURE", "cannot prepare read-only share: {}".format(error), include_firmware_log=False)


def _start_qemu(
    files: _BootFiles,
    process_factory: Callable[..., subprocess.Popen[bytes]],
    command: Sequence[str],
    output: BinaryIO,
) -> subprocess.Popen[bytes]:
    try:
        return process_factory(
            command,
            cwd=files.scratch,
            env=_qemu_environment(files.scratch),
            stdout=output,
            stderr=subprocess.STDOUT,
            preexec_fn=_deny_io_uring,
        )
    except (OSError, subprocess.SubprocessError) as error:
        files.fail("QEMU_EXEC_FAILURE", str(error))


def _initialize_qmp(
    files: _BootFiles,
    process: subprocess.Popen[bytes],
    qmp_handshake: Callable[..., str | None],
    timeout: float,
    monotonic: Callable[[], float],
    sleep: Callable[[float], None],
) -> str | None:
    """Completes the QMP handshake from the scratch directory, keeping the socket path short."""
    original_cwd = os.open(".", os.O_RDONLY)
    try:
        os.chdir(files.scratch)
        try:
            return qmp_handshake(process, _QMP_SOCKET, timeout, monotonic, sleep)
        except QmpHandshakeError as error:
            files.fail("QEMU_INITIALIZATION_FAILURE", str(error))
    finally:
        os.fchdir(original_cwd)
        os.close(original_cwd)


@dataclasses.dataclass(frozen=True)
class _Readiness:
    """Serial markers that decide when a boot is ready, failed as expected, or timed out."""

    marker: str
    progress_markers: tuple
    expected_failure_marker: str
    stop_after_readiness: bool
    firmware_kind: str
    timeout_seconds: float


@dataclasses.dataclass(frozen=True)
class _SerialObservation:
    serial: bytes
    firmware: bytes
    missing_progress: int | None
    readiness_offset: int
    failure_offset: int


def _observe(files: _BootFiles, readiness: _Readiness) -> _SerialObservation:
    serial = _read_log(files.serial_log)
    firmware_output = _read_log(files.firmware_log)
    progress_offset, missing_progress = _ordered_progress(serial, readiness.progress_markers)
    readiness_offset = serial.find(readiness.marker.encode(), progress_offset) if missing_progress is None else -1
    failure_offset = (
        serial.find(readiness.expected_failure_marker.encode()) if readiness.expected_failure_marker else -1
    )
    return _SerialObservation(serial, firmware_output, missing_progress, readiness_offset, failure_offset)


def _print_expected_failure(observation: _SerialObservation, expected_failure_marker: str) -> None:
    serial = observation.serial
    excerpt_start = max(0, observation.failure_offset - 256)
    excerpt_end = min(len(serial), observation.failure_offset + len(expected_failure_marker) + 256)
    print("Expected failure evidence:\n{}".format(serial[excerpt_start:excerpt_end].decode(errors="replace")))


def _expected_failure_observed(
    files: _BootFiles, observation: _SerialObservation, expected_failure_marker: str
) -> bool:
    """Returns whether the exact failure marker appeared first; readiness before it fails the test."""
    failure_offset = observation.failure_offset
    readiness_offset = observation.readiness_offset
    if failure_offset >= 0 and (readiness_offset < 0 or failure_offset < readiness_offset):
        _print_expected_failure(observation, expected_failure_marker)
        return True
    if readiness_offset >= 0:
        files.fail(
            "GUEST_FAILURE",
            "observed readiness before exact expected failure marker %r" % expected_failure_marker,
            include_firmware_log=False,
        )
    return False


def _fail_readiness_timeout(files: _BootFiles, observation: _SerialObservation, readiness: _Readiness) -> NoReturn:
    firmware_output = _read_log(files.firmware_log)
    timeout_kind = "READINESS_TIMEOUT"
    if not readiness.expected_failure_marker:
        timeout_kind = _classify_pre_readiness_failure(observation.serial, firmware_output, readiness.firmware_kind)
        if timeout_kind == "FIRMWARE_FAILURE":
            timeout_kind = "READINESS_TIMEOUT"
    missing_marker = readiness.marker
    if observation.missing_progress is not None:
        missing_marker = readiness.progress_markers[observation.missing_progress]
    files.fail(timeout_kind, "did not observe exact serial marker %r" % missing_marker)


class _SerialInput:
    """Types the text of each (marker, text) pair into the serial console once, after its marker appears in order."""

    def __init__(self, pairs: Sequence[tuple[str, str]], descriptor: int | None) -> None:
        self._pairs = pairs
        self._descriptor = descriptor
        self._next = 0
        self._offset = 0

    def answer_prompts(self, serial: bytes) -> None:
        """Types the text of every pair whose marker serial now contains after the marker of the previous pair."""
        while self._next < len(self._pairs):
            marker, text = self._pairs[self._next]
            found = serial.find(marker.encode(), self._offset)
            if found < 0:
                return
            if self._descriptor is not None:
                data = text.encode()
                while data:
                    data = data[os.write(self._descriptor, data) :]
            self._offset = found + len(marker.encode())
            self._next += 1


def _await_readiness(
    files: _BootFiles,
    process: subprocess.Popen[bytes],
    readiness: _Readiness,
    monotonic: Callable[[], float],
    sleep: Callable[[float], None],
    serial_input: _SerialInput | None = None,
) -> bool:
    """Polls the serial log until readiness; returns True when the test already finished and QEMU was stopped.

    serial_input answers the prompts that appear before readiness.
    """
    deadline = monotonic() + readiness.timeout_seconds
    while True:
        observation = _observe(files, readiness)
        if serial_input:
            serial_input.answer_prompts(observation.serial)
        if readiness.expected_failure_marker:
            if _expected_failure_observed(files, observation, readiness.expected_failure_marker):
                _stop_process(process)
                return True
        elif observation.readiness_offset >= 0:
            if readiness.stop_after_readiness:
                _stop_process(process)
                return True
            return False
        if process.poll() is not None:
            files.fail(
                _classify_process_exit(
                    True, observation.serial, process.returncode, observation.firmware, readiness.firmware_kind
                ),
                "QEMU exited before readiness",
            )
        if monotonic() >= deadline:
            _fail_readiness_timeout(files, observation, readiness)
        sleep(0.1)


def _await_clean_shutdown(
    files: _BootFiles,
    process: subprocess.Popen[bytes],
    shutdown_markers: Iterable[str],
    shutdown_timeout_seconds: float,
) -> None:
    try:
        process.wait(timeout=shutdown_timeout_seconds)
    except subprocess.TimeoutExpired:
        _stop_process(process)
        files.fail("SHUTDOWN_FAILURE", "guest did not terminate before the shutdown deadline")
    if process.returncode != 0:
        files.fail("GUEST_FAILURE", "QEMU exited with status %d after readiness" % process.returncode)
    if not _has_clean_shutdown(files.serial_log, shutdown_markers):
        files.fail("SHUTDOWN_FAILURE", "guest exited without the exact shutdown markers")


def _print_boot_evidence(files: _BootFiles, markers: Iterable[str], accelerator: str | None) -> None:
    evidence = _actual_boot_evidence(
        _read_log(files.firmware_log),
        _read_log(files.serial_log),
        min(files.diagnostic_bytes, 256 * 1024),
        markers,
        accelerator,
    )
    print("actual observed boot evidence:")
    print(evidence.decode(errors="replace"), end="")
    print("guest readiness and clean shutdown verified")


def _ensure_stopped(files: _BootFiles, process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None and not _stop_process(process):
        files.fail("SHUTDOWN_FAILURE", "QEMU did not exit after the kill deadline")


def _validate_deadlines(**deadlines: float) -> None:
    """Raises ValueError unless every deadline is a positive number of seconds."""
    for name, seconds in deadlines.items():
        if not seconds > 0:
            raise ValueError("%s must be positive, got %r" % (name, seconds))


def _make_firmware_absolute(options: _BootOptions) -> _BootOptions:
    return dataclasses.replace(
        options,
        firmware_code=_absolute_or_none(options.firmware_code),
        firmware_vars=_absolute_or_none(options.firmware_vars),
        firmware=_absolute_or_none(options.firmware),
    )


def _prepare_state(files: _BootFiles, options: _BootOptions, target_disks: Iterable[_TargetDisk]) -> None:
    """Runs the kernel preflight and creates the UEFI variable store and the blank, sparse target disks of a test."""
    if options.kernel_preflight:
        diagnostics.run_kernel_preflight(options.kernel_preflight, "QEMU boot test")
    if options.firmware_vars:
        shutil.copyfile(options.firmware_vars, files.vars_copy)
        files.vars_copy.chmod(0o600)
    for disk in target_disks:
        path = files.target_disk(disk.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as blank:
            blank.truncate(disk.size_bytes)


@contextlib.contextmanager
def _open_serial_input(files: _BootFiles, options: _BootOptions) -> Iterator[int | None]:
    """Creates the FIFO from which QEMU reads serial input and yields a descriptor that keeps it open for writing.

    Yields None without serial_input.
    """
    if not options.serial_input:
        yield None
        return
    try:
        with contextlib.suppress(FileNotFoundError):
            files.serial_input.unlink()
        os.mkfifo(files.serial_input, 0o600)
        # Opening a FIFO for reading and writing does not wait for QEMU to open it for reading.
        descriptor = os.open(files.serial_input, os.O_RDWR)
    except OSError as error:
        files.fail("SERIAL_INPUT_FAILURE", str(error), include_firmware_log=False)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def _make_readiness(options: _BootOptions) -> _Readiness:
    return _Readiness(
        options.readiness_marker,
        tuple(options.progress_markers),
        options.expected_failure_marker,
        options.stop_after_readiness,
        options.firmware_kind,
        options.boot_timeout_seconds,
    )


@dataclasses.dataclass
class _Evidence:
    """What a boot observed for its evidence log, also when it fails."""

    markers: tuple
    accelerator: str | None = None


def _run_qemu(
    files: _BootFiles,
    options: _BootOptions,
    host: _BootHost,
    command: Sequence[str],
    serial_input: int | None,
    evidence: _Evidence,
) -> None:
    """Runs QEMU until the guest is ready and powered off, typing serial_input, and records the accelerator."""
    with open(files.qemu_log, "wb") as output:
        process = _start_qemu(files, host.process_factory, command, output)
        try:
            evidence.accelerator = _initialize_qmp(
                files,
                process,
                host.qmp_handshake,
                options.qmp_initialization_timeout_seconds,
                host.monotonic,
                host.sleep,
            )
            print("QEMU accelerator: {}".format(evidence.accelerator or "unknown"), flush=True)
            answers = _SerialInput(options.serial_input, serial_input)
            if _await_readiness(files, process, _make_readiness(options), host.monotonic, host.sleep, answers):
                return
            _await_clean_shutdown(files, process, options.shutdown_markers, options.shutdown_timeout_seconds)
            _print_boot_evidence(files, evidence.markers, evidence.accelerator)
        finally:
            _ensure_stopped(files, process)


def _run_boot(
    files: _BootFiles, options: _BootOptions, host: _BootHost, prepare_command: Callable[[], list[str]]
) -> None:
    """Boots once in files.scratch with the command of prepare_command and exports the logs, also when it fails."""
    files.scratch.mkdir(parents=True, exist_ok=True)
    evidence = _Evidence((*options.progress_markers, options.readiness_marker))
    try:
        command = prepare_command()
        with _open_serial_input(files, options) as serial_input:
            _run_qemu(files, options, host, command, serial_input, evidence)
    finally:
        _export_boot_logs(files, evidence.markers, evidence.accelerator)
        with contextlib.suppress(FileNotFoundError):
            (files.scratch / _QMP_SOCKET).unlink()


@dataclasses.dataclass(frozen=True)
class _Machine:
    """The executables, image, and target disks that every phase of a test boots with."""

    qemu: str
    system_data: str
    image: str
    target_disks: Sequence[_TargetDisk] = ()


def _prepare_phase(
    files: _BootFiles, machine: _Machine, phase: _Phase, options: _BootOptions, first: bool
) -> list[str]:
    """Prepares the test's state in its first phase and returns the QEMU command of phase."""
    if first:
        _prepare_state(files, options, machine.target_disks)
    disks = {disk.name: disk for disk in machine.target_disks}
    return _qemu_command(
        files,
        machine.image if phase.boot_image else None,
        machine.qemu,
        machine.system_data,
        options,
        _build_target_disk_arguments(files, [disks[name] for name in phase.target_disks])
        + _share_arguments(files, options),
    )


def _boot(image: str, qemu: str, system_data: str, options: _BootOptions, host: _BootHost = _HOST) -> None:
    _boot_phases(image, qemu, system_data, (_Phase("", options),), host=host)


def _boot_phases(
    image: str,
    qemu: str,
    system_data: str,
    phases: Sequence[_Phase],
    target_disks: Sequence[_TargetDisk] = (),
    host: _BootHost = _HOST,
) -> None:
    """Boots each phase in its own QEMU process, keeping the target disks and the UEFI variables across phases.

    The first phase runs the kernel preflight and copies the UEFI variable store; a named phase keeps its scratch
    files, and the test outputs its logs, in a directory of that name. A phase's check runs after it passed, and a
    failed check ends the test.
    """
    for phase in phases:
        _validate_deadlines(
            boot_timeout_seconds=phase.options.boot_timeout_seconds,
            qmp_initialization_timeout_seconds=phase.options.qmp_initialization_timeout_seconds,
            shutdown_timeout_seconds=phase.options.shutdown_timeout_seconds,
        )
    scratch = pathlib.Path(os.environ.get("TEST_TMPDIR", "boot-test-state"))
    machine = _Machine(os.path.abspath(qemu), os.path.abspath(system_data), os.path.abspath(image), target_disks)
    for index, phase in enumerate(phases):
        options = _make_firmware_absolute(phase.options)
        files = _BootFiles(scratch / phase.name, options.diagnostic_bytes, scratch, phase.name)
        _run_boot(files, options, host, functools.partial(_prepare_phase, files, machine, phase, options, index == 0))
        if phase.check:
            try:
                phase.check({disk.name: files.target_disk(disk.name) for disk in target_disks})
            except (OSError, ValueError) as error:
                files.fail("TARGET_DISK_FAILURE", str(error), include_firmware_log=False)


def _find_first_data_offset(path: StrPath) -> int | None:
    """Returns the offset of the first byte of a sparse file that is not zero, or None if there is none."""
    with open(path, "rb") as disk:
        descriptor = disk.fileno()
        size = os.fstat(descriptor).st_size
        offset = 0
        while offset < size:
            try:
                data = os.lseek(descriptor, offset, os.SEEK_DATA)
            except OSError as error:
                if error.errno == errno.ENXIO:
                    return None
                raise
            hole = os.lseek(descriptor, data, os.SEEK_HOLE)
            disk.seek(data)
            while data < hole:
                chunk = disk.read(min(1 << 20, hole - data))
                if not chunk:
                    break
                nonzero = chunk.lstrip(b"\0")
                if nonzero:
                    return data + len(chunk) - len(nonzero)
                data += len(chunk)
            offset = hole
    return None


def _make_disk_check(
    partition_labels: Mapping[str, Sequence[str]], blank: Iterable[str]
) -> Callable[[Mapping[str, pathlib.Path]], None]:
    """Returns a phase check of the target disks by name.

    It requires each disk in blank to hold only zeros, and each disk in partition_labels to have a valid GPT whose
    partitions have exactly these labels, in table order.
    """

    def check(disks: Mapping[str, pathlib.Path]) -> None:
        for name in blank:
            offset = _find_first_data_offset(disks[name])
            if offset is not None:
                raise ValueError("target disk %r is not blank: it has data at byte %d" % (name, offset))
        metadata = partition_metadata if TYPE_CHECKING else _load_sibling(__file__, "partition_metadata")
        for name, expected in sorted(partition_labels.items()):
            try:
                _, partitions = metadata.read_partitions(disks[name])
            except ValueError as error:
                raise ValueError("target disk %r has no valid GPT: %s" % (name, error)) from None
            labels = [partition["label"] for partition in partitions]
            if labels != list(expected):
                raise ValueError("target disk %r has partitions %r, expected %r" % (name, labels, list(expected)))

    return check


def _optional_runfile(config: Mapping[str, Any], key: str) -> str | None:
    return _resolve_runfile(config[key]) if config.get(key) else None


def _parse_options(config: Mapping[str, Any]) -> _BootOptions:
    return _BootOptions(
        qemu_args=config["qemu_args"],
        firmware_code=_optional_runfile(config, "firmware_code"),
        firmware_vars=_optional_runfile(config, "firmware_vars"),
        firmware=_optional_runfile(config, "firmware"),
        firmware_kind=config.get("firmware_kind", "ovmf"),
        disk_interface=config.get("disk_interface", "virtio"),
        accelerator_args=config["accelerator_args"],
        serial_args=tuple(config.get("serial_args", _BootOptions.serial_args)),
        kernel_preflight=_resolve_runfile(config["kernel_preflight"]),
        readiness_marker=config["readiness_marker"],
        progress_markers=config.get("progress_markers", ()),
        expected_failure_marker=config.get("expected_failure_marker", ""),
        stop_after_readiness=config.get("stop_after_readiness", False),
        allow_reboot=config.get("allow_reboot", False),
        read_only_shares=[
            (_resolve_runfile_directory(share["directory"]), share["mount_tag"])
            for share in config.get("read_only_shares", ())
        ],
        http_shares=[
            (share["path"], [_resolve_runfile_directory(path) for path in share["files"]])
            for share in config.get("http_shares", ())
        ],
        shutdown_markers=config["shutdown_markers"],
        boot_timeout_seconds=config["boot_timeout_seconds"],
        qmp_initialization_timeout_seconds=config["qmp_initialization_timeout_seconds"],
        shutdown_timeout_seconds=config["shutdown_timeout_seconds"],
        diagnostic_bytes=config["diagnostic_bytes"],
    )


def _parse_phases(config: Mapping[str, Any], options: _BootOptions) -> list[_Phase]:
    """Returns the phases of a multi-phase configuration, each with options and its own markers and serial input."""
    phases = []
    for phase in config["phases"]:
        partition_labels = phase.get("expect_partition_labels", {})
        blank = phase.get("expect_blank", ())
        phases.append(
            _Phase(
                phase["name"],
                dataclasses.replace(
                    options,
                    readiness_marker=phase["readiness_marker"],
                    progress_markers=tuple(phase.get("progress_markers", ())),
                    serial_input=tuple((marker, text) for marker, text in phase.get("serial_input", ())),
                ),
                boot_image=phase["boot_image"],
                target_disks=tuple(phase["target_disks"]),
                check=_make_disk_check(partition_labels, blank) if partition_labels or blank else None,
            )
        )
    return phases


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: boot_test.py CONFIG")
    config = json.loads(pathlib.Path(_resolve_runfile(sys.argv[1])).read_text())
    image = _resolve_runfile(config["image"])
    qemu = _resolve_runfile(config["qemu"])
    system_data = _resolve_runfile(config["system_data"])
    options = _parse_options(config)
    if "phases" not in config:
        _boot(image, qemu, system_data, options)
        return
    _boot_phases(
        image,
        qemu,
        system_data,
        _parse_phases(config, options),
        [
            _TargetDisk(disk["name"], disk["size_bytes"], disk["pci_slot"], disk["interface"])
            for disk in config["target_disks"]
        ],
    )


if __name__ == "__main__":
    main()
