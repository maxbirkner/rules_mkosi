# shellcheck shell=sh
# Sourced by run_with_runfiles.sh; arguments are rlocation paths.
# Checks the installer's parsing of the target disk selector, which an operator may edit on the medium's FAT ESP: a
# TargetDevpath= value with whitespace, another character, or a wildcard bus component must stop the installer with
# INSTALLER_CONFIG_INVALID before it selects a disk, so that no hand edit can make a glob match every disk.
installer=$(rlocation "$1")
medium_rule=$(rlocation "$2")
selector=${TEST_TMPDIR:?}/installer.conf

# Runs the installer's selector check on the selector $1 and prints its output; fails unless it exits with $2.
check_selector() {
    printf '%s' "$1" >"$selector"
    status=0
    output=$(/bin/sh "$installer" --check-selector "$selector" 2>&1) || status=$?
    if [ "$status" -ne "$2" ]; then
        printf 'selector %s exited with %s, not %s: %s\n' "$1" "$status" "$2" "$output" >&2
        exit 1
    fi
    printf '%s' "$output"
}

expect_valid() {
    output=$(check_selector "$1" 0)
    if [ "$output" != "$2" ]; then
        printf 'selector %s gave the patterns %s, not %s\n' "$1" "$output" "$2" >&2
        exit 1
    fi
}

expect_invalid() {
    output=$(check_selector "$1" 1)
    case $output in
    *"rules_mkosi: install failed: INSTALLER_CONFIG_INVALID: "*) ;;
    *)
        printf 'selector %s failed without INSTALLER_CONFIG_INVALID: %s\n' "$1" "$output" >&2
        exit 1
        ;;
    esac
}

slot6='/devices/pci0000:00/0000:00:06.0/*'
slot29='/devices/pci0000:00/0000:00:1d.0/*'
expect_valid "# A comment.

TargetDevpath=$slot6
TargetDevpath=$slot29" "$slot6
$slot29"
# Every character that installer_medium allows besides letters and digits.
expect_valid "TargetDevpath=/devices/pci0000:00/a-b_c.d+e!f,g@h~i=j*k?l[m]n^o
" "/devices/pci0000:00/a-b_c.d+e!f,g@h~i=j*k?l[m]n^o"
expect_valid "" ""

for value in \
    "/devices/pci0000:00/0000:00:06.0/ *" \
    "/devices/pci0000:00/0000:00:06.0/	*" \
    "/devices/pci0000:00/0000:00:06.0/*$(printf '\r')" \
    "/devices/pci0000:00/\$(reboot)" \
    "/devices/pci0000:00/0000:00:06.0/\\*" \
    "/devices/*" \
    "/devices/pci*/0000:00:06.0/*" \
    "/devices/?ci0000:00/*" \
    "/devices//*" \
    "/devices/" \
    "pci0000:00/*" \
    "*" \
    ""; do
    expect_invalid "TargetDevpath=$value"
done
expect_invalid "Target=$slot6"
expect_invalid " TargetDevpath=$slot6"

# The script and installer_medium allow the same characters.
script_symbols=$(sed -n "s/^devpath_symbols='\(.*\)'$/\1/p" "$installer")
rule_symbols=$(sed -n 's/^_DEVPATH_SYMBOLS = "\(.*\)"$/\1/p' "$medium_rule")
if [ -z "$script_symbols" ] || [ "$script_symbols" != "$rule_symbols" ]; then
    printf 'the installer allows %s, but installer_medium %s\n' "$script_symbols" "$rule_symbols" >&2
    exit 1
fi
