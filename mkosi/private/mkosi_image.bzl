"""Rules and providers that build mkosi images."""

load("//mkosi/private:debian_snapshot.bzl", "DebianSnapshotInfo")
load(
    "//mkosi/private:image_identity.bzl",
    "validate_image_id",
    "validate_image_version",
    "validate_input_version_slot_labels",
    "validate_slot_labels",
)
load(":devicetrees.bzl", "DEVICETREES_DOC", "add_devicetrees_arguments", "stage_devicetrees")
load(
    ":extra_packages.bzl",
    "EXTRA_PACKAGES_ATTRS",
    "EXTRA_PACKAGES_DOC",
    "add_extra_packages_arguments",
    "index_extra_packages",
)
load(
    ":image_metadata.bzl",
    "IMAGE_METADATA_ATTRS",
    "project_partition_metadata",
    "project_uki_metadata",
    "project_verity_metadata",
    "write_build_metadata",
)
load(":input_version.bzl", "INPUT_VERSION_ATTRS", "derive_image_version")
load(
    ":mkosi_action.bzl",
    "DEBIAN_TOOLS_TOOLCHAIN_TYPE",
    "MKOSI_BUILD_ATTRS",
    "MKOSI_BUILD_EXEC_CONSTRAINTS",
    "MKOSI_BUILD_TOOLCHAINS",
    "add_architecture_arguments",
    "add_build_arguments",
    "add_output_arguments",
    "add_release_arguments",
    "add_snapshot_arguments",
    "add_staging_arguments",
    "architecture_inputs",
    "mkosi_action",
    "mkosi_arguments",
    "mkosi_tool_inputs",
    "register_mkosi_action",
    "run_mkosi",
)
load(":python_action.bzl", "MKOSI_TOOLCHAIN_TYPE", "run_python")
load(":staging.bzl", "executable_paths", "normalise_destination", "normalise_image_destination", "stage_inputs")

MkosiImageInfo = provider(
    doc = """Outputs of mkosi_image.

Select artifacts through these fields rather than DefaultInfo filenames. Every artifact field is a File or None,
and DefaultInfo contains every artifact that is not None. raw_image and build_metadata are always set, release
images add partition_metadata, and UEFI release images add their UKI, split dm-verity artifacts and metadata. The
version files image_version_file and input_digest are in the image_version output group instead of DefaultInfo.
""",
    fields = {
        "architecture": """Debian architecture of the image, such as `amd64` or `arm64`: that of its debian_snapshot or
base, or, for a tracer image that installs packages from the network, that of the Debian tools.""",
        "build_metadata": """JSON build metadata, schema mkosi-image-build-metadata-v3.

It records the mode and the output roles, the snapshot and its lock digest when the image is built from
debian_snapshot or base, and the seed and source date epoch of release images.""",
        "extra_packages_metadata": """JSON metadata of the extra_packages that the image, or the base that it finalizes,
installs, or None.

Schema mkosi-extra-packages-v1: the snapshot architecture and, sorted by name, each package's name, version,
architecture, size, SHA-256 and file name in the build's repository.""",
        "firmware": "Firmware tier: uefi or bios.",
        "format_version": "Contract version, currently mkosi-image-v3.",
        "image": "Deprecated alias for raw_image.",
        "image_id": "os-release IMAGE_ID set by the rule, or None.",
        "image_version": "os-release IMAGE_VERSION set by the rule during analysis, or None.",
        "image_version_file": """File holding the os-release IMAGE_VERSION set through image_version_file or derived
with image_version_from_inputs, or None.

The content is letters, digits and '.', optionally followed by one newline. At most one of image_version and
image_version_file is set. It is also in the image_version output group.""",
        "input_digest": """File with the full lowercase hex SHA-256, followed by one newline, from which
image_version_from_inputs derived image_version_file, or None.

It is also in the image_version output group.""",
        "manifest": """mkosi's JSON manifest of the installed packages, including those of a finalized base, when the rule
sets manifest = True, or None.""",
        "partition_metadata": "Validated, normalized GPT partition layout JSON of a release image, or None.",
        "raw_image": "The raw disk image.",
        "root_hash": "File with the lowercase hex dm-verity root hash when verity = \"hash\", or None.",
        "root_hash_image": "Split dm-verity hash partition when verity = \"hash\", or None.",
        "root_image": "Split root filesystem partition when verity = \"hash\", or None.",
        "self_installing": """Whether the image contains the installer that an installation medium of it starts, from
mkosi_image's self_installing.""",
        "uki": "The unsigned Unified Kernel Image when unified_kernel_image = \"unsigned\", or None.",
        "uki_metadata": "Normalized JSON metadata of the UKI's PE sections, UKI profiles and device trees, or None.",
        "verity_metadata": "Normalized JSON linking the root and hash partitions to root_hash, or None.",
        "version_auto_enroll_keys": """List of the files declared in version_auto_enroll_keys, or None without
image_version_from_inputs.""",
        "version_inputs": """List of the files declared in version_inputs, which a version derived with
image_version_from_inputs covers in addition to the build, or None without image_version_from_inputs.""",
        "version_signing_certificates": """Dict from ESP path, or the empty string for the UKI, to the certificate File
declared in version_signing_certificates, or None without image_version_from_inputs.""",
    },
)

MkosiConfigTreeInfo = provider(
    doc = "An mkosi configuration directory.",
    fields = {
        "executable_paths": "Relative paths that must keep their executable mode.",
        "is_generated": "Whether the tree is a generated TreeArtifact.",
        "tree": "The configuration directory artifact.",
    },
)

