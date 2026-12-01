# Case study: Dell GK5KY

## Pack

| Item | Value | Confidence |
|---|---|---|
| Battery | Dell GK5KY, 3-cell Li-ion (~11.1 V nominal), 8-pin connector | From label |
| Gauge IC | TI BQ30472 | Not yet confirmed from the PCB marking |
| Bus | SMBus, 7-bit address `0x0B`, 100 kHz | Confirmed (gauge answered) |

### Connector pinout: not verified

Dell does not publish a GK5KY pinout. A generic 8-pin table circulated during
the investigation (1–2 PACK−, 3 SMBC, 4 SMBD, 5 ID, 6 NTC, 7–8 PACK+) is a
**guess**. Identify the pins on your own pack as described in
[../wiring.md](../wiring.md#1-identify-the-packs-pins) and record them here.

## Objective

A Dell GK5KY pack reports end-of-life (cycle limit reached) while the cells
still hold charge. The aim is to understand the gauge's state using an ESP32
over SMBus, and whether the cycle count / end-of-life condition can be
legitimately serviced.

## Timeline

| Date | Step | Result |
|---|---|---|
| Early | Exploratory work with ChatGPT: chip background, wiring, first reader sketch | Mixed accuracy; see corrections below |
| Early | First reader run | All fields `[ERROR]` |
| Early | I²C scan | Only `0x01` (false ACK, not the gauge) |
| Early | Wiring/wake fixed, reader re-run | Gauge answering at `0x0B`; telemetry below |
| Early | Guessed-key unseal + LT_RESET + cycle write proposed | Not validated; retracted |
| 2026-12-01 | Code reviewed against TI TRM SLUU852A; redesigned as SBSLink (ESP32 SMBus bridge + PC tool), read-only by default | This repository |

## Telemetry captured (first successful run, 14 s → 180 s)

| Field | Value |
|---|---|
| Temperature | 33.2–33.7 °C (with bad samples: −273.5 °C at ~70 s, `[ERROR]` at ~130 s and ~138 s, −273.6 °C at ~178 s) |
| Voltage | 11 436–11 438 mV |
| Current | 0 mA |
| RemainingCapacity | 2656 mAh |
| FullChargeCapacity | 2697 mAh |
| CycleCount | 742 |
| BatteryStatus | `0x08C0` |
| RelativeStateOfCharge | 98 % |

The −273 °C values were failed reads converted as if valid. The bridge now retries failed reads and the host tool
rejects out-of-range raw values.

## Analysis

- **`0x08C0` = TDA + INIT + DSG.** The old decoder printed `[]`, and an earlier
  interpretation (“discharging, fully charged, healthy”) was wrong.
  **Terminate Discharge Alarm (bit 11) is set at 98 % SOC**, which is not a
  normal low-charge condition. It suggests the gauge is blocking discharge,
  possibly from a safety or permanent-failure condition or an OEM end-of-life
  policy. SafetyStatus / PFStatus would show why. They NACK as direct SBS
  reads (`0x51`/`0x53`) while sealed, but the bq30z manual documents them as
  ManufacturerAccess queries (`0x0051`/`0x0053`, TRM 11.1.37/11.1.39) that do
  work sealed. `sbslink --chip auto dump` reads them (`mac_status` section).
- FCC 2697 mAh is only meaningful relative to DesignCapacity (`0x18`), which
  had not been read yet. `sbslink --chip ti-bq30z dump` now includes it.
- Cell-level voltages (`0x3C`–`0x3F`) had not been read. Now included.
- Nothing here proves the cells are healthy.

## Open questions

1. Confirm the gauge marking on the PCB really is BQ30472.
2. DesignCapacity, manufacture date, cell voltages: run `sbslink --chip ti-bq30z dump`.
3. Why TDA is set at high SOC: run `sbslink --chip auto dump` and decode `safety_status` / `pf_status`.
4. Exact Dell end-of-life message (BIOS / OS) and Dell built-in diagnostics result.
5. Unseal key: pack-specific; only from Dell or an authorized service source.

## Not to repeat

- Guessed or brute-forced keys.
- Writes to `0x17`.
- Shorting PACK+ to PACK− to wake the pack.
- Any state-changing command run automatically from `setup()`.
