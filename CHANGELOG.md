# Changelog

All notable changes to SBSLink are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html): `MAJOR.MINOR.PATCH`,
with the git commit added as build metadata in builds (`0.3.0+1a2b3c4`).

## [Unreleased]

## [0.3.0] - 2026-12-02

### Changed

- The CLI defaults to `--chip auto`, like the GUI. Detection runs only for commands that depend on the chip (`status`, `dump`, `log`, `service`). Use `--chip sbs` for standard commands only.
- Versions follow SemVer everywhere: `sbslink --version`, the GUI About box and status bar, the Windows executable details, and the firmware's `PING` reply (`FW=0.3.0`). Builds carry the commit as build metadata (`0.3.0+1a2b3c4`).
- Releases are published only for `vMAJOR.MINOR.PATCH` tags. Development builds of `main` are workflow artifacts; the rolling "latest" pre-release is gone.
- GUI menus use the standard native File / Help menubar.
- GUI tabs are drawn as closed boxes.
- The developer demo is only reachable with `--demo` and opens already connected.

### Added

- GUI accessibility (WCAG 2.1 AA):
  - control edges with at least 3:1 contrast;
  - a visible focus state on every control;
  - reading-order Tab navigation, with Ctrl+Tab, F5 and F1 shortcuts;
  - chart text that follows display scaling.
- The GUI reflects every change immediately:
  - poll interval;
  - chip family, also while paused; Details is re-read and a running CSV continues in a new file;
  - window resize;
  - a pack that wakes after connecting: health and chip family are picked up automatically.
- Error messages that say how to fix the problem (busy or missing port, no bridge, lost USB, failed read).
- GUI design-system guide (`docs/gui-design.md`) and automated GUI behaviour tests.

### Fixed

- Choosing `auto` while connected re-detects the chip instead of keeping the previous family.
- Pausing and resuming no longer leaves a second poll loop running; pausing freezes the display at once.
- A CSV started within the same second as the previous one no longer overwrites it.
- CLI:
  - malformed hex no longer causes a traceback;
  - `ping` does a live round trip;
  - `service` checks its inputs before the confirmation prompt and ARM;
  - non-ASCII and BOM input is handled;
  - commands are case-insensitive;
  - keyring masking is readable on Windows consoles.
- The packaged GUI saves logs to `Documents/SBSLink/logs` instead of its start-up folder.
- GUI:
  - the selected tab no longer shrinks;
  - the chart tooltip no longer flickers during live updates;
  - drop-down lists and tables are aligned and themed.

## [0.2.0] - 2026-12-01

### Added

- Desktop GUI and standalone Windows and Linux executables (no Python needed):
  - live dashboard;
  - ECharts-style charts (power, cells with balance bars, charge, temperature);
  - pack details on sealed packs;
  - CSV recording and a read-only console.
- Chip auto-detection for the TI bq20z/bq3050, bq30z and bq40z50/bq4050 families.
- `sbslink wait`, for waking packs and checking wiring.
- Service keys:
  - TI-documented factory defaults (`--key default`);
  - a private local keyring (`sbslink keys`);
  - no OEM keys are shipped.
- Build commit in `--version`, the About box, the executable details and the firmware `PING` reply.
- Logo and branding.

## [0.1.0] - 2026-12-01

### Added

- `sbslink-bridge` ESP32 firmware (read-only build): USB-serial to SMBus bridge with an allowlisted ManufacturerAccess read query.
- `sbslink` command-line tool: telemetry, dumps, CSV logging, raw reads and gated service operations.

[Unreleased]: https://github.com/jowinjohnchemban/sbslink/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/jowinjohnchemban/sbslink/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/jowinjohnchemban/sbslink/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/jowinjohnchemban/sbslink/releases/tag/v0.1.0
