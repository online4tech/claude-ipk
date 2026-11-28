import os, re, sys, tempfile, glob
root = tempfile.mkdtemp(); os.environ["O4T_ROOT"] = root; os.makedirs(root + "/etc/enigma2")
PKG = os.path.join(os.path.dirname(__file__), "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions")
sys.path.insert(0, PKG)
from Online4TechToolkit import i18n
T = i18n.TEXT
ph = lambda s: sorted(re.findall(r"%[-0-9.]*[sdf]", s))
for k, (ar, en) in T.items():
    assert ar.strip() and en.strip(), k
    assert ph(ar) == ph(en), ("placeholder mismatch", k, ph(ar), ph(en))
used = set()
for f in glob.glob(PKG + "/Online4TechToolkit/*.py"):
    src = open(f, encoding="utf-8").read()
    used |= set(re.findall(r'\btr\("([a-z0-9_.]+)"', src))
missing = [k for k in used if k not in T and not k.endswith(".") and k != "key"]   # prefixes are built dynamically (checked below)
assert not missing, missing
dyn = ["m.%s" % c for c in ("backup", "safe", "crash", "tg", "lang", "about")] + ["m.%s.s" % c for c in ("backup", "safe", "crash", "tg", "lang", "about")]
dyn += ["bk.k.%s" % k for k in ("usb", "hdd", "card", "net", "other", "tmp")] + ["bk.err.%s" % c for c in ("relative", "missing", "notdir", "readonly")]
from Online4TechToolkit import crash
for _rx, kid, _d in crash.RULES:
    dyn += ["cr." + kid, "cr." + kid + ".a"]
acts = ("remove", "watch", "install", "own", "system", "none")
dyn += ["v.%s" % a for a in acts] + ["v.%s.why" % a for a in acts] + ["v.short.%s" % a for a in acts]
dyn += ["rp.t%d" % i for i in range(1, 5)]
dyn += ["u.err.%s" % c for c in ("network", "manifest", "toobig", "space", "verify", "generic")]
assert not [k for k in dyn if k not in T], [k for k in dyn if k not in T]
i18n.set_lang("en"); assert i18n.tr("b.exit") == "Exit" and i18n.tr("nope") == "nope"
i18n.set_lang("ar"); assert i18n.tr("b.exit") == "خروج" and i18n.is_rtl()
print("I18N OK", len(T), "texts")
