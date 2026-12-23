"""The Data Layer client shared by the node index and the KVD service.

DataLayerService hands out a client while it is connected and takes it back (attach(None)) before it closes the native
client. attach() waits for a call that is running, and no call starts afterwards: a worker thread can never use a
closed client."""

import threading

from app.datalayer_client import DataLayerError


class ClientHolder:
    def __init__(self):
        self._client = None
        self._lock = threading.Lock()
        self._listeners = []

    def add_listener(self, callback):
        """callback() after a new client was attached (runs in the Data Layer thread: return quickly)."""
        self._listeners.append(callback)

    def attach(self, client):
        """on_client callback of DataLayerService."""
        with self._lock:
            self._client = client
        if client is not None:
            for callback in self._listeners:
                callback()

    def connected(self):
        return self._client is not None

    def _call(self, name, *args):
        with self._lock:
            if self._client is None:
                raise DataLayerError("CLIENT_NOT_CONNECTED", "Data Layer not connected")
            return getattr(self._client, name)(*args)

    def browse(self, address):
        return self._call("browse", address)

    def browse_many(self, addresses):
        return self._call("browse_many", addresses)

    def metadata(self, address):
        return self._call("metadata", address)
