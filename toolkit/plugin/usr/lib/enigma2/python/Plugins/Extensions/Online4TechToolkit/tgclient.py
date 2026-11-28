# -*- coding: utf-8 -*-
"""Telegram control, receiver side. Talks only to the Online4Tech relay (server/relay.py) over HTTPS;
the bot token is never on the receiver. Outbound connections only."""
from __future__ import absolute_import, print_function
import json
import os
import socket
import threading
import time

from . import backup, crash, safeinstall
from .i18n import tr
from .core import (native, backup_dir, check_dir, clip, free_mb, get_setting, load_json, log, read_text, receiver_model, restart_gui, rp, run, set_setting,
                   storage_targets, txt)
from .version import RELAY_URL, VERSION

try:                                   # Python 3
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError
except ImportError:                    # Python 2
    from urllib2 import Request, urlopen, HTTPError

CATALOG = "/usr/lib/enigma2/python/Plugins/Extensions/Online4TechPanel/data/catalog.json"
_STOP = threading.Event()
_THREAD = [None]
_WORK = threading.Lock()               # one install/backup at a time


def relay_url():
    return (get_setting("relay_url", "") or RELAY_URL or "").rstrip("/")


def api(path, payload, timeout=40):
    req = Request(relay_url() + path, data=json.dumps(payload).encode("utf-8"),
                  headers={"Content-Type": "application/json", "User-Agent": "Online4TechToolkit/" + VERSION})
    resp = urlopen(req, timeout=timeout)
    return native(json.loads(txt(resp.read())))


def creds():
    data = get_setting("tg", {})
    return data if isinstance(data, dict) and data.get("device_id") and data.get("secret") else None


def device_label():
    host = read_text("/etc/hostname", 100).strip()
    return clip(host, 30) or "Receiver"


def pair():
    """Register this receiver (first time) and return a fresh pairing code, or raise."""
    c = creds()
    if c:
        try:
            return api("/api/newcode", {"device_id": c["device_id"], "secret": c["secret"]}, 20)["code"]
        except HTTPError as exc:
            if exc.code != 403:                # 403 = the relay forgot this device: register again below
                raise
            set_setting("tg", {})
    res = api("/api/register", {"name": device_label(), "model": receiver_model()}, 20)
    set_setting("tg", {"device_id": res["device_id"], "secret": res["secret"]})
    return res["code"]


def unpair():
    """Forget the pairing here and (best effort) on the relay, so no old chat keeps control."""
    c = creds()
    set_setting("tg", {})
    set_setting("tg_enabled", False)
    if c and relay_url():
        try:
            api("/api/unregister", {"device_id": c["device_id"], "secret": c["secret"]}, 10)
        except Exception as exc:
            log("unregister failed: %s" % exc)


