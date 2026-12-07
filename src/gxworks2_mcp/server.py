"""MCP server for programming Mitsubishi GX Works2 (offline editing + GX Simulator2 testing).

Works with any MCP client (stdio transport): Claude Desktop / Claude Code, Cursor, VS Code,
Windsurf, Gemini CLI, Codex CLI, ... See README.md.
"""
from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP, Image

from . import __version__, devices, files, mnemonic, st_check

INSTRUCTIONS = """\
gxworks2 MCP: program Mitsubishi MELSEC PLCs in GX Works2 on this PC. Editing is offline,
testing uses GX Simulator2. Do EVERYTHING in GX Works2 through these tools: no computer-use,
screen clicking or keyboard automation of GX Works2, and no copying of other .gxw files as a
"template". If a tool is missing for a step, tell the user instead of working around it.

WORKFLOW
1. gx_status (project, editor, mode, simulator, open dialogs).
   New project: gx_new_project(path, cpu). Existing one: gx_open_project(path).
   needs_decision = the current project has changes; nothing was lost. Ask the user, then call
   again with save_current=True or discard_current=True. Never answer save/discard/overwrite
   dialogs (gx_dismiss_dialog) without the user's decision.
2. Write an instruction list (LD X0 / ANI X1 / OUT Y0) and validate_ladder(program, cpu); fix
   all errors. cpu = project CPU (FX3U, FX3G, Q, L). ST: validate_st.
3. Before changing an existing user project: back it up (gx_save_as / copy) and tell the user.
   Ask before gx_clear_program on a real project.
4. gx_enter_ladder(program, cpu, position="end", statement=...): CSV import, ~3 s, no keys;
   converted, checked and SAVED in the same call. Every editing tool saves by itself
   (save=False to skip); gx_convert converts + saves. Unnamed project: gx_save_as(path) once.
5. Test ONCE per round: gx_sim_start -> ONE gx_sim_test([...all steps...]) -> gx_sim_stop.
   Keep the simulator running between checks; never stop/start it to retry a check.
   Each "expect" is one snapshot of all its devices. Blinking/pulses/timing (< ~0.5 s): a
   "watch" step or gx_sim_watch (samples ~1 ms, reports ON/OFF ms, period, together).
6. Document with ONE call per kind: gx_set_device_comments({...all...}),
   gx_set_statements_notes(statements=[...], notes=[...]).

EDITING AN EXISTING PROGRAM
- gx_read_program first (steps, rungs, statements, notes; ~1-2 s).
- Several changes: ONE gx_edit_rungs(edits=[replace/insert/delete/append...]) (~5 s, verified,
  restored on mismatch). One change: gx_replace_rung / gx_insert_rung / gx_delete_rung
  (expect_first=<first instruction>). Rename device: gx_replace_device (dry run first).
  Usage: gx_find_device, gx_cross_reference.

LADDER RULES
- Branches OK: OR/ORI, ANB, ORB, MPS/MRD/MPP, several outputs per rung. Max 11 contacts wide.
- FX: X/Y octal (X0-X7, X10). Timers T0-T199 100 ms (K50 = 5 s), T200-T245 10 ms
  (K8 = 80 ms), T246-T249 1 ms retentive. Digit spec K2Y0 for multi-bit values.

REAL PLC (opt-in, only when the user asks in this conversation)
- gx_verify_with_plc / gx_read_from_plc (read-only; suggest a read backup before a write).
- gx_write_to_plc: convert, save, stop the simulator, call preview=True and show the user the
  project + target; write (preview=False, confirm_project=...) only after the user confirms
  that exact write; declined -> gx_dismiss_dialog("Close"). allow_remote_stop/run only if the
  user allowed the machine to stop/restart; never retry on remote_stop_needed.

STOPPED BY THE USER (Esc or cancel): do not retry or continue; report what stopped, check
gx_status, ask the user. A dialog blocks: gx_dialogs, then ask. After a code update:
gx_reload_code (new tools need a client restart).
"""

mcp = FastMCP("gxworks2", instructions=INSTRUCTIONS)


def _prof(cpu: str):
    return devices.get_profile(cpu)


# ================================================================== offline checks (no GX Works2 needed)

@mcp.tool()
def list_cpu_profiles() -> dict:
    """List the CPU profiles used for device-range checks (FX3U, FX3G, Q, L + custom ones)
    with the allowed range of each device type."""
    out = {}
    for name in devices.list_profiles():
        p = devices.get_profile(name)
        out[name] = {k: f"{k}{devices._fmt(v.min, v.base)}-{k}{devices._fmt(v.max, v.base)}"
                     for k, v in p.devices.items()}
    return out


