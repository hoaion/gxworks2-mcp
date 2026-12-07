"""Write the open project to a REAL PLC (Online > Write to PLC) - opt-in and guarded.

Off unless the environment variable GXMCP_PLC_WRITE_ENABLE=1 is set for the server.
Two steps:
  preview=True   opens the Online Data Operation dialog, selects "Parameter + Program",
                 reports the connection shown by GX Works2 and leaves the dialog open.
                 Nothing is written.
  preview=False  reuses that open dialog (or opens it), checks the selection, presses Execute.
                 Requires confirm_project == open project file name.
Questions that change what the machine does are only answered when explicitly allowed:
  remote STOP before writing  -> allow_remote_stop
  remote RUN after writing    -> allow_remote_run
Any question this module does not recognise stops the run and is returned unanswered.
"""
from __future__ import annotations

import os
import re
from . import abort
from .abort import time  # sleep() stops on Esc (abort.py)

from . import gui
from .gui import _close_window, _connect, _dialog_info, _exists, _norm, _windows_of

CMD_WRITE_TO_PLC = 1043          # Online > Write to PLC... (GD2_RC_1252.dll)
BTN_PARAM_PROGRAM = "parameter+program"     # button names are compared without spaces
ENV_ENABLE = "GXMCP_PLC_WRITE_ENABLE"

# Question texts (hyphens are read as spaces). Seen on a real FX3U over RS-232C (2026-11-22):
#   "The CPU status must be STOP to perform a write operation. Would you like to perform write operation?"
#   "The CPU status is currently STOP. Would you like to perform a remote-RUN?"
# Resource-string variants: "write to PLC after executing remote STOP?", "execute remote RUN?"
STOP_Q = ("must be stop", "remote stop")
RUN_Q = ("remote run",)
OVERWRITE_Q = ("overwrite", "already exist")  # target files exist in the PLC


def enabled() -> bool:
    return os.environ.get(ENV_ENABLE) == "1"


def _project_name(title: str) -> str | None:
    m = re.search(r"([^\\/]+)\.gxw\b", title or "", re.I)
    return m.group(1) if m else None


def _buttons(w):
    try:
        return [c for c in w.descendants() if c.friendly_class_name() == "Button"]
    except Exception:          # the window closed while we looked at it
        return []


def _btn(w, name: str):
    """Button of dialog w by its text (without '&'), or None. _close_window(w, None) falls back to
    WM_CLOSE, so a vanished/changed dialog never raises StopIteration mid-operation."""
    return next((c for c in _buttons(w) if _norm(c.window_text()) == name), None)


def _key(t: str) -> str:
    return _norm(t).replace(" ", "")


def _click(w, name: str) -> bool:
    b = next((c for c in _buttons(w) if _key(c.window_text()) == name), None)
    if b is None:
        return False
    try:
        b.click()
    except Exception:
        b.click_input()
    return True


def press_execute(odo) -> bool:
    """Execute via keyboard (focus + Space): a BM_CLICK is ignored while an ActiveX grid of the
    dialog has the focus."""
    btn = next((c for c in _buttons(odo) if _key(c.window_text()) == "execute"), None)
    if btn is None:
        return False
    try:
        btn.set_focus()
        time.sleep(0.2)
        gui._imports()[2]("{SPACE}")
    except Exception:
        btn.click()
    return True


# Target-column position in the selection grids (VSFlexGrid): verify grids have
# "Name | Target ...", the read grid has "Name | Title/Project Name | Target ...".
_TARGET_COL = {"verify": 1, "read": 2, "write": 2}


def select_program_only(odo, mode: str) -> int:
    """Cancel all selections, then tick 'Program (Program File)' > first program in every visible
    selection grid with the keyboard. Returns the number of grids touched."""
    _click(odo, "cancelallselections")
    time.sleep(0.6)
    grids = sorted((c for c in odo.descendants() if c.class_name().startswith("VSFlexGrid")
                    and c.is_visible()), key=lambda g: g.rectangle().left)
    keys = gui._imports()[2]
    for g in grids:
        g.set_focus()
        time.sleep(0.2)
        keys("^{HOME}{DOWN 3}{RIGHT %d}{SPACE}" % _TARGET_COL.get(mode, 1))
        time.sleep(0.4)
    return len(grids)


