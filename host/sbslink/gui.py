"""SBSLink desktop GUI (Tkinter, Windows/Linux). No dependencies beyond pyserial.

Read-only by design: live dashboard, chart, CSV recording, pack details/dump
and a read-only raw console. State-changing service operations stay in the CLI
(`sbslink service ... --allow-write`).

All serial I/O runs on one worker thread; the UI thread never blocks.
"""

from __future__ import annotations

import csv
import json
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
import types
import webbrowser
from collections import deque
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from . import __version__, charts, demo
from . import theme as T
from .buildinfo import commit
from .bridge import BridgeError
from .chips import FAMILIES, get_family
from .detect import detect
from .readout import KNOWN_USB_VIDS, csv_columns, dump, list_ports, read_all, telemetry_regs
from .sbs import battery_status_flags, temperature_c

def _default_log_dir() -> Path:
    """$SBSLINK_LOG_DIR, else ./logs from a source checkout, else Documents/SBSLink/logs for the
    packaged app (its working directory can be anything, e.g. System32 from a shortcut)."""
    if os.environ.get("SBSLINK_LOG_DIR"):
        return Path(os.environ["SBSLINK_LOG_DIR"])
    if getattr(sys, "frozen", False):
        docs = Path.home() / "Documents"
        return (docs if docs.is_dir() else Path.home()) / "SBSLink" / "logs"
    return Path("logs")


LOG_DIR = _default_log_dir()
REPO_URL = "https://github.com/jowinjohnchemban/sbslink"
DOCS_URL = REPO_URL + "/blob/main/docs"
ASSETS = Path(__file__).resolve().parent / "assets"
WRITE_COMMANDS = ("ARM", "WW", "WB")
CHART_POINTS = 3600   # one hour at 1 s polling
CHART_VIEWS = ("Power", "Cells", "Charge", "Temperature")
CHART_WINDOWS = {"1 min": 60, "5 min": 300, "15 min": 900, "All": None}
SPARK_POINTS = 60
PAUSE_TEXT, RESUME_TEXT = "‖  Pause", "▶  Resume"
CONSOLE_HINT = "Type a bridge command, e.g. RW 09 or SCAN, then Enter"
PORT_REFRESH_MS = 2000
DEMO_PORT_LABEL = "demo - simulated pack"

ALARM_FLAGS = {"OCA", "TCA", "OTA", "TDA", "RCA", "RTA"}
FLAG_NAMES = {  # SBS 1.1 BatteryStatus
    "OCA": "Over-charged alarm", "TCA": "Terminate charge alarm", "OTA": "Over-temperature alarm",
    "TDA": "Terminate discharge alarm", "RCA": "Remaining capacity alarm", "RTA": "Remaining time alarm",
    "INIT": "Initialized", "DSG": "Discharging", "FC": "Fully charged", "FD": "Fully discharged",
}


# ---------------------------------------------------------------------------
# Worker thread: owns the Bridge, runs jobs in order
# ---------------------------------------------------------------------------
class Worker(threading.Thread):
    def __init__(self, results: queue.Queue):
        super().__init__(daemon=True)
        self.jobs: queue.Queue = queue.Queue()
        self.results = results
        self.bridge = None
        self.busy = threading.Event()

    def submit(self, job, on_done) -> None:
        """job(worker) runs on this thread; on_done(result, error) on the UI thread."""
        self.busy.set()
        self.jobs.put((job, on_done))

    def run(self) -> None:
        while True:
            job, on_done = self.jobs.get()
            try:
                result, error = job(self), None
            except Exception as e:  # reported to the UI, never kills the thread
                result, error = None, e
            if self.jobs.empty():
                self.busy.clear()
            self.results.put((on_done, result, error))


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------
class MetricCard(tk.Frame):
    """Caption, big value + unit, secondary line, optional progress bar, accent stripe."""

    def __init__(self, master, caption: str, unit: str, accent: str, bar: bool = False, compact: bool = False,
                 spark: bool = False):
        super().__init__(master, background=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        self.accent = accent
        tk.Frame(self, background=accent, height=3).pack(fill="x")
        body = tk.Frame(self, background=T.CARD, padx=16, pady=8 if compact else 12)
        body.pack(fill="both", expand=True)
        tk.Label(body, text=caption.upper(), background=T.CARD, foreground=T.MUTED,
                 font=T.font(T.OVERLINE, "bold")).pack(anchor="w")
        row = tk.Frame(body, background=T.CARD)
        row.pack(anchor="w", pady=(2 if compact else 4, 0))
        self.value = tk.Label(row, text="—", background=T.CARD, foreground=T.TEXT,
                              font=T.font(T.DISPLAY_SM if compact else T.DISPLAY, "bold"))
        self.value.pack(side="left")
        self.unit = tk.Label(row, text=unit, background=T.CARD, foreground=T.MUTED, font=T.font(T.LEAD))
        self.unit.pack(side="left", padx=(6, 0), pady=(6 if compact else 10, 0))  # optical: unit on number baseline
        self.sub = tk.Label(body, text=" ", background=T.CARD, foreground=T.FAINT, font=T.font(T.CAPTION), anchor="w")
        self.sub.pack(anchor="w", fill="x")
        self.fraction: float | None = None
        self.bar_color = accent
        self.bar = None
        if bar:
            self.bar = tk.Canvas(body, height=6, background=T.CARD, highlightthickness=0)
            self.bar.pack(fill="x", pady=(8, 0))
            self.bar.bind("<Configure>", lambda e: self._draw_bar())
        self.spark = None
        self._spark_photo = None
        self._spark_data: tuple[list[float], str | None] = ([], None)
        if spark:  # ECharts-style mini area line of recent samples
            self.spark = tk.Label(body, background=T.CARD, bd=0, height=1)
            self.spark.pack(fill="x", pady=(8, 0))
            self.spark.bind("<Configure>", lambda e: self._draw_spark())

    def set_spark(self, values: list[float], color: str | None = None) -> None:
        self._spark_data = (values, color)
        self._draw_spark()

    def _draw_spark(self) -> None:
        if not self.spark:
            return
        values, color = self._spark_data
        w = self.spark.winfo_width()
        if w < 20:
            return
        self._spark_photo = ImageTk.PhotoImage(charts.sparkline(w, 22, values, color or self.accent))
        self.spark.configure(image=self._spark_photo, height=22)

    def set(self, value: str, sub: str = " ", fraction: float | None = None, tone: str | None = None) -> None:
        self.value.configure(text=value, foreground=tone or T.TEXT)
        self.sub.configure(text=sub or " ")
        self.fraction = fraction
        self.bar_color = tone or self.accent
        self._draw_bar()

    def _draw_bar(self) -> None:
        if not self.bar:
            return
        c = self.bar
        c.delete("all")
        w = c.winfo_width()
        c.create_rectangle(0, 0, w, 6, fill=T.CARD_HI, width=0)
        if self.fraction is not None:
            c.create_rectangle(0, 0, max(0.0, min(1.0, self.fraction)) * w, 6, fill=self.bar_color, width=0)


class ChartView(tk.Canvas):
    """Shows Pillow-rendered charts; overlays an ECharts-style axis tooltip on hover.

    `spec()` returns (kind, kwargs) built by the App from its sample history:
    kind "line" -> charts.line_chart, kind "cells" -> line chart + cell_bars side by side.
    """

    def __init__(self, master, spec):
        super().__init__(master, background=T.CARD, highlightthickness=0)
        self.spec = spec
        self.layout: charts.Layout | None = None
        self._photos: list = []
        self._after = None
        self._pointer: tuple[int, int] | None = None   # last hover position, kept across live re-renders
        self.bind("<Configure>", lambda e: self.schedule())
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)

    def _on_motion(self, event) -> None:
        self._pointer = (event.x, event.y)
        self._hover(event)

    def _on_leave(self, event) -> None:
        self._pointer = None
        self.delete("hover")

    def schedule(self, delay: int = 60) -> None:
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(delay, self.render)

    def render(self) -> None:
        self._after = None
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or h < 50:
            return
        kind, kw = self.spec()
        self.delete("all")
        self._photos.clear()
        if kind == "cells":
            left = int(w * 0.64)
            line_img, self.layout = charts.line_chart(left, h, **kw["line"])
            bars_img = charts.cell_bars(w - left - 1, h, kw["cells"])
            self._place(line_img, 0)
            self.create_line(left, 16, left, h - 16, fill=T.BORDER)
            self._place(bars_img, left + 1)
        else:
            img, self.layout = charts.line_chart(w, h, **kw)
            self._place(img, 0)
        if self._pointer:  # live update: keep the tooltip where the pointer is instead of flickering
            x, y = self._pointer
            self._hover(types.SimpleNamespace(x=x, y=y))

    def _place(self, img, x: int) -> None:
        photo = ImageTk.PhotoImage(img)
        self._photos.append(photo)
        self.create_image(x, 0, image=photo, anchor="nw")

    def _hover(self, event) -> None:
        self.delete("hover")
        lay = self.layout
        if not lay or not lay.ranges or not (lay.x0 <= event.x <= lay.x1 and lay.y0 <= event.y <= lay.y1):
            return
        t = lay.t_of(event.x)
        rows = []
        snap_t = None
        for s in lay.series:
            p = charts.nearest([q for q in s.points if q[0] >= lay.t0], t)
            if p is None:
                continue
            snap_t = p[0] if snap_t is None else snap_t
            rows.append((s, p))
        if not rows:
            return
        x = lay.x_of(snap_t)
        self.create_line(x, lay.y0, x, lay.y1, fill=T.FAINT, dash=(3, 3), tags="hover")
        for s, (pt, pv) in rows:
            y = lay.y_of(pv, s.axis)
            self.create_oval(x - 5, y - 5, x + 5, y + 5, fill=s.color, outline=T.CARD, width=2, tags="hover")
        # tooltip box
        lines = [(None, charts.fmt_time(snap_t))] + [
            (s.color, f"{s.name}   {charts.fmt_value(v, s.digits)} {s.unit}".rstrip()) for s, (_, v) in rows]
        width = max(len(text) for _, text in lines) * 7 + 34
        height = len(lines) * 20 + 12
        bx = x + 14 if x + 14 + width < lay.x1 else x - 14 - width
        by = max(lay.y0, min(event.y - height / 2, lay.y1 - height))
        self.create_rectangle(bx, by, bx + width, by + height, fill=T.HEADER, outline=T.BORDER, tags="hover")
        for i, (color, text) in enumerate(lines):
            ty = by + 16 + i * 20
            if color:
                self.create_oval(bx + 12, ty - 4, bx + 20, ty + 4, fill=color, outline=color, tags="hover")
            self.create_text(bx + (28 if color else 12), ty, text=text, anchor="w", tags="hover",
                             fill=T.TEXT if color else T.MUTED, font=T.font(T.CAPTION, "bold" if color else "normal"))


