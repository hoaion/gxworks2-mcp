"""Scenario 2: another process (like another agent session) holds an MX bridge while we stop.
Scenario 3 (arg 'orphan'): make an orphan with the OLD stop (no bridge close, no recovery), then
check that the new sim_start recovers from it.
The foreign bridge process then reads again to check it reconnects to the new simulator."""
import subprocess
import sys
import time

from gxworks2_mcp import gui

PY = sys.executable
HOLD = ("import time,sys; from gxworks2_mcp import simdev; print(simdev.read(['Y0']), flush=True); "
        "sys.stdin.readline(); "
        "print('foreign read again:', simdev.read(['Y0', 'D0']), flush=True)")


def procs():
    return subprocess.run(["powershell", "-NoProfile", "-c",
                           "(Get-Process SimManager,FXSimRun2 -EA SilentlyContinue).ProcessName"],
                          capture_output=True, text=True).stdout.split()


assert "bench_" in gui.status()["main_title"], gui.status()["main_title"]
print("start", gui.sim_start().get("ok"))
f = subprocess.Popen([PY, "-W", "ignore", "-c", HOLD], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     text=True)
print("foreign:", f.stdout.readline().strip())
t = time.time()
if sys.argv[1:] == ["orphan"]:
    app, main = gui._connect()
    gui._command(main, gui.CMD_SIM_START_STOP)          # old behaviour: plain toggle
    time.sleep(8)
    print("after plain stop: mode", gui.status()["mode"], "procs", procs(), "(orphan)")
    t = time.time()
    r = gui.sim_start()
    print("new sim_start:", r.get("ok"), "leftover closed:", r.get("closed_leftover_simulator"),
          round(time.time() - t, 1), "s", "mode", gui.status()["mode"])
    f.stdin.write("\n"); f.stdin.flush()
    print(f.stdout.readline().strip())
    r = gui.sim_stop()
    print("stop:", r.get("ok"), r.get("note"), "procs", procs())
else:
    r = gui.sim_stop()
    print("stop:", r.get("ok"), r.get("closed_leftover_simulator"), r.get("note"),
          round(time.time() - t, 1), "s", "mode", gui.status()["mode"], "procs", procs())
    print("restart", gui.sim_start().get("ok"))
    f.stdin.write("\n"); f.stdin.flush()
    print(f.stdout.readline().strip())
    r = gui.sim_stop()
    print("stop2:", r.get("ok"), r.get("closed_leftover_simulator"), "procs", procs())
f.stdin.close()
f.wait(10)