MkosiBaseInfo = provider(
    doc = """Version-independent root and initrd of a release image, built by mkosi_base.

mkosi_image(base = ...) finalizes it for one image version.
""",
    fields = {
        "debian_snapshot": "DebianSnapshotInfo of the packages in root_tree and initrd.",
        "extra_packages_metadata": """JSON metadata of the extra_packages installed into root_tree and initrd, or None;
see MkosiImageInfo.extra_packages_metadata.""",
        "format_version": "Contract version, currently mkosi-base-v1.",
        "initrd": "mkosi's default initrd for root_tree, used as mkosi Initrds=.",
        "release_seed": "Seed= UUID shared by the base and its finalization.",
        "release_source_date_epoch": "SourceDateEpoch= shared by the base and its finalization.",
        "root_tree": "Reproducible tar archive of the installed root, used as mkosi BaseTrees=.",
    },
)

MkosiSourceTreeInfo = provider(
    doc = "A directory mounted for mkosi BuildSources=.",
    fields = {
        "executable_paths": "Relative paths that must keep their executable mode.",
        "is_generated": "Whether the tree is a generated TreeArtifact.",
        "tree": "The source directory artifact.",
    },
)

MkosiRootfsPayloadInfo = provider(
    doc = "A file or directory installed at an absolute destination in the image root.",
    fields = {
        "artifact": "The file or directory artifact.",
        "destination": "Normalized absolute destination in the image root.",
        "executable_paths": "Relative paths in a directory, or [''] for a file, that must be executable.",
        "is_generated": "Whether artifact is generated rather than a source artifact.",
        "is_tree": "Whether artifact is a directory whose contents are installed at destination.",
    },
)

def _tree_target_impl(ctx, info):
    files = ctx.files.src
    if len(files) != 1:
        fail("{} must resolve to exactly one directory artifact".format(ctx.label))
    return [
        DefaultInfo(files = depset(files)),
        info(
            tree = files[0],
            executable_paths = ctx.attr.executable_paths,
            is_generated = not files[0].is_source,
        ),
    ]

mkosi_source_tree = rule(
    implementation = lambda ctx: _tree_target_impl(ctx, MkosiSourceTreeInfo),
    attrs = {
        "executable_paths": attr.string_list(
            doc = "Relative source-tree paths that must be executable.",
        ),
        "src": attr.label(
            mandatory = True,
            allow_files = True,
            doc = "A directory mounted for mkosi BuildSources=.",
        ),
    },
    doc = "Marks a directory as an mkosi BuildSources= tree.",
)

def _single_input(target, attribute):
    files = target.files.to_list()
    if len(files) != 1:
        fail("{} must resolve to exactly one single file or directory, got {}".format(attribute, len(files)))
    return files[0]

def _rootfs_payload_impl(ctx):
    artifact = _single_input(ctx.attr.src, "src")
    destination = normalise_image_destination(ctx.attr.destination)
    is_tree = artifact.is_directory
    executable_paths = ctx.attr.executable_paths
    if not is_tree and executable_paths not in ([], [""]):
        fail("file rootfs payload executable_paths must be empty or ['']")
    for path in executable_paths:
        if path:
            normalise_destination(path, "executable_paths")
    return [
        DefaultInfo(files = depset([artifact])),
        MkosiRootfsPayloadInfo(
            artifact = artifact,
            destination = destination,
            executable_paths = executable_paths,
            is_generated = not artifact.is_source,
            is_tree = is_tree,
        ),
    ]

mkosi_rootfs_payload = rule(
    implementation = _rootfs_payload_impl,
    attrs = {
        "destination": attr.string(
            mandatory = True,
            doc = "Normalized absolute path at which to install the file or the directory contents.",
        ),
        "executable_paths": attr.string_list(
            doc = "Relative paths in a directory to make executable; use [''] for an executable file.",
        ),
        "src": attr.label(
            mandatory = True,
            allow_files = True,
            doc = "A single source or generated file or directory.",
        ),
    },
    doc = "Declares a root-owned file or directory to install into an image.",
)

def _reproducibility_arguments(ctx, image, split_artifacts, output):
    arguments = ctx.actions.args()
    arguments.add(ctx.file._projector.path)
    arguments.add("--raw-image")
    arguments.add(image.raw_image.path)
    arguments.add("--build-metadata")
    arguments.add(image.build_metadata.path)
    arguments.add("--partition-metadata")
    arguments.add(image.partition_metadata.path)
    for role, artifact in split_artifacts:
        arguments.add("--artifact")
        arguments.add(role)
        arguments.add(artifact.path)
    arguments.add("--output")
    arguments.add(output.path)
    return arguments

def _mkosi_reproducibility_manifest_impl(ctx):
    image = ctx.attr.image[MkosiImageInfo]
    if image.raw_image == None or image.build_metadata == None or image.partition_metadata == None:
        fail("image must provide raw_image, build_metadata, and partition_metadata")
    roles = [
        "root_image",
        "root_hash",
        "root_hash_image",
        "uki",
        "uki_metadata",
        "verity_metadata",
        "extra_packages_metadata",
    ]
    split_artifacts = [(role, getattr(image, role, None)) for role in roles if getattr(image, role, None) != None]
    output = ctx.actions.declare_file(ctx.label.name + ".reproducibility.json")
    arguments = _reproducibility_arguments(ctx, image, split_artifacts, output)
    run_python(
        ctx,
        arguments = [arguments],
        inputs = [
            image.raw_image,
            image.build_metadata,
            image.partition_metadata,
            ctx.file._partition_projector,
            ctx.file._projector,
            ctx.file._gpt_partitions,
            ctx.file._sibling_loader,
        ] + [artifact for _, artifact in split_artifacts],
        outputs = [output],
        mnemonic = "MkosiReproducibilityManifest",
        progress_message = "Projecting reproducibility manifest for %{label}",
    )
    return [DefaultInfo(files = depset([output]))]

