# -*- coding: utf-8 -*-
"""Safe install: snapshot before an install, watch the next GUI starts, roll back automatically if the
new plugin crashes enigma2 (crash log that names it, or a crash loop of 3 starts in a row)."""
from __future__ import absolute_import, print_function
import os
import re
import shutil
import threading
import time

from .i18n import tr
from .core import (STATE_LOCK, PLUGINS_DIR, PROTECTED, crash_logs, extension_dirs, free_mb, installed_packages, load_json, log,
                   read_text, restart_gui, rp, run, save_json, shquote, valid_pkg)

STATE = "/etc/enigma2/o4t_safe.json"
MIN_FREE_MB = 8.0
STABLE_SECONDS = 600          # this long in a running session = the install is considered good
RAPID_SECONDS = 150        # a GUI start this soon after the previous one counts as part of a crash loop
LOOP_STARTS = 4              # quick restarts in a row that count as a loop when NO crash log exists


def _state():
    data = load_json(STATE, {})
    return data if isinstance(data, dict) else {}


def precheck(command=""):
    """(ok, [warnings]) - blocks only on really low flash space."""
    warns, ok = [], True
    free = free_mb("/")
    if 0 <= free < MIN_FREE_MB:
        ok = False
        warns.append(tr("sf.low_flash", free, MIN_FREE_MB))
    py3 = bool(re.search(r"python3|py3", command or "", re.I))
    py2 = bool(re.search(r"python2|py2", command or "", re.I))
    import sys
    if py3 and sys.version_info[0] == 2:
        warns.append(tr("sf.warn_py3"))
    if py2 and sys.version_info[0] == 3:
        warns.append(tr("sf.warn_py2"))
    return ok, warns


def begin(label):
    """Snapshot the plugin folders and packages right before an install."""
    with STATE_LOCK:
        old = _state().get("pending") or {}
        pend = {"label": label, "before_dirs": extension_dirs(), "before_pkgs": sorted(installed_packages()),
                "armed": False, "started": time.time()}
        if old.get("armed"):
            # an earlier install is still being watched: keep protecting it (do not silently drop it)
            pend["carry_dirs"] = list(old.get("new_dirs", [])) + list(old.get("carry_dirs", []))
            pend["carry_pkgs"] = list(old.get("new_pkgs", [])) + list(old.get("carry_pkgs", []))
            pend["label"] = (old.get("label", "") + " + " + label).strip(" +")
        save_json(STATE, {"pending": pend, "last": _state().get("last")})


def finish_install():
    """Called when the install command ended: work out what is new and start watching it.
    Returns the list of new things (empty = nothing to watch)."""
    with STATE_LOCK:
        st = _state()
        pend = st.get("pending")
        if not pend:
            return []
        new_dirs = [d for d in extension_dirs() if d not in pend.get("before_dirs", []) and d not in PROTECTED]
        new_pkgs = [p for p in installed_packages() if p not in pend.get("before_pkgs", [])]
        for d in pend.get("carry_dirs", []):
            if d not in new_dirs and d not in PROTECTED:
                new_dirs.append(d)
        for p in pend.get("carry_pkgs", []):
            if p not in new_pkgs:
                new_pkgs.append(p)
        if not new_dirs and not new_pkgs:
            save_json(STATE, {"last": st.get("last")})
            return []
        pend.update({"new_dirs": new_dirs, "new_pkgs": new_pkgs, "armed": True, "armed_at": time.time(), "boots": 0})
        for k in ("carry_dirs", "carry_pkgs", "crash_seen", "crashes", "rapid", "last_start"):
            pend.pop(k, None)
        st["pending"] = pend
        save_json(STATE, st)
        log("safe install armed: dirs=%s pkgs=%s" % (new_dirs, new_pkgs))
        return new_dirs + new_pkgs


def _new_crashes(pend):
    """Crash logs written after the install and not seen at an earlier start -> (names_new_plugin, count, newest_mtime)."""
    names = [d.lower() for d in pend.get("new_dirs", []) if d]
    seen = pend.get("crash_seen", pend.get("armed_at", 0))
    count, named, newest = 0, False, seen
    for path, mtime in crash_logs():
        if mtime <= seen or mtime < pend.get("armed_at", 0):
            continue
        count += 1
        newest = max(newest, mtime)
        text = read_text(path).lower()
        if any(("extensions/" + n + "/") in text or ("systemplugins/" + n + "/") in text for n in names):
            named = True
    return named, count, newest


