from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from bambu_regions import CORE, MODEL, PROJECT, SETTINGS, RELATIONS, PRODUCTION, digest, edit_project


MODEL_XML = f'''<?xml version="1.0"?>
<model xmlns="{CORE}" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
 xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" unit="millimeter" requiredextensions="p">
 <metadata name="Application">BambuStudio-02.09.02.65</metadata>
 <resources><object id="3" type="model" p:UUID="parent">
 <components>
 <component objectid="1" p:path="/3D/Objects/object_1.model" p:UUID="terrain"
 transform="1 0 0 0 1 0 0 0 1 0 0 0"/>
 <component objectid="2" p:path="/3D/Objects/object_1.model" p:UUID="blue"
 transform="2 0 0 0 3 0 0 0 4 10 20 30"/>
 <component objectid="2" p:path="/3D/Objects/object_1.model" p:UUID="red"
 transform="1 0 0 0 1 0 0 0 1 50 60 70"/>
 <component objectid="4" p:path="/3D/Objects/object_1.model" p:UUID="backing"
 transform="1 0 0 0 1 0 0 0 1 0 0 -0.6"/>
 </components></object></resources>
 <build><item objectid="3" transform="1 0 0 0 1 0 0 0 1 100 100 0"/></build>
</model>'''

SETTINGS_XML = '''<config><object id="3">
 <metadata key="extruder" value="1"/>
 <part id="1" subtype="normal_part"><metadata key="extruder" value="2"/></part>
 <part id="2" subtype="modifier_part">
 <metadata key="name" value="Generic-Cube"/>
 <metadata key="extruder" value="3"/>
 <metadata key="matrix" value="4 0 0 31 0 9 0 82 0 0 16 153 0 0 0 1"/>
 <mesh_stat face_count="12"/>
 </part>
 <part id="2" subtype="modifier_part">
 <metadata key="name" value="Generic-Cube"/>
 <metadata key="extruder" value="1"/>
 <metadata key="matrix" value="1 0 0 50 0 1 0 60 0 0 1 70 0 0 0 1"/>
 </part>
 <part id="4" subtype="normal_part"><metadata key="extruder" value="4"/></part>
 </object><plate><metadata key="locked" value="false"/></plate></config>'''


class BambuRegionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source, self.output = self.root / "original.3mf", self.root / "edited.3mf"
        self.entries = {
            MODEL: MODEL_XML.encode(), SETTINGS: SETTINGS_XML.encode(),
            PROJECT: json.dumps({"filament_colour": ["#D6001C", "#FCE300", "#001489", "#000000"],
                                 "filament_type": ["PETG"] * 4}).encode(),
            "3D/Objects/object_1.model": b"Existing terrain, cube and backing mesh bytes",
            "Metadata/plate_1.gcode": b"Existing G-code must not be presented as refreshed",
            "Metadata/plate_1.png": b"Existing thumbnail",
            "[Content_Types].xml": b"Existing content types",
        }
        self.save()
        self.plan = {
            "schema_version": 1, "source_sha256": digest(self.source),
            "adjustable_color_regions": True, "source": "Synthetic explicit test decision only",
            "edits": [{"object_id": "3", "component_index": 1, "filament": 1,
                       "translation_mm": [5, 6, 7], "rotation_deg": [0, 0, 90]}],
        }

    def save(self):
        with zipfile.ZipFile(self.source, "w", compression=zipfile.ZIP_DEFLATED) as package:
            package.comment = b"Preserve project comment"
            for name, content in self.entries.items():
                package.writestr(name, content)

    def read(self):
        with zipfile.ZipFile(self.output) as package:
            return {name: package.read(name) for name in package.namelist()}

    def test_default_is_exact_copy_even_for_unsupported_project_structure(self):
        for content in (self.source.read_bytes(), b"Opaque unsupported original"):
            with self.subTest(content_length=len(content)):
                self.source.write_bytes(content)
                result = edit_project(self.source, self.output)
                self.assertEqual(result["status"], "preserved_project")
                self.assertEqual(self.output.read_bytes(), content)
                self.assertEqual(self.source.read_bytes(), content)
                self.output.unlink()

    def test_opt_in_moves_one_shared_cube_instance_and_edits_existing_filament(self):
        original = self.source.read_bytes()
        result = edit_project(self.source, self.output, plan=self.plan)
        self.assertEqual(result["status"], "edited_existing_modifiers")
        self.assertEqual(self.source.read_bytes(), original)
        entries = self.read()
        self.assertEqual(list(entries), list(self.entries))
        for name in set(entries) - {MODEL, SETTINGS}:
            self.assertEqual(entries[name], self.entries[name])
        model = ET.fromstring(entries[MODEL])
        original_model = ET.fromstring(self.entries[MODEL])
        ns = {"m": CORE}
        components = model.findall("m:resources/m:object/m:components/m:component", ns)
        originals = original_model.findall("m:resources/m:object/m:components/m:component", ns)
        self.assertEqual(len(components), 4)
        values = list(map(float, components[1].get("transform").split()))
        # Independently apply +90 degrees about the parent's origin, then translation.
        expected = [0, 2, 0, -3, 0, 0, 0, 0, 4, -15, 16, 37]
        for actual, wanted in zip(values, expected):
            self.assertAlmostEqual(actual, wanted)
        for index in (0, 2, 3):
            self.assertEqual(components[index].attrib, originals[index].attrib)
        self.assertEqual(components[1].get("objectid"), components[2].get("objectid"))
        self.assertEqual(model.find("m:build/m:item", ns).attrib,
                         original_model.find("m:build/m:item", ns).attrib)
        parts = ET.fromstring(entries[SETTINGS]).findall("object/part")
        old_parts = ET.fromstring(self.entries[SETTINGS]).findall("object/part")
        self.assertEqual(parts[1].find("metadata[@key='extruder']").get("value"), "1")
        matrix = list(map(float, parts[1].find("metadata[@key='matrix']").get("value").split()))
        for actual, wanted in zip(matrix, [0, -9, 0, -77, 4, 0, 0, 37, 0, 0, 16, 160, 0, 0, 0, 1]):
            self.assertAlmostEqual(actual, wanted)
        for index in (0, 2, 3):
            self.assertEqual(ET.tostring(parts[index]), ET.tostring(old_parts[index]))
        self.assertIn(b'xmlns:p=', entries[MODEL])
        self.assertIn(b'xmlns:BambuStudio=', entries[MODEL])

    def test_filament_only_edit_preserves_all_model_transforms_and_source_matrices(self):
        self.plan["edits"] = [{"object_id": "3", "component_index": 2, "filament": 3}]
        edit_project(self.source, self.output, plan=self.plan)
        entries = self.read()
        self.assertEqual(entries[MODEL], self.entries[MODEL])
        before = ET.fromstring(self.entries[SETTINGS])
        after = ET.fromstring(entries[SETTINGS])
        self.assertEqual([p.get("value") for p in before.findall(".//metadata[@key='matrix']")],
                         [p.get("value") for p in after.findall(".//metadata[@key='matrix']")])

    def test_invalid_plans_fail_before_publication_without_changing_original(self):
        mutations = [
            lambda p: p.update(adjustable_color_regions=False),
            lambda p: p.update(source_sha256="0" * 64),
            lambda p: p.update(schema_version=True),
            lambda p: p.update(source=" "),
            lambda p: p.update(edits=[]),
            lambda p: p.update(import_mesh=True),
            lambda p: p["edits"].append(deepcopy(p["edits"][0])),
            lambda p: p["edits"][0].update(component_index=0),
            lambda p: p["edits"][0].update(component_index=3),
            lambda p: p["edits"][0].update(component_index=True),
            lambda p: p["edits"][0].update(object_id="99"),
            lambda p: p["edits"][0].update(filament=5),
            lambda p: p["edits"][0].update(filament=True),
            lambda p: p["edits"][0].update(rotation_deg=[float("nan"), 0, 0]),
            lambda p: p["edits"][0].update(translation_mm=[10**400, 0, 0]),
            lambda p: p["edits"][0].pop("rotation_deg"),
            lambda p: p["edits"][0].update(scale=2),
        ]
        original = self.source.read_bytes()
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                plan = deepcopy(self.plan)
                mutation(plan)
                with self.assertRaises(ValueError):
                    edit_project(self.source, self.output, plan=plan)
                self.assertFalse(self.output.exists())
                self.assertEqual(self.source.read_bytes(), original)
                self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_unsupported_component_order_and_xml_fail_closed(self):
        for changed in (
                SETTINGS_XML.replace('<part id="2"', '<part id="99"', 1),
                SETTINGS_XML.replace('key="matrix"', 'key="other"', 1),
                '<!DOCTYPE config [<!ENTITY bad "x">]>' + SETTINGS_XML):
            with self.subTest(settings=changed[:60]):
                self.entries[SETTINGS] = changed.encode()
                self.save()
                self.plan["source_sha256"] = digest(self.source)
                with self.assertRaises(ValueError):
                    edit_project(self.source, self.output, plan=self.plan)
                self.assertFalse(self.output.exists())

    def test_standard_mesh_export_is_not_misrepresented_as_bambu_project(self):
        self.entries[MODEL] = MODEL_XML.replace("BambuStudio-02.09.02.65", "cadkit").encode()
        self.save()
        self.plan["source_sha256"] = digest(self.source)
        with self.assertRaisesRegex(ValueError, "Bambu production"):
            edit_project(self.source, self.output, plan=self.plan)
        self.assertFalse(self.output.exists())

    def test_invalid_project_settings_and_external_references_are_refused(self):
        mutations = [
            {PROJECT: b"[]"},
            {MODEL: MODEL_XML.replace("/3D/Objects/object_1.model", "https://example.org/model").encode()},
            {SETTINGS: ('<!DOCTYPE config [<!ENTITY bad "x">]>' + SETTINGS_XML).encode("utf-16")},
        ]
        for mutation in mutations:
            with self.subTest(mutation=list(mutation)):
                original = dict(self.entries)
                self.entries.update(mutation)
                self.save()
                self.plan["source_sha256"] = digest(self.source)
                with self.assertRaises(ValueError):
                    edit_project(self.source, self.output, plan=self.plan)
                self.assertFalse(self.output.exists())
                self.entries = original

    def test_existing_destination_and_duplicate_zip_members_are_refused(self):
        with self.assertRaises(ValueError):
            edit_project(self.source, self.source, plan=self.plan)
        with zipfile.ZipFile(self.source, "a") as package:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                package.writestr(SETTINGS, SETTINGS_XML)
        self.plan["source_sha256"] = digest(self.source)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            edit_project(self.source, self.output, plan=self.plan)
        self.assertFalse(self.output.exists())

    def creation_plan(self, *, without_modifiers=False):
        if without_modifiers:
            ET.register_namespace("", CORE)
            ET.register_namespace("p", PRODUCTION)
            model = ET.fromstring(self.entries[MODEL])
            components = model.find(f".//{{{CORE}}}components")
            for node in list(components)[1:3]:
                components.remove(node)
            settings = ET.fromstring(self.entries[SETTINGS])
            record = settings.find("object")
            for part in record.findall("part")[1:3]:
                record.remove(part)
            self.entries[MODEL] = ET.tostring(model)
            self.entries[SETTINGS] = ET.tostring(settings)
        self.entries[RELATIONS] = (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"'
            ' Target="/3D/Objects/object_1.model"/></Relationships>').encode()
        self.entries["[Content_Types].xml"] = (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="model"'
            ' ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>').encode()
        self.save()
        return {
            "schema_version": 1, "source_sha256": digest(self.source), "adjustable_color_regions": True,
            "source": "Synthetic explicit creation decision only",
            "regions": [
                {"object_id": "3", "name": "Red band", "size_mm": [20, 10, 4],
                 "translation_mm": [5, 6, 7], "rotation_deg": [0, 0, 90], "filament": 1},
                {"object_id": "3", "name": "Blue band", "size_mm": [10, 30, 4],
                 "translation_mm": [0, 20, 2], "rotation_deg": [0, 0, 0], "filament": 3},
            ]}

    def test_creates_new_editable_box_regions_without_any_existing_modifiers(self):
        plan = self.creation_plan(without_modifiers=True)
        self.assert_created_regions(plan)

    def test_creation_preserves_existing_modifiers_and_all_original_mesh_bytes(self):
        self.assert_created_regions(self.creation_plan())

    def test_creation_and_followup_edit_work_without_python311_file_digest(self):
        with patch.dict(hashlib.__dict__):
            hashlib.__dict__.pop("file_digest", None)
            plan = self.creation_plan()
            # Exercise multi-chunk hashing for both original files and preserved ZIP members.
            self.entries["Metadata/plate_1.gcode"] = b"preserved" * (256 * 1024)
            self.save()
            plan["source_sha256"] = digest(self.source)
            self.assertEqual(plan["source_sha256"], hashlib.sha256(self.source.read_bytes()).hexdigest())
            self.assert_created_regions(plan)

    def assert_created_regions(self, plan):
        original = self.source.read_bytes()
        result = edit_project(self.source, self.output, plan=plan)
        self.assertEqual(result["status"], "created_adjustable_regions")
        self.assertEqual(self.source.read_bytes(), original)
        entries = self.read()
        extra = set(entries) - set(self.entries)
        self.assertEqual(extra, {"3D/Objects/cadkit_regions_1.model"})
        for name in set(self.entries) - {MODEL, SETTINGS, RELATIONS}:
            self.assertEqual(entries[name], self.entries[name])
        ns = {"m": CORE}
        model = ET.fromstring(entries[MODEL])
        components = model.findall(".//m:component", ns)
        old_components = ET.fromstring(self.entries[MODEL]).findall(".//m:component", ns)
        for new, old in zip(components, old_components):
            self.assertEqual(new.attrib, old.attrib)
        self.assertEqual(model.find("m:build", ns)[0].attrib,
                         ET.fromstring(self.entries[MODEL]).find("m:build", ns)[0].attrib)
        created = components[len(old_components):]
        self.assertEqual(len(created), 2)
        self.assertEqual(created[0].get("objectid"), "5")
        self.assertEqual(created[1].get("objectid"), "5")
        self.assertNotEqual(created[0].get(f"{{{PRODUCTION}}}UUID"),
                            created[1].get(f"{{{PRODUCTION}}}UUID"))
        self.assertEqual(created[0].get(f"{{{PRODUCTION}}}path"),
                         "/3D/Objects/cadkit_regions_1.model")
        cube = ET.fromstring(entries["3D/Objects/cadkit_regions_1.model"])
        obj = cube.find("m:resources/m:object", ns)
        self.assertEqual(obj.attrib, {"id": "5", "type": "other"})
        points = [tuple(float(v.get(k)) for k in ("x", "y", "z"))
                  for v in obj.findall("m:mesh/m:vertices/m:vertex", ns)]
        faces = [tuple(int(v.get(k)) for k in ("v1", "v2", "v3"))
                 for v in obj.findall("m:mesh/m:triangles/m:triangle", ns)]
        self.assertEqual(len(set(points)), 8)
        self.assertEqual(len(faces), 12)
        edges = {}
        volume = 0
        for face in faces:
            a, b, c = [points[i] for i in face]
            volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) +
                       a[1] * (b[2] * c[0] - b[0] * c[2]) +
                       a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
            for x, y in zip(face, (face[1], face[2], face[0])):
                edges[x, y] = edges.get((x, y), 0) + 1
        self.assertAlmostEqual(volume, 1)
        self.assertTrue(all(count == 1 and edges.get((y, x)) == 1
                            for (x, y), count in edges.items()))
        values = list(map(float, created[0].get("transform").split()))
        expected = [0, 20, 0, -10, 0, 0, 0, 0, 4, 5, 6, 7]
        for actual, wanted in zip(values, expected):
            self.assertAlmostEqual(actual, wanted)
        placed = [[sum(p[c] * values[c * 3 + r] for c in range(3)) + values[9 + r]
                   for r in range(3)] for p in points]
        self.assertEqual([round(min(p[r] for p in placed), 8) for r in range(3)], [0, -4, 5])
        self.assertEqual([round(max(p[r] for p in placed), 8) for r in range(3)], [10, 16, 9])
        parts = ET.fromstring(entries[SETTINGS]).findall("object/part")
        old_parts = ET.fromstring(self.entries[SETTINGS]).findall("object/part")
        for new, old in zip(parts, old_parts):
            self.assertEqual(ET.tostring(new), ET.tostring(old))
        for part, region in zip(parts[len(old_parts):], plan["regions"]):
            self.assertEqual(part.attrib, {"id": "5", "subtype": "modifier_part"})
            self.assertEqual(part.find("metadata[@key='name']").get("value"), region["name"])
            self.assertEqual(part.find("metadata[@key='extruder']").get("value"), str(region["filament"]))
            self.assertEqual(part.find("mesh_stat").get("face_count"), "12")
        matrix = [float(v) for v in parts[len(old_parts)].find(
            "metadata[@key='matrix']").get("value").split()]
        expected_matrix = [0, -10, 0, 5, 20, 0, 0, 6, 0, 0, 4, 7, 0, 0, 0, 1]
        for actual, wanted in zip(matrix, expected_matrix):
            self.assertAlmostEqual(actual, wanted)
        relations = ET.fromstring(entries[RELATIONS])
        self.assertEqual(relations[-1].get("Target"), "/3D/Objects/cadkit_regions_1.model")
        # A generated modifier is selectable by its new component index on the next edit.
        followup = deepcopy(self.plan)
        followup["source_sha256"] = digest(self.output)
        followup["edits"] = [{"object_id": "3", "component_index": len(old_components), "filament": 2}]
        next_output = self.root / "reassigned.3mf"
        edit_project(self.output, next_output, plan=followup)
        with zipfile.ZipFile(next_output) as package:
            updated = ET.fromstring(package.read(SETTINGS)).findall("object/part")
            self.assertEqual(updated[len(old_parts)].find("metadata[@key='extruder']").get("value"), "2")

    def test_invalid_creation_fails_without_output_or_source_changes(self):
        plan = self.creation_plan()
        original = self.source.read_bytes()
        mutations = [
            lambda p: p.update(adjustable_color_regions=False),
            lambda p: p["regions"][0].update(object_id="99"),
            lambda p: p["regions"][0].update(name="Generic-Cube"),
            lambda p: p["regions"][1].update(name="Red band"),
            lambda p: p["regions"][0].update(size_mm=[0, 1, 1]),
            lambda p: p["regions"][0].update(size_mm=[-1, 1, 1]),
            lambda p: p["regions"][0].update(size_mm=[True, 1, 1]),
            lambda p: p["regions"][0].update(size_mm=[float("inf"), 1, 1]),
            lambda p: p["regions"][0].update(filament=0),
            lambda p: p["regions"][0].update(filament=5),
            lambda p: p["regions"][0].update(rotation_deg=[True, 0, 0]),
            lambda p: p["regions"][0].pop("translation_mm"),
            lambda p: p["regions"][0].update(shape="sphere"),
        ]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                changed = deepcopy(plan)
                mutation(changed)
                with self.assertRaises(ValueError):
                    edit_project(self.source, self.output, plan=changed)
                self.assertFalse(self.output.exists())
                self.assertEqual(self.source.read_bytes(), original)

    def test_repeat_creation_uses_new_resource_and_member_and_refuses_repeated_names(self):
        plan = self.creation_plan()
        edit_project(self.source, self.output, plan=plan)
        plan["source_sha256"] = digest(self.output)
        next_output = self.root / "next.3mf"
        with self.assertRaisesRegex(ValueError, "already exists"):
            edit_project(self.output, next_output, plan=plan)
        for region in plan["regions"]:
            region["name"] += " second"
        edit_project(self.output, next_output, plan=plan)
        with zipfile.ZipFile(next_output) as package:
            self.assertIn("3D/Objects/cadkit_regions_2.model", package.namelist())
            components = ET.fromstring(package.read(MODEL)).findall(f".//{{{CORE}}}component")
            self.assertEqual(components[-1].get("objectid"), "6")
            self.assertEqual(components[-3].get("objectid"), "5")

    def test_creation_registers_content_type_when_model_default_is_missing(self):
        plan = self.creation_plan()
        self.entries["[Content_Types].xml"] = (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>').encode()
        self.save()
        plan["source_sha256"] = digest(self.source)
        edit_project(self.source, self.output, plan=plan)
        types = ET.fromstring(self.read()["[Content_Types].xml"])
        self.assertEqual(types[0].get("PartName"), "/3D/Objects/cadkit_regions_1.model")

if __name__ == "__main__":
    unittest.main()
