"""Checks that the mkosi internals that release mode patches are the ones that the patches were written for.

mkosi has no supported options for the release constraints in release_patches.py, so release mode replaces mkosi
functions in-process. Each supported mkosi version pins the source of every patched internal, the callers through
which a patch takes effect, and the helpers and fields that the replacements use. A different mkosi then fails the
release build with a list of the changed internals and what to re-verify for each, instead of silently building a
different image. docs/mkosi-internals.md explains each patch and the upgrade procedure.
"""

import dataclasses
import dis
import hashlib
import importlib
import inspect
import re
from collections.abc import Iterable
from dataclasses import dataclass
from types import CodeType
from typing import Any, TypeAlias

# Upstream mkosi is not installed for mypy (see mypy.ini), so the release mode modules annotate its objects with these
# aliases of Any: MkosiConfig for a parsed image configuration, MkosiObject for any other mkosi value.
MkosiConfig: TypeAlias = Any
MkosiObject: TypeAlias = Any

_REVIEW = (
    "Follow docs/mkosi-internals.md#upgrading-mkosi: review each changed internal listed above against its upstream "
    "diff and adapt its patch in mkosi/private/mkosi_runner/release_patches.py, then record the reviewed fingerprints "
    "in the contract of this mkosi version in mkosi/private/mkosi_runner/mkosi_contract.py."
)


@dataclass(frozen=True)
class Patched:
    """An mkosi internal that release mode replaces or wraps, or whose use of a wrapped internal a patch relies on.

    Attributes:
        name: "module:qualified.name" of the internal.
        patch: The release_patches.py function that replaces or wraps it.
        sha256: SHA-256 of the internal's source in the reviewed mkosi version.
        recheck: What the patch assumes about the internal, completing "Re-verify that ...", to check when it changes.
        callers: "module:qualified.name" of functions that must read the patched name from their module at call
            time, so that the patch takes effect.
    """

    name: str
    patch: str
    sha256: str
    recheck: str
    callers: tuple[str, ...] = ()


@dataclass(frozen=True)
class Contract:
    """The mkosi internals that release mode depends on in one mkosi version.

    Attributes:
        patched: The internals that release mode replaces or wraps.
        inherited: ("module:Class", attribute) pairs that must not override a patched base class attribute.
        signatures: Parameters, as "module:qualified.name" to parameter list, of the mkosi helpers that the
            replacements call.
        fields: Dataclass fields, as "module:Class" to field names, that the replacements and validation read.
    """

    patched: tuple[Patched, ...]
    inherited: tuple[tuple[str, str], ...]
    signatures: dict[str, str]
    fields: dict[str, tuple[str, ...]]


