# -*- coding: utf-8 -*-
"""Crash explainer: reads the newest enigma2 crash log and says, in plain Arabic, what broke and what to do."""
from __future__ import absolute_import, print_function
import os
import re
import shutil
import time

from .i18n import tr
from .core import PLUGINS_DIR, PROTECTED, clip, crash_dirs, crash_logs, log, read_text, rp, run, shquote, valid_pkg

FRAME = re.compile(r'File "([^"]+)", line (\d+)(?:, in (\S+))?')
PLUGIN_PATH = re.compile(r"/Plugins/(?:Extensions|SystemPlugins)/([^/]+)/")
SKIN_PATH = re.compile(r"/usr/share/enigma2/([^/]+)/skin")

PY_PKG = {"requests": "requests", "six": "six", "twisted": "twisted", "pil": "pillow", "future": "future",
          "pycurl": "pycurl", "mutagen": "mutagen", "chardet": "chardet", "simplejson": "simplejson",
          "zope": "zopeinterface", "xml": "xml", "json": "json", "ssl": "pyopenssl", "pyopenssl": "pyopenssl",
          "certifi": "certifi", "urllib3": "urllib3", "yaml": "pyyaml", "bs4": "beautifulsoup4", "lxml": "lxml",
          "websocket": "websocket-client", "cryptography": "cryptography"}

# (regex on the exception line, id, wants_dependency_hint) - texts live in i18n as cr.<id> and cr.<id>.a
RULES = [
    (r"No space left on device|Errno 28", "space", False),
    (r"Read-only file system|Errno 30", "readonly", False),
    (r"ModuleNotFoundError|No module named|ImportError: No module", "dep", True),
    (r"ImportError: cannot import name", "import", False),
    (r"SyntaxError|IndentationError|TabError", "syntax", False),
    (r"name '(unicode|xrange|basestring|raw_input|long|reduce|unichr)' is not defined|has no attribute '(iteritems|has_key|itervalues|iterkeys)'|"
     r"a bytes-like object is required|can't concat (str|bytes)|object has no attribute 'decode'|object has no attribute 'encode'",
     "py2py3", False),
    (r"SkinError|skin\.xml|KeyError: .*skin|Unknown (screen|widget)|<screen", "skin", False),
    (r"URLError|Name or service not known|timed out|Connection (refused|reset)|SSLError|CERTIFICATE_VERIFY_FAILED|ConnectionError", "net", False),
    (r"MemoryError|Cannot allocate memory", "ram", False),
    (r"Permission denied|Errno 13", "perm", False),
    (r"AttributeError: 'NoneType'|TypeError: 'NoneType'", "none_val", False),
    (r"KeyError|IndexError|ValueError|TypeError|AttributeError|NameError", "bug", False),
]


def newest_crash():
    logs = crash_logs()
    return logs[0] if logs else (None, 0)


def _last_traceback(text):
    """Frames + exception line of the last Python traceback in the log."""
    idx = text.rfind("Traceback (most recent call last)")
    if idx < 0:
        return [], ""
    block = text[idx:].splitlines()[1:]
    frames, exc = [], ""
    for line in block:
        m = FRAME.search(line)
        if m:
            frames.append((m.group(1), int(m.group(2)), m.group(3) or ""))
        elif line and not line.startswith((" ", "\t")):
            exc = re.sub(r"^\d\d:\d\d:\d\d(\.\d+)?\s+", "", line.strip())      # drop the log's time stamp
            break
    return frames, exc


