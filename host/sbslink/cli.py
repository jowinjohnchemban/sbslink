"""sbslink command line.

  sbslink ports | chips | gui | ping | scan | detect | status | dump | log | read | shell | service ...

Standard SBS commands work on any gauge. --chip adds a chip family's extra
registers, security state and service operations (see 'sbslink chips').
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

from .bridge import Bridge, BridgeError
from .chips import FAMILIES, ChipFamily, get_family
from .demo import open_bridge
from .detect import Detection, detect
from .readout import KNOWN_USB_VIDS, csv_columns, dump, list_ports, read_all, sample, telemetry_regs

LOG_DIR = Path(os.environ.get("SBSLINK_LOG_DIR", "logs"))
# Commands whose output depends on the chip family; only these run auto-detection.
CHIP_COMMANDS = {"status", "dump", "log", "service"}


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def print_table(results: dict) -> None:
    for name, r in results.items():
        print(f"  {name:<22} {r.get('text') or '[' + r['error'] + ']'}")


# ---------------------------------------------------------------------------
# Serial port discovery (Windows: COMx, Linux: /dev/ttyUSBx or /dev/ttyACMx)
# ---------------------------------------------------------------------------
def detect_port() -> str:
    ports = list_ports(only_known=True)
    if len(ports) == 1:
        return ports[0].device
    if not ports:
        sys.exit("no ESP32 USB serial port found; plug in the bridge or pass --port")
    sys.exit("several candidate ports: " + ", ".join(p.device for p in ports) + "; pass --port")


def cmd_ports() -> None:
    for p in list_ports():
        tag = f"  <- {KNOWN_USB_VIDS[p.vid]}" if p.vid in KNOWN_USB_VIDS else ""
        print(f"{p.device:<16} {p.description}{tag}")


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
def cmd_ping(b: Bridge, a) -> None:
    print(b.command("PING"))   # a live round trip, not the cached hello


def cmd_scan(b: Bridge, a) -> None:
    found = b.scan()
    print("ACK at: " + (" ".join(f"0x{x:02X}" for x in found) or "none"))


def cmd_wait(b: Bridge, a) -> None:
    """Poll the gauge until it answers: for waking a pack on a charger or debugging wiring.

    Success needs two consecutive plausible Voltage (0x09) reads, so a noisy bus
    that produces stray ACKs is not mistaken for a gauge.
    """
    addr = a.addr
    print(f"Waiting for a gauge at 0x{addr:02X} (Ctrl+C to stop)...")
    start = time.monotonic()
    good = 0
    tries = 0
    try:
        while a.timeout == 0 or time.monotonic() - start < a.timeout:
            tries += 1
            elapsed = time.monotonic() - start
            try:
                mv = b.read_word(0x09)
                good = good + 1 if 0 < mv < 0xFFFF else 0
                if good >= 2:
                    print(f"Gauge answered after {elapsed:.0f}s: Voltage = {mv} mV. "
                          f"Next: sbslink --chip auto dump")
                    return
            except BridgeError as e:
                if e.code == "PORT":
                    raise
                good = 0
                if tries % 10 == 1:
                    found = " ".join(f"0x{x:02X}" for x in b.scan()) or "none"
                    print(f"{elapsed:6.0f}s  no answer ({e.code}); bus scan: {found}")
            time.sleep(a.interval)
    except KeyboardInterrupt:
        sys.exit("stopped")
    sys.exit(f"no answer after {a.timeout:.0f}s; check wiring (docs/wiring.md) or wake the pack on its charger")


def cmd_keys() -> None:
    from . import keyring

    path = keyring.keyring_path()
    print(f"Keyring: {path}" + ("" if path.exists() else "  (not created yet)"))
    try:
        entries = keyring.load(path)
    except ValueError as e:
        sys.exit(str(e))
    for e in entries:
        print(f"  {e.family:<10} {e.kind:<12} {keyring.masked(e.key):<8} {e.label}")
    if not entries:
        print("  no keys. Add lines like:\n"
              "    ti-bq40z  unseal  12345678                          my-label\n"
              "    ti-bq30z  unseal  00112233445566778899AABBCCDDEEFF  my-label")
    print("Use with: sbslink --chip <family> service unseal --allow-write --key @<label>  (or --key ring)")


def cmd_chips() -> None:
    for f in FAMILIES.values():
        ops = ", ".join(f.service_ops) or "none"
        pad = " " * 11
        print(f"{f.key:<10} {f.title}\n{pad}parts: {f.parts}\n{pad}source: {f.source}\n"
              f"{pad}service ops: {ops}\n")
    print("auto       detect the family on connect (sbslink detect --query)")


def print_detection(d: Detection) -> None:
    for k, v in d.strings.items():
        print(f"  {k:<22} {v!r}")
    for line in d.evidence:
        print(f"  - {line}")
    if d.firmware:
        print(f"  firmware version       {d.firmware}")
    print(f"Result: {d.summary()}")


def cmd_detect(b: Bridge, a) -> None:
    d = detect(b, query=a.query)
    print_detection(d)
    if not a.query and d.confidence in ("none", "low"):
        print("Tip: add --query to send the documented DeviceType query (a ManufacturerAccess read request).")


def cmd_status(b: Bridge, a) -> None:
    print_table(read_all(b, telemetry_regs(a.chip)))


def cmd_dump(b: Bridge, a) -> None:
    data = dump(b, a.chip)
    for section in ("info", "telemetry", "chip_status", "mac_status"):
        if section in data:
            print(f"[{section}]")
            print_table(data[section])
    if "security_mode" in data:
        print(f"[security]\n  mode                   {data['security_mode']}")
    path = Path(a.out) if a.out else LOG_DIR / f"dump-{stamp()}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    print(f"\nSaved {path}")


def cmd_log(b: Bridge, a) -> None:
    path = Path(a.out) if a.out else LOG_DIR / f"telemetry-{stamp()}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    regs = telemetry_regs(a.chip)
    start = time.monotonic()
    n = 0
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=csv_columns(regs))
        w.writeheader()
        print(f"Logging every {a.interval}s to {path} (Ctrl+C to stop)")
        try:
            while a.count == 0 or n < a.count:
                t0 = time.monotonic()
                row, errors = sample(b, regs, start)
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
    cmd = a.cmd
    if a.block:
        data = b.read_block(cmd)
        print(f"0x{cmd:02X} block ({len(data)} bytes): {data.hex(' ').upper()}  {data!r}")
    else:
        w = b.read_word(cmd)
        print(f"0x{cmd:02X} word: 0x{w:04X}  u16={w}  s16={w - 0x10000 if w & 0x8000 else w}")


WRITE_COMMANDS = ("ARM", "WW", "WB")


def cmd_shell(b: Bridge, a) -> None:
    print("Raw bridge protocol. Commands: PING SCAN ADDR RW RB MQ" +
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
    chip: ChipFamily = a.chip
    if not chip.service_ops:
        sys.exit(f"chip family {chip.key!r} has no service operations; pick one with --chip (see 'sbslink chips')")
    op = chip.service_ops.get(a.op)
    if not op:
        sys.exit(f"{chip.key} service operations: {', '.join(chip.service_ops)}")
    if not a.allow_write:
        sys.exit("service operations need --allow-write")
    # Validate everything that doesn't need writes before asking for YES or arming.
    if op.check:
        op.check(a)
    if op.needs_unsealed and not (chip.is_unsealed and chip.is_unsealed(b)):
        sys.exit("gauge is sealed - unseal first (sbslink --chip ... service unseal --allow-write)")
    if not confirm(op.description):
        sys.exit("aborted")
    a.log_dir = str(LOG_DIR)
    b.arm()
    try:
        print(op.run(b, a))
    finally:
        b.disarm()


# ---------------------------------------------------------------------------
def _hex(limit: int, what: str):
    """argparse type: hex number ('17', '0x17') in 0..limit, with a clear error otherwise."""
    def parse(text: str) -> int:
        try:
            value = int(text, 16)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{what} must be hex, e.g. 0B or 0x0B (got {text!r})") from None
        if not 0 <= value <= limit:
            raise argparse.ArgumentTypeError(f"{what} must be 0x00-0x{limit:02X} (got {text!r})")
        return value
    return parse


class _VersionAction(argparse.Action):
    """--version, resolved lazily so normal runs don't ask git for the commit."""

    def __call__(self, parser, namespace, values, option_string=None):
        from .buildinfo import version_string
        print(f"sbslink {version_string()}")
        parser.exit()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sbslink", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action=_VersionAction, nargs=0, help="show version and build commit, then exit")
    p.add_argument("--port", default=os.environ.get("SBSLINK_PORT"),
                   help="serial port (COM3, /dev/ttyUSB0...); default: $SBSLINK_PORT or auto-detect")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--addr", type=_hex(0x7F, "address"), default=0x0B,
                   help="gauge 7-bit address, hex (default 0B)")
    p.add_argument("--trace", help="append every bridge line to this file")
    p.add_argument("--chip", default=os.environ.get("SBSLINK_CHIP", "auto"),
                   help="chip family, or 'auto' to detect it (default: $SBSLINK_CHIP or 'auto'; "
                        "use 'sbs' for standard commands only, with no ManufacturerAccess queries). "
                        "List with 'sbslink chips'")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("ports", help="list serial ports (no bridge needed)")
    sub.add_parser("chips", help="list supported chip families (no bridge needed)")
    sub.add_parser("keys", help="show your local keyring (no bridge needed)")
    s = sub.add_parser("gui", help="open the desktop GUI")
    s.add_argument("--demo", action="store_true", help="developer: open connected to a simulated pack (no hardware)")
    sub.add_parser("ping", help="check the bridge").set_defaults(fn=cmd_ping)
    sub.add_parser("scan", help="list ACKing bus addresses").set_defaults(fn=cmd_scan)

    s = sub.add_parser("wait", help="poll until the gauge answers (waking a pack, checking wiring)")
    s.add_argument("--interval", type=float, default=1.0, help="seconds between attempts")
    s.add_argument("--timeout", type=float, default=0, help="give up after N seconds (0 = never)")
    s.set_defaults(fn=cmd_wait)

    s = sub.add_parser("detect", help="identify the gauge chip family")
    s.add_argument("--query", action="store_true",
                   help="also send the documented DeviceType query (ManufacturerAccess read request)")
    s.set_defaults(fn=cmd_detect)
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
    s.add_argument("cmd", type=_hex(0xFF, "command"), help="SBS command code, hex (e.g. 17)")
    s.add_argument("--block", action="store_true")
    s.set_defaults(fn=cmd_read)

    s = sub.add_parser("shell", help="interactive raw protocol")
    s.add_argument("--allow-write", action="store_true")
    s.set_defaults(fn=cmd_shell)

    s = sub.add_parser("service", help="state-changing operations (gated)")
    s.add_argument("op", help="operation; depends on --chip (see 'sbslink chips')")
    s.add_argument("--allow-write", action="store_true")
    s.add_argument("--key", help="key as hex text; 'default' (factory default printed in the TRM, "
                                 "where one exists); '@label' (your keyring); 'ring' (try every "
                                 "keyring key for this family). See 'sbslink keys'")
    s.add_argument("--key-file", help="file holding the key (keeps it out of shell history)")
    s.add_argument("--row", type=int, default=21, help="DataFlash row for df-read")
    s.set_defaults(fn=cmd_service)
    return p


