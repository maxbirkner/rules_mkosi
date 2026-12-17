"""Regression tests for the wrapper's input-root and metadata handling."""

import hashlib
import importlib.util
import inspect
import json
import os
import pathlib
import shutil
import stat
import sys
import types
import unittest
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from unittest import mock

SEED = "00000000-0000-4000-8000-000000000015"
SEED_INT = uuid.UUID(SEED).int
SNAPSHOT = "20260912T080811Z"


def _load_wrapper(path: str | None) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("run_mkosi", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _prepare(root: pathlib.Path, name: str, mode: int, timestamp: int) -> pathlib.Path:
    source = root / name
    (source / "linked-dir").mkdir(parents=True)
    (source / "file-target").write_text("file\n")
    (source / "linked-dir" / "marker").write_text("directory\n")
    (source / "linked-file").symlink_to("file-target")
    (source / "linked-directory").symlink_to("linked-dir")
    os.chmod(source / "file-target", mode)
    os.chmod(source / "linked-dir" / "marker", mode)
    os.utime(source / "file-target", (timestamp, timestamp))
    os.utime(source / "linked-dir" / "marker", (timestamp, timestamp))
    os.symlink(source, root / "{}-root-link".format(name))
    return source


def _assert_normalized(path: pathlib.Path) -> None:
    assert stat.S_IMODE(path.stat().st_mode) == 0o755
    assert path.stat().st_mtime == 0
    assert stat.S_IMODE((path / "file-target").stat().st_mode) == 0o644
    assert (path / "file-target").stat().st_mtime == 0
    assert stat.S_IMODE((path / "linked-dir").stat().st_mode) == 0o755
    assert (path / "linked-dir").stat().st_mtime == 0
    assert (path / "linked-file").is_symlink()
    assert os.readlink(path / "linked-file") == "file-target"
    assert (path / "linked-directory").is_symlink()
    assert os.readlink(path / "linked-directory") == "linked-dir"


# Callable[..., object], since mypy rejects lambdas that bind loop variables as defaults for Callable[[], object].
def _expect_exit(function: Callable[..., object], message: str) -> None:
    try:
        function()
    except SystemExit as error:
        assert message in str(error), error
    else:
        raise AssertionError("expected failure containing {!r}".format(message))


def _configuration(**settings: object) -> types.SimpleNamespace:
    values = {"seed": uuid.UUID(SEED), "source_date_epoch": 0}
    values.update(settings)
    return types.SimpleNamespace(**values)


def _validate(
    wrapper: types.ModuleType,
    configuration: types.SimpleNamespace,
    allowed_paths: list[pathlib.Path],
    allowed_extra_tree: pathlib.Path | None = None,
    **settings: object,
) -> tuple[pathlib.Path, ...]:
    validation = wrapper.release_validation
    release = validation.ReleaseSettings(
        seed=SEED,
        source_date_epoch=0,
        distribution="debian",
        codename="trixie",
        snapshot=SNAPSHOT,
        **settings,
    )
    return validation.validate_release_configuration([configuration], release, allowed_paths, allowed_extra_tree)


# run_mkosi.py, from the test's first argument.
_WRAPPER_PATH = None


def _base_artifacts(root: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path]:
    base_tree = root / "base/root.tar"
    base_initrd = root / "base/initrd"
    other = root / "other.tar"
    staged = root / "staged"
    if not staged.exists():
        base_tree.parent.mkdir()
        base_tree.write_bytes(b"tar")
        base_initrd.write_bytes(b"initrd")
        other.write_bytes(b"tar")
        staged.mkdir()
    return base_tree, base_initrd, other, staged


class _WrapperTest(unittest.TestCase):
    """Loads run_mkosi.py once and gives every test case its own empty directory."""

    wrapper: types.ModuleType

    @classmethod
    def setUpClass(cls) -> None:
        cls.wrapper = _load_wrapper(_WRAPPER_PATH)

    def setUp(self) -> None:
        self.root = pathlib.Path(os.environ["TEST_TMPDIR"]) / self._testMethodName
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True)


class MaterializationTest(_WrapperTest):
    def test_materialized_metadata_does_not_depend_on_source_metadata(self) -> None:
        wrapper, root = self.wrapper, self.root
        first = _prepare(root, "first", 0o600, 946684800)
        second = _prepare(root, "second", 0o644, 1893456000)
        wrapper.tree.materialize_tree(root / "first-root-link", root / "out-first")
        wrapper.tree.materialize_tree(root / "second-root-link", root / "out-second")
        _assert_normalized(root / "out-first")
        _assert_normalized(root / "out-second")
        assert (root / "out-first/file-target").read_bytes() == (root / "out-second/file-target").read_bytes()
        assert first != second

    def test_declared_executables_keep_the_executable_mode(self) -> None:
        wrapper, root = self.wrapper, self.root
        executable = self._executable_tree()
        wrapper.tree.materialize_tree(executable, root / "out-executable", ["bin/tool"])
        assert stat.S_IMODE((root / "out-executable/bin/tool").stat().st_mode) == 0o755
        assert stat.S_IMODE((root / "out-executable/data").stat().st_mode) == 0o644

    def test_symlink_destination_is_rejected(self) -> None:
        wrapper, root = self.wrapper, self.root
        executable = self._executable_tree()
        (root / "out-first").mkdir()
        (root / "out-executable-link").symlink_to(root / "out-first")
        _expect_exit(
            lambda: wrapper.tree.materialize_tree(executable, root / "out-executable-link"),
            "materialization destination is a symlink",
        )

    def _executable_tree(self) -> pathlib.Path:
        executable = self.root / "executable"
        (executable / "bin").mkdir(parents=True)
        (executable / "bin/tool").write_text("#!/bin/sh\n")
        (executable / "data").write_text("data\n")
        return executable


