"""Many rung edits in ONE call: replace / insert / delete / append on the whole program at once.

Method "csv" (default, ~4-6 s for any number of edits):
  Edit > Write to CSV File  ->  apply the edits to the CSV rows in Python  ->
  Edit > Read from CSV File (replaces the program)  ->  export again and compare.
  Unchanged rungs keep their original CSV rows, so statements, notes and PI statements stay.
  If the read-back differs from what was written, the original CSV is read back in (restore).
Method "list": the same edits one rung at a time through Edit List of Ladder Block
  (bottom-up, ~2-3 s per rung), for programs the CSV import cannot take.

Facts (GX Works2 English, FX3U, 2026-11-23):
- Read from CSV File (1877) opens a file dialog, then asks "Read from the specified file. Are you
  sure you want to continue?" (Extension Setting... / Yes / No) and replaces the whole program.
- Step numbers in the CSV are recomputed by GX Works2 on import.
"""
from __future__ import annotations

import csv
import io
import os
import re
from . import abort
from .abort import time  # sleep() stops on Esc (abort.py)

from . import gui, ladder_edit as L
from .gui import GuiError, _close_window, _connect, _need, _norm

CMD_READ_CSV = 1877        # Edit > Read from CSV File... (replaces the active program)
gui.ALLOWED_COMMANDS.add(CMD_READ_CSV)

OPS = ("replace", "insert", "delete", "append", "prepend")


# ------------------------------------------------------------------ CSV rows

def _blank(width: int) -> list[str]:
    return [""] * width


def il_rows(lines: list[str], cols: dict, width: int, statement: str = "") -> list[list[str]]:
    """CSV rows (GX export layout) for instruction texts like 'MOV K0 D0'."""
    c_step, c_ins, c_dev = cols["Step No."], cols["Instruction"], cols["I/O(Device)"]
    c_stmt = cols.get("Line Statement")
    out = []
    if statement and c_stmt is not None:
        for s in statement.split("\n"):
            if s.strip():
                r = _blank(width)
                r[c_step], r[c_stmt] = "0", s.strip()
                out.append(r)
    for text in lines:
        parts = text.split()
        if not parts:
            continue
        r = _blank(width)
        r[c_step], r[c_ins] = "0", parts[0].upper()
        if len(parts) > 1:
            r[c_dev] = parts[1]
        out.append(r)
        for op in parts[2:]:
            r = _blank(width)
            r[c_dev] = op
            out.append(r)
    return out


def _is_stmt_row(r, cols) -> bool:
    c_ins, c_stmt = cols["Instruction"], cols.get("Line Statement")
    get = lambda c: r[c].strip() if c is not None and c < len(r) else ""  # noqa: E731
    return not get(c_ins) and bool(get(c_stmt))


def _renumber(rows: list[list[str]], start: int, cols: dict) -> None:
    """Sequential step numbers (GX recomputes them on import; they only need to be numbers)."""
    c_step, c_ins = cols["Step No."], cols["Instruction"]
    n = 0
    for r in rows[start:]:
        if c_step < len(r) and r[c_step].strip():
            r[c_step] = str(n)
            if c_ins < len(r) and r[c_ins].strip():
                n += 1


