"""Lightweight structural checks for Structured Text before pasting into GX Works2.

This is not a compiler: GX Works2's Convert (F4) is the final authority.
It catches the common mistakes early (unbalanced blocks, missing semicolons,
bad device addresses) so fewer round trips through the GUI are needed.
"""
from __future__ import annotations

import re

from .devices import CpuProfile, check_operand

_PAIRS = [("IF", "END_IF"), ("CASE", "END_CASE"), ("FOR", "END_FOR"),
          ("WHILE", "END_WHILE"), ("REPEAT", "END_REPEAT")]
_DEVICE_RE = re.compile(r"(?<![A-Za-z0-9_.])(SM|SD|SB|SW|ZR|X|Y|M|L|B|F|S|T|C|D|W|R)([0-9][0-9A-Fa-f]*)(?![A-Za-z0-9_])")


def _strip(code: str) -> str:
    code = re.sub(r"\(\*.*?\*\)", lambda m: "\n" * m.group(0).count("\n"), code, flags=re.S)
    code = re.sub(r"//[^\n]*", "", code)
    code = re.sub(r"'[^'\n]*'|\"[^\"\n]*\"", "''", code)
    return code


def check(code: str, prof: CpuProfile | None = None) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    clean = _strip(code)
    if "(*" in clean:
        errors.append("unterminated comment '(*'")
    lines = clean.splitlines()

    stack: list[tuple[str, int]] = []
    openers = {o: c for o, c in _PAIRS}
    closers = {c: o for o, c in _PAIRS}
    for n, line in enumerate(lines, 1):
        for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", line):
            t = tok.upper()
            if t in openers:
                stack.append((t, n))
            elif t in closers:
                if not stack or stack[-1][0] != closers[t]:
                    exp = f"{openers[stack[-1][0]]} for {stack[-1][0]} at line {stack[-1][1]}" if stack else "no open block"
                    errors.append(f"line {n}: {t} does not match ({exp})")
                    if stack and closers[t] in [s[0] for s in stack]:
                        while stack and stack[-1][0] != closers[t]:
                            stack.pop()
                        stack.pop()
                else:
                    stack.pop()
                # END_IF etc. must be followed by ';'
                after = line.upper().split(t, 1)[1].lstrip()
                if not after.startswith(";"):
                    errors.append(f"line {n}: missing ';' after {t}")
    for t, n in stack:
        errors.append(f"line {n}: {t} is never closed with {openers[t]}")

    depth = 0
    for n, line in enumerate(lines, 1):
        for ch in line:
            depth += ch == "("
            depth -= ch == ")"
            if depth < 0:
                errors.append(f"line {n}: unmatched ')'")
                depth = 0
        s = line.strip()
        if ":=" in s and not s.endswith(";") and not re.search(r"\b(THEN|DO|ELSE|OF)\s*$", s, re.I):
            # allow multi-line expressions: only warn if the next non-empty line starts a new statement
            nxt = next((l.strip() for l in lines[n:] if l.strip()), "")
            if not nxt or re.match(r"[A-Za-z_][A-Za-z0-9_.\[\]]*\s*:=|END_|ELSIF|ELSE|IF\b", nxt, re.I):
                errors.append(f"line {n}: statement does not end with ';'")
        if re.search(r"(?<![:<>])=(?!=)", s) and re.match(r"^[A-Za-z_][A-Za-z0-9_.\[\]]*\s*=[^=]", s):
            warnings.append(f"line {n}: '=' at start of a statement - did you mean ':='?")
    if depth > 0:
        errors.append("unbalanced '(' - missing ')'")

    devices = []
    if prof is not None:
        for n, line in enumerate(lines, 1):
            for m in _DEVICE_RE.finditer(line):
                text = m.group(0)
                devices.append(text.upper())
                check_operand(text, prof, errors, warnings, f"line {n}")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "devices_used": sorted(set(devices))}
