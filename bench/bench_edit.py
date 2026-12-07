"""Edit benchmark: change 200 of the 330 rungs of the finished benchmark project in ONE
gx_edit_rungs call (what an agent does: gx_read_program -> gx_edit_rungs), then verify.

    set PYTHONPATH=<version>\\src && python -W ignore bench_edit.py <tag> [n_edits]
Works on Documents\\GXWorks2-MCP\\edit_<tag>.gxw, a fresh copy of bench_v060.gxw.
"""
import json
import random
import re
import shutil
import sys
import time
import traceback
from pathlib import Path

import gxworks2_mcp
from gxworks2_mcp import batch_edit, devices, gui
from gxworks2_mcp import ladder_edit as L

TAG = sys.argv[1]
N_EDITS = int(sys.argv[2]) if len(sys.argv) > 2 else 200
METHOD = sys.argv[3] if len(sys.argv) > 3 else "auto"      # auto/csv | list (Edit List, per rung)
HERE = Path(__file__).parent
D = Path.home() / "Documents" / "GXWorks2-MCP"
SRC = D / "bench_v060.gxw"
PROJ = D / f"edit_{TAG}.gxw"
PROF = devices.get_profile("FX3U")
rungs = json.loads((HERE / "bench_rungs.json").read_text(encoding="utf-8"))

result = {"tag": TAG, "module": gxworks2_mcp.__file__, "project": str(PROJ), "n_edits": N_EDITS,
          "steps": [], "started": time.strftime("%Y-%m-%d %H:%M:%S")}
out_file = HERE / f"edit_result_{TAG}.json"


def dump():
    out_file.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def timed(name, fn, *a, **kw):
    print(f"[{time.strftime('%H:%M:%S')}] {name} ...", flush=True)
    t = time.perf_counter()
    try:
        r, err = fn(*a, **kw), None
    except Exception as e:
        r, err = None, f"{type(e).__name__}: {e}\n{traceback.format_exc()}"
    sec = round(time.perf_counter() - t, 2)
    ok = err is None and not (isinstance(r, dict) and r.get("ok") is False)
    short = json.dumps(r, ensure_ascii=False, default=str)
    result["steps"].append({"step": name, "seconds": sec, "ok": ok, "error": err,
                            "result": short if len(short) < 3000 else short[:3000] + "..."})
    dump()
    print(f"    {sec} s ok={ok} {err or short[:250]}", flush=True)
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


SWAP = {"AND": "ANI", "ANI": "AND", "OR": "ORI", "ORI": "OR"}


def mutate(lines: list[str]) -> list[str]:
    """Same structure and outputs (no double coils), different contacts / constants."""
    out, changed = [], False
    for ln in lines:
        p = ln.split()
        if p[0] in SWAP:
            p[0] = SWAP[p[0]]
            changed = True
        p = [f"K{int(t[1:]) + 1}" if re.fullmatch(r"K\d+", t) else t for t in p]
        changed |= " ".join(p) != ln
        out.append(" ".join(p))
    if not changed:                                   # e.g. LD M1000 / OUT Y10
        p = out[0].split()
        p[0] = {"LD": "LDI", "LDI": "LD"}.get(p[0], p[0])
        out[0] = " ".join(p)
    return out


# ------------------------------------------------------------------ setup (not timed)
rnd = random.Random(7)
chosen = sorted(rnd.sample(range(9, len(rungs)), N_EDITS))   # rungs 10..330, keep the sim-test rungs
new_rungs = [list(r) for r in rungs]
for i in chosen:
    new_rungs[i] = mutate(rungs[i])
want = [canon(x) for r in new_rungs for x in r]
result["method"] = METHOD
if TAG == "check":                                    # offline: validate the edited program only
    from gxworks2_mcp import mnemonic
    s = mnemonic.validate("\n".join("\n".join(r) for r in new_rungs), PROF).summary()
    print(s["ok"], s["errors"][:5], s["warnings"][:5], s["rung_count"],
          sum(a != b for a, b in zip(rungs, new_rungs)), "rungs changed")
    sys.exit(0)
if gui.simulator_running():
    from gxworks2_mcp import simdev
    simdev.reset()
    print("sim_stop", gui.sim_stop())
title = gui.status()["main_title"]
if any(gui._title_has_file(title, n) for n in (PROJ.stem, "bench_v053", "bench_v060")):
    # one of our scratch copies is open (maybe with unconverted rungs): leave it unsaved
    print("leave scratch", gui.open_project(str(D / "bench_base.gxw"), discard_current=True).get("ok"))
shutil.copy2(SRC, PROJ)

# ------------------------------------------------------------------ timed
t_all = time.perf_counter()
timed("1 gx_open_project", gui.open_project, str(PROJ))
assert gui._title_has_file(gui.status()["main_title"], PROJ.stem), gui.status()["main_title"]
t_work = time.perf_counter()
prog = timed("2 gx_read_program", L.read_program)
gx = [r for r in prog["rungs"] if r["instructions"] != ["END"]]
assert len(gx) == len(rungs), len(gx)
edits = [{"op": "replace", "step": gx[i]["start_step"], "expect_first": gx[i]["instructions"][0],
          "program": "\n".join(new_rungs[i])} for i in chosen]
r = timed(f"3 gx_edit_rungs ({N_EDITS} replace)", lambda: gui.autosave(
    batch_edit.apply_edits(edits, PROF, method=METHOD), True))
result["saved"] = r.get("saved")
result["edit_seconds_total"] = round(time.perf_counter() - t_work, 2)     # read + edit + save
result["total_seconds"] = round(time.perf_counter() - t_all, 2)

# ------------------------------------------------------------------ verify (not timed)
v = {}
prog2 = L.read_program()
got = [canon(i) for r_ in prog2["rungs"] for i in r_["instructions"] if i != "END"]
v["instructions_expected"], v["instructions_in_gx"] = len(want), len(got)
v["program_identical"] = got == want
if not v["program_identical"]:
    v["first_differences"] = [(k, a, b) for k, (a, b) in enumerate(zip(want, got)) if a != b][:10]
v["rungs"] = len([r_ for r_ in prog2["rungs"] if r_["instructions"] != ["END"]])
v["statements"] = sum(1 for r_ in prog2["rungs"] if r_.get("statement"))
v["notes"] = sum(len(r_.get("notes", {}) or {}) for r_ in prog2["rungs"])
v["statements_before"] = sum(1 for r_ in prog["rungs"] if r_.get("statement"))
v["notes_before"] = sum(len(r_.get("notes", {}) or {}) for r_ in prog["rungs"])
v["file_mtime"] = time.strftime("%H:%M:%S", time.localtime(PROJ.stat().st_mtime))
result["verify"] = v
result["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
dump()
print(json.dumps({"edit_seconds_total": result["edit_seconds_total"], "total_seconds": result["total_seconds"],
                  "saved": result["saved"], "verify": v}, ensure_ascii=False, indent=1))
