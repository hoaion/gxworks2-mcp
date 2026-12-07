"""Read/write devices of the running GX Simulator2 and run test scenarios.

Uses MX Component's ActProgType through a long-lived 32-bit PowerShell helper (sim_bridge.ps1),
because MX Component V4 is a 32-bit COM server and this server runs on 64-bit Python.
The helper fixes the connection type to GX Simulator2, so it can never reach a real PLC.

Device names
- bit devices (X, Y, M, S, L, SM...)    -> true/false          e.g. "X0", "M100"
- word devices (D, R, W, SD...)         -> int (signed 16-bit) e.g. "D0"; "D0:32" = D0+D1 as 32-bit
- timers / counters "T0", "C5"          -> {"on": contact, "value": current value}
  ("TN0"/"TS0"/"CN5"/"CS5" read one part only)
"""
from __future__ import annotations

import os
import re
import subprocess
import threading
from .abort import time  # sleep() stops on Esc (abort.py)

PS32 = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), r"SysWOW64\WindowsPowerShell\v1.0\powershell.exe")
SCRIPT = os.path.join(os.path.dirname(__file__), "sim_bridge.ps1")

CPU_CODES = {  # MX Component ActCpuType (ActDefine.h)
    "FX3U": 0x208, "FX3UC": 0x208, "FX3G": 0x209, "FX3GC": 0x209, "FX3S": 0x20A,
    "FX2N": 0x205, "FX1N": 0x207, "FX1S": 0x206,
    "Q03UDE": 0x90, "L26": 0xA4, "L26-BT": 0xA2,
}

BIT_DEVS = {"X", "Y", "M", "S", "L", "B", "F", "SM", "SB", "TS", "CS", "TC", "CC"}
WORD_DEVS = {"D", "R", "W", "SD", "SW", "TN", "CN", "Z", "V", "ZR"}
_DEV = re.compile(r"^([A-Z]{1,2})([0-9A-F]+)(?::(32))?$")
_DIGIT = re.compile(r"^K([1-8])([A-Z])([0-9A-F]+)$")       # K2Y0 = Y0..Y7 as one number
BLOCK_DEVS = {"X", "Y", "M", "S", "L", "B", "F"}             # read 16 points at once (atomic)


class SimError(RuntimeError):
    pass


def cpu_code(cpu: str) -> int:
    env = os.environ.get("GXMCP_SIM_CPU_CODE")
    if env:
        return int(env, 0)
    c = cpu.upper().replace("CPU", "")
    for k, v in CPU_CODES.items():
        if c.startswith(k):
            return v
    raise SimError(f"No MX Component CPU code for '{cpu}'. Set GXMCP_SIM_CPU_CODE (see ActDefine.h).")


def classify(name: str):
    """'T0' -> ('timer','T',0,None) ; 'D0:32' -> ('word','D',0,32) ; 'X10' -> ('bit','X',10,None)."""
    nm = name.strip().upper()
    d = _DIGIT.match(nm)
    if d:
        if d.group(2) not in BLOCK_DEVS:
            raise SimError(f"'{name}': digit specification works with X, Y, M, S, L, B, F")
        return ("digit", d.group(2), d.group(3), int(d.group(1)))
    m = _DEV.match(nm)
    decimal = re.match(r"^[A-Z]{1,2}\d+(:32)?$", nm)
    if not m or (not decimal and m.group(1) not in ("X", "Y", "B", "W")):   # hex: Q/L X/Y/B/W only
        raise SimError(f"'{name}' is not a device name like X0, Y10, M100, D0, D0:32, T0, C5, K2Y0")
    dev, num, w = m.group(1), m.group(2), m.group(3)
    if dev in ("T", "C"):
        if w:
            raise SimError("':32' is only for word devices")
        return ("timer" if dev == "T" else "counter", dev, num, None)
    if dev in BIT_DEVS:
        if w:
            raise SimError("':32' is only for word devices")
        return ("bit", dev, num, None)
    if dev in WORD_DEVS:
        return ("word", dev, num, 32 if w else None)
    raise SimError(f"unknown device type '{dev}'")


