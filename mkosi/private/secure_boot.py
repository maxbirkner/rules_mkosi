#!/usr/bin/python3
"""Create and verify offline Authenticode Secure Boot artifacts."""

import argparse
import base64
import binascii
import calendar
import datetime
import hashlib
import itertools
import json
import os
import re
import runpy
import shutil
import struct
import subprocess
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

_load_sibling = runpy.run_path(str(Path(__file__).with_name("sibling_loader.py")))["load_sibling"]
if TYPE_CHECKING:
    from mkosi.private import efi_auth, esp_files, file_hashing, launcher_tool
else:
    efi_auth = _load_sibling(__file__, "efi_auth")
    esp_files = _load_sibling(__file__, "esp_files")
    file_hashing = _load_sibling(__file__, "file_hashing")
    launcher_tool = _load_sibling(__file__, "launcher_tool")
run_tool = launcher_tool.run_tool


REQUEST_FORMAT = "mkosi-secure-boot-signing-request-v3"
SIGNED_FORMAT = "mkosi-secure-boot-signed-binary-v3"
UKI_CONTEXT = "uefi-secure-boot-uki"
ESP_FILE_CONTEXT = "uefi-secure-boot-esp-file"
ALGORITHM = "authenticode-sha256"
OID_SIGNED_DATA = "1.2.840.113549.1.7.2"
OID_SPC_INDIRECT_DATA = "1.3.6.1.4.1.311.2.1.4"
OID_SHA256 = "2.16.840.1.101.3.4.2.1"
OID_RSA = {"1.2.840.113549.1.1.1", "1.2.840.113549.1.1.11"}
_SCRATCH_IDS = itertools.count(1)
MAX_DER_BYTES = 16 * 1024 * 1024
MAX_DER_DEPTH = 32
MAX_DER_CHILDREN = 4096
SYSTEMD_SBSIGN = "/usr/lib/systemd/systemd-sbsign"
# systemd-sbsign runs from the Debian tools of the execution platform's CPU.
_MULTIARCH = {"aarch64": "aarch64-linux-gnu", "x86_64": "x86_64-linux-gnu"}


def find_libfaketime(machine: str) -> str:
    """Returns the path of libfaketime in the Debian tools of a CPU as reported by uname."""
    return "/usr/lib/{}/faketime/libfaketime.so.1".format(_MULTIARCH[machine])


_DER_TIMES = {
    0x17: re.compile(rb"([0-9]{2})([0-9]{10})Z"),
    0x18: re.compile(rb"([0-9]{4})([0-9]{10})Z"),
}


class PeLayout(TypedDict):
    """The offsets of the PE/COFF fields and the section ranges that the Authenticode hash covers or skips."""

    certificate_offset: int
    certificate_size: int
    checksum: int
    security_directory: int
    sections: list[tuple[int, int]]
    size_headers: int


def isolated_certificate_der(data: bytes) -> bytes:
    begin = b"-----BEGIN CERTIFICATE-----"
    end_marker = b"-----END CERTIFICATE-----"
    if begin in data or end_marker in data:
        if data.count(begin) != 1 or data.count(end_marker) != 1:
            raise ValueError("expected exactly one PEM certificate")
        prefix, remainder = data.split(begin, 1)
        body, suffix = remainder.split(end_marker, 1)
        if prefix.strip() or suffix.strip() or b"-----" in body:
            raise ValueError("certificate input has trailing or additional PEM data")
        try:
            data = base64.b64decode(b"".join(body.split()), validate=True)
        except binascii.Error as error:
            raise ValueError("certificate PEM has invalid base64") from error
    item, consumed = der_read(data)
    if item.tag != 0x30 or consumed != len(data):
        raise ValueError("certificate must contain exactly one DER X.509 object")
    return data


def certificate_der(path: str | Path) -> bytes:
    return isolated_certificate_der(Path(path).read_bytes())


def certificate_pem(data: bytes) -> bytes:
    body = base64.b64encode(data)
    lines = [body[index : index + 64] for index in range(0, len(body), 64)]
    return b"-----BEGIN CERTIFICATE-----\n" + b"\n".join(lines) + b"\n-----END CERTIFICATE-----\n"


def _openssl_der(openssl: str, source: Path) -> bytes:
    """Returns OpenSSL's DER re-encoding of the X.509 certificate in source."""
    result = run_tool(
        openssl, "/usr/bin/openssl", "x509", "-inform", "DER", "-in", source, "-outform", "DER", capture=True
    )
    canonical = result.stdout
    if not canonical or len(canonical) > MAX_DER_BYTES:
        raise ValueError("OpenSSL returned an invalid X.509 certificate size")
    return canonical


