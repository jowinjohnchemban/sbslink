# Gauge protocol reference

TI publishes no BQ30472 manual. Everything below is from the closest public
relative, the **bq30z50-R1 / bq30z55-R1 Technical Reference (SLUU852A)** in
[reference/](reference/README.md). "TRM x.y" means a section of that manual. Treat
anything state-changing as unverified on the BQ30472 until proven on hardware.

## SMBus framing

- Word read: `S addr+W cmd Sr addr+R LSB MSB P` (little-endian).
- Word write: `S addr+W cmd LSB MSB P`.
- Block read/write: first data byte is the byte count (max 32).
- PEC is not used by the bridge.

## Standard SBS commands (readable while sealed)

| Cmd | Name | Unit / type | TRM |
|---|---|---|---|
| `0x08` | Temperature | 0.1 K, U2 | 11.9 |
| `0x09` | Voltage | mV, U2 | 11.10 |
| `0x0A` | Current | mA, I2 (+ = charging) | 11.11 |
| `0x0B` | AverageCurrent | mA, I2 | 11.12 |
| `0x0D` | RelativeStateOfCharge | % | 11.14 |
| `0x0F` | RemainingCapacity | mAh | 11.16 |
| `0x10` | FullChargeCapacity | mAh | 11.17 |
| `0x14` | ChargingCurrent | mA | 11.21 |
| `0x15` | ChargingVoltage | mV | 11.22 |
| `0x16` | BatteryStatus | flags, H2 | 11.23 |
| `0x17` | CycleCount | count, **read-only** | 11.24 |
| `0x18` | DesignCapacity | mAh | 11.25 |
| `0x19` | DesignVoltage | mV | 11.26 |
| `0x1B` | ManufactureDate | Day + Month·32 + (Year−1980)·512 (TRM prints ·256, a typo) | 11.28 |
| `0x1C` | SerialNumber | H2 | 11.29 |
| `0x20`–`0x22` | ManufacturerName, DeviceName, DeviceChemistry | block string | 11.30–11.32 |
| `0x3C`–`0x3F` | Cell voltages (`0x3F` = cell 1) | mV | 11.35 |

## TI status blocks (N/A while sealed)

`0x50` SafetyAlert, `0x51` SafetyStatus, `0x52` PFAlert, `0x53` PFStatus,
`0x54` OperationStatus, `0x55` ChargingStatus, `0x56` GaugingStatus
(TRM 11.36–11.42). A NACK on these is the expected result on a sealed pack.

## BatteryStatus `0x16` bits (TRM 11.23)

| Bit | Flag | Meaning |
|---|---|---|
| 15 | OCA | Over-charged alarm |
| 14 | TCA | Terminate-charge alarm |
| 13 | — | Reserved (**not** a seal flag) |
| 12 | OTA | Over-temperature alarm |
| 11 | TDA | Terminate-discharge alarm |
| 10 | — | Reserved |
| 9 | RCA | Remaining-capacity alarm |
| 8 | RTA | Remaining-time alarm |
| 7 | INIT | Initialized |
| 6 | DSG | Discharging (0 = charging) |
| 5 | FC | Fully charged |
| 4 | FD | Fully discharged |
| 3:0 | EC | Last command error: 0 OK, 1 Busy, 2 Reserved, 3 Unsupported, 4 AccessDenied, 5 Over/Underflow, 6 BadSize, 7 Unknown |

## Security

Seal state is OperationStatus `0x54` bits 9:8 (TRM 11.40):
`1,1` Sealed · `0,1` Unsealed · `1,0` Full Access. Since `0x54` is N/A while
sealed, a NACK on it implies sealed.

Unseal (TRM 10.5, 11.1.29) is a SHA-1 challenge/response with a 128-bit,
pack-specific key. Plain two-word key writes do nothing on this family.

1. Write `0x0031` to ManufacturerAccess `0x00`.
2. Block-read the 20-byte challenge M from ManufacturerInput `0x2F`.
3. H1 = SHA1(K ‖ M); H2 = SHA1(K ‖ H1).
4. Block-write H2 to `0x2F`; wait 250 ms; check SEC bits.

Byte order of K, M and H2 is not fully specified in the TRM.

## ManufacturerAccess commands used

| Code | Name | Needs | TRM |
|---|---|---|---|
| `0x0028` | Lifetime Data Reset (clears lifetime data, not cycle count) | Unsealed | 11.1.22 |
| `0x0030` | Seal Device | Unsealed/Full | 11.1.28 |
| `0x0031` | UnSeal Device (starts challenge) | Sealed | 11.1.29 |
| `0x01yy` | Select DataFlash row `yy` | Unsealed/Full | 11.1.56 |

## DataFlash (TRM Appendix B)

Physical address = Subclass ID + Offset; 32-byte rows. Select a row with
`0x01yy` on `0x00`, then block read/write 32 bytes on `0x2F`.

Cycle Count is *SBS Configuration : Data*, subclass 679, offset 16, U2 →
address 695 → **row 21, bytes 23–24**. Verified for bq30z50/55 only; the
`sbslink service reset-cycles` checks the bytes match `CycleCount()` before writing.

## Claims from the earlier investigation, checked

| Claim | Verdict |
|---|---|
| Unseal = write `0x0414` then `0x3672` to `0x00` | Wrong for this family (SHA-1 challenge) |
| Seal state = BatteryStatus bit 13 | Wrong (bit 13 reserved) |
| Reset cycles = write `0x0000` to `0x17` | Wrong (`0x17` read-only; value in DataFlash) |
| Reseal = `0x0020` | Wrong (`0x0030`) |
| LT_RESET = `0x0028`, works while sealed | Code matches; requires unsealed |
| `0x08C0` = DSG + FC | Wrong: TDA + INIT + DSG (FC not set) |