class ManifestLinksTest(_WrapperTest):
    def setUp(self) -> None:
        super().setUp()
        self.restored = self.root / "restored"
        self.restored.mkdir()
        (self.restored / "target").write_text("target\n")
        (self.restored / "link").write_text("materialized link\n")
        self.manifest = self.root / "manifest.json"

    def test_manifest_symlinks_are_restored_with_epoch_mtimes(self) -> None:
        wrapper, restored, manifest = self.wrapper, self.restored, self.manifest
        manifest.write_text(json.dumps([{"kind": "symlink", "link_target": "target", "path": "link"}]))
        wrapper.tree.restore_manifest_links(restored, manifest)
        assert (restored / "link").is_symlink()
        assert (restored / "link").lstat().st_mtime == 0
        assert restored.stat().st_mtime == 0

    def test_invalid_manifest_links_are_rejected(self) -> None:
        wrapper, restored, manifest = self.wrapper, self.restored, self.manifest
        for entry, message in (
            ({"kind": "symlink", "link_target": "target", "path": "../escape"}, "invalid staging manifest path"),
            ({"kind": "symlink", "link_target": "target", "path": "absent"}, "staging manifest entry is missing"),
            ({"kind": "symlink", "link_target": "/target", "path": "target"}, "invalid staging manifest link"),
        ):
            with self.subTest(message=message):
                manifest.write_text(json.dumps([entry]))
                _expect_exit(lambda: wrapper.tree.restore_manifest_links(restored, manifest), message)


class ReleaseSandboxTest(_WrapperTest):
    def test_release_mirror_and_sandbox_tree_are_configured(self) -> None:
        wrapper, root = self.wrapper, self.root
        sandbox = wrapper.release_sandbox
        repository = root / "repository"
        (repository / "dists/trixie/main").mkdir(parents=True)
        (repository / "dists/trixie/main/Release").write_text("locked metadata\n")
        arguments: list[str] = []
        mirror = sandbox.configure_release_mirror(repository, root / "workspace", arguments)
        sandbox_tree = root / "workspace/release-sandbox"
        assert mirror.directory == root / "workspace/debian-snapshot"
        assert mirror.sandbox_tree == sandbox_tree
        assert arguments == ["--sandbox-tree", os.fspath(sandbox_tree)]
        assert (mirror.directory / "dists/trixie/main/Release").read_text() == "locked metadata\n"
        assert mirror.directory.stat().st_mtime == 0
        etc = sandbox_tree / "etc"
        assert (etc / "apt/apt.conf.d/99rules-mkosi-release").read_text() == (
            'Acquire::Languages "none";\nAcquire::By-Hash "no";\n'
        )
        assert (etc / "passwd").read_text() == sandbox.PASSWD
        assert (etc / "group").read_text() == sandbox.GROUP
        assert (etc / "hosts").read_text() == sandbox.HOSTS
        assert (etc / "nsswitch.conf").read_text() == sandbox.NSSWITCH
        assert not (etc / "apt/sources.list.d/mkosi.sources").exists()

    def test_mirror_sources_list_the_requested_components_at_the_repository_path(self) -> None:
        wrapper, root = self.wrapper, self.root
        repository = root / "repository"
        repository.mkdir()
        mirror = wrapper.release_sandbox.configure_release_mirror(repository, root / "workspace", [])
        mirror.write_sources("trixie", ("main", "contrib"))
        sources = mirror.sandbox_tree / "etc/apt/sources.list.d/mkosi.sources"
        assert sources.read_text() == (
            "Types: deb\nURIs: file:///repository\nSuites: trixie\nComponents: main contrib\nTrusted: yes\n"
        )
        assert sources.stat().st_mtime == 0

    def _write_extra_packages_index(self, *packages: tuple[str, bytes]) -> pathlib.Path:
        """Writes the index of the extra packages, given as Debian file name and content, as extra_packages.py does."""
        index = self.root / "extra-index"
        index.mkdir()
        entries = (
            "Package: {}\nFilename: ./{}\nSize: {}\nSHA256: {}\n".format(
                filename.partition("_")[0], filename, len(content), hashlib.sha256(content).hexdigest()
            )
            for filename, content in packages
        )
        (index / "Packages").write_text("\n".join(entries))
        (index / "Release").write_text("Origin: rules_mkosi\n")
        return index

    def _write_extra_package(self, name: str, content: bytes) -> pathlib.Path:
        """Writes an extra package input, which, like http_file's downloaded, need not have a Debian file name."""
        path = self.root / "inputs" / name / "downloaded"
        path.parent.mkdir(parents=True)
        path.write_bytes(content)
        path.chmod(0o555)
        return path

    # The SnapshotMirror class belongs to the runner that the test loads at run time.
    def _extra_packages_mirror(self, index: pathlib.Path, *packages: pathlib.Path) -> Any:  # noqa: ANN401
        repository = self.root / "repository"
        (repository / "dists").mkdir(parents=True, exist_ok=True)
        sandbox = self.wrapper.release_sandbox
        return sandbox.configure_release_mirror(
            repository, self.root / "workspace", [], sandbox.ExtraPackages(index, packages)
        )

    def test_extra_packages_are_placed_next_to_their_index_once(self) -> None:
        kernel, firmware = b"vendor-kernel deb", b"vendor-firmware deb"
        index = self._write_extra_packages_index(
            ("vendor-firmware_2_all.deb", firmware), ("vendor-kernel_1_amd64.deb", kernel)
        )
        mirror = self._extra_packages_mirror(
            index, self._write_extra_package("kernel", kernel), self._write_extra_package("firmware", firmware)
        )
        extra = mirror.directory / "rules-mkosi-extra-packages"
        assert sorted(entry.name for entry in extra.iterdir()) == [
            "Packages",
            "Release",
            "vendor-firmware_2_all.deb",
            "vendor-kernel_1_amd64.deb",
        ]
        assert (extra / "vendor-kernel_1_amd64.deb").read_bytes() == kernel
        assert (extra / "vendor-firmware_2_all.deb").read_bytes() == firmware
        for entry in extra.iterdir():
            assert stat.S_IMODE(entry.stat().st_mode) == 0o644, entry
            assert entry.stat().st_mtime == 0, entry
        assert stat.S_IMODE(extra.stat().st_mode) == 0o755
        assert extra.stat().st_mtime == 0

    def test_extra_packages_must_be_those_of_their_index(self) -> None:
        index = self._write_extra_packages_index(("vendor-kernel_1_amd64.deb", b"vendor-kernel deb"))
        cases = {
            "other": ((self._write_extra_package("other", b"other deb"),), "is not in the extra packages' index"),
            "missing": ((), "lacks vendor-kernel_1_amd64.deb of the extra packages' index"),
        }
        for name, (packages, message) in cases.items():
            with self.subTest(name=name):
                _expect_exit(lambda packages=packages: self._extra_packages_mirror(index, *packages), message)

    def test_extra_packages_index_file_names_stay_in_the_repository(self) -> None:
        content = b"vendor-kernel deb"
        index = self._write_extra_packages_index(("../vendor-kernel_1_amd64.deb", content))
        _expect_exit(
            lambda: self._extra_packages_mirror(index, self._write_extra_package("kernel", content)),
            "invalid file name ../vendor-kernel_1_amd64.deb in the extra packages' index",
        )

    def test_extra_packages_are_listed_before_the_snapshot_and_pinned(self) -> None:
        mirror = self._extra_packages_mirror(self._write_extra_packages_index())
        assert mirror.directory.stat().st_mtime == 0
        mirror.write_sources("trixie", ("main",))
        apt = mirror.sandbox_tree / "etc/apt"
        assert (apt / "sources.list.d/mkosi.sources").read_text() == (
            "Types: deb\nURIs: file:///repository/rules-mkosi-extra-packages\nSuites: ./\nTrusted: yes\n\n"
            "Types: deb\nURIs: file:///repository\nSuites: trixie\nComponents: main\nTrusted: yes\n"
        )
        assert (apt / "preferences.d/rules-mkosi-extra-packages.pref").read_text() == (
            "Package: *\nPin: release o=rules_mkosi,l=rules-mkosi-extra-packages\nPin-Priority: 1100\n"
        )

    def test_snapshot_mirror_without_extra_packages_pins_nothing(self) -> None:
        repository = self.root / "repository"
        repository.mkdir()
        mirror = self.wrapper.release_sandbox.configure_release_mirror(repository, self.root / "workspace", [])
        mirror.write_sources("trixie", ("main",))
        assert not (mirror.directory / "rules-mkosi-extra-packages").exists()
        assert not (mirror.sandbox_tree / "etc/apt/preferences.d").exists()

    def test_extra_packages_cannot_shadow_snapshot_content(self) -> None:
        (self.root / "repository/rules-mkosi-extra-packages").mkdir(parents=True)
        index = self._write_extra_packages_index()
        _expect_exit(lambda: self._extra_packages_mirror(index), "already contains rules-mkosi-extra-packages")

    def test_pinned_origin_and_label_are_those_of_the_extra_packages_release_file(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "extra_packages", pathlib.Path(inspect.getfile(self.wrapper)).with_name("extra_packages.py")
        )
        assert spec is not None and spec.loader is not None
        indexer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(indexer)
        sandbox = self.wrapper.release_sandbox
        assert (indexer.REPOSITORY_ORIGIN, indexer.REPOSITORY_LABEL) == (
            sandbox.EXTRA_PACKAGES_ORIGIN,
            sandbox.EXTRA_PACKAGES_LABEL,
        )

    def test_release_patches_do_not_read_host_identity_files(self) -> None:
        release_setup = inspect.getsource(self.wrapper.release_patches)
        for host_file in ("/etc/passwd", "/etc/group", "/etc/hosts"):
            assert host_file not in release_setup

    def test_host_dependent_matching_sections_are_rejected(self) -> None:
        wrapper = self.wrapper
        for section in ("Match", "TriggerMatch"):
            with self.subTest(section=section):
                _expect_exit(
                    lambda section=section: wrapper.release_validation.validate_ini_section(section),
                    "host-dependent matching",
                )
        wrapper.release_validation.validate_ini_section("Content")

    def test_uki_profiles_cannot_set_sign_expected_pcr(self) -> None:
        validation = self.wrapper.release_validation
        _expect_exit(
            lambda: validation.validate_ini_setting("UKIProfile", "SignExpectedPcr"),
            "[UKIProfile] SignExpectedPcr= is not supported",
        )
        validation.validate_ini_setting("UKIProfile", "Cmdline")
        validation.validate_ini_setting("Validation", "SignExpectedPcr")


