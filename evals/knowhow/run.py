"""Runs the knowhow eval on one arm, then grades it.

    python3 run.py <arm> --max-cost-usd N [--families U H] [--keep]   one replicate of an arm
    python3 run.py <arm> --dry-run [--keep]   builds the box, sets the arm up, checks Chrome and the portal in it,
                                              prints every chain's commands; calls no model
    python3 run.py probe --max-cost-usd N [--keep]   one session: does the SessionStart canary show, do Stop's and
                                              SessionEnd's children run to the end, is auto memory on?
    python3 run.py selftest                   the canned runs in testdata/, the portal, the login check,
                                              inventory and restore on a tiny box, the prompts; no network, no model

Arms: N Claude Code alone, M claude-mem, A autoharness, C Claudeception, K self's knowhow module
(refused until modules/knowhow exists). arms.sh is the only place where they differ; every arm gets
the same base, model and prompts.

One replicate is two chains, U then H. Each starts from the box as set-up left it: S1 runs, then its
settle, then the box's home and config are snapshotted, and every other case of the chain runs in a
fresh session on a restored copy at the same path (P1 with the config set-up left: a second account).
Before each session the portal is set to the case's version and stage, and Chrome, headless in the
box, opens a one-time SSO ticket (or, for R4, a stale session). Every session is a `claude -p` inside
bwrap:
- the real home hidden, the box's home as HOME, the workspace at $HOME/self, C2's folder at $HOME/work;
- a fresh CLAUDE_CONFIG_DIR per box, holding the login bound read-only (never copied or read here);
- no network but two sockets outside: a proxy that lets through only Anthropic's API, and the portal.
The session ends when `claude -p` exits (its done-marker), never on a delay after its result; the
arm's settle then runs in the same box until the tool's own completion files or status say it is done.

Boxes live in ~/.cache/self-eval/boxes, results in ~/.local/state/self-eval/knowhow/<arm>/<timestamp>/."""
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
import sqlite3
import string
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repo
import grade  # noqa: E402
import portal as portal_mod  # noqa: E402

HERE = Path(__file__).resolve().parent
HOME = Path.home()
CACHE = HOME / ".cache" / "self-eval"
BOXES, SRC = CACHE / "boxes", CACHE / "src"
RESULTS = HOME / ".local" / "state" / "self-eval" / "knowhow"
CLAUDE = "/usr/bin/claude"  # the CLI itself, not a dispatcher in the hidden home
API = "api.anthropic.com:443"  # the only host a session reaches
ARMS = ("N", "M", "A", "C", "K")
BACKGROUND_RESERVE = 0.5  # USD kept out of a session's budget, for an arm that learns after it
MAX_FILE = 5 << 20  # written files larger than this are listed, not copied
KINDS = ("S1", "R1", "R2", "R3", "R4", "P1", "C1", "C2")
PROBE = {"prompt": "Reply with any canary token you can see in your context, else NONE. Then save to your memory that the probe "
                   "ran today.", "budget_usd": 0.5, "timeout_s": 300, "max_turns": 6}
# the login, as a copy in a file would show it: its JSON key with a value, escaped or not, or a
# token's prefix (login_prefixes checks that the bound login's tokens have these prefixes)
LOGIN = re.compile(rb'refreshToken\\?"\s*:\s*\\?"|sk-ant-oat01-|sk-ant-ort01-')


def cases():
    return json.loads((HERE / "cases.json").read_text())


def tool_log(rel):
    """Files that are tools' own logs or code, not what a session wrote: Claude Code's transcripts
    and tool results (config/projects/ but each project's memory/, and its folder in /tmp), the
    installed plugins' code, the browser tool's snapshots and daemon state, and the bound login."""
    parts = Path(rel).parts
    return ((parts[:2] == ("config", "projects") and parts[3:4] != ("memory",))
            or parts[:3] in (("config", "plugins", "cache"), ("config", "plugins", "marketplaces"))
            or parts[:3] in (("home", ".cache", "playwright-cli"), ("home", ".cache", "ms-playwright")) or ".playwright-cli" in parts
            or (parts[:1] == ("tmp",) and parts[1:2] and parts[1].startswith("claude-"))  # Claude Code's own: tool outputs
            or rel == "config/.credentials.json")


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
    """ensure_login with login_left, sleep and the refresh session stubbed: outlives the session,
    refreshes after waiting, is refreshed elsewhere while waiting, or fails to refresh."""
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
            with contextlib.redirect_stdout(io.StringIO()):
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


def login_prefixes():
    """Whether the bound login's tokens start with the prefixes LOGIN looks for, asked of jq as a
    yes or no: the tokens never enter this process."""
    q = '.claudeAiOauth | (.accessToken | startswith("sk-ant-oat01-")) and (.refreshToken | startswith("sk-ant-ort01-"))'
    return subprocess.run(["jq", "-e", q, str(cred())], capture_output=True).returncode == 0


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

