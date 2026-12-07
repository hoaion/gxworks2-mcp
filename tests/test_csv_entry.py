"""v0.6: ladder entry and statements/notes through the program CSV (offline planning)."""
from gxworks2_mcp import batch_edit as B, ladder_edit as L
from gxworks2_mcp.devices import get_profile

FX = get_profile("FX3U")


def _csv(rows):
    head = ['"x"', '"PLC Information:"\t"FXCPU FX3U/FX3UC"',
            '"Step No."\t"Line Statement"\t"Instruction"\t"I/O(Device)"\t"Blank"\t"PI Statement"\t"Note"']
    return "\n".join(head + ["\t".join(f'"{c}"' for c in (tuple(r) + ("",) * 7)[:7]) for r in rows])


BASE = _csv([("0", "Old stmt"), ("0", "", "LD", "X0"), ("1", "", "OUT", "T0"), ("", "", "", "K10"),
             ("", "", "", "", "", "", "old note"), ("4", "", "LD", "T0"), ("5", "", "OUT", "Y0"),
             ("6", "", "END")])


def test_prepend_and_append():
    pl = B.plan(BASE, [{"op": "prepend", "program": "LD X1\nOR Y1\nOUT Y1", "statement": "Top"},
                       {"op": "append", "program": "LD X2\nOUT Y2"}], FX)
    assert pl["ok"]
    rungs = pl["expected"]["rungs"]
    assert rungs[0]["instructions"] == ["LD X1", "OR Y1", "OUT Y1"]
    assert rungs[0]["statement"] == "Top"
    assert rungs[1]["statement"] == "Old stmt"
    assert rungs[-1]["instructions"] == ["LD X2", "OUT Y2"]


def test_docs_plan_statements_and_notes():
    pl = B.docs_plan(BASE, statements=[{"step": 5, "text": "Đèn đỏ\nDòng 2"}, {"step": 0, "text": ""}],
                     notes=[{"step": 1, "text": "Timer 1 s"}, {"step": 5, "text": "Lamp"}])
    assert pl["ok"] and pl["changed"]
    r = pl["expected"]["rungs"]
    assert "statement" not in r[0]
    from gxworks2_mcp.docs_edit import to_ansi
    assert r[1]["statement"] == to_ansi("Đèn đỏ")[0] + " / " + to_ansi("Dòng 2")[0]
    assert r[1]["statement"].startswith("Den do")
    assert r[0]["notes"] == {"1": "Timer 1 s"}
    assert r[1]["notes"] == {"5": "Lamp"}
    assert [x["instructions"] for x in r] == [["LD X000", "OUT T0 K10"], ["LD T0", "OUT Y000"]] or \
        [x["instructions"] for x in r] == [["LD X0", "OUT T0 K10"], ["LD T0", "OUT Y0"]]
    assert "old note" not in pl["csv"]


def test_docs_plan_bad_step_and_unchanged():
    bad = B.docs_plan(BASE, notes=[{"step": 0, "text": "x"}])          # LD is not an output
    assert not bad["ok"] and bad["errors"][0]["available_steps"] == [1, 5]
    same = B.docs_plan(BASE, statements=[{"step": 0, "text": "Old stmt"}],
                       notes=[{"step": 1, "text": "old note"}])
    assert same["ok"] and not same["changed"]


def test_statement_wrapped_at_64():
    long = "LED theo nhac Auld Lang Syne (Happy New Year) - 29 not, nhip ~120 BPM"
    pl = B.docs_plan(BASE, statements=[{"step": 0, "text": long}])
    assert pl["statements"][0].get("wrapped")
    st = pl["expected"]["rungs"][0]["statement"].split(" / ")
    assert all(len(x) <= 64 for x in st) and " ".join(st) == long


def test_dialog_info_survives_closed_window():
    from gxworks2_mcp import gui

    class Gone:
        def descendants(self):
            raise RuntimeError("Handle 1 is not a vaild window handle")
        window_text = class_name = descendants

    d = gui._dialog_info(Gone())
    assert d == {"title": "", "class": "", "text": [], "buttons": []}
    assert not gui._meaningful(d)


def test_replace_keeps_note_of_same_output():
    # before 2026-11-24 gx_edit_rungs "replace" silently dropped the rung's notes
    pl = B.plan(BASE, [{"op": "replace", "step": 0, "program": "LDI X0\nAND X2\nOUT T0 K20"}], FX)
    assert pl["ok"]
    r = pl["expected"]["rungs"]
    assert r[0]["instructions"][-1].replace(" ", "") == "OUTT0K20"
    assert r[0]["notes"] == {str(r[0]["steps"][-1]): "old note"}
    assert r[0]["statement"] == "Old stmt"
    assert pl["changes"][0]["notes_kept"] == 1


def test_replace_reports_dropped_note():
    pl = B.plan(BASE, [{"op": "replace", "step": 0, "program": "LD X0\nOUT Y5"}], FX)
    assert pl["ok"]
    assert "notes" not in pl["expected"]["rungs"][0]
    assert pl["changes"][0]["notes_dropped"] == [{"instruction": "OUT T0", "note": "old note"}]
