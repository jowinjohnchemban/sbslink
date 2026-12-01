"""Smart Battery (SBS) and TI gauge command map and decoders.

TI publishes no BQ30472 manual; values follow the bq30z50-R1/bq30z55-R1
Technical Reference (SLUU852A). See docs/protocol.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .bridge import Bridge, BridgeError

TEMP_RAW_MIN = 2231  # -50 C in 0.1 K
TEMP_RAW_MAX = 3731  # +100 C


@dataclass(frozen=True)
class Reg:
    name: str
    cmd: int
    kind: str            # "u16" | "s16" | "str" | "hex"
    unit: str = ""
    note: str = ""


# Readable while SEALED
TELEMETRY = [
    Reg("temperature", 0x08, "u16", "0.1K"),
    Reg("voltage", 0x09, "u16", "mV"),
    Reg("current", 0x0A, "s16", "mA", "+ = charging"),
    Reg("average_current", 0x0B, "s16", "mA"),
    Reg("relative_soc", 0x0D, "u16", "%"),
    Reg("remaining_capacity", 0x0F, "u16", "mAh"),
    Reg("full_charge_capacity", 0x10, "u16", "mAh"),
    Reg("charging_current", 0x14, "u16", "mA"),
    Reg("charging_voltage", 0x15, "u16", "mV"),
    Reg("battery_status", 0x16, "u16", "flags"),
    Reg("cycle_count", 0x17, "u16", "cycles"),
    Reg("cell1_voltage", 0x3F, "s16", "mV"),
    Reg("cell2_voltage", 0x3E, "s16", "mV"),
    Reg("cell3_voltage", 0x3D, "s16", "mV"),
    Reg("cell4_voltage", 0x3C, "s16", "mV"),
]

INFO = [
    Reg("manufacturer_name", 0x20, "str"),
    Reg("device_name", 0x21, "str"),
    Reg("device_chemistry", 0x22, "str"),
    Reg("design_capacity", 0x18, "u16", "mAh"),
    Reg("design_voltage", 0x19, "u16", "mV"),
    Reg("specification_info", 0x1A, "u16"),
    Reg("manufacture_date", 0x1B, "u16"),
    Reg("serial_number", 0x1C, "u16"),
]

# N/A (NACK) while SEALED
TI_STATUS = [
    Reg("safety_alert", 0x50, "hex"),
    Reg("safety_status", 0x51, "hex"),
    Reg("pf_alert", 0x52, "hex"),
    Reg("pf_status", 0x53, "hex"),
    Reg("operation_status", 0x54, "hex"),
    Reg("charging_status", 0x55, "hex"),
    Reg("gauging_status", 0x56, "hex"),
    Reg("manufacturing_status", 0x57, "hex"),
]


def read_reg(bridge: Bridge, reg: Reg):
    """Return (value, raw) or raise BridgeError. raw is int or bytes."""
    if reg.kind in ("u16", "s16"):
        raw = bridge.read_word(reg.cmd)
        value = raw - 0x10000 if reg.kind == "s16" and raw & 0x8000 else raw
        return value, raw
    raw = bridge.read_block(reg.cmd)
    if reg.kind == "str":
        return raw.decode("ascii", errors="replace").rstrip("\x00"), raw
    return int.from_bytes(raw, "little") if raw else 0, raw


# ---------------------------------------------------------------------------
# Decoders
# ---------------------------------------------------------------------------
def temperature_c(raw: int) -> float | None:
    """0.1 K -> C, or None for an implausible sample."""
    if not TEMP_RAW_MIN <= raw <= TEMP_RAW_MAX:
        return None
    return round(raw / 10 - 273.15, 2)


BATTERY_STATUS_BITS = [
    (15, "OCA", "over-charged alarm"),
    (14, "TCA", "terminate-charge alarm"),
    (12, "OTA", "over-temperature alarm"),
    (11, "TDA", "terminate-discharge alarm"),
    (9, "RCA", "remaining-capacity alarm"),
    (8, "RTA", "remaining-time alarm"),
    (7, "INIT", "initialized"),
    (6, "DSG", "discharging / not charging"),
    (5, "FC", "fully charged"),
    (4, "FD", "fully discharged"),
]
ERROR_CODES = ["OK", "Busy", "Reserved", "Unsupported", "AccessDenied",
               "Overflow/Underflow", "BadSize", "UnknownError"]


def battery_status_flags(raw: int) -> list[str]:
    flags = [name for bit, name, _ in BATTERY_STATUS_BITS if raw & (1 << bit)]
    ec = raw & 0x0F
    flags.append(f"EC={ERROR_CODES[ec] if ec < len(ERROR_CODES) else ec}")
    return flags


def manufacture_date(raw: int) -> str:
    """Day + Month*32 + (Year-1980)*512 (SBS spec; SLUU852A prints *256, a typo)."""
    return f"{1980 + (raw >> 9):04d}-{(raw >> 5) & 0x0F:02d}-{raw & 0x1F:02d}"


SEC_MODES = {0b11: "SEALED", 0b01: "UNSEALED", 0b10: "FULL ACCESS", 0b00: "RESERVED"}


def security_mode(bridge: Bridge) -> str:
    """OperationStatus SEC1,SEC0 (bits 9:8). NACK while sealed -> SEALED (inferred)."""
    try:
        raw = bridge.read_block(0x54)
    except BridgeError:
        return "SEALED (inferred: OperationStatus not readable)"
    if len(raw) < 2:
        return "UNKNOWN"
    return SEC_MODES[(int.from_bytes(raw[:2], "little") >> 8) & 0b11]


FORMATTERS: dict[str, Callable[[int], str]] = {
    "battery_status": lambda r: f"0x{r:04X} [{' '.join(battery_status_flags(r))}]",
    "manufacture_date": manufacture_date,
    "serial_number": lambda r: f"{r} (0x{r:04X})",
    "specification_info": lambda r: f"0x{r:04X}",
}