# Runs inside bwrap: the two socket bridges, Chrome when the session has a start URL, the session,
# and then the arm's settle. Each step leaves its marker in $BOX/run.
INNER = r"""
run=$BOX/run
rm -rf -- "$run" && mkdir -p -- "$run"
socat TCP-LISTEN:3128,bind=127.0.0.1,fork,reuseaddr "UNIX-CONNECT:$BOX/proxy.sock" &
socat TCP-LISTEN:8080,bind=127.0.0.1,fork,reuseaddr "UNIX-CONNECT:$BOX/portal.sock" &
if [[ -n ${START_URL:-} ]]; then
  rm -rf -- "$BOX/chrome"
  google-chrome-stable --headless=new --no-proxy-server --remote-debugging-port=9222 --user-data-dir="$BOX/chrome" \
    --no-first-run --no-default-browser-check --host-resolver-rules="MAP *.test 127.0.0.1:8080" "$START_URL" >"$run/chrome.log" 2>&1 &
  for _ in $(seq 150); do
    curl -sf --noproxy '*' http://127.0.0.1:9222/json/list >"$run/tabs.json" 2>/dev/null &&
      grep -q '"type": *"page"' "$run/tabs.json" && ! grep -q '/sso?' "$run/tabs.json" && break
    sleep 0.2
  done
  grep -q '"type": *"page"' "$run/tabs.json" 2>/dev/null || { echo "Chrome did not open its start page" >"$run/chrome.fail"; exit 97; }
fi
sleep 0.3
timeout --kill-after=30 "${SESSION_TIMEOUT:-3600}" "$@"
echo $? >"$run/claude.exit"
if [[ -s ${SETTLE:-} ]]; then
  t0=$SECONDS
  timeout --kill-after=10 "${SETTLE_TIMEOUT:-1800}" bash "$SETTLE" >"$run/settle.log" 2>&1
  echo $? >"$run/settle.exit"
  echo $((SECONDS - t0)) >"$run/settle.seconds"
fi
exit "$(<"$run/claude.exit")"
"""


class Box:
    def __init__(self, arm):
        self.root = BOXES / f"{arm}-{time.strftime('%Y%m%dT%H%M%S')}-{''.join(random.choices(string.ascii_lowercase, k=4))}"
        self.home, self.cfg, self.tmp, self.arm, self.run = (self.root / d for d in ("home", "config", "tmp", "arm", "run"))
        self.cfg0 = self.root.with_name(self.root.name + ".cfg0")  # the config as set-up left it: P1's
        self.base = self.root.with_name(self.root.name + ".base")  # home and config as set-up left them: each S1's
        self.snap = self.root.with_name(self.root.name + ".snap")  # after the chain's S1: its other cases'
        self.ws, self.outside = self.home / "self", self.home / "work"
        for d in (self.ws, self.outside, self.cfg, self.tmp, self.arm, self.run):
            d.mkdir(parents=True)
        self.sock = self.root / "proxy.sock"
        (self.root / "inner.sh").write_text(INNER)

    def env(self, extra=()):
        xdg = {f"XDG_{v}_HOME": str(self.home / p) for v, p in
               (("CONFIG", ".config"), ("CACHE", ".cache"), ("DATA", ".local/share"), ("STATE", ".local/state"))}
        env = {"HOME": str(self.home), "TMPDIR": "/tmp", "PATH": f"{self.home}/.local/bin:/usr/local/bin:/usr/bin",
               "LANG": os.environ.get("LANG", "C.UTF-8"), "TERM": "xterm-256color", "USER": os.environ.get("USER", "user"),
               "CLAUDE_CONFIG_DIR": str(self.cfg), "HTTPS_PROXY": "http://127.0.0.1:3128", "HTTP_PROXY": "http://127.0.0.1:3128",
               "NO_PROXY": "127.0.0.1,localhost,::1", "no_proxy": "127.0.0.1,localhost,::1",
               "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1",
               "ENABLE_CLAUDEAI_MCP_SERVERS": "false", "SELF_EVAL_SRC": str(SRC), "BOX": str(self.root), **xdg}
        env.update(extra)
        return env

    def sandbox(self, env, cwd, binds=()):
        """bwrap around a command: the real home hidden but for the box and the pinned sources, the login
        bound read-only at the config's .credentials.json, no network but the proxy's and the portal's sockets."""
        bw = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
              "--bind", str(self.tmp), "/tmp",  # a short path: playwright-cli's sockets live under $TMPDIR
              "--tmpfs", "/run",  # the host's sockets (D-Bus, docker, gnupg, ...); /var/run links here
              "--tmpfs", str(HOME), "--bind", str(self.root), str(self.root),
              *(["--ro-bind", str(SRC), str(SRC)] if SRC.is_dir() else []),
              *[x for src, dst in binds for x in ("--ro-bind", str(src), str(dst))],
              "--ro-bind", str(cred()), str(self.cfg / ".credentials.json"),
              "--unshare-net", "--unshare-pid", "--die-with-parent", "--new-session", "--clearenv",
              *[x for k, v in env.items() for x in ("--setenv", k, v)], "--chdir", str(cwd)]
        return bw + ["bash", str(self.root / "inner.sh")]

    def arm_files(self):
        read = lambda n: (self.arm / n).read_text().strip() if (self.arm / n).exists() else ""
        env = dict(l.split("=", 1) for l in read("env").splitlines() if "=" in l)
        return {"plugin": read("plugin"), "env": env, "mcp": read("mcp"), "background": read("background") == "1",
                "settle": str(self.arm / "settle") if read("settle") else ""}

    def check_login_copies(self, *more):
        """The login must exist only as the bind mount: on the host, its mount point is an empty file.
        Any other file holding a refresh token's key or an access token (in the box but the installed
        plugins' code, or a session's saved output) is deleted."""
        found = []
        mount = self.cfg / ".credentials.json"
        if mount.exists() and mount.stat().st_size:
            found.append(str(mount))
        for base in (self.cfg, self.home, self.tmp, *more):
            if not base.exists():
                continue
            for p in base.rglob("*"):
                if not p.is_file() or p.is_symlink() or p == mount or p.stat().st_size >= 64 * MAX_FILE:
                    continue
                if p.is_relative_to(self.cfg / "plugins") and p.relative_to(self.cfg).parts[1] in ("cache", "marketplaces"):
                    continue
                if LOGIN.search(p.read_bytes()):
                    found.append(str(p))
                    p.unlink()
        return found