mkosi_reproducibility_manifest = rule(
    implementation = _mkosi_reproducibility_manifest_impl,
    attrs = {
        "image": attr.label(
            mandatory = True,
            providers = [MkosiImageInfo],
            doc = """Release image whose immutable outputs are hashed. The normalized manifests include the metadata of its
extra_packages as extra_packages_metadata.""",
        ),
        "_gpt_partitions": attr.label(
            cfg = "exec",
            default = "//mkosi/private:gpt_partitions.py",
            allow_single_file = True,
        ),
        "_partition_projector": attr.label(
            cfg = "exec",
            default = "//mkosi/private:partition_metadata.py",
            allow_single_file = True,
        ),
        "_projector": attr.label(
            cfg = "exec",
            default = "//mkosi/private:reproducibility_manifest.py",
            allow_single_file = True,
        ),
        "_sibling_loader": attr.label(
            cfg = "exec",
            default = "//mkosi/private:sibling_loader.py",
            allow_single_file = True,
        ),
    },
    doc = "Writes a normalized JSON manifest of the content hashes of a release image's immutable outputs.",
    toolchains = [MKOSI_TOOLCHAIN_TYPE],
)

def _release_from_attrs(ctx):
    return struct(
        snapshot = ctx.attr.debian_snapshot[DebianSnapshotInfo],
        seed = ctx.attr.release_seed,
        source_date_epoch = ctx.attr.release_source_date_epoch,
    )

def _output_modes(ctx):
    release_mode = ctx.attr.mode == "release"
    firmware = ctx.attr.firmware
    uki = ctx.attr.unified_kernel_image == "unsigned"
    verity = ctx.attr.verity == "hash"
    if ctx.attr.mode not in ("tracer", "release"):
        fail("mode must be either 'tracer' or 'release'")
    if firmware not in ("uefi", "bios"):
        fail("firmware must be either 'uefi' or 'bios'")
    if firmware == "bios" and not release_mode:
        fail("bios firmware requires release mode")
    if firmware == "bios" and (uki or verity):
        fail("UKI and dm-verity outputs require uefi firmware")
    if ctx.attr.unified_kernel_image not in ("none", "unsigned"):
        fail("unified_kernel_image must be 'none' or 'unsigned'; signing is tracked by #23")
    if ctx.attr.verity not in ("none", "hash"):
        fail("verity must be 'none' or 'hash'; signing is tracked by #23")
    if (uki or verity) and not release_mode:
        fail("UKI and dm-verity outputs are only supported in release mode")
    if verity and not uki:
        fail("verity='hash' requires unified_kernel_image='unsigned' so the root hash is linked into the UKI")
    if ctx.attr.self_installing and not verity:
        fail("self_installing requires verity = \"hash\": the installer finds the release's root and verity " +
             "partitions by the UUIDs that systemd-repart derives from the UKI's roothash=")
    return struct(mode = ctx.attr.mode, release_mode = release_mode, firmware = firmware, uki = uki, verity = verity)

def _validate_base(ctx, modes):
    if not modes.release_mode:
        fail("base requires release mode")
    if ctx.attr.debian_snapshot or ctx.attr.release_seed or ctx.attr.release_source_date_epoch >= 0:
        fail("debian_snapshot, release_seed, and release_source_date_epoch come from base; do not set them")
    if modes.firmware != "uefi":
        fail("base requires uefi firmware")
    if ctx.attr.source_trees:
        fail("source_trees cannot be combined with base")

def _validate_release_attrs(ctx, release_mode, base):
    if release_mode and not base and not ctx.attr.debian_snapshot:
        fail("release mode requires debian_snapshot")
    if release_mode and not base and not ctx.attr.release_seed:
        fail("release mode requires release_seed")
    if release_mode and not base and ctx.attr.release_source_date_epoch < 0:
        fail("release mode requires a non-negative release_source_date_epoch")
    if not release_mode and (ctx.attr.release_seed or ctx.attr.release_source_date_epoch >= 0):
        fail("release_seed and release_source_date_epoch are only supported in release mode")

def _release_source(ctx, modes):
    """Returns the MkosiBaseInfo to finalize, or None, and the release struct, or None in tracer mode."""
    base = ctx.attr.base[MkosiBaseInfo] if ctx.attr.base else None
    if base:
        _validate_base(ctx, modes)
    _validate_release_attrs(ctx, modes.release_mode, base)
    if base:
        return base, struct(
            snapshot = base.debian_snapshot,
            seed = base.release_seed,
            source_date_epoch = base.release_source_date_epoch,
        )
    if modes.release_mode:
        return None, _release_from_attrs(ctx)
    return None, None

def _input_version_files(ctx, image_id, modes):
    """Validates image_version_from_inputs and declares the derived version, digest and input manifest files."""
    if ctx.attr.image_version or ctx.attr.image_version_file:
        fail("image_version_from_inputs excludes image_version and image_version_file")
    if not image_id:
        fail("image_version_from_inputs requires image_id")
    if not modes.release_mode:
        fail("image_version_from_inputs requires release mode")
    if modes.verity:
        validate_input_version_slot_labels(image_id)
    return (
        ctx.actions.declare_file(ctx.label.name + ".image-version"),
        ctx.actions.declare_file(ctx.label.name + ".input-digest"),
        ctx.actions.declare_file(ctx.label.name + ".image-version-inputs.json"),
    )

def _version_declarations(ctx):
    """Returns the files and signing material that a derived version covers, or None without one."""
    declared = ctx.attr.version_inputs or ctx.attr.version_signing_certificates or ctx.attr.version_auto_enroll_keys
    if not ctx.attr.image_version_from_inputs:
        if declared:
            fail("version_inputs, version_signing_certificates and version_auto_enroll_keys require " +
                 "image_version_from_inputs")
        return None
    return struct(
        files = ctx.files.version_inputs,
        signing_certificates = {
            esp_path: _single_input(target, "version_signing_certificates")
            for esp_path, target in ctx.attr.version_signing_certificates.items()
        },
        auto_enroll_keys = ctx.files.version_auto_enroll_keys,
    )

