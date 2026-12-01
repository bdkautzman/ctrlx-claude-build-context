"""Application entry point: wires settings, Data Layer provider and web server together.

Startup order matters on ctrlX OS:
  1. Settings defaults are loaded immediately (the app must work before app data is ready).
  2. The active-solution content interface may be connected AFTER the daemon starts,
     so we wait a bit for $SNAP_COMMON/solutions/activeConfiguration and keep polling.
  3. The Data Layer provider reconnects on its own.
  4. SIGTERM (snap stop/refresh) -> clean shutdown within the systemd stop timeout.
"""

import logging
import os
import signal
import threading
import time

from app import config, logsetup
from app.datalayer_service import DataLayerService
from app.alarms import AlarmService
from app.hmi import HmiService
from app.hmi_api import HmiApi
from app.recipes import RecipeStore
from app.settings_rules import RULES, validate_settings
from app.settings_store import SettingsError, SettingsStore
from app.web_server import WebServer

log = logging.getLogger("main")

STORAGE_WAIT_S = 30.0
POLL_INTERVAL_S = 2.0


def _save_recipe_storage(store, choice):
    """recipes.storage "auto" (not chosen yet) was resolved at the first use of the recipes: keep the choice in the
    settings (user's choice 2026-12-01: no "Automatic" - the place stays where it is). In a thread of its own: the
    settings listeners (RecipeStore's too) run while RecipeStore may hold its lock."""
    def run():
        settings = store.get()
        if settings["recipes"]["storage"] != "auto":
            return
        settings["recipes"]["storage"] = choice
        try:
            store.update(settings)
        except SettingsError as exc:
            log.warning("Recipe storage %r not saved in the settings: %s", choice, exc)
    threading.Thread(target=run, name="recipe-storage", daemon=True).start()


def _wait_for_storage(store, stop):
    deadline = time.monotonic() + STORAGE_WAIT_S
    while not store.storage_available() and time.monotonic() < deadline and not stop.is_set():
        stop.wait(1.0)
    return store.storage_available()


def _load_settings(store, stop):
    """Right after an install the app data folder can be there but not writable for a few seconds
    (gotchas #82): retry instead of crashing."""
    deadline = time.monotonic() + STORAGE_WAIT_S
    while True:
        try:
            store.load_from_disk(create_if_missing=True)
            return
        except SettingsError as exc:
            log.error("settings.json is invalid, running with defaults until it is fixed: %s", exc)
            return
        except OSError as exc:
            if time.monotonic() > deadline or stop.is_set():
                log.error("App data not usable, running with defaults: %s", exc)
                return
            log.info("App data not writable yet (%s) - trying again", exc.strerror or exc)
            stop.wait(POLL_INTERVAL_S)


def main():
    logsetup.setup("INFO")
    stop = threading.Event()

    def _on_signal(signum, _frame):
        log.info("Signal %s received - stopping", signum)
        stop.set()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    log.info("%s %s starting (snap=%s)", config.SNAP_NAME, config.app_version(), config.IN_SNAP)

    if not config.IN_SNAP:
        # local development: emulate the Solutions mount
        os.makedirs(config.ACTIVE_CONFIGURATION_DIR, exist_ok=True)

    store = SettingsStore(config.SETTINGS_FILE, config.DEFAULT_SETTINGS_FILE,
                          config.ACTIVE_CONFIGURATION_DIR, RULES, validator=validate_settings)

    if _wait_for_storage(store, stop):
        _load_settings(store, stop)
    else:
        log.warning("App data storage not available after %.0fs - running with defaults "
                    "(is the active-solution plug connected?)", STORAGE_WAIT_S)

    settings = store.get()
    logsetup.set_level(settings["general"]["logLevel"])
    store.add_listener(lambda s: logsetup.set_level(s["general"]["logLevel"]))

    # the Data Layer node settings/active gets redacted settings (`secret` rules masked).
    # Command nodes that start something in the app: commands = datalayer_nodes.Commands(), pass it here
    # (DataLayerService(..., commands)), create the worker with datalayer.registry, then commands.bind(worker).
    # Reading/writing other nodes (PLC variables, system/info): DataLayerService(..., on_client=worker.attach),
    # see datalayer_client.py.
    # the HMI reads/writes the PLC's variables through the provider's connection (on_client, datalayer_client.py);
    # the alarms are checked after every read, the recipes live on an external medium or in the app data
    alarms = AlarmService(settings)
    store.add_listener(alarms.on_settings_changed)
    recipes = RecipeStore(settings, config.APPDATA_DIR, config.MEDIA_ROOT, config.MEDIA_REQUIRE_MOUNT, config.SNAP_NAME,
                          persist=lambda choice: _save_recipe_storage(store, choice))
    store.add_listener(recipes.on_settings_changed)
    hmi = HmiService(settings, on_read=alarms.update)
    store.add_listener(hmi.on_settings_changed)
    datalayer = DataLayerService(store.get_redacted(), config.app_version(), on_client=hmi.attach)
    store.add_listener(lambda _s: datalayer.on_settings_changed(store.get_redacted()))
    datalayer.start()
    hmi.start()

    web = WebServer(store, datalayer, HmiApi(hmi, alarms, recipes))
    web.start()

    while not stop.wait(POLL_INTERVAL_S):
        store.poll_external_change()

    log.info("Shutting down")
    web.stop()
    hmi.stop()              # a held Reset goes FALSE while the Data Layer is still there
    datalayer.stop()
    log.info("Stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
