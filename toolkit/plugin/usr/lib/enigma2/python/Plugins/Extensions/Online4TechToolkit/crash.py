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


TS = re.compile(r"^\d\d:\d\d:\d\d(\.\d+)?\s+")
EXC_LINE = re.compile(r"^[\w.]*(Error|Exception|Exit|Interrupt|Warning)\b|^[\w.]+: ")


def _incidents(text):
    """Every Python error block in the log, oldest first: [{"frames": [(file, line, func)], "exc": str}].
    Blocks start at "Traceback ..." or at a run of File "..." lines (the crash handler of some images prints the
    frames of start-up errors without the Traceback header), and end at the exception line."""
    out, cur = [], None
    for raw in text.splitlines():
        line = TS.sub("", raw.strip("\r"))
        if line.startswith("Traceback (most recent call last)"):
            if cur and cur["frames"]:
                out.append(cur)
            cur = {"frames": [], "exc": ""}
            continue
        m = FRAME.search(line)
        if m:
            if cur is None or cur.get("closed"):
                cur = {"frames": [], "exc": ""}
            cur["frames"].append((m.group(1), int(m.group(2)), m.group(3) or ""))
            continue
        if cur is None or not line.strip():
            continue
        if raw.startswith((" ", "\t")) or line.startswith((" ", "\t", "~", "^")):
            continue                                           # source line / caret marker of a frame
        if cur["frames"]:
            if EXC_LINE.search(line):
                cur["exc"] = line.strip()
                cur["closed"] = True
                out.append(cur)
                cur = None
            else:                                              # block without an exception line (start-up error)
                out.append(cur)
                cur = None
    if cur and cur["frames"]:
        out.append(cur)
    for inc in out:
        inc.pop("closed", None)
    return out


def _last_traceback(text):
    """Frames + exception of the last Python error in the log (compat helper)."""
    inc = [i for i in _incidents(text) if i["exc"]] or _incidents(text)
    return (inc[-1]["frames"], inc[-1]["exc"]) if inc else ([], "")


def _plugin_of(frames):
    """Deepest third-party plugin folder in a frame list, or None."""
    for fname, _l, _f in reversed(frames):
        m = PLUGIN_PATH.search(fname)
        if m:
            return m.group(1)
    return None


HEADER_KEYS = ("crashdate", "model", "imageversion", "imagebuild", "skin")
SYSTEM_KINDS = ("space", "readonly", "net", "ram", "perm", "skin")           # problems of the box, not of a plugin
REMOVE_KINDS = ("syntax", "py2py3", "import")                                 # plugin can never work on this image
CACHE = {}


def analyze(path=None, repeats=True):
    """Analyse a crash log -> dict, or None when there is no crash log. path=None -> the newest log."""
    if path is None:
        path, mtime = newest_crash()
    else:
        try:
            mtime = os.path.getmtime(rp(path))
        except OSError:
            mtime = 0
    if not path:
        return None
    key = (path, mtime)
    base = CACHE.get(key)
    if base is None or base["lang"] != tr("b.exit"):
        base = _analyze_file(path, mtime)
        CACHE[key] = base
    result = dict(base)
    result["history"] = _history(base) if repeats else 1
    result["verdict"] = verdict(result)
    return result


def _analyze_file(path, mtime):
    text = read_text(path)
    incidents = _incidents(text)
    with_exc = [i for i in incidents if i["exc"]]
    main = (with_exc or incidents or [{"frames": [], "exc": ""}])[-1]
    frames, exc = main["frames"], main["exc"]
    culprit = _plugin_of(frames)
    protected = culprit in PROTECTED
    own = any(re.search(r"/Plugins/Extensions/(Online4TechToolkit|Online4TechPanel)/", f[0]) for f in frames)
    skin = None
    for fname, _l, _f in frames:
        m = SKIN_PATH.search(fname)
        if m:
            skin = m.group(1)
    kind, title, advice, wants_dep = "unknown", tr("cr.generic"), "", False
    for rx, kid, dep in (RULES if exc else []):              # no Python traceback = no guessing from random log text
        if re.search(rx, exc, re.I):
            kind, title, advice, wants_dep = kid, tr("cr." + kid), tr("cr." + kid + ".a"), dep
            break
    if kind == "unknown":
        if not frames:
            title, advice = tr("cr.system"), tr("cr.system.a")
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
    header = {}
    for line in text.splitlines()[:40]:
        k, _, v = line.partition("=")
        if k in HEADER_KEYS and v:
            header[k] = v.strip()
    others = []
    for inc in [i for i in incidents if i is not main]:
        who = _plugin_of(inc["frames"])
        others.append({"plugin": who, "exc": inc["exc"], "where": inc["frames"][-1] if inc["frames"] else None})
    return {"lang": tr("b.exit"), "log": path, "mtime": mtime,
            "when": time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)), "exception": exc,
            "kind": kind, "title": title, "advice": advice, "culprit": culprit, "protected": protected, "own": own,
            "skin": skin, "frames": frames[-5:], "fixcmd": fixcmd, "dep": dep_name, "header": header,
            "image": text.splitlines()[0].strip() if text else "", "others": others[-4:]}


