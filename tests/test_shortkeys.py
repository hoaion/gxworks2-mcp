"""0.5.2: Ctrl+arrow line drawing in _GridTyper, rung navigation keys, Verify detail parsing."""
from gxworks2_mcp import gui, layout, devices, plc_online


class _FakeTyper(gui._GridTyper):
    """_GridTyper without GX Works2: records the keys it would send."""

    def __init__(self, ctrl=True):
        self.sent, self.row, self.log, self.delay = [], 0, [], 0
        self.use_ctrl_lines = ctrl
        self.keys = lambda k, **kw: self.sent.append(k)

    def _check(self, step):
        pass

    def line_box(self, key, prefix, count, what):
        self.sent.append(("BOX", key, count))


def _grid(program):
    p = layout.plan(program, devices.get_profile("FX3U"))
    assert p["ok"], p
    return p["grids"][0]


def test_hline_uses_ctrl_right_per_cell(monkeypatch):
    monkeypatch.setattr(gui.time, "sleep", lambda s: None)
    t = _FakeTyper()
    t.hline(0, 1, 3)
    assert t.sent == ["^{RIGHT}^{RIGHT}^{RIGHT}"]


def test_vlines_ctrl_down_column_by_column(monkeypatch):
    monkeypatch.setattr(gui.time, "sleep", lambda s: None)
    t = _FakeTyper()
    t.vlines({(0, 1), (1, 1), (0, 3)})
    downs = [k for k in t.sent if k == "^{DOWN}"]
    assert len(downs) == 3
    # (0,1) -> (1,1) is drawn straight on: no cursor move between the two Ctrl+Down
    i = t.sent.index("^{DOWN}")
    assert t.sent[i + 1] == "^{DOWN}"
    assert t.row == 1                        # after the last Ctrl+Down at row 0 -> row 1


def test_dialog_fallback(monkeypatch):
    monkeypatch.setattr(gui.time, "sleep", lambda s: None)
    t = _FakeTyper(ctrl=False)
    t.hline(0, 1, 4)
    t.vlines({(0, 2)})
    assert ("BOX", "{F9}", 4) in t.sent and ("BOX", "+{F9}", 1) in t.sent
    assert "^{DOWN}" not in t.sent


def test_branched_rung_has_no_input_boxes(monkeypatch):
    monkeypatch.setattr(gui.time, "sleep", lambda s: None)
    t = _FakeTyper()
    t.type_cell = lambda text, is_coil: t.sent.append(("CELL", text))
    t.new_row = lambda: t.sent.append("NEWROW")
    t.rung(_grid("LD X0\nOR X1\nLD X2\nOR X3\nANB\nOUT Y0"))
    assert not any(isinstance(k, tuple) and k[0] == "BOX" for k in t.sent)
    assert "^{DOWN}" in t.sent


def test_online_keys_not_in_safe_keys():
    # Shift+F4 = online program change (writes the PLC), F3 = monitor, Shift+Enter = modify value
    for k in ("SHIFT+F4", "F3", "SHIFT+F3", "SHIFT+ENTER", "ALT+F3"):
        assert k not in gui.SAFE_KEYS


def test_parse_verify_detail(tmp_path):
    rows = ['"Verify Source:proj"', '"    -> MAIN"', '"Verify Result:There were 2 parts not matched."',
            '"Line"\t"Step"\t"Verify Source"\t"Step"\t"Verify Destination"\t"Verify Result"',
            '"1"\t"0"\t"LD X000"\t"0"\t"LD X000"\t"Match"',
            '"2"\t"1"\t"OUT Y000"\t"1"\t"OUT Y001"\t"Unmatch"',
            '"3"\t"2"\t"LD X060"\t""\t""\t"Source Only"',
            '"4"\t"3"\t"END"\t"2"\t"END"\t"Match"']
    p = tmp_path / "d.csv"
    p.write_bytes(("\r\n".join(rows) + "\r\n").encode("utf-16"))
    d = plc_online.parse_verify_detail(str(p))
    assert d["detail_summary"] == "There were 2 parts not matched."
    assert d["lines_compared"] == 4 and d["lines_different"] == 2
    assert [x["result"] for x in d["differences"]] == ["Unmatch", "Source Only"]
    assert d["differences"][0]["dest"] == "OUT Y001" and not d["differences_truncated"]
