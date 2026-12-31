#!/usr/bin/env python3
"""keepwarm: keep the prompt cache of chosen Claude Code sessions warm.

Local web page + scheduler. Python stdlib only, listens on 127.0.0.1 only.
    python3 keepwarm.py [--port 8787]
    python3 keepwarm.py --url      print the private link that opens the page
Unofficial. Not affiliated with Anthropic.
"""
import argparse, glob, hmac, json, os, re, secrets, subprocess, threading, time, urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
VERSIONS = os.path.expanduser("~/.local/share/claude/versions")
STATE_FILE = os.environ.get("KEEPWARM_STATE") or os.path.join(HERE, "state.json")
KEY_FILE = os.path.join(os.path.dirname(STATE_FILE), "secret")
UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
PROMPT = "Keep-alive ping. Reply with exactly: OK. Do not call any tool."
# A resumed session may hold text that asks for tool calls, and nobody is watching a ping. Block every
# tool with a hook: unlike removing tools, that leaves the tool list, and so the cached prefix, unchanged.
# disableAllHooks is pinned because a project may set it, which would switch the block off.
NO_TOOLS = json.dumps({"disableAllHooks": False, "hooks": {"PreToolUse": [{"matcher": "*", "hooks": [
    {"type": "command", "command": "echo 'keepwarm: tools are blocked during a ping' >&2; exit 2"}]}]}})

TTL = 3600            # one-hour cache, counted from the START of a request
PING_AT = 55 * 60     # ping this long after the last request started
SAFETY = 45           # treat the cache as gone this many seconds early
HIT_OK = 0.8          # a ping must read at least this share of the context
COLD_HIT = 0.105      # share still served by shared prefixes after expiry (measured 2026-12)
FIRST_TAIL = 4000     # tokens the first ping writes (measured 3.5k-5.6k)

# $ per million tokens: cache read, 1-hour cache write; cap = suggested hours.
# read = 0.05x input on Opus/Sonnet 5.5+, 0.025x on Fable 5.1+, 0.1x elsewhere; write = 2x input.
MODELS = [
    ("claude-opus-5-6", "Opus 5.6", 0.20, 8, 18), ("claude-opus-5-5", "Opus 5.5", 0.20, 8, 18),
    ("claude-sonnet-5-6", "Sonnet 5.6", 0.10, 4, 18), ("claude-sonnet-5-5", "Sonnet 5.5", 0.10, 4, 18),
    ("claude-fable-5-2", "Fable 5.2", 0.20, 16, 24), ("claude-fable-5-1", "Fable 5.1", 0.25, 20, 24),
    ("claude-opus-5", "Opus 5", 0.50, 10, 4), ("claude-opus-4-8", "Opus 4.8", 0.50, 10, 4),
    ("claude-sonnet-5", "Sonnet 5", 0.20, 4, 4), ("claude-haiku-5-5", "Haiku 5.5", 0.05, 1, 4),
]


def model_row(model):
    hits = [m for m in MODELS if model == m[0] or model.startswith(m[0] + "-2") or model.startswith(m[0] + "[")]
    return hits[0] if hits else None


def price(model, ctx):
    m = model_row(model)
    if not m:
        return None
    if m[0] == "claude-haiku-5-5" and ctx <= 100_000:
        return 0.01, 0.2
    return m[2], m[3]


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


# ---------- reading transcripts (never written to) ----------
_cache = {}


def lines_of(path, tail):
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        if tail and size > tail:
            f.seek(size - tail)
            f.readline()
        for raw in f:
            yield raw


def parse(path, tail):
    out = dict(title=None, prompt=None, reqs=[], compacted=False, model=None, effort=None,
               version=None, ttl=None, entry=None)
    seen, api_start, user_start = {}, None, None
    for raw in lines_of(path, tail):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        t = d.get("type")
        if t in ("ai-title", "custom-title"):
            title = d.get("customTitle") or d.get("aiTitle")
            if title and not (t == "ai-title" and out.get("custom")):
                out["title"] = title
                out["custom"] = t == "custom-title"
        elif t == "last-prompt":
            out["prompt"] = d.get("lastPrompt")
        elif t == "api-request" and d.get("querySource") == "repl_main_thread":
            api_start = ts(d["timestamp"])
        elif t == "system" and d.get("subtype") == "compact_boundary":
            out["compacted"] = True
        elif t == "user" and not d.get("isSidechain") and d.get("timestamp"):
            user_start = ts(d["timestamp"])
        elif t == "assistant" and not d.get("isSidechain"):
            m = d.get("message") or {}
            u, mid = m.get("usage"), m.get("id")
            if not u or not mid or m.get("model") == "<synthetic>" or mid in seen:
                continue
            seen[mid] = 1
            end = ts(d["timestamp"])
            starts = [s for s in (api_start, user_start) if s and s <= end]
            cr, cw = u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0
            c = u.get("cache_creation") or {}
            out["reqs"].append(dict(start=max(starts) if starts else end, cr=cr,
                                    ctx=cr + cw + (u.get("input_tokens") or 0)))
            ttl = d.get("promptCacheRequested")
            if not ttl and cw:
                ttl = "1h" if c.get("ephemeral_1h_input_tokens") else "5m"
            out.update(model=m["model"], compacted=False, version=d.get("version"), ttl=ttl or out["ttl"],
                       effort=d.get("effort") or out["effort"], entry=d.get("entrypoint"))
    return out


