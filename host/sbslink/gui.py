"""SBSLink desktop GUI (Tkinter, Windows/Linux).

Read-only by design: live telemetry, chart, CSV recording, pack info/dump and
a read-only raw console. State-changing service operations stay in the CLI
(`sbslink service ... --allow-write`).

All serial I/O runs on one worker thread; the UI thread never blocks.
"""

from __future__ import annotations

import csv
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from collections import deque
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .bridge import Bridge, BridgeError
from .chips import FAMILIES, get_family
from .detect import detect
from .readout import KNOWN_USB_VIDS, csv_columns, dump, list_ports, read_all, telemetry_regs
from .sbs import battery_status_flags, temperature_c

LOG_DIR = Path(os.environ.get("SBSLINK_LOG_DIR", "logs"))
REPO_URL = "https://github.com/jowinjohnchemban/sbslink"
DOCS_URL = REPO_URL + "/blob/main/docs"
ALARM_FLAGS = {"OCA", "TCA", "OTA", "TDA", "RCA", "RTA"}
WRITE_COMMANDS = ("ARM", "WW", "WB")
CHART_POINTS = 600


# ---------------------------------------------------------------------------
# Worker thread: owns the Bridge, runs jobs in order
# ---------------------------------------------------------------------------
class Worker(threading.Thread):
    def __init__(self, results: queue.Queue):
        super().__init__(daemon=True)
        self.jobs: queue.Queue = queue.Queue()
        self.results = results
        self.bridge: Bridge | None = None
        self.busy = threading.Event()

    def submit(self, job, on_done) -> None:
        """job(bridge) runs on this thread; on_done(result, error) on the UI thread."""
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
# Chart
# ---------------------------------------------------------------------------
class Chart(tk.Canvas):
    def __init__(self, master, **kw):
        super().__init__(master, background="white", highlightthickness=0, **kw)
        self.points: deque = deque(maxlen=CHART_POINTS)
        self.label = ""
        self.bind("<Configure>", lambda e: self.redraw())

    def set_series(self, label: str, points) -> None:
        self.label = label
        self.points = deque(points, maxlen=CHART_POINTS)
        self.redraw()

    def add(self, t: float, v: float) -> None:
        self.points.append((t, v))
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        left, right, top, bottom = 70, 15, 25, 30
        self.create_text(left, 12, text=self.label, anchor="w", font=("TkDefaultFont", 10, "bold"))
        self.create_rectangle(left, top, w - right, h - bottom, outline="#bbb")
        if len(self.points) < 2:
            self.create_text(w / 2, h / 2, text="waiting for data…", fill="#888")
            return
        ts = [p[0] for p in self.points]
        vs = [p[1] for p in self.points]
        t0, t1 = ts[0], ts[-1] if ts[-1] > ts[0] else ts[0] + 1
        lo, hi = min(vs), max(vs)
        if hi == lo:
            lo, hi = lo - 1, hi + 1
        pad = (hi - lo) * 0.08
        lo, hi = lo - pad, hi + pad

        def xy(t, v):
            x = left + (t - t0) / (t1 - t0) * (w - left - right)
            y = h - bottom - (v - lo) / (hi - lo) * (h - top - bottom)
            return x, y

        for frac in (0, 0.5, 1):
            v = lo + (hi - lo) * frac
            _, y = xy(t0, v)
            self.create_line(left, y, w - right, y, fill="#eee")
            self.create_text(left - 6, y, text=f"{v:.4g}", anchor="e", fill="#555")
        self.create_text(left, h - bottom + 14, text=f"{t0:.0f}s", anchor="w", fill="#555")
        self.create_text(w - right, h - bottom + 14, text=f"{t1:.0f}s", anchor="e", fill="#555")
        coords = [c for p in self.points for c in xy(*p)]
        self.create_line(*coords, fill="#1565c0", width=2)


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("SBSLink")
        self.geometry("980x680")
        self.minsize(760, 520)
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
        self.start_time = time.monotonic()
        self.history: dict[str, deque] = {}
        self.csv_file = None
        self.csv_writer = None

        self.closing = False
        self._build_ui()
        self.refresh_ports()
        self._pump_id = self.after(50, self._pump_results)
        self._poll_id = None
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # -- UI construction --------------------------------------------------
    def _set_icon(self) -> None:
        icon = Path(__file__).resolve().parent / "assets" / "icon.png"
        try:
            self._icon_img = tk.PhotoImage(file=str(icon))  # keep a reference
            self.iconphoto(True, self._icon_img)
        except (tk.TclError, OSError):
            pass  # cosmetic only

    def _build_menu(self) -> None:
        menu = tk.Menu(self)
        file_menu = tk.Menu(menu, tearoff=False)
        file_menu.add_command(label="Open logs folder", command=self.open_logs)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.on_close)
        menu.add_cascade(label="File", menu=file_menu)
        help_menu = tk.Menu(menu, tearoff=False)
        help_menu.add_command(label="Wiring guide", command=lambda: webbrowser.open(DOCS_URL + "/wiring.md"))
        help_menu.add_command(label="Supported chips", command=lambda: webbrowser.open(DOCS_URL + "/gauges/README.md"))
        help_menu.add_command(label="Report an issue", command=lambda: webbrowser.open(REPO_URL + "/issues/new/choose"))
        help_menu.add_separator()
        help_menu.add_command(label="About SBSLink", command=self.show_about)
        menu.add_cascade(label="Help", menu=help_menu)
        self.config(menu=menu)

    def open_logs(self) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        path = str(LOG_DIR.resolve())
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606 - opens Explorer on our own folder
        else:
            webbrowser.open("file://" + path)

    def show_about(self) -> None:
        win = tk.Toplevel(self)
        win.title("About SBSLink")
        win.resizable(False, False)
        win.transient(self)
        frame = ttk.Frame(win, padding=20)
        frame.pack()
        if getattr(self, "_icon_img", None):
            ttk.Label(frame, image=self._icon_img).pack()
        ttk.Label(frame, text="SBSLink", font=("TkDefaultFont", 16, "bold")).pack(pady=(8, 0))
        ttk.Label(frame, text=f"Version {__version__}", style="Caption.TLabel").pack()
        ttk.Label(frame, justify="center", wraplength=360, text=(
            "Open tooling for Smart Battery System (SBS) packs: read, diagnose, log and "
            "service battery gauges through an ESP32 USB-SMBus bridge.\n\n"
            "This window never writes to the gauge. Lithium-ion packs can catch fire: "
            "read the wiring guide before connecting one.")).pack(pady=12)
        link = ttk.Label(frame, text=REPO_URL, foreground="#2563EB", cursor="hand2")
        link.pack()
        link.bind("<Button-1>", lambda e: webbrowser.open(REPO_URL))
        ttk.Label(frame, text="MIT License · © SBSLink contributors", style="Caption.TLabel").pack(pady=(8, 12))
        ttk.Button(frame, text="Close", command=win.destroy).pack()
        win.grab_set()

    def _build_ui(self) -> None:
        self._build_menu()
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Value.TLabel", font=("TkDefaultFont", 20, "bold"))
        style.configure("Caption.TLabel", foreground="#666")

        bar = ttk.Frame(self, padding=(10, 8))
        bar.pack(fill="x")
        ttk.Label(bar, text="Port").pack(side="left")
        self.port_var = tk.StringVar()
        self.port_box = ttk.Combobox(bar, textvariable=self.port_var, width=28, state="readonly")
        self.port_box.pack(side="left", padx=(4, 2))
        ttk.Button(bar, text="↻", width=3, command=self.refresh_ports).pack(side="left")
        ttk.Label(bar, text="Chip").pack(side="left", padx=(14, 0))
        self.chip_var = tk.StringVar(value="auto" if self.auto_chip else self.chip.key)
        chip_box = ttk.Combobox(bar, textvariable=self.chip_var, values=["auto", *FAMILIES], width=10,
                                state="readonly")
        chip_box.pack(side="left", padx=4)
        chip_box.bind("<<ComboboxSelected>>", lambda e: self.on_chip_change())
        self.connect_btn = ttk.Button(bar, text="Connect", command=self.toggle_connect)
        self.connect_btn.pack(side="left", padx=(14, 0))
        self.status_var = tk.StringVar(value="Disconnected")
        ttk.Label(bar, textvariable=self.status_var, style="Caption.TLabel").pack(side="left", padx=12)

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._build_live_tab()
        self._build_chart_tab()
        self._build_info_tab()
        self._build_console_tab()

    def _build_live_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(tab, text="Live")

        cards = ttk.Frame(tab)
        cards.pack(fill="x")
        self.cards: dict[str, tk.StringVar] = {}
        for key, caption in [("voltage", "Voltage"), ("current", "Current"), ("soc", "Charge"),
                             ("temp", "Temperature"), ("cycles", "Cycles"), ("health", "Health")]:
            f = ttk.Frame(cards, padding=(12, 6), relief="groove")
            f.pack(side="left", expand=True, fill="x", padx=4)
            ttk.Label(f, text=caption, style="Caption.TLabel").pack(anchor="w")
            var = tk.StringVar(value="—")
            ttk.Label(f, textvariable=var, style="Value.TLabel").pack(anchor="w")
            self.cards[key] = var

        self.flags_text = tk.Text(tab, height=1, relief="flat", background=self.cget("background"),
                                  font=("TkDefaultFont", 10, "bold"))
        self.flags_text.tag_configure("alarm", foreground="#c62828")
        self.flags_text.tag_configure("ok", foreground="#2e7d32")
        self.flags_text.tag_configure("muted", foreground="#666")
        self.flags_text.pack(fill="x", pady=(10, 4))
        self._set_flags(None)

        ctl = ttk.Frame(tab)
        ctl.pack(fill="x", pady=4)
        self.poll_btn = ttk.Button(ctl, text="Start polling", command=self.toggle_polling, state="disabled")
        self.poll_btn.pack(side="left")
        ttk.Label(ctl, text="every").pack(side="left", padx=(10, 2))
        self.interval_var = tk.DoubleVar(value=2.0)
        ttk.Spinbox(ctl, from_=0.5, to=60, increment=0.5, textvariable=self.interval_var,
                    width=5).pack(side="left")
        ttk.Label(ctl, text="s").pack(side="left", padx=(2, 14))
        self.record_var = tk.BooleanVar()
        ttk.Checkbutton(ctl, text="Record CSV", variable=self.record_var,
                        command=self.toggle_recording).pack(side="left")
        self.record_label = tk.StringVar()
        ttk.Label(ctl, textvariable=self.record_label, style="Caption.TLabel").pack(side="left", padx=8)

        self.table = ttk.Treeview(tab, columns=("cmd", "value"), show="tree headings")
        self.table.heading("#0", text="Field")
        self.table.heading("cmd", text="Cmd")
        self.table.heading("value", text="Value")
        self.table.column("#0", width=220)
        self.table.column("cmd", width=60, anchor="center")
        self.table.column("value", width=500)
        self.table.pack(fill="both", expand=True, pady=(6, 0))

    def _build_chart_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(tab, text="Chart")
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Label(top, text="Field").pack(side="left")
        self.chart_field = tk.StringVar(value="voltage")
        self.chart_box = ttk.Combobox(top, textvariable=self.chart_field, width=26, state="readonly")
        self.chart_box.pack(side="left", padx=6)
        self.chart_box.bind("<<ComboboxSelected>>", lambda e: self._refresh_chart())
        ttk.Label(top, text=f"last {CHART_POINTS} samples; uses Live polling",
                  style="Caption.TLabel").pack(side="left", padx=10)
        self.chart = Chart(tab)
        self.chart.pack(fill="both", expand=True, pady=(8, 0))
        self._update_chart_fields()

    def _build_info_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(tab, text="Info")
        top = ttk.Frame(tab)
        top.pack(fill="x")
        self.read_info_btn = ttk.Button(top, text="Read all", command=self.read_info, state="disabled")
        self.read_info_btn.pack(side="left")
        self.save_dump_btn = ttk.Button(top, text="Save dump…", command=self.save_dump, state="disabled")
        self.save_dump_btn.pack(side="left", padx=6)
        self.security_var = tk.StringVar()
        ttk.Label(top, textvariable=self.security_var, style="Caption.TLabel").pack(side="left", padx=12)
        self.info_tree = ttk.Treeview(tab, columns=("cmd", "value"), show="tree headings")
        self.info_tree.heading("#0", text="Field")
        self.info_tree.heading("cmd", text="Cmd")
        self.info_tree.heading("value", text="Value")
        self.info_tree.column("#0", width=240)
        self.info_tree.column("cmd", width=60, anchor="center")
        self.info_tree.column("value", width=520)
        self.info_tree.pack(fill="both", expand=True, pady=(8, 0))
        self.last_dump: dict | None = None

    def _build_console_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(tab, text="Console")
        ttk.Label(tab, text="Raw bridge protocol (read-only here): PING SCAN ADDR RW RB. "
                            "Writes: use the CLI with --allow-write.", style="Caption.TLabel").pack(anchor="w")
        self.console = tk.Text(tab, height=20, font=("Consolas", 10), state="disabled")
        self.console.pack(fill="both", expand=True, pady=6)
        row = ttk.Frame(tab)
        row.pack(fill="x")
        self.console_entry = ttk.Entry(row)
        self.console_entry.pack(side="left", fill="x", expand=True)
        self.console_entry.bind("<Return>", lambda e: self.send_console())
        ttk.Button(row, text="Send", command=self.send_console).pack(side="left", padx=(6, 0))

    # -- helpers ----------------------------------------------------------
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

    def _set_flags(self, raw: int | None) -> None:
        t = self.flags_text
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", "Status: ", "muted")
        if raw is None:
            t.insert("end", "—", "muted")
        else:
            for flag in battery_status_flags(raw):
                t.insert("end", flag + "  ", "alarm" if flag in ALARM_FLAGS or
                         (flag.startswith("EC=") and flag != "EC=OK") else "ok")
            t.insert("end", f"(0x{raw:04X})", "muted")
        t.configure(state="disabled")

    def _console_print(self, text: str) -> None:
        self.console.configure(state="normal")
        self.console.insert("end", text + "\n")
        self.console.see("end")
        self.console.configure(state="disabled")

    def _set_connected_ui(self, on: bool) -> None:
        state = "normal" if on else "disabled"
        for btn in (self.poll_btn, self.read_info_btn):
            btn.configure(state=state)
        self.connect_btn.configure(text="Disconnect" if on else "Connect")

    def _numeric_fields(self) -> list[str]:
        names = [r.name for r in telemetry_regs(self.chip) if r.kind in ("u16", "s16")]
        return ["temperature_c" if n == "temperature" else n for n in names if n != "battery_status"]

    def _update_chart_fields(self) -> None:
        fields = self._numeric_fields()
        self.chart_box.configure(values=fields)
        if self.chart_field.get() not in fields:
            self.chart_field.set(fields[0])
        self._refresh_chart()

    def _refresh_chart(self) -> None:
        name = self.chart_field.get()
        self.chart.set_series(name, self.history.get(name, []))

    # -- connection -------------------------------------------------------
    def refresh_ports(self) -> None:
        ports = list_ports()
        labels = [f"{p.device} - {p.description}" for p in ports]
        self.port_box.configure(values=labels)
        known = [lbl for p, lbl in zip(ports, labels) if p.vid in KNOWN_USB_VIDS]
        if not self.port_var.get() and (known or labels):
            self.port_var.set((known or labels)[0])

    def on_chip_change(self) -> None:
        self.auto_chip = self.chip_var.get() == "auto"
        if not self.auto_chip:
            self._set_chip(get_family(self.chip_var.get()))

    def _set_chip(self, chip) -> None:
        self.chip = chip
        self.table.delete(*self.table.get_children())
        self._update_chart_fields()

    def toggle_connect(self) -> None:
        if self.connected:
            self.disconnect()
            return
        port = self.port_var.get().split(" - ")[0]
        if not port:
            messagebox.showwarning("SBSLink", "Select a serial port first.")
            return
        self.status_var.set(f"Connecting to {port}…")
        self.connect_btn.configure(state="disabled")

        auto = self.auto_chip

        def job(w: Worker):
            w.bridge = Bridge(port)
            try:
                design = w.bridge.read_word(0x18)
            except BridgeError:
                design = None
            detection = detect(w.bridge, query=True) if auto else None
            return w.bridge.info, design, detection

        def done(result, error):
            self.connect_btn.configure(state="normal")
            if error:
                self.status_var.set("Disconnected")
                messagebox.showerror("SBSLink", f"Could not connect on {port}:\n{error}")
                return
            info, self.design_capacity, detection = result
            if detection is not None:
                use = detection.family if detection.confidence in ("medium", "high") else "sbs"
                self._set_chip(FAMILIES[use or "sbs"])
                self._console_print(f"auto-detect: {detection.summary()}")
                for line in detection.evidence:
                    self._console_print(f"  - {line}")
            self.connected = True
            self.start_time = time.monotonic()
            self.history.clear()
            self.status_var.set(f"{port}: {info}  chip: {self.chip.key}"
                                + ("" if self.design_capacity else "  (no gauge answering)"))
            self._set_connected_ui(True)
            self._console_print(f"connected: {info}")

        self.worker.submit(job, done)

    def disconnect(self) -> None:
        self.polling = False
        self.poll_btn.configure(text="Start polling")
        self.record_var.set(False)
        self.toggle_recording()

        def job(w: Worker):
            if w.bridge:
                w.bridge.close()
                w.bridge = None

        self.worker.submit(job, lambda r, e: None)
        self.connected = False
        self._set_connected_ui(False)
        self.save_dump_btn.configure(state="disabled")
        self.status_var.set("Disconnected")

    # -- polling ----------------------------------------------------------
    def toggle_polling(self) -> None:
        self.polling = not self.polling
        self.poll_btn.configure(text="Stop polling" if self.polling else "Start polling")
        if self.polling:
            self._poll()

    def _poll(self) -> None:
        self._poll_id = None
        if self.closing or not (self.polling and self.connected):
            return
        try:
            interval_ms = max(250, int(float(self.interval_var.get()) * 1000))
        except (tk.TclError, ValueError):
            interval_ms = 2000
        if not self.worker.busy.is_set():
            regs = telemetry_regs(self.chip)
            self.worker.submit(lambda w: read_all(w.bridge, regs), self._on_sample)
        self._poll_id = self.after(interval_ms, self._poll)

    def _on_sample(self, results: dict | None, error) -> None:
        if error or results is None:
            self.status_var.set(f"Read failed: {error}")
            return
        elapsed = round(time.monotonic() - self.start_time, 3)

        self.table.delete(*self.table.get_children())
        for name, r in results.items():
            self.table.insert("", "end", text=name, values=(r["cmd"], r.get("text") or f"[{r['error']}]"))

        def val(name):
            r = results.get(name, {})
            return r.get("value") if "value" in r else None

        v, i, soc, cyc, fcc = (val("voltage"), val("current"), val("relative_soc"),
                               val("cycle_count"), val("full_charge_capacity"))
        temp_raw = results.get("temperature", {}).get("raw")
        temp = temperature_c(temp_raw) if isinstance(temp_raw, int) else None
        self.cards["voltage"].set(f"{v / 1000:.3f} V" if v is not None else "—")
        self.cards["current"].set(f"{i / 1000:+.3f} A" if i is not None else "—")
        self.cards["soc"].set(f"{soc} %" if soc is not None else "—")
        self.cards["temp"].set(f"{temp:.1f} °C" if temp is not None else "—")
        self.cards["cycles"].set(str(cyc) if cyc is not None else "—")
        self.cards["health"].set(f"{fcc / self.design_capacity * 100:.0f} %"
                                 if fcc is not None and self.design_capacity else "—")
        bs = val("battery_status")
        self._set_flags(bs)

        row = {"time": datetime.now().isoformat(timespec="milliseconds"), "elapsed_s": elapsed}
        errors = []
        for name, r in results.items():
            if "value" in r:
                row[name] = r["value"]
            else:
                errors.append(f"{name}:{r['error'].split()[0]}")
        row["temperature_c"] = temp
        row["battery_flags"] = " ".join(battery_status_flags(bs)) if bs is not None else ""
        row["errors"] = " ".join(errors)

        for name in self._numeric_fields():
            value = row.get(name)
            if isinstance(value, (int, float)):
                self.history.setdefault(name, deque(maxlen=CHART_POINTS)).append((elapsed, value))
                if name == self.chart_field.get():
                    self.chart.add(elapsed, value)

        if self.csv_writer:
            self.csv_writer.writerow(row)
            self.csv_file.flush()
        self.status_var.set(self.status_var.get().split("  |")[0] +
                            (f"  |  {len(errors)} read errors" if errors else ""))

    # -- recording ----------------------------------------------------------
    def toggle_recording(self) -> None:
        if self.record_var.get() and not self.csv_file:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            path = LOG_DIR / f"telemetry-{datetime.now():%Y%m%d-%H%M%S}.csv"
            self.csv_file = path.open("w", newline="")
            self.csv_writer = csv.DictWriter(self.csv_file, fieldnames=csv_columns(telemetry_regs(self.chip)),
                                             extrasaction="ignore")
            self.csv_writer.writeheader()
            self.record_label.set(f"→ {path}")
            if not self.polling and self.connected:
                self.toggle_polling()
        elif not self.record_var.get() and self.csv_file:
            self.csv_file.close()
            self.csv_file = self.csv_writer = None
            self.record_label.set("")

    # -- info / dump -------------------------------------------------------
    def read_info(self) -> None:
        chip = self.chip
        self.read_info_btn.configure(state="disabled")

        def done(data, error):
            self.read_info_btn.configure(state="normal")
            if error:
                messagebox.showerror("SBSLink", f"Read failed:\n{error}")
                return
            self.last_dump = data
            self.info_tree.delete(*self.info_tree.get_children())
            for section in ("info", "telemetry", "chip_status", "mac_status"):
                if section not in data:
                    continue
                parent = self.info_tree.insert("", "end", text=section, open=True)
                for name, r in data[section].items():
                    self.info_tree.insert(parent, "end", text=name,
                                          values=(r["cmd"], r.get("text") or f"[{r['error']}]"))
            self.security_var.set(f"Security: {data.get('security_mode', 'n/a for this chip family')}")
            self.save_dump_btn.configure(state="normal")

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
            self.security_var.set(self.security_var.get() + f"   saved {Path(path).name}")

    # -- console ------------------------------------------------------------
    def send_console(self) -> None:
        line = self.console_entry.get().strip()
        if not line:
            return
        self.console_entry.delete(0, "end")
        self._console_print(f"> {line}")
        if line.split()[0].upper() in WRITE_COMMANDS:
            self._console_print("blocked: write commands are CLI-only (sbslink ... --allow-write)")
            return
        if not self.connected:
            self._console_print("not connected")
            return

        def done(result, error):
            self._console_print(f"ERR {error}" if error else f"OK {result}".rstrip())

        self.worker.submit(lambda w: w.bridge.command(line), done)

    # -- shutdown -------------------------------------------------------------
    def on_close(self) -> None:
        if self.connected:
            self.disconnect()
        if self.csv_file:
            self.csv_file.close()
        self.after(200, self._finish_close)  # let the worker send DISARM and close the port

    def _finish_close(self) -> None:
        self.closing = True
        for after_id in (self._pump_id, self._poll_id):
            if after_id:
                self.after_cancel(after_id)
        self.destroy()


def main() -> None:
    if sys.platform == "win32":
        try:  # own taskbar identity, so Windows shows our icon rather than Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SBSLink.GUI")
        except (AttributeError, OSError):
            pass
    App().mainloop()


if __name__ == "__main__":
    main()