class CommandLineTest(_WrapperTest):
    def test_preamble_options_are_parsed(self) -> None:
        command_line = self.wrapper.command_line
        preamble, arguments = command_line.parse_preamble(
            [
                "--executable-path",
                "bin/a",
                "--executable-path",
                "bin/b",
                "--kernel-preflight",
                "preflight",
                "--debian-tools-sha256",
                "digest",
                "--release-source-date-epoch",
                "7",
                "--debian-snapshot-components",
                "main,contrib",
                "--",
                "-C",
                "config",
            ]
        )
        assert preamble.executable_paths == ["bin/a", "bin/b"]
        assert preamble.kernel_preflight == os.path.abspath("preflight")
        assert preamble.debian_tools_sha256 == "digest"
        assert preamble.release_source_date_epoch == 7
        assert preamble.debian_snapshot_components == ("main", "contrib")
        assert preamble.release_seed is None
        assert arguments == ["-C", "config"]

    def test_invalid_preambles_are_rejected(self) -> None:
        command_line = self.wrapper.command_line
        for argv, message in (
            (["--unknown", "value", "--"], "invalid run_mkosi.py preamble"),
            (["--kernel-preflight"], "invalid run_mkosi.py preamble"),
            (["--kernel-preflight", "preflight"], "run_mkosi.py preamble is missing --"),
            (["--release-seed", "seed", "--"], "run_mkosi.py requires --kernel-preflight"),
            (["--release-source-date-epoch", "now", "--"], "release source date epoch must be an integer"),
            (["--debian-snapshot-components", "contrib", "--"], "comma-separated list including main"),
            (["--debian-snapshot-components", "main,", "--"], "comma-separated list including main"),
        ):
            with self.subTest(argv=argv):
                _expect_exit(lambda argv=argv: command_line.parse_preamble(argv), message)

    def test_mkosi_path_options_are_made_absolute(self) -> None:
        command_line = self.wrapper.command_line
        assert command_line.absolute_paths(["--include=config", "--format=disk", "build"]) == [
            "--include=" + os.path.abspath("config"),
            "--format=disk",
            "build",
        ]
        _expect_exit(lambda: command_line.absolute_paths(["--tools-tree"]), "mkosi path option is missing its value")

    def test_declared_paths_skip_mkosi_constants(self) -> None:
        command_line = self.wrapper.command_line
        assert command_line.declared_paths(
            ["-C", "/config", "--initrd", "default", "--initrd", "/initrd", "--base-tree=/base"]
        ) == ["/config", "/initrd", "/base"]

    def test_initrd_default_constant_is_not_made_absolute(self) -> None:
        command_line = self.wrapper.command_line
        # mkosi's "default" initrd constant is not a path relative to the action's working directory.
        assert command_line.absolute_paths(["--initrd=default", "--initrd", "default", "--base-tree", "base.tar"]) == [
            "--initrd=default",
            "--initrd",
            "default",
            "--base-tree",
            os.path.abspath("base.tar"),
        ]
        assert command_line.absolute_paths(["--initrd", "initrd"]) == ["--initrd", os.path.abspath("initrd")]

    def test_mkosi_option_value_comes_from_exactly_one_mkosi_argument(self) -> None:
        command_line = self.wrapper.command_line
        argv = ["--release-seed", "x", "--", "--output-directory", "out"]
        assert command_line.mkosi_option_value(argv, "--output-directory") == "out"
        _expect_exit(
            lambda: command_line.mkosi_option_value(["--output-directory", "preamble", "--"], "--output-directory"),
            "expected exactly one mkosi --output-directory argument",
        )

    def test_release_stage_follows_the_release_inputs(self) -> None:
        command_line = self.wrapper.command_line
        assert command_line.release_stage(False, None, None, None, None) is None
        # A tracer build may install packages from the snapshot repository without becoming a release.
        assert command_line.release_stage(False, "repository", None, None, None) is None
        assert command_line.release_stage(True, "repository", None, None, None) == "image"
        assert command_line.release_stage(True, "repository", None, None, "initrd") == "base"
        assert command_line.release_stage(True, None, "root.tar", "initrd", None) == "finalize"

    def test_inconsistent_release_inputs_are_rejected(self) -> None:
        command_line = self.wrapper.command_line
        for options, message in (
            ((True, None, "root.tar", None, None), "requires both --release-base-tree and --release-initrd"),
            ((True, "repository", "root.tar", "initrd", None), "cannot use the Debian snapshot or produce a base"),
            ((True, None, "root.tar", "initrd", "initrd"), "cannot use the Debian snapshot or produce a base"),
            ((True, None, None, None, "initrd"), "a release base requires the Debian snapshot repository"),
            ((False, None, "root.tar", "initrd", None), "incomplete release configuration"),
            ((True, None, None, None, None), "incomplete release configuration"),
        ):
            with self.subTest(options=options):
                _expect_exit(lambda options=options: command_line.release_stage(*options), message)

    def test_snapshot_repository_requires_its_components(self) -> None:
        preamble, _ = self.wrapper.command_line.parse_preamble(
            ["--kernel-preflight", "preflight", "--debian-snapshot-repository", "repository", "--"]
        )
        _expect_exit(lambda: self.wrapper._release_stage(preamble), "incomplete Debian snapshot configuration")
        preamble.debian_snapshot_components = ("main",)
        _expect_exit(lambda: self.wrapper._release_stage(preamble), "incomplete Debian snapshot configuration")
        preamble.debian_snapshot_architecture = "arm64"
        assert self.wrapper._release_stage(preamble) is None

    def test_foreign_architecture_builds_run_in_the_checked_binfmt_runner(self) -> None:
        preamble = ["--kernel-preflight", "preflight", "--foreign-architecture", "arm64"]
        preamble += ["--foreign-emulator", "qemu", "--binfmt-runner", "runner", "--", "-C", "config"]
        with mock.patch.object(self.wrapper.diagnostics, "run_kernel_preflight") as preflight:
            prefix = self.wrapper._foreign_architecture_prefix(preamble)
        runner, emulator = os.path.abspath("runner"), os.path.abspath("qemu")
        assert prefix == [runner, "--architecture", "arm64", "--emulator", emulator, "--"], prefix
        preflight.assert_called_once_with(
            runner, "the arm64 image build", arguments=["--architecture", "arm64", "--emulator", emulator, "--check"]
        )
        assert self.wrapper._foreign_architecture_prefix(["--kernel-preflight", "preflight", "--"]) == []
        _expect_exit(
            lambda: self.wrapper._foreign_architecture_prefix(["--foreign-architecture", "arm64", "--"]),
            "incomplete foreign architecture configuration",
        )

    def test_extra_packages_require_the_snapshot_repository(self) -> None:
        preamble, _ = self.wrapper.command_line.parse_preamble(
            [
                "--kernel-preflight",
                "preflight",
                "--extra-packages-index",
                "extra",
                "--extra-package",
                "a.deb",
                "--extra-package",
                "b.deb",
                "--",
            ]
        )
        assert preamble.extra_packages_index == os.path.abspath("extra")
        assert preamble.extra_packages == [os.path.abspath("a.deb"), os.path.abspath("b.deb")]
        _expect_exit(lambda: self.wrapper._release_stage(preamble), "extra packages require the Debian snapshot")

    def test_extra_packages_require_their_index(self) -> None:
        preamble, _ = self.wrapper.command_line.parse_preamble(
            [
                "--kernel-preflight",
                "preflight",
                "--debian-snapshot-repository",
                "repository",
                "--debian-snapshot-components",
                "main",
                "--debian-snapshot-architecture",
                "amd64",
                "--extra-package",
                "a.deb",
                "--",
            ]
        )
        _expect_exit(lambda: self.wrapper._release_stage(preamble), "extra packages require their index")


