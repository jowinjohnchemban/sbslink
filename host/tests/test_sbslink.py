"""Unit tests: decoders and bridge protocol parsing (no hardware needed).

Run from host/:  python -m unittest discover -s tests
"""

import re
import unittest

from sbslink import sbs
from sbslink.chips import FAMILIES, get_family, ti_bq20z, ti_bq30z, ti_bq40z, ti_common
from sbslink.detect import detect
from sbslink.bridge import Bridge, BridgeError


class FakeSerial:
    """Answers bridge requests from a dict; anything else gets ERR SYNTAX."""

    def __init__(self, replies):
        self.replies = replies
        self.pending = []
        self.timeout = 0.1
        self.port = "FAKE"
        self.is_open = True

    def write(self, data):
        req = data.decode().strip()
        self.pending.append(b"# noise line\n")  # non-reply lines must be ignored
        self.pending.append((self.replies.get(req, "ERR SYNTAX unknown") + "\n").encode())

    def readline(self):
        return self.pending.pop(0) if self.pending else b""

    def reset_input_buffer(self):
        self.pending.clear()

    def close(self):
        self.is_open = False


def make_bridge(replies):
    b = Bridge.__new__(Bridge)
    b.trace = None
    b.ser = FakeSerial(replies)
    return b


class DecoderTests(unittest.TestCase):
    def test_temperature(self):
        self.assertEqual(sbs.temperature_c(3067), 33.55)
        self.assertIsNone(sbs.temperature_c(0xFFFD))   # the -273 C glitch
        self.assertIsNone(sbs.temperature_c(0))

    def test_battery_status_0x08c0(self):
        # Observed on a Dell GK5KY pack (case study): TDA + INIT + DSG, FC not set
        self.assertEqual(sbs.battery_status_flags(0x08C0), ["TDA", "INIT", "DSG", "EC=OK"])

    def test_battery_status_error_code(self):
        self.assertIn("EC=AccessDenied", sbs.battery_status_flags(0x0004))

    def test_manufacture_date(self):
        raw = 15 + 6 * 32 + (2017 - 1980) * 512
        self.assertEqual(sbs.manufacture_date(raw), "2017-06-15")