def connect_error_text(port: str, error) -> str:
    """What happened + why + how to fix, for a failed connect."""
    code = getattr(error, "code", "")
    if code == "NOBRIDGE":
        return (f"No SBSLink bridge answered on {port}.\n\nCheck that the ESP32 is plugged in and "
                "flashed with the sbslink-bridge firmware (see Help > Wiring guide).")
    if code == "PORT":
        return (f"{port} is busy or unavailable.\n\nClose other programs using it (serial monitors, "
                "another SBSLink window), or unplug and replug the ESP32, then try again.")
    return f"Couldn't connect on {port}: {error}\n\nCheck the USB cable and try again."


def read_error_text(error) -> str:
    code = getattr(error, "code", "")
    if code == "PORT":
        return "Lost connection to the bridge (USB unplugged?). Reconnect it, then press Connect."
    return f"Couldn't read the pack: {error}. Check the wiring, then try again."


def _port_name(p) -> str:
    """Short adapter name for the port list: 'CP210x', not 'Silicon Labs CP210x USB to UART Bridge (COM3)'."""
    if p.vid in KNOWN_USB_VIDS:
        return KNOWN_USB_VIDS[p.vid]
    desc = (p.description or "").replace(f"({p.device})", "").strip()
    return desc if desc and desc != "n/a" else "serial port"


def _section(master, text: str, bg: str = T.BG) -> tk.Label:
    return tk.Label(master, text=text.upper(), background=bg, foreground=T.MUTED, font=T.font(T.OVERLINE, "bold"))


def split_value(name: str, r: dict) -> tuple[str, str]:
    """Readout text -> (display value, raw). '32.1 C (raw 0x0BEA)' -> ('32.1 °C', '0x0BEA')."""
    if "error" in r:
        return "not readable (" + r["error"].split()[0] + ")", ""
    text = r.get("text", "")
    m = re.search(r"\s*\(raw (0x[0-9A-Fa-f]+)\)", text)
    raw = m.group(1) if m else ""
    value = re.sub(r"\s+", " ", text[:m.start()] + text[m.end():] if m else text).strip()
    if len(value) >= 2 and value[0] == value[-1] == "'":
        value = value[1:-1]                      # strings: drop repr quotes
    if name.startswith("temperature") and value.endswith(" C"):
        value = value[:-2] + " °C"
    return value, raw


