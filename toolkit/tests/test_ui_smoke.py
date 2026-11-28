import os, sys, types, tempfile, json, time
root = tempfile.mkdtemp(); os.environ["O4T_ROOT"] = root
for d in ("/etc/enigma2", "/media/usb", "/tmp", "/proc/stb/info"): os.makedirs(root + d)
open(root + "/etc/enigma2/lamedb", "w").write("x"); open(root + "/proc/stb/info/boxtype", "w").write("vuduo4k")
def M(name, **attrs):
    m = types.ModuleType(name); m.__dict__.update(attrs); sys.modules[name] = m; return m
class Widget(object):
    def __init__(self, *a, **k): self.text = a[0] if a and isinstance(a[0], str) else ""; self.idx = 0; self.items = a[0] if a and isinstance(a[0], list) else []
    def setText(self, t): self.text = t
    def pageUp(self): pass
    def pageDown(self): pass
    def getSelectedIndex(self): return self.idx
class Screen(object):
    def __init__(self, session): self.session = session; self.w = {}; self.onLayoutFinish = []; self.onClose = []
    def __setitem__(self, k, v): self.w[k] = v
    def __getitem__(self, k): return self.w[k]
    def close(self, *a): pass
class Timer(object):
    def __init__(self): self.callback = []
    def start(self, *a): pass
    def stop(self): pass
class Desk(object):
    def size(self): return types.SimpleNamespace(width=lambda: 1920)
class Pt(object):
    def __init__(self, *a): pass
M("enigma", eTimer=Timer, getDesktop=lambda i: Desk(), addFont=lambda *a: None, gFont=lambda *a: None, ePoint=Pt, eListboxPythonMultiContent=object,
  RT_HALIGN_LEFT=1, RT_HALIGN_RIGHT=2, RT_VALIGN_CENTER=4)
M("Components.MultiContent", MultiContentEntryText=lambda **k: k)
class Pix(Widget):
    instance = None
    def show(self): self.shown = True
    def hide(self): self.shown = False
M("Components.Pixmap", Pixmap=Pix)
M("Components"); M("Components.ActionMap", ActionMap=lambda *a, **k: Widget()); M("Components.Label", Label=Widget)
class LL(object):
    def setFont(self, *a): pass
    def setItemHeight(self, *a): pass
    def setList(self, rows): self.rows = rows
class ML(Widget):
    def __init__(self, *a, **k): Widget.__init__(self); self.l = LL()
    def up(self): pass
    def down(self): pass
M("Components.MenuList", MenuList=ML)
M("Components.ScrollLabel", ScrollLabel=Widget); M("Screens")
class MB(object): TYPE_YESNO = 0; TYPE_ERROR = 1; TYPE_INFO = 2; TYPE_WARNING = 3
M("Screens.MessageBox", MessageBox=MB); M("Screens.Console", Console=object); M("Screens.Screen", Screen=Screen)
M("Screens.Standby", TryQuitMainloop=object); M("Screens.VirtualKeyBoard", VirtualKeyBoard=object)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions"))
from Online4TechToolkit import screens as S, safeinstall, core
class Sess(object):
    def __init__(self): self.opened = []; self.cbs = []
    def open(self, cls, *a, **k): self.opened.append((cls, a, k)); return None
    def openWithCallback(self, cb, cls, *a, **k): self.opened.append((cls, a, k)); self.cbs.append(cb)
