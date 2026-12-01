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
| `PING` | `OK SBSLINK-BRIDGE <ver> ADDR=<aa> ARMED=<0\|1>` | Identify bridge |
| `SCAN` | `OK <aa> <aa> …` | 7-bit addresses that ACK (0x08–0x77) |
| `ADDR <aa>` | `OK` | Select target device (default `0B`) |
| `RW <cc>` | `OK <wwww>` | SMBus Read Word |
| `RB <cc>` | `OK <nn> <bb…>` | SMBus Read Block (`nn` = byte count) |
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
< OK SBSLINK-BRIDGE 1 ADDR=0B ARMED=0
> RW 17
< OK 02E6            (CycleCount = 742)
> RB 54
< ERR NACK not acknowledged   (OperationStatus: N/A while sealed)
```
