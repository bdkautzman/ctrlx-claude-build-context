# Upstream issue: ctrlxdatalayer - every read of a Python provider node leaks a native Variant

Kit context (not part of the issue text): found 2026-11-25 in ctrlx-ads-connector 0.2.0 on the X7, gotchas #121;
worked around with `frees_request()` in the template's `src/app/datalayer_service.py`. **Status: not reported yet**
(the user reports it - where: the ctrlX SDK issue tracker on GitHub, `boschrexroth/ctrlx-automation-sdk`, or the ctrlX
community forum). When it is reported, put the link here; when a fixed release exists, see "Removing the workaround"
at the end.

Everything between the two lines below is the issue text (Markdown, ready to paste).

---

**Title:** ctrlxdatalayer (Python): every read of a provider node leaks a native Variant (`VariantRef(None)` in `ProviderNode`)

### Summary

In a Python app that provides Data Layer nodes with `ctrlxdatalayer.provider_node.ProviderNode`, every read of such a
node by any client leaks about 70 bytes of native memory. An app whose node is read regularly grows without bound:
with one node read about 10 times a second (an HMI polling it), our app grew **4.4 MB/h** on a ctrlX CORE X7
(anon memory 18.6 → 39.6 MB in 5 hours), so it passes the App Guide's 75 MB in about a day. `tracemalloc` shows
nothing because the memory is allocated in `libcomm_datalayer`, not by Python.

### Versions

* ctrlx-datalayer (PyPI) **3.5.0**; the same code in **3.6.0** (`provider_node.py` line 207, `variant.py` lines
  148-157 and 892-914)
* libcomm_datalayer 3.5.2 (`ctrlx-datalayer` .deb from SDK 4.6.0), Python 3.12, base core24
* ctrlX OS 4.6 on ctrlX CORE X7 (amd64) and X3 (arm64); reproduced on Ubuntu 24.04 amd64 without a CORE (script below)
* The Python provider samples of SDK 4.6.0 (`datalayer.provider`, `datalayer.provider.sub`,
  `datalayer.provider.all-data`) have the same leak: none of them closes `data` in `on_read`.

### Cause

`ProviderNode.__create_function_data()` wraps the request data of every on_create / on_read / on_write call:

```python
data = VariantRef(c_data)          # provider_node.py, 3.6.0 line 207
```

A read request has no data, so `c_data` is NULL and ctypes passes `None`. `VariantRef.__init__` calls
`Variant.__init__(None)`, which then **creates a new native Variant**:

```python
if c_variant is None:
    self._variant = ctrlxdatalayer.clib.libcomm_datalayer.DLR_variantCreate()   # variant.py line 153-154
```

`VariantRef.__del__` and `VariantRef.__exit__` do nothing, so this Variant is never deleted (`DLR_variantDelete`):
one leaked Variant per read. Writes are not affected, because they always carry data, so `VariantRef` only refers to
the caller's Variant.

The async client callback in `client.py` (line 126) already guards against NULL (`if c_data is None: cb(..., None,
...)`); the provider side lacks that guard.

### Reproduction (no CORE needed)

Broker, provider and client in one process. Needs the `ctrlx-datalayer` .deb (libcomm_datalayer) and
`pip install ctrlx-datalayer==3.5.0 ctrlx-fbs`.

