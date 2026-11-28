# -*- coding: utf-8 -*-
"""Premium UI of the Toolkit: card dashboard, glass panels, icon list, colour-button pills.
Layout is written in logical units of a 960x600 window (scaled to the skin) and mirrored automatically for
Arabic (right-to-left). Texts come from i18n.tr()."""
from __future__ import absolute_import, print_function
import os
import threading
import time

from enigma import (eTimer, getDesktop, addFont, gFont, ePoint, eListboxPythonMultiContent,
                    RT_HALIGN_LEFT, RT_HALIGN_RIGHT, RT_VALIGN_CENTER)
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.MultiContent import MultiContentEntryText
from Components.Pixmap import Pixmap
from Components.ScrollLabel import ScrollLabel
from Screens.Console import Console
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.Standby import TryQuitMainloop
from Screens.VirtualKeyBoard import VirtualKeyBoard

from . import backup, crash, safeinstall, tgclient, updater
from .core import (crash_logs, backup_dir, check_dir, extension_dirs, free_mb, get_setting, log, restart_gui, rp, set_setting, shquote,
                   storage_choices, storage_targets)
from .i18n import is_rtl, tr, toggle_lang
from .version import BOT_USERNAME, PLUGIN_NAME, RELAY_URL, TELEGRAM_CHANNEL, VERSION

HERE = os.path.dirname(os.path.abspath(__file__))
FONT, BOLD = "Regular", "Regular"
try:
    for _n, _f in (("O4TK", "Tajawal-Medium.ttf"), ("O4TKB", "Tajawal-Bold.ttf")):
        _p = os.path.join(HERE, "fonts", _f)
        if os.path.isfile(_p):
            addFont(_p, _n, 100, False)
            if _n == "O4TK":
                FONT = _n
            else:
                BOLD = _n
except Exception as _exc:          # fall back to the skin's default font
    log("font load failed: %s" % _exc)
if BOLD == "Regular":
    BOLD = FONT



def scale():
    try:
        return max(1.0, getDesktop(0).size().width() / 1280.0)
    except Exception:
        return 1.0


def S(v):
    return int(v * scale())


def X(x, w):
    """Mirror a start-edge offset for right-to-left layouts (all x values below are 'from the reading start')."""
    return 960 - x - w if is_rtl() else x


def start_align():
    return "right" if is_rtl() else "left"


def end_align():
    return "left" if is_rtl() else "right"


def img(name):
    return os.path.join(HERE, "img", name)


def pic(name, x, y, w, h, z=0, mirror=True):
    px = X(x, w) if mirror else x
    return ('<ePixmap position="%d,%d" size="%d,%d" pixmap="%s" scale="1" alphatest="blend" zPosition="%d" />' % (
        S(px), S(y), S(w), S(h), img(name), z))


def widget_pic(name, x, y, w, h, z=0, file_=None):
    return ('<widget name="%s" position="%d,%d" size="%d,%d" pixmap="%s" scale="1" alphatest="blend" zPosition="%d" />' % (
        name, S(X(x, w)), S(y), S(w), S(h), img(file_), z))


def label(name, x, y, w, h, size, color="#FFFFFF", bold=False, align=None, z=3, absolute=False):
    px = x if absolute else X(x, w)
    return ('<widget name="%s" position="%d,%d" size="%d,%d" font="%s;%d" foregroundColor="%s" halign="%s" valign="center" '
            'transparent="1" zPosition="%d" />' % (name, S(px), S(y), S(w), S(h), BOLD if bold else FONT, S(size), color,
                                                   align or start_align(), z))


def frame(name, body):
    return ('<screen name="%s" position="center,center" size="%d,%d" title="%s" flags="wfNoBorder" backgroundColor="#00000000">'
            '%s%s</screen>' % (name, S(960), S(600), PLUGIN_NAME, pic("bg.png", 0, 0, 960, 600, -10, False), body))


def header():
    return (pic("logo.png", 24, 12, 48, 48, 2) + label("title", 86, 8, 600, 36, 28, "#FFFFFF", True) +
            label("subtitle", 86, 42, 600, 24, 16, "#8FB4FF") +
            label("brand", 700, 20, 236, 30, 17, "#E5233B", True, end_align()))


PILLS = ("red", "green", "yellow", "blue")


def pills():
    out = ""
    for i, key in enumerate(PILLS):
        x = 24 + i * 228
        out += widget_pic("p_" + key, x, 552, 216, 38, 1, "btn_%s%s.png" % (key, "_r" if is_rtl() else ""))
        out += label("b_" + key, x + 38, 556, 164, 30, 18, "#E8F0FF")
    return out


