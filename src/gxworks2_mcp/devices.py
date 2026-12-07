"""Device definitions and validation for MELSEC CPUs handled by GX Works2.

Ranges are the factory defaults. For Q/L CPUs most ranges depend on the
PLC parameter "Device" settings, so out-of-range results there are reported
as warnings rather than errors. Ranges can be overridden with a JSON file
(see README, GXMCP_PROFILE_FILE).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

# base: 8 = octal, 10 = decimal, 16 = hex
# kind: "bit" or "word" (T/C/ST are both: contact/coil = bit, current value = word)


@dataclass
class DevSpec:
    base: int
    max: int
    kind: str  # bit | word | timer | counter
    min: int = 0


@dataclass
class CpuProfile:
    name: str
    family: str  # FX | Q | L
    devices: dict[str, DevSpec] = field(default_factory=dict)
    strict: bool = True  # out of range -> error (FX) or warning (Q/L)
    mps_limit: int = 11


def _fx3u() -> CpuProfile:
    d = {
        "X": DevSpec(8, 0o367, "bit"),
        "Y": DevSpec(8, 0o367, "bit"),
        "M": DevSpec(10, 7679, "bit"),
        "SM": DevSpec(10, 0, "bit", 1),  # not used on FX (M8000 style)
        "S": DevSpec(10, 4095, "bit"),
        "T": DevSpec(10, 511, "timer"),
        "C": DevSpec(10, 255, "counter"),
        "D": DevSpec(10, 7999, "word"),
        "R": DevSpec(10, 32767, "word"),
        "V": DevSpec(10, 7, "word"),
        "Z": DevSpec(10, 7, "word"),
        "P": DevSpec(10, 4095, "pointer"),
        "I": DevSpec(10, 899, "pointer"),
        "N": DevSpec(10, 7, "nest"),
    }
    d.pop("SM")
    return CpuProfile("FX3U", "FX", d, True, 11)


def _fx3g() -> CpuProfile:
    p = _fx3u()
    p.name = "FX3G"
    p.devices["X"] = DevSpec(8, 0o177, "bit")
    p.devices["Y"] = DevSpec(8, 0o177, "bit")
    p.devices["T"] = DevSpec(10, 319, "timer")
    p.devices["R"] = DevSpec(10, 23999, "word")
    p.devices["P"] = DevSpec(10, 2047, "pointer")
    return p


def _q() -> CpuProfile:
    d = {
        "X": DevSpec(16, 0x1FFF, "bit"),
        "Y": DevSpec(16, 0x1FFF, "bit"),
        "M": DevSpec(10, 8191, "bit"),
        "L": DevSpec(10, 8191, "bit"),
        "B": DevSpec(16, 0x1FFF, "bit"),
        "F": DevSpec(10, 2047, "bit"),
        "SB": DevSpec(16, 0x7FF, "bit"),
        "SM": DevSpec(10, 2047, "bit"),
        "V": DevSpec(10, 2047, "bit"),  # edge relay on Q/L
        "T": DevSpec(10, 2047, "timer"),
        "ST": DevSpec(10, 0, "timer"),
        "C": DevSpec(10, 1023, "counter"),
        "D": DevSpec(10, 12287, "word"),
        "W": DevSpec(16, 0x1FFF, "word"),
        "SW": DevSpec(16, 0x7FF, "word"),
        "SD": DevSpec(10, 2047, "word"),
        "R": DevSpec(10, 32767, "word"),
        "ZR": DevSpec(10, 4184063, "word"),
        "Z": DevSpec(10, 19, "word"),
        "P": DevSpec(10, 4095, "pointer"),
        "I": DevSpec(10, 255, "pointer"),
        "N": DevSpec(10, 14, "nest"),
    }
    return CpuProfile("Q", "Q", d, False, 16)


def _l() -> CpuProfile:
    p = _q()
    p.name = "L"
    p.family = "L"
    return p


_BUILTIN = {"FX3U": _fx3u, "FX3UC": _fx3u, "FX3G": _fx3g, "FX3GC": _fx3g, "Q": _q, "L": _l}


def list_profiles() -> list[str]:
    names = sorted(_BUILTIN)
    names += sorted(k for k in _load_overrides() if not k.startswith("_") and k not in names)
    return names


def _load_overrides() -> dict:
    path = os.environ.get("GXMCP_PROFILE_FILE")
    if not path or not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def get_profile(name: str) -> CpuProfile:
    key = name.upper().replace("-", "").replace(" ", "")
    # accept full model names like FX3U-32M, Q03UDE, L02CPU
    if key not in _BUILTIN:
        if key.startswith("FX3U") or key.startswith("FX3UC"):
            key = "FX3U"
        elif key.startswith("FX3G"):
            key = "FX3G"
        elif key.startswith("Q"):
            key = "Q"
        elif key.startswith("L"):
            key = "L"
    overrides = _load_overrides()
    if key in _BUILTIN:
        prof = _BUILTIN[key]()
    elif key in overrides and "base" in overrides[key]:
        prof = get_profile(overrides[key]["base"])
        prof.name = key
    else:
        raise ValueError(f"Unknown CPU profile '{name}'. Known: {', '.join(list_profiles())}")
    for dev, spec in overrides.get(key, {}).get("devices", {}).items():
        prof.devices[dev.upper()] = DevSpec(spec.get("base", 10), spec["max"], spec.get("kind", "word"), spec.get("min", 0))
    return prof


# ---------------------------------------------------------------- parsing

_PREFIXES_BY_LEN = ["SM", "SB", "SD", "SW", "ST", "ZR", "X", "Y", "M", "L", "B", "F", "S", "V",
                    "T", "C", "D", "W", "R", "Z", "P", "I", "N"]

_CONST_RE = re.compile(r'^(K-?\d+|H[0-9A-F]+|E-?\d+(\.\d+)?(E[+-]?\d+)?|"[^"]*")$', re.I)
_DIGIT_RE = re.compile(r"^K([1-8])(.+)$", re.I)  # K4M0 digit specification
_INDEX_RE = re.compile(r"^(.+?)(Z\d+|V\d+)$", re.I)


@dataclass
class Operand:
    raw: str
    kind: str  # const | bit | word | timer | counter | pointer | nest | digit | bitofword
    device: str = ""
    number: int = 0


def parse_number(text: str, base: int) -> int:
    return int(text, base)


def split_device(text: str) -> tuple[str, str]:
    t = text.upper()
    for pre in _PREFIXES_BY_LEN:
        if t.startswith(pre) and len(t) > len(pre):
            rest = t[len(pre):]
            if re.fullmatch(r"[0-9A-F]+", rest):
                return pre, rest
    raise ValueError(f"Cannot parse device '{text}'")


def check_operand(text: str, prof: CpuProfile, errors: list[str], warnings: list[str], where: str) -> Operand:
    """Parse one operand and record problems. Returns an Operand (kind 'invalid' on failure)."""
    raw = text.strip()
    up = raw.upper()
    if _CONST_RE.match(raw):
        return Operand(raw, "const")
    m = _DIGIT_RE.match(up)
    if m and not re.fullmatch(r"K-?\d+", up):
        inner = check_operand(m.group(2), prof, errors, warnings, where)
        return Operand(raw, "digit", inner.device, inner.number)
    # index modification: D0Z0 / D0V1
    im = _INDEX_RE.match(up)
    if im and im.group(1) and not up.startswith(("Z", "V")):
        base = check_operand(im.group(1), prof, errors, warnings, where)
        return base
    # bit of word: D0.F (Q/L)
    if "." in up:
        word, bit = up.split(".", 1)
        w = check_operand(word, prof, errors, warnings, where)
        if not re.fullmatch(r"[0-9A-F]", bit):
            errors.append(f"{where}: bit number in '{raw}' must be 0-F")
        if prof.family == "FX":
            warnings.append(f"{where}: '{raw}' bit-of-word is only supported on newer FX3 firmware; check your CPU")
        return Operand(raw, "bitofword", w.device, w.number)
    try:
        dev, num_txt = split_device(up)
    except ValueError:
        errors.append(f"{where}: cannot recognise operand '{raw}'")
        return Operand(raw, "invalid")
    # FX special relays M8000+/D8000+ are valid
    spec = prof.devices.get(dev)
    if spec is None:
        errors.append(f"{where}: device type '{dev}' does not exist on {prof.name}")
        return Operand(raw, "invalid", dev)
    try:
        if spec.base == 8 and re.search(r"[89A-F]", num_txt):
            raise ValueError
        num = int(num_txt, spec.base)
    except ValueError:
        b = {8: "octal (0-7)", 10: "decimal", 16: "hexadecimal"}[spec.base]
        errors.append(f"{where}: '{raw}' - {dev} numbers are {b} on {prof.name}")
        return Operand(raw, "invalid", dev)
    special = prof.family == "FX" and dev in ("M", "D") and 8000 <= num <= 8511
    if not special and not (spec.min <= num <= spec.max):
        rng = f"{dev}{_fmt(spec.min, spec.base)}-{dev}{_fmt(spec.max, spec.base)}"
        msg = f"{where}: '{raw}' is outside the default range {rng} for {prof.name}"
        (errors if prof.strict else warnings).append(msg + ("" if prof.strict else " (check PLC parameter device settings)"))
    return Operand(raw, spec.kind, dev, num)


def _fmt(n: int, base: int) -> str:
    return {8: format(n, "o"), 10: str(n), 16: format(n, "X")}[base]
