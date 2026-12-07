"""Device comments, line statements and notes, written straight into the open project.

Device comments: the Global Device Comment editor (Navigation > Global Device Comment). Typing a
device into its "Device Name" box + Enter puts the active cell on that device's Comment cell, so
each comment is typed and read back. The editor is closed afterwards so the ladder editor is
the active window again.

Statements / notes: Edit > Documentation > Statement (1646) / Note (1647) are TOGGLE modes. In the
mode, Enter on the cursor opens "Enter Line Statement" / "Enter Note". The mode is switched off
again afterwards (otherwise typing ladder would open these boxes), then the program is converted.
A statement belongs to the rung at the cursor; a note to the output instruction at the cursor.
"""
from __future__ import annotations

import re
from . import abort
from .abort import time  # sleep() stops on Esc (abort.py)

from . import gui
from .gui import GuiError, _connect, _need, _norm, _windows_of
from .ladder_edit import _alive, _get_clip, _press, _wait_window

CMD_STATEMENT = 1646
CMD_NOTE = 1647
for _c in (CMD_STATEMENT, CMD_NOTE):
    gui.ALLOWED_COMMANDS.add(_c)

def _send(keys: str, pause: float = 0.01, **kw):
    # pywinauto's default 0.05 s per key made every search/copy ~0.5 s slower
    gui._imports()[2](keys, pause=pause, **kw)


_keys = lambda: _send  # noqa: E731


# ------------------------------------------------------------------ device comments

def _mdi(main):
    return main.child_window(class_name="MDIClient")


def _comment_editor(main):
    for c in _mdi(main).children():
        try:
            if c.window_text().startswith("Device Comment"):
                return c
        except Exception:
            pass
    return None


def _open_comment_editor():
    app, main = _connect()
    ed = _comment_editor(main)
    if ed is not None:
        return ed
    trees = [c for c in main.descendants() if c.class_name() == "SysTreeView32"]
    item = tree = None
    for t in trees:
        try:
            for r in t.roots():
                if r.text().strip() == "Global Device Comment":
                    item, tree = r, t
        except Exception:
            pass
    if item is None:
        raise GuiError("'Global Device Comment' not found in the Project tree (show the Navigation window)")
    item.select()
    time.sleep(0.2)
    tree.set_focus()
    _keys()("{ENTER}")
    deadline = time.time() + 6
    while time.time() < deadline:
        ed = _comment_editor(main)
        if ed is not None:
            time.sleep(0.4)
            return ed
        time.sleep(0.2)
    raise GuiError("Device comment editor did not open")


