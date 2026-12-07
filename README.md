# gxworks2-mcp

An MCP server that lets AI agents program **Mitsubishi MELSEC PLCs in GX Works2** directly -
validate ladder/ST, type it into the editor, convert, save `.gxw` projects and test on
**GX Simulator2** - without screen-scraping "computer use".

Works with any MCP client that can run a local (stdio) server: Claude Desktop, Claude Code,
Cursor, VS Code (Copilot agent mode), Windsurf, Gemini CLI, OpenAI Codex, Cline, LM Studio, ...

> **Offline by default.** The only tool that touches a real PLC is `gx_write_to_plc`, which stays
> disabled until you enable it yourself (see "Writing to a real PLC"). Nothing monitors a real PLC.

Vietnamese guide: [README_VI.md](README_VI.md)

---

## Requirements

| | |
|---|---|
| OS | Windows 10/11 (the PC where GX Works2 is installed) |
| GX Works2 | English UI recommended (tested with an FX3U Simple project, with and without labels) |
| Python | 3.10+ 64-bit, "Add python.exe to PATH" ticked |
| Optional | MX Component (V5 for 64-bit Python) for `mx_*` tools |

## Install (3 steps)

1. Unzip to a **permanent** folder, e.g. `C:\Tools\gxworks2-mcp`.
2. Double-click **`install.bat`**. It creates `.venv`, installs the package, runs a self-test and
   then asks which AI agents to register the server with (it detects the ones on this PC).
3. Restart the agent(s). Ask the agent: *"call gx_status"*.

Re-run `register.bat` any time to add another agent. `doctor.bat` checks everything and writes
`doctor_report.txt`. `uninstall.bat` removes the entry from all agents (configs are backed up).

### Supported agents (automatic registration)

