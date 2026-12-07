"""Read-only operations with a REAL PLC: Verify with PLC, and Read from PLC into a backup file.

Enabled when GXMCP_PLC_READ_ENABLE=1 or GXMCP_PLC_WRITE_ENABLE=1. Neither operation changes the
PLC. "Read from PLC" overwrites the program of the OPEN project, so it is only ever run on a
fresh copy: the open project's .gxw is copied to a new backup file, the copy is opened, the PLC
is read into it and saved, then the original project is opened again.
"""
from __future__ import annotations

import os
import shutil
from . import abort
from .abort import time  # sleep() stops on Esc (abort.py)

from . import gui
from .gui import _close_window, _connect, _dialog_info, _need, _norm, _windows_of
from .plc_write import (BTN_PARAM_PROGRAM, _btn, _buttons, _click, _find_ODO, _mode, _project_name,
                        _safe_info, _texts, press_execute, select_program_only)

CMD_VERIFY = 1044
CMD_READ = 1045


def enabled() -> bool:
    return os.environ.get("GXMCP_PLC_READ_ENABLE") == "1" or os.environ.get("GXMCP_PLC_WRITE_ENABLE") == "1"


def _disabled() -> dict:
    return {"ok": False, "error": "Online read/verify with a real PLC is disabled.",
            "how_to_enable": "The user sets GXMCP_PLC_READ_ENABLE=1 (or GXMCP_PLC_WRITE_ENABLE=1) in "
                             "this server's env (MCP config) and restarts the agent."}


def _pre(app, main) -> dict | None:
    if gui.simulator_running():
        return {"ok": False, "error": "GX Simulator2 is running; stop it first (gx_sim_stop) so the "
                                      "operation cannot go to the simulator instead of the PLC."}
    gui._close_symbol_boxes(app, main)
    pre = gui._blocking_dialogs(app, main)
    if pre:
        return {"ok": False, "error": "close the open dialog first", "dialog": pre[0]}
    return None


def _close(w):
    """Close a dialog: keyboard on its Close button (BM_CLICK is ignored while an ActiveX grid
    has the focus), then the normal fallbacks."""
    if w is None or not gui._exists(w):
        return
    btn = next((c for c in _buttons(w) if _norm(c.window_text()) == "close"), None)
    if btn is not None:
        try:
            btn.set_focus()
            time.sleep(0.15)
            gui._imports()[2]("{SPACE}")
            time.sleep(0.6)
        except Exception:
            pass
    if gui._exists(w):
        _close_window(w, btn)


ITEMS = ("program", "parameter+program")


def _open_odo(cmd: int, want_mode: str, items: str):
    """Open Online Data Operation, select the items, check the mode. -> (odo, info, error)"""
    if items not in ITEMS:
        return None, None, {"ok": False, "error": f"items must be one of {ITEMS}"}
    app, main = _connect()
    main.set_focus()
    baseline = gui._handles(app)
    gui._post_online_command(main, cmd, _token=gui._ONLINE_TOKEN)
    odo, err = _find_ODO(app, main, baseline, 25)
    if odo is None:
        if err is not None:
            for w in _windows_of(app):
                if w.handle not in baseline and _safe_info(w)["text"] == err["text"]:
                    _close_window(w, next((c for c in _buttons(w) if _norm(c.window_text()) == "ok"), None))
        return None, None, {"ok": False, "stage": "open", "error": "Online Data Operation did not open",
                            "gx_message": err, "hint": "Check the PLC connection (Connection Destination)."}
    time.sleep(3.0)          # the PLC side of the dialog is filled in over the (slow) connection
    mode = _mode(odo)
    if mode != want_mode:
        _close(odo)
        return None, {"mode": mode}, {"ok": False, "stage": "mode",
                                       "error": f"dialog is in '{mode}' mode, not {want_mode}"}
    if items == "program":
        if not select_program_only(odo, mode):
            _close(odo)
            return None, None, {"ok": False, "stage": "select", "error": "selection grid not found"}
    elif not _click(odo, BTN_PARAM_PROGRAM):
        _close(odo)
        return None, None, {"ok": False, "stage": "select", "error": "'Parameter+Program' button not found"}
    time.sleep(1.0)
    texts = _texts(odo)
    info = {"mode": mode, "items": items,
            "connection": next((t for t in texts[1:3] if "connection" in t.lower() or "port" in t.lower()), None)}
    return odo, info, None


