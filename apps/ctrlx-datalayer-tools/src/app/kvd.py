"""Create nodes in the Key Value Database app (rexroth-kvd) of this device: entries of its nodes.json.

From ctrlx-core-connector 0.5.1 (src/app/kvd.py, tested there on ctrlX OS 4.6), reduced to this device and to adding.
KVD keeps its node definitions in its app data (<active configuration>/kvd/nodes.json) and watches that file. On every
change it restarts its Data Layer provider: for ~1 s ALL its nodes are gone, the values stay (gotchas #80). It misses
a change made during such a restart, and an entry it can't convert makes the whole KVD process exit. Therefore: one
change at a time, wait until KVD runs again and shows the node, save once more if it runs but missed it, and take
the entry out again when KVD does not create the node.

The file is reached through the app's active-solution plug (the whole solutions folder). ctrlx-core-connector edits
the same file: the two apps don't lock each other out, so the file is read again right before each change.
"""

import json
import logging
import os
import re
import threading
import time

from app import config, dltypes
from app.datalayer_client import DataLayerError

log = logging.getLogger("kvd")

KVD_ROOT_NODE = "kvd"            # KVD's own nodes (kvd/db, kvd/value-count): KVD runs on the core
# children = the installed apps. Browse it: the metadata of an app that is missing answers DL_FAILED (X7, 4.6)
APPS_NODE = "system/apps/installed"
KVD_APPS = ("rexroth-kvd", "snap_rexroth-kvd")          # 4.x / 3.6
APPLY_TIMEOUT_S = 6.0
RESTART_WAIT_S = 3.0             # KVD's restart after a change takes ~1 s
# KVD reads initial values as float64: larger 64-bit integers lose digits or crash KVD (2^64-1 did)
MAX_EXACT_INT = 2 ** 53 - 1
APPLY_POLL_S = 0.25
SEGMENT = r"[A-Za-z0-9_.\-]{1,128}"
ADDRESS_RE = re.compile(r"{0}(/{0})*".format(SEGMENT))
NODE_CLASSES = ("Variable", "Folder")
# what the add dialog offers: KVD's scalar and array types (timestamp, flatbuffers and models are not offered)
TYPES = ("bool8", "int8", "uint8", "int16", "uint16", "int32", "uint32", "int64", "uint64", "float32", "float64",
         "string", "arbool8", "arint8", "aruint8", "arint16", "aruint16", "arint32", "aruint32", "arint64",
         "aruint64", "arfloat32", "arfloat64", "arstring")


class KvdError(Exception):
    def __init__(self, status, title, errors=None):
        super().__init__(title)
        self.status = status
        self.title = title
        self.errors = list(errors or [])


def empty_doc():
    return {"$schema": "./schemas/nodes.v1.0.schema.json", "types": [], "nodes": []}


def parse_doc(raw):
    try:
        doc = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
    except (ValueError, UnicodeError):
        raise KvdError(502, "kvd/nodes.json is not valid JSON - fix it in Manage app data")
    if not isinstance(doc, dict) or not isinstance(doc.get("nodes", []), list):
        raise KvdError(502, "kvd/nodes.json has no node list")
    doc.setdefault("nodes", [])
    doc.setdefault("types", [])   # required by the schema
    return doc


def dump_doc(doc):
    return (json.dumps(doc, indent=4, ensure_ascii=False) + "\n").encode("utf-8")   # KVD's own layout


def defined_addresses(doc):
    return [str(n.get("address", "")) for n in doc.get("nodes", []) if isinstance(n, dict)]


def build_entry(req):
    """nodes.json entry from the add dialog. Raises KvdError(400) with 'field: problem' errors."""
    if not isinstance(req, dict):
        raise KvdError(400, "Body must be a JSON object")
    errors = []
    address = str(req.get("address", "")).strip().strip("/")
    if not ADDRESS_RE.fullmatch(address) or len(address) > 512:
        errors.append("address: letters, digits, '_', '-', '.' and '/' between the parts")
    node_class = req.get("nodeClass", "Variable")
    if node_class not in NODE_CLASSES:
        errors.append("nodeClass: Variable or Folder")
    description = req.get("description", "") or ""
    unit = req.get("unit", "") or ""
    if not isinstance(description, str) or len(description) > 1000:
        errors.append("description: text, max. 1000 characters")
    if not isinstance(unit, str) or len(unit) > 32:
        errors.append("unit: text, max. 32 characters")
    entry = {"address": address}
    metadata = {"nodeClass": node_class}
    if node_class == "Variable":
        vtype = req.get("type")
        if vtype not in TYPES:
            errors.append("type: one of " + ", ".join(TYPES))
        else:
            entry["type"] = vtype
            raw = req.get("value")
            if raw is not None and raw != "":
                try:
                    entry["value"] = dltypes.coerce(vtype, raw)
                except ValueError as exc:
                    errors.append("value: {}".format(exc))
                else:
                    values = entry["value"] if isinstance(entry["value"], list) else [entry["value"]]
                    scalar = vtype[2:] if vtype.startswith("ar") else vtype
                    if scalar in ("int64", "uint64") and any(abs(v) > MAX_EXACT_INT for v in values):
                        errors.append("value: KVD takes initial values up to {} - write larger ones after "
                                      "the node exists".format(MAX_EXACT_INT))
        if isinstance(unit, str) and unit.strip():
            metadata["unit"] = unit.strip()
        if req.get("readOnly"):
            metadata["operations"] = {"write": False}
    if isinstance(description, str) and description.strip():
        metadata["description"] = description.strip()
    if errors:
        raise KvdError(400, "Invalid node", errors)
    entry["metadata"] = metadata
    return entry


