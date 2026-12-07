# CLAUDE.md - gxworks2-mcp (updated 2026-11-24, v0.6.3)

## Working with the user
- Reply in **Vietnamese**. Terminology: call a rung **"mot dong ladder (Rung)"** (Vietnamese, with diacritics when writing to the user).
- The user wants every GX Works2 action to go through **this MCP**, not computer use.
- The user wants the whole job done (code + test) before reporting; do not stop midway.
- Before deleting/overwriting a user project: **back it up** (gx_save_as or copy the .gxw) and say so.
  Experiment on copies in `Documents\GXWorks2-MCP\` (e.g. `branch_test_done.gxw`), not on the real project.
- **Real PLC:** write (Write to PLC) only via `gx_write_to_plc`, and only when the user asks explicitly in
  the conversation: run preview first, the user confirms project + write target, allow STOP/RUN only when
  the user permits. Verify/Read from PLC (read-only) via `gx_verify_with_plc` / `gx_read_from_plc`,
  also only when the user asks; Read always reads into a new backup file. No Monitor/Remote operation.
- Never answer save/discard/overwrite/STOP/RUN prompts on the user's project or PLC yourself.

## What the project is
MCP server (Python, stdio, FastMCP from package `mcp` 1.x) that lets an AI agent program Mitsubishi
GX Works2: check ladder/ST, draw ladder (including branches), read and edit an existing program by Rung,
find/replace devices, Device Comment / Statement / Note, Convert, open/save .gxw, run GX Simulator2 and
read/write values + test scenarios, and (optional) write / verify / back up a real PLC.
Version **0.6.3, 49 tools** (0.6.3: `gx_new_project`, `gx_sim_watch`, sim reads 1 snapshot/`K2Y0`, open/new asking to save -> auto-answers KEEP project + `save_current`, sim_stop returns to Write mode, compact INSTRUCTIONS - agent restart needed) (0.6.2: stop a tool with the Esc key / client cancel - `abort.py`, GX tools
run in a worker thread; agent restart needed) (0.6.1: gx_replace_rung/insert/delete/replace_device default to
CSV, `method` parameter - agent restart needed; replace keeps Note; fixed orphan simulator, Edit List
ignoring OK, comparing X16/X016) (0.6.0: gx_enter_ladder + statement/note via CSV import, no keystrokes; save via menu command 1026 instead of Ctrl+S; 0.5.3 backup: `D:\AI\MCP\gxworks2-mcp-v0.5.3_backup_20261124.zip`) (0.5.3: added `gx_set_statements_notes`) (removed `gx_save_project` 2026-11-23: editing tools save themselves with Ctrl+S
after a successful edit - `gui.autosave`, parameter `save=True`; `gx_enter_ladder` draws + Convert + save;
`gx_convert` Convert + save, auto-closes the "Rebuild All" info box; `save_project` returns as soon as
the .gxw file mtime changes instead of always waiting 5 s). README.md (EN) / README_VI.md (VI).

- GitHub: https://github.com/hoaion/gxworks2-mcp (public, branch `main`; local git uses the GitHub
  noreply email - keep it that way, never commit the personal email or `C:\Users\<name>` paths).
- Official folder: `D:\AI\MCP\gxworks2-mcp` (editable install: edits in `src\` take effect after
  calling tool `gx_reload_code` or restarting the agent; NEW tools or changed tool signatures need an agent
  restart - tool bodies in `server.py` are not reloaded, so put logic in other modules).
- Python: `D:\AI\MCP\gxworks2-mcp\.venv\Scripts\python.exe` (Python 3.14, Windows 10).
- Registered with: Claude Desktop (3 config files, with `GXMCP_PLC_WRITE_ENABLE=1` and
  `GXMCP_SERIAL_SPEED=38.4` since 2026-11-23), Codex (`~\.codex\config.toml`, both vars - re-registered 2026-11-24 with
  `register.py --client codex --env GXMCP_PLC_WRITE_ENABLE=1 --env GXMCP_SERIAL_SPEED=38.4`;
  register.py now keeps old env, tool approvals and other keys of the gxworks2 entry).
- Old shared package: `D:\AI\MCP\gxworks2-mcp-v0.2.0.zip` (not repackaged for 0.5.0).

## Structure
| File | Role |
|---|---|
| `src/gxworks2_mcp/server.py` | Tool definitions + INSTRUCTIONS sent to the agent (thin tool bodies calling modules) |
| `src/gxworks2_mcp/abort.py` | Tool stop: Esc key hook, client cancel, `protect()`, `run_job` (worker thread) |
| `src/gxworks2_mcp/gui.py` | Drives GX Works2 (pywinauto win32), menu commands via `WM_COMMAND` + allow list, `_GridTyper` draws Rungs on the grid |
| `src/gxworks2_mcp/layout.py` | IL -> ladder grid (contacts, horizontal/vertical lines, coils); `enter_program` for gx_enter_ladder |
| `src/gxworks2_mcp/ladder_edit.py` | Read program (CSV), edit Rungs via "Edit List of Ladder Block"; find/replace device; cross reference |
| `src/gxworks2_mcp/batch_edit.py` | `gx_edit_rungs`: many changes at once via Write/Read CSV File, verify + restore |
| `src/gxworks2_mcp/plc_write.py` | `gx_write_to_plc` (disabled without `GXMCP_PLC_WRITE_ENABLE=1`) + shared helpers for the Online Data Operation dialog |
| `src/gxworks2_mcp/plc_online.py` | `gx_verify_with_plc`, `gx_read_from_plc` (need `GXMCP_PLC_READ_ENABLE=1` or WRITE) |
| `src/gxworks2_mcp/docs_edit.py` | Device Comment (Global Device Comment editor), Statement/Note (Batch Edit dialog) |
| `src/gxworks2_mcp/simdev.py` + `sim_bridge.ps1` | Read/write GX Simulator2 devices via MX Component (32-bit PowerShell), `run_test` scenarios |
| `src/gxworks2_mcp/mnemonic.py` | Parse/validate instruction list (LD/AND/OUT, ANB/ORB/MPS...) |
| `src/gxworks2_mcp/devices.py` | Device ranges per CPU (FX3U/FX3G octal X/Y, Q/L hex) |
| `src/gxworks2_mcp/st_check.py`, `files.py`, `mx.py` | ST check; comment/I-O list CSV; MX Component (off by default) |
| `register.py` | Registers with Claude Desktop/Code, Cursor, VS Code, Windsurf, Gemini CLI, Codex |
| `install.bat`, `register.bat`, `doctor.bat`, `uninstall.bat` | Install / register / diagnose / uninstall |
| `tests/` | `python -m pytest tests` (pytest installed in .venv) - 127 tests |
| `Shortkey/Shortkey.txt` | GX Works2 shortcut list (from Help) - look up when a new action is needed |

## Lessons learned about GX Works2 (English version on this machine)
**Menus - always use command IDs, never click the menu bar.** Position-based clicks (UIA) once drifted with DPI and opened
the Online menu by mistake -> ran "Read from PLC". Command IDs come from resource `GPPW2\GD2_RC_1252.dll`, sent with
`gui._command` (list `ALLOWED_COMMANDS`):
Open 1024, Save 1026, Save As 1027, Start/Stop Simulation 1677, Modify Value 1273, Jump 1543,
Edit List for Ladder Block 2328, Jump to Next Ladder Block 1984, NOP Batch Delete 1643,
Statement 1646 / Note 1647 (toggles), Statement/Note Batch Edit 1648, Device Batch Monitor 1258.
Write 1043 / Verify 1044 / Read 1045 only via `gui._post_online_command` (token + env var;
read permission does not grant write). Remote operation 1204... cannot be sent. To find other IDs: read RT_MENU
in the `*_RC_1252.dll` files; dialog templates: RT_DIALOG (sample script in session history).
**Always send keys via `gui._imports()[2]` (= `_guarded_send_keys`, 2026-11-24):** before each keystroke
check that the active window belongs to the GX process; if not, `ensure_gx_foreground` (AttachThreadInput
+ SetForegroundWindow, prefer an open dialog); if that still fails, GuiError, do NOT type. Reason: keys
landed in Claude/Codex - the `{ESC}` of gx_save_as made the agent "Stopped"; pywinauto `set_focus()` is sometimes
refused by Windows (foreground lock). Do not import `pywinauto.keyboard.send_keys` directly.
**Never call pywinauto `TabControl.select()` on GX Works2** (64-bit Python -> 32-bit GD2 sends a struct
pointer -> GX crashes in COMCTL32). Switch tabs with keys (focus tab, Home, Right x n).

**Stop with Esc (v0.6.2, `abort.py`, 2026-11-24):** FastMCP calls tools synchronously ON the event loop ->
while a tool runs, the server cannot even read the client's "cancelled". Now `server._wrap_gx_tools` runs every
`gx_*`/`mx_*` tool in 1 worker thread (single-thread ThreadPoolExecutor, CoInitialize + PeekMessage
to get a message queue for AttachThreadInput); client cancel -> `abort.request`. While a tool runs there is
a WH_KEYBOARD_LL hook (own thread, removed when done): a REAL Esc (no LLKHF_INJECTED flag) -> stop; Esc typed by
send_keys carries the injected flag and is ignored. Stop points: `_guarded_send_keys` and every `time.sleep` (modules
use `from .abort import time`, sleep wakes immediately on a stop request). `Aborted` inherits
BaseException (not swallowed by `except Exception`), raised only once per job. Sections that must not be cut:
`abort.protect()` / `@abort.protected` - CSV import+check+restore (batch_edit), save_project,
open_project, save_as, sim_start/stop, PLC write/verify/read, a single comment cell, Edit List OK.
After a stop: `abort.cleanup` cancels Edit List / Batch Edit / Enter Symbol... dialogs, does not save, error
"STOPPED BY THE USER ... Do NOT retry". Tested 2026-11-24 on `esc_test.gxw`: drawing stopped after 0.1 s (unfinished Rung
not Converted, no dialogs left), comments stopped + editor closed, Esc during CSV import -> import+check
finished then stopped before saving. Ping over stdio while a tool runs: 4 ms. A physical Esc cannot be pressed in
automated tests (use `abort.request`); the hook installs and ignores injected Esc (verified). `GXMCP_ESC_STOP=0` disables.

**Background operation without keystrokes (v0.6.0, 2026-11-24):** `_focus_editor(..., focus=False)` only sends WM_MDIACTIVATE,
no set_focus; Write/Read CSV File, filling dialogs with set_edit_text/BM_CLICK and Save (1026) work while
GX is in the background. GX dialogs still pop to the front for ~1 s -> `gui.background()` remembers the window the user is
using and brings it back to the front afterwards (only takes it back from GX). `save_project` = menu command 1026, not Ctrl+S.
- `gx_enter_ladder` default `method="auto"`: position end/start -> `batch_edit` op `append`/`prepend`
  (CSV import, GX draws branches itself, export again and compare, on mismatch re-import the original); 4 Rungs with branches: 3.7 s (drawing ~30 s).
  Import fails with the program unchanged -> fall back to drawing. `position="cursor"`/`method="draw"` = draw cell by cell (old).
  Parameter `statement` for the first Rung.
- `gx_set_statements_notes` defaults to CSV (`batch_edit.docs_plan`/`apply_docs`): statement = a row with a step
  + Line Statement column before the Rung (multiple lines allowed), note = an empty row with only the Note column after the operand of the
  output instruction; still to_ansi. 6 items: 2.6 s (dialog ~12.9 s/9 items). `method="dialog"` = Batch Edit dialog.
- **GX truncates each statement line to 64 characters** (FX, tested 2026-11-24) -> `docs_plan` word-wraps
  (`STATEMENT_MAX`, result contains "wrapped"); if the read-back differs it returns `differences` (written / gx_has).
  Note length limit not measured yet.
- `gx_sim_start` reported "Handle ... is not a valid window handle" though the simulator was running -> FIXED (2026-11-24):
  `_dialog_info` reads title/class outside the try (progress dialog closes itself); added `_safe_windows`, try around
  the Close button of "Write to PLC", `_close_symbol_boxes` skips closed windows. Retested: ok.
- Project `Desktop\PLC Mitsu\test_v16.gxw` (2026-11-24): LEDs Y0-Y5 playing Auld Lang Syne, note table
  D100-D128 (pattern) / D200-D228 (length in 10 ms), Z0 index, T200 self-reset, 40 ms rest between notes.
- Tested: `Documents\GXWorks2-MCP\csvdraw_test.gxw`, `label_csv_test.gxw` (copy of `Desktop\BG\CPC\M*y ph* ki*n\DA 2.gxw`).
- Folder `Desktop\Project R1\` (01.gxw) no longer exists on this machine (2026-11-24).

**Drawing ladder (gx_enter_ladder, method="draw"):**
- Typing `OR X1` on the same row = series contact; branches must be drawn on the grid.
- **Lines (v0.5.2): Ctrl+Right / Ctrl+Down, no dialog.** Ctrl+Right draws a horizontal line at the cursor cell then
  moves right 1 cell; Ctrl+Down draws a vertical line on the **left edge** of the cursor cell (row r -> r+1), cursor moves down 1 row,
  adds a row if the Rung does not have it. Both keys **toggle**: pressing on an existing line DELETES it (Ctrl+Up deletes the line
  just drawn with Ctrl+Down) -> use only on freshly created cells. 4 Rungs with branches: 44.3 s (dialog) -> 30.6 s, identical IL.
  `GXMCP_LINE_DIALOG=1` reverts to the old way: Shift+F9 "Enter VLine" dialog (left edge, cursor stays),
  F9 "Enter HLine(-1 to 10)" (cell count must be set). Contact columns 0..10, coil column 11.
- Ctrl+Alt+PgUp / PgDn = previous / next Rung, cursor goes to the step number column (+Home, Right -> column 0):
  `gx_move_cursor("prev_rung 3")` / `"next_rung"`. Remaining drawing time is mostly typing contacts.
- Keys that **must be blocked** (never add to `SAFE_KEYS`): Shift+F4 (Convert + Online Program Change
  = writes the PLC), F3/Shift+F3/Alt+F3 (Monitor), Shift+Enter (change device value). A test checks this.
- After a coil the cursor returns to column 0 of the next row. Shift+Insert on the END line inserts an empty row in the Rung.
- Ctrl+End with unconverted ladder -> asks "discard unconverted ladders?" -> do not use between Rungs.
- Ctrl+Home / Ctrl+End / Home put the cursor in the step number column -> use `Ctrl+End, Home, Right` or
  `Ctrl+Home, Right, Shift+Insert`.

**Reading/editing the program (ladder_edit.py):**
- Command 2328 opens "Edit List of Ladder Block" (FarPoint SPR32 grid) with the IL of the Rung at the cursor;
  pressing OK Converts immediately. The title gets " *" once edited.
- Ctrl+Home, Shift+Ctrl+End, Ctrl+C -> clipboard "step<TAB>instruction". Ctrl+V pastes only from the internal buffer (ignores
  the Windows clipboard) -> cells must be typed one by one. Cannot delete all rows. Shift+Insert adds a NOP row.
- Writing 2 Rungs into one block -> GX splits them itself (used to insert before/after). Deleting a Rung = replace with NOP then
  NOP Batch Delete (also deletes other NOPs).
- On the END block it asks "Unable to edit list because ladder block contains END..." -> answer No.
- **Read the whole program (v0.5.1): Edit > Write to CSV File (1878)** in the ladder editor ->
  asks "Currently displayed ladder will be written to CSV file..." (Yes) -> save dialog "Write to CSV File"
  (Edit box + Save button). File is UTF-16, tab-separated: Step No./Line Statement/Instruction/I/O(Device)/.../Note;
  extra operands are rows with empty step; Statement = row with a step and empty Instruction; Note = empty
  row with only the Note column. Rung boundaries: LD after an output instruction, unconditional instruction, statement.
  ~1.5 s for 200 Rungs (old way ~2 s/Rung). Works in Read Only mode too.
  Edit > Read from CSV File (1877) imports a CSV replacing the whole program: open-file dialog -> asks "Read from the
  specified file. Are you sure..." (Extension Setting/Yes/No) -> Yes. GX recomputes step numbers; writes
  X0 as X000 (comparisons must normalize device numbers). Export->import round-trip keeps every row.
- **`gx_edit_rungs` (batch_edit.py)**: all changes in one call = export CSV, edit the Rung row groups
  (unchanged Rungs keep their original rows), import, export again and compare, on mismatch re-import the original.
  30 changes / 200 Rungs: 3.2 s (Rung by Rung: ~2.5 s x 30 + 30 agent thinking turns).
  Not tested with projects using Label/FB. Large test program: `Documents\GXWorks2-MCP\speed_big.gxw`.
- **Test scripts must `assert` the file name in the title before editing**: on 2026-11-23 an old server attached to
  the Help window so `gx_open_project` broke, and a script imported CSV into the user's project (content
  unchanged, closed without saving per the user).
- In the list grid, typing into a cell opens the "Enter List" dialog; a Statement cell (`;*...`) opens it **with the old text** ->
  never retype statement rows. FX refuses typing `;*` ("Please do not set '*' for the peripheral
  statement/note in FXCPU") -> type notes as `instruction;text`. `set_rows` types only changed rows.
- A NOP just replacing a lower Rung sticks to the Rung block above (Edit List shows an extra NOP row).
- Speed: `send_keys` default pause 0.05 s/key -> use pause=0.01; `_connect` is cached;
  `_focus_editor` skips waiting when GX is already in front. Delete ~2-2.5 s/Rung (old 11.7 s), many Rungs at once.

**Benchmark 2026-11-24 (`bench\`, FX3U 330 Rungs / 1175 instructions):**
- New program through sim test (v0.6.0): 64.1 s - enter 3.8 s, 64 comments 31 s (slowest part),
  33 statements + 32 notes 3.8 s, convert 4.4 s, sim start/test/stop 14.7 s. v0.5.3 key drawing: failed at Rung 37
  ("Over the edit range." - GX keeps only ~36 unconverted Rungs) -> must split into several calls.
- Editing 200/330 Rungs: **CSV 3.8 s** (~2.7 s fixed + 1.1 s save, independent of Rung count) vs **list 421 s**
  (~2 s/Rung), and list loses Statement/Note of edited Rungs -> CSV is the default for all editing tools;
  for 1 Rung list is only ~0.7 s faster. Scripts: `bench_edit.py <tag> 200 csv|list`, `benchmark.py <tag>`.
- Bugs found: replace via CSV dropped Note rows (fix: `_carry_notes` keeps Notes by same-name output instruction,
  reports `notes_dropped`); list compared `X16` with `X016` as different (`_same_ins`); GX occasionally (~1/12 Rungs)
  ignores Edit List OK (BM_CLICK/Space both fail, ESC/Cancel work) -> `finish` reports `stuck`,
  `edit_block` Cancels and retries once.
- PowerShell 5.1 `Get-Content -Raw` reads BOM-less UTF-8 as ANSI -> corrupts Vietnamese text when editing files.

**Comments (docs_edit.py):**
- Device Comment: open by selecting "Global Device Comment" in the Project tree + Enter (no click).
  Type the device into the Device Name box + Enter -> that device's Comment cell is selected.
  **v0.5.3 (block mode):** devices of the same type close together (< 128 rows apart) are searched only once for the first device;
  Shift+Left, Shift+Down n, Ctrl+C copies the whole block "name<TAB>comment" (names like X000), Right returns the cell to the first
  row; arrow to the row to edit, skip comments already correct; copy again to verify, rows changed unintentionally
  get their old value written back. The first copy right after searching is sometimes lost -> retry. `_send` pause
  0.01 s (default 0.05 makes each search/copy ~0.5 s slower). 6 comments M20-M25: 15.5 s -> 3.4 s. Write: F2, End, Shift+Home,
  Backspace, type, then **arrow down** to commit (Delete+type sometimes appends to the old text). Keeps Unicode.
  Close the editor after use; `_focus_editor` always activates the `[PRG]...` window.
- Statement/Note: Batch Edit dialog (1648), tab Line Statement (0) / Note (3); each row "type<TAB>step<TAB>text",
  a row with empty step = continuation statement row. Text column: Ctrl+Home, Down n, **Right Right** (End does not reach it).
  **Enter in the table = presses the dialog OK** -> commit cells with arrows. Saved as ANSI -> `to_ansi` strips diacritics.
  Enter in Statement mode (1646) only ADDS a new statement, does not edit the old one.
  **v0.5.3 `gx_set_statements_notes`** (`docs_edit.set_docs`): all statements + notes in ONE dialog opening,
  checks steps on both tabs before typing (wrong step -> writes nothing), types bottom-up, one OK,
  Convert, save. 9 items: 12.9 s (a single item ~6.3 s). gx_set_statement/gx_set_note call set_docs.

**v0.6.3 (2026-11-24, from a Codex session creating `ww.gxw` blinking at 80 ms):** Codex lacked a create-project tool
-> used computer use (Ctrl+N, could not read the dialog) then copied another project as a template; pressed "Yes" to save
`esc_test.gxw` following a wrong hint (old hint said "No to keep" - for the "save the project?" dialog No = DISCARD changes);
started simulation 3 times because reading Y0-Y4 one by one (~62 ms each) hit different phases.
- Project > New = command **1023**; "New Project" dialog: combo Series 10002, Type 10003, Project Type
  10001, checkbox Use Label 10068, Language 10070, OK 1. pywinauto `ComboBox.select()` works.
  `gui.new_project` selects -> OK -> `save_as`; 7.8 s. Write Mode = command **512** (used by sim_stop).
- `_settle_question`: save/discard dialog on open/new -> press Cancel (save?) or No (discard?) =
  keep the project as is, return `needs_decision` + `current_project_kept`; `save_current=True` =
  `convert_and_save` first. `_open_project` now uses command 1024 (no Ctrl+O typing).
- **GX Simulator2 runs FX3U with a 100 ms scan cycle** (D8010 = 1000) and each MX call
  (GetDevice/ReadDeviceBlock) takes ~62 ms -> a 10 ms K8 timer in simulation lights for ~1 scan (~100 ms).
  Times < ~200 ms cannot be measured exactly in simulation; `watch` reports `sim_scan_ms`, `resolution_ms`,
  `note` and widens tolerance accordingly (compares averages). New bridge: `SNAP` (ReadDeviceBlock 1 word = 16
  consecutive points -> Y0..Y17 in one read), `WATCH <ms>` samples inside PowerShell.
- **Codex copies the server INSTRUCTIONS into EVERY tool description** (listing ALL_TOOLS = 82k tokens) ->
  INSTRUCTIONS cut from 6.3k to 3.3k characters (a test keeps it < 4000).
- Test: `Documents\GXWorks2-MCP\new_blink_test.gxw` (new project + blink + test Rung X0/Y10).

**"Orphan" simulator (fixed 2026-11-24):** Stop Simulation while an MX Component client is still open
(this process's `sim_bridge.ps1` OR another MCP server/agent session) -> GX returns to Read but SimManager
stays; afterwards every 1677 only asks "connected to the working simulator... continue?" and can never
stop it. Fix: `gui.sim_stop` calls `simdev.reset()` itself; if GX disconnected but the simulator remains > 3 s -> WM_CLOSE the hidden
windows `SIMMANAGER`/`FXSIMRUN` (works even while other clients are open); `sim_start` finding a simulator GX is
not connected to (no "monitor") -> closes it and starts fresh; `simdev.bridge` reopens when the SimManager PID changes.
`simulator_running` uses EnumWindows (pywinauto raises InvalidWindowHandle when a window closes midway).
Tests: `bench\sim_orphan_test.py`, `bench\sim_foreign_test.py [orphan]`.

**Simulation (simdev.py):** Device Batch Monitor does not allow copying values -> use MX Component V4
`ActProgType` (32-bit COM) via `SysWOW64` PowerShell: ActUnitType 0x30 (GX Simulator2),
ActProtocolType 0x06, ActCpuType FX3U 0x208 / FX3G 0x209. Read T0 via `TN0` (value) / `TS0` (contact).

**Other:**
- Buttons in the "Enter Symbol" dialog ignore BM_CLICK -> close with click_input / WM_CLOSE (`_close_window`).
- Projects with Labels: the first Convert shows a "Rebuild All" dialog (info only, press OK).
- Opening another project with pending changes: asks "unconverted ladders... discard?" or "save the project?".
  With discard_current: save->No, discard->Yes. Reopening the same file: must wait for the prompt, do not trust the title.
- The "GX Works2 Help - [...]" window (GD2HelpClass, separate process) also matches the title "GX Works2":
  `_connect` must skip it (`_is_main_frame`), otherwise WM_COMMAND 1024 (Open) becomes Help's Print.
- File name match in the title must be exact (`_title_has_file`), since "01" is contained in "01_saveas_test".
- Simulation: Start writes to the simulated PLC ("Write to PLC" dialog, press Close), switches to Monitor. The progress
  window closes itself midway -> wrap in try. Modify Value sometimes swallows a click -> check the first row of the result table.
- Real PLC (FX3U, RS-232C, written successfully 2026-11-22): button "Parameter+Program" (no spaces),
  mode must be Write; asks "The CPU status must be STOP to perform a write operation..." and
  "...currently STOP. Would you like to perform a remote-RUN?"; ends with "Write to PLC : Completed".
- **Project file name max 30 characters** (excluding .gxw) -> `gui.check_project_name`. Default PLC backup:
  `PLCbk_<12 chars>_<MMddHHmm>.gxw`.
- The window title has NO `*` when the project is unsaved -> only known when GX asks "save the project?";
  `read_from_plc` then presses Cancel, deletes the copy and asks to save first.
- Online Data Operation dialog: the PLC side (Module Data) loads slowly over serial -> wait ~3 s before selecting,
  otherwise GX says "No target data has been selected". The selection table is an ActiveX VSFlexGrid: tick with
  keys (focus grid, Ctrl+Home, Down 3 = MAIN row, Right n to the Target column, Space); n = 1 for Verify
  (2 grids), 2 for Read (1 grid). With focus in the grid, BM_CLICK on Execute/Close does NOT work -> focus the button + Space.
  Count as success only when the completion/compare text appears.
- Write to PLC dialog: pressing "Parameter+Program" right when the dialog opens is ignored by GX (list not loaded)
  -> Program Size 0 Steps (bug seen in Codex 2026-11-23). `select_param_program`: wait 2 s, BM_CLICK,
  then focus+Space, then tick the grid; count as selected only when Program Size > 0.
  Preview leaves the dialog open (selected); the real write reuses that dialog (`_open_ODO`), does not reopen it.
  The reuse path was tested (without Execute); a real write in the new style has not been run on a PLC yet.
- **The user's PLC (FX3U over RS-232C, probably a compatible board) errors "Error = 04074321h" when reading
  PLC Parameter**; after that error the PLC stays silent for a while. Verify/Read of **Program only** works -> default
  `items="program"`. Verify: result in MDI window "Verify Result [PLC Verify]", exported via Edit >
  Write to CSV File (2423, UTF-16, tab) for reading. **Details (v0.5.2):** the result table is a SysListView32;
  focus + Home, Down i, Enter opens tab "Detail Verify Result[n]"; 2423 on that tab exports CSV
  Line/Step/Verify Source/Step/Verify Destination/Verify Result (Match / Unmatch / Source Only /
  Dest. Only) -> `details[].differences`; Alt+Backspace returns to the list. Tested with GX Simulator2
  (while the simulator runs, Verify goes to the simulator; the tool still blocks while the simulator runs - test scripts must
  `assert gui.simulator_running()` and call `plc_online._open_and_run` directly). Read: asks "Program (MAIN) already exists... overwrite?"
  (Yes - it is a copy), ends with "Read from PLC : Completed". Opening the Verify dialog/changing speed marks the project "modified".
- **Serial speed is NOT stored in the .gxw**: every project open GX resets to 115.2Kbps; this PLC needs
  38.4Kbps (COM3). Set via Transfer Setup (tree Connection Destination > Connection1 + Enter) ->
  send BN_DOUBLECLICKED to the "Serial USB" icon (id 1003) -> "PC side I/F Serial Setting" dialog, combo
  1259 (Home, Down...). `conn.py`; `GXMCP_SERIAL_SPEED` is reapplied after each open; `read_from_plc` keeps the speed.
  Each project open opens Transfer Setup **only once** (`open_project(serial_speed=...)`): read, change,
  verify in the same dialog; if the speed is already right the Serial dialog is not opened (`unchanged`). With the env var set,
  `read_from_plc` does not read the speed first.
- PowerShell 5.1 `Set-Content -Encoding utf8` adds a BOM -> breaks `pyproject.toml`; write files with
  `[IO.File]::WriteAllText(..., UTF8Encoding $false)`.

## State of the user's projects
`%USERPROFILE%\Desktop\Project R1\`
- `01.gxw` - FX3U, Simple project with Labels. Traffic light program v2 (98 steps):
  Red 10s / Green 8s / Yellow 3s (T0 K210), X0 = RUN, Y0/Y1/Y2 = Red/Green/Yellow,
  2-digit countdown LED: D6 = (D2 - T0)/10 (D2 = 109/189/219), `BCD D6 K2Y10`; X0 OFF -> `MOV K0 K2Y10`.
  Tested on GX Simulator2: correct.
- `01_backup_v1_den_giao_thong.gxw` (v1: 10/4/3s), `01_backup_20261122.gxw` (original), `01_saveas_test.gxw` (test junk).
- `%USERPROFILE%\Desktop\PLC Mitsu\DenGiaoThong_FX3U.gxw` - original, do not edit.
- Test copies: `Documents\GXWorks2-MCP\branch_test.gxw`, `branch_test_done.gxw` (traffic light + test Rungs).
  The real PLC currently holds `branch_test_done` (written 2026-11-22). Backup read from the PLC:
  `Documents\GXWorks2-MCP\PLCbk_branch_test__11231238.gxw`.
- `Documents\GXWorks2-MCP\shortkey_test.gxw` - test copy 2026-11-24 (branch_test_done + test Rungs, X40-X60/Y40-Y60).
- `Desktop\PLC Mitsu\LED_6Y_GiaToc_FX3U.gxw` - the user chose to save it 2026-11-24; previous version:
  `LED_6Y_GiaToc_FX3U_bk_11240.gxw`.

## Open work / next ideas
1. Verify/Read with the real PLC **works (Program only), 2026-11-23**: Verify -> "There were 1 parts
   not matched" (Program File MAIN: Mismatch); Read -> `PLCbk_branch_test__11231238.gxw` (85 steps).
   Per-row differences: done in 0.5.2 (tested with the simulator; not yet run with the real PLC).
2. `gx_write_to_plc` still uses Parameter+Program - for this PLC it may also need a Program-only option.
3. Multi-line statements (currently writes 1 line, deletes continuation lines). P/I statements not supported.
4. ~~Faster program reading~~ done in 0.5.1 (CSV). `gx_reload_code` in the server started
   11:39 on 2026-11-23 reported "cannot import name '_need' from gui" (reload works when run alone) -
   Cause (2026-11-24): the running server was the OLD version (tool list still had `gx_save_project`),
   the old `gx_reload_code` body was not reloaded and used the old reload order; the current version reloads fine
   in a new process. Restarting the agent fixes it.
5. Codex on this machine also has another MCP `gxworks-agent` (C:\PLC AI\...) that may conflict - the user has not decided to disable it.
6. Clean up old copies on the Desktop: `Desktop\gxworks2-mcp\`, `gxworks2-mcp.zip`, `gxworks2-mcp-v0.2.0.zip`;
   repackage version 0.5.0.
7. Possibly write a Skill (PLC programming workflow), add a LICENSE if shared publicly.

## When editing code
- Edit in `src\`, then `gx_reload_code` (new tool -> restart the agent).
- Quick tests with Python scripts calling modules directly (`gui`, `layout`, `ladder_edit`, `plc_write`)
  using `.venv\Scripts\python.exe -W ignore`.
- Run tests: `.venv\Scripts\python.exe -m pytest tests -q`; selftest: `python -m gxworks2_mcp --selftest`.
- Repackage: zip the folder (excluding `.venv`, `__pycache__`, `mcp-config-examples`, logs).
