"""Fixtures and analysis tests of installation media derived from release images."""

load("@bazel_skylib//lib:unittest.bzl", "analysistest", "asserts")
load(
    "//mkosi:defs.bzl",
    "InstallerMediumInfo",
    "MkosiImageInfo",
    "installer_medium",
    "mkosi_config_tree",
    "mkosi_image",
    "secure_boot_ephemeral_test_fixture",
    "secure_boot_import_response",
    "secure_boot_signed_image",
    "secure_boot_signing_request",
)
load(":analysis_test_helpers.bzl", "expected_failure_test", "option_value", "single_action")

_SYSTEMD_BOOT = "EFI/systemd/systemd-bootx64.efi"

# The disks behind two PCI root ports, as a consumer with two identical M.2 slots would select one of them.
_TARGET_DEVPATHS = [
    "/devices/pci0000:00/0000:00:06.0/*",
    "/devices/pci0000:00/0000:00:1d.0/*",
]

_DECLARED = "but the image's version_signing_certificates declare"

def _declare_release():
    """Declares a finalization of two_stage_base whose UKI has the consumer profile and an "Install" profile."""
    for directory in ("mkosi.conf.d", "mkosi.uki-profiles"):
        mkosi_config_tree(
            name = "installer_medium_%s_tree" % directory.removeprefix("mkosi.").replace("-", "_").replace(".", "_"),
            src = "testdata/installer-medium-config/" + directory,
        )
    mkosi_config_tree(
        name = "installer_medium_config_tree",
        srcs = native.glob(["testdata/uki-profiles-config/**"]),
        strip_prefix = "testdata/uki-profiles-config",
        trees = {
            "mkosi.conf.d": ":installer_medium_conf_d_tree",
            "mkosi.uki-profiles": ":installer_medium_uki_profiles_tree",
        },
    )
    mkosi_image(
        name = "installer_medium_release",
        base = ":two_stage_base",
        config_tree = ":installer_medium_config_tree",
        image_id = "rules-mkosi-installer",
        image_version = "1",
        mode = "release",
        tags = ["manual"],
        unified_kernel_image = "unsigned",
        verity = "hash",
    )

def _declare_secure_boot():
    """Declares the release's Secure Boot signed disk image, with its UKI and systemd-boot signed by a test key."""
    secure_boot_ephemeral_test_fixture(
        name = "installer_medium_signer",
        esp_paths = [_SYSTEMD_BOOT],
        images = [":installer_medium_release"],
        tags = ["manual"],
    )
    for binary, esp_path in (("uki", ""), ("systemd_boot", _SYSTEMD_BOOT)):
        secure_boot_signing_request(
            name = "installer_medium_{}_signing_request".format(binary),
            certificate = ":installer_medium_signer",
            esp_path = esp_path,
            image = ":installer_medium_release",
            tags = ["manual"],
        )
        secure_boot_import_response(
            name = "installer_medium_signed_" + binary,
            request = ":installer_medium_{}_signing_request".format(binary),
            signed_binary = ":installer_medium_signer",
            tags = ["manual"],
        )
    secure_boot_signed_image(
        name = "installer_medium_secure_boot_release",
        auto_enroll_keys = [":installer_medium_signer"],
        image = ":installer_medium_release",
        secure_boot_enroll = "force",
        signed_binaries = [
            ":installer_medium_signed_systemd_boot",
            ":installer_medium_signed_uki",
        ],
        tags = ["manual"],
    )

def _declare_media():
    """Declares media of the unsigned and the Secure Boot signed release."""
    installer_medium(
        name = "installer_medium",
        image = ":installer_medium_release",
        tags = ["manual"],
        target_devpaths = _TARGET_DEVPATHS,
    )
    installer_medium(
        name = "installer_medium_secure_boot",
        image = ":installer_medium_secure_boot_release",
        tags = ["manual"],
    )