CONTRACTS = {
    "27.1": Contract(
        patched=(
            Patched(
                "mkosi.installer:PackageManager.mounts",
                "_patch_mounts",
                "6b90b94985733b28e30f66cd839fe92e0e6f28b87ed29bb152e65cc5ce5bf7bd",
                "it still binds Context.repository read-write at /repository, which the patch makes read-only",
            ),
            Patched(
                "mkosi.context:Context.__init__",
                "_patch_context_repository",
                "3a8b4a2472bb5c930e7ab43590effa2b206a6e970fb9e77bc1ec3d80e4c95512",
                (
                    "it reads Context.repository only to create the workspace repository directory, and caches no "
                    "path derived from it, because the patch switches the property to the mirror only after it returns"
                ),
            ),
            Patched(
                "mkosi.context:Context.repository",
                "_patch_context_repository",
                "5828c766cc7063ff43957c152a97cc05a1cf91ff386bd9bd4af44c2a8120f7bc",
                "it is still the host side of the /repository mount, to which the Debian bootstrap also maps deb paths",
            ),
            Patched(
                "mkosi.config:parse_config",
                "_FirstConfiguration.parse_config",
                "8f949208698e7047d38a27eb1b07e6560994d7483743522f93411f97c90e0171",
                "it still returns (args, tools, images) and its callers pass resources= by keyword",
                callers=("mkosi.__main__:main",),
            ),
            Patched(
                "mkosi.config:parse_ini",
                "_ConfigurationValidator.parse_ini",
                "8a0f255f47432ec48b271a7df1b4021bf5e2a1e85270f8525ae1c9abe43c5375",
                "it still yields (section, setting, value) for every setting, including [Match] sections",
                callers=(
                    "mkosi.config:ParseContext.match_config",
                    "mkosi.config:ParseContext.parse_config_one",
                    "mkosi.config:make_simple_config_parser",
                ),
            ),
            Patched(
                "mkosi.config:make_simple_config_parser",
                "_ConfigurationValidator.parse_ini",
                "2403cd0e1ef0460fa106f6650f000a8033567f4fbbaf6840a01ce31bbf78f24a",
                (
                    'it still reads each UKI profile file with parse_ini(path, only_sections=["UKIProfile"]) while '
                    "mkosi parses the configuration, and reads SignExpectedPcr= only from that section"
                ),
            ),
            Patched(
                "mkosi.distribution.debian:install_apt_sources",
                "_remove_apt_sources",
                "f180a8169774fc63a5db16397030ff849244b51f1bfd9d3339727488f5e0253f",
                "it is still the only function that writes APT sources into the image",
                callers=("mkosi.distribution.debian:Installer.install_packages",),
            ),
            Patched(
                "mkosi:install_sandbox_trees",
                "_install_sandbox_trees",
                "cf203faf5bd9cbb4939115a61590c46521472e41bb2b66f671b8d1177bb2b5e7",
                "the replacement still mirrors it, except that it copies no host passwd, group or resolver files",
                callers=("mkosi:run_sync_scripts", "mkosi:build_image", "mkosi:sync_repository_metadata"),
            ),
            Patched(
                "mkosi:make_tar",
                "deterministic_make_tar",
                "939b475f25dcea19491ee4925fa93af5c487b0e1a7c0b59fcde5c44764237ab2",
                "the replacement passes the same tar options, apart from adding --sort=name and omitting --sparse",
                callers=("mkosi:build_image",),
            ),
            Patched(
                "mkosi.manifest:Manifest.record_deb_packages",
                "include_base_packages_in_manifest",
                "39dadbf7082a59af18a2c3ee67059e5b648414f0bc38a3b9695e81822cbc14ea",
                "it still omits base tree packages only by comparing their install time with _init_timestamp",
            ),
            Patched(
                "mkosi:filter_devicetrees",
                "require_selected_devicetrees",
                "605ef90e7b6a4de785863754af0c897ebc7c9beea7897a3c1f0b0bdc61ff315f",
                (
                    "it still returns the sorted .dtb files that the Devicetrees= globs select below the kernel's "
                    "device tree directories, with the last matching glob winning, and only warns when none is selected"
                ),
                callers=("mkosi:build_uki", "mkosi:install_type1"),
            ),
            Patched(
                "mkosi:build_uki",
                "require_selected_devicetrees",
                "f099cb2b6f99dc6a8ac118600bb265f8926989020b0f99d51bca337d8a1396b2",
                (
                    "it still reads each device tree that filter_devicetrees returns at context.root / path and binds "
                    "it into the ukify sandbox, so that an absolute path outside the image tree is read as it is"
                ),
            ),
        ),
        inherited=(("mkosi.installer.apt:Apt", "mounts"),),
        signatures={
            "mkosi:copy_tree": "src, dst, *, preserve=, dereference=, use_subvolumes=, sandbox=",
            "mkosi:complete_step": "text, text2=",
            "mkosi:install_tree": "config, src, dst, *, target=, preserve=",
            "mkosi.archive:tar_exclude_apivfs_tmp": "",
            "mkosi.log:complete_step": "text, text2=",
            "mkosi.run:finalize_passwd_symlinks": "root",
            "mkosi.run:nosandbox": "*, options=",
            "mkosi.run:run": (
                "cmdline, check=, stdin=, stdout=, stderr=, input=, env=, log=, success_exit_status=, setup=, "
                "sandbox=, cwd="
            ),
            "mkosi.run:workdir": "path, sandbox=",
            "mkosi.config:Config.tools": "self",
            "mkosi.config:Config.sandbox": (
                "self, *, network=, devices=, relaxed=, tools=, scripts=, overlay=, options="
            ),
        },
        fields={
            "mkosi.config:Config": (
                "architecture",
                "devicetrees",
                "image",
                "release",
                "repositories",
                "sandbox_trees",
                "sign_expected_pcr",
                "proxy_peer_certificate",
                "proxy_client_certificate",
                "proxy_client_key",
            ),
            "mkosi.manifest:Manifest": ("_init_timestamp",),
        },
    ),
}


def mkosi_version() -> str:
    """Returns the version of the importable mkosi."""
    from mkosi.sandbox import __version__

    return __version__


def violations(version: str | None = None, contract: Contract | None = None) -> list[str]:
    """Returns descriptions of the differences between the importable mkosi and the contract of its version."""
    version = mkosi_version() if version is None else version
    found: list[str] = []
    if contract is None:
        if version in CONTRACTS:
            contract = CONTRACTS[version]
        else:
            found.append(
                "mkosi {} is not supported by release mode; supported mkosi versions: {}".format(
                    version, ", ".join(sorted(CONTRACTS, key=_version_key))
                )
            )
            if not CONTRACTS:
                return found
            # Comparing with the newest reviewed contract lists what changed, which is where an upgrade starts.
            newest = max(CONTRACTS, key=_version_key)
            found.append("compared with the mkosi {} contract:".format(newest))
            contract = CONTRACTS[newest]
    for patched in contract.patched:
        found.extend(_patched_violations(patched))
    for owner, attribute in contract.inherited:
        found.extend(_inherited_violations(owner, attribute))
    for name, expected in contract.signatures.items():
        found.extend(_signature_violations(name, expected))
    for owner, names in contract.fields.items():
        found.extend(_field_violations(owner, names))
    return found


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(number) for number in re.findall(r"\d+", version))