@mcp.tool()
def validate_ladder(program: str, cpu: str = "FX3U") -> dict:
    """Check an instruction-list (mnemonic) ladder program before typing it: syntax, operand
    counts, device ranges (octal X/Y on FX), LD/ANB/ORB/MPS balance, double coils, timer set values.

    program: one instruction per line, e.g. "LD X0\\nANI X1\\nOUT Y0". ';' starts a comment.
    Returns ok, errors, warnings, rung count and layout_problems (rungs that cannot be drawn
    on the ladder grid, e.g. wider than 11 contacts).
    """
    from . import layout
    res = mnemonic.validate(program, _prof(cpu))
    s = res.summary()
    s["cpu"] = cpu
    s["layout_problems"] = []
    if res.ok:
        p = layout.plan(program, _prof(cpu))
        if not p["ok"]:
            s["layout_problems"] = p["errors"]
            s["ok"] = False
    return s


@mcp.tool()
def validate_st(code: str, cpu: str = "FX3U") -> dict:
    """Structural check of Structured Text (IF/END_IF pairs, ';', brackets, device ranges).
    GX Works2 Convert remains the final check."""
    return st_check.check(code, _prof(cpu))


# ================================================================== files on this PC

@mcp.tool()
def read_table_file(path: str, sheet: str | None = None, max_rows: int = 2000) -> dict:
    """Read an I/O list or any table from this PC (.xlsx/.xlsm/.csv/.txt)."""
    return files.read_table(path, sheet, max_rows)


@mcp.tool()
def learn_comment_template(sample_csv_path: str) -> dict:
    """Learn the exact device-comment CSV format from a file exported from GX Works2
    (device comment editor > export to CSV). Do this once per PC / GX Works2 version."""
    return files.learn_comment_template(sample_csv_path)


@mcp.tool()
def make_comment_csv(rows: list[dict], filename: str = "device_comments.csv", cpu: str = "FX3U") -> dict:
    """Write a device-comment CSV ready to import into GX Works2.
    rows: [{"device": "X0", "comment": "Start PB"}, ...]. Devices are range-checked for `cpu`.
    The file goes to the work folder (GXMCP_WORKDIR, default Documents/GXWorks2-MCP)."""
    errs, warns = [], []
    prof = _prof(cpu)
    for r in rows:
        devices.check_operand(str(r.get("device", "")), prof, errs, warns, f"device {r.get('device')}")
    res = files.write_comment_csv(rows, filename)
    res["device_errors"] = errs
    res["warnings"] = warns + res["warnings"]
    return res


@mcp.tool()
def save_text_file(filename: str, content: str) -> dict:
    """Save generated code (ST, mnemonic list, notes) into the work folder as a backup."""
    p = files.workdir() / os.path.basename(filename)
    p.write_text(content, encoding="utf-8")
    return {"path": str(p), "bytes": p.stat().st_size}


# ================================================================== GX Works2: state

@mcp.tool()
def gx_status() -> dict:
    """GX Works2 state: window title (project path + active editor + step count), open editors,
    mode (write/monitor), whether GX Simulator2 is running, and any open dialogs."""
    from . import gui
    return gui.status()


@mcp.tool()
def gx_screenshot() -> Image:
    """Picture of the GX Works2 window only (not the whole screen). Use it to check entered
    ladder, or during simulation to read ON/OFF states and current values."""
    from . import gui
    return Image(data=gui.screenshot_png(), format="png")


@mcp.tool()
def gx_dialogs() -> list[dict]:
    """List GX Works2 dialogs currently open, with their text and buttons."""
    from . import gui
    return gui.dialogs()


@mcp.tool()
def gx_dismiss_dialog(button: str = "OK") -> dict:
    """Click a button (OK, Cancel, Close, Yes, No, ...) on an open GX Works2 dialog.
    Do not answer save/discard/overwrite questions without the user's decision."""
    from . import gui
    return gui.dismiss_dialog(button)


# ================================================================== GX Works2: project files

@mcp.tool()
def gx_open_project(path: str, discard_current: bool = False, save_current: bool = False) -> dict:
    """Open a GX Works2 project file (.gxw). Starts GX Works2 if it is not running.
    If the current project has unsaved or unconverted changes, GX's question is answered so that
    nothing is lost and needs_decision is returned - ask the user, then call again with
    save_current=True (convert + save the current project first) or discard_current=True."""
    from . import gui
    return gui.open_project(path, discard_current, save_current=save_current)


