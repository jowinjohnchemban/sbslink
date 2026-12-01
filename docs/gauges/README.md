# Supported gauges

SBSLink has two layers:

1. **Standard SBS** ([sbs.md](sbs.md)): the Smart Battery Data Specification
   v1.1 commands. Every SBS gauge answers these, so `sbslink status`, `dump`
   and `log` work on any smart battery out of the box.
2. **Chip families**: vendor-specific extras such as cell voltages, safety and
   permanent-failure status, security state (sealed/unsealed) and gated
   service operations. Select one with `--chip` or `SBSLINK_CHIP`.

```
sbslink chips                          # list families
sbslink --chip ti-bq30z dump           # standard + TI extras
```

## Chip families

| `--chip` | Covers | Source | Status |
|---|---|---|---|
| `sbs` (default) | Any SBS v1.1 gauge | Smart Battery Data Specification v1.1 | Reads tested |
| `ti-bq30z` | TI bq30z / bq40z family: bq30z50/55, bq40z50, OEM variants (e.g. BQ30472) | TI SLUU852A | Reads tested; service ops untested |

## Tested packs

| Pack | Gauge | Family | Result | Notes |
|---|---|---|---|---|
| Dell GK5KY (3S) | BQ30472 (unconfirmed marking) | `ti-bq30z` | Standard reads OK; sealed | [case study](../case-studies/dell-gk5ky.md) |

Add your pack with a pull request: include `sbslink dump` output with serial
numbers removed.

## Adding a chip family

1. Create `host/sbslink/chips/<family>.py` with a `ChipFamily` instance:
   - `telemetry`: extra registers to read every sample
   - `status`: status registers for `dump`
   - `security_mode` / `is_unsealed`: how to read the security state
   - `service_ops`: named, gated operations (`ServiceOp`)
2. Register it in `FAMILIES` in `host/sbslink/chips/__init__.py`.
3. Document it here as `docs/gauges/<family>.md`, citing the datasheet or TRM
   section for every command code and DataFlash offset. Don't add a code you
   can't cite.
4. Add unit tests in `host/tests/`.
