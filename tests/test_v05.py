"""Offline parts of the 0.5.0 tools: simulator device names/expectations, ANSI text, batch-edit
row parsing, and the safety gates of the online read/verify path."""
import pytest

from gxworks2_mcp import docs_edit as D, gui, plc_online, simdev as S


def test_classify_devices():
    assert S.classify("X10") == ("bit", "X", "10", None)
    assert S.classify("d0:32") == ("word", "D", "0", 32)
    assert S.classify("T3")[0] == "timer" and S.classify("C5")[0] == "counter"
    with pytest.raises(S.SimError):
        S.classify("X0:32")
    with pytest.raises(S.SimError):
        S.classify("K50")


def test_cpu_codes():
    assert S.cpu_code("FX3U") == 0x208 and S.cpu_code("FX3G") == 0x209
    with pytest.raises(S.SimError):
        S.cpu_code("ZZZ")


def test_bridge_is_simulator_only():
    import os
    src = open(os.path.join(os.path.dirname(S.__file__), "sim_bridge.ps1"), encoding="utf-8").read()
    assert "$o.ActUnitType = 0x30" in src          # UNIT_SIMULATOR2, fixed in the script
    assert "ActUnitType" not in src.split("param(")[1].split(")")[0]   # not a parameter


@pytest.mark.parametrize("actual,expected,ok", [
    (True, True, True), (False, True, False), (5, 5, True), (5, ">= 5", True), (4, "> 4", False),
    (7, "!= 0", True), ({"on": True, "value": 30}, True, True), ({"on": False, "value": 30}, ">= 20", True),
    ({"on": False, "value": 3}, {"on": False, "value": "< 5"}, True), (3, "abc", False),
])
def test_matches(actual, expected, ok):
    assert S._matches(actual, expected) is ok


def test_s16():
    assert S._s16(0xFFFF) == -1 and S._s16(5) == 5


def test_to_ansi_removes_vietnamese_diacritics():
    t, changed = D.to_ansi("Bộ định thời chu kỳ đèn")
    assert changed and t == "Bo dinh thoi chu ky den"
    assert D.to_ansi("Timer 13 s") == ("Timer 13 s", False)


def test_batch_rows_lookup():
    rows = [["*", 0, "Rung 1"], ["*", None, "line 2"], ["*", 3, ""], ["*", 5, "T"], ["*", 10, ""]]
    assert D._find_row(rows, 6, exact=False) == 3        # rung containing step 6 starts at 5
    assert D._find_row(rows, 6, exact=True) is None
    assert D._find_row(rows, 3, exact=True) == 2
    assert D._continuations(rows, 0) == [1]
    assert D._continuations(rows, 3) == []


@pytest.mark.parametrize("text,ok", [
    ("Write to PLC : Completed", True),
    ("Verify completed. There are unmatched data.", True),
    ("No target data has been selected.\nPlease try again", False),
    ("Please contact your local Mitsubishi representative.\nError = 04074321h", False),
    ("Unable to communicate with the specified CPU", False),
    ("Parameter Reading...", False),
])
def test_success_detection(text, ok):
    assert plc_online._success({"text": [text]}) is ok
    assert plc_online._success(None) is False


def test_parse_verify_csv(tmp_path):
    text = ('"Verify Source:branch_test_done"\r\n"Verify Destination:in FX3U/FX3UC PLC"\r\n'
            '"Hierarchy:Verify Result List"\r\n"Verify Result:There were 1 parts not matched."\r\n'
            '"No."\t"Object Type"\t"Data(Verify Source)"\t"Data(Verify Destination)"\t"Verify Result"\r\n'
            '"1"\t"Program File"\t"MAIN"\t"MAIN"\t"Mismatch"\r\n')
    p = tmp_path / "v.csv"
    p.write_bytes(b"\xff\xfe" + text.encode("utf-16-le"))
    r = plc_online.parse_verify_csv(str(p))
    assert r["verify_summary"] == "There were 1 parts not matched."
    assert r["matched"] is False
    assert r["result_list"] == [{"No.": "1", "Object Type": "Program File", "Data(Verify Source)": "MAIN",
                                 "Data(Verify Destination)": "MAIN", "Verify Result": "Mismatch"}]


class _FakeCtl:
    def __init__(self, cls, text):
        self._c, self._t = cls, text

    def friendly_class_name(self):
        return self._c

    def window_text(self):
        return self._t


class _FakeWin:
    def __init__(self, kids, gone=False):
        self._k, self._gone = kids, gone

    def descendants(self):
        if self._gone:
            raise RuntimeError("window closed")
        return self._k


def test_btn_never_raises():
    from gxworks2_mcp import plc_write as W
    w = _FakeWin([_FakeCtl("Button", "&Yes"), _FakeCtl("Button", "&No")])
    assert W._btn(w, "no").window_text() == "&No"
    assert W._btn(w, "close") is None                       # missing button -> None
    assert W._btn(_FakeWin([], gone=True), "ok") is None    # vanished dialog -> None


def test_need_raises_guierror():
    assert gui._need(iter([1, 2]), "x") == 1
    with pytest.raises(gui.GuiError, match="list editor grid"):
        gui._need(iter([]), "list editor grid")


def test_project_name_limit():
    assert gui.check_project_name(r"C:\x\PLCbk_branch_test__11231215.gxw") is None
    assert "30" in gui.check_project_name(r"C:\x\PLC_backup_branch_test_done_20261123-121409.gxw")


def test_online_gates(monkeypatch):
    monkeypatch.delenv("GXMCP_PLC_READ_ENABLE", raising=False)
    monkeypatch.delenv("GXMCP_PLC_WRITE_ENABLE", raising=False)
    assert plc_online.verify_with_plc()["ok"] is False
    assert plc_online.read_from_plc()["ok"] is False
    for cmd in (1044, 1045, 1043):
        with pytest.raises(gui.GuiError):
            gui._post_online_command(object(), cmd, _token=gui._ONLINE_TOKEN)
    monkeypatch.setenv("GXMCP_PLC_READ_ENABLE", "1")
    with pytest.raises(gui.GuiError):          # read permission does not allow writing
        gui._post_online_command(object(), 1043, _token=gui._ONLINE_TOKEN)
    with pytest.raises(gui.GuiError):          # remote operation is never available
        gui._post_online_command(object(), 1204, _token=gui._ONLINE_TOKEN)
    assert not ({1043, 1044, 1045, 1204} & gui.ALLOWED_COMMANDS)
