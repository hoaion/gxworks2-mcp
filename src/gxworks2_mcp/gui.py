"""Drive the GX Works2 window directly through Win32 (pywinauto), without screenshots.

Only *offline editing* actions are implemented: typing into the editor, pasting ST,
Convert (F4), reading dialogs and taking a picture of the window.
Nothing here goes online, writes to a PLC, or presses F3 (monitor mode).
"""
from __future__ import annotations

import io
import os
from . import abort
from .abort import time  # sleep() stops on Esc (abort.py)

TITLE_RE = os.environ.get("GXMCP_TITLE_RE", r".*GX Works2.*")
_SPECIAL = set("+^%~(){}[]")


class GuiError(RuntimeError):
    pass


def _imports():
    try:
        from pywinauto import Application, Desktop  # noqa: F401
        from pywinauto.keyboard import send_keys  # noqa: F401
    except Exception as e:  # pragma: no cover - Windows only
        raise GuiError("pywinauto is not available. This tool only works on Windows with the package "
                       "installed (run install.bat).") from e
    from pywinauto import Application, Desktop
    return Application, Desktop, _guarded_send_keys


# ------------------------------------------------------------------ keyboard guard
# send_keys types into WHATEVER window is in front. If GX Works2 is not in front (the AI app was
# clicked, or Windows refused SetForegroundWindow from this background process), an {ESC} lands
# in Claude / Codex and STOPS the running agent ("Stopped" on gx_save_as, 2026-11-24), and other
# keys type into the chat. So every key sequence first makes sure a GX Works2 window is in front,
# and refuses to type otherwise.

def _fg_pid() -> int | None:
    import win32gui  # type: ignore
    import win32process  # type: ignore
    h = win32gui.GetForegroundWindow()
    if not h:
        return None
    try:
        return win32process.GetWindowThreadProcessId(h)[1]
    except Exception:
        return None


_U32: list = []


def _user32():
    """A private user32 handle with HWND-correct prototypes (pywinauto sets its own argtypes
    on ctypes.windll.user32; this one does not touch those)."""
    if not _U32:
        import ctypes
        from ctypes import wintypes as W
        u = ctypes.WinDLL("user32", use_last_error=True)
        H = W.HWND
        for name, args, res in [("GetForegroundWindow", [], H),
                                ("GetWindowThreadProcessId", [H, ctypes.c_void_p], W.DWORD),
                                ("AttachThreadInput", [W.DWORD, W.DWORD, W.BOOL], W.BOOL),
                                ("IsIconic", [H], W.BOOL), ("ShowWindow", [H, ctypes.c_int], W.BOOL),
                                ("BringWindowToTop", [H], W.BOOL), ("SetForegroundWindow", [H], W.BOOL),
                                ("GetLastActivePopup", [H], H), ("IsWindowVisible", [H], W.BOOL),
                                ("IsWindowEnabled", [H], W.BOOL)]:
            f = getattr(u, name)
            f.argtypes, f.restype = args, res
        _U32.append(u)
    return _U32[0]


def _force_foreground(hwnd: int) -> None:
    """SetForegroundWindow that also works from a background process: attach to the input
    queue of the current foreground thread first (Windows' foreground lock)."""
    import ctypes
    u = _user32()
    k = ctypes.windll.kernel32
    fg = u.GetForegroundWindow()
    cur = k.GetCurrentThreadId()
    fgt = u.GetWindowThreadProcessId(fg, None) if fg else 0
    attached = bool(fgt and fgt != cur and u.AttachThreadInput(cur, fgt, True))
    try:
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)                      # SW_RESTORE
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
    finally:
        if attached:
            u.AttachThreadInput(cur, fgt, False)


def ensure_gx_foreground(tries: int = 4) -> bool:
    """True when a window of the GX Works2 process (main frame or one of its dialogs) is in front;
    brings it there if needed. Its open dialog (last active popup) is preferred over the frame."""
    app, main = _connect()
    pid = app.process
    if _fg_pid() == pid:
        return True
    u = _user32()
    for i in range(tries):
        target = u.GetLastActivePopup(main.handle) or main.handle
        if not (u.IsWindowVisible(target) and u.IsWindowEnabled(target)):
            target = main.handle
        try:
            if i >= 2:                                  # last resort: pywinauto's way (moves mouse)
                app.window(handle=target).set_focus()
            else:
                _force_foreground(target)
        except Exception:
            pass
        time.sleep(0.15 + 0.1 * i)
        if _fg_pid() == pid:
            return True
    return False


class background:
    """Context manager for message-only work (menu commands, dialogs driven by WM_SETTEXT /
    BM_CLICK): GX's dialogs still pop up and take the front for a moment, so when the user was
    working in another program, that window is put back in front afterwards."""

    def __enter__(self):
        self.fg = None
        try:
            u = _user32()
            fg = u.GetForegroundWindow()
            app, _ = _connect()
            if fg and _fg_pid() != app.process:
                self.fg = fg
        except Exception:
            pass
        return self

    def __exit__(self, *exc):
        if not self.fg:
            return False
        try:
            u = _user32()
            if u.IsWindowVisible(self.fg) and u.GetForegroundWindow() != self.fg:
                app, _ = _connect()
                if _fg_pid() == app.process:        # only take it back from GX, never from others
                    _force_foreground(self.fg)
        except Exception:
            pass
        return False


def _guarded_send_keys(keys, *args, **kwargs):
    from pywinauto.keyboard import send_keys
    abort.check()                       # Esc pressed by the user: stop before typing more
    if not ensure_gx_foreground():
        raise GuiError("GX Works2 is not the active window and could not be brought to the front, "
                       "so no keys were sent (they would have gone to another program, e.g. Esc "
                       "stops the AI agent). Click the GX Works2 window once, then try again.")
    return send_keys(keys, *args, **kwargs)


def escape_keys(text: str) -> str:
    return "".join("{%s}" % c if c in _SPECIAL else c for c in text)


_conn_cache: dict = {}


def _connect():
    """(app, main) of the GX Works2 main frame. Cached while that window exists: the full
    lookup (find_windows + Application.connect) costs ~0.2 s and edits call it many times."""
    h = _conn_cache.get("h")
    if h:
        try:
            import win32gui  # type: ignore
            if win32gui.IsWindow(h) and win32gui.IsWindowVisible(h) and _is_main_frame(h):
                return _conn_cache["app"], _conn_cache["main"]
        except Exception:
            pass
        _conn_cache.clear()
    app, main = _connect_slow()
    _conn_cache.update(h=main.handle, app=app, main=main)
    return app, main


def _is_main_frame(h) -> bool:
    """The GX Works2 main frame, not the Help viewer ("GX Works2 Help - [...]", GD2HelpClass)."""
    try:
        import win32gui  # type: ignore
        t = win32gui.GetWindowText(h)
        return ("GX Works2" in t and not t.startswith("GX Works2 Help")
                and "help" not in win32gui.GetClassName(h).lower())
    except Exception:
        return False


def _connect_slow():
    Application, Desktop, _ = _imports()
    from pywinauto import findwindows
    handles = findwindows.find_windows(title_re=TITLE_RE, visible_only=True, top_level_only=True)
    if not handles:
        raise GuiError("GX Works2 window not found. Open GX Works2 and the project first.")

    def area(h):
        try:
            r = findwindows.find_element(handle=h).rectangle
            return r.width() * r.height()
        except Exception:
            return 0
    # The "GX Works2 Help - [...]" viewer is a separate process whose title also matches: a
    # command id sent there runs a Help command (1024 = Print). Prefer the MELSOFT main frame.
    main_frames = [h for h in handles if _is_main_frame(h)]
    if not main_frames:
        raise GuiError("GX Works2 main window not found (only other GX Works2 windows such as "
                       "Help are open). Open GX Works2 and the project first.")
    h = max(main_frames, key=area)  # the main frame is the largest visible match
    app = Application(backend="win32").connect(handle=h)
    main = app.window(handle=h)
    return app, main


def _need(items, what: str):
    """First element of an iterable of controls, or a GuiError naming what is missing
    (instead of a bare StopIteration from next())."""
    for it in items:
        return it
    raise GuiError(f"GX Works2 window layout not as expected: {what} not found")


def _windows_of(app):
    _, Desktop, _ = _imports()
    import win32gui  # type: ignore
    import win32process  # type: ignore
    pid = app.process
    hwnds = []

    def cb(h, _):
        try:
            if win32gui.IsWindowVisible(h) and win32process.GetWindowThreadProcessId(h)[1] == pid:
                hwnds.append(h)
        except Exception:
            pass
        return True

    win32gui.EnumWindows(cb, None)
    out = []
    for h in hwnds:                 # windows can close while we look at them: skip those
        try:
            out.append(Desktop(backend="win32").window(handle=h).wrapper_object())
        except Exception:
            pass
    return out


def _dialog_info(w) -> dict:
    texts, buttons = [], []
    try:
        for c in w.descendants():
            cls = c.friendly_class_name()
            t = (c.window_text() or "").strip()
            if not t:
                continue
            if cls == "Button":
                buttons.append(t)
            elif cls in ("Static", "Edit", "ListBox", "ListView"):
                texts.append(t)
    except Exception:
        pass
    try:
        title, cls = w.window_text(), w.class_name()
    except Exception:               # the window closed while we looked at it (sim start boxes)
        title, cls = "", ""
    return {"title": title, "class": cls, "text": texts[:30], "buttons": buttons[:15]}


