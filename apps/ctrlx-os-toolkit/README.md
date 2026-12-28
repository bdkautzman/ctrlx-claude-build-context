# ctrlX OS Toolkit (`ctrlx-os-toolkit`)

Adds controls to three pages of the ctrlX web interface, ctrlX OS 4.6. Started as a copy of `ctrlx-datalayer-tools` 1.0.0 and
replaces it: with both installed, the Data Layer page shows the controls of the older app only.

**Logbook** (Diagnostics > Logbook, tab History, with and without "Developer view"):

* **Search entries**: finds the entries that contain all typed words in any column (titles, description, codes, source,
  developer information, user; not level and date). `"two words"` in quotes: exactly this text. Starts with Enter or when
  the user leaves the field. All entries are searched, together with the page's own column filters. The field shows "Filtered: <number>".
* **Compact view**: one text line per entry, each field in a column of its own (Main text, Detailed text, Dynamic text,
  Entity, Origin, Unit, ...). A click on an entry (or Enter) opens it with all its fields, several can be open. The page's eye
  icon shows and hides these columns, remembered in the browser. The view itself is switched in the page's settings dialog
  (gear) for all users of the device, by users with the configure permission.
* **Filters of the compact view**: each separated column has its own funnel. An entry must match all filtered columns and the
  search field. `login | logout`: one of the two. The ✕ in the search field clears everything. The filters end when the
  user leaves the page. A filter of the page that was set before stays active, with its own blue funnel beside the column.

**Data Layer** (`/automationcore/datalayer`):

* **Search nodes**: a field in the page's toolbar. Finds every node whose address contains all typed words; arrow keys
  and Enter or a click open the node in the page, without loading it again.
* **New node**: creates a variable or folder in the Key Value Database app (`rexroth-kvd`). The button is
  hidden while that app is not installed, disabled or not running.

**Storage** (Settings > Storage, `/storage/storage`):

* **Average write rate** and written data on the card of each USB stick and SD card, with a level: low, medium or high.
  Average since the device was switched on, or since the medium was plugged in if that was later. Nothing is stored: a
  restart of the device starts at 0.
* **Gear** in the page's header (configure role): unit (kB, MB, GB per second, minute, hour, day) and the limits of the levels.

**Toolkit** (Settings > System > Toolkit, configure role; user's request 2026-12-28): a page in the look of Network Discovery with
a row per feature: switch, description, and a gear for the Logbook (compact view) and Storage (write rate) settings. A page
that is already open follows when it is opened again.

## How it works

* The manifest's `uiExtensions.header` makes the ctrlX UI load `www/header.js` into every page of its shell. The script
  does nothing on other pages and for users without a role of this app. `datalayer.js`, `logbook.js`, `storage.js`: the pages. Which
  features are on is asked when a page opens.
* The tile comes from the manifest (`menus.settings`, category `1_system`, target `embedded`): the ctrlX UI shows `www/index.html` in a
  frame of its shell. The page takes over the UI's fonts and icons from the frame's parent; `header.js` adds the "Settings >
  Toolkit" that the UI leaves out for app pages.
* Logbook search: the page lets the ctrlX Logbook API do its filtering. While a search is active, `logbook.js` adds the
  words to the page's requests (`search` parameter) and presses its Refresh. Without a search nothing is changed. The app's
  own service is not involved, and users see only what the Logbook shows them anyway.
* It puts its controls into the toolbar (`dl-command-bar .filler`). This is not an official interface: when an update
  changes that toolbar, or it is too narrow, a search icon in the page header opens the same controls in a panel.
* A node is opened through the page's own "Navigate to address" dialog (the pen), filled in by the script and kept
  invisible. If that fails, the page is loaded with `?nodepath=`.
* `src/app/node_index.py` browses all addresses in the background (after each start, every 10 min, on request) and
  keeps them in memory. It uses the **app's** rights: users may see names of nodes they can't open. Not searched by
  default: `devices/remotes` (setting `dataLayer.index.exclude`).
* `src/app/kvd.py` adds an entry to KVD's `nodes.json` (from ctrlx-core-connector). **KVD restarts for each new node: all
  KVD nodes are unavailable for about a second.** If KVD runs is checked at the start (Logbook) and each time the
  Data Layer page opens. The app does not delete nodes (Core Connector does).

* `src/app/storage_writes.py` reads the kernel's counters of written sectors per partition (`/proc/diskstats`, plug
  `system-observe`) every 10 s and when the page asks. 1 MB = 1024 kB, as on the Storage page.

| Role | Scope | May |
|---|---|---|
| View | `ctrlx-os-toolkit.web.all.r` | search nodes and Logbook, open entries and choose columns in the compact view, see write rates |
| Operate | `ctrlx-os-toolkit.web.operate.x` | + refresh the index |
| Configure | `ctrlx-os-toolkit.web.all.rw` | + create nodes, settings, compact view on/off, gear on the Storage page, the Toolkit page |

Settings (`settings.json` in the app data; the switches are on the Toolkit page, the rest: edit it in **Manage app data**, changes are taken over while
the app runs; an open page follows when it is opened again). Each feature has its own part with `enabled`:

