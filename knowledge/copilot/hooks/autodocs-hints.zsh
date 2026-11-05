# AutoDocs terminal hints (KAN-98). Add this to ~/.zshrc:
#
#     source /path/to/knowledge/copilot/hooks/autodocs-hints.zsh
#
# When a command fails, this asks the local copilot API for a hint in the background,
# so the prompt never waits, and prints at most one line above the prompt. It never
# runs anything, and a command typed with a leading space is never sent.
#
# AUTODOCS_HINTS_URL      where the API listens (default http://127.0.0.1:8766)
# AUTODOCS_HINTS_TIMEOUT  seconds to wait for a hint (default 2)

[[ -o interactive ]] || return 0
(( $+commands[curl] )) || return 0

_autodocs_hint_request() {  # command, exit code, directory, terminal width
    local hint
    # The command goes through stdin, not arguments, so it can't be read from the process list.
    hint=$(print -rn -- "$1" | curl --silent --fail --noproxy '*' --max-time "${AUTODOCS_HINTS_TIMEOUT:-2}" \
        --data-urlencode 'command@-' --data-urlencode "exit_code=$2" --data-urlencode "cwd=$3" \
        --data-urlencode "columns=$4" "${AUTODOCS_HINTS_URL:-http://127.0.0.1:8766}/hint" \
        | LC_ALL=C tr -d '\000-\011\013-\037\177' | head -n 1)
    [[ -n $hint ]] || return 0
    # Make room below if at the bottom of the screen, insert a line above the prompt, and put the cursor back.
    printf '\eD\e[A\e7\r\e[L%s\e8\eD' "$hint" > "${AUTODOCS_HINTS_TTY:-/dev/tty}"
}

_autodocs_after_command() {  # exit code, command
    [[ -n $2 && $1 -ne 0 && $2 != ' '* ]] || return 0
    _autodocs_hint_request "$2" "$1" "$PWD" "${COLUMNS:-80}" </dev/null >/dev/null 2>&1 &!
}

_autodocs_preexec() { _autodocs_command=$1 }

_autodocs_precmd() {
    local code=$? command=$_autodocs_command
    _autodocs_command=
    _autodocs_after_command "$code" "$command"
}

autoload -Uz add-zsh-hook
add-zsh-hook preexec _autodocs_preexec
add-zsh-hook precmd _autodocs_precmd
