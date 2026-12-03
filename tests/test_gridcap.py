"""De rastercap: laden mag de fase van de accu niet voorbij de zekering duwen."""
import importlib.util
from pathlib import Path
import unittest

_spec = importlib.util.spec_from_file_location(
    "gridcap", Path(__file__).parent.parent / "custom_components/marstek_goedkoop_laden/gridcap.py"
)
gridcap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gridcap)


class RuimteTest(unittest.TestCase):
    def test_ruimte_is_zekering_min_de_rest_van_het_huis(self):
        # 25 A = 5750 W; fase 4700 W waarvan 1200 W de accu: de rest trekt 3500 W.
        self.assertAlmostEqual(gridcap.phase_room(25, 4700, 1200), 2250.0)

    def test_laden_van_de_accu_telt_niet_dubbel(self):
        # Dezelfde rest van het huis geeft dezelfde ruimte, wat de accu ook laadt.
        self.assertAlmostEqual(gridcap.phase_room(25, 3500, 0), gridcap.phase_room(25, 4700, 1200))

    def test_ontladen_geeft_meer_ruimte_dan_de_fase_toont(self):
        # De fase toont 500 W afname terwijl de accu 1000 W levert: de rest trekt 1500 W.
        self.assertAlmostEqual(gridcap.phase_room(25, 500, -1000), 25 * 230 - 1500)

    def test_export_op_de_fase_maakt_ruimte(self):
        self.assertGreater(gridcap.phase_room(25, -800, 0), 25 * 230)


class VermogenTest(unittest.TestCase):
    def test_zonder_meting_verandert_er_niets(self):
        self.assertEqual(gridcap.limit_power(2100, None, False), (2100, False))
        self.assertEqual(gridcap.limit_power(2100, None, True), (2100, False))

    def test_genoeg_ruimte_laat_het_plan_staan(self):
        self.assertEqual(gridcap.limit_power(2100, 3000, False), (2100, False))

    def test_weinig_ruimte_beperkt_naar_beneden_afgerond(self):
        self.assertEqual(gridcap.limit_power(2100, 1074, False), (1050, False))

    def test_te_weinig_ruimte_pauzeert(self):
        self.assertEqual(gridcap.limit_power(2100, 250, False), (0, True))
        self.assertEqual(gridcap.limit_power(2100, -400, False), (0, True))

    def test_gepauzeerd_hervat_pas_met_hysterese(self):
        self.assertEqual(gridcap.limit_power(2100, 400, True), (0, True))
        power, paused = gridcap.limit_power(2100, 550, True)
        self.assertFalse(paused)
        self.assertEqual(power, 550)

    def test_klein_gevraagd_vermogen_pauzeert_niet_onnodig(self):
        # Gevraagd 200 W en er is 250 W ruimte: gewoon laden.
        self.assertEqual(gridcap.limit_power(200, 250, False), (200, False))


if __name__ == "__main__":
    unittest.main()