class ReleaseConfigurationTest(_WrapperTest):
    def test_reproducible_release_configuration_is_accepted(self) -> None:
        _validate(self.wrapper, _configuration(), [self.root])

    def test_architecture_must_be_the_snapshot_architecture(self) -> None:
        _validate(self.wrapper, _configuration(architecture="x86-64"), [self.root])
        _validate(self.wrapper, _configuration(architecture="arm64"), [self.root], architecture="arm64")
        _expect_exit(
            lambda: _validate(self.wrapper, _configuration(architecture="x86-64"), [self.root], architecture="arm64"),
            "configuration must resolve Architecture= to arm64, the architecture of the Debian snapshot (arm64)",
        )
        _expect_exit(
            lambda: _validate(self.wrapper, _configuration(architecture="arm64"), [self.root]),
            "configuration must resolve Architecture= to x86-64",
        )

    def test_snapshot_tracer_checks_the_architecture_of_the_requested_image(self) -> None:
        validation = self.wrapper.release_validation
        requested = types.SimpleNamespace(image="main", architecture="arm64")
        generated = types.SimpleNamespace(image="initrd", architecture="x86-64")
        validation.validate_architecture([requested, generated], "arm64")
        _expect_exit(lambda: validation.validate_architecture([requested], "amd64"), "Architecture= to x86-64")
        _expect_exit(lambda: validation.validate_architecture([requested], "armhf"), "unsupported Debian snapshot")

    def test_apt_components_are_main_plus_the_requested_snapshot_components(self) -> None:
        snapshot_components = ("main", "non-free-firmware")
        assert self.wrapper.release_validation.release_apt_components([], snapshot_components) == ("main",)
        assert (
            self.wrapper.release_validation.release_apt_components(
                ["non-free-firmware", "main", "non-free-firmware"],
                snapshot_components,
            )
            == snapshot_components
        )

    def test_repositories_must_be_snapshot_components(self) -> None:
        wrapper, root = self.wrapper, self.root
        snapshot_components = ("main", "non-free-firmware")
        _validate(wrapper, _configuration(repositories=["non-free-firmware"]), [root], components=snapshot_components)
        for repositories, components in (
            (["non-free-firmware"], ("main",)),
            (["contrib"], snapshot_components),
        ):
            with self.subTest(repositories=repositories, components=components):
                _expect_exit(
                    lambda repositories=repositories, components=components: _validate(
                        wrapper, _configuration(repositories=repositories), [root], components=components
                    ),
                    "absent from the Debian snapshot: " + repositories[0],
                )

    def test_declared_extra_tree_is_accepted(self) -> None:
        wrapper, root = self.wrapper, self.root
        safe_extra = root / "mkosi.extra"
        _validate(wrapper, _configuration(extra_trees=[types.SimpleNamespace(source=safe_extra)]), [root], safe_extra)

    def test_splash_names_a_file_inside_the_image(self) -> None:
        _validate(self.wrapper, _configuration(splash=pathlib.Path("/usr/share/boot/splash.bmp")), [self.root])

    def test_bios_release_rejects_uefi_settings(self) -> None:
        wrapper, root = self.wrapper, self.root
        for setting, value, message in (
            ("secure_boot", True, "SecureBoot"),
            ("unified_kernel_images", types.SimpleNamespace(value="yes"), "UnifiedKernelImages"),
            ("bootloader", types.SimpleNamespace(value="systemd-boot"), "UEFI Bootloader"),
        ):
            with self.subTest(setting=setting):
                _expect_exit(
                    lambda setting=setting, value=value: _validate(
                        wrapper, _configuration(**{setting: value}), [root], firmware="bios"
                    ),
                    message,
                )

    def test_unreproducible_or_host_dependent_settings_are_rejected(self) -> None:
        wrapper, root = self.wrapper, self.root
        for configuration, message in (
            (_configuration(seed=uuid.uuid4()), "Seed"),
            (_configuration(source_date_epoch=None), "SourceDateEpoch"),
            (_configuration(skeleton_trees=[types.SimpleNamespace(source=pathlib.Path("/etc"))]), "undeclared path"),
            (
                _configuration(proxy_peer_certificate=pathlib.Path("/etc/ssl/certs/ca-certificates.crt")),
                "undeclared path",
            ),
            (_configuration(proxy_url="http://proxy"), "cannot use a proxy"),
            (_configuration(extra_trees=[types.SimpleNamespace(source=root)]), "extra_trees is not supported"),
            (_configuration(microcode_host=True), "microcode_host is not supported"),
            (_configuration(build_scripts=[root / "build.sh"]), "build_scripts is not supported"),
            (_configuration(kernel_modules_include_host=True), "kernel_modules_include_host is not supported"),
            (
                _configuration(kernel_modules_initrd_include_host=True),
                "kernel_modules_initrd_include_host is not supported",
            ),
            (_configuration(kernel_modules_include=["host"]), "kernel_modules_include cannot include host modules"),
            (
                _configuration(kernel_modules_initrd_include=["host"]),
                "kernel_modules_initrd_include cannot include host modules",
            ),
            (
                _configuration(
                    distribution=types.SimpleNamespace(value="ubuntu"),
                    release="noble",
                    snapshot=SNAPSHOT,
                ),
                "must resolve to debian trixie snapshot",
            ),
            (
                _configuration(secure_boot_key_source=types.SimpleNamespace(source="engine")),
                "secure_boot_key_source is not supported",
            ),
            (_configuration(incremental=types.SimpleNamespace(value="yes")), "incremental mode is not supported"),
        ):
            with self.subTest(message=message):
                _expect_exit(lambda configuration=configuration: _validate(wrapper, configuration, [root]), message)

    def test_signing_and_encryption_keys_inside_declared_trees_are_rejected(self) -> None:
        wrapper, root = self.wrapper, self.root
        for setting, value, label in (
            ("secure_boot_key", root / "mkosi.key", "SecureBootKey="),
            ("secure_boot_certificate", root / "mkosi.crt", "SecureBootCertificate="),
            ("verity_key", root / "mkosi.key", "VerityKey="),
            ("verity_certificate", root / "mkosi.crt", "VerityCertificate="),
            ("sign_expected_pcr_key", root / "mkosi.key", "SignExpectedPcrKey="),
            ("sign_expected_pcr_certificate", root / "mkosi.crt", "SignExpectedPcrCertificate="),
            ("passphrase", root / "mkosi.passphrase", "Passphrase="),
            ("key", "0123456789ABCDEF", "Key="),
        ):
            with self.subTest(setting=setting):
                _expect_exit(
                    lambda setting=setting, value=value: _validate(wrapper, _configuration(**{setting: value}), [root]),
                    "release configuration {} is not supported".format(label),
                )

    def test_signed_expected_pcrs_are_rejected(self) -> None:
        wrapper, root = self.wrapper, self.root
        configuration = _configuration(sign_expected_pcr=types.SimpleNamespace(value="enabled"))
        _expect_exit(lambda: _validate(wrapper, configuration, [root]), "SignExpectedPcr=yes is not supported")
        _validate(wrapper, _configuration(sign_expected_pcr=types.SimpleNamespace(value="auto")), [root])


