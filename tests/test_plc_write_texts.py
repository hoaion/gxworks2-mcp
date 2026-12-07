"""The question texts GX Works2 really showed (FX3U, RS-232C) must be recognised."""
from gxworks2_mcp import plc_write

REAL_STOP = ("The CPU status must be STOP to perform a write operation.\nWould you like to perform "
             "write operation?\n\nCaution:\nThe programmable controller operation and control of "
             "devices will stop.\nPlease ensure the system is safe before proceeding.")
REAL_RUN = ("The CPU status is currently STOP.\nWould you like to perform a remote-RUN?\n\n\nCaution:\n"
            "The programmable controller operation status will be changed.")


def norm(t):
    return t.lower().replace("-", " ")


def test_real_stop_question():
    assert any(k in norm(REAL_STOP) for k in plc_write.STOP_Q)
    assert not any(k in norm(REAL_STOP) for k in plc_write.RUN_Q)


def test_real_run_question():
    assert any(k in norm(REAL_RUN) for k in plc_write.RUN_Q)
    assert not any(k in norm(REAL_RUN) for k in plc_write.STOP_Q)


def test_program_size_and_capacity_parsing():
    texts = ["Program Size", "75 Steps", "IDC_STATIC_AKI_UP", "16,000 Steps"]
    assert plc_write._program_size(texts) == 75
