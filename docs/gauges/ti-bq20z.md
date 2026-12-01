# TI bq20z family and bq3050 (`--chip ti-bq20z`)

Older TI Impedance Track SBS gauges, common in laptop packs from roughly
2006–2014: bq20z40, bq20z45, bq20z90, bq20z95 and the bq3050 (probably also
the bq20z70/75/80 variants, unverified).

Sources (see [../reference/](../reference/README.md)):
SLUU313A (bq20z40/45), SLUU264A (bq20z90/95), SLUU485A (bq3050). Section
numbers below are from SLUU313A/SLUU485A.

## Family-specific registers

| Cmd | Name | Format | Sealed | Section |
|---|---|---|---|---|
| `0x3C`–`0x3F` | CellVoltage4..1 (`0x3F` = cell 1) | word, mV | readable | A.35 |
| `0x50` | SafetyAlert (bq3050) | word | via MAC only | B / A.1.3 |
| `0x51` | SafetyStatus | word | via MAC only | B / A.1.3 |
| `0x52` | PFAlert (bq3050) | word | via MAC only | B / A.1.3 |
| `0x53` | PFStatus | word | via MAC only | B / A.1.3 |
| `0x54` | OperationStatus | word | via MAC only | B.6 / B.9 |
| `0x55` | ChargingStatus | word | via MAC only | B / A.1.3 |
| `0x60` | UnSealKey | 4 bytes | full access only | — |

"Via MAC only": in sealed mode, write the command number to
ManufacturerAccess (`0x00`), then read the result back from ManufacturerAccess
as a word (A.1.3). SBSLink does this automatically (bridge `MQ` + `RW 00`).

## Security

OperationStatus `0x54` (word): **SS** = bit 13 (1 = sealed), **FAS** = bit 14
(0 = full access).

| Transition | How |
|---|---|
| Sealed → Unsealed | Write the first word, then the second word, of the UnSealKey to ManufacturerAccess. A failed attempt locks out retries for 4 s (A.1.2.11). |
| Unsealed → Full Access | Same, with the FullAccessKey. |
| → Sealed | ManufacturerAccess **`0x0020`** Seal Device (A.1.2.3), or a hardware reset. |

`0x0020` means Seal Device **only on this family**. On the bq40z50/bq4050 the
same code is DischargeFETToggle.

## DeviceType (ManufacturerAccess `0x0001`)

| Value | Part | Source |
|---|---|---|
| `0x0400` | bq20z40 / bq20z45 | SLUU313A Table A-2 (default value) |
| `0x0900` | bq3050 | SLUU485A Table A-2 (default value) |

## Service operations

`sbslink --chip ti-bq20z service unseal --allow-write --key-file key.txt`
(key file: two 16-bit words, first word first, e.g. `1234 ABCD`) and
`service seal`. DataFlash operations are not implemented for this family yet.
