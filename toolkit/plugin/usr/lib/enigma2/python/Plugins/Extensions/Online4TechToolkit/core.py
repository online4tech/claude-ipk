# -*- coding: utf-8 -*-
"""Shared helpers (Python 2/3). Every path goes through rp() so tests can run inside a fake root."""
from __future__ import absolute_import, print_function
import io
import json
import os
import re
import signal
import subprocess
import threading
import time

PY3 = bytes is not str
ROOT = os.environ.get("O4T_ROOT", "")          # tests only; empty on a real receiver
SETTINGS_FILE = "/etc/enigma2/o4t_toolkit.json"
LOG_FILE = "/tmp/o4t_toolkit.log"
PLUGINS_DIR = "/usr/lib/enigma2/python/Plugins/Extensions"
CRASH_DIRS = ("/home/root/logs", "/media/hdd", "/media/usb", "/home/root", "/tmp")
PROTECTED = ("Online4TechToolkit", "Online4TechPanel")      # never removed by rollback / crash fixes


STATE_LOCK = threading.RLock()          # read-modify-write of the small json state files


def rp(path):
    return ROOT + path


def txt(data):
    """Native str on both Python versions."""
    if PY3:
        return data.decode("utf-8", "replace") if isinstance(data, bytes) else data
    return data.encode("utf-8") if isinstance(data, type(u"")) else data


def native(obj):
    """Python 2: turn the unicode strings that json returns into utf-8 str (so Arabic literals mix safely)."""
    if PY3:
        return obj
    if isinstance(obj, type(u"")):
        return obj.encode("utf-8")
    if isinstance(obj, dict):
        return dict((native(k), native(v)) for k, v in obj.items())
    if isinstance(obj, list):
        return [native(v) for v in obj]
    return obj


def uni(data):
    """Unicode text on both Python versions."""
    return data.decode("utf-8", "replace") if isinstance(data, bytes) else data


def log(msg):
    try:
        with io.open(rp(LOG_FILE), "a", encoding="utf-8") as fh:
            fh.write(u"%s %s\n" % (time.strftime("%H:%M:%S"), uni(msg)))
    except Exception:
        pass


def load_json(path, default):
    try:
        with io.open(rp(path), "r", encoding="utf-8") as fh:
            return native(json.load(fh))
    except Exception:
        return default


def save_json(path, data):
    full = rp(path)
    try:
        folder = os.path.dirname(full)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        tmp = "%s.%d.%d.tmp" % (full, os.getpid(), threading.current_thread().ident or 0)
        with open(tmp, "w") as fh:
            fh.write(json.dumps(data, indent=1))            # ASCII-only JSON: same on Python 2 and 3
        os.rename(tmp, full)
        return True
    except Exception as exc:
        log("save_json %s failed: %s" % (path, exc))
        return False


def get_setting(key, default=None):
    data = load_json(SETTINGS_FILE, {})
    return data.get(key, default) if isinstance(data, dict) else default


def set_setting(key, value):
    with STATE_LOCK:
        data = load_json(SETTINGS_FILE, {})
        if not isinstance(data, dict):
            data = {}
        data[key] = value
        return save_json(SETTINGS_FILE, data)


def clip(text, n):
    """Cut text to n characters without ever splitting a UTF-8 character (matters on Python 2 byte strings)."""
    if PY3:
        return text[:n]
    try:
        return text.decode("utf-8")[:n].encode("utf-8")
    except Exception:
        return text[:n]


def run(cmd, timeout=120):
    """Run a shell command, return (exit_code, output). Never raises. Output goes to a temp file so a chatty
    command can never fill the pipe and hang."""
    import tempfile
    try:
        with tempfile.TemporaryFile() as out:
            proc = subprocess.Popen(cmd, shell=True, stdout=out, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
            deadline = time.time() + timeout
            while proc.poll() is None:
                if time.time() > deadline:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)       # the whole group: opkg/wget children too (lock!)
                    except OSError:
                        proc.kill()
                    proc.wait()
                    return 124, "timeout"
                time.sleep(0.1)
            out.seek(0)
            return proc.returncode, txt(out.read())
    except Exception as exc:
        return 1, str(exc)


