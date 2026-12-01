# AMR Fleet View (`ctrlx-amr-fleet`)

ctrlX OS 4.6 app (snap, `core24`, Python) that shows **autonomous mobile robots (AMRs) live on a map
of the site**. A PLC or fleet manager writes the position and heading of every AMR to the Data Layer -
the whole fleet as one JSON string, one JSON string per AMR, or one node per value and AMR; the web UI
draws them on the map with pan, zoom and a lock that follows one AMR.

**Known issues, caveats, measurements and what is not tested yet: [KNOWN-ISSUES.md](KNOWN-ISSUES.md)** (working document - keep it current).

## Feeding the AMRs: input mode (setting `fleet.input`)

| `fleet.input` | Data Layer nodes (writable) | One write is |
|---|---|---|
| `fleet-json` (default) | `ctrlx-amr-fleet/fleet/amrs` (string) | the whole fleet as JSON |
| `amr-json` | `ctrlx-amr-fleet/fleet/amr/<id>` (string), one per AMR of the AMR list | one AMR as JSON |
| `amr-fields` | `ctrlx-amr-fleet/fleet/amr/<id>/x`, `y`, `rotation`, `battery` (float64), `name`, `state` (string), `info` (string: a JSON object) | one value of one AMR |

Chosen in the settings (Fleet → Input), stored in the app data with the other settings.

### One node for the whole fleet (`fleet-json`): `ctrlx-amr-fleet/fleet/amrs`

Write the **whole fleet** as one JSON string, as often as positions change (e.g. every 100–500 ms):

```json
{"amrs": [
  {"id": "AMR-01", "x": 1250.0, "y": 30480.0, "rotation": 90.0},
  {"id": "AMR-02", "x": 4800.0, "y": 27310.5, "rotation": 182.5, "name": "Tugger", "state": "driving", "battery": 74}
]}
```

| Field | | Meaning |
|---|---|---|
| `id` | required | string or integer, unique, 1–64 characters |
| `x`, `y` | required | position in **map units** (the coordinates of the map file; default mm) |
| `rotation` | required | heading, **counter-clockwise from the +x axis**, in degrees (or radians: setting `fleet.rotationUnit`) |
| `name`, `state` | optional | strings ≤ 64 characters, shown in the list and on the map label |
| `battery` | optional | 0–100 (%), shown as a small gauge in the list |
| `info` | optional | object with up to 16 more fields for the detail view, e.g. `{"task": "T-4711", "load": "pallet", "errors": 0}`: keys 1–32 characters, values string (≤ 64), number or boolean |

The app adds `speed` (map units per second, smoothed) from the change of position between updates.

* A bare array `[{...}, ...]` works too. Other keys are ignored; `null` = not set.
* An AMR that is missing from the next write disappears from the view.
* **Invalid writes are rejected as a whole** (Data Layer result `DL_INVALID_VALUE`); the previous fleet
  stays on screen and the reason, e.g. `amrs[2].rotation: missing`, is in `fleet/last-error` and in the
  UI's AMR list. Max. 1000 AMRs, 1 MiB.
* Values are kept in memory only (no disk writes, safe for cyclic PLC writes). After an app restart the
  fleet is empty until the next write.
* Test from the build VM (kit root; the value argument is JSON, so the fleet JSON goes in as a JSON string):
  `tools/ctrlx.py dl-write ctrlx-amr-fleet/fleet/amrs '"[{\"id\":\"A1\",\"x\":1000,\"y\":30000,\"rotation\":90}]"' --type string`,
  or the web API `PUT /ctrlx-amr-fleet/api/v1/values/fleet/amrs` with `{"value": "<fleet json>"}`.

### Per-AMR nodes (`amr-json`, `amr-fields`)