def main(argv: list[str] | None = None) -> None:
    a = build_parser().parse_args(argv)
    if a.command == "ports":
        cmd_ports()
        return
    if a.command == "chips":
        cmd_chips()
        return
    if a.command == "keys":
        cmd_keys()
        return
    if a.command == "gui":
        if a.chip:
            os.environ["SBSLINK_CHIP"] = a.chip
        from .gui import main as gui_main
        gui_main(["--demo"] if a.demo else [])
        return
    auto = a.chip == "auto"
    a.chip = FAMILIES["sbs"] if auto else get_family(a.chip)
    port = a.port or detect_port()
    trace = None
    if a.trace:
        Path(a.trace).parent.mkdir(parents=True, exist_ok=True)
        trace = open(a.trace, "a")
    try:
        with open_bridge(port, a.baud, trace=trace) as b:
            if a.addr != 0x0B:
                b.set_address(a.addr)
            if auto and a.command in CHIP_COMMANDS:
                d = detect(b, query=True)
                if d.family and d.confidence in ("medium", "high"):
                    a.chip = FAMILIES[d.family]
                print(f"[auto] {d.summary()}" + ("" if a.chip.key != "sbs" or not d.family
                                                 else "; confidence too low, using sbs"), file=sys.stderr)
            a.fn(b, a)
    except BridgeError as e:
        sys.exit(f"bridge error: {e}")
    finally:
        if trace:
            trace.close()


if __name__ == "__main__":
    main()
