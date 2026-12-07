"""Whole-workflow benchmark of one gxworks2-mcp version (everything except writing to a real PLC).

Run with the version to test first on PYTHONPATH:
    set PYTHONPATH=<version>\\src && python -W ignore benchmark.py <tag>
Each timed step calls the same module functions the MCP tool of that version calls.
Works on a fresh copy of bench_base.gxw (empty FX3U program): Documents\\GXWorks2-MCP\\bench_<tag>.gxw
"""
import inspect
import json
import os
import re
import shutil
import sys
import time
import traceback
from pathlib import Path

import gxworks2_mcp
from gxworks2_mcp import devices, docs_edit, gui, layout, mnemonic, simdev
from gxworks2_mcp import ladder_edit as L

TAG = sys.argv[1]
HERE = Path(__file__).parent
D = Path.home() / "Documents" / "GXWorks2-MCP"
PROJ = D / f"bench_{TAG}.gxw"
PROF = devices.get_profile("FX3U")
program = (HERE / "bench_program.txt").read_text(encoding="utf-8")
docs = json.loads((HERE / "bench_docs.json").read_text(encoding="utf-8"))
simtest = json.loads((HERE / "bench_simtest.json").read_text(encoding="utf-8"))

result = {"tag": TAG, "module": gxworks2_mcp.__file__, "project": str(PROJ), "steps": [],
          "started": time.strftime("%Y-%m-%d %H:%M:%S")}
out_file = HERE / f"result_{TAG}.json"


def dump():
    out_file.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def timed(name, fn, *a, **kw):
    print(f"[{time.strftime('%H:%M:%S')}] {name} ...", flush=True)
    t = time.perf_counter()
    try:
        r = fn(*a, **kw)
        err = None
    except Exception as e:
        r, err = None, f"{type(e).__name__}: {e}\n{traceback.format_exc()}"
    sec = round(time.perf_counter() - t, 2)
    ok = err is None and not (isinstance(r, dict) and r.get("ok") is False)
    short = json.dumps(r, ensure_ascii=False, default=str)
    result["steps"].append({"step": name, "seconds": sec, "ok": ok, "error": err,
                            "result": short if len(short) < 4000 else short[:4000] + "..."})
    dump()
    print(f"    {sec} s ok={ok} {err or short[:300]}", flush=True)
    if not ok:
        raise SystemExit(f"step {name} failed")
    return r


_DEV = re.compile(r"^([A-Z]+?)0*(\d+)$")


def canon(ins: str) -> str:
    parts = ins.upper().split()
    out = [parts[0]]
    for tok in parts[1:]:
        m = _DEV.match(tok)
        out.append(f"{m.group(1)}{m.group(2)}" if m and m.group(1) not in ("K", "H") else tok)
    return " ".join(out)


def flat(prog):
    rows = []
    for r in prog["rungs"]:
        for s, i in zip(r["steps"], r["instructions"]):
            rows.append((s, canon(i)))
    return rows


# ------------------------------------------------------------------ setup (not timed)
want = [canon(l) for l in program.strip().splitlines()]

if gui.simulator_running():
    print("sim_stop (setup)", gui.sim_stop())
if gui._title_has_file(gui.status()["main_title"], PROJ.stem):
    # our own scratch copy is open (maybe with unconverted rungs of a failed run): leave it
    # for the base project without saving, so the copy below can replace the file
    print("leave scratch", gui.open_project(str(D / "bench_base.gxw"), discard_current=True).get("ok"))
shutil.copy2(D / "bench_base.gxw", PROJ)
result["calls"] = 0

# ------------------------------------------------------------------ timed workflow
t_all = time.perf_counter()

r = timed("1 gx_open_project", gui.open_project, str(PROJ))
title = gui.status()["main_title"]
assert gui._title_has_file(title, PROJ.stem), title

timed("2 validate_ladder", lambda: (mnemonic.validate(program, PROF).summary(),
                                    layout.plan(program, PROF)["ok"]))

CHUNK = int(os.environ.get("BENCH_CHUNK", "0"))
if not CHUNK:
    r = timed("3 gx_enter_ladder (330 rungs)", layout.enter_program, program, PROF, position="end")
    if r.get("ok") and r.get("saved") is False:
        print("WARNING: not saved", r)
