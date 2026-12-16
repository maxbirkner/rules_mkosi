"""The mkosi internals that release mode patches match the contract of the pinned mkosi toolchain."""

import ast
import dataclasses
import importlib.util
import os
import pathlib
import re
import sys
import tempfile
import types
import unittest
from collections.abc import Collection, Iterator
from typing import Any

RUN_MKOSI = pathlib.Path(sys.argv[1]).resolve()
MKOSI_ROOT = pathlib.Path(sys.argv[2]).resolve().parents[1]
VERSIONS_BZL = pathlib.Path(sys.argv[3]).resolve()

# Strings in release_validation.py that are not mkosi Config field names.
_VALIDATION_WORDS = frozenset(
    (
        "always",
        "amd64",
        "arm64",
        "auto",
        "base",
        "bios",
        "enabled",
        "finalize",
        "host",
        "main",
        "mkosi",
        "name",
        "no",
        "none",
        "source",
        "uefi",
        "value",
        "yes",
    )
)


_CALLERS = """
import mkosi
from mkosi import archive

make_tar = mkosi.make_tar


def global_caller(src, dst):
    make_tar(src, dst)


def nested_global_caller(src, dst):
    def archive_root():
        make_tar(src, dst)

    archive_root()


def attribute_caller(src, dst):
    archive.make_tar(src, dst)


def local_import_caller(src, dst):
    from mkosi.archive import make_tar

    make_tar(src, dst)
"""


@dataclasses.dataclass(frozen=True)
class _Image:
    image: str
    sign_expected_pcr: object


def _load_runner() -> types.ModuleType:
    sys.path.insert(0, os.fspath(MKOSI_ROOT))
    spec = importlib.util.spec_from_file_location("run_mkosi", RUN_MKOSI)
    if spec is None or spec.loader is None:
        raise RuntimeError("run_mkosi.py cannot be loaded: %s" % RUN_MKOSI)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._package