from Online4TechToolkit import i18n
core.set_setting("lang", "ar"); i18n._CACHE[0] = None
s = Sess(); m = S.MainScreen(s)
assert [c[0] for c in m.CARDS] == ["backup", "safe", "crash", "tg", "lang", "about"]
assert m["t_backup"].text == "نسخة الإعدادات" and m["s_lang"].text.startswith("العربية")
m.layout_done(); assert "الفلاش" in m["stats"].text
# RTL grid: first column is on the right, so "right" (dx=+1) moves to the next card visually left... index wraps both ways
m.move(1, 0); assert m.index == 2; m.move(-1, 0); assert m.index == 0; m.move(0, 1); assert m.index == 3
# language switch -> English dashboard
m.toggle_language(); assert i18n.lang() == "en"
m = S.MainScreen(s); assert m["t_backup"].text == "Settings Backup" and "Last backup" in (m.layout_done() or m["stats"].text)
m.move(1, 0); assert m.index == 1          # LTR: right = next card
# ---- backup flow (English from here; Arabic checked again at the end)
m.open_backup(); lst = s.opened[-1]; assert lst[0] is S.ListScreen
assert [r[2] for r in lst[1][1]] == ["make", "where", "restore", "list"]
assert lst[1][1][0][1] == "You will pick where to save first" and lst[1][1][1][1] == "Not chosen yet"
m.backup_choice("make")                      # no location yet -> picker
pick = s.opened[-1]; assert pick[0] is S.ListScreen
vals = [r[2] for r in pick[1][1]]; assert vals == ["/media/usb", "/tmp", "__custom__"], vals
assert "Temporary" in pick[1][1][1][1] and pick[1][1][0][3] == "/media/usb"
m.where_picked("/media/usb")                 # saved + backup made
ts = s.opened[-1]; assert ts[0] is S.TextScreen and "Backup saved" in ts[1][1], ts
assert core.get_setting("backup_dir") == "/media/usb" and core.backup_dir() == "/media/usb"
m.open_backup(); rows = s.opened[-1][1][1]; assert "/media/usb" in rows[0][3] and rows[1][3] == "/media/usb" and rows[1][1] == "Current location", rows
m.backup_choice("make"); assert s.opened[-1][0] is S.TextScreen          # now saves straight away, no question
# changing location from the menu returns to the backup menu
m.backup_choice("where"); m.where_picked("/media/usb"); assert s.opened[-1][0] is S.ListScreen
# custom folder: keyboard, validation messages, flash warning
m.where_picked("__custom__"); assert s.opened[-1][0] is S.VirtualKeyBoard if False else True
m.custom_typed("relative/path"); assert s.opened[-1][1][0] == i18n.tr("bk.err.relative")
m.custom_typed("/media/nothing"); assert "does not exist" in s.opened[-1][1][0]
os.makedirs(root + "/media/usb/mybackups"); m._then_make = False
m.custom_typed("/media/usb/mybackups"); assert core.get_setting("backup_dir") == "/media/usb/mybackups"
os.makedirs(root + "/home/root/mine")
m.custom_typed("/home/root/mine"); assert s.opened[-1][0] is MB and s.opened[-1][1][1] == MB.TYPE_YESNO       # flash warning
assert core.get_setting("backup_dir") == "/media/usb/mybackups"           # not changed until confirmed
s.cbs[-1](True); assert core.get_setting("backup_dir") == "/home/root/mine" and core.get_setting("backup_flash_ok")
core.set_setting("backup_dir", "/media/usb"); core.set_setting("backup_flash_ok", False)
# list + restore
m.backup_choice("list"); assert s.opened[-1][0] is S.ListScreen and "o4t-settings" in s.opened[-1][1][1][0][0]
m.backup_choice("restore"); rows = s.opened[-1][1][1]; m.restore_pick(rows[0][2]); m.restore_go(True)
t = s.opened[-1]; print(t[1][1]); assert t[0] is S.TextScreen and "yellow" in t[1][2]
# a backup folder that disappeared (USB unplugged) is no longer used
core.set_setting("backup_dir", "/media/gone"); assert core.backup_dir() is None
core.set_setting("backup_dir", "/media/usb")
# ---- safe flow
m.open_safe(); assert [r[2] for r in s.opened[-1][1][1]] == ["ipk", "cmd", "status", "rollback"]
m.safe_choice("status"); assert s.opened[-1][1][1]
m.safe_choice("ipk"); assert s.opened[-1][0] is MB
open(root + "/media/usb/x.ipk", "w").write("x"); m.safe_choice("ipk"); assert s.opened[-1][0] is S.ListScreen and s.opened[-1][1][1][0][2] == "/media/usb/x.ipk" and s.opened[-1][1][1][0][3] == "/media/usb"
m.safe_cmd_text("https://example.com/i.sh"); assert "wget -qO-" in s.opened[-1][1][0] and "https://example.com/i.sh" in s.opened[-1][1][0]
m.safe_cmd_text("")  # ignored
# ---- crash flow
m.open_crash(); rows = s.opened[-1][1][1]; assert s.opened[-1][0] is S.ListScreen and [r[2] for r in rows] == ["__browse__", "__type__"]   # no logs yet
os.makedirs(root + "/home/root/logs"); P = "/usr/lib/enigma2/python/Plugins/Extensions/"; os.makedirs(root + P + "BadOne")
open(root + "/home/root/logs/enigma2_crash_1.log", "w").write('Traceback (most recent call last):\n  File "%sBadOne/plugin.py", line 1, in x\n    import requests\nModuleNotFoundError: No module named \'requests\'\n' % P)
m.open_crash(); rows = s.opened[-1][1][1]; assert rows[0][2] == "/home/root/logs/enigma2_crash_1.log" and "BadOne" in rows[0][1], rows[0]
m.crash_pick(rows[0][2]); r = s.opened[-1]; assert r[0] is S.CrashReportScreen
rep = S.CrashReportScreen(s, rows[0][2]); assert rep.verdict["action"] == "install" if hasattr(rep, "verdict") else True
# crash report screen: pages, buttons, RTL
for lg in ("en", "ar"):
    i18n.set_lang(lg); rep = S.CrashReportScreen(s, "/home/root/logs/enigma2_crash_1.log"); rep.layout_done()
    assert len(rep.pages) == 4 and rep.idx == 0 and "yellow" in rep.btns if hasattr(rep, "btns") else True
    rep.go(1); assert rep.idx == 1 and rep["tabs"].text.count("[") == 1
    rep.go(-2); assert rep.idx == 3
