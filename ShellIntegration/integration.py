# splashshell Python REPL integration — installs OSC 633 emission into sys.ps1
# so splashshell can track command boundaries the same way it does for pwsh / bash.
#
# Event sequence per command (after the first prompt):
#   >>> user types something → Enter →
#   Python reads + compiles + execs the statement →
#   output is written to stdout →
#   the prompt re-renders by calling str(sys.ps1) →
#   our __str__ returns "OSC D;0  OSC P;Cwd=...  OSC A  >>> " →
#   splashshell's OscParser sees the markers and resolves the command.
#
# No OSC B / OSC C — Python has no stdlib-level pre-input hook, and we
# paper over the missing "command started" marker by having the worker
# call SkipCommandStartMarker (same trick used for cmd.exe which has the
# same limitation). Input echo is stripped deterministically from the
# captured window using the byte-match strategy.
#
# Exit codes: Python REPL has no per-expression exit code, so OSC D
# always carries 0. Exceptions print a traceback to stderr but the
# prompt still comes back, which is how splashshell detects completion.
#
# Command history: the C-level interactive loop (plain `python -i`)
# exposes no Python-level hook for submitted lines — audit "compile"
# events fire with src=None from the C loop, sys.stdin wrappers are
# bypassed, and linecache is not populated. So this script ends by
# taking over the loop with code.InteractiveConsole: interact() reads
# sys.ps1 / sys.ps2 dynamically at each iteration (so the OSC-emitting
# prompts render unchanged), and every submitted line passes through
# push() where we append it to ~/.python_history — CPython's basic REPL
# on Windows persists no history at all, so this gives up-arrow recall
# a durable cross-session record. The takeover must hard-exit the
# process when its loop ends (EOF / exit()) because `python -i`'s own
# C-level loop would otherwise render a duplicate prompt after falling
# through.

import sys
import os
import code as _code
from importlib import import_module as _import_module

_SP_ESC = "\x1b"
_SP_BEL = "\x07"

def _sp_osc(code):
    return "{esc}]633;{code}{bel}".format(esc=_SP_ESC, code=code, bel=_SP_BEL)


_sp_last_cwd = None
_sp_first_prompt = True


class _SplashShellPS1:
    """sys.ps1 replacement — Python re-evaluates str(sys.ps1) on every
    prompt render when the object isn't a plain str, so __str__ becomes
    our per-prompt hook. See sys.ps1 docs:
    "If a non-string object is assigned to either variable, its str()
     is re-evaluated each time the interpreter prepares to read a new
     interactive command."
    """

    def __str__(self):
        # Same convention as the node adapter: OSC bytes go OUT-OF-BAND via
        # sys.stdout.write, and the returned prompt string is a clean
        # ">>> ". On Windows (no GNU readline) the inline form works, but
        # under Unix readline the ESC byte opening each OSC sequence is
        # consumed by readline's own escape processing on the raw tty —
        # the visible payload leaks as literal "]633;P;Cwd=..." and the
        # worker never sees a legal OSC (it needs the ESC intro to
        # recognize the sequence). Out-of-band writes bypass readline
        # entirely, exactly why integration.js writes its OSC before
        # displayPrompt rather than inside the prompt string.
        global _sp_last_cwd, _sp_first_prompt
        osc_parts = []
        if not _sp_first_prompt:
            # A command just finished. Python doesn't surface a useful
            # per-expression exit code here, so emit D;0 unconditionally.
            osc_parts.append(_sp_osc("D;0"))
        _sp_first_prompt = False

        try:
            cwd = os.getcwd()
        except OSError:
            cwd = None
        if cwd is not None and cwd != _sp_last_cwd:
            osc_parts.append(_sp_osc("P;Cwd=" + cwd))
            _sp_last_cwd = cwd

        osc_parts.append(_sp_osc("A"))
        try:
            sys.stdout.write("".join(osc_parts))
            sys.stdout.flush()
        except Exception:
            pass  # best-effort: never fail the prompt for OSC plumbing
        return ">>> "


