"""Keys must never be typed into another program (Esc in Claude/Codex stops the agent)."""
import pytest

from gxworks2_mcp import gui


class _App:
    process = 4242


class _Main:
    handle = 1


def test_refuses_when_gx_cannot_be_brought_front(monkeypatch):
    monkeypatch.setattr(gui, "_connect", lambda: (_App(), _Main()))
    monkeypatch.setattr(gui, "_fg_pid", lambda: 999)            # another program stays in front
    monkeypatch.setattr(gui, "_force_foreground", lambda h: None)
    monkeypatch.setattr(gui.time, "sleep", lambda s: None)

    class _U:
        def GetLastActivePopup(self, h): return h
        def IsWindowVisible(self, h): return True
        def IsWindowEnabled(self, h): return True
    monkeypatch.setattr(gui, "_user32", lambda: _U())
    monkeypatch.setattr(_App, "window", lambda self, handle: type("W", (), {"set_focus": lambda s: None})(),
                        raising=False)
    sent = []
    import pywinauto.keyboard as kb
    monkeypatch.setattr(kb, "send_keys", lambda *a, **k: sent.append(a))
    with pytest.raises(gui.GuiError):
        gui._imports()[2]("{ESC}")
    assert sent == []


def test_types_when_gx_in_front(monkeypatch):
    monkeypatch.setattr(gui, "_connect", lambda: (_App(), _Main()))
    monkeypatch.setattr(gui, "_fg_pid", lambda: 4242)
    sent = []
    import pywinauto.keyboard as kb
    monkeypatch.setattr(kb, "send_keys", lambda *a, **k: sent.append(a))
    gui._imports()[2]("{ESC}")
    assert sent == [("{ESC}",)]
