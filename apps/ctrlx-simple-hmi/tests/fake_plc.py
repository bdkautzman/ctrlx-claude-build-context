"""A stand-in for the template's DataLayerClient with the PLC variables of the X3's PLC project (2026-11-16):
PLC_PRG.Master / PLC_PRG.Slave, each with Cmd, Par and Diag. Same methods and errors as DataLayerClient:
read_many -> [(result, type, value)], read_typed, write with exactly the variable's type (else TYPE_MISMATCH), the
value checked against the type's range first (ValueError)."""

from app.datalayer_client import DataLayerError
from app.datalayer_nodes import NodeWriteError, coerce

ROOT = "plc/app/Application/sym/PLC_PRG"
# as read on the X3 (tools/ctrlx.py dl-read): INT = int16, DINT = int32, REAL = float32
AXIS_VARIABLES = {
    "Cmd/Reset": ("bool8", False), "Cmd/Mode": ("int16", 0),
    "Par/Position": ("float32", 0.0), "Par/Velocity": ("float32", 5.0), "Par/Acceleration": ("float32", 10.0),
    "Par/GearRatio": ("int32", 2),
    "Diag/PowerOn": ("bool8", True), "Diag/Error": ("bool8", False), "Diag/ErrorNum": ("string", ""),
    "Diag/ErrorMsg": ("string", ""), "Diag/InSynch": ("bool8", False), "Diag/InMotion": ("bool8", False),
    "Diag/Standstill": ("bool8", True), "Diag/Position": ("float32", 0.0), "Diag/Velocity": ("float32", 0.0),
    "Diag/Torque": ("float32", 0.0),
}


class FakePlc:
    def __init__(self, root=ROOT, axes=("Master", "Slave")):
        self.vars = {}
        for axis in axes:
            for path, (vtype, value) in AXIS_VARIABLES.items():
                self.vars["{}/{}/{}".format(root, axis, path)] = [vtype, value]
        self.writes = []            # (address, type, value) in order
        self.bulk_error = None      # a result name: read_many fails as a whole
        self.refuse = None          # a result name: every write fails with it

    def set(self, address, value):
        self.vars[address][1] = value

    def get(self, address):
        return self.vars[address][1]

    def read_many(self, addresses):
        if self.bulk_error:
            raise DataLayerError(self.bulk_error)
        return [("OK", *self.vars[a]) if a in self.vars else ("INVALID_ADDRESS", None, None) for a in addresses]

    def read_typed(self, address):
        if address not in self.vars:
            raise DataLayerError("INVALID_ADDRESS")
        return tuple(self.vars[address])

    def write(self, address, vtype, value):
        try:
            value = coerce(vtype, value)
        except NodeWriteError as exc:
            raise ValueError("{}: {}".format(address, exc))
        if self.refuse:
            raise DataLayerError(self.refuse)
        if address not in self.vars:
            raise DataLayerError("INVALID_ADDRESS")
        if self.vars[address][0] != vtype:
            raise DataLayerError("TYPE_MISMATCH")
        self.vars[address][1] = value
        self.writes.append((address, vtype, value))


def hmi_api(store, appdata_dir, plc=None, media_root=None, **hmi_kwargs):
    """The app's HMI stack wired as main.py does it - HmiService (on the fake PLC, if given), AlarmService (fed by
    every read), RecipeStore (app data in appdata_dir; media: folders in media_root, default none) - behind HmiApi.
    store: a SettingsStore (its listeners are added) or a settings dict."""
    import os
    from app.alarms import AlarmService
    from app.hmi import HmiService
    from app.hmi_api import HmiApi
    from app.recipes import RecipeStore
    settings = store if isinstance(store, dict) else store.get()
    alarms = AlarmService(settings, **({"clock": hmi_kwargs["clock"]} if "clock" in hmi_kwargs else {}))
    recipes = RecipeStore(settings, appdata_dir, media_root or os.path.join(appdata_dir, "no-media"),
                          require_mount=False)
    hmi = HmiService(settings, on_read=alarms.update, **hmi_kwargs)
    if plc is not None:
        hmi.attach(plc)
    if hasattr(store, "add_listener"):
        for listener in (alarms.on_settings_changed, recipes.on_settings_changed, hmi.on_settings_changed):
            store.add_listener(listener)
    return HmiApi(hmi, alarms, recipes)
