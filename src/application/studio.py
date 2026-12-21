"""Local snippet runner. Only the child process loads interpreter runtimes."""
import difflib
import json
import re
from pathlib import Path
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[2]
WASM = ROOT / ".aeg_workspace/python.wasm"
GATE = threading.BoundedSemaphore(1)
MAX_OUTPUT = 16384


def python_run(source):
    import wasmtime as w

    config = w.Config()
    config.consume_fuel = True
    config.cache = True
    engine = w.Engine(config)
    module = w.Module.from_file(engine, str(WASM))
    output = bytearray()

    def write(chunk):
        output.extend(chunk[:MAX_OUTPUT - len(output)])
        return len(chunk)

    wasi = w.WasiConfig()
    wasi.argv = ["python", "-I", "-S", "-B", "-c", source]
    wasi.stdout_custom = write
    wasi.stderr_custom = write
    with w.Store(engine) as store:
        store.set_limits(memory_size=96 * 1024 * 1024)
        store.set_fuel(350_000_000)
        store.set_wasi(wasi)
        linker = w.Linker(engine)
        linker.define_wasi()
        instance = linker.instantiate(store, module)
        ok = True
        try:
            instance.exports(store)["_start"](store)
        except w.ExitTrap as exc:
            ok = exc.code == 0
        except w.Trap:
            return False, "Python reached its execution limit or stopped unexpectedly."
    return ok, output.decode(errors="replace")


def javascript_run(source):
    import quickjs

    ctx = quickjs.Context()
    ctx.set_time_limit(2)
    ctx.set_memory_limit(32 * 1024 * 1024)
    ctx.eval("""let output = '';
        const console = {log(...values) {
            output = (output + values.map(x => typeof x==='object'?JSON.stringify(x):String(x)).join(' ')+'\\n').slice(0,16384);
        }};
        console.warn = console.error = console.log;
    """)
    try:
        ctx.eval(source)
        return True, ctx.eval("String(output)")[:MAX_OUTPUT]
    except quickjs.JSException as exc:
        return False, str(exc)[:MAX_OUTPUT]


def handle(data):
    op, source = data.get("operation"), data.get("source")
    if not isinstance(source, str) or len(source.encode()) > 64000:
        raise ValueError("Choose a source file up to 64 KB.")
    if op in {"diff", "patch"}:
        original = data.get("original")
        if not isinstance(original, str) or len(original.encode()) > 64000:
            raise ValueError("Original file is too large.")
        name = data.get("name", "")
        if op == "patch":
            if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_ ./-]{0,239}", name)
                    or any(part.casefold() in ("", ".", "..", ".git") or part.endswith((" ", ".")) for part in name.split("/"))):
                raise ValueError("Use a simple repository-relative file name.")
            before, after = "a/" + name, "b/" + name
            if data.get("new") is True:
                if original:
                    raise ValueError("A new file requires an empty baseline.")
                before = "/dev/null"
        else:
            before, after = "original", "edited"
        if max(original.count("\n"), source.count("\n")) > 4000:
            raise ValueError("Diff is limited to 4,000 lines per file.")
        lines = difflib.unified_diff(original.splitlines(True), source.splitlines(True),
                                     fromfile=before, tofile=after)
        output = "".join(line if line.endswith("\n") else line+"\n\\ No newline at end of file\n" for line in lines)
        if op == "patch" and before == "/dev/null":
            output = f"diff --git a/{name} b/{name}\nnew file mode 100644\n" + output
        return {"output": output, "ok": True}
    language = data.get("language")
    if language not in ("python", "javascript") or op not in ("check", "run"):
        raise ValueError("Choose Python or JavaScript.")
    if not GATE.acquire(False):
        raise ValueError("Another snippet is running.")
    try:
        result = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve())],
                                input=json.dumps(data), capture_output=True, timeout=15, text=True)
        if result.returncode:
            raise ValueError("Runner unavailable. Check local runtime installation.")
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Snippet stopped at the 15 second limit.") from exc
    finally:
        GATE.release()


if __name__ == "__main__":
    request = json.load(sys.stdin)
    text = request["source"]
    try:
        if request["operation"] == "check":
            if request["language"] == "python":
                compile(text, "snippet.py", "exec")
            else:
                import quickjs
                ctx = quickjs.Context()
                ctx.set_memory_limit(32 * 1024 * 1024)
                ctx.set_time_limit(2)
                ctx.eval("new Function(" + json.dumps(text) + ")")
            success, out = True, "Syntax check passed."
        else:
            success, out = (python_run if request["language"] == "python" else javascript_run)(text)
    except Exception as exc:
        success, out = False, str(exc)[:500]
    print(json.dumps({"ok": success, "output": out[:MAX_OUTPUT], "truncated": len(out) >= MAX_OUTPUT}))
