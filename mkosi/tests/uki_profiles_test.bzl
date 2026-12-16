"""Fixtures and analysis tests of a release image whose UKI has a consumer profile."""

load("@bazel_skylib//lib:unittest.bzl", "analysistest", "asserts")
load(
    "//mkosi:defs.bzl",
    "MkosiImageInfo",
    "mkosi_config_tree",
    "mkosi_image",
    "secure_boot_ephemeral_test_fixture",
    "secure_boot_import_response",
    "secure_boot_signed_image",
    "secure_boot_signing_request",
    "sysupdate_payload",
)
load(":analysis_test_helpers.bzl", "option_value", "single_action")

_SYSTEMD_BOOT = "EFI/systemd/systemd-bootx64.efi"

def _uki_metadata_test_impl(ctx):
    env = analysistest.begin(ctx)
    info = analysistest.target_under_test(env)[MkosiImageInfo]
    action = single_action(env, "MkosiUkiMetadata")
    asserts.equals(env, info.uki.path, option_value(action.argv, "--uki"))
    asserts.equals(env, info.root_hash.path, option_value(action.argv, "--root-hash"))
    asserts.equals(env, [info.uki_metadata], action.outputs.to_list())
    inputs = action.inputs.to_list()
    asserts.true(env, info.uki in inputs and info.root_hash in inputs)
    return analysistest.end(env)

# The UKI metadata of a dm-verity release checks every profile's command line against the image's own root hash.
_uki_metadata_test = analysistest.make(_uki_metadata_test_impl)

def _declare_release():
    """Declares a finalization of two_stage_base whose UKI has the consumer profile of its configuration tree."""
    mkosi_config_tree(
        name = "uki_profiles_config_tree",
        src = "testdata/uki-profiles-config",
    )
    mkosi_image(
        name = "uki_profiles_release",
        base = ":two_stage_base",
        config_tree = ":uki_profiles_config_tree",
        image_id = "rules-mkosi-profiles",
        image_version = "1",
        mode = "release",
        tags = ["manual"],
        unified_kernel_image = "unsigned",
        verity = "hash",
    )
    sysupdate_payload(
        name = "uki_profiles_payload",
        image = ":uki_profiles_release",
        tags = ["manual"],
    )

def _declare_secure_boot():
    """Declares the release's Secure Boot signed disk image, with its UKI and systemd-boot signed by a test key."""
    secure_boot_ephemeral_test_fixture(
        name = "uki_profiles_signer",
        esp_paths = [_SYSTEMD_BOOT],
        images = [":uki_profiles_release"],
        tags = ["manual"],
    )
    for binary, esp_path in (("uki", ""), ("systemd_boot", _SYSTEMD_BOOT)):
        secure_boot_signing_request(
            name = "uki_profiles_{}_signing_request".format(binary),
            certificate = ":uki_profiles_signer",
            esp_path = esp_path,
            image = ":uki_profiles_release",
            tags = ["manual"],
        )
        secure_boot_import_response(
            name = "uki_profiles_signed_" + binary,
            request = ":uki_profiles_{}_signing_request".format(binary),
            signed_binary = ":uki_profiles_signer",
            tags = ["manual"],
        )
    secure_boot_signed_image(
        name = "uki_profiles_secure_boot",
        auto_enroll_keys = [":uki_profiles_signer"],
        image = ":uki_profiles_release",
        secure_boot_enroll = "force",
        signed_binaries = [
            ":uki_profiles_signed_systemd_boot",
            ":uki_profiles_signed_uki",
        ],
        tags = ["manual"],
    )

def uki_profiles_test_suite(name):
    """Declares a release with a UKI profile, its update payload and Secure Boot signed image, and analysis tests.

    Args:
      name: Name of the test suite.
    """
    _declare_release()
    _declare_secure_boot()
    _uki_metadata_test(
        name = "uki_profiles_metadata_analysis_test",
        target_under_test = ":uki_profiles_release",
    )
    native.test_suite(
        name = name,
        tests = [":uki_profiles_metadata_analysis_test"],
    )
