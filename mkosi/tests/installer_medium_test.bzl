"""Fixtures and analysis tests of install-mode addons and of installation media derived from release images."""

load("@bazel_skylib//lib:unittest.bzl", "analysistest", "asserts")
load(
    "//mkosi:defs.bzl",
    "InstallerAddonInfo",
    "InstallerMediumInfo",
    "MkosiImageInfo",
    "SecureBootSignedBinaryInfo",
    "SecureBootSigningRequestInfo",
    "installer_addon",
    "installer_medium",
    "mkosi_image",
    "secure_boot_ephemeral_test_fixture",
    "secure_boot_import_response",
    "secure_boot_signed_image",
    "secure_boot_signing_request",
)
load(":analysis_test_helpers.bzl", "expected_failure_test", "option_value", "single_action")

_SYSTEMD_BOOT = "EFI/systemd/systemd-bootx64.efi"
_ADDON_ESP_PATH = "loader/addons/rules-mkosi-install.addon.efi"
_INSTALL_MODE = ("systemd.volatile=overlay rd.systemd.mask=systemd-repart.service systemd.mask=systemd-repart.service " +
                 "systemd.mask=systemd-bless-boot.service systemd.unit=rules-mkosi-install.target")
_INPUTS = "testdata/secure-boot-inputs/"

# The disks behind two PCI root ports, as a consumer with two identical M.2 slots would select one of them.
_TARGET_DEVPATHS = [
    "/devices/pci0000:00/0000:00:06.0/*",
    "/devices/pci0000:00/0000:00:1d.0/*",
]

_DECLARED = "but the image's version_signing_certificates declare"

def _declare_addons():
    """Declares the install and erase addons, a second install addon to compare, and signed install addons."""
    installer_addon(name = "installer_addon", tags = ["manual"])
    installer_addon(name = "installer_addon_again", tags = ["manual"])
    installer_addon(name = "installer_addon_erase", erase_target = True, tags = ["manual"])
    for signer, certificate, signed_binary in (
        ("fixture", ":installer_medium_signer", ":installer_medium_signer"),
        ("signer", _INPUTS + "signer.crt", _INPUTS + "uki.signed.efi"),
        ("other", _INPUTS + "other.crt", _INPUTS + "uki.signed.efi"),
    ):
        secure_boot_signing_request(
            name = "installer_addon_%s_signing_request" % signer,
            certificate = certificate,
            image = ":installer_addon",
            tags = ["manual"],
        )
        secure_boot_import_response(
            name = "installer_addon_signed_by_" + signer,
            request = ":installer_addon_%s_signing_request" % signer,
            signed_binary = signed_binary,
            tags = ["manual"],
        )

def _declare_secure_boot():
    """Declares the UKI profiles release signed by a test key, with the addon signed by the same key."""
    secure_boot_ephemeral_test_fixture(
        name = "installer_medium_signer",
        esp_paths = [_SYSTEMD_BOOT],
        images = [":uki_profiles_release", ":installer_addon"],
        tags = ["manual"],
    )
    for binary, esp_path in (("uki", ""), ("systemd_boot", _SYSTEMD_BOOT)):
        secure_boot_signing_request(
            name = "installer_medium_{}_signing_request".format(binary),
            certificate = ":installer_medium_signer",
            esp_path = esp_path,
            image = ":uki_profiles_release",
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
        image = ":uki_profiles_release",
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
        addon = ":installer_addon",
        image = ":uki_profiles_release",
        tags = ["manual"],
        target_devpaths = _TARGET_DEVPATHS,
    )
    installer_medium(
        name = "installer_medium_secure_boot",
        addon = ":installer_addon_signed_by_fixture",
        image = ":installer_medium_secure_boot_release",
        tags = ["manual"],
    )

