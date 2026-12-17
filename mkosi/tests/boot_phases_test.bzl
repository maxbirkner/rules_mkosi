"""Analysis tests of the multi-phase OVMF boot configuration with USB media and target disks."""

load("@bazel_skylib//lib:unittest.bzl", "analysistest", "asserts")
load("//mkosi/private:qemu_ovmf_boot_test.bzl", "qemu_ovmf_phases_config")
load(":analysis_test_helpers.bzl", "expected_failure_test")

_TARGET_DISKS = [
    {"name": "target", "pci_slot": 6, "size_mib": 1024},
    {"interface": "nvme", "name": "spare", "pci_slot": 30, "size_mib": 512},
]

def _written_config(env):
    """Returns the boot_test.py configuration that the target under test writes."""
    writes = [action for action in analysistest.target_actions(env) if action.mnemonic == "FileWrite"]
    asserts.equals(env, 1, len(writes))
    return json.decode(writes[0].content)

_EXPECTED_PHASES = [
    {
        "boot_image": True,
        "expect_blank": ["spare"],
        "expect_partition_labels": {"target": ["esp", "root-x86-64"]},
        "name": "install",
        "progress_markers": ["COPYING"],
        "readiness_marker": "INSTALLED",
        "serial_input": [["type yes", "yes\n"]],
        "target_disks": ["target", "spare"],
    },
    {
        "boot_image": False,
        "expect_blank": [],
        "expect_partition_labels": {},
        "name": "installed",
        "progress_markers": [],
        "readiness_marker": "DEFAULT READY",
        "serial_input": [],
        "target_disks": ["target"],
    },
]

def _phases_config_test_impl(ctx):
    env = analysistest.begin(ctx)
    config = _written_config(env)
    asserts.equals(env, "usb", config["disk_interface"])
    asserts.equals(
        env,
        [
            {"interface": "virtio", "name": "target", "pci_slot": 6, "size_bytes": 1024 * 1024 * 1024},
            {"interface": "nvme", "name": "spare", "pci_slot": 30, "size_bytes": 512 * 1024 * 1024},
        ],
        config["target_disks"],
    )
    asserts.equals(env, _EXPECTED_PHASES, config["phases"])
    asserts.true(env, "firmware_vars" in config, "phases keep the UEFI variables of the OVMF adapter")
    target = analysistest.target_under_test(env)
    runfiles = [file.basename for file in target[DefaultInfo].default_runfiles.files.to_list()]
    asserts.true(env, "kernel_preflight" in runfiles)
    return analysistest.end(env)

_phases_config_test = analysistest.make(_phases_config_test_impl)

_TWO_BOOTS = [{"name": "first"}, {"name": "second"}]

# (subject, attributes that replace the valid ones, expected error)
_FAILURE_CASES = [
    ("duplicate_disk", {"target_disks": [_TARGET_DISKS[0], _TARGET_DISKS[0]]}, 'target disk name "target" is used more than once'),
    (
        "same_slot",
        {"target_disks": [_TARGET_DISKS[0], {"name": "other", "pci_slot": 6, "size_mib": 1}]},
        'target disks "target" and "other" have the same pci_slot 6',
    ),
    ("slot_zero", {"target_disks": [{"name": "target", "pci_slot": 0, "size_mib": 1}]}, "needs a pci_slot from 1 to 30, got 0"),
    ("slot_31", {"target_disks": [{"name": "target", "pci_slot": 31, "size_mib": 1}]}, "needs a pci_slot from 1 to 30, got 31"),
    ("empty_disk", {"target_disks": [{"name": "target", "pci_slot": 6, "size_mib": 0}]}, "needs a positive size_mib, got 0"),
    (
        "long_disk_name",
        {"target_disks": [{"name": "a" * 21, "pci_slot": 6, "size_mib": 1}]},
        "must be 1 to 20 lowercase letters, digits or '-', starting with a letter",
    ),
    ("disk_key", {"target_disks": [{"name": "target", "pci_slot": 6}]}, "must have the keys name, pci_slot and size_mib"),
    (
        "disk_interface",
        {"target_disks": [{"interface": "sata", "name": "target", "pci_slot": 6, "size_mib": 1}]},
        'target disk "target" needs an interface of ["nvme", "virtio"], got "sata"',
    ),
    ("no_phases", {"phases": []}, "phases must be a nonempty list of dicts"),
    ("duplicate_phase", {"phases": [{"name": "first"}, {"name": "first"}]}, 'phase name "first" is used more than once'),
    ("phase_key", {"phases": [{"image": True, "name": "first"}]}, "each phases entry must be a dict with a name and only the keys"),
    (
        "unknown_disk",
        {"phases": [{"name": "first", "target_disks": ["other"]}]},
        'phase "first": target_disks names "other", which is not one of the target_disks',
    ),
    ("unknown_blank_disk", {"phases": [{"expect_blank": ["other"], "name": "first"}]}, 'phase "first": expect_blank names "other"'),
    (
        "no_disk",
        {"phases": [{"boot_image": False, "name": "first", "target_disks": []}]},
        'phase "first" attaches neither the image nor a target disk',
    ),
    ("empty_marker", {"phases": [{"name": "first", "readiness_marker": ""}]}, 'phase "first": readiness_marker must not be empty'),
    (
        "serial_input",
        {"phases": [{"name": "first", "serial_input": [["prompt"]]}]},
        "serial_input must be a list of [marker, text] pairs of nonempty strings",
    ),
    (
        "deadlines",
        {"phases": _TWO_BOOTS + [{"name": "third"}], "test_timeout": "moderate"},
        "boot lifecycle deadlines (705 seconds including cleanup margin) exceed the moderate test timeout category",
    ),
]

def _declare_failure_tests():
    """Declares configurations that analysis must reject and returns the labels of their tests."""
    tests = []
    for subject, attrs, error in _FAILURE_CASES:
        qemu_ovmf_phases_config(
            name = "phases_%s_subject" % subject,
            image = ":target_disk_subject",
            phases = json.encode(attrs.get("phases", _TWO_BOOTS)),
            target_disks = json.encode(attrs.get("target_disks", _TARGET_DISKS)),
            test_timeout = attrs.get("test_timeout", "long"),
            tags = ["manual"],
            testonly = True,
        )
        expected_failure_test(
            name = "phases_%s_test" % subject,
            expected_error = error,
            target_under_test = ":phases_%s_subject" % subject,
        )
        tests.append(":phases_%s_test" % subject)
    return tests

def boot_phases_test_suite(name):
    """Declares analysis tests of qemu_ovmf_phases_config.

    Args:
      name: Name of the test suite.
    """
    qemu_ovmf_phases_config(
        name = "phases_subject",
        image = ":target_disk_subject",
        image_interface = "usb",
        phases = json.encode([
            {
                "expect_blank": ["spare"],
                "expect_partition_labels": {"target": ["esp", "root-x86-64"]},
                "name": "install",
                "progress_markers": ["COPYING"],
                "readiness_marker": "INSTALLED",
                "serial_input": [["type yes", "yes\n"]],
            },
            {"boot_image": False, "name": "installed", "target_disks": ["target"]},
        ]),
        readiness_marker = "DEFAULT READY",
        target_disks = json.encode(_TARGET_DISKS),
        test_timeout = "long",
        tags = ["manual"],
        testonly = True,
    )
    _phases_config_test(
        name = "phases_config_test",
        target_under_test = ":phases_subject",
    )
    native.test_suite(
        name = name,
        tests = [":phases_config_test"] + _declare_failure_tests(),
    )
