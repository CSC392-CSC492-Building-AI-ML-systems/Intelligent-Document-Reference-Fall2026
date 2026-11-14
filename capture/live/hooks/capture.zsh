# Live capture hooks for zsh (KAN-26). Sourced via `eval "$(python -m capture.live start ...)"`.
# Needs CAPTURE_DIR and CAPTURE_PY. Uses add-zsh-hook, so it shares preexec/precmd with other
# hooks such as the AutoDocs hint hook (KAN-135). A command typed with a leading space is not
# recorded, the same as the hint hook never sends it. Both hooks return 0, so errexit shells
# survive them (zsh gives each precmd hook the command's own $?, so nothing needs passing on).

[[ -n ${__CAPTURE_LOADED:-} ]] && return 0
typeset -g __CAPTURE_LOADED=1 __capture_armed=
zmodload zsh/parameter 2>/dev/null
autoload -Uz add-zsh-hook

__capture_preexec() {
    [[ $1 == ' '* ]] && return 0
    __capture_armed=1
    "$CAPTURE_PY" -m capture.live hook pre --dir "$CAPTURE_DIR" --cwd "$PWD" --cmd="$1" 2>/dev/null || :
    return 0
}

__capture_precmd() {
    local ec=$?
    if [[ -n $__capture_armed ]]; then
        "$CAPTURE_PY" -m capture.live hook post --dir "$CAPTURE_DIR" --exit "$ec" \
            --cols "${COLUMNS:-0}" --rows "${LINES:-0}" --jobs "${(j: :)${(k)jobstates}}" 2>/dev/null || :
        __capture_armed=
    fi
    return 0
}

add-zsh-hook preexec __capture_preexec
add-zsh-hook precmd __capture_precmd
