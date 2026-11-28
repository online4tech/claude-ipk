# -*- coding: utf-8 -*-
"""Smart settings backup: channels, satellites, receiver settings + the list of installed plugins.

Not an image backup: small (a few hundred KB), so it can be kept on a USB stick and restored right after
flashing a new image. Restore also tells you which plugins are missing and can reinstall them.
"""
from __future__ import absolute_import, print_function
import glob
import io
import json
import os
import shutil
import tarfile
import time

from .core import (native, extension_dirs, free_mb, installed_packages, log, receiver_model, rp, shquote, storage_targets,
                   catalog_item_for_folder, run, txt, uni, valid_pkg, backup_dir)
from .i18n import tr
from .version import VERSION

BACKUP_ITEMS = ["/etc/enigma2", "/etc/tuxbox/satellites.xml", "/etc/tuxbox/terrestrial.xml",
                "/etc/tuxbox/cables.xml", "/etc/tuxbox/atsc.xml"]
SKIP_NAMES = ("o4t_toolkit.json", "o4t_safe.json")     # never copy pairing / state to another box
PREFIX = "o4t-settings-"
SAFETY_PREFIX = "o4t-prerestore-"
KEEP_SAFETY = 3
MANIFEST = "o4t-manifest.json"


MAX_FILE = 8 * 1024 * 1024        # skip big files (epg.dat, caches) - settings are small
ALLOWED_RESTORE = ("etc/enigma2/", "etc/tuxbox/satellites.xml", "etc/tuxbox/terrestrial.xml",
                   "etc/tuxbox/cables.xml", "etc/tuxbox/atsc.xml")


def _skip(path):
    base = os.path.basename(path)
    if base.endswith(".log") or base.endswith(".tmp") or base in SKIP_NAMES:
        return True
    try:
        return os.path.getsize(path) > MAX_FILE
    except OSError:
        return True


def make_backup(dest_dir, prefix=PREFIX):
    """Create <dest_dir>/o4t-settings-<date>-<model>.tar.gz -> (ok, path or error message)."""
    try:
        if not os.path.isdir(rp(dest_dir)):
            return False, "folder not found: " + dest_dir
        model = "".join(c for c in receiver_model() if c.isalnum() or c in "-_")[:20] or "box"
        name = "%s%s-%s.tar.gz" % (prefix, time.strftime("%Y%m%d-%H%M%S"), model)
        out = os.path.join(rp(dest_dir), name)
        if os.path.exists(out):                       # never overwrite an existing archive
            out = out[:-len(".tar.gz")] + "-2.tar.gz"
        files = []
        with tarfile.open(out + ".part", "w:gz") as tar:
            for item in BACKUP_ITEMS:
                src = rp(item)
                if not os.path.exists(src):
                    continue
                if os.path.isdir(src):
                    for folder, _dirs, names in os.walk(src):
                        for n in names:
                            full = os.path.join(folder, n)
                            if _skip(full) or os.path.islink(full):
                                continue
                            arc = full[len(rp("")):].lstrip("/")
                            tar.add(full, arcname=arc, recursive=False)
                            files.append(arc)
                else:
                    arc = item.lstrip("/")
                    tar.add(src, arcname=arc, recursive=False)
                    files.append(arc)
            manifest = {"tool": "Online4Tech Toolkit " + VERSION, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                        "model": model, "packages": installed_packages(), "extensions": extension_dirs(),
                        "files": len(files)}
            raw = json.dumps(manifest, indent=1).encode("utf-8")
            info = tarfile.TarInfo(MANIFEST)
            info.size = len(raw)
            info.mtime = int(time.time())
            tar.addfile(info, io.BytesIO(raw))
        if not files:
            os.remove(out + ".part")
            return False, "nothing to back up"
        os.rename(out + ".part", out)
        return True, out
    except Exception as exc:
        log("backup failed: %s" % exc)
        return False, str(exc)


def list_backups():
    """[(path, size_bytes, mtime)] newest first, from all storage folders."""
    found = []
    folders = list(storage_targets())
    chosen = backup_dir()
    if chosen and chosen not in folders:
        folders.append(chosen)
    for folder in folders:
        paths = glob.glob(os.path.join(rp(folder), PREFIX + "*.tar.gz")) + \
            glob.glob(os.path.join(rp(folder), SAFETY_PREFIX + "*.tar.gz"))
        for path in paths:
            try:
                st = os.stat(path)
                found.append((path[len(rp("")):] if rp("") else path, st.st_size, st.st_mtime))
            except OSError:
                pass
    found.sort(key=lambda x: -x[2])
    return found


