"""Offline Authenticode Secure Boot rules."""

load("//mkosi/private:installer_addon.bzl", "InstallerAddonInfo")
load("//mkosi/private:mkosi_action.bzl", "mkosi_execution_requirements")
load("//mkosi/private:mkosi_image.bzl", "MkosiImageInfo")
load("//mkosi/private:python_action.bzl", "MKOSI_TOOLCHAIN_TYPE", "run_python")

SecureBootSigningRequestInfo = provider(
    doc = "Typed immutable request for an external Secure Boot signer.",
    fields = {
        "certificate": "Expected public signer certificate.",
        "certificate_source": """The certificate file given to the request, which version_signing_certificates
of an image deriving its version must declare, or a private marker for a secure_boot_ephemeral_test_fixture.""",
        "esp_path": "ESP path of the requested binary, or the empty string for the image's UKI.",
        "format_version": "Request schema, mkosi-secure-boot-signing-request-v3.",
        "request": "Canonical JSON request.",
        "request_digest": "Canonical request SHA-256.",
        "signature_algorithm": "Required embedded Authenticode algorithm.",
        "unsigned_binary": "Exact unsigned PE/COFF binary bound by the request.",
    },
)

SecureBootSignedBinaryInfo = provider(
    doc = "Authenticode-verified, firmware-consumable PE/COFF binary: a UKI or a boot binary from an image's ESP.",
    fields = {
        "certificate": "DER certificate that signed the binary.",
        "certificate_source": """The certificate file given to secure_boot_signing_request, which
version_signing_certificates of an image deriving its version must declare, or a private marker for a
secure_boot_ephemeral_test_fixture.""",
        "esp_path": "ESP path of the binary, or the empty string for a UKI.",
        "format_version": "Provider schema, mkosi-secure-boot-signed-binary-v3.",
        "request": "Verified request.",
        "signed_binary": "Verified signed PE/COFF binary.",
        "verification_metadata": "Verification and equivalence metadata.",
    },
)

# Only secure_boot_ephemeral_test_fixture returns this provider, and only it sets _EPHEMERAL_CERTIFICATE as a
# certificate_source. Their throwaway keys change with every build, so a derived version cannot cover them.
_EphemeralFixtureMarkerInfo = provider(doc = "Marks outputs of secure_boot_ephemeral_test_fixture.", fields = [])

_EPHEMERAL_CERTIFICATE = _EphemeralFixtureMarkerInfo()

# Only secure_boot_signed_image returns this provider. Its MkosiImageInfo is that of the image it signs, so rules that
# ship a disk image use the marker to tell the signed variant, whose signing material the rule already checked against
# the image's declarations, from the unsigned image.
SecureBootSignedImageMarkerInfo = provider(
    doc = "Marks the MkosiImageInfo of a secure_boot_signed_image.",
    fields = {"uki_certificate_source": "certificate_source of the signed UKI's SecureBootSignedBinaryInfo."},
)

SecureBootEphemeralTestFixtureInfo = provider(
    doc = "Public outputs from one action-private ephemeral signing operation.",
    fields = {
        "auto_enroll_keys": "PK.auth (self-signed), KEK.auth (signed by PK) and db.auth (signed by KEK) of the keys.",
        "certificate": "Ephemeral public certificate.",
        "execution_requirements": "No-remote, no-cache action policy.",
        "signed_binaries": "Authenticode-signed test binaries, one per requested UKI and ESP file.",
    },
)

# Ephemeral test fixtures run on the local machine, sandboxed where the strategy allows, and their outputs are never
# cached.
EPHEMERAL_EXECUTION_REQUIREMENTS = {
    "no-cache": "1",
    "no-remote": "1",
    "no-remote-cache": "1",
    "no-remote-exec": "1",
}

def _run(ctx, args, inputs, outputs, mnemonic, **kwargs):
    run_python(
        ctx,
        arguments = [args],
        inputs = [
            ctx.file._tool,
            ctx.file._efi_auth,
            ctx.file._esp_files,
            ctx.file._file_hashing,
            ctx.file._gpt_partitions,
            ctx.file._launcher_tool,
            ctx.file._sibling_loader,
        ] + inputs,
        outputs = outputs,
        mnemonic = mnemonic,
        tools = [ctx.attr._debian_tools[DefaultInfo].files_to_run],
        # Without a sandbox, loading the helper modules must not write a __pycache__ into the sources.
        env = {"PYTHONDONTWRITEBYTECODE": "1"},
        **kwargs
    )

