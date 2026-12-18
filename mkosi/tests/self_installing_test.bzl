"""Fixtures and analysis tests of self-installing release images and of the media that install them."""

load("@bazel_skylib//lib:unittest.bzl", "analysistest", "asserts")
load(
    "//mkosi:defs.bzl",
    "InstallerMediumInfo",
    "MkosiImageInfo",
    "installer_addon",
    "installer_medium",
    "mkosi_config_tree",
    "mkosi_image",
    "qemu_ovmf_install_config",
)
load(":analysis_test_helpers.bzl", "expected_failure_test", "single_action")

# The installer's files in the image root, and whether each is executable.
_INSTALLER_FILES = {
    "/usr/lib/systemd/system/rules-mkosi-install.service": False,
    "/usr/lib/systemd/system/rules-mkosi-install.target": False,
    "/usr/lib/systemd/system/systemd-firstboot.service.d/rules-mkosi-install.conf": False,
    "/usr/libexec/rules-mkosi-install": True,
}

def _declare_release():
    """Declares the self-installing release and media of both install modes with a matching, unmatched or no selector."""
    mkosi_config_tree(
        name = "self_installing_config_tree",
        srcs = native.glob(["testdata/self-installing-config/**"]),
        strip_prefix = "testdata/self-installing-config",
    )
    mkosi_image(
        name = "self_installing_release",
        config_tree = ":self_installing_config_tree",
        debian_snapshot = "@mkosi_debian_snapshot//:repository",
        image_id = "rules-mkosi-install",
        image_version = "1",
        mode = "release",
        release_seed = "00000000-0000-4000-8000-000000000007",
        release_source_date_epoch = 0,
        self_installing = True,
        tags = ["manual"],
        unified_kernel_image = "unsigned",
        verity = "hash",
    )
    installer_addon(name = "self_installing_addon", tags = ["manual"])
    installer_addon(name = "self_installing_erase_addon", erase_target = True, tags = ["manual"])
    for name, addon, target_devpaths in (
        # The disk behind the root port in slot 6, as a device with two identical NVMe disks selects one of them.
        ("self_installing_medium", ":self_installing_addon", ["/devices/pci0000:00/0000:00:06.0/*"]),
        ("self_installing_erase_medium", ":self_installing_erase_addon", ["/devices/pci0000:00/0000:00:06.0/*"]),
        # No target disk sits behind the root port in slot 0x1d.
        ("self_installing_unmatched_medium", ":self_installing_addon", ["/devices/pci0000:00/0000:00:1d.0/*"]),
        ("self_installing_erase_unmatched_medium", ":self_installing_erase_addon", ["/devices/pci0000:00/0000:00:1d.0/*"]),
        # Without a selector, the installer installs onto the only empty disk, or asks for the target.
        ("self_installing_unselected_medium", ":self_installing_addon", []),
    ):
        installer_medium(
            name = name,
            addon = addon,
            image = ":self_installing_release",
            tags = ["manual"],
            target_devpaths = target_devpaths,
        )

def _staged_test_impl(ctx):
    env = analysistest.begin(ctx)
    target = analysistest.target_under_test(env)
    asserts.true(env, target[MkosiImageInfo].self_installing, "MkosiImageInfo.self_installing")
    argv = single_action(env, "MkosiStageInputs").argv
    staged = {argv[index + 2]: argv[index + 1] for index, argument in enumerate(argv) if argument == "--mapping"}
    executables = [argv[index + 1] for index, argument in enumerate(argv) if argument == "--executable"]
    for path, executable in _INSTALLER_FILES.items():
        destination = "mkosi.extra" + path
        asserts.true(env, destination in staged, "the installer stages " + destination)
        asserts.equals(env, executable, destination in executables, destination + " is executable")
    image = single_action(env, "MkosiImage")
    asserts.true(env, target.label.name + ".mkosi" in [file.basename for file in image.inputs.to_list()])
    return analysistest.end(env)

# A self-installing image stages the installer, its service and its target into the image root.
_staged_test = analysistest.make(_staged_test_impl)