class Bridge:
    def __init__(self, cpu: int):
        if not os.path.isfile(PS32):
            raise SimError("32-bit PowerShell not found (SysWOW64)")
        self.cpu = cpu
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.p = subprocess.Popen(
            [PS32, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", SCRIPT,
             "-Cpu", str(cpu)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, bufsize=1, creationflags=flags)
        self.lock = threading.Lock()
        first = self._readline(20)
        parts = first.split()
        if not parts or parts[0] != "OPEN":
            self.close()
            raise SimError(f"simulator bridge did not start: {first!r}")
        try:                                       # From AGY review: malformed first line
            rc = int(parts[1])
        except (IndexError, ValueError):
            self.close()
            raise SimError(f"simulator bridge did not start: {first!r}")
        if rc != 0:
            self.close()
            if rc == -1:
                raise SimError("MX Component (ActProgType) is not installed/registered")
            raise SimError(f"cannot connect to GX Simulator2 (MX error 0x{rc & 0xFFFFFFFF:08X}). "
                           "Start the simulation first (gx_sim_start).")

    def _readline(self, timeout: float) -> str:
        out: list[str] = []

        def rd():
            out.append(self.p.stdout.readline())

        t = threading.Thread(target=rd, daemon=True)
        t.start()
        t.join(timeout)
        if not out:
            self.close()
            raise SimError("simulator bridge did not answer")
        return out[0].strip()

    def alive(self) -> bool:
        return self.p.poll() is None

    def call(self, line: str) -> tuple[int, int]:
        with self.lock:
            if not self.alive():
                raise SimError("simulator bridge stopped")
            self.p.stdin.write(line + "\n")
            self.p.stdin.flush()
            ans = self._readline(10).split()
        if len(ans) != 3 or ans[0] != "R":
            raise SimError(f"bad bridge answer {ans!r}")
        return int(ans[1]), int(ans[2])

    def raw(self, line: str, timeout: float = 10) -> str:
        """Send one command and return the answer line as it is (SNAP / WATCH)."""
        with self.lock:
            if not self.alive():
                raise SimError("simulator bridge stopped")
            self.p.stdin.write(line + "\n")
            self.p.stdin.flush()
            return self._readline(timeout)

    def close(self):
        try:
            if self.p.poll() is None:
                try:
                    self.p.stdin.write("QUIT\n")
                    self.p.stdin.flush()
                except Exception:
                    pass
                try:
                    self.p.wait(2)
                except Exception:
                    self.p.kill()
        except Exception:
            pass


_bridge: Bridge | None = None


def _sim_pid():
    try:
        from . import gui
        return gui.simulator_pid()
    except Exception:
        return None


def bridge(cpu: str) -> Bridge:
    global _bridge
    code = cpu_code(cpu)
    pid = _sim_pid()
    # a bridge opened against an earlier simulator instance (stopped/restarted, maybe by
    # another session) no longer reaches the running one: reopen it
    if _bridge is not None and (not _bridge.alive() or _bridge.cpu != code
                                or getattr(_bridge, "sim_pid", None) != pid):
        _bridge.close()
        _bridge = None
    if _bridge is None:
        _bridge = Bridge(code)
        _bridge.sim_pid = pid
    return _bridge


def reset():
    global _bridge
    if _bridge is not None:
        _bridge.close()
    _bridge = None


def _get(b: Bridge, dev: str) -> int:
    rc, v = b.call(f"GET {dev}")
    if rc != 0:
        raise SimError(f"read {dev} failed (MX error 0x{rc & 0xFFFFFFFF:08X})")
    return v


def _set(b: Bridge, dev: str, v: int):
    rc, _ = b.call(f"SET {dev} {int(v)}")
    if rc != 0:
        raise SimError(f"write {dev} failed (MX error 0x{rc & 0xFFFFFFFF:08X})")


def _s16(v: int) -> int:
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def _s32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def _base(dev: str, cpu: str) -> int:
    """Number base of a device address: FX X/Y octal, Q/L X/Y hex, B/W hex, others decimal."""
    if dev in ("X", "Y"):
        return 8 if cpu.upper().startswith("FX") else 16
    if dev in ("B", "W", "SB", "SW"):
        return 16
    return 10


def _fmt(dev: str, idx: int, cpu: str) -> str:
    b = _base(dev, cpu)
    return dev + (format(idx, "o") if b == 8 else format(idx, "X") if b == 16 else str(idx))


class _Plan:
    """How to read a list of device names in ONE bridge round trip.

    Bits of block-readable types are grouped: up to 16 neighbouring points come from one
    ReadDeviceBlock word, so Y0..Y4 (or K2Y0) are one consistent snapshot instead of five
    reads that may fall into different scans."""

    def __init__(self, names: list[str], cpu: str):
        self.units: list[str] = []
        self.getters: dict = {}
        bits: dict[str, set[int]] = {}
        parsed = []
        for name in names:
            key = name.strip().upper()
            kind, dev, num, w = classify(key)
            parsed.append((key, kind, dev, num, w))
            if kind == "bit" and dev in BLOCK_DEVS:
                bits.setdefault(dev, set()).add(int(num, _base(dev, cpu)))
            elif kind == "digit":
                i0 = int(num, _base(dev, cpu))
                bits.setdefault(dev, set()).update(range(i0, i0 + 4 * w))
        self.block_of: dict[tuple[str, int], tuple[int, int]] = {}   # (dev, idx) -> (unit, bit)
        for dev, idxs in bits.items():
            start = None
            for i in sorted(idxs):
                if start is None or i >= start + 16:
                    start = i
                    self.units.append(f"B:{_fmt(dev, start, cpu)}")
                self.block_of[(dev, i)] = (len(self.units) - 1, i - start)
        for key, kind, dev, num, w in parsed:
            if kind == "bit" and dev in BLOCK_DEVS:
                self.getters[key] = self._bit(dev, int(num, _base(dev, cpu)))
            elif kind == "digit":
                i0 = int(num, _base(dev, cpu))
                self.getters[key] = self._digits([self._bit(dev, i0 + k) for k in range(4 * w)])
            elif kind in ("timer", "counter"):
                p = "T" if kind == "timer" else "C"
                self.getters[key] = self._timer(self._get(f"{p}S{num}"), self._get(f"{p}N{num}"))
            elif kind == "bit":
                u = self._get(f"{dev}{num}")
                self.getters[key] = lambda v, u=u: bool(v[u])
            elif w == 32:
                lo = self._get(f"{dev}{num}")
                hi = self._get(_fmt(dev, int(num, _base(dev, cpu)) + 1, cpu))
                self.getters[key] = lambda v, lo=lo, hi=hi: _s32(((v[hi] & 0xFFFF) << 16) | (v[lo] & 0xFFFF))
            else:
                u = self._get(f"{dev}{num}")
                self.getters[key] = lambda v, u=u: _s16(v[u])

    def _bit(self, dev: str, idx: int):
        u, k = self.block_of[(dev, idx)]
        return lambda v: bool((v[u] >> k) & 1)

    @staticmethod
    def _digits(parts):
        return lambda v: sum(int(f(v)) << k for k, f in enumerate(parts))

    @staticmethod
    def _timer(s, n):
        return lambda v: {"on": bool(v[s]), "value": _s16(v[n])}

    def _get(self, dev: str) -> int:
        self.units.append(f"G:{dev}")
        return len(self.units) - 1

    def decode(self, csv: str) -> dict:
        vals = []
        for i, x in enumerate(csv.split(",")):
            if x.startswith("E"):
                raise SimError(f"read {self.units[i][2:]} failed (MX error 0x{int(x[1:]) & 0xFFFFFFFF:08X})")
            vals.append(int(x))
        return {k: g(vals) for k, g in self.getters.items()}


def read(devices: list[str], cpu: str = "FX3U") -> dict:
    """Current values of devices, read as ONE snapshot (one round trip to the helper;
    neighbouring bits come from the same 16-bit block read)."""
    _require_sim()
    b = bridge(cpu)
    plan = _Plan(devices, cpu)
    ans = b.raw("SNAP " + " ".join(plan.units))
    if not ans.startswith("S "):
        raise SimError(f"bad bridge answer {ans!r}")
    return plan.decode(ans[2:])


def write(values: dict, cpu: str = "FX3U") -> dict:
    """Set devices in the simulator: bits true/false, words ints, "T0" = timer current value,
    "K2Y0" = a number spread over Y0..Y7."""
    _require_sim()
    b = bridge(cpu)
    done = {}
    for name, val in values.items():
        kind, dev, num, w = classify(name)
        if kind == "bit":
            on = val if isinstance(val, bool) else str(val).strip().upper() in ("1", "ON", "TRUE")
            _set(b, f"{dev}{num}", 1 if on else 0)
            done[name.upper()] = on
            continue
        if isinstance(val, bool):
            raise SimError(f"{name} is a word/timer device: give a number")
        iv = int(val)
        if kind == "digit":
            i0 = int(num, _base(dev, cpu))
            for k in range(4 * w):
                _set(b, _fmt(dev, i0 + k, cpu), (iv >> k) & 1)
        elif kind in ("timer", "counter"):
            _set(b, f"{'T' if kind == 'timer' else 'C'}N{num}", iv)
        elif w == 32:
            _set(b, f"{dev}{num}", iv & 0xFFFF)
            _set(b, _fmt(dev, int(num, _base(dev, cpu)) + 1, cpu), (iv >> 16) & 0xFFFF)
        else:
            if not -32768 <= iv <= 65535:
                raise SimError(f"{name}: {iv} does not fit 16 bits (use {name}:32)")
            _set(b, f"{dev}{num}", iv)
        done[name.upper()] = iv
    return {"ok": True, "written": done, "readback": read(list(values), cpu)}


# ------------------------------------------------------------------ watching (timing)

def _stats(xs: list[int]) -> dict | None:
    if not xs:
        return None
    return {"min": min(xs), "avg": round(sum(xs) / len(xs), 1), "max": max(xs), "count": len(xs)}


def summarize(changes: list, names: list[str]) -> dict:
    """changes: [(t_ms, {dev: value}), ...], the first entry = starting state. Per device:
    number of changes; for bits the lengths of complete ON / OFF phases and the period (ms)."""
    out: dict = {}
    for n in names:
        seq: list = []
        for t, vals in changes:
            if not seq or seq[-1][1] != vals[n]:
                seq.append((t, vals[n]))
        d: dict = {"changes": len(seq) - 1, "start": seq[0][1], "end": seq[-1][1]}
        if isinstance(seq[0][1], bool):
            on, off = [], []
            for (t1, v1), (t2, _) in zip(seq[1:], seq[2:]):         # complete phases only
                (on if v1 else off).append(t2 - t1)
            rises = [t for t, v in seq[1:] if v]
            d["on_ms"], d["off_ms"] = _stats(on), _stats(off)
            d["period_ms"] = _stats([b - a for a, b in zip(rises, rises[1:])])
            d["change_times_ms"] = [t for t, _ in seq[1:]][:30]
        else:
            d["values"] = [[t, v] for t, v in seq][:30]
        out[n] = d
    bits = [n for n in names if isinstance(out[n]["start"], bool)]
    if len(bits) > 1:
        ref = [vals[bits[0]] for _, vals in changes]
        diff = [n for n in bits[1:] if [vals[n] for _, vals in changes] != ref]
        out["_together"] = {"with": bits[0], "always_equal": not diff, "different": diff}
    return out


def watch(devices: list[str], seconds: float = 2.0, cpu: str = "FX3U") -> dict:
    """Sample devices as fast as possible for `seconds` inside the 32-bit helper (no round
    trip per sample) and report each change with its time (ms), the ON/OFF phase lengths and
    period of bits, and whether the bits always switched together."""
    _require_sim()
    seconds = max(0.1, min(float(seconds), 60.0))
    b = bridge(cpu)
    scan = scan_ms(b, cpu)
    plan = _Plan(devices, cpu)
    ans = b.raw(f"WATCH {int(seconds * 1000)} " + " ".join(plan.units), timeout=seconds + 15)
    parts = ans.split(" ", 3)
    if len(parts) < 4 or parts[0] != "W":
        raise SimError(f"bad bridge answer {ans[:80]!r}")
    samples, elapsed = int(parts[1]), int(parts[2])
    changes = []
    for entry in parts[3].split(";"):
        t, csv = entry.split(":", 1)
        changes.append((int(t), plan.decode(csv)))
    sample = round(elapsed / max(samples, 1), 1)
    out = {"ok": True, "seconds": round(elapsed / 1000, 2), "samples": samples,
           "sample_ms": sample, "sim_scan_ms": scan,
           "resolution_ms": round((scan or 0) + sample),
           "devices": summarize(changes, list(plan.getters))}
    if scan and scan >= 20:
        out["note"] = (f"GX Simulator2 runs this program with a {scan:g} ms scan and each read takes "
                       f"~{sample:g} ms: times are only accurate to about +/-{out['resolution_ms']} ms "
                       "here. Shorter times (e.g. a 10 ms timer K8 = 80 ms) cannot be measured "
                       "exactly in the simulator; check the timer constants in the program for "
                       "those, the real PLC runs them correctly.")
    return out


def scan_ms(b: "Bridge", cpu: str) -> float | None:
    """Current scan time of the simulated CPU in ms (FX: D8010 in 0.1 ms, Q/L: SD520 ms)."""
    try:
        if cpu.upper().startswith("FX"):
            ans = b.raw("SNAP G:D8010")
            return int(ans[2:]) / 10 if ans.startswith("S ") and not ans[2:].startswith("E") else None
        ans = b.raw("SNAP G:SD520 G:SD521")
        if ans.startswith("S ") and "E" not in ans[2:]:
            ms, us = (int(x) for x in ans[2:].split(","))
            return ms + us / 1000
    except Exception:
        pass
    return None


def check_watch(res: dict, expect: dict, tol: float = 0.25) -> dict:
    """expect: {"Y0": {"on_ms": 80, "off_ms": 80, "period_ms": 160, "min_changes": 4, "end": true}}.
    tol: allowed difference in ms, or a fraction of the expected time when < 1; never smaller
    than the measurement resolution (simulator scan + sampling time). The AVERAGE phase length is
    compared. Returns failures."""
    bad: dict = {}
    res_ms = res.get("resolution_ms") or 0
    for dev, exp in expect.items():
        d = res["devices"].get(dev.strip().upper())
        if d is None:
            bad[dev] = "not watched"
            continue
        if not isinstance(exp, dict):
            exp = {"end": exp}
        for k, want in exp.items():
            if k in ("on_ms", "off_ms", "period_ms"):
                st = d.get(k)
                lim = max(tol * want if tol < 1 else tol, res_ms)
                if st is None:
                    bad[f"{dev}.{k}"] = {"expected": want, "actual": None,
                                         "why": "no complete phase (watch longer?)"}
                elif abs(st["avg"] - want) > lim:
                    bad[f"{dev}.{k}"] = {"expected": want, "tolerance": round(lim, 1), "actual": st}
            elif k == "min_changes":
                if d["changes"] < want:
                    bad[f"{dev}.changes"] = {"expected": f">= {want}", "actual": d["changes"]}
            elif k == "end":
                if not _matches(d["end"], want):
                    bad[f"{dev}.end"] = {"expected": want, "actual": d["end"]}
            else:
                bad[f"{dev}.{k}"] = "unknown check: use on_ms, off_ms, period_ms, min_changes, end"
    return bad


def _require_sim():
    from . import gui
    if not gui.simulator_running():
        reset()
        raise SimError("GX Simulator2 is not running. Call gx_sim_start first.")


# ------------------------------------------------------------------ scenarios

def _matches(actual, expected) -> bool:
    if isinstance(actual, dict):                       # timer/counter
        if isinstance(expected, dict):
            return all(_matches(actual.get(k), v) for k, v in expected.items())
        if isinstance(expected, bool):
            return actual["on"] == expected
        return _matches(actual["value"], expected)
    if isinstance(expected, bool) or isinstance(actual, bool):
        return bool(actual) == bool(expected)
    if isinstance(expected, str):
        m = re.match(r"^\s*(>=|<=|!=|>|<|==)?\s*(-?\d+)\s*$", expected)
        if not m:
            return False
        op, n = m.group(1) or "==", int(m.group(2))
        return {"==": actual == n, "!=": actual != n, ">": actual > n, "<": actual < n,
                ">=": actual >= n, "<=": actual <= n}[op]
    return actual == expected


def run_test(steps: list[dict], cpu: str = "FX3U", stop_on_fail: bool = False) -> dict:
    """steps: {"set": {...}} | {"wait": seconds} |
              {"expect": {...}, "within": seconds (poll until met), "name": "..."} |
              {"watch": ["Y0", "Y1"], "seconds": 2, "expect": {"Y0": {"on_ms": 80, "off_ms": 80}},
               "together": true, "tolerance": 20 (ms; or a fraction <1, default 0.25)}.
    Each "expect" reads all its devices in ONE snapshot.
    Expected values: true/false, numbers, or strings like ">= 30" / "< 5"; timers accept
    true/false (contact), a number (current value) or {"on":..,"value":..}."""
    _require_sim()
    results = []
    t0 = time.time()
    for i, st in enumerate(steps, 1):
        if "set" in st:
            write(st["set"], cpu)
            results.append({"step": i, "set": st["set"]})
        elif "wait" in st:
            time.sleep(float(st["wait"]))
            results.append({"step": i, "wait": st["wait"]})
        elif "watch" in st:
            names = st["watch"] if isinstance(st["watch"], list) else [st["watch"]]
            res = watch(names, float(st.get("seconds", 2)), cpu)
            bad = check_watch(res, st.get("expect", {}), float(st.get("tolerance", st.get("tolerance_ms", 0.25))))
            tg = res["devices"].get("_together")
            if st.get("together") and tg and not tg["always_equal"]:
                bad["together"] = tg
            r = {"step": i, "name": st.get("name", f"watch {i}"), "pass": not bad,
                 "watch": res["devices"], "sample_ms": res["sample_ms"],
                 "sim_scan_ms": res["sim_scan_ms"], "resolution_ms": res["resolution_ms"]}
            if res.get("note"):
                r["note"] = res["note"]
            if bad:
                r["failed"] = bad
            results.append(r)
            if bad and stop_on_fail:
                break
        elif "expect" in st:
            within = float(st.get("within", 0))
            deadline = time.time() + within
            while True:
                actual = read(list(st["expect"]), cpu)
                # From AGY review: read() keys are name.strip().upper(); use the same key here
                bad = {k: {"expected": v, "actual": actual[k.strip().upper()]}
                       for k, v in st["expect"].items() if not _matches(actual[k.strip().upper()], v)}
                if not bad or time.time() >= deadline:
                    break
                time.sleep(0.1)
            r = {"step": i, "name": st.get("name", f"check {i}"), "pass": not bad, "actual": actual}
            if bad:
                r["failed"] = bad
            results.append(r)
            if bad and stop_on_fail:
                break
        else:
            raise SimError(f"step {i}: needs 'set', 'wait', 'expect' or 'watch'")
    checks = [r for r in results if "pass" in r]
    return {"ok": all(r["pass"] for r in checks), "passed": sum(r["pass"] for r in checks),
            "failed": sum(not r["pass"] for r in checks), "seconds": round(time.time() - t0, 1),
            "steps": results}
