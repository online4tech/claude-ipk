# -*- coding: utf-8 -*-
from __future__ import absolute_import
from Plugins.Plugin import PluginDescriptor

from .version import PLUGIN_NAME


def main(session, **kwargs):
    from .screens import MainScreen

    def done(result=None):
        if result == "relang":                     # language switched: rebuild the dashboard in the new language
            session.openWithCallback(done, MainScreen)
    session.openWithCallback(done, MainScreen)


_EARLY = {"done": False, "msg": None}


def _startup_check():
    """Run the crash-loop check once per enigma2 process, as early as the plugin is loaded (before the session
    exists), so a bad plugin that loads after this one can already be removed. Load order of plugins is not
    guaranteed, so the session-start hook calls this too (it only runs once)."""
    if not _EARLY["done"]:
        _EARLY["done"] = True
        try:
            from . import safeinstall, updater
            from .i18n import tr
            msgs = [safeinstall.on_session_start()]
            key = updater.guard_on_start()                 # a bad update of THIS plugin: previous version comes back
            if key:
                from .core import restart_gui
                restart_gui(10)
                msgs.append(tr(key))
            _EARLY["msg"] = "\n\n".join(m for m in msgs if m) or None
        except Exception as exc:
            try:
                from .core import log
                log("startup check failed: %s" % exc)
            except Exception:
                pass
    return _EARLY["msg"]


def _notify(session, text):
    try:
        from Screens.MessageBox import MessageBox
        session.open(MessageBox, text, MessageBox.TYPE_WARNING, timeout=30)
    except Exception:
        pass


def session_start(reason, session=None, **kwargs):
    """Session start: finish a pending rollback, watch install stability, start Telegram control."""
    if reason != 0 or session is None:
        return
    try:
        from . import safeinstall, updater
        msg = _startup_check()
        updater.background_check()
        if msg:
            _notify(session, msg)
        from enigma import eTimer
        timer = eTimer()
        state = {"timer": timer}

        def check():
            try:
                updater.mark_stable_if_due()
                safeinstall.mark_stable_if_due()
                if not safeinstall.has_pending() and not updater.has_trial():
                    state["timer"].stop()               # accepted, or nothing is being watched any more
            except Exception:
                pass
        try:
            timer.callback.append(check)
        except AttributeError:
            state["conn"] = timer.timeout.connect(check)
        timer.start(60000, False)
        session.o4tk_state = state
    except Exception as exc:                     # never break enigma2 start-up
        try:
            from .core import log
            log("session_start failed: %s" % exc)
        except Exception:
            pass
    try:
        from . import tgclient
        from .core import get_setting
        if get_setting("tg_enabled", False) and tgclient.creds():
            tgclient.start()
    except Exception:
        pass


def Plugins(**kwargs):
    desc = "Backup, safe install, crash explainer, Telegram control - Online4Tech"
    _startup_check()
    return [
        PluginDescriptor(where=PluginDescriptor.WHERE_SESSIONSTART, fnc=session_start),
        PluginDescriptor(name=PLUGIN_NAME, description=desc, where=PluginDescriptor.WHERE_PLUGINMENU,
                         icon="plugin.png", fnc=main),
        PluginDescriptor(name=PLUGIN_NAME, description=desc, where=PluginDescriptor.WHERE_EXTENSIONSMENU, fnc=main),
    ]
