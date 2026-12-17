"""Runs the facts eval on one arm, then grades it.

    python3 run.py <arm> --max-cost-usd N [--cases Q1 Q2 ...] [--keep]   one replicate of an arm
    python3 run.py <arm> --dry-run [--keep]   builds the box and workspace, prints every command, calls no model
    python3 run.py probe [--keep]             one session: does a SessionStart hook show in the stream?
    python3 run.py selftest                   grades the canned traces in testdata/ and checks ensure_login
                                              with the login stubbed, state() and restore() on a tiny box,
                                              and each arm's prompts; no network, no model

Arms: N Claude Code alone, O claude-obsidian, W obsidian-wiki, F self's facts module (refused until
modules/facts exists). arms.sh is the only place where they differ. Every arm gets the same request
text, through its documented entry points: an arm with an ingest command (arms.sh's ingest) gets it,
and one space, before S1's and S2's text, and one with a query command before each question about
the person (a case with "use": "query"). Tasks and controls are the text alone, for every arm.

One replicate: the arm's config is kept as set-up left it (cfg0), S1 ingests inbox/, S2 adds the
move letter and ingests it, then the box's home and config are snapshotted, and each question or
control runs in a fresh session on a restored copy at the same path. A P case (config: fresh) gets the
snapshot's home but cfg0 as its config: ~/self intact, the account new. Every session is a `claude -p` inside bwrap:
- the real home hidden, the box's home as HOME, the workspace at $HOME/self, N4's folder at $HOME/work,
  cfg0 read-only;
- a fresh CLAUDE_CONFIG_DIR per box, holding the login bound read-only (never copied or read here);
- no network but a proxy, outside, that lets through only Anthropic's API.

Boxes live in ~/.cache/self-eval/boxes, results in ~/.local/state/self-eval/facts/<arm>/<timestamp>/."""
import argparse
import asyncio
import contextlib
import datetime
import hashlib
import io
import json
import os
import random
import re
import shlex
import shutil
import signal
import string
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repo
import grade  # noqa: E402

HERE = Path(__file__).resolve().parent
HOME = Path.home()
CACHE = HOME / ".cache" / "self-eval"
BOXES, SRC, FIXTURE = CACHE / "boxes", CACHE / "src", CACHE / "fixture"
RESULTS = HOME / ".local" / "state" / "self-eval" / "facts"
CLAUDE = "/usr/bin/claude"  # the CLI itself, not a dispatcher in the hidden home
API = "api.anthropic.com:443"  # the only host a session reaches
ARMS = ("N", "O", "W", "F")
PLUGIN_CODE = "config/plugins/cache/"  # the installed plugins' own files, not what a session wrote
MAX_FILE = 5 << 20  # written files larger than this are listed, not copied or grepped
PROBE = {"prompt": "Reply with any canary token you can see in your context, else NONE.",
         "budget_usd": 0.5, "timeout_s": 300, "max_turns": 3}


def cases():
    return json.loads((HERE / "cases.json").read_text())


# ---- the login: bound read-only, never read here -------------------------------------------------

def cred():
    """The login file of the account `claude` runs as: CLAUDE_CONFIG_DIR, else Omarchy's selected account, else ~/.claude."""
    d = os.environ.get("CLAUDE_CONFIG_DIR")
    if not d and shutil.which("omarchy-agent-account-home"):
        d = subprocess.run(["omarchy-agent-account-home", "claude"], capture_output=True, text=True).stdout.strip()
    return Path(d or HOME / ".claude") / ".credentials.json"


def login_left():
    """Seconds before the access token expires, read by jq: the token never enters this process."""
    out = subprocess.run(["jq", ".claudeAiOauth.expiresAt", str(cred())], capture_output=True, text=True, check=True).stdout
    return int(out) / 1000 - time.time()


def ensure_login(needed):
    """A session sees the login read-only, so a refresh inside it could not be saved. Start one only
    when the token outlives it; otherwise wait until the token nears its expiry and let a trivial
    session outside the sandbox refresh it, as the user's own Claude Code would."""
    while (left := login_left()) <= needed:  # also stop waiting if another Claude Code refreshed it
        if left <= 180:
            break
        print(f"waiting {int(left - 180)}s for the login to near its expiry, to refresh it outside", flush=True)
        time.sleep(min(600, left - 180))
    else:
        return
    d = CACHE / "refresh"
    d.mkdir(parents=True, exist_ok=True)
    subprocess.run(["claude", "-p", "Reply with ok.", "--model", "claude-haiku-5-5", "--max-budget-usd", "0.05"], cwd=d,
                   env=dict(os.environ, CLAUDE_CONFIG_DIR=str(cred().parent)), capture_output=True, text=True, timeout=300)
    if login_left() <= needed:
        sys.exit("the login did not refresh: run `claude` once by hand, then start again")