class TwoStageReleaseTest(_WrapperTest):
    def test_finalization_sandbox_tree_is_configured(self) -> None:
        wrapper, root = self.wrapper, self.root
        arguments: list[str] = []
        wrapper.release_sandbox.configure_release_sandbox(root / "finalize-workspace", arguments)
        assert arguments == ["--sandbox-tree", os.fspath(root / "finalize-workspace/release-sandbox")]
        assert (root / "finalize-workspace/release-sandbox/etc/passwd").read_text() == wrapper.release_sandbox.PASSWD

    def test_release_tar_command_is_sorted_and_owned_by_root(self) -> None:
        wrapper = self.wrapper
        tar = wrapper.release_patches.tar_command("/work/root", ["--exclude=./proc"], 1000)
        assert "--sort=name" in tar and "--sparse" not in tar
        assert tar[-4:] == ["--owner=root:0", "--group=root:0", "--exclude=./proc", "."]
        assert "--owner=root:0" not in wrapper.release_patches.tar_command("/work/root", [], 0)


@dataclass(frozen=True)
class _Image:
    environment: dict[str, str] = field(default_factory=dict)


class Ext4HashSeedTest(_WrapperTest):
    # HMAC-SHA256 keyed with the seed 00000000-0000-4000-8000-000000000015 of b"ext4-hash-seed", as a v4 UUID.
    DERIVED = "-E hash_seed=72f34218-ff7a-4099-b209-79df0df444ec"

    def _release(self, stage: str) -> object:
        validation = self.wrapper.release_validation
        return validation.ReleaseSettings(SEED, 0, "debian", "trixie", SNAPSHOT, stage=stage)

    def test_formatting_stages_derive_the_hash_seed_from_the_release_seed(self) -> None:
        patches = self.wrapper.release_patches
        for stage in ("image", "finalize"):
            with self.subTest(stage=stage):
                images = patches.with_release_ext4_hash_seed((_Image({"KEEP": "1"}), _Image()), self._release(stage))
                assert [image.environment for image in images] == [
                    {"KEEP": "1", "SYSTEMD_REPART_MKFS_OPTIONS_EXT4": self.DERIVED},
                    {"SYSTEMD_REPART_MKFS_OPTIONS_EXT4": self.DERIVED},
                ]

    def test_configured_mkfs_options_take_precedence(self) -> None:
        image = _Image({"SYSTEMD_REPART_MKFS_OPTIONS_EXT4": "-O ^orphan_file"})
        images = self.wrapper.release_patches.with_release_ext4_hash_seed((image,), self._release("image"))
        assert images == (image,)

    def test_base_stage_keeps_its_configuration(self) -> None:
        images = (_Image(),)
        assert self.wrapper.release_patches.with_release_ext4_hash_seed(images, self._release("base")) == images

    def test_hash_seed_depends_on_the_seed(self) -> None:
        derive = self.wrapper.release_patches.derive_ext4_hash_seed
        first, second = derive(uuid.UUID(SEED)), derive(uuid.UUID(int=SEED_INT + 1))
        assert first != second and first.version == 4 and first.variant == uuid.RFC_4122


