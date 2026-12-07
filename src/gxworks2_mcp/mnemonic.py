"""Instruction-list (mnemonic) parsing and validation for MELSEC ladder programs."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .devices import CpuProfile, check_operand

CONTACT_START = {"LD", "LDI", "LDP", "LDF"}
CONTACT_SERIES = {"AND", "ANI", "ANDP", "ANDF"}
CONTACT_PARALLEL = {"OR", "ORI", "ORP", "ORF"}
BLOCK_OPS = {"ANB", "ORB"}
STACK_OPS = {"MPS", "MRD", "MPP"}
NO_OPERAND_MISC = {"INV", "MEP", "MEF", "NOP"}
BIT_OUTPUTS = {"OUT", "SET", "RST", "PLS", "PLF"}
UNCONDITIONAL = {"END", "FEND", "RET", "NEXT", "SRET", "IRET", "EI", "DI", "MCR"}
COMPARE_OPS = {"=", "<>", ">", "<", ">=", "<="}

# Applied instructions: name -> expected operand count (min, max). P suffix (pulse)
# and D prefix (32-bit) are handled automatically.
APPLIED = {
    "MOV": (2, 2), "MOVP": (2, 2), "BMOV": (3, 3), "FMOV": (3, 3), "XCH": (2, 2),
    "ADD": (3, 3), "SUB": (3, 3), "MUL": (3, 3), "DIV": (3, 3),
    "+": (2, 3), "-": (2, 3), "*": (2, 3), "/": (2, 3),
    "INC": (1, 1), "DEC": (1, 1), "CMP": (3, 3), "ZCP": (4, 4), "ZRST": (2, 2),
    "WAND": (2, 3), "WOR": (2, 3), "WXOR": (2, 3), "NEG": (1, 1),
    "BCD": (2, 2), "BIN": (2, 2), "FLT": (2, 2), "INT": (2, 2),
    "ROR": (2, 2), "ROL": (2, 2), "SFTR": (4, 4), "SFTL": (4, 4),
    "CJ": (1, 1), "CALL": (1, 6), "FOR": (1, 1), "MC": (2, 2),
    "ALT": (1, 1), "SEGD": (2, 2), "DECO": (3, 3), "ENCO": (3, 3), "SUM": (2, 2),
    "BSET": (2, 2), "BRST": (2, 2), "SQR": (2, 2), "MEAN": (3, 3), "LIMIT": (4, 4),
    "TO": (4, 4), "FROM": (4, 4), "RD3A": (3, 3), "WR3A": (3, 3),
    "DRVA": (4, 5), "DRVI": (4, 5), "PLSY": (3, 3), "PLSV": (3, 3), "ZRN": (4, 4),
    "E+": (2, 3), "E-": (2, 3), "E*": (2, 3), "E/": (2, 3), "EMOV": (2, 2),
    "TIMCHK": (3, 3), "RAMP": (4, 4), "PID": (4, 4), "SER": (4, 4),
}

_LINE_NO_RE = re.compile(r"^\s*\d+\s+")  # optional leading step number


@dataclass
class Instr:
    line_no: int
    op: str
    operands: list[str]
    text: str

    @property
    def is_output(self) -> bool:
        return self.op in BIT_OUTPUTS or _applied_base(self.op) is not None


@dataclass
class Rung:
    instrs: list[Instr] = field(default_factory=list)
    has_branch: bool = False


@dataclass
class Result:
    ok: bool
    errors: list[str]
    warnings: list[str]
    rungs: list[Rung]
    instructions: list[Instr]

    def summary(self) -> dict:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "rung_count": len(self.rungs),
            "instruction_count": len(self.instructions),
            "rungs_with_branches": [i + 1 for i, r in enumerate(self.rungs) if r.has_branch],
            "normalized": [i.text for i in self.instructions],
        }


def _compare_op(op: str) -> str | None:
    for pre in ("LD", "AND", "OR"):
        if op.startswith(pre):
            rest = op[len(pre):]
            if rest.startswith("D"):
                rest = rest[1:]
            if rest.startswith("E") and rest[1:] in COMPARE_OPS:
                rest = rest[1:]
            if rest in COMPARE_OPS:
                return pre
    return None


def _applied_base(op: str) -> str | None:
    cands = [op]
    if op.endswith("P") and len(op) > 1:
        cands.append(op[:-1])
    more = []
    for c in cands:
        if c.startswith("D") and len(c) > 1:
            more.append(c[1:])
    for c in cands + more:
        if c in APPLIED:
            return c
    return None


def parse(program: str) -> tuple[list[Instr], list[str]]:
    instrs: list[Instr] = []
    errors: list[str] = []
    for n, raw in enumerate(program.splitlines(), 1):
        line = raw.split(";", 1)[0].split("//", 1)[0].strip()
        if not line:
            continue
        line = _LINE_NO_RE.sub("", line)
        parts = line.split()
        op = parts[0].upper()
        operands = parts[1:]
        instrs.append(Instr(n, op, operands, " ".join([op] + operands)))
    return instrs, errors


def validate(program: str, prof: CpuProfile) -> Result:
    instrs, errors = parse(program)
    warnings: list[str] = []
    rungs: list[Rung] = []
    cur: Rung | None = None
    blocks = 0
    mps = 0
    last_was_output = False
    coils: dict[str, int] = {}
    kept: list[Instr] = []

    def close_rung(at: str):
        nonlocal cur, blocks
        if cur is None:
            return
        if not last_was_output:
            errors.append(f"{at}: previous rung has no output instruction")
        if mps:
            errors.append(f"{at}: previous rung has {mps} MPS without matching MPP")
        rungs.append(cur)
        cur = None
        blocks = 0

    for ins in instrs:
        where = f"line {ins.line_no} '{ins.text}'"
        op = ins.op

        if op == "END":
            warnings.append(f"{where}: END removed - GX Works2 already has END at the end of the program")
            continue

        cmp_kind = _compare_op(op)
        is_start = op in CONTACT_START or cmp_kind == "LD"

        if is_start:
            if last_was_output:
                if mps:
                    errors.append(f"{where}: new LD after output while MPS is still open (missing MPP)")
                close_rung(where)
                last_was_output = False
                mps = 0
            if cur is None:
                cur = Rung()
            blocks += 1
            if blocks > 1:
                cur.has_branch = True
        elif op in UNCONDITIONAL:
            if cur is not None:
                close_rung(where)
            rungs.append(Rung([ins]))
            last_was_output = False
            kept.append(ins)
            _check_operands(ins, prof, errors, warnings, where)
            continue
        else:
            if cur is None:
                errors.append(f"{where}: instruction without a preceding LD")
                cur = Rung()
                blocks = 1

        cur.instrs.append(ins)
        kept.append(ins)

        if op in CONTACT_SERIES or cmp_kind == "AND":
            if blocks < 1:
                errors.append(f"{where}: AND without a contact block")
        elif op in CONTACT_PARALLEL or cmp_kind == "OR":
            cur.has_branch = True
            if last_was_output:
                errors.append(f"{where}: OR cannot follow an output")
        elif op in BLOCK_OPS:
            cur.has_branch = True
            if blocks < 2:
                errors.append(f"{where}: {op} needs two contact blocks (only {blocks})")
            else:
                blocks -= 1
        elif op in STACK_OPS:
            cur.has_branch = True
            if op == "MPS":
                mps += 1
                if mps > prof.mps_limit:
                    errors.append(f"{where}: MPS nesting exceeds {prof.mps_limit}")
            elif mps < 1:
                errors.append(f"{where}: {op} without MPS")
            elif op == "MPP":
                mps -= 1
            last_was_output = False
        elif op in NO_OPERAND_MISC:
            pass
        elif ins.is_output:
            if blocks != 1:
                errors.append(f"{where}: output needs exactly one contact block, found {blocks} (missing ANB/ORB?)")
            last_was_output = True
            if op == "OUT" and ins.operands:
                key = ins.operands[0].upper()
                if key in coils:
                    warnings.append(f"{where}: double coil - {key} is also driven by OUT at line {coils[key]}")
                else:
                    coils[key] = ins.line_no
        elif cmp_kind is None and op not in CONTACT_START:
            errors.append(f"{where}: unknown instruction '{op}' (add it to APPLIED in mnemonic.py if valid)")

        _check_operands(ins, prof, errors, warnings, where)

    if cur is not None:
        close_rung("end of program")

    return Result(not errors, errors, warnings, rungs, kept)


def _check_operands(ins: Instr, prof: CpuProfile, errors, warnings, where):
    op = ins.op
    n = len(ins.operands)
    cmp_kind = _compare_op(op)

    def need(lo, hi=None):
        hi = lo if hi is None else hi
        if not (lo <= n <= hi):
            exp = str(lo) if lo == hi else f"{lo}-{hi}"
            errors.append(f"{where}: {op} expects {exp} operand(s), got {n}")
            return False
        return True

    if op in CONTACT_START | CONTACT_SERIES | CONTACT_PARALLEL:
        if need(1):
            o = check_operand(ins.operands[0], prof, errors, warnings, where)
            if o.kind in ("word", "const", "pointer", "nest", "digit"):
                errors.append(f"{where}: contact operand must be a bit device, got '{o.raw}'")
    elif cmp_kind:
        if need(2):
            for t in ins.operands:
                check_operand(t, prof, errors, warnings, where)
    elif op in BLOCK_OPS | STACK_OPS | NO_OPERAND_MISC or op in ("FEND", "RET", "SRET", "IRET", "EI", "DI", "NEXT"):
        need(0)
    elif op == "OUT":
        if n == 0:
            errors.append(f"{where}: OUT needs a device")
            return
        o = check_operand(ins.operands[0], prof, errors, warnings, where)
        if o.kind in ("timer", "counter"):
            if need(2):
                k = check_operand(ins.operands[1], prof, errors, warnings, where)
                if k.kind not in ("const", "word"):
                    errors.append(f"{where}: timer/counter set value must be K constant or D register")
        else:
            need(1)
            if o.kind in ("word", "const", "digit"):
                errors.append(f"{where}: OUT target must be a bit device, got '{o.raw}'")
            if o.device == "X":
                errors.append(f"{where}: cannot OUT to input X")
    elif op in ("SET", "PLS", "PLF"):
        if need(1):
            o = check_operand(ins.operands[0], prof, errors, warnings, where)
            if o.device == "X":
                errors.append(f"{where}: cannot {op} input X")
    elif op == "RST":
        if need(1):
            check_operand(ins.operands[0], prof, errors, warnings, where)
    elif op == "MCR":
        need(1)
    else:
        base = _applied_base(op)
        if base:
            lo, hi = APPLIED[base]
            if need(lo, hi):
                for t in ins.operands:
                    if base in ("CJ", "CALL") and t.upper().startswith("P"):
                        continue
                    if base == "MC" and t.upper().startswith("N"):
                        continue
                    check_operand(t, prof, errors, warnings, where)


def series_only_problems(res: Result) -> list[str]:
    """Rungs that cannot be typed with the simple left-to-right ladder input strategy."""
    out = []
    for i, r in enumerate(res.rungs, 1):
        if r.has_branch:
            first = r.instrs[0].line_no if r.instrs else 0
            out.append(f"rung {i} (from line {first}) contains OR/ANB/ORB/MPS branches")
    return out