def _extract_esp_file(ctx, image, esp_path, output):
    """Registers the action that copies esp_path from the ESP of image to output.

    Args:
      ctx: Rule context with _TOOL_ATTRS.
      image: MkosiImageInfo of a UEFI release image.
      esp_path: Validated relative path of a PE/COFF file on the ESP.
      output: Declared output File.
    """
    if image.partition_metadata == None:
        fail("image must be a release image with partition metadata to read files from its ESP")
    args = ctx.actions.args()
    args.add(ctx.file._tool.path)
    args.add("extract")
    args.add("--mtools", ctx.executable._debian_tools.path)
    args.add("--image", image.raw_image.path)
    args.add("--partition-metadata", image.partition_metadata.path)
    args.add("--esp-path", esp_path)
    args.add("--scratch", output.path + ".scratch")
    args.add("--output", output.path)
    _run(
        ctx,
        args,
        [image.raw_image, image.partition_metadata],
        [output],
        "SecureBootExtractEspFile",
        execution_requirements = mkosi_execution_requirements(True, offline = True),
        progress_message = "Extracting %s from the ESP of %%{label}" % esp_path,
    )

_ESP_PATH_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._+-"

def _validate_esp_path(esp_path):
    for component in esp_path.split("/"):
        if not component or not component[0].isalnum() or component.strip(_ESP_PATH_CHARACTERS):
            fail(
                ("esp_path %r must be a relative path whose components start with a letter or digit and contain " +
                 "only letters, digits, '.', '_', '+' and '-'") % esp_path,
            )

def _unsigned_binary(ctx, image, esp_path, name):
    """Returns the image's UKI for an empty esp_path, or a new action's copy of the ESP file."""
    if not esp_path:
        if image.uki == None:
            fail("image must provide an unsigned UKI")
        return image.uki
    _validate_esp_path(esp_path)
    output = ctx.actions.declare_file(name)
    _extract_esp_file(ctx, image, esp_path, output)
    return output

def _certificate_file(target):
    """Returns the certificate file of the attribute, or the certificate of a test fixture."""
    if SecureBootEphemeralTestFixtureInfo in target:
        return target[SecureBootEphemeralTestFixtureInfo].certificate
    files = target.files.to_list()
    if len(files) != 1:
        fail("certificate must provide one File or SecureBootEphemeralTestFixtureInfo")
    return files[0]

def _signed_candidates(target):
    """Returns the signed binary of the attribute, or every binary that a test fixture signed."""
    if SecureBootEphemeralTestFixtureInfo in target:
        return target[SecureBootEphemeralTestFixtureInfo].signed_binaries
    files = target.files.to_list()
    if len(files) != 1:
        fail("signed_binary must provide one File or SecureBootEphemeralTestFixtureInfo")
    return files

def _requested_binary(ctx):
    """Returns the unsigned binary that the request names and its ESP path: an installer_addon or an image's binary."""
    if InstallerAddonInfo in ctx.attr.image:
        addon = ctx.attr.image[InstallerAddonInfo]
        if ctx.attr.esp_path:
            fail("esp_path must be empty for an installer_addon, which is always signed for %s" % addon.esp_path)
        return addon.unsigned_binary, addon.esp_path
    image = ctx.attr.image[MkosiImageInfo]
    return _unsigned_binary(ctx, image, ctx.attr.esp_path, ctx.label.name + ".unsigned.efi"), ctx.attr.esp_path