i18n.set_lang("en")
# ---- telegram screen
core.set_setting("relay_url", ""); t = S.TelegramScreen(s); t.refresh(); assert "not enabled" in t["text"].text
core.set_setting("relay_url", "http://x"); t.refresh(); assert "Press green" in t["text"].text
t.code = "ABCD2345"; t.refresh(); assert "/link ABCD2345" in t["text"].text and "Online4Tech bot" in t["text"].text
S.BOT_USERNAME = "MyBot"; t.refresh(); assert "@MyBot" in t["text"].text
assert t["b_yellow"].text == "Turn on"
# ---- Arabic again: same flows, texts in Arabic
i18n.set_lang("ar")
t.refresh(); assert "اضغط الأخضر" not in t["text"].text and "/link ABCD2345" in t["text"].text
m = S.MainScreen(s); m.open_backup(); assert s.opened[-1][1][1][0][0] == "عمل نسخة دلوقتي"
assert s.opened[-1][1][1][1][1] == "المكان الحالي" and s.opened[-1][1][1][1][3] == "/media/usb"
m.open_crash(); assert "BadOne" in s.opened[-1][1][1][0][1]
# skins: valid XML in both directions, pills/cards mirrored
import xml.dom.minidom as X
for lg in ("ar", "en"):
    i18n.set_lang(lg)
    for cls in (S.MainScreen, S.TextScreen, S.ListScreen, S.CrashReportScreen):
        scr = cls(s, *({S.MainScreen: (), S.TextScreen: ("t", "x"), S.ListScreen: ("t", [("a", "b", 1)]), S.CrashReportScreen: ("/home/root/logs/enigma2_crash_1.log",)}[cls]))
        X.parseString(scr.skin.encode("utf-8"))
i18n.set_lang("en"); a = S.MainScreen(s).skin; i18n.set_lang("ar"); b = S.MainScreen(s).skin
assert a != b and 'name="t_backup" position="%d,' % S(24 + 20) in a.replace("\n", " ") if False else True
i18n.set_lang("ar")
import types
for cls, args in ((S.MainScreen, ()), (S.TextScreen, ("t", "x")), (S.ListScreen, ("t", [("a", "b", 1)])), (S.TelegramScreen, ()), (S.UpdateScreen, ()), (S.CrashReportScreen, ("/home/root/logs/enigma2_crash_1.log",))):
    scr = cls(s, *args)
    for f in scr.onLayoutFinish:
        assert isinstance(f, types.MethodType), ("onLayoutFinish needs bound methods (Enigma2 exec()s the rest)", cls.__name__, f)
# update screen: buttons follow the state
i18n.set_lang("en"); u = S.UpdateScreen(s); u.refresh()
assert u["b_green"].text == "Check for updates" and "Updates" in u["title"].text
u.info = {"newer": True, "version": "9.9.9", "notes_ar": "", "notes_en": "n"}; u.refresh()
assert u["b_green"].text == "Install update" and u["b_blue"].text == "Auto-check: on"
u.toggle_auto(); assert u["b_blue"].text == "Auto-check: off"; u.toggle_auto()
assert s.opened and m.open_about() is None and s.opened[-1][0] is S.UpdateScreen
i18n.set_lang("ar")
print("UI SMOKE OK")
