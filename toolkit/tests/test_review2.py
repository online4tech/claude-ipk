import os, sys, tempfile, time, json
root = tempfile.mkdtemp(); os.environ["O4T_ROOT"] = root
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions"))
from Online4TechToolkit import core, safeinstall as S, backup as B
E_ = root + "/usr/lib/enigma2/python/Plugins/Extensions/"
def mk(*n):
    for x in n: os.makedirs(E_ + x, exist_ok=True)
os.makedirs(root + "/etc/enigma2"); os.makedirs(root + "/home/root/logs"); os.makedirs(root + "/tmp")
open(root + "/etc/enigma2/settings", "w").write("a=1")
mk("Online4TechToolkit", "Old")
pkgs = {}
core.installed_packages = lambda: dict(pkgs); S.installed_packages = core.installed_packages
S.run = lambda cmd, t=0: (0, ""); S.restart_gui = lambda d=0: None
# 1) install whose postinst restarted the GUI: pending never armed -> armed at start-up
S.begin("A"); mk("A")
assert S.on_session_start() is None and S.has_pending()
assert "A" in S._state()["pending"]["new_dirs"]
# 2) a second install while A is still watched must keep protecting A
S.begin("B"); mk("B"); S.finish_install()
d = S._state()["pending"]["new_dirs"]
assert "A" in d and "B" in d, d
# 3) quick GUI restarts alone (user configuring) do not roll back before the 4th
for i in range(2): assert S.on_session_start() is None
S.rollback("x")
assert not os.path.exists(E_ + "A") and not os.path.exists(E_ + "B")
# 4) restore is cancelled when the safety copy cannot be made
ok, p = B.make_backup("/tmp"); assert ok
orig = B.make_backup
B.make_backup = lambda *a, **k: (False, "disk full")
okr, rep = B.restore_backup("/tmp/" + os.path.basename(p)); assert not okr and "error" in rep, rep
B.make_backup = orig
# 5) prune keeps 3 safety copies
for i in range(5):
    open(root + "/tmp/o4t-prerestore-2026010%d.tar.gz" % i, "w").write("x"); os.utime(root + "/tmp/o4t-prerestore-2026010%d.tar.gz" % i, (1000 + i, 1000 + i))
B._prune_safety(root + "/tmp")
assert len([f for f in os.listdir(root + "/tmp") if f.startswith("o4t-prerestore-")]) == 3
# 6) package names are quoted in reinstall commands; clip never splits utf-8
cmds, _ = B.reinstall_commands({"missing_packages": ["good-pkg", "bad;rm -rf"], "missing_extensions": []})
assert cmds == ["opkg update; opkg install 'good-pkg'"], cmds
assert core.clip("اختبار" * 40, 10).count("�") == 0
# 7) relay: rightmost X-Forwarded-For, private-chat only
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
import relay
relay.TRUST_PROXY = True
class H(relay.Handler):
    def __init__(self): self.headers = {"X-Forwarded-For": "6.6.6.6, 1.2.3.4"}; self.client_address = ("9.9.9.9", 1)
assert H().client_ip() == "1.2.3.4"
sent = []; relay.say = lambda c, t, b=None: sent.append((c, t))
relay.handle_message(5, "/restart", "group"); assert "خاصة" in sent[-1][1]
print("REVIEW2 OK")