def analyze(path=None):
    """Analyse a crash log -> dict, or None when there is no crash log."""
    if path is None:
        path, mtime = newest_crash()
    else:
        try:
            mtime = os.path.getmtime(rp(path))
        except OSError:
            mtime = 0
    if not path:
        return None
    text = read_text(path)
    frames, exc = _last_traceback(text)
    culprit = skin = None
    for fname, _line, _fn in reversed(frames):               # deepest plugin frame first
        m = PLUGIN_PATH.search(fname)
        if m and m.group(1) not in ("Online4TechToolkit",):
            culprit = m.group(1)
            break
    for fname, _l, _f in frames:
        m = SKIN_PATH.search(fname)
        if m:
            skin = m.group(1)
    own = any(re.search(r"/Plugins/Extensions/(Online4TechToolkit|Online4TechPanel)/", f[0]) for f in frames)
    kind, title, advice, wants_dep = "unknown", tr("cr.generic"), "", False
    for rx, kid, dep in (RULES if exc else []):              # no Python traceback = no guessing from random log text
        if re.search(rx, exc, re.I):
            kind, title, advice, wants_dep = kid, tr("cr." + kid), tr("cr." + kid + ".a"), dep
            break
    if kind == "unknown":
        if not frames:
            title = tr("cr.system")
            advice = tr("cr.system.a")
        else:
            advice = tr("cr.unsure")
    fixcmd, dep_name = None, None
    if wants_dep:
        m = re.search(r"No module named '?\"?([A-Za-z0-9_.\-]+)", exc or text)
        if m:
            dep_name = m.group(1).split(".")[0]
            base = PY_PKG.get(dep_name.lower(), dep_name.lower().replace("_", "-"))
            py3 = bool(re.search(r"Python 3|python3\.", text)) or "python3" in text
            fixcmd = "opkg update && opkg install %s-%s" % ("python3" if py3 else "python", base)
            advice += tr("cr.missing_lib", dep_name, fixcmd)
    if own and not culprit:
        advice += tr("cr.own_note")
    return {"log": path, "when": time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)), "exception": exc,
            "kind": kind, "title": title, "advice": advice, "culprit": culprit, "skin": skin,
            "frames": frames[-4:], "fixcmd": fixcmd, "dep": dep_name}


def format_text(a):
    if not a:
        return tr("cr.none", "\n".join(crash_dirs()[:10]))
    lines = [tr("cr.last", a["when"]), "", tr("cr.cause", a["title"])]
    if a["exception"]:
        lines.append(tr("cr.error", clip(a["exception"], 160)))
    if a["culprit"]:
        lines.append(tr("cr.culprit", a["culprit"]))
    if a["skin"]:
        lines.append(tr("cr.skin", a["skin"]))
    lines += ["", tr("cr.fix"), a["advice"] or "-"]
    if a["frames"]:
        lines += ["", tr("cr.steps")]
        for fname, line, fn in a["frames"]:
            parent = os.path.basename(os.path.dirname(fname))
            lines.append("  %s:%s %s" % ((parent + "/" if parent else "") + os.path.basename(fname), line, fn))
    return "\n".join(lines)


def can_remove(folder):
    return bool(folder) and folder not in PROTECTED and "/" not in folder and not folder.startswith(".") \
        and os.path.isdir(os.path.join(rp(PLUGINS_DIR), folder))


def remove_plugin(folder):
    """Remove the plugin that caused the crash: its opkg package if any, then the folder. -> (ok, message)"""
    if not can_remove(folder):
        return False, tr("cr.cant", folder)
    full = os.path.join(rp(PLUGINS_DIR), folder)
    removed = []
    code, out = run("opkg search %s %s 2>/dev/null | head -n 1" % (
        shquote(PLUGINS_DIR + "/" + folder + "/plugin.py*"), shquote(PLUGINS_DIR + "/" + folder + "/plugin.so")), 30)
    pkg = out.split(" - ")[0].strip() if " - " in out else ""
    if pkg and valid_pkg(pkg) and "online4tech" not in pkg:
        run("opkg remove --force-depends %s" % shquote(pkg), 120)
        removed.append(pkg)
    if os.path.isdir(full):
        shutil.rmtree(full, ignore_errors=True)
        removed.append(folder)
    log("crash fix removed %s" % removed)
    return True, tr("cr.removed", ", ".join(removed))


def short_report(a):
    """Compact text for Telegram."""
    if not a:
        return tr("cr.short_none")
    t = "%s\n%s" % (a["title"], a["when"])
    if a["culprit"]:
        t += tr("cr.short_plugin", a["culprit"])
    if a["exception"]:
        t += "\n" + clip(a["exception"], 200)
    return t
