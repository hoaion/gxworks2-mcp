"""Diagnose the gxworks2 MCP install: server start-up, GX Works2 reachability, agent configs.
Run: doctor.bat  (writes doctor_report.txt next to this file)"""
import asyncio
import json
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
lines = []


def say(s=""):
    print(s)
    lines.append(s)


say(f"Python: {sys.executable} {sys.version.split()[0]}")
try:
    from gxworks2_mcp import __version__
    say(f"gxworks2-mcp version: {__version__}")
except Exception as e:
    say(f"[!] package not importable: {e}  -> run install.bat")

# 1. MCP handshake exactly like an AI agent does it
async def handshake():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    p = StdioServerParameters(command=sys.executable, args=["-m", "gxworks2_mcp"])
    async with stdio_client(p) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            st = await s.call_tool("gx_status", {})
            return [t.name for t in tools.tools], st.content[0].text if st.content else ""
try:
    tools, st = asyncio.run(asyncio.wait_for(handshake(), 60))
    say(f"[ok] MCP server starts and lists {len(tools)} tools")
    say("     gx_status: " + st.replace("\n", " ")[:300])
except Exception:
    say("[!] MCP handshake failed:\n" + traceback.format_exc())

# 2. Which agents have the server registered
say("")
say("AI agents (x = detected on this PC, R = gxworks2 registered):")
try:
    import register as reg
    def has_entry(c, p):
        try:
            if not p.exists():
                return False
            text = p.read_text(encoding="utf-8-sig")
            if c["kind"] == "toml":
                return f"[mcp_servers.{reg.NAME}]" in text
            return reg.NAME in json.loads(text or "{}").get(c["key"], {})
        except Exception:
            return f'"{reg.NAME}"' in p.read_text(encoding="utf-8-sig", errors="ignore")

    for cid, c in reg.CLIENTS.items():
        regd = "?"
        if c["kind"] in ("json", "toml"):
            regd = "R" if any(has_entry(c, p) for p in c["paths"]()) else "-"
        say(f"  [{'x' if reg.detected(cid) else ' '}] [{regd}] {c['label']}")
    say(f"\nServer command for any other agent: {reg.python_exe()} -m gxworks2_mcp")
except Exception:
    say("[!] could not inspect agent configs:\n" + traceback.format_exc())

(HERE / "doctor_report.txt").write_text("\n".join(lines), encoding="utf-8")
say(f"\nReport saved to {HERE / 'doctor_report.txt'}")
