"""Gauge chip-family auto-detection.

Stage 1, passive (reads only): standard SBS strings, and the *shape* of
OperationStatus (0x54). A 4-byte block suggests bq30z/bq40z, a plain word
suggests bq20z/bq3050. Sealed TI gauges and non-TI gauges usually NACK here,
so passive detection is often inconclusive.

Stage 2, query (opt-in): ManufacturerAccess DeviceType query (MQ 0x0001, a
documented read-only request), then look at *which channel* answers. That
channel is a family trait:
  - ManufacturerBlockAccess 0x44 echoing 0x0001 -> ti-bq40z
  - ManufacturerData 0x23, 2 bytes               -> ti-bq30z
  - ManufacturerAccess 0x00 word                  -> ti-bq20z
Writing a query to an unknown non-TI gauge is low-risk but not zero, so the
query stage only runs when asked (--query / --chip auto).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import chips
from .bridge import Bridge, BridgeError
from .chips import ti_common

CONFIDENCE_ORDER = {"none": 0, "low": 1, "medium": 2, "high": 3}


@dataclass
class Detection:
    family: str | None = None
    confidence: str = "none"          # none | low | medium | high
    candidates: list[str] = field(default_factory=list)
    device_type: int | None = None
    device_name: str | None = None
    firmware: str | None = None
    evidence: list[str] = field(default_factory=list)
    strings: dict[str, str] = field(default_factory=dict)

    def summary(self) -> str:
        if not self.family:
            return "no chip family identified; using generic SBS"
        part = f", {self.device_name}" if self.device_name else ""
        dt = f", DeviceType 0x{self.device_type:04X}" if self.device_type is not None else ""
        return f"{self.family} ({self.confidence} confidence{part}{dt})"


def _try(fn, *args):
    try:
        return fn(*args)
    except BridgeError:
        return None


def _passive(bridge: Bridge, d: Detection) -> bool:
    """Returns False if no gauge answers at all."""
    for name, cmd in (("manufacturer_name", 0x20), ("device_name", 0x21), ("device_chemistry", 0x22)):
        raw = _try(bridge.read_block, cmd)
        if raw is not None:
            d.strings[name] = raw.decode("ascii", errors="replace").rstrip("\x00")
    voltage = _try(bridge.read_word, 0x09)
    if voltage is None and not d.strings:
        d.evidence.append("no answer to standard SBS reads: gauge absent or asleep")
        return False
    d.evidence.append("standard SBS reads answer")

    block54 = _try(bridge.read_block, 0x54)
    word54 = _try(bridge.read_word, 0x54)
    if block54 is not None and len(block54) == 4:
        d.evidence.append("OperationStatus (0x54) is a 32-bit block: bq30z/bq40z style, unsealed")
        d.candidates = ["ti-bq30z", "ti-bq40z"]
    elif word54 is not None:
        d.evidence.append(f"OperationStatus (0x54) answers as a word (0x{word54:04X}): bq20z/bq3050 style")
        d.candidates = ["ti-bq20z"]
    else:
        d.evidence.append("OperationStatus (0x54) not readable: sealed TI gauge or non-TI gauge")
        d.candidates = ["ti-bq20z", "ti-bq30z", "ti-bq40z", "sbs"]
    return True


def _query(bridge: Bridge, d: Detection) -> None:
    try:
        bridge.mac_query(ti_common.MAC_DEVICE_TYPE)
    except BridgeError as e:
        if e.code == "SYNTAX":
            d.evidence.append("bridge firmware lacks MQ (update to bridge v2) - query stage skipped")
        else:
            d.evidence.append(f"DeviceType query not acknowledged ({e.code})")
        return

    # Channel order matters: bq40z answers on 0x44 and (compat) 0x23; bq30z only on 0x23.
    block44 = _try(bridge.read_block, ti_common.MANUFACTURER_BLOCK_ACCESS)
    if block44 is not None and len(block44) >= 4 and block44[:2] == b"\x01\x00":
        d.family, d.confidence = "ti-bq40z", "high"
        d.device_type = int.from_bytes(block44[2:4], "little")
        d.evidence.append("DeviceType answered on ManufacturerBlockAccess 0x44 with subcommand echo")
        read_fw = ti_common.mac_read_block_access
    else:
        block23 = _try(bridge.read_block, ti_common.MANUFACTURER_DATA)
        if block23 is not None and len(block23) == 2:
            d.family, d.confidence = "ti-bq30z", "medium"
            d.device_type = int.from_bytes(block23, "little")
            d.evidence.append("DeviceType answered on ManufacturerData 0x23 (2 bytes), no 0x44")
            read_fw = ti_common.mac_read_data
        else:
            word00 = _try(bridge.read_word, ti_common.MAC)
            if word00 is not None and word00 not in (0x0000, 0x0001, 0xFFFF):
                d.family, d.confidence = "ti-bq20z", "medium"
                d.device_type = word00
                d.evidence.append(f"DeviceType answered on ManufacturerAccess 0x00 word (0x{word00:04X})")
                read_fw = ti_common.mac_read_word
            else:
                d.evidence.append("no TI-style answer to the DeviceType query")
                return

    fam = chips.FAMILIES[d.family]
    if d.device_type in fam.device_types:
        d.device_name = fam.device_types[d.device_type]
        d.confidence = "high"
    fw = _try(read_fw, bridge, ti_common.MAC_FIRMWARE_VERSION)
    if fw:
        d.firmware = fw.hex(" ").upper()
        if fw[:2] == (d.device_type or 0).to_bytes(2, "little"):
            d.evidence.append("FirmwareVersion block starts with the DeviceType (consistent)")


def detect(bridge: Bridge, query: bool = False) -> Detection:
    d = Detection()
    if not _passive(bridge, d):
        return d
    if query:
        _query(bridge, d)
    if not d.family and len(d.candidates) == 1:
        d.family, d.confidence = d.candidates[0], "low"
    if d.family and d.family not in d.candidates and d.candidates:
        d.evidence.append(f"note: query result {d.family} differs from passive hints {d.candidates}")
    return d