def _request_impl(ctx):
    unsigned, esp_path = _requested_binary(ctx)
    certificate = _certificate_file(ctx.attr.certificate)
    normalized_certificate = ctx.actions.declare_file(ctx.label.name + ".certificate.der")
    request = ctx.actions.declare_file(ctx.label.name + ".secure-boot-request.json")
    request_digest = ctx.actions.declare_file(ctx.label.name + ".secure-boot-request.sha256")
    args = ctx.actions.args()
    args.add(ctx.file._tool.path)
    args.add("request")
    args.add("--openssl", ctx.executable._debian_tools.path)
    args.add("--unsigned", unsigned.path)
    args.add("--esp-path", esp_path)
    args.add("--certificate", certificate.path)
    args.add("--certificate-output", normalized_certificate.path)
    args.add("--algorithm", ctx.attr.signature_algorithm)
    args.add("--output", request.path)
    args.add("--digest-output", request_digest.path)
    _run(ctx, args, [unsigned, certificate], [request, request_digest, normalized_certificate], "SecureBootSigningRequest")
    return [
        DefaultInfo(files = depset([request, request_digest, unsigned, normalized_certificate])),
        SecureBootSigningRequestInfo(
            certificate = normalized_certificate,
            certificate_source = _EPHEMERAL_CERTIFICATE if _EphemeralFixtureMarkerInfo in ctx.attr.certificate else certificate,
            esp_path = esp_path,
            format_version = "mkosi-secure-boot-signing-request-v3",
            request = request,
            request_digest = request_digest,
            signature_algorithm = ctx.attr.signature_algorithm,
            unsigned_binary = unsigned,
        ),
    ]

# Private attributes of every rule that runs secure_boot.py.
_TOOL_ATTRS = {
    "_debian_tools": attr.label(default = "//mkosi/debian:launcher", executable = True, cfg = "exec"),
    "_efi_auth": attr.label(default = "//mkosi/private:efi_auth.py", allow_single_file = True, cfg = "exec"),
    "_esp_files": attr.label(default = "//mkosi/private:esp_files.py", allow_single_file = True, cfg = "exec"),
    "_file_hashing": attr.label(default = "//mkosi/private:file_hashing.py", allow_single_file = True, cfg = "exec"),
    "_gpt_partitions": attr.label(
        default = "//mkosi/private:gpt_partitions.py",
        allow_single_file = True,
        cfg = "exec",
    ),
    "_launcher_tool": attr.label(
        default = "//mkosi/private:launcher_tool.py",
        allow_single_file = True,
        cfg = "exec",
    ),
    "_sibling_loader": attr.label(
        default = "//mkosi/private:sibling_loader.py",
        allow_single_file = True,
        cfg = "exec",
    ),
    "_tool": attr.label(default = "//mkosi/private:secure_boot.py", allow_single_file = True, cfg = "exec"),
}

secure_boot_signing_request = rule(
    implementation = _request_impl,
    attrs = dict({
        "certificate": attr.label(
            mandatory = True,
            allow_files = True,
            doc = "Expected signer certificate: a single file or a secure_boot_ephemeral_test_fixture.",
        ),
        "esp_path": attr.string(
            doc = """Path of the PE/COFF binary to sign on the image's ESP, such as EFI/systemd/systemd-bootx64.efi.

Empty, the default, requests the image's unsigned UKI. Any other value requires a release image, whose ESP the request
reads the binary from.""",
        ),
        "image": attr.label(
            mandatory = True,
            providers = [[MkosiImageInfo], [InstallerAddonInfo]],
            doc = """UEFI release mkosi_image with an unsigned UKI, or an installer_addon, whose request has the ESP path
of the addon on an installation medium and needs an empty esp_path.""",
        ),
        "signature_algorithm": attr.string(
            default = "authenticode-sha256",
            values = ["authenticode-sha256"],
            doc = "Required embedded signature algorithm.",
        ),
    }, **_TOOL_ATTRS),
    doc = """Creates a request for an external signer to sign one PE/COFF binary of an image with the expected
certificate: the image's unsigned UKI, or a boot binary on its ESP such as systemd-boot.""",
    toolchains = [MKOSI_TOOLCHAIN_TYPE],
)

def _verify_arguments(ctx, request, candidates, outputs):
    """Returns the arguments of secure_boot.py verify, which writes outputs keyed by their option."""
    args = ctx.actions.args()
    args.add(ctx.file._tool.path)
    args.add("verify")
    args.add("--openssl", ctx.executable._debian_tools.path)
    args.add("--request", request.request.path)
    args.add("--request-digest", request.request_digest.path)
    args.add("--unsigned", request.unsigned_binary.path)
    args.add_all(candidates, before_each = "--signed")
    args.add("--certificate", request.certificate.path)
    for option, file in outputs.items():
        args.add(option, file.path)
    return args