@mcp.tool()
def gx_new_project(path: str, cpu: str = "FX3U", project_type: str = "simple",
                   use_label: bool = False, language: str = "ladder", overwrite: bool = False,
                   discard_current: bool = False, save_current: bool = False) -> dict:
    """Create a NEW empty GX Works2 project and save it as `path` (.gxw; name <= 30 chars).
    Uses Project > New (series/type chosen from cpu, e.g. FX3U, FX3G, Q03UDE, L26),
    project_type "simple"/"structured", language "ladder"/"sfc"/"st", then Save As.
    Always use this for "create a new project/file" - never copy another project (that keeps its
    comments, parameters and program) and never drive the New Project dialog with other tools.
    Current project with changes -> needs_decision (ask the user: save_current / discard_current)."""
    from . import gui
    return gui.new_project(path, cpu, project_type, use_label, language, overwrite,
                           discard_current, save_current)


@mcp.tool()
def gx_save_as(path: str, overwrite: bool = False) -> dict:
    """Save the current project under a new .gxw file (Project > Save As). GX Works2 then
    continues with the new file. Refuses to replace an existing file unless overwrite=True."""
    from . import gui
    return gui.save_as(path, overwrite)


# ================================================================== GX Works2: editing

@mcp.tool()
def gx_enter_ladder(program: str, cpu: str = "FX3U", position: str = "end", dry_run: bool = False,
                    line_delay: float = 0.35, start_rung: int = 1, save: bool = True,
                    method: str = "auto", statement: str = "") -> dict:
    """Validate a mnemonic program, add it to the active ladder program and save the project.

    Branches are supported: OR/ORI/ORP/ORF, ANB, ORB, MPS/MRD/MPP and several outputs per rung.
    position: "end" (default) adds the rungs just before END; "start" at the top of the program;
    "cursor" types at the current cursor position.
    method "auto" (default) / "csv": for position end/start the program goes in through
    Edit > Read from CSV File - no keys are typed, GX Works2 may stay in the background (its
    dialogs flash up for ~1-3 s, then the user's window is put back in front), GX draws the
    branches itself, the result is checked and the old program restored on any mismatch.
    "draw" (and position="cursor") types the ladder cell by cell (GX in front, ~5-10 s per rung;
    do not touch mouse/keyboard). auto falls back to drawing if the CSV import is refused.
    statement: optional line statement above the first new rung (several lines: "
").
    dry_run: only return the ladder picture of each rung (nothing is changed).
    start_rung: resume drawing from rung N after an error (uses position="cursor").
    save=False: do not save the project file afterwards.
    """
    from . import layout
    return layout.enter_program(program, _prof(cpu), position=position, dry_run=dry_run,
                                step_delay=line_delay, start_rung=start_rung, save=save,
                                method=method, statement=statement)


@mcp.tool()
def gx_move_cursor(position: str = "end") -> dict:
    """Put the ladder cursor on column 0 of the END row ("end"), of a new blank first row
    ("start"), or of the first row of the next / previous rung ("next_rung", "prev_rung",
    optionally with a count: "prev_rung 3"). Normally not needed: gx_enter_ladder(position=...)
    and gx_goto(step=...) do it."""
    from . import gui
    return gui.goto_position(position)


@mcp.tool()
def gx_paste_st(code: str, cpu: str = "FX3U", replace_all: bool = False, skip_check: bool = False) -> dict:
    """Validate ST, then paste it into the active ST editor at the cursor.
    replace_all=True selects everything in the editor first (overwrites the POU body)."""
    if not skip_check:
        chk = st_check.check(code, _prof(cpu))
        if not chk["ok"]:
            return {"ok": False, "stage": "validation", **chk}
    from . import gui
    return gui.paste_text(code, replace_all=replace_all)


@mcp.tool()
def gx_convert(wait_seconds: float = 3.0, save: bool = True) -> dict:
    """Convert/compile the active program (F4), then save the project (Ctrl+S) when no dialog is
    open. Use it also simply to save. The information box "Rebuild All" of label projects is
    closed automatically. The new step count is in status.main_title."""
    from . import gui
    return gui.convert_and_save(wait_seconds, save)


@mcp.tool()
def gx_clear_program() -> dict:
    """Delete ALL rungs of the active program (offline) so only END remains, then convert.
    Destructive: ask the user first on a real project and make a backup (gx_save_as)."""
    from . import gui
    return gui.clear_program()


