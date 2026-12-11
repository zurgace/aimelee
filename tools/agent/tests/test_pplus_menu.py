"""pplus_menu.py's geometry and stick helpers, on a synthetic roster and stage table."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pplus_menu as M  # noqa: E402


class GeometryTest(unittest.TestCase):
    def test_css_rows_alternate_nine_and_eight(self):
        roster = list(range(100, 143))
        self.assertEqual(M.css_icon(roster, 100), (-25.2, 13.0))   # row 0, first of 9
        x, y = M.css_icon(roster, 109)                              # row 1, first of 8
        self.assertAlmostEqual(x, -22.05)
        self.assertEqual(y, 9.75)
        self.assertEqual(M.css_icon(roster, 117), (-25.2, 6.5))     # row 2, first of 9
        with self.assertRaises(ValueError):
            M.css_icon(roster, 7)

    def test_sss_icons(self):
        self.assertEqual(M.sss_icon(0), (-18.8, -5.0))
        x, y = M.sss_icon(17)
        self.assertAlmostEqual(x, 0.4)
        self.assertAlmostEqual(y, -15.1)

    def test_stage_position_reads_page_zero(self):
        pages = bytes([3, 4, 0, 2]) + bytes(36)
        kinds = bytearray(16)
        kinds[2 * 0], kinds[2 * 2], kinds[2 * 4] = 0x0A, 0x01, 0x02
        self.assertEqual(M.stage_position(pages, kinds, 0x01), 2)
        self.assertEqual(M.stage_position(pages, kinds, 0x02), 0)
        with self.assertRaises(M.MenuError):
            M.stage_position(pages, kinds, 0x05)

    def test_stick_toward(self):
        self.assertEqual(M.stick_toward(0.2, 3.0, 0.4), 128)
        self.assertEqual(M.stick_toward(0.5, 3.0, 0.4), 158)    # at least 30 off neutral
        self.assertEqual(M.stick_toward(-10, 3.0, 0.4), 1)     # full tilt
        self.assertEqual(M.stick_toward(1.5, 3.0, 0.4), 192)   # proportional nearer


if __name__ == "__main__":
    unittest.main()
