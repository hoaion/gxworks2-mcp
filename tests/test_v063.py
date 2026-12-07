"""v0.6.3: new project, keep-everything answers, simulator snapshots and watch."""
import pytest

from gxworks2_mcp import gui, simdev


def test_new_and_write_mode_commands_allowed_online_not():
    assert gui.CMD_PROJECT_NEW in gui.ALLOWED_COMMANDS and gui.CMD_WRITE_MODE in gui.ALLOWED_COMMANDS
    assert not ({1043, 1044, 1045, 1204} & gui.ALLOWED_COMMANDS)


def test_series_and_type():
    assert gui._series_for("FX3U") == ("FXCPU", "FX3U")
    assert gui._series_for("Q03UDE")[0] == "QCPU (Q mode)"
    assert gui._series_for("L26")[0] == "LCPU"
    fx = ["FX0/FX0S", "FX3G/FX3GC", "FX3U/FX3UC", "FX3S"]
    assert gui._pick_type(fx, "FX3U") == "FX3U/FX3UC"
    assert gui._pick_type(fx, "FX3GC") == "FX3G/FX3GC"
    assert gui._pick_type(["Q03UD", "Q03UDE", "Q03UDV"], "Q03UDE") == "Q03UDE"
    assert gui._pick_type(fx, "FX9") is None
    with pytest.raises(gui.GuiError):
        gui._series_for("S7-1200")


def test_keep_answer_never_discards():
    save_q = {"text": ["Do you want to save the project?"], "buttons": ["&Yes", "&No", "Cancel"]}
    disc_q = {"text": ["...unconverted ladders... Do you want to discard unconverted ladders to continue?"],
              "buttons": ["&Yes", "&No"]}
    assert gui._keep_answer(save_q) == "cancel"
    assert gui._keep_answer(disc_q) == "no"
    assert gui._keep_answer({"text": ["Something?"], "buttons": ["&Yes", "&No"]}) is None


def test_digit_and_hex_classify():
    assert simdev.classify("K2Y0") == ("digit", "Y", "0", 2)
    assert simdev.classify("x1f")[0] == "bit"            # Q hex input
    with pytest.raises(simdev.SimError):
        simdev.classify("M1F")                            # M is decimal
    with pytest.raises(simdev.SimError):
        simdev.classify("K2D0")


def test_plan_groups_neighbouring_bits_into_one_block():
    p = simdev._Plan(["Y0", "Y1", "Y4", "K2Y0", "M0", "D0", "T200", "D10:32"], "FX3U")
    assert p.units[0] == "B:Y0"                           # Y0..Y7 = one block read
    assert sum(u.startswith("B:Y") for u in p.units) == 1
    # Y0 block = 0b10011 (Y0, Y1, Y4 on), M0 block = 1, D0, TS200, TN200, D10, D11
    vals = {"B:Y0": 0b10011, "B:M0": 1, "G:D0": 0xFFFF, "G:TS200": 1, "G:TN200": 7,
            "G:D10": 0x0000, "G:D11": 0x0001}
    csv = ",".join(str(vals[u]) for u in p.units)
    r = p.decode(csv)
    assert r["Y0"] is True and r["Y1"] is True and r["Y4"] is True
    assert r["K2Y0"] == 0b10011 and r["M0"] is True and r["D0"] == -1
    assert r["T200"] == {"on": True, "value": 7} and r["D10:32"] == 65536


def test_plan_octal_block_boundary():
    p = simdev._Plan(["Y0", "Y17", "Y20"], "FX3U")        # Y17 = 15th point, Y20 = 16th
    assert p.units == ["B:Y0", "B:Y20"]
    p = simdev._Plan(["X0", "X10"], "Q")                  # hex on Q: X10 = 16th point
    assert p.units == ["B:X0", "B:X10"]


def test_decode_error():
    p = simdev._Plan(["D0"], "FX3U")
    with pytest.raises(simdev.SimError):
        p.decode("E-123")


def test_summarize_and_check_blink():
    ch, t, v = [], 0, False
    ch.append((0, {"Y0": False, "Y1": False}))
    for _ in range(10):
        t += 80
        v = not v
        ch.append((t, {"Y0": v, "Y1": v}))
    s = simdev.summarize(ch, ["Y0", "Y1"])
    assert s["Y0"]["changes"] == 10
    assert s["Y0"]["on_ms"]["avg"] == 80 and s["Y0"]["off_ms"]["avg"] == 80
    assert s["Y0"]["period_ms"]["avg"] == 160
    assert s["_together"]["always_equal"]
    res = {"devices": s, "resolution_ms": 5}
    assert simdev.check_watch(res, {"Y0": {"on_ms": 80, "off_ms": 80, "min_changes": 8}}, 10) == {}
    bad = simdev.check_watch(res, {"Y0": {"on_ms": 500}}, 10)
    assert "Y0.on_ms" in bad
    # the simulator's resolution widens the tolerance
    assert simdev.check_watch({"devices": s, "resolution_ms": 200}, {"Y0": {"on_ms": 200}}, 10) == {}


def test_summarize_out_of_step():
    ch = [(0, {"Y0": False, "Y1": False}), (50, {"Y0": True, "Y1": False}),
          (100, {"Y0": True, "Y1": True})]
    s = simdev.summarize(ch, ["Y0", "Y1"])
    assert s["_together"] == {"with": "Y0", "always_equal": False, "different": ["Y1"]}


def test_instructions_compact_and_mention_new_tools():
    from gxworks2_mcp import server
    assert len(server.INSTRUCTIONS) < 4000              # Codex copies it into every tool description
    for k in ("gx_new_project", "watch", "save_current", "computer-use"):
        assert k in server.INSTRUCTIONS
