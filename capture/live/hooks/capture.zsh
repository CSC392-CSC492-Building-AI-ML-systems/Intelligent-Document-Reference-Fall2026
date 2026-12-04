# Live capture hooks for zsh (KAN-26). Sourced via `eval "$(python -m capture.live start ...)"`.
# Needs CAPTURE_DIR and CAPTURE_PY. Uses add-zsh-hook, so it shares preexec/precmd with other
# hooks such as the AutoDocs hint hook (KAN-135). A command typed with a leading space is not
# recorded, the same as the hint hook never sends it. Both hooks return 0, so errexit shells
# survive them (zsh gives each precmd hook the command's own $?, so nothing needs passing on).

[[ -n ${__CAPTURE_LOADED:-} ]] && return 0
typeset -g __CAPTURE_LOADED=1 __capture_armed=
zmodload zsh/parameter 2>/dev/null
autoload -Uz add-zsh-hook

source "${${(%):-%x}:A:h}/status.sh"

__capture_preexec() {
    __capture_st_hide  # the command gets the whole window
    [[ $1 == ' '* ]] && return 0
    __capture_armed=1
    "$CAPTURE_PY" -m capture.live hook pre --dir "$CAPTURE_DIR" --cwd "$PWD" --cmd="$1" 2>/dev/null || :
    return 0
}

__capture_precmd() {
    local ec=$? jobs="${(j: :)${(k)jobstates}}" reply=
    if [[ -n $__capture_armed ]]; then
        reply=$("$CAPTURE_PY" -m capture.live hook post --status --dir "$CAPTURE_DIR" --exit "$ec" \
            --cols "${COLUMNS:-0}" --rows "${LINES:-0}" --jobs "$jobs" 2>/dev/null) || :
        __capture_armed=
        __capture_st_reply "$reply"
    fi
    __capture_st_show
    return 0
}

add-zsh-hook preexec __capture_preexec
add-zsh-hook precmd __capture_precmd
add-zsh-hook zshexit __capture_st_hide || :
# zsh clears everything below the prompt when it draws it, lists completions or clears the screen, the status
# line included. So draw the prompt first and the line after it, and draw the line again before each redraw.
# Under errexit a hook that can't be added must not end the shell, hence the `if` and the `|| :`.
if autoload -Uz add-zle-hook-widget 2>/dev/null; then
    __capture_st_init() { (( __capture_st_rows )) && { zle -R; __capture_st_paint }; return 0 }
    __capture_st_redraw() { __capture_st_paint; return 0 }
    add-zle-hook-widget line-init __capture_st_init 2>/dev/null || :
    add-zle-hook-widget line-pre-redraw __capture_st_redraw 2>/dev/null || :
fi
if (( ! $+functions[TRAPWINCH] )); then
    TRAPWINCH() { __capture_st_resize; return 0 }
fi