def _import_impl(ctx):
    request = ctx.attr.request[SecureBootSigningRequestInfo]
    candidates = _signed_candidates(ctx.attr.signed_binary)
    outputs = {
        option: ctx.actions.declare_file(ctx.label.name + suffix)
        for option, suffix in (
            ("--output", ".signed.efi"),
            ("--metadata", ".secure-boot-verification.json"),
            ("--pkcs7", ".authenticode.der"),
            ("--content", ".authenticode-content"),
            ("--verified-signer", ".verified-signer.pem"),
            ("--expected-pem", ".expected-certificate.pem"),
        )
    }
    output = outputs["--output"]
    metadata = outputs["--metadata"]
    _run(
        ctx,
        _verify_arguments(ctx, request, candidates, outputs),
        [request.request, request.request_digest, request.unsigned_binary, request.certificate] + candidates,
        outputs.values(),
        "SecureBootImportAuthenticode",
    )
    return [
        DefaultInfo(files = depset([output, metadata])),
        SecureBootSignedBinaryInfo(
            certificate = request.certificate,
            certificate_source = request.certificate_source,
            esp_path = request.esp_path,
            format_version = "mkosi-secure-boot-signed-binary-v3",
            request = request.request,
            signed_binary = output,
            verification_metadata = metadata,
        ),
    ]

secure_boot_import_response = rule(
    implementation = _import_impl,
    attrs = dict({
        "request": attr.label(
            mandatory = True,
            providers = [SecureBootSigningRequestInfo],
            doc = "The secure_boot_signing_request that the signer answered.",
        ),
        "signed_binary": attr.label(
            mandatory = True,
            allow_files = True,
            doc = "The signed binary: a single file or a secure_boot_ephemeral_test_fixture.",
        ),
    }, **_TOOL_ATTRS),
    doc = """Imports an externally signed UKI or ESP boot binary.

The import fails unless the binary embeds an Authenticode signature by the requested certificate and is otherwise
equivalent to the requested unsigned binary.""",
    toolchains = [MKOSI_TOOLCHAIN_TYPE],
)

SIGNING_MANIFEST_FORMAT = "mkosi-secure-boot-signing-manifest-v1"

def _validate_signed_name(label, signed_name):
    if not signed_name or not signed_name[0].isalnum() or signed_name.strip(_ESP_PATH_CHARACTERS):
        fail(
            ("signed file name %r of %s must start with a letter or digit and contain only letters, digits, '.', " +
             "'_', '+' and '-'") % (signed_name, label),
        )

def _manifest_entry(label, request, signed_name):
    """Returns the manifest entry of one request: the exec paths of its files and the signed file name."""
    return {
        "certificate": request.certificate.path,
        "context": "uefi-secure-boot-esp-file" if request.esp_path else "uefi-secure-boot-uki",
        "esp_path": request.esp_path,
        "label": str(label),
        "request": request.request.path,
        "request_digest": request.request_digest.path,
        "signed_name": signed_name,
        "unsigned_binary": request.unsigned_binary.path,
    }

def _manifest_impl(ctx):
    entries = []
    files = []
    owners = {}
    for target, signed_name in ctx.attr.requests.items():
        _validate_signed_name(target.label, signed_name)
        if signed_name in owners:
            fail("requests %s and %s have the same signed file name %r" % (owners[signed_name], target.label, signed_name))
        owners[signed_name] = target.label
        request = target[SecureBootSigningRequestInfo]
        entries.append(_manifest_entry(target.label, request, signed_name))
        files += [request.request, request.request_digest, request.unsigned_binary, request.certificate]
    manifest = ctx.actions.declare_file(ctx.label.name + ".secure-boot-signing-manifest.json")
    document = {
        "format_version": SIGNING_MANIFEST_FORMAT,
        "requests": sorted(entries, key = lambda entry: entry["signed_name"]),
    }
    ctx.actions.write(manifest, json.encode_indent(document, indent = "  ") + "\n")
    return [DefaultInfo(files = depset([manifest] + files))]

