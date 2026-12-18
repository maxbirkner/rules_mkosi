import contextlib
import ctypes
import dataclasses
import errno
import io
import json
import os
import pathlib
import shlex
import socket
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Iterable, Mapping
from typing import IO, Any, NoReturn
from unittest import mock

from mkosi.private import boot_test, gpt_partitions, partition_metadata
from mkosi.tests import partition_metadata_test


class _Process:
    def __init__(self, polls: Iterable[int | None] = (), wait_error: bool = False, returncode: int = 0) -> None:
        self._polls = iter(polls)
        self._wait_error = wait_error
        self.returncode: int | None = None
        self.final_returncode = returncode
        self.terminated = False
        self.killed = False

    def poll(self) -> int | None:
        if self.returncode is not None:
            return self.returncode
        try:
            value = next(self._polls)
        except StopIteration:
            value = None
        if value is not None:
            self.returncode = value
        return value

    def wait(self, timeout: float | None = None) -> int:
        if self._wait_error and not self.terminated:
            # Like Popen.wait, the fake accepts timeout=None; TimeoutExpired stores it unchecked.
            raise subprocess.TimeoutExpired("qemu", timeout)  # type: ignore[arg-type]
        self.returncode = self.final_returncode
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = -15

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9


class _StubbornProcess(_Process):
    def wait(self, timeout: float | None = None) -> NoReturn:
        # Like Popen.wait, the fake accepts timeout=None; TimeoutExpired stores it unchecked.
        raise subprocess.TimeoutExpired("qemu", timeout)  # type: ignore[arg-type]