class BaseInitrdPublicationTest(_WrapperTest):
    def setUp(self) -> None:
        super().setUp()
        self.output_directory = self.root / "base-output"
        self.output_directory.mkdir()
        (self.output_directory / "initrd.cpio.zst").write_bytes(b"initrd")

    def test_default_initrd_is_published_and_its_link_removed(self) -> None:
        wrapper, root, output_directory = self.wrapper, self.root, self.output_directory
        (output_directory / "initrd").symlink_to("initrd.cpio.zst")
        wrapper._publish_base_initrd(output_directory, root / "base.initrd")
        assert (root / "base.initrd").read_bytes() == b"initrd"
        assert not (output_directory / "initrd").exists() and not (output_directory / "initrd").is_symlink()

    def test_missing_default_initrd_link_is_rejected(self) -> None:
        wrapper, root, output_directory = self.wrapper, self.root, self.output_directory
        _expect_exit(
            lambda: wrapper._publish_base_initrd(output_directory, root / "missing.initrd"),
            "did not produce the default initrd link",
        )

    def test_default_initrd_link_outside_the_output_directory_is_rejected(self) -> None:
        wrapper, root, output_directory = self.wrapper, self.root, self.output_directory
        outside = root / "outside.cpio"
        outside.write_bytes(b"outside")
        (output_directory / "initrd").symlink_to(outside)
        _expect_exit(
            lambda: wrapper._publish_base_initrd(output_directory, root / "outside.initrd"),
            "is not a file in the output directory",
        )


class WorkspaceRemovalTest(_WrapperTest):
    def setUp(self) -> None:
        super().setUp()
        self.workspace = self.root / ".image-mkosi"
        self.image = self.root / "image.raw"
        self.mkosi_arguments = ["--", "--workspace-directory", os.fspath(self.workspace), "build"]

    def _mkosi(self, status: int) -> Callable[..., None]:
        def run(*_args: object, **_kwargs: object) -> None:
            (self.workspace / "debian-tools/usr").mkdir(parents=True, exist_ok=True)
            self.image.write_bytes(b"image")
            if status:
                raise SystemExit(status)

        return run

    def _run_main(self, status: int) -> None:
        argv = ["run_mkosi.py", "mkosi.py", "--kernel-preflight", "kernel_preflight", *self.mkosi_arguments]
        with (
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(self.wrapper.diagnostics, "run_kernel_preflight"),
            mock.patch.object(self.wrapper, "_run_mkosi", self._mkosi(status)),
        ):
            self.wrapper.main()

    def _run_release_parent(self, status: int) -> None:
        with mock.patch.object(self.wrapper, "_run_mkosi", self._mkosi(status)):
            self.wrapper._run_release_parent(["mkosi.py", *self.mkosi_arguments])

    def test_successful_build_removes_the_workspace_and_keeps_the_outputs(self) -> None:
        for name, run in (("main", self._run_main), ("release parent", self._run_release_parent)):
            with self.subTest(name):
                run(0)
                assert not self.workspace.exists()
                assert self.image.read_bytes() == b"image"

    def test_failed_build_keeps_the_workspace(self) -> None:
        for name, run in (("main", self._run_main), ("release parent", self._run_release_parent)):
            with self.subTest(name):
                shutil.rmtree(self.workspace, ignore_errors=True)
                with self.assertRaises(SystemExit):
                    run(1)
                assert (self.workspace / "debian-tools/usr").is_dir()