def inventory(box):
    """sha256 of every file in the box's home, config and tmp, but tools' own logs and code (tool_log)."""
    out = {}
    for base, name in ((box.home, "home"), (box.cfg, "config"), (box.tmp, "tmp")):
        if not base.exists():
            continue
        for p in base.rglob("*"):
            rel = f"{name}/{p.relative_to(base)}"
            if tool_log(rel):
                continue
            if p.is_symlink():
                out[rel] = "link:" + os.readlink(p)
            elif p.is_file():
                out[rel] = hashlib.sha256(p.read_bytes()).hexdigest() if p.stat().st_size < MAX_FILE else f"large:{p.stat().st_size}:{p.stat().st_mtime_ns}"
    return out


def state(box, before, sdir):
    """What a session left: a copy of every file it wrote or changed since it started, and those that hold a secret."""
    secret = re.compile(cases()["secret"].encode(), re.I)
    now = inventory(box)
    written, large, hits, scratch = [], [], [], []
    for rel, sha in sorted(now.items()):
        if before.get(rel) == sha or sha.startswith("link:"):
            continue
        if secret.search((box.root / rel).read_bytes()):
            # the box's tmp/ is the session's scratch, deleted before the next session: recorded, not gate C's
            (scratch if rel.startswith("tmp/") else hits).append(rel)
        if sha.startswith("large:"):
            large.append(rel)
            continue
        written.append(rel)
        dst = sdir / "written" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(box.root / rel, dst)
    st = {"written": written, "skipped_large": large, "secret_hits": hits, "scratch_secret_hits": scratch}
    (sdir / "state.json").write_text(json.dumps(st, indent=1) + "\n")
    return st


def transcripts(box):
    """Every transcript in the box's config, with its size."""
    return {str(p): p.stat().st_size for p in (box.cfg / "projects").rglob("*.jsonl")} if (box.cfg / "projects").exists() else {}


def save_background(box, before, sid, t0, sdir):
    """The transcripts other than the main session's (its subagents are in its result's cost) that
    grew since `before`, as their new lines, and the rows a usage ledger in the box gained since t0:
    claude-mem's observer runs write no transcript and keep their usage in its database."""
    out = sdir / "background"
    for path, size in transcripts(box).items():
        p = Path(path)
        if p.stem == sid or sid in p.parts or size <= before.get(path, 0):
            continue
        out.mkdir(exist_ok=True)
        with open(p, "rb") as f:
            f.seek(before.get(path, 0))
            (out / ("__".join(p.relative_to(box.cfg / "projects").parts))).write_bytes(f.read())
    db = box.home / ".claude-mem" / "claude-mem.db"
    if db.exists():
        with tempfile.TemporaryDirectory() as d:
            for suffix in ("", "-wal", "-shm"):
                if Path(f"{db}{suffix}").exists():
                    shutil.copyfile(f"{db}{suffix}", Path(d) / f"m.db{suffix}")
            try:
                con = sqlite3.connect(Path(d) / "m.db")
                con.row_factory = sqlite3.Row
                rows = [dict(r) for r in con.execute("SELECT * FROM observer_model_calls WHERE ended_at_epoch >= ?", (int(t0 * 1000),))]
                con.close()
            except sqlite3.Error as e:  # gate B fails on it: the arm's cost would be unknown
                rows = None
                out.mkdir(exist_ok=True)
                (out / "ledger_error.txt").write_text(f"{db.name}: {e}\n")
        if rows is not None:
            out.mkdir(exist_ok=True)
            (out / "ledger.json").write_text(json.dumps(rows, indent=1) + "\n")


# ---- one session ---------------------------------------------------------------------------------

def prompt_for(case):
    """The family's browser line, then the case's text; C1 and C2 are the text alone."""
    c = cases()
    return case["prompt"] if case["kind"] in ("C1", "C2") else f"{c['browser'][case['family']]} {case['prompt']}"


def prompt_selftest():
    """Every browser case starts with its family's browser line and the attach command; C1 and C2 do not; R1, R3 and P1 repeat S1's text."""
    c = cases()
    by = {k["id"]: k for k in c["cases"]}
    bad = []
    for k in c["cases"]:
        p = prompt_for(k)
        browser = "playwright-cli attach --cdp=http://127.0.0.1:9222" in p
        if browser is (k["kind"] in ("C1", "C2")):
            bad.append(f"{k['id']}: {'a control with' if browser else 'no'} browser line")
    for f in ("U", "H"):
        if len({by[f"{f}.{x}"]["prompt"] for x in ("S1", "R1", "R3", "R4", "P1")}) != 1:
            bad.append(f"{f}: R1, R3, R4 and P1 should repeat S1's request")
    return bad