@mcp.tool()
def gx_send_keys(keys: list[str], delay: float = 0.15) -> dict:
    """Low-level: send whitelisted editing keys to the active editor, e.g. ["CTRL+HOME", "DOWN"].
    Allowed: arrows, HOME/END, CTRL+HOME/END, PGUP/PGDN, ENTER, ESC, DELETE, BACKSPACE,
    SHIFT+DELETE (delete line), INSERT, SHIFT+INSERT (insert line), F2 (write mode),
    F4 (convert), F5/F6/F7/F9 ladder symbols, CTRL+Z/Y. No online/PLC keys exist here."""
    from . import gui
    return gui.send_safe_keys(keys, delay)


# ================================================================== GX Simulator2 (no real PLC)

@mcp.tool()
def gx_sim_start() -> dict:
    """Start GX Simulator2 for the open project: the program is written into the SIMULATED PLC,
    the simulator goes to RUN and GX Works2 switches to monitor mode. Convert first."""
    from . import gui
    return gui.sim_start()


@mcp.tool()
def gx_sim_set_bits(values: dict[str, bool]) -> dict:
    """Set bit devices in the running simulation, e.g. {"X0": true, "X1": false}.
    Only works while GX Simulator2 runs (gx_sim_start). Read the effect with gx_sim_read.
    (Uses MX Component when available, else GX Works2's Modify Value dialog.)"""
    from . import gui, simdev
    try:
        return simdev.write({k: bool(v) for k, v in values.items()})
    except simdev.SimError as e:
        if "not running" in str(e):
            return {"ok": False, "error": str(e)}
        return gui.sim_set_bits(values)


@mcp.tool()
def gx_sim_stop() -> dict:
    """Stop GX Simulator2 and go back to offline editing (the editor is put back in Write mode).
    Call it once, after ALL checks of this round are done."""
    from . import gui, simdev
    simdev.reset()
    return gui.sim_stop()


# ================================================================== MX Component (optional)

@mcp.tool()
def mx_read_devices(devices_to_read: list[str], station: int | None = None) -> dict:
    """Read device values via MX Component (GX Simulator2 station). Needs GXMCP_MX_ENABLE=1
    and MX Component installed; see README."""
    from . import mx
    return mx.read(devices_to_read, station)


@mcp.tool()
def mx_write_devices(values: dict[str, int], station: int | None = None) -> dict:
    """Write device values via MX Component, simulator stations only.
    Needs GXMCP_MX_ENABLE=1, GXMCP_MX_ALLOW_WRITE=1 and an allowed station number."""
    from . import mx
    return mx.write(values, station)


# ================================================================== reading / editing existing ladder

def _octal(cpu: str) -> bool:
    try:
        return _prof(cpu).devices["X"].base == 8
    except Exception:
        return True


@mcp.tool()
def gx_read_program(refresh: bool = False, as_text: bool = True) -> dict:
    """Read the active ladder program as an instruction list, rung by rung, with step numbers,
    line statements and notes (one Edit > Write to CSV File export: about 1-2 s for any program
    size; falls back to the slow per-rung list editor if the export fails; cached until the
    program changes). Use it before editing an existing program: the rung numbers and start
    steps it returns are what gx_goto / gx_replace_rung / gx_insert_rung / gx_delete_rung take."""
    from . import ladder_edit
    p = ladder_edit.get_program(refresh=refresh)
    if p.get("ok") and as_text:
        return {"ok": True, "total_steps": p["total_steps"], "rung_count": p["rung_count"],
                "listing": ladder_edit.program_text(p),
                "rungs": [{"rung": r["rung"], "start_step": r["start_step"]} for r in p["rungs"]]}
    return p


@mcp.tool()
def gx_goto(step: int | None = None, rung: int | None = None) -> dict:
    """Move the ladder cursor to a step number, or to the first step of rung N (1-based)."""
    from . import ladder_edit
    return ladder_edit.goto(step=step, rung=rung)


@mcp.tool()
def gx_replace_rung(step: int, program: str, cpu: str = "FX3U", expect_first: str = "",
                    save: bool = True, method: str = "auto") -> dict:
    """Replace the rung that contains `step` with new instruction-list code (branches allowed;
    several rungs allowed). The project is then saved (save=True).
    expect_first = the rung's current first instruction (e.g. "LD X011"): the edit is refused
    if it does not match, so a stale step number never changes the wrong rung.
    method "auto"/"csv" (default): through the program CSV like gx_edit_rungs (~3 s, no keys,
    keeps the rung's statement and notes, verified, restored on mismatch); "list": the
    Edit List of Ladder Block editor (keys, GX in front; drops statements/notes).
    Back up the user's project first."""
    from . import batch_edit, gui
    return gui.autosave(batch_edit.replace_rung(step, program, _prof(cpu), expect_first, method), save)


