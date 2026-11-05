# AutoDocs terminal hints (KAN-98). Add this to ~/.bashrc, after bash-preexec if you use it:
#
#     source /path/to/knowledge/copilot/hooks/autodocs-hints.bash
#
# When a command fails, this asks the local copilot API for a hint in the background,
# so the prompt never waits, and prints at most one line above the prompt. It never
# runs anything, and a command typed with a leading space is never sent.
#
# With bash-preexec (https://github.com/rcaloras/bash-preexec) it sees every command.
# Without it, it reads the last history entry, so a command history skipped gets no
# hint: one with a leading space under ignorespace, or a repeat under ignoredups.
#
# AUTODOCS_HINTS_URL      where the API listens (default http://127.0.0.1:8766)
# AUTODOCS_HINTS_TIMEOUT  seconds to wait for a hint (default 2)

[[ $- == *i* ]] || return 0
command -v curl >/dev/null || return 0

_autodocs_hint_request() {  # command, exit code, directory, terminal width
    local hint
    # The command goes through stdin, not arguments, so it can't be read from the process list.
    hint=$(printf '%s' "$1" | curl --silent --fail --noproxy '*' --max-time "${AUTODOCS_HINTS_TIMEOUT:-2}" \
        --data-urlencode 'command@-' --data-urlencode "exit_code=$2" --data-urlencode "cwd=$3" \
        --data-urlencode "columns=$4" "${AUTODOCS_HINTS_URL:-http://127.0.0.1:8766}/hint" \
        | LC_ALL=C tr -d '\000-\011\013-\037\177' | head -n 1)
    [[ -n $hint ]] || return 0
    # Make room below if at the bottom of the screen, insert a line above the prompt, and put the cursor back.
    printf '\eD\e[A\e7\r\e[L%s\e8\eD' "$hint" > "${AUTODOCS_HINTS_TTY:-/dev/tty}"
}

_autodocs_after_command() {  # exit code, command
    [[ -n $2 && $1 -ne 0 && $2 != ' '* ]] || return 0
    ( _autodocs_hint_request "$2" "$1" "$PWD" "${COLUMNS:-80}" </dev/null >/dev/null 2>&1 & )
}

if [[ -n ${bash_preexec_imported:-}${__bp_imported:-} ]]; then
    _autodocs_preexec() { _autodocs_command=$1; }
    _autodocs_precmd() {
        local code=$? command=$_autodocs_command
        _autodocs_command=
        _autodocs_after_command "$code" "$command"
    }
    preexec_functions+=(_autodocs_preexec)
    precmd_functions+=(_autodocs_precmd)
else
    _autodocs_histcmd=$HISTCMD
    _autodocs_prompt_command() {
        local code=$? number command
        if [[ $HISTCMD != "$_autodocs_histcmd" ]]; then  # false when history skipped the command
            _autodocs_histcmd=$HISTCMD
            if (( code != 0 )); then
                read -r number command <<<"$(HISTTIMEFORMAT='' builtin history 1)"
                _autodocs_after_command "$code" "$command"
            fi
        fi
        return "$code"
    }
    if [[ $(declare -p PROMPT_COMMAND 2>/dev/null) == "declare -a"* ]]; then
        PROMPT_COMMAND=(_autodocs_prompt_command "${PROMPT_COMMAND[@]}")
    else
        PROMPT_COMMAND="_autodocs_prompt_command${PROMPT_COMMAND:+; $PROMPT_COMMAND}"
    fi
fi