class Base(Screen):
    """Shared behaviour: title/subtitle labels and the four colour-button pills."""

    def init_base(self, title, subtitle=""):
        self["title"] = Label(title)
        self["subtitle"] = Label(subtitle)
        self["brand"] = Label(tr("brand"))
        for key in PILLS:
            self["p_" + key] = Pixmap()
            self["b_" + key] = Label("")

    def set_buttons(self, buttons):
        """buttons = {"red": (label, fn)}; pills without a label are hidden."""
        self.buttons = buttons
        for key in PILLS:
            text = buttons[key][0] if key in buttons else ""
            self["b_" + key].setText(text)
            if text:
                self["p_" + key].show()
            else:
                self["p_" + key].hide()

    def refresh_buttons(self):
        # onLayoutFinish entries MUST be bound methods: Enigma2 exec()s anything else as a code string
        # (a lambda there crashes with "exec() arg 1 must be a string, bytes or code object").
        self.set_buttons(self.buttons)

    def press(self, key):
        if key in getattr(self, "buttons", {}):
            self.buttons[key][1]()

    def color_actions(self):
        return {"red": lambda: self.press("red"), "green": lambda: self.press("green"),
                "yellow": lambda: self.press("yellow"), "blue": lambda: self.press("blue")}


# ------------------------------------------------------------------ text screen
class TextScreen(Base):
    """Title + scrolling text on a glass panel + colour-button pills. buttons = {"red": (label, fn)}; OK/EXIT close."""

    def __init__(self, session, title, text, buttons=None):
        body = (header() + pic("panel.png", 24, 92, 912, 452, -5) +
                '<widget name="text" position="%d,%d" size="%d,%d" font="%s;%d" foregroundColor="#EAF2FF" halign="%s" '
                'transparent="1" zPosition="3" />' % (S(X(44, 872)), S(108), S(872), S(424), FONT, S(25), start_align()) + pills())
        self.skin = frame("O4TKText", body)
        Screen.__init__(self, session)
        self.init_base(title)
        self["text"] = ScrollLabel(text)
        actions = {"cancel": self.close, "ok": self.close, "up": self["text"].pageUp, "down": self["text"].pageDown,
                   "left": self["text"].pageUp, "right": self["text"].pageDown}
        actions.update(self.color_actions())
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], actions, -1)
        self.set_buttons(dict(buttons or {}))
        self.onLayoutFinish.append(self.refresh_buttons)

    def set_text(self, text):
        self["text"].setText(text)


# ------------------------------------------------------------------ list screen
class ListScreen(Base):
    """Two-line rows (title + grey subtitle) on a glass panel. rows = [(title, subtitle, value[, side])]; `side` is a
    short left-to-right text (path, size) shown at the far end of the title line - keeping paths out of Arabic
    sentences so the bidi algorithm cannot scramble them. OK closes with the row's value, EXIT with None."""
    ROW_H = 72

    def __init__(self, session, title, rows, subtitle=""):
        body = (header() + pic("panel.png", 24, 92, 912, 452, -5) +
                '<widget name="list" position="%d,%d" size="%d,%d" scrollbarMode="showOnDemand" transparent="1" '
                'backgroundColor="#00000000" zPosition="3" />' % (S(X(36, 888)), S(102), S(888), S(432)) + pills())
        self.skin = frame("O4TKList", body)
        Screen.__init__(self, session)
        self.init_base(title, subtitle)
        self.rows = list(rows)
        self["list"] = MenuList([], enableWrapAround=True, content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont(BOLD, S(24)))
        self["list"].l.setFont(1, gFont(FONT, S(17)))
        self["list"].l.setItemHeight(S(self.ROW_H))
        self["list"].l.setList([self.entry(r) for r in self.rows])
        actions = {"cancel": lambda: self.close(None), "ok": self.choose, "up": self["list"].up, "down": self["list"].down,
                   "left": self["list"].pageUp, "right": self["list"].pageDown,
                   "red": lambda: self.close(None), "green": self.choose}
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], actions, -1)
        self.set_buttons({"red": (tr("b.back"), lambda: self.close(None)), "green": (tr("b.select"), self.choose)})
        self.onLayoutFinish.append(self.refresh_buttons)

    def entry(self, row):
        title, sub, value = row[0], row[1], row[2]
        side = row[3] if len(row) > 3 else ""
        w, h = S(880), S(self.ROW_H)
        flags = (RT_HALIGN_RIGHT if is_rtl() else RT_HALIGN_LEFT) | RT_VALIGN_CENTER
        end_flags = (RT_HALIGN_LEFT if is_rtl() else RT_HALIGN_RIGHT) | RT_VALIGN_CENTER
        sel = 0x2A55B0
        pad = S(18)
        side_w = (S(380) if len(side) > 24 else S(250)) if side else 0
        entry = [value,
                 MultiContentEntryText(pos=(0, 0), size=(w, h - S(4)), font=0, flags=flags, text="", backcolor_sel=sel),
                 MultiContentEntryText(pos=(pad + ((side_w + S(10)) if (side and is_rtl()) else 0), S(7)), size=(w - 2 * pad - side_w - (S(10) if side else 0), S(34)), font=0, flags=flags,
                                       text=title, color=0xFFFFFF, color_sel=0xFFFFFF, backcolor_sel=sel),
                 MultiContentEntryText(pos=(pad, S(41)), size=(w - 2 * pad, S(26)), font=1, flags=flags, text=sub,
                                       color=0x8FB4FF, color_sel=0xDCE9FF, backcolor_sel=sel)]
        if side:
            sx = pad if is_rtl() else (w - pad - side_w)          # far end of the line: left edge in Arabic, right edge in English
            entry.append(MultiContentEntryText(pos=(sx, S(7)), size=(side_w, S(34)), font=1, flags=end_flags, text=side,
                                               color=0xBFD2FF, color_sel=0xFFFFFF, backcolor_sel=sel))
        return entry

    def choose(self):
        if not self.rows:
            return self.close(None)
        self.close(self.rows[self["list"].getSelectedIndex()][2])


