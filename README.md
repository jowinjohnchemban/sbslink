<h1 align="center">
  <img src="docs/assets/banner.svg" alt="SBSLink: talk to any smart battery's BMS" width="640">
</h1>

<p align="center">
  <b>Talk to a smart battery's BMS from your PC: read, diagnose, log and service it over SMBus, with a $5 ESP32.</b>
</p>

<p align="center">
  <a href="https://github.com/jowinjohnchemban/sbslink/actions/workflows/ci.yml"><img src="https://github.com/jowinjohnchemban/sbslink/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <a href="https://github.com/jowinjohnchemban/sbslink/releases"><img src="https://img.shields.io/badge/version-0.3.0-38BDF8?style=flat&labelColor=0F172A" alt="Version 0.3.0"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-34D399?style=flat&labelColor=0F172A" alt="License: MIT"></a>
  <br>
  <img src="https://img.shields.io/badge/python-3.10%2B-38BDF8?style=flat&labelColor=0F172A&logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux-38BDF8?style=flat&labelColor=0F172A" alt="Platform: Windows | Linux">
  <img src="https://img.shields.io/badge/firmware-ESP32%20%C2%B7%20ESP--IDF%206.1-FBBF24?style=flat&labelColor=0F172A&logo=espressif&logoColor=white" alt="Firmware: ESP32, ESP-IDF 6.1">
  <img src="https://img.shields.io/badge/protocol-SMBus%20%C2%B7%20SBS%201.1-34D399?style=flat&labelColor=0F172A" alt="Protocol: SMBus, SBS 1.1">
  <!-- Static badges render while the repo is private. The version badge is checked against
       sbslink.__version__ by host/tests. Once public, the version badge can become
       https://img.shields.io/github/v/release/jowinjohnchemban/sbslink -->

</p>

Open, generic tooling for **Smart Battery System (SBS)** battery packs:
laptop, power-tool, e-bike and other smart BMS gauges. Read, diagnose, log
and service them from Windows or Linux, using a cheap ESP32 as the USB↔SMBus
adapter instead of a vendor dongle.

```
PC: sbslink (Python)  ⇄  USB serial  ⇄  ESP32: sbslink-bridge  ⇄  SMBus  ⇄  battery gauge
```

- **Works with any SBS gauge.** The standard Smart Battery commands (voltage,
  current, capacity, cycle count, status flags…) are built in.
- **Chip families add the vendor extras**: cell voltages, safety and
  permanent-failure status (even on sealed packs), seal state and gated
  service operations. Currently TI bq20z/bq3050, bq30z and bq40z50/bq4050
  ([docs/gauges/](docs/gauges/README.md)); more families plug in.
- **Auto-detects the chip family** by default (`--chip auto`; `sbslink detect --query` shows the evidence).
- **The bridge firmware is dumb on purpose.** It only moves raw SMBus
  transactions; decoding, logging and analysis run on the PC, so you iterate
  in Python without re-flashing.

