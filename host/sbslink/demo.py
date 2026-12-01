"""Developer demo mode: a simulated bridge and battery pack, for building and
testing sbslink (GUI work, screenshots, CI) without hardware. Not shown to end
users unless explicitly enabled:

    sbslink --port demo --chip auto dump
    sbslink gui --demo          (or SBSLINK_DEMO=1): adds "DEMO" to the port list

The simulator speaks the bridge's text protocol (docs/bridge-protocol.md), so
everything above the serial line runs for real: parsing, chip detection,
decoding, logging and the GUI. The pack is a sealed 3-cell TI bq30z-family
laptop pack, discharging, partly worn. Cell 2 sags slowly over a ~3 minute
cycle and trips TerminateDischargeAlarm (TDA) near the bottom, so alarm
handling can be seen. All values are made up.
"""

from __future__ import annotations

import math
import os
import random
import time
from typing import IO

from .bridge import Bridge, BridgeError

DEMO_PORT = "demo"
DEMO_INFO = "SBSLINK-BRIDGE 2 ADDR=0B ARMED=0 FW=demo DEMO"
GAUGE_ADDR = 0x0B

# BatteryStatus bits (SBS 1.1, 5.1.21)
TDA, INIT, DSG = 0x0800, 0x0080, 0x0040


def is_demo(port: str | None) -> bool:
    return bool(port) and port.strip().lower().split(" ")[0] == DEMO_PORT


class SimPack:
    """State of the simulated pack; values change with wall-clock time."""

    DESIGN_CAPACITY = 5450   # mAh
    FULL_CHARGE = 4120       # mAh: ~76 % health
    CYCLES = 742
    DEVICE_TYPE = 0x0550     # made up; not in any family's known DeviceType table

    def __init__(self, seed: int | None = None):
        self.t0 = time.monotonic()
        self.rng = random.Random(seed)
        self.last_mq: int | None = None

    # -- physics-ish --------------------------------------------------------
    def _t(self) -> float:
        return time.monotonic() - self.t0

    def soc(self) -> float:
        return max(5.0, 71.0 - self._t() / 40)          # slow discharge

    def current_ma(self) -> int:
        return int(-1240 + 90 * math.sin(self._t() / 7) + self.rng.uniform(-25, 25))

    def cells_mv(self) -> list[int]:
        base = 3600 + 6 * self.soc()                     # ~3.6-4.03 V
        sag = 330 * (0.5 - 0.5 * math.cos(2 * math.pi * self._t() / 180))  # cell 2 dips
        noise = lambda: self.rng.uniform(-3, 3)          # noqa: E731
        return [int(base + 8 + noise()), int(base - sag + noise()), int(base - 5 + noise())]

    def temp_dk(self) -> int:  # 0.1 K
        return int((30.5 + 2.0 * (1 - math.exp(-self._t() / 120)) + self.rng.uniform(-0.1, 0.1) + 273.15) * 10)

    def status(self) -> int:
        bits = INIT | DSG
        if min(self.cells_mv()) < 3400:
            bits |= TDA
        return bits

    # -- SBS registers ------------------------------------------------------
    def word(self, cmd: int) -> int | None:
        soc = self.soc()
        rem = int(self.FULL_CHARGE * soc / 100)
        cur = self.current_ma()
        cells = self.cells_mv()
        words = {
            0x00: 0x0000,                       # ManufacturerAccess read-back (bq30z answers on 0x23)
            0x03: 0x6001,                       # BatteryMode
            0x08: self.temp_dk(),
            0x09: sum(cells),
            0x0A: cur & 0xFFFF,
            0x0B: (cur + 15) & 0xFFFF,
            0x0C: 2,
            0x0D: round(soc),
            0x0E: round(soc * self.FULL_CHARGE / self.DESIGN_CAPACITY),
            0x0F: rem,
            0x10: self.FULL_CHARGE,
            0x11: min(0xFFFE, int(rem / max(1, -cur) * 60)),
            0x12: min(0xFFFE, int(rem / 1240 * 60)),
            0x13: 0xFFFF,                       # not charging
            0x14: 0,
            0x15: 12600,
            0x16: self.status(),
            0x17: self.CYCLES,
            0x18: self.DESIGN_CAPACITY,
            0x19: 11100,
            0x1A: 0x0031,
            0x1B: 15 + 6 * 32 + (2017 - 1980) * 512,   # 2017-06-15
            0x1C: 0x0D3A,
            0x3C: 0,                            # 3S pack: cell 4 unused
            0x3D: cells[2],
            0x3E: cells[1],
            0x3F: cells[0],
        }
        return words.get(cmd)

    def block(self, cmd: int) -> bytes | None:
        if cmd == 0x20:
            return b"SBSLink Demo"
        if cmd == 0x21:
            return b"SIM-3S1P"
        if cmd == 0x22:
            return b"LION"
        if cmd == 0x23:                         # ManufacturerData: answer to the last MAC query
            return self._mac_answer(self.last_mq)
        return None                             # 0x44, 0x50-0x57 ...: NACK (sealed bq30z)

    def _mac_answer(self, sub: int | None) -> bytes | None:
        if sub == 0x0001:
            return self.DEVICE_TYPE.to_bytes(2, "little")
        if sub == 0x0002:
            return self.DEVICE_TYPE.to_bytes(2, "little") + bytes.fromhex("0102 0017 0003 00 0000")
        if sub == 0x0003:
            return (0x00A1).to_bytes(2, "little")
        if sub == 0x0054:                       # OperationStatus: SEC1,SEC0 = 1,1 (sealed)
            return (0x00000307).to_bytes(4, "little")
        if sub is not None and 0x0050 <= sub <= 0x0057:
            return bytes(4)                     # no safety / PF flags
        return None


