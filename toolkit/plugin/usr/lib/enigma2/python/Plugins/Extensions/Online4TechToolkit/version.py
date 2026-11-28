# -*- coding: utf-8 -*-
from __future__ import absolute_import

VERSION = "1.3.1"
PLUGIN_NAME = "Online4Tech Toolkit"

# Address of YOUR relay server (server/relay.py), e.g. "https://bot.example.com". Empty = Telegram control off.
RELAY_URL = ""
BOT_USERNAME = ""                      # your bot username WITHOUT @ (shown when pairing), e.g. "Online4techBot"
TELEGRAM_CHANNEL = "https://t.me/Online4tech"

# In-plugin updates: the plugin reads UPDATE_MANIFEST from this GitHub repo (see tools/release.py for the layout)
UPDATE_BASE = "https://raw.githubusercontent.com/online4tech/claude-ipk/main/"
UPDATE_MANIFEST = "update/toolkit.json"
