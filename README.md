# ctrlX app build context kit (for Claude Code)

A curated, version-pinned context package for developing **Python snaps for ctrlX OS 4.6**
with Claude Code. Each app gets a web UI integrated in the ctrlX UI, ctrlX Data Layer nodes,
and a settings JSON in ctrlX app data.

## What's inside

| Path | Purpose |
|---|---|
| `CLAUDE.md` | Always-loaded rules for Claude Code (baseline, hard rules, definition of done, commands) |
| `.claude/skills/` | `/new-ctrlx-app`, `/ctrlx-check`, `/add-datalayer-node`, `/add-app-setting`, `/build-and-deploy`, `/ctrlx-release`, `/package-app`, `/record-gotcha` |
| `.claude/agents/ctrlx-reviewer.md` | independent review subagent before hand-over |
| `.claude/settings.json` | permissions (checks, tests, builds, UI checks, read-only device commands and installs allowed - also with `--device NAME`; Data Layer writes ask; reference read-only) + a hook that re-checks an app after edits to its snapcraft/manifest/validation files |
| `docs/ctrlx/` | curated rules (start at `docs/ctrlx/README.md`), `decisions.md` (what was decided and why), `gotchas.md` (grows over time; read through its topic index), verbatim SDK 4.6.0 docs in `upstream-sdk-4.6.0/` |
| `templates/python-webapp/` | known-good template app (web UI with three roles, settings drawer, help/tutorial and home screen widget + Data Layer provider with every PLC type + Data Layer client + app-data settings, dev-only UI feedback overlay on the `run-local.sh` page, 67 unit tests, fake Data Layer, UI scenario for `tools/ui_check.py`) |
| `tools/` | `kit_init.py` (setup check of the machine, once after loading the kit), `check.sh` / `ctrlx_check.py` (ctrlX compliance checker, 40+ rules, schema validation), `new_app.py`, `ctrlx.py` (install/read nodes/call app APIs/logs/ssh on a test device from `devices.toml`), `ui_check.py` + `setup-ui-test.sh` (web UI in headless Chromium with screenshots, locally or on a device), `ui-feedback/overlay.js` (dev-only: Alt+click an element on the `run-local.sh` page, leave a note; skill `/ui-feedback` fixes the notes), `dev_proxy.py` (dev-only: several apps' `run-local.sh` servers behind one forwarded port, by path like the ctrlX reverse proxy), `pdf_check.py` (generated PDFs → PNG), `foss_from_prime.py` |
| `reference/` | read-only: Python Data Layer API source 3.6.0, SDK 4.6.0 Python samples, ctrlX REST OpenAPI specs, example apps with notes |
| `apps/` | your apps go here |

## Setup (once)

1. **Where Claude Code runs:** inside the ctrlX **App Build Environment** VM (ctrlX WORKS) or another
   Ubuntu 24.04 machine, so it can run snapcraft, the tests and the checker itself. Windows-native
   Claude Code can edit files and run the tests, but cannot build snaps.
2. Put this folder into a **git repository** and clone it into the build environment. Keep LF line
   endings (`.gitattributes` is included; on Windows also `git config --global core.autocrlf input`).
   Windows doesn't keep Linux executable bits: run `bash tools/fix-permissions.sh` once in the
   build environment (it also converts stray CRLF) and commit with the `git add --chmod=+x` it prints.
3. In the build environment follow `docs/ctrlx/build-deploy-test.md` §0 (SDK 4.6.0, snapcraft 8.x,
   ctrlx-datalayer apt repo, `python3-yaml python3-jsonschema squashfs-tools`).
4. Optional: `cp kit.example.toml kit.toml` and put your author, URL and (if you want one) the company part of
   snap names in it - `tools/new_app.py` then needs only `--name <app> --title "..."`. New apps get the MIT license
   (`license` there or `--license` for another).
5. Verify: `python3 tools/kit_init.py` checks the whole machine once (~1 min) and lists every component as OK,
   MISSING (required) or OPTIONAL (missing, needed only for the feature it names), each with its fix and the apt
   packages in one `sudo apt-get install` line → `RESULT: READY`. Then
   `tools/check.sh templates/python-webapp --pre-build` → `RESULT: OK`
   and `python3 -m unittest discover -s tools/tests` → OK.
   Optional, so Claude can check web UIs in a real browser and look at screenshots: `tools/setup-ui-test.sh`
   (no root; prints one `sudo apt-get install` line for missing libraries/fonts, ~42 MB), then
   `python3 tools/ui_check.py templates/python-webapp` → `UI CHECK: OK`.
6. First real build: `cd templates/python-webapp && ./build-snap-amd64.sh`, install it on the
   COREvirtual (`tools/ctrlx.py install …`), click through. Whatever breaks → `docs/ctrlx/gotchas.md`.
   This one-time shakedown validates the parts of the kit that could not be tested without a device
   (listed under "Unverified assumptions" in gotchas.md).

## Status (2026-12-23)

Test devices: amd64 tests move to a real amd64 CORE (X7, added 2026-11-04) when one is available (`docs/ctrlx/build-deploy-test.md` §3);
on the X7 only `ctrlx-barcode-reader` is tested so far (0.2.0, its `KNOWN-ISSUES.md` 22 and 24).

Verified on ctrlX OS 4.6 - a ctrlX COREvirtual (amd64) and a real ctrlX CORE (arm64):
* 2026-12-11, second build VM (Ubuntu 24.04 in VirtualBox, ~1 min per clean snap build, gotchas #134): all seven apps
  (ADS Connector 0.3.1, AMR Fleet 1.3.1, Barcode Reader 0.5.1, Core Connector 0.5.1, Network Scanner 0.4.1, Simple HMI
  0.3.1, System Analyzer 0.5.1; kit.js Esc fix, gotchas #133) built clean for amd64 + arm64 and installed on the X7 and
  the X3: state, heartbeat, app data, Logbook and `ui_check --device` (admin + kit-view) OK on both (each app's
  KNOWN-ISSUES). UI tests behind the Bosch proxy (#131), new apps without a url (`new_app.py`).
  Since 2026-12-12 System Analyzer **0.5.2** on both (system-level CSV export fixed, its KNOWN-ISSUES 29)
* 2026-12-23: no Logbook errors for pages closed while they load (template and all eight apps, gotchas #139): ADS Connector 0.3.2,
  AMR Fleet 1.3.3, Barcode Reader 0.5.3, Core Connector 0.5.3, Network Scanner 0.4.3, Shape Detector 0.3.2, Simple HMI 0.3.2,
  System Analyzer 0.5.4 (AMR Fleet, Core Connector, Network Scanner and System Analyzer also with the longer connection
  queue, #102) - built clean for amd64 + arm64 and installed on the
  X7 and the X3 the same evening (Barcode Reader only on the X3; the X7 keeps 0.5.1, user's choice): state, heartbeat, settings, Logbook and
  `ui_check --device` (admin + kit-view) OK. Before it a 6-hour continuous test of the Shape Detector 0.3.1 on both: no error (its KNOWN-ISSUES 20).
  2026-12-28/29: Shape Detector **0.4.0** (hatched and narrow parts, its KNOWN-ISSUES 23-27), then **0.5.0**, 2026-12-30 **0.5.2**, **0.6.0** and **1.0.0** (first release, one `.app`) on the X7 and the X3
  (several examples and views per pattern, tested with the live camera on the X7, its KNOWN-ISSUES 28-36; names on / off and one pattern's matches on the image, 38; 1.0.0: 39)
* template: build, install (`tools/ctrlx.py install --service`), Data Layer, reverse proxy + scopes,
  app data save/load with configurations, restart and reboot (`docs/ctrlx/gotchas.md` #21–#38)
* one `.app` with both architectures installs on both devices (#49)
* UI checks in headless Chromium (`tools/ui_check.py`), locally and on the COREvirtual (#52)
* UI feedback notes on the `run-local.sh` page (2026-11-09, template and the five apps): overlay tested in headless
  Chromium (Alt+click, pick mode, parent, pins, delete, a table the app re-renders; on each app's page: a note on the
  title and on a topbar button, the app doesn't react); the user left two notes on the template from their own browser
  through the VM's port forward and `/ui-feedback` handled them (2026-11-08 evening CST; test changes, reverted);
  the user checks a new or changed UI there before a snap is built (`docs/ctrlx/build-deploy-test.md` §1)
* several apps' dev pages through one forwarded port, `tools/dev_proxy.py` (2026-11-15): the five apps with
  `--login` behind one port, logged in to each in headless Chromium, *Log out* in one keeps the others' logins
  (self-test `tools/tests/test_dev_proxy.py`)
* apps built with the kit, their versions and what they verified: `apps/README.md`
* template `templates/python-webapp` 0.9.0 (2026-12-01): the Data Layer leak fix `frees_request` (~70 B per read of
  an app's node, gotchas #127, from ctrlx-ads-connector) and `Kit.setupSortable`; clean amd64 + arm64 snaps on the X7,
  X3 and COREvirtual (3-7 B per read instead of 72, writes OK). The fix is in every app since 2026-12-01: AMR Fleet
  1.2.1, Barcode Reader 0.4.1, Core Connector 0.4.1, Network Scanner 0.3.1, System Analyzer 0.3.1, Simple HMI 0.2.2
  (ADS Connector since 0.2.1) - each measured on the X7, X3 and COREvirtual (their KNOWN-ISSUES).
  0.8.0 (2026-11-15): the user button with Log out, the top bar divider (the
  user's UI note) and the anonymous view (setting `access.anonymousView`) for every app - tested locally (unit tests,
  `ui_check` admin + reader); clean amd64 + arm64 snaps built (2026-11-15), installed on all three devices 2026-12-01
  without a test, replaced there by 0.9.0 the same day.
  0.7.0 (2026-11-14): login screen, Log out, 401 → login and support for an
  app's anonymous view in kit.js, `/public/v1` → 404, `run-local.sh --login` - from ctrlx-amr-fleet 1.1.0 (tested
  there on the X7 and X3 and by the user through IXON); the template itself unit- and UI-tested locally,
  amd64 snap built, not installed.
  0.6.0 (2026-11-12): the kit hooks from moving the five apps onto kit.js; arm64 on
  the real CORE X3 (roles through the API, `ui_check --device x3` as the three test users), amd64 built, not installed.
  0.5.0 (2026-11-10, COREvirtual only - the real COREs were not reachable): info
  tooltips, Styling colors + light/dark mode, switches for true/false, pages as tabs, About dialog, MIT license
  (`new_app.py` default); roles checked through the reverse proxy with the COREvirtual's new test users.
  0.4.0 (2026-11-08): node types for every PLC variable type (each node takes only
  its own type, no conversions), `DataLayerClient` (from core-connector) - both verified on the X3; test users per role
  (`tools/ctrlx.py test-users`, on the X3) and `ui_check.py --device --role`; RAM 35 MB part by part (gotchas #112).
  0.3.0 (2026-11-07): PLC commands with Execute / Busy / Done / Error (`PlcCommand`),
  `Commands` binding, no ERROR log line while the Data Layer is expected to be missing; 0.2.0 (2026-11-07, from a review of the five apps: what several apps built
  separately is now in the template - roles view / operate / configure, shared UI parts `www/kit.js` + `kit.css`
  with settings drawer and help menu + tutorial, home screen widget, download/upload helpers, JSON nodes; its
  CHANGELOG; roles on the X3 with real ctrlX users since 0.4.0); 0.1.8: first-start retry while app data is not writable, listen backlog 64;
  0.1.7: settings validator hook, `minItems`/`itemPattern`
* CPU/RAM of apps on a device: the System Analyzer is the instrument (`docs/ctrlx/build-deploy-test.md` §5)
* generated PDFs are checked like UI screenshots: `tools/pdf_check.py` (PDFium renders the pages to PNG)
* network access of a strict snap with the `network` plug, mapped for `ctrlx-network-scanner` (gotchas #61-#65)
* `/proc` access of a strict snap with `system-observe` (connected by the ctrlX installer, gotchas #67), mapped for
  `ctrlx-system-analyzer` (cost per sample: #68; real CORE layout, cgroup v2, no PSI, clock: #73-#75)
* Data Layer browsing/writing of other devices through remotes (JSON forms, bulk requests, stuck sessions) and
  Key Value Database nodes via `kvd/nodes.json`, mapped for `ctrlx-core-connector` (gotchas #77-#84);
  uninstalling an app keeps its app data (#85);
  a ctrlX OS 3.6 core without `system/info` host name/uptime (#86);
  a KVD collection's empty value (#87)
* native code in snaps: C-extension wheels and Ubuntu packages for arm64 built on the amd64 VM (parts `wheels` and
  `debs`, gotchas #99), numpy >= 2.4 not importable on the COREvirtual's CPU (#98), a GigE Vision camera through
  Aravis + PyGObject in a strict snap (control channel, stream, packet pacing on the CORE, #93, #100, #101), mapped
  for `ctrlx-barcode-reader`

Open items:
* `ctrlx-barcode-reader`: real codes tested with one Code 128 label only (other symbologies: simulated); software trigger of the STC-MCS500POE does not work with Aravis 0.8.30 (#100); RAM ~100 MB (accepted for this
  app); its fossinfo is generated by a throwaway script - a kit tool for wheel/deb license files would be a new
  tool (ask first)
* from `ctrlx-amr-fleet`, in the template since 2026-11-09: settings rule `format: "color"` (single colors) and the page
  colors (settings `style`), with info tooltips and light/dark mode; color lists stay AMR Fleet's own. Since 2026-11-11
  all five apps run on kit.js / kit.css with the three roles (user's request 2026-11-10, reversing 2026-11-07): built
  for amd64 + arm64; AMR Fleet 0.6.0 tested on the COREvirtual, the other four not installed yet (no device access)
* still unverified parts of the kit: gotchas.md → "Unverified assumptions"
* `ctrlx-system-analyzer`: multi-hour leak test 2026-11-14 (2-3 MB/h synthetic leaks, up to 5.3 h, SD card on the X3) -
  multi-day ranges and a real app's leak are still untested (its KNOWN-ISSUES)
* `ctrlx-network-scanner`: the whitelist/blacklist semantics (rating only) and the three default profiles are
  first versions - adjust after real use; IPv4 only; no ICMP/SYN scans possible in a strict snap (gotchas #61)
* `ctrlx-amr-fleet`: map units (mm) and the fleet JSON format were chosen without a real PLC/fleet
  manager - confirm when one is connected; performance (its README): with 200 AMRs the browser spends
  most time drawing AMRs + labels and rasterizing (0.3.1 fixed the list's share); per-value nodes cost
  ~0.24 ms per write on a CORE (gotchas #90) - a PLC write test (instead of REST from the build VM) is open;
  0.5.0 (map drop-down + upload) runs on the COREvirtual only - the 208 x 356 m map is not measured on a real CORE
* The kit.js of template 0.8.0 (login screen, the user button with Log out, 401 -> login, the top bar divider; from
  ctrlx-amr-fleet 1.1.0 and the user's UI note) and the anonymous view (setting `access.anonymousView`, everything a
  view user sees) are in all five apps since 2026-11-15: AMR Fleet 1.2.0 (its own server side since 1.1.0), Barcode
  Reader 0.4.0, Core Connector 0.4.0, Network Scanner 0.3.0 and System Analyzer 0.3.0 (the template's: `_public`,
  `_require`) - tested locally only (unit tests, `ui_check` admin + reader); the user's UI check OK (2026-11-15).
  AMR Fleet 1.2.0 tested on the X7 and X3 (2026-11-15). The template and the four others: built and installed on the
  X7, X3 and COREvirtual 2026-12-01 (with the leak fix: template 0.9.0, Barcode Reader 0.4.1, Core Connector 0.4.1,
  Network Scanner 0.3.1, System Analyzer 0.3.1) - status, Data Layer, Logbook and the leak fix checked there; their
  login screen, user button and anonymous view are still tested locally only (not through a device's reverse proxy
  or IXON)

History: git log, the CHANGELOGs, `docs/ctrlx/gotchas.md`. Decisions and their reasons: `docs/ctrlx/decisions.md`.

## Typical use

```
claude
> /new-ctrlx-app an app that reads 4 analog values from a Modbus TCP device and shows them in a trend
  (Claude starts the dev page; check the UI in your browser, Alt+click elements to leave notes)
> /ui-feedback                      # until the UI is OK - the snap build waits for that
> /build-and-deploy apps/ctrlx-acme-modbus amd64
> use the ctrlx-reviewer agent on apps/ctrlx-acme-modbus
```

## Maintaining the kit

* After each project: keep `docs/ctrlx/gotchas.md` current; turn repeat problems into checker rules
  (`tools/ctrlx_check.py` + `tools/tests/`; new tools and rules only after asking - CLAUDE.md "Custom tools: ask first"); update "Status" above and `apps/README.md`; new kit-wide
  decisions go to `docs/ctrlx/decisions.md`.
* New ctrlX OS / SDK version: `docs/ctrlx/sources.md` → "Refreshing".
* Snapshot date of all sources: 2026-10-15 (SDK tag 4.6.0).

## License

MIT (`LICENSE`) for the kit's own files: rules, docs, tools, the template. Each app under `apps/` has its own
`LICENSE` (MIT so far); `tools/new_app.py` gives a new app MIT unless `kit.toml` `license` or `--license` names another.
Third-party material keeps its own license: `reference/` (ctrlX AUTOMATION SDK samples and Data Layer API source,
ctrlX REST API descriptions, the example apps with their `LICENSE` files; origins in `docs/ctrlx/sources.md`) and
`docs/ctrlx/upstream-sdk-4.6.0/` (verbatim SDK documentation). Libraries an app ships are listed in its
`configs/package-assets/<snap>.fossinfo.json`.