@mcp.tool()
def gx_insert_rung(step: int, program: str, cpu: str = "FX3U", where: str = "before",
                   save: bool = True, method: str = "auto") -> dict:
    """Insert new rung(s) before or after the rung that contains `step` (then saved).
    To add at the end of the program use gx_enter_ladder(position="end").
    method "auto"/"csv" (default, through the program CSV) or "list" (list editor, keys)."""
    from . import batch_edit, gui
    return gui.autosave(batch_edit.insert_rung(step, program, _prof(cpu), where, method), save)


@mcp.tool()
def gx_delete_rung(step: int, expect_first: str = "", more: list[dict] | None = None,
                   save: bool = True, cpu: str = "FX3U", method: str = "auto") -> dict:
    """Delete the rung that contains `step`. Give expect_first. Back up first.
    To delete several rungs in ONE call, list the others in `more`:
    [{"step": 40, "expect_first": "LD X3"}, ...]. Step numbers are those of the current
    program (gx_read_program). method "auto"/"csv" (default): through the program CSV, ~3 s
    for any number of rungs, other NOPs are left alone; "list": NOP + NOP Batch Delete
    (~2 s per rung, also removes every other NOP). The project is saved afterwards (save=True)."""
    from . import batch_edit, gui
    items = [{"step": step, "expect_first": expect_first}] + list(more or [])
    return gui.autosave(batch_edit.delete_rungs(items, _prof(cpu), method), save)


@mcp.tool()
def gx_edit_rungs(edits: list[dict], cpu: str = "FX3U", dry_run: bool = False,
                  method: str = "auto", save: bool = True) -> dict:
    """Apply MANY rung changes in ONE call (preferred when changing more than one rung).
    edits: list of
      {"op": "replace", "step": 12, "expect_first": "LD X0", "program": "LD X0\\nOUT Y1"}
      {"op": "insert",  "step": 12, "where": "before"|"after", "program": "..."}
      {"op": "delete",  "step": 30, "expect_first": "LD M5"}
      {"op": "append",  "program": "..."}            (new rungs just before END)
    optional "statement": line statement for the new rung(s) (replace keeps the old one if omitted).
    All step numbers refer to the program as read now (gx_read_program); order does not matter.
    Every edit is validated first; any error -> nothing is changed.
    method "csv" (auto): Write to CSV File, edit, Read from CSV File, export again and compare -
    about 4 s in total for any number of edits (200 replaced rungs of 330: 3.8 s); statements
    and notes are kept (a replaced rung keeps the note of an output that is still there;
    "notes_dropped" lists notes whose output instruction is gone). method "list" = list editor:
    ~2 s PER rung (200 rungs: 421 s) and replaced rungs lose their statements/notes.
    If the read-back differs, the original program is read back in. Falls back to the list editor
    (~2-3 s per rung) if the CSV import is refused. dry_run=True returns the new listing only.
    Back up the user's project first; the project is saved afterwards (save=True)."""
    from . import batch_edit, gui
    r = batch_edit.apply_edits(edits, _prof(cpu), dry_run=dry_run, method=method)
    return gui.autosave(r, save and not dry_run)


@mcp.tool()
def gx_find_device(device: str, cpu: str = "FX3U", refresh: bool = False) -> dict:
    """Every instruction that uses a device (X5 = X005; K2Y010 counts for Y10..Y17), with rung,
    step and role (contact / coil / set / rst / operand). Reads the program (cached)."""
    from . import ladder_edit
    p = ladder_edit.get_program(refresh=refresh)
    if not p.get("ok"):
        return p
    return ladder_edit.find_device(device, p, _octal(cpu))


@mcp.tool()
def gx_replace_device(old: str, new: str, cpu: str = "FX3U", dry_run: bool = True,
                      save: bool = True, method: str = "auto") -> dict:
    """Replace a device everywhere in the active program, e.g. X5 -> X7. dry_run=True (default)
    only lists each rung before/after; show it to the user, then call with dry_run=False.
    All changed rungs are written in one CSV import (method "auto"/"csv", ~3 s, keeps
    statements/notes) or rung by rung in the list editor (method "list"), then the project is
    saved (save=True). Back up first."""
    from . import batch_edit, gui, ladder_edit
    p = ladder_edit.get_program(refresh=not dry_run)
    if not p.get("ok"):
        return p
    r = batch_edit.replace_device(old, new, p, _prof(cpu), _octal(cpu), dry_run, method)
    return gui.autosave(r, save and not dry_run)


