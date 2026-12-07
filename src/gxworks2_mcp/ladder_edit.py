"""Read and edit the ladder program rung by rung through GX Works2's own list editor.

GX Works2 (1.5xx+) has Edit > Easy Edit > "Edit List of Ladder Block": a grid with the
instruction list (step, instruction) of the ladder block (rung) at the cursor. Pressing OK
converts the edited list straight into ladder. Together with Find/Replace > Jump (step No.)
this gives exact, convert-checked reading and editing of any rung, branches included.

Facts (GX Works2 English, FX3U, 2026-11-23):
- The grid only pastes from its own internal copy buffer, so cells are typed one by one.
- Ctrl+Home, Shift+Ctrl+End, Ctrl+C copies "step<TAB>instruction" lines to the clipboard.
- Deleting every row is refused ("Unable to delete entire display range").
- Shift+Insert adds a NOP row above the cursor row; typing into a cell replaces it.
- The title gets " *" after an edit.
"""
from __future__ import annotations

import re
from . import abort
from .abort import time  # sleep() stops on Esc (abort.py)

from . import gui
from .gui import GuiError, _close_window, _connect, _need, _norm, _windows_of

CMD_JUMP = 1543            # Find/Replace > Jump...
CMD_EDIT_LIST = 2328       # Edit > Easy Edit > Edit List for Ladder Block...
CMD_NEXT_BLOCK = 1984      # Find/Replace > Jump to Next Ladder Block Start
CMD_NOP_DELETE = 1643      # Edit > NOP Batch Delete (asks "Execute a NOP batch delete?")
LIST_TITLE = "Edit List of Ladder Block"
KEY_PAUSE = 0.01           # pause between key events sent to the list grid

for _c in (CMD_JUMP, CMD_EDIT_LIST, CMD_NEXT_BLOCK, CMD_NOP_DELETE):
    gui.ALLOWED_COMMANDS.add(_c)


# ------------------------------------------------------------------ clipboard

def _get_clip() -> str | None:
    import win32clipboard  # type: ignore
    for _ in range(5):
        try:
            win32clipboard.OpenClipboard()
        except Exception:
            time.sleep(0.1)
            continue
        try:
            return win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
        except Exception:
            return None
        finally:
            win32clipboard.CloseClipboard()
    return None


# ------------------------------------------------------------------ low level

def _keys():
    return gui._imports()[2]


def _alive(w) -> bool:
    import win32gui  # type: ignore
    try:
        return bool(win32gui.IsWindow(w.handle) and win32gui.IsWindowVisible(w.handle))
    except Exception:
        return False


def _press(w, name: str, timeout: float = 2.0) -> bool:
    """BM_CLICK a button of dialog w; returns True once w is gone (polls, no fixed waits)."""
    btn = next((c for c in w.descendants() if c.friendly_class_name() == "Button"
                and _norm(c.window_text()) == name), None)
    if btn is None:
        return False
    try:
        btn.click()
    except Exception:
        btn.click_input()
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not _alive(w):
            return True
        time.sleep(0.03)
    return False


