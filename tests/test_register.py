import importlib
import json
import sys
from pathlib import Path


def load(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "AppData" / "Local"))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import register
    return importlib.reload(register)


def test_json_merge_keeps_other_servers(tmp_path, monkeypatch):
    reg = load(tmp_path, monkeypatch)
    p = tmp_path / ".cursor" / "mcp.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "keep": 1}))
    reg.write_json("cursor", p)
    d = json.loads(p.read_text())
    assert set(d["mcpServers"]) == {"other", "gxworks2"} and d["keep"] == 1
    assert d["mcpServers"]["gxworks2"]["args"] == ["-m", "gxworks2_mcp"]
    reg.write_json("cursor", p, remove=True)
    assert set(json.loads(p.read_text())["mcpServers"]) == {"other"}


def test_vscode_uses_servers_and_type(tmp_path, monkeypatch):
    reg = load(tmp_path, monkeypatch)
    p = tmp_path / "mcp.json"
    reg.write_json("vscode", p)
    d = json.loads(p.read_text())
    assert d["servers"]["gxworks2"]["type"] == "stdio"


def test_toml_replace_and_remove(tmp_path, monkeypatch):
    import tomllib
    reg = load(tmp_path, monkeypatch)
    p = tmp_path / "config.toml"
    p.write_text('model = "m"\n\n[mcp_servers.other]\ncommand = "x"\n')
    reg.write_toml(p)
    reg.write_toml(p)  # idempotent: no duplicate tables
    d = tomllib.loads(p.read_text())
    assert set(d["mcp_servers"]) == {"other", "gxworks2"} and d["model"] == "m"
    assert d["mcp_servers"]["gxworks2"]["env"]["GXMCP_MX_ENABLE"] == "0"
    reg.write_toml(p, remove=True)
    assert set(tomllib.loads(p.read_text())["mcp_servers"]) == {"other"}


def test_invalid_json_is_not_overwritten(tmp_path, monkeypatch):
    reg = load(tmp_path, monkeypatch)
    p = tmp_path / "settings.json"
    p.write_text("{ broken")
    msg = reg.write_json("gemini-cli", p)
    assert msg.startswith("SKIPPED") and p.read_text() == "{ broken"
