# AutoDocs terminal hints (KAN-98, KAN-99). Add this to ~/.bashrc, after bash-preexec if you use it:
#
#     source /path/to/knowledge/copilot/hooks/autodocs-hints.bash
#
# When a command fails, this asks the local copilot API for a hint in the background,
# so the prompt never waits, and prints at most one line above the prompt. It never
# runs anything, and a command typed with a leading space is never sent.
#
#     hints on | off | quiet     quiet: only when the same command fails twice in a row
#     hints mute [folder]        no hints in a folder or anything under it (default: here)
#     hints unmute [folder]
#     hints                      show the current settings
#
# When hints are off or a folder is muted, nothing is sent at all.
#
# With bash-preexec (https://github.com/rcaloras/bash-preexec) it sees every command.
# Without it, it reads the last history entry, so a command history skipped gets no
# hint: one with a leading space under ignorespace, or a repeat under ignoredups.
#
# AUTODOCS_HINTS_URL      where the API listens (default http://127.0.0.1:8768)
# AUTODOCS_HINTS_TIMEOUT  seconds to wait for a hint (default 2)
# AUTODOCS_HINTS_DIR      where the settings live (default ~/.autodocs/hints)

[[ $- == *i* ]] || return 0
command -v curl >/dev/null || return 0
_autodocs_command= _autodocs_last_failed=  # set, so set -u / nounset shells stay quiet

_autodocs_hint_request() {  # command, exit code, directory, terminal width
    local hint
    # The command goes through stdin, not arguments, so it can't be read from the process list.
    hint=$(printf '%s' "$1" | curl --silent --fail --noproxy '*' --max-time "${AUTODOCS_HINTS_TIMEOUT:-2}" \
        --data-urlencode 'command@-' --data-urlencode "exit_code=$2" --data-urlencode "cwd=$3" \
        --data-urlencode "columns=$4" "${AUTODOCS_HINTS_URL:-http://127.0.0.1:8768}/hint" \
        | LC_ALL=C tr -d '\000-\011\013-\037\177' | head -n 1)
    [[ -n $hint ]] || return 0
    # Make room below if at the bottom of the screen, insert a line above the prompt, and put the cursor back.
    printf '\eD\e[A\e7\r\e[L%s\e8\eD' "$hint" > "${AUTODOCS_HINTS_TTY:-/dev/tty}"
}

_autodocs_is_muted() {
    local muted=${AUTODOCS_HINTS_DIR:-$HOME/.autodocs/hints}/muted line
    [[ -r $muted ]] || return 1
    while IFS= read -r line; do
        [[ -n $line && "$PWD/" == "$line"/* ]] && return 0
    done < "$muted"
    return 1
}

_autodocs_after_command() {  # exit code, command
    if (( $1 == 0 )); then
        _autodocs_last_failed=
        return 0
    fi
    [[ -n $2 && $2 != ' '* ]] || return 0
    local mode=on modes=${AUTODOCS_HINTS_DIR:-$HOME/.autodocs/hints}/mode
    [[ -r $modes ]] && IFS= read -r mode < "$modes"
    [[ $mode == off ]] && return 0
    local repeated=
    [[ $2 == "$_autodocs_last_failed" ]] && repeated=1
    _autodocs_last_failed=$2
    [[ $mode == quiet && -z $repeated ]] && return 0
    _autodocs_is_muted && return 0
    ( _autodocs_hint_request "$2" "$1" "$PWD" "${COLUMNS:-80}" </dev/null >/dev/null 2>&1 & )
}

hints() {
    local dir=${AUTODOCS_HINTS_DIR:-$HOME/.autodocs/hints} folder
    case "${1:-status}" in
        on|off|quiet)
            mkdir -p "$dir" && printf '%s\n' "$1" > "$dir/mode" && printf 'hints: %s\n' "$1"
            ;;
        mute|unmute)
            folder=$(cd "${2:-$PWD}" 2>/dev/null && pwd) || { printf 'hints: no such folder: %s\n' "${2:-$PWD}" >&2; return 1; }
            mkdir -p "$dir" && touch "$dir/muted"
            grep -vFx -- "$folder" "$dir/muted" > "$dir/muted.tmp"
            [[ $1 == mute ]] && printf '%s\n' "$folder" >> "$dir/muted.tmp"
            mv "$dir/muted.tmp" "$dir/muted" && printf 'hints: %sd %s\n' "$1" "$folder"
            ;;
        status)
            local mode=on
            [[ -r $dir/mode ]] && IFS= read -r mode < "$dir/mode"
            printf 'hints: %s\n' "$mode"
            [[ -s $dir/muted ]] && sed 's/^/muted: /' "$dir/muted"
            return 0
            ;;
        *)
            printf 'usage: hints [on|off|quiet|status] | hints mute|unmute [folder]\n' >&2
            return 2
            ;;
    esac
}

if [[ -n ${bash_preexec_imported:-}${__bp_imported:-} ]]; then
    _autodocs_preexec() { _autodocs_command=$1; }
    _autodocs_precmd() {
        local code=$? command=$_autodocs_command
        _autodocs_command=
        [[ -n $command ]] && _autodocs_after_command "$code" "$command"
        return 0
    }
    preexec_functions+=(_autodocs_preexec)
    precmd_functions+=(_autodocs_precmd)
else
    _autodocs_histcmd=$HISTCMD
    _autodocs_prompt_command() {
        local code=$? command
        if [[ $HISTCMD != "$_autodocs_histcmd" ]]; then  # false when history skipped the command
            _autodocs_histcmd=$HISTCMD
            if (( code != 0 )); then
                command=$(HISTTIMEFORMAT='' builtin history 1)
                # "  12  cmd": drop the number and the two characters after it, keeping a leading space
                _autodocs_after_command "$code" "${command#*[[:digit:]][* ] }"
            else
                _autodocs_after_command 0 ""
            fi
        fi
        return "$code"
    }
    # `&& :`: the exit code it passes on to the next PROMPT_COMMAND entry doesn't trip set -e
    if [[ $(declare -p PROMPT_COMMAND 2>/dev/null) == "declare -a"* ]]; then
        PROMPT_COMMAND=("_autodocs_prompt_command && :" "${PROMPT_COMMAND[@]}")
    else
        PROMPT_COMMAND="_autodocs_prompt_command && :${PROMPT_COMMAND:+; $PROMPT_COMMAND}"
    fi
fi