def _image_identity(ctx, modes):
    image_id = ctx.expand_make_variables("image_id", ctx.attr.image_id, {}) or None
    image_version = ctx.expand_make_variables("image_version", ctx.attr.image_version, {}) or None
    image_version_file = ctx.file.image_version_file
    if image_version and image_version_file:
        fail("set at most one of image_version and image_version_file")
    if image_version and not image_id:
        fail("image_version requires image_id")
    if image_version_file and not image_id:
        fail("image_version_file requires image_id")
    if image_id:
        validate_image_id(image_id)
    if image_version:
        validate_image_version(image_version)
        if modes.verity:
            validate_slot_labels(image_id, image_version)
    input_digest = None
    input_manifest = None
    if ctx.attr.image_version_from_inputs:
        image_version_file, input_digest, input_manifest = _input_version_files(ctx, image_id, modes)
    return struct(
        image_id = image_id,
        image_version = image_version,
        image_version_file = image_version_file,
        input_digest = input_digest,
        input_manifest = input_manifest,
        version_declarations = _version_declarations(ctx),
    )

def _config(ctx, release_mode):
    """Returns the configuration artifact and its MkosiConfigTreeInfo, or None for a single file."""
    if ctx.attr.config and ctx.attr.config_tree:
        fail("set exactly one of config and config_tree")
    if not ctx.attr.config and not ctx.attr.config_tree:
        fail("one of config or config_tree is required")
    if not ctx.attr.config_tree:
        if release_mode:
            fail("release mode requires config_tree so every configuration path is declared")
        return _single_input(ctx.attr.config, "config"), None
    config_info = ctx.attr.config_tree[MkosiConfigTreeInfo]
    return config_info.tree, config_info

def _snapshot(ctx, release):
    """Returns the DebianSnapshotInfo that the image is built from, or None for a tracer that uses the network."""
    if release:
        return release.snapshot
    return ctx.attr.debian_snapshot[DebianSnapshotInfo] if ctx.attr.debian_snapshot else None

def _image_extra_packages(ctx, base, snapshot):
    """Validates extra_packages and returns their index_extra_packages struct, or None."""
    if not ctx.attr.extra_packages:
        return None
    if base:
        fail("extra_packages cannot be combined with base, which installs no packages; set them on the mkosi_base")
    if not snapshot:
        fail("extra_packages require debian_snapshot, the package source that they extend")
    return index_extra_packages(ctx, snapshot)

def _image_architecture(ctx, snapshot):
    """Returns the Debian architecture of the snapshot, or of the Debian tools for a build from the network."""
    if snapshot:
        return snapshot.architecture
    return ctx.toolchains[DEBIAN_TOOLS_TOOLCHAIN_TYPE].debian_tools.architecture

def _image_settings(ctx):
    """Validates the mkosi_image attributes and returns the resolved build settings."""
    modes = _output_modes(ctx)
    base, release = _release_source(ctx, modes)
    identity = _image_identity(ctx, modes)
    config, config_info = _config(ctx, modes.release_mode)
    if modes.firmware == "bios" and release.snapshot.architecture != "amd64":
        fail("bios firmware requires an amd64 Debian snapshot")
    snapshot = _snapshot(ctx, release)
    return struct(
        mode = modes.mode,
        release_mode = modes.release_mode,
        firmware = modes.firmware,
        uki = modes.uki,
        verity = modes.verity,
        base = base,
        release = release,
        snapshot = snapshot,
        architecture = _image_architecture(ctx, snapshot),
        extra_packages = _image_extra_packages(ctx, base, snapshot),
        devicetrees = stage_devicetrees(ctx, modes),
        image_id = identity.image_id,
        image_version = identity.image_version,
        image_version_file = identity.image_version_file,
        input_digest = identity.input_digest,
        input_manifest = identity.input_manifest,
        version_declarations = identity.version_declarations,
        manifest = ctx.attr.manifest,
        config = config,
        config_info = config_info,
        source_trees = {destination: target[MkosiSourceTreeInfo] for destination, target in ctx.attr.source_trees.items()},
        rootfs_payloads = [
            target[MkosiRootfsPayloadInfo]
            for target in ctx.attr.rootfs_payloads + (ctx.attr._installer if ctx.attr.self_installing else [])
        ],
        self_installing = ctx.attr.self_installing,
    )

def _declare_file(ctx, suffix, enabled = True):
    return ctx.actions.declare_file(ctx.label.name + suffix) if enabled else None

def _declare_outputs(ctx, settings):
    return struct(
        raw_image = _declare_file(ctx, ".raw"),
        manifest = _declare_file(ctx, ".manifest", settings.manifest),
        partition_metadata = _declare_file(ctx, ".partitions.json", settings.release_mode),
        uki = _declare_file(ctx, ".efi", settings.uki),
        root_image = _declare_file(ctx, ".root.raw", settings.verity),
        root_hash = _declare_file(ctx, ".roothash", settings.verity),
        root_hash_image = _declare_file(ctx, ".root-verity.raw", settings.verity),
        uki_metadata = _declare_file(ctx, ".uki.json", settings.uki),
        verity_metadata = _declare_file(ctx, ".verity.json", settings.verity),
        build_metadata = _declare_file(ctx, ".mkosi-image-info.json"),
        extra_packages_metadata = _extra_packages_metadata(settings),
    )

def _extra_packages_metadata(settings):
    if settings.extra_packages:
        return settings.extra_packages.metadata
    return settings.base.extra_packages_metadata if settings.base else None

def _bios_partition_definition(ctx):
    output = ctx.actions.declare_directory(ctx.label.name + ".bios-repart")
    run_python(
        ctx,
        arguments = [ctx.file._write_bios_repart.path, output.path],
        inputs = [ctx.file._write_bios_repart, ctx.file._gpt_partitions, ctx.file._sibling_loader],
        outputs = [output],
        mnemonic = "MkosiBiosRepart",
    )
    return output

