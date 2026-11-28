# -*- coding: utf-8 -*-
"""In-plugin updates from GitHub (online4tech/claude-ipk).

update/toolkit.json (raw.githubusercontent.com) says which version is current and where its IPK is. The IPK is
downloaded to /tmp, checked (size, sha256, ar header) and only then installed. Before installing, the running copy
of the plugin is snapshotted so a bad update can be rolled back - by hand, or automatically when the GUI crashes in
the plugin's own code right after the update. HTTPS certificates are always verified (never disabled)."""
from __future__ import absolute_import, print_function
import hashlib
import io
import json
import os
import re
import shutil
import tarfile
import threading
import time

from .core import (PLUGINS_DIR, STATE_LOCK, clip, crash_logs, free_mb, get_setting, load_json, log, native, read_text, rp, run,
                   save_json, set_setting, shquote)
from .version import UPDATE_BASE, UPDATE_MANIFEST, VERSION

try:
    from urllib2 import urlopen, Request            # Python 2
except ImportError:
    from urllib.request import urlopen, Request     # Python 3

PLUGIN_DIR = PLUGINS_DIR + "/Online4TechToolkit"
SNAPSHOT = "/var/lib/o4t-toolkit/previous-version.tar.gz"
STATE = "/etc/enigma2/o4t_update.json"
CHECK_EVERY = 24 * 3600
STABLE_SECONDS = 600
MAX_IPK = 20 * 1024 * 1024
FIELD_VERSION = re.compile(r"^\d+(\.\d+){1,3}\Z")
FIELD_PATH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./+-]{0,200}\.ipk\Z")
FIELD_SHA = re.compile(r"^[0-9a-f]{64}\Z")


def vtuple(version):
    return tuple(int(x) for x in re.findall(r"\d+", version or "")[:4])


class UpdateError(Exception):
    """.code is an i18n key suffix (u.err.<code>); .detail is extra technical text."""
    def __init__(self, code, detail=""):
        Exception.__init__(self, code)
        self.code, self.detail = code, detail


