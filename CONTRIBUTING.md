# Contributing to SBSLink

Thanks for helping make SBSLink the go-to open tool for smart battery packs.
The most valuable contributions are **reports from real packs** and **new
chip families backed by documentation**.

## Ground rules

- **Safety first.** Read [docs/wiring.md](docs/wiring.md). Never connect PACK+
  to the ESP32. Never short pack terminals.
- **Cite everything.** Every command code, bit position and DataFlash offset
  must cite a datasheet or technical reference (document number and section).
  If you can't cite it, don't add it. Community sources (forums) may be used
  for hints only and must be labelled as such.
- **No leaked keys, no guessing.** The only keys accepted are factory
  defaults printed in the chip vendor's own public manual, cited like any
  other value. Don't contribute OEM keys, key lists or brute-force logic.
  Service operations make one attempt with the key the user supplies (or the
  documented default).
- **Read-only by default.** Anything that changes gauge state must stay
  behind the existing gates: firmware build option, runtime `ARM`,
  `--allow-write` and typed confirmation. The GUI stays read-only.
- **Don't commit vendor PDFs.** Link to them in `docs/reference/README.md`.
- **Remove serial numbers** and other identifying data from dumps and logs.

## Report a pack

Open a **Pack report** issue with:

1. Pack model and label details (no serial numbers).
2. The gauge IC marking from the PCB, if you can see it.
3. The output of `sbslink --chip auto dump` and `sbslink detect --query`.
4. What works and what doesn't.

Confirmed reports are added to [docs/gauges/README.md](docs/gauges/README.md#tested-packs).

## Add a chip family

See [docs/gauges/README.md](docs/gauges/README.md#adding-a-chip-family). In short:

1. `host/sbslink/chips/<family>.py` with a `ChipFamily`.
2. Register it in `host/sbslink/chips/__init__.py`.
3. `docs/gauges/<family>.md` with citations.
4. Unit tests with simulated replies in `host/tests/`, including detection.
5. If the family needs new ManufacturerAccess *read queries*, extend the
   bridge allowlist only for subcommands its manual documents as read-only.

## Development

```
# host tool
cd host
python -m venv .venv && .venv/Scripts/activate      # Linux: . .venv/bin/activate
pip install -e . pyflakes
python -m pyflakes sbslink tests
python -m unittest discover -s tests

# bridge firmware (ESP-IDF 6.1)
cd firmware/sbslink-bridge
idf.py build
```

CI runs the same checks on Windows and Linux and builds the firmware.

## Commits and pull requests

- One logical change per commit, with a message that explains *why*.
- Keep firmware, host and docs changes in separate commits where practical.
- Make sure CI passes, and fill in the pull request checklist.