def _meaningful(d: dict) -> bool:
    return bool(d["title"] or d["text"] or d["buttons"])


def dialogs() -> list[dict]:
    app, main = _connect()
    mh = main.handle
    return [d for d in (_dialog_info(w) for w in _windows_of(app) if w.handle != mh) if _meaningful(d)]


def status() -> dict:
    app, main = _connect()
    info = {"main_title": main.window_text(), "pid": app.process, "editors": [], "active_editor": None}
    try:
        mdi = main.child_window(class_name="MDIClient")
        kids = [c for c in mdi.children() if c.is_visible()]
        info["editors"] = [c.window_text() for c in kids]
        if kids:
            # the first child in Z-order is the active one
            info["active_editor"] = kids[0].window_text()
    except Exception as e:
        info["editors_error"] = str(e)
    info["dialogs"] = [d for d in (_dialog_info(w) for w in _windows_of(app) if w.handle != main.handle)
                       if _meaningful(d)]
    try:
        info["simulation_running"] = simulator_running()
    except Exception:
        info["simulation_running"] = None
    info["mode"] = ("monitor" if "monitor" in info["main_title"].lower()
                    else "write" if "write" in info["main_title"].lower()
                    else "read" if "read" in info["main_title"].lower() else "unknown")
    info["editors"] = [e for e in info["editors"] if e]
    return info


def screenshot_png(max_width: int = 1600) -> bytes:
    _, main = _connect()
    main.set_focus()
    time.sleep(0.3)
    img = main.capture_as_image()
    if img.width > max_width:
        h = int(img.height * max_width / img.width)
        img = img.resize((max_width, h))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _focus_editor(main, ensure_write_mode: bool, focus: bool = True) -> str:
    """Make the program editor the active MDI child. focus=False (message-only tools: menu
    commands, dialogs filled by WM_SETTEXT/BM_CLICK) leaves GX Works2 in the background so the
    user can keep working in other windows; keyboard tools need focus=True."""
    try:
        import win32gui  # type: ignore
        already = win32gui.GetForegroundWindow() == main.handle
    except Exception:
        already = False
    if focus and not already:           # set_focus + settle only when GX is not in front
        main.set_focus()
        time.sleep(0.2)
    title = ""
    try:
        mdi = main.child_window(class_name="MDIClient")
        kids = [c for c in mdi.children() if c.is_visible() and c.class_name() != "#32770"]
        if not kids:
            raise GuiError("No editor window is open. Open the program (POU) you want to edit first.")
        # prefer a program editor ("[PRG]Write MAIN ...") over comment / monitor windows
        prog = [c for c in kids if c.window_text().startswith("[")]
        target = prog[0] if prog else kids[0]
        if prog and target.handle != kids[0].handle:
            mdi.send_message(0x0222, target.handle, 0)      # WM_MDIACTIVATE
            time.sleep(0.2)
        title = target.window_text()
        if focus:
            target.set_focus()
    except GuiError:
        raise
    except Exception:
        pass
    if ensure_write_mode and "Read" in title:
        if not focus:
            return _focus_editor(main, ensure_write_mode, focus=True)
        _, _, send_keys = _imports()
        send_keys("{F2}")  # Write mode (offline editing only)
        time.sleep(0.3)
    return title


def _blocking_dialogs(app, main, baseline: set | None = None) -> list[dict]:
    """Standard dialogs (#32770) of GX Works2, plus any window that appeared after `baseline`.

    Floating panes (Navigation, Output, ...) existing before an action are not treated as dialogs.
    """
    out = []
    for w in _windows_of(app):
        if w.handle == main.handle:
            continue
        is_new = baseline is not None and w.handle not in baseline
        if w.class_name() == "#32770" or is_new:
            out.append(_dialog_info(w))
    return out


def _handles(app) -> set:
    return {w.handle for w in _windows_of(app)}


EDIT_POS_ERR = "edit position is incorrect"


def _dismiss_edit_position_error(app, main) -> bool:
    """Close an 'Edit position is incorrect' message and any leftover Enter Symbol box."""
    hit = False
    for w in _windows_of(app):
        if w.handle == main.handle:
            continue
        info = _dialog_info(w)
        if any(EDIT_POS_ERR in t.lower() for t in info["text"]):
            ok = next((c for c in w.descendants() if c.friendly_class_name() == "Button"
                       and _norm(c.window_text()) == "ok"), None)
            _close_window(w, ok)
            hit = True
    _close_symbol_boxes(app, main)
    return hit


def goto_position(where: str) -> dict:
    """Put the ladder cursor on column 0 of the right row.

    start : first row of the program, a blank row is inserted so nothing is overwritten
    end   : the END row (new rungs are inserted just before END)
    next_rung / prev_rung [n] : first row of the n-th next / previous ladder block
            (Ctrl+Alt+PgDn / Ctrl+Alt+PgUp, "Jump to Next/Previous Ladder Block Start")
    Ctrl+Home / Ctrl+End / Ctrl+Alt+PgUp/PgDn land on the step-number gutter, Home moves
    there too, and one Right puts the cursor on column 0.
    """
    app, main = _connect()
    _, _, send_keys = _imports()
    _close_symbol_boxes(app, main)
    _focus_editor(main, ensure_write_mode=True)
    send_keys("{ESC}")
    time.sleep(0.2)
    parts = (where or "").split()
    if parts and parts[0] in ("next_rung", "prev_rung"):
        n = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
        if not 1 <= n <= 500:
            raise GuiError("rung count must be 1..500")
        base = _handles(app)
        key = "^%{PGDN}" if parts[0] == "next_rung" else "^%{PGUP}"
        send_keys(key * n, pause=0.05)
        time.sleep(0.3)
        dlg = _blocking_dialogs(app, main, base)
        if dlg:      # e.g. a question about unconverted ladders: leave it to the user/agent
            return {"ok": False, "position": where, "dialog": dlg[0],
                    "hint": "Convert first (gx_convert), or answer with gx_dismiss_dialog."}
        send_keys("{HOME}{RIGHT}")
        time.sleep(0.2)
        return {"ok": True, "position": where, "moved": n}
    if where == "end":
        send_keys("^{END}")
        time.sleep(0.3)
        send_keys("{HOME}")
        time.sleep(0.2)
        send_keys("{RIGHT}")
    elif where == "start":
        send_keys("^{HOME}")
        time.sleep(0.3)
        send_keys("{RIGHT}")
        time.sleep(0.2)
        send_keys("+{INSERT}")  # insert a blank line so the first rung is not overwritten
    else:
        raise GuiError("position must be 'start', 'end', 'next_rung [n]', 'prev_rung [n]' or 'cursor'")
    time.sleep(0.4)
    hit = _dismiss_edit_position_error(app, main)
    return {"ok": not hit, "position": where}


def type_lines(lines: list[str], line_delay: float = 0.35, key_delay: float = 0.01,
               ensure_write_mode: bool = True, position: str = "cursor") -> dict:
    """Type each line into the active editor and press Enter.

    In the ladder editor, typing opens the instruction input box; Enter places it.
    Stops at the first unexpected dialog (e.g. an input error) and reports it.
    """
    app, main = _connect()
    _, _, send_keys = _imports()
    _close_symbol_boxes(app, main)
    _dismiss_edit_position_error(app, main)
    pre = _blocking_dialogs(app, main)
    if pre:
        raise GuiError(f"A dialog is already open in GX Works2, close it first: {pre[0]['title']}")
    pos_info = None
    if position and position != "cursor":
        pos_info = goto_position(position)
    editor = _focus_editor(main, ensure_write_mode)
    baseline = _handles(app)
    done = 0
    retried = False
    i = 0
    while i < len(lines):
        line = lines[i]
        send_keys(escape_keys(line), with_spaces=True, pause=key_delay)
        time.sleep(0.1)
        send_keys("{ENTER}")
        time.sleep(line_delay)
        # the instruction input box closes after Enter; anything still open is an error dialog
        dlg = _blocking_dialogs(app, main, baseline)
        if dlg:
            pos_err = any(EDIT_POS_ERR in t.lower() for d in dlg for t in d["text"])
            if pos_err:
                _dismiss_edit_position_error(app, main)
                if not retried and done == 0 and position == "end":
                    # only safe case: re-place on the END row (nothing can be overwritten) and retry once
                    retried = True
                    goto_position("end")
                    _focus_editor(main, ensure_write_mode=False)
                    baseline = _handles(app)
                    continue
            return {"ok": False, "editor": editor, "typed": done, "failed_line": line,
                    "dialog": dlg[0], "auto_dismissed": pos_err, "position": pos_info,
                    "hint": "Cursor is not on an editable cell. Use position='end' or 'start', "
                            "or move the cursor with gx_send_keys, then resume from failed_line."
                            if pos_err else
                            "Dismiss the dialog (gx_dismiss_dialog), fix the line and continue from failed_line."}
        done += 1
        i += 1
    return {"ok": True, "editor": editor, "typed": done, "position": pos_info, "retried_position": retried}


# ------------------------------------------------------------------ grid (branch) ladder entry

class _StepFail(Exception):
    def __init__(self, step: str, dialog: dict | None = None, note: str | None = None):
        super().__init__(step)
        self.step, self.dialog, self.note = step, dialog, note


