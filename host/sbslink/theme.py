"""SBSLink GUI theme: brand palette on Tk's built-in 'clam' engine (no extra dependencies).

Colour meaning follows the logo: emerald = battery, sky = communication,
amber = BMS chip / warnings, deep navy = surfaces.
"""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# Surfaces
BG = "#0A1224"        # window
HEADER = "#070D1C"    # header / status bar
CARD = "#111C33"      # cards, tables
CARD_HI = "#18253F"   # hover, inputs, secondary buttons
BORDER = "#22324F"    # decorative dividers / card outlines
EDGE_CTL = "#5A6F94"  # interactive control boundaries: >= 3:1 on every surface (WCAG 1.4.11)

# Text (all >= 4.5:1 on CARD)
TEXT = "#E8EEF7"
MUTED = "#A3B1C6"
FAINT = "#8A99B2"     # >= 5.1:1 on every surface (WCAG AA); the old #7586A0 failed on inputs/selection

# Brand accents
EMERALD = "#34D399"
SKY = "#38BDF8"
SKY_HI = "#7DD3FC"
AMBER = "#FBBF24"
RED = "#F87171"
RED_BG = "#3A1520"
GREEN_BG = "#0F2E26"
AMBER_BG = "#33270B"

ON_ACCENT = "#06121F"  # text on sky/emerald buttons
SEL_BG = "#0C2A3D"     # selected tab / list row / segment: sky tint
SEL_ROW = "#1D3557"    # selected table row / text selection
ROW_ALT = "#0E1830"    # zebra stripe on tables
VIOLET = "#A78BFA"     # 4th data series
SERIES = (EMERALD, SKY, AMBER, VIOLET)  # categorical order for multi-series charts (cells 1-4)

# Type scale (points; Tk scales with display DPI). Use these, not literal sizes.
OVERLINE, CAPTION, BODY, LEAD, TITLE, ICON, HEADING, DISPLAY_SM, DISPLAY = 8, 9, 10, 11, 12, 13, 16, 18, 22

# Spacing scale (pixels): layout gaps and paddings come from this 4-px rhythm.
SPACE = (0, 2, 4, 8, 12, 16, 24, 32)

if sys.platform == "win32":
    FAMILY, MONO = "Segoe UI", "Consolas"
elif sys.platform == "darwin":
    FAMILY, MONO = "Helvetica Neue", "Menlo"
else:
    FAMILY, MONO = "DejaVu Sans", "DejaVu Sans Mono"


_images: list = []


def _box(root, fill: str, edge: str, size: int = 8) -> tk.PhotoImage:
    """Small solid image with a 1 px edge, for 9-slice image elements (stretched by ttk)."""
    img = tk.PhotoImage(master=root, width=size, height=size)
    img.put(fill, to=(0, 0, size, size))
    for box in ((0, 0, size, 1), (0, size - 1, size, size), (0, 0, 1, size), (size - 1, 0, size, size)):
        img.put(edge, to=box)
    return img


def font(size: int = 10, weight: str = "normal") -> tuple:
    return (FAMILY, size, weight)