def _provider_test_impl(ctx):
    env = analysistest.begin(ctx)
    target = analysistest.target_under_test(env)
    image = ctx.attr.image[MkosiImageInfo]
    asserts.false(env, MkosiImageInfo in target, "a medium must not pass where a release is expected")
    info = target[InstallerMediumInfo]
    asserts.equals(env, "mkosi-installer-medium-v1", info.format_version)
    asserts.equals(env, image.architecture, info.architecture)
    asserts.equals(env, image.raw_image, info.image.raw_image)
    asserts.equals(env, ctx.label.name.removesuffix("_provider_test") + ".raw", info.raw_image.basename)
    asserts.equals(env, [info.raw_image], target[OutputGroupInfo].raw_image.to_list())
    asserts.equals(
        env,
        sorted([info.raw_image.path, info.partition_metadata.path, info.installer_config.path]),
        sorted([file.path for file in target[DefaultInfo].files.to_list()]),
    )
    [write] = [action for action in analysistest.target_actions(env) if action.mnemonic == "FileWrite"]
    asserts.equals(env, [info.installer_config], write.outputs.to_list())
    expected = "".join(["TargetDevpath=%s\n" % pattern for pattern in ctx.attr.target_devpaths])
    asserts.true(env, write.content.endswith(expected), write.content)
    asserts.equals(env, len(ctx.attr.target_devpaths), write.content.count("\nTargetDevpath="))
    action = single_action(env, "InstallerMedium")
    argv = action.argv
    asserts.equals(env, image.raw_image.path, option_value(argv, "--image"))
    asserts.equals(env, image.partition_metadata.path, option_value(argv, "--partition-metadata"))
    asserts.equals(env, image.uki_metadata.path, option_value(argv, "--uki-metadata"))
    asserts.equals(env, info.installer_config.path, option_value(argv, "--installer-config"))
    asserts.equals(env, info.raw_image.path, option_value(argv, "--output"))
    asserts.equals(env, info.partition_metadata.path, option_value(argv, "--output-partition-metadata"))
    return analysistest.end(env)

_provider_test = analysistest.make(
    _provider_test_impl,
    attrs = {
        "image": attr.label(mandatory = True, providers = [MkosiImageInfo]),
        "target_devpaths": attr.string_list(),
    },
)

def _boot_config_test_impl(ctx):
    env = analysistest.begin(ctx)
    medium = ctx.attr.medium[InstallerMediumInfo]
    [write] = [action for action in analysistest.target_actions(env) if action.mnemonic == "FileWrite"]
    config = json.decode(write.content)
    asserts.equals(env, medium.raw_image.short_path, config["image"])
    asserts.true(env, medium.raw_image in analysistest.target_under_test(env)[DefaultInfo].default_runfiles.files.to_list())
    return analysistest.end(env)

# qemu_ovmf_boot_test boots a medium's raw_image like that of an image.
_boot_config_test = analysistest.make(
    _boot_config_test_impl,
    attrs = {"medium": attr.label(mandatory = True, providers = [InstallerMediumInfo])},
)

def _signing_tests():
    """Declares media of the version-signing subjects of version_signing_test_suite and returns their tests."""
    tests = []
    for name, image, expected_error in (
        ("unsigned_undeclared", "signing_undeclared", None),
        ("signed_declared", "signing_declared_image", None),
        ("unsigned_declared", "signing_declared", "signs with [none], " + _DECLARED + " [UKI: mkosi/tests/"),
        (
            "unsigned_boot_loader_declared",
            "signing_boot_loader_declared",
            "signs with [none], " + _DECLARED + " [UKI: mkosi/tests/",
        ),
    ):
        installer_medium(name = "installer_medium_%s" % name, image = ":" + image, tags = ["manual"])
        if expected_error:
            expected_failure_test(
                name = "installer_medium_%s_test" % name,
                expected_error = expected_error,
                target_under_test = ":installer_medium_%s" % name,
            )
        else:
            _provider_test(
                name = "installer_medium_%s_provider_test" % name,
                image = ":" + image,
                target_under_test = ":installer_medium_%s" % name,
            )
            tests.append(":installer_medium_%s_provider_test" % name)
            continue
        tests.append(":installer_medium_%s_test" % name)
    return tests