def _addon_test_impl(ctx):
    env = analysistest.begin(ctx)
    target = analysistest.target_under_test(env)
    info = target[InstallerAddonInfo]
    asserts.equals(env, "mkosi-installer-addon-v1", info.format_version)
    asserts.equals(env, ("amd64", _ADDON_ESP_PATH), (info.architecture, info.esp_path))
    mode = "force" if ctx.attr.erase_target else "require"
    asserts.equals(env, "rules_mkosi.install=%s %s" % (mode, _INSTALL_MODE), info.cmdline)
    asserts.equals(env, ctx.attr.erase_target, info.erase_target)
    asserts.equals(env, [info.unsigned_binary], target[DefaultInfo].files.to_list())
    argv = single_action(env, "InstallerAddon").argv
    asserts.equals(env, info.cmdline, option_value(argv, "--cmdline"))
    asserts.equals(env, info.unsigned_binary.path, option_value(argv, "--output"))
    return analysistest.end(env)

_addon_test = analysistest.make(_addon_test_impl, attrs = {"erase_target": attr.bool()})

def _addon_request_test_impl(ctx):
    env = analysistest.begin(ctx)
    request = analysistest.target_under_test(env)[SecureBootSigningRequestInfo]
    asserts.equals(env, _ADDON_ESP_PATH, request.esp_path)
    asserts.equals(env, ctx.attr.addon[InstallerAddonInfo].unsigned_binary, request.unsigned_binary)
    argv = single_action(env, "SecureBootSigningRequest").argv
    asserts.equals(env, _ADDON_ESP_PATH, option_value(argv, "--esp-path"))
    return analysistest.end(env)

