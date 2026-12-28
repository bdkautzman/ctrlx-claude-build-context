# Changelog

Versions follow semantic versioning and must match `version:` in `snap/snapcraft.yaml`.

## 1.0.0

- First release, one `.app` for amd64 and arm64. No functional change since 0.4.1.

## 0.4.1

- Toolkit page: without the State column and the help icon at Enabled.

## 0.4.0

- New tile **Toolkit** in Settings > System. Its page lists the features (Data Layer tools, Logbook tools, Storage write rate) with
  state, description, a switch to enable or disable each one, and the settings of the Logbook and Storage features. For users
  with the configure permission.
- API: `PUT /features`.

## 0.3.0

- Logbook, compact view: one text line per entry. Description, Source, Code and Developer information are separated into
  columns of their own (e.g. Main text, Detailed text, Dynamic text), date and time are in one line. The eye icon shows and
  hides these columns (remembered in the browser). A click on an entry opens it below its line with all its fields.
- Each of the separated columns has its own filter (funnel in its header) in place of the page's filter for the whole group, with
  and without Developer view. All filters and the search field work together; `a | b` finds one of several texts; Entity,
  Origin and Unit offer the values of the Logbook.
- "Downloads filtered data" works when only the search or these filters are active.
- The compact view is a setting of the app now (settings.json, `logbook.compact`): the same for all users of the device,
  switched by users with the configure permission. `logbook.hiddenColumns`: the columns hidden by default.

## 0.2.0

- Logbook search: starts only with Enter or when the user leaves the field, no longer while typing.
- Storage page: average write rate and written data of USB sticks and SD cards on their cards, with a level (low, medium,
  high); unit and limits behind a new gear in the page's header. New interface `system-observe` (read-only).
- settings.json: one part per feature (`dataLayer`, `logbook`, `storage`), each with `enabled`. Files of 0.1.0 are converted.

## 0.1.0

- Started as a copy of ctrlx-datalayer-tools 1.0.0: node search and New node on the Data Layer page.
- Logbook, tab History: a search over all entries and columns, and a compact view (switch in the page's settings dialog,
  remembered in the browser). With and without the page's Developer view.
- On the Data Layer page the controls stay away while ctrlx-datalayer-tools shows the same ones.
