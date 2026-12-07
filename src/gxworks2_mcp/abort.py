"""Stopping a running GX Works2 tool: the Esc key or the MCP client's cancel.

While a GX tool runs (server.py runs each one in a worker thread, one at a time) a low-level
keyboard hook watches for the user pressing Esc. Keys this server types itself are *injected*
(SendInput) and carry LLKHF_INJECTED, so only a real key press stops the work. The client's
"cancel" (Esc in Claude / Codex while the tool runs) does the same.

A stop request is honoured at the next *checkpoint*: every key sequence (gui._guarded_send_keys)
and every wait (`time.sleep` in the GX modules is this module's `time.sleep`, which also wakes up
at once on a stop). Sections that must not be cut half-way (CSV import + check + restore, saving,
PLC transfers, opening projects, the simulator start/stop) run inside `protect()`: the stop then
happens at the first checkpoint after them.

`Aborted` derives from BaseException so the many `except Exception:` blocks of the GUI code do not
swallow it; it is raised once per job (cleanup code in `finally` blocks keeps working afterwards).
"""
from __future__ import annotations

import os
import threading
import time as _time


class Aborted(BaseException):
    """The user stopped the running tool (Esc key or client cancel)."""


_ev = threading.Event()
_lock = threading.Lock()
_st: dict = {"active": False, "job": None, "reason": None, "raised": False, "protect": 0,
             "thread": None, "t0": 0.0, "at": None, "hook": None}

VK_ESCAPE = 0x1B
ENV_OFF = "GXMCP_ESC_STOP"          # "0" disables the Esc hook (the client's cancel still works)


# ------------------------------------------------------------------ job state

def begin(job: str) -> None:
    with _lock:
        _ev.clear()
        _st.update(active=True, job=job, reason=None, raised=False, protect=0,
                   thread=threading.get_ident(), t0=_time.time(), at=None, deferred=False)
    if os.environ.get(ENV_OFF, "1") != "0":
        _start_hook()


def end() -> None:
    _stop_hook()
    with _lock:
        _st.update(active=False, protect=0)


def request(reason: str) -> bool:
    """Ask the running job to stop. False when no job is running."""
    with _lock:
        if not _st["active"] or _ev.is_set():
            return False
        _st["reason"] = reason
        _st["deferred"] = bool(_st["protect"])
        _st["at"] = round(_time.time() - _st["t0"], 1)
        _ev.set()
    return True


def requested() -> bool:
    return _ev.is_set()


def info() -> dict:
    return {"job": _st["job"], "reason": _st["reason"], "after_seconds": _st["at"],
            "deferred": bool(_st.get("deferred"))}


def check() -> None:
    """Raise Aborted when a stop was requested (once, only in the job's thread, not in protect())."""
    if not _ev.is_set() or _st["raised"] or _st["protect"] or not _st["active"]:
        return
    if threading.get_ident() != _st["thread"]:
        return
    _st["raised"] = True
    raise Aborted(_st["reason"] or "stopped")


def sleep(seconds: float) -> None:
    """time.sleep that returns early (and raises Aborted) when a stop is requested."""
    check()
    if seconds <= 0:
        return
    if _st["raised"] or _st["protect"] or not _st["active"]:
        _time.sleep(seconds)
        return
    if _ev.wait(seconds):
        check()


class protect:
    """A section that must finish once started (stop requests wait until it is done)."""

    def __enter__(self):
        check()                                     # a stop that came before: do not start it
        _st["protect"] += 1
        return self

    def __exit__(self, *exc):
        _st["protect"] = max(0, _st["protect"] - 1)
        return False


def protected(fn):
    """Decorator: the whole function runs inside protect()."""
    import functools

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with protect():
            return fn(*args, **kwargs)
    return wrapper


class _TimeShim:
    """`from .abort import time`: the time module with an interruptible sleep()."""

    def __getattr__(self, name):
        return getattr(_time, name)

    @staticmethod
    def sleep(seconds: float) -> None:
        sleep(seconds)


time = _TimeShim()


# ------------------------------------------------------------------ the Esc key (low-level hook)

_WM_KEYDOWN, _WM_SYSKEYDOWN, _WM_QUIT = 0x0100, 0x0104, 0x0012
_LLKHF_INJECTED = 0x10


def is_user_esc(wparam: int, vk: int, flags: int) -> bool:
    """A real (not injected) Esc key-down."""
    return wparam in (_WM_KEYDOWN, _WM_SYSKEYDOWN) and vk == VK_ESCAPE and not flags & _LLKHF_INJECTED


