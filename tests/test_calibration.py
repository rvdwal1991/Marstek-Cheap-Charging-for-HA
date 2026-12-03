"""De zonneverwachting leert van de werkelijke opbrengst."""
import importlib.util
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import unittest

_spec = importlib.util.spec_from_file_location(
    "calibration", Path(__file__).parent.parent / "custom_components/marstek_goedkoop_laden/calibration.py"
)
calibration = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(calibration)

TZ = timezone(timedelta(hours=1))


def at(text):
    return datetime.fromisoformat(text + "+01:00")


def local(moment):
    return moment.astimezone(TZ)


def sun(day, wh_per_hour, hours=range(9, 16)):
    return tuple((at(f"{day}T{h:02d}:00:00"), float(wh_per_hour)) for h in hours)


class CalibrationTest(unittest.TestCase):
    def day(self, cal, day, forecast_wh, produced_kwh, total_start=1000.0):
        """Eén volledige dag: voorspelling de avond ervoor, productie vanaf middernacht."""
        before = date.fromisoformat(day) - timedelta(days=1)
        cal.record_forecast(before, sun(day, forecast_wh), local)
        cal.record_production(at(f"{day}T00:30:00"), total_start)
        cal.record_production(at(f"{day}T23:50:00"), total_start + produced_kwh)

    def test_geen_factor_zonder_dagen(self):
        self.assertIsNone(calibration.SolarCalibration().factor())

    def test_leert_de_mediaan_van_de_verhouding(self):
        cal = calibration.SolarCalibration()
        total = 1000.0
        # voorspeld 7 x 700 Wh = 4,9 kWh; geleverd 2,0 kWh -> 0,41
        for i, day in enumerate(("2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13")):
            self.day(cal, day, 700, 2.0, total)
            total += 2.0
        cal.record_production(at("2026-11-14T00:30:00"), total)  # sluit de laatste dag af
        self.assertEqual(len(cal.ratios), 4)
        self.assertAlmostEqual(cal.factor(), 2.0 / 4.9, delta=0.01)

    def test_te_weinig_dagen_geen_factor(self):
        cal = calibration.SolarCalibration()
        self.day(cal, "2026-11-10", 700, 2.0)
        self.day(cal, "2026-11-11", 700, 2.0)
        cal.record_production(at("2026-11-12T00:30:00"), 1004.0)
        self.assertEqual(len(cal.ratios), 2)
        self.assertIsNone(cal.factor())

    def test_halve_dag_telt_niet_mee(self):
        cal = calibration.SolarCalibration()
        cal.record_forecast(date(2026, 11, 10), sun("2026-11-11", 700), local)
        cal.record_production(at("2026-11-11T11:00:00"), 1000.0)  # eerste meting na zonsopkomst
        cal.record_production(at("2026-11-11T23:50:00"), 1001.0)
        cal.record_production(at("2026-11-12T00:30:00"), 1001.0)
        self.assertEqual(cal.ratios, [])

    def test_dag_met_bijna_geen_voorspelling_telt_niet_mee(self):
        cal = calibration.SolarCalibration()
        self.day(cal, "2026-11-10", 20, 0.0)  # 0,14 kWh voorspeld
        cal.record_production(at("2026-11-11T00:30:00"), 1000.0)
        self.assertEqual(cal.ratios, [])

    def test_voorspelling_van_een_begonnen_dag_blijft_staan(self):
        cal = calibration.SolarCalibration()
        cal.record_forecast(date(2026, 11, 9), sun("2026-11-10", 700), local)
        first = cal.forecast["2026-11-10"]
        cal.record_forecast(date(2026, 11, 10), sun("2026-11-10", 100), local)  # vandaag: niet meer aanpassen
        self.assertEqual(cal.forecast["2026-11-10"], first)

    def test_factor_wordt_begrensd(self):
        cal = calibration.SolarCalibration()
        cal.ratios = [0.02, 0.03, 0.04]
        self.assertEqual(cal.factor(), calibration.MIN_FACTOR)
        cal.ratios = [1.4, 1.3, 1.5]
        self.assertEqual(cal.factor(), calibration.MAX_FACTOR)

    def test_bewaren_en_herstellen(self):
        cal = calibration.SolarCalibration()
        self.day(cal, "2026-11-10", 700, 2.0)
        cal.ratios = [0.4, 0.5, 0.3]
        again = calibration.SolarCalibration.from_dict(cal.to_dict())
        self.assertEqual(again.ratios, cal.ratios)
        self.assertEqual(again.forecast, cal.forecast)
        self.assertEqual(again.factor(), cal.factor())
        self.assertIsNone(calibration.SolarCalibration.from_dict({"ratios": "kapot"}).factor())