class CommentEditor:
    def __init__(self):
        self.app, self.main = _connect()
        if gui._blocking_dialogs(self.app, self.main):
            raise GuiError("Close the open GX Works2 dialog first.")
        self.was_open = _comment_editor(self.main) is not None
        self.ed = _open_comment_editor()
        ctrls = self.ed.descendants()
        self.box = _need((c for c in ctrls if c.friendly_class_name() == "Edit" and c.control_id() == 1001), "comment editor Device Name box")
        self.sheet = _need((c for c in ctrls if "SpreadSheet" in c.class_name()), "comment editor grid")

    def _goto(self, dev: str):
        self.box.set_focus()
        time.sleep(0.05)
        base = gui._handles(self.app)
        _keys()("^a" + gui.escape_keys(dev) + "{ENTER}")
        time.sleep(0.2)
        for w in _windows_of(self.app):            # e.g. "device out of range"
            if w.handle not in base:
                info = gui._dialog_info(w)
                if [_norm(b) for b in info["buttons"]] == ["ok"]:
                    _press(w, "ok")
                    raise GuiError(f"{dev}: {' '.join(info['text'])}")
        self.sheet.set_focus()
        time.sleep(0.08)

    def read(self, dev: str) -> tuple[str, str]:
        self._goto(dev)
        gui._set_clipboard("")
        _keys()("+{LEFT}^c")
        txt = ""
        for _ in range(40):
            txt = _get_clip() or ""
            if txt:
                break
            time.sleep(0.02)
        _keys()("{RIGHT}")
        name, _, comment = txt.rstrip("\r\n").partition("\t")
        return name.strip(), comment

    @abort.protected                    # one comment cell: finish it, stop before the next
    def write(self, dev: str, text: str) -> dict:
        # Edit inside the cell: F2, select the whole old text, Backspace, type, commit with an
        # arrow key. (Delete + typing sometimes brought the old text back and appended to it.)
        for _attempt in range(2):
            self._goto(dev)
            _keys()("{F2}")
            time.sleep(0.08)
            _keys()("{END}+{HOME}{BACKSPACE}")
            if text:
                _keys()(gui.escape_keys(text), with_spaces=True, pause=0.004)
            time.sleep(0.05)
            _keys()("{DOWN}")
            time.sleep(0.15)
            name, got = self.read(dev)
            if got == text:
                break
        return {"device": dev, "as": name, "comment": got, "ok": got == text}

    # ---- block mode: one search per run of neighbouring devices (M0..M5), then arrow keys

    def _copy(self, keys: str) -> str:
        """Copy with `keys` (selection + ^c); the first copy right after a search is sometimes
        lost, so retry."""
        for _attempt in range(3):
            gui._set_clipboard("")
            _keys()(keys)
            for _ in range(30):
                txt = _get_clip() or ""
                if txt:
                    return txt
                time.sleep(0.02)
            _keys()("{RIGHT}")          # back on the anchor (Comment cell)
            time.sleep(0.1)
        return ""

    def block(self, n: int) -> list[tuple[str, str]]:
        """(device, comment) of the n rows from the active Comment cell down; the active cell
        stays on the first row."""
        txt = self._copy("+{LEFT}" + ("+{DOWN %d}" % (n - 1) if n > 1 else "") + "^c")
        _keys()("{RIGHT}")              # collapses the selection back onto the first row
        time.sleep(0.05)
        lines = txt.replace("\r", "").split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        return [(name.strip(), comment) for name, _, comment in
                (line.partition("\t") for line in lines[:n])]

    def move(self, rows: int):
        if rows > 0:
            _keys()("{DOWN %d}" % rows)
        elif rows < 0:
            _keys()("{UP %d}" % -rows)
        if rows:
            time.sleep(0.04)

    @abort.protected
    def type_here(self, text: str):
        """Overwrite the active Comment cell and commit with Down (active cell -> next row)."""
        _keys()("{F2}")
        time.sleep(0.06)
        _keys()("{END}+{HOME}{BACKSPACE}")
        if text:
            _keys()(gui.escape_keys(text), with_spaces=True, pause=0.004)
        time.sleep(0.04)
        _keys()("{DOWN}")
        time.sleep(0.08)

    def close(self):
        # always close: ladder tools need the program editor active (edits stay in the project)
        if _alive(self.ed):
            try:
                self.ed.close()
            except Exception:
                pass
            time.sleep(0.3)


_DEV_RE = re.compile(r"^([A-Z]+?)([0-9][0-9A-F]*)$")
MAX_SPAN = 128      # rows walked with arrow keys instead of a new search (a search is ~1.2 s)


def dev_key(dev: str):
    """("M", "0") for "M0" / "M000"; None for devices block mode does not handle."""
    m = _DEV_RE.match(dev.strip().upper())
    if not m:
        return None
    return m.group(1), m.group(2).lstrip("0") or "0"


def _dev_value(num: str) -> int:
    # hex digits -> base 16 (Q/L X/Y); else read as decimal (octal FX X/Y over-estimates the
    # row distance, which only makes the copied block a bit longer)
    return int(num, 16) if any(c in "ABCDEF" for c in num) else int(num)


def plan_blocks(devices: list[str], max_span: int = MAX_SPAN) -> tuple[list[list[str]], list[str]]:
    """Group devices into runs of the same kind that lie close together, sorted, so each run
    needs one search in the comment editor. Returns (blocks, singles)."""
    by_kind: dict[str, list[tuple[int, str]]] = {}
    singles = []
    for d in devices:
        k = dev_key(d)
        if k is None:
            singles.append(d)
        else:
            by_kind.setdefault(k[0], []).append((_dev_value(k[1]), d))
    blocks = []
    for kind in by_kind:
        cur, start = [], None
        for v, d in sorted(by_kind[kind]):
            if cur and v - start >= max_span:
                blocks.append(cur)
                cur = []
            if not cur:
                start = v
            cur.append(d)
        if cur:
            blocks.append(cur)
    return blocks, singles