def scan(path):
    """Facts about one session, cached on (mtime, size)."""
    st = os.stat(path)
    key = (st.st_mtime_ns, st.st_size)
    if path in _cache and _cache[path][0] == key:
        return _cache[path][1]
    p = parse(path, 2_000_000)
    if not p["reqs"] and st.st_size > 2_000_000:
        p = parse(path, 0)
    info = None
    if p["reqs"]:
        cwd = None
        for raw in lines_of(path, 0):
            try:
                cwd = json.loads(raw).get("cwd")
            except ValueError:
                pass
            if cwd:
                break
        last = p["reqs"][-1]
        info = dict(p, id=os.path.basename(path)[:-6], cwd=cwd, start=last["start"], ctx=last["ctx"])
    _cache[path] = (key, info)
    return info


def live_sessions():
    """Sessions with a Claude Code window open right now: id -> name."""
    out = {}
    for f in glob.glob(os.path.join(CLAUDE, "sessions", "*.json")):
        try:
            with open(f) as fh:
                d = json.load(fh)
            if os.name == "posix":                   # on Windows os.kill would end the process
                os.kill(d["pid"], 0)
            out[d["sessionId"]] = d.get("name")
        except (OSError, ValueError, KeyError):
            continue
    return out


def find(sid):
    if not isinstance(sid, str) or not UUID.match(sid):
        return None
    hits = glob.glob(os.path.join(CLAUDE, "projects", "*", sid + ".jsonl"))
    return scan(hits[0]) if hits else None


# ---------- state ----------
lock = threading.RLock()
state = {"enabled": False, "sessions": {}, "log": []}
busy = set()
KEY = ""


def load():
    try:
        with open(STATE_FILE) as f:
            state.update(json.load(f))
    except FileNotFoundError:
        pass


def save():
    tmp = STATE_FILE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_FILE)


def key():
    """Per-install secret, readable by the owner only. Other users of this machine can reach the port."""
    try:
        fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32))
    except FileExistsError:
        pass
    with open(KEY_FILE) as f:
        value = f.read().strip()
    if len(value) < 32:
        raise SystemExit(f"{KEY_FILE} is damaged: delete it and start again")
    return value


def same(given):
    return hmac.compare_digest((given or "").encode(), KEY.encode())


def proof(nonce, port):
    """Tied to the real listening port, so a proof cannot be relayed from another port."""
    return hmac.new(KEY.encode(), f"hello:{port}:{nonce}".encode(), "sha256").hexdigest()


def is_ours(port):
    """Another user could hold the port: check the listener knows the key before showing a link to it."""
    nonce = secrets.token_hex(16)
    for _ in range(20):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/hello?nonce={nonce}", timeout=3) as r:
                return hmac.compare_digest(str(json.load(r).get("proof")), proof(nonce, port))
        except (OSError, ValueError, AttributeError):
            time.sleep(0.25)
    return False


def note(sid, kind, code, **args):
    """Messages are stored as codes; the page has the wording in each language."""
    state["log"] = ([dict(t=time.time(), id=sid, kind=kind, code=code, args=args)] + state["log"])[:200]


def refresh(sid, info):
    """Notice when the user has used the session again, and restart its clock."""
    r = state["sessions"][sid]
    if info["start"] <= r["base"]:
        return r
    old, r["base"] = r["base"], info["start"]
    if r["since"]:                                    # we pinged while they were away
        first = next((q for q in info["reqs"] if q["start"] > old), None)
        p = price(info["model"], r["ctx"])
        if first and first["start"] - old > TTL:
            if first["cr"] >= HIT_OK * r["ctx"]:
                if p:
                    r["saved"] += r["ctx"] * (1 - COLD_HIT) * (p[1] - p[0]) / 1e6
                note(sid, "ok", "back_warm", hours=round((first["start"] - old) / 3600, 1))
            else:
                note(sid, "warn", "back_cold")
    r.update(warm=info["start"], since=0, fails=0, stop=None, ctx=info["ctx"])
    save()
    return r


