import hashlib, io, json, os, shutil, sys, tarfile, tempfile, threading, http.server, functools
root = tempfile.mkdtemp(); os.environ["O4T_ROOT"] = root
PKG = os.path.join(os.path.dirname(__file__), "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions")
sys.path.insert(0, PKG)
for d in ("/etc/enigma2", "/tmp", "/home/root/logs"):
    os.makedirs(root + d)
PL = root + "/usr/lib/enigma2/python/Plugins/Extensions"
shutil.copytree(PKG + "/Online4TechToolkit", PL + "/Online4TechToolkit", ignore=shutil.ignore_patterns("__pycache__"))
from Online4TechToolkit import updater as U, core, version
# ---- a fake "GitHub": serves update/toolkit.json and a release IPK
web = tempfile.mkdtemp(); os.makedirs(web + "/update"); os.makedirs(web + "/releases")
ipk = web + "/releases/x_9.9.9_all.ipk"
open(ipk, "wb").write(b"!<arch>\n" + os.urandom(2000))
sha = hashlib.sha256(open(ipk, "rb").read()).hexdigest()
man = {"version": "9.9.9", "ipk": "releases/x_9.9.9_all.ipk", "sha256": sha, "size": os.path.getsize(ipk), "notes": {"ar": "جديد", "en": "new"}}
open(web + "/update/toolkit.json", "w").write(json.dumps(man))
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=web))
srv.RequestHandlerClass.log_message = lambda *a: None
threading.Thread(target=srv.serve_forever, daemon=True).start()
U.UPDATE_BASE = "http://127.0.0.1:%d/" % srv.server_port
info = U.check(); assert info["newer"] and info["version"] == "9.9.9" and info["notes_ar"] == "جديد", info
assert U.known_update() == "9.9.9"
path = U.download(info); assert os.path.isfile(root + path)
cmd = U.install_command(path); assert cmd.startswith("opkg install --force-reinstall '/tmp/o4t-update-9.9.9.ipk'"), cmd
# ---- bad manifests / tampered files are refused
for bad in ({"version": "1.0", "ipk": "../../etc/passwd.ipk", "sha256": sha}, {"version": "x", "ipk": "a.ipk", "sha256": sha},
            {"version": "1.2", "ipk": "a.ipk", "sha256": "zz"}, {"version": "1.2", "ipk": "a.ipk;rm.ipk", "sha256": sha}, [1], "x"):
    try: U.parse_manifest(json.dumps(bad)); raise SystemExit("accepted %r" % (bad,))
    except U.UpdateError as e: assert e.code == "manifest"
data = bytearray(open(ipk, "rb").read()); data[100] ^= 0xFF; open(ipk, "wb").write(bytes(data))      # same size, one byte flipped
try: U.download(info); raise SystemExit("tampered file accepted")
except U.UpdateError as e: assert e.code == "verify"
open(ipk, "ab").write(b"more")                                                                       # bigger than announced
try: U.download(info); raise SystemExit("oversized file accepted")
except U.UpdateError as e: assert e.code == "toobig"
assert not os.path.exists(root + "/tmp/o4t-update-9.9.9.ipk")
assert U.vtuple("1.10.0") > U.vtuple("1.9.9") and not U.parse_manifest(json.dumps(dict(man, version=version.VERSION)))["newer"]
# ---- snapshot, trial, automatic rollback when the new code crashes
assert U.snapshot() and U.has_snapshot() and U.previous_version() == version.VERSION
U.begin_install(info)
open(PL + "/Online4TechToolkit/version.py", "w").write('VERSION = "9.9.9"\nPLUGIN_NAME = "x"\nRELAY_URL = ""\nBOT_USERNAME = ""\nTELEGRAM_CHANNEL = ""\nUPDATE_BASE = ""\nUPDATE_MANIFEST = ""\n')
open(PL + "/Online4TechToolkit/plugin.py", "a").write("\n# broken update\n")
U.VERSION = "9.9.9"
import time
log = root + "/home/root/logs/enigma2_crash_1.log"
open(log, "w").write('Traceback (most recent call last):\n  File "/usr/lib/enigma2/python/Plugins/Extensions/Online4TechToolkit/screens.py", line 5, in x\nTypeError: boom\n')
os.utime(log, (time.time() + 5, time.time() + 5))
assert U.guard_on_start() == "u.auto_rolled"
assert 'VERSION = "%s"' % version.VERSION in open(PL + "/Online4TechToolkit/version.py").read()
assert "broken update" not in open(PL + "/Online4TechToolkit/plugin.py").read() and not U.has_trial()
# a good update becomes final after 10 stable minutes
U.VERSION = version.VERSION
U.begin_install(info); U.VERSION = "9.9.9"; os.remove(log)
assert U.guard_on_start() is None and U.has_trial()
st = U._state(); st["trial"]["ts"] -= 700; core.save_json(U.STATE, st)
assert U.mark_stable_if_due() and not U.has_trial()
# network failure -> clear error code, no crash
U.UPDATE_BASE = "http://127.0.0.1:9/"
try: U.check(); raise SystemExit("no error")
except U.UpdateError as e: assert e.code == "network"
print("UPDATE OK")
