import pytest

from gxworks2_mcp import devices, layout, mnemonic

FX = devices.get_profile("FX3U")


def grid(prog):
    res = mnemonic.validate(prog, FX)
    assert res.ok, res.errors
    assert len(res.rungs) == 1
    return layout.layout_rung(res.rungs[0].instrs)


def rows(g):
    return g.as_dict()["rows"]


def test_series_single_row():
    g = grid("LD X0\nANI X1\nOUT Y0")
    assert rows(g) == [["c0:contact:LD X0", "c1:contact:ANI X1", "c2:coil:OUT Y0"]]
    assert not g.vlines


def test_self_hold():
    g = grid("LD X0\nOR Y0\nANI X1\nOUT Y0")
    assert rows(g) == [["c0:contact:LD X0", "c1:contact:ANI X1", "c2:coil:OUT Y0"],
                       ["c0:contact:LD Y0"]]
    assert g.vlines == {(0, 1)}


def test_or_shorter_branch_gets_hline():
    g = grid("LD X0\nAND X1\nOR X2\nOUT Y0")
    assert rows(g)[1] == ["c0:contact:LD X2", "c1:hline:1"]
    assert g.vlines == {(0, 2)}


def test_orb():
    g = grid("LD X0\nAND X1\nLD X2\nAND X3\nORB\nOUT Y0")
    assert rows(g)[1] == ["c0:contact:LD X2", "c1:contact:AND X3"]
    assert g.vlines == {(0, 2)}


def test_anb_has_left_and_right_lines():
    g = grid("LD X0\nOR X1\nLD X2\nOR X3\nANB\nOUT Y0")
    assert rows(g) == [["c0:contact:LD X0", "c1:contact:AND X2", "c2:coil:OUT Y0"],
                       ["c0:contact:LD X1", "c1:contact:AND X3"]]
    assert g.vlines == {(0, 1), (0, 2)}


def test_mps_mrd_mpp():
    g = grid("LD X0\nMPS\nAND X1\nOUT Y0\nMRD\nAND X2\nOUT Y1\nMPP\nOUT Y2")
    assert rows(g) == [["c0:contact:LD X0", "c1:contact:AND X1", "c2:coil:OUT Y0"],
                       ["c1:contact:AND X2", "c2:coil:OUT Y1"],
                       ["c1:coil:OUT Y2"]]
    assert g.vlines == {(0, 1), (1, 1)}


def test_out_then_and():
    g = grid("LD X0\nOUT Y0\nAND X1\nOUT Y1")
    assert rows(g) == [["c0:contact:LD X0", "c1:coil:OUT Y0"],
                       ["c1:contact:AND X1", "c2:coil:OUT Y1"]]
    assert g.vlines == {(0, 1)}


def test_two_coils_after_parallel():
    g = grid("LD X0\nOR M0\nANI T0\nOUT M0\nOUT T0 K50")
    assert rows(g)[1] == ["c0:contact:LD M0", "c2:coil:OUT T0 K50"]
    assert g.vlines == {(0, 1), (0, 2)}


def test_pulse_and_compare_contacts_are_mapped_by_column():
    g = grid("LDP X0\nORF X1\nAND>= D0 K10\nOUT Y0")
    assert rows(g)[0][:2] == ["c0:contact:LDP X0", "c1:contact:AND>= D0 K10"]
    assert rows(g)[1] == ["c0:contact:LDF X1"]


def test_nested_or_inside_orb():
    g = grid("LD X0\nOR X1\nAND X2\nLD X3\nORB\nOUT Y0")
    # (X0|X1)&X2  in parallel with X3 -> 3 rows, X3 padded with a line
    assert rows(g)[2] == ["c0:contact:LD X3", "c1:hline:1"]
    assert (0, 2) in g.vlines and (1, 2) in g.vlines


def test_too_wide_is_refused():
    prog = "LD X0\n" + "\n".join(f"AND M{i}" for i in range(11)) + "\nOUT Y0"
    res = mnemonic.validate(prog, FX)
    with pytest.raises(layout.LayoutError):
        layout.layout_rung(res.rungs[0].instrs)


def test_plan_reports_layout_errors_and_ascii():
    p = layout.plan("LD X0\nOR X1\nOUT Y0\nLD X2\nOUT Y1", FX)
    assert p["ok"] and len(p["grids"]) == 2
    pic = p["grids"][0].ascii()
    assert "X1" in pic and "|" in pic


def test_dry_run_does_not_need_gx_works2():
    out = layout.enter_program("LD X0\nOR X1\nOUT Y0", FX, dry_run=True)
    assert out["ok"] and out["dry_run"] and out["rungs"][0]["grid"]["vlines"] == [(0, 1)]


def test_unconditional_instruction_rung():
    p = layout.plan("LD X0\nOUT Y0\nFEND", FX)
    assert p["ok"]
    assert p["grids"][1].as_dict()["rows"] == [["c0:coil:FEND"]]
