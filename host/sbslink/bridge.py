"""Serial transport for the sbslink-bridge firmware (see docs/bridge-protocol.md)."""

from __future__ import annotations

import time
from datetime import datetime
from typing import IO

import serial


class BridgeError(Exception):
    """An ERR reply from the bridge, or no valid reply at all."""

    def __init__(self, code: str, text: str = ""):
        super().__init__(f"{code} {text}".strip())
        self.code = code
        self.text = text


class Bridge:
    """One request line out, one OK/ERR line back. Other lines are ignored."""

    def __init__(self, port: str, baud: int = 115200, timeout: float = 1.0,
                 trace: IO[str] | None = None):
        self.trace = trace
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = baud
        self.ser.timeout = timeout
        # Keep DTR/RTS released so opening the port doesn't reset the ESP32.
        self.ser.dtr = False
        self.ser.rts = False
        try:
            self.ser.open()
        except serial.SerialException as e:
            text = str(e)
            if "FileNotFoundError" in text or "No such file" in text:   # Windows / Linux wording
                why = "not found. Is the bridge plugged in? See 'sbslink ports'"
            elif "PermissionError" in text or "Access is denied" in text or "busy" in text.lower():
                why = "is in use by another program (serial monitor, another sbslink window)"
            else:
                why = f"could not be opened ({text})"
            raise BridgeError("PORT", f"{port} {why}") from e
        self._sync()

    # -- context manager -------------------------------------------------
    def __enter__(self) -> "Bridge":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        if self.ser.is_open:
            try:
                self.command("DISARM")
            except (BridgeError, serial.SerialException):
                pass
            self.ser.close()

    # -- transport -------------------------------------------------------
    def _log(self, direction: str, line: str) -> None:
        if self.trace:
            self.trace.write(f"{datetime.now().isoformat(timespec='milliseconds')} {direction} {line}\n")
            self.trace.flush()

    def _sync(self, attempts: int = 6) -> None:
        time.sleep(0.1)
        self.ser.reset_input_buffer()
        for _ in range(attempts):
            try:
                self.info = self.command("PING")
                if self.info.startswith("SBSLINK-BRIDGE"):
                    return
            except BridgeError as e:
                if e.code == "PORT":
                    raise
            time.sleep(0.5)  # ESP32 may still be booting
        raise BridgeError("NOBRIDGE", f"no sbslink-bridge answering on {self.ser.port}")

    def command(self, line: str) -> str:
        """Send one request; return the text after 'OK', raise on 'ERR'."""
        line = line.replace("﻿", "").strip().upper()   # BOMs from pasted text; firmware wants upper case
        if not line.isascii() or "\n" in line or "\r" in line:
            raise BridgeError("SYNTAX", "commands are single lines of plain ASCII, e.g. RW 09")
        try:
            return self._command(line)
        except serial.SerialException as e:
            # e.g. the USB device vanished (unplugged, brown-out from bad wiring)
            raise BridgeError("PORT", f"serial port lost ({e}); check USB and wiring") from e

    def _command(self, line: str) -> str:
        self._log(">", line)
        self.ser.write((line + "\n").encode("ascii"))
        deadline = time.monotonic() + self.ser.timeout * 3
        while time.monotonic() < deadline:
            raw = self.ser.readline()
            if not raw:
                continue
            text = raw.decode("ascii", errors="replace").strip()
            self._log("<", text)
            if text == "OK" or text.startswith("OK "):
                return text[3:]
            if text.startswith("ERR"):
                parts = text.split(" ", 2)
                raise BridgeError(parts[1] if len(parts) > 1 else "ERR",
                                  parts[2] if len(parts) > 2 else "")
            # boot ROM text or '#' comments: not a reply
        raise BridgeError("NOREPLY", f"no reply to {line!r}")

    # -- SMBus operations ------------------------------------------------
    def scan(self) -> list[int]:
        return [int(t, 16) for t in self.command("SCAN").split()]

    def set_address(self, addr: int) -> None:
        self.command(f"ADDR {addr:02X}")

    def read_word(self, cmd: int) -> int:
        return int(self.command(f"RW {cmd:02X}"), 16)

    def read_block(self, cmd: int) -> bytes:
        parts = self.command(f"RB {cmd:02X}").split()
        n = int(parts[0], 16)
        data = bytes.fromhex(parts[1]) if len(parts) > 1 else b""
        if len(data) != n:
            raise BridgeError("BADLEN", f"expected {n} bytes, got {len(data)}")
        return data

    def mac_query(self, sub: int) -> None:
        """Write an allowlisted read-only ManufacturerAccess query (bridge v2+).

        The bridge only accepts documented TI query subcommands (0x0001-0x0003,
        0x0050-0x0057); read the answer with read_word/read_block afterwards.
        """
        self.command(f"MQ {sub:04X}")

    # Writes: the firmware rejects these unless built with writes enabled and ARMed.
    def arm(self) -> None:
        self.command("ARM")

    def disarm(self) -> None:
        self.command("DISARM")

    def write_word(self, cmd: int, value: int) -> None:
        self.command(f"WW {cmd:02X} {value:04X}")

    def write_block(self, cmd: int, data: bytes) -> None:
        self.command(f"WB {cmd:02X} {data.hex().upper()}")
