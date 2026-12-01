# GUI design system

The desktop GUI (`host/sbslink/gui.py`) is plain Tkinter/ttk plus Pillow for charts. All
visual values come from `host/sbslink/theme.py`. Don't hardcode colours, font sizes or
off-scale spacing in widgets.

## Tokens

| Group | Tokens | Use |
|---|---|---|
| Surfaces | `BG` window, `HEADER` header/status bar, `CARD` cards/tables, `CARD_HI` inputs/secondary buttons | Darkest to lightest |
| Text | `TEXT` primary, `MUTED` secondary, `FAINT` captions/axes | All at least 5.1:1 on every surface |
| Brand meaning | `EMERALD` battery/OK, `SKY` communication/interactive, `AMBER` BMS chip/warning, `RED` alarm | Same meanings as the logo |
| States | `SEL_BG` selected tab/segment/list row, `SEL_ROW` selected table row, `ROW_ALT` zebra stripe | |
| Edges | `EDGE_CTL` edges of interactive controls (at least 3:1, WCAG 1.4.11), `BORDER` decorative dividers | |
| Data | `SERIES` = emerald, sky, amber, violet | Cells 1–4 and other multi-series charts |
| Type | `OVERLINE` 8, `CAPTION` 9, `BODY` 10, `LEAD` 11, `TITLE` 12, `ICON` 13, `HEADING` 16, `DISPLAY_SM` 18, `DISPLAY` 22 | `T.font(T.BODY)`, `T.font(T.HEADING, "bold")` |
| Spacing | `SPACE` = 0, 2, 4, 8, 12, 16, 24, 32 px | Gaps and padding |

## Components

| Component | Variants and states |
|---|---|
| Button (`TButton`) | Secondary by default; `Accent.TButton` is primary (one per view); `Icon.TButton` is for glyph buttons. Hover and pressed darken; disabled uses `FAINT` text; **focus** gives a light edge (a dark inner ring on primary) |
| Input (`TCombobox`, `TEntry`, `TSpinbox`) | `EDGE_CTL` edge; focus edge `SKY`; hover edge `MUTED`; placeholder style `Hint.TEntry` |
| Segmented toggle (`Seg.Toolbutton`) | Unselected has an `EDGE_CTL` edge; selected has a `SEL_BG` fill, `SKY` text and edge; focus gives a light edge |
| Tabs (`TNotebook`) | Same padding in every state; selected has a `SEL_BG` fill, `SKY` text and edge; Ctrl+Tab moves between tabs |
| Metric card (`MetricCard`) | Accent stripe, caption (`OVERLINE`), value (`DISPLAY`) and unit, sub-line, optional progress bar or sparkline; threshold tone `AMBER`/`RED` |
| Chip (status flags) | Neutral `CARD_HI`/`MUTED`; OK `GREEN_BG`/`EMERALD`; alarm `RED_BG`/`RED`; always text + colour |
| Status pill | Fixed width (no layout shift): Offline, Connecting, Live, Paused, No gauge, Error |
| Table (`_make_tree`) | Field / Command / Value / Raw columns; zebra `ROW_ALT`; unreadable rows in `FAINT` |
| Charts (`charts.py`) | Drawn at 2× and downsampled (anti-aliased); text follows display scaling; hover tooltip survives live updates |
| Menus | Native platform menubar (File / Help), deliberately not themed |

## Accessibility rules

- Text contrast at least 4.5:1, and control edges and state indicators at least 3:1. Check new colours with a contrast calculator.
- Everything is reachable by keyboard:
  - Tab moves through controls in reading order. The header packs from the right, so raise widgets in reading order.
  - Space and Enter activate.
  - Ctrl+Tab switches tabs, F5 refreshes ports and F1 opens About.
- Every focusable control shows a visible focus change.
- Never use colour alone; pair it with text, as in "TDA · Terminate discharge alarm".
- Tk exposes no screen-reader API on Windows. The CLI (`sbslink status`, `dump`, `log`) is the accessible alternative and must stay feature-complete for reading.

## Copy rules

- Sentence case. Buttons start with a verb ("Read pack details", "Save as JSON…").
- Errors say what happened, why, and how to fix it (see `connect_error_text`).
- Use one term per thing: **pack** (the battery), **gauge** (the BMS chip), **bridge** (the ESP32).
- Explain or avoid jargon: register names belong in tables, not in messages.

## Checking changes

The developer demo (`sbslink gui --demo`) gives a live simulated pack for every screen. See
[CONTRIBUTING.md](../CONTRIBUTING.md#working-without-hardware-demo-mode).
