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

PIXEL_FORMATS = ["", "Mono8", "BayerRG8", "BayerGR8", "BayerGB8", "BayerBG8", "RGB8", "BGR8"]
AUTO_MODES = ["Off", "Once", "Continuous"]
MAX_PATTERN_ID = 9999          # = patterns.MAX_ID
MAX_SELECTED = 32

HEX_COLOR = r"#[0-9a-fA-F]{6}"
COLOR = {"pattern": HEX_COLOR, "format": "color"}

RULES = {
    # Format version of settings.json. Increase it (and migrate in settings_store) when you make
    # an incompatible change. Hidden in the UI.
    "settingsVersion": {"min": 1, "hidden": True},
    "general": {"label": "General"},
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
    # -- camera ------------------------------------------------------------------------------
    "camera": {"label": "Camera"},
    "camera.source": {
        "label": "Source",
        "enum": ["gige", "simulated"],
        "help": "gige: a GigE Vision camera (Aravis). simulated: Aravis' built-in fake camera with generated "
                "shapes on gridded paper, or the images in the app data folder test-images/ (Simulated camera).",
    },
    "camera.address": {
        "label": "Camera address",
        "minLength": 0,
        "maxLength": 128,
        "pattern": r"[A-Za-z0-9._:\-]*",
        "help": "IP address (e.g. 192.168.1.18) or Aravis device id from Discover. Empty: the first camera found.",
    },
    "camera.pixelFormat": {
        "label": "Pixel format",
        "enum": PIXEL_FORMATS,
        "enumLabels": {"": "(keep the camera's format)"},
        "help": "Empty: keep the camera's format. 8-bit formats only. Detection works on gray values: Mono8 is "
                "the fastest; a Bayer format shows a color image.",
    },
    "camera.exposureUs": {"label": "Exposure time [us]", "min": 1.0, "max": 10000000.0},
    "camera.exposureAuto": {"label": "Auto exposure", "enum": AUTO_MODES},
    "camera.gain": {"label": "Gain", "min": 0.0, "max": 1000.0,
                    "help": "In the camera's own unit (Basler acA640-120gc: 100-1023)."},
    "camera.gainAuto": {"label": "Auto gain", "enum": AUTO_MODES},
    "camera.packetSize": {
        "label": "Packet size [bytes]",
        "min": 0,
        "max": 9000,
        "help": "GigE Vision stream packet size. 0: negotiate the largest size the network passes.",
    },
    "camera.acquisition": {
        "label": "Acquisition",
        "enum": ["singleframe", "trigger"],
        "help": "How a detection gets a fresh image. singleframe: one SingleFrame acquisition per image (standard "
                "GenICam). trigger: acquisition keeps running, a software trigger per image (faster, for cameras "
                "whose software trigger works).",
    },
    "camera.packetDelayUs": {
        "label": "Packet delay [us]",
        "min": -2.0,
        "max": 100000.0,
        "help": "Pause between stream packets; shorter is faster, too short loses images. -2: automatic (6 us on "
                "amd64 devices such as the X5 and X7, 40 us on arm64 such as the X3; raised step by step after "
                "repeated failed images, Reconnect starts over). -1: keep the camera's value. 0 or more: this value.",
    },
    "camera.timeoutMs": {"label": "Image timeout [ms]", "min": 200, "max": 60000,
                         "help": "How long a detection waits for the image after the trigger."},
    "camera.buffers": {"label": "Stream buffers", "min": 2, "max": 8,
                       "help": "Frame buffers given to Aravis (one frame each in RAM)."},
    # -- detection ----------------------------------------------------------------------------
    "detection": {"label": "Detection"},
    "detection.patterns": {
        "label": "Patterns to detect",
        "maxItems": MAX_SELECTED,
        "hidden": True,             # chosen on the Patterns tab (check boxes), not in the settings form
        "help": "Numbers of the patterns a detection looks for, in this order. Empty: all patterns.",
    },
    "detection.maxResults": {"label": "Max. objects per image", "min": 1, "max": 200,
                             "help": "All patterns together; each pattern also has its own maximum."},
    "detection.order": {
        "label": "Order of the objects",
        "enum": ["pattern", "score", "x", "y"],
        "enumLabels": {"pattern": "by pattern, best first", "score": "best first", "x": "left to right",
                       "y": "top to bottom"},
        "help": "Order of the found objects in the results and the Data Layer arrays.",
    },
    # -- modes --------------------------------------------------------------------------------
    "live": {"label": "Live picture"},
    "live.intervalMs": {"label": "Interval [ms]", "min": 100, "max": 10000},
    "live.width": {"label": "Image width [px]", "min": 160, "max": 4096},
    "continuous": {"label": "Continuous detection"},
    "continuous.intervalMs": {"label": "Interval [ms]", "min": 10, "max": 3600000,
                              "help": "Time between the starts of two detections (longer if a detection takes "
                                      "longer)."},
    # -- images -------------------------------------------------------------------------------
    "images": {"label": "Images in RAM"},
    "images.displayWidth": {"label": "Display width [px]", "min": 320, "max": 4096},
    "images.jpegQuality": {"label": "JPEG quality", "min": 30, "max": 100},
    "images.historySize": {"label": "History entries", "min": 1, "max": 200,
                           "help": "Results kept in RAM with their display image."},
    "storage": {"label": "Image storage"},
    "storage.target": {
        "label": "Store images",
        "enum": ["ram", "medium"],
        "help": "ram: only the history in RAM. medium: also save the images and a results.csv to the removable "
                "medium below (never to the internal flash).",
    },
    "storage.medium": {
        "label": "Medium",
        "maxLength": 64,
        "pattern": r"(?!\.\.?$)[^/\\\x00]*",      # one folder name under /media, not . or ..
        "help": "Folder name under /media (Settings > Storage mounts USB sticks and SD cards there).",
    },
    "storage.save": {"label": "Save", "enum": ["all", "notfound"],
                     "enumLabels": {"all": "every detection", "notfound": "only when nothing was found or it failed"}},
    "storage.format": {"label": "File format", "enum": ["jpg", "png"],
                       "help": "png is lossless (needed to teach from a saved image) but ~5x larger and slower."},
    "storage.jpegQuality": {"label": "JPEG quality", "min": 30, "max": 100},
    "storage.maxMb": {"label": "Max. size [MB]", "min": 10, "max": 1000000,
                      "help": "When the app's folder on the medium gets larger, the oldest images are deleted."},
    # -- simulation ---------------------------------------------------------------------------
    "simulation": {"label": "Simulated camera"},
    "simulation.source": {
        "label": "Images",
        "enum": ["generated", "images"],
        "enumLabels": {"generated": "generated shapes", "images": "test images (app data folder test-images/)"},
        "help": "generated: shapes on gridded paper. images: the PNG/JPEG/BMP files in the app data folder "
                "test-images/ in name order (put them there with Manage app data); generated while it is empty.",
    },
    "simulation.width": {"label": "Width [px]", "min": 256, "max": 4096},
    "simulation.height": {"label": "Height [px]", "min": 256, "max": 4096},
    "simulation.shapes": {"label": "Shapes per image", "min": 0, "max": 20},
    "simulation.motion": {
        "label": "Motion",
        "enum": ["fixed", "random"],
        "enumLabels": {"fixed": "the same shapes, moved and turned a little", "random": "new shapes every image"},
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
    # The anonymous view (user's request 2026-11-13, kit-wide 2026-11-15): web_server.py _public, README "Remote access"
    "access": {"label": "Access"},
    "access.anonymousView": {
        "label": "Allow anonymous view access",
        "help": "On: anyone who can reach this ctrlX CORE's web server - the plant network, IXON or other remote "
                "access users - can see this app without logging in: everything a user with the view permission "
                "sees (the detector state, the newest result and the history with their camera images, the "
                "patterns); no settings and no changes. The page offers a login for more. Off: a page opened "
                "without the ctrlX menu asks for a ctrlX login. Takes effect at once.",
    },
}


def validate_settings(settings):
    """Cross-field checks -> error messages."""
    errors = []
    delay = settings.get("camera", {}).get("packetDelayUs", 0)
    if delay < 0 and delay not in (-1, -2):
        errors.append("camera.packetDelayUs: -2 (automatic), -1 (keep the camera's value) or 0 and more")
    storage = settings.get("storage", {})
    if storage.get("target") == "medium" and not storage.get("medium"):
        errors.append("storage.medium: choose a medium to store images on")
    ids = settings.get("detection", {}).get("patterns", [])
    if any(isinstance(i, bool) or not isinstance(i, int) or not 1 <= i <= MAX_PATTERN_ID for i in ids):
        errors.append("detection.patterns: pattern numbers from 1 to {}".format(MAX_PATTERN_ID))
    elif len(set(ids)) != len(ids):
        errors.append("detection.patterns: a pattern is listed twice")
    return errors
