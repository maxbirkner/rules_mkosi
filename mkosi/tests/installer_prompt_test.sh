# shellcheck shell=sh
# Sourced by run_with_runfiles.sh; arguments are rlocation paths.
# Checks the installer's prompt on the host, with its functions and stand-ins for the disks: it stops at once when no
# active console can be read, counts an end of file typed on a console as an empty line, and overwrites a disk that is
# not empty only after "erase <name>", also with rules_mkosi.install=force.
installer=$(rlocation "$1")
functions=${TEST_TMPDIR:?}/installer-functions.sh

# Everything before the installer's main part, which a test must not run.
awk '/^if \[ "\$#" -eq 2 \] && \[ "\$1" = --check-selector \]; then$/ { found = 1; exit } { print } END { exit !found }' \
    "$installer" >"$functions"

# Runs the commands $2 with the installer's functions, the active consoles $1 and a prompt deadline in 60 seconds, and
# prints their output; fails unless they exit with $3.
run_installer() {
    printf '%s\n' "$1" >"$TEST_TMPDIR/active"
    rm -rf "$TEST_TMPDIR/state"
    status=0
    output=$(sh -c '. "$0"
        state=$TEST_TMPDIR/state
        consoles_file=$TEST_TMPDIR/active
        prompt_deadline=$(($(read_uptime) + 60))
        '"$2" "$functions" 2>&1) || status=$?
    if [ "$status" -ne "$3" ]; then
        printf '%s exited with %s, not %s: %s\n' "$2" "$status" "$3" "$output" >&2
        exit 1
    fi
    printf '%s' "$output"
}

# Fails unless the output $2 of the case $1 contains $3.
expect_output() {
    case $2 in
    *"$3"*) ;;
    *)
        printf '%s printed %s, without %s\n' "$1" "$2" "$3" >&2
        exit 1
        ;;
    esac
}

for consoles in "" "rules-mkosi-missing-tty"; do
    output=$(run_installer "$consoles" 'read_answer "type a name"' 1)
    expect_output "a prompt on the consoles '$consoles'" "$output" \
        "rules_mkosi: install failed: INSTALLER_PROMPT_UNAVAILABLE: "
done

# /dev/null reads as an end of file, like Ctrl+D typed at the start of a line.
# shellcheck disable=SC2016 # The installer's shell expands $answer.
output=$(run_installer "null rules-mkosi-missing-tty" 'read_answer "type a name"; echo "answer=[$answer]"' 0)
expect_output "an end of file" "$output" "answer=[]"

# Stand-ins for a disk that is empty or not, the operator's answers, and the chosen disk.
# shellcheck disable=SC2016 # The installer's shell expands them.
ask='candidates=" nvme0n1 nvme1n1"
read_answer() { echo "asked: $1"; answer=${answers%%|*}; answers=${answers#*|}; }
choose_disk() { echo "chose $1 with $mode"; }
ask_target'
for mode in require force; do
    output=$(run_installer "" "mode=$mode; is_empty() { return 1; }; answers='nvme1n1|yes'; $ask" 1)
    expect_output "an unconfirmed disk with $mode" "$output" "rules_mkosi: install failed: INSTALLER_ABORTED: "
    output=$(run_installer "" "mode=$mode; is_empty() { return 1; }; answers='sda1|nvme1n1|erase nvme1n1'; $ask" 0)
    expect_output "a confirmed disk with $mode" "$output" "chose nvme1n1 with force"
    expect_output "a confirmed disk with $mode" "$output" "'sda1' is not one of the candidate disks"
    output=$(run_installer "" "mode=$mode; is_empty() { return 0; }; answers='nvme1n1'; $ask" 0)
    expect_output "an empty disk with $mode" "$output" "chose nvme1n1 with $mode"
    case $output in
    *"asked: type 'erase"*)
        printf 'the empty disk with %s needed a confirmation: %s\n' "$mode" "$output" >&2
        exit 1
        ;;
    esac
done
