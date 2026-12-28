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
from app.client_holder import ClientHolder
from app.datalayer_client import DataLayerError
from app.datalayer_nodes import CommandError, Commands
from app.datalayer_service import DataLayerService
from app.kvd import KvdService
from app.node_index import NodeIndex
from app.settings_rules import RULES, migrate, validate_settings
from app.settings_store import SettingsError, SettingsStore
from app.storage_writes import StorageWrites
from app.web_server import WebServer

log = logging.getLogger("main")

STORAGE_WAIT_S = 30.0
POLL_INTERVAL_S = 2.0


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


class Actions:
    """What the command nodes start (datalayer_nodes.Commands)."""

    def __init__(self, index):
        self._index = index

    def refresh_index(self):
        try:
            self._index.refresh()
        except DataLayerError as exc:
            raise CommandError(str(exc))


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
                          config.ACTIVE_CONFIGURATION_DIR, RULES, validate_settings, migrate)

    if _wait_for_storage(store, stop):
        _load_settings(store, stop)
    else:
        log.warning("App data storage not available after %.0fs - running with defaults "
                    "(is the active-solution plug connected?)", STORAGE_WAIT_S)

    settings = store.get()
    logsetup.set_level(settings["general"]["logLevel"])
    store.add_listener(lambda s: logsetup.set_level(s["general"]["logLevel"]))

    # the Data Layer node settings/active gets redacted settings (`secret` rules masked)
    holder = ClientHolder()
    commands = Commands()
    datalayer = DataLayerService(store.get_redacted(), config.app_version(), commands, on_client=holder.attach)
    store.add_listener(lambda _s: datalayer.on_settings_changed(store.get_redacted()))
    index = NodeIndex(holder, lambda: store.get()["dataLayer"],
                      on_updated=lambda n: datalayer.registry.set_internal("index/node-count", n))
    commands.bind(Actions(index))
    kvd = KvdService(holder, config.KVD_NODES_FILE)
    holder.add_listener(index.on_connected)
    holder.add_listener(kvd.on_connected)
    index_settings = [store.get()["dataLayer"]]
    storage = StorageWrites(lambda: store.get()["storage"])
    store.add_listener(lambda _s: storage.on_settings())

    def on_index_settings(new):
        if new["dataLayer"] != index_settings[0]:
            index_settings[0] = new["dataLayer"]
            index.request_refresh()
    store.add_listener(on_index_settings)
    index.start()
    storage.start()
    datalayer.start()

    web = WebServer(store, datalayer, index, kvd, storage)
    web.start()

    while not stop.wait(POLL_INTERVAL_S):
        store.poll_external_change()

    log.info("Shutting down")
    web.stop()
    index.stop()
    storage.stop()
    datalayer.stop()
    log.info("Stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
