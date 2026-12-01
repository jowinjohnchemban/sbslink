"""Local keyring: the user's own unseal / full-access keys, kept outside the repo.

sbslink ships no OEM keys. Keys you have the right to use (your own packs, a
supplier, service documentation) go in a private text file:

    Windows  %APPDATA%\\sbslink\\keys.txt
    Linux    ~/.config/sbslink/keys.txt   (or $XDG_CONFIG_HOME/sbslink/keys.txt)
    any      $SBSLINK_KEYS overrides the path

One key per line, '#' starts a comment:

    # family    kind         key (hex, no spaces)               label
    ti-bq40z    unseal       12345678                           my-pack-2016
    ti-bq30z    unseal       00112233445566778899AABBCCDDEEFF   workshop-key

Two-word keys are written as 8 hex digits, first word first.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

KINDS = ("unseal", "full-access")


@dataclass(frozen=True)
class KeyEntry:
    family: str
    kind: str
    key: str
    label: str
    line: int


def keyring_path() -> Path:
    if os.environ.get("SBSLINK_KEYS"):
        return Path(os.environ["SBSLINK_KEYS"])
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"])
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "sbslink" / "keys.txt"


def parse(text: str) -> list[KeyEntry]:
    entries = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split(None, 3)
        if len(parts) < 3:
            raise ValueError(f"keyring line {n}: need 'family kind key [label]'")
        family, kind, key = parts[0].lower(), parts[1].lower(), parts[2]
        if kind not in KINDS:
            raise ValueError(f"keyring line {n}: kind must be one of {', '.join(KINDS)}")
        if not re.fullmatch(r"[0-9a-fA-F]+", key) or len(key) not in (8, 32):
            raise ValueError(f"keyring line {n}: key must be 8 or 32 hex digits without spaces")
        label = parts[3].strip() if len(parts) > 3 else f"line {n}"
        entries.append(KeyEntry(family, kind, key.upper(), label, n))
    return entries


def load(path: Path | None = None) -> list[KeyEntry]:
    path = path or keyring_path()
    if not path.exists():
        return []
    return parse(path.read_text(encoding="utf-8"))


def find(entries: list[KeyEntry], family: str, kind: str, label: str | None = None) -> list[KeyEntry]:
    return [e for e in entries
            if e.family == family and e.kind == kind and (label is None or e.label == label)]


def masked(key: str) -> str:
    return key[:2] + "..." + key[-2:]   # ASCII: survives any console code page