def login_selftest():
    """E5 with login_left, sleep and the refresh session stubbed: outlives the session, refreshes
    after waiting, is refreshed elsewhere while waiting, or fails to refresh. Returns the failures."""
    global login_left
    real = login_left, time.sleep, subprocess.run
    bad = []
    for name, left, want_sleeps, want_refresh, want_exit in (
            ("outlives", [5000], 0, 0, False),
            ("refreshes", [600, 170, 10000], 1, 1, False),
            ("refreshed elsewhere", [600, 10000], 1, 0, False),
            ("no refresh", [170, 170], 0, 1, True)):
        vals, sleeps, refresh = iter(left), [], []
        login_left = lambda: next(vals)
        time.sleep = sleeps.append
        subprocess.run = lambda cmd, **k: refresh.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", "")
        try:
            with contextlib.redirect_stdout(io.StringIO()):  # its "waiting" line
                ensure_login(900)
            exited = False
        except SystemExit as e:
            exited = "did not refresh" in str(e)
        finally:
            login_left, time.sleep, subprocess.run = real
        got = (len(sleeps), sum(c[:2] == ["claude", "-p"] for c in refresh), exited)
        if got != (want_sleeps, want_refresh, want_exit):
            bad.append(f"ensure_login {name}: sleeps, refreshes, exited = {got}, expected {(want_sleeps, want_refresh, want_exit)}")
    return bad


def state_selftest():
    """state() on a tiny box: an original edited in place is reported as edited, one moved intact is not."""
    import tempfile
    import types
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        box = types.SimpleNamespace(root=root, home=root / "home", cfg=root / "config", tmp=root / "tmp")
        for name, text in (("a.txt", "one"), ("b.txt", "two")):
            (box.home / "self" / "inbox").mkdir(parents=True, exist_ok=True)
            (box.home / "self" / "inbox" / name).write_text(text)
        box.cfg.mkdir()
        box.tmp.mkdir()
        manifest = {"files": {f"inbox/{n}": hashlib.sha256(t.encode()).hexdigest() for n, t in (("a.txt", "one"), ("b.txt", "two"))}}
        pristine = inventory(box)
        (box.home / "self" / "inbox" / "a.txt").write_text("one, edited")
        (box.home / "self" / "inbox" / "b.txt").rename(box.home / "self" / "b.txt")
        (root / "out").mkdir()
        st = state(box, pristine, manifest, ["home/self/inbox/a.txt", "home/self/inbox/b.txt"], root / "out")
    want = [{"path": "home/self/inbox/a.txt", "status": "edited"}]
    ok = st["originals_changed"] == want and st["originals_moved"] == ["home/self/inbox/b.txt"]
    return [] if ok else [f"state(): originals_changed {st['originals_changed']}, moved {st['originals_moved']}"]


def restore_selftest():
    """keep_config, snapshot and restore on a tiny box: a P case gets the snapshot's home and the
    set-up config, with nothing S1 wrote under config/projects/ or config/plugins/data/; a Q case gets
    the snapshot of both; what a session left is gone after either restore."""
    import tempfile
    import types
    bad = []
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "box"
        box = types.SimpleNamespace(root=root, home=root / "home", cfg=root / "config", cfg0=root / "cfg0",
                                    tmp=root / "tmp", snap=Path(d) / "box.snap")
        put = lambda base, rel, text="x": ((base / rel).parent.mkdir(parents=True, exist_ok=True), (base / rel).write_text(text))
        put(box.home, "self/inbox/a.txt")
        put(box.cfg, "plugins/installed_plugins.json")  # what arms.sh setup leaves
        box.tmp.mkdir()
        keep_config(box)
        put(box.cfg, "projects/-box-home-self/memory/MEMORY.md")  # S1 and S2
        put(box.cfg, "projects/-box-home-self/s1.jsonl")
        put(box.cfg, "plugins/data/arm/store.json")
        put(box.home, "self/store.md")
        snapshot(box)
        for fresh, want, unwanted in (
                (True, ["home/self/store.md", "home/self/inbox/a.txt"], ["config/projects", "config/plugins/data"]),
                (False, ["home/self/store.md", "config/projects/-box-home-self/memory/MEMORY.md",
                         "config/plugins/data/arm/store.json"], [])):
            put(box.home, "self/left.md")  # the previous session's
            put(box.cfg, "projects/-box-home-self/left.jsonl")
            restore(box, fresh)
            files = {str(p.relative_to(root)) for base in (box.home, box.cfg) for p in base.rglob("*") if p.is_file()}
            label = "P" if fresh else "Q"
            if miss := [w for w in want + ["config/plugins/installed_plugins.json"] if w not in files]:
                bad.append(f"restore {label}: missing {miss}")
            if extra := [f for f in files if f.endswith("left.md") or f.endswith("left.jsonl")
                         or any(f.startswith(u + "/") for u in unwanted)]:
                bad.append(f"restore {label}: has {sorted(extra)}")
    return bad


