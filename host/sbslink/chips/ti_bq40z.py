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
  - Factory-default keys (SLUUCH2 16.1.33 Security Keys; SLUUAQ3A 13.1.29):
    UNSEAL 0x0414 0x3672, FULL ACCESS 0xFFFF 0xFFFF.
    TI recommends changing them, and OEM packs normally do.
"""

from __future__ import annotations

from ..bridge import Bridge
from ..sbs import Reg
from . import ChipFamily, ServiceOp
from .ti_common import (MAC_STATUS_ALL, check_two_word_keys, mac_read_block_access, resolve_keys,
                        seal, security_mode_32, try_keys, unseal_two_word)

SEAL_DEVICE = 0x0030

DEFAULT_KEYS = {  # (key text, citation): factory defaults printed in the TRMs
    "unseal": ("0414 3672", "SLUUCH2 16.1.33 / SLUUAQ3A 13.1.29"),
    "full-access": ("FFFF FFFF", "SLUUCH2 16.1.33 / SLUUAQ3A 13.1.29"),
}
KEY_HINT = "two 16-bit words, first word first, e.g. '1234 ABCD'; 'default'; '@label'; 'ring'"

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


def _unseal_keys(a) -> list[tuple[str, str]]:
    keys = resolve_keys(a, "ti-bq40z", DEFAULT_KEYS, "unseal", KEY_HINT)
    check_two_word_keys(keys)
    return keys


def _full_access_keys(a) -> list[tuple[str, str]]:
    keys = resolve_keys(a, "ti-bq40z", DEFAULT_KEYS, "full-access", KEY_HINT)
    check_two_word_keys(keys)
    return keys


def _op_unseal(bridge: Bridge, a) -> str:
    keys = _unseal_keys(a)
    used = try_keys(keys, lambda k: unseal_two_word(bridge, k, is_unsealed))
    return f"unsealed with {used}" if used else "still sealed - key(s) rejected"


def _op_full_access(bridge: Bridge, a) -> str:
    keys = _full_access_keys(a)
    used = try_keys(keys, lambda k: unseal_two_word(bridge, k,
                                                    lambda b: security_mode(b) == "FULL ACCESS"))
    return f"full access with {used}" if used else "not in full access - key(s) rejected"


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
        "unseal": ServiceOp("unseal with a two-word key: --key, --key-file, or --key default "
                            "(TRM factory default; one attempt)", _op_unseal, needs_unsealed=False,
                            check=_unseal_keys),
        "full-access": ServiceOp("unsealed -> full access with a two-word key (--key/--key-file/"
                                 "--key default; one attempt)", _op_full_access, check=_full_access_keys),
        "seal": ServiceOp("seal the gauge (MAC 0x0030 SealDevice)", _op_seal),
    },
    device_types={
        0x4500: "bq40z50-R1 (reported on TI E2E forum; not stated in the TRM)",
    },
)