class _SplashShellPS2:
    """Continuation prompt ('... '). No markers — continuation lines are
    part of a multi-line input, not command boundaries."""

    def __str__(self):
        return "... "


sys.ps1 = _SplashShellPS1()
sys.ps2 = _SplashShellPS2()


# --- command history persistence ---

_sp_history_path = os.path.join(os.path.expanduser("~"), ".python_history")

def _sp_append_history(entry):
    entry = entry.rstrip("\r\n")
    if not entry:
        return
    # The tempfile invocation line is plumbing, not history — the body
    # is recorded by _splashshell_exec_file below.
    if entry.startswith("_splashshell_exec_file("):
        return
    try:
        with open(_sp_history_path, "a", encoding="utf-8") as f:
            f.write(entry + "\n")
    except OSError:
        pass


class _SplashShellConsole(_code.InteractiveConsole):
    def push(self, line):
        _sp_append_history(line)
        return super().push(line)


def _splashshell_exec_file(path):
    """Exec a splashshell-written tempfile in the REPL's __main__ scope, then
    delete it. Used by splashshell's multi-line command delivery path:
    instead of typing a def/class/if block into the REPL (which the
    parser-based REPL would need a trailing blank line to close), splashshell
    writes the whole block to a tempfile and sends
    _splashshell_exec_file(r"...") as a single-line call. Definitions leak
    into the REPL namespace because we pass globals() as the exec
    namespace — same as if the user had typed them directly. The body is
    appended to history here (one entry per block).
    """
    import os as _os
    try:
        with open(path, "rb") as f:
            src = f.read().decode("utf-8", "replace")
        _sp_append_history(src)
        code = compile(src, path, "exec")
        exec(code, globals())
    finally:
        try:
            _os.unlink(path)
        except Exception:
            pass


# Self-delete the tempfile so a long-running splashshell process doesn't
# leave stale integration files scattered across TEMP. On Windows,
# Python has already closed the file by the time this line runs (the
# script is read into memory and compiled before execution begins).
try:
    os.unlink(__file__)
except Exception:
    pass

# Generic preloader driven by the SPLASHSHELL_PRELOAD environment
# variable (set via the adapter YAML's process.env block — no script
# edit needed to change what gets preloaded). Format: comma-separated
# "module [as alias]" entries, e.g. "polars as pl, pandas as pd".
# Best-effort: a module that isn't installed prints a stderr note and
# the REPL comes up with the rest of the list loaded.
_preload_raw = os.environ.get("SPLASHSHELL_PRELOAD", "")
for _spec in (_s.strip() for _s in _preload_raw.split(",")):
    if not _spec:
        continue
    if " as " in _spec:
        _mod_name, _alias = (p.strip() for p in _spec.split(" as ", 1))
    else:
        _mod_name, _alias = _spec, _spec
    try:
        # import_module, not __import__: __import__("a.b") returns the
        # top-level package "a", so "scipy.stats as st" would bind the
        # wrong object.
        globals()[_alias] = _import_module(_mod_name)
    except Exception as _e:  # noqa: BLE001 (preload must never kill the REPL)
        print(f"[splashshell] preload skipped: {_spec}: {_e}", file=sys.stderr)

# Take over the interactive loop. globals() is __main__'s dict — the same
# namespace the C loop would evaluate user lines in — so state persists
# exactly as with a plain `python -i`. locals=globals() keeps the takeover
# loop evaluating user lines in __main__'s namespace — the same namespace
# _splashshell_exec_file and everything defined in this script live in;
# with locals=None the console gets its own dict and the tempfile
# invocation line can't see the helper. SystemExit from exit() escapes
# interact(); the C-level loop of `python -i` swallows SystemExit, so
# hard-exit here instead of falling through to a duplicate prompt.
_sp_console = _SplashShellConsole(locals=globals())
try:
    _sp_console.interact(banner="", exitmsg="")
except SystemExit:
    pass
os._exit(0)