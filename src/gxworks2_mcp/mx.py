"""Optional MX Component access (read/write devices), meant for GX Simulator2 testing.

Disabled unless GXMCP_MX_ENABLE=1. Writing additionally needs GXMCP_MX_ALLOW_WRITE=1,
and only logical station numbers listed in GXMCP_MX_STATIONS (default: the one in
GXMCP_MX_STATION) may be used. Configure those stations in MX Component's
Communication Setup Utility as "GX Simulator2" connections.
"""
from __future__ import annotations

import os
import re

_PROGIDS = [p for p in [os.environ.get("GXMCP_MX_PROGID")] if p] + [
    "ActUtlType64.ActUtlType64",  # MX Component V5, 64-bit
    "ActUtlType.ActUtlType",      # MX Component V4 (32-bit Python only)
]


class MxError(RuntimeError):
    pass


def _enabled():
    if os.environ.get("GXMCP_MX_ENABLE") != "1":
        raise MxError("MX Component tools are disabled. Set GXMCP_MX_ENABLE=1 in the MCP config (see README).")


def allowed_stations() -> list[int]:
    raw = os.environ.get("GXMCP_MX_STATIONS") or os.environ.get("GXMCP_MX_STATION") or ""
    return [int(x) for x in re.split(r"[,\s]+", raw) if x.strip().isdigit()]


def _station(station: int | None) -> int:
    allowed = allowed_stations()
    if not allowed:
        raise MxError("No logical station configured. Set GXMCP_MX_STATION to the simulator's station number.")
    st = allowed[0] if station is None else station
    if st not in allowed:
        raise MxError(f"Station {st} is not in the allowed list {allowed}.")
    return st


def _open(station: int):
    try:
        import win32com.client  # type: ignore
    except Exception as e:
        raise MxError("pywin32 not available (Windows only).") from e
    last = None
    for pid in _PROGIDS:
        try:
            obj = win32com.client.Dispatch(pid)
            break
        except Exception as e:  # try next ProgID
            last = e
    else:
        raise MxError(f"MX Component COM object not found ({', '.join(_PROGIDS)}). "
                      "MX Component V4 only works from 32-bit Python.") from last
    obj.ActLogicalStationNumber = station
    rc = obj.Open()
    if rc != 0:
        raise MxError(f"Open() failed on station {station}, error code 0x{rc & 0xFFFFFFFF:08X}. "
                      "Is GX Simulator2 running (Debug > Start Simulation)?")
    return obj


def _get(obj, dev: str):
    try:
        res = obj.GetDevice(dev)
    except Exception:
        res = obj.GetDevice(dev, 0)
    if isinstance(res, tuple):
        rc, val = res[0], res[1]
    else:
        rc, val = 0, res
    return rc, val


def read(devices: list[str], station: int | None = None) -> dict:
    _enabled()
    st = _station(station)
    obj = _open(st)
    out, errs = {}, {}
    try:
        for d in devices:
            rc, val = _get(obj, d.upper())
            if rc == 0:
                out[d.upper()] = val
            else:
                errs[d.upper()] = f"0x{rc & 0xFFFFFFFF:08X}"
    finally:
        obj.Close()
    return {"station": st, "values": out, "errors": errs}


def write(values: dict[str, int], station: int | None = None) -> dict:
    _enabled()
    if os.environ.get("GXMCP_MX_ALLOW_WRITE") != "1":
        raise MxError("Writing is disabled. Set GXMCP_MX_ALLOW_WRITE=1 (only for simulator stations).")
    st = _station(station)
    obj = _open(st)
    res = {}
    try:
        for d, v in values.items():
            rc = obj.SetDevice(d.upper(), int(v))
            if isinstance(rc, tuple):
                rc = rc[0]
            res[d.upper()] = "ok" if rc == 0 else f"0x{rc & 0xFFFFFFFF:08X}"
    finally:
        obj.Close()
    return {"station": st, "results": res}
