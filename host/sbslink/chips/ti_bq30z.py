"""TI bq30z family (bq30z50, bq30z55, OEM parts such as the BQ30472).

Source: bq30z50-R1/bq30z55-R1 Technical Reference (SLUU852A); "TRM x.y" refers
to its sections. Unlike the bq20z and bq40z families, this family unseals with
a SHA-1 challenge/response (TRM 10.5). DataFlash layout is verified for
bq30z50/55 firmware only. State-changing operations are UNTESTED on hardware.
See docs/gauges/ti-bq30z.md.
"""

from __future__ import annotations

import hashlib
import time
from datetime import datetime
from pathlib import Path

from ..bridge import Bridge
from ..sbs import Reg
from . import ChipFamily, ServiceOp
from .ti_common import MAC_STATUS_ALL, mac_read_data, resolve_keys, security_mode_32, try_keys

# ---------------------------------------------------------------------------
# Registers
# ---------------------------------------------------------------------------
TELEMETRY = [  # TRM 11.35: manufacturer-specific range 0x3C-0x3F
    Reg("cell1_voltage", 0x3F, "s16", "mV"),
    Reg("cell2_voltage", 0x3E, "s16", "mV"),
    Reg("cell3_voltage", 0x3D, "s16", "mV"),
    Reg("cell4_voltage", 0x3C, "s16", "mV"),
]

STATUS = [  # TRM 11.36-11.43: N/A (NACK) while SEALED
    Reg("safety_alert", 0x50, "hex"),
    Reg("safety_status", 0x51, "hex"),
    Reg("pf_alert", 0x52, "hex"),
    Reg("pf_status", 0x53, "hex"),
    Reg("operation_status", 0x54, "hex"),
    Reg("charging_status", 0x55, "hex"),
    Reg("gauging_status", 0x56, "hex"),
    Reg("manufacturing_status", 0x57, "hex"),
]

MAC = 0x00                        # ManufacturerAccess
MANUFACTURER_INPUT = 0x2F
OPERATION_STATUS = 0x54
CYCLE_COUNT = 0x17
MAC_LIFETIME_DATA_RESET = 0x0028  # TRM 11.1.22
MAC_SEAL_DEVICE = 0x0030          # TRM 11.1.28
MAC_UNSEAL_DEVICE = 0x0031        # TRM 11.1.29
MAC_DF_ROW_BASE = 0x0100          # TRM 11.1.56: 0x01yy selects row yy

DF_ROW_SIZE = 32
DF_ADDR_CYCLE_COUNT = 679 + 16    # SBS Configuration:Data + 16 -> row 21, bytes 23..24

# ---------------------------------------------------------------------------
# Security state
# ---------------------------------------------------------------------------
def security_mode(bridge: Bridge) -> str:
    """OperationStatus SEC1,SEC0 (bits 9:8): SBS 0x54 when unsealed, else MAC 0x0054 (TRM 11.1.40)."""
    return security_mode_32(bridge, mac_read_data)


def is_unsealed(bridge: Bridge) -> bool:
    return security_mode(bridge) in ("UNSEALED", "FULL ACCESS")


# ---------------------------------------------------------------------------
# Operations (callers must ARM the bridge first)
# ---------------------------------------------------------------------------
def unseal(bridge: Bridge, key: bytes) -> bool:
    """SHA-1 challenge/response (TRM 10.5). One attempt; no key guessing.

    Byte order of key/challenge/digest is not fully specified in the TRM.
    """
    if len(key) != 16:
        raise ValueError("unseal key must be 16 bytes")
    bridge.write_word(MAC, MAC_UNSEAL_DEVICE)
    time.sleep(0.25)
    challenge = bridge.read_block(MANUFACTURER_INPUT)
    if len(challenge) != 20:
        raise RuntimeError(f"expected 20-byte challenge, got {len(challenge)}")
    h1 = hashlib.sha1(key + challenge).digest()
    h2 = hashlib.sha1(key + h1).digest()
    bridge.write_block(MANUFACTURER_INPUT, h2)
    time.sleep(0.3)
    return is_unsealed(bridge)


def seal(bridge: Bridge) -> bool:
    bridge.write_word(MAC, MAC_SEAL_DEVICE)
    time.sleep(0.1)
    return security_mode(bridge).startswith("SEALED")


def read_df_row(bridge: Bridge, row: int) -> bytes:
    """Select a DataFlash row and read it (selecting is itself a MAC write)."""
    bridge.write_word(MAC, MAC_DF_ROW_BASE | row)
    time.sleep(0.01)
    data = bridge.read_block(MANUFACTURER_INPUT)
    if len(data) != DF_ROW_SIZE:
        raise RuntimeError(f"expected {DF_ROW_SIZE}-byte row, got {len(data)}")
    return data