def http_get(url, dest, limit, timeout=25):
    """Download url into the file dest (at most `limit` bytes). Python first, then curl, then wget - whichever the
    image has. Certificate checks stay ON in every path."""
    last = ""
    try:
        resp = urlopen(Request(url, headers={"User-Agent": "Online4TechToolkit/" + VERSION}), timeout=timeout)
        size = 0
        with open(rp(dest), "wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise UpdateError("toobig")
                out.write(chunk)
        return
    except UpdateError:
        raise
    except Exception as exc:
        last = str(exc)
    for cmd in ("curl -fsSL --max-time %d -o %s %s" % (timeout, shquote(dest), shquote(url)),
                "wget -q -T %d -O %s %s" % (timeout, shquote(dest), shquote(url))):
        code, _out = run(cmd, timeout + 10)
        if code == 0 and os.path.isfile(rp(dest)) and os.path.getsize(rp(dest)) > 0:
            if os.path.getsize(rp(dest)) > limit:
                raise UpdateError("toobig")
            return
    raise UpdateError("network", clip(last, 120))


def _state():
    data = load_json(STATE, {})
    return data if isinstance(data, dict) else {}


def parse_manifest(text):
    """Validate the manifest strictly: nothing from the network is trusted to build a path or a command."""
    try:
        data = json.loads(text)
    except ValueError:
        raise UpdateError("manifest")
    if not isinstance(data, dict):
        raise UpdateError("manifest")
    version, path, sha = data.get("version", ""), data.get("ipk", ""), str(data.get("sha256", "")).lower()
    if not (isinstance(version, str) and FIELD_VERSION.match(version)):
        raise UpdateError("manifest")
    if not (isinstance(path, str) and FIELD_PATH.match(path)) or ".." in path.split("/"):
        raise UpdateError("manifest")
    if not FIELD_SHA.match(sha):
        raise UpdateError("manifest")
    size = data.get("size", 0)
    size = size if isinstance(size, int) and 0 < size <= MAX_IPK else 0
    notes = data.get("notes", {}) if isinstance(data.get("notes"), dict) else {}
    return {"version": version, "ipk": path, "sha256": sha, "size": size,
            "notes_ar": clip(str(notes.get("ar", "")), 1200), "notes_en": clip(str(notes.get("en", "")), 1200),
            "newer": vtuple(version) > vtuple(VERSION)}


def check():
    """Ask GitHub for the current version -> manifest dict (key "newer": True when it is newer than this install)."""
    tmp = "/tmp/o4t-update-manifest.json"
    try:
        http_get(UPDATE_BASE + UPDATE_MANIFEST, tmp, 65536)
        info = parse_manifest(read_text(tmp, 70000))
    finally:
        try:
            os.remove(rp(tmp))
        except OSError:
            pass
    with STATE_LOCK:
        st = _state()
        st.update({"checked": time.time(), "latest": info["version"], "newer": info["newer"]})
        save_json(STATE, st)
    return info


def download(info):
    """Fetch and verify the IPK -> local path. Raises UpdateError."""
    dest = "/tmp/o4t-update-%s.ipk" % info["version"]
    need = (info["size"] or MAX_IPK) / 1048576.0 + 2
    free = free_mb("/tmp")
    if 0 <= free < need:
        raise UpdateError("space", "%.1f MB" % free)
    try:
        http_get(UPDATE_BASE + info["ipk"], dest, info["size"] or MAX_IPK, 60)
        full = rp(dest)
        if info["size"] and os.path.getsize(full) != info["size"]:
            raise UpdateError("verify")
        digest = hashlib.sha256()
        with open(full, "rb") as fh:
            head = fh.read(8)
            digest.update(head)
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
        if head != b"!<arch>\n" or digest.hexdigest() != info["sha256"]:
            raise UpdateError("verify")
    except UpdateError:
        try:
            os.remove(rp(dest))
        except OSError:
            pass
        raise
    return dest


def snapshot():
    """Save the running copy of the plugin (a few hundred KB) so the update can be undone."""
    src = rp(PLUGIN_DIR)
    if not os.path.isdir(src):
        return False
    target = rp(SNAPSHOT)
    folder = os.path.dirname(target)
    try:
        if not os.path.isdir(folder):
            os.makedirs(folder)
        tmp = target + ".part"
        with tarfile.open(tmp, "w:gz") as tar:
            tar.add(src, arcname="Online4TechToolkit",
                    filter=lambda ti: None if ti.name.endswith((".pyc", "__pycache__")) else ti)
        os.rename(tmp, target)
        return True
    except (OSError, tarfile.TarError) as exc:
        log("snapshot failed: %s" % exc)
        return False


def has_snapshot():
    return os.path.isfile(rp(SNAPSHOT))


def previous_version():
    """Version string inside the snapshot, or ''."""
    try:
        with tarfile.open(rp(SNAPSHOT), "r:gz") as tar:
            member = tar.extractfile("Online4TechToolkit/version.py")
            m = re.search(r'VERSION = "([0-9.]+)"', native(member.read().decode("utf-8", "replace")) if member else "")
            return m.group(1) if m else ""
    except Exception:
        return ""


def restore_snapshot():
    """Put the saved copy back (replaces the plugin folder). Returns True/False. GUI restart needed afterwards."""
    if not has_snapshot():
        return False
    base = rp(PLUGINS_DIR)
    staging = base + "/.o4t-restore"
    try:
        shutil.rmtree(staging, ignore_errors=True)
        os.makedirs(staging)
        with tarfile.open(rp(SNAPSHOT), "r:gz") as tar:
            for member in tar.getmembers():
                name = member.name
                if member.isdev() or member.issym() or member.islnk() or name.startswith("/") or ".." in name.split("/") \
                        or not name.startswith("Online4TechToolkit"):
                    continue
                tar.extract(member, staging)
        new = os.path.join(staging, "Online4TechToolkit")
        if not os.path.isfile(os.path.join(new, "plugin.py")):
            return False
        target = os.path.join(base, "Online4TechToolkit")
        old = target + ".bad"
        shutil.rmtree(old, ignore_errors=True)
        if os.path.isdir(target):
            os.rename(target, old)
        os.rename(new, target)
        shutil.rmtree(old, ignore_errors=True)
        return True
    except (OSError, tarfile.TarError) as exc:
        log("restore failed: %s" % exc)
        return False
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def install_command(path):
    """Shell command the Console screen runs: install, then delete the download."""
    return "opkg install --force-reinstall %s; rm -f %s" % (shquote(path), shquote(path))


def begin_install(info):
    """Snapshot + remember that an update is on trial (guard_on_start() watches the next start-ups)."""
    snapshot()
    with STATE_LOCK:
        st = _state()
        st["trial"] = {"from": VERSION, "to": info["version"], "ts": time.time(), "boots": 0}
        save_json(STATE, st)


def guard_on_start():
    """Called at every GUI start. If a freshly installed update crashes inside this plugin's own code (or the GUI keeps
    dying right after it), put the previous version back. Returns a message key or None."""
    with STATE_LOCK:
        st = _state()
        trial = st.get("trial")
        if not trial:
            return None
        if VERSION == trial.get("from"):                    # install never took effect (or already rolled back)
            st.pop("trial", None)
            save_json(STATE, st)
            return None
        trial["boots"] = int(trial.get("boots", 0)) + 1
        own = 0
        for path, mtime in crash_logs():
            if mtime < trial.get("ts", 0):
                continue
            text = read_text(path, 200000)
            if re.search(r"/Plugins/Extensions/Online4TechToolkit/", text[text.rfind("Traceback"):] if "Traceback" in text else ""):
                own += 1
        bad = own >= 1 or trial["boots"] >= 4 and (time.time() - trial.get("ts", 0)) < 600
        if bad and has_snapshot():
            ok = restore_snapshot()
            st["trial"] = None
            st.pop("trial", None)
            st["last_rollback"] = {"when": time.strftime("%Y-%m-%d %H:%M"), "from": VERSION, "to": trial.get("from"), "ok": ok}
            save_json(STATE, st)
            return "u.auto_rolled" if ok else None
        st["trial"] = trial
        save_json(STATE, st)
        return None


def mark_stable_if_due():
    with STATE_LOCK:
        st = _state()
        trial = st.get("trial")
        if trial and time.time() - trial.get("ts", 0) > STABLE_SECONDS and trial.get("boots", 0) >= 1:
            st.pop("trial", None)
            save_json(STATE, st)
            return True
    return False


def has_trial():
    return bool(_state().get("trial"))


def known_update():
    """Version string when the last check found a newer release, else ''."""
    st = _state()
    return st.get("latest", "") if st.get("newer") and vtuple(st.get("latest", "")) > vtuple(VERSION) else ""


def background_check():
    """Quiet once-a-day check (own thread, never raises) so the dashboard can show 'update available'."""
    if not get_setting("auto_update_check", True):
        return
    if time.time() - _state().get("checked", 0) < CHECK_EVERY:
        return

    def work():
        try:
            check()
        except Exception as exc:
            log("background update check failed: %s" % exc)
            with STATE_LOCK:
                st = _state()
                st["checked"] = time.time() - CHECK_EVERY + 3600          # try again in an hour
                save_json(STATE, st)
    t = threading.Thread(target=work)
    t.daemon = True
    t.start()