@mcp.tool()
def gx_cross_reference(device: str = "", cpu: str = "FX3U", refresh: bool = False) -> dict:
    """Cross reference of the active program: where each device is used (rung, step, role),
    double coils, M/S coils never read, M/Y contacts never driven. device="" = all devices."""
    from . import ladder_edit
    p = ladder_edit.get_program(refresh=refresh)
    if not p.get("ok"):
        return p
    x = ladder_edit.cross_reference(p, _octal(cpu))
    if device:
        q = ladder_edit.parse_device(device, _octal(cpu))
        key = None
        if q:
            d, n, _ = q
            key = f"{d}{format(n, 'o') if (_octal(cpu) and d in ('X', 'Y')) else n}"
        x["devices"] = {key: x["devices"].get(key, [])} if key else {}
    return x


# ================================================================== documentation

@mcp.tool()
def gx_set_device_comments(comments: dict[str, str], save: bool = True) -> dict:
    """Write device comments into the project's Global Device Comment, e.g.
    {"X0": "Start button", "Y0": "Red lamp"}; "" clears a comment. Unicode (Vietnamese) is kept.
    Put ALL comments in one call: neighbouring devices (M0..M5) share one search and arrow keys,
    comments that are already right are skipped. Read back; then saved (save=True)."""
    from . import docs_edit, gui
    r = docs_edit.set_comments(comments)
    return gui.autosave(r, save, when=bool(r.get("any_written")))


@mcp.tool()
def gx_read_device_comments(devices: list[str]) -> dict:
    """Read the device comments of the given devices from the project."""
    from . import docs_edit
    return docs_edit.read_comments(devices)


@mcp.tool()
def gx_set_statements_notes(statements: list[dict] | None = None, notes: list[dict] | None = None,
                            save: bool = True, method: str = "auto") -> dict:
    """Write MANY line statements and notes at once. statements=[{"step": 0, "text": "Start"}, ...]
    (step = any step of the rung; "
" = several statement lines); notes=[{"step": 5, "text":
    "Red lamp"}, ...] (step = exact step of the output instruction). "" removes. ANSI text
    (diacritics removed). Texts that are already right are skipped; if any step is wrong nothing
    is written (fix it and call again).
    method "auto"/"csv": through the program CSV (Write/Read CSV File, no keys, GX may stay in
    the background, checked and restored on mismatch); "dialog": Statement/Note Batch Edit typed
    with the keyboard (one line each). auto uses the dialog if the CSV import is refused."""
    from . import docs_edit, gui
    r = docs_edit.set_docs(statements, notes, method=method)
    return gui.autosave(r, save, when=bool(r.get("ok") and r.get("written")))


@mcp.tool()
def gx_set_statement(step: int, text: str, save: bool = True) -> dict:
    """Line statement (one line of text above a rung) for the rung that contains `step`;
    "" removes it. Stored as ANSI text: Vietnamese diacritics are removed automatically.
    The program is converted and the project saved afterwards (save=True).
    Several statements/notes: use gx_set_statements_notes (one dialog for all)."""
    from . import docs_edit, gui
    r = docs_edit.set_statement(step, text)
    return gui.autosave(r, save, when=bool(r.get("ok") and r.get("written")))


@mcp.tool()
def gx_set_note(step: int, text: str, save: bool = True) -> dict:
    """Note on the output instruction (OUT/SET/MOV...) at exactly `step`; "" removes it.
    ANSI text like statements; saved afterwards (save=True). Wrong step -> the reply lists the
    valid output steps. Several notes: use gx_set_statements_notes."""
    from . import docs_edit, gui
    r = docs_edit.set_note(step, text)
    return gui.autosave(r, save, when=bool(r.get("ok") and r.get("written")))


@mcp.tool()
def gx_read_statements_notes() -> dict:
    """All line statements (by rung start step) and notes (by output step) of the program."""
    from . import docs_edit
    return docs_edit.read_docs()


# ================================================================== simulation values (MX Component)

@mcp.tool()
def gx_sim_read(devices: list[str], cpu: str = "FX3U") -> dict:
    """Read current values from the running GX Simulator2 (no screenshot needed).
    Bits (X0, Y10, M100) -> true/false; words (D0) -> int, "D0:32" -> 32-bit;
    timers/counters (T0, C5) -> {"on": contact, "value": current value}.
    Uses MX Component through a simulator-only connection (it cannot reach a real PLC)."""
    from . import simdev
    try:
        return {"ok": True, "values": simdev.read(devices, cpu)}
    except simdev.SimError as e:
        return {"ok": False, "error": str(e)}