def _press(w, name: str) -> bool:
    """Press a button with the keyboard (focus + Space): works even when BM_CLICK is ignored."""
    b = next((c for c in _buttons(w) if _key(c.window_text()) == name and c.is_visible()), None)
    if b is None:
        return False
    try:
        b.set_focus()
        time.sleep(0.2)
        gui._imports()[2]("{SPACE}")
    except Exception:
        return _click(w, name)
    return True


def _wait_size(odo, timeout: float) -> int | None:
    deadline = time.time() + timeout
    size = None
    while time.time() < deadline:
        size = _program_size(_texts(odo))
        if size:
            return size
        time.sleep(0.4)
    return size


def select_param_program(odo, settle: float = 2.0) -> tuple[int | None, list[str]]:
    """Select 'Parameter+Program' and make sure it took: Program Size must become > 0.
    Seen 2026-11-23 (Codex): a click sent right after the dialog appeared was ignored because the
    data list was still loading, so the selection stayed empty (0 Steps). Wait for the dialog to
    settle, then try BM_CLICK, keyboard press, and finally ticking the grid rows by keyboard."""
    tries: list[str] = []
    time.sleep(settle)
    for how in ("click", "press", "retry_click", "grid"):
        if how in ("click", "retry_click"):
            ok = _click(odo, BTN_PARAM_PROGRAM)
        elif how == "press":
            ok = _press(odo, BTN_PARAM_PROGRAM)
        else:
            ok = _tick_grid_rows(odo, (3, 5))   # MAIN, PLC Parameter
        tries.append(how if ok else how + ":not_found")
        size = _wait_size(odo, 3.0)
        if size:
            return size, tries
        if how == "press":
            time.sleep(1.5)                     # give a slow data list more time
    return None, tries


def _tick_grid_rows(odo, rows: tuple[int, ...]) -> bool:
    """Tick rows (counted from the top data row) in the Target column of the write grid."""
    grids = sorted((c for c in odo.descendants() if c.class_name().startswith("VSFlexGrid")
                    and c.is_visible()), key=lambda g: g.rectangle().left)
    if not grids:
        return False
    _click(odo, "cancelallselections")
    time.sleep(0.6)
    keys = gui._imports()[2]
    for r in rows:
        grids[0].set_focus()
        time.sleep(0.2)
        keys("^{HOME}{DOWN %d}{RIGHT %d}{SPACE}" % (r, _TARGET_COL["write"]))
        time.sleep(0.5)
    return True


def _texts(w, limit: int = 40) -> list[str]:
    out = []
    for c in w.descendants():
        try:
            if c.friendly_class_name() in ("Static", "Edit") and c.window_text().strip():
                out.append(c.window_text().strip())
        except Exception:
            pass
    return out[:limit]


def _open_ODO(app, main):
    """The Write to PLC dialog if it is already open (left open by a preview), else None."""
    for w in _windows_of(app):
        if w.handle == main.handle:
            continue
        try:
            names = {_key(c.window_text()) for c in _buttons(w)}
        except Exception:
            continue
        if "execute" in names and BTN_PARAM_PROGRAM in names and _mode(w) == "write":
            return w
    return None


