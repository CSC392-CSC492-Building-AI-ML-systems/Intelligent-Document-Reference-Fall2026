# AutoDocs status line: the bottom row of a recorded terminal says that it is being recorded.
# Sourced by capture.bash and capture.zsh, so everything here runs in both (bash 3.2 and up, zsh).
#
#     * AutoDocs recording | 12 commands | 2 secrets hidden
#
# The row is reserved (a scroll region) only while the shell waits at a prompt. Before a command
# runs the line is removed and the whole window is given back, so vim, less, tmux and anything
# else that draws the screen itself behaves as it does without the line.
#
# It is shown when the output is a terminal that understands the escapes (macOS Terminal and
# iTerm2, Git Bash's mintty and Windows Terminal, Linux terminals), not when TERM is dumb, the
# window has fewer than 6 rows, or CAPTURE_STATUS=off. A locale that isn't UTF-8 gets plain ASCII.
#
# asciinema records these drawings with the rest of the terminal; capture/live/status.py removes
# them from the recording, so they are never part of a command's output or of the saved .cast.
# Keep the escapes below the same as STATUS_START / STATUS_ROOM there.

__capture_st_rows=0   # the row the line is on; 0 while it isn't shown
__capture_st_n=0      # commands recorded
__capture_st_h=-      # values hidden so far; - when not known before stop (spool mode)
__capture_st_off=     # set when the capture has stopped
__capture_st_line=

__capture_st_can() {
    [ -z "$__capture_st_off" ] && [ "${CAPTURE_STATUS:-on}" != off ] && [ -t 1 ] \
        && [ -n "${TERM:-}" ] && [ "${TERM:-}" != dumb ] && [ "${LINES:-0}" -ge 6 ] 2>/dev/null
}

__capture_st_text() {  # sets __capture_st_line, cut to the window's width
    local dot sep s
    case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
        *[Uu][Tt][Ff]-8*|*[Uu][Tt][Ff]8*) dot='● ' sep=' · ' ;;
        *) dot='* ' sep=' | ' ;;
    esac
    s=" ${dot}AutoDocs recording${sep}${__capture_st_n} command"
    [ "$__capture_st_n" = 1 ] || s="${s}s"
    case $__capture_st_h in
        -|0) ;;
        1) s="${s}${sep}1 secret hidden" ;;
        *) s="${s}${sep}${__capture_st_h} secrets hidden" ;;
    esac
    s="$s "
    __capture_st_line=${s:0:${COLUMNS:-80}}
}

__capture_st_paint() {  # draw the line again where it is (the line editor may have cleared it)
    [ "$__capture_st_rows" -gt 0 ] || return 0
    printf '\0337\033[0;27;7m\033[%d;1H\033[2K%s\033[0m\0338' "$__capture_st_rows" "$__capture_st_line"
    return 0
}

__capture_st_hide() {  # remove the line and give the bottom row back
    [ "$__capture_st_rows" -gt 0 ] || return 0
    if [ "$__capture_st_rows" -gt "${LINES:-0}" ]; then  # the window got shorter: that row is gone
        printf '\0337\033[0;27;7m\033[r\033[0m\0338'
    else
        printf '\0337\033[0;27;7m\033[r\033[%d;1H\033[0m\033[2K\0338' "$__capture_st_rows"
    fi
    __capture_st_rows=0
    return 0
}

__capture_st_show() {  # at a prompt: reserve the bottom row and draw the line
    if ! __capture_st_can; then
        __capture_st_hide
        return 0
    fi
    __capture_st_text
    if [ "$__capture_st_rows" = "$LINES" ]; then
        __capture_st_paint
        return 0
    fi
    __capture_st_hide
    __capture_st_rows=$LINES
    # index + reverse index first: with the cursor on the bottom row the text moves up one line, else nothing moves
    printf '\033D\033M\0337\033[0;27;7m\033[1;%dr\033[%d;1H\033[2K%s\033[0m\0338' \
        $((LINES - 1)) "$LINES" "$__capture_st_line"
    return 0
}

__capture_st_reply() {  # what `hook post --status` printed: "status <commands> <hidden>" or "stopped"
    case "$1" in
        stopped) __capture_st_off=1 ;;
        'status '*)
            __capture_st_h=${1##* }
            __capture_st_n=${1#status }
            __capture_st_n=${__capture_st_n%% *}
            ;;
    esac
    return 0
}

__capture_st_resize() {  # the window changed size while the line is shown
    [ "$__capture_st_rows" -gt 0 ] && __capture_st_show
    return 0
}
