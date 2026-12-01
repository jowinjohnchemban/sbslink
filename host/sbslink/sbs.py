"""Standard Smart Battery commands (Smart Battery Data Specification v1.1).

These work on any SBS-compliant gauge. Vendor-specific commands live in
sbslink.chips. See docs/gauges/sbs.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .bridge import Bridge

TEMP_RAW_MIN = 2231  # -50 C in 0.1 K
TEMP_RAW_MAX = 3731  # +100 C


@dataclass(frozen=True)
class Reg:
    name: str
    cmd: int
    kind: str            # "u16" | "s16" | "x16" (hex word) | "str" | "hex" (block)
    unit: str = ""
    note: str = ""


TELEMETRY = [
    Reg("temperature", 0x08, "u16", "0.1K"),
    Reg("voltage", 0x09, "u16", "mV"),
    Reg("current", 0x0A, "s16", "mA", "+ = charging"),
    Reg("average_current", 0x0B, "s16", "mA"),
    Reg("max_error", 0x0C, "u16", "%"),
    Reg("relative_soc", 0x0D, "u16", "%"),
    Reg("absolute_soc", 0x0E, "u16", "%"),
    Reg("remaining_capacity", 0x0F, "u16", "mAh"),
    Reg("full_charge_capacity", 0x10, "u16", "mAh"),
    Reg("run_time_to_empty", 0x11, "u16", "min"),
    Reg("average_time_to_empty", 0x12, "u16", "min"),
    Reg("average_time_to_full", 0x13, "u16", "min"),
    Reg("charging_current", 0x14, "u16", "mA"),
    Reg("charging_voltage", 0x15, "u16", "mV"),
    Reg("battery_status", 0x16, "u16", "flags"),
    Reg("cycle_count", 0x17, "u16", "cycles"),
]

INFO = [
    Reg("manufacturer_name", 0x20, "str"),
    Reg("device_name", 0x21, "str"),
    Reg("device_chemistry", 0x22, "str"),
    Reg("battery_mode", 0x03, "u16", "flags"),
    Reg("design_capacity", 0x18, "u16", "mAh"),
    Reg("design_voltage", 0x19, "u16", "mV"),
    Reg("specification_info", 0x1A, "u16"),
    Reg("manufacture_date", 0x1B, "u16"),
    Reg("serial_number", 0x1C, "u16"),
]


def read_reg(bridge: Bridge, reg: Reg):
    """Return (value, raw) or raise BridgeError. raw is int or bytes."""
    if reg.kind in ("u16", "s16", "x16"):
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
    """Day + Month*32 + (Year-1980)*512 (SBS spec; TI SLUU852A prints *256, a typo)."""
    return f"{1980 + (raw >> 9):04d}-{(raw >> 5) & 0x0F:02d}-{raw & 0x1F:02d}"


BATTERY_MODE_BITS = [
    (15, "CAPM", "capacity in 10 mWh"),
    (14, "CHGM", "charger broadcasts off"),
    (13, "AM", "alarm broadcasts off"),
    (9, "PB", "primary battery"),
    (8, "CC", "conditioning cycle enabled"),
    (7, "CF", "condition flag: relearn requested"),
    (1, "PBS", "primary/secondary supported"),
    (0, "ICC", "internal charge controller"),
]


def battery_mode_flags(raw: int) -> list[str]:
    return [name for bit, name, _ in BATTERY_MODE_BITS if raw & (1 << bit)]


FORMATTERS: dict[str, Callable[[int], str]] = {
    "battery_status": lambda r: f"0x{r:04X} [{' '.join(battery_status_flags(r))}]",
    "battery_mode": lambda r: f"0x{r:04X} [{' '.join(battery_mode_flags(r))}]",
    "manufacture_date": manufacture_date,
    "serial_number": lambda r: f"{r} (0x{r:04X})",
    "specification_info": lambda r: f"0x{r:04X}",
}
