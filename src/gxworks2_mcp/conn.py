"""Connection Destination (Transfer Setup) of the open project: read it, set the serial speed.

The settings live in the project. GX Works2 opens Transfer Setup from the Navigation window
(Connection Destination > Connection1); the serial details open on a double-click of the
"Serial USB" PC-side icon, which is sent as BN_DOUBLECLICKED (no mouse).
The serial transmission speed is NOT kept in the .gxw (checked 2026-11-23: set 38.4 Kbps, Save As,
reopen -> 115.2 Kbps again). Every project open resets it, so it is applied again after each open
when GXMCP_SERIAL_SPEED is set (gui.open_project) and inside gx_read_from_plc.
Transfer Setup is opened once per call: set_serial_speed reads, changes and checks the speed in
the same dialog, and skips the serial dialog when the speed is already right.
"""
from __future__ import annotations

from .abort import time  # sleep() stops on Esc (abort.py)

from . import gui
from .gui import GuiError, _connect
from .ladder_edit import _alive, _press, _wait_window

ID_COM, ID_SPEED, ID_PLC_MODE = 1056, 1057, 1254          # Transfer Setup read-only boxes
ID_SERIAL_ICON = 1003                                      # PC side I/F "Serial USB"
ID_COM_COMBO, ID_SPEED_COMBO = 1114, 1259                  # PC side I/F Serial Setting
SPEEDS = ("9.6Kbps", "19.2Kbps", "38.4Kbps", "57.6Kbps", "115.2Kbps")


def _open_transfer_setup():
    app, main = _connect()
    if gui._blocking_dialogs(app, main):
        raise GuiError("Close the open GX Works2 dialog first.")
    trees = [c for c in main.descendants() if c.class_name() == "SysTreeView32"]
    item = tree = None
    for t in trees:
        try:
            for r in t.roots():
                if r.text().strip().lower().startswith("connection"):
                    item, tree = r, t
        except Exception:
            pass
    if item is None:
        raise GuiError("Connection Destination (Connection1) not found in the Navigation window")
    base = gui._handles(app)
    item.select()
    time.sleep(0.2)
    tree.set_focus()
    gui._imports()[2]("{ENTER}")
    w = _wait_window(app, lambda x: x.handle not in base and x.window_text().startswith("Transfer Setup"), 8)
    if w is None:
        raise GuiError("Transfer Setup did not open")
    time.sleep(0.5)
    return app, main, w


def _ctrl(w, cid):
    try:
        return next((c for c in w.descendants() if c.control_id() == cid), None)
    except Exception:          # window closed while we looked at it
        return None


def _text(w, cid) -> str | None:
    c = _ctrl(w, cid)
    try:
        return c.window_text().strip() if c is not None else None
    except Exception:
        return None


def get_connection() -> dict:
    app, main, w = _open_transfer_setup()
    try:
        return {"ok": True, "com": _text(w, ID_COM), "speed": _text(w, ID_SPEED),
                "plc_mode": _text(w, ID_PLC_MODE)}
    finally:
        _press(w, "cancel")


def set_serial_speed(speed: str) -> dict:
    """Set the serial transmission speed (9.6 / 19.2 / 38.4 / 57.6 / 115.2 Kbps) of the open
    project's connection. Changes the project only (no PLC access). Save the project after."""
    want = next((s for s in SPEEDS if s.lower().startswith(str(speed).lower().replace("kbps", "").strip())), None)
    if want is None:
        return {"ok": False, "error": f"speed must be one of {SPEEDS}"}
    app, main, w = _open_transfer_setup()
    ok = False
    try:
        before = _text(w, ID_SPEED)
        if before == want:                                # already right: no serial dialog at all
            return {"ok": True, "before": before, "after": before, "unchanged": True}
        icon = _ctrl(w, ID_SERIAL_ICON)
        if icon is None:                                  # From AGY review (claude-sonnet-4-6)
            return {"ok": False, "error": "Serial USB icon not found in Transfer Setup"}
        import win32con  # type: ignore
        import win32gui  # type: ignore
        base = gui._handles(app)
        win32gui.PostMessage(win32gui.GetParent(icon.handle), win32con.WM_COMMAND,
                             (5 << 16) | ID_SERIAL_ICON, icon.handle)       # BN_DOUBLECLICKED
        d = _wait_window(app, lambda x: x.handle not in base and
                         x.window_text().startswith("PC side I/F Serial"), 6)
        if d is None:
            return {"ok": False, "error": "serial settings dialog did not open (is the PC side I/F Serial USB?)"}
        cb = _ctrl(d, ID_SPEED_COMBO)
        if cb is None:
            _press(d, "cancel")
            return {"ok": False, "error": "Transmission Speed box not found in the serial settings"}
        keys = gui._imports()[2]
        cb.set_focus()
        time.sleep(0.2)
        keys("{HOME}")                                   # first entry, then step down to the wanted one
        for _ in range(len(SPEEDS) + 2):
            if cb.window_text().strip() == want:
                break
            keys("{DOWN}")
            time.sleep(0.15)
        got = cb.window_text().strip()
        if got != want:
            _press(d, "cancel")
            return {"ok": False, "error": f"could not select {want} (combo shows {got})"}
        _press(d, "ok")
        time.sleep(0.4)
        after = _text(w, ID_SPEED)
        ok = after == want
        return {"ok": ok, "before": before, "after": after,
                "note": "GX Works2 resets this when a project is opened; set GXMCP_SERIAL_SPEED "
                        "to have it applied automatically."}
    finally:
        if _alive(w):
            _press(w, "ok" if ok else "cancel")         # unchanged speed: ok stays False -> Cancel