def _span(block: list[str]) -> int:
    return _dev_value(dev_key(block[-1])[1]) - _dev_value(dev_key(block[0])[1]) + 1


def _write_block(ed: CommentEditor, block: list[str], want: dict[str, str]) -> tuple[list, list]:
    """One search for the first device, one copy of the rows, arrow keys to each device whose
    comment differs, one copy to check. Returns (results, devices left for one-by-one)."""
    ed._goto(block[0])
    span = _span(block)
    rows = ed.block(span)
    if not rows or dev_key(rows[0][0]) != dev_key(block[0]):
        return [], block
    index = {dev_key(n): i for i, (n, _) in enumerate(rows)}
    results, left, written = [], [], {}
    pos = 0
    for d in block:
        i = index.get(dev_key(d))
        if i is None:
            left.append(d)
            continue
        if rows[i][1] == want[d]:
            results.append({"device": d, "as": rows[i][0], "comment": want[d], "ok": True,
                            "unchanged": True})
            continue
        ed.move(i - pos)
        ed.type_here(want[d])
        pos = i + 1
        written[i] = d
    if not written:
        return results, left
    ed.move(-pos)
    after = ed.block(span)
    for i, d in written.items():
        got = after[i][1] if i < len(after) else None
        if got == want[d]:
            results.append({"device": d, "as": rows[i][0], "comment": got, "ok": True})
        else:
            left.append(d)                  # retried one by one
    for i, (name, old) in enumerate(rows):  # a row we did not mean to touch changed: put it back
        if i not in written and i < len(after) and after[i][1] != old:
            r = ed.write(name, old)
            results.append({"device": name, "restored": True, "ok": r["ok"],
                            "comment": r.get("comment")})
    return results, left


def set_comments(comments: dict[str, str]) -> dict:
    """Write device comments ({"X0": "Start button", "Y0": ""} - empty text clears).
    Neighbouring devices (M0..M5) share one search; comments that are already right are not
    typed again."""
    want: dict[str, str] = {}
    for dev, text in comments.items():
        want[dev.strip().upper()] = (text or "").strip()
    blocks, singles = plan_blocks(list(want))
    ed = CommentEditor()
    out = []
    t0 = time.time()
    try:
        for block in blocks:
            try:
                res, left = _write_block(ed, block, want)
            except GuiError:
                res, left = [], block
            out += res
            singles += left
        for dev in singles:
            try:
                out.append(ed.write(dev, want[dev]))
            except GuiError as e:
                out.append({"device": dev, "ok": False, "error": str(e)})
    finally:
        ed.close()
    return {"ok": all(r["ok"] for r in out), "results": out,
            "searches": len(blocks) + len(singles),
            "unchanged": sum(1 for r in out if r.get("unchanged")),
            "seconds": round(time.time() - t0, 1),
            "any_written": any(r["ok"] and not r.get("unchanged") for r in out)}


def read_comments(devices: list[str]) -> dict:
    devs = [d.strip().upper() for d in devices]
    blocks, singles = plan_blocks(devs)
    ed = CommentEditor()
    res = {}
    try:
        for block in blocks:
            try:
                ed._goto(block[0])
                rows = ed.block(_span(block))
            except GuiError:
                rows = []
            index = {dev_key(n): (n, c) for n, c in rows}
            for d in block:
                if dev_key(d) in index:
                    n, c = index[dev_key(d)]
                    res[n or d] = c
                else:
                    singles.append(d)
        for d in singles:
            try:
                name, c = ed.read(d)
                res[name or d] = c
            except GuiError as e:
                res[d] = f"<error: {e}>"
    finally:
        ed.close()
    return {"ok": True, "comments": res}



# ------------------------------------------------------------------ statements / notes

CMD_DOC_BATCH = 1648      # Edit > Documentation > Statement/Note Batch Edit...
gui.ALLOWED_COMMANDS.add(CMD_DOC_BATCH)
BATCH_TITLE = "Statement/Note Batch Edit"
TAB_STATEMENT, TAB_NOTE = 0, 3   # tabs: Line Statement, P Statement, I Statement, Note