secure_boot_signing_manifest = rule(
    implementation = _manifest_impl,
    attrs = {
        "requests": attr.label_keyed_string_dict(
            mandatory = True,
            allow_empty = False,
            providers = [SecureBootSigningRequestInfo],
            doc = """secure_boot_signing_request targets, each mapped to the file name of its signed binary, such as
`{":os_signing_request": "os.efi"}`.

A name starts with a letter or digit and contains only letters, digits, '.', '_', '+' and '-'; names must be distinct.""",
        ),
    },
    doc = """Lists signing requests for an external signer that needs no knowledge of Bazel providers.

Outputs `<name>.secure-boot-signing-manifest.json` (`mkosi-secure-boot-signing-manifest-v1`) together with every file
that it names, so `bazel build` materializes them. Each entry of its `requests` array, sorted by `signed_name`, holds the
execution-root-relative paths of the `request` JSON, its `request_digest`, the `unsigned_binary` and the normalized DER
`certificate`, the request's `esp_path` and `context`, the request's `label`, and `signed_name`, the file name under
which the signer returns the signed binary. `@rules_mkosi//mkosi:secure_boot_signer` signs every entry of a manifest.""",
)

def _fixture_binaries(ctx):
    """Returns the unsigned UKIs and ESP files of the fixture's images, extracting the ESP files."""
    unsigned = []
    for index, target in enumerate(ctx.attr.images):
        if InstallerAddonInfo in target:
            unsigned.append(target[InstallerAddonInfo].unsigned_binary)
            continue
        image = target[MkosiImageInfo]
        unsigned.append(_unsigned_binary(ctx, image, "", None))
        for path_index, esp_path in enumerate(ctx.attr.esp_paths):
            name = "%s.unsigned/%d/%d.efi" % (ctx.label.name, index, path_index)
            unsigned.append(_unsigned_binary(ctx, image, esp_path, name))
    return unsigned

def _fixture_arguments(ctx, certificate, auto_enroll_dir, pairs):
    """Returns the ephemeral-fixture arguments that sign each (unsigned, signed) pair."""
    args = ctx.actions.args()
    args.add(ctx.file._tool.path)
    args.add("ephemeral-fixture")
    args.add("--openssl", ctx.executable._debian_tools.path)
    args.add("--sbsign", ctx.executable._debian_tools.path)
    args.add("--certificate", certificate.path)
    args.add("--auto-enroll-dir", auto_enroll_dir)
    args.add("--scratch", certificate.dirname + "/." + ctx.label.name + "-private")
    for source, destination in pairs:
        args.add("--sign", source.path)
        args.add(destination.path)
    return args

def _fixture_impl(ctx):
    if not ctx.attr.images:
        fail("images must name at least one image")
    unsigned = _fixture_binaries(ctx)
    certificate = ctx.actions.declare_file(ctx.label.name + ".certificate.pem")
    signed = [
        ctx.actions.declare_file("%s.signed/%d.efi" % (ctx.label.name, index))
        for index in range(len(unsigned))
    ]
    auto_enroll_keys = [
        ctx.actions.declare_file("%s.auto-enroll/%s.auth" % (ctx.label.name, name))
        for name in ("PK", "KEK", "db")
    ]
    _run(
        ctx,
        _fixture_arguments(ctx, certificate, auto_enroll_keys[0].dirname, zip(unsigned, signed)),
        unsigned,
        [certificate] + signed + auto_enroll_keys,
        "SecureBootEphemeralFixture",
        execution_requirements = EPHEMERAL_EXECUTION_REQUIREMENTS,
    )
    return [
        DefaultInfo(files = depset([certificate] + signed + auto_enroll_keys)),
        SecureBootEphemeralTestFixtureInfo(
            auto_enroll_keys = auto_enroll_keys,
            certificate = certificate,
            execution_requirements = EPHEMERAL_EXECUTION_REQUIREMENTS,
            signed_binaries = signed,
        ),
        _EphemeralFixtureMarkerInfo(),
    ]

