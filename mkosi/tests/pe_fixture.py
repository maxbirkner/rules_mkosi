"""Builds minimal PE/COFF binaries, such as single- and multi-profile UKIs, for tests."""

import struct
from collections.abc import Sequence

_FILE_ALIGNMENT = 0x200
_SECTION_ALIGNMENT = 0x1000
_PE_OFFSET = 0x80
_OPTIONAL_HEADER = _PE_OFFSET + 0x18
_OPTIONAL_HEADER_SIZE = 0xF0
_SECTION_TABLE = _OPTIONAL_HEADER + _OPTIONAL_HEADER_SIZE
_SECTION_HEADER_SIZE = 40


def _align(value: int, alignment: int) -> int:
    return -(-value // alignment) * alignment


def build_pe(sections: Sequence[tuple[str, bytes]]) -> bytes:
    """Returns an x86-64 PE32+ image with one section of each (name, content), in order, as ukify lays out a UKI.

    Repeated names, such as the `.profile` and `.cmdline` sections of a multi-profile UKI, become separate sections.
    The entry point is the start of the first section.
    """
    headers_size = _align(_SECTION_TABLE + len(sections) * _SECTION_HEADER_SIZE, _FILE_ALIGNMENT)
    headers = bytearray(headers_size)
    headers[:2] = b"MZ"
    struct.pack_into("<I", headers, 0x3C, _PE_OFFSET)
    headers[_PE_OFFSET : _PE_OFFSET + 4] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", headers, _PE_OFFSET + 4, 0x8664, len(sections), 0, 0, 0, _OPTIONAL_HEADER_SIZE, 0x22)
    optional = _OPTIONAL_HEADER
    struct.pack_into("<H", headers, optional, 0x20B)
    struct.pack_into("<I", headers, optional + 16, _SECTION_ALIGNMENT)
    struct.pack_into("<Q", headers, optional + 24, 0x400000)
    struct.pack_into("<II", headers, optional + 32, _SECTION_ALIGNMENT, _FILE_ALIGNMENT)
    struct.pack_into("<I", headers, optional + 60, headers_size)
    struct.pack_into("<H", headers, optional + 68, 10)
    struct.pack_into("<I", headers, optional + 108, 16)
    body = bytearray()
    virtual_address = _SECTION_ALIGNMENT
    for index, (name, content) in enumerate(sections):
        raw_size = _align(len(content), _FILE_ALIGNMENT)
        entry = _SECTION_TABLE + index * _SECTION_HEADER_SIZE
        headers[entry : entry + 8] = name.encode().ljust(8, b"\0")
        struct.pack_into("<IIII", headers, entry + 8, len(content), virtual_address, raw_size, headers_size + len(body))
        body += content.ljust(raw_size, b"\0")
        virtual_address += _align(max(len(content), 1), _SECTION_ALIGNMENT)
    struct.pack_into("<I", headers, optional + 56, virtual_address)
    return bytes(headers + body)


def build_minimal_pe(marker: bytes = b"requested UKI") -> bytes:
    """Returns a PE image with a single `.linux` section of one file-alignment unit that starts with marker."""
    return build_pe([(".linux", marker.ljust(_FILE_ALIGNMENT, b"\0"))])