def _find_box(app, prefix: str, timeout: float = 2.5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for w in _windows_of(app):
            try:
                if w.window_text().strip().startswith(prefix):
                    return w
            except Exception:
                pass
        time.sleep(0.1)
    return None


class _GridTyper:
    """Draws one rung cell by cell. Tracks the cursor row relative to the rung's first row;
    columns are always set absolutely (HOME + RIGHT puts the cursor on column 0)."""

    def __init__(self, app, main, step_delay: float):
        self.app, self.main = app, main
        _, _, self.keys = _imports()
        self.delay = step_delay
        self.row = 0
        self.baseline = _handles(app)
        self.log: list[str] = []

    def _check(self, step: str):
        dlg = _blocking_dialogs(self.app, self.main, self.baseline)
        if dlg:
            raise _StepFail(step, dlg[0])

    def col(self, c: int):
        self.keys("{HOME}{RIGHT %d}" % (c + 1))
        time.sleep(0.12)

    def to_row(self, r: int):
        d = r - self.row
        if d:
            self.keys("{%s %d}" % ("DOWN" if d > 0 else "UP", abs(d)))
            time.sleep(0.12)
        self.row = r

    def new_row(self):
        """Insert a blank line at the cursor row (pushes END / following rungs down)."""
        self.col(0)
        self.keys("+{INSERT}")
        time.sleep(0.25)
        self._check("insert row")

    def type_cell(self, text: str, is_coil: bool):
        self.keys(escape_keys(text), with_spaces=True, pause=0.01)
        time.sleep(0.1)
        self.keys("{ENTER}")
        time.sleep(self.delay)
        self.log.append(text)
        self._check(text)
        if is_coil:
            self.row += 1      # GX moves the cursor to column 0 of the next line after a coil

    def line_box(self, key: str, prefix: str, count: int, what: str):
        self.keys(key)
        w = _find_box(self.app, prefix)
        if w is None:
            raise _StepFail(what, note=f"'{prefix}' input box did not appear")
        edit = next((c for c in w.descendants() if c.friendly_class_name() == "Edit"), None)
        ok = next((c for c in w.descendants() if c.friendly_class_name() == "Button"
                   and _norm(c.window_text()) == "ok"), None)
        if edit is None or ok is None:
            _close_window(w)
            raise _StepFail(what, note=f"unexpected '{prefix}' box layout")
        edit.set_edit_text(str(count))
        time.sleep(0.05)
        ok.click()
        time.sleep(0.25)
        if _exists(w):
            _close_window(w)
            raise _StepFail(what, note=f"'{prefix}' box did not accept {count}")
        _focus_editor(self.main, ensure_write_mode=False)
        self.log.append(what)
        self._check(what)

    # Ctrl+Right: draw a horizontal line on the cursor cell, cursor moves one cell right.
    # Ctrl+Down : draw a vertical line on the LEFT edge of the cursor cell (row r -> r+1),
    #             cursor moves one row down. No input box -> much faster than F9 / Shift+F9.
    # Both keys TOGGLE (an existing line is erased), so they are only used on cells this typer
    # has just created. GXMCP_LINE_DIALOG=1 falls back to the F9 / Shift+F9 input boxes.
    use_ctrl_lines = os.environ.get("GXMCP_LINE_DIALOG", "") not in ("1", "true", "yes")

    def hline(self, r: int, c: int, n: int):
        what = f"hline r{r}c{c}x{n}"
        if not self.use_ctrl_lines:
            self.line_box("{F9}", "Enter HLine", n, what)
            return
        self.keys("^{RIGHT}" * n, pause=0.03)
        time.sleep(0.1)
        self.log.append(what)
        self._check(what)

    def vlines(self, cells) -> None:
        here = None                                   # (row, col) of the cursor after Ctrl+Down
        for (r, c) in sorted(cells, key=lambda rc: (rc[1], rc[0])):   # column by column, top down
            what = f"vline r{r}c{c}"
            if not self.use_ctrl_lines:
                self.to_row(r)
                self.col(c)
                self.line_box("+{F9}", "Enter VLine", 1, what)
                continue
            if here != (r, c):
                self.to_row(r)
                self.col(c)
            self.keys("^{DOWN}", pause=0.03)
            time.sleep(0.08)
            self.row = r + 1
            here = (r + 1, c)
            self.log.append(what)
            self._check(what)

    def rung(self, grid) -> None:
        for r in range(grid.rows):
            if r > 0:
                self.to_row(r)
                self.new_row()
            for c, item in grid.row_items(r):
                kind, val = item
                self.col(c)
                if kind == "hline":
                    self.hline(r, c, val)
                else:
                    self.type_cell(val, kind == "coil")
                    if kind == "coil":
                        self.row = r + 1
        self.vlines(grid.vlines)
        self.to_row(grid.rows)       # first line after the rung
        self.col(0)


def enter_grids(grids: list, position: str = "end", step_delay: float = 0.35) -> dict:
    """Type rungs given as layout.Grid objects. position: end | start | cursor."""
    app, main = _connect()
    _close_symbol_boxes(app, main)
    _dismiss_edit_position_error(app, main)
    pre = _blocking_dialogs(app, main)
    if pre:
        raise GuiError(f"A dialog is already open in GX Works2, close it first: {pre[0]['title']}")
    pos_info = goto_position(position) if position in ("end", "start") else None
    if pos_info is not None and not pos_info["ok"]:
        raise GuiError(f"Could not place the cursor at '{position}'")
    editor = _focus_editor(main, ensure_write_mode=True)
    done = 0
    t = None
    for i, g in enumerate(grids):
        try:
            if i > 0 and position != "end":
                # the cursor is on the first line after the previous rung (an existing rung):
                # open a blank line so nothing is overwritten. In "end" mode it is the END line,
                # where typing inserts by itself. (Ctrl+End is not used between rungs: GX Works2
                # refuses to jump while unconverted ladders exist.)
                t.new_row()
            t = _GridTyper(app, main, step_delay)
            t.rung(g)
        except _StepFail as e:
            pos_err = bool(e.dialog) and any(EDIT_POS_ERR in x.lower() for x in e.dialog["text"])
            if pos_err:
                _dismiss_edit_position_error(app, main)
            _close_symbol_boxes(app, main)
            return {"ok": False, "editor": editor, "rungs_done": done, "failed_rung": i + 1,
                    "failed_step": e.step, "dialog": e.dialog, "note": e.note,
                    "typed_in_failed_rung": t.log if t else [],
                    "hint": "The failed rung is partly drawn and not converted. Close any dialog "
                            "(gx_dismiss_dialog), remove the partial rung (gx_send_keys CTRL+Z, or "
                            "SHIFT+DELETE on its lines), then resume with start_rung=failed_rung."}
        except GuiError:
            raise
        done += 1
    return {"ok": True, "editor": editor, "rungs_done": done, "position": pos_info}


def _set_clipboard(text: str) -> str | None:
    import win32clipboard  # type: ignore
    win32clipboard.OpenClipboard()
    try:
        try:
            old = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
        except Exception:
            old = None
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_UNICODETEXT, text)
    finally:
        win32clipboard.CloseClipboard()
    return old


def paste_text(text: str, replace_all: bool = False, ensure_write_mode: bool = True) -> dict:
    app, main = _connect()
    _, _, send_keys = _imports()
    _close_symbol_boxes(app, main)
    if _blocking_dialogs(app, main):
        raise GuiError("A dialog is open in GX Works2, close it first.")
    editor = _focus_editor(main, ensure_write_mode)
    baseline = _handles(app)
    old = _set_clipboard(text.replace("\r\n", "\n").replace("\n", "\r\n"))
    if replace_all:
        send_keys("^a")
        time.sleep(0.2)
    send_keys("^v")
    time.sleep(0.8)
    if old is not None:
        try:
            _set_clipboard(old)
        except Exception:
            pass
    return {"ok": True, "editor": editor, "chars": len(text), "dialogs": _blocking_dialogs(app, main, baseline)}


def convert(wait: float = 3.0) -> dict:
    """Press F4 (Convert) on the active editor and report dialogs that appear."""
    app, main = _connect()
    _, _, send_keys = _imports()
    editor = _focus_editor(main, ensure_write_mode=False)
    baseline = _handles(app)
    send_keys("{F4}")
    deadline = time.time() + wait
    seen = []
    while time.time() < deadline:
        time.sleep(0.4)
        seen = _blocking_dialogs(app, main, baseline)
        if seen:
            break
    return {"editor_before": editor, "dialogs": seen, "status": status()}


def _exists(w) -> bool:
    """True while the window handle is still a visible window (checked twice, 0.5 s apart)."""
    try:
        import win32gui  # type: ignore
        for _ in range(2):
            if win32gui.IsWindow(w.handle) and win32gui.IsWindowVisible(w.handle):
                return True
            time.sleep(0.5)
        return False
    except Exception:
        try:
            return w.exists() and w.is_visible()
        except Exception:
            return False


def _close_window(w, button=None) -> bool:
    """Close a dialog: BM_CLICK, then a real mouse click, then WM_CLOSE. Returns True if gone."""
    attempts = []
    if button is not None:
        attempts += [lambda: button.click(), lambda: button.click_input()]
    attempts += [lambda: w.close()]
    for a in attempts:
        try:
            a()
        except Exception:
            pass
        time.sleep(0.4)
        if not _exists(w):
            return True
    return False


def dismiss_dialog(button: str = "OK") -> dict:
    app, main = _connect()
    for w in _windows_of(app):
        if w.handle == main.handle:
            continue
        for c in w.descendants():
            if c.friendly_class_name() == "Button" and c.window_text().replace("&", "").strip().lower() == button.lower():
                info = _dialog_info(w)
                gone = _close_window(w, c)
                return {"ok": gone, "closed": info if gone else None,
                        "error": None if gone else "dialog is still open"}
    raise GuiError(f"No open dialog with a '{button}' button.")