# A signing request for an addon names the addon's ESP path on a medium, like a request for a boot binary of an ESP.
_addon_request_test = analysistest.make(
    _addon_request_test_impl,
    attrs = {"addon": attr.label(mandatory = True, providers = [InstallerAddonInfo])},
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
    addon = ctx.attr.addon
    expected_addon = addon[SecureBootSignedBinaryInfo].signed_binary if SecureBootSignedBinaryInfo in addon else (
        addon[InstallerAddonInfo].unsigned_binary
    )
    asserts.equals(env, expected_addon, info.addon)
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
    asserts.equals(env, info.installer_config.path, option_value(argv, "--installer-config"))
    asserts.equals(env, info.addon.path, option_value(argv, "--addon"))
    asserts.equals(env, _ADDON_ESP_PATH, option_value(argv, "--addon-esp-path"))
    asserts.true(env, info.addon in action.inputs.to_list())
    asserts.equals(env, info.raw_image.path, option_value(argv, "--output"))
    asserts.equals(env, info.partition_metadata.path, option_value(argv, "--output-partition-metadata"))
    return analysistest.end(env)

_provider_test = analysistest.make(
    _provider_test_impl,
    attrs = {
        "addon": attr.label(mandatory = True, providers = [[InstallerAddonInfo], [SecureBootSignedBinaryInfo]]),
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

def _list_signing_cases():
    """Returns (name, image, addon, expected error) of media of each signing variant."""
    signer = "mkosi/tests/" + _INPUTS + "signer.crt"
    return [
        ("unsigned_undeclared", "signing_undeclared", "installer_addon", None),
        ("signed_declared", "signing_declared_image", "installer_addon_signed_by_signer", None),
        ("unsigned_declared", "signing_declared", "installer_addon", "signs with [none], " + _DECLARED + " [UKI: " + signer),
        (
            "unsigned_image_signed_addon",
            "uki_profiles_release",
            "installer_addon_signed_by_fixture",
            "an unsigned image takes the unsigned installer_addon",
        ),
        (
            "signed_image_unsigned_addon",
            "installer_medium_secure_boot_release",
            "installer_addon",
            "a secure_boot_signed_image needs the addon signed by secure_boot_import_response",
        ),
        (
            "signed_uki_as_addon",
            "signing_declared_image",
            "signing_declared_signer_uki",
            "addon must import the signed binary of an installer_addon",
        ),
        (
            "other_addon_certificate",
            "signing_declared_image",
            "installer_addon_signed_by_other",
            "addon is signed with mkosi/tests/%sother.crt, but the image's UKI with %s" % (_INPUTS, signer),
        ),
        (
            "fixture_addon_certificate",
            "signing_declared_image",
            "installer_addon_signed_by_fixture",
            "addon is signed with a secure_boot_ephemeral_test_fixture, but the image's UKI with " + signer,
        ),
    ]

def _signing_tests():
    """Declares media of each combination of signed or unsigned images and addons and returns their tests."""
    tests = []
    for name, image, addon, expected_error in _list_signing_cases():
        installer_medium(name = "installer_medium_%s" % name, addon = ":" + addon, image = ":" + image, tags = ["manual"])
        if expected_error:
            expected_failure_test(
                name = "installer_medium_%s_test" % name,
                expected_error = expected_error,
                target_under_test = ":installer_medium_%s" % name,
            )
            tests.append(":installer_medium_%s_test" % name)
            continue
        _provider_test(
            name = "installer_medium_%s_provider_test" % name,
            addon = ":" + addon,
            image = ":" + image,
            target_under_test = ":installer_medium_%s" % name,
        )
        tests.append(":installer_medium_%s_provider_test" % name)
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
            "wildcard_bus_devpath",
            {"target_devpaths": ["/devices/*/0000:00:06.0/*"]},
            "target_devpaths pattern \"/devices/*/0000:00:06.0/*\" must name a bus below /devices/ without wildcards",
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
            **({"addon": ":installer_addon", "image": ":uki_profiles_release", "tags": ["manual"]} | kwargs)
        )
        expected_failure_test(
            name = "installer_medium_%s_test" % name,
            expected_error = expected_error,
            target_under_test = ":installer_medium_%s_subject" % name,
        )
        tests.append(":installer_medium_%s_test" % name)
    secure_boot_signing_request(
        name = "installer_addon_esp_path_request",
        certificate = _INPUTS + "signer.crt",
        esp_path = _SYSTEMD_BOOT,
        image = ":installer_addon",
        tags = ["manual"],
    )
    expected_failure_test(
        name = "installer_addon_esp_path_request_test",
        expected_error = "esp_path must be empty for an installer_addon",
        target_under_test = ":installer_addon_esp_path_request",
    )
    return tests + [":installer_addon_esp_path_request_test"]

def _addon_tests():
    """Declares the analysis tests of the addons and of a signing request for one, and returns them."""
    _addon_test(name = "installer_addon_provider_test", target_under_test = ":installer_addon")
    _addon_test(name = "installer_addon_erase_provider_test", erase_target = True, target_under_test = ":installer_addon_erase")
    _addon_request_test(
        name = "installer_addon_request_test",
        addon = ":installer_addon",
        target_under_test = ":installer_addon_signer_signing_request",
    )
    return [":installer_addon_provider_test", ":installer_addon_erase_provider_test", ":installer_addon_request_test"]

def installer_medium_test_suite(name):
    """Declares install-mode addons, a signed release and media of it, and their analysis tests.

    The subjects reuse uki_profiles_release and the version-signing subjects of version_signing_test_suite, all
    declared in the same package.

    Args:
      name: Name of the test suite.
    """
    _declare_addons()
    _declare_secure_boot()
    _declare_media()
    _provider_test(
        name = "installer_medium_provider_test",
        addon = ":installer_addon",
        image = ":uki_profiles_release",
        target_devpaths = _TARGET_DEVPATHS,
        target_under_test = ":installer_medium",
    )
    _provider_test(
        name = "installer_medium_secure_boot_provider_test",
        addon = ":installer_addon_signed_by_fixture",
        image = ":installer_medium_secure_boot_release",
        target_under_test = ":installer_medium_secure_boot",
    )
    _boot_config_test(
        name = "installer_medium_boot_config_test",
        medium = ":installer_medium",
        target_under_test = ":installer_medium_boot_test_config",
    )
    native.test_suite(
        name = name,
        tests = [
            ":installer_medium_boot_config_test",
            ":installer_medium_provider_test",
            ":installer_medium_secure_boot_provider_test",
        ] + _addon_tests() + _signing_tests() + _attribute_failure_tests(),
    )

def _installer_medium_field_file_impl(ctx):
    """Selects one File field of InstallerMediumInfo through the provider rather than a filename."""
    return [DefaultInfo(files = depset([getattr(ctx.attr.medium[InstallerMediumInfo], ctx.attr.field)]))]

installer_medium_field_file = rule(
    implementation = _installer_medium_field_file_impl,
    attrs = {
        "field": attr.string(mandatory = True, values = ["addon", "installer_config", "partition_metadata", "raw_image"]),
        "medium": attr.label(mandatory = True, providers = [InstallerMediumInfo]),
    },
)
