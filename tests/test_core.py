import os

from gxworks2_mcp import devices, files, mnemonic, st_check

FX = devices.get_profile("FX3U")
Q = devices.get_profile("Q03UDE")


def v(prog, prof=FX):
    return mnemonic.validate(prog, prof)


def test_simple_ok():
    r = v("LD X0\nANI X1\nOUT Y0\nLD X2\nOUT T0 K50\nLD T0\nSET M10")
    assert r.ok, r.errors
    assert len(r.rungs) == 3
    assert mnemonic.series_only_problems(r) == []


def test_octal_x():
    r = v("LD X8\nOUT Y0")
    assert not r.ok and any("octal" in e for e in r.errors)


def test_out_to_x_and_missing_k():
    r = v("LD X0\nOUT X1\nLD X0\nOUT T1")
    assert any("cannot OUT to input X" in e for e in r.errors)
    assert any("expects 2" in e for e in r.errors)


def test_branches_and_anb():
    r = v("LD X0\nOR X1\nLD X2\nOR X3\nANB\nOUT Y0")
    assert r.ok, r.errors
    assert mnemonic.series_only_problems(r)


def test_missing_anb():
    r = v("LD X0\nLD X1\nOUT Y0")
    assert any("exactly one contact block" in e for e in r.errors)


def test_mps_balance():
    ok = v("LD X0\nMPS\nAND X1\nOUT Y0\nMRD\nAND X2\nOUT Y1\nMPP\nAND X3\nOUT Y2")
    assert ok.ok, ok.errors
    bad = v("LD X0\nMPS\nAND X1\nOUT Y0\nLD X5\nOUT Y3")
    assert not bad.ok


def test_double_coil_and_end():
    r = v("LD X0\nOUT Y0\nLD X1\nOUT Y0\nEND")
    assert r.ok
    assert any("double coil" in w for w in r.warnings)
    assert any("END removed" in w for w in r.warnings)
    assert all(i.op != "END" for i in r.instructions)


def test_applied_and_compare():
    r = v("LD M8000\nMOV K100 D0\nLD> D0 K50\nDMOVP K4M0 D10\nLD X0\nINCP D2")
    assert r.ok, r.errors


def test_unknown_instruction():
    r = v("LD X0\nFOO D0")
    assert any("unknown instruction" in e for e in r.errors)


def test_q_hex_and_warning():
    r = v("LD X1F\nOUT Y2A\nLD M9000\nOUT M1", Q)
    assert r.ok, r.errors
    assert any("outside the default range" in w for w in r.warnings)


def test_no_output():
    r = v("LD X0\nAND X1\nLD X2\nOUT Y0")
    assert not r.ok


def test_st_ok():
    code = """(* demo *)
IF X0 AND NOT X1 THEN
    Y0 := TRUE;
    D0 := D0 + 1;
ELSE
    Y0 := FALSE;
END_IF;
"""
    res = st_check.check(code, FX)
    assert res["ok"], res
    assert "D0" in res["devices_used"]


def test_st_errors():
    res = st_check.check("IF X0 THEN\n Y0 := TRUE\n", FX)
    assert not res["ok"]
    assert any("never closed" in e for e in res["errors"])
    assert any("';'" in e for e in res["errors"])
    res2 = st_check.check("Y0 := X9;", FX)
    assert any("octal" in e for e in res2["errors"])


def test_comment_csv(tmp_path):
    os.environ["GXMCP_WORKDIR"] = str(tmp_path)
    sample = tmp_path / "sample.csv"
    sample.write_bytes("Device Comment\r\n\"Device Name\"\t\"Comment\"\r\n\"X0\"\t\"Start\"\r\n".encode("utf-16"))
    tpl = files.learn_comment_template(str(sample))
    assert tpl["delimiter"] == "\t" and tpl["encoding"] == "utf-16"
    out = files.write_comment_csv([{"device": "x1", "comment": "Stop"}, {"device": "bad", "comment": "?"}], "c.csv")
    text = (tmp_path / "c.csv").read_bytes().decode("utf-16")
    assert '"X1"\t"Stop"' in text and text.startswith("Device Comment")
    assert any("skipped" in w for w in out["warnings"])


def test_escape_keys():
    from gxworks2_mcp.gui import escape_keys
    assert escape_keys("LD> D0 K5") == "LD> D0 K5"
    assert escape_keys("+ D0 D1") == "{+} D0 D1"