def write_df_row(bridge: Bridge, row: int, data: bytes) -> None:
    if len(data) != DF_ROW_SIZE:
        raise ValueError("row must be 32 bytes")
    bridge.write_word(MAC, MAC_DF_ROW_BASE | row)
    time.sleep(0.01)
    bridge.write_block(MANUFACTURER_INPUT, data)
    time.sleep(0.1)


def reset_cycle_count(bridge: Bridge) -> tuple[bytes, int]:
    """Zero the DataFlash cycle count. Returns (backup_row, cycle_count_after).

    Aborts if the row bytes don't match CycleCount(), i.e. the layout differs.
    """
    row, idx = divmod(DF_ADDR_CYCLE_COUNT, DF_ROW_SIZE)
    backup = read_df_row(bridge, row)
    df_value = int.from_bytes(backup[idx:idx + 2], "little")
    sbs_value = bridge.read_word(CYCLE_COUNT)
    if sbs_value not in (df_value, int.from_bytes(backup[idx:idx + 2], "big")):
        raise RuntimeError(f"DF bytes 0x{df_value:04X} != CycleCount() {sbs_value}: layout differs, aborted")
    new = bytearray(backup)
    new[idx:idx + 2] = b"\x00\x00"
    write_df_row(bridge, row, bytes(new))
    return backup, bridge.read_word(CYCLE_COUNT)


def lifetime_data_reset(bridge: Bridge) -> None:
    bridge.write_word(MAC, MAC_LIFETIME_DATA_RESET)


# ---------------------------------------------------------------------------
# CLI service operations
# ---------------------------------------------------------------------------
def _key_bytes(text: str) -> bytes:
    return bytes.fromhex(text.strip().replace(" ", ""))


def _unseal_keys(a) -> list[tuple[str, str]]:
    # SLUU852A prints no default key, so there is no 'default'.
    keys = resolve_keys(a, "ti-bq30z", {}, "unseal", "16-byte key as 32 hex chars")
    for text, label in keys:  # validate all before confirm/ARM
        try:
            ok = len(_key_bytes(text)) == 16
        except ValueError:
            ok = False
        if not ok:
            raise SystemExit(f"{label}: key must be 16 bytes (32 hex chars)")
    return keys


def _op_unseal(bridge: Bridge, a) -> str:
    keys = _unseal_keys(a)
    used = try_keys(keys, lambda text: unseal(bridge, _key_bytes(text)))
    return f"unsealed with {used}" if used else "still sealed - key(s) rejected"


def _op_seal(bridge: Bridge, a) -> str:
    return "sealed" if seal(bridge) else "seal not confirmed"


def _op_df_read(bridge: Bridge, a) -> str:
    return read_df_row(bridge, a.row).hex(" ").upper()


def _op_reset_cycles(bridge: Bridge, a) -> str:
    backup, after = reset_cycle_count(bridge)
    path = Path(a.log_dir) / f"df-row{DF_ADDR_CYCLE_COUNT // DF_ROW_SIZE}-backup-{datetime.now():%Y%m%d-%H%M%S}.hex"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(backup.hex())
    return f"backup saved to {path}; CycleCount() now {after}"


def _op_lt_reset(bridge: Bridge, a) -> str:
    lifetime_data_reset(bridge)
    return "LifetimeDataReset sent"


SERVICE_OPS = {
    "unseal": ServiceOp("unseal with the 128-bit key from --key or --key-file (one SHA-1 attempt)", _op_unseal,
                        needs_unsealed=False, check=_unseal_keys),
    "seal": ServiceOp("seal the gauge (ManufacturerAccess 0x0030)", _op_seal, needs_unsealed=False),
    "df-read": ServiceOp("select and read one DataFlash row (--row; selecting is a MAC write)", _op_df_read),
    "reset-cycles": ServiceOp("zero the DataFlash cycle count (bq30z50/55 layout: row 21, bytes 23-24)",
                              _op_reset_cycles),
    "lt-reset": ServiceOp("clear lifetime data (ManufacturerAccess 0x0028)", _op_lt_reset),
}

FAMILY = ChipFamily(
    key="ti-bq30z",
    title="TI bq30z family (SHA-1 unseal)",
    parts="bq30z50, bq30z55, OEM variants such as the BQ30472 (Dell)",
    source="TI SLUU852A (bq30z50-R1/bq30z55-R1 Technical Reference)",
    telemetry=TELEMETRY,
    status=STATUS,
    mac_status=dict(MAC_STATUS_ALL),   # TRM 11.1.36-11.1.43, data on ManufacturerData (0x23)
    mac_read=mac_read_data,
    security_mode=security_mode,
    is_unsealed=is_unsealed,
    service_ops=SERVICE_OPS,
)