def to_ansi(text: str) -> tuple[str, bool]:
    """Statements/notes are stored in the ANSI code page: drop Vietnamese diacritics etc.
    Returns (text, changed)."""
    try:
        text.encode("mbcs", errors="strict")
        return text, False
    except UnicodeEncodeError:
        pass
    import unicodedata
    t = text.replace("đ", "d").replace("Đ", "D")
    t = "".join(ch for ch in unicodedata.normalize("NFD", t) if unicodedata.category(ch) != "Mn")
    t = t.encode("mbcs", errors="replace").decode("mbcs")
    return t, True


class DocBatch:
    """The Statement/Note Batch Edit dialog. Tabs are switched with the keyboard (calling
    TabControl.select across 64/32-bit processes crashed GX Works2)."""

    def __init__(self):
        self.app, self.main = _connect()
        if gui._blocking_dialogs(self.app, self.main):
            raise GuiError("Close the open GX Works2 dialog first.")
        gui._focus_editor(self.main, ensure_write_mode=True)
        base = gui._handles(self.app)
        gui._command(self.main, CMD_DOC_BATCH)
        self.w = _wait_window(self.app, lambda x: x.handle not in base
                              and x.window_text().strip() == BATCH_TITLE, timeout=6)
        if self.w is None:
            raise GuiError("Statement/Note Batch Edit did not open")
        self.tabctl = None
        for _ in range(60):     # controls come later, and the first window can be replaced
            for x in _windows_of(self.app):
                if x.handle not in base and x.window_text().strip() == BATCH_TITLE:
                    self.w = x
            try:
                kids = self.w.descendants()
            except Exception:
                kids = []
            self.tabctl = next((c for c in kids if c.friendly_class_name() == "TabControl"), None)
            if self.tabctl is not None and any("SpreadSheet" in c.class_name() for c in kids):
                break
            self.tabctl = None
            time.sleep(0.1)
        if self.tabctl is None:
            gui._close_window(self.w)
            raise GuiError("Statement/Note Batch Edit did not finish opening")
        time.sleep(0.2)

    def tab(self, n: int):
        if getattr(self, "cur_tab", None) == n:
            return
        self.cur_tab = n
        self.tabctl.set_focus()
        time.sleep(0.05)
        _keys()("{HOME}" + "{RIGHT}" * n)
        time.sleep(0.4)
        self.sheet = _need((s for s in self.w.descendants() if "SpreadSheet" in s.class_name() and s.is_visible()), "batch edit grid")

    def rows(self) -> list[list]:
        self.sheet.set_focus()
        gui._set_clipboard("")
        _keys()("^{HOME}+^{END}^c")
        txt = ""
        for _ in range(50):
            txt = _get_clip() or ""
            if txt:
                break
            time.sleep(0.02)
        _keys()("^{HOME}")
        out = []
        for line in txt.splitlines():
            parts = line.split("\t")
            while len(parts) < 3:
                parts.append("")
            step = int(parts[1]) if parts[1].strip().isdigit() else None
            out.append([parts[0].strip(), step, parts[2]])
        return out

    def _cell(self, row: int):
        self.sheet.set_focus()
        _keys()("^{HOME}" + ("{DOWN %d}" % row if row else "") + "{RIGHT}{RIGHT}")   # type, step, TEXT
        time.sleep(0.08)

    def set_text(self, row: int, text: str):
        self._cell(row)
        _keys()("{DELETE}")
        if text:
            _keys()(gui.escape_keys(text), with_spaces=True, pause=0.004)
        # commit with an arrow key: Enter would press the dialog's default OK button
        _keys()("{UP}" if row else "{DOWN}")
        time.sleep(0.1)

    def delete_row(self, row: int):
        self._cell(row)
        btn = _need((c for c in self.w.descendants() if c.friendly_class_name() == "Button"
                     and _norm(c.window_text()) == "delete row"), "Delete Row button")
        btn.click()
        time.sleep(0.25)

    def finish(self, ok: bool) -> dict | None:
        base = gui._handles(self.app)
        if not _alive(self.w):
            return None
        btn = next((c for c in self.w.descendants() if c.friendly_class_name() == "Button"
                    and _norm(c.window_text()) == ("ok" if ok else "cancel")), None)
        if btn is None:
            gui._close_window(self.w)
            return {"error": "Batch Edit OK/Cancel button not found; dialog closed"} if ok else None
        btn.click()
        deadline = time.time() + 3
        while time.time() < deadline and _alive(self.w):
            for x in _windows_of(self.app):
                if x.handle not in base:
                    info = gui._dialog_info(x)
                    names = [_norm(b) for b in info["buttons"]]
                    if not ok and "yes" in names:          # discard our own edits
                        _press(x, "yes")
                    elif names == ["ok"]:
                        _press(x, "ok")
                        if ok:
                            return {"error": " ".join(info["text"])}
            time.sleep(0.1)
        if _alive(self.w):
            gui._close_window(self.w)
        return None