def apply(root: tk.Tk) -> ttk.Style:
    """Configure ttk styles and Tk option defaults for the whole app."""
    root.configure(background=BG)
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        try:
            tkfont.nametofont(name).configure(family=FAMILY, size=10)
        except tk.TclError:
            pass

    # Classic Tk widgets and popdowns (combobox list, menus)
    # Combobox drop-down list: roomy rows, inner margin, subtle tinted selection
    root.option_add("*TCombobox*Listbox.background", CARD_HI)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", SEL_BG)
    root.option_add("*TCombobox*Listbox.selectForeground", SKY)
    root.option_add("*TCombobox*Listbox.font", font(10))
    root.option_add("*TCombobox*Listbox.selectBorderWidth", 0)   # >0 draws a 3D bevel on the selection
    root.option_add("*TCombobox*Listbox.borderWidth", 6)         # inner margin
    root.option_add("*TCombobox*Listbox.relief", "flat")
    root.option_add("*TCombobox*Listbox.highlightThickness", 0)
    root.option_add("*TCombobox*Listbox.activeStyle", "none")
    # Menus are left to the platform (standard native menubar look); not themed on purpose.

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=TEXT, fieldbackground=CARD_HI, bordercolor=BORDER,
                lightcolor=BORDER, darkcolor=BORDER, troughcolor=CARD, focuscolor=SKY,
                selectbackground=SKY, selectforeground=ON_ACCENT, insertcolor=TEXT, font=font(10))

    s.configure("TFrame", background=BG)
    s.configure("Card.TFrame", background=CARD)
    s.configure("Header.TFrame", background=HEADER)
    s.configure("TLabel", background=BG, foreground=TEXT)
    s.configure("Muted.TLabel", foreground=MUTED)
    s.configure("Faint.TLabel", foreground=FAINT)
    s.configure("Header.TLabel", background=HEADER, foreground=MUTED)
    s.configure("Card.TLabel", background=CARD, foreground=TEXT)
    s.configure("CardMuted.TLabel", background=CARD, foreground=MUTED)
    s.configure("Title.TLabel", font=font(15, "bold"))
    s.configure("Section.TLabel", foreground=MUTED, font=font(9, "bold"))

    # Buttons: secondary (default), primary (sky), danger-ish ghost
    # Focus (WCAG 2.4.7): keyboard focus changes the control edge to TEXT (light) on dark
    # controls, and to a dark inner ring on the sky primary button.
    s.configure("TButton", background=CARD_HI, foreground=TEXT, bordercolor=EDGE_CTL, lightcolor=CARD_HI,
                darkcolor=CARD_HI, padding=(14, 7), focusthickness=0, relief="flat")
    s.map("TButton",
          background=[("disabled", CARD), ("pressed", BORDER), ("active", BORDER)],
          foreground=[("disabled", FAINT)],
          bordercolor=[("focus", TEXT), ("disabled", BORDER)])
    s.configure("Accent.TButton", background=SKY, foreground=ON_ACCENT, bordercolor=SKY, lightcolor=SKY,
                darkcolor=SKY, font=font(10, "bold"))
    s.map("Accent.TButton",
          background=[("disabled", CARD_HI), ("pressed", SKY_HI), ("active", SKY_HI)],
          foreground=[("disabled", FAINT)],
          bordercolor=[("focus", ON_ACCENT), ("disabled", BORDER)],
          lightcolor=[("focus", ON_ACCENT), ("active", SKY_HI)],
          darkcolor=[("focus", ON_ACCENT), ("active", SKY_HI)])
    s.configure("Icon.TButton", padding=(8, 3), font=(FAMILY, ICON))

    # Inputs
    for widget in ("TCombobox", "TSpinbox", "TEntry"):
        s.configure(widget, fieldbackground=CARD_HI, background=CARD_HI, foreground=TEXT, arrowcolor=MUTED,
                    bordercolor=EDGE_CTL, lightcolor=CARD_HI, darkcolor=CARD_HI, padding=(8, 5),
                    insertcolor=TEXT)
        s.map(widget,
              fieldbackground=[("readonly", CARD_HI), ("disabled", CARD)],
              background=[("pressed", BORDER), ("active", CARD_HI), ("readonly", CARD_HI)],  # arrow area
              foreground=[("disabled", FAINT), ("readonly", TEXT)],
              bordercolor=[("focus", SKY), ("hover", MUTED)],
              lightcolor=[("pressed", CARD_HI), ("focus", CARD_HI)],
              darkcolor=[("pressed", CARD_HI), ("focus", CARD_HI)],
              arrowcolor=[("pressed", SKY), ("hover", TEXT)],
              selectbackground=[("readonly", CARD_HI)], selectforeground=[("readonly", TEXT)])
    s.configure("Hint.TEntry", foreground=FAINT)   # placeholder text
    # border around the drop-down list
    s.configure("ComboboxPopdownFrame", background=CARD_HI, bordercolor=BORDER, lightcolor=BORDER,
                darkcolor=BORDER, borderwidth=1, relief="solid")
    s.configure("TCheckbutton", background=BG, foreground=TEXT, indicatorbackground=CARD_HI,
                indicatorforeground=SKY)
    s.map("TCheckbutton", background=[("active", BG)], indicatorbackground=[("selected", CARD_HI)])

    # Tabs: borderless segmented pills; the selected one is tinted sky
    s.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0),
                bordercolor=BG, lightcolor=BG, darkcolor=BG)
    s.configure("TNotebook.Tab", background=BG, foreground=MUTED, padding=(18, 8), borderwidth=1, relief="flat",
                font=font(10, "bold"), lightcolor=BG, darkcolor=BG, bordercolor=BG)
    s.map("TNotebook.Tab",
          padding=[("selected", (18, 8))],   # clam shrinks the selected tab; keep every state identical
          background=[("selected", SEL_BG), ("active", CARD_HI)],
          foreground=[("selected", SKY), ("active", TEXT)],
          lightcolor=[("selected", SEL_BG), ("active", CARD_HI)],
          darkcolor=[("selected", SEL_BG), ("active", CARD_HI)],
          # selected tab: sky outline (state visible by more than colour tint); keyboard focus: light outline
          bordercolor=[("selected", "focus", TEXT), ("selected", SKY), ("active", CARD_HI)],
          expand=[("selected", (0, 0, 0, 0))])
    s.layout("TNotebook", [("Notebook.client", {"sticky": "nswe"})])
    # clam's Notebook.tab draws only top/left/right (a tab normally merges into a bordered pane),
    # and there is no pane border here, so selected tabs looked open at the bottom. Tabs are drawn
    # with an image element instead: a closed box (fill + 1 px edge) per state, stretched to size.
    # This also drops the dashed focus ring; focus shows as a light edge.
    if "Tab.box" not in s.element_names():
        boxes = {name: _box(root, fill, edge) for name, (fill, edge) in {
            "normal": (BG, BG), "hover": (CARD_HI, CARD_HI),
            "selected": (SEL_BG, SKY), "selected_focus": (SEL_BG, TEXT)}.items()}
        _images.extend(boxes.values())   # Tk images must stay referenced
        s.element_create("Tab.box", "image", boxes["normal"],
                         ("selected", "focus", boxes["selected_focus"]), ("selected", boxes["selected"]),
                         ("active", boxes["hover"]), border=2, sticky="nswe")
    s.layout("TNotebook.Tab", [("Tab.box", {"sticky": "nswe", "children": [
        ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
            ("Notebook.label", {"side": "top", "sticky": ""})]})]})])

    # Segmented toggles (chart view / time window), ECharts-toolbox style
    s.configure("Seg.Toolbutton", background=CARD_HI, foreground=MUTED, padding=(12, 5), borderwidth=1,
                bordercolor=EDGE_CTL, lightcolor=CARD_HI, darkcolor=CARD_HI, font=font(9, "bold"),
                anchor="center", focusthickness=0)
    s.map("Seg.Toolbutton",
          background=[("selected", SEL_BG), ("active", BORDER)],
          foreground=[("selected", SKY), ("active", TEXT)],
          lightcolor=[("selected", SEL_BG)], darkcolor=[("selected", SEL_BG)],
          bordercolor=[("focus", TEXT), ("selected", SKY)])

    # Tables
    s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT, rowheight=28,
                bordercolor=CARD, lightcolor=CARD, darkcolor=CARD, borderwidth=0, font=font(10))
    s.map("Treeview", background=[("selected", SEL_ROW)], foreground=[("selected", TEXT)])
    s.configure("Treeview.Heading", background=CARD_HI, foreground=MUTED, relief="flat", padding=(3, 6),
                font=font(9, "bold"), bordercolor=CARD_HI, lightcolor=CARD_HI, darkcolor=CARD_HI)
    s.map("Treeview.Heading", background=[("active", BORDER)])
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])  # borderless

    # Scrollbars: thin and quiet
    for orient in ("Vertical", "Horizontal"):
        s.configure(f"{orient}.TScrollbar", background=CARD_HI, troughcolor=CARD, bordercolor=CARD,
                    lightcolor=CARD_HI, darkcolor=CARD_HI, arrowcolor=MUTED, gripcount=0, arrowsize=12)
        s.map(f"{orient}.TScrollbar", background=[("active", BORDER)])
    return s
