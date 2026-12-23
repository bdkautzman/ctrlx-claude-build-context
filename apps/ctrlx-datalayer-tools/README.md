# Data Layer Tools (`ctrlx-datalayer-tools`)

Adds two things to the **Data Layer page of the ctrlX web interface** (`/automationcore/datalayer`), ctrlX OS 4.6:

* **Search nodes**: a field in the page's toolbar. Finds every node whose address contains all typed words; arrow keys
  and Enter or a click open the node in the page, without loading it again.
* **New node**: creates a variable or folder in the Key Value Database app (`rexroth-kvd`). The button is
  hidden while that app is not installed, disabled or not running.

The app has no page and no menu entry of its own (user's request 2026-12-23).

## How it works

* The manifest's `uiExtensions.header` makes the ctrlX UI load `www/header.js` into every page of its shell. The script
  does nothing outside the Data Layer page and for users without a role of this app.
* It puts its controls into the toolbar (`dl-command-bar .filler`). This is not an official interface: when an update
  changes that toolbar, or it is too narrow, a search icon in the page header opens the same controls in a panel.
* A node is opened through the page's own "Navigate to address" dialog (the pen), filled in by the script and kept
  invisible. If that fails, the page is loaded with `?nodepath=`.
* `src/app/node_index.py` browses all addresses in the background (after each start, every 10 min, on request) and
  keeps them in memory. It uses the **app's** rights: users may see names of nodes they can't open. Not searched by
  default: `devices/remotes` (setting `index.exclude`).
* `src/app/kvd.py` adds an entry to KVD's `nodes.json` (from ctrlx-core-connector). **KVD restarts for each new node: all
  KVD nodes are unavailable for about a second.** If KVD runs is checked at the start (Logbook) and each time the
  Data Layer page opens. The app does not delete nodes (Core Connector does).

| Role | Scope | May |
|---|---|---|
| View | `ctrlx-datalayer-tools.web.all.r` | search |
| Operate | `ctrlx-datalayer-tools.web.operate.x` | + refresh the index |
| Configure | `ctrlx-datalayer-tools.web.all.rw` | + create nodes, settings |

Settings (`settings.json` in the app data; edit it in **Manage app data**, changes are taken over while the app runs):

| Setting | Default | What |
|---|---|---|
| `index.refreshMinutes` | 10 | browse the Data Layer again every ... minutes; 0: only after a start and on request |
| `index.maxNodes` | 50000 | the index stops here (about 0.3 MB per 1000 nodes) |
| `index.exclude` | `devices/remotes` | branches that are not searched |
| `general.logLevel`, `general.heartbeatIntervalMs` | INFO, 1000 | |

Data Layer nodes under `ctrlx-datalayer-tools/`: `status/...`, `settings/active`, `index/node-count` and the PLC command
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
| `src/app/kvd.py`, `src/app/dltypes.py` | new KVD nodes (from ctrlx-core-connector) |
| `src/app/web_server.py` | HTTP routes (`header.js` + `/api/v1/...`) with their roles (`auth.require(headers, role)`) |
| `src/app/auth.py` | roles view / operate / configure from the token's scopes |
| `src/app/settings_store.py` | load/validate/persist/watch settings in app data |
| `src/app/appdata_commands.py` | Solutions save/load phases |
| `www/header.js` | search and New node in the ctrlX Data Layer page (plain JS, no CDN) - the only web file |
| `validation/` | slot/plug, unix socket, port descriptions (Bosch app validation) |
| `tests/` | unit tests incl. a fake `ctrlxdatalayer`; `ui_scenario.py` for `tools/ui_check.py` |

## Develop

```bash
python3 -m unittest discover -s tests -t .     # tests, any PC
./run-local.sh                                  # the API on http://127.0.0.1:8080/ctrlx-datalayer-tools/api/v1/
python3 ../../tools/ui_check.py . --role operator   # header.js on a stand-in page, as an operator (reader, writer)
../../tools/check.sh .                          # ctrlX compliance checks
./build-snap-amd64.sh                           # snap for amd64: CORE X5/X7, COREvirtual (incremental)
./build-snap-arm64.sh                           # snap for arm64: CORE X2/X3
./build-snap-amd64.sh --clean                   # full clean build (hand-over / release)
../../tools/ctrlx.py install ./*_amd64.snap --service   # install on the default test device (needs SERVICE state)
```

## On the device

* Open: **Settings → Data Layer**; the controls are in the toolbar, or behind the search icon in the page header.
* Settings file: `Settings → Manage app data → ctrlx-datalayer-tools/settings.json`.
* Data Layer: `Settings → Data Layer → ctrlx-datalayer-tools/`.
* Logs: Diagnostics → Logbook, filter on the app (`snap.ctrlx-datalayer-tools.service`).
