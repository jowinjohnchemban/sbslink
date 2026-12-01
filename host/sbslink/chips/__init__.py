"""Chip-family profiles.

Every gauge speaks the standard SBS commands (sbslink.sbs). A chip family adds
what is vendor-specific: extra telemetry, status registers, how to read the
security state, and gated service operations. Add a family by writing a
module here and registering it in FAMILIES (see docs/gauges/README.md).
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


@dataclass(frozen=True)
class ChipFamily:
    key: str
    title: str
    source: str
    telemetry: list[Reg] = field(default_factory=list)
    status: list[Reg] = field(default_factory=list)
    security_mode: Callable[[Bridge], str] | None = None
    is_unsealed: Callable[[Bridge], bool] | None = None
    service_ops: dict[str, ServiceOp] = field(default_factory=dict)


SBS_GENERIC = ChipFamily(
    key="sbs",
    title="Generic SBS gauge (standard commands only)",
    source="Smart Battery Data Specification v1.1",
)


def _families() -> dict[str, ChipFamily]:
    from . import ti_bq30z
    return {f.key: f for f in (SBS_GENERIC, ti_bq30z.FAMILY)}


FAMILIES = _families()


def get_family(key: str) -> ChipFamily:
    try:
        return FAMILIES[key]
    except KeyError:
        raise SystemExit(f"unknown chip family {key!r}; choose from: {', '.join(FAMILIES)}") from None
