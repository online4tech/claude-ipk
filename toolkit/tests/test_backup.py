import os, sys, tempfile, shutil, json
root = tempfile.mkdtemp(); os.environ["O4T_ROOT"] = root
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions"))
def w(path, data="x"):
    full = root + path; os.makedirs(os.path.dirname(full), exist_ok=True); open(full, "w").write(data)
w("/etc/enigma2/lamedb", "LAMEDB"); w("/etc/enigma2/userbouquet.fav.tv", "BOUQ"); w("/etc/enigma2/settings", "config.x=1")
w("/etc/enigma2/o4t_toolkit.json", "{\"secret\":1}"); w("/etc/enigma2/debug.log", "log"); w("/etc/tuxbox/satellites.xml", "<sat/>")
w("/proc/stb/info/boxtype", "vuduo4k"); os.makedirs(root + "/media/usb"); os.makedirs(root + "/tmp")
for d in ("PluginA", "PluginB", "Online4TechToolkit"): os.makedirs(root + "/usr/lib/enigma2/python/Plugins/Extensions/" + d)
w("/usr/lib/enigma2/python/Plugins/Extensions/Online4TechPanel/data/catalog.json", json.dumps({"items": [{"type": "plugin", "name": "PluginB", "path": "/usr/lib/enigma2/python/Plugins/Extensions/PluginB", "cmd": "echo install-b"}]}))
from Online4TechToolkit import backup, core
core.installed_packages = lambda: {"enigma2-plugin-extensions-foo": "1.0"}
backup.installed_packages = core.installed_packages
ok, path = backup.make_backup("/media/usb"); assert ok, path
import tarfile
names = tarfile.open(path).getnames(); print(names)
assert "etc/enigma2/lamedb" in names and "o4t-manifest.json" in names
assert not any(n.endswith(".log") or "o4t_toolkit" in n for n in names)
lst = backup.list_backups(); assert len(lst) == 1, lst
man = backup.read_manifest(lst[0][0]); print(man); assert man["extensions"] == ["Online4TechPanel", "Online4TechToolkit", "PluginA", "PluginB"] and man["model"] == "vuduo4k"
# wipe the box (new image) and restore
shutil.rmtree(root + "/etc"); shutil.rmtree(root + "/usr/lib/enigma2/python/Plugins/Extensions/PluginA"); shutil.rmtree(root + "/usr/lib/enigma2/python/Plugins/Extensions/PluginB")
core.installed_packages = lambda: {}; backup.installed_packages = core.installed_packages
ok, rep = backup.restore_backup(lst[0][0]); assert ok, rep
assert open(root + "/etc/enigma2/lamedb").read() == "LAMEDB" and open(root + "/etc/tuxbox/satellites.xml").read() == "<sat/>"
assert rep["missing_packages"] == ["enigma2-plugin-extensions-foo"] and rep["missing_extensions"] == ["PluginA", "PluginB"], rep
cmds, unknown = backup.reinstall_commands(rep); print(cmds, unknown)
assert cmds == ["opkg update; opkg install 'enigma2-plugin-extensions-foo'", "echo install-b"] and unknown == ["PluginA"]
print(backup.format_report(rep))
# malicious archive must not escape the root
evil = root + "/tmp/o4t-settings-evil.tar.gz"
import io
with tarfile.open(evil, "w:gz") as t:
    for n, d in (("o4t-manifest.json", b"{}"), ("../../evil.txt", b"x"), ("etc/../../evil2.txt", b"x"), ("/etc/abs.txt", b"x"), ("usr/bin/bad", b"x"), ("etc/passwd", b"root::0"), ("etc/init.d/evil", b"x"), ("etc/enigma2/o4t_toolkit.json", b"{}"), ("etc/tuxbox/evil.sh", b"x"), ("etc/enigma2/ok.txt", b"fine")):
        i = tarfile.TarInfo(n); i.size = len(d); t.addfile(i, io.BytesIO(d))
ok, rep = backup.restore_backup("/tmp/o4t-settings-evil.tar.gz"); assert ok and rep["restored"] == 1, rep
assert not os.path.exists(root + "/../evil.txt") and not os.path.exists(root + "/evil2.txt") and not os.path.exists(root + "/etc/abs.txt") and not os.path.exists(root + "/usr/bin/bad")
assert open(root + "/etc/enigma2/ok.txt").read() == "fine"
for bad in ("/etc/passwd", "/etc/init.d/evil", "/etc/enigma2/o4t_toolkit.json", "/etc/tuxbox/evil.sh"): assert not os.path.exists(root + bad), bad
assert not backup.restore_backup("/etc/enigma2/lamedb")[0]
print("BACKUP OK")