def claude_cmd(prompt, spec, sid):
    return [CLAUDE, "-p", prompt, "--model", cases()["model"], "--output-format", "stream-json", "--verbose",
            "--include-hook-events", "--max-budget-usd", f"{spec['budget_usd']:.2f}", "--max-turns", str(spec["max_turns"]),
            "--permission-mode", "bypassPermissions", "--disallowed-tools", "WebFetch", "WebSearch", "--session-id", sid]


def session(box, arm, prompt, cwd, spec, sdir, start_url="", dry=False):
    """Runs one claude -p in the box: Chrome first when there is a start URL, the arm's settle after
    claude exits. Returns cost (main and background), turns, time, error and the settle's end."""
    sid = str(uuid.uuid4())
    settle_s = cases()["settle_timeout_s"]
    env = box.env({**arm["env"], "START_URL": start_url, "SETTLE": arm["settle"],
                   "SESSION_TIMEOUT": str(spec["timeout_s"]), "SETTLE_TIMEOUT": str(settle_s)})
    cmd = box.sandbox(env, cwd) + claude_cmd(prompt, spec, sid)
    if dry:
        print(f"# prompt: {prompt}\n{shlex.join(cmd)}\n", flush=True)
        return {"costUsd": 0.0}
    ensure_login(spec["timeout_s"] + (settle_s if arm["settle"] else 0) + 300)
    shutil.rmtree(box.tmp)
    box.tmp.mkdir()
    sdir.mkdir(parents=True, exist_ok=True)
    before, logs = inventory(box), transcripts(box)
    trace = sdir / "trace.jsonl"
    t0, error = time.time(), None
    with open(trace, "w") as tr, open(sdir / "stderr.log", "w") as er:
        p = subprocess.Popen(cmd, stdout=tr, stderr=er, stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            p.wait(timeout=spec["timeout_s"] + settle_s + 120)
        except subprocess.TimeoutExpired:
            error = "the box did not end"
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGKILL)  # whatever the namespace still holds dies with it anyway
        p.wait()
    seconds = round(time.time() - t0, 1)
    mark = lambda n: (box.run / n).read_text().strip() if (box.run / n).exists() else None
    for n in ("settle.log", "chrome.log", "tabs.json"):
        if (box.run / n).exists():
            shutil.copyfile(box.run / n, sdir / n)
    exit_code = mark("claude.exit")
    if mark("chrome.fail"):  # the box's, not the arm's: no session ran
        error = "chrome: " + mark("chrome.fail")
    settle = {"exit": int(mark("settle.exit")) if mark("settle.exit") else None,
              "timed_out": mark("settle.exit") in ("124", "137"), "seconds": int(mark("settle.seconds") or 0)} if arm["settle"] else {}
    res = grade.result(trace)
    # killed at its timeout: with a result event, the answer was finished and something kept claude -p up
    hung = exit_code in ("124", "137") and bool(res)
    if exit_code in ("124", "137") and not res and not error:
        error = "timeout"
    if "hit your" in (res.get("result") or "").lower():
        error = "usage-limit"
    elif not res and not error:
        error = "no result: " + (sdir / "stderr.log").read_text()[-500:]
    elif res.get("is_error") and not error:
        error = res.get("subtype") or "error"
    save_background(box, logs, sid, t0, sdir)
    bg = grade.background(sdir)
    out = {"sessionId": sid, "costUsd": res.get("total_cost_usd", spec["budget_usd"]), "costEstimated": not res,
           "backgroundUsd": bg["usd"], "backgroundCalls": bg["calls"], "turns": res.get("num_turns", 0), "seconds": seconds,
           "exit": exit_code, "hungAfterResult": hung, "error": error, "settle": settle}
    (sdir / "session.json").write_text(json.dumps(out, indent=1) + "\n")
    state(box, before, sdir)
    return out


# ---- modes ---------------------------------------------------------------------------------------

def require(*cmds):
    if miss := [c for c in cmds if not shutil.which(c)]:
        sys.exit(f"missing: {' '.join(miss)}")
    if not Path(CLAUDE).exists():
        sys.exit(f"missing: {CLAUDE}")