def _history(a):
    """How many of the recent crash logs (up to 15) show the same plugin + kind -> used to decide on removal."""
    if not a["culprit"]:
        return 1
    n = 0
    for path, mtime in crash_logs()[:15]:
        other = CACHE.get((path, mtime)) or _analyze_file(path, mtime)
        CACHE[(path, mtime)] = other
        if other["culprit"] == a["culprit"] and other["kind"] == a["kind"]:
            n += 1
    return max(n, 1)


def verdict(a):
    """What to do about the plugin: (action, reason). action: remove | watch | install | own | system | none."""
    plugin, kind = a["culprit"], a["kind"]
    if a["protected"]:
        return {"action": "own", "plugin": plugin}
    if kind == "dep" and a.get("fixcmd"):
        return {"action": "install", "plugin": plugin}
    if kind in SYSTEM_KINDS or not plugin:
        return {"action": "none" if kind == "unknown" else "system", "plugin": plugin}
    if not can_remove(plugin):
        return {"action": "none", "plugin": plugin}
    if kind in REMOVE_KINDS or a.get("history", 1) >= 2:
        return {"action": "remove", "plugin": plugin}
    return {"action": "watch", "plugin": plugin}


def summary(path):
    """One-line summary of a crash file for the list screen."""
    a = analyze(path, repeats=False)
    return a


def _short_frame(fr):
    fname, line, fn = fr
    parent = os.path.basename(os.path.dirname(fname))
    return "%s:%s %s" % ((parent + "/" if parent else "") + os.path.basename(fname), line, fn)


def pages(a):
    """The report as separate pages -> [(tab title, text)]: what happened / cause / fix / recommendation."""
    v = a["verdict"]
    # 1) what happened
    p1 = [tr("rp.when"), "  " + a["when"], "", tr("rp.file"), "  " + os.path.basename(a["log"])]
    if a["header"].get("model") or a["image"]:
        p1 += ["", tr("rp.image"), "  %s  |  %s  |  %s" % (a["image"] or "-", a["header"].get("model", "-"), a["header"].get("imagebuild", "-"))]
    p1 += ["", tr("rp.error"), "  " + (a["exception"] or tr("rp.noexc"))]
    if a["frames"]:
        p1 += ["", tr("rp.where")] + ["  " + _short_frame(f) for f in a["frames"]]
    if a["others"]:
        p1 += ["", tr("rp.others")]
        for o in a["others"]:
            p1.append("  " + (o["plugin"] or tr("rp.system")))
            p1.append("    " + clip(o["exc"] or (_short_frame(o["where"]) if o["where"] else "?"), 90))
    # 2) cause
    p2 = [a["title"], ""]
    if a["culprit"]:
        p2 += [tr("rp.culprit"), "  " + a["culprit"], ""]
        if a["history"] > 1:
            p2.append(tr("rp.repeat", a["history"]))
    else:
        p2.append(tr("rp.noplugin"))
    if a["skin"]:
        p2.append(tr("cr.skin", a["skin"]))
    if a["own"] and not a["culprit"]:
        p2.append(tr("rp.own"))
    # 3) fix
    p3 = [a["advice"] or tr("cr.unsure")]
    if a["fixcmd"]:
        p3 += ["", tr("rp.cmd"), "  " + a["fixcmd"]]
    if a["own"]:
        p3 += ["", tr("cr.own_note").strip()]
    # 4) recommendation
    act = v["action"]
    p4 = [tr("v." + act, v["plugin"] or "")]
    why = tr("v.%s.why" % act, a["history"])
    if why:
        p4 += ["", why]
    return [(tr("rp.t1"), "\n".join(p1)), (tr("rp.t2"), "\n".join(p2)), (tr("rp.t3"), "\n".join(p3)), (tr("rp.t4"), "\n".join(p4))]


def find_logs(extra=True):
    """Files the user can pick besides the auto-detected crash logs: *.log / *.txt with 'crash' or a Python traceback,
    on mounted devices, /tmp and /home/root (max 3 levels, 60 files, newest first)."""
    from .core import _external_mounts
    roots = _external_mounts() + ["/tmp", "/home/root"]
    seen = set(p for p, _m in crash_logs())
    found = []
    for root in roots:
        base = rp(root)
        for dirpath, dirs, files in os.walk(base):
            depth = dirpath[len(base):].count("/")
            if depth >= 3:
                dirs[:] = []
            for name in files:
                if not name.lower().endswith((".log", ".txt")):
                    continue
                full = os.path.join(dirpath, name)
                shown = full[len(rp("")):] if rp("") else full
                if shown in seen:
                    continue
                try:
                    size = os.path.getsize(full)
                    if not 200 < size < 3 * 1024 * 1024:
                        continue
                    if "crash" in name.lower() or "Traceback (most recent call last)" in read_text(shown, 400000):
                        found.append((shown, os.path.getmtime(full)))
                        seen.add(shown)
                except OSError:
                    continue
    found.sort(key=lambda x: -x[1])
    return found[:60]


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