def _make_tree(master, hierarchical: bool = False) -> ttk.Treeview:
    """Register table. Flat tables use headings only, so 'Field' lines up with its rows."""
    frame = tk.Frame(master, background=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
    if hierarchical:
        tree = ttk.Treeview(frame, columns=("cmd", "value", "raw"), show="tree headings")
        tree.heading("#0", text="Field", anchor="w")
        tree.column("#0", width=260, stretch=False)
    else:
        tree = ttk.Treeview(frame, columns=("field", "cmd", "value", "raw"), show="headings")
        tree.heading("field", text="Field", anchor="w")
        tree.column("field", width=230, stretch=False)
    tree.heading("cmd", text="Command", anchor="w")
    tree.heading("value", text="Value", anchor="w")
    tree.heading("raw", text="Raw", anchor="w")
    tree.column("cmd", width=110, stretch=False)
    tree.column("value", width=340, stretch=False)
    tree.column("raw", width=120)   # last column takes the slack, so Raw stays next to Value
    tree.tag_configure("odd", background=T.ROW_ALT)
    tree.tag_configure("err", foreground=T.FAINT)
    tree.tag_configure("section", foreground=T.SKY, font=T.font(T.BODY, "bold"))
    sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)
    tree.frame = frame
    return tree


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self, demo_mode: bool = False):
        super().__init__()
        self.demo_mode = demo_mode   # developer: simulated pack only, connected on start
        self.title("SBSLink (demo)" if demo_mode else "SBSLink")
        self._fit_to_screen()
        T.apply(self)
        # chart text follows Windows display scaling like the rest of the UI (tk scaling is px/pt)
        charts.set_ui_scale(float(self.tk.call("tk", "scaling")) / (96 / 72))
        self._set_icon()

        self.results: queue.Queue = queue.Queue()
        self.worker = Worker(self.results)
        self.worker.start()

        self.connected = False
        self.polling = False
        chip_env = os.environ.get("SBSLINK_CHIP", "auto")
        self.auto_chip = chip_env == "auto"
        self.chip = FAMILIES["sbs"] if self.auto_chip else get_family(chip_env)
        self.design_capacity: int | None = None
        self.bridge_info = ""
        self.start_time = time.monotonic()
        self.history: dict[str, deque] = {}
        self.csv_file = None
        self.csv_writer = None
        self.last_dump: dict | None = None
        self._needs_detect = False
        self._dc_pending = False

        self.closing = False
        self._poll_id = None
        self._ports_id = None
        self._build_ui()
        self.refresh_ports()
        self._pump_id = self.after(50, self._pump_results)
        self._auto_refresh_ports()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        if demo_mode:
            self.after(200, self.toggle_connect)

    # -- window chrome ----------------------------------------------------
    def _fit_to_screen(self) -> None:
        """Size to the screen (leaving room for the taskbar and title bar) and centre."""
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(1180, sw - 60)
        h = min(800, sh - 110)
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2 - 30)
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.minsize(min(820, w), min(560, h))
        if sw <= 1280 or sh <= 800:
            self.compact = True   # smaller cards on laptop-size screens
        else:
            self.compact = False

    def _set_icon(self) -> None:
        self._icon_img = self._logo_small = None
        try:
            self._icon_img = tk.PhotoImage(file=str(ASSETS / "icon.png"))  # keep references
            self._logo_small = self._icon_img.subsample(2)
            self.iconphoto(True, self._icon_img)
        except (tk.TclError, OSError):
            pass  # cosmetic only

    def _menus(self) -> dict:
        """Standard File / Help menubar contents."""
        return {
            "File": [
                ("Open logs folder", self.open_logs),
                None,
                ("Exit", self.on_close, "Alt+F4"),
            ],
            "Help": [
                ("Wiring guide", lambda: webbrowser.open(DOCS_URL + "/wiring.md")),
                ("Supported chips", lambda: webbrowser.open(DOCS_URL + "/gauges/README.md")),
                ("Report an issue", lambda: webbrowser.open(REPO_URL + "/issues/new/choose")),
                None,
                ("About SBSLink", self.show_about, "F1"),
            ],
        }

    def _build_menubar(self) -> None:
        """Native menubar (the platform's standard look; Alt+F / Alt+H via underlines)."""
        bar = tk.Menu(self, tearoff=False)
        for name, items in self._menus().items():
            menu = tk.Menu(bar, tearoff=False)
            for item in items:
                if item is None:
                    menu.add_separator()
                else:
                    label, command, shortcut = (*item, "")[:3]
                    menu.add_command(label=label, command=command, accelerator=shortcut)
            bar.add_cascade(label=name, menu=menu, underline=0)
        self.config(menu=bar)

    def open_logs(self) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        path = str(LOG_DIR.resolve())
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606 - opens Explorer on our own folder
        else:
            webbrowser.open("file://" + path)

    def show_about(self) -> None:
        win = tk.Toplevel(self, background=T.CARD)
        win.title("About SBSLink")
        win.resizable(False, False)
        win.transient(self)
        frame = tk.Frame(win, background=T.CARD, padx=24, pady=24)
        frame.pack()
        if self._icon_img:
            tk.Label(frame, image=self._icon_img, background=T.CARD).pack()
        title = tk.Frame(frame, background=T.CARD)
        title.pack(pady=(12, 0))
        for text, color in (("SBS", T.EMERALD), ("Link", T.SKY)):
            tk.Label(title, text=text, background=T.CARD, foreground=color, font=T.font(T.HEADING, "bold"),
                     padx=0, bd=0).pack(side="left")
        tk.Label(frame, text=f"Version {__version__} · build {commit()}", background=T.CARD,
                 foreground=T.MUTED).pack()
        tk.Label(frame, justify="center", wraplength=380, background=T.CARD, foreground=T.TEXT, text=(
            "Talk to any smart battery's BMS: read, diagnose, log and service SBS gauges "
            "through an ESP32 USB-SMBus bridge.")).pack(pady=(12, 8))
        tk.Label(frame, justify="center", wraplength=380, background=T.CARD, foreground=T.AMBER, text=(
            "This window never writes to the gauge. Lithium-ion packs can catch fire: "
            "read the wiring guide before connecting one.")).pack(pady=(0, 12))
        link = tk.Label(frame, text=REPO_URL, background=T.CARD, foreground=T.SKY, cursor="hand2")
        link.pack()
        link.bind("<Button-1>", lambda e: webbrowser.open(REPO_URL))
        tk.Label(frame, text="MIT License · © SBSLink contributors", background=T.CARD,
                 foreground=T.FAINT).pack(pady=(8, 16))
        ttk.Button(frame, text="Close", command=win.destroy).pack()
        win.grab_set()

    # -- layout -----------------------------------------------------------
    def _build_ui(self) -> None:
        self.bind_all("<F1>", lambda e: self.show_about())
        self.bind_all("<F5>", lambda e: self.refresh_ports())
        self._build_menubar()
        self._build_header()
        self._build_statusbar()
        self.tabs = ttk.Notebook(self)
        self.tabs.enable_traversal()   # Ctrl+Tab / Ctrl+Shift+Tab between tabs
        self.tabs.pack(fill="both", expand=True, padx=16, pady=(12, 8))
        self._build_dashboard_tab()
        self._build_chart_tab()
        self._build_details_tab()
        self._build_console_tab()
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self._chart_visible() and self.chart.schedule(10))
        self._show_dashboard(False)

    def _build_header(self) -> None:
        bar = tk.Frame(self, background=T.HEADER, padx=16, pady=8)
        bar.pack(fill="x")
        if self._logo_small:
            tk.Label(bar, image=self._logo_small, background=T.HEADER).pack(side="left")
        word = tk.Frame(bar, background=T.HEADER)
        word.pack(side="left", padx=(8, 0))
        for text, color in (("SBS", T.EMERALD), ("Link", T.SKY)):
            tk.Label(word, text=text, background=T.HEADER, foreground=color, font=T.font(T.HEADING, "bold"),
                     padx=0, bd=0).pack(side="left")

        self.pill = tk.Label(bar, font=T.font(T.CAPTION, "bold"), padx=12, pady=4, width=13)  # fixed: no header shift
        self.pill.pack(side="right")
        self.connect_btn = ttk.Button(bar, text="Connect", style="Accent.TButton", command=self.toggle_connect)
        self.connect_btn.pack(side="right", padx=(0, 16))

        self.chip_var = tk.StringVar(value="auto" if self.auto_chip else self.chip.key)
        chip_box = ttk.Combobox(bar, textvariable=self.chip_var, values=["auto", *FAMILIES], width=9,
                                state="readonly")
        chip_box.pack(side="right", padx=(8, 16))
        chip_box.bind("<<ComboboxSelected>>", lambda e: self.on_chip_change())
        tk.Label(bar, text="Chip", background=T.HEADER, foreground=T.MUTED).pack(side="right")

        refresh = ttk.Button(bar, text="⟳", width=3, style="Icon.TButton", command=self.refresh_ports)
        refresh.pack(side="right", padx=(4, 16))
        self.port_var = tk.StringVar()
        self.port_box = ttk.Combobox(bar, textvariable=self.port_var, width=30, state="readonly")
        self.port_box.pack(side="right", padx=(8, 0))
        tk.Label(bar, text="Port", background=T.HEADER, foreground=T.MUTED).pack(side="right")
        self._set_pill("offline")
        # The bar packs from the right, so creation order is reversed; Tab follows stacking
        # order, so raise the controls in reading order: Port, refresh, Chip, Connect.
        for w in (self.port_box, refresh, chip_box, self.connect_btn):
            w.lift()

    def _build_statusbar(self) -> None:
        bar = tk.Frame(self, background=T.HEADER, padx=16, pady=8)
        bar.pack(side="bottom", fill="x")
        self.status_var = tk.StringVar(value="Not connected")
        tk.Label(bar, textvariable=self.status_var, background=T.HEADER, foreground=T.MUTED,
                 anchor="w").pack(side="left", fill="x", expand=True)
        self.info_var = tk.StringVar(value=self._idle_info())
        tk.Label(bar, textvariable=self.info_var, background=T.HEADER, foreground=T.FAINT).pack(side="right")

    def _build_dashboard_tab(self) -> None:
        tab = tk.Frame(self.tabs, background=T.BG, pady=8)
        self.tabs.add(tab, text="Dashboard")

        # Empty state (disconnected)
        self.empty = tk.Frame(tab, background=T.BG)
        card = tk.Frame(self.empty, background=T.CARD, padx=32, pady=32, highlightthickness=1,
                        highlightbackground=T.BORDER)
        card.place(relx=0.5, rely=0.45, anchor="center")
        if self._icon_img:
            tk.Label(card, image=self._icon_img, background=T.CARD).pack()
        tk.Label(card, text="Connect to a battery's BMS", background=T.CARD, foreground=T.TEXT,
                 font=T.font(T.HEADING, "bold")).pack(pady=(12, 2))
        tk.Label(card, text="SBSLink reads smart-battery gauges over SMBus through an ESP32 bridge.",
                 background=T.CARD, foreground=T.MUTED).pack(pady=(0, 16))
        steps = [
            "Flash sbslink-bridge to an ESP32 and plug it in over USB.",
            "Wire SMBD → GPIO21, SMBC → GPIO22, PACK− → GND. Never connect PACK+.",
            "Pick the port above and press Connect.",
        ]
        for n, text in enumerate(steps, 1):
            row = tk.Frame(card, background=T.CARD)
            row.pack(anchor="w", pady=4)
            tk.Label(row, text=str(n), width=2, background=T.CARD_HI, foreground=T.SKY,
                     font=T.font(T.BODY, "bold")).pack(side="left")
            tk.Label(row, text=text, background=T.CARD, foreground=T.TEXT).pack(side="left", padx=(12, 0))
        buttons = tk.Frame(card, background=T.CARD)
        buttons.pack(pady=(24, 0))
        ttk.Button(buttons, text="Connect", style="Accent.TButton", command=self.toggle_connect).pack(side="left")
        ttk.Button(buttons, text="Wiring guide",
                   command=lambda: webbrowser.open(DOCS_URL + "/wiring.md")).pack(side="left", padx=(8, 0))

        # Live view (connected)
        self.live = tk.Frame(tab, background=T.BG)
        self.banner = tk.Label(self.live, background=T.AMBER_BG, foreground=T.AMBER, anchor="w", padx=16, pady=8,
                               text="The bridge is connected, but no battery gauge answers (address 0x0B). Check the "
                                    "SMBD, SMBC and GND wires, or wake the pack on its charger.")
        grid = tk.Frame(self.live, background=T.BG)
        grid.pack(fill="x", pady=(4, 0))
        self.grid_frame = grid
        specs = [  # key, caption, unit, accent, progress bar, sparkline
            ("voltage", "Voltage", "V", T.SKY, False, True),
            ("current", "Current", "A", T.SKY, False, True),
            ("soc", "Charge", "%", T.EMERALD, True, False),
            ("temp", "Temperature", "°C", T.AMBER, False, True),
            ("cycles", "Cycle count", "", T.SKY, False, False),
            ("health", "Health", "%", T.EMERALD, True, False),
        ]
        self.cards: dict[str, MetricCard] = {}
        for i, (key, caption, unit, accent, bar, spark) in enumerate(specs):
            c = MetricCard(grid, caption, unit, accent, bar, compact=self.compact, spark=spark)
            c.grid(row=i // 3, column=i % 3, sticky="nsew", padx=(0 if i % 3 == 0 else 6, 0 if i % 3 == 2 else 6),
                   pady=4 if self.compact else 6)
            self.cards[key] = c
        for col in range(3):
            grid.columnconfigure(col, weight=1, uniform="cards")

        flags = tk.Frame(self.live, background=T.BG)
        flags.pack(fill="x", pady=(8 if self.compact else 12, 0))
        _section(flags, "Battery status").pack(side="left", padx=(0, 12))
        self.chips = tk.Frame(flags, background=T.BG)
        self.chips.pack(side="left", fill="x", expand=True)

        ctl = tk.Frame(self.live, background=T.BG)
        ctl.pack(fill="x", pady=(8 if self.compact else 16, 8))
        _section(ctl, "All registers").pack(side="left")
        self.record_btn = ttk.Button(ctl, text="●  Record CSV", command=self.toggle_recording)
        self.record_btn.pack(side="right")
        self.poll_btn = ttk.Button(ctl, text=PAUSE_TEXT, width=10, command=self.toggle_polling)
        self.poll_btn.pack(side="right", padx=(0, 8))
        tk.Label(ctl, text="s", background=T.BG, foreground=T.MUTED).pack(side="right", padx=(4, 16))
        self.interval_var = tk.DoubleVar(value=1.0)
        # a new interval applies now, not after the old (possibly 60 s) wait
        self.interval_var.trace_add("write", lambda *_: self.polling and self.connected and self._restart_poll())
        ttk.Spinbox(ctl, from_=0.5, to=60, increment=0.5, textvariable=self.interval_var,
                    width=5).pack(side="right")
        tk.Label(ctl, text="Every", background=T.BG, foreground=T.MUTED).pack(side="right", padx=(0, 8))

        self.table = _make_tree(self.live)
        self.table.frame.pack(fill="both", expand=True)
        self._set_flags(None)

    def _build_chart_tab(self) -> None:
        tab = tk.Frame(self.tabs, background=T.BG, padx=0, pady=12)
        self.tabs.add(tab, text="Charts")
        self.chart_tab = tab
        top = tk.Frame(tab, background=T.BG)
        top.pack(fill="x")

        self.chart_view = tk.StringVar(value="Power")
        views = tk.Frame(top, background=T.BG)
        views.pack(side="left")
        for name in CHART_VIEWS:
            ttk.Radiobutton(views, text=name, value=name, variable=self.chart_view, style="Seg.Toolbutton",
                            command=self._refresh_chart).pack(side="left", padx=(0, 2))

        self.chart_window = tk.StringVar(value="5 min")
        windows = tk.Frame(top, background=T.BG)
        windows.pack(side="right")
        for name in CHART_WINDOWS:
            ttk.Radiobutton(windows, text=name, value=name, variable=self.chart_window, style="Seg.Toolbutton",
                            command=self._refresh_chart).pack(side="left", padx=(2, 0))
        tk.Label(top, text="Window", background=T.BG, foreground=T.MUTED).pack(side="right", padx=(0, 8))

        wrap = tk.Frame(tab, background=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        wrap.pack(fill="both", expand=True, pady=(8, 0))
        self.chart = ChartView(wrap, self._chart_spec)
        self.chart.pack(fill="both", expand=True)

    def _series(self, field: str, scale: float = 1.0) -> list[tuple[float, float]]:
        return [(t, v * scale) for t, v in self.history.get(field, ())]

    def _chart_spec(self):
        """Build the current chart from history (ECharts-like option per view)."""
        view = self.chart_view.get()
        window = CHART_WINDOWS.get(self.chart_window.get())
        empty = "Waiting for readings. Charts fill in as data arrives." if self.connected else \
            "Connect to a pack to see charts."
        common = dict(window=window, empty=empty)
        S = charts.Series
        if view == "Power":
            return "line", dict(title="Voltage and current", units=("V", "A"), **common, series=[
                S("Voltage", self._series("voltage", 1e-3), T.SKY, 0, area=True, unit="V", digits=3),
                S("Current", self._series("current", 1e-3), T.AMBER, 1, unit="A", digits=3)])
        if view == "Cells":
            colors = T.SERIES
            series, latest = [], []
            has_cells = any(r.name.startswith("cell") for r in telemetry_regs(self.chip))
            for n in range(1, 5) if has_cells else ():
                pts = self._series(f"cell{n}_voltage", 1e-3)
                if pts and pts[-1][1] > 0:
                    series.append(S(f"Cell {n}", pts, colors[n - 1], unit="V", digits=3))
                    latest.append(round(pts[-1][1] * 1000))
            if self.connected and not has_cells:
                common["empty"] = ("This chip family doesn't report per-cell voltages. "
                                   "Set Chip to auto to detect a supported one.")
            line = dict(title="Cell voltages", units=("V", ""), series=series, **common)
            return "cells", dict(line=line, cells=latest)
        if view == "Charge":
            return "line", dict(title="State of charge", units=("%", ""), fixed={0: (0, 100)}, **common,
                                series=[S("Charge", self._series("relative_soc"), T.EMERALD, area=True,
                                          unit="%", digits=0)],
                                marks=[charts.MarkLine(20, "low 20 %", T.AMBER),
                                       charts.MarkLine(10, "critical 10 %", T.RED)])
        return "line", dict(title="Temperature", units=("°C", ""), **common,
                            series=[S("Temperature", self._series("temperature_c"), T.AMBER, area=True,
                                      unit="°C", digits=1)],
                            marks=[charts.MarkLine(45, "warm 45 °C", T.AMBER),
                                   charts.MarkLine(55, "hot 55 °C", T.RED)])

    def _build_details_tab(self) -> None:
        tab = tk.Frame(self.tabs, background=T.BG, pady=12)
        self.tabs.add(tab, text="Details")
        top = tk.Frame(tab, background=T.BG)
        top.pack(fill="x")
        self.read_info_btn = ttk.Button(top, text="Read pack details", style="Accent.TButton", command=self.read_info,
                                        state="disabled")
        self.read_info_btn.pack(side="left")
        self.save_dump_btn = ttk.Button(top, text="Save as JSON…", command=self.save_dump, state="disabled")
        self.save_dump_btn.pack(side="left", padx=8)
        self.security = tk.Label(top, text="", background=T.BG, font=T.font(T.CAPTION, "bold"), padx=12, pady=4)
        self.security.pack(side="right")
        tk.Label(tab, background=T.BG, foreground=T.FAINT, anchor="w", text=(
            "Identity, live values and chip status. Read-only, and works on sealed packs.")).pack(fill="x", pady=(8, 8))
        self.info_tree = _make_tree(tab, hierarchical=True)
        self.info_tree.frame.pack(fill="both", expand=True)

    def _build_console_tab(self) -> None:
        tab = tk.Frame(self.tabs, background=T.BG, pady=12)
        self.tabs.add(tab, text="Console")
        tk.Label(tab, background=T.BG, foreground=T.FAINT, anchor="w", text=(
            "Send raw bridge commands: PING, SCAN, ADDR, RW, RB, MQ. Writing to the pack is only "
            "possible from the command line (sbslink … --allow-write).")).pack(fill="x")
        wrap = tk.Frame(tab, background=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        wrap.pack(fill="both", expand=True, pady=8)
        self.console = tk.Text(wrap, height=20, font=(T.MONO, 10), state="disabled", background=T.CARD,
                               foreground=T.TEXT, insertbackground=T.TEXT, relief="flat", padx=12, pady=12,
                               selectbackground=T.SEL_ROW, highlightthickness=0)
        self.console.tag_configure("cmd", foreground=T.SKY)
        self.console.tag_configure("err", foreground=T.RED)
        self.console.tag_configure("note", foreground=T.FAINT)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.console.yview)
        self.console.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.console.pack(fill="both", expand=True)
        row = tk.Frame(tab, background=T.BG)
        row.pack(fill="x")
        self.console_entry = ttk.Entry(row, font=(T.MONO, 10))
        self.console_entry.pack(side="left", fill="x", expand=True)
        self.console_entry.bind("<Return>", lambda e: self.send_console())
        self.console_entry.bind("<FocusIn>", lambda e: self._console_hint(False))
        self.console_entry.bind("<FocusOut>", lambda e: self._console_hint(not self.console_entry.get()))
        self._hint_on = False
        self._console_hint(True)
        ttk.Button(row, text="Send", command=self.send_console).pack(side="left", padx=(8, 0))

    def _console_hint(self, show: bool) -> None:
        """Placeholder text for the console input (ttk.Entry has none built in)."""
        e = self.console_entry
        if show and not self._hint_on:
            e.insert(0, CONSOLE_HINT)
            e.configure(style="Hint.TEntry")
            self._hint_on = True
        elif not show and self._hint_on:
            e.delete(0, "end")
            e.configure(style="TEntry")
            self._hint_on = False

    # -- small UI helpers -------------------------------------------------
    def _set_pill(self, state: str) -> None:
        text, fg, bg = {
            "offline": ("●  Offline", T.MUTED, T.CARD_HI),
            "connecting": ("●  Connecting…", T.SKY, T.SEL_BG),
            "live": ("●  Live", T.EMERALD, T.GREEN_BG),
            "paused": ("‖  Paused", T.SKY, T.SEL_BG),
            "nogauge": ("●  No gauge", T.AMBER, T.AMBER_BG),
            "error": ("●  Error", T.RED, T.RED_BG),
        }[state]
        self.pill.configure(text=text, foreground=fg, background=bg)

    @staticmethod
    def _idle_info() -> str:
        return f"v{__version__} · build {commit()} · read-only"

    def _catch_up_after_wake(self) -> None:
        """The gauge answers now: fetch what connect couldn't (design capacity, chip family)."""
        if self.design_capacity is None and not self._dc_pending:
            self._dc_pending = True

            def got(value, error):
                self._dc_pending = False
                if not error:
                    self.design_capacity = value

            self.worker.submit(lambda w: w.bridge.read_word(0x18), got)
        if self._needs_detect and self.auto_chip:
            self._needs_detect = False
            self._detect_chip()

    def _status(self, text: str) -> None:
        self.status_var.set(text)

    def _show_dashboard(self, connected: bool) -> None:
        if connected:
            self.empty.pack_forget()
            self.live.pack(fill="both", expand=True)
        else:
            self.live.pack_forget()
            self.empty.pack(fill="both", expand=True)

    def _set_flags(self, raw: int | None) -> None:
        for w in self.chips.winfo_children():
            w.destroy()
        if raw is None:
            tk.Label(self.chips, text="—", background=T.BG, foreground=T.FAINT).pack(side="left")
            return
        for flag in battery_status_flags(raw):
            if flag in ALARM_FLAGS or (flag.startswith("EC=") and flag != "EC=OK"):
                fg, bg = T.RED, T.RED_BG
            elif flag == "EC=OK":
                fg, bg = T.EMERALD, T.GREEN_BG
            else:
                fg, bg = T.MUTED, T.CARD_HI
            name = FLAG_NAMES.get(flag)
            if flag == "EC=OK":
                text = "No error"
            elif flag.startswith("EC="):
                text = f"Error · {flag[3:]}"
            else:
                text = f"{flag} · {name}" if name else flag
            tk.Label(self.chips, text=text, foreground=fg, background=bg, font=T.font(T.CAPTION, "bold"),
                     padx=12, pady=4).pack(side="left", padx=(0, 8))
        tk.Label(self.chips, text=f"0x{raw:04X}", background=T.BG, foreground=T.FAINT,
                 font=(T.MONO, 9)).pack(side="left", padx=(4, 0))

    def _console_print(self, text: str, tag: str | None = None) -> None:
        self.console.configure(state="normal")
        self.console.insert("end", text + "\n", tag or ())
        self.console.see("end")
        self.console.configure(state="disabled")

    def _fill_tree(self, tree: ttk.Treeview, results: dict, parent: str = "") -> None:
        flat = "field" in tree.cget("columns")
        for n, (name, r) in enumerate(results.items()):
            tags = ("odd",) if n % 2 else ()
            if "error" in r:
                tags += ("err",)
            value, raw = split_value(name, r)
            if flat:
                tree.insert(parent, "end", values=(name, r["cmd"], value, raw), tags=tags)
            else:
                tree.insert(parent, "end", text=name, values=(r["cmd"], value, raw), tags=tags)

    def _numeric_fields(self) -> list[str]:
        names = [r.name for r in telemetry_regs(self.chip) if r.kind in ("u16", "s16")]
        return ["temperature_c" if n == "temperature" else n for n in names if n != "battery_status"]

    def _refresh_chart(self) -> None:
        self.chart.schedule(10)

    def _chart_visible(self) -> bool:
        try:
            return self.tabs.select() == str(self.chart_tab)
        except tk.TclError:
            return False

    def _pump_results(self) -> None:
        if self.closing:
            return
        try:
            while True:
                on_done, result, error = self.results.get_nowait()
                on_done(result, error)
        except queue.Empty:
            pass
        self._pump_id = self.after(50, self._pump_results)

    # -- ports and connection ---------------------------------------------
    def refresh_ports(self) -> None:
        if self.demo_mode:   # demo: the simulated pack is the only "port"; nothing to pick
            self.port_box.configure(values=[DEMO_PORT_LABEL], state="disabled")
            self.port_var.set(DEMO_PORT_LABEL)
            return
        ports = list_ports()
        labels = [f"{p.device} - {_port_name(p)}" for p in ports]
        if labels != list(self.port_box.cget("values") or ()):
            self.port_box.configure(values=labels)
        known = [lbl for p, lbl in zip(ports, labels) if p.vid in KNOWN_USB_VIDS]
        if self.port_var.get() not in labels:
            self.port_var.set((known or labels or [""])[0])

    def _auto_refresh_ports(self) -> None:
        """Pick up plugged/unplugged adapters while disconnected."""
        if self.closing:
            return
        if not self.connected:
            self.refresh_ports()
        self._ports_id = self.after(PORT_REFRESH_MS, self._auto_refresh_ports)

    def on_chip_change(self) -> None:
        choice = self.chip_var.get()
        self.auto_chip = choice == "auto"
        if not self.auto_chip:
            self._set_chip(get_family(choice))
            self._status(f"Chip family set to {self.chip.title}")
        elif self.connected:
            self._detect_chip()   # 'auto' while connected: detect now, not only at the next connect
        else:
            self._status("Chip family will be detected on connect")

    def _detect_chip(self) -> None:
        self._status("Detecting chip family…")

        def done(detection, error):
            if not self.connected or not self.auto_chip:
                return   # disconnected or user picked a family meanwhile
            if error:
                self._status(read_error_text(error))
                return
            self._apply_detection(detection)
            self._status(f"Auto-detected: {detection.summary()}")

        self.worker.submit(lambda w: detect(w.bridge, query=True), done)

    def _apply_detection(self, detection) -> None:
        use = detection.family if detection.confidence in ("medium", "high") else "sbs"
        self._set_chip(FAMILIES[use or "sbs"])
        self._console_print(f"auto-detect: {detection.summary()}", "note")
        for line in detection.evidence:
            self._console_print(f"  - {line}", "note")

    def _set_chip(self, chip) -> None:
        had_details = self.last_dump is not None
        self.chip = chip
        self.table.delete(*self.table.get_children())
        # results from the previous family are no longer valid
        self.info_tree.delete(*self.info_tree.get_children())
        self.security.configure(text="", background=T.BG)
        self.save_dump_btn.configure(state="disabled")
        self.last_dump = None
        self._refresh_info()
        self._refresh_chart()
        if self.connected:
            self._sample_now()          # dashboard reflects the new family at once, even when paused
            if had_details:
                self.read_info()        # re-read Details for the new family
            if self.csv_file:           # CSV columns depend on the family: continue in a new file
                self._stop_recording()
                self._start_recording()

    def _refresh_info(self) -> None:
        """Status-bar right side: port · chip · bridge · fw (chip shows 'auto → family' when detected)."""
        if not self.connected or not getattr(self, "_conn_parts", None):
            return
        port, bridge = self._conn_parts
        chip = f"auto → {self.chip.key}" if self.auto_chip else self.chip.key
        self.info_var.set(" · ".join([port, chip, *bridge]))

    def toggle_connect(self) -> None:
        if self.connected:
            self.disconnect()
            return
        port = self.port_var.get().split(" - ")[0].strip()
        if not port:
            messagebox.showwarning("No port selected", "No serial port found. Plug in the ESP32 bridge, "
                                   "then press ⟳ (F5) and pick its port.")
            return
        self._status(f"Connecting to {port}…")
        self._set_pill("connecting")
        self.connect_btn.configure(state="disabled")
        auto = self.auto_chip

        def job(w: Worker):
            w.bridge = demo.open_bridge(port)
            try:
                design = w.bridge.read_word(0x18)
            except BridgeError:
                design = None
            detection = detect(w.bridge, query=True) if auto else None
            return w.bridge.info, design, detection

        def done(result, error):
            self.connect_btn.configure(state="normal")
            if error:
                self._set_pill("error")
                msg = connect_error_text(port, error)
                self._status(msg.splitlines()[0])
                messagebox.showerror("Couldn't connect", msg)
                return
            info, self.design_capacity, detection = result
            self.connected = True
            self.bridge_info = info
            words = info.split()
            bridge = [f"bridge v{words[1]}" if len(words) > 1 else "bridge"]
            fw = next((w[3:] for w in words if w.startswith("FW=")), None)
            if fw:
                bridge.append(f"fw {fw}")
            self._conn_parts = (port, bridge)
            # gauge silent at connect (asleep / wiring)? catch up once it starts answering
            self._needs_detect = bool(detection is not None and not detection.family
                                      and not detection.strings)
            if detection is not None:
                self._apply_detection(detection)
            self._refresh_info()
            self.start_time = time.monotonic()
            self.history.clear()
            self.connect_btn.configure(text="Disconnect", style="TButton")
            self.read_info_btn.configure(state="normal")
            self._status(f"Connected to {port}")
            self._console_print(f"connected: {info}", "note")
            self._show_dashboard(True)
            self.polling = True
            self.poll_btn.configure(text=PAUSE_TEXT)
            self._restart_poll()

        self.worker.submit(job, done)

    def disconnect(self) -> None:
        self.polling = False
        self._stop_recording()

        def job(w: Worker):
            if w.bridge:
                w.bridge.close()
                w.bridge = None

        self.worker.submit(job, lambda r, e: None)
        self.connected = False
        self.connect_btn.configure(text="Connect", style="Accent.TButton")
        self.read_info_btn.configure(state="disabled")
        self.save_dump_btn.configure(state="disabled")
        self.banner.pack_forget()
        self._set_pill("offline")
        self._status("Disconnected")
        self.info_var.set(self._idle_info())
        self._show_dashboard(False)

    # -- polling ----------------------------------------------------------
    def toggle_polling(self) -> None:
        self.polling = not self.polling
        self.poll_btn.configure(text=PAUSE_TEXT if self.polling else RESUME_TEXT)
        self._set_pill("live" if self.polling else "paused")
        if self.polling:
            self._restart_poll()

    def _restart_poll(self) -> None:
        """(Re)start the poll loop now; cancels a pending tick so only one loop ever runs."""
        if self._poll_id:
            self.after_cancel(self._poll_id)
            self._poll_id = None
        self._poll()

    def _sample_now(self) -> None:
        """One read right away (also while paused), e.g. after the chip family changes."""
        if self.connected:
            regs = telemetry_regs(self.chip)
            self.worker.submit(lambda w: read_all(w.bridge, regs),
                               lambda r, e: self.connected and self._render_sample(r, e))

    def _poll(self) -> None:
        self._poll_id = None
        if self.closing or not (self.polling and self.connected):
            return
        try:
            interval_ms = max(250, int(float(self.interval_var.get()) * 1000))
        except (tk.TclError, ValueError):
            interval_ms = 1000
        if not self.worker.busy.is_set():
            regs = telemetry_regs(self.chip)
            self.worker.submit(lambda w: read_all(w.bridge, regs), self._on_sample)
        self._poll_id = self.after(interval_ms, self._poll)

    def _on_sample(self, results: dict | None, error) -> None:
        if not self.connected or not self.polling:
            return   # a read that was in flight when the user paused or disconnected: drop it
        self._render_sample(results, error)

    def _render_sample(self, results: dict | None, error) -> None:
        if error or results is None:
            self._set_pill("error")
            self._status(read_error_text(error))
            return
        elapsed = round(time.monotonic() - self.start_time, 3)
        errors = [n for n, r in results.items() if "error" in r]
        no_gauge = len(errors) == len(results)
        if no_gauge:
            self.banner.pack(fill="x", before=self.grid_frame, pady=(12, 0))
            self._set_pill("nogauge")
        else:
            self.banner.pack_forget()
            self._set_pill("live" if self.polling else "paused")
            self._catch_up_after_wake()

        self.table.delete(*self.table.get_children())
        self._fill_tree(self.table, results)

        def val(name):
            r = results.get(name, {})
            return r.get("value") if "value" in r else None

        v, i, soc, cyc = val("voltage"), val("current"), val("relative_soc"), val("cycle_count")
        rem, fcc = val("remaining_capacity"), val("full_charge_capacity")
        temp_raw = results.get("temperature", {}).get("raw")
        temp = temperature_c(temp_raw) if isinstance(temp_raw, int) else None
        cells = [val(f"cell{n}_voltage") for n in range(1, 5)]
        cells = [c for c in cells if isinstance(c, int) and c > 0]

        self.cards["voltage"].set(f"{v / 1000:.2f}" if v is not None else "—",
                                  "Cells " + " · ".join(f"{c / 1000:.3f}" for c in cells) if cells else "Pack voltage")
        if i is not None:
            state = "Charging" if i > 20 else "Discharging" if i < -20 else "Idle"
            self.cards["current"].set(f"{i / 1000:+.2f}", state)
        else:
            self.cards["current"].set("—")
        if soc is not None:
            tone = T.RED if soc < 10 else T.AMBER if soc < 20 else None
            self.cards["soc"].set(str(soc), f"{rem} of {fcc} mAh" if rem is not None and fcc else " ",
                                  soc / 100, tone)
        else:
            self.cards["soc"].set("—")
        if temp is not None:
            tone = T.RED if temp >= 55 else T.AMBER if temp >= 45 else None
            self.cards["temp"].set(f"{temp:.1f}", "Gauge sensor", tone=tone)
        else:
            self.cards["temp"].set("—")
        self.cards["cycles"].set(str(cyc) if cyc is not None else "—", "Charge cycles counted by the gauge")
        if fcc is not None and self.design_capacity:
            health = fcc / self.design_capacity * 100
            tone = T.RED if health < 60 else T.AMBER if health < 80 else None
            self.cards["health"].set(f"{health:.0f}", f"{fcc} of {self.design_capacity} mAh design",
                                     health / 100, tone)
        else:
            self.cards["health"].set("—", "The pack didn't report its design capacity")
        bs = val("battery_status")
        self._set_flags(bs)

        row = {"time": datetime.now().isoformat(timespec="milliseconds"), "elapsed_s": elapsed}
        for name, r in results.items():
            if "value" in r:
                row[name] = r["value"]
        row["temperature_c"] = temp
        row["battery_flags"] = " ".join(battery_status_flags(bs)) if bs is not None else ""
        row["errors"] = " ".join(f"{n}:{results[n]['error'].split()[0]}" for n in errors)

        for name in self._numeric_fields():
            value = row.get(name)
            if isinstance(value, (int, float)):
                self.history.setdefault(name, deque(maxlen=CHART_POINTS)).append((elapsed, value))
        for key, field, color in (("voltage", "voltage", None), ("current", "current", None),
                                  ("temp", "temperature_c", None)):
            recent = list(self.history.get(field, ()))[-SPARK_POINTS:]
            self.cards[key].set_spark([v for _, v in recent], color)
        if self._chart_visible():
            self.chart.schedule(0)

        if self.csv_writer:
            self.csv_writer.writerow(row)
            self.csv_file.flush()
        rec = f"  ·  recording to {Path(self.csv_file.name).name}" if self.csv_file else ""
        errs = f"  ·  {len(errors)} registers not readable" if errors and not no_gauge else ""
        self._status(f"Updated {datetime.now():%H:%M:%S}{rec}{errs}")

    # -- recording ----------------------------------------------------------
    def toggle_recording(self) -> None:
        """Record button: start (resuming live updates if paused) or stop."""
        if self.csv_file:
            self._stop_recording()
            return
        if not self.connected:
            return
        self._start_recording()
        if not self.polling:
            self.toggle_polling()

    def _start_recording(self) -> None:
        """Open a new CSV for the current chip family's columns (never changes polling)."""
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        stem = f"telemetry-{datetime.now():%Y%m%d-%H%M%S}"
        path, n = LOG_DIR / f"{stem}.csv", 2
        while path.exists():   # same second (e.g. chip change): never overwrite
            path, n = LOG_DIR / f"{stem}-{n}.csv", n + 1
        self.csv_file = path.open("w", newline="")
        self.csv_writer = csv.DictWriter(self.csv_file, fieldnames=csv_columns(telemetry_regs(self.chip)),
                                         extrasaction="ignore")
        self.csv_writer.writeheader()
        self.record_btn.configure(text="■  Stop recording")
        self._status(f"Recording to {path}")

    def _stop_recording(self) -> None:
        if self.csv_file:
            name = self.csv_file.name
            self.csv_file.close()
            self.csv_file = self.csv_writer = None
            self._status(f"Saved {name}")
        self.record_btn.configure(text="●  Record CSV")

    # -- details / dump ------------------------------------------------------
    def read_info(self) -> None:
        chip = self.chip
        self.read_info_btn.configure(state="disabled")
        self._status("Reading pack details…")

        def done(data, error):
            self.read_info_btn.configure(state="normal" if self.connected else "disabled")
            if error:
                self._status(read_error_text(error))
                messagebox.showerror("Couldn't read the pack", read_error_text(error))
                return
            self.last_dump = data
            self.info_tree.delete(*self.info_tree.get_children())
            titles = {"info": "Pack identity", "telemetry": "Telemetry", "chip_status": "Chip status (SBS)",
                      "mac_status": "Chip status (ManufacturerAccess)"}
            for section, title in titles.items():
                if section in data:
                    parent = self.info_tree.insert("", "end", text=title, open=True, tags=("section",))
                    self._fill_tree(self.info_tree, data[section], parent)
            mode = data.get("security_mode")
            if mode:
                sealed = mode.startswith("SEALED")
                self.security.configure(text=f"Security: {mode}", foreground=T.AMBER if sealed else T.EMERALD,
                                        background=T.AMBER_BG if sealed else T.GREEN_BG)
            else:
                self.security.configure(text="Security: not reported by this chip", foreground=T.MUTED,
                                        background=T.CARD_HI)
            self.save_dump_btn.configure(state="normal")
            self._status(f"Pack details read at {datetime.now():%H:%M:%S}")

        self.worker.submit(lambda w: dump(w.bridge, chip), done)

    def save_dump(self) -> None:
        if not self.last_dump:
            return
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(
            initialdir=LOG_DIR, initialfile=f"dump-{datetime.now():%Y%m%d-%H%M%S}.json",
            defaultextension=".json", filetypes=[("JSON", "*.json")])
        if path:
            Path(path).write_text(json.dumps(self.last_dump, indent=2))
            self._status(f"Saved {path}")

    # -- console ------------------------------------------------------------
    def send_console(self) -> None:
        line = "" if self._hint_on else self.console_entry.get().strip()
        if not line:
            return
        self.console_entry.delete(0, "end")
        self._console_print(f"> {line}", "cmd")
        if line.split()[0].upper() in WRITE_COMMANDS:
            self._console_print("blocked: write commands are CLI-only (sbslink … --allow-write)", "err")
            return
        if not self.connected:
            self._console_print("not connected", "err")
            return

        def done(result, error):
            if error:
                self._console_print(f"ERR {error}", "err")
            else:
                self._console_print(f"OK {result}".rstrip())

        self.worker.submit(lambda w: w.bridge.command(line), done)

    # -- shutdown -------------------------------------------------------------
    def on_close(self) -> None:
        if self.connected:
            self.disconnect()
        self._stop_recording()
        self.after(200, self._finish_close)  # let the worker send DISARM and close the port

    def _finish_close(self) -> None:
        self.closing = True
        for after_id in (self._pump_id, self._poll_id, self._ports_id):
            if after_id:
                self.after_cancel(after_id)
        self.destroy()


def main(argv: list[str] | None = None) -> None:
    import argparse

    p = argparse.ArgumentParser(prog="sbslink-gui", description="SBSLink desktop GUI")
    p.add_argument("--demo", action="store_true",
                   help="developer: open connected to a simulated pack (no hardware)")
    a = p.parse_args(argv)
    if sys.platform == "win32":
        try:  # own taskbar identity, so Windows shows our icon rather than Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SBSLink.GUI")
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on high-DPI screens
        except (AttributeError, OSError):
            pass
    app = App(demo_mode=a.demo)
    try:
        app.mainloop()
    except KeyboardInterrupt:   # Ctrl+C in the console that launched us: close quietly
        app.on_close()
        app.update()


if __name__ == "__main__":
    main()
