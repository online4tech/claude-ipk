#!/usr/bin/env python3
"""Publish the Toolkit into a checkout of online4tech/claude-ipk:

    python3 tools/release.py /path/to/claude-ipk

  toolkit/                      source (plugin, server, tests, tools, build script)
  releases/toolkit/*.ipk        every built version
  update/toolkit.json           what the plugin's updater reads (version, ipk path, sha256, size, notes)

Then commit + push; the plugin on every receiver sees the new version within a day (or right away with
"Check for updates")."""
import hashlib, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
PKG = "enigma2-plugin-extensions-online4techtoolkit"


def main(repo):
    ver = re.search(r'VERSION = "([0-9.]+)"', open(os.path.join(
        SRC, "plugin/usr/lib/enigma2/python/Plugins/Extensions/Online4TechToolkit/version.py")).read()).group(1)
    subprocess.check_call(["bash", os.path.join(SRC, "build_ipk.sh")], cwd=SRC)
    built = os.path.join(SRC, "release", "%s_%s_all.ipk" % (PKG, ver))
    data = open(built, "rb").read()
    notes = json.load(open(os.path.join(SRC, "changelog.json"))).get(ver, {})
    rel = "releases/toolkit/%s_%s_all.ipk" % (PKG, ver)
    os.makedirs(os.path.join(repo, "releases", "toolkit"), exist_ok=True)
    os.makedirs(os.path.join(repo, "update"), exist_ok=True)
    shutil.copy(built, os.path.join(repo, rel))
    manifest = {"name": "Online4Tech Toolkit", "version": ver, "ipk": rel, "sha256": hashlib.sha256(data).hexdigest(),
                "size": len(data), "notes": {"ar": notes.get("ar", ""), "en": notes.get("en", "")}}
    with open(os.path.join(repo, "update", "toolkit.json"), "w") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    dest = os.path.join(repo, "toolkit")
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(SRC, dest, ignore=shutil.ignore_patterns("release", "__pycache__", "*.pyc", ".git"))
    print("published", ver, manifest["sha256"][:12], "->", repo)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]))