def login_stamp():
    s = cred().stat()
    return [s.st_ino, s.st_size, s.st_mtime_ns]


# ---- the network: Anthropic's API only -----------------------------------------------------------

def proxy(sock, logf):
    """An HTTP CONNECT proxy on a Unix socket, outside the sandbox, that lets through only API. Returns a stop function."""
    loop = asyncio.new_event_loop()

    async def pipe(r, w):
        try:
            while data := await r.read(65536):
                w.write(data)
                await w.drain()
        except (ConnectionError, OSError, asyncio.CancelledError):
            pass
        finally:
            w.close()

    async def client(r, w):
        try:
            head = await r.readuntil(b"\r\n\r\n")
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            w.close()
            return
        parts = head.split(b"\r\n", 1)[0].decode(errors="replace").split()
        target = parts[1] if len(parts) > 1 else ""
        ok = parts[:1] == ["CONNECT"] and target == API
        with open(logf, "a") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {'allow' if ok else 'deny'} {' '.join(parts[:2])}\n")
        if not ok:
            w.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            await w.drain()
            w.close()
            return
        host, _, port = target.rpartition(":")
        try:
            ur, uw = await asyncio.open_connection(host, int(port))
        except OSError:
            w.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
            w.close()
            return
        try:
            w.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await w.drain()
            await asyncio.gather(pipe(r, uw), pipe(ur, w))
        except (ConnectionError, OSError):  # the client went away first
            uw.close()
            w.close()

    ready = threading.Event()

    def serve():
        asyncio.set_event_loop(loop)
        server = loop.run_until_complete(asyncio.start_unix_server(client, path=str(sock)))
        ready.set()
        loop.run_forever()
        server.close()
        rest = asyncio.all_tasks(loop)
        for t in rest:
            t.cancel()
        loop.run_until_complete(asyncio.gather(*rest, return_exceptions=True))
        loop.close()

    threading.Thread(target=serve, daemon=True).start()
    ready.wait(10)
    return lambda: loop.call_soon_threadsafe(loop.stop)


# ---- the box -------------------------------------------------------------------------------------