class FinalizeConfigurationTest(_WrapperTest):
    def setUp(self) -> None:
        super().setUp()
        self.base_tree, self.base_initrd, self.other, self.staged = _base_artifacts(self.root)

    def _finalize(self, **settings: object) -> tuple[pathlib.Path, ...]:
        values = {
            "distribution": types.SimpleNamespace(value="debian"),
            "release": "trixie",
            "snapshot": None,
            "base_trees": [self.base_tree],
            "initrds": [self.base_initrd],
        }
        values.update(settings)
        return _validate(
            self.wrapper,
            _configuration(**values),
            [self.staged],
            stage="finalize",
            base_tree=self.base_tree,
            base_initrd=self.base_initrd,
        )

    def test_declared_base_artifacts_are_allowed_outside_staged_paths(self) -> None:
        assert self.base_tree.resolve() in self._finalize()

    def test_finalization_accepts_cache_snapshot_and_initrd_module_settings(self) -> None:
        finalize = self._finalize
        finalize(cacheonly=types.SimpleNamespace(value="always"))
        finalize(snapshot=SNAPSHOT)
        # The finalization builds the kernel modules initrd, so it accepts these settings.
        finalize(
            kernel_modules_initrd=False,
            kernel_modules_initrd_include=["virtio"],
            kernel_modules_initrd_exclude=["drm"],
        )

    def test_finalization_rejects_package_and_base_changes(self) -> None:
        finalize, base_tree, base_initrd, other, staged = (
            self._finalize,
            self.base_tree,
            self.base_initrd,
            self.other,
            self.staged,
        )
        for settings, message in (
            ({"snapshot": "20260101T000000Z"}, "must resolve to debian trixie snapshot"),
            ({"packages": ["vim"]}, "cannot use Packages="),
            ({"build_packages": ["gcc"]}, "cannot use BuildPackages="),
            ({"volatile_packages": ["vim"]}, "cannot use VolatilePackages="),
            ({"remove_packages": ["apt"]}, "cannot use RemovePackages="),
            ({"package_directories": [staged]}, "cannot use PackageDirectories="),
            ({"volatile_package_directories": [staged]}, "cannot use VolatilePackageDirectories="),
            ({"base_trees": []}, "BaseTrees= must resolve to exactly the declared base tree"),
            ({"base_trees": [base_tree, other]}, "BaseTrees= must resolve to exactly the declared base tree"),
            ({"base_trees": [other]}, "BaseTrees= must resolve to exactly the declared base tree"),
            ({"initrds": []}, "Initrds= must resolve to exactly the declared base initrd"),
            ({"initrds": [base_initrd, other]}, "Initrds= must resolve to exactly the declared base initrd"),
            ({"cacheonly": types.SimpleNamespace(value="auto")}, "CacheOnly= must resolve to always"),
            (
                {"initrd_packages": ["cryptsetup"]},
                "cannot use InitrdPackages=: the default initrd is built by mkosi_base",
            ),
            ({"initrd_volatile_packages": ["vim"]}, "cannot use InitrdVolatilePackages="),
            ({"initrd_profiles": ["lvm"]}, "cannot use InitrdProfiles="),
            ({"skeleton_trees": [types.SimpleNamespace(source=pathlib.Path("/etc"))]}, "undeclared path"),
        ):
            with self.subTest(settings=settings):
                _expect_exit(lambda settings=settings: finalize(**settings), message)

    def test_finalization_requires_declared_base_artifacts(self) -> None:
        _expect_exit(
            lambda: _validate(self.wrapper, _configuration(), [self.staged], stage="finalize"),
            "requires a declared base tree and initrd",
        )

    def test_unknown_release_stage_is_rejected(self) -> None:
        _expect_exit(
            lambda: _validate(self.wrapper, _configuration(), [self.staged], stage="incremental"),
            "unknown release stage incremental",
        )


class BaseConfigurationTest(_WrapperTest):
    def setUp(self) -> None:
        super().setUp()
        _, _, self.other, self.staged = _base_artifacts(self.root)

    def _base(self, **settings: object) -> tuple[pathlib.Path, ...]:
        return _validate(self.wrapper, _configuration(**settings), [self.staged], stage="base")

    def test_base_accepts_initrd_and_image_id_settings(self) -> None:
        base = self._base
        base()
        base(image_id="rules-mkosi-ab")
        base(kernel_modules_initrd=True, initrd_packages=["cryptsetup"], initrd_profiles=["lvm"])

    def test_base_rejects_finalization_settings(self) -> None:
        base, other = self._base, self.other
        for settings, message in (
            ({"kernel_modules_initrd": False}, "cannot use KernelModulesInitrd=no"),
            (
                {"kernel_modules_initrd_include": ["virtio"]},
                "cannot use KernelModulesInitrdInclude=/KernelInitrdModules=",
            ),
            ({"kernel_modules_initrd_exclude": ["drm"]}, "cannot use KernelModulesInitrdExclude="),
            ({"image_version": "1"}, "release base configuration cannot set ImageVersion="),
            ({"base_trees": [other]}, "release configuration base_trees resolves undeclared path"),
        ):
            with self.subTest(settings=settings):
                _expect_exit(lambda settings=settings: base(**settings), message)