def read_text(path, limit=400000):
    try:
        with io.open(rp(path), "r", encoding="utf-8", errors="replace") as fh:
            return txt(fh.read(limit))
    except Exception:
        return ""


def valid_pkg(name):
    return bool(re.match(r"^[a-z0-9][a-z0-9+.\-_]{1,80}\Z", name or ""))


def installed_packages():
    """{package: version} of enigma2-plugin-* packages (opkg)."""
    code, out = run("opkg list-installed 'enigma2-plugin-*' 2>/dev/null", 60)
    pk = {}
    for line in out.splitlines():
        parts = line.split(" - ")
        if len(parts) >= 2 and parts[0].startswith("enigma2-plugin-"):
            pk[parts[0].strip()] = parts[1].strip()
    return pk


def extension_dirs():
    try:
        return sorted(d for d in os.listdir(rp(PLUGINS_DIR)) if os.path.isdir(os.path.join(rp(PLUGINS_DIR), d))
                      and not d.startswith("__"))
    except Exception:
        return []


def free_mb(path="/"):
    try:
        st = os.statvfs(rp(path) or "/")
        return round(st.f_bavail * st.f_frsize / 1048576.0, 1)
    except Exception:
        return -1


def receiver_model():
    for path in ("/proc/stb/info/boxtype", "/proc/stb/info/model", "/proc/stb/info/vumodel"):
        val = read_text(path, 200).strip()
        if val:
            return val
    return "receiver"


def _mounts():
    """[(mountpoint, fstype)] from /proc/mounts."""
    out = []
    for line in read_text("/proc/mounts", 100000).splitlines():
        parts = line.split()
        if len(parts) > 2:
            out.append((parts[1].replace("\\040", " "), parts[2]))
    return out


def mount_of(path):
    """The mount point that holds `path` (longest match), or "/" (= internal flash)."""
    if ROOT:                                   # tests: /media/* and /autofs/* count as external, the rest as flash
        return path if path.startswith(("/media/", "/autofs/", "/mnt/")) else "/"
    best = "/"
    try:
        real = os.path.realpath(path)
        for mp, _fs in _mounts():
            if (real == mp or real.startswith(mp.rstrip("/") + "/")) and len(mp) > len(best):
                best = mp
    except Exception:
        pass
    return best


def is_flash_path(path):
    """True when the folder lives on the receiver's own flash/rootfs (a backup there dies with a re-flash)."""
    return mount_of(path) == "/"


def is_mounted(path):
    """True when path is a real mounted device (so we never write a backup into the flash by mistake)."""
    if ROOT:                                   # tests
        return os.path.isdir(rp(path))
    try:
        real = os.path.realpath(path)
        return any(mp == real for mp, _fs in _mounts())
    except Exception:
        return False


def _external_mounts():
    """Mounted folders under /media (usb, hdd, cards, network shares) and /autofs."""
    found = []
    for base in ("/media", "/autofs"):
        try:
            names = sorted(os.listdir(rp(base)))
        except OSError:
            continue
        for n in names:
            path = base + "/" + n
            if os.path.isdir(rp(path)) and is_mounted(path):
                found.append(path)
    return found


def storage_targets():
    """Folders usable for backups: every mounted usb/hdd/card/network share, then /tmp (temporary)."""
    out = _external_mounts()
    if os.path.isdir(rp("/tmp")):
        out.append("/tmp")
    return out


def check_dir(path):
    """Validate a backup folder -> (ok, code). codes: ok, relative, missing, notdir, readonly, flash (writable but internal)."""
    path = (path or "").strip().rstrip("/") or "/"
    if not path.startswith("/") or ".." in path.split("/"):
        return False, "relative"
    if not os.path.exists(rp(path)):
        return False, "missing"
    if not os.path.isdir(rp(path)):
        return False, "notdir"
    if not os.access(rp(path), os.W_OK):
        return False, "readonly"
    if path != "/tmp" and is_flash_path(path):
        return True, "flash"
    return True, "ok"