class BridgeTests(unittest.TestCase):
    def test_read_word(self):
        b = make_bridge({"RW 17": "OK 02E6"})
        self.assertEqual(b.read_word(0x17), 742)

    def test_read_block(self):
        b = make_bridge({"RB 22": "OK 04 4C494F4E"})
        self.assertEqual(b.read_block(0x22), b"LION")

    def test_read_block_length_mismatch(self):
        b = make_bridge({"RB 22": "OK 05 4C494F4E"})
        with self.assertRaises(BridgeError) as cm:
            b.read_block(0x22)
        self.assertEqual(cm.exception.code, "BADLEN")

    def test_nack(self):
        b = make_bridge({"RB 54": "ERR NACK not acknowledged"})
        with self.assertRaises(BridgeError) as cm:
            b.read_block(0x54)
        self.assertEqual(cm.exception.code, "NACK")

    def test_port_lost_is_bridge_error(self):
        import serial

        b = make_bridge({})

        def gone():
            raise serial.SerialException("ClearCommError failed (Access is denied.)")
        b.ser.readline = gone
        with self.assertRaises(BridgeError) as cm:
            b.read_word(0x09)
        self.assertEqual(cm.exception.code, "PORT")

    def test_default_key_bq40z_documented(self):
        import argparse
        a = argparse.Namespace(key="default", key_file=None)
        [(text, _)] = ti_common.resolve_keys(a, "ti-bq40z", ti_bq40z.DEFAULT_KEYS, "unseal", "")
        self.assertEqual(ti_common.parse_two_word_key(text), (0x0414, 0x3672))
        [(text, _)] = ti_common.resolve_keys(a, "ti-bq40z", ti_bq40z.DEFAULT_KEYS, "full-access", "")
        self.assertEqual(ti_common.parse_two_word_key(text), (0xFFFF, 0xFFFF))

    def test_no_default_key_without_documentation(self):
        import argparse
        a = argparse.Namespace(key="default", key_file=None)
        with self.assertRaises(SystemExit):  # bq20z/bq30z TRMs print no default key
            ti_common.resolve_keys(a, "ti-bq30z", {}, "unseal", "")

    def test_explicit_key_text(self):
        import argparse
        a = argparse.Namespace(key="1234 abcd", key_file=None)
        self.assertEqual(ti_common.resolve_keys(a, "ti-bq20z", {}, "unseal", ""),
                         [("1234 abcd", "--key")])

    def test_keyring(self):
        import argparse
        import os
        import tempfile
        from pathlib import Path
        from sbslink import keyring

        text = ("# comment\n"
                "ti-bq40z  unseal  1234ABCD  shop-a\n"
                "ti-bq40z  unseal  5678EF01  shop-b   # trailing comment\n"
                "ti-bq30z  unseal  00112233445566778899AABBCCDDEEFF\n")
        entries = keyring.parse(text)
        self.assertEqual([e.label for e in entries], ["shop-a", "shop-b", "line 4"])
        with self.assertRaises(ValueError):
            keyring.parse("ti-bq40z unseal 12 34\n")  # spaces split the key
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "keys.txt"
            path.write_text(text)
            os.environ["SBSLINK_KEYS"] = str(path)
            try:
                ring = ti_common.resolve_keys(argparse.Namespace(key="ring", key_file=None),
                                              "ti-bq40z", {}, "unseal", "")
                self.assertEqual([t for t, _ in ring], ["1234ABCD", "5678EF01"])
                one = ti_common.resolve_keys(argparse.Namespace(key="@shop-b", key_file=None),
                                             "ti-bq40z", {}, "unseal", "")
                self.assertEqual(one, [("5678EF01", "keyring 'shop-b'")])
                with self.assertRaises(SystemExit):
                    ti_common.resolve_keys(argparse.Namespace(key="@nope", key_file=None),
                                           "ti-bq40z", {}, "unseal", "")
            finally:
                del os.environ["SBSLINK_KEYS"]

    def test_try_keys_stops_at_first_success(self):
        ti_common.KEY_RETRY_DELAY_S, saved = 0, ti_common.KEY_RETRY_DELAY_S
        try:
            tried = []
            used = ti_common.try_keys([("a", "A"), ("b", "B"), ("c", "C")],
                                      lambda k: tried.append(k) or k == "b")
            self.assertEqual((used, tried), ("B", ["a", "b"]))
        finally:
            ti_common.KEY_RETRY_DELAY_S = saved

    def test_build_info(self):
        from sbslink import __version__, buildinfo

        self.assertTrue(buildinfo.commit())
        self.assertRegex(buildinfo.version_string(), rf"^{re.escape(__version__)}\+[0-9a-z.]+$")
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")   # SemVer MAJOR.MINOR.PATCH

    def test_readme_version_badge_matches_package(self):
        from pathlib import Path

        from sbslink import __version__

        readme = Path(__file__).resolve().parents[2] / "README.md"
        if not readme.exists():
            self.skipTest("README.md not present (sdist/installed run)")
        self.assertIn(f"badge/version-{__version__}-", readme.read_text(encoding="utf-8"),
                      "update the README version badge when bumping sbslink.__version__")

    def test_gui_value_split(self):
        from sbslink.gui import split_value

        self.assertEqual(split_value("temperature", {"text": "31.8 C (raw 0x0BE9)"}), ("31.8 °C", "0x0BE9"))
        self.assertEqual(split_value("voltage", {"text": "11866 mV  (raw 0x2E5A)"}), ("11866 mV", "0x2E5A"))
        self.assertEqual(split_value("device_chemistry", {"text": "'LION'"}), ("LION", ""))
        self.assertEqual(split_value("pf_status", {"error": "NACK not acknowledged"}),
                         ("not readable (NACK)", ""))

    def test_gui_error_copy_says_how_to_fix(self):
        from sbslink.gui import connect_error_text, read_error_text

        self.assertIn("flashed with the sbslink-bridge firmware",
                      connect_error_text("COM3", BridgeError("NOBRIDGE", "x")))
        self.assertIn("Close other programs", connect_error_text("COM3", BridgeError("PORT", "x")))
        self.assertIn("Reconnect", read_error_text(BridgeError("PORT", "lost")))
        self.assertIn("Check the wiring", read_error_text(BridgeError("NACK", "not acknowledged")))

    def test_chart_ticks(self):
        from sbslink import charts

        lo, hi, ticks = charts.nice_ticks(3.61, 4.07)
        self.assertLessEqual(lo, 3.61)
        self.assertGreaterEqual(hi, 4.07)
        self.assertTrue(all(b > a for a, b in zip(ticks, ticks[1:])))
        self.assertEqual(charts.fmt_time(75), "1:15")
        self.assertEqual(charts.fmt_time(3725), "1:02:05")

    def test_chart_rendering(self):
        from sbslink import charts

        pts = [(t, 12000 + 50 * (t % 7)) for t in range(120)]
        img, lay = charts.line_chart(640, 320, [
            charts.Series("V", pts, "#38BDF8", area=True),
            charts.Series("I", [(t, -1.2) for t in range(120)], "#FBBF24", axis=1)],
            marks=[charts.MarkLine(12100, "x", "#F87171")], window=60)
        self.assertEqual(img.size, (640, 320))
        self.assertGreaterEqual(lay.t0, 59)                      # window applied
        self.assertAlmostEqual(lay.y_of(lay.ranges[0][0]), lay.y1)
        empty, lay2 = charts.line_chart(300, 200, [charts.Series("V", [], "#38BDF8")])
        self.assertEqual(empty.size, (300, 200))
        self.assertEqual(lay2.ranges, [])
        self.assertEqual(charts.cell_bars(300, 200, [4012, 3890, 4005]).size, (300, 200))
        self.assertEqual(charts.sparkline(120, 22, [1, 3, 2, 5], "#34D399").size, (120, 22))
        self.assertEqual(charts.nearest(pts, 10.4), (10, pts[10][1]))

    def test_demo_bridge_end_to_end(self):
        from sbslink.demo import DemoBridge, is_demo, open_bridge
        from sbslink.readout import dump, read_all, telemetry_regs

        self.assertTrue(is_demo("demo - simulated pack (developer)"))
        self.assertFalse(is_demo("COM3 - Silicon Labs"))
        b = open_bridge("demo")
        self.assertIsInstance(b, DemoBridge)
        d = detect(b, query=True)
        self.assertEqual(d.family, "ti-bq30z")
        fam = get_family("ti-bq30z")
        results = read_all(b, telemetry_regs(fam))
        self.assertEqual(results["cycle_count"]["value"], 742)
        self.assertNotIn("error", results["voltage"])
        data = dump(b, fam)
        self.assertTrue(data["security_mode"].startswith("SEALED"))

    def test_demo_bridge_mirrors_firmware_gates(self):
        from sbslink.demo import DemoBridge

        b = DemoBridge(seed=1)
        with self.assertRaises(BridgeError) as cm:
            b.mac_query(0x0020)          # seal / FET codes are not read queries
        self.assertEqual(cm.exception.code, "NOTALLOWED")
        with self.assertRaises(BridgeError) as cm:
            b.write_word(0x17, 0)
        self.assertEqual(cm.exception.code, "WRITES_DISABLED")
        b.set_address(0x0C)
        with self.assertRaises(BridgeError) as cm:
            b.read_word(0x09)
        self.assertEqual(cm.exception.code, "NACK")

    def test_wait_finds_gauge(self):
        import argparse
        from sbslink.cli import cmd_wait

        b = make_bridge({"RW 09": "OK 2EE0"})
        cmd_wait(b, argparse.Namespace(addr=0x0B, interval=0, timeout=1))  # returns, no exit

    def test_wait_ignores_noise(self):
        import argparse
        from sbslink.cli import cmd_wait

        b = make_bridge({"RW 09": "OK FFFF", "SCAN": "OK 08"})  # stray ACKs, garbage data
        with self.assertRaises(SystemExit):
            cmd_wait(b, argparse.Namespace(addr=0x0B, interval=0, timeout=0.05))

    def test_command_rejects_non_ascii_and_strips_bom(self):
        b = make_bridge({"PING": "OK SBSLINK-BRIDGE 2"})
        self.assertEqual(b.command("﻿PING"), "SBSLINK-BRIDGE 2")
        self.assertEqual(b.command("ping"), "SBSLINK-BRIDGE 2")   # case-insensitive from the host
        with self.assertRaises(BridgeError) as cm:
            b.command("RW 0é")
        self.assertEqual(cm.exception.code, "SYNTAX")

    def test_signed_current(self):
        b = make_bridge({"RW 0A": "OK FFFF"})
        reg = next(r for r in sbs.TELEMETRY if r.name == "current")
        value, raw = sbs.read_reg(b, reg)
        self.assertEqual((value, raw), (-1, 0xFFFF))

    def test_security_mode_inferred_when_sealed(self):
        b = make_bridge({"RB 54": "ERR NACK not acknowledged"})
        self.assertTrue(ti_bq30z.security_mode(b).startswith("SEALED"))

    def test_security_mode_unsealed(self):
        b = make_bridge({"RB 54": "OK 04 00010000"})  # SEC bits 9:8 = 01
        self.assertEqual(ti_bq30z.security_mode(b), "UNSEALED")


