#!/usr/bin/env python3
"""python3 test_keepwarm.py: no network, no real claude, temporary folders only."""
import json, os, stat, tempfile, time
from datetime import datetime, timezone
tmp = tempfile.mkdtemp()
os.environ.update(CLAUDE_CONFIG_DIR=tmp, KEEPWARM_STATE=tmp + "/state.json")
import keepwarm as K
SID = "00000000-0000-4000-8000-000000000001"
os.makedirs(tmp + "/projects/p"); T = tmp + f"/projects/p/{SID}.jsonl"
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")
n = 0
def turn(at, read, write, ttl="1h", model="claude-opus-5-6"):
    global n; n += 1
    with open(T, "a") as f:
        f.write(json.dumps(dict(type="user", timestamp=iso(at), cwd=tmp, message={})) + "\n")
        f.write(json.dumps(dict(type="assistant", timestamp=iso(at + 30), promptCacheRequested=ttl, message=dict(
            id=f"m{n}", model=model, usage=dict(input_tokens=2, cache_read_input_tokens=read, cache_creation_input_tokens=write)))) + "\n")
fake = tmp + "/claude"; K.binary = lambda v: fake
def reply(**d):
    open(fake, "w").write("#!/bin/sh\necho '" + json.dumps(d) + "'\n"); os.chmod(fake, stat.S_IRWXU)
R = lambda: K.state["sessions"][SID]
ph = lambda: K.phase(K.refresh(SID, K.find(SID)), K.find(SID), time.time())
now = time.time()

turn(now - 56 * 60, 90_000, 10_000)
i = K.find(SID)
assert abs(i["start"] - (now - 56 * 60)) < 1, "TTL counts from request start, not from the answer"
assert K.act("/api/register", dict(id=SID, hours=0))[0] == 400
assert K.act("/api/register", dict(id=SID, hours=True))[0] == 400
assert K.act("/api/register", dict(id=SID, hours=8))[0] == 200 and ph() == "warm"
reply(usage=dict(cache_read_input_tokens=100_002, cache_creation_input_tokens=0, output_tokens=4))
K.ping(SID)
assert R()["pings"] == 1 and time.time() - R()["warm"] < 5 and not R()["stop"] and abs(R()["cost"] - 0.02008) < 1e-4
# a miss stops at once and is not retried
reply(usage=dict(cache_read_input_tokens=9_000, cache_creation_input_tokens=91_000, output_tokens=4))
K.ping(SID); assert R()["stop"] and ph() == "stopped"
# coming back restarts the clock; three failures in a row stop it
turn(time.time() - 1, 100_000, 500); assert ph() == "warm" and R()["since"] == 0
reply(is_error=True, result="usage limit reached")
for k in range(3): K.ping(SID)
assert R()["stop"] and "usage limit" in R()["stop"]
# a tool call during a ping stops the session, and every ping carries the block
turn(time.time() - .5, 100_000, 500); assert ph() == "warm"
reply(subtype="error_max_turns", is_error=True, usage=dict(cache_read_input_tokens=100_502, output_tokens=40))
K.ping(SID); assert "工具" in R()["stop"] and ph() == "stopped"
turn(time.time(), 100_000, 500); assert ph() == "warm"
open(fake, "w").write(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {tmp}/args\necho '{{}}'\n"); K.ping(SID)
args = open(tmp + "/args").read().split("\n"); assert K.NO_TOOLS in args and args[args.index("--permission-mode") + 1] == "dontAsk"
# hour cap, expiry, 5-minute cache, compaction
turn(time.time() + .5, 100_000, 500); assert ph() == "warm"
R()["hours"] = 0.5; assert ph() == "capped"
R()["hours"] = 8; R()["warm"] -= 3600; assert ph() == "cold"
turn(time.time() + 1, 100_000, 500, ttl="5m"); assert ph() == "short_ttl"
turn(time.time() + 2, 100_000, 500)
open(T, "a").write(json.dumps(dict(type="system", subtype="compact_boundary")) + "\n"); assert ph() == "cold"
# saving is credited only after a real gap that pings covered
open(T, "w").close(); K._cache.clear(); t0 = time.time() + 10
turn(t0, 90_000, 10_000); ph(); R()["since"] = 2; s0 = R()["saved"]
turn(t0 + 7200, 100_000, 300); ph(); assert abs(R()["saved"] - s0 - 100_002 * .895 * 7.8 / 1e6) < 1e-6
before = open(T).read(); reply(usage=dict(cache_read_input_tokens=100_302)); K.ping(SID); assert open(T).read() == before
assert K.act("/api/unregister", dict(id=SID))[0] == 200 and not K.state["sessions"]
# web access: nothing without the key, for reads and writes alike
import threading, urllib.error, urllib.request as U
K.KEY = K.key(); assert K.key() == K.KEY and stat.S_IMODE(os.stat(K.KEY_FILE).st_mode) == 0o600
web = K.ThreadingHTTPServer(("127.0.0.1", 0), K.Handler); threading.Thread(target=web.serve_forever, daemon=True).start()
class Stay(U.HTTPRedirectHandler):
    def redirect_request(self, *a): return None
def http(path, body=None, **head):
    q = U.Request(f"http://127.0.0.1:{web.server_port}{path}", body, {k.replace("_", "-"): v for k, v in head.items()})
    try: r = U.build_opener(Stay).open(q)
    except urllib.error.HTTPError as e: r = e
    return r.status, r.headers.get("Set-Cookie") or "", r.read().decode()
good, on = "keepwarm=" + K.KEY, b'{"enabled": true}'
for path in ("/", "/api/state", "/tokens.css", "/?key=wrong"):
    code, cookie, text = http(path); assert code == 401 and not cookie and K.KEY not in text
assert http("/api/state", Cookie="keepwarm=wrong")[0] == 401
assert http("/api/service", on, X_Keepwarm="1")[0] == 401 and not K.state["enabled"]
assert http("/api/service", on, Cookie=good)[0] == 403 and not K.state["enabled"]
assert http("/api/state", Cookie=good, Host="evil.example")[0] == 403
code, cookie, _ = http("/?key=" + K.KEY); assert code == 303 and "HttpOnly; SameSite=Strict" in cookie
assert http("/api/state", Cookie=good)[0] == 200 and K.KEY not in http("/", Cookie=good)[2]
assert http("/api/service", on, Cookie=good, X_Keepwarm="1")[0] == 200 and K.state["enabled"]
print("ok")