secure_boot_ephemeral_test_fixture = rule(
    implementation = _fixture_impl,
    attrs = dict({
        "esp_paths": attr.string_list(
            doc = "ESP binaries of every image to sign as well, such as EFI/systemd/systemd-bootx64.efi.",
        ),
        "images": attr.label_list(
            mandatory = True,
            providers = [[MkosiImageInfo], [InstallerAddonInfo]],
            doc = """UEFI release images whose unsigned UKIs, and esp_paths, the fixture signs, and installer_addon
targets, whose addons it signs.""",
        ),
    }, **_TOOL_ATTRS),
    doc = """For tests: signs the UKIs and ESP binaries of images with a throwaway db key and outputs its certificate
and auto-enrollment files for throwaway PK and KEK keys. No key leaves the action.

Use the fixture as both the certificate of secure_boot_signing_request and the signed_binary of
secure_boot_import_response; the import selects the fixture's binary that matches its request.""",
    toolchains = [MKOSI_TOOLCHAIN_TYPE],
)

_MKOSI_IMAGE_FIELDS = [
    "architecture",
    "build_metadata",
    "firmware",
    "format_version",
    "image_id",
    "image_version",
    "image_version_file",
    "input_digest",
    "manifest",
    "partition_metadata",
    "root_hash",
    "root_hash_image",
    "root_image",
    "self_installing",
    "uki",
    "uki_metadata",
    "verity_metadata",
    "version_auto_enroll_keys",
    "version_inputs",
    "version_signing_certificates",
]

def _describe_certificates(certificates):
    return ", ".join(["%s: %s" % (role or "UKI", file.short_path) for role, file in sorted(certificates.items())]) or "none"

def _signing_certificates(binaries, consumer):
    """Returns the certificates of binaries by ESP path and the ESP paths that a test fixture signed.

    Fails closed for a binary whose provider lacks certificate_source, because its signer is unknown.
    """
    certificates = {}
    ephemeral = []
    for binary in binaries:
        source = getattr(binary, "certificate_source", None)
        if source == None:
            fail("%s: signed binary %s has no certificate_source, so the image's derived version cannot cover its signer" %
                 (consumer, binary.signed_binary.short_path))
        if source == _EPHEMERAL_CERTIFICATE:
            ephemeral.append(binary.esp_path)
        else:
            certificates[binary.esp_path] = source
    return certificates, ephemeral

def _check_auto_enroll_keys(image, consumer, targets):
    """Fails unless the keys of targets are exactly version_auto_enroll_keys.

    The keys of a test fixture stand in for the declared keys of the same names, so only the other targets' keys are
    compared with the remaining declared keys.
    """
    replaced = {}
    keys = []
    for target in targets:
        if _EphemeralFixtureMarkerInfo in target:
            fixture = target[SecureBootEphemeralTestFixtureInfo]
            replaced.update({file.basename: True for file in fixture.auto_enroll_keys})
        else:
            keys.extend([file.short_path for file in target.files.to_list()])
    declared = [
        file.short_path
        for file in (getattr(image, "version_auto_enroll_keys", None) or [])
        if file.basename not in replaced
    ]
    if sorted(keys) != sorted(declared):
        fail(("%s enrolls the keys [%s], but the image's version_auto_enroll_keys%s are [%s]; a derived version must " +
              "declare exactly the keys that its signed images ship") % (
            consumer,
            ", ".join(sorted(keys)),
            " that no secure_boot_ephemeral_test_fixture replaces" if replaced else "",
            ", ".join(sorted(declared)),
        ))

