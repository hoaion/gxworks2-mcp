"""Local file helpers: device comment CSV (template-based) and reading I/O lists."""
from __future__ import annotations

import csv
import io
import json
import os
import re
from pathlib import Path

DEVICE_CELL_RE = re.compile(r"^(SM|SD|SB|SW|ZR|X|Y|M|L|B|F|S|T|C|D|W|R|V|Z)[0-9][0-9A-F]*$", re.I)


def workdir() -> Path:
    p = Path(os.environ.get("GXMCP_WORKDIR") or Path.home() / "Documents" / "GXWorks2-MCP")
    p.mkdir(parents=True, exist_ok=True)
    return p


def _template_path() -> Path:
    return workdir() / "comment_csv_template.json"


def _decode(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16"), "utf-16"
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8"), "utf-8-sig"
    for enc in ("utf-8", "cp932", "cp1252"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1"), "latin-1"


def learn_comment_template(sample_path: str) -> dict:
    """Read a device-comment CSV exported from GX Works2 and remember its exact format."""
    data = Path(sample_path).read_bytes()
    text, enc = _decode(data)
    first = text.splitlines()[:50]
    delim = "\t" if sum(l.count("\t") for l in first) > sum(l.count(",") for l in first) else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    header_lines, dev_col, data_start = [], None, None
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            if DEVICE_CELL_RE.match(cell.strip()):
                dev_col, data_start = j, i
                break
        if data_start is not None:
            break
        header_lines.append(row)
    if data_start is None:
        raise ValueError("No device rows found in the sample. Export a comment file that contains at least one comment.")
    ncols = max(len(r) for r in rows[data_start:data_start + 20])
    comment_col = dev_col + 1 if ncols > dev_col + 1 else dev_col
    quoted = '"' in "\n".join(text.splitlines()[data_start:data_start + 5])
    tpl = {
        "encoding": enc,
        "delimiter": delim,
        "header_rows": header_lines,
        "header_raw": text.splitlines()[:data_start],
        "columns": ncols,
        "device_col": dev_col,
        "comment_col": comment_col,
        "quote_all": quoted,
        "newline": "\r\n" if "\r\n" in text else "\n",
        "sample_rows": rows[data_start:data_start + 3],
        "source": str(sample_path),
    }
    _template_path().write_text(json.dumps(tpl, ensure_ascii=False, indent=2), encoding="utf-8")
    return tpl


def current_template() -> dict | None:
    p = _template_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def write_comment_csv(rows: list[dict], filename: str) -> dict:
    """rows: [{"device": "X0", "comment": "Start button"}, ...]"""
    tpl = current_template()
    warnings = []
    if tpl is None:
        warnings.append("No template learned yet - using a generic 2-column format. Export one comment CSV from "
                        "GX Works2 and call learn_comment_template so the file matches your version exactly.")
        tpl = {"encoding": "utf-8-sig", "delimiter": ",", "header_rows": [["Device", "Comment"]],
               "columns": 2, "device_col": 0, "comment_col": 1, "quote_all": True, "newline": "\r\n"}
    out = workdir() / Path(filename).name
    if out.suffix.lower() not in (".csv", ".txt"):
        out = out.with_suffix(".csv")
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=tpl["delimiter"], lineterminator=tpl["newline"],
                   quoting=csv.QUOTE_ALL if tpl["quote_all"] else csv.QUOTE_MINIMAL)
    if tpl.get("header_raw") is not None:
        for h in tpl["header_raw"]:
            buf.write(h + tpl["newline"])
    else:
        for h in tpl["header_rows"]:
            w.writerow(h)
    seen = set()
    for r in rows:
        dev = str(r["device"]).strip().upper()
        if not DEVICE_CELL_RE.match(dev):
            warnings.append(f"skipped '{dev}': not a device address")
            continue
        if dev in seen:
            warnings.append(f"duplicate device {dev}: later comment kept as a separate row, check it")
        seen.add(dev)
        line = [""] * tpl["columns"]
        line[tpl["device_col"]] = dev
        line[tpl["comment_col"]] = str(r.get("comment", ""))
        w.writerow(line)
    out.write_bytes(buf.getvalue().encode(tpl["encoding"]))
    return {"path": str(out), "rows": len(seen), "warnings": warnings}


def read_table(path: str, sheet: str | None = None, max_rows: int = 2000) -> dict:
    """Read an I/O list (xlsx/xlsm/csv/txt) and return its rows as lists of strings."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(path)
    rows: list[list[str]] = []
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        ws = wb[sheet] if sheet else wb.worksheets[0]
        for r in ws.iter_rows(values_only=True):
            if len(rows) >= max_rows:
                break
            rows.append(["" if v is None else str(v) for v in r])
        sheets = wb.sheetnames
    else:
        text, _ = _decode(p.read_bytes())
        delim = "\t" if text.count("\t") > text.count(",") else ","
        for r in csv.reader(io.StringIO(text), delimiter=delim):
            if len(rows) >= max_rows:
                break
            rows.append(r)
        sheets = []
    while rows and not any(c.strip() for c in rows[-1]):
        rows.pop()
    return {"path": str(p), "sheets": sheets, "row_count": len(rows), "rows": rows,
            "truncated": len(rows) >= max_rows}
