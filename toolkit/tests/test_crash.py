import os, sys, tempfile, time
root = tempfile.mkdtemp(); os.environ["O4T_ROOT"] = root
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions"))
from Online4TechToolkit import crash
os.makedirs(root + "/home/root/logs")
def log(name, body, age=0):
    p = root + "/home/root/logs/" + name; open(p, "w").write(body); os.utime(p, (time.time() - age, time.time() - age)); return p
HEAD = "enigma2 crash log\nPython 3.12.1\n"
P = "/usr/lib/enigma2/python/Plugins/Extensions/"
log("enigma2_crash_1.log", HEAD + 'Traceback (most recent call last):\n  File "/usr/lib/enigma2/python/Screens/Screen.py", line 5, in show\n    x()\n  File "%sFooPlugin/plugin.py", line 12, in main\n    import requests\nModuleNotFoundError: No module named \'requests\'\n' % P, age=100)
a = crash.analyze(); print(crash.format_text(a))
assert a["kind"] == "dep" and a["culprit"] == "FooPlugin" and a["fixcmd"] == "opkg update && opkg install python3-requests", a
log("enigma2_crash_2.log", 'Traceback (most recent call last):\n  File "%sOldOne/plugin.py", line 1, in <module>\n    print "hi"\nSyntaxError: Missing parentheses in call to \'print\'\n' % P, age=50)
a = crash.analyze(); assert a["kind"] == "syntax" and a["culprit"] == "OldOne", a
log("enigma2_crash_3.log", 'Traceback (most recent call last):\n  File "%sAB/x.py", line 9, in f\n    unicode(s)\nNameError: name \'unicode\' is not defined\n' % P, age=20)
assert crash.analyze()["kind"] == "py2py3"
log("enigma2_crash_4.log", 'Traceback (most recent call last):\n  File "%sAB/x.py", line 9, in f\n    open(f,"w")\nOSError: [Errno 28] No space left on device\n' % P, age=10)
assert crash.analyze()["kind"] == "space"
log("enigma2_crash_5.log", "enigma2 crash\n(+0x1234) [0xb6e0] segfault\nbacktrace:\n0x1\n", age=5)
a = crash.analyze(); print(a["title"]); assert a["kind"] == "unknown" and a["culprit"] is None and "النظام" in a["title"]
log("enigma2_crash_6.log", 'Traceback (most recent call last):\n  File "/usr/share/enigma2/MySkin/skin.py", line 3, in x\n    a\nSkinError: Unknown widget foo\n', age=1)
a = crash.analyze(); assert a["kind"] == "skin" and a["skin"] == "MySkin"
log("enigma2_crash_7.log", "Loaded: %sInnocent/x.py\nsegfault with Permission denied skin.xml\n" % P, age=0.5)
a = crash.analyze(); assert a["culprit"] is None and a["kind"] == "unknown", a            # no traceback -> no guessing, no delete offer
log("enigma2_crash_8.log", 'Traceback (most recent call last):\n  File "<string>", line 1, in <module>\n  File "x.py", line 2, in f\nValueError: x\n', age=0.2)
t = crash.format_text(crash.analyze()); assert "x.py:2" in t
os.remove(root + "/home/root/logs/enigma2_crash_7.log"); os.remove(root + "/home/root/logs/enigma2_crash_8.log")
# explicit path, removal safety
a = crash.analyze("/home/root/logs/enigma2_crash_1.log"); assert a["culprit"] == "FooPlugin"
os.makedirs(root + P + "FooPlugin"); os.makedirs(root + P + "Online4TechPanel")
crash.run = lambda c, t=0: (0, "")
assert crash.can_remove("FooPlugin") and not crash.can_remove("Online4TechPanel") and not crash.can_remove("../etc") and not crash.can_remove("Missing")
ok, msg = crash.remove_plugin("FooPlugin"); assert ok and not os.path.exists(root + P + "FooPlugin"); print(msg)
assert not crash.remove_plugin("Online4TechPanel")[0]
for f in os.listdir(root + "/home/root/logs"): os.remove(root + "/home/root/logs/" + f)
assert crash.analyze() is None and "مفيش لوج" in crash.format_text(None)
print("CRASH OK")

# ---- crash logs in other places / names (image variants, user-chosen debug path)
import tempfile as _tf, importlib
root2 = _tf.mkdtemp(); os.environ["O4T_ROOT"] = root2
import Online4TechToolkit.core as _c
_c.ROOT = root2
for d in ("/etc/enigma2", "/media/hdd/logs", "/media/usb/mylogs", "/home/root/logs"):
    os.makedirs(root2 + d)
open(root2 + "/etc/enigma2/settings", "w").write("config.crash.debug_path=/media/usb/mylogs/\n")
for p in ("/media/hdd/logs/enigma2_crash_1.log", "/media/usb/mylogs/Enigma2_Crash_2.log", "/home/root/logs/openatv_crash_3.log", "/home/root/logs/enigma2.log", "/home/root/logs/enigma2_crash_4.log.gz"):
    open(root2 + p, "w").write("x")
names = sorted(os.path.basename(p) for p, _ in _c.crash_logs())
assert names == ["Enigma2_Crash_2.log", "enigma2_crash_1.log", "openatv_crash_3.log"], names
assert "/media/usb/mylogs" in _c.crash_dirs() and "/media/hdd/logs" in _c.crash_dirs()
print("CRASH PATHS OK")