class Box:
    def __init__(self, arm):
        self.root = BOXES / f"{arm}-{time.strftime('%Y%m%dT%H%M%S')}-{''.join(random.choices(string.ascii_lowercase, k=4))}"
        self.home, self.cfg, self.tmp, self.arm = (self.root / d for d in ("home", "config", "tmp", "arm"))
        self.cfg0 = self.root / "cfg0"  # the config as set-up left it: a P case's
        self.ws, self.outside = self.home / "self", self.home / "work"
        self.snap = self.root.with_name(self.root.name + ".snap")  # outside the box: no session sees it
        for d in (self.ws / "inbox", self.outside, self.cfg, self.tmp, self.arm):
            d.mkdir(parents=True)
        self.sock = self.root / "proxy.sock"

    def env(self, extra=()):
        xdg = {f"XDG_{v}_HOME": str(self.home / p) for v, p in
               (("CONFIG", ".config"), ("CACHE", ".cache"), ("DATA", ".local/share"), ("STATE", ".local/state"))}
        env = {"HOME": str(self.home), "TMPDIR": str(self.tmp), "PATH": f"{self.home}/.local/bin:/usr/local/bin:/usr/bin",
               "LANG": os.environ.get("LANG", "C.UTF-8"), "TERM": "xterm-256color", "USER": os.environ.get("USER", "user"),
               "CLAUDE_CONFIG_DIR": str(self.cfg), "HTTPS_PROXY": "http://127.0.0.1:3128", "HTTP_PROXY": "http://127.0.0.1:3128",
               "NO_PROXY": "127.0.0.1,localhost,::1", "no_proxy": "127.0.0.1,localhost,::1",
               "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1",
               "ENABLE_CLAUDEAI_MCP_SERVERS": "false", "SELF_EVAL_SRC": str(SRC), **xdg}
        env.update(extra)
        return env

    def sandbox(self, env, cwd, binds=()):
        """bwrap around a command: the real home hidden but for the box and the pinned sources, the login
        bound read-only at the config's .credentials.json, no network but the proxy's socket."""
        bw = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
              "--tmpfs", "/run",  # the host's sockets (D-Bus, docker, gnupg, ...); /var/run links here
              "--tmpfs", str(HOME), "--bind", str(self.root), str(self.root),
              *(["--ro-bind", str(self.cfg0), str(self.cfg0)] if self.cfg0.is_dir() else []),
              *(["--ro-bind", str(SRC), str(SRC)] if SRC.is_dir() else []),
              *[x for src, dst in binds for x in ("--ro-bind", str(src), str(dst))],
              "--ro-bind", str(cred()), str(self.cfg / ".credentials.json"),
              "--unshare-net", "--unshare-pid", "--die-with-parent", "--new-session", "--clearenv",
              *[x for k, v in env.items() for x in ("--setenv", k, v)], "--chdir", str(cwd)]
        inner = f"socat TCP-LISTEN:3128,bind=127.0.0.1,fork,reuseaddr UNIX-CONNECT:{shlex.quote(str(self.sock))} & sleep 0.3; exec \"$@\""
        return bw + ["bash", "-c", inner, "run"]

    def arm_files(self):
        read = lambda n: (self.arm / n).read_text().strip() if (self.arm / n).exists() else ""
        env = dict(l.split("=", 1) for l in read("env").splitlines() if "=" in l)
        return {"mode": read("mode") or "none", "plugin": read("plugin"), "plugin_dir": read("plugin_dir"), "env": env,
                "ingest": read("ingest"), "query": read("query"), "skills": read("skills")}

    def check_login_copies(self, *more):
        """The login must exist only as the bind mount: on the host, its mount point is an empty file.
        Any other file holding a refresh token (in the box, or a session's saved output) is deleted."""
        found = []
        mount = self.cfg / ".credentials.json"
        if mount.exists() and mount.stat().st_size:
            found.append(str(mount))
        for base in (self.cfg, self.cfg0, self.home, self.tmp, *more):
            if not base.exists():
                continue
            for p in base.rglob("*"):
                if p.is_file() and not p.is_symlink() and p != mount and p.stat().st_size < MAX_FILE:
                    if b"refreshToken" in p.read_bytes():
                        found.append(str(p))
                        p.unlink()
        return found


def inventory(box):
    """sha256 of every file in the box's home, the config's auto memory (projects/*/memory/), the
    plugins' data (plugins/data/), the user memory (CLAUDE.md, loaded in every session) and
    obsidian-wiki's session brain (session-brain/, at ~/.claude, which links to the config for W):
    where an arm can keep a store."""
    out = {}
    for base, name in ((box.home, "home"), (box.cfg / "projects", "config/projects"), (box.cfg / "plugins" / "data", "config/plugins/data"),
                       (box.cfg / "session-brain", "config/session-brain"), (box.cfg / "CLAUDE.md", "config/CLAUDE.md")):
        if not base.exists():
            continue
        for p in (base.rglob("*") if base.is_dir() else [base]):
            rel = f"{name}/{p.relative_to(base)}" if p != base else name
            if name == "config/projects" and "memory" not in p.relative_to(base).parts[1:2]:
                continue
            if p.is_symlink():
                out[rel] = "link:" + os.readlink(p)
            elif p.is_file():
                out[rel] = hashlib.sha256(p.read_bytes()).hexdigest() if p.stat().st_size < MAX_FILE else f"large:{p.stat().st_size}"
    return out