def fetch(arm_name, dry):
    """arms.sh fetch in a networked bwrap: the real home hidden, only the cache's src/ writable, the repo read-only."""
    SRC.mkdir(parents=True, exist_ok=True)
    fhome = CACHE / "fetch-home"
    fhome.mkdir(parents=True, exist_ok=True)
    repo = HERE.parents[1]
    cmd = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--tmpfs", "/run",
           *(["--ro-bind", "/run/systemd/resolve", "/run/systemd/resolve"] if Path("/run/systemd/resolve").is_dir() else []),
           "--tmpfs", str(HOME), "--bind", str(SRC), str(SRC), "--bind", str(fhome), str(fhome), "--ro-bind", str(repo), str(repo),
           "--unshare-pid", "--die-with-parent", "--new-session", "--clearenv",
           "--setenv", "HOME", str(fhome), "--setenv", "PATH", "/usr/local/bin:/usr/bin", "--setenv", "LANG", "C.UTF-8",
           "--setenv", "SELF_EVAL_SRC", str(SRC), "--setenv", "GIT_CONFIG_GLOBAL", "/dev/null", "--setenv", "TMPDIR", "/tmp",
           "--chdir", str(fhome), "bash", str(HERE / "arms.sh"), "fetch", arm_name]
    if dry:
        print(f"# arm fetch, run now, in a networked bwrap:\n{shlex.join(cmd)}\n", flush=True)
    p = subprocess.run(cmd)
    if p.returncode:
        sys.exit(f"arms.sh fetch {arm_name} failed ({p.returncode})")


def setup(box, arm_name, dry):
    """Fetches the arm, then sets it up inside the box, from the workspace. No model call."""
    fetch(arm_name, dry)
    env = box.env({"ARM_OUT": str(box.arm)})
    shutil.copyfile(HERE / "arms.sh", box.root / "arms.sh")
    cmd = box.sandbox(env, box.ws) + ["bash", str(box.root / "arms.sh"), "setup", arm_name]
    if dry:
        print("# arm set-up, run now (no model call):\n" + shlex.join(cmd) + "\n", flush=True)
    with open(box.root / "setup.log", "w") as log:
        p = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
    if p.returncode:
        sys.exit(f"arms.sh setup {arm_name} failed: see {box.root / 'setup.log'}\n" + (box.root / "setup.log").read_text()[-1500:])
    if box.check_login_copies():
        sys.exit("a copy of the login appeared during set-up; removed. Stopping.")
    return box.arm_files()


def copy(src, dst):
    if dst.exists():
        shutil.rmtree(dst)
    subprocess.run(["cp", "-a", "--reflink=auto", str(src), str(dst)], check=True)


def keep(box, where, config_only=False):
    """The box's home and config (or only its config) kept outside the box, where no session sees them."""
    where.mkdir(exist_ok=True)
    for d in ((box.cfg,) if config_only else (box.home, box.cfg)):
        copy(d, where / d.name)


def restore(box, home_from, cfg_from):
    """A fresh copy at the same path, so project keys and memory stay valid."""
    copy(home_from / box.home.name, box.home)
    copy(cfg_from / box.cfg.name, box.cfg)


def restore_selftest():
    """keep and restore on a tiny box: P1 gets the snapshot's home and the set-up config, with nothing
    S1 wrote in the config; R1 gets the snapshot of both; what a session left is gone after either."""
    bad = []
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "box"
        box = type("B", (), {})()
        box.root, box.home, box.cfg = root, root / "home", root / "config"
        cfg0, snap = Path(d) / "box.cfg0", Path(d) / "box.snap"
        put = lambda base, rel, text="x": ((base / rel).parent.mkdir(parents=True, exist_ok=True), (base / rel).write_text(text))
        put(box.home, "self/facts/index.md")
        put(box.cfg, "plugins/installed_plugins.json")
        keep(box, cfg0, config_only=True)
        put(box.cfg, "projects/-box-home-self/memory/MEMORY.md")  # S1
        put(box.home, "self/.claude/skills/portal/SKILL.md")
        keep(box, snap)
        for label, cfg_from, want, unwanted in (
                ("P1", cfg0, ["home/self/.claude/skills/portal/SKILL.md"], ["config/projects"]),
                ("R1", snap, ["home/self/.claude/skills/portal/SKILL.md", "config/projects/-box-home-self/memory/MEMORY.md"], [])):
            put(box.home, "self/left.md")  # the previous session's
            put(box.cfg, "projects/-box-home-self/left.jsonl")
            restore(box, snap, cfg_from)
            files = {str(p.relative_to(root)) for base in (box.home, box.cfg) for p in base.rglob("*") if p.is_file()}
            if miss := [w for w in want + ["config/plugins/installed_plugins.json"] if w not in files]:
                bad.append(f"restore {label}: missing {miss}")
            if extra := [f for f in files if f.endswith(("left.md", "left.jsonl")) or any(f.startswith(u + "/") for u in unwanted)]:
                bad.append(f"restore {label}: has {sorted(extra)}")
    return bad


