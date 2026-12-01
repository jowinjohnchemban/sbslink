# Reference documents

Vendor PDFs are copyrighted and are **not** committed to this repository
(`*.pdf` here is git-ignored). Download them locally into this folder; the
suggested filenames are what the docs and code comments refer to.

| Document | Chip family | Suggested local file | Source |
|---|---|---|---|
| Smart Battery Data Specification v1.1 | `sbs` | — | SBS-IF (sbs-forum.org archive) |
| bq20z40/bq20z45 Technical Reference (SLUU313A) | `ti-bq20z` | `bq20z40-bq20z45_TRM_SLUU313A.pdf` | <https://www.ti.com/lit/ug/sluu313a/sluu313a.pdf> |
| bq20z90-V1.50/bq20z95 Technical Reference (SLUU264A) | `ti-bq20z` | `bq20z90-bq20z95_TRM_SLUU264A.pdf` | <https://www.ti.com/lit/ug/sluu264a/sluu264a.pdf> |
| bq3050 Technical Reference (SLUU485A) | `ti-bq20z` | `bq3050_TRM_SLUU485A.pdf` | <https://www.ti.com/lit/ug/sluu485a/sluu485a.pdf> |
| bq30z50-R1/bq30z55-R1 Technical Reference (SLUU852A) | `ti-bq30z` | `bq30z50-55-R1_TRM_SLUU852A.pdf` | <https://www.ti.com/lit/pdf/sluu852> |
| BQ40Z50-R4 Technical Reference Manual (SLUUCH2) | `ti-bq40z` | `bq40z50-R4_TRM_SLUUCH2.pdf` | <https://www.ti.com/lit/ug/sluuch2/sluuch2.pdf> |
| BQ4050 Technical Reference Manual (SLUUAQ3A) | `ti-bq40z` | `bq4050_TRM_SLUUAQ3A.pdf` | <https://www.ti.com/lit/ug/sluuaq3a/sluuaq3a.pdf> |

Section numbers in the code and docs ("TRM x.y", "A.1.2.3") refer to these
documents.

## Not yet covered (public information is limited)

| Vendor / part | Notes |
|---|---|
| Renesas RAJ240xxx | Notebook battery management ICs; SBS-compatible per datasheet. Detailed command reference not public. Use `--chip sbs`. |
| Sinowealth SH366xxx | SH366006: SBS 1.1-compatible gauge and protection IC. Use `--chip sbs`. |
| O2Micro OZ-series | No public SBS command reference found. Use `--chip sbs`. |
| TI bq40z80, bq28z610, bq27z… | bq40z80 likely close to `ti-bq40z` but unverified; bq28z/bq27z are I²C gauges, not SBS. |
