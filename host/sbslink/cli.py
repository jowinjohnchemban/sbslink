"""sbslink command line.

  sbslink ping | scan | status | dump | log | read | shell | service ...

Read-only unless --allow-write is given (service and shell writes only).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from . import service
from .bridge import Bridge, BridgeError
from .sbs import (FORMATTERS, INFO, TELEMETRY, TI_STATUS, Reg, battery_status_flags, read_reg,
                  security_mode, temperature_c)

LOG_DIR = Path(os.environ.get("SBSLINK_LOG_DIR", "logs"))


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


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
    return f"{value} {reg.unit}  (raw 0x{raw:04X})"


def read_all(bridge: Bridge, regs: list[Reg]) -> dict:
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


def print_table(results: dict) -> None:
    for name, r in results.items():
        print(f"  {name:<22} {r.get('text') or '[' + r['error'] + ']'}")


# ---------------------------------------------------------------------------
# Serial port discovery (Windows: COMx, Linux: /dev/ttyUSBx or /dev/ttyACMx)
# ---------------------------------------------------------------------------
# USB-UART chips found on ESP32 boards: Silicon Labs CP210x, WCH CH34x,
# FTDI, Espressif native USB.
KNOWN_USB_VIDS = {0x10C4: "CP210x", 0x1A86: "CH34x", 0x0403: "FTDI", 0x303A: "Espressif USB"}


def candidate_ports():
    from serial.tools import list_ports
    return [p for p in list_ports.comports() if p.vid in KNOWN_USB_VIDS]


def detect_port() -> str:
    ports = candidate_ports()
    if len(ports) == 1:
        return ports[0].device
    if not ports:
        sys.exit("no ESP32 USB serial port found; plug in the bridge or pass --port")
    sys.exit("several candidate ports: " + ", ".join(p.device for p in ports) + "; pass --port")


def cmd_ports() -> None:
    from serial.tools import list_ports
    for p in list_ports.comports():
        tag = f"  <- {KNOWN_USB_VIDS[p.vid]}" if p.vid in KNOWN_USB_VIDS else ""
        print(f"{p.device:<16} {p.description}{tag}")


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
def cmd_ping(b: Bridge, a) -> None:
    print(b.info)


def cmd_scan(b: Bridge, a) -> None:
    found = b.scan()
    print("ACK at: " + (" ".join(f"0x{x:02X}" for x in found) or "none"))


def cmd_status(b: Bridge, a) -> None:
    print_table(read_all(b, TELEMETRY))


def cmd_dump(b: Bridge, a) -> None:
    data = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "bridge": b.info,
        "info": read_all(b, INFO),
        "telemetry": read_all(b, TELEMETRY),
        "ti_status": read_all(b, TI_STATUS),
        "security_mode": security_mode(b),
    }
    for section in ("info", "telemetry", "ti_status"):
        print(f"[{section}]")
        print_table(data[section])
    print(f"[security]\n  mode                   {data['security_mode']}")
    path = Path(a.out) if a.out else LOG_DIR / f"dump-{stamp()}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    print(f"\nSaved {path}")


def cmd_log(b: Bridge, a) -> None:
    path = Path(a.out) if a.out else LOG_DIR / f"telemetry-{stamp()}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = ["time", "elapsed_s"] + [r.name for r in TELEMETRY] + ["temperature_c", "battery_flags", "errors"]
    start = time.monotonic()
    n = 0
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        print(f"Logging every {a.interval}s to {path} (Ctrl+C to stop)")
        try:
            while a.count == 0 or n < a.count:
                t0 = time.monotonic()
                row = {"time": datetime.now().isoformat(timespec="milliseconds"),
                       "elapsed_s": round(t0 - start, 3)}
                errors = []
                for reg in TELEMETRY:
                    try:
                        value, raw = read_reg(b, reg)
                        row[reg.name] = value
                        if reg.name == "temperature":
                            row["temperature_c"] = temperature_c(raw)
                        if reg.name == "battery_status":
                            row["battery_flags"] = " ".join(battery_status_flags(raw))
                    except BridgeError as e:
                        errors.append(f"{reg.name}:{e.code}")
                row["errors"] = " ".join(errors)
                w.writerow(row)
                f.flush()
                n += 1
                print(f"{row['elapsed_s']:>8.1f}s  V={row.get('voltage')}mV  I={row.get('current')}mA  "
                      f"T={row.get('temperature_c')}C  SOC={row.get('relative_soc')}%  "
                      f"FCC={row.get('full_charge_capacity')}  CC={row.get('cycle_count')}  "
                      f"BS=[{row.get('battery_flags', '')}]{'  ERR ' + row['errors'] if errors else ''}")
                time.sleep(max(0.0, a.interval - (time.monotonic() - t0)))
        except KeyboardInterrupt:
            pass
    print(f"Saved {n} samples to {path}")


def cmd_read(b: Bridge, a) -> None:
    cmd = int(a.cmd, 16)
    if a.block:
        data = b.read_block(cmd)
        print(f"0x{cmd:02X} block ({len(data)} bytes): {data.hex(' ').upper()}  {data!r}")
    else:
        w = b.read_word(cmd)
        print(f"0x{cmd:02X} word: 0x{w:04X}  u16={w}  s16={w - 0x10000 if w & 0x8000 else w}")


WRITE_COMMANDS = ("ARM", "WW", "WB")


def cmd_shell(b: Bridge, a) -> None:
    print("Raw bridge protocol. Commands: PING SCAN ADDR RW RB" +
          (" ARM DISARM WW WB" if a.allow_write else "") + ". Empty line to quit.")
    while True:
        try:
            line = input("bridge> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            break
        if line.split()[0].upper() in WRITE_COMMANDS and not a.allow_write:
            print("blocked: write commands need --allow-write")
            continue
        try:
            print("OK " + b.command(line))
        except BridgeError as e:
            print(f"ERR {e}")


def confirm(action: str) -> bool:
    print(f"\nAbout to: {action}\nThis changes gauge state. Back up first with 'sbslink dump'.")
    return input("Type YES to continue: ").strip() == "YES"


def cmd_service(b: Bridge, a) -> None:
    if not a.allow_write:
        sys.exit("service operations need --allow-write")
    descriptions = {
        "unseal": "unseal the gauge with the key in --key-file (one attempt)",
        "seal": "seal the gauge (ManufacturerAccess 0x0030)",
        "df-read": f"select and read DataFlash row {a.row} (selection is a MAC write)",
        "reset-cycles": "zero the DataFlash cycle count (row 21, bytes 23-24)",
        "lt-reset": "clear lifetime data (ManufacturerAccess 0x0028)",
    }
    if not confirm(descriptions[a.op]):
        sys.exit("aborted")
    b.arm()
    try:
        if a.op == "unseal":
            if not a.key_file:
                sys.exit("--key-file required (16-byte key as 32 hex chars)")
            key = bytes.fromhex(Path(a.key_file).read_text().strip())
            print("unsealed" if service.unseal(b, key) else "still sealed - key rejected")
        elif a.op == "seal":
            print("sealed" if service.seal(b) else "seal not confirmed")
        else:
            if not service.is_unsealed(b):
                sys.exit("gauge is sealed - unseal first")
            if a.op == "df-read":
                print(service.read_df_row(b, a.row).hex(" ").upper())
            elif a.op == "reset-cycles":
                backup, after = service.reset_cycle_count(b)
                bpath = LOG_DIR / f"df-row21-backup-{stamp()}.hex"
                bpath.parent.mkdir(parents=True, exist_ok=True)
                bpath.write_text(backup.hex())
                print(f"backup saved to {bpath}; CycleCount() now {after}")
            elif a.op == "lt-reset":
                service.lifetime_data_reset(b)
                print("LifetimeDataReset sent")
    finally:
        b.disarm()


# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sbslink", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", default=os.environ.get("SBSLINK_PORT"),
                   help="serial port (COM3, /dev/ttyUSB0...); default: $SBSLINK_PORT or auto-detect")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--addr", default="0B", help="gauge 7-bit address, hex (default 0B)")
    p.add_argument("--trace", help="append every bridge line to this file")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("ports", help="list serial ports (no bridge needed)")
    sub.add_parser("ping", help="check the bridge").set_defaults(fn=cmd_ping)
    sub.add_parser("scan", help="list ACKing bus addresses").set_defaults(fn=cmd_scan)
    sub.add_parser("status", help="read telemetry once").set_defaults(fn=cmd_status)

    s = sub.add_parser("dump", help="read everything readable, save JSON")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_dump)

    s = sub.add_parser("log", help="log telemetry to CSV")
    s.add_argument("--interval", type=float, default=2.0)
    s.add_argument("--count", type=int, default=0, help="samples (0 = until Ctrl+C)")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_log)

    s = sub.add_parser("read", help="read one command (hex)")
    s.add_argument("cmd")
    s.add_argument("--block", action="store_true")
    s.set_defaults(fn=cmd_read)

    s = sub.add_parser("shell", help="interactive raw protocol")
    s.add_argument("--allow-write", action="store_true")
    s.set_defaults(fn=cmd_shell)

    s = sub.add_parser("service", help="state-changing operations (gated)")
    s.add_argument("op", choices=["unseal", "seal", "df-read", "reset-cycles", "lt-reset"])
    s.add_argument("--allow-write", action="store_true")
    s.add_argument("--key-file", help="file with 32 hex chars (unseal)")
    s.add_argument("--row", type=int, default=21, help="DataFlash row for df-read")
    s.set_defaults(fn=cmd_service)
    return p


def main(argv: list[str] | None = None) -> None:
    a = build_parser().parse_args(argv)
    if a.command == "ports":
        cmd_ports()
        return
    port = a.port or detect_port()
    trace = None
    if a.trace:
        Path(a.trace).parent.mkdir(parents=True, exist_ok=True)
        trace = open(a.trace, "a")
    try:
        with Bridge(port, a.baud, trace=trace) as b:
            if a.addr.upper() != "0B":
                b.set_address(int(a.addr, 16))
            a.fn(b, a)
    except BridgeError as e:
        sys.exit(f"bridge error: {e}")
    finally:
        if trace:
            trace.close()


if __name__ == "__main__":
    main()