```python
"""ctrlxdatalayer: every read of a Python provider node leaks a native Variant (VariantRef(None)).
    python3 repro.py            -> RssAnon grows ~66 bytes per read
    python3 repro.py --close    -> the same with data.close() in on_read: no growth"""
import sys
import time

import ctrlxdatalayer
from comm.datalayer import NodeClass
from ctrlxdatalayer.metadata_utils import MetadataBuilder
from ctrlxdatalayer.provider_node import ProviderNode, ProviderNodeCallbacks
from ctrlxdatalayer.variant import Result, Variant

CLOSE = "--close" in sys.argv
READS = 10000


def rss_anon_kb():
    with open("/proc/self/status") as f:
        return next(int(line.split()[1]) for line in f if line.startswith("RssAnon"))


meta = MetadataBuilder.create_metadata("value", "", "", "", NodeClass.NodeClass.Variable, read_allowed=True,
                                       write_allowed=False, create_allowed=False, delete_allowed=False,
                                       browse_allowed=True, type_path="types/datalayer/int16")


def on_read(userdata, address, data, cb):
    with Variant() as value:
        value.set_int16(7)
        cb(Result.OK, value)
    if CLOSE:
        data.close()          # frees the Variant that VariantRef(None) created


def unsupported(userdata, address, *args):
    args[-1](Result.UNSUPPORTED, None)


def on_metadata(userdata, address, cb):
    cb(Result.OK, meta)


system = ctrlxdatalayer.system.System("")
system.start(True)                                  # local broker
provider = system.factory().create_provider("ipc://")
provider.start()
node = ProviderNode(ProviderNodeCallbacks(unsupported, unsupported, unsupported, on_read, unsupported, on_metadata))
provider.register_node("leak-test/value", node)
client = system.factory().create_client("ipc://")
time.sleep(1)

for _ in range(500):                                # warm-up
    client.read_sync("leak-test/value")[1].close()
before = rss_anon_kb()
for _ in range(READS):
    result, value = client.read_sync("leak-test/value")
    value.close()
after = rss_anon_kb()
print("data.close() in on_read: {} - {} reads ({}): RssAnon {:+d} KB = {:.0f} bytes per read".format(
    CLOSE, READS, result, after - before, (after - before) * 1024 / READS), flush=True)
```

Output (Ubuntu 24.04 amd64, ctrlxdatalayer 3.5.0, libcomm_datalayer 3.5.2):

```
data.close() in on_read: False - 10000 reads (Result.OK): RssAnon +644 KB = 66 bytes per read
data.close() in on_read: True - 10000 reads (Result.OK): RssAnon +20 KB = 2 bytes per read
```

To narrow it down we tried the same setup with other variants:

| Setup (10 000 reads each) | Bytes per read |
|---|---|
| Python provider node (`ProviderNode`), any answer: a value, an error (`cb(Result.FAILED, None)`), with or without metadata | 66 |
| The same with `data.close()` in `on_read` | 2-3 |
| Provider node made with ctypes directly (`DLR_providerNodeCreate`, no `VariantRef`) | 1-3 |
| Provider node in C against the same libcomm_datalayer | 1 |
| Client reads of a node that the broker answers itself | 1 |

On the devices (ctrlX OS 4.6, our app with the workaround): REST reads of the app's node grew 0-4 bytes per read
(before: ~100), and the app stayed flat for 12 minutes at the same HMI read rate (before: +4.4 MB/h).

### Suggested fix

Either guard like the client does, without passing `None` to callbacks that use `data`:

```python
# provider_node.py, __create_function_data()._func
if c_data is None:
    with Variant() as data:                 # owned: deleted after the callback
        func(c_userdata, address, data, cb)
else:
    func(c_userdata, address, VariantRef(c_data), cb)
```

(tested: with this change in a copy of 3.5.0 the script above, without `--close`, gives 2 bytes per read), or let
`VariantRef` delete what it created itself (remember in `__init__` whether `c_variant` was None, and call
`Variant.close()` in `__del__` / `__exit__` only then).

### Workaround for apps

Close the request data after on_create / on_read / on_write. For a `VariantRef` of real request data `close()` does
nothing (it is created as closed), so this is safe for all three:

```python
def frees_request(callback):
    def call(userdata, address, data, cb):
        try:
            callback(userdata, address, data, cb)
        finally:
            if data is not None:
                data.close()
    return call

ProviderNodeCallbacks(frees_request(on_create), on_remove, on_browse,
                      frees_request(on_read), frees_request(on_write), on_metadata)
```

---

## Removing the workaround (kit)

When a ctrlx-datalayer release fixes this:
1. Run the script above (`repro.py`, without `--close`) against that release: about 1-3 bytes per read = fixed.
2. Raising the pin (`ctrlx-datalayer<=3.6`, `platform-baseline.md`) needs the user's OK (CLAUDE.md "Pinned baseline").
3. Then remove `frees_request` from `templates/python-webapp/src/app/datalayer_service.py` (and from every app that
   has it), keep the fake `VariantRef` in `tests/fakes/` only if the fixed release still hands over a `VariantRef`, and
   adjust `test_request_data_freed` / `test_freed_when_the_callback_raises`. Note it in gotchas #121 and the template
   CHANGELOG.
