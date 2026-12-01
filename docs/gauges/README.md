# Supported gauges

SBSLink has two layers:

1. **Standard SBS** ([sbs.md](sbs.md)): the Smart Battery Data Specification
   v1.1 commands. Every SBS gauge answers these, so `sbslink status`, `dump`
   and `log` work on any smart battery out of the box.
2. **Chip families**: vendor-specific extras such as cell voltages, safety and
   permanent-failure status (also while sealed, through ManufacturerAccess
   queries), security state and gated service operations. Select one with
   `--chip` or `SBSLINK_CHIP`, or let SBSLink detect it (`--chip auto`, the default).

```
sbslink chips                          # list families
sbslink --chip ti-bq30z dump           # standard + TI extras
```

## Chip families

| `--chip` | Parts | Unseal | Source | Status |
|---|---|---|---|---|
| `sbs` | Any SBS v1.1 gauge | — | Smart Battery Data Spec v1.1 | Reads tested |
| [`ti-bq20z`](ti-bq20z.md) | bq20z40/45, bq20z90/95, bq3050 | two words | TI SLUU313A, SLUU264A, SLUU485A | From TRMs; untested on hardware |
| [`ti-bq30z`](ti-bq30z.md) | bq30z50/55, OEM BQ30472 | SHA-1 challenge | TI SLUU852A | Reads tested; service ops untested |
| [`ti-bq40z`](ti-bq40z.md) | bq40z50 (-R1..R5), bq4050 | two words | TI SLUUCH2, SLUUAQ3A | From TRMs; untested on hardware |

Not covered yet (no public command reference; use `sbs`): Renesas RAJ240xxx,
Sinowealth SH366xxx, O2Micro OZ-series. See [../reference/](../reference/README.md).

## Auto-detection

```
sbslink detect            # passive: reads only
sbslink detect --query    # + documented DeviceType query
sbslink dump             # detects the family (default --chip auto), then uses it
```

The GUI defaults to `auto`.

1. **Passive (reads only):** standard SBS strings and the *shape* of
   OperationStatus `0x54`. A 4-byte block suggests bq30z/bq40z (unsealed); a
   word suggests bq20z/bq3050. Sealed TI gauges and non-TI gauges NACK here,
   so the passive stage is often inconclusive.
2. **Query (`--query`, or `--chip auto`, the default):** sends the ManufacturerAccess
   DeviceType query (`0x0001`, documented as read-only in every TI manual
   above), then checks *which channel* answers:

   | Answer on | Family |
   |---|---|
   | ManufacturerBlockAccess `0x44`, echoing `0x0001` | `ti-bq40z` |
   | ManufacturerData `0x23`, 2 bytes | `ti-bq30z` |
   | ManufacturerAccess `0x00` word | `ti-bq20z` |

   A known DeviceType value raises the confidence to *high*. The family is
   used only at *medium* or *high* confidence; otherwise the tool falls back
   to `sbs`.

The query is a write of an allowlisted subcommand. The bridge firmware accepts
only `0x0001`–`0x0003` and `0x0050`–`0x0057` through `MQ`, never seal, FET or
reset codes (see [../bridge-protocol.md](../bridge-protocol.md)).

## Tested packs

| Pack | Gauge | Family | Result | Notes |
|---|---|---|---|---|
| Dell GK5KY (3S) | BQ30472 (unconfirmed marking) | `ti-bq30z` (expected) | Standard reads OK; sealed; auto-detect not yet run on it | [case study](../case-studies/dell-gk5ky.md) |

Add your pack with a pull request: include `sbslink dump` output with serial
numbers removed.

## Adding a chip family

1. Create `host/sbslink/chips/<family>.py` with a `ChipFamily` instance:
   - `telemetry`: extra registers to read every sample
   - `status`: status registers for `dump`
   - `mac_status` / `mac_read`: ManufacturerAccess status queries and their readback channel
   - `device_types`: known DeviceType values, each with its source
   - `security_mode` / `is_unsealed`: how to read the security state
   - `service_ops`: named, gated operations (`ServiceOp`)
2. Register it in `FAMILIES` in `host/sbslink/chips/__init__.py`.
3. Document it here as `docs/gauges/<family>.md`, citing the datasheet or TRM
   section for every command code and DataFlash offset. Don't add a code you
   can't cite.
4. Add unit tests in `host/tests/`.
