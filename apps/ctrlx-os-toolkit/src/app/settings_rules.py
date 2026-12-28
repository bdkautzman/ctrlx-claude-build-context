"""App-specific constraints for settings.json, beyond "same type as the default".

The defaults file (defaults/settings.json) defines the STRUCTURE and TYPES.
This module adds VALUE rules. Keys are dotted paths into the settings object.

Supported rule keys:
  enum:     list of allowed values
  min/max:  numeric bounds (inclusive)
  minLength/maxLength: string length bounds
  pattern:  regular expression the whole string must match
  secret:   true -> value is masked in every API response / Data Layer node; a masked value
            sent back by the UI means "keep the stored value"
  label:    human readable label for the web UI (optional)
  help:     help text for the web UI (optional)
  hidden:   true -> not shown in the web UI (value is preserved)
  items:    for arrays of objects: {"template": {...}, "rules": {field: rule}} - every element
            is normalized against the template (types, missing keys) and checked with the rules
  maxItems/minItems: maximum/minimum array length
  itemPattern: arrays of strings - regular expression every element must match
  wide:     true -> the field takes the whole row of the settings form (long texts, long drop-down entries)
  unique:   field name that must be unique within an array of objects (also used to match
            elements when restoring secrets)
  Example with items, unique, secret, pattern, maxItems: apps/ctrlx-core-connector/src/app/settings_rules.py
  ("cores", the connections to other ctrlX COREs).

This app has no settings page: change settings.json in Manage app data, or PUT <api>/settings.
When you add a setting: add it to defaults/settings.json AND (if it has limits) here.

Checks the rules can't express (syntax of an address list, cross-field checks): write a function
validate_settings(settings) -> [error messages] and pass it to SettingsStore(..., validator=...);
it runs on every validation, messages start with the dotted path. Example:
apps/ctrlx-network-scanner/src/app/settings_rules.py.
"""

from app.storage_writes import PERIODS, SIZES, check_settings as validate_settings   # noqa: F401 (for main.py)

FEATURES = ("dataLayer", "logbook", "storage")      # each has its own part with "enabled"


def migrate(settings):
    """Settings of an older version in today's structure (SettingsStore(..., migrate=...)); others unchanged."""
    if not isinstance(settings, dict) or "index" not in settings:
        return settings
    result = dict(settings)                          # 0.1.0 (settingsVersion 1): "index" at the top
    index, part = result.pop("index"), result.get("dataLayer")
    if not isinstance(part, dict) or "index" not in part:
        result["dataLayer"] = dict(part if isinstance(part, dict) else {}, index=index)
    result["settingsVersion"] = 2
    return result


RULES = {
    # Format version of settings.json. Increase it (and migrate in settings_store) when you make
    # an incompatible change. Hidden in the UI.
    "settingsVersion": {"min": 1, "hidden": True},
    "general.logLevel": {
        "label": "Log level",
        "enum": ["ERROR", "WARNING", "INFO", "DEBUG"],
    },
    "general.heartbeatIntervalMs": {
        "label": "Heartbeat interval [ms]",
        "min": 100,
        "max": 60000,
        "help": "Update interval of the Data Layer heartbeat node.",
    },
    "dataLayer": {"label": "Data Layer page"},
    "dataLayer.enabled": {"label": "Search and New node", "help": "Off: no controls and no search index."},
    "dataLayer.index": {"label": "Search index"},
    "dataLayer.index.refreshMinutes": {
        "label": "Refresh every [min]", "min": 0, "max": 1440,
        "help": "How often the app browses the whole Data Layer again to find new and removed nodes. 0: only after a "
                "start and on request.",
    },
    "dataLayer.index.maxNodes": {
        "label": "Most nodes", "min": 1000, "max": 200000,
        "help": "The index stops here. More nodes need more memory (about 0.3 MB per 1000 nodes).",
    },
    "dataLayer.index.exclude": {
        "label": "Left out", "maxItems": 50, "itemPattern": r"[^/\s](.*[^/\s])?",
        "help": "Branches that are not searched, e.g. devices/remotes (the Data Layers of connected ctrlX COREs).",
    },
    "logbook": {"label": "Logbook page"},
    "logbook.enabled": {"label": "Search and compact view"},
    "logbook.compact": {"label": "Compact view", "help": "One line per entry, for all users of the device."},
    "logbook.hiddenColumns": {
        "label": "Hidden columns", "maxItems": 20,
        "itemPattern": "pos|level|date|code|detailedCode|mainText|detailedText|dynamicText|entity|origin|unit|file|"
                       "function|line|userId|actions",
        "help": "Columns the compact view hides until a user selects others in the browser (eye icon).",
    },
    "storage": {"label": "Storage page"},
    "storage.enabled": {"label": "Write rate of removable media"},
    "storage.size": {"label": "Unit", "enum": list(SIZES)},
    "storage.per": {"label": "Per", "enum": list(PERIODS)},
    "storage.mediumFrom": {"label": "Medium from", "min": 1e-9, "max": 1e12, "help": "In the unit chosen above."},
    "storage.highFrom": {"label": "High from", "min": 1e-9, "max": 1e12, "help": "In the unit chosen above."},
}
