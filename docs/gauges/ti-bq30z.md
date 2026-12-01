# TI bq30z family (`--chip ti-bq30z`)

Covers the bq30z50/55 and OEM variants built on them, such as the BQ30472 in
Dell packs (TI publishes no manual for it). Unlike the bq20z and bq40z
families, the bq30z **unseals with a SHA-1 challenge/response**, not two key
words.

Source: **bq30z50-R1 / bq30z55-R1 Technical Reference (SLUU852A)**; see
[../reference/](../reference/README.md). "TRM x.y" means a section of that
manual. **DataFlash offsets are firmware-specific**: the layout below is
verified for bq30z50/55 only. Treat every state-changing operation as
unverified until proven on your part.

## Family-specific registers

Standard commands are in [sbs.md](sbs.md). This family adds:

| Cmd | Name | Access while sealed | TRM |
|---|---|---|---|
| `0x3C`–`0x3F` | Cell voltages (`0x3F` = cell 1), mV | Readable | 11.35 |
| `0x50` | SafetyAlert | N/A (NACK) | 11.36 |
| `0x51` | SafetyStatus | N/A | 11.37 |
| `0x52` | PFAlert (permanent failure) | N/A | 11.38 |
| `0x53` | PFStatus | N/A | 11.39 |
| `0x54` | OperationStatus | N/A | 11.40 |
| `0x55` | ChargingStatus | N/A | 11.41 |
| `0x56` | GaugingStatus | N/A | 11.42 |
| `0x57` | ManufacturingStatus | N/A | 11.43 |

A NACK on `0x50`–`0x57` is the expected result on a sealed pack. The same
status is available **while sealed** through ManufacturerAccess queries
`0x0050`–`0x0057` (TRM 11.1.36–11.1.43): write the subcommand to `0x00`, read
ManufacturerData `0x23`. `sbslink dump` does this automatically (section
`mac_status`). DeviceType is MAC `0x0001` (TRM 11.1.2); the value is not
stated in the TRM.

ManufactureDate note: the TRM prints the formula as `(Year−1980)·256`. That is
a typo; the SBS spec and the bit layout give `·512`.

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

## Common misconceptions, checked against the TRM

| Claim | Verdict |
|---|---|
| Unseal = write two key words to `0x00` | Wrong for this family (SHA-1 challenge); two-word unseal is the bq20z and bq40z style |
| Seal state = BatteryStatus bit 13 | Wrong (bit 13 reserved) |
| Reset cycles = write `0x0000` to `0x17` | Wrong (`0x17` read-only; value in DataFlash) |
| Reseal = `0x0020` | Wrong (`0x0030`) |
| LT_RESET = `0x0028`, works while sealed | Code matches; requires unsealed |
| `0x08C0` = DSG + FC | Wrong: TDA + INIT + DSG (FC not set) |

Service operations: `sbslink --chip ti-bq30z service <op> --allow-write`,
with ops `unseal`, `seal`, `df-read`, `reset-cycles` and `lt-reset`.