| Setting | Default | What |
|---|---|---|
| `dataLayer.enabled` | true | node search and New node; off: no index either |
| `logbook.enabled` | true | Logbook search and compact view |
| `logbook.compact` | false | the compact view is on |
| `logbook.hiddenColumns` | origin, file, function, line | columns the compact view hides until a user selects others. Names: pos, level, date, code, detailedCode, mainText, detailedText, dynamicText, entity, origin, unit, file, function, line, userId, actions |
| `storage.enabled` | true | write rates and the gear on the Storage page |
| `storage.size`, `storage.per` | MB, hour | unit of the rate: kB, MB, GB per second, minute, hour, day |
| `storage.mediumFrom`, `storage.highFrom` | 100, 1000 | limits of the levels, in that unit |
| `dataLayer.index.refreshMinutes` | 10 | browse the Data Layer again every ... minutes; 0: only after a start and on request |
| `dataLayer.index.maxNodes` | 50000 | the index stops here (about 0.3 MB per 1000 nodes) |
| `dataLayer.index.exclude` | `devices/remotes` | branches that are not searched |
| `general.logLevel`, `general.heartbeatIntervalMs` | INFO, 1000 | |

Data Layer nodes under `ctrlx-os-toolkit/`: `status/...`, `settings/active`, `index/node-count` and the PLC command
`commands/refresh-index` (Execute / Busy / Done / Error).

## Layout

| Path | What |
|---|---|
| `snap/snapcraft.yaml` | snap definition (name, version, plugs/slots, parts `app` + `files`) |
| `src/pyproject.toml`, `src/app/` | the Python package - the only folder the snap's Python part builds (fast incremental builds) |
| `wrapper/run.sh` | start script of the daemon (`bin/run.sh` in the snap) |
| `configs/package-assets/<snap>.package-manifest.json` | ctrlX integration: proxy, header extension, scopes, app-data commands |
| `configs/package-assets/<snap>.fossinfo.json` | open source components shipped in the snap |
| `LICENSE` | MIT (new apps: `tools/new_app.py` writes the year and author; `--license` for another) |
| `KNOWN-ISSUES.md` | working document: problems, workarounds, caveats, what is not tested on a device, diagnostics (keep current) |
| `defaults/settings.json` | default settings = structure + types of `settings.json` |
| `src/app/settings_rules.py` | value rules for settings (enum/min/max/labels) |
| `src/app/datalayer_nodes.py` | **the nodes this app provides** (`build_node_specs`) |
| `src/app/datalayer_service.py` | ctrlxdatalayer provider glue (reconnects automatically); `on_client` for a client |
| `src/app/datalayer_client.py` | `DataLayerClient`: read / write / browse / metadata of other nodes (PLC variables) |
| `src/app/client_holder.py` | the one Data Layer client for index and KVD; never used after it is closed |
| `src/app/node_index.py` | search index |
| `src/app/storage_writes.py` | written data of the storage media |
| `src/app/kvd.py`, `src/app/dltypes.py` | new KVD nodes (from ctrlx-core-connector) |
| `src/app/web_server.py` | HTTP routes (`header.js` + `/api/v1/...`) with their roles (`auth.require(headers, role)`) |
| `src/app/auth.py` | roles view / operate / configure from the token's scopes |
| `src/app/settings_store.py` | load/validate/persist/watch settings in app data |
| `src/app/appdata_commands.py` | Solutions save/load phases |
| `www/header.js`, `common.js`, `datalayer.js`, `logbook.js`, `compact.js`, `filters.js`, `storage.js` | the controls in the ctrlX pages (plain JS, no CDN) |
| `validation/` | slot/plug, unix socket, port descriptions (Bosch app validation) |
| `tests/` | unit tests incl. a fake `ctrlxdatalayer`; `ui_scenario.py` for `tools/ui_check.py` |

## Develop

```bash
python3 -m unittest discover -s tests -t .     # tests, any PC
./run-local.sh                                  # the API on http://127.0.0.1:8080/ctrlx-os-toolkit/api/v1/
python3 ../../tools/ui_check.py . --role operator   # header.js on a stand-in page, as an operator (reader, writer)
../../tools/check.sh .                          # ctrlX compliance checks
./build-snap-amd64.sh                           # snap for amd64: CORE X5/X7, COREvirtual (incremental)
./build-snap-arm64.sh                           # snap for arm64: CORE X2/X3
./build-snap-amd64.sh --clean                   # full clean build (hand-over / release)
../../tools/ctrlx.py install ./*_amd64.snap --service   # install on the default test device (needs SERVICE state)
```

## On the device

* Open: **Settings → Data Layer**; the controls are in the toolbar, or behind the search icon in the page header.
* Settings file: `Settings → Manage app data → ctrlx-os-toolkit/settings.json`.
* Data Layer: `Settings → Data Layer → ctrlx-os-toolkit/`.
* Logs: Diagnostics → Logbook, filter on the app (`snap.ctrlx-os-toolkit.service`).
