"""Fixtures and analysis tests of a release image whose UKI has a consumer profile."""

load("@bazel_skylib//lib:unittest.bzl", "analysistest", "asserts")
load(
    "//mkosi:defs.bzl",
    "MkosiConfigTreeInfo",
    "mkosi_config_tree",
    "mkosi_image",
    "secure_boot_ephemeral_test_fixture",
    "secure_boot_import_response",
    "secure_boot_signed_image",
    "secure_boot_signing_request",
    "sysupdate_payload",
)
load(":analysis_test_helpers.bzl", "single_action")

_SYSTEMD_BOOT = "EFI/systemd/systemd-bootx64.efi"

_PROFILE = "mkosi.uki-profiles/10-consumer.conf"

def _collect_staged_arguments(argv):
    """Returns the {destination: source} of the --mapping and --source-file arguments of a staging command line."""
    return {
        argv[index + 2]: argv[index + 1]
        for index, argument in enumerate(argv)
        if argument in ("--mapping", "--source-file")
    }

def _profile_staged_test_impl(ctx):
    env = analysistest.begin(ctx)
    action = single_action(env, "MkosiConfigTree")
    source = ctx.label.package + "/testdata/uki-profiles-config/" + _PROFILE
    asserts.equals(env, source, _collect_staged_arguments(action.argv).get(_PROFILE))
    asserts.true(env, source in [file.path for file in action.inputs.to_list()], source)
    return analysistest.end(env)

# The consumer profile is a declared file of the assembled configuration tree, where mkosi finds it.
_profile_staged_test = analysistest.make(_profile_staged_test_impl)

def _config_staged_test_impl(ctx):
    env = analysistest.begin(ctx)
    tree = ctx.attr.config_tree[MkosiConfigTreeInfo].tree
    stage = single_action(env, "MkosiStageInputs")
    asserts.equals(env, tree.path, _collect_staged_arguments(stage.argv).get("."))
    asserts.true(env, tree in stage.inputs.to_list())
    return analysistest.end(env)

# The image stages that tree as its configuration, whose files release validation counts as declared.
_config_staged_test = analysistest.make(
    _config_staged_test_impl,
    attrs = {"config_tree": attr.label(mandatory = True, providers = [MkosiConfigTreeInfo])},
)

def _declare_release():
    """Declares a finalization of two_stage_base whose UKI has the consumer profile of its configuration tree."""
    mkosi_config_tree(
        name = "uki_profiles_config_tree",
        srcs = native.glob(["testdata/uki-profiles-config/**"]),
        strip_prefix = "testdata/uki-profiles-config",
    )
    mkosi_image(
        name = "uki_profiles_release",
        base = ":two_stage_base",
        config_tree = ":uki_profiles_config_tree",
        image_id = "rules-mkosi-profiles",
        image_version = "1",
        mode = "release",
        # installer_medium_test_suite makes media of this image.
        self_installing = True,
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
    _profile_staged_test(
        name = "uki_profiles_config_tree_analysis_test",
        target_under_test = ":uki_profiles_config_tree",
    )
    _config_staged_test(
        name = "uki_profiles_staged_config_analysis_test",
        config_tree = ":uki_profiles_config_tree",
        target_under_test = ":uki_profiles_release",
    )
    native.test_suite(
        name = name,
        tests = [
            ":uki_profiles_config_tree_analysis_test",
            ":uki_profiles_staged_config_analysis_test",
        ],
    )