The nodes exist for the AMRs of the **AMR list**: `amr-list.txt` in the app's app data folder (saved and
loaded with ctrlX configurations), created with AMR-01 … AMR-04 (the simulation's ids). In the settings
(Fleet → AMR list) ids are added and removed one by one, or a list file is uploaded (and downloaded);
*Save* stores the list together with the settings. File format: one id per line, `#` starts a comment,
in a CSV line only the first field counts; ids are 1–64 characters `A-Z a-z 0-9 _ -`, unique, at most
1000. An edit of the file in *Manage app data* is picked up within 2 s.

```
ctrlx-amr-fleet/fleet/amr/AMR-01 = {"x": 1250, "y": 30480, "rotation": 90, "state": "driving"}   (amr-json)
ctrlx-amr-fleet/fleet/amr/AMR-01/x = 1250.0                                                     (amr-fields)
```

* An AMR appears once it has `x`, `y` and `rotation`; the JSON of `amr-json` has the fields of the table
  above without `id` (an `id` must match the node). Number nodes take any number type (a PLC's REAL or
  INT works). An empty string clears `name`, `state` or `info`.
* All writes are merged: when the writes pause for 20 ms (a PLC writes the values of a cycle together),
  at the latest 200 ms after the first one, the AMRs of the list go to the view as one update (in list
  order) - an AMR is not shown with a new `x` and the old `y`.
* An invalid write is rejected (`DL_INVALID_VALUE`, wrong type `DL_TYPE_MISMATCH`, an id that is not in
  the list `DL_INVALID_ADDRESS`); the reason is in `fleet/last-error`, `fleet/rejected` counts it.
* `fleet/amrs` is read-only in these modes (`DL_PERMISSION_DENIED`) and shows the merged fleet as JSON.
  Reads of the per-AMR nodes return the current values (also of simulated AMRs).
* An AMR removed from the list disappears; switching the mode starts with an empty fleet.
* Inside the app one wildcard provider node serves `fleet/amr/**` (registered only in these modes), so the
  AMR list can change at runtime without registering a node per AMR and value (200 AMRs = 1400 nodes).
* **Cost**: every node write costs the app ~0.25 ms CPU on a ctrlX CORE (~0.05 ms on a COREvirtual), mostly in
  the Data Layer library's callback path - see "Input modes" under Performance. For big fleets use one JSON
  node; write `name`, `state`, `battery`, `info` only when they change.

### Other nodes (read-only)

`fleet/count`, `fleet/updates` (accepted updates), `fleet/rejected`, `fleet/last-error`, `map/info`
(active map as JSON), plus the template's `status/version`, `status/state`, `status/heartbeat`,
`settings/active`.

## The map

The environment is an **occupancy map file**: one occupied cell per line, `x<TAB>y` (also `;`, `,` or
spaces; decimal commas with tab/`;`; header lines and extra columns are ignored), in the same
coordinates as the AMRs. Each point is the centre of a cell; the cell size is detected automatically
(greatest common divisor, here 20) or set with `map.resolution`.

* Bundled: `defaults/maps/HMI_Map.txt` (10.4 m × 17.8 m if the units are mm, 520 × 890 cells, 17,015 points).
* Own maps: in the settings, **Map file** is a drop-down of the `.txt` maps in the app's app data folder
  (with their size) and the bundled maps. **Upload map…** stores a file there at once and selects it;
  *Save* shows it. The name is cleaned (A-Z a-z 0-9 `.` `_` `-`, other characters become `_`), it must
  end with `.txt`, at most 64 MB, and the start of the file must contain map points; replacing a file asks
  first. Files put there with *Settings → Manage app data → ctrlx-amr-fleet/* show up too. App data comes
  before the bundled maps (a file with a bundled map's name is used instead), and the maps are saved and
  loaded with ctrlX configurations.
* The file is checked every 2 s and reloaded when it changes; the open pages pick up the new map on
  their own. A file that breaks keeps the last good version on screen (with the error shown).
* Large maps: the server cuts the map into 256 × 256 PNG tiles per zoom level (level 0 = one pixel per
  cell, each level halves), so the browser only loads what is visible. Limit: 100 million cells
  (e.g. 10,000 × 10,000); choose a larger `map.resolution` for bigger areas.

## Web UI

Open from the ctrlX sidebar or overview (**AMR Fleet View**). Opened any other way - an IXON web view, a bookmark,
`https://<core>/ctrlx-amr-fleet/` typed in - the page shows its login or the anonymous view ("Remote access" below).

| Action | Mouse / touch | Keys |
|---|---|---|
| Pan | drag (one finger) | arrow keys |
| Zoom | wheel, pinch, double-click on empty map, +/− buttons | `+` `-` |
| Whole map | fit button | `F` / `0` |
| North up | compass button | `N` |
| Details of an AMR | click its tile in the list (again: closes), or click the AMR on the map | |
| Show an AMR on the map | crosshair button on its tile (the only thing in the list that moves the map); its outline pulses for 2 s, bigger when zoomed out | |
| **Lock to an AMR** | lock button on its tile, or double-click the AMR on the map (again: unlocks) | `Esc` unlocks |
| Path of an AMR | path button on its tile (again: hides it); several at once | |
| Overview | minimap (bottom right): click/drag to move the view | |
| Help | `?` button (top right): the app's GitHub page, **Tutorial**, **About** (name, version, author, license, AI note), **Log out** (with a login) | in the tutorial: `←` `→`, `Esc` |
| Light / dark page | moon / sun button in the top bar (remembered per browser; the first time it follows the system) | |

* **Lock (follow)**: the AMR stays in the centre and the map moves around it. With *Rotate map with AMR*
  (on by default) the map also turns, so the AMR always points up and appears completely stationary.
  Zooming keeps the lock; dragging the map ends it.
* Positions are fetched every `display.refreshIntervalMs` (250 ms) and **interpolated** between
  updates, so motion is smooth even with slower writers. The status pill shows `live` or `no update for
  N s` (greyed AMRs) after `fleet.staleAfterMs`.
* Labels are placed where they cover neither another label nor an AMR; a label without room is left
  out (the list still has it). The selected and the locked AMR always show theirs.
* **Paths**: the app keeps the driven path of every AMR for `fleet.pathHistoryMinutes` (5 min; in memory,
  one point per 0.25 m, at most 200,000 points for all AMRs together - with many AMRs the paths get
  shorter; a jump of more than 5 m at > 15 m/s, e.g. a relocalization, starts a path anew). The path
  button draws it up to the AMR in a darker shade of the AMR's color; switched-on paths are remembered
  per browser. `0` minutes: no paths, no buttons.
* **Tutorial** (help menu): a card at the bottom of the map steps through the controls - map, list,
  details, focus, lock, path, zoom/view, names/overview, overview map, status, settings (only for users
  who may change them), help. The control of each step pulses while it is shown; the AMR steps use an example AMR that
  pulses on the map, and *Show me* does the step's action. Everything stays usable while it is open.
* Labels, minimap and the AMR list can be switched off (remembered per browser).
* **Roles** (0.6.0; the kit's view < operate < configure): **view** (`ctrlx-amr-fleet.web.all.r`) sees the map,
  the list and the details; **operate** (`.web.operate.x`) may also write the app's writable Data Layer values
  through the web API; **configure** (`.web.all.rw`, and the ctrlX admin) also changes the settings, uploads maps
  and edits the AMR list. Without configure there is no Settings button, `#settings` does nothing, and the
  settings, map and AMR-list APIs answer 403.
* **Settings** open in a drawer from the right (*Settings* in the top bar); help texts are behind the ⓘ next to
  each label, true/false settings are switches, *Save* stores and closes the drawer. The AMR list (per-AMR input
  modes) is one line with *Edit…*, which opens a dialog to add, remove, upload or download ids.
* Phone/HMI width (≤ 600 px): one-row top bar, smaller minimap, the list floats over the map.
* AMR size on the map: `fleet.amrLengthM` × `fleet.amrWidthM`; zoomed out they keep their shape at a
  minimum length of 16 px.
* The AMR list writes only what changed and leaves tiles outside its visible part alone - with 200
  AMRs rewriting every tile per update cost the browser more than the map (0.3.1).

## Settings (app data, `settings.json`)

| Setting | Default | |
|---|---|---|
| `map.file` | `HMI_Map.txt` | map file, chosen in a drop-down of the app data and bundled maps (app data first); *Upload map…* adds one |
| `map.resolution` | `0` | cell size in map units, 0 = automatic |
| `map.unitsPerMeter` | `1000` | map units per meter (1000 = mm): scale bar, AMR size, simulation speed |
| `fleet.input` | `fleet-json` | how the AMRs reach the app: `fleet-json`, `amr-json`, `amr-fields` (see above); AMR list: `amr-list.txt` |
| `fleet.rotationUnit` | `deg` | `deg` or `rad` |
| `fleet.staleAfterMs` | `5000` | grey out the AMRs when the data is older |
| `fleet.amrLengthM` / `amrWidthM` | `1.0` / `0.7` | AMR footprint in m |
| `fleet.pathHistoryMinutes` | `5` | how long the app keeps each AMR's path (0..60, 0 = no paths) |
| `display.refreshIntervalMs` | `250` | how often the page fetches positions |
| `simulation.enabled` | `false` | built-in demo fleet (no PLC needed) |
| `simulation.amrCount` / `speedMps` | `4` / `0.8` | up to 200 AMRs (performance tests) |
| `style.accent` / `panel` / `text` | `#007bc0` / `#ffffff` / `#1f2328` | base colors of the page; page background, lines and secondary text are derived (a dark palette works) |
| `style.panelDark` / `textDark` | `#1c2128` / `#e6e8eb` | panels and text while the page is in dark mode (moon/sun button) |
| `style.mapBackground` / `mapFloor` / `mapWalls` / `mapGrid` | `#dde2e8` / `#ffffff` / `#333d4a` / `#e9ecef` | map colors (walls are drawn into the tiles by the server) |
| `style.staleAmr`, `style.amrColors` | `#9aa3ad`, 10 colors | AMRs without current data; the colors AMRs get (by id, the same in the widget) |
| `access.anonymousView` | `false` | **Allow anonymous view access**: anyone who reaches the Core's web server (plant network, IXON users) sees the map and the fleet without logging in - view only ("Remote access" below); takes effect at once |

**Styling** in the settings: every color has a color picker and a hex field (`#rrggbb`); changes show
at once as a preview, *Save* keeps them for everyone (app data), *Revert* or closing drops them,
*Default colors* fills in the defaults.

**Simulation** (for demos and tests): the app moves AMRs between random goals (within 25 m) through the
free space of the map (coarse grid, walls kept at a distance, stray lidar points ignored, A* paths, at
most 4 new paths per 200 ms step) and writes them to `fleet/amrs` every 200 ms - same path and
validation as a PLC write. While it runs it overwrites
external writes; switching it off clears the fleet once.

## Remote access (IXON etc.) - 1.1.0

The ctrlX menu opens the app with the user's login token in the URL (`/ctrlx-amr-fleet/?token=...`). A remote access
portal's web view (IXON) or a bookmark opens `https://<core>/ctrlx-amr-fleet/` itself - without a token. 1.0.0 then
only said "Session expired or no token - please reopen this app from the ctrlX menu". Since 1.1.0 the page:

1. takes a token from the URL, else the one this browser tab kept, else the ctrlX UI's own login on the same site
   (`sessionStorage["idm_token"]`, as the widget does);
2. without one asks `GET /ctrlx-amr-fleet/public/v1/status`: with **Allow anonymous view access** on, it shows the map
   and the fleet **view only, without login** ("View only" in the top bar; the **user button** next to the help button
   logs in); with it off (the default) it shows its **login screen**;
3. the login screen takes a ctrlX user and password and gets a token from the Core's identity manager on the same
   site (`POST /identity-manager/api/v2/auth/token`, which IXON forwards with the rest of the Core's site). The page
   keeps only the token (sessionStorage, this tab), never the password. A wrong password says so; a user with none of
   the app's three permissions gets "This user has no permission for AMR Fleet View";
4. a token that expires (identity manager setting `tokenValidity`, 8 h on the X3) brings the login back ("Session
   expired - please log in again"); the **user button** (between light/dark and help) shows who is logged in and has
   **Log out** (since 1.2.0; before in the help menu), which forgets the token (it ends the identity manager session
   the login screen started; the ctrlX UI's own login stays).

**Security.** The anonymous view gives everyone who can reach the Core's web server - the plant network, every IXON
user with access to that web view - the map, the AMR list and their positions, without a password. It shows nothing
else: no settings, no writes, no Data Layer values, no map files. It is off by default; only the configure role
switches it. Technically: the public routes are below `/ctrlx-amr-fleet/public/v1`, **not** below the `restricted`
`/ctrlx-amr-fleet/api` of the manifest, so the reverse proxy checks no token there - and the app (which reads scopes
without checking signatures, trusting the proxy) never reads a token on them: they always answer as the view role, or
404 while the setting is off. The login posts the password to the same site the page came from - through IXON the
same way the ctrlX UI's own login does.

Unchanged: the ctrlX menu link, the home screen widget, the roles and scopes, the `/api/v1` routes.

Tested on the X7 and X3 from the LAN (2026-11-13/14) and by the user through a real IXON web view, also with a user
without the app's permissions (2026-11-14). The login screen, Log out and the token handling are the kit's
(`templates/python-webapp` 0.7.0); the anonymous view is this app's.

## Web API (`/ctrlx-amr-fleet/api/v1`, token required)

`GET` / `PUT /amr-list` (the AMR list; `PUT` with `{"ids": [...]}` or an uploaded file's `{"text": "..."}`,
configure) · `GET /maps` (map files for the drop-down: `maps` = name, source, size, modified; `active`,
`maxBytes`, `canUpload`; configure) · `PUT /maps/<name>[?replace=1]` (body = the map file, stored in the
app data; 409 when it exists without `replace=1`, 413 above 64 MB, 400 for a name or content that is not a
map; configure) · `GET /fleet[?since=<revision>]` (AMRs + status; only the status when nothing changed since that
revision) · `GET /fleet/path?id=<id>` (driven path of one AMR: `points` = `[x, y, age in s]`, oldest
first; 404 for an unknown id) · `GET /view-config` (colors, units, AMR size, refresh, path history - all
the view needs, also for read-only users) · `GET /map` (active map: file, source, error, cell size, extent, tile levels) ·
`GET /map/tiles/<map id>/<level>/<x>/<y>.png[?color=rrggbb]` (tile; the map id is a content hash, so
tiles are cacheable) · plus the template routes (`/status` with `role`, `canOperate`, `canConfigure`, `style`
and `about`; `/settings`, `/values`, app-data save/load). The settings routes need configure
(`ctrlx-amr-fleet.web.all.rw`); `GET /values` lists the nodes for view, without `settings/active` below
configure; `PUT /values/<node>` needs operate; everything else reads with view (`.web.all.r`). The Data Layer node `settings/active` itself is
governed by the Data Layer permissions of the ctrlX user, not by this app.

**Public, read-only (`/ctrlx-amr-fleet/public/v1`, no token; 1.1.0):** `GET /status`, `/view-config`,
`/fleet[?since=]`, `/fleet/path?id=`, `/map`, `/map/tiles/<map id>/<level>/<x>/<y>.png` - the same answers as the view
role gets on `/api/v1`; `/status` says `"role": "view"`, `"canOperate": false`, `"canConfigure": false`,
`"anonymous": true`. Only while `access.anonymousView` is on (read on every request); off, and for every other path or
method, they answer 404. An `Authorization` header is ignored there. `/api/v1/status` answers `"anonymous": false`.

## Home screen widget

The app brings a widget for the ctrlX home screen. ctrlX OS puts it on the home screen of every user
who may see it right after the install; otherwise **Home → edit (pencil) → add widget → "AMR Fleet"**
(category AMR). It lists the AMRs with name, state and battery, shows whether the data is live, and *Open* starts
the full view in a new tab. It needs one of the app's three scopes (others don't see it in the catalog).

* Manifest `uiExtensions.dashboard`: `src` `/ctrlx-amr-fleet/widgets.js`, `tag`
  `ctrlx-amr-fleet-widget`, catalog image `/ctrlx-amr-fleet/widget.svg`, size 4×3 (3×2 … 8×8).
* `www/widgets.js` is a plain Web Component with Shadow DOM. It runs inside the ctrlX UI (same origin),
  so it calls `/ctrlx-amr-fleet/api/v1/fleet` with the ctrlX UI's login token from
  `sessionStorage["idm_token"]` (that is where the ctrlX UI and the Bosch widgets keep it, ctrlX OS 4.6).
  Polls every 2 s while visible; AMR colors from `/view-config`.

## Performance (measured 2026-10-23/24, 0.2.2 → 0.2.4)

`scripts/perf_test.py --device NAME --map MAP` (map from `scripts/make_large_map.py`: 103 x 177 m,
5153 x 8853 cells, 184k points); simulation at 5 updates/s; browser = headless Chromium in the emulated
build VM, so browser numbers only compare versions and AMR counts. 0.2.3/0.2.4 brought: map load in
the background, tile levels prepared after loading, fixed 200 ms simulation rhythm, cached map layer
in the browser, smaller AMR markers when zoomed out.

| | COREvirtual (x86, 4 cores) | real ctrlX CORE (ARM, 2 cores) |
|---|---|---|
| Settings save that switches to the big map | 0.84 s → 0.09 s | 5.0 s → 0.11 s |
| Map ready (in the background since 0.2.3) | 0.8 s → 1.2 s incl. all tile levels | 5.0 s → 6.8 s incl. all tile levels |
| First tile of a zoom level | 0.15 s → 0.06-0.08 s | 0.9-1.2 s → 0.07 s |
| Updates/s reached (target 5), 10 / 50 / 200 AMRs | 4.94 / 4.89 / 4.71 → 4.99 / 5.02 / 4.96 | 4.87 / 4.57 / 3.63 → 5.01 / 4.72 / 4.81 |
| App CPU, 10 / 50 / 200 AMRs (% of a core) | 0.6 / 2.0 / 5.9 → 0.5 / 1.7 / 5.8 | 1.7 / 8.8 / 25 → 1.8 / 12 / 37 |
| Memory (RSS) | 57-58 → 60 MB | 49-51 → 62-63 MB (0.2.5 lowers the load peaks, not re-measured) |
| Browser fps overview, 10 / 50 / 200 AMRs | 5.9 / 6.0 / 3.1 → 9.3 / 6.2 / 4.2 | 9.7 / 7.4 / 3.0 → 9.9 / 6.6 / 4.1 |
| Browser fps locked onto an AMR | 3.9 / 3.6 / 2.8 → 3.1 / 3.6 / 1.6 | 4.1 / 3.8 / 2.9 → 4.4 / 3.6 / 2.4 |
| `/fleet` at 200 AMRs | 37 KB, ~80 ms round trip | 37 KB, ~90-100 ms |

**Real CORE with 0.3.0** (2026-10-24, includes the 0.2.5 memory fix and the path history at 5 min):
memory 55-58 MB during the test (0.2.4: 62-63 MB; 0.2.2: 49-51 MB), peak 60 MB (0.2.4: 82 MB), 37 MB
after a start with the bundled map; big map ready 4.9 s in the background (loaded 2.6 s + all tile
levels 2.1 s; 0.2.4: 2.9 s + 3.7 s). App CPU and updates/s as with 0.2.4 (10 / 50 / 200 AMRs: 2.1 / 10 /
40 % of a core, 4.97 / 4.96 / 4.81 updates/s) - the path recording is within the noise. Browser at 200
AMRs: 2.5-2.7 fps in the overview (0.2.4 the day before: 4.1) - the A/B test below shows it was the
VM's speed, not 0.3.0.

**Browser A/B, 0.3.1** (`scripts/browser_ab.py`, 2026-10-24: one local app with the big map and 200
simulated AMRs, the three page versions in turns, medians of 3 rounds; the local simulation shares the
VM, so all fps are low):

| page | overview fps | locked fps | layout ms/s (overview / locked) | style ms/s |
|---|---|---|---|---|
| 0.2.4 | 2.9 | 2.3 | 193 / 136 | 34 / 30 |
| 0.3.0 | 2.7 | 2.2 | 178 / 127 | 34 / 31 |
| 0.3.1 | **3.2** | **3.0** | **18 / 18** | **5 / 10** |

The AMR list rewrote all 200 tiles with every update since 0.1 (0.3.0 did not make it worse); 0.3.1
writes only changes and skips off-screen tiles: layout and style work down ~90 %, +10-35 % frames. What
is left is drawing 200 AMRs with labels (JavaScript ~350 ms/s, a bit more since AMRs keep their full
shape) and software rasterizing in the GPU-less VM - a PC browser has far more room. Locked fps depend on
whether the followed AMR moves (a parked one lets the map layer be reused: one run had 14 fps).

More CPU on the CORE mostly means more simulation steps (5 instead of 3.6 per second at 200 AMRs);
per step it is about the same to ~30 % more (single 20 s samples). At 200 AMRs 78 % of the work per
update is the simulation itself, 17 % reading/checking the fleet JSON and 5 % the `/fleet` answer -
with a real PLC/fleet manager instead of the simulation expect ~5 % of a CORE core at 200 AMRs.
Locked onto an AMR at 200 AMRs the browser did not get faster: the map moves every frame (no cached
layer), and the page now gets 5 instead of 3.6-4.7 updates/s, each rewriting all 200 rows of the AMR
list (not yet measured separately).

### Input modes (measured 2026-11-01, 0.4.0)

`scripts/perf_test.py --device NAME --inputs fleet-json,amr-json,amr-fields`: the build VM writes a moving
fleet through the device's REST bulk API 5 times per second (simulation off) - one node for the whole
fleet, one JSON node per AMR, or x, y, rotation, battery, state per AMR. App CPU in % of one core:

| real ctrlX CORE (ARM, 2 cores) | 10 AMRs | 50 AMRs | 200 AMRs |
|---|---|---|---|
| whole fleet as JSON (5 writes/s) | 1.1 % | 2.5 % | 7.2 % |
| JSON per AMR (5 writes/s per AMR) | 2.6 % | 9.2 % | 31.6 % - reached 4.5 of 5 updates/s |
| node per value (25 writes/s per AMR) | 6.6 % | 29.2 % | 50.8 % - reached 2.1 of 5 updates/s |

| COREvirtual (x86, 4 cores) | 10 AMRs | 50 AMRs | 200 AMRs |
|---|---|---|---|
| whole fleet as JSON | 0.7 % | 0.8 % | 1.6 % |
| JSON per AMR | 1.5 % | 2.6 % | 6.9 % |
| node per value | 1.9 % | 5.8 % | 22.1 % at 4349 writes/s (4.35 of 5 updates/s) |

* A node write costs the app ~0.24 ms on the CORE, ~0.05 ms on the COREvirtual; the app's own Python code
  is ~0.03 ms of it (build VM benchmark), the rest is the Data Layer library's callback path. Memory stays
  flat (CORE 36-37 MB, COREvirtual 55-57 MB); no failed or rejected writes; one fleet update per write cycle.
* With 200 AMRs per value the device could not take 5000 writes/s (whole device 31 % of 2 cores, the
  REST server's work included - a PLC writes over IPC without it, the app's cost stays).
* Rule of thumb for a CORE: up to ~1000 node writes per second (e.g. 50 AMRs x 4 values x 5/s); beyond
  that one JSON node.

### A 4x larger map (measured 2026-11-02, 0.5.0, COREvirtual)

A realistic warehouse of 208 x 356 m (dock doors on both short sides, 35 selective rack rows with 57 m aisles,
27 VNA rows with 91 m aisles, block storage, pick and packing area, offices; generated once, not part of the
app) with **40 mm cells**: 5191 x 8893 cells - the same 46 million cells as the 103 x 177 m map with 20 mm
cells, so the same tile pyramid (7 levels) - and 477k points (8.7 MB). Uploaded with *Upload map…* through
the reverse proxy in 7.3 s (from the build VM). Load 0.65-0.7 s, tile levels 0.4-0.5 s, simulation grid
(433 x 742 cells) 0.4 s later. App memory after a start with this map 60.6 MB (peak 62.7 MB) against
52.4 MB with the 103 x 177 m map. For still larger areas use coarser cells (`map.resolution` or the
file's coordinates): the limit is 100 million cells.

## Develop

```bash
python3 -m unittest discover -s tests -t .     # tests, any PC (fake Data Layer)
./run-local.sh                                  # http://127.0.0.1:8080/ctrlx-amr-fleet/ - switch on the simulation in Settings
#   there: Alt+click an element -> note in .dev/feedback.json; skill /ui-feedback fixes the notes (dev only)
APP_DEV_HTTP_HOST=0.0.0.0 ./run-local.sh        # the same, reachable through the VM's port forwarding
./run-local.sh --login                          # like an IXON web view: login screen / anonymous view; dev users
#   kit-admin, kit-configure, kit-operate, kit-view, kit-none (no permission), password = user name (src/app/dev_login.py)
../../tools/check.sh .
./build-snap-amd64.sh && ../../tools/ctrlx.py install ./*_amd64.snap --service
```

UI check in headless Chromium (one-time setup: `../../tools/setup-ui-test.sh`): `tests/ui_scenario.py`
switches on the simulation, then checks and screenshots the detail tile, crosshair and lock (heading-up,
drag ends it), the styling preview (Revert and closing drop it) and the widget on its own page. As a
reader and as operator it checks that there are no settings (button, `#settings`, API 403). As a reader it also opens
the page without a token, like an IXON web view: login screen (wrong password, no permission, login), a 401 bringing
the login back, the anonymous view with *Log in* / *Log out*, and switching it off while viewing (the identity manager
is simulated in the browser). `--device` opens the installed app through the reverse proxy and changes nothing there.

```bash
python3 ../../tools/ui_check.py . --narrow          # admin; screenshots in .ui-check/ - look at them
python3 ../../tools/ui_check.py . --role reader     # view user
python3 ../../tools/ui_check.py . --role operator   # operate user
python3 ../../tools/ui_check.py . --device          # the app on the default device of devices.toml
```

| Path | What |
|---|---|
| `src/app/occupancy_map.py` | map file parser, grid, levels, PNG tiles (pure Python) |
| `src/app/map_source.py` | which map file, reload on change |
| `src/app/fleet.py` | fleet JSON validation, `FleetState` |
| `src/app/simulator.py` | demo fleet: navigation grid, random goals |
| `src/app/datalayer_nodes.py` | nodes; `on_write` may reject a value (fleet JSON) |
| `src/app/web_server.py` | routes incl. `/fleet`, `/map`, `/map/tiles`; the public read-only routes (`_public`) |
| `src/app/dev_login.py` | dev only: stand-in for the identity manager's login (`run-local.sh --login`) |
| `www/kit.js`, `www/kit.css` | the kit's shared UI parts - in this app also the token fallback, login screen, 401 → login, log out |
| `www/app.js` | canvas map view: tiles, interpolation, pan/zoom/pinch, lock, minimap, list + details, styling, settings |
| `www/widgets.js`, `www/widget.svg` | ctrlX home screen widget + its catalog image |
| `tests/ui_scenario.py` | UI scenario for `tools/ui_check.py` |

## License

MIT (`LICENSE`). Open source components shipped in the snap: `configs/package-assets/ctrlx-amr-fleet.fossinfo.json`.