def _close_symbol_boxes(app, main) -> int:
    """Close leftover ladder 'Enter Symbol' input boxes (modeless) before typing."""
    n = 0
    for w in _windows_of(app):
        try:
            hit = w.handle != main.handle and w.window_text().strip() in ("Enter Symbol", "Ladder Input")
        except Exception:
            continue                # closed meanwhile
        if hit and _close_window(w):
            n += 1
    return n


# ------------------------------------------------------------------ safe keys / clearing

# Only offline editing keys. F3 (monitor), online/write-to-PLC shortcuts are not on this list.
SAFE_KEYS = {
    "UP": "{UP}", "DOWN": "{DOWN}", "LEFT": "{LEFT}", "RIGHT": "{RIGHT}",
    "HOME": "{HOME}", "END": "{END}", "CTRL+HOME": "^{HOME}", "CTRL+END": "^{END}",
    "PGUP": "{PGUP}", "PGDN": "{PGDN}", "ENTER": "{ENTER}", "ESC": "{ESC}",
    "DELETE": "{DELETE}", "BACKSPACE": "{BACKSPACE}", "SHIFT+DELETE": "+{DELETE}",
    "SHIFT+INSERT": "+{INSERT}", "INSERT": "{INSERT}", "F2": "{F2}", "F4": "{F4}",
    "CTRL+Z": "^z", "CTRL+Y": "^y",
    "SHIFT+UP": "+{UP}", "SHIFT+DOWN": "+{DOWN}", "SHIFT+LEFT": "+{LEFT}", "SHIFT+RIGHT": "+{RIGHT}",
    "SHIFT+CTRL+END": "+^{END}", "SHIFT+END": "+{END}",
    "F5": "{F5}", "F6": "{F6}", "F7": "{F7}", "F9": "{F9}",
    "SHIFT+F5": "+{F5}", "SHIFT+F6": "+{F6}", "SHIFT+F9": "+{F9}", "CTRL+F9": "^{F9}", "CTRL+F10": "^{F10}",
}


def send_safe_keys(keys: list[str], delay: float = 0.15) -> dict:
    """Send a sequence of whitelisted editing keys to the active editor."""
    # Cursor placement: "POS:END" / "POS:START"
    if keys and keys[0].upper().startswith("POS:"):
        return goto_position(keys[0].split(":", 1)[1].strip().lower())
    # Project commands: "PROJ:OPEN <path>", "PROJ:OPEN_DISCARD <path>", "PROJ:SAVE"
    if keys and keys[0].upper().startswith("PROJ:"):
        out = []
        for k in keys:
            ku = k.strip().upper()
            if ku.startswith("PROJ:OPEN_DISCARD "):
                out.append(open_project(k.strip()[len("PROJ:OPEN_DISCARD "):].strip().strip('"'), True))
            elif ku.startswith("PROJ:OPEN "):
                out.append(open_project(k.strip()[len("PROJ:OPEN "):].strip().strip('"'), False))
            elif ku.startswith("PROJ:SAVEAS "):
                out.append(save_as(k.strip()[len("PROJ:SAVEAS "):].strip().strip('"')))
            elif ku == "PROJ:SAVE":
                out.append(save_project())
            else:
                raise GuiError(f"Unknown project command {k}")
        return {"ok": all(o.get("ok") for o in out), "results": out}
    app, main = _connect()
    _, _, send_keys = _imports()
    _close_symbol_boxes(app, main)
    # Simulation commands routed through this tool: "SIM:START", "SIM:STOP", "SIM:SET X0 ON"
    if keys and keys[0].upper().startswith("SIM:"):
        out = []
        for k in keys:
            ku = k.upper().strip()
            if ku == "SIM:START":
                out.append(sim_start())
            elif ku == "SIM:STOP":
                out.append(sim_stop())
            elif ku.startswith("SIM:SETBITS "):
                vals = {}
                for part in k.strip()[len("SIM:SETBITS "):].split():
                    dev, _, v = part.partition("=")
                    vals[dev] = v.upper() in ("1", "ON", "TRUE")
                out.append(sim_set_bits(vals))
            elif ku == "SIM:CLOSEMODIFY":
                app2, main2 = _connect()
                w = next((w for w in _windows_of(app2) if w.window_text().strip() == "Modify Value"), None)
                if w is not None:
                    btn = next((c for c in w.descendants() if c.friendly_class_name() == "Button"
                                and _norm(c.window_text()) == "close"), None)
                    _close_window(w, btn)
                out.append({"ok": True})
            elif ku.startswith("SIM:SET "):
                parts = ku.split()
                out.append(sim_set_bit(parts[1], parts[2] in ("ON", "1", "TRUE")))
            else:
                raise GuiError(f"Unknown simulation command {k}")
        return {"ok": all(o.get("ok") for o in out), "results": out}
    bad = [k for k in keys if k.upper() not in SAFE_KEYS]
    if bad:
        raise GuiError(f"Keys not allowed: {bad}. Allowed: {sorted(SAFE_KEYS)}")
    editor = _focus_editor(main, ensure_write_mode=False)
    baseline = _handles(app)
    for k in keys:
        send_keys(SAFE_KEYS[k.upper()])
        time.sleep(delay)
        dlg = _blocking_dialogs(app, main, baseline)
        if dlg:
            return {"ok": False, "editor": editor, "stopped_at": k, "dialog": dlg[0]}
    return {"ok": True, "editor": editor, "sent": len(keys), "status": status()}


def _steps(title: str) -> int | None:
    import re
    m = re.search(r"(\d+)\s*Step", title or "")
    return int(m.group(1)) if m else None


def clear_program(max_rows: int = 500) -> dict:
    """Delete every rung of the active program (offline), leaving only END, then Convert."""
    app, main = _connect()
    _, _, send_keys = _imports()
    _close_symbol_boxes(app, main)
    if _blocking_dialogs(app, main):
        raise GuiError("A dialog is open in GX Works2, close it first.")
    _focus_editor(main, ensure_write_mode=True)
    baseline = _handles(app)
    send_keys("{ESC}")
    send_keys("^{HOME}")
    time.sleep(0.3)
    deleted = 0
    for _ in range(max_rows):
        before = main.window_text()
        send_keys("+{DELETE}")  # delete line at cursor
        time.sleep(0.15)
        dlg = _blocking_dialogs(app, main, baseline)
        if dlg:
            # "cannot delete END" style message means we are done
            for w in _windows_of(app):
                if w.handle not in baseline:
                    try:
                        w.close()
                    except Exception:
                        pass
            break
        deleted += 1
        if deleted % 10 == 0 or main.window_text() == before:
            send_keys("{F4}")  # convert to refresh the step count
            time.sleep(0.8)
            if _steps(main.window_text()) == 1:
                break
    send_keys("{F4}")
    time.sleep(1.0)
    # Ctrl+Home lands on the step-number gutter; one Right puts the cursor on column 0
    send_keys("^{HOME}")
    time.sleep(0.2)
    send_keys("{RIGHT}")
    time.sleep(0.2)
    title = main.window_text()
    return {"ok": _steps(title) == 1, "lines_deleted": deleted, "title": title,
            "dialogs": _blocking_dialogs(app, main, baseline)}


# ------------------------------------------------------------------ simulation (GX Simulator2 only)

# Menu commands are sent as WM_COMMAND with the item's command ID instead of clicking the menu
# bar: clicking by screen position is unreliable (DPI scaling once opened the Online menu
# instead of Debug). IDs come from the menu resources in GPPW2\GD2_RC_1252.dll (GX Works2 1.x).
# ONLY these commands can be sent; Online (Read/Write/Verify PLC, 1043-1045...) never.
CMD_PROJECT_NEW = 1023         # Project > New...
CMD_PROJECT_OPEN = 1024        # Project > Open...
CMD_PROJECT_SAVE = 1026        # Project > Save
CMD_PROJECT_SAVE_AS = 1027     # Project > Save As...
CMD_WRITE_MODE = 512           # Edit > Ladder Edit Mode > Write Mode (offline editing)
CMD_SIM_START_STOP = 1677      # Debug > Start/Stop Simulation
CMD_MODIFY_VALUE = 1273        # Debug > Modify Value...
ALLOWED_COMMANDS = {CMD_PROJECT_NEW, CMD_PROJECT_OPEN, CMD_PROJECT_SAVE, CMD_PROJECT_SAVE_AS,
                    CMD_WRITE_MODE, CMD_SIM_START_STOP, CMD_MODIFY_VALUE}


def _command(main, cmd_id: int) -> None:
    """Run a whitelisted GX Works2 menu command (same as choosing the menu item)."""
    if cmd_id not in ALLOWED_COMMANDS:
        raise GuiError(f"menu command {cmd_id} is not allowed")
    import win32con  # type: ignore
    import win32gui  # type: ignore
    win32gui.PostMessage(main.handle, win32con.WM_COMMAND, cmd_id, 0)


# Online > Write to PLC is only reachable through plc_write.write_to_plc (opt-in, guarded).
_ONLINE_TOKEN = object()
_ONLINE_COMMANDS = {1043: "write", 1044: "read", 1045: "read"}   # Write / Verify / Read from PLC