class LocalNodesFile:
    """nodes.json of KVD on this device (active configuration)."""

    def __init__(self, path):
        self.path = path

    def load(self):
        try:
            with open(self.path, "rb") as f:
                return parse_doc(f.read())
        except FileNotFoundError:
            if not os.path.isdir(os.path.dirname(self.path)):
                raise KvdError(503, "KVD app data folder not found (active configuration not available?)")
            return empty_doc()
        except OSError as exc:
            raise KvdError(502, "Cannot read {}: {}".format(self.path, exc))

    def save(self, doc):
        folder = os.path.dirname(self.path)
        tmp = os.path.join(folder, ".nodes.json." + config.SNAP_NAME + ".tmp")
        try:
            mode = os.stat(self.path).st_mode & 0o777
        except OSError:
            mode = 0o600
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
            with os.fdopen(fd, "wb") as f:
                f.write(dump_doc(doc))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except OSError as exc:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise KvdError(502, "Cannot write {}: {}".format(self.path, exc))


class KvdService:
    def __init__(self, client, nodes_file, apply_timeout_s=APPLY_TIMEOUT_S):
        """client: ClientHolder (to check KVD and wait for nodes)."""
        self._client = client
        self._store = LocalNodesFile(nodes_file)
        self._apply_timeout_s = apply_timeout_s
        self._lock = threading.Lock()        # one change at a time
        self._found = None                   # last result of status(), for the log

    def _exists(self, address):
        try:
            self._client.metadata(address)
            return True
        except DataLayerError as exc:
            if exc.result == "INVALID_ADDRESS":
                return False
            raise

    def _running(self):
        """KVD's own root node is there: KVD runs (it is missing for ~1 s while KVD restarts)."""
        try:
            return KVD_ROOT_NODE in self._client.browse("")
        except DataLayerError:
            return False

    def _installed(self):
        return self._running() or any(app in KVD_APPS for app in self._client.browse(APPS_NODE))

    def _wait_for(self, condition, timeout_s=None):
        """The last look starts after the time is up: one that hangs while KVD restarts (X3) doesn't use up the time."""
        deadline = time.monotonic() + (self._apply_timeout_s if timeout_s is None else timeout_s)
        while True:
            last = time.monotonic() > deadline
            if condition():
                return True
            if last:
                return False
            time.sleep(APPLY_POLL_S)

    def _await_running(self):
        """KVD running, possibly after waiting for its restart. Raises KvdError if it isn't there."""
        if self._running():
            return
        if not self._installed():
            raise KvdError(409, "The Key Value Database app is not installed on this device")
        if not self._wait_for(self._running):
            raise KvdError(503, "The Key Value Database app is disabled or not running")

    def _apply(self, doc, address):
        """Save and wait until KVD shows the node; save once more if KVD runs but missed it."""
        self._store.save(doc)
        if self._wait_for(lambda: self._exists(address)):
            return True
        if not self._running():              # KVD exited (an entry it can't take): don't feed it again
            return False
        log.info("KVD did not apply %s - saving nodes.json again", address)
        self._store.save(doc)
        return self._wait_for(lambda: self._exists(address))

    def _take_out(self, address):
        doc = self._store.load()
        doc["nodes"] = [n for n in doc["nodes"] if not (isinstance(n, dict) and n.get("address") == address)]
        self._store.save(doc)

    def on_connected(self):
        """The Data Layer is there (again): check in the background if KVD is usable, for the log. The page asks
        status() itself each time it opens, so an app installed, enabled or removed later counts, too."""
        threading.Thread(target=self.status, name="kvd-check", daemon=True).start()

    def status(self):
        """{"available", "installed"} for the UI. available: nodes can be created here, so KVD runs - an app that is
        installed but disabled doesn't. A restart of KVD (~1 s) is waited for."""
        try:
            running = self._running()
            installed = running or self._installed()
            if installed and not running:
                running = self._wait_for(self._running, min(RESTART_WAIT_S, self._apply_timeout_s))
        except DataLayerError as exc:
            log.debug("Key Value Database: %s", exc)
            return {"available": False, "installed": False}
        text = "running" if running else "installed, but disabled or not running" if installed else "not installed"
        if text != self._found:
            self._found = text
            log.info("Key Value Database app: %s%s", text, "" if running else " - no New node button")
        return {"available": running, "installed": installed}

    def add(self, req):
        """Create the node; returns its nodes.json entry. Raises KvdError or DataLayerError."""
        entry = build_entry(req)
        address = entry["address"]
        with self._lock:
            self._await_running()
            if self._exists(address):
                raise KvdError(409, "A node with this address exists", ["address: already exists"])
            doc = self._store.load()
            if address in defined_addresses(doc):
                raise KvdError(409, "This address is already in kvd/nodes.json", ["address: already defined"])
            doc["nodes"].append(entry)
            try:
                created = self._apply(doc, address)
            except DataLayerError:           # the Data Layer went away while waiting: nobody saw the node
                self._take_out(address)
                raise
            if created:
                log.info("KVD node %s created", address)
                return entry
            self._take_out(address)
            log.warning("KVD did not create %s - entry removed again", address)
            raise KvdError(502, "KVD did not create the node, so the entry was removed again. "
                                "The Logbook shows KVD's reason.")