# ------------------------------------------------------------------ main dashboard
def fmt_free(path):
    mb = free_mb(path)
    if mb < 0:
        return "?"
    return ("%.1f GB" % (mb / 1024.0)) if mb >= 1024 else ("%d MB" % mb)


def last_backup_text():
    found = backup.list_backups()
    if not found:
        return tr("stat.nobackup")
    return time.strftime("%Y-%m-%d", time.localtime(found[0][2]))


class MainScreen(Base):
    CARDS = [("backup", "icon_backup.png"), ("safe", "icon_safe.png"), ("crash", "icon_crash.png"),
             ("tg", "icon_tg.png"), ("lang", "icon_lang.png"), ("about", "icon_about.png")]
    CW, CH, GAP, TOP, LEFT = 288, 176, 24, 100, 24

    def __init__(self, session):
        body = header()
        for i, (key, icon) in enumerate(self.CARDS):
            cx, cy = self.pos(i)
            body += pic("card.png", cx, cy, self.CW, self.CH, 0)
            body += pic(icon, cx + 20, cy + 18, 64, 64, 3)
            body += label("t_" + key, cx + 20, cy + 96, self.CW - 40, 34, 25, "#FFFFFF", True)
            body += label("s_" + key, cx + 20, cy + 132, self.CW - 40, 30, 16, "#9FB7E8")
        body += widget_pic("focus", self.LEFT - 10, self.TOP - 10, self.CW + 20, self.CH + 20, 1, "focus.png")
        body += pic("strip.png", 24, 492, 912, 40, -5) + label("stats", 44, 492, 872, 40, 17, "#BFD2FF")
        body += pills()
        self.skin = frame("O4TKMain", body)
        Screen.__init__(self, session)
        self.init_base("%s  v%s" % (PLUGIN_NAME, VERSION), tr("hint.main"))
        self["focus"] = Pixmap()
        for key, _icon in self.CARDS:
            self["t_" + key] = Label(tr("m." + key))
            self["s_" + key] = Label(tr("m." + key + ".s"))
        self["stats"] = Label("")
        self.index = 0
        actions = {"ok": self.ok, "cancel": self.close, "left": lambda: self.move(-1, 0), "right": lambda: self.move(1, 0),
                   "up": lambda: self.move(0, -1), "down": lambda: self.move(0, 1)}
        actions.update(self.color_actions())
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], actions, -1)
        self.set_buttons({"red": (tr("b.exit"), self.close), "green": (tr("b.backup_now"), lambda: self.run_card("backup_now")),
                          "yellow": (tr("b.language"), self.toggle_language), "blue": (tr("b.about"), self.open_about)})
        self.onLayoutFinish.append(self.layout_done)

    def pos(self, i):
        return self.LEFT + (i % 3) * (self.CW + self.GAP), self.TOP + (i // 3) * (self.CH + self.GAP)

    def layout_done(self):
        self.set_buttons(self.buttons)
        self.place_focus()
        self["stats"].setText(self.stats_text())

    def stats_text(self):
        flash = fmt_free("/")
        guard = tr("stat.guard.on") if safeinstall.has_pending() else tr("stat.guard.idle")
        parts = [tr("stat.flash", flash), tr("stat.backup", last_backup_text()), tr("stat.guard", guard)]
        new = updater.known_update()
        if new:
            parts.append(tr("stat.update", new))
        return "   •   ".join(parts)

    def place_focus(self):
        cx, cy = self.pos(self.index)
        inst = self["focus"].instance
        if inst is not None:
            inst.move(ePoint(S(X(cx - 10, self.CW + 20)), S(cy - 10)))

    def move(self, dx, dy):
        col, row = self.index % 3, self.index // 3
        if is_rtl():                       # the first column is on the right
            dx = -dx
        col = (col + dx) % 3
        row = (row + dy) % 2
        self.index = row * 3 + col
        self.place_focus()

    def ok(self):
        self.run_card(self.CARDS[self.index][0])

    def run_card(self, key):
        {"backup": self.open_backup, "backup_now": self.backup_now, "safe": self.open_safe, "crash": self.open_crash,
         "tg": self.open_tg, "lang": self.toggle_language, "about": self.open_about}[key]()

    def toggle_language(self):
        toggle_lang()
        self.close("relang")               # plugin.main() reopens the dashboard in the new language

    # ---- 1) backup
    def open_backup(self):
        cur = backup_dir()
        rows = [(tr("bk.now"), tr("bk.now.to") if cur else tr("bk.now.ask"), "make", ("%s  •  %s" % (cur, fmt_free(cur))) if cur else ""),
                (tr("bk.where"), tr("bk.where.cur") if cur else tr("bk.where.none"), "where", cur or ""),
                (tr("bk.restore"), tr("bk.restore.s"), "restore"),
                (tr("bk.list"), tr("bk.list.s"), "list")]
        self.session.openWithCallback(self.backup_choice, ListScreen, tr("bk.title"), rows)

    def backup_choice(self, key):
        if not key:
            return
        if key == "make":
            return self.backup_now()
        if key == "where":
            return self.open_where(False)
        found = backup.list_backups()
        if not found:
            return self.session.open(MessageBox, tr("bk.none_found"), MessageBox.TYPE_INFO)
        rows = [(os.path.basename(p), "%d KB   •   %s" % (size // 1024, time.strftime("%Y-%m-%d %H:%M", time.localtime(m))), p,
                 os.path.dirname(p)) for p, size, m in found]
        if key == "list":
            return self.session.open(ListScreen, tr("bk.list_title"), rows)
        self.session.openWithCallback(self.restore_pick, ListScreen, tr("bk.pick"), rows)

    def backup_now(self):
        cur = backup_dir()
        if cur:
            return self.do_backup(cur)
        self.open_where(True)

    def open_where(self, then_make):
        """Pick where backups are saved: mounted devices with free space, or any folder typed by hand."""
        self._then_make = then_make
        cur = backup_dir()
        rows = []
        for path, kind, free in storage_choices():
            sub = tr("bk.tmp") if kind == "tmp" else tr("bk.free", fmt_free(path))
            rows.append((tr("bk.k." + kind) + (tr("bk.current") if path == cur else ""), sub, path, path))
        rows.append((tr("bk.custom"), tr("bk.custom.s"), "__custom__"))
        self.session.openWithCallback(self.where_picked, ListScreen, tr("bk.pick_where"), rows)

    def where_picked(self, value):
        if not value:
            return
        if value == "__custom__":
            return self.session.openWithCallback(self.custom_typed, VirtualKeyBoard, title=tr("bk.custom.title"),
                                                 text=backup_dir() or "/media/")
        self.apply_location(value)

    def custom_typed(self, text):
        if text:
            self.apply_location(text.strip())

    def apply_location(self, path):
        ok, code = check_dir(path)
        if not ok:
            return self.session.open(MessageBox, tr("bk.err." + code), MessageBox.TYPE_ERROR)
        path = path.strip().rstrip("/") or "/"
        if code == "flash":
            def sure(yes, p=path):
                if yes:
                    set_setting("backup_flash_ok", True)
                    self.location_saved(p)
            return self.session.openWithCallback(sure, MessageBox, tr("bk.flash_warn"), MessageBox.TYPE_YESNO)
        self.location_saved(path)

    def location_saved(self, path):
        set_setting("backup_dir", path)
        if self._then_make:
            self.do_backup(path)
        else:
            self.open_backup()             # show the menu again with the new location

    def do_backup(self, folder):
        ok, res = backup.make_backup(folder)
        if ok:
            text = tr("bk.done", res) + (tr("bk.done_tmp") if folder == "/tmp" else "")
        else:
            text = tr("bk.failed", res)
        self.session.open(TextScreen, tr("bk.title"), text)

    def restore_pick(self, path):
        if not path:
            return
        self._restore_path = path
        man = backup.read_manifest(path) or {}
        self.session.openWithCallback(self.restore_go, MessageBox, tr("bk.restore_ask", man.get("created", "?"), man.get("model", "?")),
                                      MessageBox.TYPE_YESNO)

    def restore_go(self, yes):
        if not yes:
            return
        ok, rep = backup.restore_backup(self._restore_path)
        self._report = rep
        text = backup.format_report(rep) if ok else tr("bk.failed", rep.get("error", ""))
        buttons = {}
        if ok and (rep["missing_packages"] or rep["missing_extensions"]):
            buttons["green"] = (tr("bk.install_missing"), self.reinstall)
        if ok:
            # hard restart on purpose: a normal quit would write the OLD settings over the restored ones
            buttons["yellow"] = (tr("bk.restart_gui"), lambda: restart_gui(1))
        self.session.open(TextScreen, tr("bk.restore_title"), text, buttons)

    def reinstall(self):
        cmds, unknown = backup.reinstall_commands(self._report)
        if not cmds:
            return self.session.open(MessageBox, tr("bk.nothing_to_install", ", ".join(unknown)), MessageBox.TYPE_INFO)
        extra = tr("bk.unknown_cmds", ", ".join(unknown)) if unknown else ""
        self.session.openWithCallback(lambda yes: yes and self.session.open(Console, title=tr("bk.reinstall_title"), cmdlist=cmds),
                                      MessageBox, tr("bk.reinstall_ask", len(cmds), extra), MessageBox.TYPE_YESNO)

    # ---- 2) safe install
    def open_safe(self):
        rows = [(tr("sf.ipk"), tr("sf.ipk.s"), "ipk"), (tr("sf.cmd"), tr("sf.cmd.s"), "cmd"),
                (tr("sf.status"), tr("sf.status.s"), "status"), (tr("sf.rollback"), tr("sf.rollback.s"), "rollback")]
        self.session.openWithCallback(self.safe_choice, ListScreen, tr("sf.title"), rows)

    def safe_choice(self, key):
        if not key:
            return
        if key == "status":
            return self.session.open(TextScreen, tr("sf.status_title"), safeinstall.status_text())
        if key == "rollback":
            return self.session.openWithCallback(self.safe_rollback, MessageBox, tr("sf.rollback_ask"), MessageBox.TYPE_YESNO)
        if key == "ipk":
            import glob
            files = []
            for folder in storage_targets():
                files += glob.glob(os.path.join(rp(folder), "*.ipk"))
            if not files:
                return self.session.open(MessageBox, tr("sf.no_ipk"), MessageBox.TYPE_INFO)
            rows = [(os.path.basename(f), "", f[len(rp("")):] if rp("") else f, os.path.dirname(f[len(rp("")):] if rp("") else f))
                    for f in files]
            self.session.openWithCallback(self.safe_ipk, ListScreen, tr("sf.pick_file"), rows)
        else:
            self.session.openWithCallback(self.safe_cmd_text, VirtualKeyBoard, title=tr("sf.kb_title"), text="")

    def safe_rollback(self, yes):
        if yes:
            removed = safeinstall.rollback("manual")
            self.session.open(TextScreen, tr("sf.rollback_title"), tr("sf.removed", ", ".join(removed)) if removed else tr("sf.nothing"),
                              {"green": (tr("bk.restart_gui"), lambda: self.session.open(TryQuitMainloop, 3))})

    def safe_ipk(self, path):
        if path:
            self.safe_run("opkg install --force-reinstall %s" % shquote(path), os.path.basename(path))

    def safe_cmd_text(self, text):
        text = (text or "").strip()
        if not text:
            return
        if text.startswith(("http://", "https://")):
            text = "wget -qO- %s | sh" % shquote(text)
        self.safe_run(text, text[:40])

    def safe_run(self, cmd, label_):
        ok, warns = safeinstall.precheck(cmd)
        if not ok:
            return self.session.open(MessageBox, "\n".join(warns), MessageBox.TYPE_ERROR)
        self._safe_label = label_
        msg = tr("sf.run_ask", cmd[:200], tr("sf.warn", "؛ ".join(warns)) if warns else "")

        def go(yes):
            if yes:
                safeinstall.begin(label_)
                self.session.openWithCallback(self.safe_done, Console, title=tr("sf.run_title"), cmdlist=[cmd])
        self.session.openWithCallback(go, MessageBox, msg, MessageBox.TYPE_YESNO)

    def safe_done(self, *args):
        watched = safeinstall.finish_install()
        if watched:
            self.session.openWithCallback(lambda yes: yes and self.session.open(TryQuitMainloop, 3), MessageBox,
                                          tr("sf.added_restart", ", ".join(watched)), MessageBox.TYPE_YESNO)
        else:
            self.session.open(MessageBox, tr("sf.nothing_new"), MessageBox.TYPE_INFO)

    # ---- 3) crash explainer: pick a crash file -> report in separate pages
    def open_crash(self):
        rows = []
        for path, _mtime in crash_logs()[:25]:
            a = crash.analyze(path)
            who = a["culprit"] or tr("rp.system")
            rows.append((a["title"], "%s   •   %s" % (who, tr("v.short." + a["verdict"]["action"])), path, a["when"]))
        rows.append((tr("cr.browse"), tr("cr.browse.s"), "__browse__"))
        rows.append((tr("cr.type"), tr("cr.type.s"), "__type__"))
        self.session.openWithCallback(self.crash_pick, ListScreen, tr("cr.title"), rows, tr("cr.pick") if len(rows) > 2 else tr("cr.nolist"))

    def crash_pick(self, value):
        if not value:
            return
        if value == "__browse__":
            files = crash.find_logs()
            if not files:
                self.session.open(MessageBox, tr("cr.nolist"), MessageBox.TYPE_INFO)
                return self.open_crash()
            rows = [(os.path.basename(p), time.strftime("%Y-%m-%d %H:%M", time.localtime(m)), p, os.path.dirname(p)) for p, m in files]
            return self.session.openWithCallback(self.crash_pick_file, ListScreen, tr("cr.found_other"), rows)
        if value == "__type__":
            return self.session.openWithCallback(self.crash_pick_file, VirtualKeyBoard, title=tr("cr.type_title"), text="/media/")
        self.crash_pick_file(value)

    def crash_pick_file(self, path):
        if not path:
            return self.open_crash()
        path = path.strip()
        if not path.startswith("/") or not os.path.isfile(rp(path)):
            self.session.open(MessageBox, tr("cr.nofile"), MessageBox.TYPE_ERROR)
            return self.open_crash()
        self.session.openWithCallback(self.crash_back, CrashReportScreen, path)

    def crash_back(self, *args):
        self.open_crash()

    # ---- 4) telegram / about
    def open_tg(self):
        self.session.open(TelegramScreen)

    def open_about(self):
        self.session.open(UpdateScreen)


class TelegramScreen(TextScreen):
    def __init__(self, session):
        TextScreen.__init__(self, session, tr("tg.title"), "")
        self.code = None
        self.busy = None
        self.timer = eTimer()
        try:
            self.timer.callback.append(self.poll)
        except AttributeError:
            self._conn = self.timer.timeout.connect(self.poll)
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], dict({
            "cancel": self.close, "ok": self.close, "up": self["text"].pageUp, "down": self["text"].pageDown},
            **self.color_actions()), -1)
        self.onLayoutFinish.append(self.refresh)
        self.onClose.append(self.timer.stop)

    def relay_ok(self):
        return bool(tgclient.relay_url())

    def refresh(self):
        enabled = bool(get_setting("tg_enabled", False))
        paired = bool(tgclient.creds())
        self.set_buttons({"red": (tr("b.exit"), self.close), "green": (tr("tg.b.new"), self.new_code),
                          "yellow": (tr("tg.b.off") if enabled else tr("tg.b.on"), self.toggle), "blue": (tr("tg.b.unlink"), self.unlink)})
        if not self.relay_ok():
            self["text"].setText(tr("tg.noservice", TELEGRAM_CHANNEL))
            return
        lines = [tr("tg.state", tr("tg.state.on") if enabled and paired else tr("tg.state.off"))]
        if self.code:
            bot = ("@" + BOT_USERNAME) if BOT_USERNAME else tr("tg.bot_default")
            lines += ["", tr("tg.steps", bot, self.code)]
        elif not paired:
            lines += ["", tr("tg.press_green")]
        else:
            lines += ["", tr("tg.paired")]
        self["text"].setText("\n".join(lines))

    def new_code(self):
        if not self.relay_ok() or self.busy:
            return
        self.busy = {"done": False}
        self["text"].setText(tr("tg.preparing"))

        def work(state=self.busy):
            try:
                state["code"] = tgclient.pair()
            except Exception as exc:
                state["error"] = str(exc)
            state["done"] = True
        t = threading.Thread(target=work)
        t.daemon = True
        t.start()
        self.timer.start(500, False)

    def poll(self):
        if self.busy and self.busy["done"]:
            self.timer.stop()
            state, self.busy = self.busy, None
            if "code" in state:
                self.code = state["code"]
                set_setting("tg_enabled", True)
                tgclient.start()
            else:
                self["text"].setText(tr("tg.cant_connect", state.get("error", "")))
                return
            self.refresh()

    def toggle(self):
        if not self.relay_ok():
            return
        if not tgclient.creds():
            return self.new_code()
        on = not get_setting("tg_enabled", False)
        set_setting("tg_enabled", on)
        if on:
            tgclient.start()
        self.refresh()

    def unlink(self):
        def go(yes):
            if yes:
                tgclient.stop()
                th = threading.Thread(target=tgclient.unpair)          # network call: never block the GUI
                th.daemon = True
                th.start()
                self.code = None
                self.refresh()
        self.session.openWithCallback(go, MessageBox, tr("tg.unlink_ask"), MessageBox.TYPE_YESNO)


