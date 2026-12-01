"""State-changing gauge operations. Gated: CLI requires --allow-write and a
typed confirmation, and the bridge firmware must be built with writes and ARMed.

Command codes and DataFlash layout are verified for bq30z50/55 only (SLUU852A).
UNTESTED on a BQ30472.
"""

from __future__ import annotations

import hashlib
import time

from .bridge import Bridge
from .sbs import security_mode

MAC = 0x00                       # ManufacturerAccess
MANUFACTURER_INPUT = 0x2F
MAC_LIFETIME_DATA_RESET = 0x0028  # TRM 11.1.22
MAC_SEAL_DEVICE = 0x0030          # TRM 11.1.28
MAC_UNSEAL_DEVICE = 0x0031        # TRM 11.1.29
MAC_DF_ROW_BASE = 0x0100          # TRM 11.1.56: 0x01yy selects row yy

DF_ROW_SIZE = 32
DF_ADDR_CYCLE_COUNT = 679 + 16    # SBS Configuration:Data + 16 -> row 21, bytes 23..24


def is_unsealed(bridge: Bridge) -> bool:
    return security_mode(bridge) in ("UNSEALED", "FULL ACCESS")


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
    sbs_value = bridge.read_word(0x17)
    if sbs_value not in (df_value, int.from_bytes(backup[idx:idx + 2], "big")):
        raise RuntimeError(f"DF bytes 0x{df_value:04X} != CycleCount() {sbs_value}: layout differs, aborted")
    new = bytearray(backup)
    new[idx:idx + 2] = b"\x00\x00"
    write_df_row(bridge, row, bytes(new))
    return backup, bridge.read_word(0x17)


def lifetime_data_reset(bridge: Bridge) -> None:
    bridge.write_word(MAC, MAC_LIFETIME_DATA_RESET)