def _post_online_command(main, cmd_id: int, _token=None) -> None:
    if _token is not _ONLINE_TOKEN or cmd_id not in _ONLINE_COMMANDS:
        raise GuiError("online commands are only available through gx_write_to_plc / "
                       "gx_verify_with_plc / gx_read_from_plc")
    import os
    write_on = os.environ.get("GXMCP_PLC_WRITE_ENABLE") == "1"
    read_on = write_on or os.environ.get("GXMCP_PLC_READ_ENABLE") == "1"
    if _ONLINE_COMMANDS[cmd_id] == "write" and not write_on:
        raise GuiError("writing to a real PLC is disabled (GXMCP_PLC_WRITE_ENABLE is not 1)")
    if _ONLINE_COMMANDS[cmd_id] == "read" and not read_on:
        raise GuiError("reading/verifying a real PLC is disabled "
                       "(set GXMCP_PLC_READ_ENABLE=1 or GXMCP_PLC_WRITE_ENABLE=1)")
    import win32con  # type: ignore
    import win32gui  # type: ignore
    win32gui.PostMessage(main.handle, win32con.WM_COMMAND, cmd_id, 0)


def _norm(t: str) -> str:
    t = (t or "").replace("&", "").split("\t")[0].strip()
    return t[:-3].strip().lower() if t.endswith("...") else t.lower()


def simulator_running() -> bool:
    # plain EnumWindows: pywinauto's Desktop().windows() raises InvalidWindowHandle when a
    # simulator window closes while it is being listed (seen 2026-11-24)
    import win32gui
    found = []

    def cb(h, _):
        try:
            if win32gui.IsWindowVisible(h) and "GX Simulator2" in win32gui.GetWindowText(h):
                found.append(h)
                return False
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass                    # EnumWindows reports the early stop (callback False) as an error
    return bool(found)


def sim_set_bit(device: str, on: bool) -> dict:
    """Set a bit device ON/OFF in an open Debug > Modify Value dialog.
    Refuses unless GX Simulator2 is running (status bar shows Simulation)."""
    if not simulator_running():
        raise GuiError("GX Simulator2 is not running. Device changes are only allowed in simulation.")
    app, main = _connect()
    dlg = next((w for w in _windows_of(app) if w.window_text().strip() == "Modify Value"), None)
    if dlg is None:
        raise GuiError("Modify Value dialog is not open; use gx_sim_set_bits.")
    edits = [c for c in dlg.descendants() if c.friendly_class_name() == "Edit"]
    if not edits:
        return {"ok": False, "error": "no input field", "dialog": _dialog_info(dlg)}
    edits[0].set_edit_text(device)
    time.sleep(0.3)
    want = "on" if on else "off"
    btn = next((c for c in dlg.descendants() if c.friendly_class_name() == "Button"
                and _norm(c.window_text()) == want), None)
    if btn is None:
        return {"ok": False, "error": f"no '{want}' button", "dialog": _dialog_info(dlg)}
    baseline = _handles(app)

    def rows_now():
        for c in dlg.descendants():
            if c.friendly_class_name() == "ListView":
                try:
                    return [[c.get_item(i, j).text() for j in range(c.column_count())]
                            for i in range(c.item_count())]
                except Exception:
                    return []
        return []

    def applied(rows):
        # newest execution is the first row: [device, type, value]
        return bool(rows) and rows[0][0].upper() == device.upper() and rows[0][-1].upper() == want.upper()

    rows, popups = [], []
    for attempt in range(2):          # a click is sometimes swallowed: verify and retry once
        try:
            btn.click()
        except Exception:
            btn.click_input()
        for _ in range(8):
            time.sleep(0.25)
            popups = [d for d in _blocking_dialogs(app, main, baseline) if d["title"] != "Modify Value"]
            rows = rows_now()
            if popups or applied(rows):
                break
        if popups or applied(rows):
            break
        edits[0].set_edit_text(device)
        time.sleep(0.3)
    ok = not popups and applied(rows)
    return {"ok": ok, "device": device, "set": want, "execution_result": rows[:4], "popups": popups,
            **({} if ok else {"error": "value change not confirmed in the Modify Value list"})}



# ------------------------------------------------------------------ project open / save

GD2_CANDIDATES = [
    r"C:\Program Files (x86)\MELSOFT\GPPW2\GD2.exe",
    r"C:\Program Files\MELSOFT\GPPW2\GD2.exe",
]


def _gx_running() -> bool:
    try:
        _connect()
        return True
    except GuiError:
        return False


def _title_has_file(title: str, name: str) -> bool:
    """True when the window title shows exactly this project file (not just a prefix of it)."""
    import re
    t = (title or "").lower()
    n = name.lower()
    if not n.endswith(".gxw"):
        n += ".gxw"
    return re.search(r"(^|[\\ ])" + re.escape(n) + r"(\s+-\s|\s*$)", t) is not None


def _wait_title(stem: str, timeout: float) -> str | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(1.0)
        try:
            _, main = _connect()
            t = main.window_text()
            if _title_has_file(t, stem):
                return t
        except GuiError:
            pass
    return None


def _discard_answer(info: dict) -> str | None:
    """Which button discards changes? 'Save ...?' -> No, 'Discard ...?' -> Yes, else unknown."""
    text = " ".join(info["text"]).lower()
    if "discard" in text:
        return "yes"
    if "save" in text:
        return "no"
    return None


def _keep_answer(info: dict) -> str | None:
    """Which button keeps the current project as it is (aborts the open/new)?
    'Save ...?' (Yes/No/Cancel) -> Cancel, 'Discard unconverted ...?' (Yes/No) -> No."""
    btns = [_norm(b) for b in info["buttons"]]
    if "cancel" in btns:
        return "cancel"
    if "discard" in " ".join(info["text"]).lower() and "no" in btns:
        return "no"
    return None


DECISION_HINT = ("The current project has unsaved/unconverted changes. GX Works2's question was "
                 "answered so that NOTHING was lost (current project kept, still open). Ask the "
                 "user, then call again with save_current=True (convert + save the current project "
                 "first) or discard_current=True (throw the changes away). Do not answer GX "
                 "dialogs yourself and do not use other automation for this.")


def _settle_question(w, info: dict) -> dict:
    """Close a save/discard question with the answer that keeps everything, and build the
    needs_decision reply. If no safe answer exists the dialog is left open and reported."""
    ans = _keep_answer(info)
    kept = False
    if ans is not None:
        btn = next((c for c in w.descendants() if c.friendly_class_name() == "Button"
                    and _norm(c.window_text()) == ans), None)
        kept = _close_window(w, btn)
    out = {"ok": False, "needs_decision": "current project has unsaved or unconverted changes",
           "question": info, "current_project_kept": kept}
    out["hint"] = DECISION_HINT if kept else (
        "GX Works2 is asking the question above and it is still open. Ask the user; then "
        "gx_dismiss_dialog(<their answer>).")
    return out


def _save_current_first() -> dict | None:
    """save_current=True: convert + save the open project. Returns an error reply or None."""
    try:
        app, main = _connect()
    except GuiError:
        return None                       # GX not running: nothing to save
    if not _has_project(main):
        return None
    r = convert_and_save()
    if not r.get("ok") or not r.get("saved", True):
        return {"ok": False, "error": "could not convert/save the current project first",
                "convert": r}
    return None


def _has_project(main) -> bool:
    try:
        return " - [" in main.window_text() or ".gxw" in main.window_text().lower()
    except Exception:
        return False


MAX_PROJECT_NAME = 30   # GX Works2: "Please enter within 30 characters (except for the file extension)"


def check_project_name(path: str) -> str | None:
    import os
    stem = os.path.splitext(os.path.basename(path))[0]
    if len(stem) > MAX_PROJECT_NAME:
        return (f"GX Works2 project file names are limited to {MAX_PROJECT_NAME} characters "
                f"(without .gxw); '{stem}' has {len(stem)}")
    return None


@abort.protected  # must not be cut half-way by Esc
def open_project(path: str, discard_current: bool = False, timeout: float = 60,
                 serial_speed: str | None = None, save_current: bool = False) -> dict:
    """Open a project; afterwards apply serial_speed or GXMCP_SERIAL_SPEED (e.g. "38.4") if set,
    because GX Works2 resets the serial transmission speed to its default whenever a project is
    opened. Transfer Setup is opened once for this.
    save_current=True converts and saves the current project first."""
    import os
    if save_current and _gx_running() and os.path.isfile(path):
        err = _save_current_first()
        if err:
            return err
    out = _open_project(path, discard_current, timeout)
    import os
    speed = serial_speed or os.environ.get("GXMCP_SERIAL_SPEED")
    if out.get("ok") and speed:
        try:
            from . import conn
            out["serial_speed"] = conn.set_serial_speed(speed)
        except Exception as e:  # never fail the open because of this
            out["serial_speed"] = {"ok": False, "error": str(e)}
    return out


