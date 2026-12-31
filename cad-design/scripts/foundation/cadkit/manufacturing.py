"""Explicit print poses and checked 3MF delivery, not fabrication qualification."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import trimesh

from .assembly import Placement, stage_directory
from .bambu import PROJECT_LIMITS, check_companion, validate_companion, write_companion
from .drawing import fields
from .incremental import qualified_baseline, source_binding, writer
from .revision import make_snapshot, sha256, text
from .validation import check_glb_geometry, mesh_solid, require


CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT = "http://schemas.openxmlformats.org/package/2006/content-types"
MODEL_REL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
MODEL_TYPE = "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"
METADATA_REL = "urn:cadkit:relationships:manufacturing"
MEMBERS = {"[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model", "Metadata/delivery.json"}
LIMITS = ("Mesh delivery only, not fabrication approval. Print poses are explicitly supplied, "
          "not optimized or inferred from assembly placements. No geometry alteration, nesting, "
          "bed/support/collision checks, material/process settings or slicer integration. "
          "Finish metadata is retained as provenance, not printable material assignments.")


def validate_plan(plan, identity, manifest_hash, instance_ids):
    fields(plan, ("schema_version", "revision", "source_manifest_sha256", "units", "instances"),
           ("bambu_project",))
    require(type(plan["schema_version"]) is int and plan["schema_version"] == 1,
            "Unsupported manufacturing plan version")
    require(plan["revision"] == identity and plan["source_manifest_sha256"] == manifest_hash,
            "Manufacturing plan source revision or manifest is stale")
    require(plan["units"] == "mm", "Manufacturing plan units must be mm")
    require(isinstance(plan["instances"], list) and plan["instances"],
            "Declare an explicit print pose for every physical instance")
    poses = {}
    for item in plan["instances"]:
        fields(item, ("id", "translation_mm", "rotation_deg", "source"))
        name = item["id"]
        require(isinstance(name, str) and name in instance_ids and name not in poses,
                "Print poses must have unique known physical instance IDs")
        text(item["source"], "Print pose decision source")
        for key in ("translation_mm", "rotation_deg"):
            values = item[key]
            message = f"{name}: {key} requires three finite numbers"
            require(isinstance(values, list) and len(values) == 3, message)
            try:
                finite = all(type(v) in (int, float) and math.isfinite(v) for v in values)
            except OverflowError as error:
                raise ValueError(message) from error
            require(finite, message)
        poses[name] = Placement(tuple(item["translation_mm"]), tuple(item["rotation_deg"])).matrix()
    require(set(poses) == set(instance_ids), "Print poses must cover every physical instance exactly once")
    if "bambu_project" in plan:
        validate_companion(plan["bambu_project"], instance_ids)
    return poses


def checked_inputs(project, geometry, raw_plan):
    for path in Path(__file__).parent.glob("*.py"):
        require(sha256(path) == sha256(project / "cadkit" / path.name),
                "Manufacturing delivery must execute the exact qualified project runtime")
    snapshot = make_snapshot(json.loads((project / "design_brief.json").read_bytes()))
    require(snapshot is not None, "Manufacturing delivery requires a tracked design")
    approval = snapshot["brief"]["revision"]["user_approval"]
    require(approval is not None and approval["revision_id"] == snapshot["identity"]["id"],
            "Manufacturing delivery requires recorded approval of the current design revision")
    binding = source_binding(project)
    qualified_baseline(snapshot, geometry, binding, require_same_source=True)
    manifest_hash = sha256(geometry / "manifest.json")
    manifest = json.loads((geometry / "manifest.json").read_bytes())
    plan = json.loads(raw_plan)
    poses = validate_plan(plan, snapshot["identity"], manifest_hash,
                          {item["id"] for item in manifest["instances"]})
    used = {item["part_id"] for item in manifest["instances"]}
    parts = [part for part in manifest["parts"] if part["id"] in used]
    meshes = {}
    for part in parts:
        mesh = trimesh.load_mesh(geometry / part["stl"])
        require(np.isfinite(mesh.vertices).all() and np.all(mesh.area_faces > 0) and
                mesh.is_watertight and mesh.is_volume,
                f"{part['id']}: invalid source physical mesh")
        # Enclosed voids have negative-volume shells, not extra manufactured pieces.
        require(sum(component.volume() > 0 for component in mesh_solid(mesh).decompose()) == 1,
                f"{part['id']}: a physical part must be one connected solid")
        meshes[part["id"]] = mesh
    resources = {part["id"]: index for index, part in enumerate(parts, 1)}
    contract = {
        "schema_version": 1, "revision": snapshot["identity"], "units": "mm", "approval": approval,
        "source_binding": binding,
        "geometry_sha256": {name: sha256(geometry / name) for name in
                            ("manifest.json", "validation.json", "incremental-state.json")},
        "plan_sha256": hashlib.sha256(raw_plan).hexdigest(), "plan": plan,
        "parts": [{"resource_id": resources[part["id"]], "source": part} for part in parts],
        "instances": [{"id": item["id"], "part_id": item["part_id"],
                       "resource_id": resources[item["part_id"]], "build_index": index,
                       "assembly_transform_mm": item["transform_mm"],
                       "print_transform_mm": poses[item["id"]].tolist()}
                      for index, item in enumerate(manifest["instances"])],
        "source_validation_status": json.loads((geometry / "validation.json").read_bytes())["status"],
        "limits": LIMITS,
    }
    return contract, meshes


def xml_bytes(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def write_package(path, contract, meshes):
    model = ET.Element("model", xmlns=CORE, unit="millimeter")
    resources = ET.SubElement(model, "resources")
    for part in contract["parts"]:
        source = part["source"]
        obj = ET.SubElement(resources, "object", id=str(part["resource_id"]), type="model",
                            name=source["name"], partnumber=source["id"])
        mesh = meshes[source["id"]]
        geometry = ET.SubElement(obj, "mesh")
        vertices = ET.SubElement(geometry, "vertices")
        for vertex in mesh.vertices:
            ET.SubElement(vertices, "vertex", **dict(zip(("x", "y", "z"),
                                                       (format(v, ".17g") for v in vertex))))
        triangles = ET.SubElement(geometry, "triangles")
        for face in mesh.faces:
            ET.SubElement(triangles, "triangle", **dict(zip(("v1", "v2", "v3"), map(str, face))))
    build = ET.SubElement(model, "build")
    for item in contract["instances"]:
        # 3MF uses row vectors and a serialized 4x3 matrix, unlike Placement's 4x4.
        transform = np.asarray(item["print_transform_mm"])[:3].T.ravel()
        ET.SubElement(build, "item", objectid=str(item["resource_id"]), partnumber=item["id"],
                      transform=" ".join(format(v, ".17g") for v in transform))
    relationships = ET.Element("Relationships", xmlns=REL)
    ET.SubElement(relationships, "Relationship", Id="model", Type=MODEL_REL, Target="/3D/3dmodel.model")
    ET.SubElement(relationships, "Relationship", Id="delivery", Type=METADATA_REL,
                  Target="/Metadata/delivery.json")
    types = ET.Element("Types", xmlns=CONTENT)
    ET.SubElement(types, "Default", Extension="rels",
                  ContentType="application/vnd.openxmlformats-package.relationships+xml")
    ET.SubElement(types, "Default", Extension="json", ContentType="application/json")
    ET.SubElement(types, "Override", PartName="/3D/3dmodel.model", ContentType=MODEL_TYPE)
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", xml_bytes(types))
        package.writestr("_rels/.rels", xml_bytes(relationships))
        package.writestr("3D/3dmodel.model", xml_bytes(model))
        package.writestr("Metadata/delivery.json", json.dumps(contract, indent=2, allow_nan=False))


def check_package(path, contract, meshes):
    """Read the actual ZIP/XML, checking physical geometry and instance transforms."""
    with zipfile.ZipFile(path) as package:
        require(len(package.namelist()) == len(MEMBERS) and set(package.namelist()) == MEMBERS,
                "3MF package has missing, duplicate or unlisted members")
        require(package.testzip() is None, "3MF package CRC failure")
        require(json.loads(package.read("Metadata/delivery.json")) == contract,
                "3MF delivery identity or provenance changed")
        relationships = ET.fromstring(package.read("_rels/.rels"))
        require(relationships.tag == f"{{{REL}}}Relationships" and
                [item.tag for item in relationships] == [f"{{{REL}}}Relationship"] * 2 and
                [item.attrib for item in relationships] == [
                    {"Id": "model", "Type": MODEL_REL, "Target": "/3D/3dmodel.model"},
                    {"Id": "delivery", "Type": METADATA_REL, "Target": "/Metadata/delivery.json"}],
                "3MF package relationships changed")
        types = ET.fromstring(package.read("[Content_Types].xml"))
        require(types.tag == f"{{{CONTENT}}}Types" and
                [item.tag for item in types] ==
                [f"{{{CONTENT}}}Default", f"{{{CONTENT}}}Default", f"{{{CONTENT}}}Override"] and
                [item.attrib for item in types] == [
                    {"Extension": "rels",
                     "ContentType": "application/vnd.openxmlformats-package.relationships+xml"},
                    {"Extension": "json", "ContentType": "application/json"},
                    {"PartName": "/3D/3dmodel.model", "ContentType": MODEL_TYPE}],
                "3MF package content types changed")
        model = ET.fromstring(package.read("3D/3dmodel.model"))
    tag = lambda name: f"{{{CORE}}}{name}"
    require(model.tag == tag("model") and model.attrib == {"unit": "millimeter"} and
            [item.tag for item in model] == [tag("resources"), tag("build")],
            "3MF model units or structure changed")
    resources, build = model
    require(len(resources) == len(contract["parts"]), "3MF physical part count changed")
    reloaded, differences = {}, []
    for obj, record in zip(resources, contract["parts"]):
        source, resource = record["source"], record["resource_id"]
        name = source["id"]
        require(obj.tag == tag("object") and obj.attrib ==
                {"id": str(resource), "type": "model", "name": source["name"], "partnumber": name} and
                [item.tag for item in obj] == [tag("mesh")],
                "3MF physical part identity or mesh structure changed")
        geometry = obj[0]
        require([item.tag for item in geometry] == [tag("vertices"), tag("triangles")],
                "3MF mesh structure changed")
        vertices, triangles = geometry
        require(all(v.tag == tag("vertex") and set(v.attrib) == {"x", "y", "z"} for v in vertices) and
                all(t.tag == tag("triangle") and set(t.attrib) == {"v1", "v2", "v3"} for t in triangles),
                "3MF vertex or triangle records changed")
        points = np.array([[float(v.attrib[k]) for k in ("x", "y", "z")] for v in vertices])
        faces = np.array([[int(t.attrib[k]) for k in ("v1", "v2", "v3")] for t in triangles])
        require(points.shape == meshes[name].vertices.shape and faces.shape == meshes[name].faces.shape and
                np.isfinite(points).all() and (faces >= 0).all() and (faces < len(points)).all(),
                "3MF mesh counts, coordinates or triangle indices changed")
        mesh = trimesh.Trimesh(vertices=points, faces=faces, process=False)
        differences.append(check_glb_geometry(mesh, meshes[name], f"3MF {name}"))
        reloaded[resource] = mesh
    require(len(build) == len(contract["instances"]), "3MF physical instance count changed")
    for item, record in zip(build, contract["instances"]):
        require(item.tag == tag("item") and set(item.attrib) == {"objectid", "partnumber", "transform"} and
                item.attrib["objectid"] == str(record["resource_id"]) and
                item.attrib["partnumber"] == record["id"],
                "3MF physical instance reference changed")
        values = np.array([float(v) for v in item.attrib["transform"].split()])
        require(values.shape == (12,) and np.isfinite(values).all(), "3MF print transform is invalid")
        transform = np.eye(4)
        transform[:3] = values.reshape(4, 3).T
        require(np.array_equal(transform, record["print_transform_mm"]), "3MF print transform changed")
        delivered = reloaded[record["resource_id"]].copy()
        delivered.apply_transform(transform)
        require(np.isfinite(delivered.vertices).all(), "3MF delivered coordinates are nonfinite")
        delivered.apply_transform(np.linalg.inv(transform))
        differences.append(check_glb_geometry(delivered, meshes[record["part_id"]],
                                              f"3MF {record['id']} print pose"))
    return {"parts_checked": len(resources), "instances_checked": len(build),
            "max_solid_difference_mm3": max(differences)}


def paths(project, plan_path, output, geometry):
    project, plan_path, output = (Path(p).resolve() for p in (project, plan_path, output))
    geometry = (Path(geometry) if geometry else project / "output").resolve()
    require(not output.is_relative_to(geometry), "Manufacturing destination must be outside source exports")
    return project, plan_path, output, geometry


def generate(project, plan_path, output, *, geometry=None):
    require(not Path(output).is_symlink(), "Choose a new manufacturing destination, not a link")
    project, plan_path, output, geometry = paths(project, plan_path, output, geometry)
    require(not output.exists(), "Choose a new manufacturing destination")
    with writer(project):
        raw = plan_path.read_bytes()
        contract, meshes = checked_inputs(project, geometry, raw)
        output.parent.mkdir(parents=True, exist_ok=True)
        with stage_directory(output.parent, ".cad-manufacturing-") as stage:
            package = stage / "print.3mf"
            write_package(package, contract, meshes)
            checks = check_package(package, contract, meshes)
            files = {"print.3mf": sha256(package)}
            companion_checks = {}
            if "bambu_project" in contract["plan"]:
                companion = stage / "bambu-project.3mf"
                write_companion(companion, contract, package)
                companion_checks["bambu_checks"] = check_companion(companion, contract, package)
                files["bambu-project.3mf"] = sha256(companion)
            current, _ = checked_inputs(project, geometry, plan_path.read_bytes())
            require(current == contract, "Manufacturing source changed during publication")
            report = {"schema_version": 1, "contract": contract, "checks": checks,
                      "files_sha256": files, **companion_checks}
            (stage / "delivery-state.json").write_text(json.dumps(report, indent=2, allow_nan=False),
                                                       encoding="utf-8")
            output.mkdir()
            for path in stage.iterdir():
                shutil.move(str(path), str(output / path.name))
    return output


def verify(project, plan_path, output, *, geometry=None):
    project, plan_path, output, geometry = paths(project, plan_path, output, geometry)
    with writer(project):
        raw = plan_path.read_bytes()
        contract, meshes = checked_inputs(project, geometry, raw)
        report = json.loads((output / "delivery-state.json").read_bytes())
        require(report.get("schema_version") == 1 and report.get("contract") == contract,
                "Manufacturing delivery receipt is stale")
        files = {"print.3mf": sha256(output / "print.3mf")}
        if "bambu_project" in contract["plan"]:
            files["bambu-project.3mf"] = sha256(output / "bambu-project.3mf")
        require({p.name for p in output.iterdir()} == set(files) | {"delivery-state.json"} and
                all(p.is_file() for p in output.iterdir()) and
                report.get("files_sha256") == files,
                "Manufacturing deliverables changed, missing or unlisted")
        checks = check_package(output / "print.3mf", contract, meshes)
        require(report.get("checks") == checks, "Manufacturing package checks changed")
        companion_checks = {}
        if "bambu_project" in contract["plan"]:
            companion_checks = {"bambu_checks": check_companion(
                output / "bambu-project.3mf", contract, output / "print.3mf"),
                "bambu_limits": PROJECT_LIMITS}
            require(report.get("bambu_checks") == companion_checks["bambu_checks"],
                    "Bambu companion checks changed")
        else:
            require("bambu_checks" not in report, "Unexpected Bambu companion checks")
        current, _ = checked_inputs(project, geometry, plan_path.read_bytes())
        require(current == contract, "Manufacturing source changed during verification")
    return {"status": "verified_mesh_delivery", "revision": contract["revision"],
            "checks": checks, "source_validation_status": contract["source_validation_status"],
            "limits": LIMITS, **companion_checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--geometry", type=Path)
    destinations = parser.add_mutually_exclusive_group(required=True)
    destinations.add_argument("--output", type=Path)
    destinations.add_argument("--verify", type=Path)
    args = parser.parse_args()
    try:
        if args.verify:
            result = verify(args.project, args.plan, args.verify, geometry=args.geometry)
        else:
            result = {"status": "published_mesh_delivery",
                      "output": str(generate(args.project, args.plan, args.output, geometry=args.geometry)),
                      "limits": LIMITS}
            if "bambu_project" in json.loads(args.plan.read_bytes()):
                result["bambu_limits"] = PROJECT_LIMITS
        print(json.dumps(result))
    except (OSError, ValueError, KeyError, ImportError, ET.ParseError, zipfile.BadZipFile) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
