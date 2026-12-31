"""0.17.6 (issue #59): the attribute that says what kind of machine it is — pump_type of a pump, exchanger_type of a heat exchanger,
evaporator_type, impeller_type of an agitator — chooses the symbol when symbol and type are empty, as type does. A symbol chosen in the box
Symbol, or a type, still decides. The parts the class asks for and the review keep following symbol / type (variant_text)."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from openpnid.db import symbol_words, variant_text   # noqa: E402
from openpnid.pid.pid_drawio import symbol_spec   # noqa: E402

SYM = json.loads((Path(__file__).resolve().parents[1] / "openpnid" / "pid" / "symbols.json").read_text(encoding="utf-8"))


class TypeNamesTheSymbol(unittest.TestCase):
    def test_pump_type_alone(self):
        self.assertEqual(symbol_spec(SYM, "PU", {"pump_type": "gear"}).get("variant"), "gear")
        self.assertEqual(symbol_spec(SYM, "PU", {"pump_type": ["progressive cavity", None]}).get("variant"), "progressive cavity")
        self.assertIsNone(symbol_spec(SYM, "PU", {"pump_type": "centrifugal"}).get("variant"))
        self.assertIsNone(symbol_spec(SYM, "PU", {}).get("variant"))

    def test_symbol_and_type_still_decide(self):
        self.assertEqual(symbol_spec(SYM, "PU", {"type": "lobe", "pump_type": "gear"}).get("variant"), "lobe")
        self.assertEqual(symbol_spec(SYM, "PU", {"symbol": "piston", "pump_type": "gear"}).get("variant"), "piston")

    def test_other_classes(self):
        self.assertEqual(symbol_spec(SYM, "HE", {"exchanger_type": "plate"}).get("variant"), "plate")
        self.assertEqual(symbol_spec(SYM, "EV", {"evaporator_type": "thin film"}).get("variant"), "thin film")
        self.assertEqual(symbol_spec(SYM, "AG", {"impeller_type": "anchor"}).get("variant"), "anchor")
        self.assertEqual(symbol_words({"pump_type": "liquid ring"}), "liquid ring")
        self.assertEqual(variant_text({"pump_type": "liquid ring"}), "", "the parts and the review are unchanged")


if __name__ == "__main__":
    unittest.main()