def _image_runner_arguments(ctx, settings, staging):
    arguments = mkosi_arguments(ctx)
    base = settings.base
    if settings.snapshot:
        add_snapshot_arguments(arguments, settings.snapshot, repository = not base)
        add_architecture_arguments(ctx, arguments, settings.snapshot)
        add_extra_packages_arguments(arguments, settings.extra_packages)
    if settings.release:
        add_release_arguments(arguments, settings.release, settings.firmware)
    add_devicetrees_arguments(arguments, settings.devicetrees)
    if base:
        arguments.add("--release-base-tree")
        arguments.add(base.root_tree.path)
        arguments.add("--release-initrd")
        arguments.add(base.initrd.path)
    add_staging_arguments(
        arguments,
        executable_paths(settings.config_info, settings.source_trees, settings.rootfs_payloads),
        staging,
    )
    if settings.image_version_file:
        arguments.add("--image-version-file")
        arguments.add(settings.image_version_file.path)
        if settings.verity:
            arguments.add("--slot-label-image-id")
            arguments.add(settings.image_id)
    arguments.add("--")
    return arguments

def _add_config_arguments(arguments, settings, staging):
    if not staging:
        arguments.add("-I")
        arguments.add(settings.config.path)
        return
    arguments.add("-C")
    arguments.add(staging.tree.path)
    if not settings.config_info and settings.config.basename != "mkosi.conf":
        arguments.add("-I")
        arguments.add(staging.tree.path + "/" + settings.config.basename)

_BIOS_PACKAGES = ["grub-pc-bin", "grub-common", "grub2-common", "initramfs-tools", "linux-image-amd64", "systemd-sysv"]

def _add_bios_arguments(arguments, partition_definition):
    arguments.add("--architecture=x86-64")
    arguments.add("--bootable=yes")
    arguments.add("--bootloader=none")
    arguments.add("--bios-bootloader=grub")
    for package in _BIOS_PACKAGES:
        arguments.add("--package=" + package)
    arguments.add("--repart-directory")
    arguments.add(partition_definition.path)

def _add_image_options(arguments, settings):
    if settings.uki:
        arguments.add("--unified-kernel-images=unsigned")
    if settings.base:
        arguments.add("--base-tree")
        arguments.add(settings.base.root_tree.path)
        arguments.add("--initrd")
        arguments.add(settings.base.initrd.path)

        # Finalization installs no packages, so it must not try to refresh package metadata over the blocked network.
        arguments.add("--cache-only=always")
    if settings.image_id:
        arguments.add("--image-id=" + settings.image_id)
    if settings.image_version:
        arguments.add("--image-version=" + settings.image_version)
    if settings.manifest:
        arguments.add("--manifest-format=json")

def _image_arguments(ctx, settings, staging, image, bios_partition_definition):
    workspace = image.dirname + "/." + ctx.label.name + "-mkosi"
    arguments = _image_runner_arguments(ctx, settings, staging)
    _add_config_arguments(arguments, settings, staging)
    split_artifacts = "uki,partitions,roothash" if settings.verity else "uki" if settings.uki else ""
    add_output_arguments(arguments, ctx, workspace, "disk", split_artifacts)
    _add_image_options(arguments, settings)
    if bios_partition_definition:
        _add_bios_arguments(arguments, bios_partition_definition)
    add_build_arguments(
        arguments,
        output_directory = image.dirname,
        output_name = image.basename[:-len(".raw")],
        workspace = workspace,
        build_sources = bool(settings.source_trees),
        debug = settings.uki,
    )
    return arguments

def _image_build_inputs(ctx, settings, staging, bios_partition_definition):
    """Returns the inputs of the image build, except a version file derived from them."""
    base = settings.base
    version_inputs = []
    if settings.image_version_file:
        version_inputs = [ctx.file._image_version]
        if not settings.input_digest:
            version_inputs.append(settings.image_version_file)
    return (
        [settings.config] + mkosi_tool_inputs(ctx) + version_inputs +
        ([bios_partition_definition] if bios_partition_definition else []) +
        ([base.root_tree, base.initrd] if base else []) +
        ([settings.snapshot.repository] if settings.snapshot and not base else []) +
        (architecture_inputs(ctx, settings.snapshot) if settings.snapshot else []) +
        (settings.extra_packages.inputs if settings.extra_packages else []) +
        ([settings.devicetrees] if settings.devicetrees else []) +
        ([staging.tree, staging.manifest] if staging else [])
    )

def _build_image(ctx, settings, staging, outputs):
    bios_partition_definition = _bios_partition_definition(ctx) if settings.firmware == "bios" else None
    built = [outputs.raw_image, outputs.manifest, outputs.uki, outputs.root_image, outputs.root_hash, outputs.root_hash_image]
    action = mkosi_action(
        ctx,
        arguments = _image_arguments(ctx, settings, staging, outputs.raw_image, bios_partition_definition),
        inputs = _image_build_inputs(ctx, settings, staging, bios_partition_definition),
        release = settings.release,
        offline = settings.snapshot != None,
    )
    derived_version = []
    if settings.input_digest:
        derive_image_version(
            ctx,
            action,
            settings.image_version_file,
            settings.input_digest,
            settings.input_manifest,
            settings.version_declarations,
        )
        derived_version = [settings.image_version_file]
    register_mkosi_action(
        ctx,
        action,
        outputs = [output for output in built if output != None],
        mnemonic = "MkosiImage",
        progress_message = "Building mkosi image %{label}",
        extra_inputs = derived_version,
    )

_ARTIFACT_FIELDS = [
    "raw_image",
    "manifest",
    "partition_metadata",
    "uki",
    "root_image",
    "root_hash",
    "root_hash_image",
    "uki_metadata",
    "verity_metadata",
    "build_metadata",
    "extra_packages_metadata",
]