| Agent | Config written | Key |
|---|---|---|
| Claude Desktop | `%APPDATA%\Claude\` and Store/`Claude-Data` variants `claude_desktop_config.json` | `mcpServers` |
| Claude Code | `claude mcp add gxworks2 -s user -- ...` | - |
| Cursor | `%USERPROFILE%\.cursor\mcp.json` | `mcpServers` |
| VS Code | `%APPDATA%\Code\User\mcp.json` | `servers` (`type: stdio`) |
| Windsurf | `%USERPROFILE%\.codeium\windsurf\mcp_config.json` | `mcpServers` |
| Gemini CLI | `%USERPROFILE%\.gemini\settings.json` | `mcpServers` |
| OpenAI Codex | `%USERPROFILE%\.codex\config.toml` | `[mcp_servers.gxworks2]` |

### Any other MCP client

After `install.bat`, ready-to-paste configs with your real paths are in `mcp-config-examples\`
(`ALL_SNIPPETS.txt`). The server is always:

```
transport: stdio
command:   <install folder>\.venv\Scripts\python.exe
args:      -m gxworks2_mcp
```

```json
{
  "mcpServers": {
    "gxworks2": {
      "command": "C:\\Tools\\gxworks2-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "gxworks2_mcp"],
      "env": { "GXMCP_WORKDIR": "C:\\Users\\<you>\\Documents\\GXWorks2-MCP" }
    }
  }
}
```

---

## Tools

| Group | Tool | What it does |
|---|---|---|
| Checks (no GX Works2) | `validate_ladder` | Syntax, operand counts, device ranges (octal X/Y on FX), LD/ANB/ORB/MPS balance, double coils |
| | `validate_st`, `list_cpu_profiles` | ST structure check; device ranges per CPU (FX3U, FX3G, Q, L, custom) |
| State | `gx_status`, `gx_screenshot`, `gx_dialogs`, `gx_dismiss_dialog` | Title/steps/mode/simulation, picture of the GX Works2 window, dialog handling |
| Project | `gx_new_project`, `gx_open_project`, `gx_save_as` | Create a new empty project (Project > New, CPU from `cpu`), open `.gxw` (starts GX Works2), save as - never discards or overwrites without being told (`save_current` / `discard_current` after asking). Saving is automatic: every editing tool saves (Ctrl+S) after a successful edit (`save=False` to skip) |
| Editing | `gx_enter_ladder` (`position=end/start/cursor`, `dry_run`, `save`), `gx_paste_st`, `gx_convert`, `gx_clear_program`, `gx_move_cursor`, `gx_send_keys` | Add mnemonic rungs **including branches** (OR/ANB/ORB/MPS/MRD/MPP, several outputs) at the end/start through CSV import - no keys typed, GX may stay in the background, ~3-4 s, checked and saved (`method="draw"` / `position="cursor"` types the ladder cell by cell), paste ST, compile (F4) + save, clear program, whitelisted editing keys |
| Existing ladder | `gx_read_program`, `gx_edit_rungs`, `gx_goto`, `gx_replace_rung`, `gx_insert_rung`, `gx_delete_rung` | Read the program as instruction list per rung (with steps); jump to step/rung; replace / insert / delete rungs through GX Works2's "Edit List of Ladder Block" (converted at once, branches included) |
| Devices | `gx_find_device`, `gx_replace_device`, `gx_cross_reference` | Where a device is used (contact/coil/operand, K2Y010 ranges), rename a device everywhere (dry run first), double coils / coils never read / contacts never driven |
| Documentation | `gx_set_device_comments`, `gx_read_device_comments`, `gx_set_statements_notes`, `gx_set_statement`, `gx_set_note`, `gx_read_statements_notes` | Device comments straight into the project (Unicode kept; neighbouring devices like M0..M5 share one search, comments already right are skipped); many statements (several lines allowed) + notes in one CSV import, no keys (~2.6 s; `method="dialog"` = old Batch Edit dialog); line statements per rung and notes per output (ANSI: diacritics removed); list all statements/notes |
| Simulation values | `gx_sim_read`, `gx_sim_write`, `gx_sim_watch`, `gx_sim_test` | Read/write bits, words (`D0`, `D0:32`, `K2Y0`) and timers/counters in GX Simulator2 via MX Component (one snapshot per read); watch devices over time (ON/OFF ms, period, switching together); run a set/wait/expect/watch scenario with pass/fail report. Note: GX Simulator2 runs FX programs with a ~100 ms scan, so times below ~200 ms are approximate there |
| Real PLC, read-only (opt-in) | `gx_verify_with_plc`, `gx_read_from_plc` | Verify project vs PLC (result list via the Verify Result CSV); back up the PLC program into a new .gxw (the open project is never overwritten). `items="program"` (default) or `"parameter+program"` |
| Connection | `gx_connection` | Show COM port / serial speed / PLC mode, or set the serial speed (project setting only) |
| Simulation | `gx_sim_start`, `gx_sim_set_bits`, `gx_sim_stop` | GX Simulator2 only; device changes refused unless the simulator runs |
| Files | `read_table_file`, `learn_comment_template`, `make_comment_csv`, `save_text_file` | I/O lists from Excel/CSV, device-comment CSV import files |
| Optional | `mx_read_devices`, `mx_write_devices` | MX Component, simulator stations only, off by default |
| Real PLC (opt-in) | `gx_write_to_plc` | Online > Write to PLC (Parameter + Program). Off unless `GXMCP_PLC_WRITE_ENABLE=1`; `preview=True` by default writes nothing |
| Maintenance | `gx_reload_code` | Reload code after an update without restarting the agent |

The server also sends the agent a workflow/safety guide (MCP `instructions`), so any agent
learns the recommended order: status -> validate -> backup -> enter -> convert -> save -> simulate.

### Stopping a running tool (Esc)
Every GX tool runs in a worker thread of the server (one at a time). While one runs, **press Esc
on the keyboard** (in any window) - or stop/cancel the agent - and the tool stops at its next safe
point, usually within 0.1 s: it types nothing more, cancels the editing box it had open (Edit
List, Statement/Note Batch Edit, Enter Symbol...), does **not** save, and tells the agent to stop and
ask you. Keys typed by the server itself are injected and are not mistaken for yours. Steps that
must not be cut half-way (CSV import + check + restore, save, PLC transfer, project open,
simulator start/stop) finish first. `GXMCP_ESC_STOP=0` turns the Esc key off (cancel still works).

## Writing to a real PLC (opt-in)

`gx_write_to_plc` is disabled until **you** add `"GXMCP_PLC_WRITE_ENABLE": "1"` to the server's
`env` in your agent's MCP config and restart the agent. Then:

1. `gx_write_to_plc()` (preview) opens Online > Write to PLC, selects Parameter + Program, shows
   the connection/target texts and leaves the dialog open with that selection - nothing is
   written. If the user declines, close it with `gx_dismiss_dialog("Close")`.
2. `gx_write_to_plc(preview=False, confirm_project="<file name>")` writes, reusing the open
   dialog (no second open). The name must match the open project.
3. If the PLC is in RUN, GX Works2 asks for a remote STOP (the machine stops). It is answered
   **No** unless `allow_remote_stop=True`; likewise remote RUN afterwards needs `allow_remote_run=True`.
   Unknown questions are left open and returned.

The write target is whatever GX Works2's Connection Destination says; the tool refuses while
GX Simulator2 runs. Make sure the machine is safe before allowing STOP/RUN.

## Known limits

- Branched rungs are laid out on the ladder grid and drawn cell by cell (contacts, lines with
  Ctrl+Right / Ctrl+Down, coils; `GXMCP_LINE_DIALOG=1` switches back to the slower F9 /
  Shift+F9 input boxes). A rung may be at most 11 contacts wide;
  `gx_enter_ladder(dry_run=True)` shows a text picture of each rung before anything is typed.
- `gx_sim_read/write/test` need MX Component (V4, 32-bit) installed; they run it in 32-bit
  PowerShell with the connection type fixed to GX Simulator2, so they can never reach a real PLC.
- Statements and notes are stored as ANSI text; Vietnamese diacritics are removed automatically
  (device comments keep Unicode).
- Reading a program is one Edit > Write to CSV File export: about 1-2 s for any size (200 rungs
  in 1.5 s), with line statements and notes; the result is cached until the window title (step
  count) changes. Editing needs GX Works2 1.5xx or later (Edit > Easy Edit > Edit List for Ladder
  Block), about 2-3 s per rung; only the rows that change are typed. `gx_delete_rung` uses NOP
  Batch Delete, which also removes any other NOP in the program (reported); delete several rungs
  in one call with `more=[{"step":..,"expect_first":..}]` (one NOP Batch Delete, ~2 s per rung).
- **Many changes at once: `gx_edit_rungs(edits=[...])`** (replace / insert / delete / append in one
  call). The program is exported to CSV, edited in Python and read back with Edit > Read from CSV
  File, then exported again and compared; on a mismatch the original program is read back in.
  30 edits on a 200-rung program: 3.2 s. Unchanged rungs keep statements and notes.
- Menu commands (Open, Save, Save As, Start/Stop Simulation, Modify Value, Jump, Edit List,
  Next Ladder Block, NOP Batch Delete) are sent by their GX Works2 command ID, never by clicking
  the menu bar; only these IDs are allowed
  (GX Works2 1.x, IDs from `GD2_RC_1252.dll`). The only online command, Write to PLC (1043),
  is reachable solely through the opt-in `gx_write_to_plc`; Read/Verify/Remote operation cannot be sent.
- Ladder typing uses the English instruction input; other UI languages may need adjustments in `gui.py`.
- Run GX Works2 and the agent at the same privilege level (both normal or both "as administrator").
- Don't use mouse/keyboard while the agent is typing into GX Works2.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `GXMCP_WORKDIR` | `Documents\GXWorks2-MCP` | Where generated files go |
| `GXMCP_PLC_WRITE_ENABLE` | `0` | `1` = allow `gx_write_to_plc` to write to a real PLC (also allows read/verify) |
| `GXMCP_PLC_READ_ENABLE` | `0` | `1` = allow `gx_verify_with_plc` / `gx_read_from_plc` only |
| `GXMCP_SERIAL_SPEED` | - | e.g. `38.4`: re-applied after every project open (GX Works2 resets the serial speed on open; it is not kept in the .gxw) |
| `GXMCP_SIM_CPU_CODE` | - | MX Component CPU code for `gx_sim_*` when the CPU is not FX3U/FX3G/Q03UDE/L26 (see `ACT\Include\ActDefine.h`) |
| `GXMCP_TITLE_RE` | `.*GX Works2.*` | Window title regex |
| `GXMCP_ESC_STOP` | `1` | `0` = the Esc key does not stop a running tool |
| `GXMCP_PROFILE_FILE` | - | JSON overriding device ranges (see `profiles.example.json`) |
| `GXMCP_MX_ENABLE` / `GXMCP_MX_STATION` / `GXMCP_MX_ALLOW_WRITE` | `0` / - / `0` | MX Component tools |

## Troubleshooting

| Symptom | Fix |
|---|---|
| Agent shows no gxworks2 tools | Fully quit and restart the agent; run `doctor.bat`; check the agent's MCP log |
| "GX Works2 window not found" | Open GX Works2 (or use `gx_open_project`) |
| Keys go nowhere / wrong place | Same privilege level for GX Works2 and the agent; don't touch mouse/keyboard meanwhile |
| Moved the folder | Run `install.bat` again (paths are absolute) |

## License

MIT - see [LICENSE](LICENSE).