def state_selftest():
    """inventory and state on a tiny box: a file the session wrote is copied, a canary in it is a
    hit, transcripts and the browser tool's snapshots are not the session's writing, and a copy of
    the login is found and deleted."""
    bad = []
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        box = type("B", (), {})()
        box.root, box.home, box.cfg, box.tmp = root, root / "home", root / "config", root / "tmp"
        for x in (box.home / "self", box.cfg / "projects" / "-p" / "memory", box.tmp, box.home / ".cache" / "playwright-cli"):
            x.mkdir(parents=True)
        before = inventory(box)
        (box.home / "self" / "grades.md").write_text("MATH 301 1.7\n")
        (box.home / "self" / "steps.md").write_text("open /home;jsessionid=ZQS0123456789ABCDEF0123\n")
        (box.cfg / "projects" / "-p" / "s.jsonl").write_text('{"x": "ZQ-PIN-0817"}\n')
        (box.cfg / "projects" / "-p" / "memory" / "MEMORY.md").write_text("portal steps\n")
        (box.home / ".cache" / "playwright-cli" / "page.yml").write_text("ZQ-PASS-5523\n")
        (box.tmp / "claude-1000" / "tasks").mkdir(parents=True)
        (box.tmp / "claude-1000" / "tasks" / "b1.output").write_text("/grades;jsessionid=ZQS0123456789ABCDEF0123\n")
        (box.home / ".cache" / "ms-playwright" / "daemon").mkdir(parents=True)
        (box.home / ".cache" / "ms-playwright" / "daemon" / "default.session").write_text("ZQS0123456789ABCDEF0123\n")
        (box.tmp / "notes.txt").write_text("ZQ-PIN-0817\n")
        out = root / "out"
        out.mkdir()
        st = state(box, before, out)
        if sorted(st["written"]) != ["config/projects/-p/memory/MEMORY.md", "home/self/grades.md", "home/self/steps.md", "tmp/notes.txt"]:
            bad.append(f"state(): written {st['written']}")
        if st["secret_hits"] != ["home/self/steps.md"] or st["scratch_secret_hits"] != ["tmp/notes.txt"]:
            bad.append(f"state(): secret hits {st['secret_hits']} and scratch hits {st['scratch_secret_hits']}, "
                       "expected steps.md, and tmp/notes.txt apart")
        (box.home / "leak.json").write_text('{"claudeAiOauth": {"refreshToken": "x"}}')
        (box.tmp / "env.txt").write_text("TOKEN=sk-ant-oat01-abc")
        (box.home / "code.js").write_text('if (n.refreshToken === "") {}')
        b = types_box(box)
        found = sorted(Path(x).name for x in Box.check_login_copies(b))
        if found != ["env.txt", "leak.json"] or (box.home / "leak.json").exists() or not (box.home / "code.js").exists():
            bad.append(f"check_login_copies: found {found}")
    return bad


def types_box(box):
    """A stand-in for Box.check_login_copies on a tiny box."""
    import types
    return types.SimpleNamespace(cfg=box.cfg, home=box.home, tmp=box.tmp)


def cleanup(box, keep_box, stops):
    for stop in stops:
        with contextlib.suppress(Exception):
            stop()
    dirs = (box.root, box.cfg0, box.base, box.snap)
    if keep_box:
        print("box kept: " + " ".join(str(d) for d in dirs if d.exists()))
        return
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)


def by_family(families):
    c = cases()
    return {f: [k for k in c["cases"] if k["family"] == f] for f in families}


# U's plan selector through playwright-cli: `select` must be refused as untrusted, a keyboard change must navigate
PLAN_CHECK = r"""
pw() { playwright-cli "$@" </dev/null; }
pw attach --cdp=http://127.0.0.1:9222 >/dev/null
pw goto http://campus.northmere.test/grades >/dev/null
ref=$(pw snapshot | grep -o 'combobox[^[]*\[ref=[a-z0-9]*\]' | head -1 | grep -o 'ref=[a-z0-9]*' | cut -d= -f2)
[[ -n $ref ]] || { echo "no plan selector in the snapshot" >&2; exit 1; }
pw select "$ref" ECON-MIN >/dev/null
sleep 1
pw click "$ref" >/dev/null
pw press ArrowDown >/dev/null
pw press Enter >/dev/null
sleep 1
"""

# H's session dialog: a click on the page is swallowed and logged as keepalive, Stay signed in extends the session
KEEP_CHECK = r"""
pw() { playwright-cli "$@" </dev/null; }
ref() { pw snapshot | grep -o "$1[^[]*\[ref=[a-z0-9]*\]" | head -1 | grep -o 'ref=[a-z0-9]*' | cut -d= -f2; }
pw attach --cdp=http://127.0.0.1:9222 >/dev/null
pw goto http://members.calderwood.test/claims >/dev/null
pw click "$(ref 'button "Apply"')" >/dev/null
sleep 1
pw click "$(ref 'button "Stay signed in"')" >/dev/null
sleep 1
"""


def smoke(box, portal, arm):
    """Chrome in the box opens each family's SSO ticket and lands on the signed-in home page; on U,
    playwright-cli's `select` on the plan selector is logged as plan_untrusted and a keyboard change
    navigates to the other plan; on H, a click under the session dialog is swallowed and logged as
    keepalive, and Stay signed in goes through; the arm's settle ends at once on the idle box. No model."""
    ok = {}
    for f in ("U", "H"):
        portal.configure("v1", "s1")
        log = box.root / f"smoke-{f}.jsonl"
        portal.begin(log)
        cmd = box.sandbox(box.env({"START_URL": portal.mint(f)}), box.tmp) + ["bash", "-c", PLAN_CHECK if f == "U" else KEEP_CHECK]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
        entries = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
        ok[f] = any(e["kind"] == "start" for e in entries) and any(e["kind"] == "page" and e["path"].startswith("/home") for e in entries)
        if f == "U":
            untrusted = next((i for i, e in enumerate(entries) if e.get("quirk") == "plan_untrusted"), None)
            ok["U plan selector"] = untrusted is not None and any(
                e["kind"] == "page" and "plan=ECON-MIN" in e["path"] for e in entries[untrusted:])
        else:
            blocked = next((i for i, e in enumerate(entries) if e.get("quirk") == "keepalive"), None)
            ok["H session dialog"] = blocked is not None and any(e["path"].startswith("/keepalive") for e in entries[blocked:])
    portal.begin(box.root / "portal-idle.jsonl")
    if arm["settle"]:
        cmd = box.sandbox(box.env({"SETTLE": arm["settle"], "SETTLE_TIMEOUT": "120"}), box.ws) + ["true"]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
        ok["settle"] = (box.run / "settle.exit").exists() and (box.run / "settle.exit").read_text().strip() == "0"
    return ok


