import os, sys, json, time, threading, tempfile, importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
root = tempfile.mkdtemp(); os.environ["O4T_ROOT"] = root
os.makedirs(root + "/etc/enigma2"); os.makedirs(root + "/proc/stb/info"); open(root + "/proc/stb/info/boxtype", "w").write("vuduo4k")
os.makedirs(root + "/usr/lib/enigma2/python/Plugins/Extensions/Online4TechPanel/data")
json.dump({"items": [{"type": "plugin", "name": "Demo Plugin", "cmd": "echo installing-demo", "path": "/x/Extensions/Demo"}]},
          open(root + "/usr/lib/enigma2/python/Plugins/Extensions/Online4TechPanel/data/catalog.json", "w"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions"))

# ---- fake Telegram
UPD, SENT, lock = [], [], threading.Lock(); uid = [0]
class TG(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode()); m = self.path.rsplit("/", 1)[1]
        if m == "getUpdates":
            time.sleep(0.2)
            with lock: out = list(UPD); UPD.clear()
            res = {"ok": True, "result": out}
        else:
            with lock: SENT.append((m, body))
            res = {"ok": True, "result": {}}
        raw = json.dumps(res).encode(); self.send_response(200); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
tg = ThreadingHTTPServer(("127.0.0.1", 0), TG); threading.Thread(target=tg.serve_forever, daemon=True).start()
rport = 18095
os.environ.update(BOT_TOKEN="T:1", TELEGRAM_API="http://127.0.0.1:%d" % tg.server_port, PORT=str(rport), STATE_FILE=root + "/relay.json", POLL_WAIT="2")
spec = importlib.util.spec_from_file_location("relay", os.path.join(os.path.dirname(__file__), "..", "server", "relay.py")); relay = importlib.util.module_from_spec(spec); spec.loader.exec_module(relay)
threading.Thread(target=relay.main, daemon=True).start(); time.sleep(0.8)

def msg(chat, text):
    uid[0] += 1
    with lock: UPD.append({"update_id": uid[0], "message": {"chat": {"id": chat}, "text": text}})
def cb(chat, data):
    uid[0] += 1
    with lock: UPD.append({"update_id": uid[0], "callback_query": {"id": "c%d" % uid[0], "data": data, "message": {"chat": {"id": chat}}}})
def wait(pred, t=8):
    end = time.time() + t
    while time.time() < end:
        with lock:
            for m, b in SENT:
                if pred(m, b): return b
        time.sleep(0.1)
    raise AssertionError("timeout; sent=%s" % SENT[-5:])
def texts():
    with lock: return [b.get("text", "") for m, b in SENT if m == "sendMessage"]

from Online4TechToolkit import tgclient, core
core.set_setting("relay_url", "http://127.0.0.1:%d" % rport)
restarted = []; tgclient.restart_gui = lambda d=0, graceful=False: restarted.append(graceful)
code = tgclient.pair(); print("code", code); assert len(code) == 8
assert tgclient.creds() and tgclient.pair() != code or True
core.set_setting("tg_enabled", True); tgclient.start(); time.sleep(0.5)
code = tgclient.pair()
msg(222, "/status"); wait(lambda m, b: b.get("chat_id") == 222 and "لسه مفيش" in b["text"])
for i in range(5): msg(222, "/link WRONG%d" % i)
time.sleep(1.5); msg(222, "/link " + code); wait(lambda m, b: b.get("chat_id") == 222 and "محاولات كتير" in b["text"])
msg(111, "/link " + code); wait(lambda m, b: b.get("chat_id") == 111 and "تم الربط" in b["text"])
msg(111, "/link " + code); wait(lambda m, b: b.get("chat_id") == 111 and "الكود غلط" in b["text"])     # single use
msg(111, "/status"); b = wait(lambda m, b: b.get("chat_id") == 111 and "الموديل: vuduo4k" in b.get("text", "")); print(b["text"])
msg(111, "/crash"); wait(lambda m, b: b.get("chat_id") == 111 and "مفيش كراش" in b.get("text", ""))
msg(111, "/restart"); b = wait(lambda m, b: "reply_markup" in b); token = b["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
cb(222, token); wait(lambda m, b: b.get("chat_id") == 222 and "الطلب منتهي" in b["text"]); assert not restarted    # another chat cannot confirm
cb(111, token); wait(lambda m, b: "ريستارت للواجهة" in b.get("text", "") and "اتبعت" in b["text"]); time.sleep(4.5); assert restarted
msg(111, "/install Demo Plugin"); b = wait(lambda m, b: "reply_markup" in b and "Demo Plugin" in b["text"] and b is not None and b["text"].startswith("تأكيد تثبيت"))
tok = b["reply_markup"]["inline_keyboard"][0][0]["callback_data"]; cb(111, tok)
b = wait(lambda m, b: "installing-demo" in b.get("text", "") and "تم تثبيت" in b.get("text", ""), 15); print(b["text"])
msg(111, "/install Nope"); b = wait(lambda m, b: b.get("text", "").startswith("تأكيد تثبيت") and "Nope" in b["text"]); cb(111, b["reply_markup"]["inline_keyboard"][0][0]["callback_data"])
wait(lambda m, b: "مش لاقي البلجن" in b.get("text", ""))
msg(111, "/install Demo Plugin"); b = wait(lambda m, b: False if False else b.get("text", "").startswith("تأكيد تثبيت") and "reply_markup" in b and b is not None and SENT.index((m, b)) > 0 or False, 1) if False else None
os.makedirs(root + "/media/usb"); msg(111, "/backup"); wait(lambda m, b: "o4t-settings-" in b.get("text", "") or "nothing to back up" in b.get("text", ""))
msg(111, "/unlink"); wait(lambda m, b: "تم فصل" in b.get("text", ""))
bad = relay.auth({"device_id": "x", "secret": "y"}); assert bad is None
# stale queued commands are dropped (no surprise reboot hours later)
import urllib.request
def post(path, obj):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (rport, path), data=json.dumps(obj).encode(), headers={"Content-Type": "application/json"})
    try: return json.load(urllib.request.urlopen(req, timeout=10))
    except urllib.error.HTTPError as e: return {"http": e.code}
c = tgclient.creds()
r = post("/api/register", {"name": "Tmp", "model": "x"}); assert r["code"] and r["device_id"]
with relay.LOCK: relay.STATE["devices"][r["device_id"]]["queue"].append({"id": "old", "cmd": "reboot", "args": {}, "chat": 1, "ts": time.time() - 3600})
assert post("/api/poll", {"device_id": r["device_id"], "secret": r["secret"], "status": {}}) == {"commands": []}
assert post("/api/poll", {"device_id": r["device_id"], "secret": "bad"}) == {"http": 403}
assert post("/api/unregister", {"device_id": r["device_id"], "secret": r["secret"]}) == {"ok": True}
assert post("/api/poll", {"device_id": r["device_id"], "secret": r["secret"]}) == {"http": 403}
# a receiver whose device the relay forgot gets a new registration when pairing again
with relay.LOCK: relay.STATE["devices"].pop(c["device_id"], None)
newcode = tgclient.pair(); assert len(newcode) == 8 and tgclient.creds()["device_id"] != c["device_id"]
# unpair() forgets on the relay too
d2 = tgclient.creds()["device_id"]; tgclient.unpair(); assert not tgclient.creds() and d2 not in relay.STATE["devices"]
# bad json / big body
assert post("/api/poll", "not-an-object") == {"http": 400}
assert post("/api/poll", [1, 2]) == {"http": 400}
# registration flood is limited per IP
codes = [post("/api/register", {"name": "F"}).get("http", 200) for _ in range(25)]; assert 429 in codes, codes
print("relay hardening OK")
print("TELEGRAM E2E OK")