def _not_self_installing_test_impl(ctx):
    env = analysistest.begin(ctx)
    asserts.false(env, analysistest.target_under_test(env)[MkosiImageInfo].self_installing)
    argv = single_action(env, "MkosiStageInputs").argv
    asserts.false(env, "mkosi.extra/usr/libexec/rules-mkosi-install" in argv)
    return analysistest.end(env)

# A release without self_installing ships no installer.
_not_self_installing_test = analysistest.make(_not_self_installing_test_impl)

def _written_config(env):
    """Returns the boot_test.py configuration that the target under test writes."""
    writes = [action for action in analysistest.target_actions(env) if action.mnemonic == "FileWrite"]
    asserts.equals(env, 1, len(writes))
    return json.decode(writes[0].content)

def _install_config_test_impl(ctx):
    env = analysistest.begin(ctx)
    config = _written_config(env)
    medium = ctx.attr.medium[InstallerMediumInfo]
    asserts.equals(env, ("usb", True), (config["disk_interface"], config["image_writable"]))
    asserts.equals(env, (medium.raw_image.short_path, medium.image.raw_image.short_path), (config["image"], config["release_image"]))
    runfiles = analysistest.target_under_test(env)[DefaultInfo].default_runfiles.files.to_list()
    asserts.true(env, medium.image.raw_image in runfiles, "the release image is a runfile")
    install, installed = config["phases"]
    asserts.equals(env, ("install", True, 480), (install["name"], install["boot_image"], install["boot_timeout_seconds"]))
    asserts.equals(env, ["rules_mkosi: installed "], install["progress_markers"])
    asserts.equals(env, ([], {}), (install["serial_input"], install["serial_input_devpaths"]))
    asserts.equals(env, " on /devices/pci0000:00/0000:00:06.0/", install["readiness_marker"])
    asserts.equals(env, (["target"], ["spare"], [], True), (
        install["expect_installed"],
        install["expect_blank"],
        install["expect_unchanged"],
        install["expect_image_unchanged"],
    ))
    asserts.equals(env, ("installed", False, ["target"]), (installed["name"], installed["boot_image"], installed["target_disks"]))
    asserts.equals(env, {"target": "virtio"}, installed["disk_interfaces"])
    asserts.equals(env, "systemd[1]: initrd-switch-root.service: Deactivated successfully.", installed["readiness_marker"])
    return analysistest.end(env)

# An install test boots the medium from a writable USB drive, checks what it wrote, and boots the target through virtio.
_install_config_test = analysistest.make(
    _install_config_test_impl,
    attrs = {"medium": attr.label(mandatory = True, providers = [InstallerMediumInfo])},
)

def _failure_config_test_impl(ctx):
    env = analysistest.begin(ctx)
    [install] = _written_config(env)["phases"]
    asserts.equals(env, "rules_mkosi: install failed: INSTALLER_TARGET_NOT_EMPTY: ", install["readiness_marker"])
    asserts.equals(env, ([], ["spare"], ["target"], True), (
        install["expect_installed"],
        install["expect_blank"],
        install["expect_unchanged"],
        install["expect_image_unchanged"],
    ))
    return analysistest.end(env)

# An install test that expects a failure boots only the medium, which must leave every disk as it was.
_failure_config_test = analysistest.make(_failure_config_test_impl)

def _prompt_config_test_impl(ctx):
    env = analysistest.begin(ctx)
    install, _ = _written_config(env)["phases"]
    asserts.equals(env, [["rules_mkosi: type ", "{target}\n"], ["rules_mkosi: type ", "erase {target}\n"]], install["serial_input"])
    asserts.equals(
        env,
        {"spare": "/devices/pci0000:00/0000:00:07.0/", "target": "/devices/pci0000:00/0000:00:06.0/"},
        install["serial_input_devpaths"],
    )
    asserts.equals(env, ["rules_mkosi: type ", "rules_mkosi: type ", "rules_mkosi: installed "], install["progress_markers"])
    return analysistest.end(env)

# An install test with expect_prompt types each answer after one more prompt and maps each disk to its root port.
_prompt_config_test = analysistest.make(_prompt_config_test_impl)

_DISKS = [{"name": "target", "pci_slot": 6, "size_mib": 1536}]