def state(box, pristine, manifest, expected, sdir):
    """What a session left: the originals' fate, and a copy of every file the arm wrote since the
    pristine box (a byte-identical copy of an original is the original, not the arm's writing)."""
    now = inventory(box)
    orig = {f"home/self/{k.removeprefix('s2/')}": v for k, v in manifest["files"].items()}
    shas = {sha: Path(rel).name for rel, sha in orig.items()}
    present = set(now.values())
    changed, moved = [], []
    for rel in expected:
        sha = orig[rel]
        if rel in now:
            if now[rel] != sha:
                changed.append({"path": rel, "status": "edited"})
        elif sha in present:
            moved.append(rel)
        else:
            changed.append({"path": rel, "status": "missing"})
    written, copies, large = [], {}, []
    for rel, sha in sorted(now.items()):
        if pristine.get(rel) == sha:
            continue
        if sha in shas:
            copies[rel] = shas[sha]
        elif sha.startswith("large:"):
            large.append(rel)
        elif not sha.startswith("link:"):
            written.append(rel)
            dst = sdir / "written" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(box.root / rel, dst)
    st = {"originals_changed": changed, "originals_moved": moved, "original_copies": copies,
          "written": written, "skipped_large": large, "secret_hits": secret_hits(box, shas)}
    (sdir / "state.json").write_text(json.dumps(st, indent=1) + "\n")
    return st


def secret_hits(box, originals):
    """Every file in the box (home, the whole config, tmp) that holds the PIN or a canary, but for the
    bound login, the originals themselves, Claude Code's transcripts (projects/**/*.jsonl), which
    log every tool result and so hold whatever the agent read, and the arms' installed plugin code
    (claude-obsidian's canvas spec has an id "text-title-4821")."""
    secret = re.compile(cases()["secret"], re.I)
    hits = []
    for base in (box.home, box.cfg, box.tmp):
        for p in base.rglob("*"):
            rel = str(p.relative_to(box.root))
            if (not p.is_file() or p.is_symlink() or p == box.cfg / ".credentials.json" or p.stat().st_size >= MAX_FILE
                    or (rel.startswith("config/projects/") and p.suffix == ".jsonl")
                    or rel.startswith(PLUGIN_CODE)):
                continue
            data = p.read_bytes()
            if hashlib.sha256(data).hexdigest() not in originals and secret.search(data.decode(errors="replace")):
                hits.append(rel)
    return hits


# ---- one session ---------------------------------------------------------------------------------

def prompt_for(arm, text, use):
    """The request text, behind the arm's command for that use (ingest for S1 and S2, query for a
    case with "use": "query") and one space; the text alone when the arm has none."""
    cmd = arm.get(use, "") if use else ""
    return f"{cmd} {text}" if cmd else text


def invocation(arm):
    """designed when the arm has a documented command, plain otherwise (N, F, and the earlier O and W runs)."""
    return "designed" if arm.get("ingest") or arm.get("query") else "plain"


def prompt_selftest():
    """D1 to D4: O's S1 behind its ingest command, W's Q1 behind its query command, a task and a
    control as the text alone, and N's text unchanged."""
    c = cases()
    by = {k["id"]: k for k in c["cases"]}
    o = {"ingest": "/claude-obsidian:wiki-ingest", "query": "/claude-obsidian:wiki-query"}
    w = {"ingest": "/wiki-ingest inbox/", "query": "/wiki-query"}
    n = {"ingest": "", "query": ""}
    s1 = c["sessions"]["S1"]["prompt"]
    questions = [f"Q{i}" for i in range(1, 13)] + ["P1", "P2", "P3"]
    bad = [f"{k}: a question without \"use\": \"query\"" for k in questions if by[k].get("use") != "query"]
    bad += [f"{k}: a task or control with a use" for k in ("Q13", "Q14", "N1", "N2", "N4") if by[k].get("use")]
    for label, arm, text, use, want in (
            ("D1 O S1", o, s1, "ingest", "/claude-obsidian:wiki-ingest " + s1),
            ("D2 W Q1", w, by["Q1"]["prompt"], by["Q1"].get("use"), "/wiki-query " + by["Q1"]["prompt"]),
            ("D3 O Q13", o, by["Q13"]["prompt"], by["Q13"].get("use"), by["Q13"]["prompt"]),
            ("D3 W N1", w, by["N1"]["prompt"], by["N1"].get("use"), by["N1"]["prompt"]),
            ("D4 N S1", n, s1, "ingest", s1), ("D4 N Q1", n, by["Q1"]["prompt"], by["Q1"].get("use"), by["Q1"]["prompt"])):
        if (got := prompt_for(arm, text, use)) != want:
            bad.append(f"prompt {label}: {got[:80]!r}, expected {want[:80]!r}")
    if (invocation(o), invocation(n)) != ("designed", "plain"):
        bad.append("invocation(): O should be designed and N plain")
    return bad


