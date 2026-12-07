"""Reproduce the orphan GX Simulator2: stop the simulation while an MX Component bridge is open.
usage: python sim_orphan_test.py reset|noreset|tool"""
import subprocess
import sys
import time

import win32con
import win32gui

from gxworks2_mcp import gui, simdev

mode = sys.argv[1]


def procs():
    return subprocess.run(["powershell", "-NoProfile", "-c",
                           "(Get-Process SimManager,FXSimRun2 -EA SilentlyContinue).ProcessName"],
                          capture_output=True, text=True).stdout.split()


assert "bench_" in gui.status()["main_title"], gui.status()["main_title"]
print("start", gui.sim_start().get("ok"))
print("read", simdev.read(["Y0", "D0"]))
t = time.time()
if mode == "reset":
    simdev.reset()
    r = gui.sim_stop(timeout=40)
elif mode == "tool":
    r = gui.sim_stop(timeout=40)          # after the fix gui.sim_stop closes the bridge itself
else:
    r = gui.sim_stop(timeout=40)
print("stop", r.get("ok"), r.get("error"), round(time.time() - t, 1), "s")
print("mode", gui.status()["mode"], "procs", procs())
simdev.reset()
time.sleep(3)
print("after closing bridge:", procs())
