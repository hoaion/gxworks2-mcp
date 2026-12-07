"""Block planning for device comments and the one-dialog statement/note batch (no GX needed)."""
from gxworks2_mcp import docs_edit as de


def test_dev_key():
    assert de.dev_key("M0") == ("M", "0")
    assert de.dev_key("X000") == ("X", "0")
    assert de.dev_key("x017") == ("X", "17")
    assert de.dev_key("X1F") == ("X", "1F")
    assert de.dev_key("D0.1") is None
    assert de.dev_key("K4M0") is None


def test_plan_blocks_groups_neighbours():
    blocks, singles = de.plan_blocks(["M5", "M0", "M3", "Y0", "Y1", "M1000", "D0.1"])
    assert ["M0", "M3", "M5"] in blocks
    assert ["Y0", "Y1"] in blocks
    assert ["M1000"] in blocks
    assert singles == ["D0.1"]
    assert de._span(["M0", "M3", "M5"]) == 6


def test_plan_blocks_splits_far_devices():
    blocks, _ = de.plan_blocks(["M0", "M10", "M500"], max_span=128)
    assert blocks == [["M0", "M10"], ["M500"]]


def test_items_forms():
    assert de._items({0: "a", "5": "b"}) == [(0, "a"), (5, "b")]
    assert de._items([{"step": 3, "text": "x"}, {"step": 7}]) == [(3, "x"), (7, "")]
    assert de._items(None) == []


class FakeBatch:
    """Grid rows [type, step, text] of the current tab."""

    def __init__(self, tabs):
        self.tabs = tabs
        self.cur = None
        self.typed = []

    def tab(self, n):
        self.cur = self.tabs[n]

    def rows(self):
        return [list(r) for r in self.cur]

    def delete_row(self, j):
        del self.cur[j]

    def set_text(self, i, text):
        self.typed.append((i, text))
        self.cur[i][2] = text


def test_apply_tab_many_bottom_up_and_skip_same():
    rows = [["", 0, "Start"], ["", None, "line2"], ["", 4, ""], ["", 10, "Old"], ["", 20, "Keep"]]
    b = FakeBatch({de.TAB_STATEMENT: rows})
    res = de._apply_tab(b, de.TAB_STATEMENT, [(2, "Khởi động"), (12, "New"), (20, "Keep")],
                        exact=False)
    assert [r["ok"] for r in res] == [True, True, True]
    assert res[2].get("unchanged")
    assert b.cur == [["", 0, "Khoi dong"], ["", 4, ""], ["", 10, "New"], ["", 20, "Keep"]]
    assert [i for i, _ in b.typed] == [3, 0]           # bottom-up, unchanged row not typed


def test_apply_tab_note_exact_step():
    b = FakeBatch({de.TAB_NOTE: [["", 3, ""], ["", 9, "x"]]})
    res = de._apply_tab(b, de.TAB_NOTE, [(4, "bad"), (9, "y")], exact=True)
    assert not res[0]["ok"] and res[0]["available_steps"] == [3, 9]
    assert res[1]["ok"] and b.cur[1][2] == "y"