def phase(r, info, now):
    if r.get("stop"):
        return "stopped"
    if not model_row(info["model"]):
        return "unknown_model"
    if info["ttl"] == "5m":
        return "short_ttl"
    if info["compacted"] or now >= r["warm"] + TTL - SAFETY:
        return "cold"
    if r["warm"] + PING_AT > r["base"] + r["hours"] * 3600:
        return "capped"
    return "warm"


def binary(version):
    """The build that session last ran on: another build can change the prefix."""
    if version and re.fullmatch(r"[0-9.]+", version):
        p = os.path.join(VERSIONS, version)
        if os.access(p, os.X_OK):
            return p
    return "claude"


def ping(sid):
    info = find(sid)
    with lock:
        if not info or sid in busy or sid not in state["sessions"]:
            return
        busy.add(sid)
    started = time.time()
    try:
        env = {k: v for k, v in os.environ.items()
               if k == "CLAUDE_CONFIG_DIR" or not (k.startswith("CLAUDE") or k in ("AI_AGENT", "ANTHROPIC_API_KEY"))}
        cmd = [binary(info["version"]), "-p", PROMPT, "--resume", sid, "--fork-session",
               "--no-session-persistence", "--model", info["model"], "--max-turns", "1", "--output-format", "json",
               "--settings", NO_TOOLS, "--permission-mode", "dontAsk"]
        if info["effort"]:
            cmd += ["--effort", info["effort"]]
        error, u, tool = None, {}, False
        try:
            p = subprocess.run(cmd, cwd=info["cwd"], env=env, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=180)
            d = json.loads(p.stdout)
            d = d[-1] if isinstance(d, list) else d
            u = d.get("usage") or {}
            tool = d.get("subtype") == "error_max_turns" or bool(d.get("permission_denials"))
            if d.get("is_error") and not tool:
                error = str(d.get("result") or d.get("subtype"))[:200]
        except subprocess.TimeoutExpired:
            error = "timeout: 180 s"
        except (OSError, ValueError) as e:
            error = f"{type(e).__name__}: {e}"[:200]
        read, write = u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0
        with lock:
            r = state["sessions"].get(sid)
            if not r:
                return
            pr = price(info["model"], info["ctx"])
            if read or write:
                r["pings"] += 1
                r["since"] += 1
                r["read"] += read
                r["write"] += write
                if pr:                                # output price = 5x input = 2.5x the 1h write price
                    r["cost"] += (read * pr[0] + write * pr[1] + (u.get("output_tokens") or 0) * pr[1] * 2.5) / 1e6
            if tool:                                  # the only way to need a second turn is a tool call
                r["stop"] = dict(code="tool")
                note(sid, "warn", "tool")
            elif error and not read:
                r["fails"] += 1
                note(sid, "warn", "ping_failed", error=error)
                if r["fails"] >= 3:
                    r["stop"] = dict(code="failed3", args=dict(error=error))
            elif read < HIT_OK * info["ctx"]:
                r["stop"] = dict(code="miss", args=dict(read=read, ctx=info["ctx"]))
                note(sid, "warn", "miss", read=read, ctx=info["ctx"])
            else:
                r.update(warm=started, fails=0)
                note(sid, "ok", "hit", read=read, write=write)
            save()
    finally:
        with lock:
            busy.discard(sid)


def loop():
    while True:
        try:
            due = []
            with lock:
                for sid in list(state["sessions"]):
                    info = find(sid)
                    if not info:
                        continue
                    r, now = refresh(sid, info), time.time()
                    retry = r["fails"] and now < r.get("tried", 0) + 60
                    if state["enabled"] and phase(r, info, now) == "warm" and now >= r["warm"] + PING_AT and not retry:
                        r["tried"] = now
                        due.append(sid)
            for sid in due:                           # one at a time
                ping(sid)
        except Exception as e:                        # the loop must outlive one bad transcript
            print("loop:", repr(e), flush=True)
        time.sleep(10)


