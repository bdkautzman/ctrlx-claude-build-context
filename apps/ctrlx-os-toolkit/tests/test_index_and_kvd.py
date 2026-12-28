"""Search index, KVD nodes and their routes, against a Data Layer tree in memory (helpers.FakeTree)."""

import json
import logging
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from app import config, kvd
from app.client_holder import ClientHolder
from app.datalayer_client import DataLayerError
from app.datalayer_nodes import CommandError, Commands, NodeRegistry, build_node_specs
from app.kvd import KvdError, KvdService, build_entry
from app.main import Actions
from app.node_index import NodeIndex
from tests.helpers import FakeTree

SETTINGS = {"refreshMinutes": 0, "maxNodes": 1000, "exclude": ["devices/remotes"]}
NODES = ("plc/app/Speed", "plc/app/MaxSpeed", "speed/limits/low", "motion/axs/X/state/speed-act",
         "devices/remotes/other/plc/app/Speed", "devices/local", "types/a")


def make_index(*nodes, **settings):
    holder, tree = ClientHolder(), FakeTree(*nodes)
    holder.attach(tree)
    enabled = settings.pop("enabled", True)
    return NodeIndex(holder, lambda: {"enabled": enabled, "index": dict(SETTINGS, **settings)}), tree, holder


class IndexTest(unittest.TestCase):
    def test_refresh_and_ranking(self):
        index, tree, _ = make_index(*NODES)
        index.refresh()
        self.assertEqual(index.search("SPEED")["items"][:5],
                         ["speed", "plc/app/Speed", "motion/axs/X/state/speed-act", "plc/app/MaxSpeed", "speed/limits"])
        self.assertEqual(index.search("plc speed")["items"], ["plc/app/Speed", "plc/app/MaxSpeed"])
        self.assertEqual(index.search("app/max")["items"], ["plc/app/MaxSpeed"])
        self.assertEqual((index.search("nope"), index.search("  ")), ({"total": 0, "items": []},) * 2)
        status = index.status()
        self.assertTrue(status["ready"] and not status["truncated"] and status["error"] is None)

    def test_excluded_branch_is_not_browsed(self):
        index, tree, _ = make_index(*NODES)
        index.refresh()
        self.assertFalse(any(a.startswith("devices/remotes") for a in tree.browsed))
        self.assertEqual(index.search("devices")["items"], ["devices", "devices/local"])

    def test_limits(self):
        index, _, _ = make_index(*("a/n%d" % i for i in range(50)), maxNodes=20)
        self.assertEqual(index.refresh(), 20)
        self.assertTrue(index.status()["truncated"])
        found = index.search("a/n", 5)
        self.assertEqual((found["total"], len(found["items"])), (19, 5))

    def test_switched_off(self):
        """dataLayer.enabled false: nothing is browsed, the list goes away; true again: indexed again."""
        holder, tree, counts = ClientHolder(), FakeTree("a/b"), []
        settings = {"enabled": False, "index": dict(SETTINGS)}
        index = NodeIndex(holder, lambda: settings, on_updated=counts.append)
        holder.attach(tree)
        with self.assertRaises(DataLayerError):
            index.refresh()
        index.start()
        try:
            for enabled, nodes in ((True, 2), (False, 0)):
                settings["enabled"] = enabled
                index.request_refresh()
                deadline = time.time() + 3
                while (not counts or counts[-1] != nodes) and time.time() < deadline:
                    time.sleep(0.01)
                self.assertEqual((index.status()["nodes"], index.status()["ready"]), (nodes, enabled))
        finally:
            index.stop()
        self.assertEqual(index.search("a")["total"], 0)

    def test_failed_refresh_keeps_the_list(self):
        index, tree, holder = make_index(*NODES)
        index.refresh()
        tree.fail = "TIMEOUT"
        with self.assertRaises(DataLayerError):
            index.refresh()
        holder.attach(None)
        with self.assertRaises(DataLayerError):
            index.refresh()
        self.assertEqual(index.search("limits/low")["total"], 1)
        self.assertEqual((index.status()["error"], index.status()["refreshing"]), ("Data Layer not connected", False))

    def test_added_node_survives_a_running_refresh(self):
        index, tree, _ = make_index("a/b")
        browse_many = tree.browse_many

        def slow(addresses):
            index.add("new/folder/node")
            return browse_many(addresses)
        tree.browse_many = slow
        index.refresh()
        self.assertEqual(index.search("new")["items"], ["new", "new/folder", "new/folder/node"])

    def test_thread_indexes_after_connect(self):
        holder = ClientHolder()
        counts = []
        index = NodeIndex(holder, lambda: {"enabled": True, "index": SETTINGS}, on_updated=counts.append)
        holder.add_listener(index.on_connected)
        index.start()
        try:
            holder.attach(FakeTree("a/b"))
            deadline = time.time() + 3
            while not counts and time.time() < deadline:
                time.sleep(0.01)
            self.assertEqual(counts, [2])
        finally:
            index.stop()
        self.assertFalse(index._thread.is_alive())

    def test_indexes_again_after_the_other_apps_started(self):
        holder, tree, counts = ClientHolder(), FakeTree("a/b"), []
        index = NodeIndex(holder, lambda: {"enabled": True, "index": SETTINGS}, on_updated=counts.append)      # refreshMinutes 0: no interval
        holder.add_listener(index.on_connected)
        with mock.patch("app.node_index.FOLLOW_UPS_S", (0.2, 0.4)):
            index.start()
            try:
                holder.attach(tree)
                time.sleep(0.1)
                tree.addresses.add("late/app/node")
                deadline = time.time() + 3
                while len(counts) < 3 and time.time() < deadline:
                    time.sleep(0.01)
                time.sleep(0.2)
            finally:
                index.stop()
        self.assertEqual(counts, [2, 5, 5])
        self.assertIsNone(index._next_wait())

    def test_detach_waits_for_a_running_call(self):
        """The native client is closed right after attach(None): no call may still use it."""
        holder, tree = ClientHolder(), FakeTree("a")
        inside, leave = threading.Event(), threading.Event()
        tree.browse = lambda _a: (inside.set(), leave.wait(3))
        holder.attach(tree)
        call = threading.Thread(target=holder.browse, args=("",))
        call.start()
        inside.wait(3)
        detach = threading.Thread(target=holder.attach, args=(None,))
        detach.start()
        detach.join(0.1)
        self.assertTrue(detach.is_alive())
        leave.set()
        detach.join(3)
        call.join(3)
        self.assertFalse(detach.is_alive() or holder.connected())

    def test_plc_command(self):
        index, tree, _ = make_index("a/b")
        commands = Commands()
        settings = {"dataLayer": {"enabled": True, "index": SETTINGS}}
        reg = NodeRegistry(config.DATALAYER_ROOT, build_node_specs(settings, "1", commands))
        commands.bind(Actions(index))
        cmd = reg.spec("commands/refresh-index/execute").group
        reg.write("commands/refresh-index/execute", True)
        self.assertTrue(cmd.wait(3))
        self.assertTrue(reg.get("commands/refresh-index/done") and index.status()["ready"])
        reg.write("commands/refresh-index/execute", False)
        tree.fail = "TIMEOUT"
        reg.write("commands/refresh-index/execute", True)
        self.assertTrue(cmd.wait(3))
        self.assertEqual(reg.get("commands/refresh-index/error-text"), "TIMEOUT")
        with self.assertRaises(CommandError):
            Actions(index).refresh_index()