def check_version_signing(image, consumer, binaries, esp_paths = None, auto_enroll_keys = None):
    """Fails unless an image deriving its version declares exactly the signing material that consumer ships.

    A version is fixed before signing and cannot tell differently signed artifacts of one image apart, so every
    consumer must sign each binary with the certificate that version_signing_certificates declares for its ESP path,
    and enroll exactly version_auto_enroll_keys. Binaries signed by a secure_boot_ephemeral_test_fixture are exempt, and
    its keys stand in for the declared keys of the same names. Images with another kind of version pass.

    Args:
      image: MkosiImageInfo of the image.
      consumer: Description of the consuming target for error messages.
      binaries: SecureBootSignedBinaryInfo of the signed binaries that consumer ships.
      esp_paths: ESP paths, "" for the UKI, of the binaries that consumer ships signed or unsigned, or None for all.
      auto_enroll_keys: auto_enroll_keys targets that consumer ships, or None if it ships no keys.
    """
    if getattr(image, "input_digest", None) == None:
        return
    certificates, ephemeral = _signing_certificates(binaries, consumer)
    declared = {
        esp_path: file
        for esp_path, file in (getattr(image, "version_signing_certificates", None) or {}).items()
        if (esp_paths == None or esp_path in esp_paths) and esp_path not in ephemeral
    }
    if certificates != declared:
        fail(("%s signs with [%s], but the image's version_signing_certificates declare [%s]; one derived version " +
              "cannot tell differently signed or unsigned variants apart, so declare exactly the certificates of " +
              "every consumer, and build a separate mkosi_image for each variant") %
             (consumer, _describe_certificates(certificates), _describe_certificates(declared)))
    if auto_enroll_keys != None:
        _check_auto_enroll_keys(image, consumer, auto_enroll_keys)

_AUTO_ENROLL_NAMES = ["PK.auth", "KEK.auth", "db.auth", "dbx.auth"]

def _auto_enroll_files(targets):
    """Returns the .auth files of the targets or of test fixtures after checking their names."""
    files = []
    for target in targets:
        if SecureBootEphemeralTestFixtureInfo in target:
            files.extend(target[SecureBootEphemeralTestFixtureInfo].auto_enroll_keys)
        else:
            files.extend(target.files.to_list())
    names = {}
    for file in files:
        if file.basename not in _AUTO_ENROLL_NAMES or file.basename in names:
            fail("auto_enroll_keys must be distinct files named %s, got %s" % (
                ", ".join(_AUTO_ENROLL_NAMES),
                file.basename,
            ))
        names[file.basename] = True
    if files and len([name for name in names if name != "dbx.auth"]) != 3:
        fail("auto_enroll_keys needs PK.auth, KEK.auth and db.auth")
    return files

def _signed_image_arguments(ctx, image, signed, keys, outputs):
    args = ctx.actions.args()
    args.add(ctx.file._image_tool.path)
    args.add("--tools", ctx.executable._debian_tools.path)
    args.add("--image", image.raw_image.path)
    args.add("--partition-metadata", image.partition_metadata.path)
    for binary in signed:
        args.add_all("--signed", [binary.signed_binary, binary.request, binary.certificate])
    args.add_all(keys, before_each = "--auto-enroll-key")
    args.add("--secure-boot-enroll", ctx.attr.secure_boot_enroll)
    args.add("--scratch", outputs[0].path + ".scratch")
    args.add("--output", outputs[0].path)
    args.add("--metadata", outputs[1].path)
    return args

def _image_version_inputs(image):
    """Returns the image_version_inputs output group of an image target, which is empty unless it derives its version."""
    if OutputGroupInfo in image and hasattr(image[OutputGroupInfo], "image_version_inputs"):
        return image[OutputGroupInfo].image_version_inputs
    return depset()

def _find_uki_certificate_source(binaries):
    """Returns the certificate_source of the signed UKI among binaries, or None if they lack it."""
    for binary in binaries:
        if not binary.esp_path:
            return getattr(binary, "certificate_source", None)
    return None

