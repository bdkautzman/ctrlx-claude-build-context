# Changelog

Versions follow semantic versioning and must match `version:` in `snap/snapcraft.yaml`.

## 1.0.0 - 2026-12-23

- First release, as one `.app` for amd64 and arm64. No functional change since 0.2.1.

## 0.2.1

- New node is also hidden when the Key Value Database app is installed but disabled or not running.
- New node: no needless second restart of the Key Value Database when a check hangs during its restart (X3).
- A result opens sooner when the page was still loading (X3: 5 s before). Cancelled searches leave no error in the Logbook.

## 0.2.0

- A search result or a new node opens without loading the page again (through the toolbar's "Navigate to address").
- No page and no menu entries of its own any more, and no anonymous view. Settings stay in `settings.json` (app data);
  `style` and `access` in files of 0.1 are kept, but have no effect.
- New node is hidden when the Key Value Database app is not installed: checked at the start (Logbook) and each time the
  Data Layer page opens. Fixed: creating a node without KVD now says that the app is missing.
- New node dialog without the note about the KVD restart.

## 0.1.1

- The search index is built again 30 s and 2 min after each start: the first one missed the nodes of apps that were
  still starting (X7: 6721 of 23541 nodes for up to 10 min).

## 0.1.0

- Prototype: node search and New node (Key Value Database) in the toolbar of the ctrlX Data Layer page.
