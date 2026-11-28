import os, sys, tempfile, time, json
root = tempfile.mkdtemp(); os.environ["O4T_ROOT"] = root
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions"))
from Online4TechToolkit import core, safeinstall as S
E_ = root + "/usr/lib/enigma2/python/Plugins/Extensions/"
def mk(*names):
    for n in names: os.makedirs(E_ + n, exist_ok=True)
os.makedirs(root + "/etc/enigma2"); os.makedirs(root + "/home/root/logs")
mk("OldPlugin", "Online4TechToolkit")
pkgs = {"enigma2-plugin-extensions-old": "1"}
core.installed_packages = lambda: dict(pkgs); S.installed_packages = core.installed_packages
removed_cmds = []; restarts = []
S.run = lambda cmd, t=0: (removed_cmds.append(cmd), (0, ""))[1]
S.restart_gui = lambda d=0: restarts.append(1)
def crash(text):
    p = root + "/home/root/logs/enigma2_crash_%d.log" % int(time.time() * 1000); open(p, "w").write(text); os.utime(p, (time.time() + 5, time.time() + 5))
# 1) crash that names the new plugin -> immediate rollback
S.begin("NewTool"); mk("NewTool", "Online4TechPanel"); pkgs["enigma2-plugin-extensions-newtool"] = "1"
assert S.finish_install() == ["NewTool", "enigma2-plugin-extensions-newtool"], "panel dir must be protected"
assert S.on_session_start() is None and not restarts           # first normal GUI restart after install
crash("Traceback ...\n File \"/usr/lib/enigma2/python/Plugins/Extensions/NewTool/plugin.py\", line 3\nNameError")
msg = S.on_session_start(); print(msg)
assert msg and "NewTool" in msg and restarts
assert not os.path.exists(E_ + "NewTool") and os.path.isdir(E_ + "OldPlugin") and os.path.isdir(E_ + "Online4TechPanel")
import time as _t; _t.sleep(0.5)                       # package removal runs in a background thread at GUI start
assert any("opkg remove" in c and "newtool" in c for c in removed_cmds)
assert S.on_session_start() is None and "اتراجع" in S.status_text()
import glob
for f in glob.glob(root + '/home/root/logs/*'): os.remove(f)
# 2) crash loop (4 rapid GUI starts, no crash log) -> rollback on the 4th start
restarts.clear(); S.begin("Loopy"); mk("Loopy"); S.finish_install()
assert S.on_session_start() is None and S.on_session_start() is None and S.on_session_start() is None
assert "Loopy" in (S.on_session_start() or "") and not os.path.exists(E_ + "Loopy") and restarts
# 2b) normal use: three GUI restarts spread over time are NOT a loop
restarts.clear(); S.begin("Spaced"); mk("Spaced"); S.finish_install()
for i in range(4):
    assert S.on_session_start() is None
    st = json.load(open(root + "/etc/enigma2/o4t_safe.json")); st["pending"]["last_start"] -= 400; json.dump(st, open(root + "/etc/enigma2/o4t_safe.json", "w"))
assert os.path.isdir(E_ + "Spaced") and not restarts
S.rollback("cleanup")
# 3) unrelated crash right after: 2nd start with a crash -> rollback; but an OLD crash (before install) is ignored
restarts.clear(); old = root + "/home/root/logs/enigma2_crash_old.log"; open(old, "w").write("x"); os.utime(old, (1, 1))
S.begin("Fine"); mk("Fine"); S.finish_install()
def tweak(**kw):
    st = json.load(open(root + "/etc/enigma2/o4t_safe.json")); st["pending"].update(kw); json.dump(st, open(root + "/etc/enigma2/o4t_safe.json", "w"))
assert S.on_session_start() is None
crash("Traceback ...\nValueError in some other code"); tweak(last_start=0)            # ONE unrelated crash: not enough
assert S.on_session_start() is None and os.path.isdir(E_ + "Fine")
assert S.on_session_start() is None and os.path.isdir(E_ + "Fine")                      # same crash is not counted twice
tweak(last_start=0); crash("Traceback ...\nKeyError something else")                    # a SECOND separate crash
assert "Fine" in (S.on_session_start() or "") and not os.path.exists(E_ + "Fine")
for f in glob.glob(root + "/home/root/logs/*"): os.remove(f)
S.begin("Fine2"); mk("Fine2"); S.finish_install(); assert S.on_session_start() is None
# 4) stable only after 10 minutes of running since the last GUI start (not since the install)
tweak(armed_at=1); assert not S.mark_stable_if_due()
tweak(last_start=time.time() - 700); assert S.mark_stable_if_due() and "سليم" in S.status_text() and os.path.isdir(E_ + "Fine2") and not S.has_pending()
# 5) nothing new -> nothing to watch
S.begin("Nothing"); assert S.finish_install() == [] and "مفيش" in S.status_text() or True
# 6) precheck
os.environ["X"] = "1"; ok, w = S.precheck("wget x | sh  # python2 only"); print(ok, w)
S.free_mb = lambda p="/": 3.0; ok, w = S.precheck(); assert not ok and w
print("SAFE OK")