def _hook_thread(ready: threading.Event, box: dict) -> None:
    try:
        import ctypes
        from ctypes import wintypes as W
        u = ctypes.WinDLL("user32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        LRESULT = ctypes.c_ssize_t

        class KBD(ctypes.Structure):
            _fields_ = [("vkCode", W.DWORD), ("scanCode", W.DWORD), ("flags", W.DWORD),
                        ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        PROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, W.WPARAM, W.LPARAM)
        u.SetWindowsHookExW.argtypes = [ctypes.c_int, PROC, W.HINSTANCE, W.DWORD]
        u.SetWindowsHookExW.restype = W.HHOOK
        u.CallNextHookEx.argtypes = [W.HHOOK, ctypes.c_int, W.WPARAM, W.LPARAM]
        u.CallNextHookEx.restype = LRESULT
        u.UnhookWindowsHookEx.argtypes = [W.HHOOK]
        u.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
        k.GetModuleHandleW.argtypes = [W.LPCWSTR]
        k.GetModuleHandleW.restype = W.HMODULE

        @PROC
        def proc(code, wparam, lparam):
            try:
                if code == 0:
                    kb = ctypes.cast(lparam, ctypes.POINTER(KBD)).contents
                    if is_user_esc(wparam, kb.vkCode, kb.flags):
                        request("Esc key")
            except Exception:
                pass
            return u.CallNextHookEx(None, code, wparam, lparam)

        h = u.SetWindowsHookExW(13, proc, k.GetModuleHandleW(None), 0)     # WH_KEYBOARD_LL
        box["tid"] = k.GetCurrentThreadId()
        box["ok"] = bool(h)
        ready.set()
        if not h:
            return
        msg = W.MSG()
        try:
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            u.UnhookWindowsHookEx(h)
            box["proc"] = proc                      # keep the callback alive until unhooked
    except Exception as e:                          # pragma: no cover - Windows only
        box["error"] = str(e)
        ready.set()


def _start_hook() -> None:
    if _st.get("hook"):
        return
    ready, box = threading.Event(), {}
    t = threading.Thread(target=_hook_thread, args=(ready, box), name="gx-esc-hook", daemon=True)
    t.start()
    ready.wait(2)
    _st["hook"] = (t, box)


def _stop_hook() -> None:
    hk = _st.get("hook")
    _st["hook"] = None
    if not hk:
        return
    t, box = hk
    tid = box.get("tid")
    if tid:
        try:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(tid, _WM_QUIT, 0, 0)
        except Exception:
            pass
        t.join(1)


def hook_active() -> bool:
    hk = _st.get("hook")
    return bool(hk and hk[1].get("ok"))


# ------------------------------------------------------------------ the job wrapper (worker thread)

# tools that only read state: no Esc hook needed (they take < 1 s)
NO_HOOK = {"gx_status", "gx_dialogs", "gx_screenshot", "gx_reload_code"}

STOP_TEXT = ("STOPPED BY THE USER ({reason}) after {secs} s in {job}. Do NOT retry or continue on "
             "your own: tell the user what was stopped and ask what to do next. ")


def run_job(name: str, fn, kwargs: dict):
    """Run one tool call in the worker thread with Esc / cancel support."""
    if name in NO_HOOK:
        return fn(**kwargs)
    begin(name)
    base = baseline()
    try:
        return fn(**kwargs)
    except Aborted:
        st = info()
        clean = cleanup(base)
        msg = STOP_TEXT.format(reason=st["reason"], secs=st["after_seconds"], job=name)
        if st["deferred"]:
            msg += ("The stop came during a step that must not be cut half-way (CSV import + check, "
                    "save, PLC transfer, open, simulator); that step was finished first, then the "
                    "call stopped. ")
        msg += ("Later steps were not done and the project was NOT saved by this call "
                "(unsaved / unconverted changes may be in GX Works2: check with gx_status / "
                "gx_screenshot). ")
        if clean.get("closed"):
            msg += f"Closed: {', '.join(c['title'] for c in clean['closed'])}. "
        if clean.get("dialogs_open"):
            msg += f"Still open: {[d.get('title') for d in clean['dialogs_open']]}."
        raise RuntimeError(msg) from None
    finally:
        end()


# ------------------------------------------------------------------ after a stop

# Input / editing boxes this server opens and that are safe to cancel (nothing is kept).
# Questions (save? discard? overwrite? STOP/RUN?) are never answered here.
CANCEL_TITLES = ("Edit List of Ladder Block", "Statement/Note Batch Edit", "Enter Symbol",
                 "Ladder Input", "Enter List", "Write to CSV File", "Find Device", "Replace Device")


def baseline() -> set:
    try:
        from . import gui
        app, _ = gui._connect()
        return gui._handles(app)
    except BaseException:
        return set()


def cleanup(base: set) -> dict:
    """Cancel the editing boxes the stopped job left open; report anything else still open."""
    closed, left = [], []
    try:
        from . import gui
        from . import ladder_edit as L
        app, main = gui._connect()
        for w in gui._windows_of(app):
            if w.handle == main.handle:
                continue
            try:
                title = (w.window_text() or "").strip().rstrip(" *")
            except Exception:
                continue
            if any(title.startswith(t) for t in CANCEL_TITLES) and (w.handle not in base
                                                                   or title.startswith("Enter")):
                ok = False
                try:
                    ok = L._press(w, "cancel", timeout=1.5)
                except Exception:
                    pass
                if not ok:
                    try:
                        ok = gui._close_window(w)
                    except Exception:
                        pass
                closed.append({"title": title, "closed": bool(ok)})
        left = gui.dialogs()
    except BaseException as e:
        return {"closed": closed, "error": str(e)}
    return {"closed": closed, "dialogs_open": left}
