"""Helpers shared by the TI gauge families.

ManufacturerAccess (MAC, SBS 0x00) queries: the host writes a subcommand with
the bridge's MQ command (read-only allowlist: 0x0001-0x0003, 0x0050-0x0057)
and reads the answer back on a family-specific channel:

  bq20z / bq3050      word on ManufacturerAccess 0x00        (SLUU313A, SLUU485A)
  bq30z               block on ManufacturerData 0x23         (SLUU852A 11.33)
  bq40z / bq4050      block on ManufacturerBlockAccess 0x44, (SLUUCH2, SLUUAQ3A)
                      prefixed with the subcommand echo; 0x23 also works
"""

from __future__ import annotations

import re
import time
from pathlib import Path

from ..bridge import Bridge, BridgeError

MAC = 0x00
MANUFACTURER_DATA = 0x23
MANUFACTURER_BLOCK_ACCESS = 0x44
OPERATION_STATUS = 0x54

MAC_DEVICE_TYPE = 0x0001
MAC_FIRMWARE_VERSION = 0x0002
MAC_HARDWARE_VERSION = 0x0003

# MAC status queries 0x0050-0x0057 (documented for bq30z and bq40z; bq20z and
# bq3050 document the subset each family lists).
MAC_STATUS_ALL = {
    "safety_alert": 0x0050,
    "safety_status": 0x0051,
    "pf_alert": 0x0052,
    "pf_status": 0x0053,
    "operation_status": 0x0054,
    "charging_status": 0x0055,
    "gauging_status": 0x0056,
    "manufacturing_status": 0x0057,
}

SEC_MODES = {0b11: "SEALED", 0b01: "UNSEALED", 0b10: "FULL ACCESS", 0b00: "RESERVED"}


# ---------------------------------------------------------------------------
# MAC query readback
# ---------------------------------------------------------------------------
def mac_read_word(bridge: Bridge, sub: int) -> bytes:
    """bq20z/bq3050: result is read back from ManufacturerAccess as a word."""
    bridge.mac_query(sub)
    return bridge.read_word(MAC).to_bytes(2, "little")


def mac_read_data(bridge: Bridge, sub: int) -> bytes:
    """bq30z: result is read back from ManufacturerData (0x23)."""
    bridge.mac_query(sub)
    return bridge.read_block(MANUFACTURER_DATA)


def mac_read_block_access(bridge: Bridge, sub: int) -> bytes:
    """bq40z: result on ManufacturerBlockAccess (0x44), subcommand echo stripped."""
    bridge.mac_query(sub)
    data = bridge.read_block(MANUFACTURER_BLOCK_ACCESS)
    if len(data) >= 2 and int.from_bytes(data[:2], "little") == sub:
        data = data[2:]
    return data


# ---------------------------------------------------------------------------
# Security state
# ---------------------------------------------------------------------------
def sec_from_status32(raw: bytes) -> str:
    """bq30z/bq40z OperationStatus: SEC1,SEC0 = bits 9:8."""
    if len(raw) < 2:
        return "UNKNOWN"
    return SEC_MODES[(int.from_bytes(raw[:2], "little") >> 8) & 0b11]


def sec_from_status16(word: int) -> str:
    """bq20z/bq3050 OperationStatus word: SS = bit 13 (1 = sealed), FAS = bit 14 (0 = full access)."""
    if word & (1 << 13):
        return "SEALED"
    return "FULL ACCESS" if not word & (1 << 14) else "UNSEALED"


def security_mode_32(bridge: Bridge, mac_read) -> str:
    """Try SBS 0x54 (unsealed), then the MAC 0x0054 query (works sealed)."""
    try:
        return sec_from_status32(bridge.read_block(OPERATION_STATUS))
    except BridgeError:
        pass
    try:
        return sec_from_status32(mac_read(bridge, MAC_STATUS_ALL["operation_status"]))
    except BridgeError:
        return "SEALED (inferred: OperationStatus not readable)"


# ---------------------------------------------------------------------------
# Two-word key unseal (bq20z, bq3050, bq40z50, bq4050)
# ---------------------------------------------------------------------------
def parse_two_word_key(text: str) -> tuple[int, int]:
    """'0414 3672', '0x0414,0x3672' or '04143672' -> (first word, second word)."""
    digits = re.findall(r"[0-9a-fA-F]{4}", re.sub(r"0x", "", text.strip(), flags=re.I))
    if len(digits) != 2:
        raise ValueError("key must be two 16-bit words, e.g. '1234 ABCD' (first word first)")
    return int(digits[0], 16), int(digits[1], 16)


KEY_RETRY_DELAY_S = 4.5  # TRMs: wait 4 s after a rejected key before the next attempt


def resolve_keys(a, family: str, defaults: dict[str, tuple[str, str]], which: str,
                 hint: str) -> list[tuple[str, str]]:
    """Candidate keys for a service op, as (key text, label) pairs.

      --key <text>     that key
      --key default    the factory default printed in the family's TI manual
      --key @<label>   the keyring entry with that label
      --key ring       every keyring entry for this family and kind, in file order
      --key-file <p>   the key stored in a file

    `defaults` maps a key kind to (key text, citation) and holds only factory
    defaults printed in the TI manual; OEMs normally change them. OEM keys are
    never built in: users keep their own in the local keyring (sbslink.keyring).
    """
    from .. import keyring

    key = getattr(a, "key", None)
    if key and key.lower() == "default":
        if which not in defaults:
            raise SystemExit(f"no documented default {which} key for this chip family; "
                             f"use --key, --key-file or your keyring ({hint})")
        text, source = defaults[which]
        return [(text, f"factory default ({source})")]
    if key and (key.lower() == "ring" or key.startswith("@")):
        label = None if key.lower() == "ring" else key[1:]
        path = keyring.keyring_path()
        found = keyring.find(keyring.load(path), family, which, label)
        if not found:
            what = f"labelled {label!r} " if label else ""
            raise SystemExit(f"no {family} {which} key {what}in {path} (see 'sbslink keys')")
        return [(e.key, f"keyring '{e.label}'") for e in found]
    if key:
        return [(key, "--key")]
    if getattr(a, "key_file", None):
        return [(Path(a.key_file).read_text(), a.key_file)]
    raise SystemExit(f"--key or --key-file required ({hint})")


def check_two_word_keys(keys: list[tuple[str, str]]) -> None:
    """Fail early (before confirm/ARM) on malformed two-word keys."""
    for text, label in keys:
        try:
            parse_two_word_key(text)
        except ValueError as e:
            raise SystemExit(f"{label}: {e}") from None


def try_keys(keys: list[tuple[str, str]], attempt) -> str | None:
    """Try each key once, in order, waiting out the gauge's lockout between
    rejections. Returns the label of the key that worked, or None."""
    for i, (text, label) in enumerate(keys):
        if i:
            time.sleep(KEY_RETRY_DELAY_S)
        print(f"Trying {label}...")
        if attempt(text):
            return label
    return None


def unseal_two_word(bridge: Bridge, key_text: str, check) -> bool:
    """Write the two key words to ManufacturerAccess, then check. One attempt only;
    the TRMs specify a 4 s lockout after a failed attempt."""
    w1, w2 = parse_two_word_key(key_text)
    bridge.write_word(MAC, w1)
    bridge.write_word(MAC, w2)
    time.sleep(0.3)
    return check(bridge)


def seal(bridge: Bridge, seal_code: int, check) -> bool:
    bridge.write_word(MAC, seal_code)
    time.sleep(0.2)
    return check(bridge)