class VerityHashSizeTest(_WrapperTest):
    """A Verity=hash partition needs SizeMinBytes= or Minimize=; systemd-repart reserves only 4 KiB for it."""

    def _validate(self, definitions: dict[str, str]) -> tuple[pathlib.Path, ...]:
        """Validates repart definitions, keyed by their path below the first or the second repart directory."""
        directories = [self.root / "first", self.root / "second"]
        for directory in directories:
            shutil.rmtree(directory, ignore_errors=True)
        for path, text in definitions.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text("[Partition]\n" + text)
        return _validate(self.wrapper, _configuration(repart_dirs=directories), [self.root])

    def test_sized_verity_hash_partition_is_accepted(self) -> None:
        for definitions in (
            {"first/20-hash.conf": "Verity=hash\nSizeMinBytes=64M\n"},
            {"first/20-hash.conf": "Verity=hash\nMinimize=best\n"},
            {"first/20-hash.conf": "Verity=hash\nMinimize=yes\n"},
            {"first/10-data.conf": "Verity=data\nFormat=erofs\n"},
            {"first/20-hash.conf": "Verity=hash\n", "first/20-hash.conf.d/size.conf": "SizeMinBytes=64M\n"},
            {"first/20-hash.conf": "Verity=hash\nMinimize=guess\n", "second/20-hash.conf": "Verity=hash\n"},
        ):
            with self.subTest(definitions=definitions):
                self._validate(definitions)

    def test_unsized_verity_hash_partition_is_rejected(self) -> None:
        for definitions in (
            {"second/20-hash.conf": "Verity=hash\n"},
            {"first/20-hash.conf": "Verity=hash\nSizeMaxBytes=64M\n"},
            {"first/20-hash.conf": "Verity=hash\nMinimize=off\n"},
            {"first/20-hash.conf": "Verity=hash\nMinimize=best\n", "second/20-hash.conf.d/off.conf": "Minimize=no\n"},
        ):
            with self.subTest(definitions=definitions):
                _expect_exit(
                    lambda definitions=definitions: self._validate(definitions),
                    "20-hash.conf sets Verity=hash without SizeMinBytes= or Minimize=",
                )


class FinalizeConfigDirectoryTest(_WrapperTest):
    def setUp(self) -> None:
        super().setUp()
        self.validate = self.wrapper.release_validation.validate_finalize_config_directory

    def test_configuration_without_initrd_settings_is_accepted(self) -> None:
        finalize_config = self.root / "finalize-config"
        finalize_config.mkdir()
        (finalize_config / "mkosi.conf").write_text("[Content]\nBootable=yes\n")
        self.validate(finalize_config)

    def test_initrd_configuration_is_rejected(self) -> None:
        validate = self.validate
        finalize_config = self.root / "finalize-config"
        finalize_config.mkdir()
        (finalize_config / "mkosi.conf").write_text("[Content]\nBootable=yes\n")
        for name, is_directory in (("mkosi.initrd.conf", False), ("mkosi.initrd.conf", True), ("mkosi.initrd", True)):
            with self.subTest(name=name, is_directory=is_directory):
                path = finalize_config / name
                if is_directory:
                    path.mkdir()
                else:
                    path.write_text("[Content]\nPackages=cryptsetup\n")
                _expect_exit(
                    lambda: validate(finalize_config),
                    "cannot contain {}: the default initrd is built by mkosi_base".format(name),
                )
                if is_directory:
                    path.rmdir()
                else:
                    path.unlink()

    def test_nested_initrd_configuration_is_rejected(self) -> None:
        validate = self.validate
        nested = self.root / "nested-finalize-config"
        (nested / "mkosi").mkdir(parents=True)
        (nested / "mkosi/mkosi.conf").write_text("[Content]\nBootable=yes\n")
        (nested / "mkosi/mkosi.initrd.conf").write_text("[Content]\nPackages=cryptsetup\n")
        _expect_exit(lambda: validate(nested), "cannot contain mkosi.initrd.conf")


class StagedConfigurationTest(_WrapperTest):
    def setUp(self) -> None:
        super().setUp()
        self.preamble = self.wrapper.command_line.Preamble()

    def _stage(self) -> tuple[pathlib.Path, list[str], pathlib.Path]:
        """Stages a -C configuration with an initrd file; returns the staged directory and the rewritten arguments."""
        configuration = self.root / "staged-finalize"
        configuration.mkdir()
        (configuration / "mkosi.conf").write_text("[Content]\nBootable=yes\n")
        (configuration / "mkosi.initrd.conf").write_text("[Content]\nPackages=cryptsetup\n")
        workspace = self.root / "staged-finalize-workspace"
        arguments = ["-C", os.fspath(configuration), "-I", os.fspath(configuration / "mkosi.conf")]
        arguments += ["--workspace-directory", os.fspath(workspace)]
        return self.wrapper._stage_configuration(self.preamble, arguments), arguments, workspace

    def test_configuration_is_staged_into_the_workspace(self) -> None:
        staged, arguments, workspace = self._stage()
        assert staged == workspace / "staging-root"
        assert arguments == [
            "-C",
            os.fspath(staged),
            "-I",
            os.fspath(staged / "mkosi.conf"),
            "--workspace-directory",
            os.fspath(workspace),
        ]
        assert (staged / "mkosi.conf").read_text() == "[Content]\nBootable=yes\n"

    def test_finalization_rejects_the_staged_initrd_configuration(self) -> None:
        wrapper, preamble = self.wrapper, self.preamble
        staged, arguments, _ = self._stage()
        # The finalization rejects the staged copy before it patches mkosi.
        _expect_exit(
            lambda: wrapper._activate_release_mode(preamble, arguments, "finalize", None, staged),
            "cannot contain mkosi.initrd.conf",
        )

    def test_image_stage_requires_a_staged_configuration_directory(self) -> None:
        wrapper, preamble = self.wrapper, self.preamble
        _expect_exit(
            lambda: wrapper._activate_release_mode(preamble, [], "image", None, None),
            "requires a staged -C configuration directory",
        )

    def test_arguments_without_a_configuration_directory_are_not_staged(self) -> None:
        assert self.wrapper._stage_configuration(self.preamble, ["build"]) is None


class NetworkSandboxTest(_WrapperTest):
    def test_network_build_retries_apt_downloads(self) -> None:
        wrapper, root = self.wrapper, self.root
        workspace = root / "workspace"
        arguments = ["--workspace-directory", os.fspath(workspace)]
        assert wrapper._prepare_release_sandbox(wrapper.command_line.Preamble(), arguments, None) is None
        assert arguments[2:] == ["--sandbox-tree", os.fspath(workspace / "network-sandbox")]
        configuration = workspace / "network-sandbox/etc/apt/apt.conf.d/99rules-mkosi-retries"
        assert configuration.read_text() == 'Acquire::Retries "10";\n'


if __name__ == "__main__":
    _WRAPPER_PATH = sys.argv.pop(1)
    # run_mkosi.py reads mkosi's option table, so mkosi must be importable like in the image action.
    sys.path.insert(0, os.fspath(pathlib.Path(sys.argv.pop(1)).resolve().parents[1]))
    unittest.main()