class ChipFamilyTests(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(set(FAMILIES), {"sbs", "ti-bq20z", "ti-bq30z", "ti-bq40z"})
        with self.assertRaises(SystemExit):
            get_family("nope")

    def test_generic_family_has_no_extras(self):
        sbs_family = get_family("sbs")
        self.assertEqual((sbs_family.telemetry, sbs_family.status, sbs_family.service_ops), ([], [], {}))
        self.assertIsNone(sbs_family.security_mode)

    def test_standard_telemetry_is_sbs_range_only(self):
        # 0x3C-0x3F (cell voltages) are manufacturer-specific, not standard SBS
        self.assertTrue(all(r.cmd < 0x3C for r in sbs.TELEMETRY))

    def test_ti_family_ops(self):
        ops = get_family("ti-bq30z").service_ops
        self.assertEqual(set(ops), {"unseal", "seal", "df-read", "reset-cycles", "lt-reset"})
        self.assertFalse(ops["unseal"].needs_unsealed)
        self.assertTrue(ops["reset-cycles"].needs_unsealed)


class TiFamilyTests(unittest.TestCase):
    def test_seal_codes_per_family(self):
        # MAC 0x0020 is SealDevice on bq20z/bq3050 but DischargeFETToggle on bq40z:
        # guard against ever mixing them up.
        self.assertEqual(ti_bq20z.SEAL_DEVICE, 0x0020)
        self.assertEqual(ti_bq40z.SEAL_DEVICE, 0x0030)
        self.assertEqual(ti_bq30z.MAC_SEAL_DEVICE, 0x0030)

    def test_sec_from_status16(self):
        self.assertEqual(ti_common.sec_from_status16(0x2000), "SEALED")
        self.assertEqual(ti_common.sec_from_status16(0x4000), "UNSEALED")
        self.assertEqual(ti_common.sec_from_status16(0x0000), "FULL ACCESS")

    def test_parse_two_word_key(self):
        for text in ("1234 ABCD", "0x1234,0xABCD", "1234ABCD\n"):
            self.assertEqual(ti_common.parse_two_word_key(text), (0x1234, 0xABCD))
        with self.assertRaises(ValueError):
            ti_common.parse_two_word_key("123")

    def test_bq20z_security_via_mac_when_sealed(self):
        b = make_bridge({"RW 54": "ERR NACK x", "MQ 0054": "OK", "RW 00": "OK 2000"})
        self.assertEqual(ti_bq20z.security_mode(b), "SEALED")

    def test_bq40z_security_via_mac_block_access(self):
        # 0x44 reply: echo 54 00, then OperationStatus LE with SEC bits 9:8 = 0,1
        b = make_bridge({"RB 54": "ERR NACK x", "MQ 0054": "OK", "RB 44": "OK 06 540000010000"})
        self.assertEqual(ti_bq40z.security_mode(b), "UNSEALED")

    def test_bq30z_security_via_mac_data(self):
        b = make_bridge({"RB 54": "ERR NACK x", "MQ 0054": "OK", "RB 23": "OK 04 00030000"})
        self.assertEqual(ti_bq30z.security_mode(b), "SEALED")


GAUGE_PRESENT = {"RW 09": "OK 2CAE", "RB 20": "OK 03 534D50"}


class DetectTests(unittest.TestCase):
    def run_detect(self, extra, query=True):
        return detect(make_bridge({**GAUGE_PRESENT, **extra}), query=query)

    def test_no_gauge(self):
        d = detect(make_bridge({"RW 09": "ERR NACK x"}), query=True)
        self.assertIsNone(d.family)

    def test_bq40z_by_block_access_echo(self):
        d = self.run_detect({"MQ 0001": "OK", "MQ 0002": "OK", "RB 44": "OK 04 01000045"})
        self.assertEqual((d.family, d.device_type, d.confidence), ("ti-bq40z", 0x4500, "high"))

    def test_bq30z_by_manufacturer_data(self):
        d = self.run_detect({"MQ 0001": "OK", "MQ 0002": "OK", "RB 44": "ERR NACK x", "RB 23": "OK 02 5005"})
        self.assertEqual((d.family, d.device_type, d.confidence), ("ti-bq30z", 0x0550, "medium"))

    def test_bq20z_by_mac_word(self):
        d = self.run_detect({"MQ 0001": "OK", "MQ 0002": "OK", "RB 44": "ERR NACK x",
                             "RB 23": "ERR NACK x", "RW 00": "OK 0400"})
        self.assertEqual((d.family, d.device_type, d.confidence), ("ti-bq20z", 0x0400, "high"))

    def test_passive_only_word_status_suggests_bq20z(self):
        d = self.run_detect({"RB 54": "ERR BADLEN x", "RW 54": "OK 0000"}, query=False)
        self.assertEqual((d.family, d.confidence), ("ti-bq20z", "low"))

    def test_passive_sealed_is_inconclusive(self):
        d = self.run_detect({"RB 54": "ERR NACK x", "RW 54": "ERR NACK x"}, query=False)
        self.assertIsNone(d.family)

    def test_old_bridge_without_mq(self):
        d = self.run_detect({"RB 54": "ERR NACK x", "RW 54": "ERR NACK x"})  # MQ -> ERR SYNTAX
        self.assertIsNone(d.family)
        self.assertTrue(any("bridge v2" in e for e in d.evidence))


if __name__ == "__main__":
    unittest.main()