class EntryTest(unittest.TestCase):
    def test_variable_and_folder(self):
        self.assertEqual(build_entry({"address": "/plant/speed/", "type": "int16", "value": "-5", "unit": "mm/s",
                                      "description": " Speed ", "readOnly": True}),
                         {"address": "plant/speed", "type": "int16", "value": -5,
                          "metadata": {"nodeClass": "Variable", "unit": "mm/s", "operations": {"write": False},
                                       "description": "Speed"}})
        self.assertEqual(build_entry({"address": "plant", "nodeClass": "Folder", "type": "int8", "value": "x"}),
                         {"address": "plant", "metadata": {"nodeClass": "Folder"}})

    def test_errors_name_the_fields(self):
        with self.assertRaises(KvdError) as ctx:
            build_entry({"address": "bad name", "type": "int8", "value": "300", "unit": "u" * 40})
        self.assertEqual(sorted(e.split(":")[0] for e in ctx.exception.errors), ["address", "unit", "value"])
        for bad in (None, {"address": "a//b", "type": "int8"}, {"address": "../x", "type": "nope"},
                    {"address": "a", "type": "uint64", "value": str(2 ** 64 - 1)}):   # KVD would exit (gotchas #80)
            with self.assertRaises(KvdError):
                build_entry(bad)