def _mdi_children(main):
    try:
        return main.child_window(class_name="MDIClient").children()
    except Exception:
        return []


def _run(odo, timeout: float, answer_overwrite: bool, mode: str) -> dict:
    """Press Execute and follow the dialogs until a completion message (or, for Verify, the
    'Verify Result' window). Returns a log."""
    app, main = _connect()
    base = gui._handles(app)
    mdi_before = {c.handle for c in _mdi_children(main)}
    if not press_execute(odo):
        _close(odo)                       # From AGY review: do not leave the dialog open
        return {"ok": False, "stage": "execute", "error": "Execute button not found"}
    log, finished, result_win = [], None, None
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.6)
        busy = False
        for w in _windows_of(app):
            if w.handle in (main.handle, odo.handle):
                continue
            try:
                info = _dialog_info(w)
            except Exception:
                continue
            if not gui._meaningful(info):
                continue
            text = " ".join(info["text"]).lower()
            btns = [_norm(b) for b in info["buttons"]]
            if not btns and w.handle not in base:
                busy = True                                   # progress window ("PLC Verify", ...)
                continue
            if "yes" in btns and "no" in btns:
                if answer_overwrite and ("overwrite" in text or "already exist" in text or "replace" in text):
                    _close_window(w, _btn(w, "yes"))
                    log.append({"question": info["text"], "answer": "yes"})
                    continue
                if "stop" in text or "run" in text:
                    _close_window(w, _btn(w, "no"))
                    log.append({"question": info["text"], "answer": "no"})
                    continue
                return {"ok": False, "stage": "question", "needs_decision": info, "log": log,
                        "note": "Unrecognised question left open. Ask the user, then gx_dismiss_dialog."}
            if "close" in btns and "ok" not in btns and "cancel" not in btns and w.handle not in base:
                if any(k in text for k in ("complet", "error", "fail", "unmatch", "mismatch", "differ")):
                    finished = info
                    _close_window(w, _btn(w, "close"))
                else:
                    busy = True
                continue
            if btns == ["ok"]:
                log.append({"message": info["text"]})
                _close_window(w, _btn(w, "ok"))
                finished = finished or info
                continue
        if mode == "verify" and result_win is None:
            result_win = next((c for c in _mdi_children(main) if c.handle not in mdi_before
                               and c.window_text().startswith("Verify Result")), None)
        if result_win is not None and not busy:
            break
        if finished is not None:
            time.sleep(1.5)
            if not any(set(_norm(b) for b in _safe_info(w)["buttons"]) & {"yes", "no", "ok"}
                       for w in _windows_of(app) if w.handle not in base and w.handle != odo.handle):
                break
    _close(odo)
    out = {"log": log, "result": finished}
    if result_win is not None and not (finished and not _success(finished)):
        out.update(_verify_csv(app, main, result_win))
        out["ok"] = out.get("verify_summary") is not None
        return out
    out["ok"] = _success(finished)
    if not finished:
        out["error"] = "no completion message seen before timeout"
    return out


CMD_VERIFY_CSV = 2423     # Edit > Write to CSV File (in the Verify Result window)
gui.ALLOWED_COMMANDS.add(CMD_VERIFY_CSV)


def _export_active_csv(app, main, path: str) -> bool:
    """Edit > Write to CSV File (2423) on the active tab of the Verify Result window."""
    try:
        os.remove(path)
    except OSError:
        pass
    base = gui._handles(app)
    gui._command(main, CMD_VERIFY_CSV)
    dlg = None
    for _ in range(30):
        dlg = next((w for w in _windows_of(app) if w.handle not in base
                    and w.window_text().strip() == "Write to CSV File"), None)
        if dlg:
            break
        time.sleep(0.2)
    if dlg is None:
        return False
    edit = _need((c for c in dlg.descendants() if c.friendly_class_name() == "Edit"), "CSV file name box")
    edit.set_edit_text(path)
    time.sleep(0.2)
    _need([_btn(dlg, "save")] if _btn(dlg, "save") else [], "CSV Save button").click()
    for _ in range(30):
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            break
        time.sleep(0.2)
    time.sleep(0.3)
    return os.path.isfile(path) and os.path.getsize(path) > 0