class BootLifecycleTest(unittest.TestCase):
    def _run(
        self,
        expected: str,
        *,
        serial: bytes = b"serial diagnostic\n",
        process: _Process | Exception | None = None,
        handshake: Callable[..., object] | None = None,
        clock_values: tuple[int, ...] = (0, 1),
        boot_options: dict[str, Any] | None = None,
    ) -> _Process | Exception:
        """Boots until the expected failure; process is the fake QEMU or the exception its launch raises."""
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            outputs = root / "outputs"
            (root / "vars.fd").write_bytes(b"vars")
            (root / "guest-serial.log").write_bytes(serial)
            process = process or _Process()

            def factory(_command: list[str], stdout: IO[bytes], **_kwargs: object) -> _Process:
                stdout.write(b"qemu diagnostic\n")
                stdout.flush()
                if isinstance(process, Exception):
                    raise process
                return process

            clock = iter(clock_values)
            last = [0]

            def monotonic() -> int:
                with contextlib.suppress(StopIteration):
                    last[0] = next(clock)
                return last[0]

            stderr = io.StringIO()
            with (
                contextlib.redirect_stderr(stderr),
                self.assertRaises(SystemExit),
                mock.patch.dict(
                    "os.environ",
                    {
                        "TEST_TMPDIR": directory,
                        "TEST_UNDECLARED_OUTPUTS_DIR": str(outputs),
                    },
                    clear=False,
                ),
            ):
                boot_test._boot(
                    "image.raw",
                    "qemu",
                    "qemu-data",
                    boot_test._BootOptions(
                        firmware_code="code.fd",
                        firmware_vars=str(root / "vars.fd"),
                        readiness_marker="READY",
                        shutdown_markers=("SHUTDOWN", "POWERDOWN"),
                        **(boot_options or {}),
                    ),
                    boot_test._BootHost(
                        process_factory=factory,
                        qmp_handshake=handshake or (lambda *_args: None),
                        monotonic=monotonic,
                        sleep=lambda _seconds: None,
                    ),
                )
            output = stderr.getvalue()
            self.assertEqual(1, output.count("VM_FAILURE:"))
            self.assertIn(expected + ":", output)
            self.assertIn("Action: inspect the preserved serial, firmware, and QEMU logs", output)
            self.assertIn(serial.decode().splitlines()[0], output)
            self.assertIn("qemu diagnostic", output)
            self.assertFalse((root / "qmp.sock").exists())
            self.assertEqual(
                {
                    "boot-evidence.log",
                    "firmware.log",
                    "guest-serial.log",
                    "qemu.log",
                },
                {path.name for path in outputs.iterdir()},
            )
            self.assertIn(serial[:16], (outputs / "guest-serial.log").read_bytes())
            return process

    def _expected_failure_passes(self, serial: bytes) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "vars.fd").write_bytes(b"vars")
            (root / "guest-serial.log").write_bytes(serial)
            process = _Process()

            def factory(_command: list[str], stdout: IO[bytes], **_kwargs: object) -> _Process:
                stdout.write(b"qemu diagnostic\n")
                return process

            with mock.patch.dict("os.environ", {"TEST_TMPDIR": directory}, clear=False):
                boot_test._boot(
                    "image.raw",
                    "qemu",
                    "qemu-data",
                    boot_test._BootOptions(
                        firmware_code="code.fd",
                        firmware_vars=str(root / "vars.fd"),
                        readiness_marker="READY",
                        expected_failure_marker="VERITY FAILURE",
                        stop_after_readiness=True,
                    ),
                    boot_test._BootHost(
                        process_factory=factory,
                        qmp_handshake=lambda *_args: None,
                        monotonic=lambda: 0,
                        sleep=lambda _seconds: None,
                    ),
                )
            self.assertTrue(process.terminated)

    def test_expected_failure_before_readiness_passes(self) -> None:
        self._expected_failure_passes(b"VERITY FAILURE\n")

    def test_expected_failure_precedes_readiness_when_both_are_present(self) -> None:
        self._expected_failure_passes(b"VERITY FAILURE\nREADY\n")

    def test_readiness_before_expected_failure_is_failure(self) -> None:
        self._run(
            "GUEST_FAILURE",
            serial=b"READY\nVERITY FAILURE\n",
            boot_options={
                "expected_failure_marker": "VERITY FAILURE",
                "stop_after_readiness": True,
            },
        )

    def test_missing_expected_failure_marker_times_out(self) -> None:
        self._run(
            "READINESS_TIMEOUT",
            serial=b"Linux version 6.1\n",
            clock_values=(0, 0, 181),
            boot_options={"expected_failure_marker": "VERITY FAILURE"},
        )

    def test_launch_failure(self) -> None:
        self._run("QEMU_EXEC_FAILURE", process=OSError("missing qemu"))

    def test_failure_before_qemu_executes_is_a_launch_failure(self) -> None:
        self._run("QEMU_EXEC_FAILURE", process=subprocess.SubprocessError("Exception occurred in preexec_fn."))

    def test_qemu_cannot_set_up_io_uring(self) -> None:
        # QEMU's io_uring main loop can miss a guest's reset request; QEMU uses epoll when io_uring_setup fails.
        script = (
            "import ctypes, errno\n"
            "libc = ctypes.CDLL(None, use_errno=True)\n"
            "libc.syscall(425, 1, None)\n"
            "print(errno.errorcode[ctypes.get_errno()])\n"
        )
        libc = ctypes.CDLL(None, use_errno=True)
        libc.syscall(425, 1, None)
        if ctypes.get_errno() == errno.ENOSYS:
            self.skipTest("the kernel has no io_uring_setup")
        with tempfile.TemporaryDirectory() as directory:
            files = boot_test._BootFiles(pathlib.Path(directory), 4096)
            with open(files.qemu_log, "wb") as output:
                process = boot_test._start_qemu(files, subprocess.Popen, [sys.executable, "-I", "-c", script], output)
                self.assertEqual(0, process.wait(timeout=60))
            self.assertEqual("ENOSYS", files.qemu_log.read_text().strip())

    def test_qmp_initialization_failure(self) -> None:
        self._run(
            "QEMU_INITIALIZATION_FAILURE",
            handshake=lambda *_args: (_ for _ in ()).throw(
                boot_test.QmpHandshakeError("malformed greeting"),
            ),
        )

    def test_firmware_exit_before_readiness(self) -> None:
        self._run("FIRMWARE_FAILURE", process=_Process(polls=(1,)))

    def test_seabios_missing_boot_sector_is_distinct(self) -> None:
        self.assertEqual(
            "MISSING_BOOT_SECTOR",
            boot_test._classify_pre_readiness_failure(
                b"",
                b"Boot failed: not a bootable disk\nNo bootable device.\n",
                "seabios",
            ),
        )

    def test_seabios_grub_failure_is_distinct(self) -> None:
        self.assertEqual(
            "GRUB_FAILURE",
            boot_test._classify_pre_readiness_failure(
                b"GRUB loading.\nerror: file `/boot/grub/i386-pc/normal.mod' not found.\n",
                b"SeaBIOS (version rel-1.17.0)\n",
                "seabios",
            ),
        )

    def test_seabios_kernel_config_failure_is_guest_failure(self) -> None:
        self.assertEqual(
            "GUEST_FAILURE",
            boot_test._classify_pre_readiness_failure(
                b"Linux version 6.12\nKernel panic - not syncing: VFS: Unable to mount root fs\n",
                b"SeaBIOS (version rel-1.17.0)\n",
                "seabios",
            ),
        )

    def test_guest_exit_before_readiness(self) -> None:
        self._run(
            "GUEST_FAILURE",
            serial=b"Linux version 6.1\n",
            process=_Process(polls=(1,)),
        )

    def test_readiness_timeout(self) -> None:
        self._run(
            "READINESS_TIMEOUT",
            process=_Process(),
            clock_values=(0, 0, 181),
        )

    def test_readiness_deadline_elapsed_before_first_poll_still_reports_timeout(self) -> None:
        self._run(
            "READINESS_TIMEOUT",
            process=_Process(),
            clock_values=(0, 181),
        )

    def test_unexpected_guest_exit_after_readiness(self) -> None:
        self._run(
            "GUEST_FAILURE",
            serial=b"READY\nLinux version 6.1\n",
            process=_Process(returncode=1),
        )

    def test_shutdown_timeout(self) -> None:
        process = _Process(wait_error=True)
        self._run(
            "SHUTDOWN_FAILURE",
            serial=b"READY\nSHUTDOWN\nPOWERDOWN\n",
            process=process,
        )
        self.assertTrue(process.terminated)

    def test_post_kill_cleanup_is_bounded(self) -> None:
        process = _StubbornProcess()
        self._run(
            "SHUTDOWN_FAILURE",
            serial=b"READY\nSHUTDOWN\nPOWERDOWN\n",
            process=process,
        )
        self.assertTrue(process.killed)

    def test_qmp_socket_stays_short_with_long_test_tmpdir(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory) / ("long-" * 30)
            root.mkdir()
            vars_file = root / "vars.fd"
            vars_file.write_bytes(b"vars")
            (root / "guest-serial.log").write_bytes(b"READY\n")
            process = _Process()
            observed: dict[str, Any] = {}

            def factory(
                command: list[str], stdout: IO[bytes], cwd: pathlib.Path, env: dict[str, str], **_kwargs: object
            ) -> _Process:
                observed["command"] = command
                observed["cwd"] = cwd
                observed["env"] = env
                stdout.flush()
                return process

            def handshake(_process: _Process, socket_path: str, *_args: object) -> None:
                observed["socket_path"] = socket_path

            with mock.patch.dict("os.environ", {"TEST_TMPDIR": str(root)}, clear=False):
                boot_test._boot(
                    "image.raw",
                    "qemu",
                    "qemu-data",
                    boot_test._BootOptions(
                        firmware_code="code.fd",
                        firmware_vars=str(vars_file),
                        readiness_marker="READY",
                        shutdown_markers=(),
                    ),
                    boot_test._BootHost(
                        process_factory=factory,
                        qmp_handshake=handshake,
                        sleep=lambda _seconds: None,
                    ),
                )

            self.assertEqual("qmp.sock", observed["socket_path"])
            self.assertEqual(root, observed["cwd"])
            self.assertIn("unix:qmp.sock,server=on,wait=off", observed["command"])
            self.assertTrue(observed["command"][0].startswith("/"))
            self.assertIn("file=/", observed["command"][-1])
            self.assertEqual(str(root), observed["env"]["TMPDIR"])
            self.assertEqual("", observed["env"]["PATH"])
            self.assertFalse((root / "qmp.sock").exists())

    def test_success_exports_and_prints_actual_observed_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            outputs = root / "outputs"
            (root / "vars.fd").write_bytes(b"vars")
            (root / "guest-serial.log").write_bytes(
                b"GRUB loading.\n"
                b"Linux version 6.12\n"
                b"systemd[1]: Hostname set to <actual-guest>.\n"
                b"systemd-shutdown[1]: Powering off.\n"
                b"reboot: Power down\n",
            )
            process = _Process()

            def factory(_command: list[str], stdout: IO[bytes], **_kwargs: object) -> _Process:
                (root / "firmware.log").write_bytes(
                    b"SeaBIOS (version actual-build)\nBooting from Hard Disk...\n",
                )
                stdout.write(b"actual qemu output\n")
                return process

            stdout = io.StringIO()
            with (
                contextlib.redirect_stdout(stdout),
                mock.patch.dict(
                    "os.environ",
                    {
                        "TEST_TMPDIR": directory,
                        "TEST_UNDECLARED_OUTPUTS_DIR": str(outputs),
                    },
                    clear=False,
                ),
            ):
                boot_test._boot(
                    "image.raw",
                    "qemu",
                    "qemu-data",
                    boot_test._BootOptions(
                        firmware_code="code.fd",
                        firmware_vars=str(root / "vars.fd"),
                        firmware_kind="seabios",
                        readiness_marker="actual-guest",
                        shutdown_markers=("Powering off.", "reboot: Power down"),
                    ),
                    boot_test._BootHost(
                        process_factory=factory,
                        qmp_handshake=lambda *_args: None,
                        sleep=lambda _seconds: None,
                    ),
                )

            evidence = stdout.getvalue()
            self.assertIn("SeaBIOS (version actual-build)", evidence)
            self.assertIn("GRUB loading.", evidence)
            self.assertIn("Linux version 6.12", evidence)
            self.assertIn("Hostname set to <actual-guest>", evidence)
            self.assertIn("systemd-shutdown[1]: Powering off.", evidence)
            self.assertIn("reboot: Power down", evidence)
            self.assertNotIn("readiness='", evidence)
            self.assertEqual(
                (outputs / "boot-evidence.log").read_text(),
                evidence.split("actual observed boot evidence:\n", 1)[1].split(
                    "guest readiness and clean shutdown verified",
                    1,
                )[0],
            )

    def test_success_without_undeclared_outputs_directory_is_safe(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "vars.fd").write_bytes(b"vars")
            (root / "guest-serial.log").write_bytes(b"READY\n")
            process = _Process()
            with mock.patch.dict(
                "os.environ",
                {"TEST_TMPDIR": directory},
                clear=True,
            ):
                boot_test._boot(
                    "image.raw",
                    "qemu",
                    "qemu-data",
                    boot_test._BootOptions(
                        firmware_code="code.fd",
                        firmware_vars=str(root / "vars.fd"),
                        readiness_marker="READY",
                        shutdown_markers=(),
                    ),
                    boot_test._BootHost(
                        process_factory=lambda *_args, **_kwargs: process,
                        qmp_handshake=lambda *_args: None,
                        sleep=lambda _seconds: None,
                    ),
                )

    # boot_options are forwarded to the _BootOptions dataclass, whose fields have different types.
    def _lifecycle_boot(self, serial: bytes, **boot_options: Any) -> list[str]:  # noqa: ANN401
        """Runs a successful boot and returns the QEMU command line."""
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "vars.fd").write_bytes(b"vars")
            (root / "guest-serial.log").write_bytes(serial)
            observed = {}

            def factory(command: list[str], **_kwargs: object) -> _Process:
                observed["command"] = command
                return _Process()

            with (
                mock.patch.dict("os.environ", {"TEST_TMPDIR": directory}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                boot_test._boot(
                    "image.raw",
                    "qemu",
                    "qemu-data",
                    boot_test._BootOptions(
                        firmware_code="code.fd",
                        firmware_vars=str(root / "vars.fd"),
                        readiness_marker="READY",
                        shutdown_markers=("SHUTDOWN",),
                        **boot_options,
                    ),
                    boot_test._BootHost(
                        process_factory=factory,
                        qmp_handshake=lambda *_args: None,
                        sleep=lambda _seconds: None,
                    ),
                )
            return observed["command"]

    def test_nonpositive_deadlines_are_rejected_before_qemu_starts(self) -> None:
        for option in (
            "boot_timeout_seconds",
            "qmp_initialization_timeout_seconds",
            "shutdown_timeout_seconds",
        ):
            for value in (0, -1, float("nan")):
                with (
                    self.subTest(option=option, value=value),
                    tempfile.TemporaryDirectory() as directory,
                    mock.patch.dict("os.environ", {"TEST_TMPDIR": directory}, clear=True),
                    self.assertRaisesRegex(ValueError, "^%s must be positive" % option),
                ):
                    boot_test._boot(
                        "image.raw",
                        "qemu",
                        "qemu-data",
                        boot_test._BootOptions(
                            readiness_marker="READY",
                            shutdown_markers=("SHUTDOWN",),
                            # mypy cannot match the variable option name to its float deadline field.
                            **{option: value},  # type: ignore[arg-type]
                        ),
                        boot_test._BootHost(
                            process_factory=lambda *_args, **_kwargs: self.fail("QEMU started"),
                            qmp_handshake=lambda *_args: None,
                            sleep=lambda _seconds: None,
                        ),
                    )

    def test_progress_markers_must_precede_readiness_in_order(self) -> None:
        command = self._lifecycle_boot(
            b"FIRST\nSECOND\nFIRST\nREADY\nSHUTDOWN\n",
            progress_markers=("FIRST", "SECOND", "FIRST"),
        )
        self.assertIn("-no-reboot", command)

    def test_out_of_order_progress_markers_time_out_naming_the_missing_marker(self) -> None:
        self._run(
            "READINESS_TIMEOUT",
            serial=b"SECOND\nFIRST\nREADY\n",
            clock_values=(0, 0, 181),
            boot_options={"progress_markers": ("FIRST", "SECOND")},
        )
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "vars.fd").write_bytes(b"vars")
            (root / "guest-serial.log").write_bytes(b"FIRST\nREADY\n")
            clock = iter((0, 0, 181))
            stderr = io.StringIO()
            with (
                contextlib.redirect_stderr(stderr),
                self.assertRaises(SystemExit),
                mock.patch.dict("os.environ", {"TEST_TMPDIR": directory}, clear=True),
            ):
                boot_test._boot(
                    "image.raw",
                    "qemu",
                    "qemu-data",
                    boot_test._BootOptions(
                        firmware_code="code.fd",
                        firmware_vars=str(root / "vars.fd"),
                        readiness_marker="READY",
                        progress_markers=("FIRST", "SECOND"),
                        shutdown_markers=("SHUTDOWN",),
                    ),
                    boot_test._BootHost(
                        process_factory=lambda *_args, **_kwargs: _Process(),
                        qmp_handshake=lambda *_args: None,
                        monotonic=lambda: next(clock, 181),
                        sleep=lambda _seconds: None,
                    ),
                )
            self.assertIn("did not observe exact serial marker 'SECOND'", stderr.getvalue())

    def test_serial_port_is_attached_by_the_architecture_arguments(self) -> None:
        command = self._lifecycle_boot(b"READY\nSHUTDOWN\n")
        chardev = command.index("-chardev")
        self.assertEqual(
            ["-serial", "none", "-device", "isa-serial,chardev=serial0"], command[chardev + 2 : chardev + 6]
        )
        command = self._lifecycle_boot(b"READY\nSHUTDOWN\n", serial_args=("-serial", "chardev:serial0"))
        chardev = command.index("-chardev")
        self.assertEqual(["-serial", "chardev:serial0", "-qmp"], command[chardev + 2 : chardev + 5])
        self.assertNotIn("isa-serial,chardev=serial0", command)

    def test_allow_reboot_keeps_qemu_running_across_guest_reboots(self) -> None:
        command = self._lifecycle_boot(b"READY\nSHUTDOWN\n", allow_reboot=True)
        self.assertNotIn("-no-reboot", command)

    def test_read_only_shares_expose_resolved_regular_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = pathlib.Path(directory) / "artifacts"
            share = pathlib.Path(directory) / "payload"
            (source / "nested").mkdir(parents=True)
            (source / "root.raw").write_bytes(b"root")
            (source / "nested" / "uki.efi").write_bytes(b"uki")
            share.mkdir()
            (share / "root.raw").symlink_to(source / "root.raw")
            (share / "nested").symlink_to(source / "nested")
            command = self._lifecycle_boot(
                b"READY\nSHUTDOWN\n",
                read_only_shares=[(str(share), "payload-2")],
            )
            option = command[command.index("-virtfs") + 1]
            self.assertTrue(option.startswith("local,path=/"))
            self.assertTrue(option.endswith(",mount_tag=payload-2,security_model=none,readonly=on"))

    def test_materialized_share_has_no_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            source = root / "artifacts"
            (source / "nested").mkdir(parents=True)
            (source / "root.raw").write_bytes(b"root")
            (source / "nested" / "uki.efi").write_bytes(b"uki")
            share = root / "share"
            share.mkdir()
            (share / "root.raw").symlink_to(source / "root.raw")
            (share / "nested").symlink_to(source / "nested")
            arguments = boot_test._virtfs_arguments([(str(share), "tag")], root / "scratch")
            materialized = root / "scratch" / "shares" / "tag"
            self.assertEqual(
                ["-virtfs", "local,path={},mount_tag=tag,security_model=none,readonly=on".format(materialized)],
                arguments,
            )
            self.assertFalse((materialized / "root.raw").is_symlink())
            self.assertFalse((materialized / "nested").is_symlink())
            self.assertEqual(b"root", (materialized / "root.raw").read_bytes())
            self.assertEqual(b"uki", (materialized / "nested" / "uki.efi").read_bytes())

    def test_manifest_only_share_is_materialized_from_its_file_entries(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "root.raw").write_bytes(b"root")
            (root / "uki.efi").write_bytes(b"uki")
            manifest = root / "MANIFEST"
            manifest.write_text(
                "_main/payload/root.raw {}\n_main/payload/nested/uki.efi {}\n_main/other x\n".format(
                    root / "root.raw",
                    root / "uki.efi",
                ),
            )
            with mock.patch.dict("os.environ", {"RUNFILES_MANIFEST_FILE": str(manifest)}):
                files = boot_test._resolve_runfile_directory("_main/payload")
            self.assertEqual(
                {"root.raw": str(root / "root.raw"), "nested/uki.efi": str(root / "uki.efi")},
                files,
            )
            boot_test._virtfs_arguments([(files, "tag")], root / "scratch")
            materialized = root / "scratch" / "shares" / "tag"
            self.assertEqual(b"root", (materialized / "root.raw").read_bytes())
            self.assertEqual(b"uki", (materialized / "nested" / "uki.efi").read_bytes())

    def test_http_shares_serve_directory_contents_and_files_below_their_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            payload = root / "payload"
            payload.mkdir()
            (payload / "SHA256SUMS").write_bytes(b"sums")
            (root / "SHA256SUMS.gpg").write_bytes(b"signature")
            sources = [str(payload), str(root / "SHA256SUMS.gpg")]
            arguments = boot_test._http_arguments([("after-1", sources)], root / "scratch")
            self.assertEqual(["-netdev", "-device"], arguments[::2])
            self.assertEqual("virtio-net-pci,netdev=http,romfile=", arguments[3])
            prefix = "user,id=http,restrict=on,guestfwd=tcp:10.0.2.100:80-cmd:"
            self.assertTrue(arguments[1].startswith(prefix))
            command = shlex.split(arguments[1][len(prefix) :].replace(",,", ","))
            for path, expected in (("SHA256SUMS", b"sums"), ("SHA256SUMS.gpg", b"signature")):
                request = "GET /after-1/{} HTTP/1.1\r\nHost: 10.0.2.100\r\n\r\n".format(path).encode()
                # QEMU starts the command in its own working directory.
                response = subprocess.run(command, input=request, capture_output=True, check=True, cwd=root).stdout
                self.assertTrue(response.startswith(b"HTTP/1.0 200 OK\r\n"), response)
                self.assertTrue(response.endswith(b"\r\n\r\n" + expected), response)
            self.assertIn('"GET /after-1/SHA256SUMS HTTP/1.1" 200', (root / "scratch" / "http-share.log").read_text())

    def _http_share(self, root: pathlib.Path, *sources: pathlib.Path) -> pathlib.Path:
        """Materializes sources at one HTTP path and returns the served directory."""
        boot_test._http_arguments([("after-1", [str(source) for source in sources])], root / "scratch")
        return root / "scratch" / "http" / "after-1"

    def _directory(self, root: pathlib.Path, name: str, files: dict[str, bytes]) -> pathlib.Path:
        directory = root / name
        for relative, content in files.items():
            (directory / relative).parent.mkdir(parents=True, exist_ok=True)
            (directory / relative).write_bytes(content)
        return directory

    def test_http_share_merges_a_file_before_a_directory_and_several_directories(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "SHA256SUMS.gpg").write_bytes(b"signature")
            first = self._directory(root, "first", {"SHA256SUMS": b"sums", "nested/a.raw": b"a"})
            second = self._directory(root, "second", {"os.efi": b"uki", "nested/b.raw": b"b"})
            served = self._http_share(root, root / "SHA256SUMS.gpg", first, second)
            self.assertEqual(
                {
                    "SHA256SUMS.gpg": b"signature",
                    "SHA256SUMS": b"sums",
                    "os.efi": b"uki",
                    "nested/a.raw": b"a",
                    "nested/b.raw": b"b",
                },
                {str(path.relative_to(served)): path.read_bytes() for path in served.rglob("*") if path.is_file()},
            )

    def test_http_share_rejects_a_file_name_that_two_sources_provide(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            first = self._directory(root, "first", {"SHA256SUMS": b"first"})
            second = self._directory(root, "second", {"SHA256SUMS": b"second"})
            (root / "single").mkdir()
            (root / "single" / "SHA256SUMS").write_bytes(b"file")
            for sources in ((first, second), (first, root / "single" / "SHA256SUMS")):
                with self.subTest(sources=sources), self.assertRaisesRegex(FileExistsError, "more than one share"):
                    self._http_share(root, *sources)
                self.assertEqual(b"first", (root / "scratch" / "http" / "after-1" / "SHA256SUMS").read_bytes())

    def test_only_http_shares_give_the_guest_a_network(self) -> None:
        self.assertEqual([], boot_test._http_arguments([], pathlib.Path("unused")))
        self.assertNotIn("-netdev", self._lifecycle_boot(b"READY\nSHUTDOWN\n"))
        with tempfile.NamedTemporaryFile() as file:
            command = self._lifecycle_boot(b"READY\nSHUTDOWN\n", http_shares=[("payload", [file.name])])
        self.assertIn("-netdev", command)

    def test_qmp_malformed_and_eof_are_bounded_errors(self) -> None:
        for payload in (b"not-json\n", b""):
            left, right = socket.socketpair()
            try:
                right.sendall(payload)
                right.shutdown(socket.SHUT_WR)
                with self.assertRaises(boot_test.QmpHandshakeError):
                    boot_test._perform_qmp_handshake(left, 0.2)
            finally:
                left.close()
                right.close()

    def _qmp_session(self, *replies: bytes) -> tuple[str, str]:
        """Runs the QMP handshake against scripted replies and returns its result and the commands sent."""
        left, right = socket.socketpair()
        try:
            right.sendall(b'{"QMP": {"version": {}}}\n{"return": {}}\n' + b"".join(replies))
            result = boot_test._perform_qmp_handshake(left, 0.2)
            right.settimeout(0.2)
            commands = right.recv(4096).decode()
            return result, commands
        finally:
            left.close()
            right.close()

    def test_qmp_handshake_reports_the_accelerator_qemu_selected(self) -> None:
        for enabled, expected in ((b"true", "kvm"), (b"false", "tcg")):
            with self.subTest(expected=expected):
                accelerator, commands = self._qmp_session(
                    b'{"event": "RESUME", "timestamp": {}}\n',
                    b'{"return": {"enabled": ' + enabled + b', "present": true}}\n',
                )
                self.assertEqual(expected, accelerator)
                self.assertEqual(
                    '{"execute":"qmp_capabilities"}\r\n{"execute":"query-kvm"}\r\n',
                    commands,
                )

    def test_qmp_accelerator_query_failure_is_a_handshake_error(self) -> None:
        for reply in (
            b'{"error": {"class": "CommandNotFound", "desc": "query-kvm"}}\n',
            b'{"return": {"present": true}}\n',
            b"not-json\n",
            b"",
        ):
            with self.subTest(reply=reply), self.assertRaises(boot_test.QmpHandshakeError):
                self._qmp_session(reply)

    def test_accelerator_arguments_are_passed_and_selected_accelerator_is_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            outputs = root / "outputs"
            (root / "guest-serial.log").write_bytes(b"READY\nSHUTDOWN\n")
            observed = {}

            def factory(command: list[str], **_kwargs: object) -> _Process:
                observed["command"] = command
                return _Process()

            stdout = io.StringIO()
            with (
                contextlib.redirect_stdout(stdout),
                mock.patch.dict(
                    "os.environ",
                    {"TEST_TMPDIR": directory, "TEST_UNDECLARED_OUTPUTS_DIR": str(outputs)},
                    clear=True,
                ),
            ):
                boot_test._boot(
                    "image.raw",
                    "qemu",
                    "qemu-data",
                    boot_test._BootOptions(
                        qemu_args=("-machine", "q35"),
                        accelerator_args=("-accel", "kvm", "-accel", "tcg"),
                        readiness_marker="READY",
                        shutdown_markers=("SHUTDOWN",),
                    ),
                    boot_test._BootHost(
                        process_factory=factory,
                        qmp_handshake=lambda *_args: "kvm",
                        sleep=lambda _seconds: None,
                    ),
                )

            command = observed["command"]
            self.assertEqual(
                ["-machine", "q35", "-accel", "kvm", "-accel", "tcg", "-nodefaults"],
                command[3:10],
            )
            self.assertIn("QEMU accelerator: kvm\n", stdout.getvalue())
            self.assertEqual(
                "[qemu] accelerator: kvm",
                (outputs / "boot-evidence.log").read_text().splitlines()[0],
            )

    def test_failed_qmp_handshake_records_unknown_accelerator(self) -> None:
        def handshake(*_args: object) -> NoReturn:
            raise boot_test.QmpHandshakeError("no greeting")

        with tempfile.TemporaryDirectory() as directory:
            outputs = pathlib.Path(directory) / "outputs"
            with (
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
                mock.patch.dict(
                    "os.environ",
                    {"TEST_TMPDIR": directory, "TEST_UNDECLARED_OUTPUTS_DIR": str(outputs)},
                    clear=True,
                ),
            ):
                boot_test._boot(
                    "image.raw",
                    "qemu",
                    "qemu-data",
                    boot_test._BootOptions(
                        readiness_marker="READY",
                        shutdown_markers=("SHUTDOWN",),
                    ),
                    boot_test._BootHost(
                        process_factory=lambda *_args, **_kwargs: _Process(),
                        qmp_handshake=handshake,
                        sleep=lambda _seconds: None,
                    ),
                )
            self.assertEqual(
                "[qemu] accelerator: unknown",
                (outputs / "boot-evidence.log").read_text().splitlines()[0],
            )

    def test_usb_interface_attaches_the_image_as_a_removable_usb_drive(self) -> None:
        command = self._lifecycle_boot(b"READY\nSHUTDOWN\n", disk_interface="usb")
        self.assertEqual(
            [
                "-device",
                "qemu-xhci,id=xhci",
                "-drive",
                "if=none,id=image,format=raw,snapshot=on,file=" + str(pathlib.Path("image.raw").absolute()),
                "-device",
                "usb-storage,bus=xhci.0,drive=image,removable=on",
            ],
            command[-6:],
        )
        self.assertNotIn("if=usb", " ".join(command))

    def test_serial_input_answers_each_prompt_once_in_order(self) -> None:
        serial = b"PROMPT\nfirst\nPROMPT\nNEVER ASKED\nREADY\nSHUTDOWN\n"
        received = bytearray()
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "vars.fd").write_bytes(b"vars")
            (root / "guest-serial.log").write_bytes(serial)
            readers = []

            def factory(command: list[str], **_kwargs: object) -> _Process:
                chardev = command[command.index("-chardev") + 1]
                input_path = dict(option.split("=", 1) for option in chardev.split(",")[1:])["input-path"]
                readers.append(os.open(input_path, os.O_RDONLY | os.O_NONBLOCK))
                return _Process()

            with (
                mock.patch.dict("os.environ", {"TEST_TMPDIR": directory}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                boot_test._boot(
                    "image.raw",
                    "qemu",
                    "qemu-data",
                    boot_test._BootOptions(
                        firmware_vars=str(root / "vars.fd"),
                        readiness_marker="READY",
                        shutdown_markers=("SHUTDOWN",),
                        serial_input=(("PROMPT", "yes\n"), ("PROMPT", "again\n"), ("LATER", "never\n")),
                    ),
                    boot_test._BootHost(
                        process_factory=factory,
                        qmp_handshake=lambda *_args: None,
                        sleep=lambda _seconds: None,
                    ),
                )
            with contextlib.suppress(BlockingIOError):
                while chunk := os.read(readers[0], 4096):
                    received += chunk
            os.close(readers[0])
        self.assertEqual(b"yes\nagain\n", bytes(received))

    def test_serial_input_types_the_kernel_name_of_the_last_listed_devpath_below_a_prefix(self) -> None:
        serial = (
            b"  /dev/nvme0n1: spare, /devices/pci0000:00/0000:00:07.0/0000:02:00.0/nvme/nvme0/nvme0n1\r\n"
            b"  /dev/nvme1n1: target, /devices/pci0000:00/0000:00:06.0/0000:01:00.0/nvme/nvme1/nvme1n1\r\n"
            b"  excluded /dev/vda: read-only, /devices/pci0000:00/0000:00:07.0/0000:02:00.0/virtio0/block/vda\r\n"
            b"type a name\r\nnvme1n1\r\n"
            b"  /dev/nvme9n1: /devices/pci0000:00/0000:00:06.0/0000:01:00.0/nvme/nvme9/nvme9n1\r\n"
            b"0 disks match TargetDevpath=/devices/pci0000:00/0000:00:06.0/*\r\n"
            b"type a name\r\n"
        )
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)
        answers = boot_test._SerialInput(
            (("type a name", "{target}\n"), ("type a name", "erase {target} {spare}\n")),
            writer,
            {"target": "/devices/pci0000:00/0000:00:06.0/", "spare": "/devices/pci0000:00/0000:00:07.0/"},
        )
        answers.answer_prompts(serial)
        self.assertEqual(b"nvme1n1\nerase nvme9n1 vda\n", os.read(reader, 4096))

    def test_serial_input_rejects_a_disk_that_the_serial_console_did_not_show(self) -> None:
        answers = boot_test._SerialInput(
            (("type a name", "{target}\n"),), None, {"target": "/devices/pci0000:00/0000:00:06.0/"}
        )
        with self.assertRaisesRegex(ValueError, "showed no disk below /devices/pci0000:00/0000:00:06.0/"):
            answers.answer_prompts(b"  /dev/sda: /devices/pci0000:00/0000:00:01.0/usb2/block/sda\r\ntype a name\r\n")

    def test_serial_input_is_attached_only_when_configured(self) -> None:
        command = self._lifecycle_boot(b"READY\nSHUTDOWN\n")
        self.assertNotIn("input-path", command[command.index("-chardev") + 1])

    def _phase_host(
        self, commands: list[list[str]], guest: Callable[[str, pathlib.Path, list[str]], None]
    ) -> boot_test._BootHost:
        """Returns a host whose fake QEMU logs its phase's readiness, calls guest, and records its command."""

        def factory(command: list[str], cwd: pathlib.Path, **_kwargs: object) -> _Process:
            commands.append(command)
            phase = pathlib.Path(cwd).name
            (pathlib.Path(cwd) / "guest-serial.log").write_bytes(phase.encode() + b" READY\nSHUTDOWN\n")
            guest(phase, pathlib.Path(cwd), command)
            return _Process()

        return boot_test._BootHost(
            process_factory=factory,
            qmp_handshake=lambda *_args: None,
            sleep=lambda _seconds: None,
        )

    def _make_temporary_directory(self) -> pathlib.Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return pathlib.Path(directory.name)

    def _add_test_options(self, phase: boot_test._Phase, variables: pathlib.Path) -> boot_test._Phase:
        """Returns phase with the variable store template, the readiness marker of _phase_host, and its shutdown."""
        return dataclasses.replace(
            phase,
            options=dataclasses.replace(
                phase.options,
                firmware_vars=str(variables),
                readiness_marker=phase.name + " READY",
                shutdown_markers=("SHUTDOWN",),
            ),
        )

    def _boot_phases(
        self,
        phases: Iterable[boot_test._Phase],
        target_disks: Iterable[boot_test._TargetDisk],
        guest: Callable[[str, pathlib.Path, list[str]], None] = lambda *_args: None,
        expected_failure: str | None = None,
        image_writable: bool = False,
    ) -> tuple[list[list[str]], pathlib.Path]:
        """Boots phases whose fake QEMU calls guest with the phase name, scratch directory and command.

        Returns the commands and the outputs directory. With expected_failure, the test must fail with it.
        """
        directory = self._make_temporary_directory()
        image = directory / "medium.raw" if image_writable else pathlib.Path("image.raw")
        if image_writable:
            image.write_bytes(b"image")
        outputs = directory / "outputs"
        (directory / "vars.fd").write_bytes(b"template")
        commands: list[list[str]] = []
        stderr = io.StringIO()
        with (
            mock.patch.dict(
                "os.environ",
                {"TEST_TMPDIR": str(directory), "TEST_UNDECLARED_OUTPUTS_DIR": str(outputs)},
                clear=True,
            ),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(stderr),
            self.assertRaises(SystemExit) if expected_failure else contextlib.nullcontext(),
        ):
            boot_test._boot_phases(
                boot_test._Machine(str(image), "qemu", "qemu-data", tuple(target_disks), image_writable),
                [self._add_test_options(phase, directory / "vars.fd") for phase in phases],
                self._phase_host(commands, guest),
            )
        self.assertIn(expected_failure or "", stderr.getvalue())
        return commands, outputs

    def test_phases_attach_a_writable_image_copy_and_override_disk_interfaces(self) -> None:
        seen: list[tuple[str, bytes]] = []

        def guest(phase: str, scratch: pathlib.Path, _command: list[str]) -> None:
            copy = scratch.parent / "image.raw"
            seen.append((phase, copy.read_bytes()))
            copy.write_bytes(phase.encode())

        commands, _ = self._boot_phases(
            [
                boot_test._Phase("install", boot_test._BootOptions(disk_interface="usb"), True, ("target",)),
                boot_test._Phase(
                    "installed",
                    boot_test._BootOptions(),
                    False,
                    ("target",),
                    disk_interfaces={"target": "virtio"},
                ),
            ],
            [boot_test._TargetDisk("target", 1 << 20, 6, "nvme")],
            guest,
            image_writable=True,
        )
        self.assertEqual([("install", b"image"), ("installed", b"install")], seen)
        drive = [argument for argument in commands[0] if argument.startswith("if=none,id=image,")]
        self.assertEqual(1, len(drive))
        self.assertNotIn("snapshot=on", drive[0])
        self.assertTrue(drive[0].endswith("/image.raw"))
        self.assertIn("nvme,drive=target,bus=target-port,serial=target", commands[0])
        self.assertIn("virtio-blk-pci,drive=target,bus=target-port,serial=target", commands[1])

    def test_gpt_content_gives_a_target_disk_an_empty_partition_table(self) -> None:
        path = self._make_temporary_directory() / "disk.raw"
        with open(path, "wb") as disk:
            disk.truncate(8 << 20)
        boot_test._write_empty_gpt(path, 8 << 20)
        self.assertEqual((512, []), partition_metadata.read_table(path))
        self.assertEqual(b"\x55\xaa", path.read_bytes()[510:512])

    def test_luks2_content_and_sector_size_give_a_target_disk_a_signature_and_its_block_size(self) -> None:
        commands, _ = self._boot_phases(
            [boot_test._Phase("install", boot_test._BootOptions(), True, ("target",))],
            [boot_test._TargetDisk("target", 1 << 20, 6, "nvme", "luks2", 4096)],
            lambda _phase, scratch, _command: self.assertEqual(
                b"LUKS\xba\xbe\x00\x02", (scratch.parent / "disks" / "target.raw").read_bytes()[:8]
            ),
        )
        self.assertIn(
            "nvme,drive=target,bus=target-port,serial=target,logical_block_size=4096,physical_block_size=4096",
            commands[0],
        )

    def _write_release(self, directory: pathlib.Path) -> pathlib.Path:
        """Writes a release image with an ESP, a populated root and an inactive slot, each with data."""
        raw = partition_metadata_test.image(
            [
                (1, 2048, 4095, gpt_partitions.ESP, "esp"),
                (2, 4096, 6143, gpt_partitions.ROOT_X86_64, "os_1"),
                (3, 6144, 8191, gpt_partitions.ROOT_X86_64, "_empty"),
            ]
        )
        for lba, value in ((2048, 1), (4096, 2), (6144, 3)):
            raw[lba * 512] = value
        path = directory / "release.raw"
        path.write_bytes(raw)
        return path

    def test_installed_disk_must_have_the_release_partition_table_and_partitions(self) -> None:
        directory = self._make_temporary_directory()
        release = self._write_release(directory)
        target = directory / "target.raw"
        _, check = boot_test._make_install_checks(
            boot_test._InstallExpectations(installed=("target",), release_image=str(release))
        )

        def write_target(mutate: Callable[[bytearray], object]) -> None:
            raw = bytearray(release.read_bytes())
            mutate(raw)
            target.write_bytes(raw)

        # An inactive slot is not copied, so what it holds does not matter.
        write_target(lambda raw: raw.__setitem__(6144 * 512, 9))
        check({"target": target})

        def set_read_only(array: bytearray) -> None:
            array[128 + 48 : 128 + 56] = (1 << 60).to_bytes(8, "little")

        for mutate, error in (
            (lambda raw: raw.__setitem__(4096 * 512, 9), r"partition 2 \(os_1\) of target disk 'target' differs"),
            (lambda raw: raw.__setitem__(2048 * 512, 9), r"partition 1 \(esp\) of target disk 'target' differs"),
            (
                lambda raw: partition_metadata_test._rewrite_arrays(raw, set_read_only),
                r"target disk 'target' has the partitions .*os_1 .* attributes 0x1000000000000000; .* but the release",
            ),
            (lambda raw: raw.__setitem__(slice(512, 1024), bytes(512)), "target disk 'target' has no valid GPT: "),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                write_target(mutate)
                check({"target": target})

    def test_image_must_be_unchanged_apart_from_its_esp_and_disks_as_before(self) -> None:
        directory = self._make_temporary_directory()
        original = self._write_release(directory)
        image = directory / "image.raw"
        spare = directory / "spare.raw"
        spare.write_bytes(b"spare")
        before, check = boot_test._make_install_checks(
            boot_test._InstallExpectations(unchanged=("spare",), image_unchanged=True, original_image=str(original))
        )
        disks = {"spare": spare, boot_test.IMAGE_DISK: image}
        raw = bytearray(original.read_bytes())
        raw[2048 * 512 + 1] = 7
        image.write_bytes(raw)
        before(disks)
        check(disks)
        raw[4096 * 512 + 1] = 7
        image.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, r"partition 2 \(os_1\) of the attached image differs"):
            check(disks)
        image.write_bytes(original.read_bytes())
        spare.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "target disk 'spare' changed"):
            check(disks)

    def test_target_disks_are_sparse_disks_behind_root_ports_in_their_slots(self) -> None:
        sizes = {}

        def guest(_phase: str, scratch: pathlib.Path, _command: list[str]) -> None:
            for disk in ("target", "spare"):
                path = scratch.parent / "disks" / (disk + ".raw")
                sizes[disk] = (path.stat().st_size, path.stat().st_blocks)

        commands, _ = self._boot_phases(
            [boot_test._Phase("install", boot_test._BootOptions(), target_disks=("target", "spare"))],
            [boot_test._TargetDisk("target", 4 << 20, 6, "nvme"), boot_test._TargetDisk("spare", 8 << 20, 0x1E)],
            guest,
        )
        command = commands[0]
        start = command.index("-device")
        disk_path = command[start + 3].split("file=")[1]
        self.assertEqual(
            [
                "-device",
                "pcie-root-port,id=target-port,bus=pcie.0,chassis=6,addr=06.0",
                "-drive",
                "if=none,id=target,format=raw,discard=unmap,detect-zeroes=unmap,file=" + disk_path,
                "-device",
                "nvme,drive=target,bus=target-port,serial=target",
                "-device",
                "pcie-root-port,id=spare-port,bus=pcie.0,chassis=30,addr=1e.0",
                "-drive",
                "if=none,id=spare,format=raw,discard=unmap,detect-zeroes=unmap,file="
                + disk_path[: -len("target.raw")]
                + "spare.raw",
                "-device",
                "virtio-blk-pci,drive=spare,bus=spare-port,serial=spare",
            ],
            command[start : start + 12],
        )
        self.assertTrue(disk_path.endswith("/disks/target.raw"))
        self.assertEqual((4 << 20, 0), sizes["target"])
        self.assertEqual((8 << 20, 0), sizes["spare"])
        # Root ports come before the devices that QEMU places in the first free slots, such as the image's.
        self.assertLess(start, command.index("if=virtio,format=raw,snapshot=on,file=" + os.path.abspath("image.raw")))

    def test_phases_keep_target_disks_and_firmware_variables_and_check_disks_in_between(self) -> None:
        events: list[tuple[str, object, bytes]] = []

        def guest(phase: str, scratch: pathlib.Path, _command: list[str]) -> None:
            variables, disk = scratch.parent / "firmware-vars.fd", scratch.parent / "disks" / "target.raw"
            events.append((phase, variables.read_bytes(), disk.read_bytes()[:5]))
            for path in (variables, disk):
                with open(path, "r+b") as file:
                    file.write(phase.encode())

        def check(disks: Mapping[str, pathlib.Path]) -> None:
            events.append(("check", sorted(disks), disks["target"].read_bytes()[:5]))

        usb = boot_test._BootOptions(disk_interface="usb")
        commands, outputs = self._boot_phases(
            [
                boot_test._Phase("first", usb, boot_image=True, target_disks=("target", "spare"), check=check),
                boot_test._Phase("second", usb, boot_image=False, target_disks=("target",)),
            ],
            [boot_test._TargetDisk("target", 1 << 20, 6), boot_test._TargetDisk("spare", 1 << 20, 7)],
            guest,
        )
        self.assertEqual(
            [
                ("first", b"template", b"\0" * 5),
                ("check", [boot_test.IMAGE_DISK, "spare", "target"], b"first"),
                ("second", b"firstate", b"first"),
            ],
            events,
        )
        self.assertIn("usb-storage,bus=xhci.0,drive=image,removable=on", commands[0])
        second = " ".join(commands[1])
        self.assertNotIn("image.raw", second)
        self.assertNotIn("qemu-xhci", second)
        self.assertNotIn("spare", second)
        self.assertIn("virtio-blk-pci,drive=target,bus=target-port,serial=target", commands[1])
        for phase in ("first", "second"):
            self.assertIn(phase + " READY", (outputs / phase / "guest-serial.log").read_text())

    def test_failed_disk_check_ends_the_test_before_the_next_phase(self) -> None:
        def check(_disks: Mapping[str, pathlib.Path]) -> None:
            raise ValueError("target disk has no partition table")

        commands, _ = self._boot_phases(
            [
                boot_test._Phase("first", boot_test._BootOptions(), True, ("target",), check),
                boot_test._Phase("second", boot_test._BootOptions(), False, ("target",)),
            ],
            [boot_test._TargetDisk("target", 1 << 20, 6)],
            expected_failure="TARGET_DISK_FAILURE: target disk has no partition table",
        )
        self.assertEqual(1, len(commands))

    def test_disk_expectations_compare_partition_labels_and_require_blank_disks(self) -> None:
        root = self._make_temporary_directory()
        (root / "target.raw").write_bytes(partition_metadata_test.image())
        with open(root / "blank.raw", "wb") as blank:
            blank.truncate(1 << 20)
        (root / "written.raw").write_bytes(b"\0" * 4096 + b"x")
        disks = {name: root / (name + ".raw") for name in ("target", "blank", "written")}
        check = boot_test._make_disk_check({"target": ("root-x86-64",)}, ("blank",))
        check(disks)
        for expectations, error in (
            (
                ({"target": ("esp", "root-x86-64")}, ()),
                r"target disk 'target' has partitions \['root-x86-64'\], expected \['esp', 'root-x86-64'\]",
            ),
            (({"blank": ()}, ()), "target disk 'blank' has no valid GPT"),
            (({}, ("written",)), "target disk 'written' is not blank: it has data at byte 4096"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                boot_test._make_disk_check(*expectations)(disks)

    def test_phases_from_config_give_each_phase_its_markers_disks_input_and_check(self) -> None:
        options = boot_test._BootOptions(readiness_marker="DEFAULT", disk_interface="usb")
        install, installed = boot_test._parse_phases(
            {
                "phases": [
                    {
                        "name": "install",
                        "boot_image": True,
                        "target_disks": ["target", "spare"],
                        "readiness_marker": "INSTALLED",
                        "progress_markers": ["COPYING"],
                        "serial_input": [["type yes", "yes\n"]],
                        "expect_blank": ["spare"],
                    },
                    {"name": "installed", "boot_image": False, "target_disks": ["target"], "readiness_marker": "UP"},
                ]
            },
            options,
        )
        self.assertEqual(
            ("install", True, ("target", "spare")), (install.name, install.boot_image, install.target_disks)
        )
        self.assertEqual(
            ("INSTALLED", ("COPYING",)), (install.options.readiness_marker, install.options.progress_markers)
        )
        self.assertEqual((("type yes", "yes\n"),), install.options.serial_input)
        self.assertEqual("usb", install.options.disk_interface)
        self.assertIsNotNone(install.check)
        self.assertEqual(
            ("installed", False, ("target",)), (installed.name, installed.boot_image, installed.target_disks)
        )
        self.assertEqual(
            ("UP", (), ()),
            (installed.options.readiness_marker, installed.options.progress_markers, installed.options.serial_input),
        )
        self.assertIsNone(installed.check)

    def test_phases_from_config_give_each_phase_its_deadline_interfaces_and_install_checks(self) -> None:
        release = self._write_release(self._make_temporary_directory())
        install, installed = boot_test._parse_phases(
            {
                "release_image": str(release),
                "phases": [
                    {
                        "name": "install",
                        "boot_image": True,
                        "target_disks": ["target"],
                        "readiness_marker": "INSTALLED",
                        "boot_timeout_seconds": 480,
                        "expect_installed": ["target"],
                    },
                    {
                        "name": "installed",
                        "boot_image": False,
                        "target_disks": ["target"],
                        "readiness_marker": "UP",
                        "disk_interfaces": {"target": "virtio"},
                    },
                ],
            },
            boot_test._BootOptions(boot_timeout_seconds=180),
        )
        self.assertEqual((480, 180), (install.options.boot_timeout_seconds, installed.options.boot_timeout_seconds))
        self.assertEqual(({}, {"target": "virtio"}), (install.disk_interfaces, installed.disk_interfaces))
        self.assertIsNotNone(install.check)
        self.assertIsNotNone(install.before)
        self.assertIsNone(installed.check)
        blank = release.with_name("blank.raw")
        blank.write_bytes(bytes(len(release.read_bytes())))
        assert install.check is not None
        with self.assertRaisesRegex(ValueError, "target disk 'target' has no valid GPT"):
            install.check({"target": blank})

    def test_config_is_json_and_preserves_exact_markers(self) -> None:
        value = json.dumps(
            {
                "readiness_marker": "READY",
                "shutdown_markers": ["SHUTDOWN", "POWERDOWN"],
            },
        )
        self.assertEqual("READY", json.loads(value)["readiness_marker"])


if __name__ == "__main__":
    unittest.main()
