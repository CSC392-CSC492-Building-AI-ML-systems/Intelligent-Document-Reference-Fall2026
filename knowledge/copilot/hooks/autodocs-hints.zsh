# AutoDocs terminal hints (KAN-98, KAN-99). Add this to ~/.zshrc:
#
#     source /path/to/knowledge/copilot/hooks/autodocs-hints.zsh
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
# AUTODOCS_HINTS_URL      where the API listens (default http://127.0.0.1:8768)
# AUTODOCS_HINTS_TIMEOUT  seconds to wait for a hint (default 2)
# AUTODOCS_HINTS_DIR      where the settings live (default ~/.autodocs/hints)

[[ -o interactive ]] || return 0
(( $+commands[curl] )) || return 0
_autodocs_command= _autodocs_last_failed=  # set, so set -u / nounset shells stay quiet

_autodocs_hint_request() {  # command, exit code, directory, terminal width
    local hint
    # The command goes through stdin, not arguments, so it can't be read from the process list.
    hint=$(print -rn -- "$1" | curl --silent --fail --noproxy '*' --max-time "${AUTODOCS_HINTS_TIMEOUT:-2}" \
        --data-urlencode 'command@-' --data-urlencode "exit_code=$2" --data-urlencode "cwd=$3" \
        --data-urlencode "columns=$4" "${AUTODOCS_HINTS_URL:-http://127.0.0.1:8768}/hint" \
        | LC_ALL=C tr -d '\000-\011\013-\037\177' | head -n 1)
    [[ -n $hint ]] || return 0
    # Make room below if at the bottom of the screen, insert a line above the prompt, and put the cursor back.
    printf '\eD\e[A\e7\r\e[L%s\e8\eD' "$hint" > "${AUTODOCS_HINTS_TTY:-/dev/tty}"
}

_autodocs_hints_dir() { print -r -- "${AUTODOCS_HINTS_DIR:-$HOME/.autodocs/hints}" }

_autodocs_is_muted() {
    local muted=$(_autodocs_hints_dir)/muted line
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
    local mode=on modes=$(_autodocs_hints_dir)/mode
    [[ -r $modes ]] && IFS= read -r mode < "$modes"
    [[ $mode == off ]] && return 0
    local repeated=
    [[ $2 == "$_autodocs_last_failed" ]] && repeated=1
    _autodocs_last_failed=$2
    [[ $mode == quiet && -z $repeated ]] && return 0
    _autodocs_is_muted && return 0
    _autodocs_hint_request "$2" "$1" "$PWD" "${COLUMNS:-80}" </dev/null >/dev/null 2>&1 &!
}

_autodocs_preexec() { _autodocs_command=$1 }

_autodocs_precmd() {
    local code=$? command=$_autodocs_command
    _autodocs_command=
    [[ -n $command ]] && _autodocs_after_command "$code" "$command"
    return 0
}

hints() {
    emulate -L zsh
    local dir=$(_autodocs_hints_dir) folder
    case "${1:-status}" in
        on|off|quiet)
            mkdir -p "$dir" && print -r -- "$1" > "$dir/mode" && print -r -- "hints: $1"
            ;;
        mute|unmute)
            folder=$(cd "${2:-$PWD}" 2>/dev/null && pwd) || { print -r -- "hints: no such folder: ${2:-$PWD}" >&2; return 1 }
            mkdir -p "$dir" && touch "$dir/muted"
            grep -vFx -- "$folder" "$dir/muted" > "$dir/muted.tmp"
            [[ $1 == mute ]] && print -r -- "$folder" >> "$dir/muted.tmp"
            mv "$dir/muted.tmp" "$dir/muted" && print -r -- "hints: ${1}d $folder"
            ;;
        status)
            local mode=on
            [[ -r $dir/mode ]] && IFS= read -r mode < "$dir/mode"
            print -r -- "hints: $mode"
            [[ -s $dir/muted ]] && sed 's/^/muted: /' "$dir/muted"
            return 0
            ;;
        *)
            print -r -- "usage: hints [on|off|quiet|status] | hints mute|unmute [folder]" >&2
            return 2
            ;;
    esac
}

autoload -Uz add-zsh-hook
add-zsh-hook preexec _autodocs_preexec
add-zsh-hook precmd _autodocs_precmd