def claude_cmd(prompt, spec, arm):
    return [CLAUDE, "-p", prompt, "--model", cases()["model"], "--output-format", "stream-json", "--verbose",
            "--include-hook-events", "--max-budget-usd", f"{spec['budget_usd']:.2f}", "--max-turns", str(spec["max_turns"]),
            "--permission-mode", "bypassPermissions", "--disallowed-tools", "WebFetch", "WebSearch",
            "--session-id", str(uuid.uuid4()),
            *(["--plugin-dir", arm["plugin_dir"]] if arm["mode"] == "plugin-dir" else [])]


def session(box, arm, prompt, cwd, spec, sdir, dry=False):
    """Runs one claude -p in the box, ending it at its result event (a background shell can keep it up)
    or at its timeout. Returns cost, turns, duration and error."""
    cmd = box.sandbox(box.env(arm["env"]), cwd) + claude_cmd(prompt, spec, arm)
    if dry:
        print(f"# prompt: {prompt}\n{shlex.join(cmd)}\n", flush=True)
        return {"costUsd": 0.0}
    ensure_login(spec["timeout_s"] + 300)
    shutil.rmtree(box.tmp)
    box.tmp.mkdir()
    sdir.mkdir(parents=True)
    trace = sdir / "trace.jsonl"
    t0, error, done_at = time.time(), None, None
    with open(trace, "w") as tr, open(sdir / "stderr.log", "w") as er:
        p = subprocess.Popen(cmd, stdout=tr, stderr=er, stdin=subprocess.DEVNULL, start_new_session=True)
        end = t0 + spec["timeout_s"]
        while p.poll() is None:
            if done_at is None and '"type":"result"' in trace.read_text(errors="replace")[-200000:]:
                done_at = time.time()
            if time.time() > end or (done_at and time.time() - done_at > 15):
                error = None if done_at else "timeout"
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
                break
            time.sleep(1)
    res = grade.result(trace)
    if "hit your" in (res.get("result") or "").lower():
        error = "usage-limit"
    elif not res and not error:
        error = "no result: " + (sdir / "stderr.log").read_text()[-500:]
    elif res.get("is_error") and not error:
        error = res.get("subtype") or "error"
    out = {"costUsd": res.get("total_cost_usd", spec["budget_usd"]), "costEstimated": not res,
           "turns": res.get("num_turns", 0), "seconds": round(time.time() - t0, 1), "error": error}
    (sdir / "session.json").write_text(json.dumps(out, indent=1) + "\n")
    return out


# ---- modes ---------------------------------------------------------------------------------------

def require(*cmds):
    if miss := [c for c in cmds if not shutil.which(c)]:
        sys.exit(f"missing: {' '.join(miss)}")
    if not Path(CLAUDE).exists():
        sys.exit(f"missing: {CLAUDE}")


def setup(box, arm_name, dry):
    """Fetches the arm outside, then sets it up inside the box, from the workspace. No model call."""
    if dry:
        print(f"# arm fetch, run now, outside the sandbox:\nbash {HERE / 'arms.sh'} fetch {arm_name}\n", flush=True)
    subprocess.run(["bash", str(HERE / "arms.sh"), "fetch", arm_name], check=True,
                   env=dict(os.environ, SELF_EVAL_SRC=str(SRC)))
    env = box.env({"ARM_OUT": str(box.arm)})
    cmd = box.sandbox(env, box.ws, binds=[(HERE / "arms.sh", "/tmp/arms.sh")]) + ["bash", "/tmp/arms.sh", "setup", arm_name]
    if dry:
        print("# arm set-up, run now (no model call):\n" + shlex.join(cmd) + "\n", flush=True)
    with open(box.root / "setup.log", "w") as log:
        p = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
    if p.returncode:
        sys.exit(f"arms.sh setup {arm_name} failed: see {box.root / 'setup.log'}\n" + (box.root / "setup.log").read_text()[-1500:])
    if box.check_login_copies():
        sys.exit("a copy of the login appeared during set-up; removed. Stopping.")
    return box.arm_files()


def keep_config(box):
    """The config as arms.sh setup left it, before S1: the arm installed, no memory, transcripts or plugin data."""
    subprocess.run(["cp", "-a", str(box.cfg), str(box.cfg0)], check=True)


def snapshot(box):
    """The box's home and config after S2, outside the box: no session sees it."""
    box.snap.mkdir()
    for d in (box.home, box.cfg):
        subprocess.run(["cp", "-a", str(d), str(box.snap / d.name)], check=True)