def _prune_safety(folder):
    """Keep only the newest KEEP_SAFETY pre-restore copies in this folder."""
    try:
        files = sorted(glob.glob(os.path.join(folder, SAFETY_PREFIX + "*.tar.gz")), key=os.path.getmtime, reverse=True)
        for old in files[KEEP_SAFETY:]:
            os.remove(old)
    except OSError:
        pass


def read_manifest(path):
    try:
        with tarfile.open(rp(path), "r:gz") as tar:
            return native(json.loads(uni(tar.extractfile(MANIFEST).read())))
    except Exception:
        return None


def _safe_member(member):
    name = member.name
    if member.isdir():
        return False
    if not member.isreg():
        return False
    if name.startswith("/") or ".." in name.split("/") or not name.startswith(ALLOWED_RESTORE):
        return False                       # only settings files: a shared archive must never touch /etc/passwd, init scripts...
    return os.path.basename(name) not in SKIP_NAMES


def restore_backup(path):
    """Restore the files of a backup. Returns (ok, report) with the plugins that are missing now."""
    try:
        man = read_manifest(path)
        if man is None:
            return False, {"error": tr("bk.invalid")}
        folder = os.path.dirname(rp(path)) or rp("/tmp")
        ok, safety = make_backup(folder[len(rp("")):] or "/tmp", SAFETY_PREFIX)      # safety copy of what is on the box now
        if not ok and safety != "nothing to back up":
            return False, {"error": tr("bk.safety_failed", safety)}
        if ok:
            _prune_safety(os.path.dirname(safety))
        restored = 0
        with tarfile.open(rp(path), "r:gz") as tar:
            members = [m for m in tar if _safe_member(m) and m.size <= MAX_FILE]
            need = sum(m.size for m in members) / 1048576.0
            free = free_mb("/etc")
            if 0 <= free < need + 2:
                return False, {"error": tr("bk.no_space", free)}
            for member in members:
                target = os.path.join(rp("/"), member.name)
                tdir = os.path.dirname(target)
                if not os.path.isdir(tdir):
                    os.makedirs(tdir)
                src = tar.extractfile(member)
                tmp = target + ".o4t"
                with open(tmp, "wb") as out:
                    shutil.copyfileobj(src, out)
                try:
                    os.chmod(tmp, member.mode & 0o777)
                except OSError:
                    pass
                os.rename(tmp, target)
                restored += 1
        have_pk = installed_packages()
        have_ext = set(extension_dirs())
        missing_pk = sorted(p for p in man.get("packages", {}) if p not in have_pk)
        missing_ext = sorted(e for e in man.get("extensions", []) if e not in have_ext)
        report = {"restored": restored, "safety": safety if ok else None, "missing_packages": missing_pk,
                  "missing_extensions": missing_ext, "created": man.get("created", "?"), "model": man.get("model", "?")}
        log("restore %s: %s" % (path, report))
        return True, report
    except Exception as exc:
        log("restore failed: %s" % exc)
        return False, {"error": str(exc)}


def reinstall_commands(report):
    """Shell commands that bring back missing plugins: opkg packages first, then panel-catalog entries
    (matched by plugin folder). Returns (commands, unknown_folders)."""
    cmds, unknown, seen = [], [], set()
    pk = [p for p in report.get("missing_packages", []) if p]
    if pk:
        pk = [p for p in pk if valid_pkg(p)]
        if pk:
            cmds.append("opkg update; opkg install " + " ".join(shquote(p) for p in pk))
    covered = " ".join(pk)
    for folder in report.get("missing_extensions", []):
        if folder in ("Online4TechToolkit", "Online4TechPanel"):
            continue
        if folder.lower() in covered.lower():
            continue
        item = catalog_item_for_folder(folder)
        if item and item["cmd"] not in seen:
            seen.add(item["cmd"])
            cmds.append(item["cmd"])
        elif not item:
            unknown.append(folder)
    return cmds, unknown


def format_report(report):
    if "error" in report:
        return report["error"]
    lines = [tr("bk.rep.head", report["restored"], report["created"], report["model"])]
    if report.get("safety"):
        lines.append(tr("bk.rep.safety", os.path.basename(report["safety"])))
    mp, me = report["missing_packages"], report["missing_extensions"]
    if mp or me:
        lines += ["", tr("bk.rep.missing")] + ["  - " + x for x in (mp + me)[:30]]
    else:
        lines += ["", tr("bk.rep.all")]
    lines += ["", tr("bk.rep.restart")]
    return "\n".join(lines)
