"""Live check of the CSV single-rung tools on the scratch copy edit_v060csv.gxw."""
import time

from gxworks2_mcp import batch_edit as B, devices, gui
from gxworks2_mcp import ladder_edit as L

P = devices.get_profile("FX3U")
assert gui._title_has_file(gui.status()["main_title"], "edit_v060csv"), gui.status()["main_title"]


def prog():
    p = L.read_program()
    return [r for r in p["rungs"] if r["instructions"] != ["END"]]


def run(name, fn):
    t = time.time()
    r = gui.autosave(fn(), True)
    print(f"{name}: ok={r.get('ok')} method={r.get('method')} saved={r.get('saved')} "
          f"{round(time.time() - t, 2)} s", {k: r[k] for k in ("error", "errors", "stage") if k in r})
    return r


rs = prog()
n0, notes0, st0 = len(rs), sum(len(r.get("notes", {})) for r in rs), sum(bool(r.get("statement")) for r in rs)
target = next(r for r in rs if r.get("notes") and r.get("statement"))   # rung with statement + note
print("target", target["start_step"], target["instructions"], target.get("statement"), target["notes"])
new = list(target["instructions"])
new[0] = ("LDI " if new[0].startswith("LD ") else "LD ") + new[0].split()[1]
r = run("replace", lambda: B.replace_rung(target["start_step"], "\n".join(new), P, target["instructions"][0]))
rs = prog()
t2 = next(x for x in rs if x["start_step"] == target["start_step"])
print("  after:", t2["instructions"], t2.get("statement"), t2.get("notes"))
assert t2.get("statement") == target.get("statement") and list(t2["notes"].values()) == list(target["notes"].values())

r = run("insert", lambda: B.insert_rung(rs[20]["start_step"], "LD X77\nOUT M3000", P, "after"))
rs = prog()
assert rs[21]["instructions"][-1] == "OUT M3000" and len(rs) == n0 + 1
r = run("delete", lambda: B.delete_rungs([{"step": rs[21]["start_step"], "expect_first": rs[21]["instructions"][0]}], P))
rs = prog()
assert len(rs) == n0

p = L.get_program(refresh=True)
d = B.replace_device("X76", "X73", p, P, True, dry_run=True)
print("replace_device dry: rungs", len(d["changes"]))
r = run("replace_device X76->X73", lambda: B.replace_device("X76", "X73", L.get_program(refresh=True), P, True, False))
r = run("replace_device X73<-back", lambda: B.replace_device("X73", "X76", L.get_program(refresh=True), P, True, False)) \
    if False else None
rs = prog()
print("rungs", len(rs), "notes", sum(len(x.get("notes", {})) for x in rs), "/", notes0,
      "statements", sum(bool(x.get("statement")) for x in rs), "/", st0)
