"""Offline parts of ladder_edit: device parsing, find, cross reference, replace planning."""
import pytest

from gxworks2_mcp import ladder_edit as L

PROG = {"ok": True, "end_step": 30, "rungs": [
    {"rung": 1, "start_step": 0, "steps": [0, 1, 2, 3],
     "instructions": ["LD X000", "OR Y000", "ANI X001", "OUT Y000"]},
    {"rung": 2, "start_step": 4, "steps": [4, 5, 8],
     "instructions": ["LD X005", "OUT T0 K50", "OUT Y000"]},
    {"rung": 3, "start_step": 9, "steps": [9, 10],
     "instructions": ["LD M8000", "MOV K5 K2Y010"]},
    {"rung": 4, "start_step": 15, "steps": [15, 16],
     "instructions": ["LD M100", "SET M101"]},
]}


def test_parse_device_octal_and_digits():
    assert L.parse_device("X5") == ("X", 5, 1)
    assert L.parse_device("X010") == ("X", 8, 1)
    assert L.parse_device("K2Y010") == ("Y", 8, 8)
    assert L.parse_device("D100") == ("D", 100, 1)
    assert L.parse_device("K50") is None and L.parse_device("H1F") is None
    assert L.parse_device("X10", octal_xy=False) == ("X", 10, 1)


def test_find_device_roles():
    f = L.find_device("Y0", PROG)
    roles = [(h["rung"], h["role"]) for h in f["uses"]]
    assert roles == [(1, "contact"), (1, "coil"), (2, "coil")]


def test_find_device_inside_digit_range():
    f = L.find_device("Y12", PROG)
    assert f["count"] == 1 and f["uses"][0]["as"] == "K2Y010"


def test_cross_reference_flags():
    x = L.cross_reference(PROG)
    assert x["double_coils"] == ["Y0"]
    assert "M101" in x["coils_never_read"]
    assert "M100" in x["contacts_never_driven"]
    assert "Y10" in x["devices"] and "Y17" in x["devices"]


def test_replace_device_dry_run_keeps_padding():
    r = L.replace_device("X5", "X7", PROG, dry_run=True)
    assert r["ok"] and r["dry_run"]
    assert r["changes"] == [{"rung": 2, "start_step": 4,
                             "before": ["LD X005", "OUT T0 K50", "OUT Y000"],
                             "after": ["LD X007", "OUT T0 K50", "OUT Y000"]}]


def test_replace_device_refuses_partial_digit_range():
    r = L.replace_device("Y12", "Y20", PROG, dry_run=True)
    assert not r["ok"] and r["problems"]


def test_replace_device_needs_single_devices():
    with pytest.raises(L.GuiError):
        L.replace_device("K2Y010", "K2Y020", PROG)


def test_program_text():
    t = L.program_text(PROG)
    assert "; rung 2 (step 4)" in t and t.strip().endswith("30  END")


def test_new_commands_are_whitelisted_and_online_still_not():
    from gxworks2_mcp import gui
    for c in (L.CMD_JUMP, L.CMD_EDIT_LIST, L.CMD_NEXT_BLOCK, L.CMD_NOP_DELETE):
        assert c in gui.ALLOWED_COMMANDS
    assert not ({1043, 1044, 1045, 1204} & gui.ALLOWED_COMMANDS)

# ------------------------------------------------------------------ CSV export reader (v0.5.1)

import os

DATA = os.path.join(os.path.dirname(__file__), "data_program_export.csv")


def test_parse_real_export_rungs_statement_note():
    p = L.parse_program_csv(L._read_csv_file(DATA))
    assert p["end_step"] == 74
    assert len(p["rungs"]) == 13
    r3 = p["rungs"][2]
    assert r3["start_step"] == 5 and r3["instructions"] == ["LD M8000", "ANI T0", "OUT T0 K130"]
    assert r3["statement"] == "Timer 13 s (edited)"
    assert r3["notes"] == {"7": "T0 chu ky 13 s"}
    mps = next(r for r in p["rungs"] if "MPS" in r["instructions"])
    assert mps["instructions"][-1] == "OUT Y006"
    two_out = p["rungs"][11]
    assert two_out["instructions"] == ["LD X020", "OUT Y007", "AND X021", "OUT Y010"]
    assert p["rungs"][3]["steps"] == [10, 11, 16]          # multi-step compare contact


def _csv(rows):
    head = ['"x"', '"PLC Information:"\t"FXCPU FX3U/FX3UC"',
            '"Step No."\t"Line Statement"\t"Instruction"\t"I/O(Device)"\t"Blank"\t"PI Statement"\t"Note"']
    return "\n".join(head + ["\t".join(f'"{c}"' for c in (r + ("",) * 7)[:7]) for r in rows])


def test_parse_boundaries_outputs_fend_label():
    text = _csv([("0", "", "LD", "X0"), ("1", "", "OUT", "Y0"), ("2", "", "OUT", "Y1"),
                 ("3", "", "LD", "X1"), ("4", "", "LD", "X2"), ("5", "", "ANB"), ("6", "", "MOV", "K1"),
                 ("", "", "", "D0"), ("11", "", "FEND"), ("12", "", "P0"), ("12", "", "LD", "M0"),
                 ("13", "", "OUT", "Y2"), ("14", "", "RET"), ("15", "", "END")])
    p = L.parse_program_csv(text)
    assert [r["instructions"] for r in p["rungs"]] == [
        ["LD X0", "OUT Y0", "OUT Y1"], ["LD X1", "LD X2", "ANB", "MOV K1 D0"], ["FEND"],
        ["LD M0", "OUT Y2"], ["RET"]]
    assert p["rungs"][3]["label"] == "P0"
    assert p["end_step"] == 15


