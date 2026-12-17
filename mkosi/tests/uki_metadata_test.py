"""Tests the UKI metadata projection of single- and multi-profile UKIs."""

import os
import pathlib
import shutil
import struct
import unittest
from collections.abc import Sequence

from mkosi.private import uki_metadata

ROOT_HASH = "ab" * 32
_FILE_ALIGNMENT = 0x200
_SECTION_ALIGNMENT = 0x1000
_HEADERS_SIZE = 0x400


def build_pe(sections: Sequence[tuple[str, bytes]]) -> bytes:
    """Returns a PE/COFF image with one section of each (name, content), in order, as ukify lays out a UKI."""
    optional = 0x98
    section_table = optional + 0xF0
    headers = bytearray(_HEADERS_SIZE)
    headers[:2] = b"MZ"
    struct.pack_into("<I", headers, 0x3C, 0x80)
    headers[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", headers, 0x84, 0x8664, len(sections), 0, 0, 0, 0xF0, 0x22)
    struct.pack_into("<H", headers, optional, 0x20B)
    struct.pack_into("<Q", headers, optional + 24, 0x400000)
    struct.pack_into("<II", headers, optional + 32, _SECTION_ALIGNMENT, _FILE_ALIGNMENT)
    struct.pack_into("<I", headers, optional + 60, _HEADERS_SIZE)
    struct.pack_into("<H", headers, optional + 68, 10)
    struct.pack_into("<I", headers, optional + 108, 16)
    body = bytearray()
    virtual_address = _SECTION_ALIGNMENT
    for index, (name, content) in enumerate(sections):
        raw_size = -(-len(content) // _FILE_ALIGNMENT) * _FILE_ALIGNMENT
        entry = section_table + index * 40
        headers[entry : entry + 8] = name.encode().ljust(8, b"\0")
        struct.pack_into(
            "<IIII", headers, entry + 8, len(content), virtual_address, raw_size, _HEADERS_SIZE + len(body)
        )
        body += content.ljust(raw_size, b"\0")
        virtual_address += -(-max(len(content), 1) // _SECTION_ALIGNMENT) * _SECTION_ALIGNMENT
    struct.pack_into("<I", headers, optional + 56, virtual_address)
    return bytes(headers + body)


def build_base_sections(cmdline: str | None = "console=ttyS0 roothash=" + ROOT_HASH) -> list[tuple[str, bytes]]:
    """Returns the sections of the base profile of a UKI, with the given NUL-terminated .cmdline or none."""
    sections = [(".osrel", b"ID=debian\n")]
    if cmdline is not None:
        sections.append((".cmdline", cmdline.encode() + b"\0"))
    return [*sections, (".linux", b"kernel"), (".initrd", b"initrd")]


class UkiMetadataTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = pathlib.Path(os.environ["TEST_TMPDIR"]) / self._testMethodName
        shutil.rmtree(self.directory, ignore_errors=True)
        self.directory.mkdir(parents=True)
        (self.directory / "roothash").write_text(ROOT_HASH + "\n")

    def project(self, sections: Sequence[tuple[str, bytes]]) -> dict[str, object]:
        uki = self.directory / "uki.efi"
        uki.write_bytes(build_pe(sections))
        return uki_metadata.project(uki, self.directory / "roothash")

    def test_single_profile_uki_lists_its_sections_and_no_profiles(self) -> None:
        metadata = self.project(build_base_sections())
        self.assertEqual("mkosi-uki-metadata-v3", metadata["format_version"])
        self.assertEqual(ROOT_HASH, metadata["root_hash"])
        self.assertEqual([], metadata["profiles"])
        sections = metadata["sections"]
        assert isinstance(sections, list)
        self.assertEqual([".cmdline", ".initrd", ".linux", ".osrel"], [section["name"] for section in sections])

    def test_profiles_list_their_own_sections_and_the_command_line_that_applies(self) -> None:
        consumer_cmdline = "console=ttyS0 roothash={} rules_mkosi.test=consumer".format(ROOT_HASH)
        metadata = self.project(
            [
                *build_base_sections(),
                (".profile", b"ID=main\n"),
                (".profile", b'ID="rules-mkosi-consumer"\nTITLE="Consumer profile"\n'),
                (".cmdline", consumer_cmdline.encode() + b"\0"),
            ]
        )
        sections = metadata["sections"]
        assert isinstance(sections, list)
        self.assertEqual([".cmdline", ".initrd", ".linux", ".osrel"], [section["name"] for section in sections])
        profiles = metadata["profiles"]
        assert isinstance(profiles, list)
        self.assertEqual(
            [
                (0, "main", None, "console=ttyS0 roothash=" + ROOT_HASH, [".profile"]),
                (1, "rules-mkosi-consumer", "Consumer profile", consumer_cmdline, [".cmdline", ".profile"]),
            ],
            [
                (
                    profile["index"],
                    profile["id"],
                    profile["title"],
                    profile["cmdline"],
                    [section["name"] for section in profile["sections"]],
                )
                for profile in profiles
            ],
        )

    def test_a_profile_whose_command_line_lacks_the_root_hash_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            ValueError, "UKI profile @1 \\(consumer\\) .cmdline does not link the declared dm-verity root hash"
        ):
            self.project(
                [
                    *build_base_sections(),
                    (".profile", b"ID=main\n"),
                    (".profile", b"ID=consumer\n"),
                    (".cmdline", b"console=ttyS0 rules_mkosi.test=consumer\0"),
                ]
            )

    def test_a_profile_without_a_command_line_needs_one_in_the_base(self) -> None:
        metadata = self.project(
            [
                *build_base_sections(cmdline=None),
                (".profile", b"ID=main\n"),
                (".cmdline", "roothash={}".format(ROOT_HASH).encode()),
            ]
        )
        profiles = metadata["profiles"]
        assert isinstance(profiles, list)
        self.assertEqual("roothash=" + ROOT_HASH, profiles[0]["cmdline"])
        with self.assertRaisesRegex(ValueError, "profile @1 \\(consumer\\) is missing required sections: .cmdline"):
            self.project(
                [
                    *build_base_sections(cmdline=None),
                    (".profile", b"ID=main\n"),
                    (".cmdline", "roothash={}".format(ROOT_HASH).encode()),
                    (".profile", b"ID=consumer\n"),
                ]
            )

    def test_single_profile_uki_without_the_root_hash_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "UKI .cmdline does not link the declared dm-verity root hash"):
            self.project(build_base_sections(cmdline="console=ttyS0"))


if __name__ == "__main__":
    unittest.main()
