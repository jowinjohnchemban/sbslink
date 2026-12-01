"""GUI behaviour tests against the simulated pack (sbslink.demo).

They need a display: they run locally and on the Windows CI runner and are
skipped where Tk can't open a window (headless Linux).
"""

import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

from sbslink import demo


def _display_available() -> bool:
    try:
        r = tk.Tk()
        r.destroy()
        return True
    except tk.TclError:
        return False


@unittest.skipUnless(_display_available(), "no display for Tk")
class GuiBehaviour(unittest.TestCase):
    def setUp(self):
        from sbslink import gui
        self.gui = gui
        self.tmp = Path(tempfile.mkdtemp(prefix="sbslink-gui-test-"))
        self._log_dir, gui.LOG_DIR = gui.LOG_DIR, self.tmp / "logs"

    def tearDown(self):
        self.gui.LOG_DIR = self._log_dir

    def run_app(self, steps, **kw):
        """Run the app with (delay_ms, fn) steps, then close it. Returns the app."""
        app = self.gui.App(demo_mode=True, **kw)
        app.geometry("1180x660+20+20")
        app.lower()
        app.interval_var.set(0.25)
        t = 0
        for delay, fn in steps + [(400, app.on_close)]:
            t += delay
            app.after(t, fn)
        app.mainloop()
        return app

    @staticmethod
    def cells_in_table(app):
        return any(app.table.set(i, "field").startswith("cell") for i in app.table.get_children())

    def pick(self, app, choice):
        app.chip_var.set(choice)
        app.on_chip_change()

    def test_auto_redetects_while_connected(self):
        seen = {}

        def snap(name):
            def f():
                seen[name] = (self._app.chip.key, self.cells_in_table(self._app))
            return f

        def start():
            self._app = app_holder[0]

        app_holder = []
        orig_init = self.gui.App.__init__

        def init(app, *a, **k):
            orig_init(app, *a, **k)
            app_holder.append(app)

        self.gui.App.__init__ = init
        try:
            self.run_app([
                (2500, start), (0, snap("auto")),
                (0, lambda: self.pick(self._app, "sbs")), (1500, snap("sbs")),
                (0, lambda: self.pick(self._app, "auto")), (2000, snap("auto again")),
            ])
        finally:
            self.gui.App.__init__ = orig_init
        self.assertEqual(seen["auto"], ("ti-bq30z", True))
        self.assertEqual(seen["sbs"], ("sbs", False))
        self.assertEqual(seen["auto again"], ("ti-bq30z", True))

    def test_chip_change_while_paused_refreshes_everything(self):
        out = {}
        holder = []
        orig_init = self.gui.App.__init__

        def init(app, *a, **k):
            orig_init(app, *a, **k)
            holder.append(app)

        def prepare():
            app = holder[0]
            app.read_info()
            app.toggle_recording()

        def pause_and_switch():
            app = holder[0]
            app.toggle_polling()
            self.pick(app, "sbs")

        def collect():
            app = holder[0]
            out["paused"] = not app.polling
            out["cells"] = self.cells_in_table(app)
            out["rows"] = len(app.table.get_children())
            out["details"] = len(app.info_tree.get_children())
            out["csv_files"] = len(list((self.tmp / "logs").glob("telemetry-*.csv")))

        self.gui.App.__init__ = init
        try:
            self.run_app([(2500, prepare), (1500, pause_and_switch), (2000, collect)])
        finally:
            self.gui.App.__init__ = orig_init
        self.assertTrue(out["paused"])
        self.assertFalse(out["cells"])               # sbs has no cell registers
        self.assertGreaterEqual(out["rows"], 16)     # table refilled although paused
        self.assertGreaterEqual(out["details"], 2)   # Details re-read for the new family
        self.assertEqual(out["csv_files"], 2)        # recording continued in a new file

    def test_pack_waking_after_connect_is_picked_up(self):
        word, block = demo.SimPack.word, demo.SimPack.block
        demo.SimPack.word = lambda s, c: None if time.monotonic() - s.t0 < 3 else word(s, c)
        demo.SimPack.block = lambda s, c: None if time.monotonic() - s.t0 < 3 else block(s, c)
        out = {}
        holder = []
        orig_init = self.gui.App.__init__

        def init(app, *a, **k):
            orig_init(app, *a, **k)
            holder.append(app)

        def asleep():
            out["asleep"] = (holder[0].chip.key, holder[0].design_capacity)

        def awake():
            out["awake"] = (holder[0].chip.key, holder[0].design_capacity)

        self.gui.App.__init__ = init
        try:
            self.run_app([(1500, asleep), (4500, awake)])
        finally:
            self.gui.App.__init__ = orig_init
            demo.SimPack.word, demo.SimPack.block = word, block
        self.assertEqual(out["asleep"], ("sbs", None))
        self.assertEqual(out["awake"], ("ti-bq30z", demo.SimPack.DESIGN_CAPACITY))


if __name__ == "__main__":
    unittest.main()
