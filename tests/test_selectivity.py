from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import validation


class MixtureSelectivity(unittest.TestCase):
    def setUp(self):
        # Synthetic absolute loadings in mol per kg of framework.
        self.row = dict(structure="toy", Pa=100000, widom=None, state="checked",
                        flags=[], metrics={
                            "CO2": dict(value=2.0, unit="mol/kg-framework"),
                            "Xe": dict(value=1.0, unit="mol/kg-framework"),
                        })
        self.feed = dict(CO2=0.25, Xe=0.75)

    def selectivity(self):
        return validation.mixture_selectivity(self.row, self.feed)

    def test_known_mixture(self):
        # (2 / 1) / (0.25 / 0.75) = 6
        self.assertEqual(self.selectivity(), dict(value=6.0, unit="dimensionless",
                                                 Pa=100000, state="checked", flags=[]))

    def test_review_flags_preserved(self):
        self.row.update(state="review", flags=["Xe: early/late blocks differ"])
        result = self.selectivity()
        self.assertAlmostEqual(result["value"], 6.0)
        self.assertEqual(result["state"], "review")
        self.assertEqual(result["flags"], self.row["flags"])
        result["flags"].append("additional note")
        self.assertEqual(self.row["flags"], ["Xe: early/late blocks differ"])

    def test_multicomponent_feed(self):
        self.feed.update(CO2=0.2, Xe=0.6, N2=0.2)
        self.row["metrics"]["N2"] = dict(value=0.5, unit="mol/kg-framework")
        self.assertAlmostEqual(self.selectivity()["value"], 6.0)

    def test_missing_guests(self):
        xe = self.row["metrics"].pop("Xe")
        with self.assertRaisesRegex(ValueError, "Xe"):
            self.selectivity()
        self.row["metrics"]["Xe"] = xe
        del self.feed["CO2"]
        with self.assertRaisesRegex(ValueError, "CO2"):
            self.selectivity()

    def test_mismatched_units(self):
        self.row["metrics"]["Xe"]["unit"] = "molecules/cell"
        with self.assertRaisesRegex(ValueError, "unit"):
            self.selectivity()
        self.row["metrics"]["CO2"]["unit"] = "molecules/cell"
        with self.assertRaisesRegex(ValueError, "unit"):
            self.selectivity()

    def test_invalid_loadings(self):
        for gas in ("CO2", "Xe"):
            original = self.row["metrics"][gas]["value"]
            for value in (0, -1, float("nan"), float("inf"), True):
                with self.subTest(gas=gas, value=value):
                    self.row["metrics"][gas]["value"] = value
                    with self.assertRaisesRegex(ValueError, gas):
                        self.selectivity()
            self.row["metrics"][gas]["value"] = original

    def test_invalid_feed(self):
        for gas in ("CO2", "Xe"):
            original = self.feed[gas]
            for value in (0, -1, float("nan"), float("inf"), True):
                with self.subTest(gas=gas, value=value):
                    self.feed[gas] = value
                    with self.assertRaisesRegex(ValueError, gas):
                        self.selectivity()
            self.feed[gas] = original
        self.feed["CO2"] = 0.5
        with self.assertRaisesRegex(ValueError, "sum to 1"):
            self.selectivity()

    def test_inconsistent_guest_set(self):
        self.row["metrics"]["N2"] = dict(value=0.5, unit="mol/kg-framework")
        with self.assertRaisesRegex(ValueError, "guest sets"):
            self.selectivity()

    def test_widom_and_unchecked_tasks_rejected(self):
        self.row.update(widom="Xe", Pa=None)
        with self.assertRaisesRegex(ValueError, "GCMC"):
            self.selectivity()
        self.row.update(widom=None, Pa=100000, state="invalid")
        with self.assertRaisesRegex(ValueError, "checked or review"):
            self.selectivity()

    def test_invalid_pressure(self):
        self.row["Pa"] = 0
        with self.assertRaisesRegex(ValueError, "pressure"):
            self.selectivity()

    def test_missing_loading_value(self):
        del self.row["metrics"]["Xe"]["value"]
        with self.assertRaisesRegex(ValueError, "Xe"):
            self.selectivity()

    def test_review_without_flags_rejected(self):
        self.row["state"] = "review"
        del self.row["flags"]
        with self.assertRaisesRegex(ValueError, "flags"):
            self.selectivity()
