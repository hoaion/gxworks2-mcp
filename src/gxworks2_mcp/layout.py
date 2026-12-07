"""Turn one instruction-list rung into a GX Works2 ladder grid.

The GX Works2 ladder editor cannot take OR/ANB/ORB/MPS as typed text, but it can take a
contact or coil typed into any cell, a horizontal line (Ctrl+Right, or F9 "Enter HLine") and a
vertical line (Ctrl+Down, or Shift+F9 "Enter VLine"). So every rung is drawn cell by cell:

  contact  (row, col)        typed as LD/LDI/LDP/LDF (col 0) or AND/ANI/ANDP/ANDF (col > 0)
  hline    (row, col, n)     n horizontal line cells starting at col
  vline    (row, col)        vertical segment on the LEFT edge of column col, row -> row+1
  coil     (row, col)        output/applied instruction; GX right-aligns it with a line

Conventions: every block has its input and its output on its top row; parallel children are
stacked under each other and joined by vertical lines on the block's left and right edges.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .mnemonic import (BLOCK_OPS, CONTACT_PARALLEL, CONTACT_SERIES, CONTACT_START, STACK_OPS,
                       Instr, _compare_op)

MAX_CONTACT_COLS = 11          # FX/Q/L default ladder: contact columns 0..10, coil column 11

# contact mnemonic -> (kind at column 0, kind at column > 0)
_CONTACT_KIND = {
    "LD": ("LD", "AND"), "AND": ("LD", "AND"), "OR": ("LD", "AND"),
    "LDI": ("LDI", "ANI"), "ANI": ("LDI", "ANI"), "ORI": ("LDI", "ANI"),
    "LDP": ("LDP", "ANDP"), "ANDP": ("LDP", "ANDP"), "ORP": ("LDP", "ANDP"),
    "LDF": ("LDF", "ANDF"), "ANDF": ("LDF", "ANDF"), "ORF": ("LDF", "ANDF"),
}
SERIES_SYMBOLS = {"INV", "MEP", "MEF"}   # occupy a cell, no operand


class LayoutError(ValueError):
    pass


# ------------------------------------------------------------------ expression tree

@dataclass
class Leaf:
    ins: Instr

    w = 1
    h = 1


@dataclass
class Ser:
    items: list

    @property
    def w(self):
        return sum(i.w for i in self.items)

    @property
    def h(self):
        return max(i.h for i in self.items)


@dataclass
class Par:
    items: list

    @property
    def w(self):
        return max(i.w for i in self.items)

    @property
    def h(self):
        return sum(i.h for i in self.items)


def _ser(a, b):
    return Ser((a.items if isinstance(a, Ser) else [a]) + (b.items if isinstance(b, Ser) else [b]))


def _par(a, b):
    return Par((a.items if isinstance(a, Par) else [a]) + (b.items if isinstance(b, Par) else [b]))


@dataclass
class Node:
    """Output side: series blocks, then a fork into children (or a single coil)."""
    blocks: list = field(default_factory=list)
    children: list = field(default_factory=list)
    coil: Instr | None = None

    @property
    def bw(self):
        return sum(b.w for b in self.blocks)

    @property
    def h(self):
        if self.coil is not None:
            return 1
        hb = max((b.h for b in self.blocks), default=0)
        hc = sum(c.h for c in self.children)
        return max(hb, hc, 1)


def build_tree(instrs: list[Instr]) -> Node:
    """Instruction list of one rung -> output tree (raises LayoutError on bad structure)."""
    stack: list = []
    root = Node()
    p = root
    mps: list[Node] = []

    def flush(at: Node) -> Node:
        if not stack:
            return at
        if len(stack) != 1:
            raise LayoutError(f"{len(stack)} contact blocks are open before an output (missing ANB/ORB)")
        m = Node(blocks=[stack.pop()])
        at.children.append(m)
        return m

    for ins in instrs:
        op = ins.op
        cmp_kind = _compare_op(op)
        if op == "NOP":
            continue
        if op in CONTACT_START or cmp_kind == "LD":
            stack.append(Leaf(ins))
        elif op in CONTACT_SERIES or cmp_kind == "AND" or op in SERIES_SYMBOLS:
            stack[-1:] = [_ser(stack[-1], Leaf(ins))] if stack else [Leaf(ins)]
        elif op in CONTACT_PARALLEL or cmp_kind == "OR":
            if not stack:
                raise LayoutError(f"'{ins.text}': OR without a contact before it")
            stack[-1] = _par(stack[-1], Leaf(ins))
        elif op in BLOCK_OPS:
            if len(stack) < 2:
                raise LayoutError(f"'{ins.text}' needs two contact blocks")
            b, a = stack.pop(), stack.pop()
            stack.append(_ser(a, b) if op == "ANB" else _par(a, b))
        elif op in STACK_OPS:
            if op == "MPS":
                p = flush(p)
                mps.append(p)
            else:
                if stack:
                    raise LayoutError(f"'{ins.text}': contacts after the last output are not used")
                if not mps:
                    raise LayoutError(f"'{ins.text}' without MPS")
                p = mps[-1] if op == "MRD" else mps.pop()
        else:  # output / applied / unconditional instruction
            q = flush(p)
            q.children.append(Node(coil=ins))
            p = q
    if stack:
        raise LayoutError("contacts after the last output are not connected to anything")
    if mps:
        raise LayoutError("MPS without MPP")
    # collapse single-child chains without own blocks
    while root.coil is None and not root.blocks and len(root.children) == 1:
        root = root.children[0]
    return root


# ------------------------------------------------------------------ grid

@dataclass
class Grid:
    cells: dict = field(default_factory=dict)    # (r, c) -> ("contact"|"coil", text) or ("hline", n)
    vlines: set = field(default_factory=set)     # (r, c)
    rows: int = 0

    def put(self, r, c, item):
        if (r, c) in self.cells:
            raise LayoutError(f"internal layout clash at row {r} col {c}")
        self.cells[(r, c)] = item
        self.rows = max(self.rows, r + 1)

    def row_items(self, r):
        return sorted((c, it) for (rr, c), it in self.cells.items() if rr == r)

    def as_dict(self) -> dict:
        rows = []
        for r in range(self.rows):
            rows.append([f"c{c}:{it[0]}:{it[1]}" for c, it in self.row_items(r)])
        return {"rows": rows, "vlines": sorted(self.vlines)}

    def ascii(self) -> str:
        """Small text picture, for dry runs."""
        out = []
        width = max([c + (it[1] if it[0] == "hline" else 1) for (r, c), it in self.cells.items()] + [1])
        for r in range(self.rows):
            line = ""
            for c in range(width + 1):
                bar = "|" if (r, c) in self.vlines or (r - 1, c) in self.vlines else " "
                it = self.cells.get((r, c))
                if it is None:
                    covered = any(rr == r and k[0] == "hline" and cc < c < cc + k[1]
                                  for (rr, cc), k in self.cells.items())
                    cell = "-" * 8 if covered else " " * 8
                elif it[0] == "hline":
                    cell = "-" * 8
                elif it[0] == "coil":
                    cell = f"({it[1]})"
                else:
                    cell = f"[{it[1].split(' ', 1)[-1]}]".ljust(8, "-")[:8]
                line += bar + cell
            out.append(line.rstrip())
        return "\n".join(out)


def _contact_text(ins: Instr, col: int) -> str:
    op = ins.op
    if op in SERIES_SYMBOLS:
        return op
    if op in _CONTACT_KIND:
        kind = _CONTACT_KIND[op][0 if col == 0 else 1]
        return " ".join([kind] + ins.operands)
    pre = _compare_op(op)
    if pre:
        rest = op[len(pre):]
        return " ".join([("LD" if col == 0 else "AND") + rest] + ins.operands)
    return ins.text


def _place(node, r: int, c: int, g: Grid):
    if isinstance(node, Leaf):
        if node.ins.op in SERIES_SYMBOLS and c == 0:
            raise LayoutError(f"'{node.ins.text}' cannot be the first element of a rung")
        g.put(r, c, ("contact", _contact_text(node.ins, c)))
    elif isinstance(node, Ser):
        x = c
        for it in node.items:
            _place(it, r, x, g)
            x += it.w
    elif isinstance(node, Par):
        W = node.w
        rr = r
        tops = []
        for it in node.items:
            _place(it, rr, c, g)
            if it.w < W:
                g.put(rr, c + it.w, ("hline", W - it.w))
            tops.append(rr)
            rr += it.h
        for row in range(r, tops[-1]):
            if c > 0:
                g.vlines.add((row, c))
            g.vlines.add((row, c + W))


def _place_node(node: Node, r: int, c: int, g: Grid):
    if node.coil is not None:
        if c >= MAX_CONTACT_COLS:
            raise LayoutError(f"rung is wider than {MAX_CONTACT_COLS} contacts")
        g.put(r, c, ("coil", node.coil.text))
        return
    x = c
    for b in node.blocks:
        _place(b, r, x, g)
        x += b.w
    rr = r
    tops = []
    for ch in node.children:
        _place_node(ch, rr, x, g)
        tops.append(rr)
        rr += ch.h
    if x > 0:
        for row in range(r, tops[-1] if tops else r):
            g.vlines.add((row, x))


def plan(program: str, prof) -> dict:
    """Validate a program and lay out every rung. Returns ok/errors/warnings and the grids."""
    from .mnemonic import validate
    res = validate(program, prof)
    if not res.ok:
        return {"ok": False, "stage": "validation", "errors": res.errors, "warnings": res.warnings}
    grids, errors = [], []
    for i, r in enumerate(res.rungs, 1):
        try:
            grids.append(layout_rung(r.instrs))
        except LayoutError as e:
            first = r.instrs[0].line_no if r.instrs else 0
            errors.append(f"rung {i} (from line {first}): {e}")
    if errors:
        return {"ok": False, "stage": "layout", "errors": errors, "warnings": res.warnings}
    return {"ok": True, "grids": grids, "rungs": res.rungs, "warnings": res.warnings}


def enter_program(program: str, prof, position: str = "end", dry_run: bool = False,
                  step_delay: float = 0.35, start_rung: int = 1, save: bool = True,
                  method: str = "auto", statement: str = "") -> dict:
    """Implementation of the gx_enter_ladder tool (kept here so gx_reload_code picks up fixes).
    method "auto"/"csv": position end/start go through Read from CSV File (no keys, ~3 s,
    converted by the import); "draw" (and position="cursor" / start_rung>1) types the ladder
    cell by cell. auto falls back to drawing when the CSV import fails before any change.
    save=True: save the project afterwards (draw: Convert (F4) first)."""
    p = plan(program, prof)
    if not p["ok"]:
        return p
    grids = p["grids"][max(0, start_rung - 1):]
    if dry_run:
        return {"ok": True, "dry_run": True, "warnings": p["warnings"],
                "rungs": [{"rung": start_rung + i, "ladder": g.ascii(), "grid": g.as_dict()}
                          for i, g in enumerate(grids)]}
    from . import gui
    use_csv = method in ("auto", "csv") and position in ("end", "start") and start_rung == 1
    if method == "csv" and not use_csv:
        return {"ok": False, "error": "method='csv' works with position 'end' or 'start' (start_rung=1)"}
    if use_csv:
        r = _enter_csv(program, prof, position, statement)
        r["warnings"] = p["warnings"]
        r["rungs_total"] = len(p["grids"])
        if r.get("ok") or method == "csv" or not r.get("fallback_ok"):
            return gui.autosave(r, save) if r.get("ok") else r
        csv_fail = r
    else:
        csv_fail = None
    out = gui.enter_grids(grids, position=position if start_rung == 1 else "cursor",
                          step_delay=step_delay)
    out["warnings"] = p["warnings"]
    out["rungs_total"] = len(p["grids"])
    if not out["ok"]:
        out["resume_start_rung"] = start_rung - 1 + out["failed_rung"]
    elif save:
        c = gui.convert_and_save()
        out["converted"] = not c["dialogs"]
        out["saved"] = bool(c.get("saved"))
        out["main_title"] = c.get("status", {}).get("main_title")
        if c["dialogs"]:
            out["convert_dialogs"] = c["dialogs"]
            out["next"] = c.get("note")
        elif not out["saved"]:
            out["save"] = c.get("save")
    else:
        out["next"] = "gx_convert (converts and saves)"
    if csv_fail:
        out["method"] = "draw"
        out["csv_failed"] = csv_fail
    return out


def _enter_csv(program: str, prof, position: str, statement: str = "") -> dict:
    """Add the rungs through Edit > Read from CSV File (batch_edit): no keys are typed and GX
    Works2 draws the branches itself. fallback_ok=True when nothing was changed (drawing may
    be tried instead)."""
    from . import batch_edit as B
    op = {"op": "append" if position == "end" else "prepend", "program": program,
          "statement": statement or None}
    r = B.apply_edits([op], prof, method="csv")
    r["method"] = "csv"
    r["position"] = position
    if r.get("ok"):
        r["converted"] = True
    else:
        r["fallback_ok"] = r.get("stage") in ("import",) and "restored" not in r
    return r


def layout_rung(instrs: list[Instr]) -> Grid:
    root = build_tree(instrs)
    g = Grid()
    _place_node(root, 0, 0, g)
    for (r, c), it in g.cells.items():
        end = c + (it[1] if it[0] == "hline" else 1)
        if it[0] != "coil" and end > MAX_CONTACT_COLS:
            raise LayoutError(f"rung is wider than {MAX_CONTACT_COLS} contacts (row {r + 1}); "
                              "split it with an intermediate M relay")
    for (r, c) in g.vlines:
        if c > MAX_CONTACT_COLS:
            raise LayoutError(f"rung is wider than {MAX_CONTACT_COLS} contacts")
    return g