def has_pending():
    pend = _state().get("pending")
    return bool(pend and pend.get("armed"))


def rollback(reason="manual", wait=True):
    """Remove everything the last guarded install added. Returns the list of removed items.
    wait=False: opkg removals run in a background thread (used at GUI start so the start-up is not blocked)."""
    with STATE_LOCK:
        st = _state()
        pend = st.get("pending") or {}
        pkgs = [p for p in pend.get("new_pkgs", []) if valid_pkg(p) and "online4techpanel" not in p and "online4techtoolkit" not in p]
        dirs = [d for d in pend.get("new_dirs", []) if d and d not in PROTECTED and "/" not in d and not d.startswith(".")]
        removed = list(pkgs)
        base = rp(PLUGINS_DIR)
        for d in dirs:
            full = os.path.join(base, d)
            if os.path.isdir(full) and not os.path.islink(full):
                shutil.rmtree(full, ignore_errors=True)
                removed.append(d)
        save_json(STATE, {"last": {"when": time.strftime("%Y-%m-%d %H:%M"), "reason": reason,
                                   "label": pend.get("label", ""), "removed": removed}})

    def _remove_pkgs():
        for pkg in pkgs:
            run("opkg remove --force-depends %s" % shquote(pkg), 120)

    if pkgs:
        if wait:
            _remove_pkgs()
        else:
            t = threading.Thread(target=_remove_pkgs)
            t.daemon = True
            t.start()
    log("rollback (%s): %s" % (reason, removed))
    return removed


def on_session_start():
    """Autostart hook. Returns a message for the user when a rollback happened, else None."""
    with STATE_LOCK:
        st = _state()
        pend = st.get("pending")
        if pend and not pend.get("armed"):
            # an install whose own post-install script restarted the GUI never reached finish_install(): arm it now
            finish_install()
            st = _state()
            pend = st.get("pending")
        if not pend or not pend.get("armed"):
            return None
        now = time.time()
        pend["boots"] = int(pend.get("boots", 0)) + 1
        rapid = int(pend.get("rapid", 0)) + 1 if now - pend.get("last_start", 0) < RAPID_SECONDS else 0
        pend["rapid"], pend["last_start"] = rapid, now
        named, count, newest = _new_crashes(pend)
        pend["crash_seen"] = newest
        pend["crashes"] = int(pend.get("crashes", 0)) + count
        # rollback when: a crash log names the new plugin, OR two separate crashes since the install, OR quick
        # restarts that go together with a crash log, OR 4 quick restarts in a row (loop that leaves no log).
        # Quick restarts alone (user restarting the GUI while configuring) are not enough before the 4th.
        loop = (rapid >= 2 and pend["crashes"] >= 1) or rapid >= LOOP_STARTS - 1
        if named or pend["crashes"] >= 2 or loop:
            reason = "crash" if (named or pend["crashes"]) else "crash-loop"
            removed = rollback(reason, wait=False)
            restart_gui(12)
            return tr("sf.auto_rolled", pend.get("label", ""), ", ".join(removed) or "-")
        st["pending"] = pend
        save_json(STATE, st)
        return None


def mark_stable_if_due():
    """Call periodically in a running session: after STABLE_SECONDS the install is accepted."""
    with STATE_LOCK:
        return _mark_stable()


def _mark_stable():
    st = _state()
    pend = st.get("pending")
    if pend and pend.get("armed") and pend.get("boots", 0) >= 1 and time.time() - pend.get("last_start", 0) > STABLE_SECONDS:
        save_json(STATE, {"last": {"when": time.strftime("%Y-%m-%d %H:%M"), "reason": "stable",
                                   "label": pend.get("label", ""), "removed": []}})
        return True
    return False


def status_text():
    st = _state()
    lines = []
    pend = st.get("pending")
    if pend and pend.get("armed"):
        lines.append(tr("sf.st.watch", pend.get("label", "")))
        lines.append(tr("sf.st.added", ", ".join(pend.get("new_dirs", []) + pend.get("new_pkgs", []))))
        lines.append(tr("sf.st.note"))
    last = st.get("last")
    if last:
        tail = tr("sf.st.rolled", ", ".join(last.get("removed", []))) if last.get("removed") else tr("sf.st.ok")
        lines.append(tr("sf.st.last", last.get("when", ""), last.get("label", ""), tail))
    return "\n".join(lines) or tr("sf.st.none")
