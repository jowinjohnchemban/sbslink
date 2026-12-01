# Hardware and wiring

## Target

| Item | Value | Confidence |
|---|---|---|
| Battery | Dell GK5KY, 3-cell Li-ion (~11.1 V nominal), 8-pin connector | From label |
| Gauge IC | TI BQ30472 | Not yet confirmed from the PCB marking |
| Bus | SMBus, 7-bit address `0x0B`, 100 kHz | Confirmed (gauge answers) |

## Connections

| Battery signal | ESP32 |
|---|---|
| SMBD (data) | GPIO21 (SDA) |
| SMBC (clock) | GPIO22 (SCL) |
| PACK− / battery ground | GND |
| PACK+ | **Not connected.** 11–13 V destroys the ESP32. |

Power the ESP32 from USB only.

### Connector pin numbers are not verified

Dell does not publish a GK5KY pinout. A generic 8-pin table circulated during
the investigation (1–2 PACK−, 3 SMBC, 4 SMBD, 5 ID, 6 NTC, 7–8 PACK+) is a
guess. Identify pins on your own pack:

1. With nothing connected, find PACK− by continuity to the pack's ground plane.
2. Measure each pin against PACK−. PACK+ is the ~11–13 V pin(s).
3. The SMBus lines idle at a logic level (typically ~3.3 V) and toggle during a
   bus scan. Confirm with a scope or logic probe if available.
4. Trace them on the PCB to the gauge IC if in doubt.

## Electrical safety checklist

- [ ] Measure SMBD/SMBC idle voltage before connecting. If above 3.6 V, use a
      bidirectional open-drain level shifter.
- [ ] Measure the existing pull-ups before adding any. Only add 4.7 kΩ to 3.3 V
      if the lines float with the pack disconnected from the laptop.
- [ ] Common ground between pack and ESP32.
- [ ] PACK+ isolated from all ESP32 pins.
- [ ] **Never short PACK+ to PACK−**, directly or through a resistor, to "wake"
      a pack. Wake it by inserting it into the laptop or connecting the
      approved charger.
- [ ] Don't puncture, bend, heat or open cell pouches.

## Bus troubleshooting

| Symptom | Meaning | Check |
|---|---|---|
| Every field `[ERROR]` | No communication with the gauge | Ground, SDA/SCL swap, pack asleep, bus voltage |
| Scan shows `0x01` (or other odd address) only | False ACK on floating or shorted lines, not the gauge | Pull-ups, wiring |
| Gauge at `0x0B` but occasional NACK/invalid sample | Marginal bus | Shorter wires, pull-up value, slower clock; the bridge retries 3× and the host rejects implausible values |
| Garbage characters around boot | ESP32 boot ROM prints at 74880 baud | Ignore, or set monitor to 115200 after boot |

## Bridge status LED

On most ESP32 DevKit boards the red LED is power (always on) and the blue LED
is GPIO2, which the bridge drives (`idf.py menuconfig → SBSLink bridge`;
`-1` disables it).

| Blue LED | Meaning |
|---|---|
| 3 quick blinks | Bridge booted |
| Short blip every 2 s | Idle, firmware alive |
| Short flash | Request answered `OK` |
| Long flash (¼ s) | Request answered `ERR` (e.g. NACK: battery absent or asleep) |
| Steady on | Writes **armed** |
