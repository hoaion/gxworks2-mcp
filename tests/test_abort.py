"""Stopping a running GX tool with Esc / client cancel (abort.py + server worker thread)."""
import asyncio
import threading
import time

import pytest

from gxworks2_mcp import abort


@pytest.fixture(autouse=True)
def no_gx(monkeypatch):
    monkeypatch.setenv(abort.ENV_OFF, "0")                 # no real keyboard hook in tests
    monkeypatch.setattr(abort, "baseline", lambda: set())
    monkeypatch.setattr(abort, "cleanup", lambda base: {"closed": [{"title": "Enter Symbol"}],
                                                        "dialogs_open": []})
    yield
    abort.end()


def test_user_esc_only_real_keydown():
    assert abort.is_user_esc(0x0100, 0x1B, 0)
    assert abort.is_user_esc(0x0104, 0x1B, 0)
    assert not abort.is_user_esc(0x0100, 0x1B, 0x10)       # injected by our own send_keys
    assert not abort.is_user_esc(0x0101, 0x1B, 0)          # key up
    assert not abort.is_user_esc(0x0100, 0x0D, 0)          # Enter


def test_request_without_job_is_ignored():
    assert abort.request("Esc key") is False
    abort.check()                                          # nothing raised


def test_sleep_wakes_up_and_raises_once():
    abort.begin("t")
    threading.Timer(0.1, abort.request, ["Esc key"]).start()
    t0 = time.time()
    with pytest.raises(abort.Aborted):
        abort.time.sleep(5)
    assert time.time() - t0 < 1
    abort.check()                                          # raised once: cleanup can go on
    abort.time.sleep(0.01)
    abort.end()


def test_protect_defers_the_stop():
    abort.begin("t")
    with abort.protect():
        abort.request("Esc key")
        abort.time.sleep(0.01)                             # no raise inside
        abort.check()
    with pytest.raises(abort.Aborted):
        abort.check()                                      # first checkpoint after it
    abort.end()


def test_protect_refuses_to_start_after_stop():
    abort.begin("t")
    abort.request("Esc key")
    ran = []
    with pytest.raises(abort.Aborted):
        with abort.protect():
            ran.append(1)
    assert ran == []
    abort.end()


def test_aborted_not_swallowed_by_except_exception():
    abort.begin("t")
    abort.request("Esc key")
    with pytest.raises(abort.Aborted):
        try:
            abort.check()
        except Exception:
            pass
    abort.end()


def test_other_thread_never_raises():
    abort.begin("t")
    abort.request("Esc key")
    err = []

    def other():
        try:
            abort.check()
        except BaseException as e:
            err.append(e)
    th = threading.Thread(target=other)
    th.start()
    th.join()
    assert err == []
    abort.end()


def test_run_job_reports_stop():
    def tool():
        abort.request("Esc key")
        abort.time.sleep(1)
        return "not reached"
    with pytest.raises(RuntimeError) as ei:
        abort.run_job("gx_enter_ladder", tool, {})
    msg = str(ei.value)
    assert "STOPPED BY THE USER (Esc key)" in msg and "Do NOT retry" in msg
    assert "Enter Symbol" in msg
    assert not abort._st["active"]


def test_run_job_finishes_when_stop_only_inside_protect():
    def tool():
        with abort.protect():
            abort.request("Esc key")
        return {"ok": True}
    assert abort.run_job("gx_edit_rungs", tool, {}) == {"ok": True}


def test_gx_tools_run_in_worker_and_client_cancel_stops(monkeypatch):
    from gxworks2_mcp import gui, server
    tools = server.mcp._tool_manager._tools
    assert tools["gx_status"].is_async and tools["gx_enter_ladder"].is_async
    assert not tools["validate_ladder"].is_async             # offline checks stay plain

    state = {}

    def slow_status():
        state["thread"] = threading.current_thread().name
        for _ in range(100):
            abort.time.sleep(0.05)
        return {"done": True}
    monkeypatch.setattr(gui, "convert_and_save", lambda *a, **k: slow_status())
    monkeypatch.setattr(abort, "NO_HOOK", set())

    async def main():
        task = asyncio.create_task(tools["gx_convert"].run({}))
        await asyncio.sleep(0.3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        t0 = time.time()
        while abort._st["active"] and time.time() - t0 < 3:
            await asyncio.sleep(0.05)
        return time.time() - t0
    waited = asyncio.run(main())
    assert state["thread"].startswith("gx-worker")
    assert waited < 1.5                                    # the worker stopped right away
    assert abort.info()["reason"] == "cancelled by the client"