class FakeKvd(FakeTree):
    """KVD: its tree follows nodes.json at each look, unless it misses changes (`missed` saves) or refuses them."""

    def __init__(self, path):
        super().__init__("kvd/db", "existing/var")
        self.path, self.missed, self.refuse, self.saves, self._seen = path, 0, False, 0, None

    def _check(self):
        super()._check()
        stat = os.stat(self.path)
        if (stat.st_ino, stat.st_mtime_ns) != self._seen:
            self._seen = (stat.st_ino, stat.st_mtime_ns)
            self.saves += 1
            if self.saves > 1 + self.missed and not self.refuse:
                with open(self.path) as f:
                    self.addresses |= {n["address"] for n in json.load(f)["nodes"]}


class KvdTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "kvd", "nodes.json")
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as f:
            json.dump({"description": "keep me", "types": [{"address": "types/x"}], "nodes": [{"address": "in/file"}]}, f)
        self.tree, holder = FakeKvd(self.path), ClientHolder()
        holder.attach(self.tree)
        self.holder, self.kvd = holder, KvdService(holder, self.path, apply_timeout_s=0.3)
        self.kvd.status()                      # the file as it is counts as seen

    def file(self):
        with open(self.path) as f:
            return json.load(f)

    def test_add_keeps_the_rest_of_the_file(self):
        self.kvd.add({"address": "my/node", "type": "float32", "value": "1.5"})
        doc = self.file()
        self.assertEqual((doc["description"], doc["types"]), ("keep me", [{"address": "types/x"}]))
        self.assertEqual([n["address"] for n in doc["nodes"]], ["in/file", "my/node"])
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["nodes.json"])

    def test_a_look_that_hangs_during_the_restart_is_repeated(self):
        looks = []

        def look():
            looks.append(1)
            if len(looks) == 1:
                time.sleep(0.4)                                  # longer than the time to wait (0.3 s)
            return len(looks) > 1
        self.assertTrue(self.kvd._wait_for(look))

    def test_missed_change_is_saved_again(self):
        self.tree.missed = 1
        self.kvd.add({"address": "my/node", "type": "int8"})
        self.assertEqual(self.tree.saves, 3)

    def test_refused_entry_is_taken_out(self):
        self.tree.refuse = True
        with self.assertRaises(KvdError) as ctx:
            self.kvd.add({"address": "my/node", "type": "int8"})
        self.assertEqual(ctx.exception.status, 502)
        self.assertEqual([n["address"] for n in self.file()["nodes"]], ["in/file"])

    def test_existing_address(self):
        for address in ("existing/var", "existing", "in/file"):
            with self.assertRaises(KvdError) as ctx:
                self.kvd.add({"address": address, "type": "int8"})
            self.assertEqual(ctx.exception.status, 409)

    def test_check_at_the_start(self):
        def check():
            with self.assertLogs("kvd", "INFO") as logs:
                self.kvd.on_connected()
                for thread in threading.enumerate():
                    if thread.name == "kvd-check":
                        thread.join(3)
                logging.getLogger("kvd").info("end")
            return [r.getMessage() for r in logs.records][:-1]
        self.kvd._found = None                                   # setUp has asked already
        self.assertEqual(check(), ["Key Value Database app: running"])
        self.assertEqual(check(), [])                            # connected again, nothing new
        self.tree.addresses = {kvd.APPS_NODE + "/rexroth-plc"}
        self.assertEqual(check(), ["Key Value Database app: not installed - no New node button"])

    def test_disabled(self):
        self.tree.addresses = {kvd.APPS_NODE + "/rexroth-kvd"}
        self.assertEqual(self.kvd.status(), {"available": False, "installed": True})
        with self.assertRaises(KvdError) as ctx:
            self.kvd.add({"address": "a", "type": "int8"})
        self.assertEqual(ctx.exception.status, 503)

    def test_restarting_is_not_disabled(self):
        self.tree.addresses = {kvd.APPS_NODE + "/rexroth-kvd"}
        self.kvd._apply_timeout_s = 3
        threading.Timer(0.3, self.tree.addresses.add, ("kvd/db",)).start()
        self.assertEqual(self.kvd.status(), {"available": True, "installed": True})

    def test_not_installed(self):
        self.tree.addresses = {"plc/x"}
        self.assertEqual(self.kvd.status(), {"available": False, "installed": False})
        with self.assertRaises(KvdError) as ctx:
            self.kvd.add({"address": "a", "type": "int8"})
        self.assertEqual(ctx.exception.status, 409)
        self.tree.addresses = {kvd.APPS_NODE + "/rexroth-plc"}
        self.assertEqual(self.kvd.status(), {"available": False, "installed": False})
        self.holder.attach(None)
        self.assertEqual(self.kvd.status(), {"available": False, "installed": False})


if __name__ == "__main__":
    unittest.main()