def uptime_text():
    try:
        secs = int(float(read_text("/proc/uptime", 100).split()[0]))
        return "%dd %dh %dm" % (secs // 86400, secs % 86400 // 3600, secs % 3600 // 60) if secs >= 86400 else "%dh %dm" % (secs // 3600, secs % 3600 // 60)
    except Exception:
        return ""


def temp_text():
    for path in ("/proc/stb/sensors/temp0/value", "/proc/stb/fp/temp_sensor", "/sys/class/thermal/thermal_zone0/temp"):
        raw = read_text(path, 50).strip()
        if raw.isdigit():
            val = int(raw)
            return str(val // 1000 if val > 1000 else val)
    return ""


def ram_text():
    for line in read_text("/proc/meminfo", 4000).splitlines():
        if line.startswith("MemAvailable:") or line.startswith("MemFree:"):
            return "%d MB" % (int(line.split()[1]) // 1024)
    return ""


def image_name():
    info = {}
    for line in read_text("/etc/image-version", 2000).splitlines():
        if "=" in line:
            key, _, val = line.partition("=")
            info[key.strip().lower()] = val.strip()
    if info.get("creator") or info.get("distro"):
        return clip(("%s %s" % (info.get("creator") or info.get("distro"), info.get("version", ""))).strip(), 60)
    for path in ("/etc/issue.net", "/etc/issue"):
        line = read_text(path, 300).strip().splitlines()
        if line and line[0].strip():
            return clip(line[0].replace("\\n", "").replace("\\l", "").strip(), 60)
    return ""


def build_status():
    flash = free_mb("/")
    return {"model": receiver_model(), "image": image_name(),
            "uptime": uptime_text(), "temp": temp_text(), "flash": ("%s MB" % flash) if flash >= 0 else "",
            "ram": ram_text(), "version": "Toolkit " + VERSION}


def _catalog_item(name):
    items = load_json(CATALOG, {}).get("items", []) if isinstance(load_json(CATALOG, {}), dict) else []
    want = (name or "").strip().lower()
    for it in items:
        if it.get("type") == "plugin" and (it.get("name", "") or "").strip().lower() == want and it.get("cmd"):
            return it
    return None


def execute(cmd, args):
    """Run one command from the bot and return the text to send back."""
    if cmd == "restart":
        threading.Timer(3.0, lambda: restart_gui(1, graceful=True)).start()
        return tr("bot.restart")
    if cmd == "reboot":
        threading.Timer(3.0, lambda: run("reboot", 10)).start()
        return tr("bot.reboot")
    if cmd == "crash":
        return crash.short_report(crash.analyze())
    if cmd == "backup":
        if not _WORK.acquire(False):
            return tr("bot.busy")
        try:
            chosen = backup_dir()                       # the folder the user picked on the receiver, if still valid
            targets = ([chosen] if chosen and chosen != "/tmp" else []) or [t for t in storage_targets() if t != "/tmp"]
            if not targets:
                return tr("bot.no_storage")
            ok, res = backup.make_backup(targets[0])
            return tr("bot.done", res) if ok else tr("bot.fail", res)
        finally:
            _WORK.release()
    if cmd == "install":
        item = _catalog_item((args or {}).get("name"))
        if not item:
            return tr("bot.no_plugin")
        ok, warns = safeinstall.precheck(item["cmd"])
        if not ok:
            return "\n".join(warns)
        if not _WORK.acquire(False):
            return tr("bot.busy2")
        try:
            safeinstall.begin(item["name"])
            code, out = run(item["cmd"], 900)
            watched = safeinstall.finish_install()
            tail = "\n".join(out.strip().splitlines()[-6:])
            return "%s %s\n%s\n%s" % (tr("bot.installed") if code == 0 else tr("bot.install_err"), item["name"], tail,
                                      tr("bot.then_restart") if watched else "")
        finally:
            _WORK.release()
    return tr("bot.unknown", cmd)


def _run_command(c, item):
    try:
        text = execute(item.get("cmd"), item.get("args"))
    except Exception as exc:
        log("command %s failed: %s" % (item.get("cmd"), exc))
        text = tr("bot.error", exc)
    try:
        api("/api/result", {"device_id": c["device_id"], "secret": c["secret"], "chat": item.get("chat"), "text": text}, 20)
    except Exception as exc:
        log("result post failed: %s" % exc)


def loop():
    delay = 5
    while not _STOP.is_set():
        c = creds()
        if not c or not get_setting("tg_enabled", False) or not relay_url():
            _STOP.wait(15)
            continue
        try:
            res = api("/api/poll", {"device_id": c["device_id"], "secret": c["secret"], "status": build_status()}, 45)
            delay = 5
            for item in res.get("commands", []):
                t = threading.Thread(target=_run_command, args=(c, item))
                t.daemon = True
                t.start()
        except HTTPError as exc:
            log("relay poll failed: HTTP %s" % exc.code)
            if exc.code == 403:                # the relay does not know this receiver any more: pair again from the menu
                set_setting("tg", {})
                set_setting("tg_enabled", False)
                continue
            _STOP.wait(delay)
            delay = min(delay * 2, 120)
        except Exception as exc:
            log("relay poll failed: %s" % exc)
            _STOP.wait(delay)
            delay = min(delay * 2, 120)


def start():
    """Autostart hook: begin polling when paired + enabled."""
    _STOP.clear()
    if _THREAD[0] and _THREAD[0].is_alive():
        return
    t = threading.Thread(target=loop)
    t.daemon = True
    t.start()
    _THREAD[0] = t


def stop():
    _STOP.set()
