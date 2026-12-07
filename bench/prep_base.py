"""Make Documents\\GXWorks2-MCP\\bench_base.gxw: a copy of branch_test_done.gxw with an empty
program (only END). Uses the current version's CSV import."""
import json
import shutil
from pathlib import Path

from gxworks2_mcp import batch_edit, gui, ladder_edit as L

D = Path.home() / "Documents" / "GXWorks2-MCP"
src, base = D / "branch_test_done.gxw", D / "bench_base.gxw"
if not base.exists():
    shutil.copy2(src, base)
if gui.simulator_running():
    print("sim_stop", gui.sim_stop())
r = gui.open_project(str(base))
print("open", json.dumps(r, ensure_ascii=False)[:300])
assert gui._title_has_file(gui.status()["main_title"], "bench_base"), gui.status()["main_title"]
text = batch_edit._export("prep")
rows = text.split("\n")
print("\n".join(rows[:6]))
# keep the header rows (before the first numbered step) and the END row
out, started = [], False
for line in rows:
    cells = line.split("\t")
    first = cells[0].strip().strip('"')
    if first.isdigit():
        started = True
    if not started or "END" in [c.strip().strip('"') for c in cells]:
        out.append(line)
end = [l for l in out if "END" in l]
print("END row:", end)
end_idx = out.index(end[0])
fixed = out[:end_idx] + [end[0].replace(end[0].split("\t")[0], '"0"', 1)] + out[end_idx + 1:]
res = batch_edit._import_text("\n".join(fixed), "prep")
print("import", res)
print("save", gui.save_project())
print(gui.status()["main_title"])
