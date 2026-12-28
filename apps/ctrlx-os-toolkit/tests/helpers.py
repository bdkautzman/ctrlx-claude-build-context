"""Shared by the tests: a Data Layer tree in memory, the services WebServer needs, and example nodes for the tests of
the template's generic parts (this app's own nodes have no writable values)."""

import os

from app.client_holder import ClientHolder
from app.datalayer_client import DataLayerError
from app.datalayer_nodes import NodeSpec, build_node_specs
from app.kvd import KvdService
from app.node_index import NodeIndex


def example_specs(settings, version, commands=None):
    return build_node_specs(settings, version, commands) + [
        NodeSpec("values/label", "string", "hello"),
        NodeSpec("values/setpoint", "float64", 0.0, writable=True, minimum=-1.0e6, maximum=1.0e6),
        NodeSpec("values/enabled", "bool8", True, writable=True),
        NodeSpec("values/limits", "array-of-float32", [0.0, 100.0], writable=True, max_items=8),
    ]


class FakeTree:
    """The calls of DataLayerClient this app uses, on a set of addresses."""

    def __init__(self, *addresses):
        self.addresses, self.fail, self.browsed = set(addresses), None, []

    def children(self, address):
        prefix = address + "/" if address else ""
        return sorted({a[len(prefix):].split("/")[0] for a in self.addresses if a.startswith(prefix)})

    def _check(self):
        if self.fail:
            raise DataLayerError(self.fail)

    def browse(self, address):
        self._check()
        return self.children(address)

    def browse_many(self, addresses):
        self._check()
        self.browsed += addresses
        return [("OK", self.children(a)) for a in addresses]

    def metadata(self, address):
        self._check()
        if address in self.addresses or self.children(address):
            return {"nodeClass": "Folder"}
        raise DataLayerError("INVALID_ADDRESS")


def make_services(store, folder, tree=None):
    """(holder, index, kvd) as main.py wires them, nothing started."""
    holder = ClientHolder()
    if tree is not None:
        holder.attach(tree)
    index = NodeIndex(holder, lambda: store.get()["dataLayer"])
    return holder, index, KvdService(holder, os.path.join(folder, "kvd", "nodes.json"), apply_timeout_s=0.3)