def test_parse_rejects_non_program_csv():
    with pytest.raises(L.GuiError):
        L.parse_program_csv('"a"\t"b"\n"1"\t"2"')


def test_list_row_helpers():
    rows = [(5, ";*Timer 13 s"), (5, "LD M8000"), (6, "ANI T0"), (7, "OUT T0 K130;*T0 chu ky")]
    assert L._plain(rows) == ["LD M8000", "ANI T0", "OUT T0 K130"]
    assert L._keep_statements(rows, ["LD M8001", "ANI T1", "OUT T1 K130"]) == [
        ";*Timer 13 s", "LD M8001", "ANI T1", "OUT T1 K130;*T0 chu ky"]
    assert L._norm_ins("out  y0;*Đèn đỏ") == "OUT Y0;*Đèn đỏ"
    assert L._strip_nop(["LD X0", "OUT Y0", "NOP", "NOP"]) == ["LD X0", "OUT Y0"]


# ------------------------------------------------------------------ batch edits (CSV plan, offline)

from gxworks2_mcp import batch_edit as B
from gxworks2_mcp.devices import get_profile

FX = get_profile("FX3U")


def _orig():
    return L._read_csv_file(DATA)


def test_plan_roundtrip_unchanged_rows():
    p = L.parse_program_csv(_orig(), _raw=True)
    rows = [list(r) for r in p["rows"]]
    B._renumber(rows, p["header_row"] + 1, p["cols"])
    again = L.parse_program_csv(B.to_csv_text(rows))
    assert [r["instructions"] for r in again["rungs"]] == [r["instructions"] for r in p["rungs"]]
    assert again["rungs"][2]["statement"] == "Timer 13 s (edited)"
    assert again["rungs"][2]["notes"]["7"] == "T0 chu ky 13 s"   # note keeps its instruction


def test_plan_many_edits_one_pass():
    edits = [
        {"op": "replace", "step": 3, "expect_first": "LD M13", "program": "LD M13\nANI M15\nOUT M14"},
        {"op": "delete", "step": 10, "expect_first": "LD M8000"},
        {"op": "insert", "step": 0, "where": "after", "program": "LD M20\nOUT M21"},
        {"op": "insert", "step": 34, "where": "before", "program": "LD M30\nOUT M31", "statement": "Moi"},
        {"op": "append", "program": "LD M40\nMOV K5 D10"},
    ]
    pl = B.plan(_orig(), edits, FX)
    assert pl["ok"], pl
    ins = [r["instructions"] for r in pl["expected"]["rungs"]]
    assert ins[0] == ["LD M10", "OR M11", "OUT M12"]
    assert ins[1] == ["LD M20", "OUT M21"]
    assert ins[2] == ["LD M13", "ANI M15", "OUT M14"]
    assert ["LD M8000", "AND< T0 K50", "OUT Y000"] not in ins            # deleted
    i31 = ins.index(["LD M30", "OUT M31"])
    assert ins[i31 + 1][0] == "LD X000" and pl["expected"]["rungs"][i31]["statement"] == "Moi"
    assert ins[-1] == ["LD M40", "MOV K5 D10"]
    timer = next(r for r in pl["expected"]["rungs"] if r["instructions"][0] == "LD M8000")
    assert timer["statement"] == "Timer 13 s (edited)"                  # untouched rung keeps it
    assert pl["rungs_after"] == pl["rungs_before"] - 1 + 3


def test_plan_replace_keeps_statement_unless_given():
    pl = B.plan(_orig(), [{"op": "replace", "step": 5, "program": "LD M1\nOUT M2"}], FX)
    r = next(r for r in pl["expected"]["rungs"] if r["instructions"] == ["LD M1", "OUT M2"])
    assert r["statement"] == "Timer 13 s (edited)"
    pl = B.plan(_orig(), [{"op": "replace", "step": 5, "program": "LD M1\nOUT M2", "statement": ""}], FX)
    r = next(r for r in pl["expected"]["rungs"] if r["instructions"] == ["LD M1", "OUT M2"])
    assert "statement" not in r


def test_plan_refuses_bad_edits_and_changes_nothing():
    pl = B.plan(_orig(), [{"op": "replace", "step": 3, "expect_first": "LD X0", "program": "LD M1\nOUT M2"},
                          {"op": "insert", "step": 0, "program": "LD M1\nAND"},
                          {"op": "delete", "step": 74}], FX)
    assert not pl["ok"] and len(pl["errors"]) == 3
    pl = B.plan(_orig(), [{"op": "delete", "step": 3}, {"op": "replace", "step": 4, "program": "LD M1\nOUT M2"}], FX)
    assert not pl["ok"] and "another edit" in pl["errors"][0]["error"]
    with pytest.raises(L.GuiError):
        B.plan(_orig(), [{"op": "move", "step": 3}], FX)

def test_canon_device_padding():
    assert B._canon("LD X000") == B._canon("ld x0") == "LD X0"
    assert B._canon("MOV K0 K2Y010") == "MOV K0 K2Y10"
    assert B._canon("OUT T0 K130") == "OUT T0 K130" and B._canon("MOV H0FF D0") == "MOV H0FF D0"

def test_same_ins_ignores_device_padding():
    # GX shows FX X/Y with three digits: typed 'ANI X16' reads back as 'ANI X016'
    from gxworks2_mcp.ladder_edit import _same_ins
    assert _same_ins("ANI X016") == _same_ins("ani x16") == "ANI X16"
    assert _same_ins("BCD D6 K2Y010") == "BCD D6 K2Y10"
    assert _same_ins("OUT T0 K10") == "OUT T0 K10"          # constants untouched
    assert _same_ins("OUT Y001;*Den Do") == "OUT Y1;*Den Do"  # note text keeps its case
    assert _same_ins("ANI X016") != _same_ins("ANI X017")