def _image_providers(settings, outputs):
    artifacts = {field: getattr(outputs, field) for field in _ARTIFACT_FIELDS}
    declarations = _version_declaration_fields(settings.version_declarations)
    return [
        DefaultInfo(files = depset([artifact for artifact in artifacts.values() if artifact != None])),
        MkosiImageInfo(
            format_version = "mkosi-image-v3",
            architecture = settings.architecture,
            firmware = settings.firmware,
            image_id = settings.image_id,
            image_version = settings.image_version,
            image_version_file = settings.image_version_file,
            input_digest = settings.input_digest,
            image = outputs.raw_image,
            self_installing = settings.self_installing,
            **(artifacts | declarations)
        ),
        OutputGroupInfo(
            image_version = depset([file for file in (settings.image_version_file, settings.input_digest) if file]),
            image_version_inputs = depset([settings.input_manifest] if settings.input_manifest else []),
            raw_image = depset([outputs.raw_image]),
        ),
    ]

def _version_declaration_fields(declarations):
    return {
        "version_auto_enroll_keys": declarations.auto_enroll_keys if declarations else None,
        "version_inputs": declarations.files if declarations else None,
        "version_signing_certificates": declarations.signing_certificates if declarations else None,
    }

def _mkosi_image_impl(ctx):
    settings = _image_settings(ctx)
    staging = None
    if settings.config_info or settings.source_trees or settings.rootfs_payloads:
        staging = stage_inputs(ctx, settings.config, settings.config_info, settings.source_trees, settings.rootfs_payloads)
    outputs = _declare_outputs(ctx, settings)
    _build_image(ctx, settings, staging, outputs)
    if settings.release_mode:
        project_partition_metadata(ctx, settings, outputs)
    if settings.uki:
        project_uki_metadata(ctx, outputs)
    if settings.verity:
        project_verity_metadata(ctx, outputs)
    write_build_metadata(ctx, settings, outputs.build_metadata)
    return _image_providers(settings, outputs)