MAX_DETAIL_ITEMS = 5          # mismatched data items opened in detail
MAX_DETAIL_LINES = 200        # differing lines returned per item


def _open_detail(result_win, index: int) -> bool:
    """Open 'Detail Verify Result' of row `index` of the result list (Enter on the row)."""
    lv = next((c for c in result_win.descendants() if c.class_name() == "SysListView32"), None)
    if lv is None:
        return False
    lv.set_focus()
    time.sleep(0.2)
    keys = gui._imports()[2]
    keys("{HOME}" + ("{DOWN %d}" % index if index else "") + "{ENTER}", pause=0.03)
    for _ in range(25):
        time.sleep(0.2)
        hier = next((c.window_text() for c in result_win.descendants()
                     if c.class_name() == "Edit" and c.window_text().startswith("Verify Result List")), "")
        if "->" in hier:
            return True
    return False


def _verify_details(app, main, result_win, listing: dict, path: str) -> list[dict]:
    out = []
    keys = gui._imports()[2]
    bad = [i for i, t in enumerate(listing.get("result_list", []))
           if t.get("Verify Result", "").lower() not in ("", "match", "matched")]
    for i in bad[:MAX_DETAIL_ITEMS]:
        row = listing["result_list"][i]
        item = {"object": row.get("Object Type"), "data": row.get("Data(Verify Source)")}
        try:
            if not _open_detail(result_win, i):
                item["error"] = "detail view did not open"
            elif not _export_active_csv(app, main, path):
                item["error"] = "could not export the detail view"
            else:
                item.update(parse_verify_detail(path))
        except Exception as e:                     # detail is extra information only
            item["error"] = str(e)
        out.append(item)
        try:
            keys("%{BACKSPACE}")                   # "Return to Result List" (verify window shortcut)
            time.sleep(0.5)
        except Exception:
            pass
    if len(bad) > MAX_DETAIL_ITEMS:
        out.append({"note": f"{len(bad) - MAX_DETAIL_ITEMS} more mismatched items not opened"})
    return out


def _verify_csv(app, main, result_win, details: bool = True) -> dict:
    """Export the Verify Result window to a temporary CSV, parse it, add the differing lines of
    each mismatched item (Detail Verify Result), close the window."""
    from . import files
    path = str(files.workdir() / "_verify_result.csv")
    try:
        main.child_window(class_name="MDIClient").send_message(0x0222, result_win.handle, 0)  # activate
        time.sleep(0.3)
        if not _export_active_csv(app, main, path):
            return {"verify_summary": None, "error": "could not export the verify result"}
        out = parse_verify_csv(path)
        if details and not out.get("matched"):
            out["details"] = _verify_details(app, main, result_win, out, path)
        return out
    finally:
        try:
            result_win.close()
        except Exception:
            pass
        try:
            os.remove(path)
        except OSError:
            pass


def _read_csv_rows(path: str) -> list[list[str]]:
    with open(path, "rb") as fh:
        raw = fh.read()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("mbcs", "replace")
    import csv
    import io
    return list(csv.reader(io.StringIO(text), delimiter="\t"))


def parse_verify_detail(path: str) -> dict:
    """Detail Verify Result CSV: Line, Step, Verify Source, Step, Verify Destination, Verify Result.
    Returns the summary and only the lines that are not 'Match'."""
    rows = _read_csv_rows(path)
    summary, diffs, header_seen, total, n_diff = None, [], False, 0, 0
    for r in rows:
        if not r or not any(x.strip() for x in r):
            continue
        if not header_seen:
            if len(r) == 1 and r[0].startswith("Verify Result:"):
                summary = r[0].partition(":")[2].strip()
            elif r[0].strip() == "Line":
                header_seen = True
            continue
        r = [x.strip() for x in r] + [""] * 6
        total += 1
        if r[5].lower() in ("match", "matched"):
            continue
        n_diff += 1
        if len(diffs) < MAX_DETAIL_LINES:
            diffs.append({"line": r[0], "source_step": r[1], "source": r[2],
                          "dest_step": r[3], "dest": r[4], "result": r[5]})
    return {"detail_summary": summary, "lines_compared": total, "lines_different": n_diff,
            "differences": diffs, "differences_truncated": n_diff > len(diffs)}


