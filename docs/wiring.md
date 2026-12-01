# Wiring guide

How to connect an ESP32 running `sbslink-bridge` to a smart battery pack's
SMBus, safely.

## Diagram

```
    PC                    ESP32 DevKit (sbslink-bridge)              Battery pack connector
 ┌───────┐   USB cable   ┌──────────────────────────────┐
 │       │═══════════════│ USB  (CP210x / CH340)        │
 │       │  power + data │                              │
 └───────┘               │ GPIO21 (SDA) ────────────────┼──────────  SMBD  (SMBus data)
                         │ GPIO22 (SCL) ────────────────┼──────────  SMBC  (SMBus clock)
                         │ GND ─────────────────────────┼──────────  PACK− (battery ground)
                         │                              │
                         │ 3V3, VIN/5V   (not used)     │      ✗     PACK+ (11–17 V): NEVER connect
                         │                              │            ID / NTC / others: leave open
                         │ GPIO2  blue LED  (status)    │
                         │ red LED          (power)     │
                         └──────────────────────────────┘
```

## Connections

| ESP32 pin | Battery signal | Notes |
|---|---|---|
| GPIO21 | SMBD (data) | Changeable in `idf.py menuconfig → SBSLink bridge` |
| GPIO22 | SMBC (clock) | Changeable in menuconfig |
| GND | PACK− | Common ground is required |
| — | PACK+ | **Never connect.** Pack voltage destroys the ESP32. |
| — | ID, NTC, other pins | Leave unconnected |

Power the ESP32 from USB only. The pack powers its own gauge.

## Step by step

### 1. Identify the pack's pins

Measure them. Don't rely on a published or generic pinout: connector
layouts differ between packs, and a guessed pin can put pack voltage on the
ESP32.

1. With nothing connected, find **PACK−** by continuity to the pack's ground
   plane.
2. Measure every pin against PACK−. **PACK+** is the pin (or pins) at full
   pack voltage, e.g. ~11–13 V on a 3-cell pack.
3. **SMBD / SMBC** are thin traces that idle at a logic level (often
   ~3.3 V) and run to the gauge IC. Confirm by tracing the PCB, or with a
   logic probe or scope during a bus scan.

Record what you find (photo plus table) in a case study under
[case-studies/](case-studies/).

### 2. Check the bus voltage

If SMBD/SMBC idle **above 3.6 V**, put a bidirectional open-drain level
shifter between the pack and the ESP32. ESP32 GPIOs are 3.3 V only.

### 3. Connect

1. Ground first: **PACK− → GND**.
2. **SMBD → GPIO21**, **SMBC → GPIO22**. Keep the wires short (under 20 cm).
3. Check again that nothing touches PACK+.

### 4. Power up and check

1. Plug the ESP32 into the PC. The blue LED blinks 3×, then blips every 2 s.
2. Run `sbslink scan`. A smart battery gauge answers at **`0x0B`**.
3. Run `sbslink status` for a first telemetry read.

If nothing answers, see [Troubleshooting](#troubleshooting).

## Pull-ups

SMBus needs pull-up resistors on SMBD and SMBC. The pack normally has its
own, and the ESP32's weak internal pull-ups (~45 kΩ) are on by default
(menuconfig option). Measure before adding anything. Add external **4.7 kΩ
to 3.3 V** only if the lines float with the pack out of its laptop.

## Safety checklist

- [ ] SMBD/SMBC idle voltage measured; level shifter fitted if above 3.6 V.
- [ ] Existing pull-ups measured before adding any.
- [ ] Common ground between pack and ESP32.
- [ ] PACK+ isolated from every ESP32 pin.
- [ ] **Never short PACK+ to PACK−**, directly or through a resistor, to
      "wake" a pack. Wake it in its laptop or with its approved charger.
- [ ] Don't puncture, bend, heat or open cell pouches.

## Status LED

On most ESP32 DevKit boards the red LED is power (always on) and the blue LED
is GPIO2, which the bridge drives (menuconfig; `-1` disables it).

| Blue LED | Meaning |
|---|---|
| 3 quick blinks | Bridge booted |
| Short blip every 2 s | Idle, firmware alive |
| Short flash | Request answered `OK` |
| Long flash (¼ s) | Request answered `ERR` (e.g. NACK: pack absent or asleep) |
| Steady on | Writes **armed** |

## Troubleshooting

| Symptom | Likely cause | Check |
|---|---|---|
| `sbslink` says no ESP32 port found | Driver or cable | `sbslink ports`; install the CP210x/CH340 driver; use a data (not charge-only) USB cable |
| `no sbslink-bridge answering` | Wrong firmware or port | Flash `sbslink-bridge`; pass `--port` |
| `sbslink scan` finds nothing, reads give `NACK` | Pack not connected, asleep, or wiring | Ground, SDA/SCL swap, wake pack in laptop/charger, bus voltage |
| Scan shows an odd address (e.g. `0x01`) but not `0x0B` | False ACK on floating or shorted lines | Pull-ups, shorts between SMBD/SMBC |
| Gauge at `0x0B` but occasional NACK or implausible value | Marginal bus | Shorter wires, pull-up value, slower clock (menuconfig). The bridge retries 3× and the host rejects implausible values |
| Blue LED solid on | Writes armed | Send `DISARM`, or reset the ESP32 |
| Blue LED dark, no heartbeat | Firmware not running or LED disabled | Re-flash; check the LED GPIO in menuconfig |