# ---------- web ----------
def snapshot():
    live, now, rows = live_sessions(), time.time(), []
    for path in glob.glob(os.path.join(CLAUDE, "projects", "*", "*.jsonl")):
        try:
            s = scan(path)
        except OSError:
            continue
        if not s or s["entry"] == "sdk-cli" and s["id"] not in state["sessions"]:
            continue
        m = model_row(s["model"])
        title = live.get(s["id"]) or s["title"] or (s["prompt"] or "").strip()[:60] or s["id"][:8]
        row = dict(id=s["id"], title=title, cwd=s["cwd"], model=s["model"], name=m[1] if m else s["model"],
                   ctx=s["ctx"], start=s["start"], ttl=s["ttl"], live=s["id"] in live, cap=m[4] if m else None,
                   compacted=s["compacted"])
        with lock:
            if s["id"] in state["sessions"]:
                r = refresh(s["id"], s)
                row["reg"] = dict(r, phase=phase(r, s, now), busy=s["id"] in busy)
        rows.append(row)
    rows.sort(key=lambda r: -r["start"])
    with lock:
        return dict(now=now, enabled=state["enabled"], sessions=rows, log=state["log"][:30],
                    ttl=TTL, ping_at=PING_AT, cold_hit=COLD_HIT, first_tail=FIRST_TAIL,
                    models=[dict(id=a, name=b, read=c, write=d, cap=e) for a, b, c, d, e in MODELS])


def act(path, body):
    sid = body.get("id")
    if path == "/api/service":
        with lock:
            state["enabled"] = bool(body.get("enabled"))
            note(None, "ok", "service_on" if state["enabled"] else "service_off")
            save()
        return 200, {}
    info = find(sid)
    if path == "/api/register":
        hours = body.get("hours")
        if not info or isinstance(hours, bool) or not isinstance(hours, (int, float)) or not 1 <= hours <= 240:
            return 400, {"error": "bad_register"}
        with lock:
            r = state["sessions"].get(sid)
            if r:
                r["hours"] = hours
            else:
                state["sessions"][sid] = dict(hours=hours, added=time.time(), base=info["start"], warm=info["start"],
                                              ctx=info["ctx"], since=0, pings=0, read=0, write=0, cost=0.0,
                                              saved=0.0, fails=0, stop=None)
            save()
        return 200, {}
    with lock:
        if sid not in state["sessions"]:
            return 404, {"error": "not_registered"}
        if path == "/api/unregister":
            del state["sessions"][sid]
            save()
            return 200, {}
        if path == "/api/ping":
            if not info or phase(state["sessions"][sid], info, time.time()) not in ("warm", "capped"):
                return 409, {"error": "cache_gone"}
            threading.Thread(target=ping, args=(sid,), daemon=True).start()
            return 200, {}
    return 404, {"error": "not found"}


FILES = {"/": ("index.html", "text/html"), "/tokens.css": ("tokens.css", "text/css"),
         "/base.css": ("base.css", "text/css"), "/lang.js": ("lang.js", "text/javascript")}


class Handler(BaseHTTPRequestHandler):
    def send(self, code, data, ctype="application/json"):
        data = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in (("Content-Type", ctype + "; charset=utf-8"), ("Content-Length", str(len(data))),
                     ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        """Only pages opened as localhost: blocks DNS rebinding."""
        return urlsplit("//" + (self.headers.get("Host") or "")).hostname in ("127.0.0.1", "localhost")

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        if not self.local():
            return self.send(403, {"error": "localhost only"})
        if path == "/api/hello":                       # proves this is keepwarm without revealing the key
            nonce = (parse_qs(url.query).get("nonce") or [""])[0]
            return self.send(200, {"proof": proof(nonce, self.server.server_port)}) if len(nonce) >= 16 else self.send(400, {"error": "bad request"})
        if path.startswith("/api/") and not same(self.headers.get("X-Keepwarm-Key")):
            return self.send(401, {"error": "need_key"})
        if path == "/api/state":
            return self.send(200, snapshot())
        if path in FILES:
            with open(os.path.join(HERE, FILES[path][0]), "rb") as f:
                return self.send(200, f.read(), FILES[path][1])
        self.send(404, {"error": "not found"})

    def do_POST(self):
        # A custom header also stops other sites: it needs a CORS preflight, which is never granted.
        if not self.local():
            return self.send(403, {"error": "localhost only"})
        if not same(self.headers.get("X-Keepwarm-Key")):
            return self.send(401, {"error": "need_key"})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096)))
            assert isinstance(body, dict)
        except (ValueError, AssertionError):
            return self.send(400, {"error": "bad request"})
        self.send(*act(urlsplit(self.path).path, body))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--url", action="store_true", help="print the private link and exit")
    args = ap.parse_args()
    port, KEY = args.port, key()
    if args.url:
        if not is_ours(port):
            raise SystemExit(f"keepwarm is not answering on port {port}. Start it first.")
        print(f"http://127.0.0.1:{port}/#{KEY}")      # the address just checked; after the #, so never sent
        raise SystemExit
    load()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=loop, daemon=True).start()
    print(f"keepwarm is on port {port}. To open it: python3 keepwarm.py --url --port {port}", flush=True)
    server.serve_forever()