def _find_row(rows, step: int, exact: bool) -> int | None:
    best = None
    for i, (_, st, _) in enumerate(rows):
        if st is None:
            continue
        if exact and st == step:
            return i
        if not exact and st <= step and (best is None or st >= rows[best][1]):
            best = i
    return None if exact else best


def _continuations(rows, i: int) -> list[int]:
    out, j = [], i + 1
    while j < len(rows) and rows[j][1] is None:
        out.append(j)
        j += 1
    return out


def read_docs() -> dict:
    """All line statements and notes: {"statements": [{"step", "text"}], "notes": [...]}."""
    b = DocBatch()
    try:
        b.tab(TAB_STATEMENT)
        st_rows = b.rows()
        b.tab(TAB_NOTE)
        nt_rows = b.rows()
    finally:
        b.finish(False)
    stmts, last = [], None
    for typ, step, text in st_rows:
        if step is not None:
            last = {"step": step, "lines": [text] if text else [], "in_plc": typ == ""}
            stmts.append(last)
        elif last is not None and text:
            last["lines"].append(text)
    statements = [{"step": s["step"], "text": "\n".join(s["lines"]), "in_plc": s["in_plc"]}
                  for s in stmts if s["lines"]]
    notes = [{"step": step, "text": text} for _, step, text in nt_rows if step is not None and text]
    return {"ok": True, "statements": statements, "notes": notes}


def _clean(text) -> tuple[str, bool]:
    return to_ansi((text or "").replace("\r", "").split("\n")[0])


def _items(entries) -> list[tuple[int, str]]:
    """[{"step": 0, "text": "..."}] or {0: "..."} -> [(0, "...")]."""
    if not entries:
        return []
    if isinstance(entries, dict):
        return [(int(k), v) for k, v in entries.items()]
    return [(int(e["step"]), e.get("text", "")) for e in entries]


def _plan_tab(b: DocBatch, tab: int, items: list[tuple[int, str]], exact: bool):
    """Read the grid of one tab once; map each entry to its row. Returns (rows, errors, todo)."""
    what = "output instruction" if tab == TAB_NOTE else "rung"
    b.tab(tab)
    rows = b.rows()
    errors, todo = [], {}
    for step, text in items:
        text, changed = _clean(text)
        i = _find_row(rows, step, exact)
        if i is None:
            errors.append({"ok": False, "step": step, "error": f"no {what} at step {step}",
                           "available_steps": [r[1] for r in rows if r[1] is not None]})
            continue
        todo[i] = {"step": rows[i][1], "before": rows[i][2], "after": text, "ansi": changed}
    return rows, errors, todo


def _apply_tab(b: DocBatch, tab: int, items: list[tuple[int, str]], exact: bool,
               plan=None) -> list[dict]:
    """All changes of one tab: one read of the grid, rows typed bottom-up (deleting extra
    statement lines does not move the rows still to do), one read to check."""
    if plan is None:
        rows, results, todo = _plan_tab(b, tab, items, exact)
    else:
        rows, results, todo = plan
        b.tab(tab)
    for i in sorted(todo, reverse=True):
        t = todo[i]
        conts = _continuations(rows, i)
        if t["before"] == t["after"] and not conts:
            t["unchanged"] = True
            continue
        for j in reversed(conts):                    # extra statement lines go away
            b.delete_row(j)
        b.set_text(i, t["after"])
    after = {r[1]: r[2] for r in b.rows() if r[1] is not None}
    for i in sorted(todo):
        t = todo[i]
        got = after.get(t["step"])
        r = {"ok": got == t["after"], "step": t["step"], "before": t["before"], "after": t["after"]}
        if t.get("unchanged"):
            r["unchanged"] = True
        if got != t["after"]:
            r["error"] = "the grid did not take the text"
            r["grid"] = got
        if t["ansi"]:
            r["note"] = "stored as ANSI text: diacritics were removed"
        results.append(r)
    return results