def _wait_window(app, pred, timeout: float = 4.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for w in _windows_of(app):
            try:
                if pred(w):
                    return w
            except Exception:
                pass
        time.sleep(0.04)
    return None


def _new_message(app, baseline: set) -> dict | None:
    """A new message box (only an OK button) that appeared since baseline."""
    for w in _windows_of(app):
        if w.handle in baseline:
            continue
        try:
            info = gui._dialog_info(w)
        except Exception:
            continue
        if [_norm(b) for b in info["buttons"]] == ["ok"] and info["text"]:
            return {"info": info, "win": w}
    return None


def _close_message(m):
    w = m["win"]
    if not _press(w, "ok"):
        _close_window(w)


def total_steps() -> int | None:
    _, main = _connect()
    return gui._steps(main.window_text())


def jump(step: int, _checked: bool = False) -> dict:
    """Put the ladder cursor on the given step (Find/Replace > Jump)."""
    app, main = _connect()
    if not _checked:
        gui._close_symbol_boxes(app, main)
        if gui._blocking_dialogs(app, main):
            raise GuiError("Close the open GX Works2 dialog first.")
        gui._focus_editor(main, ensure_write_mode=False)
        _keys()("{ESC}")
    base = gui._handles(app)
    gui._command(main, CMD_JUMP)
    dlg = _wait_window(app, lambda w: w.handle not in base and w.window_text().strip() == "Jump")
    if dlg is None:
        raise GuiError("Jump dialog did not open")
    edit = _need((c for c in dlg.descendants() if c.friendly_class_name() == "Edit"), "Jump step box")
    edit.set_edit_text(str(int(step)))
    base2 = gui._handles(app)
    closed = _press(dlg, "ok", timeout=1.5)
    msg = _new_message(app, base2)
    if msg:
        _close_message(msg)
    if not closed and _alive(dlg):
        _press(dlg, "exit")
    if msg:
        return {"ok": False, "step": step, "message": msg["info"]["text"]}
    return {"ok": True, "step": step}


class EndBlock(GuiError):
    """The cursor is on the END block (GX Works2 will not list it for editing)."""


class ListDialog:
    """The open 'Edit List of Ladder Block' dialog."""

    def __init__(self, fast: bool = False):
        self.app, self.main = _connect()
        if not fast:
            gui._close_symbol_boxes(self.app, self.main)
            gui._focus_editor(self.main, ensure_write_mode=True)
        base = gui._handles(self.app)
        gui._command(self.main, CMD_EDIT_LIST)
        def opened(w):
            if w.handle in base:
                return False
            t = w.window_text()
            return t.startswith(LIST_TITLE) or t.strip() == "MELSOFT Series GX Works2"

        self.dlg = _wait_window(self.app, opened)
        if self.dlg is not None and not self.dlg.window_text().startswith(LIST_TITLE):
            info = gui._dialog_info(self.dlg)
            text = " ".join(info["text"])
            if "END instruction" in text:
                _press(self.dlg, "no")
                raise EndBlock("cursor is on the END block")
            if [_norm(b) for b in info["buttons"]] == ["ok"]:
                _press(self.dlg, "ok")
            raise GuiError(f"List editor refused: {text}")
        if self.dlg is None:
            msg = _new_message(self.app, base)
            if msg:
                _close_message(msg)
                raise GuiError(f"List editor refused: {msg['info']['text']}")
            raise GuiError("Edit List of Ladder Block did not open (cursor on END or an empty line?)")
        self.sheet = _need((c for c in self.dlg.descendants() if "SpreadSheet" in c.class_name()), "list editor grid")
        self.sheet.set_focus()
        time.sleep(0.05)

    def k(self, s: str, d: float = 0.03):
        # pywinauto's default pause is 0.05 s per key event; the grid keeps up with 0.01 s
        _keys()(s, pause=KEY_PAUSE)
        time.sleep(d)

    def read(self, restore_clipboard: bool = True) -> list[tuple[int, str]]:
        old = _get_clip() if restore_clipboard else None
        gui._set_clipboard("")
        if restore_clipboard:                    # slow path re-focuses; fast path is focused on open
            self.sheet.set_focus()
        _keys()("^{HOME}+^{END}^c", pause=KEY_PAUSE)
        txt = ""
        for _ in range(100):                     # poll the clipboard instead of a fixed wait
            txt = _get_clip() or ""
            if txt:
                break
            time.sleep(0.02)
        if old is not None:
            try:
                gui._set_clipboard(old)
            except Exception:
                pass
        _keys()("^{HOME}", pause=KEY_PAUSE)
        rows = []
        for line in txt.splitlines():
            if not line.strip():
                continue
            st, _, ins = line.partition("\t")
            if not st.strip().isdigit():
                raise GuiError(f"unexpected list text: {txt[:200]!r}")
            rows.append((int(st), " ".join(ins.split())))
        return rows

    def set_rows(self, lines: list[str], n: int | None = None,
                 restore_clipboard: bool = True) -> list[tuple[int, str]]:
        """Make the grid hold exactly `lines` (instruction texts) and return the read-back.
        n = rows the grid holds now (skips one read when the caller just read it)."""
        if not lines:
            raise GuiError("a ladder block needs at least one instruction")
        cur = None
        if isinstance(n, list):                       # the rows the grid holds now
            cur = [_same_ins(t) for _, t in n]      # X016 == X16: do not retype unchanged rows
            n = len(cur)
        if n is None:
            n = len(self.read(restore_clipboard))
        m = len(lines)
        same = [_same_ins(t) for t in lines]
        self.sheet.set_focus()
        if cur is not None and (m == n or (m > n and same[m - n:] == cur)):
            # Only type what changes. Statement rows (';*...') are never retyped: typing into
            # one opens GX's "Enter List" box pre-filled with the old text.
            k = m - n
            if k:
                self.k("^{HOME}" + "+{INSERT}" * k, 0.05)   # new NOP rows on top, old rows shift down
            for i in range(m):
                if i >= k and same[i] == cur[i - k]:
                    continue
                text = lines[i]
                if ";" in text:
                    old = cur[i - k] if i >= k else ""
                    ins, _, note = text.partition(";")
                    if text.startswith(";") or not ins or old.partition(";")[2] != note:
                        raise GuiError("cannot type a statement/note in the list editor "
                                       "(GX refuses '*' notes on FX); change it in GX Works2")
                    # FX: the grid shows notes as ';*text' but takes them typed as ';text'
                    text = ins.strip() + ";" + note[1:] if note.startswith("*") else text
                self._type_row(i, text)
            return self.read(restore_clipboard)
        if cur is not None and m > n and same[:n] == cur and ";" not in cur[-1]:
            # append: NOP rows go above the last row, then the last row and the new ones are typed
            k = m - n
            self.k("^{HOME}" + ("{DOWN %d}" % (n - 1) if n > 1 else "") + "+{INSERT}" * k, 0.05)
            for i in range(n - 1, m):
                self._type_row(i, lines[i])
            return self.read(restore_clipboard)
        if m > n:
            self.k("^{HOME}")                         # NOP rows; every cell is retyped below
            self.k("+{INSERT}" * (m - n), 0.05)
        elif m < n:
            self.k("^{HOME}{DOWN %d}+^{END}" % m)
            base = gui._handles(self.app)
            self.k("{DELETE}", 0.1)
            msg = None
            for _ in range(5):                        # a refusal box comes at once if at all
                msg = _new_message(self.app, base)
                if msg:
                    break
                time.sleep(0.04)
            if msg:
                _close_message(msg)
                raise GuiError(f"could not delete rows: {msg['info']['text']}")
        for i, text in enumerate(lines):
            if ";" in text:
                raise GuiError("cannot type a statement/note in the list editor "
                               "(GX refuses '*' notes on FX); change it in GX Works2")
            self._type_row(i, text)
        return self.read(restore_clipboard)

    def _type_row(self, i: int, text: str):
        self.k("^{HOME}" + ("{DOWN %d}" % i if i else "") + "{RIGHT}", 0.02)
        base = gui._handles(self.app)
        _keys()(gui.escape_keys(text), with_spaces=True, pause=0.005)
        self.k("{ENTER}", 0.03)
        # the cell is typed through GX's "Enter List" box; it must be gone after Enter
        stuck = [w for w in _windows_of(self.app) if w.handle not in base]
        if stuck:
            time.sleep(0.15)
            stuck = [w for w in _windows_of(self.app) if w.handle not in base and _alive(w)]
        if stuck:
            texts = []
            for w in stuck:                                   # message boxes first, then the input box
                info = gui._dialog_info(w)
                if w.window_text().strip() != "Enter List":
                    texts += info["text"]
                    if not _press(w, "ok"):
                        _close_window(w)
            for w in stuck:
                if _alive(w) and not _press(w, "exit"):
                    _close_window(w)
            raise GuiError(f"GX refused row {i + 1} '{text}': {' '.join(texts) or 'input box stayed open'}")

    def finish(self, ok: bool) -> dict | None:
        """Press OK (convert into ladder) or Cancel. Returns a GX message if one appeared."""
        base = gui._handles(self.app)
        closed = _press(self.dlg, "ok" if ok else "cancel", timeout=3.0 if ok else 1.0)
        if closed and ok:
            time.sleep(0.05)
        info = None
        msg = _new_message(self.app, base)
        if msg:
            info = msg["info"]
            _close_message(msg)
        if ok and not info and _alive(self.dlg):
            # Now and then (~1 in 12 rungs of a 200-rung batch, 2026-11-24) GX ignores OK: no
            # message, the box just stays. Before, that counted as success and the next edit
            # found the box still open. Press once more, else report it (edit_block retries).
            time.sleep(0.3)
            if not _press(self.dlg, "ok", timeout=2.0) and _alive(self.dlg):
                msg = _new_message(self.app, base)
                if msg:
                    info = msg["info"]
                    _close_message(msg)
                else:
                    return {"error": ["GX Works2 did not take OK in the list editor"],
                            "dialog_still_open": True, "stuck": True}
        if _alive(self.dlg):
            if ok and info:
                return {"error": info["text"], "dialog_still_open": True}
            if not ok:
                # Cancel after edits may ask to discard: answer Yes (only our own edits are lost)
                for w in _windows_of(self.app):
                    if w.handle not in base:
                        try:
                            names = [_norm(b) for b in gui._dialog_info(w)["buttons"]]
                        except Exception:
                            continue
                        if "yes" in names:
                            _press(w, "yes")
        return {"error": info["text"]} if info else None

    def cancel(self):
        if _alive(self.dlg):
            self.finish(False)
        if _alive(self.dlg):
            _close_window(self.dlg)


def _norm_ins(t: str) -> str:
    """Upper-case, single-spaced instruction; a statement/note after ';' keeps its case."""
    ins, sep, rest = t.partition(";")
    return " ".join(ins.upper().split()) + (sep + rest.strip() if sep else "")


_DEVNUM = re.compile(r"^(K\d+)?([A-Z]{1,2})0*(\d+)$")


def _same_ins(t: str) -> str:
    """_norm_ins with device numbers unpadded: GX shows FX X/Y with three digits (X16 ->
    X016), so 'ANI X16' typed into the list reads back as 'ANI X016' (found 2026-11-24)."""
    ins, sep, rest = _norm_ins(t).partition(";")
    parts = ins.split()
    out = parts[:1]
    for tok in parts[1:]:
        m = _DEVNUM.match(tok)
        out.append(f"{m.group(1) or ''}{m.group(2)}{m.group(3)}" if m and m.group(2) not in ("K", "H") else tok)
    return " ".join(out) + (sep + rest if sep else "")


# ------------------------------------------------------------------ public API

def read_block(step: int, fast: bool = False) -> dict:
    j = jump(step, _checked=fast)
    if not j["ok"]:
        return {"ok": False, "step": step, "error": j.get("message")}
    d = ListDialog(fast=fast)
    try:
        rows = d.read(restore_clipboard=not fast)
    finally:
        d.cancel()
    return {"ok": True, "rows": rows}


# ------------------------------------------------------------------ fast read: CSV export

CMD_WRITE_CSV = 1878       # Edit > Write to CSV File... (ladder editor; whole program, < 1 s)
gui.ALLOWED_COMMANDS.add(CMD_WRITE_CSV)

_CONTACT_START = {"LD", "LDI", "LDP", "LDF"}
_CONTINUE = {"AND", "ANI", "ANDP", "ANDF", "OR", "ORI", "ORP", "ORF", "ANB", "ORB",
             "MPS", "MRD", "MPP", "INV", "MEP", "MEF"}
_UNCONDITIONAL = {"END", "FEND", "RET", "NEXT", "SRET", "IRET", "EI", "DI", "FOR"}
_LABEL_RE = re.compile(r"^[PI]\d+$")


def _is_start(op: str) -> bool:
    if op in _CONTACT_START:
        return True
    from .mnemonic import _compare_op
    return _compare_op(op) == "LD"


def _is_contact(op: str) -> bool:
    if op in _CONTINUE or _is_start(op):
        return True
    from .mnemonic import _compare_op
    return _compare_op(op) is not None


def parse_program_csv(text: str, _raw: bool = False) -> dict:
    """Parse GX Works2's 'Write to CSV File' (tab separated, UTF-16) into rungs.
    Rung (ladder block) boundaries: a new block starts at an LD-type contact that follows an
    output, at an unconditional instruction (FEND, NEXT, ...) and at a pointer label.
    _raw=True also returns the CSV rows and, per rung, the slice of rows it owns
    (statement rows above it included) - used by batch_edit to rewrite the program."""
    import csv
    import io
    rows = list(csv.reader(io.StringIO(text), delimiter="\t"))
    hi = next((i for i, r in enumerate(rows) if r and r[0].strip() == "Step No."), None)
    if hi is None:
        raise GuiError(f"unexpected CSV export: {text[:200]!r}")
    head = [c.strip() for c in rows[hi]]
    col = {name: head.index(name) for name in head}
    c_step, c_ins, c_dev = col["Step No."], col["Instruction"], col["I/O(Device)"]
    c_stmt, c_note = col.get("Line Statement"), col.get("Note")
    c_pi = col.get("PI Statement")

    def cell(r, c):
        return r[c].strip() if c is not None and c < len(r) else ""

    instrs: list[dict] = []          # {step, op, operands, statement, note, label, row0}
    pending_stmt: list[str] = []
    pending_label = ""
    pending_row = None               # first CSV row of statement/label lines above the next instruction
    for ri in range(hi + 1, len(rows)):
        r = rows[ri]
        if not any(x.strip() for x in r):
            continue
        st, ins, dev = cell(r, c_step), cell(r, c_ins), cell(r, c_dev)
        stmt, note = cell(r, c_stmt), cell(r, c_note)
        if st.isdigit() and ins:
            if _LABEL_RE.match(ins.upper()) and not dev:
                pending_label = ins.upper()
                pending_row = ri if pending_row is None else pending_row
                continue
            instrs.append({"step": int(st), "op": ins.upper(), "operands": [dev] if dev else [],
                           "statement": pending_stmt + ([stmt] if stmt else []),
                           "note": [note] if note else [], "label": pending_label,
                           "pi": cell(r, c_pi), "row0": ri if pending_row is None else pending_row})
            pending_stmt, pending_label, pending_row = [], "", None
        elif not st and not ins and dev and instrs:
            instrs[-1]["operands"].append(dev)          # further operand of the instruction above
            if note:
                instrs[-1]["note"].append(note)
        elif not ins and stmt:
            pending_stmt.append(stmt)                   # statement line(s) above the next rung
            pending_row = ri if pending_row is None else pending_row
        elif not st and ins and _LABEL_RE.match(ins.upper()):
            pending_label = ins.upper()
            pending_row = ri if pending_row is None else pending_row
        elif note and instrs:
            instrs[-1]["note"].append(note)

    rungs: list[dict] = []
    starts: list[int] = []           # first CSV row of each rung
    end_step = None
    end_row = len(rows)
    prev = None
    for ins in instrs:
        op = ins["op"]
        if op == "END":
            end_step = ins["step"]
            end_row = ins["row0"]
            break
        new = (prev is None or prev in _UNCONDITIONAL or op in _UNCONDITIONAL or ins["label"]
               or ins["statement"] or (_is_start(op) and not _is_contact(prev)))
        if new:
            starts.append(ins["row0"])
            rungs.append({"rung": len(rungs) + 1, "start_step": ins["step"], "instructions": [],
                          "steps": []})
            if ins["statement"]:
                rungs[-1]["statement"] = " / ".join(ins["statement"])
            if ins["label"]:
                rungs[-1]["label"] = ins["label"]
        r = rungs[-1]
        r["instructions"].append(" ".join([op] + ins["operands"]))
        r["steps"].append(ins["step"])
        if ins["note"]:
            r.setdefault("notes", {})[str(ins["step"])] = " ".join(ins["note"])
        prev = op
    out = {"rungs": rungs, "end_step": end_step}
    if _raw:
        bounds = starts + [end_row]
        out.update(rows=rows, header_row=hi, cols=col,
                   spans=[(bounds[i], bounds[i + 1]) for i in range(len(starts))],
                   first_row=starts[0] if starts else end_row, end_row=end_row)
    return out


def _read_csv_file(path: str) -> str:
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    return raw.decode("mbcs", "replace")


def export_program_csv(path: str, timeout: float = 10.0) -> str:
    """Edit > Write to CSV File on the active ladder editor; returns the file text."""
    import os
    app, main = _connect()
    gui._close_symbol_boxes(app, main)
    if gui._blocking_dialogs(app, main):
        raise GuiError("Close the open GX Works2 dialog first.")
    gui._focus_editor(main, ensure_write_mode=False, focus=False)
    try:
        os.remove(path)
    except OSError:
        pass
    base = gui._handles(app)
    gui._command(main, CMD_WRITE_CSV)
    q = _wait_window(app, lambda w: w.handle not in base and w.window_text().strip()
                     in ("MELSOFT Series GX Works2", "Write to CSV File"), timeout=4)
    if q is None:
        raise GuiError("Write to CSV File did not open (is a ladder editor active?)")
    if q.window_text().strip() != "Write to CSV File":
        text = " ".join(gui._dialog_info(q)["text"])
        if "CSV" not in text:
            if not _press(q, "no"):
                _close_window(q)
            raise GuiError(f"unexpected question: {text}")
        base2 = gui._handles(app)
        _press(q, "yes")                     # "Currently displayed ladder will be written to CSV file"
        q = _wait_window(app, lambda w: w.handle not in base2
                         and w.window_text().strip() == "Write to CSV File", timeout=4)
        if q is None:
            raise GuiError("Write to CSV File dialog did not open")
    dlg = q
    try:
        edit = _need((c for c in dlg.descendants() if c.friendly_class_name() == "Edit"), "CSV file name box")
        edit.set_edit_text(path)
        base3 = gui._handles(app)
        btn = _need((c for c in dlg.descendants() if c.friendly_class_name() == "Button"
                     and _norm(c.window_text()) == "save"), "Save button")
        btn.click()
        deadline = time.time() + timeout
        last = -1
        while time.time() < deadline:
            msg = _new_message(app, base3)
            if msg:
                _close_message(msg)
                raise GuiError(f"CSV export failed: {msg['info']['text']}")
            if os.path.isfile(path):
                size = os.path.getsize(path)
                if size > 0 and size == last and not _alive(dlg):
                    break
                last = size
            time.sleep(0.05)
        else:
            raise GuiError("CSV export timed out")
    finally:
        if _alive(dlg):
            _press(dlg, "cancel")
    return _read_csv_file(path)


def read_program_csv() -> dict:
    """Whole active program in one 'Write to CSV File' export (about 1 s, any size)."""
    import os
    from . import files
    total = total_steps()
    path = str(files.workdir() / "_program_export.csv")
    try:
        text = export_program_csv(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    p = parse_program_csv(text)
    end_step = p["end_step"] if p["end_step"] is not None else (total - 1 if total else None)
    return {"ok": True, "method": "csv", "total_steps": total, "end_step": end_step,
            "rung_count": len(p["rungs"]), "rungs": p["rungs"]}


def read_program(max_rungs: int = 500, method: str = "auto") -> dict:
    """Instruction list of the whole active program, grouped by rung (ladder block).
    method: "csv" (Write to CSV File, fast), "list" (Edit List of Ladder Block per rung, slow),
    "auto" = csv, falling back to list if the export fails."""
    if method in ("auto", "csv"):
        try:
            return read_program_csv()
        except Exception as e:
            if method == "csv":
                raise
            fallback_reason = str(e)
        out = _read_program_list(max_rungs)
        out["csv_failed"] = fallback_reason
        return out
    return _read_program_list(max_rungs)


def _read_program_list(max_rungs: int = 500) -> dict:
    total = total_steps()
    if total is None:
        raise GuiError("step count not found in the window title (open a ladder program)")
    end_step = total - 1
    rungs = []
    step = 0
    tries = 0
    saved_clip = _get_clip()
    try:
        return _read_loop(rungs, step, tries, end_step, total, max_rungs)
    finally:
        if saved_clip is not None:
            try:
                gui._set_clipboard(saved_clip)
            except Exception:
                pass


def _read_loop(rungs, step, tries, end_step, total, max_rungs):
    """Fast path: first rung via Jump, then 'Jump to Next Ladder Block Start'. Falls back to
    step-by-step jumping if the cursor does not advance."""
    r = read_block(0)
    if not r["ok"] or not r["rows"]:
        return {"ok": False, "error": f"could not read the first rung: {r.get('error')}",
                "rungs": rungs, "total_steps": total}
    app, main = _connect()
    while True:
        rows = r["rows"]
        if rows[0][1].upper() == "END":
            break
        rungs.append({"rung": len(rungs) + 1, "start_step": rows[0][0],
                      "instructions": [ins for _, ins in rows], "steps": [s for s, _ in rows]})
        if rows[-1][0] + 1 >= end_step or len(rungs) >= max_rungs:
            break
        gui._command(main, CMD_NEXT_BLOCK)
        time.sleep(0.15)
        try:
            d = ListDialog(fast=True)
        except GuiError:
            break                                   # cursor on END: no block to list
        try:
            r = {"ok": True, "rows": d.read(restore_clipboard=False)}
        finally:
            d.cancel()
        if not r["rows"] or r["rows"][0][0] <= rungs[-1]["start_step"]:
            # did not advance: continue with the slower step-based reader
            return _read_loop_steps(rungs, rungs[-1]["steps"][-1] + 1, 0, end_step, total, max_rungs)
    return {"ok": True, "total_steps": total, "end_step": end_step, "rung_count": len(rungs),
            "rungs": rungs}


def _read_loop_steps(rungs, step, tries, end_step, total, max_rungs):
    first_call = True
    while step < end_step and len(rungs) < max_rungs:
        r = read_block(step, fast=not first_call)
        first_call = False
        if not r["ok"] or not r["rows"]:
            return {"ok": False, "error": f"could not read the rung at step {step}: {r.get('error')}",
                    "rungs": rungs, "total_steps": total}
        rows = r["rows"]
        first = rows[0][0]
        if rungs and first <= rungs[-1]["start_step"]:
            # landed inside the previous rung (multi-step last instruction): try the next step
            step += 1
            tries += 1
            if tries > 12:
                return {"ok": False, "error": f"stuck after step {rungs[-1]['start_step']}", "rungs": rungs}
            continue
        tries = 0
        rungs.append({"rung": len(rungs) + 1, "start_step": first,
                      "instructions": [ins for _, ins in rows], "steps": [s for s, _ in rows]})
        step = rows[-1][0] + 1
    return {"ok": True, "total_steps": total, "end_step": end_step, "rung_count": len(rungs),
            "rungs": rungs}


def program_text(prog: dict) -> str:
    """Human/agent friendly listing: one rung per paragraph, step numbers in front."""
    out = []
    for r in prog["rungs"]:
        head = f"; rung {r['rung']} (step {r['start_step']})"
        if r.get("label"):
            head += f" [{r['label']}]"
        if r.get("statement"):
            head += f"  statement: {r['statement']}"
        out.append(head)
        notes = r.get("notes", {})
        out += [f"{s:5d}  {i}" + (f"    ; note: {notes[str(s)]}" if str(s) in notes else "")
                for s, i in zip(r["steps"], r["instructions"])]
    out.append(f"{prog.get('end_step', '?'):>5}  END")
    return "\n".join(out)


def write_block(step: int, lines: list[str]) -> dict:
    """Replace the rung containing `step` by the instruction lines (converted by GX Works2).
    The lines may form several rungs; they then replace the one rung."""
    lines = [_norm_ins(x) for x in lines if x.strip()]
    return edit_block(step, lambda rows: lines)


def edit_block(step: int, make, first: bool = True, _retry: bool = True) -> dict:
    """Jump to `step`, open the list editor ONCE, read the rung, let make(rows) decide the new
    instruction lines (or return a dict = refuse, nothing changed), type them, verify the
    read-back and press OK (convert). first=False skips focusing (for a batch of edits).
    If GX ignores OK, the edit is cancelled (nothing changed) and done again once."""
    j = jump(step, _checked=not first)
    if not j["ok"]:
        return {"ok": False, "stage": "jump", "error": j.get("message")}
    d = ListDialog(fast=not first)
    try:
        before = d.read(restore_clipboard=False)
        lines = make(before)
        if isinstance(lines, dict):
            d.cancel()
            return lines
        lines = [_norm_ins(x) for x in lines if x.strip()]
        got = d.set_rows(lines, n=before, restore_clipboard=False)
    except BaseException:               # also abort.Aborted (Esc): cancel = rung unchanged
        d.cancel()
        raise
    if [_same_ins(i) for _, i in got] != [_same_ins(x) for x in lines]:
        d.cancel()
        return {"ok": False, "stage": "typing", "expected": lines, "grid": got,
                "note": "The grid did not take the text as typed; nothing was changed."}
    with abort.protect():               # OK pressed: let GX finish converting before a stop
        return _finish_block(d, step, make, before, lines, _retry)


def _finish_block(d, step, make, before, lines, _retry) -> dict:
    steps_before = total_steps()
    res = d.finish(True)
    if res and res.get("stuck"):
        d.cancel()
        if _alive(d.dlg):
            return {"ok": False, "stage": "convert", "gx_message": res["error"],
                    "note": "The list editor did not close; close it in GX Works2."}
        if _retry:
            out = edit_block(step, make, first=True, _retry=False)
            out["retried_after_ignored_ok"] = True
            return out
        return {"ok": False, "stage": "convert", "gx_message": res["error"], "before": before,
                "note": "GX Works2 ignored OK twice; the rung was left unchanged."}
    if res and res.get("error"):
        d.cancel()
        return {"ok": False, "stage": "convert", "gx_message": res["error"], "before": before,
                "note": "GX Works2 rejected the list; the rung was left unchanged."}
    return {"ok": True, "replaced_step": before[0][0] if before else step, "before": [i for _, i in before],
            "after": lines, "total_steps_before": steps_before, "total_steps_after": total_steps()}


class _Clip:
    """Save the user's clipboard once around a batch of list-editor reads."""

    def __enter__(self):
        self.saved = _get_clip()
        return self

    def __exit__(self, *exc):
        if self.saved is not None:
            try:
                gui._set_clipboard(self.saved)
            except Exception:
                pass


# ------------------------------------------------------------------ program cache

_cache: dict = {}


def _cache_key() -> tuple:
    _, main = _connect()
    return (main.window_text(),)


def get_program(refresh: bool = False) -> dict:
    """read_program() with a cache keyed on the window title (project, editor, step count).
    Every edit made by this module clears the cache."""
    key = _cache_key()
    if not refresh and _cache.get("key") == key:
        return _cache["prog"]
    prog = read_program()
    if prog.get("ok"):
        _cache.update(key=_cache_key(), prog=prog)
    return prog


def _invalidate():
    _cache.clear()


# ------------------------------------------------------------------ navigation

def goto(step: int | None = None, rung: int | None = None) -> dict:
    """Put the cursor on a step, or on the first step of rung N (1-based)."""
    if (step is None) == (rung is None):
        raise GuiError("give either step or rung")
    if rung is not None:
        prog = get_program()
        if not prog.get("ok"):
            return prog
        if not 1 <= rung <= len(prog["rungs"]):
            return {"ok": False, "error": f"rung {rung} does not exist (1..{len(prog['rungs'])})"}
        step = prog["rungs"][rung - 1]["start_step"]
    j = jump(step)
    out = {"ok": j["ok"], "step": step}
    if not j["ok"]:
        out["error"] = j.get("message")
    return out


def _plain(rows) -> list[str]:
    """Instructions of list-editor rows without statement rows (';*...') and notes ('...;*note')."""
    out = []
    for _, t in rows:
        t = t.strip()
        if t.startswith(";"):
            continue
        out.append(_norm_ins(t.split(";", 1)[0]))
    return out


def _strip_nop(lines: list[str]) -> list[str]:
    out = list(lines)
    while out and out[-1] == "NOP":
        out.pop()
    return out


def _keep_statements(rows, new_plain: list[str]) -> list[str]:
    """List-editor lines for `new_plain` (same count as the plain rows) keeping the rung's
    statement rows (';*...') and per-instruction notes ('...;*note')."""
    out, k = [], 0
    for _, t in rows:
        t = t.strip()
        if t.startswith(";"):
            out.append(t)
            continue
        note = (";" + t.split(";", 1)[1]) if ";" in t else ""
        out.append(new_plain[k] + note)
        k += 1
    return out


def _check_expect(rows, expect_first: str) -> str | None:
    plain = _plain(rows)
    if expect_first and plain and plain[0] != _norm_ins(expect_first):
        return (f"rung at that step starts with '{plain[0]}', not '{expect_first}' "
                "(program changed? read it again)")
    return None


def _validate(il: str, prof) -> tuple[list[str], dict | None]:
    from .mnemonic import validate
    res = validate(il, prof)
    if not res.ok:
        return [], {"ok": False, "stage": "validation", "errors": res.errors, "warnings": res.warnings}
    return [i.text for i in res.instructions], None


# ------------------------------------------------------------------ rung edits

def replace_rung(step: int, il: str, prof, expect_first: str = "") -> dict:
    lines, err = _validate(il, prof)
    if err:
        return err

    def make(rows):
        bad = _check_expect(rows, expect_first)
        return {"ok": False, "stage": "check", "error": bad} if bad else lines

    with _Clip():
        out = edit_block(step, make)
    _invalidate()
    return out


def insert_rung(step: int, il: str, prof, where: str = "before") -> dict:
    """Insert new rung(s) before/after the rung containing `step`."""
    if where not in ("before", "after"):
        raise GuiError("where must be 'before' or 'after'")
    lines, err = _validate(il, prof)
    if err:
        return err
    seen = {}
    target, mode = step, where
    if where == "after":
        # "after rung R" = "before the next rung": only new rows are typed, R is not touched
        prog = get_program()
        if prog.get("ok"):
            r = next((r for r in prog["rungs"] if r["start_step"] <= step < _next_start(prog, r)), None)
            i = prog["rungs"].index(r) if r else -1
            if r is not None and i + 1 < len(prog["rungs"]):
                target, mode = prog["rungs"][i + 1]["start_step"], "before"
                seen["start"] = r["start_step"]
                want_next = [_norm_ins(x) for x in prog["rungs"][i + 1]["instructions"]]

    def make(rows):
        old = [i for _, i in rows]
        if target != step and _strip_nop(_plain(rows)) != _strip_nop(want_next):
            return {"ok": False, "stage": "check", "error": "program changed; read it again"}
        seen.setdefault("start", rows[0][0] if rows else step)
        return lines + old if mode == "before" else old + lines

    with _Clip():
        out = edit_block(target, make)
    _invalidate()
    out["inserted"] = lines
    out["where"] = f"{where} rung at step {seen.get('start', step)}"
    return out


def nop_batch_delete(focus: bool = True) -> dict:
    app, main = _connect()
    if focus:
        gui._focus_editor(main, ensure_write_mode=True)
    before = total_steps()
    base = gui._handles(app)
    gui._command(main, CMD_NOP_DELETE)
    q = _wait_window(app, lambda w: w.handle not in base and "nop batch delete" in
                     " ".join(gui._dialog_info(w)["text"]).lower(), timeout=4)
    if q is None:
        return {"ok": False, "error": "NOP batch delete question did not appear"}
    _press(q, "yes")
    deadline = time.time() + 3.0               # done when the title's step count drops
    while time.time() < deadline:
        msg = _new_message(app, base)
        if msg:
            _close_message(msg)
            return {"ok": False, "error": msg["info"]["text"]}
        now = total_steps()
        if before is None or (now is not None and now < before):
            break
        time.sleep(0.05)
    return {"ok": True}


def delete_rung(step: int, expect_first: str = "") -> dict:
    """Delete the rung containing `step`: it is replaced by NOP, then NOP Batch Delete runs.
    (NOP Batch Delete removes every NOP of the program; the result reports if others went too.)"""
    out = delete_rungs([{"step": step, "expect_first": expect_first}])
    if out.get("ok") and len(out.get("deleted", [])) == 1:
        d = out.pop("deleted")[0]
        out.update(deleted_step=d["step"], deleted=d["instructions"])
    return out


def delete_rungs(items: list) -> dict:
    """Delete several rungs in one go: each becomes NOP (bottom-up, so the other step numbers
    stay valid), then ONE NOP Batch Delete. items: [{"step": 12, "expect_first": "LD X0"}, ...]
    or plain step numbers. Every rung is checked against the fast CSV read of the program and
    against the list editor before it is changed; any mismatch stops before the first change."""
    norm = []
    for it in items:
        if isinstance(it, dict):
            norm.append((int(it["step"]), str(it.get("expect_first") or "")))
        else:
            norm.append((int(it), ""))
    if not norm:
        return {"ok": False, "error": "no steps given"}
    prog = get_program()        # cached per window title; the list editor re-checks each rung
    if not prog.get("ok"):
        return {"ok": False, "stage": "read", "error": prog.get("error")}
    targets: dict[int, dict] = {}
    for step, expect in norm:
        r = next((r for r in prog["rungs"] if r["start_step"] <= step < _next_start(prog, r)), None)
        if r is None:
            return {"ok": False, "stage": "check", "error": f"no rung contains step {step} (END or past it?)"}
        if expect and _norm_ins(r["instructions"][0]) != _norm_ins(expect):
            return {"ok": False, "stage": "check",
                    "error": f"rung at step {step} starts with '{r['instructions'][0]}', not '{expect}' "
                             "(program changed? read it again)"}
        targets[r["start_step"]] = r
    before = total_steps()
    done = []
    with _Clip():
        for i, start in enumerate(sorted(targets, reverse=True)):
            r = targets[start]
            want = [_norm_ins(x) for x in r["instructions"]]

            def make(rows, want=want, start=start):
                # a NOP left by the rung below (deleted just before) joins this block: ignore it
                if not rows or rows[0][0] != start or _strip_nop(_plain(rows)) != _strip_nop(want):
                    return {"ok": False, "stage": "check",
                            "error": f"list editor shows {[t for _, t in rows]} at step {start}, "
                                     f"expected {want}"}
                return ["NOP"]

            w = edit_block(start, make, first=(i == 0))
            _invalidate()
            if not w["ok"]:
                out = {"ok": False, "failed_step": start, "error": w,
                       "deleted": [], "nop_rungs_pending": [d["step"] for d in done]}
                if done:                                 # leave no stray NOP behind
                    n = nop_batch_delete()
                    out["deleted"] = done if n["ok"] else []
                    out["nop_rungs_pending"] = [] if n["ok"] else out["nop_rungs_pending"]
                return out
            done.append({"step": start, "instructions": r["instructions"],
                         "size": _next_start(prog, r) - start})
    n = nop_batch_delete(focus=False)
    after = total_steps()
    _invalidate()
    size = sum(d.pop("size") for d in done)
    out = {"ok": n["ok"], "deleted": sorted(done, key=lambda d: d["step"]),
           "total_steps_before": before, "total_steps_after": after}
    if before is not None and after is not None and before - after != size:
        out["note"] = (f"program shrank by {before - after} steps, the deleted rungs had {size}: "
                       "NOP Batch Delete also removed other NOP step(s)")
    if not n["ok"]:
        out["error"] = n.get("error")
    return out


def _next_start(prog: dict, r: dict) -> int:
    i = prog["rungs"].index(r)
    if i + 1 < len(prog["rungs"]):
        return prog["rungs"][i + 1]["start_step"]
    return prog.get("end_step") or r["steps"][-1] + 1


# ------------------------------------------------------------------ devices

_DEV_RE = re.compile(r"^(?:K(\d+))?([A-Z]{1,2})(\d+)$")
_BIT_DEVS = {"X", "Y", "M", "S", "L", "B", "F", "SM", "SB"}
_OCTAL = {"X", "Y"}  # on FX; Q/L use hex but the program text then matches as written


def parse_device(tok: str, octal_xy: bool = True):
    """'X005' -> ('X', 5, 1); 'K2Y010' -> ('Y', 8, 8) (start, bit count). None if not a device."""
    m = _DEV_RE.match(tok.upper())
    if not m:
        return None
    digits, dev, num = m.groups()
    if dev in ("K", "H"):
        return None
    base = 8 if (octal_xy and dev in _OCTAL) else 10
    try:
        n = int(num, base)
    except ValueError:
        return None
    width = int(digits) * 4 if digits else 1
    return dev, n, width


def _fmt_dev(dev: str, n: int, octal_xy: bool, like: str) -> str:
    """Format a device number like the original token (zero padding kept)."""
    base = 8 if (octal_xy and dev in _OCTAL) else 10
    s = format(n, "o") if base == 8 else str(n)
    m = re.match(r"^(?:K\d+)?[A-Z]{1,2}(\d+)$", like.upper())
    if m:
        s = s.zfill(len(m.group(1)))
    return s


def _touches(tok: str, dev: str, n: int, octal_xy: bool) -> bool:
    p = parse_device(tok, octal_xy)
    if p is None:
        return False
    d, start, width = p
    return d == dev and start <= n < start + width


ROLE_COIL = {"OUT", "SET", "RST", "PLS", "PLF"}


def _role(op: str, idx: int) -> str:
    if op in ROLE_COIL:
        return "coil" if op == "OUT" else op.lower()
    if op.startswith(("LD", "AND", "OR", "ANI")):
        return "contact"
    return "operand" if idx else "operand"


def find_device(device: str, prog: dict, octal_xy: bool = True) -> dict:
    p = parse_device(device, octal_xy)
    if p is None:
        raise GuiError(f"'{device}' is not a device like X5, Y010, M100, D0, T3")
    dev, n, _ = p
    hits = []
    for r in prog["rungs"]:
        for s, ins in zip(r["steps"], r["instructions"]):
            parts = ins.split()
            for i, tok in enumerate(parts[1:]):
                if _touches(tok, dev, n, octal_xy):
                    hits.append({"rung": r["rung"], "step": s, "instruction": ins,
                                 "role": _role(parts[0], i), "as": tok})
    return {"device": device, "count": len(hits), "uses": hits}


def cross_reference(prog: dict, octal_xy: bool = True) -> dict:
    """Every device: where it is used and how; plus double coils and coils never read."""
    table: dict[str, list] = {}
    for r in prog["rungs"]:
        for s, ins in zip(r["steps"], r["instructions"]):
            parts = ins.split()
            for i, tok in enumerate(parts[1:]):
                p = parse_device(tok, octal_xy)
                if p is None:
                    continue
                dev, start, width = p
                for k in range(start, start + width):
                    name = f"{dev}{format(k, 'o') if (octal_xy and dev in _OCTAL) else k}"
                    table.setdefault(name, []).append(
                        {"rung": r["rung"], "step": s, "role": _role(parts[0], i), "instruction": ins})
    double = sorted(d for d, uses in table.items()
                    if sum(1 for u in uses if u["role"] == "coil") > 1)
    unread = sorted(d for d, uses in table.items()
                    if d[0] in "MS" and any(u["role"] in ("coil", "set") for u in uses)
                    and not any(u["role"] == "contact" for u in uses))
    undriven = sorted(d for d, uses in table.items()
                      if d[0] in "MY" and any(u["role"] == "contact" for u in uses)
                      and not any(u["role"] in ("coil", "set", "rst", "pls", "plf", "operand") for u in uses))

    def key(d):
        m = re.match(r"([A-Z]+)(\d+)", d)
        return (m.group(1), int(m.group(2), 8 if (octal_xy and m.group(1) in _OCTAL) else 10)) if m else (d, 0)

    return {"devices": {d: table[d] for d in sorted(table, key=key)},
            "double_coils": double, "coils_never_read": unread, "contacts_never_driven": undriven}


def replace_device(old: str, new: str, prog: dict, octal_xy: bool = True, dry_run: bool = True) -> dict:
    """Replace a device in every instruction (whole tokens; K2Y010-style ranges are refused when
    they only partly cover the device). dry_run=True only lists the rung changes."""
    po, pn = parse_device(old, octal_xy), parse_device(new, octal_xy)
    if po is None or pn is None:
        raise GuiError("old and new must be devices")
    if po[2] != 1 or pn[2] != 1:
        raise GuiError("give single devices (X5 -> X7), not digit ranges")
    dev_o, n_o, _ = po
    dev_n, n_n, _ = pn
    changes, problems = [], []
    for r in prog["rungs"]:
        new_ins, changed = [], False
        for ins in r["instructions"]:
            parts = ins.split()
            out = [parts[0]]
            for tok in parts[1:]:
                p = parse_device(tok, octal_xy)
                if p and p[0] == dev_o and p[2] == 1 and p[1] == n_o:
                    out.append(dev_n + _fmt_dev(dev_n, n_n, octal_xy, tok))
                    changed = True
                elif p and p[0] == dev_o and p[2] > 1 and p[1] <= n_o < p[1] + p[2]:
                    problems.append(f"rung {r['rung']}: '{ins}' uses {old} inside {tok}; change it by hand")
                    out.append(tok)
                else:
                    out.append(tok)
            new_ins.append(" ".join(out))
        if changed:
            changes.append({"rung": r["rung"], "start_step": r["start_step"],
                            "before": r["instructions"], "after": new_ins})
    if dry_run or problems:
        return {"ok": not problems, "dry_run": True, "changes": changes, "problems": problems,
                "next": "call again with dry_run=False to apply" if changes and not problems else None}
    done = []
    # bottom-up so earlier start steps stay valid
    with _Clip():
        for i, ch in enumerate(sorted(changes, key=lambda c: -c["start_step"])):
            want = [_norm_ins(x) for x in ch["before"]]

            def make(rows, want=want, ch=ch):
                if _plain(rows) != want:
                    return {"ok": False, "stage": "check",
                            "error": f"rung at step {ch['start_step']} changed; read the program again"}
                return _keep_statements(rows, ch["after"])

            res = edit_block(ch["start_step"], make, first=(i == 0))
            _invalidate()
            done.append({"rung": ch["rung"], "ok": res["ok"], **({} if res["ok"] else {"error": res})})
            if not res["ok"]:
                break
    return {"ok": all(d["ok"] for d in done), "dry_run": False, "applied": done, "changes": changes}