else:
    # v0.5.3 draws every rung and converts once at the end; GX refuses more than ~36
    # unconverted rungs ("Over the edit range."), so an agent has to send several calls
    all_rungs = json.loads((HERE / "bench_rungs.json").read_text(encoding="utf-8"))
    for k in range(0, len(all_rungs), CHUNK):
        part = "\n".join("\n".join(rr) for rr in all_rungs[k:k + CHUNK])
        n = len(all_rungs[k:k + CHUNK])
        r = timed(f"3.{k // CHUNK + 1:02d} gx_enter_ladder (rungs {k + 1}-{k + n})",
                  layout.enter_program, part, PROF, position="end")
        if r.get("saved") is False:
            print("WARNING: not saved", r)

prog = timed("4 gx_read_program", L.read_program)
# statements / notes reference generator rung numbers; GX's rung split is the same (330)
gx_rungs = [r_ for r_ in prog["rungs"] if r_["instructions"] != ["END"]]
result["gx_rung_count"] = len(gx_rungs)
assert len(gx_rungs) == 330, len(gx_rungs)
stmts = [{"step": gx_rungs[s["rung"] - 1]["start_step"], "text": s["text"]} for s in docs["statements"]]
notes = [{"step": gx_rungs[n["rung"] - 1]["steps"][-1], "text": n["text"]} for n in docs["notes"]]

r = timed("5 gx_set_device_comments (64)", lambda: gui.autosave(
    docs_edit.set_comments(docs["comments"]), True, when=True))
r = timed(f"6 gx_set_statements_notes ({len(stmts)} st + {len(notes)} notes)", lambda: (
    lambda rr: gui.autosave(rr, True, when=bool(rr.get("ok") and rr.get("written"))))(
    docs_edit.set_docs(stmts, notes)))
r = timed("7 gx_convert (final convert + save)", gui.convert_and_save)
r = timed("8 gx_sim_start", gui.sim_start)
r = timed("9 gx_sim_test", simdev.run_test, simtest, "FX3U")
# same as the gx_sim_stop tool of both versions: close the MX bridge, then stop
r = timed("10 gx_sim_stop", lambda: (simdev.reset(), gui.sim_stop())[1])

result["total_seconds"] = round(time.perf_counter() - t_all, 1)
result["timed_tool_calls"] = len(result["steps"])

# ------------------------------------------------------------------ verification (not timed)
print("verify ...", flush=True)
v = {}
prog2 = L.read_program()
got = [i for _, i in flat(prog2) if i != "END"]
v["instructions_expected"] = len(want)
v["instructions_in_gx"] = len(got)
v["program_identical"] = got == want
if not v["program_identical"]:
    diff = [(k, a, b) for k, (a, b) in enumerate(zip(want, got)) if a != b][:10]
    v["first_differences"] = diff
v["gx_rungs"] = prog2.get("rung_count")
v["total_steps"] = prog2.get("total_steps")
# statements / notes as stored in the CSV
st_found = sum(1 for r in prog2["rungs"] if r.get("statement"))
v["rungs_with_statement"] = st_found
v["notes_found"] = sum(len(r_.get("notes", {}) or {}) for r_ in prog2["rungs"])
try:
    rd = docs_edit.read_docs()
    v["read_docs_statements"] = len(rd.get("statements", []))
    v["read_docs_notes"] = len(rd.get("notes", []))
except Exception as e:
    v["read_docs_error"] = str(e)
rc = docs_edit.read_comments(list(docs["comments"]))
got_c = {canon("X " + k).split()[1]: c for k, c in rc.get("comments", {}).items()}  # X000 -> X0
bad_c = {k: (docs["comments"][k], got_c.get(k) if isinstance(got_c, dict) else None)
         for k in docs["comments"] if not isinstance(got_c, dict) or got_c.get(k) != docs["comments"][k]}
v["comments_ok"] = len(docs["comments"]) - len(bad_c)
if bad_c:
    v["comments_bad_sample"] = dict(list(bad_c.items())[:5])
result["verify"] = v
result["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
dump()
print(json.dumps({"total_seconds": result["total_seconds"], "verify": v}, ensure_ascii=False, indent=1))