def _find_ODO(app, main, baseline: set, timeout: float):
    """Online Data Operation dialog: has Execute and 'Parameter + Program' buttons.
    Returns (dialog, None) or (None, message_box_info) when GX Works2 reports an error first."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for w in _windows_of(app):
            if w.handle == main.handle:
                continue
            try:
                names = {_key(c.window_text()) for c in _buttons(w)}
            except Exception:
                continue
            if "execute" in names and BTN_PARAM_PROGRAM in names:
                return w, None
            if w.handle not in baseline and names == {"ok"}:
                return None, _safe_info(w)   # e.g. "An unusable COM port was specified"
        time.sleep(0.4)
    return None, None


@abort.protected  # must not be cut half-way by Esc
def write_to_plc(preview: bool = True, confirm_project: str = "", allow_remote_stop: bool = False,
                 allow_remote_run: bool = False, timeout: float = 180) -> dict:
    if not enabled():
        return {"ok": False, "error": "Writing to a real PLC is disabled.",
                "how_to_enable": f"The user sets {ENV_ENABLE}=1 in this server's env (MCP config) "
                                 "and restarts the agent. Only the user should do this."}
    app, main = _connect()
    if gui.simulator_running():
        return {"ok": False, "error": "GX Simulator2 is running; stop it (gx_sim_stop) before writing "
                                      "to a real PLC so the write cannot go to the wrong target."}
    gui._close_symbol_boxes(app, main)
    # A successful preview leaves the Write to PLC dialog open (selection done), so the real
    # write right after it does not open the dialog a second time.
    odo = _open_ODO(app, main)
    reused = odo is not None
    pre = [d for d in gui._blocking_dialogs(app, main)
           if not (reused and d.get("title") == _safe_info(odo)["title"])]
    if pre:
        return {"ok": False, "error": "close the open dialog first", "dialog": pre[0]}
    title = main.window_text()
    project = _project_name(title)
    if not preview:
        if not confirm_project or project is None or confirm_project.lower().removesuffix(".gxw") != project.lower():
            return {"ok": False, "error": "confirm_project must be the open project's file name",
                    "open_project": project, "given": confirm_project}

    log: list[dict] = []
    err = None
    if not reused:
        main.set_focus()
        baseline = gui._handles(app)
        gui._post_online_command(main, CMD_WRITE_TO_PLC, _token=gui._ONLINE_TOKEN)
        odo, err = _find_ODO(app, main, baseline, 25)
    if odo is None:
        if err is not None:
            for w in _windows_of(app):
                if w.handle not in baseline and _safe_info(w)["text"] == err["text"]:
                    _close_window(w, next((c for c in _buttons(w) if _norm(c.window_text()) == "ok"), None))
        return {"ok": False, "written": False, "stage": "open",
                "error": "Write to PLC dialog did not open", "gx_message": err,
                "hint": "Check the PLC connection (Connection Destination, cable, COM port). "
                        "Nothing was written."}
    size = _program_size(_texts(odo)) if reused else None
    if reused and size and _mode(odo) == "write":
        select_tries = ["kept_from_preview"]
    else:
        size, select_tries = select_param_program(odo, settle=0.5 if reused else 2.0)
    if all(t.endswith(":not_found") for t in select_tries):
        _close_window(odo, next((c for c in _buttons(odo) if _norm(c.window_text()) == "close"), None))
        return {"ok": False, "stage": "select", "error": "'Parameter + Program' button not found"}
    texts = _texts(odo)
    mode = _mode(odo)
    size = _program_size(texts) or size
    channel = next((t for t in texts[1:3] if "connection" in t.lower() or "port" in t.lower()), None)
    summary = {"project": project, "mode": mode, "connection": channel, "select_tries": select_tries,
               "program_size_steps": size, "plc_capacity": next((t for t in texts if "steps" in t.lower()
                                                                  and t.strip() != (f"{size} Steps" if size is not None else "")), None)}
    problems = []
    if mode != "write":
        problems.append(f"dialog is in '{mode}' mode, not Write")
    if not size:
        problems.append("Program Size is still 0 steps after selecting Parameter+Program several "
                        "ways. Do NOT tick the dialog by hand or with other tools: convert + save "
                        "the project, then call gx_write_to_plc(preview=True) again.")

    m = re.search(r"(\d+)\s*Step\]", title or "")
    editor_steps = int(m.group(1)) if m else None
    warnings = []
    if size and editor_steps and size != editor_steps:
        warnings.append(f"Program Size {size} differs from the editor's {editor_steps} steps "
                        "(unconverted changes or several programs?)")
    summary["editor_steps"] = editor_steps

    def close_odo():
        _close_window(odo, next((c for c in _buttons(odo) if _norm(c.window_text()) == "close"), None))

    if problems:
        close_odo()
        return {"ok": False, "preview": preview, "written": False, **summary,
                "problems": problems, "warnings": warnings, "dialog_texts": texts}
    if preview:
        # Leave the dialog open with the selection made: the user can see exactly what will be
        # written, and the confirmed write reuses it (no second open/load).
        return {"ok": True, "preview": True, "written": False, **summary, "problems": [],
                "warnings": warnings, "dialog_left_open": True,
                "next": f"Show this to the user (the Write to PLC dialog stays open with the "
                        f"selection). If they confirm: gx_write_to_plc(preview=False, "
                        f"confirm_project='{project}'). If not: gx_dismiss_dialog('Close')."}

    base = gui._handles(app)
    if not press_execute(odo):
        _close_window(odo, _btn(odo, "close"))   # From AGY review: do not leave the dialog open
        return {"ok": False, "stage": "execute", "error": "Execute button not found"}
    deadline = time.time() + timeout
    finished = None
    while time.time() < deadline:
        time.sleep(0.6)
        for w in _windows_of(app):
            if w.handle in (main.handle, odo.handle):
                continue
            try:
                info = _dialog_info(w)
            except Exception:
                continue
            if not gui._meaningful(info):
                continue
            text = " ".join(info["text"]).lower().replace("-", " ")
            btns = [_norm(b) for b in info["buttons"]]
            is_stop = any(k in text for k in STOP_Q)
            if "yes" in btns and "no" in btns:
                if is_stop:
                    ans = "yes" if allow_remote_stop else "no"
                elif any(k in text for k in RUN_Q):
                    ans = "yes" if allow_remote_run else "no"
                elif any(k in text for k in OVERWRITE_Q):
                    ans = "yes"          # replacing the program in the PLC is what was confirmed
                else:
                    return {"ok": False, "stage": "question", "needs_decision": info, "log": log,
                            "note": "Unrecognised question left open. Ask the user, then gx_dismiss_dialog."}
                _close_window(w, _btn(w, ans))
                log.append({"question": info["text"], "answer": ans})
                if ans == "no" and is_stop:
                    time.sleep(1.5)
                    for w2 in _windows_of(app):          # write cancelled: close what is left
                        if w2.handle not in base and w2.handle != main.handle:
                            names = [_norm(b) for b in _safe_info(w2)["buttons"]]
                            for b in ("close", "ok"):
                                if b in names:
                                    _close_window(w2, _btn(w2, b))
                                    break
                    if _exists(odo):
                        _close_window(odo, next((c for c in _buttons(odo) if _norm(c.window_text()) == "close"), None))
                    return {"ok": False, "written": False, "stage": "remote_stop_needed", "log": log,
                            "note": "The PLC is in RUN. Writing needs a remote STOP, which stops the "
                                    "machine. Ask the user; call again with allow_remote_stop=True."}
                continue
            if "close" in btns and "ok" not in btns and "cancel" not in btns and w.handle not in base:
                # progress window "Write to PLC" -> finished, keep its last lines
                if any("complet" in t.lower() or "error" in t.lower() or "fail" in t.lower()
                       for t in info["text"]):
                    finished = info
                    _close_window(w, _btn(w, "close"))
                continue
            if btns == ["ok"]:
                log.append({"message": info["text"]})
                _close_window(w, _btn(w, "ok"))
                if "complet" in text or "error" in text or "fail" in text or "cannot" in text:
                    finished = finished or info
                continue
        if finished is not None:
            time.sleep(1.5)          # let a following question (remote RUN) appear
            if not any(set(_norm(b) for b in _safe_info(w)["buttons"]) & {"yes", "no", "ok"}
                       for w in _windows_of(app) if w.handle not in base):
                break
    if _exists(odo):
        _close_window(odo, next((c for c in _buttons(odo) if _norm(c.window_text()) == "close"), None))
    text = " ".join(finished["text"]).lower() if finished else ""
    ok = finished is not None and "complet" in text and "error" not in text and "fail" not in text
    return {"ok": ok, "written": ok, "project": project, "result": finished, "log": log,
            "status": gui.status(),
            **({} if finished else {"error": "no completion message seen before timeout"})}


def _mode(w) -> str | None:
    """Which of the Read/Write/Verify/Delete radio buttons is selected."""
    for c in w.descendants():
        try:
            if c.friendly_class_name() == "RadioButton" and c.get_check_state():
                name = _norm(c.window_text())
                if name in ("read", "write", "verify", "delete"):
                    return name
        except Exception:
            pass
    return None


def _program_size(texts: list[str]) -> int | None:
    for i, t in enumerate(texts):
        if t.strip().lower() == "program size" and i + 1 < len(texts):
            m = re.match(r"([\d,]+)\s*steps", texts[i + 1].strip(), re.I)
            if m:
                return int(m.group(1).replace(",", ""))
    return None


def _safe_info(w) -> dict:
    try:
        return _dialog_info(w)
    except Exception:
        return {"title": "", "class": "", "text": [], "buttons": []}