def _open_project(path: str, discard_current: bool = False, timeout: float = 60) -> dict:
    """Open a GX Works2 project file (.gxw single-file format).

    If GX Works2 is not running it is started with the file. If it is running, Project > Open
    (Ctrl+O) is used; when the current project has unsaved changes the call stops and asks
    unless discard_current=True.
    """
    import os
    import subprocess
    if not os.path.isfile(path):
        raise GuiError(f"File not found: {path}")
    name_err = check_project_name(path)
    if name_err:
        raise GuiError(name_err)
    stem = os.path.splitext(os.path.basename(path))[0]
    if not _gx_running():
        try:
            os.startfile(path)  # file association (.gxw -> GX Works2)
        except Exception:
            exe = next((e for e in GD2_CANDIDATES if os.path.isfile(e)), None)
            if exe is None:
                raise GuiError("GX Works2 (GD2.exe) not found")
            subprocess.Popen([exe, path])
        title = _wait_title(stem, timeout)
        if title is None:
            d = []
            try:
                d = dialogs()
            except GuiError:
                pass
            return {"ok": False, "error": "project window did not appear", "dialogs": d}
        time.sleep(2)
        return {"ok": True, "how": "started GX Works2 with the file", "title": title, "status": status()}

    app, main = _connect()
    _, _, send_keys = _imports()
    _close_symbol_boxes(app, main)
    if simulator_running():
        raise GuiError("Stop the simulation first (SIM:STOP).")
    same_file = _title_has_file(main.window_text(), stem)
    baseline = _handles(app)
    _command(main, CMD_PROJECT_OPEN)     # menu command, no keys (GX may stay in the background)
    time.sleep(1.5)
    for _ in range(3):
        new = [w for w in _windows_of(app) if w.handle not in baseline]
        save_prompt = None
        open_dlg = None
        for w in new:
            info = _dialog_info(w)
            btns = [b.replace("&", "").lower() for b in info["buttons"]]
            if "open" in btns or "open(o)" in btns:
                open_dlg = w
            elif "yes" in btns and "no" in btns:
                save_prompt = (w, info)
        if save_prompt:
            w, info = save_prompt
            if not discard_current:
                return _settle_question(w, info)
            ans = _discard_answer(info)
            if ans is None:
                return {"ok": False, "needs_decision": "unrecognised question", "prompt": info}
            btn = next(c for c in w.descendants() if c.friendly_class_name() == "Button"
                       and _norm(c.window_text()) == ans)
            _close_window(w, btn)
            time.sleep(1.5)
            continue
        if open_dlg:
            edits = [c for c in open_dlg.descendants() if c.friendly_class_name() == "Edit"]
            if not edits:
                return {"ok": False, "error": "no file name field", "dialog": _dialog_info(open_dlg)}
            edits[-1].set_edit_text(path) if len(edits) == 1 else edits[0].set_edit_text(path)
            time.sleep(0.3)
            ob = next(c for c in open_dlg.descendants() if c.friendly_class_name() == "Button"
                      and _norm(c.window_text()).startswith("open"))
            try:
                ob.click()
            except Exception:
                ob.click_input()
            # wait for the new project, but stop at once on a Yes/No question
            started = time.time()
            deadline = started + timeout
            quiet = 0
            while time.time() < deadline:
                time.sleep(1.0)
                t = main.window_text() if main.exists() else ""
                asked = False
                for w in _windows_of(app):
                    if w.handle == main.handle:
                        continue
                    info = _dialog_info(w)
                    btns = [b.replace("&", "").lower() for b in info["buttons"]]
                    if "yes" in btns and "no" in btns:
                        if discard_current:
                            ans = _discard_answer(info)
                            if ans is None:
                                return {"ok": False, "needs_decision": "unrecognised question", "prompt": info}
                            b = next(c for c in w.descendants() if c.friendly_class_name() == "Button"
                                     and _norm(c.window_text()) == ans)
                            _close_window(w, b)
                            asked = True
                            break
                        return _settle_question(w, info)
                if asked:
                    quiet = 0
                    continue
                # reopening the file that is already open: the title matches at once, so wait
                # until no question has shown up for a few seconds
                if _title_has_file(t, stem):
                    quiet += 1
                    if not same_file or quiet >= 3:
                        return {"ok": True, "how": "Project > Open", "title": t}
            return {"ok": False, "how": "Project > Open", "title": None,
                    "dialogs": _blocking_dialogs(app, main, baseline)}
        time.sleep(1.0)
    return {"ok": False, "error": "Open dialog not found",
            "new_windows": [_dialog_info(w) for w in _windows_of(app) if w.handle not in baseline]}


def _series_for(cpu: str) -> tuple[str, str]:
    """('FXCPU', 'FX3U') -> series combo text and the token to look for in the Type list."""
    c = cpu.strip().upper().replace("CPU", "").replace(" ", "")
    if c.startswith("FX"):
        return "FXCPU", c
    if c.startswith("L"):
        return "LCPU", c
    if c.startswith("Q"):
        return "QCPU (Q mode)", c
    raise GuiError(f"unknown CPU '{cpu}': use e.g. FX3U, FX3G, Q03UDE, L26")


def _pick_type(items: list[str], token: str) -> str | None:
    """Type list entry for a CPU: exact, or one part of 'FX3U/FX3UC', or a prefix ('Q03UDE')."""
    up = [i.upper().replace(" ", "") for i in items]
    for i, u in zip(items, up):
        if u == token or token in u.split("/"):
            return i
    for i, u in zip(items, up):
        if any(p.startswith(token) for p in u.split("/")):
            return i
    return None


def _select_combo(dlg, cid: int, text: str) -> bool:
    cb = next(c for c in dlg.children() if c.control_id() == cid)
    if cb.selected_text() != text:
        cb.select(text)                     # CB_SETCURSEL + CBN_SELCHANGE to the dialog
        time.sleep(0.4)
    return cb.selected_text() == text


@abort.protected  # must not be cut half-way by Esc
def new_project(path: str, cpu: str = "FX3U", project_type: str = "simple", use_label: bool = False,
                language: str = "ladder", overwrite: bool = False, discard_current: bool = False,
                save_current: bool = False, timeout: float = 60) -> dict:
    """Project > New (menu command, no keys): pick series/type/project type/language in the
    New Project dialog, OK, then Save As `path`. The current project is closed by GX; when it
    has changes GX asks and the question is answered to keep it (needs_decision) unless
    save_current / discard_current was given."""
    import os
    path = os.path.abspath(path)
    if not path.lower().endswith(".gxw"):
        path += ".gxw"
    name_err = check_project_name(path)
    if name_err:
        raise GuiError(name_err)
    if os.path.exists(path) and not overwrite:
        raise GuiError(f"{path} already exists. Pass overwrite=True to replace it, or use "
                       "gx_open_project to open it.")
    if not os.path.isdir(os.path.dirname(path)):
        raise GuiError(f"Folder does not exist: {os.path.dirname(path)}")
    series, token = _series_for(cpu)
    ptype = {"simple": "Simple Project", "structured": "Structured Project"}.get(
        project_type.strip().lower(), project_type)
    lang = {"ladder": "Ladder", "sfc": "SFC", "st": "ST"}.get(language.strip().lower(), language)

    if not _gx_running():
        exe = next((e for e in GD2_CANDIDATES if os.path.isfile(e)), None)
        if exe is None:
            raise GuiError("GX Works2 (GD2.exe) not found")
        import subprocess
        subprocess.Popen([exe])
        for _ in range(int(timeout)):
            time.sleep(1)
            try:
                _connect()
                break
            except GuiError:
                continue
        time.sleep(2)
    if simulator_running():
        raise GuiError("Stop the simulation first (gx_sim_stop).")
    if save_current:
        err = _save_current_first()
        if err:
            return err
    app, main = _connect()
    _close_symbol_boxes(app, main)
    open_dl = [d for d in _blocking_dialogs(app, main) if _meaningful(d)]
    if open_dl:
        return {"ok": False, "error": "a GX Works2 dialog is open; answer it first "
                "(gx_dialogs / gx_dismiss_dialog)", "dialogs": open_dl}
    baseline = _handles(app)
    _command(main, CMD_PROJECT_NEW)
    dlg = None
    deadline = time.time() + 20
    while time.time() < deadline and dlg is None:
        time.sleep(0.5)
        for w in _windows_of(app):
            if w.handle in baseline or w.handle == main.handle:
                continue
            t = w.window_text().strip()
            if t == "New Project":
                dlg = w
                break
            info = _dialog_info(w)
            btns = [_norm(b) for b in info["buttons"]]
            if "yes" in btns and "no" in btns:          # save / discard question (current project)
                if not discard_current:
                    return _settle_question(w, info)
                ans = _discard_answer(info)
                if ans is None:
                    return {"ok": False, "needs_decision": "unrecognised question", "question": info}
                _close_window(w, next(c for c in w.descendants() if c.friendly_class_name() == "Button"
                                      and _norm(c.window_text()) == ans))
                baseline = _handles(app)
    if dlg is None:
        return {"ok": False, "error": "New Project dialog did not appear",
                "dialogs": _blocking_dialogs(app, main, baseline)}

    def cancel(msg, **kw):
        _close_window(dlg, next((c for c in dlg.children() if _norm(c.window_text()) == "cancel"), None))
        return {"ok": False, "error": msg, **kw}

    try:
        if not _select_combo(dlg, 10002, series):
            return cancel(f"could not select series {series}")
        types_cb = next(c for c in dlg.children() if c.control_id() == 10003)
        items = types_cb.item_texts()
        typ = _pick_type(items, token)
        if typ is None:
            return cancel(f"CPU type '{cpu}' is not in the {series} list", types=items)
        if not _select_combo(dlg, 10003, typ):
            return cancel(f"could not select type {typ}")
        if not _select_combo(dlg, 10001, ptype):
            return cancel(f"could not select project type {ptype}")
        chk = next((c for c in dlg.children() if c.control_id() == 10068), None)
        if chk is not None and chk.is_enabled() and bool(chk.get_check_state()) != bool(use_label):
            chk.click()                       # BM_CLICK toggles it
            time.sleep(0.3)
        lang_cb = next(c for c in dlg.children() if c.control_id() == 10070)
        if lang not in lang_cb.item_texts():
            return cancel(f"language '{language}' not offered", languages=lang_cb.item_texts())
        if not _select_combo(dlg, 10070, lang):
            return cancel(f"could not select language {lang}")
        chosen = {"series": series, "type": typ, "project_type": ptype, "language": lang,
                  "use_label": bool(chk.get_check_state()) if chk is not None else None}
    except GuiError:
        raise
    except Exception as e:
        return cancel(f"New Project dialog: {e}")

    title_before = main.window_text()
    ok_btn = next(c for c in dlg.children() if c.control_id() == 1)
    _close_window(dlg, ok_btn)
    # wait for the new (unnamed) project: an editor appears, title changes, no question
    deadline = time.time() + timeout
    title = None
    while time.time() < deadline:
        time.sleep(0.8)
        dl = [d for d in _blocking_dialogs(app, main) if _meaningful(d)]
        if dl:
            return {"ok": False, "error": "GX Works2 asked something after New Project",
                    "dialogs": dl, "chosen": chosen}
        t = main.window_text()
        if t != title_before and " - [" in t:
            title = t
            break
    if title is None:
        return {"ok": False, "error": "new project did not open", "chosen": chosen,
                "status": status()}
    time.sleep(1.0)
    saved = save_as(path, overwrite=overwrite)
    out = {"ok": bool(saved.get("ok")), "path": path, "chosen": chosen, "save_as": saved,
           "status": status()}
    if not saved.get("ok"):
        out["error"] = "new project created but Save As failed (the project is still open, unnamed)"
    return out


