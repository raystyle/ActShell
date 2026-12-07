// splashshell Bun REPL integration — Bun implements Node's repl module,
// so this mirrors ShellIntegration/integration.js: monkey-patch
// displayPrompt to emit OSC 633 bytes before the visible "> ".
//
// Verified against bun 1.4.5 win32-x64 (2026-12-07):
//   - require("repl") resolves to bun's node-compatible implementation
//   - repl.start() / server.displayPrompt / server.context / server.eval
//     all present and callable
//   - server.eval callback path + top-level await + tempfile helper
//     resolve end-to-end
//   - repl.start() starts clean: no "Welcome to Bun" banner (that is a
//     `bun repl` CLI feature), so the OSC pipeline stays clean.
//
// OSC bytes are written out-of-band via process.stdout.write *before*
// the original displayPrompt paints the visible "> " (same reasoning as
// the node adapter: prompt-string OSC desyncs readline's width math vs
// ConPTY's cursor tracking on Windows, and OSC A must fire before the
// visible prompt or the prompt leaks into every command's response).

const repl = require("repl");
const fs = require("fs");

const ESC = "\x1b";
const BEL = "\x07";
const osc = (code) => `${ESC}]633;${code}${BEL}`;

let _splashshellFirstPrompt = true;
let _splashshellLastCwd = null;

function _splashshellOscPrefix() {
    const parts = [];
    if (!_splashshellFirstPrompt) {
        // Bun's REPL doesn't surface a per-expression exit code, so emit
        // D;0 unconditionally — same convention as node / python.
        parts.push(osc("D;0"));
    }
    _splashshellFirstPrompt = false;

    let cwd;
    try { cwd = process.cwd(); } catch { cwd = null; }
    if (cwd && cwd !== _splashshellLastCwd) {
        parts.push(osc("P;Cwd=" + cwd));
        _splashshellLastCwd = cwd;
    }

    parts.push(osc("A"));
    return parts.join("");
}

const VISIBLE_PROMPT = "> ";

const server = repl.start({
    prompt: VISIBLE_PROMPT,
    useColors: true,
    terminal: true,
    ignoreUndefined: false,
});

// Fire the very first PromptStart event manually so splashshell's worker
// observes it and flips _ready (the constructor's first displayPrompt ran
// with the plain prompt before this line executed). OSC is zero-width —
// it doesn't disturb the cursor readline just positioned.
process.stdout.write(_splashshellOscPrefix());

const _splashshellOriginalDisplayPrompt = server.displayPrompt.bind(server);
server.displayPrompt = function (preserveCursor) {
    // Emit OSC BEFORE the visible prompt so OSC A caps the command-output
    // window right before "> " — otherwise the prompt leaks into every
    // MCP response.
    process.stdout.write(_splashshellOscPrefix());
    return _splashshellOriginalDisplayPrompt(preserveCursor);
};

// Bun's node:repl port parses input as plain JavaScript — TypeScript
// annotations at the prompt die with "Unexpected token ':'" (unlike the
// `bun repl` CLI, which strips types). Retry design: input first goes
// through the ORIGINAL eval untouched (plain JS semantics stay
// byte-identical — no transpiler in the loop at all); only on a
// SyntaxError is the input retried through Bun.Transpiler (loader
// "tsx" also covers JSX) so TS-only syntax gets stripped to JS.
// Remaining quirk by design: a trailing bare identifier expression
// statement after a declaration ("const x: number = 42; x") is
// dropped as dead code by the bundler pass and the completion value
// comes back undefined — end TS bodies in a call or binary
// expression ("x + 0", "fn(x)", "JSON.stringify(x)") to keep the value.
const _splashshellOriginalEval = server.eval.bind(server);
const _splashshellTranspiler = new Bun.Transpiler({ loader: "tsx" });
server.eval = function (code, context, filename, callback) {
    _splashshellAppendHistory(code);
    _splashshellOriginalEval(code, context, filename, (err, result) => {
        if (err && err instanceof SyntaxError) {
            try {
                const js = _splashshellTranspiler.transformSync(code);
                return _splashshellOriginalEval(js, context, filename, callback);
            } catch {
                return callback(err, undefined);
            }
        }
        callback(err, result);
    });
};

// Persist command history to bun's own ~/.bun_repl_history so up-arrow
// recall survives across sessions (bun's readline writes this file for
// hand-typed input, but PTY-injected lines from splashshell bypass its
// history append — same gap the node adapter documents via
// history_filter). Skips splashshell's own plumbing (the tempfile
// invocation lines) so the file stays a clean record of what was
// actually evaluated. Trailing newline is stripped before the check
// because bun's readline feeds eval the line including its terminator.
const os = require("os");
const _splashshellHistoryPath = os.homedir() + "/.bun_repl_history";
function _splashshellAppendHistory(line) {
    const entry = line.replace(/[\r\n]+$/, "");
    if (!entry) return;
    if (entry.startsWith("await _splashshell_exec_file(")) return;
    try {
        fs.appendFileSync(_splashshellHistoryPath, entry + "\n");
    } catch {
        // History persistence is best-effort — never fail the eval for it.
    }
}

// Multi-line command delivery: splashshell writes the body to a tempfile
// and sends `await _splashshell_exec_file(String.raw\`path\`)` as one line.
// Re-eval through the patched server.eval (TS stripped on the way in) so
// top-level const/let/class land in the REPL context the way directly
// typed input does. The finally block deletes the tempfile so interrupted
// commands don't leak files. Attached to server.context (the REPL's
// evaluation context) — bun's REPL resolves identifiers against
// server.context, not global.
server.context._splashshell_exec_file = function (p) {
    return new Promise((resolve, reject) => {
        let body;
        try {
            body = fs.readFileSync(p, "utf8");
        } catch (err) {
            try { fs.unlinkSync(p); } catch {}
            return reject(err);
        }
        server.eval(body, server.context, p, (err, result) => {
            try { fs.unlinkSync(p); } catch {}
            if (err) reject(err);
            else resolve(result);
        });
    });
};

// Self-delete the integration tempfile. Bun has already read this file
// into memory and compiled it by the time this line executes, so the
// unlink is safe on Windows (and a no-op if the file is already gone).
try { fs.unlinkSync(__filename); } catch {}

// Generic preloader driven by the SPLASHSHELL_PRELOAD environment
// variable — same convention as integration.js (node) and
// integration.py (python). Bun's require() resolves node_modules
// exactly like node's, and TS-only packages work because require goes
// through bun's transpiler. Bound on server.context (the REPL's
// resolution surface), best-effort on failure.
for (const _spec of (process.env.SPLASHSHELL_PRELOAD || "").split(",")) {
    const spec = _spec.trim();
    if (!spec) continue;
    let modName = spec, alias = spec;
    const asIdx = spec.lastIndexOf(" as ");
    if (asIdx >= 0) {
        modName = spec.slice(0, asIdx).trim();
        alias = spec.slice(asIdx + 4).trim();
    }
    try {
        server.context[alias] = require(modName);
    } catch (err) {
        process.stderr.write(`[splashshell] preload skipped: ${spec}: ${err.message}\n`);
    }
}