class UpdateScreen(TextScreen):
    """About + in-plugin update: check GitHub, download, verify, install (with a snapshot to go back to)."""

    def __init__(self, session):
        TextScreen.__init__(self, session, tr("ab.title"), "")
        self.info = None
        self.job = None
        self.timer = eTimer()
        try:
            self.timer.callback.append(self.poll)
        except AttributeError:
            self._conn = self.timer.timeout.connect(self.poll)
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], dict({
            "cancel": self.close, "ok": self.close, "up": self["text"].pageUp, "down": self["text"].pageDown},
            **self.color_actions()), -1)
        self.onLayoutFinish.append(self.refresh)
        self.onClose.append(self.timer.stop)

    def base_text(self):
        return tr("ab.text", PLUGIN_NAME, VERSION, TELEGRAM_CHANNEL)

    def refresh(self, note=""):
        buttons = {"red": (tr("b.exit"), self.close)}
        if self.info and self.info["newer"]:
            buttons["green"] = (tr("u.b.install"), self.download)
        else:
            buttons["green"] = (tr("u.b.check"), self.check)
        if updater.has_snapshot():
            buttons["yellow"] = (tr("u.b.restore"), self.restore)
        buttons["blue"] = (tr("u.b.auto_on") if get_setting("auto_update_check", True) else tr("u.b.auto_off"), self.toggle_auto)
        self.set_buttons(buttons)
        self["text"].setText(self.base_text() + note)

    def toggle_auto(self):
        set_setting("auto_update_check", not get_setting("auto_update_check", True))
        self.refresh(self.last_note if hasattr(self, "last_note") else "")

    # ---- background work (never block the GUI on the network)
    def start_job(self, fn, text):
        if self.job:
            return
        self.job = {"done": False}
        self["text"].setText(self.base_text() + "\n\n" + text)

        def work(state=self.job):
            try:
                state["result"] = fn()
            except updater.UpdateError as exc:
                state["error"] = tr("u.err." + exc.code, exc.detail) if exc.code in ("network", "space") else tr("u.err." + exc.code)
            except Exception as exc:
                log("update job failed: %s" % exc)
                state["error"] = tr("u.err.generic", exc)
            state["done"] = True
        t = threading.Thread(target=work)
        t.daemon = True
        t.start()
        self.timer.start(500, False)

    def poll(self):
        if not (self.job and self.job["done"]):
            return
        self.timer.stop()
        job, self.job = self.job, None
        self.finished(job)

    def finished(self, job):
        if "error" in job:
            self.last_note = "\n\n" + job["error"]
            return self.refresh(self.last_note)
        result = job["result"]
        if isinstance(result, dict):                      # check() finished
            self.info = result
            if result["newer"]:
                notes = result["notes_ar"] if is_rtl() else result["notes_en"]
                self.last_note = tr("u.available", result["version"], VERSION, notes)
            else:
                self.last_note = tr("u.uptodate", VERSION)
            return self.refresh(self.last_note)
        self.downloaded = result                          # download finished: path of the verified IPK
        self.refresh("")
        self.session.openWithCallback(self.install_go, MessageBox, tr("u.ask_install", self.info["version"]), MessageBox.TYPE_YESNO)

    def check(self):
        self.start_job(updater.check, tr("u.checking"))

    def download(self):
        info = self.info
        self.start_job(lambda: updater.download(info), tr("u.downloading", info["version"]))

    def install_go(self, yes):
        if not yes:
            return
        updater.begin_install(self.info)
        self.session.openWithCallback(self.installed, Console, title=tr("u.install_title"),
                                      cmdlist=[updater.install_command(self.downloaded)])

    def installed(self, *args):
        self.session.openWithCallback(lambda yes: yes and restart_gui(1, graceful=True), MessageBox, tr("u.restart_ask"), MessageBox.TYPE_YESNO)

    def restore(self):
        prev = updater.previous_version() or "?"
        self.session.openWithCallback(self.restore_go, MessageBox, tr("u.restore_ask", prev), MessageBox.TYPE_YESNO)

    def restore_go(self, yes):
        if not yes:
            return
        if updater.restore_snapshot():
            self.session.open(MessageBox, tr("u.restored"), MessageBox.TYPE_INFO, timeout=4)
            restart_gui(4)
        else:
            self.session.open(MessageBox, tr("u.restore_failed"), MessageBox.TYPE_ERROR)