_PATH_CACHE: dict[str, str | None] = {}


def _gxw_path(title: str) -> str | None:
    """Full .gxw path of the open project (cached per window title)."""
    import re
    key = re.sub(r"\s*-\s*\[.*$", "", title)          # drop " - [[PRG]Write MAIN 62 Step]"
    if key not in _PATH_CACHE:
        try:
            from .plc_online import _project_path
            _PATH_CACHE[key] = _project_path(title)
        except Exception:
            _PATH_CACHE[key] = None
    return _PATH_CACHE[key]


@abort.protected  # must not be cut half-way by Esc
def save_project(wait: float = 5) -> dict:
    """Project > Save (menu command 1026, no keys, GX stays in the background). Returns as soon as the .gxw file has been rewritten
    (instead of always waiting `wait` seconds); reports any dialog that appears. A project that
    has no file yet makes GX open a Save As box: it is cancelled and reported (use gx_save_as)."""
    import os
    app, main = _connect()
    _close_symbol_boxes(app, main)
    before = main.window_text()
    path = _gxw_path(before)
    try:
        mtime = os.path.getmtime(path) if path else None
    except OSError:
        mtime = None
    baseline = _handles(app)
    t0 = time.time()
    _command(main, CMD_PROJECT_SAVE)    # menu message: GX may stay in the background
    deadline = t0 + (wait if mtime is not None else min(wait, 2.5))
    dl, written = [], False
    while time.time() < deadline:
        time.sleep(0.2)
        dl = _blocking_dialogs(app, main, baseline)
        if dl:
            break
        if mtime is not None:
            try:
                if os.path.getmtime(path) != mtime:
                    written = True
                    time.sleep(0.3)                    # a late message box after writing?
                    dl = _blocking_dialogs(app, main, baseline)
                    break
            except OSError:
                pass                                   # file being replaced right now
    out = {"ok": not dl and (written or mtime is None), "path": path, "file_written": written,
           "seconds": round(time.time() - t0, 1), "dialogs": dl}
    if dl and any("save" in (d.get("title") or "").lower() and "cancel" in [_norm(b) for b in d["buttons"]]
                  for d in dl):
        for w in _windows_of(app):
            if w.handle in baseline or w.handle == main.handle:
                continue
            info = _dialog_info(w)
            if "save" in info["title"].lower():
                _close_window(w, next((c for c in w.descendants() if c.friendly_class_name() == "Button"
                                       and _norm(c.window_text()) == "cancel"), None))
        out["error"] = "the project has no file yet: use gx_save_as(path) once"
    elif mtime is not None and not written and not dl:
        out["error"] = f"{os.path.basename(path)} was not rewritten within {wait} s"
    return out


def autosave(res: dict, save: bool = True, when: bool | None = None) -> dict:
    """Save the project (Ctrl+S) after a successful edit, so no separate save call is needed.
    `when` overrides the success test (default: res["ok"] and not a dry run)."""
    if not save or not isinstance(res, dict):
        return res
    do = when if when is not None else bool(res.get("ok")) and not res.get("dry_run")
    if not do:
        return res
    try:
        s = save_project()
    except Exception as e:  # never turn a good edit into an error because of the save
        s = {"ok": False, "error": str(e)}
    res["saved"] = bool(s.get("ok"))
    if not s.get("ok"):
        res["save"] = s
    return res


def convert_and_save(wait: float = 3.0, save: bool = True) -> dict:
    """gx_convert: F4, close the information-only 'Rebuild All' box of label projects (OK is its
    only button), then save unless another dialog is still open."""
    r = convert(wait)
    def _info_only(d):
        return ("rebuild all" in " ".join(d["text"]).lower()
                and [_norm(b) for b in d["buttons"]] == ["ok"])
    if any(_info_only(d) for d in r["dialogs"]):
        app, main = _connect()
        for w in _windows_of(app):
            if w.handle != main.handle and _info_only(_dialog_info(w)):
                _close_window(w, next((c for c in w.descendants() if c.friendly_class_name() == "Button"), None))
                r["rebuild_all_info_closed"] = True
        r["dialogs"] = [d for d in r["dialogs"] if not _info_only(d)]
    r["ok"] = not r["dialogs"]
    if not r["ok"] and save:
        r["saved"] = False
        r["note"] = "not saved: a dialog is open. Answer it, then call gx_convert again (it saves)."
        return r
    return autosave(r, save)



@abort.protected  # must not be cut half-way by Esc
def save_as(path: str, overwrite: bool = False, timeout: float = 30) -> dict:
    """Project > Save As (5th item of the Project menu) to a new .gxw path."""
    import os
    path = os.path.abspath(path)
    if not path.lower().endswith(".gxw"):
        path += ".gxw"
    name_err = check_project_name(path)
    if name_err:
        raise GuiError(name_err)
    if os.path.exists(path) and not overwrite:
        raise GuiError(f"{path} already exists. Pass overwrite=True to replace it.")
    if not os.path.isdir(os.path.dirname(path)):
        raise GuiError(f"Folder does not exist: {os.path.dirname(path)}")
    app, main = _connect()
    _close_symbol_boxes(app, main)
    open_dl = [d for d in _blocking_dialogs(app, main) if _meaningful(d)]
    if open_dl:                     # Esc would answer it (Cancel): report instead
        return {"ok": False, "error": "a GX Works2 dialog is open; answer it first "
                "(gx_dialogs / gx_dismiss_dialog)", "dialogs": open_dl}
    _, _, send_keys = _imports()
    send_keys("{ESC}{ESC}")         # leave in-cell editing (keys go to GX only: guarded)
    baseline = _handles(app)
    _command(main, CMD_PROJECT_SAVE_AS)
    dlg = None
    for _ in range(20):
        time.sleep(0.5)
        for w in _windows_of(app):
            if w.handle not in baseline and "save" in w.window_text().lower():
                dlg = w
        if dlg:
            break
    if dlg is None:
        send_keys("{ESC}")
        return {"ok": False, "error": "Save As dialog did not appear",
                "dialogs": _blocking_dialogs(app, main, baseline)}
    info = _dialog_info(dlg)
    edits = [c for c in dlg.descendants() if c.friendly_class_name() == "Edit"]
    if not edits:
        _close_window(dlg)
        return {"ok": False, "error": "no file name field", "dialog": info}
    edits[0].set_edit_text(path)
    time.sleep(0.3)
    sb = next((c for c in dlg.descendants() if c.friendly_class_name() == "Button"
               and _norm(c.window_text()).startswith("save")), None)
    if sb is None:
        _close_window(dlg)
        return {"ok": False, "error": "no Save button", "dialog": info}
    base2 = _handles(app)
    try:
        sb.click()
    except Exception:
        sb.click_input()
    time.sleep(1.5)
    # overwrite confirmation?
    for w in _windows_of(app):
        if w.handle not in base2 and w.handle != dlg.handle:
            i2 = _dialog_info(w)
            btns = [b.replace("&", "").lower() for b in i2["buttons"]]
            if "yes" in btns:
                b = next(c for c in w.descendants() if c.friendly_class_name() == "Button"
                         and _norm(c.window_text()) == ("yes" if overwrite else "no"))
                _close_window(w, b)
                if not overwrite:
                    _close_window(dlg)
                    return {"ok": False, "error": "overwrite prompt declined", "prompt": i2}
    stem = os.path.splitext(os.path.basename(path))[0]
    title = _wait_title(stem, timeout)
    return {"ok": title is not None and os.path.isfile(path), "path": path, "title": title,
            "file_exists": os.path.isfile(path), "dialog_used": info["title"],
            "dialogs": _blocking_dialogs(app, main, baseline)}



# ------------------------------------------------------------------ simulation tools (public)

