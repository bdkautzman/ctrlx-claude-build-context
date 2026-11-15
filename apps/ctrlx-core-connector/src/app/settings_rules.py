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
  hidden:   true -> not shown in the generic settings form (value is preserved)
  items:    for arrays of objects: {"template": {...}, "rules": {field: rule}} - every element
            is normalized against the template (types, missing keys) and checked with the rules
  maxItems: maximum array length
  unique:   field name that must be unique within an array of objects (also used to match
            elements when restoring secrets)

The web UI fetches these rules from GET <api>/settings/meta and renders matching inputs.
When you add a setting: add it to defaults/settings.json AND (if it has limits) here.
"""

CORE_TEMPLATE = {
    "name": "",
    "host": "",
    "user": "",
    "password": "",
    "sslPort": 443,
    "skipCertificateCheck": True,
}

HEX_COLOR = r"#[0-9a-fA-F]{6}"
COLOR = {"pattern": HEX_COLOR, "format": "color"}

RULES = {
    # Format version of settings.json. Increase it (and migrate in settings_store) when you make
    # an incompatible change. Hidden in the UI.
    "settingsVersion": {"min": 1, "hidden": True},
    "general.logLevel": {
        "label": "Log level",
        "enum": ["ERROR", "WARNING", "INFO", "DEBUG"],
    },
    "general.pollIntervalMs": {
        "label": "Poll interval [ms]",
        "min": 500,
        "max": 60000,
        "help": "How often the status of the connected cores is read.",
    },
    # Read by the Data Layer browser page (browse.js, via GET /settings) - not used by the server.
    "browser": {"label": "Data Layer browser"},
    "browser.refreshMs": {
        "label": "Read interval [ms]",
        "min": 500,
        "max": 60000,
        "help": "How often the Data Layer browser reads the values it shows: the visible values in the tree "
                "and the value of the selected node.",
    },
    # Connections to other ctrlX COREs. Edited with the + dialog of the web UI (or by hand in
    # "Manage app data"); hidden in the generic settings form.
    "cores": {
        "hidden": True,
        "maxItems": 32,
        "unique": "name",
        "items": {
            "template": CORE_TEMPLATE,
            "rules": {
                # becomes the Data Layer remote "devices/remotes/cm-<name>" (one path segment, capitals
                # work there - checked on ctrlX OS 4.6); the web UI refuses names that differ only in case
                "name": {"label": "Name", "pattern": r"[A-Za-z0-9][A-Za-z0-9-]{0,23}",
                         "help": "Letters, digits and '-', max. 24 characters."},
                # the web UI's "host:port" is split into host + sslPort (web_server.split_host_port)
                "host": {"label": "IP address / host name", "pattern": r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}"},
                "user": {"label": "User", "pattern": r"[A-Za-z0-9._-]{1,64}"},
                "password": {"label": "Password", "secret": True, "minLength": 1, "maxLength": 128},
                "sslPort": {"label": "HTTPS port", "min": 1, "max": 65535},
                "skipCertificateCheck": {"label": "Skip certificate check"},
            },
        },
    },
    # Page colors for every user (GET /status "style" -> kit.js Kit.applyStyle); background, lines and secondary
    # text are derived (kit.css). Light or dark: each browser's choice (top bar button).
    "style": {"label": "Styling"},
    "style.accent": dict(COLOR, label="Accent", help="Buttons, the brand mark, focus rings - in light and dark mode."),
    "style.panel": dict(COLOR, label="Panels", help="Top bar, cards, settings. Page background, lines and secondary "
                                                     "text are derived from Panels and Text."),
    "style.text": dict(COLOR, label="Text"),
    "style.panelDark": dict(COLOR, label="Panels (dark mode)",
                            help="Panels while the page is in dark mode (the moon/sun button in the top bar)."),
    "style.textDark": dict(COLOR, label="Text (dark mode)"),
    # The anonymous view (user's request 2026-11-13, kit-wide 2026-11-15; the user chose "everything a view user
    # sees" for this app): web_server.py _public, README "Opened without the ctrlX menu"
    "access": {"label": "Access"},
    "access.anonymousView": {
        "label": "Allow anonymous view access",
        "help": "On: anyone who can reach this ctrlX CORE's web server - the plant network, IXON or other remote "
                "access users - can see this app without logging in: everything a user with the view permission "
                "sees (the list of cores and the Data Layer of this device AND of every connected core - read "
                "with the logins stored for those cores); no settings and no changes. The page offers a login for "
                "more. Off: a page opened without the ctrlX menu asks for a ctrlX login. Takes effect at once.",
    },
}