def backup_dir():
    """The backup folder the user picked (None = not chosen yet / no longer valid)."""
    path = get_setting("backup_dir", "")
    if path and check_dir(path)[0] and (path == "/tmp" or not is_flash_path(path) or get_setting("backup_flash_ok", False)):
        return path
    return None


def storage_choices():
    """[(path, kind, free_mb)] for the picker: mounted devices first, /tmp last. kind: usb, hdd, card, net, other, tmp."""
    rows = []
    for path in storage_targets():
        name = path.rsplit("/", 1)[-1].lower()
        if path == "/tmp":
            kind = "tmp"
        elif "usb" in name:
            kind = "usb"
        elif "hdd" in name or name.startswith("sd"):
            kind = "hdd"
        elif "mmc" in name or "card" in name or "sdcard" in name:
            kind = "card"
        elif name in ("net", "nfs", "cifs", "smb") or path.startswith("/autofs"):
            kind = "net"
        else:
            kind = "other"
        rows.append((path, kind, free_mb(path)))
    return rows


def catalog_item_for_folder(folder):
    """Find the panel catalog entry that installs Plugins/Extensions/<folder> (for re-install)."""
    cat = load_json("/usr/lib/enigma2/python/Plugins/Extensions/Online4TechPanel/data/catalog.json", {})
    items = cat.get("items", []) if isinstance(cat, dict) else []
    want = "/Extensions/" + folder
    for it in items:
        if it.get("type") == "plugin" and (it.get("path", "") or "").rstrip("/").endswith(want) and it.get("cmd"):
            return it
    return None


def crash_dirs():
    """Every folder where an image may keep enigma2 crash logs: the folder set in the receiver's own settings
    (config.crash.debug_path), the usual /home/root/logs, and "logs" folders on every mounted device."""
    dirs = []
    settings = read_text("/etc/enigma2/settings", 400000)
    for line in settings.splitlines():
        if line.startswith("config.crash.debug_path="):
            path = line.split("=", 1)[1].strip().rstrip("/")
            if path:
                dirs.append(path)
    dirs += ["/home/root/logs", "/home/root", "/tmp", "/var/volatile/tmp", "/var/log", "/hdd/logs", "/hdd"]
    for mount in _external_mounts():
        dirs += [mount + "/logs", mount]
    seen, out = set(), []
    for d in dirs:
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def crash_logs():
    """[(path, mtime)] newest first. Matches enigma2_crash_*.log in any letter case and any *crash*.log written by
    the image's own crash handler."""
    import glob
    found, seen = [], set()
    for folder in crash_dirs():
        try:
            names = os.listdir(rp(folder))
        except OSError:
            continue
        for name in names:
            low = name.lower()
            if "crash" not in low or not low.endswith((".log", ".log.gz")) or low.endswith(".gz"):
                continue
            path = os.path.join(rp(folder), name)
            if path in seen or not os.path.isfile(path):
                continue
            seen.add(path)
            try:
                found.append((path[len(rp("")):] if rp("") else path, os.path.getmtime(path)))
            except OSError:
                pass
    found.sort(key=lambda x: -x[1])
    return found


def restart_gui(delay=2, graceful=False):
    """Hard restart by default (needed right after restoring settings: a normal quit would write the OLD settings
    back). graceful=True asks OpenWebif for a normal GUI restart (settings/timers saved) and only falls back to the
    hard kill when that is not available."""
    cmd = "killall -9 enigma2"
    if graceful:
        cmd = ("wget -q -T 5 -O /dev/null 'http://127.0.0.1/web/powerstate?newstate=3' || killall -9 enigma2")
    run("(sleep %d; %s) >/dev/null 2>&1 &" % (int(delay), cmd), 5)


def shquote(text):
    return "'" + str(text).replace("'", "'\\''") + "'"