ONLINE_DIALOG_WORDS = ("read from plc", "verify with plc", "remote operation", "com port",
                       "connection destination", "plc memory", "password")


def _looks_online(info: dict) -> bool:
    """A dialog that belongs to talking to a real PLC (never expected from these tools)."""
    joined = (info["title"] + " " + " ".join(info["text"])).lower()
    return any(w in joined for w in ONLINE_DIALOG_WORDS)


def _safe_windows(app) -> list:
    """_windows_of that never raises: progress / "Write to PLC" boxes of the simulator start
    close on their own while they are being listed ("Handle ... is not a valid window handle")."""
    for _ in range(3):
        try:
            return list(_windows_of(app))
        except Exception:
            time.sleep(0.2)
    return []


# Hidden main windows of the GX Simulator2 processes (SimManager.exe, FXSimRun2.exe ...).
SIM_WINDOW_CLASSES = ("SIMMANAGER", "FXSIMRUN", "QSIMRUN", "LSIMRUN", "QNUSIMRUN")


def simulator_pid() -> int | None:
    """Process id of SimManager (one per simulator instance), None when it is not running."""
    import win32gui
    import win32process
    h = win32gui.FindWindow("SIMMANAGER", None)
    if not h:
        return None
    return win32process.GetWindowThreadProcessId(h)[1]


def _gx_connected_to_sim(main) -> bool:
    try:
        return "monitor" in main.window_text().lower()
    except Exception:
        return False


def _close_leftover_simulator(timeout: float = 15) -> bool:
    """Close a GX Simulator2 that GX Works2 is no longer connected to.

    Happens when the simulation is stopped while an MX Component client (sim_bridge.ps1 of
    this or ANOTHER gxworks2-mcp process / agent session) still has the simulator open: GX
    disconnects but SimManager stays. Every later Start/Stop then only asks to (re)connect to
    "the working simulator" and the simulator never ends (found 2026-11-24). WM_CLOSE on its
    hidden main windows ends it even while such a client is still connected. Only call this
    when GX is NOT connected to the simulator (not in monitor mode)."""
    import win32con
    import win32gui
    found = []

    def cb(h, _):
        try:
            if win32gui.GetClassName(h).upper() in SIM_WINDOW_CLASSES:
                found.append(h)
        except Exception:
            pass
        return True

    win32gui.EnumWindows(cb, None)
    for h in sorted(found, key=lambda h: win32gui.GetClassName(h).upper() != "SIMMANAGER"):
        try:
            win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
        except Exception:
            pass
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not simulator_running():
            return True
        time.sleep(0.5)
    return False


def _close_own_bridge() -> None:
    """Close this process's MX Component connection: an open client keeps SimManager alive."""
    try:
        from . import simdev
        simdev.reset()
    except Exception:
        pass


@abort.protected  # must not be cut half-way by Esc
def sim_start(timeout: float = 60) -> dict:
    """Start GX Simulator2 for the open project (writes the program into the SIMULATED PLC
    and switches GX Works2 to monitor mode). Never touches a real PLC."""
    app, main = _connect()
    leftover = False
    if simulator_running():
        if _gx_connected_to_sim(main):
            return {"ok": True, "note": "simulation already running", "status": status()}
        # simulator left over from an earlier session (GX not connected): end it, start fresh
        _close_own_bridge()
        if not _close_leftover_simulator():
            return {"ok": False, "error": "a GX Simulator2 GX Works2 is not connected to is still "
                    "running and could not be closed", "status": status()}
        leftover = True
    out = _sim_start(app, main, timeout)
    if leftover:
        out["closed_leftover_simulator"] = True
    return out


def _sim_start(app, main, timeout: float) -> dict:
    _close_symbol_boxes(app, main)
    _dismiss_edit_position_error(app, main)
    if _blocking_dialogs(app, main):
        raise GuiError("Close the open GX Works2 dialog first (gx_dialogs / gx_dismiss_dialog).")
    _command(main, CMD_SIM_START_STOP)
    deadline = time.time() + timeout
    log = []
    while time.time() < deadline:
        time.sleep(1.0)
        pending = False
        for w in _safe_windows(app):
            if w.handle == main.handle:
                continue
            try:
                info = _dialog_info(w)
            except Exception:
                continue  # progress windows close while we look at them
            if not _meaningful(info):
                continue
            btns = [_norm(b) for b in info["buttons"]]
            if _looks_online(info):
                # should never happen with the command ID; stop and report, never continue
                return {"ok": False, "stopped_at_dialog": info, "log": log,
                        "error": "an online (real PLC) dialog appeared; nothing was answered",
                        "simulation_running": simulator_running()}
            if info["title"] == "Write to PLC":
                if "close" in btns:
                    log.append(" | ".join(info["text"][-1:]))
                    try:
                        b = next((c for c in w.descendants() if c.friendly_class_name() == "Button"
                                  and _norm(c.window_text()) == "close"), None)
                        _close_window(w, b)
                    except Exception:
                        pass        # the box closed itself while we pressed Close (2026-11-24)
                else:
                    pending = True
            elif "gx simulator" in info["title"].lower():
                continue
            else:
                # any other question/error: report, never answer automatically
                return {"ok": False, "stopped_at_dialog": info, "log": log,
                        "simulation_running": simulator_running()}
        try:
            done = not pending and simulator_running() and "monitor" in main.window_text().lower()
        except Exception:
            done = False
        if done:
            return {"ok": True, "log": log, "status": status()}
    return {"ok": False, "error": "timeout waiting for simulation", "log": log, "status": status()}


@abort.protected  # must not be cut half-way by Esc
def sim_stop(timeout: float = 20) -> dict:
    """Stop GX Simulator2 and return GX Works2 to offline editing."""
    _close_own_bridge()             # an open MX Component client keeps SimManager alive
    if not simulator_running():
        return {"ok": True, "note": "simulation not running"}
    app, main = _connect()
    if not _gx_connected_to_sim(main):
        # left over: Start/Stop would only ask to connect to it again
        ok = _close_leftover_simulator()
        return {"ok": ok, "closed_leftover_simulator": ok, "status": status(),
                **({} if ok else {"error": "simulation still running"})}
    _close_symbol_boxes(app, main)
    _close_modify_dialog(app)
    _command(main, CMD_SIM_START_STOP)
    deadline = time.time() + timeout
    disconnected_at = None
    while time.time() < deadline:
        time.sleep(1.0)
        if not simulator_running():
            return {"ok": True, "write_mode": _back_to_write_mode(main), "status": status()}
        if not _gx_connected_to_sim(main):
            # GX has let go; the simulator normally ends within ~1-2 s. Still there after 3 s:
            # another process's MX client holds it -> close it, or it stays forever.
            disconnected_at = disconnected_at or time.time()
            if time.time() - disconnected_at >= 3:
                ok = _close_leftover_simulator()
                return {"ok": ok, "closed_leftover_simulator": ok, "status": status(),
                        "note": "GX disconnected but the simulator stayed (another MX Component "
                                "client had it open); it was closed",
                        **({} if ok else {"error": "simulation still running"})}
        for w in _safe_windows(app):
            try:
                info = _dialog_info(w)
            except Exception:
                continue            # window closed while we looked at it
            if w.handle != main.handle and _meaningful(info) and "gx simulator" not in info["title"].lower():
                return {"ok": False, "stopped_at_dialog": info}
    return {"ok": False, "error": "simulation still running"}


def _back_to_write_mode(main) -> bool:
    """After the simulation GX leaves the editor in Read mode: switch back to Write mode
    (menu command, no keys) so the user and the next edit find a normal editor."""
    try:
        for _ in range(6):
            t = main.window_text()
            if "monitor" not in t.lower():
                break
            time.sleep(0.5)
        if "Read" not in main.window_text():
            return True
        _command(main, CMD_WRITE_MODE)
        for _ in range(10):
            time.sleep(0.3)
            if "Write" in main.window_text():
                return True
    except Exception:
        pass
    return False


def _modify_dialog(app):
    return next((w for w in _windows_of(app) if w.window_text().strip() == "Modify Value"), None)


def _close_modify_dialog(app):
    w = _modify_dialog(app)
    if w is not None:
        btn = next((c for c in w.descendants() if c.friendly_class_name() == "Button"
                    and _norm(c.window_text()) == "close"), None)
        _close_window(w, btn)


def sim_set_bits(values: dict) -> dict:
    """Set bit devices ON/OFF in the running simulation, e.g. {"X0": true, "X1": false}.
    Refuses unless GX Simulator2 is running."""
    if not simulator_running():
        raise GuiError("Simulation is not running. Call gx_sim_start first. "
                       "Device changes are only allowed in simulation.")
    app, main = _connect()
    if _modify_dialog(app) is None:
        _command(main, CMD_MODIFY_VALUE)
        for _ in range(10):
            time.sleep(0.4)
            if _modify_dialog(app) is not None:
                break
        if _modify_dialog(app) is None:
            _, _, send_keys = _imports()
            send_keys("{ESC}{ESC}")
            return {"ok": False, "error": "Modify Value dialog did not open",
                    "dialogs": _blocking_dialogs(app, main)}
    results = []
    try:
        for dev, val in values.items():
            on = val if isinstance(val, bool) else str(val).strip().upper() in ("1", "ON", "TRUE")
            results.append(sim_set_bit(str(dev).upper(), on))
    finally:
        _close_modify_dialog(app)
    return {"ok": all(r.get("ok") for r in results), "results": results}