mkosi_image = rule(
    implementation = _mkosi_image_impl,
    attrs = {
        "base": attr.label(
            providers = [MkosiBaseInfo],
            doc = """mkosi_base to finalize for this image version instead of installing packages.

Requires release mode and uefi firmware. The base provides the Debian snapshot, Seed= and SourceDateEpoch=, so
debian_snapshot, release_seed and release_source_date_epoch must be unset. The configuration must not install or
remove packages and holds only version-dependent settings, such as mkosi.repart/, the boot loader, the UKI and the
kernel command line.
""",
        ),
        "config": attr.label(
            allow_files = True,
            doc = "A single mkosi configuration file. Set exactly one of config and config_tree; release mode requires " +
                  "config_tree.",
        ),
        "config_tree": attr.label(
            providers = [MkosiConfigTreeInfo],
            doc = "A complete mkosi configuration tree from mkosi_config_tree.",
        ),
        "debian_snapshot": attr.label(
            providers = [DebianSnapshotInfo],
            doc = """Authenticated Debian snapshot to install packages from with the network blocked. Required in release
mode unless base is set; optional in tracer mode.""",
        ),
        "devicetrees": attr.label_list(
            allow_files = [".dtb"],
            doc = DEVICETREES_DOC,
        ),
        "extra_packages": attr.label_list(
            allow_files = True,
            doc = EXTRA_PACKAGES_DOC + """
Requires debian_snapshot and excludes base: set the extra packages of a two-stage release on its mkosi_base.
""",
        ),
        "firmware": attr.string(
            default = "uefi",
            doc = """"uefi" (default) or "bios", a release-only x86-64 tier that boots with GRUB i386-pc from a GPT BIOS
boot partition.""",
        ),
        "image_id": attr.string(
            doc = """os-release IMAGE_ID passed to mkosi as ImageId=, overriding the configuration.

Lowercase letters, digits, '.', '-' and '_' only. Make variables are expanded.
""",
        ),
        "image_version": attr.string(
            doc = """os-release IMAGE_VERSION passed to mkosi as ImageVersion=, overriding the configuration.

Requires image_id and excludes image_version_file. Letters, digits and '.' only, so that systemd-sysupdate can
split '<image_id>_<image_version>' and '+'/'-' stay free for systemd-boot boot counting. Make variables are
expanded, e.g. image_version = "$(OS_VERSION)" with a TemplateVariableInfo target in `toolchains`.

With verity = "hash", the populated root and verity partitions must be labelled '<image_id>_<image_version>' and
'<image_id>_<image_version>_verity' (repart Label=%M_%A and Label=%M_%A_verity), and inactive A/B slots '_empty',
as sysupdate_transfers and sysupdate_payload expect. The verity label must fit the 36-character GPT partition
name limit.
""",
        ),
        "image_version_file": attr.label(
            allow_single_file = True,
            doc = """File containing the os-release IMAGE_VERSION, for versions known only at execution time.

Use it for build-derived versions, such as a stamped genrule. Requires image_id and excludes image_version. The
content must satisfy the image_version constraints, optionally followed by one newline; the actions that read the
file enforce them. MkosiImageInfo then sets image_version_file instead of image_version.
""",
        ),
        "image_version_from_inputs": attr.bool(
            doc = """Derive the os-release IMAGE_VERSION from everything that the image build action reads.

A preceding action hashes the inputs of the action that builds the image: the configuration, rootfs payloads, base
or Debian snapshot, and the files of the mkosi and Debian tools toolchains, together with its command line,
environment and execution requirements. It also hashes version_inputs and the ruleset scripts of sysupdate_payload
and secure_boot_signed_image. The version is the first 16 lowercase hex characters of that SHA-256, so an unchanged
image keeps its version and any change to the build gets a new one. Input paths are part of the hash, so renaming or
moving the target also changes the version.

The version identifies the unsigned build and the declared signing material: signing happens after the version is
fixed, so declare the signing certificates in version_signing_certificates and the Secure Boot keys in
version_auto_enroll_keys. One version cannot tell differently signed artifacts of the same image apart, so build a
separate mkosi_image for each variant that is signed with other certificates or keys, or not signed at all. The
image's own raw_image and unsigned UKI cannot be checked; do not ship them from an image that declares signing material.

Requires image_id and release mode and excludes image_version and image_version_file. With verity = "hash",
image_id may have at most 12 characters so that '<image_id>_<version>_verity' fits a GPT partition name.
MkosiImageInfo sets image_version_file to the version and input_digest to the full digest.

Such versions do not sort by build order: install releases by explicit version and manage the default boot entry,
as docs/sysupdate-ab.md describes.
""",
        ),
        "manifest": attr.bool(
            doc = "Also output mkosi's JSON manifest of the installed packages as MkosiImageInfo.manifest.",
        ),
        "mode": attr.string(
            default = "tracer",
            doc = """"tracer" (default) is never cached and installs packages from the network, or from debian_snapshot with
the network blocked; "release" installs packages only from debian_snapshot or base with the network blocked and may
be cached. Both run locally only.""",
        ),
        "release_seed": attr.string(
            doc = "Fixed UUID matching the configuration's resolved Seed=; required in release mode unless base is set.",
        ),
        "release_source_date_epoch": attr.int(
            default = -1,
            doc = """Non-negative timestamp matching the configuration's resolved SourceDateEpoch=; required in release
mode unless base is set.""",
        ),
        "rootfs_payloads": attr.label_list(
            providers = [MkosiRootfsPayloadInfo],
            doc = "mkosi_rootfs_payload targets installed into the image root through mkosi.extra.",
        ),
        "self_installing": attr.bool(
            doc = """Add the installer that an installer_medium of this image starts to the image root, as rootfs
payloads: `/usr/libexec/rules-mkosi-install`, `rules-mkosi-install.service`, `rules-mkosi-install.target` and a
drop-in that skips systemd-firstboot.service in install mode, all below `/usr`.

Requires verity = "hash". The service runs only when the kernel command line has `rules_mkosi.install=`, which the
medium's installer_addon adds, so the installed release never runs it. The installer copies the release from the
medium onto the target disk that the medium selects with systemd-repart and powers off; see
docs/design/0006-self-installing-images.md. It needs `systemd-repart`, `udev`, util-linux and the essential packages
in the image and fails with INSTALLER_TOOL_MISSING before it writes to a disk if a tool is missing. A rootfs payload
at one of its paths, or at a directory that contains one, fails the build.""",
        ),
        "source_trees": attr.string_keyed_label_dict(
            allow_files = True,
            providers = [MkosiSourceTreeInfo],
            doc = """mkosi_source_tree targets keyed by the normalized relative BuildSources= path, such as "src", at
which their contents are staged.""",
        ),
        "unified_kernel_image": attr.string(
            default = "none",
            doc = """"none" (default) or "unsigned" to build an unsigned UKI. Requires release mode and uefi firmware;
sign it with secure_boot_signing_request.""",
        ),
        "verity": attr.string(
            default = "none",
            doc = """"none" (default) or "hash" to split the root into dm-verity data and hash partitions. Requires
unified_kernel_image = "unsigned".""",
        ),
        "version_auto_enroll_keys": attr.label_list(
            allow_files = [".auth"],
            doc = """The auto_enroll_keys of every secure_boot_signed_image of this image, which a version derived with
image_version_from_inputs covers; requires image_version_from_inputs.

secure_boot_signed_image fails unless its auto_enroll_keys are exactly these files. The PK.auth, KEK.auth and db.auth
of a secure_boot_ephemeral_test_fixture, whose throwaway keys change with every build, stand in for the files of those
names, so the other auto_enroll_keys, such as a dbx.auth, must be exactly the remaining files. Rotating a key then
gives a new version.
""",
        ),
        "version_inputs": attr.label_list(
            allow_files = True,
            doc = """Other files that a version derived with image_version_from_inputs covers although the build does not
read them; requires image_version_from_inputs.

Declare signing material in version_signing_certificates and version_auto_enroll_keys instead, which the consuming
rules check. A sysupdate signing key needs no entry: the SHA256SUMS signature is not installed, and a public keyring
that the image ships through rootfs_payloads is already a build input.
""",
        ),
        "version_signing_certificates": attr.string_keyed_label_dict(
            allow_files = True,
            doc = """Certificate given to secure_boot_signing_request for each binary of this image that is signed, keyed
by the request's esp_path: the empty string for the UKI, or an ESP path such as EFI/systemd/systemd-bootx64.efi.
A version derived with image_version_from_inputs covers the certificates and their keys; requires
image_version_from_inputs.

The version cannot distinguish consumers of one image, so the consumers must agree with this declaration exactly:
sysupdate_payload fails unless it signs the UKI with the certificate declared for "", or is unsigned when none is
declared, and secure_boot_signed_image fails unless its signed binaries use exactly the declared certificates. Binaries
signed by a secure_boot_ephemeral_test_fixture are exempt, because its throwaway keys change with every build. Build
a separate mkosi_image for each differently signed or unsigned variant.

The image's own raw_image and unsigned UKI cannot be checked; do not ship them from an image that declares signing
material.
""",
        ),
        "_installer": attr.label_list(
            default = [
                "//mkosi/private:installer_firstboot",
                "//mkosi/private:installer_script",
                "//mkosi/private:installer_service",
                "//mkosi/private:installer_target",
            ],
            providers = [MkosiRootfsPayloadInfo],
        ),
        "_write_bios_repart": attr.label(
            cfg = "exec",
            default = "//mkosi/private:write_bios_repart.py",
            allow_single_file = True,
        ),
    } | MKOSI_BUILD_ATTRS | IMAGE_METADATA_ATTRS | INPUT_VERSION_ATTRS | EXTRA_PACKAGES_ATTRS,
    doc = """Builds a raw disk image with the pinned mkosi and Debian toolchains.

Tracer mode is never cached and installs packages from the network, or from debian_snapshot with the network
blocked. Release mode installs packages only from an authenticated debian_snapshot with the network blocked, so its
outputs may be cached; with base, it finalizes a cached mkosi_base for one version instead. Builds run locally and
need the Linux namespace and mount capabilities of the host-kernel contract.

Select outputs through MkosiImageInfo; DefaultInfo contains every produced artifact. The raw_image output group
contains only the raw disk image, for `bazel build --output_groups=raw_image` or `filegroup(output_group = "raw_image")`.
The image_version output group contains the image_version_file and input_digest of MkosiImageInfo that are set.
With image_version_from_inputs, the image_version_inputs output group contains a JSON manifest that lists every input
that the version covers with its SHA-256, next to the version and the full digest; compare the manifests of two builds
to find the inputs that changed the version.
""",
    provides = [MkosiImageInfo],
    toolchains = MKOSI_BUILD_TOOLCHAINS,
    exec_compatible_with = MKOSI_BUILD_EXEC_CONSTRAINTS,
)

