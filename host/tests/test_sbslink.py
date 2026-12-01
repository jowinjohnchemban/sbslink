"""Unit tests: decoders and bridge protocol parsing (no hardware needed).

Run from host/:  python -m unittest discover -s tests
"""

import unittest

from sbslink import sbs
from sbslink.chips import FAMILIES, get_family, ti_bq30z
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
        self.assertIn("sbs", FAMILIES)
        self.assertIn("ti-bq30z", FAMILIES)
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


if __name__ == "__main__":
    unittest.main()
