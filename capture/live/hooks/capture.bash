# Live capture hooks for bash (KAN-26). Sourced via `eval "$(python -m capture.live start ...)"`.
# Needs CAPTURE_DIR and CAPTURE_PY. Calls `python -m capture.live hook pre|post`.
#
# Shares the shell with other hooks (KAN-135), such as the AutoDocs hint hook:
# * with bash-preexec loaded, it joins preexec_functions / precmd_functions and leaves
#   bash-preexec's DEBUG trap alone (replacing it would silence every other preexec user);
# * without it, preexec = a DEBUG trap and precmd = a PROMPT_COMMAND entry. A DEBUG trap that's
#   already set keeps running, after ours, with the same $? and $_, and its status is still the
#   trap's status (so an extdebug trap can still skip commands). The trap is installed at the
#   first prompt, because a sourced file can't see a DEBUG trap set outside it. If bash-preexec
#   is loaded later, it keeps that trap as a preexec.
#
# Each typed line that runs gives one command with its exit code, including a line the DEBUG
# trap never sees (a subshell `( ... )`): precmd sees that bash's command count moved and
# records it then. The hooks never fail the shell: everything returns 0 to set -e / extdebug.
# Not recorded: a line typed with a leading space (the hint hook never sends it either), and a
# line history didn't keep (history off, HISTIGNORE, a repeated subshell under ignoredups).
# A repeated command under ignoredups / ignoreboth is recorded each time.

[ -n "${__CAPTURE_LOADED:-}" ] && return 0
__CAPTURE_LOADED=1
__capture_armed=
__capture_status=
__capture_s=0
__capture_u=

__capture_hist() {  # the last history entry: its number in __capture_h, the line in __capture_line
    local this
    this=$(HISTTIMEFORMAT= builtin history 1)
    __capture_h=${this%%[!0-9 ]*}
    __capture_h=${__capture_h// /}
    # "  12  cmd": drop the number and the two characters after it, keeping a leading space of the command
    __capture_line=${this#*[[:digit:]][* ] }
}

if (( BASH_VERSINFO[0] * 100 + BASH_VERSINFO[1] >= 404 )); then
    __capture_cmdno() { local p='\#'; __capture_n=${p@P}; }  # how many lines bash has run (prompt's \#)
else  # no ${x@P} before bash 4.4: use the history number, so a line history skipped is missed
    __capture_cmdno() { __capture_hist; __capture_n=$__capture_h; }
fi

# the line that loads these hooks has already started: it isn't one of the captured commands
__capture_hist
__capture_last_hist=$__capture_h
__capture_cmdno
__capture_seen=$__capture_n

. "$(dirname "${BASH_SOURCE[0]}")/status.sh"

__capture_begin() {  # the command line as typed
    __capture_st_hide
    case "$1" in ' '*|'') return 0 ;; esac
    __capture_armed=1
    "$CAPTURE_PY" -m capture.live hook pre --dir "$CAPTURE_DIR" --cwd "$PWD" --cmd="$1" 2>/dev/null || :
    return 0
}

__capture_post() {  # exit code
    local jobs reply
    __capture_armed=
    jobs=$(jobs -p | tr '\n' ' ')
    reply=$("$CAPTURE_PY" -m capture.live hook post --status --dir "$CAPTURE_DIR" --exit "$1" \
        --cols "${COLUMNS:-0}" --rows "${LINES:-0}" --jobs "$jobs" 2>/dev/null) || :
    __capture_st_reply "$reply"
    return 0
}

__capture_repeat() {  # did history skip this line as a repeat of its last entry?
    case ${HISTCONTROL:-} in *ignoredups*|*ignoreboth*|*erasedups*) ;; *) return 1 ;; esac
    [[ -o history && -n $BASH_COMMAND ]] || return 1
    # the entry starts with the command about to run (the line's first simple command)
    [[ $__capture_line == "$BASH_COMMAND" || $__capture_line == "$BASH_COMMAND"[[:space:]\;\&\|]* ]]
}

