"""TI bq40z50 / bq4050 family: current-generation TI laptop and tool pack gauges.

Sources:
  SLUUCH2   BQ40Z50-R4 Technical Reference Manual
  SLUUAQ3A  BQ4050 Technical Reference Manual

Facts used here:
  - Unseal: two-step, first word then second word of the unseal key written to
    ManufacturerAccess() (SLUUCH2 13.x security; SLUUAQ3A 10.x).
  - SealDevice: MAC 0x0030. NOTE: MAC 0x0020 on this family is
    DischargeFETToggle, NOT seal (it is seal on bq20z/bq3050).
  - OperationStatus SEC1,SEC0 = bits 9:8 (1,1 sealed).
  - SBS 0x50-0x57 status blocks are not available sealed; the MAC queries
    0x0050-0x0057 are, with data on ManufacturerBlockAccess (0x44) or
    ManufacturerData (0x23).
  - CellVoltage4..1 at 0x3C..0x3F, readable sealed.
  - DeviceType is returned via MAC 0x0001; the TRMs do not state the value.
"""

from __future__ import annotations

from pathlib import Path

from ..bridge import Bridge
from ..sbs import Reg
from . import ChipFamily, ServiceOp
from .ti_common import (MAC_STATUS_ALL, mac_read_block_access, seal, security_mode_32,
                        unseal_two_word)

SEAL_DEVICE = 0x0030

TELEMETRY = [
    Reg("cell1_voltage", 0x3F, "u16", "mV"),
    Reg("cell2_voltage", 0x3E, "u16", "mV"),
    Reg("cell3_voltage", 0x3D, "u16", "mV"),
    Reg("cell4_voltage", 0x3C, "u16", "mV"),
]

STATUS = [  # SBS 0x50-0x57: H4 blocks, unsealed only
    Reg("safety_alert", 0x50, "hex"),
    Reg("safety_status", 0x51, "hex"),
    Reg("pf_alert", 0x52, "hex"),
    Reg("pf_status", 0x53, "hex"),
    Reg("operation_status", 0x54, "hex"),
    Reg("charging_status", 0x55, "hex"),
    Reg("gauging_status", 0x56, "hex"),
    Reg("manufacturing_status", 0x57, "hex"),
]


def security_mode(bridge: Bridge) -> str:
    return security_mode_32(bridge, mac_read_block_access)


def is_unsealed(bridge: Bridge) -> bool:
    return security_mode(bridge) in ("UNSEALED", "FULL ACCESS")


def _op_unseal(bridge: Bridge, a) -> str:
    if not a.key_file:
        raise SystemExit("--key-file required: two 16-bit words, first word first (e.g. '1234 ABCD')")
    ok = unseal_two_word(bridge, Path(a.key_file).read_text(), is_unsealed)
    return "unsealed" if ok else "still sealed - key rejected (wait 4 s before any retry)"


def _op_seal(bridge: Bridge, a) -> str:
    return "sealed" if seal(bridge, SEAL_DEVICE, lambda b: not is_unsealed(b)) else "seal not confirmed"


FAMILY = ChipFamily(
    key="ti-bq40z",
    title="TI bq40z50 / bq4050 family",
    parts="bq40z50 (-R1..-R5), bq4050",
    source="TI SLUUCH2 (BQ40Z50-R4), SLUUAQ3A (BQ4050)",
    telemetry=TELEMETRY,
    status=STATUS,
    mac_status=dict(MAC_STATUS_ALL),
    mac_read=mac_read_block_access,
    security_mode=security_mode,
    is_unsealed=is_unsealed,
    service_ops={
        "unseal": ServiceOp("unseal with the two-word key in --key-file (one attempt; ManufacturerAccess)",
                            _op_unseal, needs_unsealed=False),
        "seal": ServiceOp("seal the gauge (MAC 0x0030 SealDevice)", _op_seal),
    },
    device_types={
        0x4500: "bq40z50-R1 (reported on TI E2E forum; not stated in the TRM)",
    },
)
