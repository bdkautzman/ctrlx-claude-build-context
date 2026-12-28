"""Search index: the addresses of all Data Layer nodes, in memory only.

The Data Layer has no search, and browsing it node by node takes long (X7 2026-12-23: 23300 nodes, 48 s over REST).
So a thread browses the tree level by level with bulk requests - after each connect, every dataLayer.index.refreshMinutes and on
request - and search() answers from the list. A refresh that fails keeps the previous list.

The index holds addresses only, no values. It is browsed with the rights of the APP: users of this app may see names
of nodes they can't open.
"""

import logging
import threading
import time

from app.datalayer_client import DataLayerError

log = logging.getLogger("index")

BATCH = 200           # addresses per bulk request (the broker's limit is 1000, gotchas #79)
PAUSE_S = 0.02        # between two requests: leave the broker to the others
MAX_DEPTH = 30
# After a connect the other apps may still be starting (X7 2026-12-23: 6700 of 23500 nodes at first): index again then
FOLLOW_UPS_S = (30.0, 120.0)
MAX_RESULTS = 200


def clean_address(address):
    return str(address or "").strip().strip("/")


def rank(address, terms):
    """Sort key of a hit, best first: the last term against the node's own name, then short addresses."""
    name, last = address.rsplit("/", 1)[-1], terms[-1]
    if name == last or address == last:
        quality = 0
    elif name.startswith(last):
        quality = 1
    elif last in name:
        quality = 2
    else:
        quality = 3
    return quality, address.count("/"), address


class NodeIndex:
    def __init__(self, client, get_settings, on_updated=None):
        """client: ClientHolder. get_settings() -> the "dataLayer" settings. on_updated(node count) after a refresh."""
        self._client = client
        self._get_settings = get_settings
        self._on_updated = on_updated
        self._nodes = []                    # [(lower case address, address)]: replaced as a whole, never changed
        self._lock = threading.Lock()       # _nodes, _added and _status
        self._refreshing = threading.Lock()
        self._added = set()                 # added while a refresh runs: the new list may miss them
        self._status = {"ready": False, "refreshing": False, "nodes": 0, "truncated": False, "updatedAt": None,
                        "durationMs": None, "error": None}
        self._follow_ups = ()               # monotonic times; replaced as a whole
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None

    # -- thread -------------------------------------------------------------
    def start(self):
        self._thread = threading.Thread(target=self._run, name="index", daemon=True)
        self._thread.start()

    def stop(self, timeout=5.0):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)

    def request_refresh(self):
        self._wake.set()

    def on_connected(self):
        """The Data Layer is there (again): index now and once more when the other apps have started."""
        now = time.monotonic()
        self._follow_ups = tuple(now + s for s in FOLLOW_UPS_S)
        self._wake.set()

    def _next_wait(self):
        """Seconds until the next refresh without a request, None: never."""
        settings = self._get_settings()
        if not settings["enabled"]:
            return None
        minutes = settings["index"]["refreshMinutes"]
        waits = [t - time.monotonic() for t in self._follow_ups] + ([minutes * 60] if minutes else [])
        return max(0.0, min(waits)) if waits else None

    def _run(self):
        while not self._stop.is_set():
            self._wake.wait(self._next_wait())
            self._wake.clear()
            now = time.monotonic()
            self._follow_ups = tuple(t for t in self._follow_ups if t > now)
            if self._stop.is_set():
                return
            if not self._get_settings()["enabled"]:
                self._clear()
            elif self._client.connected():
                try:
                    self.refresh()
                except DataLayerError:
                    pass                    # logged and in status(); the next connect or interval tries again
                except Exception:
                    log.exception("Index refresh failed")

    def _clear(self):
        """Switched off: no list in memory."""
        with self._lock:
            self._nodes = []
            self._status.update(ready=False, nodes=0, truncated=False, updatedAt=None, durationMs=None, error=None)
        if self._on_updated:
            self._on_updated(0)

    # -- building -----------------------------------------------------------
    def refresh(self):
        """Browse the whole tree now; returns the node count. Raises DataLayerError (the old list stays)."""
        if not self._get_settings()["enabled"]:
            raise DataLayerError("DISABLED", "switched off in the settings (dataLayer.enabled)")
        with self._refreshing:
            started = time.monotonic()
            with self._lock:
                self._status["refreshing"] = True
                self._added.clear()
            try:
                addresses, truncated = self._crawl(self._get_settings()["index"])
            except Exception as exc:
                with self._lock:
                    self._status.update(refreshing=False, error=str(exc))
                log.warning("Data Layer not indexed: %s", exc)
                raise
            with self._lock:
                addresses |= self._added
                self._nodes = [(a.lower(), a) for a in sorted(addresses)]
                count = len(self._nodes)
                duration = int((time.monotonic() - started) * 1000)
                self._status.update(ready=True, refreshing=False, nodes=count, truncated=truncated,
                                    updatedAt=int(time.time()), durationMs=duration, error=None)
            log.info("%d Data Layer nodes indexed in %d ms%s", count, duration,
                     " (limit dataLayer.index.maxNodes reached)" if truncated else "")
            if self._on_updated:
                self._on_updated(count)
            return count

    def _crawl(self, settings):
        limit = settings["maxNodes"]
        exclude = {clean_address(a) for a in settings["exclude"]}
        found = set()
        level = [name for name in self._client.browse("") if name not in exclude]
        for _ in range(MAX_DEPTH):
            for address in level:
                if len(found) >= limit:
                    return found, True
                found.add(address)
            following = []
            for start in range(0, len(level), BATCH):
                if self._stop.is_set():
                    raise DataLayerError("ABORTED", "stopped")
                batch = level[start:start + BATCH]
                for parent, (result, names) in zip(batch, self._client.browse_many(batch)):
                    if result != "OK":      # gone meanwhile, or not browsable: a node without children here
                        continue
                    for name in names or ():
                        address = parent + "/" + name
                        if name and address not in exclude and address not in found:
                            following.append(address)
                if len(found) + len(following) > limit:
                    break                   # enough for the limit: don't browse on
                self._stop.wait(PAUSE_S)
            if not following:
                return found, False
            level = following
        return found, True

    def add(self, address):
        """A node this app just created: found at once, without a refresh (with the folders above it)."""
        parts = clean_address(address).split("/")
        new = {"/".join(parts[:i]) for i in range(1, len(parts) + 1)}
        with self._lock:
            self._added |= new
            known = {a for _, a in self._nodes}
            self._nodes = sorted(self._nodes + [(a.lower(), a) for a in new - known], key=lambda n: n[1])
            self._status["nodes"] = len(self._nodes)

    # -- queries ------------------------------------------------------------
    def search(self, query, limit=50):
        """Addresses that contain every word of the query (any case), best match first."""
        terms = str(query or "").lower().split()
        if not terms:
            return {"total": 0, "items": []}
        with self._lock:
            nodes = self._nodes
        hits = [(rank(low, terms), address) for low, address in nodes if all(t in low for t in terms)]
        hits.sort()
        return {"total": len(hits), "items": [a for _, a in hits[:max(1, min(limit, MAX_RESULTS))]]}

    def status(self):
        with self._lock:
            return dict(self._status)