class CrashReportScreen(Base):
    """One crash file explained on four pages: what happened / cause / fix / verdict (remove the plugin or not)."""

    def __init__(self, session, path):
        body = (header() + pic("panel.png", 24, 92, 912, 452, -5) + label("tabs", 44, 98, 872, 36, 21, "#8FB4FF", True) +
                '<widget name="text" position="%d,%d" size="%d,%d" font="%s;%d" foregroundColor="#EAF2FF" halign="%s" '
                'transparent="1" zPosition="3" />' % (S(X(44, 872)), S(140), S(872), S(396), FONT, S(24), start_align()) + pills())
        self.skin = frame("O4TKCrash", body)
        Screen.__init__(self, session)
        self.init_base(tr("cr.title"), os.path.basename(path))
        self["tabs"] = Label("")
        self["text"] = ScrollLabel("")
        self.path = path
        self.a = crash.analyze(path)
        self.pages = crash.pages(self.a)
        self.idx = 0
        step = -1 if is_rtl() else 1
        actions = {"cancel": self.close, "ok": lambda: self.go(1), "left": lambda: self.go(-step), "right": lambda: self.go(step),
                   "up": self["text"].pageUp, "down": self["text"].pageDown}
        actions.update(self.color_actions())
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], actions, -1)
        buttons = {"red": (tr("b.back"), self.close)}
        v = self.a["verdict"]
        if v["action"] in ("remove", "watch") and crash.can_remove(v["plugin"]):
            buttons["green"] = (tr("cr.b.remove"), self.remove)
        if self.a.get("fixcmd"):
            buttons["yellow"] = (tr("cr.fixdep"), self.install_lib)
        buttons["blue"] = (tr("bk.restart_gui"), self.restart)
        self.set_buttons(buttons)
        self.onLayoutFinish.append(self.layout_done)

    def layout_done(self):
        self.refresh_buttons()
        self.show_page()

    def show_page(self):
        tabs = ["[ %s ]" % t if i == self.idx else t for i, (t, _x) in enumerate(self.pages)]
        self["tabs"].setText("   ".join(tabs))
        self["text"].setText(self.pages[self.idx][1])

    def go(self, delta):
        self.idx = (self.idx + delta) % len(self.pages)
        self.show_page()

    def remove(self):
        plugin = self.a["verdict"]["plugin"]

        def go(yes):
            if yes:
                ok, msg = crash.remove_plugin(plugin)
                self.session.open(MessageBox, msg, MessageBox.TYPE_INFO if ok else MessageBox.TYPE_ERROR)
        self.session.openWithCallback(go, MessageBox, tr("cr.remove_ask", plugin), MessageBox.TYPE_YESNO)

    def install_lib(self):
        self.session.open(Console, title=tr("cr.fixdep_title"), cmdlist=[self.a["fixcmd"]])

    def restart(self):
        self.session.open(TryQuitMainloop, 3)