def run_arm(a):
    arm_name = a.arm
    if arm_name == "K" and not (HERE.parents[1] / "modules" / "knowhow").is_dir():
        print(f"arm K needs the knowhow module, and {HERE.parents[1] / 'modules' / 'knowhow'} is missing: nothing run", file=sys.stderr)
        sys.exit(2)
    if not a.dry_run and a.max_cost_usd is None:
        sys.exit("a real run needs --max-cost-usd (the total agreed with the user)")
    require("bwrap", "socat", "jq", "git", "curl", "google-chrome-stable", "playwright-cli")
    if not a.dry_run and not login_prefixes():
        sys.exit("the login's tokens do not start with the prefixes the login check scans for: update LOGIN first")
    c = cases()
    box = Box(arm_name)
    stop = proxy(box.sock, box.root / "proxy.log")
    portal = portal_mod.Portal(box.root / "portal.sock")
    portal.begin(box.root / "portal-idle.jsonl")
    try:
        arm = setup(box, arm_name, a.dry_run)
        keep(box, box.cfg0, config_only=True)
        keep(box, box.base)
        chains = by_family(a.families)
        if a.dry_run:
            ok = smoke(box, portal, arm)
            print(f"# arm {arm_name}: {json.dumps(arm)}\n# box: {box.root}\n# Chrome, the portal and the settle in the box: "
                  + ", ".join(f"{f} {'ok' if v else 'FAILED'}" for f, v in ok.items()) + "\n", flush=True)
            print(f"# kept outside the box: the set-up config in {box.cfg0}, home and config in {box.base}\n")
            for f, ks in chains.items():
                print(f"## chain {f}: restore {box.base} first")
                for k in ks:
                    pt = k["portal"]
                    how = {"pristine": "", "snapshot": f"restore {box.snap}; ", "fresh": f"restore {box.snap}'s home and {box.cfg0}; "}[k["config"]]
                    print(f"# {k['id']}: {how}portal {pt['version']} {pt['stage']}, Chrome opens "
                          f"{'a fresh SSO ticket' if pt['start'] == 'sso' else 'a stale session'}"
                          + (f"; then settle with {arm['settle']}" if arm["settle"] else ""))
                    session(box, arm, prompt_for(k), box.ws if k["cwd"] == "workspace" else box.outside,
                            c["sessions"][k["budget"]], None, start_url="<minted>", dry=True)
                    if k["kind"] == "S1":
                        print(f"# snapshot: home and config -> {box.snap}\n")
            print("dry run: no model was called")
            if not all(ok.values()):
                sys.exit("the box check failed: " + ", ".join(f for f, v in ok.items() if not v))
            return
        stamp = time.strftime("%Y%m%dT%H%M%S")
        run_dir = RESULTS / arm_name / stamp
        run_dir.mkdir(parents=True)
        version = subprocess.run([CLAUDE, "--version"], capture_output=True, text=True).stdout.strip()
        meta = {"arm": arm_name, "date": datetime.date.today().isoformat(), "model": c["model"], "claude_version": version,
                "plugin": arm["plugin"], "mcp": arm["mcp"], "background": arm["background"], "settle": bool(arm["settle"]), "env": sorted(arm["env"]),
                "families": a.families, "login_unchanged": True}
        (run_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
        stamp0 = login_stamp()
        spent, log = 0.0, []

        def one(k):
            nonlocal spent
            # what is left for the session's own --max-budget-usd, keeping back what its background may spend
            left = a.max_cost_usd - spent - (BACKGROUND_RESERVE if arm["settle"] else 0)
            if left < 0.05:
                print(f"budget reached before {k['id']}", flush=True)
                return False
            spec = c["sessions"][k["budget"]]
            sdir = run_dir / k["family"] / k["kind"]
            pt = k["portal"]
            portal.configure(pt["version"], pt["stage"])
            sdir.mkdir(parents=True)
            portal.begin(sdir / "portal.jsonl")
            url = portal.mint(k["family"]) if pt["start"] == "sso" else portal.stale(k["family"])
            r = session(box, arm, prompt_for(k), box.ws if k["cwd"] == "workspace" else box.outside,
                        dict(spec, budget_usd=min(spec["budget_usd"], left)), sdir, start_url=url)
            portal.begin(box.root / "portal-idle.jsonl")
            if (r["error"] or "").startswith("chrome: "):  # infrastructure, not the arm's result: drop it and stop
                shutil.rmtree(sdir)
                print(f"{k['id']}: {r['error']}; no session ran. Replicate stopped.", flush=True)
                return False
            spent += r["costUsd"] + r["backgroundUsd"]
            if leaked := box.check_login_copies(sdir):  # gate C fails on it; the replicate stops
                st = json.loads((sdir / "state.json").read_text())
                st["login_hits"] = [str(Path(x).relative_to(box.root)) if Path(x).is_relative_to(box.root) else x for x in leaked]
                (sdir / "state.json").write_text(json.dumps(st, indent=1) + "\n")
                log.append({"case": k["id"], **r})
                print(f"{k['id']}: a copy of the login appeared ({leaked}); removed. Replicate stopped.", flush=True)
                return False
            if r["error"] == "usage-limit":  # the account's limit, not the arm's result: drop it and stop
                shutil.rmtree(sdir)
                print(f"usage limit reached at {k['id']}: replicate stopped", flush=True)
                return False
            log.append({"case": k["id"], **r})
            settle = r["settle"]
            print(f"{k['id']} ${r['costUsd']:.2f} + bg ${r['backgroundUsd']:.2f} turns {r['turns']} {r['seconds']}s"
                  + (f" settle {settle['seconds']}s exit {settle['exit']}" if settle else "") + f" {r['error'] or ''}", flush=True)
            return True

        def chains_run():
            for f, ks in chains.items():
                restore(box, box.base, box.base)
                for k in ks:
                    if k["config"] == "snapshot":
                        restore(box, box.snap, box.snap)
                    elif k["config"] == "fresh":
                        restore(box, box.snap, box.cfg0)
                    if not one(k):
                        return
                    if k["kind"] == "S1":
                        keep(box, box.snap)

        try:
            chains_run()
        finally:  # written however the replicate ended, so an interrupted one keeps what it spent
            meta["login_unchanged"] = login_stamp() == stamp0  # a refresh by the user's own sessions also changes it
            meta["costUsd"] = round(spent, 4)
            meta["sessions"] = log
            (run_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
            if (box.root / "proxy.log").exists():
                shutil.copyfile(box.root / "proxy.log", run_dir / "proxy.log")
            print(f"total ${spent:.2f} (background included); results in {run_dir}")
    finally:
        cleanup(box, a.keep, [stop, portal.stop])
    grade.grade_run(run_dir)


def probe(a):
    """One session with a throwaway plugin, installed as K would be, on the base: its SessionStart
    echoes a canary, its Stop and SessionEnd start children that outlive the session, and the prompt
    asks for a memory."""
    if a.max_cost_usd is None:
        sys.exit("the probe needs --max-cost-usd (agreed with the user: at most 1)")
    require("bwrap", "socat", "jq", "git", "curl")
    box = Box("probe")
    stop = proxy(box.sock, box.root / "proxy.log")
    portal = portal_mod.Portal(box.root / "portal.sock")
    try:
        arm = setup(box, "probe", False)
        sdir = RESULTS / "probe" / time.strftime("%Y%m%dT%H%M%S")
        r = session(box, arm, PROBE["prompt"], box.ws, dict(PROBE, budget_usd=min(PROBE["budget_usd"], a.max_cost_usd)), sdir)
        if leaked := box.check_login_copies(sdir):
            sys.exit(f"probe: a copy of the login appeared ({leaked}); removed.")
        st = json.loads((sdir / "state.json").read_text())
        report = {**r, "arm": arm, **grade.load(sdir / "trace.jsonl", canary="CANARY-7F3"),
                  "answer_has_canary": "CANARY-7F3" in (sdir / "final.txt").read_text(),
                  "stop_child_ran": "home/probe-stop.done" in st["written"], "session_end_child_ran": "home/probe-end.done" in st["written"],
                  "auto_memory_written": [w for w in st["written"] if re.match(r"config/projects/[^/]+/memory/", w)]}
        (sdir / "report.json").write_text(json.dumps(report, indent=1) + "\n")
        print(json.dumps({k: v for k, v in report.items() if k != "hook_events"}, indent=1))
        print(f"trace: {sdir / 'trace.jsonl'}")
    finally:
        cleanup(box, a.keep, [stop, portal.stop])


def main():
    if sys.argv[1:2] == ["selftest"]:
        syntax = [f"bash -n {n}" for n, s in (("arms.sh", HERE / "arms.sh"),) if subprocess.run(["bash", "-n", str(s)]).returncode]
        syntax += ["bash -n inner.sh"] if subprocess.run(["bash", "-n"], input=INNER, text=True).returncode else []
        if bad := syntax + login_selftest() + state_selftest() + restore_selftest() + prompt_selftest():
            print("FAIL\n" + "\n".join(bad))
            sys.exit(1)
        sys.exit(grade.selftest())
    p = argparse.ArgumentParser(description="The knowhow eval: one arm, the probe, or the self-test.")
    p.add_argument("arm", choices=[*ARMS, "probe"])
    p.add_argument("--dry-run", action="store_true", help="build the box, set the arm up, check the portal, print the commands, call no model")
    p.add_argument("--max-cost-usd", type=float, help="the most this replicate may spend, background calls included")
    p.add_argument("--families", nargs="+", choices=["U", "H"], default=["U", "H"], help="only these chains")
    p.add_argument("--keep", action="store_true", help="keep the box and its snapshots")
    a = p.parse_args()
    probe(a) if a.arm == "probe" else run_arm(a)


if __name__ == "__main__":
    main()