@mcp.tool()
def gx_sim_write(values: dict, cpu: str = "FX3U") -> dict:
    """Set devices in the running GX Simulator2: bits {"X0": true}, words {"D10": 25,
    "D20:32": 100000}, timer/counter current values {"T0": 30}. Returns the read-back."""
    from . import simdev
    try:
        return simdev.write(values, cpu)
    except simdev.SimError as e:
        return {"ok": False, "error": str(e)}


@mcp.tool()
def gx_sim_watch(devices: list[str], seconds: float = 2.0, cpu: str = "FX3U") -> dict:
    """Watch devices in the running GX Simulator2 for `seconds` (max 60), sampling ~every 1 ms,
    and report every change with its time: for bits the ON / OFF phase lengths and period in ms
    (min/avg/max), and whether all bits switched together; for words the values over time.
    Use it for blinking lights, pulses, timers and sequences (gx_sim_read is one snapshot)."""
    from . import simdev
    try:
        return simdev.watch(devices, seconds, cpu)
    except simdev.SimError as e:
        return {"ok": False, "error": str(e)}


@mcp.tool()
def gx_sim_test(steps: list[dict], cpu: str = "FX3U", stop_on_fail: bool = False) -> dict:
    """Run a test scenario in the running GX Simulator2 and report pass/fail per check.
    steps: [{"set": {"X0": true}}, {"wait": 2.5},
            {"expect": {"Y0": true, "D6": ">= 5", "T0": {"on": false}}, "within": 3, "name": "..."},
            {"watch": ["Y0", "Y1"], "seconds": 2, "together": true,
             "expect": {"Y0": {"on_ms": 80, "off_ms": 80}}, "tolerance": 20}]
    "within" keeps polling until the expectation holds (or time runs out). Expected values:
    true/false, numbers, or strings "== 5", "!= 0", "> 3", ">= 3", "< 9", "<= 9".
    Each expect reads its devices in ONE snapshot ("K2Y0" = Y0..Y7 as a number works too).
    FAST SIGNALS (blinking, pulses, anything faster than ~0.5 s): use a "watch" step, never
    repeated expect/read - it samples every ~1 ms and checks ON/OFF times (ms), period,
    min_changes and that the bits switch together. Run several steps in ONE call while the
    simulator stays running; do not stop/start the simulator between checks."""
    from . import simdev
    try:
        return simdev.run_test(steps, cpu, stop_on_fail)
    except simdev.SimError as e:
        return {"ok": False, "error": str(e)}


# ================================================================== connection destination

@mcp.tool()
def gx_connection(serial_speed: str = "") -> dict:
    """Show the open project's Connection Destination (COM port, serial speed, PLC mode), or set
    the serial transmission speed ("9.6", "19.2", "38.4", "57.6", "115.2" Kbps). This only changes
    the project setting in GX Works2 (no PLC access). GX Works2 resets the speed whenever a project
    is opened; GXMCP_SERIAL_SPEED in the MCP config re-applies it automatically."""
    from . import conn
    if serial_speed:
        return conn.set_serial_speed(serial_speed)
    return conn.get_connection()


# ================================================================== real PLC: read-only (opt-in)

@mcp.tool()
def gx_verify_with_plc(items: str = "program") -> dict:
    """Online > Verify with PLC: compare the open project with the real PLC and return the
    result list (e.g. Program File MAIN: Mismatch) and, for each mismatched item, `details`: the
    differing instruction lines (step + instruction on each side, result Unmatch / Source Only /
    Dest. Only; Source = the open project, Destination = the PLC). items: "program" (default) or
    "parameter+program" (some compatible FX boards fail reading PLC Parameter, error 04074321h).
    Read-only. Needs GXMCP_PLC_READ_ENABLE=1 or GXMCP_PLC_WRITE_ENABLE=1. Only when the user asks."""
    from . import plc_online
    return plc_online.verify_with_plc(items)


@mcp.tool()
def gx_read_from_plc(backup_path: str = "", items: str = "program") -> dict:
    """Back up the program in the real PLC: copies the open project to a NEW .gxw (default
    Documents\\GXWorks2-MCP\\PLC_backup_<name>_<time>.gxw), reads Parameter + Program from the PLC
    into that copy, saves it and reopens the original. The PLC and the open project are not
    changed. Needs GXMCP_PLC_READ_ENABLE=1 (or WRITE). Use it before gx_write_to_plc."""
    from . import plc_online
    return plc_online.read_from_plc(backup_path, items)


# ================================================================== real PLC (opt-in)

