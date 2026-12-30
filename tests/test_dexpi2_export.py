"""0.16.23: the DEXPI 2.0.1 files we write are valid for the others. Found on 28/12 on the 0.16.10: the official XML schema refused the ids
(Tank-10010TK001) and the names of the models (15P_DEMO…), and pyDEXPI dropped every object with a description, because DEXPI has
descriptions as a MultiLanguageString and we wrote a String; CustomEquipment and CustomPipingComponent are not classes of DEXPI 2.0;
a flow transmitter in the pipe was written as a machine. Built from nothing (public tree).
With pyDEXPI installed the files are also loaded with it; OPENPNID_DEXPI2_XSD=<DEXPI_XML_Schema.xsd> (needs lxml) validates them."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import dexpi2_export as dx2   # noqa: E402
from openpnid import dexpi_import as di   # noqa: E402
from openpnid import ops   # noqa: E402

try:
    from pydexpi.loaders.public import load_xml_with_report
    from pydexpi.pydexpi_classes import pydexpi_classes
except ImportError:
    load_xml_with_report = pydexpi_classes = None

CATALOG = json.loads((REPO / "openpnid" / "equipment_catalog.json").read_text(encoding="utf-8"))
SCHEMA_ID = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
ITEMS = (("TK", "Serbatoio d'attesa è pieno"), ("RX", "Reactor"), ("PU", "Pump"), ("HP", "Heat pump"), ("DF", "Something else"), ("HV", "Valve"),
         ("SMP", "Sample point"), ("CV", "Check valve"), ("FT", "Flow"), ("XV", "Shut-off valve"), ("TT", "Temperature"))


class ValidForTheOthers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-dx2-"))
        cls.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        cls.root = cls.tmp / "c"
        cls.cmd("new", "c", "--code", "15P-DRY", "--name", "DEXPI demo", cwd=cls.tmp)
        cls.cmd("init")
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = cls.ok("equipment_add", {"unit": "30010", "name": "Feed group"})["data"]["id"]
        cls.tags = {c: cls.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"] for c, n in ITEMS}
        f = cls.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        tank = next(s for s in pfd["equipment"][0]["sub"] if s["class"] == "TK")
        tank["components"] = [{"name": n, "kind": "nozzle", "role": r, "direction": d} for n, r, d in
                              (("N1", "inlet", "in"), ("N2", "outlet", "out"), ("N-3", "vent", "out"), ("N_3", "drain", "out"))]      # two names, one id
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        cls.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        cls.ok("battery_limit_add", {"code": "BL-FEED", "name": "Raw feed", "kind": "process", "direction": "in"})
        cls.ok("connect", {"from": "BL-FEED", "to": f"{cls.tags['TK']}:N1"})
        cls.ok("connect", {"from": f"{cls.tags['TK']}:N2", "to": f"{cls.tags['PU']}:suction"})
        for c in ("HV", "SMP", "CV", "FT", "XV"):
            cls.ok("inline_add", {"tag": cls.tags[c], "line": "2"})
        cls.out = cls.cmd("dexpi", "--format", "2.0", "--plant")
        cls.path = cls.root / "03_schematics" / "dexpi" / "15P-DRY-PLANT.dexpi2.xml"
        cls.xml = ET.parse(cls.path).getroot()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def cmd(cls, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or cls.root, env=cls.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout

    @classmethod
    def ok(cls, name, params):
        r = ops.run(cls.root, name, params, actor="engineer")
        assert r["ok"], (name, params, r)
        return r

    def test_ids_and_name(self):
        ids = [o.get("id") for o in self.xml.iter("Object") if o.get("id")]
        refs = [x for r in self.xml.iter("References") for x in r.get("objects").split()]
        self.assertEqual([], [i for i in ids if not SCHEMA_ID.fullmatch(i)])
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(), {x.lstrip("#") for x in refs} - set(ids))
        self.assertEqual("M_15P_DRY_PLANT", self.xml.get("name"))
        self.assertEqual([], dx2.check(self.xml))
        self.assertNotIn("structural problem", self.out)

    def test_descriptions(self):
        found = [d for d in self.xml.iter("Data") if d.get("property", "").endswith("Description")]
        self.assertGreater(len(found), 5)
        for d in found:
            agg = d.find("AggregatedDataValue")
            self.assertIsNotNone(agg, d.get("property"))
            self.assertEqual("Core/DataTypes.MultiLanguageString", agg.get("type"))
            one = agg.find("./Data[@property='SingleLanguageStrings']/AggregatedDataValue")
            self.assertEqual("en", one.findtext("./Data[@property='Language']/String"))
            self.assertTrue(one.findtext("./Data[@property='Value']/String"))

    def test_the_check_sees_the_old_form(self):
        old = ET.fromstring(ET.tostring(self.xml))
        old.set("name", "15P_DRY")
        old.find(".//Object[@id]").set("id", "Plant-Model")
        d = next(x for x in old.iter("Data") if x.get("property") == "EquipmentDescription")
        d.remove(d[0])
        ET.SubElement(d, "String").text = "Tank"
        text = " ".join(dx2.check(old))
        for words in ("15P_DRY", "Plant-Model", "MultiLanguageString"):
            self.assertIn(words, text)

    def test_the_header_the_metamodel_asks_for(self):
        """0.16.27: the four data of the EngineeringModel DEXPI 2.0.1 says are required (lower=1 upper=1), once each, after its
        components: the time of the export with its zone, the program, the vendor, the version. Found on 28/12 by the metamodel check."""
        from openpnid import __version__
        em = self.xml.find("Object[@type='Core/EngineeringModel']")
        got = {}
        for d in em.findall("Data"):
            got.setdefault(d.get("property"), []).append(d)
        for prop in dx2.HEADER:
            self.assertEqual(1, len(got.get(prop, [])), prop)
        when = got["ExportDateTime"][0].findtext("DateTime")
        self.assertRegex(when, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(Z|[+-]\d\d:\d\d)$")
        self.assertEqual("OpenPnID", got["OriginatingSystemName"][0].findtext("String"))
        self.assertEqual("15P Solutions", got["OriginatingSystemVendorName"][0].findtext("String"))
        self.assertEqual(__version__, got["OriginatingSystemVersion"][0].findtext("String"))
        self.assertEqual("Data", em[-1].tag)                                   # after the ConceptualModel, as the others write it
        self.assertEqual([], dx2.check(self.xml))
        old = ET.fromstring(ET.tostring(self.xml))
        e = old.find("Object[@type='Core/EngineeringModel']")
        e.remove(e.find("Data[@property='OriginatingSystemVersion']"))
        self.assertIn("OriginatingSystemVersion", " ".join(dx2.check(old)))

    def same_plant(self, path):
        p = di.read(path, CATALOG)
        got = [(x["tag"], x["class"]) for k in (p.equipment, p.inline, p.instruments) for x in k]
        self.assertEqual(sorted((t, c) for c, t in self.tags.items()), sorted(got))              # every object once, with its own class
        self.assertEqual("Serbatoio d'attesa è pieno", next(e["name"] for e in p.equipment if e["class"] == "TK"))
        self.assertEqual(2, len(p.lines))
        self.assertEqual("15P DRY PLANT", p.drawing)
        self.assertIn("Raw feed", p.terminals[0]["name"])

    def test_read_back(self):
        self.same_plant(self.path)

    def test_a_file_written_before_is_still_read(self):
        root = ET.fromstring(ET.tostring(self.xml))
        root.set("name", root.get("name")[2:])
        for o in root.iter("Object"):
            if o.get("id"):
                o.set("id", o.get("id").replace("_", "-"))
        for r in root.iter("References"):
            r.set("objects", r.get("objects").replace("_", "-"))
        for d in root.iter("Data"):
            if d.get("property") in dx2.TEXTS:
                text = d.findtext(".//Data[@property='Value']/String")
                d.remove(d[0])
                ET.SubElement(d, "String").text = text
        f = self.tmp / "old.xml"
        ET.ElementTree(root).write(f, encoding="UTF-8", xml_declaration=True)
        self.same_plant(f)

    @unittest.skipUnless(load_xml_with_report, "pyDEXPI is not installed (pip install pydexpi)")
    def test_pydexpi_reads_every_object(self):
        r = load_xml_with_report(self.path.read_bytes())
        self.assertEqual([], [e.message for e in r.errors])
        plant = self.xml.find(".//Object[@type='Plant/PlantModel']")
        for c in plant.findall("Components"):
            prop = c.get("property")
            self.assertEqual(len(c), len(getattr(r.model.conceptualModel, prop[0].lower() + prop[1:])), prop)

    @unittest.skipUnless(pydexpi_classes, "pyDEXPI is not installed (pip install pydexpi)")
    def test_every_class_of_the_map_is_a_class_of_dexpi_2(self):
        mp = json.loads((REPO / "openpnid" / "dexpi_map.json").read_text(encoding="utf-8"))
        for sec, base in (("equipment", "TaggedPlantItem"), ("piping", "PipingNetworkSegmentItem")):
            for code in mp[sec]:
                for name in dx2.classes_of(code):
                    k = getattr(pydexpi_classes, name, None)
                    self.assertTrue(k and issubclass(k, getattr(pydexpi_classes, base)), (code, name))
                    if sec == "piping":
                        self.assertEqual("pipingComponentNumber" not in k.model_fields, name in dx2.POSITIONED, name)

    @unittest.skipUnless(os.environ.get("OPENPNID_DEXPI2_XSD"), "set OPENPNID_DEXPI2_XSD to the DEXPI 2.0.1 XML schema to validate the file")
    def test_valid_against_the_schema(self):
        from lxml import etree
        xsd = etree.XMLSchema(etree.parse(os.environ["OPENPNID_DEXPI2_XSD"]))
        self.assertTrue(xsd.validate(etree.parse(str(self.path))), xsd.error_log)


if __name__ == "__main__":
    unittest.main()
