"""Register the gxworks2 MCP server with AI agents / MCP clients on this PC.

Usage (from the gxworks2-mcp folder, after install.bat):
  .venv\\Scripts\\python.exe register.py                 interactive: pick from detected clients
  .venv\\Scripts\\python.exe register.py --all-detected  register with every detected client
  .venv\\Scripts\\python.exe register.py --client cursor --client codex
  .venv\\Scripts\\python.exe register.py --list          show clients and whether they are detected
  .venv\\Scripts\\python.exe register.py --print         print config snippets only (change nothing)
  .venv\\Scripts\\python.exe register.py --remove --client cursor

Every file is backed up (<name>.backup-YYYYmmdd-HHMMSS) before it is changed, and only the
"gxworks2" entry is added/replaced; other servers and settings are kept.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

NAME = "gxworks2"
HERE = Path(__file__).resolve().parent
HOME = Path.home()
APPDATA = Path(os.environ.get("APPDATA", HOME / "AppData" / "Roaming"))
LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData" / "Local"))


def python_exe() -> str:
    for p in (HERE / ".venv" / "Scripts" / "python.exe", HERE / ".venv" / "bin" / "python"):
        if p.exists():
            return str(p)
    return sys.executable


EXTRA_ENV: dict[str, str] = {}   # --env KEY=VALUE (wins over defaults and existing values)


def server_entry() -> dict:
    return {
        "command": python_exe(),
        "args": ["-m", "gxworks2_mcp"],
        "env": {
            "GXMCP_WORKDIR": str(HOME / "Documents" / "GXWorks2-MCP"),
            "GXMCP_MX_ENABLE": "0",
            **EXTRA_ENV,
        },
    }


# ---------------------------------------------------------------- client definitions

def _claude_desktop_paths() -> list[Path]:
    out = [APPDATA / "Claude" / "claude_desktop_config.json"]
    out += [Path(d) / "claude_desktop_config.json"
            for d in glob.glob(str(LOCALAPPDATA / "Claude-Data" / "claude_*"))]
    out += [Path(d) / "claude_desktop_config.json"
            for d in glob.glob(str(LOCALAPPDATA / "Packages" / "Claude_*" / "LocalCache" / "Roaming" / "Claude"))]
    return out


CLIENTS = {
    "claude-desktop": {"label": "Claude Desktop", "kind": "json", "key": "mcpServers",
                       "paths": _claude_desktop_paths, "restart": "Quit Claude Desktop from the tray icon and reopen"},
    "claude-code": {"label": "Claude Code (CLI)", "kind": "cli",
                    "detect": lambda: shutil.which("claude") is not None or (HOME / ".claude").exists(),
                    "restart": "Start a new claude session; check with /mcp"},
    "cursor": {"label": "Cursor", "kind": "json", "key": "mcpServers",
               "paths": lambda: [HOME / ".cursor" / "mcp.json"], "restart": "Restart Cursor (Settings > MCP shows a green dot)"},
    "vscode": {"label": "VS Code (Copilot agent mode)", "kind": "json", "key": "servers", "vscode": True,
               "paths": lambda: [APPDATA / "Code" / "User" / "mcp.json"], "restart": "Reload VS Code; run 'MCP: List Servers'"},
    "windsurf": {"label": "Windsurf", "kind": "json", "key": "mcpServers",
                 "paths": lambda: [HOME / ".codeium" / "windsurf" / "mcp_config.json"], "restart": "Restart Windsurf / refresh MCP in Cascade"},
    "gemini-cli": {"label": "Gemini CLI", "kind": "json", "key": "mcpServers",
                   "paths": lambda: [HOME / ".gemini" / "settings.json"], "restart": "Start a new gemini session; check with /mcp"},
    "codex": {"label": "OpenAI Codex (CLI / IDE)", "kind": "toml",
              "paths": lambda: [Path(os.environ.get("CODEX_HOME", HOME / ".codex")) / "config.toml"],
              "restart": "Start a new codex session; check with /mcp"},
}


def _target_paths(cid: str) -> list[Path]:
    c = CLIENTS[cid]
    paths = c["paths"]()
    if cid == "claude-desktop":
        existing = [p for p in paths if p.parent.exists()]
        return existing or paths[:1]
    return paths


def detected(cid: str) -> bool:
    c = CLIENTS[cid]
    if c["kind"] == "cli":
        return c["detect"]()
    return any(p.parent.exists() for p in c["paths"]())


# ---------------------------------------------------------------- writers

def _backup(p: Path) -> Path | None:
    if p.exists():
        b = p.with_name(f"{p.name}.backup-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(p, b)
        return b
    return None


def _json_entry(cid: str) -> dict:
    e = server_entry()
    if CLIENTS[cid].get("vscode"):
        return {"type": "stdio", **e}
    return e


def write_json(cid: str, p: Path, remove: bool = False) -> str:
    key = CLIENTS[cid]["key"]
    data = {}
    if p.exists():
        text = p.read_text(encoding="utf-8-sig").strip()
        if text:
            try:
                data = json.loads(text)
            except json.JSONDecodeError as e:
                return f"SKIPPED {p}: not valid JSON ({e}). Fix it or add the entry by hand (--print)."
    if remove:
        if NAME in data.get(key, {}):
            _backup(p)
            del data[key][NAME]
            p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            return f"removed from {p}"
        return f"not present in {p}"
    p.parent.mkdir(parents=True, exist_ok=True)
    b = _backup(p)
    data.setdefault(key, {})
    old_env = data[key].get(NAME, {}).get("env", {})
    entry = _json_entry(cid)
    # keep the user's own settings (MX station, PLC write, serial speed...); --env wins
    entry["env"] = {**entry["env"], **old_env, **EXTRA_ENV}
    data[key][NAME] = entry
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return f"updated {p}" + (f" (backup {b.name})" if b else " (new file)")


def _toml_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


_MAIN_KEYS = ("command", "args", "startup_timeout_sec", "tool_timeout_sec")


def toml_block(env: dict | None = None, extra_keys: list[str] | None = None,
               extra_tables: str = "") -> str:
    """env: values to write instead of server_entry()'s; extra_keys: other lines of the main
    table kept from the old entry; extra_tables: old sub-tables (tool approvals...) kept as is."""
    e = server_entry()
    if env is not None:
        e["env"] = env
    lines = [f"[mcp_servers.{NAME}]",
             f"command = {_toml_str(e['command'])}",
             "args = [" + ", ".join(_toml_str(a) for a in e["args"]) + "]",
             "startup_timeout_sec = 30",
             "tool_timeout_sec = 120",
             *(extra_keys or []),
             "",
             f"[mcp_servers.{NAME}.env]"]
    lines += [f"{k} = {_toml_str(v)}" for k, v in e["env"].items()]
    out = "\n".join(lines) + "\n"
    if extra_tables.strip():
        out += "\n" + extra_tables.strip() + "\n"
    return out


def _old_toml_entry(text: str) -> tuple[dict, list[str], str]:
    """From an existing config: (env values, other main-table lines, other sub-tables text)."""
    env: dict[str, str] = {}
    keys: list[str] = []
    tables: list[str] = []
    section = None
    for line in text.splitlines():
        st = line.strip()
        if st.startswith("["):
            m = _SECTION_RE.match(st)
            section = (m.group(1) or "") if m else None
            if section and section != ".env":
                tables.append(line)
            continue
        if section is None:
            continue
        if section == ".env":
            if "=" in st and not st.startswith("#"):
                k, v = st.split("=", 1)
                try:
                    import tomllib
                    env[k.strip()] = str(tomllib.loads(f"x = {v.strip()}")["x"])
                except Exception:
                    env[k.strip()] = v.strip().strip('"')
        elif section == "":
            if st and st.split("=", 1)[0].strip() not in _MAIN_KEYS:
                keys.append(line)
        else:
            tables.append(line)
    return env, keys, "\n".join(tables)


_SECTION_RE = re.compile(r"^\[mcp_servers\." + NAME + r"(\.[^\]]+)?\]\s*$")


def _strip_toml_sections(text: str) -> tuple[str, bool]:
    out, skipping, found = [], False, False
    for line in text.splitlines():
        if line.strip().startswith("["):
            skipping = bool(_SECTION_RE.match(line.strip()))
            found = found or skipping
        if not skipping:
            out.append(line)
    return "\n".join(out).rstrip() + "\n", found


def write_toml(p: Path, remove: bool = False) -> str:
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    stripped, found = _strip_toml_sections(text)
    if remove:
        if not found:
            return f"not present in {p}"
        _backup(p)
        p.write_text(stripped, encoding="utf-8")
        return f"removed from {p}"
    p.parent.mkdir(parents=True, exist_ok=True)
    b = _backup(p)
    old_env, keys, tables = _old_toml_entry(text)
    env = {**server_entry()["env"], **old_env, **EXTRA_ENV}   # keep user's values; --env wins
    new = (stripped.rstrip() + "\n\n" if stripped.strip() else "") + toml_block(env, keys, tables)
    p.write_text(new, encoding="utf-8")
    return f"updated {p}" + (f" (backup {b.name})" if b else " (new file)")


def claude_code(remove: bool = False) -> str:
    exe = shutil.which("claude")
    e = server_entry()
    if remove:
        cmd = ["claude", "mcp", "remove", "-s", "user", NAME]
    else:
        # name first: -e takes several values and would swallow the name otherwise
        cmd = ["claude", "mcp", "add", NAME, "-s", "user"]
        for k, v in e["env"].items():
            cmd += ["-e", f"{k}={v}"]
        cmd += ["--", e["command"], *e["args"]]
    if not exe:
        return "claude CLI not on PATH. Run this yourself:\n  " + subprocess.list2cmdline(cmd)
    if not remove:
        subprocess.run([exe, "mcp", "remove", "-s", "user", NAME], capture_output=True, text=True)
    r = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True)
    return ("ok: " if r.returncode == 0 else "FAILED: ") + (r.stdout + r.stderr).strip()


def apply(cid: str, remove: bool = False) -> list[str]:
    c = CLIENTS[cid]
    if c["kind"] == "cli":
        return [claude_code(remove)]
    msgs = []
    for p in _target_paths(cid):
        msgs.append(write_toml(p, remove) if c["kind"] == "toml" else write_json(cid, p, remove))
    return msgs


# ---------------------------------------------------------------- snippets

def snippets() -> str:
    e = server_entry()
    generic = json.dumps({"mcpServers": {NAME: e}}, indent=2)
    vsc = json.dumps({"servers": {NAME: {"type": "stdio", **e}}}, indent=2)
    cc = ["claude", "mcp", "add", NAME, "-s", "user"]
    for k, v in e["env"].items():
        cc += ["-e", f"{k}={v}"]
    cc += ["--", e["command"], *e["args"]]
    return (
        "=== Generic (Claude Desktop, Cursor, Windsurf, Gemini CLI, Cline, LM Studio, ...) ===\n"
        f"{generic}\n\n=== VS Code mcp.json ===\n{vsc}\n\n=== Codex config.toml ===\n{toml_block()}\n"
        f"=== Claude Code ===\n{subprocess.list2cmdline(cc)}\n\n"
        "=== Any other MCP client ===\n"
        f"transport: stdio\ncommand:   {e['command']}\nargs:      {' '.join(e['args'])}\n"
    )


def write_examples() -> Path:
    d = HERE / "mcp-config-examples"
    d.mkdir(exist_ok=True)
    e = server_entry()
    (d / "generic_mcpServers.json").write_text(json.dumps({"mcpServers": {NAME: e}}, indent=2), encoding="utf-8")
    (d / "vscode_mcp.json").write_text(json.dumps({"servers": {NAME: {"type": "stdio", **e}}}, indent=2), encoding="utf-8")
    (d / "codex_config.toml").write_text(toml_block(), encoding="utf-8")
    (d / "ALL_SNIPPETS.txt").write_text(snippets(), encoding="utf-8")
    return d


# ---------------------------------------------------------------- CLI

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Register the gxworks2 MCP server with AI agents.")
    ap.add_argument("--client", action="append", choices=sorted(CLIENTS), help="client to configure (repeatable)")
    ap.add_argument("--all-detected", action="store_true", help="configure every detected client")
    ap.add_argument("--list", action="store_true", help="list clients and detection status")
    ap.add_argument("--print", action="store_true", help="print config snippets, change nothing")
    ap.add_argument("--remove", action="store_true", help="remove the gxworks2 entry instead of adding it")
    ap.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    ap.add_argument("--env", action="append", default=[], metavar="KEY=VALUE",
                    help="environment variable for the server, e.g. GXMCP_PLC_WRITE_ENABLE=1 or "
                         "GXMCP_SERIAL_SPEED=38.4 (repeatable; existing values are kept otherwise)")
    a = ap.parse_args(argv)
    for kv in a.env:
        if "=" not in kv:
            ap.error(f"--env needs KEY=VALUE, got {kv!r}")
        k, v = kv.split("=", 1)
        EXTRA_ENV[k.strip()] = v.strip()

    if a.print:
        print(snippets())
        return 0
    ex = write_examples()
    if a.list:
        for cid, c in CLIENTS.items():
            print(f"  {'[x]' if detected(cid) else '[ ]'} {cid:15} {c['label']}")
        print(f"\nConfig examples written to {ex}")
        return 0

    chosen = list(a.client or [])
    if a.all_detected:
        chosen += [cid for cid in CLIENTS if detected(cid) and cid not in chosen]
    if not chosen:
        det = [cid for cid in CLIENTS if detected(cid)]
        print("MCP clients found on this PC:")
        for i, cid in enumerate(CLIENTS, 1):
            print(f"  {i}. {'[x]' if cid in det else '[ ]'} {CLIENTS[cid]['label']} ({cid})")
        print("\nEnter numbers separated by spaces (Enter = all detected, 0 = none):")
        ans = input("> ").strip()
        if ans == "0":
            print(f"Nothing changed. Ready-made snippets are in {ex}")
            return 0
        if not ans:
            chosen = det
        else:
            ids = list(CLIENTS)
            chosen = [ids[int(x) - 1] for x in ans.split() if x.isdigit() and 0 < int(x) <= len(ids)]
    if not chosen:
        print(f"No client selected. Snippets for manual setup: {ex}")
        return 0
    if not a.yes:
        verb = "REMOVE gxworks2 from" if a.remove else "Register gxworks2 with"
        print(f"{verb}: {', '.join(CLIENTS[c]['label'] for c in chosen)}")
        if input("Continue? (y/n): ").strip().lower() != "y":
            print("Cancelled.")
            return 0
    for cid in chosen:
        print(f"\n[{CLIENTS[cid]['label']}]")
        for m in apply(cid, a.remove):
            print("  " + m)
        print("  -> " + CLIENTS[cid]["restart"])
    print(f"\nServer command: {python_exe()} -m gxworks2_mcp")
    print(f"Snippets for other clients: {ex}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