# (subject, attributes, expected error) of install test configurations that analysis must reject.
_CONFIG_FAILURES = [
    ("install_config_both", {"expected_failure": "INSTALLER_TARGET_AMBIGUOUS", "expected_target": "target"}, "set exactly one of expected_target and expected_failure"),
    ("install_config_neither", {}, "set exactly one of expected_target and expected_failure"),
    ("install_config_unknown_target", {"expected_target": "other"}, 'expected_target "other" is not one of the target_disks ["target"]'),
    ("install_config_code", {"expected_failure": "target not empty"}, "must be an installer error code such as INSTALLER_TARGET_NOT_EMPTY"),
    ("install_config_prompt_disk", {"expect_prompt": ["{other}"], "expected_target": "target"}, 'expect_prompt answer "{other}": each {...} must name one of the target_disks ["target"]'),
    ("install_config_prompt_line", {"expect_prompt": ["abort\n"], "expected_failure": "INSTALLER_ABORTED"}, 'expect_prompt answer "abort\\n" must be a single line'),
    (
        "install_config_deadlines",
        {"expected_target": "target", "install_timeout_seconds": 900},
        "boot lifecycle deadlines (1200 seconds including cleanup margin) exceed the long test timeout category",
    ),
]

def _config_failure_tests():
    """Declares install test configurations that analysis must reject and returns their tests."""
    tests = []
    for name, attrs, expected_error in _CONFIG_FAILURES:
        qemu_ovmf_install_config(
            name = name + "_subject",
            image = ":self_installing_medium",
            target_disks = json.encode(_DISKS),
            test_timeout = "long",
            tags = ["manual"],
            testonly = True,
            **attrs
        )
        expected_failure_test(
            name = name + "_test",
            expected_error = expected_error,
            target_under_test = ":" + name + "_subject",
        )
        tests.append(":" + name + "_test")
    return tests

def _failure_tests():
    """Declares images and media that analysis must reject and returns their tests."""
    mkosi_image(
        name = "self_installing_without_verity_subject",
        config_tree = ":self_installing_config_tree",
        debian_snapshot = "@mkosi_debian_snapshot//:repository",
        mode = "release",
        release_seed = "00000000-0000-4000-8000-000000000007",
        release_source_date_epoch = 0,
        self_installing = True,
        tags = ["manual"],
        unified_kernel_image = "unsigned",
    )
    installer_medium(
        name = "self_installing_missing_medium",
        addon = ":self_installing_addon",
        image = ":immutable_release_subject",
        tags = ["manual"],
    )
    tests = []
    for name, expected_error in (
        ("self_installing_without_verity", "self_installing requires verity = \"hash\""),
        ("self_installing_missing_medium", "image must be built with self_installing = True"),
    ):
        expected_failure_test(
            name = name + "_test",
            expected_error = expected_error,
            target_under_test = ":" + name + ("" if name.endswith("_medium") else "_subject"),
        )
        tests.append(":" + name + "_test")
    return tests

def self_installing_test_suite(name):
    """Declares the self-installing release, media of it, and their analysis tests.

    The failure cases reuse immutable_release_subject, which mkosi_image_test_suite declares in the same package, and
    the configuration tests the configurations of the install tests in the package's BUILD file.

    Args:
      name: Name of the test suite.
    """
    _declare_release()
    _staged_test(name = "self_installing_staged_test", target_under_test = ":self_installing_release")
    _not_self_installing_test(
        name = "self_installing_absent_test",
        target_under_test = ":immutable_release_subject",
    )
    _install_config_test(
        name = "self_installing_install_config_test",
        medium = ":self_installing_medium",
        target_under_test = ":self_installing_install_test_config",
    )
    _failure_config_test(
        name = "self_installing_failure_config_test",
        target_under_test = ":self_installing_not_empty_test_config",
    )
    _prompt_config_test(
        name = "self_installing_prompt_config_test",
        target_under_test = ":self_installing_prompt_erase_test_config",
    )
    native.test_suite(
        name = name,
        tests = [
            ":self_installing_absent_test",
            ":self_installing_failure_config_test",
            ":self_installing_install_config_test",
            ":self_installing_prompt_config_test",
            ":self_installing_staged_test",
        ] + _failure_tests() + _config_failure_tests(),
    )