class MkosiContractTest(unittest.TestCase):
    # Show every changed internal, which is the starting point of an mkosi upgrade.
    maxDiff = None
    contract: types.ModuleType
    release_patches: types.ModuleType
    release_validation: types.ModuleType
    mkosi_config: types.ModuleType

    @classmethod
    def setUpClass(cls) -> None:
        package = _load_runner()
        cls.contract = package.mkosi_contract
        cls.release_patches = package.release_patches
        cls.release_validation = package.release_validation
        import mkosi.config

        cls.mkosi_config = mkosi.config

    def _replace(self, owner: object, name: str, value: object) -> None:
        namespace = vars(owner)
        if name in namespace:
            self.addCleanup(setattr, owner, name, namespace[name])
        else:
            self.addCleanup(delattr, owner, name)
        setattr(owner, name, value)

    # The contract dataclass is defined by mkosi_contract.py, which the test loads at run time.
    def _pinned(self) -> Any:  # noqa: ANN401
        return self.contract.CONTRACTS[self.contract.mkosi_version()]

    def test_pinned_mkosi_matches_its_contract(self) -> None:
        self.assertEqual([], self.contract.violations())
        self.contract.verify()

    def test_every_supported_mkosi_version_has_a_contract(self) -> None:
        versions = set(re.findall(r'^\s*"([^"]+)": struct\(', VERSIONS_BZL.read_text(), re.MULTILINE))
        self.assertTrue(versions)
        self.assertEqual(versions, set(self.contract.CONTRACTS), "add a release mode contract for each mkosi version")
        self.assertIn(self.contract.mkosi_version(), versions)

    def test_unsupported_mkosi_version_is_rejected(self) -> None:
        self.assertEqual(
            [
                "mkosi 0 is not supported by release mode; supported mkosi versions: 27.1",
                "compared with the mkosi 27.1 contract:",
            ],
            self.contract.violations(version="0"),
        )

    def test_unsupported_mkosi_version_lists_what_changed_since_the_newest_contract(self) -> None:
        def parse_ini(path: pathlib.Path, only_sections: Collection[str] = ()) -> Iterator[tuple[str, str, str]]:
            yield from ()

        older = dataclasses.replace(self._pinned(), patched=())
        self._replace(self.contract, "CONTRACTS", {"9.1": older, **self.contract.CONTRACTS, "10": older})
        self._replace(self.mkosi_config, "parse_ini", parse_ini)
        self.assertEqual(
            [
                "mkosi 28 is not supported by release mode; supported mkosi versions: 9.1, 10, 27.1",
                "compared with the mkosi 27.1 contract:",
                "mkosi.config:parse_ini changed (source sha256 {}); _ConfigurationValidator.parse_ini replaces or "
                "wraps it. Re-verify that {}".format(
                    self.contract.source_sha256(parse_ini),
                    next(p.recheck for p in self._pinned().patched if p.name == "mkosi.config:parse_ini"),
                ),
            ],
            self.contract.violations(version="28"),
        )

    def test_changed_internal_fails_loudly_with_the_patch_to_review(self) -> None:
        def parse_ini(path: pathlib.Path, only_sections: Collection[str] = ()) -> Iterator[tuple[str, str, str]]:
            yield from ()

        self._replace(self.mkosi_config, "parse_ini", parse_ini)
        with self.assertRaises(SystemExit) as raised:
            self.contract.verify()
        message = str(raised.exception)
        self.assertIn("internals that rules_mkosi release mode patches differ", message)
        self.assertIn(
            "mkosi.config:parse_ini changed (source sha256 {}); _ConfigurationValidator.parse_ini replaces or wraps "
            "it. Re-verify that it still yields (section, setting, value) for every setting".format(
                self.contract.source_sha256(parse_ini)
            ),
            message,
        )
        self.assertIn("docs/mkosi-internals.md#upgrading-mkosi", message)
        self.assertIn("release_patches.py", message)
        self.assertIn("mkosi_contract.py", message)

    def test_every_patch_names_its_replacement_and_what_to_reverify(self) -> None:
        for patched in self._pinned().patched:
            with self.subTest(name=patched.name):
                replacement = self.release_patches
                for part in patched.patch.split("."):
                    replacement = getattr(replacement, part)
                self.assertTrue(callable(replacement))
                self.assertRegex(patched.recheck, r"^\S.*[^.]$")

    def test_removed_internal_is_reported(self) -> None:
        contract = dataclasses.replace(
            self._pinned(),
            patched=(self.contract.Patched("mkosi.config:no_such_function", "_patch", "0", "it still exists"),),
        )
        self.assertEqual(
            ["mkosi.config:no_such_function no longer exists; _patch cannot patch it. Re-verify that it still exists"],
            self.contract.violations(contract=contract),
        )

    def test_caller_that_no_longer_reads_the_patched_name_is_reported(self) -> None:
        parse_ini = next(patched for patched in self._pinned().patched if patched.name == "mkosi.config:parse_ini")
        moved = dataclasses.replace(parse_ini, callers=("mkosi.config:parse_boolean",))
        contract = dataclasses.replace(self._pinned(), patched=(moved,))
        self.assertEqual(
            [
                "mkosi.config:parse_boolean no longer reads parse_ini from its module; "
                "_ConfigurationValidator.parse_ini would not take effect"
            ],
            self.contract.violations(contract=contract),
        )

    def test_callers_that_bypass_the_patched_module_global_are_reported(self) -> None:
        # Only a module-global read sees the patched mkosi.make_tar; an attribute read or a function-local import
        # binds the original function and silently bypasses the patch.
        module = types.ModuleType("rules_mkosi_contract_callers")
        exec(_CALLERS, module.__dict__)
        sys.modules[module.__name__] = module
        self.addCleanup(sys.modules.pop, module.__name__)
        make_tar = next(patched for patched in self._pinned().patched if patched.name == "mkosi:make_tar")

        def caller_violations(caller: str) -> list[str]:
            patched = dataclasses.replace(make_tar, callers=("rules_mkosi_contract_callers:" + caller,))
            return self.contract.violations(contract=dataclasses.replace(self._pinned(), patched=(patched,)))

        for caller in ("global_caller", "nested_global_caller"):
            with self.subTest(caller=caller):
                self.assertEqual([], caller_violations(caller))
        for caller in ("attribute_caller", "local_import_caller"):
            with self.subTest(caller=caller):
                self.assertEqual(
                    [
                        "rules_mkosi_contract_callers:{} no longer reads make_tar from its module; "
                        "deterministic_make_tar would not take effect".format(caller)
                    ],
                    caller_violations(caller),
                )

    def test_subclass_override_of_a_patched_method_is_reported(self) -> None:
        import mkosi.installer.apt

        self._replace(mkosi.installer.apt.Apt, "mounts", classmethod(lambda cls, context: []))
        self.assertIn(
            "mkosi.installer.apt:Apt now overrides mounts, which release mode patches in its base class",
            self.contract.violations(),
        )

    def test_changed_helper_parameters_and_missing_fields_are_reported(self) -> None:
        contract = dataclasses.replace(
            self._pinned(),
            patched=(),
            signatures={"mkosi.run:workdir": "path"},
            fields={"mkosi.config:Config": ("image", "no_such_field")},
        )
        self.assertEqual(
            [
                "mkosi.run:workdir parameters changed from (path) to (path, sandbox=); release mode calls it",
                "mkosi.config:Config has no field no_such_field; release mode reads it",
            ],
            self.contract.violations(contract=contract),
        )

    def test_release_mode_verifies_mkosi_before_patching(self) -> None:
        self._replace(self.contract, "CONTRACTS", {})
        original = self.mkosi_config.parse_config
        settings = self.release_validation.ReleaseSettings(
            seed="00000000-0000-4000-8000-000000000015",
            source_date_epoch=0,
            distribution="debian",
            codename="trixie",
            snapshot="20260912T080811Z",
            stage="finalize",
        )
        with self.assertRaisesRegex(SystemExit, "mkosi 27\\.1 is not supported by release mode"):
            self.release_patches.activate_release_mode(None, settings, [], None)
        self.assertIs(original, self.mkosi_config.parse_config)

    def test_apt_keeps_the_mirror_sources_of_the_sandbox_tree(self) -> None:
        from mkosi.installer.apt import Apt, AptRepository

        with tempfile.TemporaryDirectory() as directory:
            sandbox_tree = pathlib.Path(directory)
            sources = sandbox_tree / "etc/apt/sources.list.d/mkosi.sources"
            sources.parent.mkdir(parents=True)
            sources.write_text("URIs: file:///repository\n")
            network = AptRepository(("deb",), "http://deb.debian.org/debian", "trixie", ("main",), None)
            Apt.setup(types.SimpleNamespace(sandbox_tree=sandbox_tree), [network])
            # mkosi documents that it writes mkosi.sources only if the sandbox tree does not provide it.
            self.assertEqual("URIs: file:///repository\n", sources.read_text())

    def test_first_parsed_configuration_selects_the_mirror_components(self) -> None:
        written = []
        mirror = types.SimpleNamespace(write_sources=lambda *arguments: written.append(arguments))
        configuration = self.release_patches._MirrorConfiguration(
            mirror, ("main", "contrib", "non-free-firmware"), "arm64"
        )
        image = types.SimpleNamespace(release="trixie", repositories=["contrib"], architecture="arm64")
        configuration._original_parse_config = lambda *args, **kwargs: (None, None, [image])
        configuration.parse_config([])
        configuration.parse_config([])
        self.assertEqual([("trixie", ("main", "contrib"))], written)
        configuration = self.release_patches._MirrorConfiguration(mirror, ("main",), "arm64")
        configuration._original_parse_config = lambda *args, **kwargs: (None, None, [image])
        with self.assertRaisesRegex(SystemExit, "absent from the Debian snapshot: contrib"):
            configuration.parse_config([])
        configuration = self.release_patches._MirrorConfiguration(mirror, ("main", "contrib"), "amd64")
        configuration._original_parse_config = lambda *args, **kwargs: (None, None, [image])
        with self.assertRaisesRegex(SystemExit, "must resolve Architecture= to x86-64"):
            configuration.parse_config([])

    def test_context_creates_the_repository_directory_that_release_mode_replaces(self) -> None:
        from mkosi.context import Context

        with tempfile.TemporaryDirectory() as directory:
            workspace = pathlib.Path(directory)
            context = Context(
                None, None, workspace=workspace, resources=workspace, keyring_dir=workspace, metadata_dir=workspace
            )
            self.assertEqual(workspace / "repository", context.repository)
            self.assertTrue((workspace / "repository").is_dir())

    def test_finalized_manifest_lists_the_packages_of_the_base_tree(self) -> None:
        import mkosi.manifest

        dpkg = types.SimpleNamespace(stdout="bash\tbash\t5.2.37-2\tamd64\t7000\t0\n")
        self._replace(mkosi.manifest, "run", lambda *args, **kwargs: dpkg)
        self._replace(
            mkosi.manifest.Manifest, "record_deb_packages", vars(mkosi.manifest.Manifest)["record_deb_packages"]
        )
        config = types.SimpleNamespace(base_trees=[pathlib.Path("/base")], manifest_format=[])
        context = types.SimpleNamespace(config=config, root=pathlib.Path("/root"), sandbox=lambda **kwargs: None)

        def recorded_packages() -> list[str]:
            manifest = mkosi.manifest.Manifest(context)
            manifest.record_deb_packages()
            return [package.name for package in manifest.packages]

        # mkosi omits packages installed before the build of an image with BaseTrees=.
        self.assertEqual([], recorded_packages())
        self.release_patches.include_base_packages_in_manifest()
        self.assertEqual(["bash"], recorded_packages())

    def test_release_mode_rejects_devicetrees_patterns_that_select_no_device_tree(self) -> None:
        mkosi = self.contract.upstream_mkosi()
        self._replace(mkosi, "filter_devicetrees", mkosi.filter_devicetrees)
        self.release_patches.require_selected_devicetrees()
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            vendor = pathlib.Path("usr/lib/linux-image-6.12.0-arm64/vendor")
            (root / vendor).mkdir(parents=True)
            for name in ("board-a.dtb", "board-b.dtb"):
                (root / vendor / name).write_bytes(b"")

            def select(*patterns: str) -> list[pathlib.Path]:
                selected: list[pathlib.Path] = mkosi.filter_devicetrees(root, "6.12.0-arm64", include=patterns)
                return selected

            self.assertEqual([vendor / "board-a.dtb", vendor / "board-b.dtb"], select("vendor/board-*.dtb"))
            self.assertEqual([vendor / "board-a.dtb"], select("vendor/*", "-board-b.dtb"))
            with self.assertRaisesRegex(SystemExit, r"Devicetrees= pattern board-c\.dtb selects no device tree"):
                select("board-a.dtb", "board-c.dtb")
            with self.assertRaisesRegex(SystemExit, r"Devicetrees= pattern board-b\.dtb selects no device tree"):
                select("board-*.dtb", "board-b.dtb", "-board-b.dtb")
            with self.assertRaisesRegex(
                SystemExit,
                r"Devicetrees= selects no device tree of kernel 6\.12\.0-arm64; .*linux-image-6\.12\.0-arm64/",
            ):
                select("-board-a.dtb")

    @staticmethod
    def _vendor_devicetrees(root: pathlib.Path, *names: str) -> pathlib.Path:
        """Creates empty device trees of a vendor in the kernel package directory of root and returns that directory."""
        vendor = pathlib.Path("usr/lib/linux-image-6.12.0-arm64/vendor")
        (root / vendor).mkdir(parents=True)
        for name in names:
            (root / vendor / name).write_bytes(b"")
        return vendor

    def test_release_mode_selects_label_devicetrees_outside_the_image_tree(self) -> None:
        mkosi = self.contract.upstream_mkosi()

        @dataclasses.dataclass(frozen=True)
        class Image:
            devicetrees: list[str]
            image: str = "main"

        self._replace(mkosi, "filter_devicetrees", mkosi.filter_devicetrees)
        with tempfile.TemporaryDirectory() as directory:
            labels = pathlib.Path(directory) / "labels"
            labels.mkdir()
            (labels / "board.dtb").write_bytes(b"board")
            root = pathlib.Path(directory) / "root"
            vendor = self._vendor_devicetrees(root, "evb-a.dtb", "evb-b.dtb")
            images = (Image(["vendor/*", "-evb-b.dtb"]), Image([], "sysext"), Image([]))
            configured, sysext, unconfigured = self.release_patches.with_label_devicetrees(images, labels)
            self.assertEqual(["vendor/*", "-evb-b.dtb", "rules-mkosi-label:board.dtb"], configured.devicetrees)
            self.assertEqual([], sysext.devicetrees)
            self.release_patches.require_selected_devicetrees(labels)

            def select(image: Image) -> list[pathlib.Path]:
                selected: list[pathlib.Path] = mkosi.filter_devicetrees(root, "6.12.0-arm64", include=image.devicetrees)
                return selected

            # The label comes first, as an absolute path that build_uki reads as it is.
            label = (labels / "board.dtb").resolve()
            self.assertEqual([label, vendor / "evb-a.dtb"], select(configured))
            self.assertEqual(label, root / select(configured)[0])
            self.assertEqual([label], select(unconfigured))
            # Nothing was copied into the image tree, which mkosi turns into the partitions.
            self.assertEqual(
                [vendor, vendor / "evb-a.dtb", vendor / "evb-b.dtb"],
                sorted(path.relative_to(root) for path in root.rglob("*") if path.relative_to(root) > vendor.parent),
            )

    def test_parse_ini_reports_the_sections_that_release_mode_validates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "mkosi.conf"
            path.write_text("[Match]\nDistribution=debian\n[Content]\nBootable=yes\n")
            entries = list(self.mkosi_config.parse_ini(path))
            self.assertEqual(["Match", "Content"], list(dict.fromkeys(section for section, _, _ in entries)))
            self.assertIn(("Match", "Distribution", "debian"), entries)

    def test_release_mode_reads_only_declared_uki_profiles_without_sign_expected_pcr(self) -> None:
        settings = self.release_validation.ReleaseSettings(
            seed="00000000-0000-4000-8000-000000000015",
            source_date_epoch=0,
            distribution="debian",
            codename="trixie",
            snapshot="20260912T080811Z",
        )
        parse_profile = self.mkosi_config.make_simple_config_parser(
            self.mkosi_config.UKI_PROFILE_SETTINGS, self.mkosi_config.UKIProfile
        )
        with tempfile.TemporaryDirectory() as declared, tempfile.TemporaryDirectory() as undeclared:
            validator = self.release_patches._ConfigurationValidator(settings, [declared], None)
            # As while mkosi parses the configuration of the requested image.
            validator._depth = 1
            self._replace(self.mkosi_config, "parse_ini", validator.parse_ini)
            profile = pathlib.Path(declared) / "consumer.conf"
            profile.write_text("[UKIProfile]\nProfile=ID=consumer\nCmdline=quiet\n")
            parsed = parse_profile(os.fspath(profile))
            self.assertEqual(
                ({"ID": "consumer"}, ["quiet"], True), (parsed.profile, parsed.cmdline, parsed.sign_expected_pcr)
            )
            for value in ("no", "yes"):
                with self.subTest(value=value):
                    profile.write_text("[UKIProfile]\nProfile=ID=consumer\nSignExpectedPcr={}\n".format(value))
                    with self.assertRaisesRegex(SystemExit, "\\[UKIProfile\\] SignExpectedPcr= is not supported"):
                        parse_profile(os.fspath(profile))
            host = pathlib.Path(undeclared) / "host.conf"
            host.write_text("[UKIProfile]\nProfile=ID=host\n")
            with self.assertRaisesRegex(SystemExit, "UnifiedKernelImageProfiles= resolves undeclared path"):
                parse_profile(os.fspath(host))

    def test_release_mode_disables_pcr_signing_of_the_main_image(self) -> None:
        auto = self.mkosi_config.ConfigFeature.auto
        resolved = self.release_patches.with_pcr_signing_disabled((_Image("initrd", auto), _Image("main", auto)))
        self.assertEqual(
            [self.mkosi_config.ConfigFeature.auto, self.mkosi_config.ConfigFeature.disabled],
            [config.sign_expected_pcr for config in resolved],
        )

    def test_release_validation_reads_only_existing_config_fields(self) -> None:
        fields = {field.name for field in dataclasses.fields(self.mkosi_config.Config)}
        if self.release_validation.__file__ is None:
            self.fail("release_validation.py has no source file")
        source = pathlib.Path(self.release_validation.__file__).read_text()
        names = {
            node.value
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and re.fullmatch(r"[a-z][a-z0-9_]*", node.value)
        }
        # A renamed mkosi field would otherwise make a getattr() default silently skip its check.
        self.assertEqual(set(), names - fields - _VALIDATION_WORDS, "release_validation.py reads unknown Config fields")
        self.assertIn("microcode_host", names & fields)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