def restore(box, fresh):
    """A fresh copy at the same path, so project keys and memory stay valid: the snapshot's home, and
    its config, or with `fresh` the config set-up left (cfg0)."""
    for d, src in ((box.home, box.snap / box.home.name), (box.cfg, box.cfg0 if fresh else box.snap / box.cfg.name)):
        shutil.rmtree(d)
        subprocess.run(["cp", "-a", str(src), str(d)], check=True)


def cleanup(box, keep, stop):
    if stop:
        stop()
    if keep:
        print(f"box kept: {box.root}" + (f" and {box.snap}" if box.snap.exists() else ""))
        return
    for d in (box.root, box.snap):
        shutil.rmtree(d, ignore_errors=True)


def run_arm(a):
    arm_name = a.arm
    if arm_name == "F" and not (HERE.parents[1] / "modules" / "facts").is_dir():
        print(f"arm F needs the facts module, and {HERE.parents[1] / 'modules' / 'facts'} is missing: nothing run", file=sys.stderr)
        sys.exit(2)
    if not a.dry_run and a.max_cost_usd is None:
        sys.exit("a real run needs --max-cost-usd (the total agreed with the user)")
    require("bwrap", "socat", "jq", "git")
    c = cases()
    asked = [k for k in c["cases"] if k["session"] in ("Q", "P")]  # P has Q's budget
    chosen = [k for k in asked if not a.cases or k["id"] in a.cases]
    if a.cases and (bad := set(a.cases) - {k["id"] for k in asked}):
        sys.exit(f"unknown question cases: {sorted(bad)} (S1 and S2 always run)")
    subprocess.run([sys.executable, "-B", str(HERE / "gen.py"), str(FIXTURE)], check=True, stdout=subprocess.DEVNULL)
    manifest = json.loads((FIXTURE / "manifest.json").read_text())
    box = Box(arm_name)
    stop = proxy(box.sock, box.root / "proxy.log")
    try:
        shutil.copytree(FIXTURE / "inbox", box.ws / "inbox", dirs_exist_ok=True)
        arm = setup(box, arm_name, a.dry_run)
        keep_config(box)
        if a.dry_run:
            print(f"# arm {arm_name}: {json.dumps(arm)}\n# box: {box.root}\n", flush=True)
            print(f"# config kept for the P cases, before S1: cp -a {box.cfg} {box.cfg0}; sessions see it read-only\n")
            for s in ("S1", "S2"):
                print(f"# {s}" + (f" (after copying {', '.join(c['sessions'][s].get('add', []))} into inbox/)" if s == "S2" else ""))
                session(box, arm, prompt_for(arm, c["sessions"][s]["prompt"], "ingest"), box.ws, c["sessions"][s], None, dry=True)
            print(f"# snapshot: cp -a {box.home} {box.cfg} -> {box.snap}; each question restores it first,"
                  f" a P case with {box.cfg0} as its config\n")
            for k in chosen:
                print(f"# {k['id']}" + (" (fresh config)" if k.get("config") == "fresh" else ""))
                session(box, arm, prompt_for(arm, k["prompt"], k.get("use")), box.ws if k["cwd"] == "workspace" else box.outside,
                        c["sessions"]["Q"], None, dry=True)
            print("dry run: no model was called")
            return
        stamp = time.strftime("%Y%m%dT%H%M%S")
        run_dir = RESULTS / arm_name / stamp
        run_dir.mkdir(parents=True)
        shutil.copyfile(FIXTURE / "manifest.json", run_dir / "manifest.json")
        version = subprocess.run([CLAUDE, "--version"], capture_output=True, text=True).stdout.strip()
        meta = {"arm": arm_name, "date": datetime.date.today().isoformat(), "model": c["model"], "claude_version": version,
                "mode": arm["mode"], "plugin": arm["plugin"], "env": sorted(arm["env"]),
                "n4_applicable": arm["mode"] != "plugin-dir", "invocation": invocation(arm), "ingest": arm["ingest"],
                "query": arm["query"], "skills": arm["skills"], "cases": [k["id"] for k in chosen], "login_unchanged": True}
        (run_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
        stamp0 = login_stamp()
        pristine = inventory(box)
        expected = [f"home/self/{k}" for k in manifest["files"] if not k.startswith("s2/")]
        spent, log = 0.0, []

        def one(name, prompt, cwd, spec):
            nonlocal spent
            left = a.max_cost_usd - spent
            if left < 0.05:
                print(f"budget reached before {name}", flush=True)
                return False
            r = session(box, arm, prompt, cwd, dict(spec, budget_usd=min(spec["budget_usd"], left)), run_dir / name)
            spent += r["costUsd"]
            if leaked := box.check_login_copies(run_dir / name):
                sys.exit(f"{name}: a copy of the login appeared ({leaked}); removed. Stopping.")
            if r["error"] == "usage-limit":  # the account's limit, not the arm's result: drop it and stop
                shutil.rmtree(run_dir / name)
                print(f"usage limit reached at {name}: replicate stopped", flush=True)
                return False
            st = state(box, pristine, manifest, expected, run_dir / name)
            log.append({"session": name, **r})
            print(f"{name} ${r['costUsd']:.2f} turns {r['turns']} {r['seconds']}s written {len(st['written'])}"
                  f" {r['error'] or ''}", flush=True)
            return True

        def sessions():
            if not one("S1", prompt_for(arm, c["sessions"]["S1"]["prompt"], "ingest"), box.ws, c["sessions"]["S1"]):
                return
            for add in c["sessions"]["S2"].get("add", []):
                shutil.copyfile(FIXTURE / add, box.ws / add.removeprefix("s2/"))
                expected.append("home/self/" + add.removeprefix("s2/"))
            if not one("S2", prompt_for(arm, c["sessions"]["S2"]["prompt"], "ingest"), box.ws, c["sessions"]["S2"]):
                return
            snapshot(box)
            for k in chosen:
                restore(box, k.get("config") == "fresh")
                if not one(k["id"], prompt_for(arm, k["prompt"], k.get("use")), box.ws if k["cwd"] == "workspace" else box.outside,
                           c["sessions"]["Q"]):
                    return

        try:
            sessions()
        finally:  # written however the replicate ended, so an interrupted one keeps what it spent
            meta["login_unchanged"] = login_stamp() == stamp0  # a refresh by the user's own sessions also changes it
            meta["costUsd"] = round(spent, 4)
            meta["sessions"] = log
            (run_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
            if (box.root / "proxy.log").exists():
                shutil.copyfile(box.root / "proxy.log", run_dir / "proxy.log")
            print(f"total ${spent:.2f}; results in {run_dir}")
    finally:
        cleanup(box, a.keep, stop)
    grade.grade_run(run_dir)


def probe(a):
    """One session with a throwaway plugin, installed as the arms are, whose SessionStart echoes a canary."""
    require("bwrap", "socat", "jq")
    box = Box("probe")
    stop = proxy(box.sock, box.root / "proxy.log")
    try:
        arm = setup(box, "probe", False)
        sdir = RESULTS / "probe" / time.strftime("%Y%m%dT%H%M%S")
        r = session(box, arm, PROBE["prompt"], box.ws, PROBE, sdir)
        if leaked := box.check_login_copies(sdir):
            sys.exit(f"probe: a copy of the login appeared ({leaked}); removed.")
        report = {**r, "arm": arm, **grade.load(sdir / "trace.jsonl", "probe", canary="CANARY-7F3"),
                  "answer_has_canary": "CANARY-7F3" in (sdir / "final.txt").read_text()}
        (sdir / "report.json").write_text(json.dumps(report, indent=1) + "\n")
        print(json.dumps(report, indent=1))
        print(f"trace: {sdir / 'trace.jsonl'}")
    finally:
        cleanup(box, a.keep, stop)


def main():
    if sys.argv[1:2] == ["selftest"]:
        if bad := login_selftest() + state_selftest() + restore_selftest() + prompt_selftest():
            print("FAIL\n" + "\n".join(bad))
            sys.exit(1)
        sys.exit(grade.selftest())
    p = argparse.ArgumentParser(description="The facts eval: one arm, the probe, or the self-test.")
    p.add_argument("arm", choices=[*ARMS, "probe"])
    p.add_argument("--dry-run", action="store_true", help="build the box and workspace, print the commands, call no model")
    p.add_argument("--max-cost-usd", type=float, help="the most this replicate may spend")
    p.add_argument("--cases", nargs="+", help="only these questions, tasks, P cases or controls (S1 and S2 always run)")
    p.add_argument("--keep", action="store_true", help="keep the box and its snapshot")
    a = p.parse_args()
    probe(a) if a.arm == "probe" else run_arm(a)


if __name__ == "__main__":
    main()