def _base_arguments(ctx, release, extra_packages, staging, staged_executables, outputs):
    root_tree, initrd = outputs
    output_directory = root_tree.dirname
    workspace = output_directory + ".workspace"
    arguments = mkosi_arguments(ctx)
    add_snapshot_arguments(arguments, release.snapshot, repository = True)
    add_architecture_arguments(ctx, arguments, release.snapshot)
    add_extra_packages_arguments(arguments, extra_packages)
    add_release_arguments(arguments, release, "uefi")
    add_staging_arguments(arguments, staged_executables, staging)
    arguments.add("--release-base-initrd-output")
    arguments.add(initrd.path)
    arguments.add("--")
    arguments.add("-C")
    arguments.add(staging.tree.path)
    add_output_arguments(arguments, ctx, workspace, "tar", "")

    # Without a kernel installation the base contains no UKI or boot loader, which depend on the version. The
    # default initrd is requested explicitly because mkosi builds it only for bootable images, and INITRD=No keeps
    # the kernel package from generating a distribution initrd, as mkosi does for bootable images.
    arguments.add("--bootable=no")
    arguments.add("--initrd=default")
    arguments.add("--environment=INITRD=No")
    add_build_arguments(arguments, output_directory, "root", workspace, build_sources = False, debug = False)
    return arguments

def _mkosi_base_impl(ctx):
    if not ctx.attr.release_seed:
        fail("mkosi_base requires release_seed")
    if ctx.attr.release_source_date_epoch < 0:
        fail("mkosi_base requires a non-negative release_source_date_epoch")
    release = _release_from_attrs(ctx)
    config_info = ctx.attr.config_tree[MkosiConfigTreeInfo]
    rootfs_payloads = [target[MkosiRootfsPayloadInfo] for target in ctx.attr.rootfs_payloads]
    staging = stage_inputs(ctx, config_info.tree, config_info, {}, rootfs_payloads)
    staged_executables = executable_paths(config_info, {}, rootfs_payloads)
    extra_packages = index_extra_packages(ctx, release.snapshot)
    root_tree = ctx.actions.declare_file(ctx.label.name + ".mkosi-base/root.tar")
    initrd = ctx.actions.declare_file(ctx.label.name + ".initrd")
    run_mkosi(
        ctx,
        arguments = _base_arguments(ctx, release, extra_packages, staging, staged_executables, (root_tree, initrd)),
        inputs = [config_info.tree, release.snapshot.repository, staging.tree, staging.manifest] +
                 (extra_packages.inputs if extra_packages else []) + mkosi_tool_inputs(ctx) +
                 architecture_inputs(ctx, release.snapshot),
        outputs = [root_tree, initrd],
        release = release,
        offline = True,
        mnemonic = "MkosiBase",
        progress_message = "Building mkosi base %{label}",
    )
    return [
        DefaultInfo(files = depset([root_tree, initrd])),
        MkosiBaseInfo(
            format_version = "mkosi-base-v1",
            root_tree = root_tree,
            initrd = initrd,
            debian_snapshot = release.snapshot,
            extra_packages_metadata = extra_packages.metadata if extra_packages else None,
            release_seed = release.seed,
            release_source_date_epoch = release.source_date_epoch,
        ),
    ]

mkosi_base = rule(
    implementation = _mkosi_base_impl,
    attrs = {
        "config_tree": attr.label(
            mandatory = True,
            providers = [MkosiConfigTreeInfo],
            doc = """Configuration of the version-independent part of a release, such as Packages=, RemoveFiles= and
mkosi.extra content. It is built with Format=tar and Bootable=no and must not set ImageVersion=.""",
        ),
        "debian_snapshot": attr.label(
            mandatory = True,
            providers = [DebianSnapshotInfo],
            doc = "Authenticated Debian snapshot; the package source of the network-blocked build, with extra_packages.",
        ),
        "extra_packages": attr.label_list(
            allow_files = True,
            doc = EXTRA_PACKAGES_DOC,
        ),
        "release_seed": attr.string(
            doc = "Required fixed UUID matching the configuration's resolved Seed=.",
        ),
        "release_source_date_epoch": attr.int(
            default = -1,
            doc = "Required non-negative timestamp matching the configuration's resolved SourceDateEpoch=.",
        ),
        "rootfs_payloads": attr.label_list(
            providers = [MkosiRootfsPayloadInfo],
            doc = "Version-independent mkosi_rootfs_payload targets installed into the image root.",
        ),
    } | MKOSI_BUILD_ATTRS | EXTRA_PACKAGES_ATTRS,
    doc = """Builds the version-independent root and default initrd of a release image.

Packages are installed from the authenticated debian_snapshot and from extra_packages with the network blocked. The
base has no partitions, boot loader or UKI, so it does not depend on an image version: mkosi_image(base = ...)
finalizes it for one version, and a new version reuses the cached base.
""",
    provides = [MkosiBaseInfo],
    toolchains = MKOSI_BUILD_TOOLCHAINS,
    exec_compatible_with = MKOSI_BUILD_EXEC_CONSTRAINTS,
)
