# Live capture hooks for bash (KAN-26). Sourced via `eval "$(python -m capture.live start ...)"`.
# Needs CAPTURE_DIR and CAPTURE_PY. Calls `python -m capture.live hook pre|post`.
#
# Shares the shell with other hooks (KAN-135), such as the AutoDocs hint hook:
# * with bash-preexec loaded, it joins preexec_functions / precmd_functions and leaves
#   bash-preexec's DEBUG trap alone (replacing it would silence every other preexec user);
# * without it, preexec = a DEBUG trap that also runs any DEBUG trap already set, and
#   precmd = PROMPT_COMMAND. If bash-preexec is loaded later, it keeps that trap as a preexec.
# A command typed with a leading space is not recorded, the same as the hint hook never sends it.

[ -n "${__CAPTURE_LOADED:-}" ] && return 0
__CAPTURE_LOADED=1
__capture_armed=
# the line that loads these hooks is already in history: it isn't one of the captured commands
__capture_last_hist=$(HISTTIMEFORMAT= builtin history 1)
__capture_last_hist=${__capture_last_hist%%[!0-9 ]*}
__capture_last_hist=${__capture_last_hist// /}

__capture_begin() {  # the command line as typed
    case "$1" in ' '*|'') return ;; esac
    __capture_armed=1
    "$CAPTURE_PY" -m capture.live hook pre --dir "$CAPTURE_DIR" --cwd "$PWD" --cmd="$1" 2>/dev/null
}

__capture_preexec() {  # DEBUG trap: the first simple command of each typed line
    [ -n "${COMP_LINE:-}" ] && return
    [ -n "$__capture_armed" ] && return
    case "$BASH_COMMAND" in __capture_precmd*) return ;; esac
    local this num
    this=$(HISTTIMEFORMAT= builtin history 1)
    num=${this%%[!0-9 ]*}
    num=${num// /}
    # Enter on an empty line, or a line history skipped, leaves the same history entry
    if [ -z "$num" ] || [ "$num" = "$__capture_last_hist" ]; then return; fi
    __capture_last_hist=$num
    # "  12  cmd": drop the number and the two characters after it, keeping a leading space of the command
    __capture_begin "${this#*[[:digit:]][* ] }"
}

__capture_precmd() {
    local ec=$?
    if [ -n "$__capture_armed" ]; then
        "$CAPTURE_PY" -m capture.live hook post --dir "$CAPTURE_DIR" --exit "$ec" \
            --cols "${COLUMNS:-0}" --rows "${LINES:-0}" --jobs "$(jobs -p | tr '\n' ' ')" 2>/dev/null
        __capture_armed=
    fi
    return $ec
}

shopt -s checkwinsize
if [ -n "${bash_preexec_imported:-}${__bp_imported:-}" ]; then
    preexec_functions+=(__capture_begin)
    precmd_functions+=(__capture_precmd)
else
    __capture_chain_debug_trap() {  # keep a DEBUG trap someone else set; it runs first, so its "$_" is intact
        eval "local argv=($(trap -p DEBUG))"
        local prior=${argv[2]:-}
        if [ -n "$prior" ]; then
            trap -- "$prior"$'\n''__capture_preexec' DEBUG
        else
            trap '__capture_preexec' DEBUG
        fi
    }
    __capture_chain_debug_trap
    unset -f __capture_chain_debug_trap
    if [[ $(declare -p PROMPT_COMMAND 2>/dev/null) == "declare -a"* ]]; then
        PROMPT_COMMAND=(__capture_precmd "${PROMPT_COMMAND[@]}")
    else
        PROMPT_COMMAND="__capture_precmd${PROMPT_COMMAND:+; $PROMPT_COMMAND}"
    fi
fi