def canonical_certificate(openssl: str, der: bytes) -> bytes:
    """Validates one isolated DER object as X.509 with the declared OpenSSL."""
    scratch = Path(".secure-boot-x509-{}-{}".format(os.getpid(), next(_SCRATCH_IDS)))
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(mode=0o700)
    source = scratch / "certificate.der"
    source.write_bytes(der)
    try:
        return isolated_certificate_der(_openssl_der(openssl, source))
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or b"")[:4096].decode(errors="replace").strip()
        raise ValueError("invalid X.509 certificate: {}".format(detail or "OpenSSL rejected DER")) from error
    finally:
        if source.exists():
            source.write_bytes(b"\0" * source.stat().st_size)
        shutil.rmtree(scratch, ignore_errors=True)


def write_json(path: str | Path, document: object) -> None:
    Path(path).write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")


def request_digest(document: object) -> str:
    return hashlib.sha256((json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n").encode()).hexdigest()


def _pe_optional_header(data: bytes) -> tuple[int, int, int, int]:
    """Returns the optional header offset, its size, its fixed-field size and the section count."""
    if len(data) < 64 or data[:2] != b"MZ":
        raise ValueError("UKI is not a PE/COFF image")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if pe > len(data) - 24 or data[pe : pe + 4] != b"PE\0\0":
        raise ValueError("invalid PE header bounds")
    optional = pe + 24
    section_count = struct.unpack_from("<H", data, pe + 6)[0]
    optional_size = struct.unpack_from("<H", data, pe + 20)[0]
    if not section_count or section_count > 96:
        raise ValueError("invalid PE section count")
    if optional + optional_size > len(data):
        raise ValueError("PE optional header is out of bounds")
    magic = struct.unpack_from("<H", data, optional)[0]
    fixed_size = 112 if magic == 0x20B else 96 if magic == 0x10B else -1
    if fixed_size < 0 or optional_size < fixed_size:
        raise ValueError("invalid PE optional header magic or size")
    return optional, optional_size, fixed_size, section_count


def _security_directory(data: bytes, optional: int, optional_size: int, fixed_size: int) -> int:
    """Returns the offset of the security (certificate table) data directory entry."""
    directory = optional + fixed_size
    directory_count = struct.unpack_from("<I", data, optional + fixed_size - 4)[0]
    if directory_count < 5:
        raise ValueError("PE has fewer than five data directories")
    if directory + directory_count * 8 > optional + optional_size:
        raise ValueError("PE security directory is unavailable")
    return directory + 32


def _header_layout(data: bytes, optional: int, optional_size: int, section_count: int) -> tuple[int, int, int]:
    """Returns the section table offset, SizeOfHeaders and FileAlignment after validating them."""
    file_alignment = struct.unpack_from("<I", data, optional + 36)[0]
    size_headers = struct.unpack_from("<I", data, optional + 60)[0]
    if file_alignment < 0x200 or file_alignment & (file_alignment - 1):
        raise ValueError("invalid PE FileAlignment")
    section_table = optional + optional_size
    section_table_end = section_table + section_count * 40
    if section_table_end > len(data) or size_headers < section_table_end or size_headers > len(data):
        raise ValueError("invalid PE section table or SizeOfHeaders")
    if size_headers % file_alignment:
        raise ValueError("PE SizeOfHeaders is not file aligned")
    return section_table, size_headers, file_alignment


def _section_ranges(
    data: bytes, section_table: int, section_count: int, size_headers: int, file_alignment: int
) -> list[tuple[int, int]]:
    """Returns the sorted, non-overlapping (offset, size) raw data ranges of all sections."""
    sections = []
    for index in range(section_count):
        entry = section_table + index * 40
        raw_size, raw_offset = struct.unpack_from("<II", data, entry + 16)
        if raw_size:
            if raw_offset < size_headers or raw_offset % file_alignment or raw_offset + raw_size > len(data):
                raise ValueError("PE section raw data is out of bounds")
            sections.append((raw_offset, raw_size))
    sections.sort()
    for previous, current in itertools.pairwise(sections):
        if previous[0] + previous[1] > current[0]:
            raise ValueError("PE section raw data overlaps")
    return sections


def _certificate_table(data: bytes, security_directory: int, signed: bool) -> tuple[int, int]:
    certificate_offset, certificate_size = struct.unpack_from("<II", data, security_directory)
    if signed:
        if not certificate_offset or certificate_offset % 8 or certificate_size < 8:
            raise ValueError("missing or unaligned Authenticode certificate table")
        if certificate_offset + certificate_size != len(data):
            raise ValueError("certificate table bounds or trailing data are invalid")
    elif certificate_offset or certificate_size:
        raise ValueError("requested UKI is already signed")
    return certificate_offset, certificate_size


def parse_pe(data: bytes, signed: bool) -> PeLayout:
    optional, optional_size, fixed_size, section_count = _pe_optional_header(data)
    security_directory = _security_directory(data, optional, optional_size, fixed_size)
    section_table, size_headers, file_alignment = _header_layout(data, optional, optional_size, section_count)
    sections = _section_ranges(data, section_table, section_count, size_headers, file_alignment)
    certificate_offset, certificate_size = _certificate_table(data, security_directory, signed)
    return {
        "certificate_offset": certificate_offset,
        "certificate_size": certificate_size,
        "checksum": optional + 64,
        "security_directory": security_directory,
        "sections": sections,
        "size_headers": size_headers,
    }


def read_pe_sections(data: bytes) -> list[tuple[str, bytes]]:
    """Returns the name and content of every section of a signed or unsigned PE/COFF image, in table order.

    The content is the section's raw data up to its virtual size. Raises ValueError for malformed headers.
    """
    optional, optional_size, _, section_count = _pe_optional_header(data)
    section_table, size_headers, _ = _header_layout(data, optional, optional_size, section_count)
    sections = []
    for index in range(section_count):
        entry = section_table + index * 40
        virtual_size, _, raw_size, raw_offset = struct.unpack_from("<IIII", data, entry + 8)
        if raw_size and (raw_offset < size_headers or raw_offset + raw_size > len(data)):
            raise ValueError("PE section raw data is out of bounds")
        name = data[entry : entry + 8].rstrip(b"\0").decode("ascii", errors="replace")
        sections.append((name, data[raw_offset : raw_offset + min(virtual_size, raw_size)] if raw_size else b""))
    return sections


def is_pe(data: bytes) -> bool:
    """Returns whether data has PE/COFF headers, signed or not."""
    try:
        _pe_optional_header(data)
    except (ValueError, struct.error):
        return False
    return True


def embedded_authenticode(data: bytes) -> bytes:
    """Returns the DER PKCS#7 of the one Authenticode signature of a signed PE/COFF image; raises ValueError."""
    layout = parse_pe(data, True)
    return authenticode_payload(data, layout["certificate_offset"], layout["certificate_size"])


def authenticode_payload(signed_data: bytes, certificate_offset: int, certificate_size: int) -> bytes:
    cursor = certificate_offset
    end = certificate_offset + certificate_size
    certificates = []
    while cursor < end:
        if end - cursor < 8:
            raise ValueError("truncated WIN_CERTIFICATE header")
        length, revision, certificate_type = struct.unpack_from("<IHH", signed_data, cursor)
        if length < 8 or cursor + length > end:
            raise ValueError("WIN_CERTIFICATE is out of bounds")
        if revision != 0x200 or certificate_type != 2:
            raise ValueError("unsupported WIN_CERTIFICATE structure")
        certificates.append(_der_object(signed_data[cursor + 8 : cursor + length]))
        aligned = (length + 7) & ~7
        if cursor + aligned > end or any(signed_data[cursor + length : cursor + aligned]):
            raise ValueError("invalid WIN_CERTIFICATE padding")
        cursor += aligned
    if cursor != end or len(certificates) != 1:
        raise ValueError("ambiguous or duplicate Authenticode certificate table")
    return certificates[0]


def _der_object(payload: bytes) -> bytes:
    item, end = der_read(payload)
    if item.tag != 0x30:
        raise ValueError("Authenticode payload is not DER SignedData")
    if any(payload[end:]):
        raise ValueError("invalid Authenticode DER bounds or padding")
    return payload[:end]


def prove_equivalence(unsigned_data: bytes, signed_data: bytes) -> bytes:
    unsigned = parse_pe(unsigned_data, False)
    signed = parse_pe(signed_data, True)
    if (unsigned["checksum"], unsigned["security_directory"]) != (signed["checksum"], signed["security_directory"]):
        raise ValueError("PE layouts differ")
    certificate_offset = signed["certificate_offset"]
    certificate_size = signed["certificate_size"]
    if certificate_offset < len(unsigned_data):
        raise ValueError("Authenticode table overlaps requested UKI")
    signed_prefix = bytearray(signed_data[: len(unsigned_data)])
    unsigned_prefix = bytearray(unsigned_data)
    for offset, size in ((unsigned["checksum"], 4), (unsigned["security_directory"], 8)):
        signed_prefix[offset : offset + size] = unsigned_prefix[offset : offset + size]
    if signed_prefix != unsigned_prefix:
        raise ValueError("signed UKI differs from requested unsigned UKI")
    if any(signed_data[len(unsigned_data) : certificate_offset]):
        raise ValueError("nonzero data inserted before Authenticode table")
    return authenticode_payload(signed_data, certificate_offset, certificate_size)


def authenticode_hash(data: bytes, pe: PeLayout) -> bytes:
    digest = hashlib.sha256()
    checksum = pe["checksum"]
    security = pe["security_directory"]
    digest.update(data[:checksum])
    digest.update(data[checksum + 4 : security])
    digest.update(data[security + 8 : pe["size_headers"]])
    end = pe["size_headers"]
    for offset, size in pe["sections"]:
        if offset < end:
            raise ValueError("PE section order overlaps hashed content")
        digest.update(data[offset : offset + size])
        end = offset + size
    certificate_offset = pe["certificate_offset"] or len(data)
    if end > certificate_offset:
        raise ValueError("certificate table overlaps PE content")
    digest.update(data[end:certificate_offset])
    return digest.digest()


class Der:
    def __init__(self, tag: int, value: bytes, depth: int) -> None:
        self.tag = tag
        self.value = value
        self.depth = depth

    def children(self) -> list["Der"]:
        if self.depth >= MAX_DER_DEPTH:
            raise ValueError("DER nesting exceeds limit")
        result: list[Der] = []
        cursor = 0
        while cursor < len(self.value):
            if len(result) >= MAX_DER_CHILDREN:
                raise ValueError("DER child count exceeds limit")
            item, cursor = der_read(self.value, cursor, self.depth + 1)
            result.append(item)
        return result


def der_read(data: bytes, offset: int = 0, depth: int = 0) -> tuple[Der, int]:
    if len(data) > MAX_DER_BYTES or depth > MAX_DER_DEPTH:
        raise ValueError("DER resource limit exceeded")
    if offset + 2 > len(data):
        raise ValueError("truncated DER object")
    tag = data[offset]
    length = data[offset + 1]
    cursor = offset + 2
    if length & 0x80:
        count = length & 0x7F
        if not count:
            raise ValueError("indefinite DER length is forbidden")
        if count > 4 or cursor + count > len(data):
            raise ValueError("invalid DER length")
        if data[cursor] == 0:
            raise ValueError("nonminimal DER length")
        length = int.from_bytes(data[cursor : cursor + count], "big")
        if length < 128 or count != (length.bit_length() + 7) // 8:
            raise ValueError("nonminimal DER long-form length")
        cursor += count
    end = cursor + length
    if end > len(data):
        raise ValueError("DER object is out of bounds")
    return Der(tag, data[cursor:end], depth), end


def der_oid(item: Der) -> str:
    if item.tag != 0x06 or not item.value or len(item.value) > 256:
        raise ValueError("expected DER object identifier")
    subidentifiers = []
    value = 0
    group_start = True
    for byte in item.value:
        if group_start and byte == 0x80:
            raise ValueError("nonminimal DER OID subidentifier")
        if value > (1 << 63):
            raise ValueError("DER OID subidentifier is too large")
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            subidentifiers.append(value)
            if len(subidentifiers) > 64:
                raise ValueError("DER OID has too many arcs")
            value = 0
            group_start = True
        else:
            group_start = False
    if not group_start:
        raise ValueError("truncated DER object identifier")
    first = subidentifiers[0]
    if first < 40:
        values = [0, first, *subidentifiers[1:]]
    elif first < 80:
        values = [1, first - 40, *subidentifiers[1:]]
    else:
        values = [2, first - 80, *subidentifiers[1:]]
    return ".".join(map(str, values))


def algorithm_oid(item: Der) -> str:
    children = item.children()
    if item.tag != 0x30 or not children:
        raise ValueError("invalid AlgorithmIdentifier")
    return der_oid(children[0])


def der_time(item: Der) -> int:
    """Returns the Unix time of a DER UTCTime or GeneralizedTime in whole seconds of UTC."""
    pattern = _DER_TIMES.get(item.tag)
    match = pattern.fullmatch(item.value) if pattern else None
    if not match:
        raise ValueError("expected a DER UTCTime or GeneralizedTime in whole seconds of UTC")
    year = int(match[1])
    if item.tag == 0x17:
        # RFC 5280: UTCTime years 50 to 99 are 1950 to 1999, and 00 to 49 are 2000 to 2049.
        year += 1900 if year >= 50 else 2000
    moment = datetime.datetime.strptime("{:04d}{}".format(year, match[2].decode()), "%Y%m%d%H%M%S")
    return calendar.timegm(moment.timetuple())


def certificate_validity(certificate: bytes) -> tuple[int, int]:
    """Returns the notBefore and notAfter Unix times of a DER X.509 certificate."""
    tbs = der_read(certificate)[0].children()[0].children()
    if tbs and tbs[0].tag == 0xA0:
        tbs = tbs[1:]
    validity = tbs[3].children() if len(tbs) > 3 and tbs[3].tag == 0x30 else []
    if len(validity) != 2:
        raise ValueError("the certificate has no valid validity period")
    return der_time(validity[0]), der_time(validity[1])


def utc_time(seconds: int) -> str:
    """Returns Unix time seconds as YYYY-MM-DD hh:mm:ss in UTC."""
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def faketime_variables(signing_time: int) -> dict[str, str]:
    """Returns the variables with which libfaketime stops the wall clock of a program at signing_time, in Unix seconds.

    libfaketime reads FAKETIME in the local time zone, which TZ sets to UTC. Monotonic clocks keep running, so that
    timeouts still expire.
    """
    return {"FAKETIME": utc_time(signing_time), "FAKETIME_DONT_FAKE_MONOTONIC": "1", "TZ": "UTC0"}


def sbsign_command(signing_time: int | None, *arguments: str | os.PathLike[str]) -> list[str | os.PathLike[str]]:
    """Returns the command that runs the pinned systemd-sbsign with arguments in the Debian tools.

    systemd-sbsign signs with OpenSSL, which adds the current time as the signingTime attribute of the signature. With a
    signing_time in Unix seconds, libfaketime stops the clock of systemd-sbsign at that time, so that the signature is
    deterministic. The launcher runs tools with a fixed environment, so a shell in the tools root sets the variables.
    """
    if signing_time is None:
        return [SYSTEMD_SBSIGN, *arguments]
    variables = {"LD_PRELOAD": find_libfaketime(os.uname().machine), **faketime_variables(signing_time)}
    assignments = ["{}={}".format(name, value) for name, value in variables.items()]
    return ["/bin/sh", "-c", 'exec /usr/bin/env "$@"', "sh", *assignments, SYSTEMD_SBSIGN, *arguments]


def parse_signed_data(payload: bytes) -> list[Der]:
    """Returns the SignedData fields of a DER PKCS#7 ContentInfo."""
    outer, end = der_read(payload)
    outer_children = outer.children()
    if outer.tag != 0x30 or end != len(payload) or len(outer_children) != 2:
        raise ValueError("invalid Authenticode ContentInfo")
    if der_oid(outer_children[0]) != OID_SIGNED_DATA or outer_children[1].tag != 0xA0:
        raise ValueError("AuthentiCode is not PKCS7 SignedData")
    signed_wrapper = outer_children[1].children()
    if len(signed_wrapper) != 1 or signed_wrapper[0].tag != 0x30:
        raise ValueError("invalid SignedData wrapper")
    signed = signed_wrapper[0].children()
    if len(signed) < 4 or signed[1].tag != 0x31:
        raise ValueError("invalid SignedData fields")
    digest_algorithms = signed[1].children()
    if len(digest_algorithms) != 1 or algorithm_oid(digest_algorithms[0]) != OID_SHA256:
        raise ValueError("SignedData must declare exactly SHA-256")
    return signed


def _image_digest(content_info: Der) -> Der:
    """Returns the image digest DER item from the SpcIndirectDataContent in content_info."""
    content = content_info.children()
    if len(content) != 2 or der_oid(content[0]) != OID_SPC_INDIRECT_DATA or content[1].tag != 0xA0:
        raise ValueError("missing Authenticode SpcIndirectDataContent")
    indirect_wrappers = content[1].children()
    if len(indirect_wrappers) != 1 or indirect_wrappers[0].tag != 0x30:
        raise ValueError("invalid SpcIndirectDataContent")
    indirect = indirect_wrappers[0].children()
    if len(indirect) != 2:
        raise ValueError("invalid SpcIndirectDataContent fields")
    digest_info = indirect[1].children()
    if len(digest_info) != 2 or algorithm_oid(digest_info[0]) != OID_SHA256 or digest_info[1].tag != 0x04:
        raise ValueError("invalid Authenticode image digest")
    return digest_info[1]


def _check_signer_info(signer_infos: Der) -> None:
    signers = signer_infos.children()
    if signer_infos.tag != 0x31 or len(signers) != 1:
        raise ValueError("AuthentiCode must have exactly one SignerInfo")
    signer = signers[0].children()
    if len(signer) < 5:
        raise ValueError("invalid SignerInfo")
    if algorithm_oid(signer[2]) != OID_SHA256:
        raise ValueError("SignerInfo digest algorithm is not SHA-256")
    signature_index = 4 if signer[3].tag != 0xA0 else 5
    if signature_index >= len(signer) or algorithm_oid(signer[signature_index - 1]) not in OID_RSA:
        raise ValueError("unsupported SignerInfo signature algorithm")
    if signer[signature_index].tag != 0x04:
        raise ValueError("missing SignerInfo signature")


def authenticode_facts(payload: bytes) -> bytes:
    signed = parse_signed_data(payload)
    image_digest = _image_digest(signed[2])
    _check_signer_info(signed[-1])
    return image_digest.value


def _context(esp_path: str) -> str:
    return ESP_FILE_CONTEXT if esp_path else UKI_CONTEXT


def create_request(args: argparse.Namespace) -> None:
    if args.algorithm != ALGORITHM:
        raise ValueError("unsupported signing algorithm")
    if args.esp_path:
        esp_files.validate_esp_path(args.esp_path)
    parse_pe(Path(args.unsigned).read_bytes(), False)
    normalized_certificate = canonical_certificate(args.openssl, certificate_der(args.certificate))
    Path(args.certificate_output).write_bytes(normalized_certificate)
    document = {
        "certificate_sha256": hashlib.sha256(normalized_certificate).hexdigest(),
        "context": _context(args.esp_path),
        "esp_path": args.esp_path,
        "format_version": REQUEST_FORMAT,
        "signature_algorithm": ALGORITHM,
        "unsigned_sha256": file_hashing.sha256_file(args.unsigned),
    }
    write_json(args.output, document)
    Path(args.digest_output).write_text(request_digest(document) + "\n")


_REQUEST_FIELDS = {
    "certificate_sha256",
    "context",
    "esp_path",
    "format_version",
    "signature_algorithm",
    "unsigned_sha256",
}


def validate_request(request: object, recorded_request_digest: str) -> None:
    """Raises ValueError unless request is a signing request document whose canonical digest is recorded."""
    if not isinstance(request, dict) or set(request) != _REQUEST_FIELDS or request["format_version"] != REQUEST_FORMAT:
        raise ValueError("invalid signing request schema")
    if recorded_request_digest != request_digest(request):
        raise ValueError("signing request digest does not match request")
    if request["context"] != _context(request["esp_path"]) or request["signature_algorithm"] != ALGORITHM:
        raise ValueError("wrong signing context or algorithm")


def _load_request(args: argparse.Namespace) -> tuple[dict[str, str], str]:
    """Returns the signing request and its recorded digest after checking both against the unsigned binary."""
    request = json.loads(Path(args.request).read_text())
    recorded_request_digest = Path(args.request_digest).read_text().strip()
    validate_request(request, recorded_request_digest)
    if file_hashing.sha256_file(args.unsigned) != request["unsigned_sha256"]:
        raise ValueError("unsigned binary no longer matches its request")
    return request, recorded_request_digest


def verify_embedded_digest(unsigned_data: bytes, signed_data: bytes) -> bytes:
    """Returns the Authenticode payload of signed_data after checking it signs exactly unsigned_data."""
    payload = prove_equivalence(unsigned_data, signed_data)
    embedded_digest = authenticode_facts(payload)
    computed_digest = authenticode_hash(signed_data, parse_pe(signed_data, True))
    if embedded_digest != computed_digest:
        raise ValueError("embedded Authenticode digest does not match imported PE")
    return payload


def _select_signed(args: argparse.Namespace) -> tuple[str, bytes]:
    """Returns the signed candidate that signs the requested binary and its Authenticode payload.

    Production imports pass one candidate. An ephemeral test fixture signs several binaries with one key and passes
    all of them; the first candidate that is the requested binary plus a valid embedded signature is selected.
    """
    unsigned_data = Path(args.unsigned).read_bytes()
    errors = []
    for candidate in args.signed:
        signed_data = Path(candidate).read_bytes()
        try:
            return candidate, verify_embedded_digest(unsigned_data, signed_data)
        except ValueError as error:
            errors.append(str(error))
    if len(errors) == 1:
        raise ValueError(errors[0])
    raise ValueError("none of the {} signed binaries is the requested binary: {}".format(len(errors), errors))


def _verify_signer(args: argparse.Namespace, payload: bytes, expected_certificate: bytes) -> None:
    """Checks the PKCS#7 signature with OpenSSL and that its signer is the requested certificate."""
    Path(args.pkcs7).write_bytes(payload)
    Path(args.expected_pem).write_bytes(certificate_pem(expected_certificate))
    run_tool(
        args.openssl,
        "/usr/bin/openssl",
        "smime",
        "-verify",
        "-inform",
        "DER",
        "-in",
        Path(args.pkcs7),
        "-certfile",
        Path(args.expected_pem),
        "-nointern",
        "-noverify",
        "-signer",
        Path(args.verified_signer),
        "-out",
        Path(args.content),
    )
    verified_signer = canonical_certificate(args.openssl, certificate_der(args.verified_signer))
    if verified_signer != expected_certificate:
        raise ValueError("verified SignerInfo certificate does not match request")


def verify(args: argparse.Namespace) -> None:
    request, recorded_request_digest = _load_request(args)
    expected_certificate = canonical_certificate(args.openssl, certificate_der(args.certificate))
    fingerprint = hashlib.sha256(expected_certificate).hexdigest()
    if fingerprint != request["certificate_sha256"]:
        raise ValueError("signer certificate does not match request")
    signed, payload = _select_signed(args)
    _verify_signer(args, payload, expected_certificate)
    shutil.copyfile(signed, args.output)
    write_json(
        args.metadata,
        {
            "certificate_sha256": fingerprint,
            "esp_path": request["esp_path"],
            "format_version": SIGNED_FORMAT,
            "request_digest": recorded_request_digest,
            "signed_sha256": file_hashing.sha256_file(signed),
            "unsigned_sha256": request["unsigned_sha256"],
            "verification": "embedded-authenticode-sha256",
        },
    )


def extract(args: argparse.Namespace) -> None:
    """Copies one file from the EFI system partition of a release disk image."""
    esp_files.validate_esp_path(args.esp_path)
    scratch = Path(args.scratch)
    scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
    esp_image = scratch / "esp.img"
    try:
        esp_files.extract_esp(args.image, args.partition_metadata, esp_image)
        esp_files.extract_file(args.mtools, esp_image, args.esp_path, args.output)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    parse_pe(Path(args.output).read_bytes(), False)


def _sbsign(
    args: argparse.Namespace, key: Path, unsigned: str | Path, signed: str | Path, signing_time: int | None
) -> None:
    run_tool(
        args.sbsign,
        *sbsign_command(
            signing_time,
            "sign",
            "--private-key",
            key,
            "--certificate",
            Path(args.certificate),
            "--output",
            Path(signed),
            Path(unsigned),
        ),
    )


def _create_key_pair(openssl: str, key: Path, certificate: str | Path, common_name: str) -> None:
    run_tool(
        openssl, "/usr/bin/openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", key
    )
    run_tool(
        openssl,
        "/usr/bin/openssl",
        "req",
        "-new",
        "-x509",
        "-key",
        key,
        "-out",
        Path(certificate),
        "-days",
        "1",
        "-subj",
        "/CN=rules_mkosi ephemeral test {}/".format(common_name),
    )


def _detached_signed_data(openssl: str, scratch: Path, signer: tuple[Path, Path], payload: bytes) -> bytes:
    """Returns the DER PKCS#7 SignedData, without its ContentInfo, of a detached signature over payload."""
    source = scratch / "payload.bin"
    signature = scratch / "signature.der"
    source.write_bytes(payload)
    key, certificate = signer
    run_tool(
        openssl,
        "/usr/bin/openssl",
        "smime",
        "-sign",
        "-binary",
        "-noattr",
        "-md",
        "sha256",
        "-outform",
        "DER",
        "-signer",
        certificate,
        "-inkey",
        key,
        "-in",
        source,
        "-out",
        signature,
    )
    content_info, _ = der_read(signature.read_bytes())
    children = content_info.children()
    if len(children) != 2 or der_oid(children[0]) != OID_SIGNED_DATA:
        raise ValueError("OpenSSL did not produce PKCS#7 SignedData")
    return children[1].value


def _write_auto_enroll_keys(args: argparse.Namespace, scratch: Path, signers: Mapping[str, tuple[Path, Path]]) -> None:
    """Writes PK.auth (self-signed), KEK.auth (signed by PK) and db.auth (signed by KEK) to args.auto_enroll_dir."""
    owner = uuid.UUID("00000000-0000-4000-8000-000000000157")
    timestamp = efi_auth.efi_time(2026)
    output = Path(args.auto_enroll_dir)
    output.mkdir(parents=True, exist_ok=True)
    for name, signer in (("PK", "PK"), ("KEK", "PK"), ("db", "KEK")):
        data = efi_auth.signature_list(certificate_der(signers[name][1]), owner)
        payload = efi_auth.signed_payload(name, timestamp, data)
        signed_data = _detached_signed_data(args.openssl, scratch, signers[signer], payload)
        (output / (name + ".auth")).write_bytes(efi_auth.auth_file(timestamp, signed_data, data))


def ephemeral_fixture(args: argparse.Namespace) -> None:
    """Signs binaries with a new db key; with --auto-enroll-dir, also writes auto-enrollment files for new PK and KEK.

    Every private key stays in the scratch directory, which is overwritten and removed before returning.
    """
    scratch = Path(args.scratch)
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(mode=0o700)
    signers = {"db": (scratch / "db-private-key.pem", Path(args.certificate))}
    if args.auto_enroll_dir:
        signers["PK"] = (scratch / "pk-private-key.pem", scratch / "pk.pem")
        signers["KEK"] = (scratch / "kek-private-key.pem", scratch / "kek.pem")
    try:
        for name, (key, certificate) in signers.items():
            _create_key_pair(args.openssl, key, certificate, name)
        # Like a release signer, sign at a fixed time inside the certificate's validity.
        signing_time = certificate_validity(certificate_der(args.certificate))[0]
        for index, (unsigned, signed) in enumerate(args.sign):
            # Sandboxed inputs are symlinks that the tools namespace cannot follow.
            copy = scratch / "unsigned-{}.efi".format(index)
            shutil.copyfile(unsigned, copy)
            _sbsign(args, signers["db"][0], copy, signed, signing_time)
            copy.unlink()
        if args.auto_enroll_dir:
            _write_auto_enroll_keys(args, scratch, signers)
    finally:
        for key, _ in signers.values():
            if key.exists():
                key.write_bytes(b"\0" * key.stat().st_size)
        shutil.rmtree(scratch, ignore_errors=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    request = commands.add_parser("request")
    for name in ("openssl", "unsigned", "certificate", "certificate-output", "algorithm", "output", "digest-output"):
        request.add_argument("--" + name, required=True)
    request.add_argument("--esp-path", default="")
    request.set_defaults(function=create_request)
    verify_parser = commands.add_parser("verify")
    for name in (
        "openssl",
        "request",
        "request-digest",
        "unsigned",
        "certificate",
        "expected-pem",
        "pkcs7",
        "content",
        "verified-signer",
        "output",
        "metadata",
    ):
        verify_parser.add_argument("--" + name, required=True)
    verify_parser.add_argument("--signed", action="append", required=True)
    verify_parser.set_defaults(function=verify)
    extract_parser = commands.add_parser("extract")
    for name in ("mtools", "image", "partition-metadata", "esp-path", "scratch", "output"):
        extract_parser.add_argument("--" + name, required=True)
    extract_parser.set_defaults(function=extract)
    fixture = commands.add_parser("ephemeral-fixture")
    for name in ("openssl", "sbsign", "certificate", "scratch"):
        fixture.add_argument("--" + name, required=True)
    fixture.add_argument("--auto-enroll-dir")
    fixture.add_argument("--sign", nargs=2, action="append", required=True, metavar=("UNSIGNED", "SIGNED"))
    fixture.set_defaults(function=ephemeral_fixture)
    return parser


def report_errors(function: Callable[[argparse.Namespace], None], args: argparse.Namespace) -> None:
    """Calls function(args) and turns an invalid input or a failed tool into a SECURE_BOOT_INVALID exit."""
    try:
        function(args)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, json.JSONDecodeError) as error:
        detail = getattr(error, "stderr", None)
        if isinstance(detail, bytes):
            detail = detail.decode(errors="replace")
        raise SystemExit("SECURE_BOOT_INVALID: {}".format(detail or error)) from error


def main() -> None:
    args = _parser().parse_args()
    report_errors(args.function, args)


if __name__ == "__main__":
    main()