__capture_entries=()
__capture_list_entries() {  # PROMPT_COMMAND's commands, one per item of __capture_entries
    local IFS=$'\n' e all
    all="${PROMPT_COMMAND[*]:-}"
    all=${all//;/$'\n'}
    all=${all//&&/$'\n'}
    all=${all//||/$'\n'}
    __capture_entries=()
    while IFS= read -r e; do
        e=${e#"${e%%[![:space:]]*}"}
        e=${e%"${e##*[![:space:]]}"}
        [ -n "$e" ] && __capture_entries+=("$e")
    done <<< "$all"
    return 0
}

__capture_prompt_entry() {  # is $BASH_COMMAND one of PROMPT_COMMAND's commands?
    case "$BASH_COMMAND" in __capture_precmd*) return 0 ;; esac
    local e
    for e in "${__capture_entries[@]}"; do
        [ "$e" = "$BASH_COMMAND" ] && return 0
    done
    return 1
}

__capture_preexec() {  # DEBUG trap. $1 is the user's $_: it's the trap's last argument, so bash puts it back
    __capture_s=$? __capture_u=${1-}
    if [ "$BASH_COMMAND" = "${__capture_entries[0]:-}" ]; then
        # another PROMPT_COMMAND entry runs before ours: $? is still the line's exit code here
        [ -n "$__capture_status" ] || __capture_status=$__capture_s
        return 0
    fi
    [ -n "$__capture_armed" ] && return 0
    [ -n "${COMP_LINE:-}" ] && return 0
    # with set -T the trap also runs inside functions; a typed line starts outside them
    case ${FUNCNAME[${#FUNCNAME[@]}-1]} in __capture_preexec|__bp_*) ;; *) return 0 ;; esac
    __capture_cmdno
    [ "$__capture_n" = "$__capture_seen" ] && return 0  # no new line since the last prompt, or already done
    __capture_prompt_entry && return 0  # a line the trap never saw (a subshell): precmd records it
    __capture_seen=$__capture_n
    __capture_st_hide  # a typed line starts: it gets the whole window
    __capture_hist
    if [ -n "$__capture_h" ] && [ "$__capture_h" != "$__capture_last_hist" ]; then
        __capture_last_hist=$__capture_h
        __capture_begin "$__capture_line"
    elif __capture_repeat; then
        __capture_begin "$__capture_line"
    fi
    return 0
}

__capture_restore() { return "$__capture_s"; }  # gives a chained DEBUG trap the $? it would have seen

__capture_set_trap() {  # $1: `trap -p DEBUG` as the user had it
    if [ -n "${bash_preexec_imported:-}${__bp_imported:-}" ]; then  # bash-preexec arrived before the first prompt
        preexec_functions+=(__capture_begin)
        return 0
    fi
    # `trap -- 'cmd' DEBUG`, with each ' in cmd written '\''. Unquoted by hand, not with eval: under
    # extdebug a user trap also sees our commands, and may skip one that mentions its pattern.
    local prior=${1:-} q="'\\''"
    prior=${prior#"trap -- '"}
    prior=${prior%"' DEBUG"}
    prior=${prior//"$q"/\'}
    if [ -n "$prior" ]; then
        # `&& :` keeps a nonzero $? from tripping set -e; ": "$__capture_u"" keeps $_
        trap -- '__capture_preexec "$_"'$'\n''__capture_restore "$__capture_u" && : "$__capture_u"'$'\n'"$prior" DEBUG
    else
        trap '__capture_preexec "$_"' DEBUG
    fi
    return 0
}

__capture_precmd() {  # PROMPT_COMMAND passes "$?" and, at the first prompt, `trap -p DEBUG`
    local ec=$?
    [ $# -gt 0 ] && ec=$1
    if [ -n "${__capture_install:-}" ]; then
        __capture_install=
        __capture_set_trap "${2:-}"
    fi
    if [ -n "$__capture_armed" ]; then
        __capture_post "${__capture_status:-$ec}"
    else
        __capture_cmdno
        if [ "$__capture_n" != "$__capture_seen" ]; then  # a line ran that preexec never saw (a subshell)
            __capture_hist
            if [ -n "$__capture_h" ] && [ "$__capture_h" != "$__capture_last_hist" ]; then
                __capture_last_hist=$__capture_h
                __capture_begin "$__capture_line"
                [ -z "$__capture_armed" ] || __capture_post "${__capture_status:-$ec}"
            fi
        fi
    fi
    __capture_cmdno
    __capture_seen=$__capture_n
    __capture_status=
    [ -n "${bash_preexec_imported:-}${__bp_imported:-}" ] || __capture_list_entries
    __capture_st_show
    return $ec  # PROMPT_COMMAND runs it as `... && :`, so a nonzero $? passed on doesn't trip set -e
}

shopt -s checkwinsize
if [ -n "${bash_preexec_imported:-}${__bp_imported:-}" ]; then
    preexec_functions+=(__capture_begin)
    precmd_functions+=(__capture_precmd)
else
    __capture_install=1
    __capture_pc='__capture_precmd "$?" "${__capture_install:+$(trap -p DEBUG)}" && :'
    if [[ $(declare -p PROMPT_COMMAND 2>/dev/null) == "declare -a"* ]]; then
        PROMPT_COMMAND=("$__capture_pc" "${PROMPT_COMMAND[@]}")
    else
        PROMPT_COMMAND="$__capture_pc${PROMPT_COMMAND:+; $PROMPT_COMMAND}"
    fi
    unset __capture_pc
    __capture_list_entries
fi
# the status line: follow the window's size, and give the bottom row back when the shell ends
[ -n "$(trap -p WINCH)" ] || trap '__capture_st_resize' WINCH
[ -n "$(trap -p EXIT)" ] || trap '__capture_st_hide' EXIT