def set_docs(statements=None, notes=None, method: str = "auto") -> dict:
    """Many line statements and notes at once. statements: [{"step": 0, "text": "..."}]
    (step = any step of the rung) or {step: text}; notes: same, step = exact step of the
    output instruction. "" removes.
    method "csv" (auto): program Write to CSV File -> texts written in Python -> Read from CSV
    File -> checked (no keys: GX may stay in the background; several statement lines allowed).
    "dialog": the Statement/Note Batch Edit dialog typed with the keyboard (one line each).
    auto falls back to the dialog when the CSV import fails before anything changed."""
    st, nt = _items(statements), _items(notes)
    if not st and not nt:
        return {"ok": False, "error": "nothing to write"}
    if method in ("auto", "csv"):
        from . import batch_edit
        r = batch_edit.apply_docs(statements, notes)
        if r.get("ok") or method == "csv" or r.get("errors") or not r.get("unchanged"):
            return r
        fallback = r
        out = _set_docs_dialog(st, nt)
        out["csv_failed"] = fallback
        return out
    return _set_docs_dialog(st, nt)


def _set_docs_dialog(st, nt) -> dict:
    t0 = time.time()
    b = DocBatch()
    try:
        # check every step on both tabs before typing anything
        nt_plan = _plan_tab(b, TAB_NOTE, nt, exact=True) if nt else None
        st_plan = _plan_tab(b, TAB_STATEMENT, st, exact=False) if st else None
        bad = (st_plan[1] if st_plan else []) + (nt_plan[1] if nt_plan else [])
        if bad:
            b.finish(False)
            return {"ok": False, "written": False, "errors": bad,
                    "error": "nothing was written: fix these steps and call again"}
        # the Statement tab is still shown: do it first, then Note
        st_res = _apply_tab(b, TAB_STATEMENT, st, False, plan=st_plan) if st else []
        nt_res = _apply_tab(b, TAB_NOTE, nt, True, plan=nt_plan) if nt else []
        allres = st_res + nt_res
        changed = [r for r in allres if r["ok"] and not r.get("unchanged")]
        if not all(r["ok"] for r in allres) or not changed:
            b.finish(False)          # nothing half-done is kept
            return {"ok": not changed and all(r["ok"] for r in allres), "written": False,
                    "statements": st_res, "notes": nt_res,
                    "error": None if all(r["ok"] for r in allres)
                    else "nothing was written: fix the failed entries and call again"}
        err = b.finish(True)
    except Exception:
        try:
            b.finish(False)
        except Exception:
            pass
        raise
    if err:
        return {"ok": False, "error": err["error"], "statements": st_res, "notes": nt_res}
    conv = gui.convert(3.0)
    return {"ok": not conv["dialogs"], "written": True, "statements": st_res, "notes": nt_res,
            "convert_dialogs": conv["dialogs"], "seconds": round(time.time() - t0, 1)}


def _single(res: dict, key: str) -> dict:
    """Old one-entry reply shape for gx_set_statement / gx_set_note."""
    lst = res.get(key) or res.get("errors") or []
    if len(lst) != 1:
        return res
    r = dict(lst[0])
    r["ok"] = res["ok"] and r["ok"]
    for k in ("convert_dialogs", "written"):
        if k in res:
            r[k] = res[k]
    if res.get("error") and not r.get("error"):
        r["error"] = res["error"]
    return r


def set_statement(step: int, text: str) -> dict:
    """Line statement of the rung containing `step` (one line; "" removes it)."""
    return _single(set_docs(statements=[{"step": step, "text": text}]), "statements")


def set_note(step: int, text: str) -> dict:
    """Note of the output instruction at exactly `step` ("" removes it)."""
    return _single(set_docs(notes=[{"step": step, "text": text}]), "notes")