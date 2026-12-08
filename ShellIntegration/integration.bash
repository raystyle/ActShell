# actshell shell integration for bash
# Injects OSC 633 escape sequences for command lifecycle tracking.
# Sourced automatically by actshell console worker.

# Guard against double-sourcing
if [[ "$__ACTSHELL_INJECTED" == "1" ]]; then
    return
fi
__ACTSHELL_INJECTED=1

# Save original PROMPT_COMMAND
__rp_original_prompt_command="$PROMPT_COMMAND"

# Emit OSC 633 sequence: \e]633;{code}[;{data}]\a
__rp_osc() {
    printf '\e]633;%s\a' "$1"
}

__rp_emit_c_pending=0

# Precmd: runs before each prompt via PROMPT_COMMAND. Emits OSC 633 D
# (CommandFinished with exit code), P (cwd), A (PromptStart) so the
# proxy tracker can close out the command just resolved. OSC D fires
# unconditionally — even if no command ran this cycle (empty Enter,
# Ctrl+C at idle prompt), the tracker's _commandStart gate will keep
# stray emissions from spuriously resolving.
__rp_precmd() {
    local exit_code=$?

    __rp_osc "D;$exit_code"
    __rp_osc "P;Cwd=$(pwd)"
    __rp_osc "A"

    if [[ -n "$__rp_original_prompt_command" ]]; then
        # The user's own PROMPT_COMMAND can run real commands (session
        # trackers, vcs_info shellers) whose DEBUG-trip fires would
        # consume the pending C AFTER our A — the tracker then sees a
        # user-command-start with no closing prompt and stays busy
        # forever (observed: Ubuntu 3008 session hook, TERM-aware).
        # Prompt-hook commands are not command starts; disarm around
        # the eval.
        __rp_emit_c_pending=0
        eval "$__rp_original_prompt_command"
    fi

    # Arm OSC C for the next user command. The DEBUG trap below fires it
    # right before bash runs the first simple command of that submission,
    # which is exactly the boundary the proxy tracker treats as "real
    # command output starts here".
    __rp_emit_c_pending=1
}

# DEBUG trap: fires before every top-level simple command bash is about
# to execute. Emit OSC 633 C exactly once per armed prompt cycle — the
# BASH_COMMAND guard skips the bash-triggered call to __rp_precmd
# itself, which would otherwise inject a spurious OSC C between the
# previous command's output and the next prompt redraw.
#
# Why DEBUG trap instead of PS0:
#   PS0 is cleaner (single expansion-time hook, no recursion risk) but
#   was only added in bash 4.4. macOS ships /bin/bash at 3.2 (last GPLv2
#   release Apple is willing to bundle), where PS0 is silently ignored
#   — producing a actshell worker that emits OSC D/P/A but never OSC C,
#   which leaves the tracker's resolve-on-PromptStart gate permanently
#   unmet and every AI command hitting the full execute timeout. DEBUG
#   works back to bash 2.x so this path covers every bash actshell can
#   plausibly run against.
#
# `set -T` (functrace) is intentionally NOT enabled: we want DEBUG to
# fire for top-level user commands only. Without functrace, inner
# commands inside __rp_precmd / __rp_osc don't fire DEBUG, so we get
# the filter behaviour "for free" instead of needing to enumerate
# every helper name in the BASH_COMMAND guard.
__rp_debug() {
    (( __rp_emit_c_pending )) || return
    [[ "$BASH_COMMAND" == "__rp_precmd" ]] && return
    # PS1 command substitutions (distro session hooks, vcs_info callers)
    # run in subshells that inherit this trap; letting them consume the
    # pending flag emits a stray C AFTER the prompt's A — user-busy
    # tracking then sees a command start with no closing prompt (worker
    # boots permanently busy), and the next real command finds the flag
    # already spent (C never fires at its start; the AI command starves
    # on the C-gated capture window). Only top-level main-shell
    # commands arm/fire the C.
    (( BASH_SUBSHELL )) && return
    __rp_emit_c_pending=0
    __rp_osc "C"
}

PROMPT_COMMAND="__rp_precmd"

# OSC C emission route, by bash version:
#
# bash >= 4.4 — PS0. It expands exactly once per real submission, right
# after readline accepts the line and BEFORE bash executes it: the
# precise command-start boundary, with no trap in play at all. Empty
# submissions (the worker's ready-phase Enter kick) don't expand PS0, so
# an empty cycle can never emit a stray C. Most importantly, distro
# prompt integrations that run command substitutions at prompt render
# time (systemd's OSC 3008 hook — PS1 substitution on Ubuntu's bash 5.2,
# PS0 on bash 5.3 boxes) cannot touch this route: without our DEBUG trap
# installed, their substitutions are invisible to us.
#
# bash < 4.4 (macOS /bin/bash 3.2) — the DEBUG trap fallback. PS0 is
# silently ignored there, and a bash without OSC C leaves the tracker's
# resolve gate permanently unmet (every AI command times out). The trap
# carries the BASH_SUBSHELL guard: on bash 5.2 the prompt-hook
# substitutions run in subshells that inherit the trap, and without the
# guard each prompt render fires a stray C after the A (stream order
# D,P,A,C) that wedges user-busy tracking permanently.
if (( BASH_VERSINFO[0] > 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] >= 4) )); then
    __rp_ps0_emit_c() { __rp_osc "C"; }
    PS0="\$(__rp_ps0_emit_c)${PS0:-}"
else
    trap __rp_debug DEBUG
fi

# Initial marker — emitted once at integration load so the proxy tracker
# can distinguish "shell still starting up" from "shell ready for the
# first user command". The initial OSC A from __rp_precmd's first prompt
# cycle flips the tracker's _shellReady flag.
__rp_osc "B"
# Disarm the DEBUG trap's pending flag at source exit (trap route only;
# no-op on the PS0 route): this file itself is the startup's last
# top-level command, and the worker's ready-phase Enter kick that
# follows is an empty submission — an empty cycle must not consume (or
# queue) a C. The first real prompt cycle re-arms via __rp_precmd.
__rp_emit_c_pending=0
