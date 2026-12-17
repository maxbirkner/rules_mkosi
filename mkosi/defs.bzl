"""Public API for rules_mkosi."""

load(
    "//mkosi:qemu_toolchain.bzl",
    _MkosiQemuToolchainInfo = "MkosiQemuToolchainInfo",
    _qemu_executable = "qemu_executable",
    _qemu_ovmf_toolchain = "qemu_ovmf_toolchain",
)
load("//mkosi:toolchain.bzl", _MkosiToolchainInfo = "MkosiToolchainInfo")
load("//mkosi/debian:debian_lock.bzl", _debian_lock = "debian_lock")
load("//mkosi/debian:toolchain.bzl", _DebianToolsInfo = "DebianToolsInfo")
load("//mkosi/private:config_tree.bzl", _mkosi_config_tree = "mkosi_config_tree")
load(
    "//mkosi/private:debian_snapshot.bzl",
    _DebianSnapshotInfo = "DebianSnapshotInfo",
    _debian_snapshot = "debian_snapshot",
)
load("//mkosi/private:devicetree_rule.bzl", _devicetree = "devicetree")
load(
    "//mkosi/private:installer_addon.bzl",
    _InstallerAddonInfo = "InstallerAddonInfo",
    _installer_addon = "installer_addon",
)
load(
    "//mkosi/private:installer_medium.bzl",
    _InstallerMediumInfo = "InstallerMediumInfo",
    _installer_medium = "installer_medium",
)
load(
    "//mkosi/private:managed_python_test.bzl",
    _ManagedPythonTestInfo = "ManagedPythonTestInfo",
    _managed_python_test = "managed_python_test",
)
load(
    "//mkosi/private:mkosi_image.bzl",
    _MkosiBaseInfo = "MkosiBaseInfo",
    _MkosiConfigTreeInfo = "MkosiConfigTreeInfo",
    _MkosiImageInfo = "MkosiImageInfo",
    _MkosiRootfsPayloadInfo = "MkosiRootfsPayloadInfo",
    _MkosiSourceTreeInfo = "MkosiSourceTreeInfo",
    _mkosi_base = "mkosi_base",
    _mkosi_image = "mkosi_image",
    _mkosi_reproducibility_manifest = "mkosi_reproducibility_manifest",
    _mkosi_rootfs_payload = "mkosi_rootfs_payload",
    _mkosi_source_tree = "mkosi_source_tree",
)
load("//mkosi/private:qemu_boot_test.bzl", _QemuBootConfigInfo = "QemuBootConfigInfo")
load(
    "//mkosi/private:qemu_ovmf_boot_test.bzl",
    _qemu_ovmf_boot_config = "qemu_ovmf_boot_config",
    _qemu_ovmf_boot_test = "qemu_ovmf_boot_test",
    _qemu_ovmf_install_config = "qemu_ovmf_install_config",
    _qemu_ovmf_install_test = "qemu_ovmf_install_test",
)
load(
    "//mkosi/private:qemu_ovmf_smoke_test.bzl",
    _qemu_ovmf_smoke_test = "qemu_ovmf_smoke_test",
)
load(
    "//mkosi/private:qemu_seabios_boot_test.bzl",
    _qemu_seabios_boot_config = "qemu_seabios_boot_config",
    _qemu_seabios_boot_test = "qemu_seabios_boot_test",
)
load(
    "//mkosi/private:secure_boot.bzl",
    _SecureBootEphemeralTestFixtureInfo = "SecureBootEphemeralTestFixtureInfo",
    _SecureBootSignedBinaryInfo = "SecureBootSignedBinaryInfo",
    _SecureBootSigningRequestInfo = "SecureBootSigningRequestInfo",
    _secure_boot_ephemeral_test_fixture = "secure_boot_ephemeral_test_fixture",
    _secure_boot_import_response = "secure_boot_import_response",
    _secure_boot_signed_image = "secure_boot_signed_image",
    _secure_boot_signing_manifest = "secure_boot_signing_manifest",
    _secure_boot_signing_request = "secure_boot_signing_request",
)
load(
    "//mkosi/private:sysupdate.bzl",
    _SysupdatePayloadInfo = "SysupdatePayloadInfo",
    _sysupdate_payload = "sysupdate_payload",
    _sysupdate_transfers = "sysupdate_transfers",
)
load(
    "//mkosi/private:sysupdate_signing.bzl",
    _SysupdateEphemeralTestFixtureInfo = "SysupdateEphemeralTestFixtureInfo",
    _SysupdateSigningRequestInfo = "SysupdateSigningRequestInfo",
    _sysupdate_ephemeral_test_fixture = "sysupdate_ephemeral_test_fixture",
    _sysupdate_import_signature = "sysupdate_import_signature",
    _sysupdate_signing_request = "sysupdate_signing_request",
)

