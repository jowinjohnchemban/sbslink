"""Chip-family profiles.

Every gauge speaks the standard SBS commands (sbslink.sbs). A chip family adds
what is vendor-specific: extra telemetry, status registers, ManufacturerAccess
status queries, how to read the security state, and gated service operations.
Add a family by writing a module here and registering it in FAMILIES (see
docs/gauges/README.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from ..bridge import Bridge
from ..sbs import Reg


@dataclass(frozen=True)
class ServiceOp:
    description: str
    run: Callable[[Bridge, "object"], str]   # (bridge, cli args) -> result text
    needs_unsealed: bool = True
    check: Callable[["object"], None] | None = None   # validate CLI args before confirm/ARM


@dataclass(frozen=True)
class ChipFamily:
    key: str
    title: str
    parts: str = ""
    source: str = ""
    telemetry: list[Reg] = field(default_factory=list)
    status: list[Reg] = field(default_factory=list)          # direct reads (often NACK while sealed)
    mac_status: dict[str, int] = field(default_factory=dict)  # name -> MAC query subcommand
    mac_read: Callable[[Bridge, int], bytes] | None = None   # MAC query readback channel
    security_mode: Callable[[Bridge], str] | None = None
    is_unsealed: Callable[[Bridge], bool] | None = None
    service_ops: dict[str, ServiceOp] = field(default_factory=dict)
    device_types: dict[int, str] = field(default_factory=dict)  # DeviceType value -> part (with source)


SBS_GENERIC = ChipFamily(
    key="sbs",
    title="Generic SBS gauge (standard commands only)",
    parts="any Smart Battery Data Specification v1.1 gauge",
    source="Smart Battery Data Specification v1.1",
)


def _families() -> dict[str, ChipFamily]:
    from . import ti_bq20z, ti_bq30z, ti_bq40z
    return {f.key: f for f in (SBS_GENERIC, ti_bq20z.FAMILY, ti_bq30z.FAMILY, ti_bq40z.FAMILY)}


FAMILIES = _families()


def get_family(key: str) -> ChipFamily:
    try:
        return FAMILIES[key]
    except KeyError:
        raise SystemExit(f"unknown chip family {key!r}; choose from: {', '.join(FAMILIES)}, auto") from None