def _mac_query_allowed(sub: int) -> bool:   # mirrors firmware main.c
    return 0x0001 <= sub <= 0x0003 or 0x0050 <= sub <= 0x0057


class DemoBridge(Bridge):
    """Drop-in Bridge that talks to SimPack instead of a serial port."""

    def __init__(self, port: str = DEMO_PORT, baud: int = 115200, timeout: float = 1.0,
                 trace: IO[str] | None = None, seed: int | None = None):
        self.trace = trace
        self.ser = None
        self.sim = SimPack(seed)
        self.addr = GAUGE_ADDR
        self.info = DEMO_INFO

    def close(self) -> None:
        pass

    def command(self, line: str) -> str:
        return self._command(line)

    def _command(self, line: str) -> str:
        self._log(">", line)
        reply = self._handle(line.strip())
        self._log("<", reply)
        time.sleep(0.004)                        # roughly the real round trip
        if reply == "OK" or reply.startswith("OK "):
            return reply[3:]
        parts = reply.split(" ", 2)
        raise BridgeError(parts[1], parts[2] if len(parts) > 2 else "")

    def _handle(self, line: str) -> str:
        parts = line.upper().split()
        if not parts:
            return "ERR SYNTAX empty"
        op, args = parts[0], parts[1:]
        try:
            if op == "PING":
                return f"OK SBSLINK-BRIDGE 2 ADDR={self.addr:02X} ARMED=0 FW=demo DEMO"
            if op == "SCAN":
                return f"OK {GAUGE_ADDR:02X}"
            if op == "ADDR":
                self.addr = int(args[0], 16)
                return "OK"
            if op in ("ARM", "WW", "WB"):
                return "ERR WRITES_DISABLED demo bridge is read-only"
            if op == "DISARM":
                return "OK"
            if op == "MQ":
                sub = int(args[0], 16)
                if not _mac_query_allowed(sub):
                    return "ERR NOTALLOWED not a read-only query subcommand"
                if self.addr != GAUGE_ADDR:
                    return "ERR NACK not acknowledged"
                self.sim.last_mq = sub
                return "OK"
            if op in ("RW", "RB"):
                cmd = int(args[0], 16)
                if self.addr != GAUGE_ADDR:
                    return "ERR NACK not acknowledged"
                if op == "RW":
                    v = self.sim.word(cmd)
                    return "ERR NACK not acknowledged" if v is None else f"OK {v:04X}"
                data = self.sim.block(cmd)
                if data is None:
                    return "ERR NACK not acknowledged"
                return f"OK {len(data):02X} {data.hex().upper()}".rstrip()
        except (IndexError, ValueError):
            return "ERR SYNTAX bad arguments"
        return "ERR SYNTAX unknown command"


def enabled() -> bool:
    """Whether the GUI offers the demo port (developer opt-in)."""
    return os.environ.get("SBSLINK_DEMO", "").strip() not in ("", "0")


def open_bridge(port: str, baud: int = 115200, trace: IO[str] | None = None) -> Bridge:
    """Real bridge for a serial port, simulated one for 'demo'."""
    if is_demo(port):
        return DemoBridge(trace=trace)
    return Bridge(port, baud, trace=trace)
