"""Safety gates of gx_write_to_plc (no GX Works2 needed: every case stops before any GUI action)."""
import pytest

from gxworks2_mcp import gui, plc_write


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("GXMCP_PLC_WRITE_ENABLE", raising=False)
    out = plc_write.write_to_plc(preview=False, confirm_project="x")
    assert out["ok"] is False and "disabled" in out["error"]


def test_online_command_not_in_general_whitelist():
    assert 1043 not in gui.ALLOWED_COMMANDS
    for online in (1043, 1044, 1045, 1204):     # write / verify / read / remote operation
        with pytest.raises(gui.GuiError):
            gui._command(object(), online)


def test_online_command_needs_token_and_env(monkeypatch):
    monkeypatch.setenv("GXMCP_PLC_WRITE_ENABLE", "1")
    with pytest.raises(gui.GuiError):
        gui._post_online_command(object(), 1043)               # no token
    with pytest.raises(gui.GuiError):
        gui._post_online_command(object(), 1204, _token=gui._ONLINE_TOKEN)   # remote op: never
    monkeypatch.delenv("GXMCP_PLC_WRITE_ENABLE")
    with pytest.raises(gui.GuiError):
        gui._post_online_command(object(), 1043, _token=gui._ONLINE_TOKEN)   # env off


def test_project_name_from_title():
    t = r"MELSOFT Series GX Works2 C:\x\DenGiaoThong_FX3U.gxw - [[PRG]Write MAIN 30 Step]"
    assert plc_write._project_name(t) == "DenGiaoThong_FX3U"
