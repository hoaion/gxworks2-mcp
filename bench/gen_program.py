"""Generate the benchmark program: 9 fixed rungs (used by the simulator test) + generated rungs.

Writes bench_program.txt (instruction list), bench_docs.json (comments, statements, notes plan),
bench_simtest.json (gx_sim_test steps).
"""
import json
import random
import sys
from pathlib import Path

N_RUNGS = int(sys.argv[1]) if len(sys.argv) > 1 else 330
HERE = Path(__file__).parent
rnd = random.Random(42)


def octal(prefix, n):
    return f"{prefix}{oct(n)[2:]}"


FIXED = [
    ["LD X0", "OR M100", "ANI X1", "OUT M100"],
    ["LD M100", "OUT Y0"],
    ["LD M100", "OUT T0 K10"],
    ["LD T0", "OUT Y1"],
    ["LD X2", "MOV K123 D0"],
    ["LD X3", "INCP D1"],
    ["LD X4", "OUT C0 K3"],
    ["LD C0", "OUT Y2"],
    ["LD X5", "RST C0"],
]

rungs = [list(r) for r in FIXED]
m_next = 1000          # OUT targets M1000...
t_next, c_next, d_next = 10, 10, 100
y_next = 8             # Y10 (octal) ...
used_m = []


def x():
    return octal("X", rnd.randrange(8, 64))      # X10..X77, X0..X7 reserved for the sim test


def m_in():
    return rnd.choice(used_m) if used_m and rnd.random() < 0.6 else x()


def new_m():
    global m_next
    d = f"M{m_next}"
    m_next += 1
    return d


kinds = ["series", "selfhold", "orb", "mps", "timer", "mov", "add", "anb", "set", "rst",
         "counter", "yout"]
i = 0
while len(rungs) < N_RUNGS:
    k = kinds[i % len(kinds)]
    i += 1
    if k == "series":
        o = new_m()
        r = [f"LD {m_in()}", f"AND {x()}", f"ANI {x()}", f"OUT {o}"]
    elif k == "selfhold":
        o = new_m()
        r = [f"LD {x()}", f"OR {o}", f"ANI {x()}", f"AND {m_in()}", f"OUT {o}"]
    elif k == "orb":
        o = new_m()
        r = [f"LD {m_in()}", f"AND {x()}", f"LD {m_in()}", f"ANI {x()}", "ORB", f"OUT {o}"]
    elif k == "mps":
        o1, o2 = new_m(), new_m()
        r = [f"LD {m_in()}", "MPS", f"AND {x()}", f"OUT {o1}", "MPP", f"ANI {x()}", f"OUT {o2}"]
        used_m.append(o1)
        o = o2
    elif k == "timer":
        r = [f"LD {m_in()}", f"OUT T{t_next} K{rnd.randrange(5, 100)}"]
        t_next += 1
        o = None
    elif k == "mov":
        r = [f"LD {m_in()}", f"MOV K{rnd.randrange(0, 999)} D{d_next}"]
        d_next += 1
        o = None
    elif k == "add":
        r = [f"LD {m_in()}", f"ADD D{d_next - 1} K{rnd.randrange(1, 9)} D{d_next}"]
        d_next += 1
        o = None
    elif k == "anb":
        o = new_m()
        r = [f"LD {m_in()}", f"OR {x()}", f"LD {m_in()}", f"OR {x()}", "ANB", f"OUT {o}"]
    elif k == "set":
        o = new_m()
        r = [f"LDI {m_in()}", f"AND {x()}", f"SET {o}"]
    elif k == "rst":
        r = [f"LD {x()}", f"RST {used_m[-1]}"]
        o = None
    elif k == "counter":
        r = [f"LD {m_in()}", f"OUT C{c_next} K{rnd.randrange(2, 50)}"]
        c_next += 1
        o = None
    else:  # yout
        if y_next >= 64:
            o = new_m()
            r = [f"LD {m_in()}", f"OUT {o}"]
        else:
            r = [f"LD {m_in()}", f"OUT {octal('Y', y_next)}"]
            y_next += 1
            o = None
    if o:
        used_m.append(o)
    rungs.append(r)

program = "\n".join("\n".join(r) for r in rungs)
(HERE / "bench_program.txt").write_text(program + "\n", encoding="utf-8")
(HERE / "bench_rungs.json").write_text(json.dumps(rungs), encoding="utf-8")

# Device comments: X0-X17, Y0-Y17, M1000-M1031 (64 devices, Vietnamese text)
comments = {}
for n in range(16):
    comments[octal("X", n)] = f"Nút nhấn đầu vào số {n}"
    comments[octal("Y", n)] = f"Đèn báo ngõ ra số {n}"
for n in range(32):
    comments[f"M{1000 + n}"] = f"Rơ le trung gian {n}"

# Statements: every 10th rung (by rung index, steps resolved after entry); notes: on the
# output instruction of 32 rungs that end in OUT M...
stmt_rungs = list(range(0, len(rungs), 10))
note_rungs = [j for j, r in enumerate(rungs) if r[-1].startswith("OUT M")][::4][:32]
docs = {
    "comments": comments,
    "statements": [{"rung": j + 1, "text": f"Nhom {j // 10 + 1}: dieu khien rung {j + 1} den {j + 10}"}
                   for j in stmt_rungs],
    "notes": [{"rung": j + 1, "text": f"Ngo ra rung {j + 1}"} for j in note_rungs],
}
(HERE / "bench_docs.json").write_text(json.dumps(docs, ensure_ascii=False, indent=1), encoding="utf-8")

simtest = [
    {"set": {"X0": True}}, {"expect": {"Y0": True}, "within": 2, "name": "X0 -> Y0"},
    {"set": {"X0": False}}, {"expect": {"Y0": True}, "within": 1, "name": "Y0 tu giu"},
    {"expect": {"Y1": True}, "within": 3, "name": "T0 K10 -> Y1"},
    {"set": {"X1": True}}, {"expect": {"Y0": False, "Y1": False}, "within": 2, "name": "X1 dung"},
    {"set": {"X1": False, "X2": True}}, {"expect": {"D0": 123}, "within": 2, "name": "MOV K123 D0"},
    {"set": {"X4": True}}, {"wait": 0.3}, {"set": {"X4": False}}, {"wait": 0.3},
    {"set": {"X4": True}}, {"wait": 0.3}, {"set": {"X4": False}}, {"wait": 0.3},
    {"set": {"X4": True}}, {"expect": {"Y2": True}, "within": 2, "name": "C0 K3 -> Y2"},
    {"set": {"X4": False, "X5": True}}, {"expect": {"Y2": False}, "within": 2, "name": "RST C0"},
    {"set": {"X2": False, "X5": False}},
]
(HERE / "bench_simtest.json").write_text(json.dumps(simtest, indent=1), encoding="utf-8")

n_ins = sum(len(r) for r in rungs)
print(json.dumps({"rungs": len(rungs), "instructions": n_ins, "comments": len(comments),
                  "statements": len(docs["statements"]), "notes": len(docs["notes"])}))
