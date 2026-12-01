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
  format:   "color" -> the web UI shows a color picker + hex field (with pattern HEX_COLOR: the COLOR rule below)
  wide:     true -> the field takes the whole row of the settings form (long texts, long drop-down entries)
  unique:   field name that must be unique within an array of objects (also used to match
            elements when restoring secrets)
  Example with items, unique, secret, pattern, maxItems: apps/ctrlx-core-connector/src/app/settings_rules.py
  ("cores", the connections to other ctrlX COREs).

The web UI fetches these rules from GET <api>/settings/meta and renders matching inputs.
When you add a setting: add it to defaults/settings.json AND (if it has limits) here.

Checks the rules can't express (syntax of an address list, cross-field checks): write a function
validate_settings(settings) -> [error messages] and pass it to SettingsStore(..., validator=...);
it runs on every validation, messages start with the dotted path. Example:
apps/ctrlx-network-scanner/src/app/settings_rules.py.
"""

HEX_COLOR = r"#[0-9a-fA-F]{6}"
COLOR = {"pattern": HEX_COLOR, "format": "color"}
# a Data Layer path or part of one: names of letters, digits, _ . - separated by single slashes
PLC_PATH = {"pattern": r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*", "maxLength": 200}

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
    # The PLC variables (user's choice 2026-11-16: one struct per axis below PLC_PRG, every path a setting).
    # Address of a value = plc.root / plc.masterAxis|slaveAxis / variables.<value>, e.g.
    # plc/app/Application/sym/PLC_PRG/Master/Cmd/Mode. Read and written through app/hmi.py.
    "plc": {"label": "PLC"},
    "plc.root": dict(PLC_PATH, label="PLC program", wide=True,
                     help="Data Layer folder of the PLC program that holds the two axis structs."),
    "plc.masterAxis": dict(PLC_PATH, label="Master axis struct",
                           help="Name of the master axis struct below the PLC program (a path is allowed)."),
    "plc.slaveAxis": dict(PLC_PATH, label="Slave axis struct",
                          help="Name of the slave axis struct below the PLC program (a path is allowed)."),
    "plc.sampleIntervalMs": {
        "label": "Read interval [ms]", "min": 50, "max": 1000,
        "help": "How often the app reads the PLC variables (one bulk read of both axes); the charts get one "
                "point per read and keep the last 10 minutes.",
    },
    "variables": {"label": "PLC variables (per axis struct)"},
    "variables.reset": dict(PLC_PATH, label="Reset", help="BOOL, written TRUE while the Reset button is held."),
    "variables.mode": dict(PLC_PATH, label="Mode", help="INT: ModeAB 0, ModeAH 1, ModePosAbs 3, ModePosRel 4, "
                                                       "ModeVel 6, ModeSyncPos 10, ModeSyncVel 11, ModeFlexProfile 14."),
    "variables.position": dict(PLC_PATH, label="Position parameter", help="REAL, written from the page [deg]."),
    "variables.velocity": dict(PLC_PATH, label="Velocity parameter",
                               help="REAL, written from the page [rpm]; above the velocity warning limit: an alarm."),
    "variables.acceleration": dict(PLC_PATH, label="Acceleration parameter",
                                   help="REAL, part of the recipes (not on the Motion page)."),
    "variables.gearRatio": dict(PLC_PATH, label="Gear ratio", help="DINT, the slider of the slave axis."),
    "variables.powerOn": dict(PLC_PATH, label="Power on", help="BOOL, status lamp."),
    "variables.error": dict(PLC_PATH, label="Error", help="BOOL, status lamp; TRUE: the axis' error alarm."),
    "variables.errorNum": dict(PLC_PATH, label="Error number", help="Shown below the status lamps while Error is TRUE."),
    "variables.errorMsg": dict(PLC_PATH, label="Error message", help="Shown below the status lamps while Error is TRUE."),
    "variables.inSynch": dict(PLC_PATH, label="In synch", help="BOOL, status lamp."),
    "variables.inMotion": dict(PLC_PATH, label="In motion", help="BOOL, status lamp."),
    "variables.diagPosition": dict(PLC_PATH, label="Actual position", help="REAL, the chart of the axis [deg]."),
    "hmi": {"label": "User Interface"},
    "hmi.gearRatioMin": {"label": "Gear ratio minimum", "min": -2147483648, "max": 2147483647,
                         "help": "Left end of the slave axis' gear ratio slider; the app writes no smaller value."},
    "hmi.gearRatioMax": {"label": "Gear ratio maximum", "min": -2147483648, "max": 2147483647,
                         "help": "Right end of the slave axis' gear ratio slider; the app writes no larger value."},
    "hmi.camBuilderUrl": {
        "label": "Cam builder page", "pattern": r"/(?!/)[^\s\"'<>\\]*", "maxLength": 200, "wide": True,
        "help": "Page of the cam builder app that the button next to Mode opens in a dialog while ModeFlexProfile is "
                "selected. A path on this ctrlX CORE (starts with /, e.g. /cam-builder); other sites are not allowed.",
    },
    # Alarms (user's request 2026-11-30): per axis an error while Diag/Error is TRUE and a warning while the velocity
    # setpoint is above this limit (app/alarms.py)
    "alarms": {"label": "Alarms"},
    "alarms.velocityWarning": {
        "label": "Velocity warning above [rpm]", "min": 0, "max": 1000000,
        "help": "A velocity setpoint (Par/Velocity) above this value raises the axis' velocity warning on the Alarms "
                "page; it goes when the setpoint is back at or below it.",
    },
    # Recipes (user's request 2026-11-30): where recipes.json is kept (app/recipes.py); the page shows a list of the
    # mounted media for it (app.js recipeStorageField)
    "recipes": {"label": "Recipes"},
    "recipes.storage": {
        "label": "Recipe storage", "maxLength": 64, "wide": True,
        # appdata or one folder name below /media; "auto" = not chosen yet (the default, older configurations): the
        # first use of the recipes picks a mounted medium, else the app data, and saves it here (app/recipes.py)
        "pattern": r"auto|appdata|(?!\.\.?$)[^/\\\x00]+",
        "help": "Where the recipes are saved and loaded from. App data: saved and loaded with ctrlX configurations. "
                "An external medium (SD card or USB stick, Settings → Storage of the device): only there - while it "
                "is not mounted, the recipes can't be used. On the first use an external medium is chosen if one is "
                "mounted, else the app data. A location without recipes gets a copy of the ones shown before.",
    },
    # Page colors for every user of the app (GET /status "style" -> kit.js Kit.applyStyle). Page background, lines
    # and secondary text are derived from them (kit.css). Light or dark: each browser's choice (top bar button).
    "style": {"label": "Styling"},
    "style.accent": dict(COLOR, label="Accent", help="Buttons, the brand mark, focus rings - in light and dark mode."),
    "style.panel": dict(COLOR, label="Panels", help="Top bar, cards, settings. Page background, lines and secondary "
                                                     "text are derived from Panels and Text."),
    "style.text": dict(COLOR, label="Text"),
    "style.panelDark": dict(COLOR, label="Panels (dark mode)",
                            help="Panels while the page is in dark mode (the moon/sun button in the top bar)."),
    "style.textDark": dict(COLOR, label="Text (dark mode)"),
    # The anonymous view (user's request 2026-11-13, kit-wide 2026-11-15): web_server.py _public, README "Remote access"
    "access": {"label": "Access"},
    "access.anonymousView": {
        "label": "Allow anonymous view access",
        "help": "On: anyone who can reach this ctrlX CORE's web server - the plant network, IXON or other remote "
                "access users - can see this app without logging in: everything a user with the view permission "
                "sees, no settings and no changes; the page offers a login for more. Off: a page opened without the "
                "ctrlX menu asks for a ctrlX login. Takes effect at once.",
    },
}


def validate_settings(settings):
    """Checks across fields (SettingsStore validator): the slider needs minimum <= maximum."""
    hmi = settings.get("hmi", {})
    if hmi.get("gearRatioMin", 0) > hmi.get("gearRatioMax", 0):
        return ["hmi.gearRatioMax: must not be smaller than the gear ratio minimum"]
    return []