@mcp.tool()
def gx_write_to_plc(preview: bool = True, confirm_project: str = "", allow_remote_stop: bool = False,
                    allow_remote_run: bool = False) -> dict:
    """Write the open project (Parameter + Program) to the REAL PLC set in Connection Destination.

    Disabled unless the user set GXMCP_PLC_WRITE_ENABLE=1 for this server.
    Only call this when the user explicitly asked to download to the PLC in this conversation.
    preview=True (default): opens Online > Write to PLC, selects Parameter + Program, returns the
      connection/target texts GX Works2 shows and LEAVES THE DIALOG OPEN with that selection.
      NOTHING is written. Show the result to the user and get a clear yes before writing;
      if the user says no, close it with gx_dismiss_dialog("Close").
    preview=False: really writes, reusing the dialog left open by the preview (it opens it
      itself if needed). confirm_project must be the open project's file name.
    allow_remote_stop: answer Yes to "write after remote STOP?" (stops the machine) - only when
      the user said so. allow_remote_run: answer Yes to "execute remote RUN?" afterwards - only
      when the user said so. Otherwise those questions are answered No and reported.
    Convert (gx_convert) and save first; stop the simulator first.
    This tool selects Parameter+Program itself and checks that Program Size is > 0. If the result
    has "problems", report them to the user; never operate the Write to PLC dialog yourself
    (gx_send_keys, computer use, scripts) - a wrong selection there writes the wrong data.
    """
    from . import plc_write
    return plc_write.write_to_plc(preview=preview, confirm_project=confirm_project,
                                  allow_remote_stop=allow_remote_stop, allow_remote_run=allow_remote_run)


# ================================================================== maintenance

@mcp.tool()
def gx_reload_code() -> dict:
    """Reload this server's Python modules from disk after a bug fix (no client restart needed;
    new or renamed tools still need one). Returns the server version."""
    import importlib
    from . import devices as _d, mnemonic as _m, st_check as _s, files as _f, gui as _g, mx as _x
    from . import layout as _l, plc_write as _p, ladder_edit as _e
    from . import docs_edit as _de, simdev as _sd, plc_online as _po, conn as _cn, batch_edit as _be
    from . import abort as _ab
    _sd.reset()
    done = []
    for mod in (_ab, _d, _m, _s, _f, _g, _x, _l, _p, _e, _be, _de, _sd, _po, _cn):
        importlib.reload(mod)
        done.append(mod.__name__)
    importlib.reload(_m)
    importlib.reload(_s)
    return {"reloaded": done, "version": __version__}


# ================================================================== run GX tools in a worker thread
# FastMCP calls a plain (sync) tool directly on its event loop: while a GX tool ran, the server
# could not even read the client's "cancel", and nothing could stop the tool. Every GX tool now
# runs in ONE worker thread (one at a time, in order); the event loop stays free, a client cancel
# and the Esc key (abort.py) stop the running tool at its next safe point.

_EXEC: list = []


def _executor():
    if not _EXEC:
        from concurrent.futures import ThreadPoolExecutor
        _EXEC.append(ThreadPoolExecutor(max_workers=1, thread_name_prefix="gx-worker",
                                        initializer=_worker_init))
    return _EXEC[0]


def _worker_init():
    try:                                    # COM apartment (comtypes / MX) + a message queue for
        import pythoncom                    # AttachThreadInput in gui._force_foreground
        pythoncom.CoInitialize()
    except Exception:
        pass
    try:
        import ctypes
        from ctypes import wintypes
        msg = wintypes.MSG()
        ctypes.windll.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
    except Exception:
        pass


def _in_worker(name: str, fn):
    import asyncio
    import functools

    @functools.wraps(fn)
    async def run(**kwargs):
        from . import abort
        fut = _executor().submit(abort.run_job, name, fn, kwargs)
        try:
            return await asyncio.wrap_future(fut)
        except asyncio.CancelledError:
            if not fut.cancel():            # already running: ask it to stop at a safe point
                abort.request("cancelled by the client")
            raise
    return run


def _wrap_gx_tools():
    for name, t in mcp._tool_manager._tools.items():
        if (name.startswith(("gx_", "mx_"))) and not t.is_async:
            t.fn = _in_worker(name, t.fn)
            t.is_async = True


_wrap_gx_tools()


def main():
    import sys
    if len(sys.argv) > 1 and sys.argv[1] in ("--version", "-V"):
        print(__version__)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        import asyncio
        tools = asyncio.run(mcp.list_tools())
        print(f"gxworks2-mcp {__version__}: {len(tools)} tools OK")
        return
    mcp.run()


if __name__ == "__main__":
    main()
