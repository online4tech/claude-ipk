#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Online4Tech relay: ONE Telegram bot that controls many receivers.

The bot token lives only here (environment variable BOT_TOKEN), never inside the plugin.
Receivers call this server over HTTPS (outbound only, so no port forwarding is needed on the customer's side).

Run:  BOT_TOKEN=123:abc PORT=8095 python3 relay.py        (Python 3.6+, standard library only)
Behind a reverse proxy (nginx/Caddy) also set TRUST_PROXY=1 so per-IP limits use X-Forwarded-For.
Put it behind HTTPS (nginx / Caddy / Cloudflare tunnel) and set RELAY_URL in the plugin's version.py.
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
try:
    from http.server import ThreadingHTTPServer
except ImportError:                                   # Python 3.6
    from socketserver import ThreadingMixIn

    class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
        daemon_threads = True

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
TG_API = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
PORT = int(os.environ.get("PORT", "8095"))
STATE_FILE = os.environ.get("STATE_FILE", "relay_state.json")
POLL_WAIT = int(os.environ.get("POLL_WAIT", "20"))          # long-poll seconds for receivers
OFFLINE_AFTER = int(os.environ.get("OFFLINE_AFTER", "300"))  # seconds without contact = offline alert
TEMP_ALERT = int(os.environ.get("TEMP_ALERT", "85"))
TRUST_PROXY = os.environ.get("TRUST_PROXY") == "1"
CMD_TTL = 300                                                # a queued command older than this is dropped (no surprise reboots later)
REGISTER_LIMIT = 20                                          # new receivers per IP per hour
FORGET_AFTER = 90 * 86400                                    # receivers silent this long are deleted
CODE_TTL = 600
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"           # no 0/O/1/I

LOCK = threading.RLock()
COND = threading.Condition(LOCK)
STATE = {"devices": {}, "codes": {}, "users": {}, "confirm": {}}
FAILS = {}      # chat -> [timestamps] of wrong /link codes
REGS = {}       # ip -> [timestamps] of registrations

CONFIRM_CMDS = {"restart": "ريستارت للواجهة", "reboot": "ريبوت للرسيفر", "install": "تثبيت بلجن"}
SIMPLE_CMDS = {"crash": "تقرير الكراش", "backup": "نسخة من الإعدادات", "status": "الحالة"}


# ------------------------------------------------------------------ state
def load():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        for key in STATE:
            STATE[key] = data.get(key, {})
    except (OSError, ValueError):
        pass
    now = time.time()
    for dev in STATE["devices"].values():       # grace period after a relay restart: no false "offline" alerts
        if dev.get("last_seen"):
            dev["last_seen"] = now
        dev["alert_offline"] = False


def save():
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(STATE, fh)
    os.replace(tmp, STATE_FILE)


def hash_secret(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def new_code(device_id):
    with LOCK:
        for code, info in list(STATE["codes"].items()):
            if info["device"] == device_id or info["exp"] < time.time():
                del STATE["codes"][code]
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        STATE["codes"][code] = {"device": device_id, "exp": time.time() + CODE_TTL}
        save()
        return code


def auth(body):
    """Return the device when device_id + secret match, else None."""
    dev = STATE["devices"].get(str(body.get("device_id", "")))
    secret = str(body.get("secret", ""))
    if dev and hmac.compare_digest(dev["secret_hash"], hash_secret(secret)):
        return dev
    return None


# ------------------------------------------------------------------ telegram
def tg(method, **params):
    if not BOT_TOKEN:
        return None
    req = urllib.request.Request("%s/bot%s/%s" % (TG_API, BOT_TOKEN, method),
                                 data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            return json.loads(resp.read().decode())
    except Exception as exc:
        print("telegram %s failed: %s" % (method, exc))
        return None


def say(chat, text, buttons=None):
    params = {"chat_id": chat, "text": text[:4000]}
    if buttons:
        params["reply_markup"] = {"inline_keyboard": buttons}
    tg("sendMessage", **params)


def device_of(chat):
    """The device this chat currently controls (or None)."""
    with LOCK:
        mine = [d for d, v in STATE["devices"].items() if chat in v["chats"]]
        if not mine:
            return None
        cur = STATE["users"].get(str(chat), {}).get("current")
        return cur if cur in mine else mine[0]


def ago(ts):
    secs = int(time.time() - ts)
    if secs < 90:
        return "دلوقتي"
    if secs < 5400:
        return "من %d دقيقة" % (secs // 60)
    return "من %d ساعة" % (secs // 3600)


def status_text(dev):
    st = dev.get("status", {})
    online = time.time() - dev.get("last_seen", 0) < 90
    lines = ["%s %s" % ("🟢" if online else "🔴", dev["name"]), "آخر اتصال: " + ago(dev.get("last_seen", 0))]
    for key, label in (("model", "الموديل"), ("image", "الصورة"), ("uptime", "شغال من"), ("temp", "الحرارة"),
                       ("flash", "فلاش فاضي"), ("ram", "رام فاضية"), ("version", "البلجن")):
        if st.get(key):
            lines.append("%s: %s" % (label, st[key]))
    return "\n".join(lines)


def queue_command(chat, dev_id, cmd, args=None):
    with COND:
        dev = STATE["devices"][dev_id]
        cid = secrets.token_hex(4)
        dev["queue"].append({"id": cid, "cmd": cmd, "args": args or {}, "chat": chat, "ts": time.time()})
        COND.notify_all()
        save()
    say(chat, "اتبعت للرسيفر: " + (CONFIRM_CMDS.get(cmd) or SIMPLE_CMDS.get(cmd, cmd)) + "…")


def ask_confirm(chat, dev_id, cmd, args):
    token = secrets.token_hex(6)
    with LOCK:
        for t, v in list(STATE["confirm"].items()):
            if v["exp"] < time.time():
                del STATE["confirm"][t]
        STATE["confirm"][token] = {"chat": chat, "device": dev_id, "cmd": cmd, "args": args, "exp": time.time() + 120}
        name = STATE["devices"][dev_id]["name"]
    what = CONFIRM_CMDS[cmd] + (" (%s)" % args["name"] if args.get("name") else "")
    say(chat, "تأكيد %s على %s؟" % (what, name),
        [[{"text": "✅ تأكيد", "callback_data": "ok:" + token}, {"text": "❌ إلغاء", "callback_data": "no:" + token}]])


HELP = ("أهلاً في بوت Online4Tech 👋\n"
        "/link CODE  ربط الرسيفر (الكود بيظهر في البلجن > تحكم تليجرام)\n"
        "/devices  أجهزتك   /use N  اختيار جهاز\n"
        "/status  حالة الرسيفر\n/crash  تفسير آخر كراش\n/backup  نسخة إعدادات\n"
        "/install اسم_البلجن  تثبيت من كتالوج البانل\n/restart  ريستارت واجهة   /reboot  ريبوت\n/unlink  فصل الجهاز")


def handle_message(chat, text, ctype="private"):
    text = (text or "").strip()
    cmd, _, arg = text.partition(" ")
    cmd = cmd.split("@")[0].lower()
    arg = arg.strip()
    if cmd in ("/start", "/help"):
        return say(chat, HELP)
    if ctype != "private":                      # groups/channels: anyone in them could press buttons or send commands
        return say(chat, "الأوامر دي بتشتغل في محادثة خاصة مع البوت بس.")
    if cmd == "/link":
        now = time.time()
        recent = [t for t in FAILS.get(chat, []) if now - t < 600]
        if len(recent) >= 5:
            return say(chat, "محاولات كتير غلط. استنى 10 دقايق.")
        with LOCK:
            info = STATE["codes"].get(arg.upper())
            if not info or info["exp"] < now:
                FAILS[chat] = recent + [now]
                return say(chat, "الكود غلط أو منتهي. اطلب كود جديد من البلجن.")
            dev = STATE["devices"].get(info["device"])
            del STATE["codes"][arg.upper()]
            if dev is None:                                   # the receiver was removed after the code was made
                save()
                return say(chat, "الجهاز ده اتشال. اطلب كود جديد من البلجن.")
            if chat not in dev["chats"]:
                dev["chats"].append(chat)
            STATE["users"].setdefault(str(chat), {})["current"] = info["device"]
            save()
        return say(chat, "تم الربط ✅ %s\nجرّب /status" % dev["name"])
    dev_id = device_of(chat)
    if cmd == "/devices":
        with LOCK:
            mine = [d for d, v in STATE["devices"].items() if chat in v["chats"]]
            if not mine:
                return say(chat, "مفيش أجهزة مربوطة. استخدم /link CODE")
            return say(chat, "\n\n".join("%d) %s" % (i + 1, status_text(STATE["devices"][d])) + ("  ⬅" if d == dev_id else "")
                                         for i, d in enumerate(mine)))
    if cmd == "/use":
        with LOCK:
            mine = [d for d, v in STATE["devices"].items() if chat in v["chats"]]
            if arg.isdigit() and 1 <= int(arg) <= len(mine):
                STATE["users"].setdefault(str(chat), {})["current"] = mine[int(arg) - 1]
                save()
                return say(chat, "تمام، الجهاز الحالي: " + STATE["devices"][mine[int(arg) - 1]]["name"])
        return say(chat, "اكتب /use رقم_الجهاز (شوف /devices)")
    if not dev_id:
        return say(chat, "لسه مفيش جهاز مربوط. افتح البلجن > تحكم تليجرام وخد الكود وابعت /link CODE")
    if cmd == "/status":
        return say(chat, status_text(STATE["devices"][dev_id]))
    if cmd == "/unlink":
        with LOCK:
            dev = STATE["devices"][dev_id]
            if chat in dev["chats"]:
                dev["chats"].remove(chat)
            dev["queue"] = [c for c in dev["queue"] if c.get("chat") != chat]      # nothing of this chat runs later
            for t, v in list(STATE["confirm"].items()):
                if v["chat"] == chat and v["device"] == dev_id:
                    del STATE["confirm"][t]
            save()
        return say(chat, "تم فصل الجهاز.")
    if cmd in ("/crash", "/backup"):
        return queue_command(chat, dev_id, cmd[1:])
    if cmd in ("/restart", "/reboot"):
        return ask_confirm(chat, dev_id, cmd[1:], {})
    if cmd == "/install":
        if not arg or len(arg) > 80:
            return say(chat, "اكتب اسم البلجن زي ما هو في البانل. مثال: /install Multi-Iptv-Adder")
        return ask_confirm(chat, dev_id, "install", {"name": arg})
    say(chat, "مش فاهم الأمر. /help")


def handle_callback(cb):
    chat = cb["message"]["chat"]["id"]
    tg("answerCallbackQuery", callback_query_id=cb["id"])
    if cb["message"]["chat"].get("type", "private") != "private":
        return
    action, _, token = (cb.get("data") or "").partition(":")
    with LOCK:
        pend = STATE["confirm"].get(token)
        if pend and pend["chat"] == chat:
            del STATE["confirm"][token]          # only its owner can use (or cancel) a request
        else:
            pend = None
    if not pend or pend["exp"] < time.time():
        return say(chat, "الطلب منتهي. ابعته تاني.")
    if action != "ok":
        return say(chat, "اتلغى.")
    with LOCK:
        allowed = chat in STATE["devices"].get(pend["device"], {}).get("chats", [])
    if allowed:
        queue_command(chat, pend["device"], pend["cmd"], pend["args"])


def bot_loop():
    offset = 0
    while True:
        res = tg("getUpdates", offset=offset, timeout=25)
        if not res or not res.get("ok"):
            time.sleep(5)
            continue
        for upd in res["result"]:
            offset = upd["update_id"] + 1
            try:
                if "callback_query" in upd:
                    handle_callback(upd["callback_query"])
                elif upd.get("message", {}).get("text"):
                    handle_message(upd["message"]["chat"]["id"], upd["message"]["text"],
                                   upd["message"]["chat"].get("type", "private"))
            except Exception as exc:
                print("update failed: %s" % exc)


def watch_loop():
    """Offline / overheating alerts."""
    while True:
        time.sleep(30)
        out = []                                          # (chat, text) - sent after the lock is released
        changed = False
        with LOCK:
            for did, dev in list(STATE["devices"].items()):
                seen = dev.get("last_seen", 0)
                stale = time.time() - (seen or dev.get("created", time.time()))
                if stale > (FORGET_AFTER if seen else 86400):          # long silent, or registered and never connected
                    del STATE["devices"][did]
                    changed = True
                    continue
                if not seen:
                    continue
                if time.time() - seen > OFFLINE_AFTER and not dev.get("alert_offline"):
                    dev["alert_offline"] = True
                    out += [(chat, "🔴 %s مش متصل بقاله %s" % (dev["name"], ago(seen).replace("من ", ""))) for chat in dev["chats"]]
                temp = str(dev.get("status", {}).get("temp", "")).replace("°C", "").strip()
                try:
                    hot = float(temp) >= TEMP_ALERT
                except ValueError:
                    hot = False
                if hot and not dev.get("alert_temp"):
                    dev["alert_temp"] = True
                    out += [(chat, "🌡️ %s حرارته عالية: %s°C" % (dev["name"], temp)) for chat in dev["chats"]]
                elif not hot:
                    dev["alert_temp"] = False
            if changed:
                save()
        for chat, text in out:
            say(chat, text)


# ------------------------------------------------------------------ receiver API
class Handler(BaseHTTPRequestHandler):
    timeout = 15                                          # a stalled client must not hold a thread forever

    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.reply(200, {"service": "online4tech-relay", "ok": True})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 0:
                return self.reply(400, {"error": "bad length"})
            if size > 65536:
                return self.reply(413, {"error": "too large"})
            body = json.loads(self.rfile.read(size).decode() or "{}")
        except Exception:
            return self.reply(400, {"error": "bad json"})
        if not isinstance(body, dict):
            return self.reply(400, {"error": "bad json"})
        path = self.path.split("?")[0]
        if path == "/api/register":
            return self.register(body)
        dev = auth(body)
        if not dev:
            return self.reply(403, {"error": "auth"})
        did = str(body["device_id"])
        if path == "/api/newcode":
            return self.reply(200, {"code": new_code(did), "expires_in": CODE_TTL})
        if path == "/api/poll":
            return self.poll(dev, body)
        if path == "/api/result":
            target = body.get("chat")
            for chat in ([target] if target in dev["chats"] else ([] if target is not None else list(dev["chats"]))):
                say(chat, "%s:\n%s" % (dev["name"], str(body.get("text", ""))[:3500]))
            return self.reply(200, {"ok": True})
        if path == "/api/notify":
            for chat in list(dev["chats"]):
                say(chat, "%s:\n%s" % (dev["name"], str(body.get("text", ""))[:3500]))
            return self.reply(200, {"ok": True})
        if path == "/api/unregister":
            with LOCK:
                STATE["devices"].pop(did, None)
                for c in [c for c, v in STATE["codes"].items() if v["device"] == did]:
                    del STATE["codes"][c]
                save()
            return self.reply(200, {"ok": True})
        self.reply(404, {"error": "unknown"})

    def client_ip(self):
        if TRUST_PROXY:
            fwd = self.headers.get("X-Forwarded-For", "")
            if fwd:
                return fwd.split(",")[-1].strip()         # the entry added by OUR proxy; the left ones can be forged
        return self.client_address[0]

    def register(self, body):
        ip, now = self.client_ip(), time.time()
        with LOCK:
            recent = [t for t in REGS.get(ip, []) if now - t < 3600]
            if len(recent) >= REGISTER_LIMIT:
                return self.reply(429, {"error": "too many registrations"})
            REGS[ip] = recent + [now]
        name = str(body.get("name") or "Receiver")[:40]
        model = str(body.get("model") or "")[:40]
        did, secret = secrets.token_hex(6), secrets.token_hex(16)
        with LOCK:
            if len(STATE["devices"]) >= 5000:
                return self.reply(503, {"error": "full"})
            STATE["devices"][did] = {"secret_hash": hash_secret(secret), "name": "%s%s" % (name, " (%s)" % model if model else ""),
                                     "chats": [], "queue": [], "last_seen": 0, "status": {}, "created": time.time()}
            save()
        self.reply(200, {"device_id": did, "secret": secret, "code": new_code(did), "expires_in": CODE_TTL})

    def poll(self, dev, body):
        back = []
        with COND:
            dev["last_seen"] = time.time()
            if isinstance(body.get("status"), dict):
                dev["status"] = {str(k)[:20]: str(v)[:80] for k, v in list(body["status"].items())[:12]}
            if dev.get("alert_offline"):
                dev["alert_offline"] = False
                back = [(chat, "🟢 %s رجع متصل" % dev["name"]) for chat in dev["chats"]]
        for chat, text in back:                           # never talk to Telegram while holding the lock
            say(chat, text)
        with COND:
            end = time.time() + POLL_WAIT
            while not dev["queue"] and time.time() < end:
                COND.wait(timeout=1.0)
            cmds, dev["queue"] = dev["queue"], []
            cmds = [c for c in cmds if time.time() - c.get("ts", 0) < CMD_TTL]
            if cmds:
                save()
        try:
            raw = json.dumps({"commands": cmds}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except Exception:
            if cmds:                                       # receiver went away before getting them: keep them for the next poll
                with COND:
                    dev["queue"] = cmds + dev["queue"]
                    COND.notify_all()
                    save()


def main():
    if not BOT_TOKEN:
        raise SystemExit("set BOT_TOKEN (from @BotFather)")
    load()
    threading.Thread(target=bot_loop, daemon=True).start()
    threading.Thread(target=watch_loop, daemon=True).start()
    print("relay listening on :%d" % PORT)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
