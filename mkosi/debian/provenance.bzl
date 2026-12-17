"""Pinned Debian build-time userspace inputs."""

DEBIAN_TOOLS_DISTRIBUTION = "debian"
DEBIAN_TOOLS_RELEASE = "13"
DEBIAN_TOOLS_CODENAME = "trixie"
DEBIAN_TOOLS_ARCHITECTURE = "amd64"
DEBIAN_TOOLS_SNAPSHOT = "20261217T023426Z"
DEBIAN_TOOLS_SNAPSHOT_URL = "https://snapshot.debian.org/archive/debian/20261217T023426Z"
DEBIAN_TOOLS_LOCK_SHA256 = "fbfabd4265d39e7803530f220dcea67922a81a1d837b922ecce31dcae32582ce"

# The built-in arm64 lock resolves the same package set for arm64 at the same snapshot. It provides
# @mkosi_debian_snapshot_arm64.
DEBIAN_TOOLS_ARM64_LOCK_SHA256 = "c330a2f75b76fd39d9918ebccdfb1aa19dd169e82e3e1485cccbe3cea6b3fa25"
DEBIAN_TOOLS_ARCHIVE_SHA256 = "1f0a31c10fbb909e9cb131e76b3698e83e9d165bbed5a3278134cc12985d1448"
DEBIAN_TOOLS_PYTHON_VERSION = "3.14.11"
DEBIAN_TOOLS_PYTHON_URL = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.14.11%2B20261215-x86_64-unknown-linux-musl-lto%2Bstatic-full.tar.zst"
DEBIAN_TOOLS_PYTHON_SHA256 = "4d9f68d1130e34ac0b1ce4b8214f96d71ad01de170d2211bdf0b109fd8926d80"

# The arm64 Debian tools of Linux aarch64 execution platforms: the archive of the arm64 lock's packages, and the
# static aarch64 build of the same Python release for their launcher.
DEBIAN_TOOLS_ARM64_ARCHIVE_SHA256 = "4ff13f25e1d9c908aa987467c0768e7f490979c04193337d1d7443a508f59c41"
DEBIAN_TOOLS_PYTHON_AARCH64_URL = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.14.11%2B20261215-aarch64-unknown-linux-musl-lto%2Bstatic-full.tar.zst"
DEBIAN_TOOLS_PYTHON_AARCH64_SHA256 = "3fc9f988ef07d1c057eadda271dc8eb4b7a2d085b346ef4f27bc05174e23d3eb"

# The package lock is authoritative for package versions, URLs, hashes, and
# dependency edges.  These are the initial tracer-required command names.
DEBIAN_TOOLS_REQUIRED_COMPONENTS = [
    "apt-get",
    "dpkg",
    "systemd-repart",
    "mkfs.ext4",
    "mkfs.fat",
    "mkfs.btrfs",
    "mkfs.erofs",
    "sfdisk",
    "parted",
    "grub-install",
    "grub-bios-modules",
    "bootctl",
    "objcopy",
    "openssl",
    "systemd-sbsign",
    "cpp",
    "dtc",
    "fdtoverlay",
]

# The arm64 Debian tools lack the BIOS boot loader modules of grub-pc-bin, which exists only for amd64.
DEBIAN_TOOLS_ARM64_REQUIRED_COMPONENTS = [
    component
    for component in DEBIAN_TOOLS_REQUIRED_COMPONENTS
    if component != "grub-bios-modules"
]

DEBIAN_TOOLS_COMPONENT_MANIFEST = "@rules_mkosi//mkosi/debian:components.txt"