def _signed_image_impl(ctx):
    image = ctx.attr.image[MkosiImageInfo]
    if image.partition_metadata == None or image.firmware != "uefi":
        fail("image must be a UEFI release image")
    keys = _auto_enroll_files(ctx.attr.auto_enroll_keys)
    if not keys and ctx.attr.secure_boot_enroll != "if-safe":
        fail("secure_boot_enroll requires auto_enroll_keys")
    signed = [target[SecureBootSignedBinaryInfo] for target in ctx.attr.signed_binaries]
    check_version_signing(image, "secure_boot_signed_image " + str(ctx.label), signed, auto_enroll_keys = ctx.attr.auto_enroll_keys)
    outputs = [
        ctx.actions.declare_file(ctx.label.name + ".raw"),
        ctx.actions.declare_file(ctx.label.name + ".secure-boot-image.json"),
    ]
    inputs = [ctx.file._image_tool, image.raw_image, image.partition_metadata] + keys
    for binary in signed:
        inputs += [binary.signed_binary, binary.request, binary.certificate]
    _run(
        ctx,
        _signed_image_arguments(ctx, image, signed, keys, outputs),
        inputs,
        outputs,
        "SecureBootSignedImage",
        execution_requirements = mkosi_execution_requirements(True, offline = True),
        progress_message = "Writing the Secure Boot signed disk image %{label}",
    )
    fields = {field: getattr(image, field, None) for field in _MKOSI_IMAGE_FIELDS}
    return [
        DefaultInfo(files = depset(outputs)),
        MkosiImageInfo(image = outputs[0], raw_image = outputs[0], **fields),
        SecureBootSignedImageMarkerInfo(uki_certificate_source = _find_uki_certificate_source(signed)),
        OutputGroupInfo(
            image_version = depset([file for file in (fields["image_version_file"], fields["input_digest"]) if file]),
            image_version_inputs = _image_version_inputs(ctx.attr.image),
            raw_image = depset([outputs[0]]),
            secure_boot_metadata = depset([outputs[1]]),
        ),
    ]

secure_boot_signed_image = rule(
    implementation = _signed_image_impl,
    attrs = dict({
        "auto_enroll_keys": attr.label_list(
            allow_files = [".auth"],
            doc = """PK.auth, KEK.auth, db.auth and optionally dbx.auth; a secure_boot_ephemeral_test_fixture can
replace PK.auth, KEK.auth and db.auth.

The public, pre-signed authenticated variables that systemd-boot enrolls from /loader/keys/auto/ when the firmware is in
Setup Mode. The build fails unless db trusts the signer of every signed *.efi file and boot loader entry binary on the
ESP, including binaries that were already signed in the image.""",
        ),
        "image": attr.label(
            mandatory = True,
            providers = [MkosiImageInfo],
            doc = "UEFI release mkosi_image whose signing requests the signed_binaries answer.",
        ),
        "secure_boot_enroll": attr.string(
            default = "if-safe",
            values = ["manual", "if-safe", "force"],
            doc = """systemd-boot's loader.conf secure-boot-enroll mode when auto_enroll_keys are set.

if-safe enrolls automatically only in a virtual machine; force also enrolls on hardware after a 15 second countdown;
manual only adds a boot menu entry.""",
        ),
        "signed_binaries": attr.label_list(
            mandatory = True,
            allow_empty = False,
            providers = [SecureBootSignedBinaryInfo],
            doc = """secure_boot_import_response targets for the image's UKI and ESP binaries.

Each replaces every ESP file with the bytes of its unsigned binary. The build fails if a PE/COFF binary on the ESP stays
unsigned.""",
        ),
        "_image_tool": attr.label(
            default = "//mkosi/private:secure_boot_image.py",
            allow_single_file = True,
            cfg = "exec",
        ),
    }, **_TOOL_ATTRS),
    doc = """Writes a copy of a UEFI release disk image whose ESP holds signed boot binaries and Secure Boot
auto-enrollment keys.

Only the files of the EFI system partition change. The ESP also gets /loader/rules_mkosi-secure-boot.json, a manifest
of the signed binaries, the auto-enrollment keys and their certificate fingerprints, so install tooling can inspect an
image before it writes it. The manifest describes the image as built: boot counting and systemd-sysupdate rename and
replace UKIs without updating it, and its keys are those offered for enrollment, not those that the firmware enrolled.

Returns DefaultInfo with the disk image and its JSON metadata, the image's MkosiImageInfo with raw_image replaced by the
signed disk image, and the output groups raw_image, with only the disk image, secure_boot_metadata, with only the
JSON metadata, and image_version and image_version_inputs, with the image's version files and input manifest as in
mkosi_image.

When the image derives its version with image_version_from_inputs, its version_signing_certificates must map exactly
the ESP paths of the signed binaries to their certificates, and its version_auto_enroll_keys must be exactly the
auto_enroll_keys. Binaries signed by a secure_boot_ephemeral_test_fixture are exempt, and its keys stand in for the
declared keys of the same names, so the other auto_enroll_keys must be exactly the remaining declared keys.""",
    provides = [MkosiImageInfo],
    toolchains = [MKOSI_TOOLCHAIN_TYPE],
)