MkosiImageInfo = _MkosiImageInfo
MkosiBaseInfo = _MkosiBaseInfo
MkosiConfigTreeInfo = _MkosiConfigTreeInfo
MkosiSourceTreeInfo = _MkosiSourceTreeInfo
MkosiRootfsPayloadInfo = _MkosiRootfsPayloadInfo
MkosiQemuToolchainInfo = _MkosiQemuToolchainInfo
MkosiToolchainInfo = _MkosiToolchainInfo
DebianToolsInfo = _DebianToolsInfo
DebianSnapshotInfo = _DebianSnapshotInfo
ManagedPythonTestInfo = _ManagedPythonTestInfo
QemuBootConfigInfo = _QemuBootConfigInfo

# Deprecated: use QemuBootConfigInfo, which is also returned by the SeaBIOS boot configuration.
QemuOvmfBootConfigInfo = _QemuBootConfigInfo
mkosi_image = _mkosi_image
mkosi_base = _mkosi_base
mkosi_reproducibility_manifest = _mkosi_reproducibility_manifest
debian_snapshot = _debian_snapshot
debian_lock = _debian_lock
mkosi_config_tree = _mkosi_config_tree
mkosi_source_tree = _mkosi_source_tree
mkosi_rootfs_payload = _mkosi_rootfs_payload
devicetree = _devicetree
qemu_ovmf_smoke_test = _qemu_ovmf_smoke_test
qemu_ovmf_boot_test = _qemu_ovmf_boot_test
qemu_ovmf_boot_config = _qemu_ovmf_boot_config
qemu_ovmf_install_test = _qemu_ovmf_install_test
qemu_ovmf_install_config = _qemu_ovmf_install_config
qemu_seabios_boot_test = _qemu_seabios_boot_test
qemu_seabios_boot_config = _qemu_seabios_boot_config
managed_python_test = _managed_python_test
qemu_executable = _qemu_executable
qemu_ovmf_toolchain = _qemu_ovmf_toolchain
SecureBootSigningRequestInfo = _SecureBootSigningRequestInfo
SecureBootSignedBinaryInfo = _SecureBootSignedBinaryInfo
SecureBootEphemeralTestFixtureInfo = _SecureBootEphemeralTestFixtureInfo
secure_boot_signing_request = _secure_boot_signing_request
secure_boot_signing_manifest = _secure_boot_signing_manifest
secure_boot_import_response = _secure_boot_import_response
secure_boot_ephemeral_test_fixture = _secure_boot_ephemeral_test_fixture
secure_boot_signed_image = _secure_boot_signed_image
InstallerAddonInfo = _InstallerAddonInfo
installer_addon = _installer_addon
InstallerMediumInfo = _InstallerMediumInfo
installer_medium = _installer_medium
SysupdatePayloadInfo = _SysupdatePayloadInfo
sysupdate_payload = _sysupdate_payload
sysupdate_transfers = _sysupdate_transfers
SysupdateSigningRequestInfo = _SysupdateSigningRequestInfo
SysupdateEphemeralTestFixtureInfo = _SysupdateEphemeralTestFixtureInfo
sysupdate_signing_request = _sysupdate_signing_request
sysupdate_import_signature = _sysupdate_import_signature
sysupdate_ephemeral_test_fixture = _sysupdate_ephemeral_test_fixture
