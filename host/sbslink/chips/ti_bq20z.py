"""TI bq20z family and bq3050: older Impedance Track SBS gauges common in laptop packs.

Sources (section numbers per manual):
  SLUU313A  bq20z40/bq20z45 Technical Reference
  SLUU264A  bq20z90-V1.50/bq20z95 Technical Reference
  SLUU485A  bq3050 Technical Reference

Facts used here:
  - Unseal: two-step, first word then second word of the UnSealKey written to
    ManufacturerAccess(0x00); 4 s lockout after a failed attempt (A.1.2.11).
  - Seal Device: ManufacturerAccess 0x0020 (A.1.2.3).
  - OperationStatus(0x54) is a read WORD: SS = bit 13 (1 = sealed),
    FAS = bit 14 (0 = full access) (B.6 / B.9).
  - Extended commands 0x50-0x55 are word reads in unsealed mode; in sealed mode
    some are available via ManufacturerAccess with the result read back from
    ManufacturerAccess (A.1.3).
  - DeviceType default values: 0x0400 (bq20z40/45, Table A-2), 0x0900 (bq3050,
    Table A-2).
"""

from __future__ import annotations

from ..bridge import Bridge, BridgeError
from ..sbs import Reg
from . import ChipFamily, ServiceOp
from .ti_common import (MAC_STATUS_ALL, check_two_word_keys, mac_read_word, resolve_keys, seal,
                        sec_from_status16, try_keys, unseal_two_word)

SEAL_DEVICE = 0x0020

TELEMETRY = [  # A.35 CellVoltage4..1 (0x3c..0x3f)
    Reg("cell1_voltage", 0x3F, "s16", "mV"),
    Reg("cell2_voltage", 0x3E, "s16", "mV"),
    Reg("cell3_voltage", 0x3D, "s16", "mV"),
    Reg("cell4_voltage", 0x3C, "s16", "mV"),
]

STATUS = [  # Table B-21 extended commands: word reads, unsealed
    Reg("safety_alert", 0x50, "x16", note="bq3050"),
    Reg("safety_status", 0x51, "x16"),
    Reg("pf_alert", 0x52, "x16", note="bq3050"),
    Reg("pf_status", 0x53, "x16"),
    Reg("operation_status", 0x54, "x16"),
    Reg("charging_status", 0x55, "x16"),
]

# Sealed-mode MAC queries listed in A.1.3 of both manuals
MAC_STATUS = {k: MAC_STATUS_ALL[k] for k in
              ("safety_alert", "safety_status", "pf_alert", "pf_status", "operation_status", "charging_status")}


def security_mode(bridge: Bridge) -> str:
    try:
        return sec_from_status16(bridge.read_word(0x54))
    except BridgeError:
        pass
    try:
        return sec_from_status16(int.from_bytes(mac_read_word(bridge, 0x0054), "little"))
    except BridgeError:
        return "SEALED (inferred: OperationStatus not readable)"


def is_unsealed(bridge: Bridge) -> bool:
    return security_mode(bridge) in ("UNSEALED", "FULL ACCESS")


def _unseal_keys(a) -> list[tuple[str, str]]:
    # SLUU313A/SLUU264A/SLUU485A print no default unseal key, so there is no 'default'.
    keys = resolve_keys(a, "ti-bq20z", {}, "unseal",
                        "two 16-bit words, first word first, e.g. '1234 ABCD'")
    check_two_word_keys(keys)
    return keys


def _op_unseal(bridge: Bridge, a) -> str:
    keys = _unseal_keys(a)
    used = try_keys(keys, lambda k: unseal_two_word(bridge, k, is_unsealed))
    return f"unsealed with {used}" if used else "still sealed - key(s) rejected"


def _op_seal(bridge: Bridge, a) -> str:
    return "sealed" if seal(bridge, SEAL_DEVICE, lambda b: not is_unsealed(b)) else "seal not confirmed"


FAMILY = ChipFamily(
    key="ti-bq20z",
    title="TI bq20z family and bq3050",
    parts="bq20z40, bq20z45, bq20z90, bq20z95, bq3050 (likely other bq20z70/75/80 variants)",
    source="TI SLUU313A, SLUU264A, SLUU485A",
    telemetry=TELEMETRY,
    status=STATUS,
    mac_status=MAC_STATUS,
    mac_read=mac_read_word,
    security_mode=security_mode,
    is_unsealed=is_unsealed,
    service_ops={
        "unseal": ServiceOp("unseal with a two-word key from --key or --key-file (one attempt; ManufacturerAccess)",
                            _op_unseal, needs_unsealed=False, check=_unseal_keys),
        "seal": ServiceOp("seal the gauge (ManufacturerAccess 0x0020, bq20z/bq3050 Seal Device)", _op_seal),
    },
    device_types={
        0x0400: "bq20z40/bq20z45 (SLUU313A Table A-2 default)",
        0x0900: "bq3050 (SLUU485A Table A-2 default)",
    },
)
