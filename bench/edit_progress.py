"""Which rungs of the edit benchmark are already applied in the open project."""
import json
import random
import sys
from pathlib import Path

sys.argv = [sys.argv[0], "check", "200"]
HERE = Path(__file__).parent
src = (HERE / "bench_edit.py").read_text(encoding="utf-8")
ns = {"__name__": "x", "__file__": str(HERE / "bench_edit.py")}
exec(src.split("# ------------------------------------------------------------------ setup")[0], ns)
rungs, mutate, canon = ns["rungs"], ns["mutate"], ns["canon"]
rnd = random.Random(7)
chosen = sorted(rnd.sample(range(9, len(rungs)), 200))
from gxworks2_mcp import ladder_edit as L  # noqa: E402

prog = L.read_program()
gx = [r for r in prog["rungs"] if r["instructions"] != ["END"]]
done, todo, other = [], [], []
for i in chosen:
    g = [canon(x) for x in gx[i]["instructions"]]
    if g == [canon(x) for x in mutate(rungs[i])]:
        done.append(i + 1)
    elif g == [canon(x) for x in rungs[i]]:
        todo.append(i + 1)
    else:
        other.append((i + 1, g))
print(json.dumps({"applied": len(done), "applied_rungs": done[:5] + ["..."] + done[-5:] if done else [],
                  "not_applied": len(todo), "first_not_applied_from_bottom": todo[-3:],
                  "neither": other[:3]}, ensure_ascii=False))
for i in todo[-1:]:
    print("stuck rung", i, gx[i - 1]["start_step"], rungs[i - 1], "->", mutate(rungs[i - 1]))