def parse_verify_csv(path: str) -> dict:
    with open(path, "rb") as fh:          # From AGY review: close before os.remove on Windows
        raw = fh.read()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("mbcs", "replace")
    import csv
    import io
    rows = list(csv.reader(io.StringIO(text), delimiter="\t"))
    head, table, header = {}, [], None
    for r in rows:
        if not r or not any(x.strip() for x in r):
            continue
        if header is None and len(r) == 1 and ":" in r[0]:
            k, _, v = r[0].partition(":")
            head[k.strip()] = v.strip()
        elif header is None:
            header = [x.strip() for x in r]
        else:
            table.append(dict(zip(header, [x.strip() for x in r])))
    summary = head.get("Verify Result")
    mism = [t for t in table if t.get("Verify Result", "").lower() not in ("", "match", "matched")]
    return {"verify_summary": summary, "source": head.get("Verify Source"),
            "destination": head.get("Verify Destination"), "result_list": table,
            "matched": bool(summary) and not mism}


BAD_WORDS = ("error", "fail", "unable", "cannot", "no target data", "contact your", "not selected",
             "time over", "not support")
GOOD_WORDS = ("complet", "no difference", "matched", "unmatch", "mismatch", "differ")


def _success(info) -> bool:
    """Only an explicit completion / comparison result counts as success."""
    if not info:
        return False
    text = " ".join(info["text"]).lower()
    return not any(b in text for b in BAD_WORDS) and any(g in text for g in GOOD_WORDS)


def _nothing_selected(out: dict) -> bool:
    msgs = [" ".join(m.get("message", [])) for m in out.get("log", [])]
    return any("no target data" in m.lower() for m in msgs)


def _open_and_run(cmd: int, mode: str, timeout: float, answer_overwrite: bool, items: str) -> dict:
    """Open the dialog, select the items, Execute; one retry if GX says nothing was selected."""
    out = {}
    for attempt in range(2):
        odo, info, err = _open_odo(cmd, mode, items)
        if err:
            return {**err, **(info or {})}
        out = _run(odo, timeout, answer_overwrite, mode)
        out.update(info)
        if not _nothing_selected(out) or attempt == 1:
            break
        time.sleep(1.0)
    if any("04074321" in " ".join(m.get("message", [])) for m in out.get("log", [])) and items != "program":
        out["hint"] = ("This PLC fails while reading PLC Parameter (error 04074321h, typical for "
                       "compatible/clone FX boards). Use items='program'. The PLC may not answer for "
                       "a while after this error: power-cycle it or wait before retrying.")
    return out


@abort.protected  # must not be cut half-way by Esc
def verify_with_plc(items: str = "program", timeout: float = 180) -> dict:
    """Compare the open project with the PLC (items: 'program' or 'parameter+program').
    Nothing is written anywhere."""
    if not enabled():
        return _disabled()
    app, main = _connect()
    bad = _pre(app, main)
    if bad:
        return bad
    project = _project_name(main.window_text())
    out = _open_and_run(CMD_VERIFY, "verify", timeout, answer_overwrite=False, items=items)
    out["project"] = project
    return out


