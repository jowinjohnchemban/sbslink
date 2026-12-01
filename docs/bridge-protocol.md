# Bridge protocol

Link between the host tool (`sbslink`) and the ESP32 firmware
(`sbslink-bridge`) over USB serial, 115200 8N1.

- One ASCII request line, terminated by `\n`.
- Exactly one reply line, starting with `OK` or `ERR`.
- Any other line (ESP32 boot ROM output, lines starting with `#`) is not a
  reply and is ignored by the host.
- Numbers are hex without `0x`. Commands are case-insensitive.

## Commands

| Request | Reply | Meaning |
|---|---|---|
| `PING` | `OK SBSLINK-BRIDGE <ver> ADDR=<aa> ARMED=<0\|1> FW=<build>` | Identify bridge. `<ver>` is the protocol version (current: `2`); `FW=` is the firmware build label (release tag, or version plus commit id; `git describe` for local builds). Hosts must ignore unknown trailing tokens. |
| `SCAN` | `OK <aa> <aa> …` | 7-bit addresses that ACK (0x08–0x77) |
| `ADDR <aa>` | `OK` | Select target device (default `0B`) |
| `RW <cc>` | `OK <wwww>` | SMBus Read Word |
| `RB <cc>` | `OK <nn> <bb…>` | SMBus Read Block (`nn` = byte count) |
| `MQ <ssss>` | `OK` | ManufacturerAccess **read query**: writes `ssss` to command `0x00`. Allowlist only (see below); no `ARM` needed. Read the answer with `RW`/`RB`. (v2+) |
| `ARM` | `OK ARMED` | Enable writes until `DISARM` or reset |
| `DISARM` | `OK DISARMED` | Disable writes |
| `WW <cc> <wwww>` | `OK` | SMBus Write Word (armed only) |
| `WB <cc> <bb…>` | `OK` | SMBus Write Block, 1–32 bytes (armed only) |

## Errors

`ERR <CODE> <text>`

| Code | Meaning |
|---|---|
| `NACK` | Device or command not acknowledged (normal for sealed-only registers) |
| `TIMEOUT` | Bus timeout |
| `BADLEN` | Block count byte out of range |
| `BUS` | Other bus error |
| `SYNTAX` | Unknown command or bad arguments |
| `DISARMED` | Write sent without `ARM` |
| `WRITES_DISABLED` | Firmware built without `CONFIG_SBSLINK_ENABLE_WRITES` |
| `NOTALLOWED` | `MQ` subcommand not on the read-query allowlist |

## ManufacturerAccess read queries (`MQ`)

Many gauge facts (chip type, firmware version, safety and permanent-failure
status) are only reachable by writing a *query* subcommand to
ManufacturerAccess (`0x00`) and reading the answer, even while sealed. `MQ`
allows exactly the subcommands that TI's bq20z, bq3050, bq30z and bq40z
manuals document as read-only:

| Subcommand | Query |
|---|---|
| `0001`–`0003` | DeviceType, FirmwareVersion, HardwareVersion |
| `0050`–`0057` | SafetyAlert, SafetyStatus, PFAlert, PFStatus, OperationStatus, ChargingStatus, GaugingStatus, ManufacturingStatus |

Everything else (seal `0020`/`0030`, FET toggles, resets, DataFlash access)
still needs `WW` with the write gates below. The host sends `MQ` only for TI
chip families, or during `detect --query` and chip auto-detection (the default, `--chip auto`).

## Write safety

Writes pass two independent gates:

1. **Firmware build option** `CONFIG_SBSLINK_ENABLE_WRITES` (default off).
   A read-only build cannot write at all.
2. **Runtime arm**: even a write-enabled build rejects writes until `ARM`;
   reset or `DISARM` clears it. The host only arms inside `sbslink service
   … --allow-write` after a typed confirmation, and disarms afterwards.

## Example

```
> PING
< OK SBSLINK-BRIDGE 2 ADDR=0B ARMED=0 FW=0.2.0-1a2b3c4
> RW 17
< OK 02E6            (CycleCount = 742)
> RB 54
< ERR NACK not acknowledged   (OperationStatus: N/A while sealed)
```
