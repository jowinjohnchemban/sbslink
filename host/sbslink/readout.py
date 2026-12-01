"""Shared read/format helpers used by the CLI and the GUI."""

from __future__ import annotations

import time
from datetime import datetime

from .bridge import Bridge, BridgeError
from .chips import ChipFamily
from .sbs import FORMATTERS, INFO, TELEMETRY, Reg, battery_status_flags, read_reg, temperature_c

# USB-UART chips found on ESP32 boards: Silicon Labs CP210x, WCH CH34x,
# FTDI, Espressif native USB.
KNOWN_USB_VIDS = {0x10C4: "CP210x", 0x1A86: "CH34x", 0x0403: "FTDI", 0x303A: "Espressif USB"}


def list_ports(only_known: bool = False):
    from serial.tools import list_ports as lp
    ports = list(lp.comports())
    return [p for p in ports if p.vid in KNOWN_USB_VIDS] if only_known else ports


def fmt(reg: Reg, value, raw) -> str:
    if reg.name == "temperature":
        c = temperature_c(raw)
        return f"{c:.1f} C (raw 0x{raw:04X})" if c is not None else f"INVALID (raw 0x{raw:04X})"
    if reg.name in FORMATTERS:
        return FORMATTERS[reg.name](raw)
    if reg.kind == "str":
        return repr(value)
    if reg.kind == "hex":
        return f"0x{value:0{len(raw) * 2}X} ({len(raw)} bytes)"
    if reg.kind == "x16":
        return f"0x{raw:04X}"
    return f"{value} {reg.unit}  (raw 0x{raw:04X})"


def telemetry_regs(chip: ChipFamily) -> list[Reg]:
    return TELEMETRY + chip.telemetry


def read_all(bridge: Bridge, regs: list[Reg]) -> dict:
    """{name: {cmd, value, raw, text} or {cmd, error}} for each register."""
    out = {}
    for reg in regs:
        try:
            value, raw = read_reg(bridge, reg)
            out[reg.name] = {"cmd": f"0x{reg.cmd:02X}", "value": value,
                             "raw": raw.hex() if isinstance(raw, bytes) else raw,
                             "text": fmt(reg, value, raw)}
        except BridgeError as e:
            out[reg.name] = {"cmd": f"0x{reg.cmd:02X}", "error": str(e)}
    return out


def sample(bridge: Bridge, regs: list[Reg], start: float) -> tuple[dict, list[str]]:
    """One telemetry sample as a flat row (for CSV/plots) plus read errors."""
    t = time.monotonic()
    row = {"time": datetime.now().isoformat(timespec="milliseconds"),
           "elapsed_s": round(t - start, 3)}
    errors = []
    for reg in regs:
        try:
            value, raw = read_reg(bridge, reg)
            row[reg.name] = value
            if reg.name == "temperature":
                row["temperature_c"] = temperature_c(raw)
            elif reg.name == "battery_status":
                row["battery_flags"] = " ".join(battery_status_flags(raw))
        except BridgeError as e:
            errors.append(f"{reg.name}:{e.code}")
    row["errors"] = " ".join(errors)
    return row, errors


def csv_columns(regs: list[Reg]) -> list[str]:
    return ["time", "elapsed_s"] + [r.name for r in regs] + ["temperature_c", "battery_flags", "errors"]


def read_mac_status(bridge: Bridge, chip: ChipFamily) -> dict:
    """Status via ManufacturerAccess queries; on TI gauges these work while sealed."""
    out = {}
    for name, sub in chip.mac_status.items():
        try:
            data = chip.mac_read(bridge, sub)
            value = int.from_bytes(data, "little") if data else 0
            out[name] = {"cmd": f"MAC 0x{sub:04X}", "value": value, "raw": data.hex(),
                         "text": f"0x{value:0{max(len(data), 1) * 2}X} ({len(data)} bytes)"}
        except BridgeError as e:
            out[name] = {"cmd": f"MAC 0x{sub:04X}", "error": str(e)}
    return out


def dump(bridge: Bridge, chip: ChipFamily) -> dict:
    data = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "bridge": getattr(bridge, "info", ""),
        "chip_family": chip.key,
        "info": read_all(bridge, INFO),
        "telemetry": read_all(bridge, telemetry_regs(chip)),
    }
    if chip.status:
        data["chip_status"] = read_all(bridge, chip.status)
    if chip.mac_status and chip.mac_read:
        data["mac_status"] = read_mac_status(bridge, chip)
    if chip.security_mode:
        data["security_mode"] = chip.security_mode(bridge)
    return data
