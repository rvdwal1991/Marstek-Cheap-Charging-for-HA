"""Tests voor het rendement over een schuivend venster."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import sys
import unittest

SPEC = importlib.util.spec_from_file_location(
    "efficiency",
    Path(__file__).resolve().parent.parent / "custom_components" / "marstek_goedkoop_laden" / "efficiency.py",
)
eff = importlib.util.module_from_spec(SPEC)
sys.modules["efficiency"] = eff
SPEC.loader.exec_module(eff)

T0 = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)


def h(hours):
    return T0 + timedelta(hours=hours)


class EfficiencyTest(unittest.TestCase):
    def test_full_cycles_give_the_ratio(self):
        log = eff.EfficiencyLog()
        log.record(h(0), 100.0, 80.0, 50.0, 5.0)
        log.record(h(24 * 7), 130.0, 106.1, 50.0, 5.0)
        result = log.window(h(24 * 7))
        self.assertAlmostEqual(result.efficiency, 26.1 / 30.0, places=3)

    def test_stock_left_in_the_battery_is_corrected_for(self):
        # 30 kWh geladen, 3 kWh daarvan zit nog in de accu (SoC +60 % van 5 kWh): zonder correctie
        # lijkt het rendement te laag.
        log = eff.EfficiencyLog()
        log.record(h(0), 100.0, 80.0, 20.0, 5.0)
        # werkelijk x = 0,93: geladen 30, in de accu +3 kWh, ontladen = 30 * x^2 - 3 * x
        x = 0.93
        discharged = 30 * x * x - 3 * x
        log.record(h(24 * 7), 130.0, 80.0 + discharged, 80.0, 5.0)
        raw = discharged / 30.0
        result = log.window(h(24 * 7))
        self.assertAlmostEqual(result.efficiency, x * x, places=3)
        self.assertLess(raw, result.efficiency - 0.05)

    def test_too_little_charged_gives_nothing(self):
        log = eff.EfficiencyLog()
        log.record(h(0), 100.0, 80.0, 50.0, 5.0)
        log.record(h(24), 102.0, 81.0, 50.0, 5.0)
        self.assertIsNone(log.window(h(24)))

    def test_counter_reset_drops_old_samples(self):
        log = eff.EfficiencyLog()
        log.record(h(0), 100.0, 80.0, 50.0, 5.0)
        log.record(h(12), 2.0, 1.0, 50.0, 5.0)
        self.assertEqual(len(log.samples), 1)

    def test_samples_are_taken_every_six_hours(self):
        log = eff.EfficiencyLog()
        self.assertTrue(log.record(h(0), 10.0, 8.0, 50.0, 5.0))
        self.assertFalse(log.record(h(2), 11.0, 9.0, 50.0, 5.0))
        self.assertTrue(log.record(h(7), 12.0, 10.0, 50.0, 5.0))

    def test_missing_values_are_ignored_and_roundtrip_works(self):
        log = eff.EfficiencyLog()
        self.assertFalse(log.record(h(0), None, 8.0, 50.0, 5.0))
        log.record(h(0), 10.0, 8.0, 50.0, 5.0)
        again = eff.EfficiencyLog.from_dict(log.to_dict())
        self.assertEqual(again.samples, log.samples)

    def test_implausible_result_gives_nothing(self):
        log = eff.EfficiencyLog()
        log.record(h(0), 100.0, 80.0, 50.0, 5.0)
        log.record(h(48), 110.0, 180.0, 50.0, 5.0)
        self.assertIsNone(log.window(h(48)))


if __name__ == "__main__":
    unittest.main()