def to_csv_text(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter="\t", quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


# ------------------------------------------------------------------ planning (offline, testable)

def _norm_edits(edits: list) -> list[dict]:
    out = []
    for i, e in enumerate(edits or []):
        if not isinstance(e, dict):
            raise GuiError(f"edit {i + 1}: give a dict like {{'op': 'replace', 'step': 12, 'program': '...'}}")
        op = str(e.get("op", "")).lower().strip()
        if op not in OPS:
            raise GuiError(f"edit {i + 1}: op must be one of {', '.join(OPS)}")
        if op not in ("append", "prepend") and e.get("step") is None:
            raise GuiError(f"edit {i + 1}: '{op}' needs step")
        if op in ("replace", "insert", "append", "prepend") and not str(e.get("program", "")).strip():
            raise GuiError(f"edit {i + 1}: '{op}' needs program (instruction list)")
        where = str(e.get("where", "before")).lower()
        if op == "insert" and where not in ("before", "after"):
            raise GuiError(f"edit {i + 1}: where must be 'before' or 'after'")
        out.append({"i": i + 1, "op": op, "step": None if e.get("step") is None else int(e["step"]),
                    "expect_first": str(e.get("expect_first") or ""), "program": str(e.get("program", "")),
                    "where": where, "statement": e.get("statement")})
    if not out:
        raise GuiError("no edits given")
    return out


def _note_key(ins: str, dev: str) -> str:
    return _canon(f"{ins} {dev}".strip())


def _carry_notes(old: list[list[str]], new: list[list[str]], cols: dict, width: int):
    """Put the notes of a replaced rung back after the output instruction with the same
    instruction + first operand (e.g. OUT M1000) in the new rows. Before 2026-11-24 a replace
    silently dropped them. Returns (rows, kept, dropped)."""
    c_step, c_ins, c_dev, c_note = cols["Step No."], cols["Instruction"], cols["I/O(Device)"], cols.get("Note")
    if c_note is None:
        return new, [], []
    get = lambda r, c: r[c].strip() if c < len(r) else ""  # noqa: E731
    notes: dict[str, list[str]] = {}
    owner = None
    for r in old:
        if get(r, c_step).isdigit() and get(r, c_ins):
            owner = _note_key(get(r, c_ins), get(r, c_dev))
            if get(r, c_note):
                notes.setdefault(owner, []).append(get(r, c_note))
        elif owner and get(r, c_note) and not get(r, c_ins) and not get(r, c_dev):
            notes.setdefault(owner, []).append(get(r, c_note))
    if not notes:
        return new, [], []
    out, kept = [], []
    pending = None

    def flush():
        if pending and pending in notes:
            for t in notes.pop(pending):
                x = _blank(width)
                x[c_note] = t
                out.append(x)
                kept.append({"instruction": pending, "note": t})

    for r in new:
        if get(r, c_step) != "":
            flush()
            pending = _note_key(get(r, c_ins), get(r, c_dev)) if get(r, c_ins) else None
        out.append(r)
    flush()
    dropped = [{"instruction": k, "note": t} for k, ts in notes.items() for t in ts]
    return out, kept, dropped


def plan(text: str, edits: list, prof) -> dict:
    """Apply edits to an exported program CSV text. Returns {"ok", "csv", "changes", "errors",
    "expected"} without touching GX Works2. All steps refer to the program as it is NOW."""
    p = L.parse_program_csv(text, _raw=True)
    rows, cols, rungs, spans = p["rows"], p["cols"], p["rungs"], p["spans"]
    width = len(rows[p["header_row"]])
    errors, changes = [], []
    eds = _norm_edits(edits)

    def rung_of(step):
        for k, r in enumerate(rungs):
            nxt = rungs[k + 1]["start_step"] if k + 1 < len(rungs) else (p["end_step"] if p["end_step"] is not None else 10 ** 9)
            if r["start_step"] <= step < nxt:
                return k
        return None

    before = {k: [] for k in range(len(rungs))}
    after = {k: [] for k in range(len(rungs))}
    replace: dict[int, list] = {}
    tail: list = []
    head: list = []
    for e in eds:
        lines = []
        if e["op"] != "delete":
            lines, err = L._validate(e["program"], prof)
            if err:
                errors.append({"edit": e["i"], "errors": err["errors"], "warnings": err.get("warnings")})
                continue
        if e["op"] in ("append", "prepend"):
            (tail if e["op"] == "append" else head).extend(il_rows(lines, cols, width, e["statement"] or ""))
            changes.append({"edit": e["i"], "op": e["op"], "lines": lines})
            continue
        k = rung_of(e["step"])
        if k is None:
            errors.append({"edit": e["i"], "error": f"no rung contains step {e['step']} (END or past it?)"})
            continue
        r = rungs[k]
        if e["expect_first"] and L._norm_ins(r["instructions"][0]) != L._norm_ins(e["expect_first"]):
            errors.append({"edit": e["i"], "error": f"rung at step {e['step']} starts with "
                           f"'{r['instructions'][0]}', not '{e['expect_first']}' (read the program again)"})
            continue
        if e["op"] in ("replace", "delete"):
            if k in replace:
                errors.append({"edit": e["i"], "error": f"rung {k + 1} (step {r['start_step']}) is "
                               "replaced/deleted by another edit too"})
                continue
            extra = {}
            if e["op"] == "delete":
                replace[k] = []
            else:
                a, b = spans[k]
                keep = [list(x) for x in rows[a:b] if _is_stmt_row(x, cols)] if e["statement"] is None else []
                body, kept, dropped = _carry_notes(rows[a:b], il_rows(lines, cols, width), cols, width)
                replace[k] = keep + il_rows([], cols, width, e["statement"] or "") + body
                if kept:
                    extra["notes_kept"] = len(kept)
                if dropped:
                    extra["notes_dropped"] = dropped     # their output instruction is gone
            changes.append({"edit": e["i"], "op": e["op"], "rung": k + 1, "start_step": r["start_step"],
                            "before": r["instructions"], **({"after": lines} if lines else {}), **extra})
        else:
            (before if e["where"] == "before" else after)[k] += il_rows(lines, cols, width, e["statement"] or "")
            changes.append({"edit": e["i"], "op": "insert", "where": e["where"], "rung": k + 1,
                            "start_step": r["start_step"], "lines": lines})
    if errors:
        return {"ok": False, "errors": errors, "changes": changes}

    new = [list(x) for x in rows[:p["first_row"]]] + head
    for k in range(len(rungs)):
        a, b = spans[k]
        new += before[k]
        new += replace[k] if k in replace else [list(x) for x in rows[a:b]]
        new += after[k]
    new += tail
    new += [list(x) for x in rows[p["end_row"]:]]
    _renumber(new, p["header_row"] + 1, cols)
    out_text = to_csv_text(new)
    exp = L.parse_program_csv(out_text)
    return {"ok": True, "csv": out_text, "changes": changes, "expected": exp,
            "rungs_before": len(rungs), "rungs_after": len(exp["rungs"])}


# ------------------------------------------------------------------ statements / notes (CSV)

STATEMENT_MAX = 64     # GX Works2 (FX) cuts a line statement after 64 characters (2026-11-24)
_NO_NOTE = {"ANB", "ORB", "MPS", "MRD", "MPP", "INV", "MEP", "MEF", "NOP", "END"}


def _ansi_lines(text) -> tuple[list[str], bool]:
    from .docs_edit import to_ansi
    lines, changed = [], False
    for s in str(text or "").replace("\r", "").split("\n"):
        t, c = to_ansi(s.strip())
        changed |= c
        if t:
            lines.append(t)
    return lines, changed


def _wrap(line: str, width: int) -> list[str]:
    """Split a statement line at spaces so that no part is longer than `width`."""
    out, cur = [], ""
    for word in line.split(" "):
        while len(word) > width:                       # one very long word
            if cur:
                out.append(cur)
                cur = ""
            out.append(word[:width])
            word = word[width:]
        cand = f"{cur} {word}" if cur else word
        if len(cand) <= width:
            cur = cand
        else:
            out.append(cur)
            cur = word
    if cur:
        out.append(cur)
    return out


def _doc_items(entries) -> list[tuple[int, str]]:
    if not entries:
        return []
    if isinstance(entries, dict):
        return [(int(k), v) for k, v in entries.items()]
    return [(int(e["step"]), e.get("text", "")) for e in entries]


def docs_plan(text: str, statements=None, notes=None) -> dict:
    """Write line statements / notes into an exported program CSV (offline, testable).
    statements: [{"step", "text"}] (any step of the rung; several lines allowed, "" removes);
    notes: [{"step", "text"}] (exact step of an output instruction; one line, "" removes)."""
    p = L.parse_program_csv(text, _raw=True)
    rows, cols, rungs, spans = p["rows"], p["cols"], p["rungs"], p["spans"]
    width = len(rows[p["header_row"]])
    c_step, c_ins, c_dev = cols["Step No."], cols["Instruction"], cols["I/O(Device)"]
    c_stmt, c_note = cols.get("Line Statement"), cols.get("Note")
    if c_stmt is None or c_note is None:
        raise GuiError("this CSV export has no Line Statement / Note column")
    get = lambda r, c: r[c].strip() if c < len(r) else ""  # noqa: E731
    errors, st_res, nt_res = [], [], []

    def rung_of(step):
        for k, r in enumerate(rungs):
            nxt = rungs[k + 1]["start_step"] if k + 1 < len(rungs) else (p["end_step"] if p["end_step"] is not None else 10 ** 9)
            if r["start_step"] <= step < nxt:
                return k
        return None

    st_change: dict[int, list[str]] = {}
    for step, txt in _doc_items(statements):
        lines, ansi = _ansi_lines(txt)
        wrapped = [w for ln in lines for w in _wrap(ln, STATEMENT_MAX)]
        was_wrapped, lines = wrapped != lines, wrapped
        k = rung_of(step)
        if k is None:
            errors.append({"ok": False, "kind": "statement", "step": step, "error": f"no rung at step {step}",
                           "available_steps": [r["start_step"] for r in rungs]})
            continue
        before = rungs[k].get("statement", "")
        st_change[k] = lines
        st_res.append({"ok": True, "step": rungs[k]["start_step"], "before": before, "after": "\n".join(lines),
                       **({"unchanged": True} if before == " / ".join(lines) else {}),
                       **({"note": "stored as ANSI text: diacritics were removed"} if ansi else {}),
                       **({"wrapped": f"lines longer than {STATEMENT_MAX} characters were split"}
                          if was_wrapped else {})})

    # instruction rows by step (only rows before END can take a note)
    ins_row: dict[int, int] = {}
    for i in range(p["first_row"], p["end_row"]):
        r = rows[i]
        st = get(r, c_step)
        if st.isdigit() and get(r, c_ins):
            ins_row[int(st)] = i
    outputs = {s: i for s, i in ins_row.items()
               if not (L._is_contact(get(rows[i], c_ins).upper()) or get(rows[i], c_ins).upper() in _NO_NOTE)}
    old_notes = {int(s): t for r in rungs for s, t in (r.get("notes") or {}).items()}
    nt_change: dict[int, str] = {}
    for step, txt in _doc_items(notes):
        lines, ansi = _ansi_lines(txt)
        if step not in outputs:
            errors.append({"ok": False, "kind": "note", "step": step,
                           "error": f"no output instruction at step {step}",
                           "available_steps": sorted(outputs)})
            continue
        after = " ".join(lines)
        nt_change[outputs[step]] = after
        before = old_notes.get(step, "")
        nt_res.append({"ok": True, "step": step, "before": before, "after": after,
                       **({"unchanged": True} if before == after else {}),
                       **({"note": "stored as ANSI text: diacritics were removed"} if ansi else {})})
    if errors:
        return {"ok": False, "errors": errors}
    todo = any(not r.get("unchanged") for r in st_res + nt_res)
    if not todo:
        return {"ok": True, "changed": False, "statements": st_res, "notes": nt_res}

    span_of_start = {a: k for k, (a, b) in enumerate(spans)}
    in_changed = set()
    for k in st_change:
        a, b = spans[k]
        in_changed.update(range(a, b))
    new: list[list[str]] = [list(x) for x in rows[:p["first_row"]]]
    owner = None                       # instruction row whose operand/note rows follow

    def flush():
        if owner is not None and owner in nt_change and nt_change[owner]:
            r = _blank(width)
            r[c_note] = nt_change[owner]
            new.append(r)

    for i in range(p["first_row"], len(rows)):
        r = list(rows[i])
        if not any(x.strip() for x in r):
            new.append(r)
            continue
        starts_block = get(r, c_step) != "" or i == p["end_row"]
        if starts_block:
            flush()
            owner = None
        if i in span_of_start and span_of_start[i] in st_change:
            k = span_of_start[i]
            for s in st_change[k]:
                x = _blank(width)
                x[c_step], x[c_stmt] = str(rungs[k]["start_step"]), s
                new.append(x)
        if i in in_changed and _is_stmt_row(r, cols):
            continue                   # old statement lines of a changed rung
        if get(r, c_step).isdigit() and get(r, c_ins):
            owner = i
        elif owner is not None and owner in nt_change and get(r, c_note):
            if not get(r, c_dev) and not get(r, c_ins):
                continue               # old note-only row
            r[c_note] = ""
        new.append(r)
    flush()
    out_text = to_csv_text(new)
    return {"ok": True, "changed": True, "csv": out_text, "expected": L.parse_program_csv(out_text),
            "statements": st_res, "notes": nt_res}


def _docs_of(prog: dict) -> tuple:
    return ([(r["start_step"], r.get("statement", "")) for r in prog["rungs"]],
            sorted((int(s), t) for r in prog["rungs"] for s, t in (r.get("notes") or {}).items()))


def apply_docs(statements=None, notes=None) -> dict:
    """gx_set_statements_notes through the CSV: export, write the texts, import, check."""
    t0 = time.time()
    with gui.background():
        original = _export("orig")
        pl = docs_plan(original, statements, notes)
        if not pl["ok"]:
            return {"ok": False, "written": False, "errors": pl["errors"],
                    "error": "nothing was written: fix these steps and call again"}
        if not pl["changed"]:
            return {"ok": True, "written": False, "statements": pl["statements"], "notes": pl["notes"],
                    "note": "every text was already right"}
        with abort.protect():           # import + check + restore: not cut by Esc half-way
            try:
                res = _import_text(pl["csv"], "docs")
            except GuiError as e:
                res = {"ok": False, "error": str(e)}
            return _docs_check(original, pl, res, t0)


def _docs_check(original: str, pl: dict, res: dict, t0: float) -> dict:
    L._invalidate()
    got = L.parse_program_csv(_export("check"))
    good = (res.get("ok") and _flat(got) == _flat(pl["expected"])
            and _docs_of(got) == _docs_of(pl["expected"]))
    if not good:
        orig = L.parse_program_csv(original)
        unchanged = _flat(got) == _flat(orig) and _docs_of(got) == _docs_of(orig)
        want_st, want_nt = _docs_of(pl["expected"])
        got_st, got_nt = _docs_of(got)
        diff = ([{"kind": "statement", "step": s, "written": t, "gx_has": dict(got_st).get(s)}
                 for s, t in want_st if dict(got_st).get(s) != t]
                + [{"kind": "note", "step": s, "written": t, "gx_has": dict(got_nt).get(s)}
                   for s, t in want_nt if dict(got_nt).get(s) != t])
        out = {"ok": False, "written": False, "method": "csv", "import": res,
               "unchanged": unchanged, "differences": diff[:20],
               "hint": "GX Works2 changed these texts (too long?); the program was restored, "
                       "nothing was kept"}
        if not unchanged:
            out["restored"] = _restore(original)
        return out
    return {"ok": True, "written": True, "method": "csv", "statements": pl["statements"],
            "notes": pl["notes"], "seconds": round(time.time() - t0, 1)}


_DEVNUM = re.compile(r"^(K\d+)?([A-Z]{1,2})0*(\d+)$")


def _canon(ins: str) -> str:
    """GX writes FX X/Y with three digits (X0 -> X000): compare device numbers without padding."""
    parts = L._norm_ins(ins).split()
    out = [parts[0]] if parts else []
    for tok in parts[1:]:
        m = _DEVNUM.match(tok)
        out.append(f"{m.group(1) or ''}{m.group(2)}{m.group(3)}" if m and m.group(2) not in ("K", "H") else tok)
    return " ".join(out)


def _flat(prog: dict) -> list:
    return [(_canon(i), r.get("statement", "")) for r in prog["rungs"] for i in r["instructions"]]


# ------------------------------------------------------------------ GX side

def import_program_csv(path: str, timeout: float = 60.0) -> dict:
    """Edit > Read from CSV File: replaces the active program with the CSV file."""
    app, main = _connect()
    gui._close_symbol_boxes(app, main)
    if gui._blocking_dialogs(app, main):
        raise GuiError("Close the open GX Works2 dialog first.")
    gui._focus_editor(main, ensure_write_mode=True, focus=False)
    steps0 = L.total_steps()
    base = gui._handles(app)
    gui._command(main, CMD_READ_CSV)
    dlg = L._wait_window(app, lambda w: w.handle not in base and w.window_text().strip()
                         in ("Read from CSV File", "MELSOFT Series GX Works2"), timeout=5)
    if dlg is None:
        raise GuiError("Read from CSV File did not open (is the ladder editor in write mode?)")
    if dlg.window_text().strip() != "Read from CSV File":
        info = gui._dialog_info(dlg)
        L._press(dlg, "ok") or L._press(dlg, "no") or _close_window(dlg)
        raise GuiError(f"GX refused Read from CSV File: {' '.join(info['text'])}")
    edit = _need((c for c in dlg.descendants() if c.friendly_class_name() == "Edit"), "CSV file name box")
    edit.set_edit_text(path)
    base2 = gui._handles(app)
    _need((c for c in dlg.descendants() if c.friendly_class_name() == "Button"
           and _norm(c.window_text()) == "open"), "Open button").click()
    q = L._wait_window(app, lambda w: w.handle not in base2 and "read from the specified file"
                       in " ".join(gui._dialog_info(w)["text"]).lower(), timeout=5)
    if q is None:
        msg = L._new_message(app, base2)
        if msg:
            L._close_message(msg)
            raise GuiError(f"Read from CSV File: {' '.join(msg['info']['text'])}")
        if L._alive(dlg):
            L._press(dlg, "cancel")
        raise GuiError("Read from CSV File: the confirmation question did not appear")
    base3 = gui._handles(app)
    L._press(q, "yes", timeout=timeout)
    # done when no new window is left and the title shows a step count again
    deadline = time.time() + timeout
    messages = []
    while time.time() < deadline:
        new = [w for w in gui._windows_of(app) if w.handle not in base3 and w.handle != main.handle]
        boxes = []
        for w in new:
            try:
                info = gui._dialog_info(w)
            except Exception:
                continue
            if info["buttons"]:
                boxes.append((w, info))
        if boxes:
            for w, info in boxes:
                names = [_norm(b) for b in info["buttons"]]
                messages.append(" ".join(info["text"]))
                if names == ["ok"]:
                    L._press(w, "ok")
                else:                       # any real question: do not guess, report it
                    return {"ok": False, "error": "GX asked a question during the CSV import",
                            "dialog": info}
            continue
        if not new and L.total_steps() is not None:
            break
        time.sleep(0.1)
    else:
        return {"ok": False, "error": "CSV import did not finish in time", "messages": messages}
    return {"ok": True, "steps_before": steps0, "steps_after": L.total_steps(), "messages": messages}


def _export(tag: str) -> str:
    from . import files
    path = str(files.workdir() / f"_batch_{tag}.csv")
    try:
        return L.export_program_csv(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _import_text(text: str, tag: str) -> dict:
    from . import files
    path = str(files.workdir() / f"_batch_{tag}.csv")
    with open(path, "w", encoding="utf-16", newline="") as fh:
        fh.write(text)
    try:
        return import_program_csv(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def apply_edits(edits: list, prof, dry_run: bool = False, method: str = "auto") -> dict:
    """Apply many rung edits in one call (see module doc). dry_run=True only returns the plan
    and the new listing. method: "csv", "list" or "auto" (csv, list if the import is refused
    before anything changed). The CSV way sends no keys: GX may stay in the background and the
    window the user was working in is put back in front afterwards."""
    if method == "list":
        return _apply_edits(edits, prof, dry_run, method)
    with gui.background():
        return _apply_edits(edits, prof, dry_run, method)


def _apply_edits(edits: list, prof, dry_run: bool, method: str) -> dict:
    t0 = time.time()
    original = _export("orig")
    pl = plan(original, edits, prof)
    if not pl["ok"]:
        return {"ok": False, "stage": "plan", "errors": pl["errors"], "note": "nothing was changed"}
    listing = L.program_text(pl["expected"])
    if dry_run:
        return {"ok": True, "dry_run": True, "changes": pl["changes"], "rungs_before": pl["rungs_before"],
                "rungs_after": pl["rungs_after"], "new_listing": listing,
                "next": "call again with dry_run=False to apply"}
    if method == "list":
        return _apply_list(edits, prof, t0)
    # import + read-back + restore must not be cut by Esc half-way (abort.protect)
    with abort.protect():
        return _apply_csv(edits, prof, t0, method, original, pl)


def _apply_csv(edits, prof, t0, method, original, pl) -> dict:
    res = None
    try:
        res = _import_text(pl["csv"], "new")
    except GuiError as e:
        res = {"ok": False, "error": str(e)}
    L._invalidate()
    if not res.get("ok"):
        now = _export("check")
        unchanged = _flat(L.parse_program_csv(now)) == _flat(L.parse_program_csv(original))
        if unchanged and method == "auto":
            out = _apply_list(edits, prof, t0)
            out["csv_import_failed"] = res
            return out
        if not unchanged:
            r2 = _restore(original)
            return {"ok": False, "stage": "import", "error": res, "restored": r2}
        return {"ok": False, "stage": "import", "error": res, "note": "program unchanged"}
    got = L.parse_program_csv(_export("check"))
    if _flat(got) != _flat(pl["expected"]):
        r2 = _restore(original)
        return {"ok": False, "stage": "verify", "restored": r2,
                "note": "GX Works2 read the CSV differently than written; the original program "
                        "was read back in.", "got": L.program_text(got)[:3000]}
    L._invalidate()
    return {"ok": True, "method": "csv", "changes": pl["changes"], "rungs_before": pl["rungs_before"],
            "rungs_after": len(got["rungs"]), "total_steps_before": res.get("steps_before"),
            "total_steps_after": res.get("steps_after"), "seconds": round(time.time() - t0, 1),
            "messages": res.get("messages") or None}


def _restore(original: str) -> dict:
    try:
        r = _import_text(original, "restore")
    except GuiError as e:
        return {"ok": False, "error": str(e)}
    now = L.parse_program_csv(_export("check"))
    ok = r.get("ok") and _flat(now) == _flat(L.parse_program_csv(original))
    L._invalidate()
    return {"ok": bool(ok), **({} if ok else {"detail": r})}


def _apply_list(edits: list, prof, t0: float) -> dict:
    """Fallback: the same edits through the list editor, bottom-up in one call."""
    eds = _norm_edits(edits)
    if any(e["op"] in ("append", "prepend") for e in eds):
        return {"ok": False, "method": "list", "error": "append needs the CSV method; "
                "use gx_enter_ladder(position='end') instead"}
    done = []
    # bottom-up: an edit never moves the steps of the rungs above it
    for e in sorted(eds, key=lambda e: -e["step"]):
        if e["op"] == "replace":
            r = L.replace_rung(e["step"], e["program"], prof, e["expect_first"])
        elif e["op"] == "insert":
            r = L.insert_rung(e["step"], e["program"], prof, e["where"])
        else:
            r = L.delete_rungs([{"step": e["step"], "expect_first": e["expect_first"]}])
        done.append({"edit": e["i"], "ok": bool(r.get("ok")), **({} if r.get("ok") else {"error": r})})
        if not r.get("ok"):
            break
    return {"ok": all(d["ok"] for d in done) and len(done) == len(eds), "method": "list",
            "applied": done, "seconds": round(time.time() - t0, 1)}


# ------------------------------------------------------------------ single-rung tools (v0.6.1)
# Benchmark 2026-11-24 (330-rung FX3U program): the CSV way costs ~2.7 s flat (+1.1 s save)
# whatever the number of rungs (200 rungs: 3.8 s); the list editor ~2 s PER rung (200 rungs:
# 421 s) and it drops the line statements / notes of the rungs it rewrites. So the single-rung
# tools go through the CSV too; method="list" keeps the old way (also the auto fallback).

def replace_rung(step: int, program: str, prof, expect_first: str = "", method: str = "auto") -> dict:
    if method == "list":
        return L.replace_rung(step, program, prof, expect_first)
    return apply_edits([{"op": "replace", "step": step, "program": program,
                         "expect_first": expect_first}], prof, method=method)


def insert_rung(step: int, program: str, prof, where: str = "before", method: str = "auto") -> dict:
    if method == "list":
        return L.insert_rung(step, program, prof, where)
    return apply_edits([{"op": "insert", "step": step, "program": program, "where": where}],
                       prof, method=method)


def delete_rungs(items: list, prof, method: str = "auto") -> dict:
    """items: [{"step", "expect_first"}]. CSV: no NOP step, other NOPs are left alone."""
    if method == "list":
        return L.delete_rungs(items) if len(items) > 1 else L.delete_rung(items[0]["step"],
                                                                         items[0].get("expect_first", ""))
    return apply_edits([{"op": "delete", "step": it["step"], "expect_first": it.get("expect_first", "")}
                        for it in items], prof, method=method)


def replace_device(old: str, new: str, prog: dict, prof, octal_xy: bool = True, dry_run: bool = True,
                   method: str = "auto") -> dict:
    if method == "list":
        return L.replace_device(old, new, prog, octal_xy, dry_run)
    r = L.replace_device(old, new, prog, octal_xy, dry_run=True)
    if dry_run or not r.get("ok") or not r.get("changes"):
        return r
    edits = [{"op": "replace", "step": c["start_step"], "expect_first": c["before"][0],
              "program": "\n".join(c["after"])} for c in r["changes"]]
    out = apply_edits(edits, prof, method=method)
    out["dry_run"] = False
    out["device_changes"] = r["changes"]
    return out