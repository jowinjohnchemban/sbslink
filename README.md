# SBSLink

Open tooling for inspecting **Smart Battery System (SBS)** gauges, such as TI
bq30z/bq40z-family BMS chips in laptop packs, from Windows or Linux, using a
cheap ESP32 as the USB↔SMBus adapter.

```
PC: sbslink (Python)  ⇄  USB serial  ⇄  ESP32: sbslink-bridge  ⇄  SMBus  ⇄  battery gauge
```

The ESP32 firmware only moves raw SMBus transactions. Decoding, logging and
analysis run on the PC, so you iterate in Python without re-flashing.

> **Status:** early. Reads are tested on a Dell GK5KY pack (BQ30472). Write
> operations are implemented from TI's bq30z50/55 manual but are **untested on
> hardware**.

## Safety and intended use

- Lithium-ion packs can catch fire. Never connect PACK+ to the ESP32, never
  short pack terminals, and read [docs/wiring.md](docs/wiring.md) first.
- **Read-only by default.** Writes need a firmware build option, a runtime
  `ARM`, the `--allow-write` flag and a typed confirmation.
- No unlock keys are included and the tool does not guess or brute-force
  them. Unsealing needs the pack's own key from its manufacturer or an
  authorized service source.
- Gauge flags (permanent failure, alarms, cycle count) often exist for safety
  reasons. Investigate *why* a flag is set before changing anything. Do not
  misrepresent a serviced pack's history when selling it.

## Layout

```
firmware/sbslink-bridge/   ESP32 firmware (ESP-IDF 6.1): USB-serial ↔ SMBus bridge
host/                      sbslink: Python CLI + library (Windows/Linux)
docs/wiring.md             Wiring diagram, step-by-step guide, safety, troubleshooting
docs/bridge-protocol.md    PC ↔ ESP32 serial protocol
docs/gauge-protocol.md     SBS/TI gauge commands, security, DataFlash
docs/case-studies/         Notes from specific packs (Dell GK5KY)
docs/reference/            Links to vendor manuals (PDFs kept local)
```

## Wiring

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

Only three wires: **SMBD → GPIO21, SMBC → GPIO22, PACK− → GND**. PACK+ is never
connected. Measure your pack's pins before wiring; the step-by-step guide,
pull-ups, safety checklist, LED codes and troubleshooting are in
**[docs/wiring.md](docs/wiring.md)**.

## Quick start

### 1. Flash the bridge (once)

Needs ESP-IDF 6.1. From an ESP-IDF terminal (`export.ps1` / `. export.sh`):

```
cd firmware/sbslink-bridge
idf.py set-target esp32
idf.py build
idf.py -p <PORT> flash
```

Pins (default SDA=GPIO21, SCL=GPIO22), bus speed and the write option are in
`idf.py menuconfig → SBSLink bridge`.

### 2. Install the host tool

```
cd host
python -m venv .venv
.venv\Scripts\activate          # Linux: . .venv/bin/activate
pip install -e .
```

### 3. Use it

The port is auto-detected (CP210x, CH34x, FTDI, Espressif USB). Override it
with `--port COM3`, `--port /dev/ttyUSB0` or `$SBSLINK_PORT`.

| Command | What it does |
|---|---|
| `sbslink ports` | List serial ports |
| `sbslink ping` / `scan` | Check the bridge, list bus addresses |
| `sbslink status` | Read telemetry once |
| `sbslink dump` | Read everything readable → `logs/dump-*.json` |
| `sbslink log --interval 2` | Telemetry → `logs/telemetry-*.csv` |
| `sbslink read 17` / `read 20 --block` | Read any word / block command |
| `sbslink shell` | Interactive raw protocol |
| `sbslink service <op> --allow-write` | Gated writes: `unseal`, `seal`, `df-read`, `reset-cycles`, `lt-reset` |

Add `--trace logs/trace.txt` to record every bus transaction.

On Linux, add yourself to the `dialout` (or `uucp`) group for serial access.

## License

MIT — see [LICENSE](LICENSE). TI manuals are not redistributed; see
[docs/reference/](docs/reference/README.md).
