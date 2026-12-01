# TI bq40z50 / bq4050 family (`--chip ti-bq40z`)

Current-generation TI SBS gauges used in many laptop, power-tool and other
multi-cell packs: bq40z50 (-R1 to -R5) and bq4050.

Sources (see [../reference/](../reference/README.md)): SLUUCH2 (BQ40Z50-R4),
SLUUAQ3A (BQ4050).

## Family-specific registers

| Cmd | Name | Format | Sealed |
|---|---|---|---|
| `0x3C`–`0x3F` | CellVoltage4..1 (`0x3F` = cell 1) | word, mV | readable |
| `0x44` | ManufacturerBlockAccess | block | MAC data channel |
| `0x50`–`0x57` | SafetyAlert, SafetyStatus, PFAlert, PFStatus, OperationStatus, ChargingStatus, GaugingStatus, ManufacturingStatus | 4-byte block | **not** readable directly |

## ManufacturerAccess queries

Readable while sealed (TRM MAC command table, "Available in SEALED mode: Yes"):

| MAC | Name |
|---|---|
| `0x0001` | DeviceType |
| `0x0002` | FirmwareVersion |
| `0x0003` | HardwareVersion |
| `0x0050`–`0x0057` | the status blocks above |

Write the subcommand to ManufacturerAccess (`0x00`), then read
ManufacturerBlockAccess (`0x44`). The reply starts with the 2-byte subcommand
echo, followed by the data. ManufacturerData (`0x23`) also works, for
backwards compatibility with the bq30z.

## Security

OperationStatus SEC1,SEC0 = bits 9:8: `1,1` sealed, `0,1` unsealed, `1,0` full
access.

| Transition | How |
|---|---|
| Sealed → Unsealed | Two-step: first word, then second word, of the unseal key to ManufacturerAccess. The TRMs document a TI factory-default key; OEM packs normally change it. |
| Unsealed → Full Access | Same, with the Full Access key. |
| → Sealed | MAC **`0x0030`** SealDevice. |

⚠ MAC **`0x0020`** on this family is **DischargeFETToggle**, not seal. Never
send bq20z seal codes to a bq40z.

## DeviceType

Returned via MAC `0x0001`; the TRMs do not state the value.

| Value | Part | Source |
|---|---|---|
| `0x4500` | bq40z50-R1 | TI E2E forum report (community, not TRM) |

## Service operations

`service unseal --allow-write --key-file key.txt` (two words, first word
first) and `service seal`. DataFlash operations are not implemented for this
family yet (its DataFlash is accessed through `0x44` at addresses `0x4000`+).