> **Status:** early. Standard reads are tested on real hardware (see
> [tested packs](docs/gauges/README.md#tested-packs)). Service operations are
> implemented from vendor manuals but are **untested on hardware**.

## Safety and intended use

- Lithium-ion packs can catch fire. Never connect PACK+ to the ESP32, never
  short pack terminals, and read [docs/wiring.md](docs/wiring.md) first.
- **Read-only by default.** Writes need a firmware build option, a runtime
  `ARM`, the `--allow-write` flag and a typed confirmation. The only thing the
  bridge writes without these is an allowlisted set of documented
  ManufacturerAccess *read queries* (chip ID, status). Seal, FET and reset
  codes are refused ([details](docs/bridge-protocol.md)).
- Keys: the only built-in keys are factory defaults that TI prints in its
  public reference manuals (`--key default`, where the manual has one). OEMs
  normally change them. Keys you have the right to use (your own packs, a
  supplier, service documentation) go in your local keyring (`sbslink keys`),
  a private file outside the repo. The tool ships no OEM keys and never
  brute-forces; it tries only the keys you give it, one attempt each, waiting
  out the gauge's lockout between them.
- Gauge flags (permanent failure, alarms, cycle count) often exist for safety
  reasons. Investigate *why* a flag is set before changing anything. Do not
  misrepresent a serviced pack's history when selling it.

## Layout

```
firmware/sbslink-bridge/   ESP32 firmware (ESP-IDF 6.1): USB-serial ↔ SMBus bridge
host/                      sbslink: Python CLI + library (Windows/Linux)
docs/wiring.md             Wiring diagram, step-by-step guide, safety, troubleshooting
docs/bridge-protocol.md    PC ↔ ESP32 serial protocol
docs/gui-design.md         GUI design system: tokens, components, accessibility, copy
docs/gauges/               Supported chip families, SBS standard, tested packs, adding a family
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

**Easiest: prebuilt firmware.** Download `sbslink-bridge-<version>-esp32-merged.bin`
from the latest [release](https://github.com/jowinjohnchemban/sbslink/releases/latest)
and flash it at offset `0x0`.

Releases follow [Semantic Versioning](https://semver.org) (`vMAJOR.MINOR.PATCH`); see
[CHANGELOG.md](CHANGELOG.md). Builds of unreleased `main` commits are available as
artifacts of the [Release workflow](https://github.com/jowinjohnchemban/sbslink/actions/workflows/release.yml),
labelled `<version>+<commit>`.

```
pip install esptool
esptool --chip esp32 --port <PORT> write-flash 0x0 sbslink-bridge-<version>-esp32-merged.bin
```

Or, in Chrome or Edge without installing anything, use
[esptool-js](https://espressif.github.io/esptool-js/): connect, set the flash
address to `0x0`, select the `.bin`, then Program. Release builds are read-only
(writes disabled).

**From source** (ESP-IDF 6.1; needed to change pins or enable writes). From an
ESP-IDF terminal (`export.ps1` / `. export.sh`):

```
cd firmware/sbslink-bridge
idf.py set-target esp32
idf.py build
idf.py -p <PORT> flash
```

Pins (default SDA=GPIO21, SCL=GPIO22), bus speed, the status LED and the write
option are in `idf.py menuconfig → SBSLink bridge`.

### 2. Install the host tool

**Easiest: standalone app.** Download `sbslink-gui-<version>-windows-x64.exe`
(GUI) or `sbslink-<version>-windows-x64.exe` (CLI) from
[Releases](https://github.com/jowinjohnchemban/sbslink/releases) and run it; no
Python needed. Linux builds are there too. The executables aren't code-signed,
so Windows SmartScreen may ask you to confirm on first run.

**From source** (for development, or to run from a checkout):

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
| `sbslink chips` | List supported chip families and their service operations |
| `sbslink ping` / `scan` | Check the bridge, list bus addresses |
| `sbslink wait` | Poll until the gauge answers (waking a pack, checking wiring) |
| `sbslink detect [--query]` | Identify the chip family |
| `sbslink status` | Read telemetry once |
| `sbslink dump [--out FILE]` | Read everything readable → `logs/dump-*.json` |
| `sbslink log [--interval 2] [--count N] [--out FILE]` | Telemetry → `logs/telemetry-*.csv` (Ctrl+C stops) |
| `sbslink read 17` / `read 20 --block` | Read any word / block command |
| `sbslink shell` | Interactive raw protocol |
| `sbslink service <op> --allow-write` | Gated chip-family operations (e.g. `unseal`, `seal`, `reset-cycles`) |
| `sbslink keys` | Show your local keyring and where it lives |

Keys for `service unseal` / `full-access`: `--key <hex>`, `--key-file <path>`,
`--key default` (TRM factory default), `--key @<label>` (one keyring entry) or
`--key ring` (each keyring entry for the chip family, in order). Keyring
format: one `family kind key label` line per key, e.g.
`ti-bq40z unseal 1234ABCD my-pack`; details in `host/sbslink/keyring.py`.

Global options:

| Option | Meaning |
|---|---|
| `--chip <family>` | Chip family, or `auto` to detect it (`$SBSLINK_CHIP`; default `auto`). `sbs` reads standard commands only and sends no ManufacturerAccess queries |
| `--port <port>` | Serial port (`$SBSLINK_PORT`; default auto-detect) |
| `--addr <hex>` | Gauge address, `0B` or `0x0B` (default `0B`) |
| `--trace <file>` | Record every bridge line, with timestamps |
| `--baud <n>` | Bridge baud rate (default 115200) |
| `--version` | Version and build commit |

Environment variables: `SBSLINK_PORT`, `SBSLINK_CHIP` (as above),
`SBSLINK_LOG_DIR` (where dumps, logs and backups go; default `logs`) and
`SBSLINK_KEYS` (keyring file path).

Example: detect the chip and dump everything readable:

```
sbslink dump
```

### GUI

```
sbslink gui          # or: sbslink-gui (no console window on Windows)
```

A lightweight dark-themed desktop app in the project's colours. It needs only
Tkinter and Pillow; Pillow draws the anti-aliased charts.

- **Dashboard:** connects and goes live in one click (the chip is auto-detected).
  - Cards for voltage (with per-cell values), current, charge, temperature, cycle count and health, with sparklines and warning colours.
  - BatteryStatus flags as labelled chips, with alarms in red.
  - A hint when the bridge answers but no gauge does.
  - Every register in a table (value and raw).
  - Pause/resume, poll interval, and one-click **Record CSV** to `logs/`.
- **Charts:**
  - **Power** (voltage and current);
  - **Cells** (per-cell voltages, plus a balance bar chart showing the imbalance in mV);
  - **Charge**;
  - **Temperature**, with warning lines;
  - hover for values, and a 1, 5 or 15-minute (or All) time window.
- **Details:** pack identity, telemetry, chip status and security state (works sealed); save as JSON.
- **Console:** raw bridge protocol, read-only.
- Status pill: Offline, Connecting, Live, Paused, No gauge, Error.
- **File / Help** menu (logs folder, wiring guide, supported chips, report an issue, About).
- Keyboard: Tab through controls; Ctrl+Tab switches tabs; F5 refreshes ports; F1 opens About.
- Ports are re-detected automatically while disconnected, and the window fits laptop screens.

The GUI never writes to the gauge. Service operations stay in the CLI, behind
`--allow-write` and a typed confirmation. On Linux, Tkinter may need the
`python3-tk` package.

On Linux, add yourself to the `dialout` (or `uucp`) group for serial access.

To build the standalone executables yourself: `pip install pyinstaller`, then
`python packaging/build.py` from `host/` (output in `host/dist/`).

## Roadmap

- More chip families (bq40z80, Renesas RAJ240, Sinowealth SH366) as public documentation allows
- DataFlash read/write for the bq20z and bq40z families
- Full DataFlash backup and restore with verification
- Decoded SafetyStatus / PFStatus bits with explanations (raw values are already read, even sealed)
- Health report: capacity fade, cell imbalance, temperature history
- GUI: offline viewer for `log` CSVs, health report, gated service operations
- Calibration helpers

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Pack
reports from real hardware are especially valuable. New chip families must cite the datasheet or TRM
for every command code they use ([how to add one](docs/gauges/README.md#adding-a-chip-family)).

## License

MIT — see [LICENSE](LICENSE). TI manuals are not redistributed; see
[docs/reference/](docs/reference/README.md).