@abort.protected  # must not be cut half-way by Esc
def read_from_plc(backup_path: str = "", items: str = "program", timeout: float = 180) -> dict:
    """Read Parameter + Program from the PLC into a NEW backup .gxw (copy of the open project),
    save it, then reopen the original project. The open project itself is never overwritten."""
    if not enabled():
        return _disabled()
    app, main = _connect()
    bad = _pre(app, main)
    if bad:
        return bad
    title = main.window_text()
    if title.rstrip().endswith("*") or "*]" in title:
        return {"ok": False, "error": "the open project has unsaved changes; save it first"}
    src = _project_path(title)
    if src is None or not os.path.isfile(src):
        return {"ok": False, "error": "cannot find the open project's .gxw file", "title": title}
    if not backup_path:
        from . import files
        stem = os.path.splitext(os.path.basename(src))[0][:12]
        backup_path = str(files.workdir() / f"PLCbk_{stem}_{time.strftime('%m%d%H%M')}.gxw")
    backup_path = os.path.abspath(backup_path)
    if not backup_path.lower().endswith(".gxw"):
        backup_path += ".gxw"
    name_err = gui.check_project_name(backup_path)
    if name_err:
        return {"ok": False, "error": name_err}
    if os.path.exists(backup_path):
        return {"ok": False, "error": f"{backup_path} already exists"}
    os.makedirs(os.path.dirname(backup_path), exist_ok=True)
    # GX Works2 resets the serial speed whenever a project is opened (it is not kept in the
    # .gxw): apply the speed in use again in the copy and in the original. open_project does it
    # with one Transfer Setup visit; the current speed is read only when GXMCP_SERIAL_SPEED is unset.
    speed = os.environ.get("GXMCP_SERIAL_SPEED") or None
    if not speed:
        from . import conn
        try:
            speed = conn.get_connection().get("speed")
        except Exception:
            speed = None
    shutil.copy2(src, backup_path)
    o = gui.open_project(backup_path, serial_speed=speed)
    if not o.get("ok"):
        if o.get("needs_decision"):
            # GX asks to save/discard the open project: never decide for the user - Cancel
            for w in _windows_of(app):
                info = _safe_info(w)
                if "cancel" in [_norm(b) for b in info["buttons"]] and w.handle != main.handle \
                        and info["title"].startswith("MELSOFT"):
                    _close_window(w, _btn(w, "cancel"))
        try:
            os.remove(backup_path)
        except OSError:
            pass
        if o.get("needs_decision"):
            return {"ok": False, "stage": "unsaved", "error": "The open project has unsaved changes. "
                    "Save it first (gx_convert saves, with the user's OK), then call gx_read_from_plc again.",
                    "gx_question": o.get("question") or o.get("prompt")}
        return {"ok": False, "stage": "open_copy", "error": "could not open the backup copy", "detail": o}
    result = None
    try:
        result = _open_and_run(CMD_READ, "read", timeout, answer_overwrite=True,  # our own copy
                               items=items)
        if result.get("ok"):
            s = gui.save_project()
            result["saved"] = bool(s.get("ok"))
            result["steps_read"] = gui._steps(_connect()[1].window_text())
            if not result["saved"]:
                result["ok"] = False
                result["error"] = "read worked but saving the backup copy failed"
                result["save_dialogs"] = s.get("dialogs")
    finally:
        back = gui.open_project(src, serial_speed=speed)
        if not back.get("ok"):
            # the copy has unsaved changes only if the read failed half way: drop them
            back = gui.open_project(src, discard_current=True, serial_speed=speed)
    if not result.get("ok") and bool(back.get("ok")):
        try:                      # a copy without PLC data is not a backup: remove it
            os.remove(backup_path)
            result["backup_removed"] = True
        except OSError:
            pass
    else:
        result["backup_path"] = backup_path
    result.update(original_reopened=bool(back.get("ok")), original=src)
    return result


def _project_path(title: str) -> str | None:
    """Full path of the open project. The title is shortened ("...ife\\Documents\\x.gxw"), so the
    path is resolved through the GX Works2 process's recent-file list when needed."""
    import re
    m = re.search(r"([A-Za-z]:\\[^\[\]]*?\.gxw)", title, re.I)
    if m and os.path.isfile(m.group(1)):
        return m.group(1)
    name = _project_name(title)
    if not name:
        return None
    tail = re.search(r"\.\.\.(.*?\.gxw)", title, re.I)
    tail = tail.group(1) if tail else name + ".gxw"
    for root in _candidate_dirs():
        for dirpath, _dirs, fnames in os.walk(root):
            for f in fnames:
                full = os.path.join(dirpath, f)
                if full.lower().endswith(tail.lower()):
                    return full
            if dirpath.count(os.sep) - root.count(os.sep) > 4:
                _dirs[:] = []
    return None


def _candidate_dirs() -> list[str]:
    home = os.path.expanduser("~")
    from . import files
    out = [str(files.workdir()), os.path.join(home, "Documents"), os.path.join(home, "Desktop"), home]
    return [d for d in dict.fromkeys(out) if os.path.isdir(d)]