def _list_attribute_failures():
    """Returns (name, installer_medium attributes, expected error) of media with invalid images or target selectors."""
    return [
        (
            "tracer_image",
            {"image": ":installer_medium_tracer_subject"},
            "image must be a UEFI release image with unified_kernel_image = \"unsigned\" and verity = \"hash\"",
        ),
        (
            "relative_devpath",
            {"target_devpaths": ["pci0000:00/*"]},
            "target_devpaths pattern \"pci0000:00/*\" must start with /devices/",
        ),
        (
            "whitespace_devpath",
            {"target_devpaths": ["/devices/pci0000:00/0000:00:06.0/*\nTargetDevpath=/devices/*"]},
            "may contain only letters, digits and the characters /:._-+!,@~=*?[]^",
        ),
        (
            "duplicate_devpath",
            {"target_devpaths": _TARGET_DEVPATHS[:1] * 2},
            "target_devpaths lists \"/devices/pci0000:00/0000:00:06.0/*\" more than once",
        ),
    ]

def _attribute_failure_tests():
    """Declares media with invalid images or target selectors and returns their tests."""
    mkosi_image(
        name = "installer_medium_tracer_subject",
        config = "testdata/minimal.conf",
        tags = ["manual"],
    )
    tests = []
    for name, kwargs, expected_error in _list_attribute_failures():
        installer_medium(
            name = "installer_medium_%s_subject" % name,
            **({"image": ":installer_medium_release", "tags": ["manual"]} | kwargs)
        )
        expected_failure_test(
            name = "installer_medium_%s_test" % name,
            expected_error = expected_error,
            target_under_test = ":installer_medium_%s_subject" % name,
        )
        tests.append(":installer_medium_%s_test" % name)
    return tests

def installer_medium_test_suite(name):
    """Declares a release with an "Install" UKI profile, its signed image and media, and their analysis tests.

    The subjects reuse uki_profiles_config_tree and two_stage_base, and the version-signing subjects of
    version_signing_test_suite, all declared in the same package.

    Args:
      name: Name of the test suite.
    """
    _declare_release()
    _declare_secure_boot()
    _declare_media()
    _provider_test(
        name = "installer_medium_provider_test",
        image = ":installer_medium_release",
        target_devpaths = _TARGET_DEVPATHS,
        target_under_test = ":installer_medium",
    )
    _provider_test(
        name = "installer_medium_secure_boot_provider_test",
        image = ":installer_medium_secure_boot_release",
        target_under_test = ":installer_medium_secure_boot",
    )
    _boot_config_test(
        name = "installer_medium_boot_config_test",
        medium = ":installer_medium_secure_boot",
        target_under_test = ":installer_medium_boot_test_config",
    )
    native.test_suite(
        name = name,
        tests = [
            ":installer_medium_boot_config_test",
            ":installer_medium_provider_test",
            ":installer_medium_secure_boot_provider_test",
        ] + _signing_tests() + _attribute_failure_tests(),
    )

def _installer_medium_field_file_impl(ctx):
    """Selects one File field of InstallerMediumInfo through the provider rather than a filename."""
    return [DefaultInfo(files = depset([getattr(ctx.attr.medium[InstallerMediumInfo], ctx.attr.field)]))]

installer_medium_field_file = rule(
    implementation = _installer_medium_field_file_impl,
    attrs = {
        "field": attr.string(mandatory = True, values = ["installer_config", "partition_metadata", "raw_image"]),
        "medium": attr.label(mandatory = True, providers = [InstallerMediumInfo]),
    },
)