class ShapeTest(unittest.TestCase):
    """De uurvorm: schaduw na het middaguur leren en de dagsom gelijk houden."""

    HOURS = range(9, 17)

    def full_day(self, cal, day, forecast_kwh, actual_kwh, total):
        """Een volledige dag met een teller die elk uur wordt gelezen. Geeft de nieuwe tellerstand."""
        before = date.fromisoformat(day) - timedelta(days=1)
        hours = tuple((at(f"{day}T{h:02d}:00:00"), forecast_kwh[h] * 1000.0) for h in self.HOURS)
        cal.record_forecast(before, hours, local)
        cal.record_production(at(f"{day}T00:30:00"), total)
        for h in range(1, 24):
            total += actual_kwh.get(h, 0.0)
            cal.record_production(at(f"{day}T{h:02d}:55:00"), total)
        return total

    def learn(self, days=4, late=0.0):
        cal = calibration.SolarCalibration()
        total = 1000.0
        for i in range(days):
            day = (date(2026, 11, 10) + timedelta(days=i)).isoformat()
            forecast = {h: 0.5 for h in self.HOURS}
            actual = {h: 0.5 for h in range(9, 15)}  # tot 14:55; daarna schaduw
            actual.update({15: 0.5 * late, 16: 0.5 * late})
            total = self.full_day(cal, day, forecast, actual, total)
        last = (date(2026, 11, 10) + timedelta(days=days)).isoformat()
        cal.record_production(at(f"{last}T00:30:00"), total)  # sluit de laatste dag af
        return cal

    def test_geen_vorm_zonder_dagen(self):
        cal = self.learn(days=2)
        self.assertEqual(cal.shape(), {})
        hours = sun("2026-11-20", 500)
        self.assertEqual(cal.apply_shape(hours, local), hours)

    def test_leert_dat_de_late_uren_niets_opleveren(self):
        cal = self.learn(days=4)
        shape = cal.shape()
        self.assertLess(shape[15], 0.15)
        self.assertLess(shape[16], 0.15)
        self.assertGreater(shape[10], 1.1)
        self.assertEqual(shape[3], 1.0)  # geen verwachting op dat uur: onveranderd

    def test_zonder_schaduw_blijft_de_vorm_vlak(self):
        cal = self.learn(days=4, late=1.0)
        for hour in self.HOURS:
            self.assertAlmostEqual(cal.shape()[hour], 1.0, delta=0.05)

    def test_dagsom_blijft_gelijk(self):
        cal = self.learn(days=4)
        hours = sun("2026-11-20", 500, hours=self.HOURS) + sun("2026-11-21", 300, hours=self.HOURS)
        shaped = cal.apply_shape(hours, local)
        for day in ("2026-11-20", "2026-11-21"):
            before = sum(wh for start, wh in hours if start.date().isoformat() == day)
            after = sum(wh for start, wh in shaped if start.date().isoformat() == day)
            self.assertAlmostEqual(before, after, places=6)
        by_hour = {start.hour: wh for start, wh in shaped if start.date().isoformat() == "2026-11-20"}
        self.assertLess(by_hour[16], by_hour[11] * 0.2)

    def test_gat_in_de_metingen_slaat_dat_uur_over(self):
        cal = calibration.SolarCalibration()
        cal.record_production(at("2026-11-10T00:30:00"), 1000.0)
        for hour in range(1, 10):
            cal.record_production(at(f"2026-11-10T{hour:02d}:55:00"), 1000.0 + (0.5 if hour == 9 else 0.0))
        cal.record_production(at("2026-11-10T11:55:00"), 1001.5)  # uur 10 ontbreekt
        actual = cal._hourly_actual()
        self.assertAlmostEqual(actual["9"], 0.5)
        self.assertNotIn("11", actual)  # geen vorig uur om mee te vergelijken

    def test_vorm_bewaren_en_herstellen(self):
        cal = self.learn(days=4)
        again = calibration.SolarCalibration.from_dict(cal.to_dict())
        self.assertEqual(again.shape(), cal.shape())
        self.assertEqual(again.hour_forecast, cal.hour_forecast)
        broken = calibration.SolarCalibration.from_dict({"shape_days": [{"r": "x"}, 5], "hour_forecast": {"d": 3}})
        self.assertEqual(broken.shape_days, [])
        self.assertEqual(broken.shape(), {})

    def test_vorm_gaat_na_veertien_dagen_oud_weg(self):
        cal = self.learn(days=20)
        self.assertEqual(len(cal.shape_days), calibration.KEEP_DAYS)


if __name__ == "__main__":
    unittest.main()
