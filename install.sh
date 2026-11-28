#!/bin/sh
# Online4Tech Toolkit - one-line installer (Telnet/SSH):
#   wget -qO- https://raw.githubusercontent.com/online4tech/claude-ipk/main/install.sh | sh
BASE="https://raw.githubusercontent.com/online4tech/claude-ipk/main"
TMP="/tmp/o4t-toolkit-install"
rm -rf "$TMP"; mkdir -p "$TMP" || exit 1
echo "Online4Tech Toolkit: checking latest version..."
wget -q -O "$TMP/m.json" "$BASE/update/toolkit.json" || { echo "ERROR: cannot reach GitHub"; exit 1; }
IPK=$(sed -n 's/.*"ipk": *"\([^"]*\)".*/\1/p' "$TMP/m.json" | head -n1)
SHA=$(sed -n 's/.*"sha256": *"\([0-9a-f]\{64\}\)".*/\1/p' "$TMP/m.json" | head -n1)
case "$IPK" in releases/toolkit/enigma2-plugin-extensions-online4techtoolkit_*_all.ipk) ;; *) echo "ERROR: bad manifest"; exit 1;; esac
wget -q -O "$TMP/t.ipk" "$BASE/$IPK" || { echo "ERROR: download failed"; exit 1; }
if [ -n "$SHA" ] && command -v sha256sum >/dev/null 2>&1; then
  [ "$(sha256sum "$TMP/t.ipk" | cut -d' ' -f1)" = "$SHA" ] || { echo "ERROR: checksum mismatch"; rm -rf "$TMP"; exit 1; }
fi
opkg install --force-reinstall "$TMP/t.ipk" || { echo "ERROR: install failed"; exit 1; }
rm -rf "$TMP"
echo "Done. Restarting the GUI..."
sleep 2
if command -v systemctl >/dev/null 2>&1; then systemctl restart enigma2; else killall -9 enigma2; fi