def verify() -> None:
    """Fails the release build loudly if the importable mkosi differs from the contract of its version."""
    found = violations()
    if found:
        raise SystemExit(
            "mkosi {} internals that rules_mkosi release mode patches differ from the reviewed ones:\n{}\n{}".format(
                mkosi_version(), "\n".join("  - " + violation for violation in found), _REVIEW
            )
        )


def upstream_mkosi() -> MkosiObject:
    """Returns upstream mkosi's top-level package, which mypy resolves to this repository's mkosi/ directory instead."""
    return importlib.import_module("mkosi")


def resolve(name: str) -> MkosiObject:
    """Returns the object named "module:qualified.name", without binding class attributes, or raises LookupError."""
    module_name, _, qualified = name.partition(":")
    try:
        value: MkosiObject = importlib.import_module(module_name)
    except ImportError as error:
        raise LookupError(name) from error
    for part in qualified.split("."):
        namespace = vars(value) if isinstance(value, type) else None
        if namespace is not None and part in namespace:
            value = namespace[part]
        elif hasattr(value, part):
            value = getattr(value, part)
        else:
            raise LookupError(name)
    return value


def source_sha256(value: MkosiObject) -> str:
    """Returns the SHA-256 of the source of a function, method, classmethod, or property."""
    return hashlib.sha256(inspect.getsource(_function(value)).encode()).hexdigest()


_PARAMETER_PREFIXES: dict[object, str] = {inspect.Parameter.VAR_POSITIONAL: "*", inspect.Parameter.VAR_KEYWORD: "**"}


def parameters(value: MkosiObject) -> str:
    """Returns the parameter names and kinds of a callable, without annotations or default values."""
    signature = inspect.signature(inspect.unwrap(_function(value)))
    described = []
    keyword_only = False
    for parameter in signature.parameters.values():
        if parameter.kind is parameter.KEYWORD_ONLY and not keyword_only:
            described.append("*")
            keyword_only = True
        prefix = _PARAMETER_PREFIXES.get(parameter.kind, "")
        default = "=" if parameter.default is not parameter.empty else ""
        keyword_only = keyword_only or parameter.kind is parameter.VAR_POSITIONAL
        described.append(prefix + parameter.name + default)
    return ", ".join(described)


def _function(value: MkosiObject) -> MkosiObject:
    if isinstance(value, (classmethod, staticmethod)):
        return value.__func__
    if isinstance(value, property):
        return value.fget
    return value


def _patched_violations(patched: Patched) -> list[str]:
    try:
        value = resolve(patched.name)
    except LookupError:
        return [
            "{} no longer exists; {} cannot patch it. Re-verify that {}".format(
                patched.name, patched.patch, patched.recheck
            )
        ]
    found: list[str] = []
    actual = source_sha256(value)
    if actual != patched.sha256:
        found.append(
            "{} changed (source sha256 {}); {} replaces or wraps it. Re-verify that {}".format(
                patched.name, actual, patched.patch, patched.recheck
            )
        )
    attribute = patched.name.rpartition(".")[2].rpartition(":")[2]
    for caller in patched.callers:
        found.extend(_caller_violations(caller, attribute, patched))
    return found


def _caller_violations(caller: str, attribute: str, patched: Patched) -> list[str]:
    try:
        function = inspect.unwrap(_function(resolve(caller)))
    except LookupError:
        return ["{} no longer exists; {} relies on it to call {}".format(caller, patched.patch, patched.name)]
    if attribute not in _global_names(function.__code__):
        return [
            "{} no longer reads {} from its module; {} would not take effect".format(caller, attribute, patched.patch)
        ]
    return []


# Instructions that read a name from the module globals; co_names also lists attribute and imported names.
_GLOBAL_LOADS = frozenset(("LOAD_GLOBAL", "LOAD_NAME", "LOAD_FROM_DICT_OR_GLOBALS"))


def _global_names(code: CodeType) -> set[str]:
    """Returns the names that code, including its nested functions, reads from its module's globals."""
    names = {instruction.argval for instruction in dis.get_instructions(code) if instruction.opname in _GLOBAL_LOADS}
    for constant in code.co_consts:
        if inspect.iscode(constant):
            names |= _global_names(constant)
    return names


def _inherited_violations(owner: str, attribute: str) -> list[str]:
    try:
        cls = resolve(owner)
    except LookupError:
        return ["{} no longer exists".format(owner)]
    if attribute in vars(cls):
        return ["{} now overrides {}, which release mode patches in its base class".format(owner, attribute)]
    return []


def _signature_violations(name: str, expected: str) -> list[str]:
    try:
        actual = parameters(resolve(name))
    except LookupError:
        return ["{} no longer exists; release mode calls it".format(name)]
    if actual != expected:
        return ["{} parameters changed from ({}) to ({}); release mode calls it".format(name, expected, actual)]
    return []


def _field_violations(owner: str, names: Iterable[str]) -> list[str]:
    try:
        cls = resolve(owner)
    except LookupError:
        return ["{} no longer exists".format(owner)]
    fields = {field.name for field in dataclasses.fields(cls)}
    return ["{} has no field {}; release mode reads it".format(owner, name) for name in names if name not in fields]
