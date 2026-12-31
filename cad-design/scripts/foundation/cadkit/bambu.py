"""Unsliced Bambu-format companions and opt-in project color modifiers."""

import argparse
from copy import copy, deepcopy
import hashlib
import io
import json
import math
from pathlib import Path
import re
import shutil
import tempfile
import uuid
import xml.etree.ElementTree as ET
import zipfile


CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
MODEL = "3D/3dmodel.model"
SETTINGS = "Metadata/model_settings.config"
PROJECT = "Metadata/project_settings.config"
RELATIONS = "3D/_rels/3dmodel.model.rels"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT = "http://schemas.openxmlformats.org/package/2006/content-types"
MODEL_REL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
MODEL_TYPE = "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"
PLAN_FIELDS = ("schema_version", "source_sha256", "adjustable_color_regions", "source")
LIMITS = ("New box modifiers or existing modifier edits in Bambu projects only; no mesh splitting, "
          "new filament profiles, CAD qualification, slicer validation or fabrication approval. "
          "Reopen as a project and re-slice; stored previews and G-code are not refreshed.")
PROJECT_LIMITS = (
    "Unsliced Bambu-format project companion, not slicer acceptance or fabrication approval. "
    "Generic PLA names/types/colors are replaceable filament placeholders, not compatible "
    "material presets. No printer, nozzle, bed, temperatures, process profile, supports, "
    "thumbnails or G-code are supplied. Select actual printer/process/filaments, inspect "
    "placements and regions, and slice in Bambu Studio before printing.")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stream_digest(stream):
    result = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        result.update(chunk)
    return result


def digest(path):
    with path.open("rb") as stream:
        return stream_digest(stream).hexdigest()


def fields(value, required, optional=()):
    require(isinstance(value, dict) and set(required) <= value.keys() and
            value.keys() <= set(required) | set(optional), "Missing or unsupported plan fields")


def numbers(values, count):
    require(isinstance(values, list) and len(values) == count, "Invalid transform length")
    try:
        valid = all(type(v) in (int, float) and math.isfinite(v) for v in values)
    except OverflowError as error:
        raise ValueError("Transform values must be finite numbers") from error
    require(valid, "Transform values must be finite numbers")
    return values


def multiply(left, right):
    result = [[sum(left[r][k] * right[k][c] for k in range(4))
               for c in range(4)] for r in range(4)]
    numbers([v for row in result for v in row], 16)
    return result


def motion(translation, rotation):
    x, y, z = (math.radians(v) for v in numbers(rotation, 3))
    cx, cy, cz, sx, sy, sz = math.cos(x), math.cos(y), math.cos(z), math.sin(x), math.sin(y), math.sin(z)
    tx, ty, tz = numbers(translation, 3)
    return [[cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx, tx],
            [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx, ty],
            [-sy, cy * sx, cy * cx, tz], [0, 0, 0, 1]]


def xml(raw):
    decoded = raw.decode("utf-8-sig")
    require("<!DOCTYPE" not in decoded.upper() and "<!ENTITY" not in decoded.upper(),
            "XML declarations with DTD/entities are unsupported")
    return ET.fromstring(raw)


def serialize(root, original):
    # Keep production prefixes used by requiredextensions, including unused declarations.
    namespaces = {}
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(original), events=("start-ns",)):
        require(prefix not in namespaces or namespaces[prefix] == uri,
                "Rebound XML namespace prefixes are unsupported")
        namespaces[prefix] = uri
    for prefix, uri in namespaces.items():
        ET.register_namespace(prefix, uri)
    used = {node.tag.split("}")[0][1:] for node in root.iter() if node.tag.startswith("{")}
    used.update(key.split("}")[0][1:] for node in root.iter()
                for key in node.attrib if key.startswith("{"))
    for prefix, uri in namespaces.items():
        if uri not in used:
            root.set("xmlns" + (":" + prefix if prefix else ""), uri)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def metadata(part, key):
    matches = [node for node in part.findall("metadata") if node.get("key") == key]
    require(len(matches) == 1 and matches[0].get("value") is not None,
            f"Expected exactly one modifier {key} value")
    return matches[0]


def parent_records(model, settings, object_id):
    require(isinstance(object_id, str) and object_id.isascii() and object_id.isdecimal(),
            "Invalid parent object ID")
    tag = lambda name: f"{{{CORE}}}{name}"
    parents = model.findall(f"{tag('resources')}/{tag('object')}[@id='{object_id}']")
    records = settings.findall(f"object[@id='{object_id}']")
    require(len(parents) == len(records) == 1, "Unknown or ambiguous parent object")
    containers = parents[0].findall(tag("components"))
    require(len(containers) == 1 and parents[0].get("type") == "model",
            "Parent must be a component assembly")
    components, parts = list(containers[0]), records[0].findall("part")
    require(len(components) == len(parts) and
            all(c.tag == tag("component") and c.get("objectid") == p.get("id")
                for c, p in zip(components, parts)), "Component/part ordering is unsupported or ambiguous")
    return containers[0], records[0]


def add_regions(package, model, settings, regions, colours):
    require(RELATIONS in package.namelist() and "[Content_Types].xml" in package.namelist(),
            "New regions require model relationships and content types")
    raw_relations = package.read(RELATIONS)
    relationships = xml(raw_relations)
    require(relationships.tag == f"{{{REL}}}Relationships", "Unsupported model relationships")
    raw_types = package.read("[Content_Types].xml")
    types = xml(raw_types)
    require(types.tag == f"{{{CONTENT}}}Types", "Unsupported content types")
    used_ids = [node.get(key) for node in model.iter() for key in ("id", "objectid")
                if node.get(key) is not None]
    require(all(value.isascii() and value.isdecimal() for value in used_ids),
            "Non-numeric model resource IDs are unsupported")
    resource_id = str(max(map(int, used_ids), default=0) + 1)
    index = 1
    while f"3D/Objects/cadkit_regions_{index}.model" in package.namelist():
        index += 1
    path = f"3D/Objects/cadkit_regions_{index}.model"
    cube_model = ET.Element(f"{{{CORE}}}model", unit="millimeter")
    resources = ET.SubElement(cube_model, f"{{{CORE}}}resources")
    obj = ET.SubElement(resources, f"{{{CORE}}}object", id=resource_id, type="other")
    mesh = ET.SubElement(obj, f"{{{CORE}}}mesh")
    vertices = ET.SubElement(mesh, f"{{{CORE}}}vertices")
    for point in ((-.5, -.5, -.5), (.5, -.5, -.5), (.5, .5, -.5), (-.5, .5, -.5),
                  (-.5, -.5, .5), (.5, -.5, .5), (.5, .5, .5), (-.5, .5, .5)):
        ET.SubElement(vertices, f"{{{CORE}}}vertex", **dict(zip(("x", "y", "z"), map(str, point))))
    triangles = ET.SubElement(mesh, f"{{{CORE}}}triangles")
    for face in ((0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
                 (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)):
        ET.SubElement(triangles, f"{{{CORE}}}triangle", **dict(zip(("v1", "v2", "v3"), map(str, face))))
    ET.SubElement(cube_model, f"{{{CORE}}}build")
    names = set()
    for region in regions:
        fields(region, ("object_id", "name", "size_mm", "translation_mm", "rotation_deg", "filament"))
        components, record = parent_records(model, settings, region["object_id"])
        require(any(p.get("subtype") == "normal_part" for p in record.findall("part")),
                "Color regions require a physical normal part")
        name = region["name"]
        require(isinstance(name, str) and name.strip() and (region["object_id"], name) not in names,
                "New region names must be nonempty and unique per parent")
        require(not any(node.get("value") == name for node in
                        record.findall("part/metadata[@key='name']")), "Region name already exists")
        names.add((region["object_id"], name))
        slot = region["filament"]
        require(type(slot) is int and 1 <= slot <= len(colours), "Unknown filament slot")
        sizes = numbers(region["size_mm"], 3)
        require(all(v > 0 for v in sizes), "Region sizes must be positive")
        transform = motion(region["translation_mm"], region["rotation_deg"])
        for r in range(3):
            for c in range(3):
                transform[r][c] *= sizes[c]
        numbers([v for row in transform for v in row], 16)
        ET.SubElement(components, f"{{{CORE}}}component", objectid=resource_id,
                      **{f"{{{PRODUCTION}}}path": "/" + path,
                         f"{{{PRODUCTION}}}UUID": str(uuid.uuid5(
                             uuid.NAMESPACE_URL, f"cadkit:{region['object_id']}:{path}:{name}")),
                         "transform": " ".join(format(transform[r][c], ".17g")
                                               for c in range(4) for r in range(3))})
        part = ET.SubElement(record, "part", id=resource_id, subtype="modifier_part")
        for key, value in (("name", name), ("extruder", str(slot)),
                           ("matrix", " ".join(format(v, ".17g") for row in transform for v in row))):
            ET.SubElement(part, "metadata", key=key, value=value)
        ET.SubElement(part, "mesh_stat", face_count="12", edges_fixed="0", degenerate_facets="0",
                      facets_removed="0", facets_reversed="0", backwards_edges="0")
    rel_id = "cadkit-regions-" + str(index)
    while any(node.get("Id") == rel_id for node in relationships):
        rel_id += "-new"
    ET.SubElement(relationships, f"{{{REL}}}Relationship", Id=rel_id, Type=MODEL_REL, Target="/" + path)
    changed = {path: serialize(cube_model, f'<model xmlns="{CORE}"/>'.encode()),
               RELATIONS: serialize(relationships, raw_relations)}
    defaults = [node for node in types if node.tag == f"{{{CONTENT}}}Default" and
                node.get("Extension") == "model"]
    require(len(defaults) <= 1 and (not defaults or defaults[0].get("ContentType") == MODEL_TYPE),
            "Conflicting model content type")
    if not defaults:
        ET.SubElement(types, f"{{{CONTENT}}}Override", PartName="/" + path, ContentType=MODEL_TYPE)
        changed["[Content_Types].xml"] = serialize(types, raw_types)
    return changed


def replacements(package, plan):
    fields(plan, PLAN_FIELDS, ("edits", "regions"))
    require(type(plan["schema_version"]) is int and plan["schema_version"] == 1,
            "Unsupported region plan version")
    require(plan["adjustable_color_regions"] is True, "Region edits require explicit opt-in")
    require(isinstance(plan["source"], str) and plan["source"].strip(),
            "Record the user's region-edit decision source")
    edits, regions = plan.get("edits", []), plan.get("regions", [])
    require(isinstance(edits, list) and isinstance(regions, list) and (edits or regions),
            "Declare at least one modifier edit or new region")
    raw_model, raw_settings = package.read(MODEL), package.read(SETTINGS)
    model, settings = xml(raw_model), xml(raw_settings)
    tag = lambda name: f"{{{CORE}}}{name}"
    applications = model.findall(f"{tag('metadata')}[@name='Application']")
    require(model.tag == tag("model") and model.get("unit") == "millimeter" and
            model.get("requiredextensions") == "p" and len(applications) == 1 and
            (applications[0].text or "").startswith("BambuStudio-") and settings.tag == "config",
            "Only millimetre Bambu production-component projects are supported")
    project = json.loads(package.read(PROJECT))
    require(isinstance(project, dict), "Expected Bambu project settings object")
    colours = project.get("filament_colour")
    require(isinstance(colours, list) and colours and all(isinstance(c, str) for c in colours),
            "Existing project filament slots are required")
    seen, moved = set(), False
    for edit in edits:
        fields(edit, ("object_id", "component_index"),
               ("filament", "translation_mm", "rotation_deg"))
        object_id, index = edit["object_id"], edit["component_index"]
        require(isinstance(object_id, str) and object_id.isascii() and object_id.isdecimal() and
                type(index) is int and index >= 0, "Invalid parent object or component index")
        require((object_id, index) not in seen, "Duplicate modifier instance edit")
        seen.add((object_id, index))
        require("filament" in edit or "translation_mm" in edit or "rotation_deg" in edit,
                "Empty modifier edit")
        container, record = parent_records(model, settings, object_id)
        components, parts = list(container), record.findall("part")
        require(index < len(parts), "Unknown component index")
        component, part = components[index], parts[index]
        require(part.get("subtype") == "modifier_part", "Only existing modifier parts may be edited")
        path = component.get(f"{{{PRODUCTION}}}path", "")
        require(path.startswith("/3D/Objects/") and "\\" not in path and
                ".." not in path.split("/") and path[1:] in package.namelist(),
                "Modifier must reference an existing internal production mesh")
        if "filament" in edit:
            slot = edit["filament"]
            require(type(slot) is int and 1 <= slot <= len(colours), "Unknown filament slot")
            metadata(part, "extruder").set("value", str(slot))
        if "translation_mm" in edit or "rotation_deg" in edit:
            require("translation_mm" in edit and "rotation_deg" in edit,
                    "Motion requires explicit translation and rotation")
            delta = motion(edit["translation_mm"], edit["rotation_deg"])
            values = numbers([float(v) for v in component.get("transform", "").split()], 12)
            transform = [[values[c * 3 + r] for c in range(4)] for r in range(3)] + [[0, 0, 0, 1]]
            matrix_node = metadata(part, "matrix")
            values = numbers([float(v) for v in matrix_node.get("value").split()], 16)
            matrix = [values[r * 4:r * 4 + 4] for r in range(4)]
            require(matrix[3] == [0, 0, 0, 1], "Non-affine source matrix is unsupported")
            transformed, source_matrix = multiply(delta, transform), multiply(delta, matrix)
            component.set("transform", " ".join(format(transformed[r][c], ".17g")
                                                for c in range(4) for r in range(3)))
            matrix_node.set("value", " ".join(format(v, ".17g") for row in source_matrix for v in row))
            moved = True
    changed = add_regions(package, model, settings, regions, colours) if regions else {}
    changed[SETTINGS] = serialize(settings, raw_settings)
    if moved or regions:
        changed[MODEL] = serialize(model, raw_model)
    return changed


def edit_project(source, output, *, plan=None):
    """None preserves the exact archive; a sourced plan opts in to modifier creation/edits."""
    source, output = Path(source).resolve(), Path(output).absolute()
    require(source.is_file() and source.suffix.lower() == ".3mf", "Choose an existing 3MF project")
    require(output.suffix.lower() == ".3mf" and not output.exists() and not output.is_symlink(),
            "Choose a new 3MF destination; originals are never overwritten")
    original_hash = digest(source)
    if plan is not None:
        fields(plan, PLAN_FIELDS, ("edits", "regions"))
        require(plan["source_sha256"] == original_hash, "Region plan source project is stale")
    with tempfile.TemporaryDirectory(prefix=".bambu-regions-", dir=output.parent) as temporary:
        staged = Path(temporary) / "project.3mf"
        if plan is None:
            shutil.copyfile(source, staged)
            require(digest(staged) == original_hash, "Default project copy changed")
        else:
            with zipfile.ZipFile(source) as incoming:
                entries = incoming.infolist()
                names = [entry.filename for entry in entries]
                require(len(names) == len(set(names)) and {MODEL, SETTINGS, PROJECT} <= set(names),
                        "Missing or duplicate project members")
                require(all(incoming.getinfo(name).file_size <= 16 * 1024 * 1024
                            for name in (MODEL, SETTINGS, PROJECT, RELATIONS, "[Content_Types].xml")
                            if name in names), "Project metadata exceeds supported size")
                changed = replacements(incoming, plan)
                with zipfile.ZipFile(staged, "x") as outgoing:
                    outgoing.comment = incoming.comment
                    for entry in entries:
                        with outgoing.open(copy(entry), "w") as target:
                            if entry.filename in changed:
                                target.write(changed[entry.filename])
                            else:
                                with incoming.open(entry) as stream:
                                    shutil.copyfileobj(stream, target)
                    additions = [name for name in changed if name not in names]
                    for name in additions:
                        outgoing.writestr(name, changed[name], compress_type=zipfile.ZIP_DEFLATED)
                with zipfile.ZipFile(staged) as checked:
                    require(checked.namelist() == names + additions and checked.comment == incoming.comment and
                            checked.testzip() is None, "Edited package inventory or CRC changed")
                    for entry in entries:
                        with checked.open(entry.filename) as stream:
                            actual = stream_digest(stream).digest()
                        if entry.filename in changed:
                            expected = hashlib.sha256(changed[entry.filename]).digest()
                        else:
                            with incoming.open(entry) as stream:
                                expected = stream_digest(stream).digest()
                        require(actual == expected, f"Unexpected package change: {entry.filename}")
                    for name in additions:
                        require(checked.read(name) == changed[name], f"New region member changed: {name}")
        require(digest(source) == original_hash, "Source project changed during editing")
        with output.open("xb") as target, staged.open("rb") as stream:
            shutil.copyfileobj(stream, target)
    status = ("preserved_project" if plan is None else
              "created_adjustable_regions" if plan.get("regions") else "edited_existing_modifiers")
    return {"status": status,
            "source_sha256": original_hash, "output_sha256": digest(output), "limits": LIMITS}


def validate_companion(settings, instance_ids):
    fields(settings, ("adjustable_color_regions", "source", "filament_colours", "instances", "regions"))
    require(settings["adjustable_color_regions"] is True, "Bambu project requires explicit opt-in")
    require(isinstance(settings["source"], str) and settings["source"].strip(),
            "Record the user's Bambu project decision source")
    colours = settings["filament_colours"]
    require(isinstance(colours, list) and colours and
            all(isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in colours),
            "Declare nonempty #RRGGBB generic filament slots")
    instances = settings["instances"]
    require(isinstance(instances, list) and instances, "Assign a filament to every physical instance")
    seen = set()
    for item in instances:
        fields(item, ("id", "filament"))
        name, slot = item["id"], item["filament"]
        require(isinstance(name, str) and name in instance_ids and name not in seen,
                "Filament assignments must have unique known physical instance IDs")
        require(type(slot) is int and 1 <= slot <= len(colours), "Unknown filament slot")
        seen.add(name)
    require(seen == set(instance_ids), "Filament assignments must cover every physical instance")
    regions = settings["regions"]
    require(isinstance(regions, list), "Declare a list of explicit box regions")
    names = set()
    for region in regions:
        fields(region, ("instance_id", "name", "size_mm", "translation_mm", "rotation_deg", "filament"))
        instance_id, name = region["instance_id"], region["name"]
        require(isinstance(instance_id, str) and instance_id in instance_ids, "Unknown region instance")
        require(isinstance(name, str) and name.strip() and
                all(ord(c) >= 32 and not 0xD800 <= ord(c) <= 0xDFFF for c in name) and
                (instance_id, name) not in names, "Region names must be nonempty and unique per instance")
        names.add((instance_id, name))
        require(all(v > 0 for v in numbers(region["size_mm"], 3)), "Region sizes must be positive")
        motion(region["translation_mm"], region["rotation_deg"])
        slot = region["filament"]
        require(type(slot) is int and 1 <= slot <= len(colours), "Unknown filament slot")
    return settings


def companion_entries(contract, standard):
    """Build only from the already checked standard package and its qualified contract."""
    settings = validate_companion(contract["plan"]["bambu_project"],
                                  {item["id"] for item in contract["instances"]})
    with zipfile.ZipFile(standard) as package:
        source_model = xml(package.read(MODEL))
    tag = lambda name: f"{{{CORE}}}{name}"
    model = ET.Element(tag("model"), unit="millimeter", requiredextensions="p")
    # The native importer only loads project settings on this format-compatibility marker.
    ET.SubElement(model, tag("metadata"), name="Application").text = "BambuStudio-02.09.02.65"
    ET.SubElement(model, tag("metadata"), name="BambuStudio:3mfVersion").text = "1"
    ET.SubElement(model, tag("metadata"), name="cadkit:Generator").text = "cadkit.manufacturing"
    ET.SubElement(model, tag("metadata"), name="Description").text = PROJECT_LIMITS
    resources, build = ET.SubElement(model, tag("resources")), ET.SubElement(model, tag("build"))
    physical_model = ET.Element(tag("model"), unit="millimeter")
    physical_resources = deepcopy(source_model.find(tag("resources")))
    physical_model.append(physical_resources)
    ET.SubElement(physical_model, tag("build"))
    physical_path = "3D/Objects/cadkit_parts.model"
    config = ET.Element("config")
    plate = ET.Element("plate")
    for key, value in (("plater_id", "1"), ("plater_name", "Unconfigured CAD companion"),
                       ("locked", "false")):
        ET.SubElement(plate, "metadata", key=key, value=value)
    assignments = {item["id"]: item["filament"] for item in settings["instances"]}
    sources = {item["source"]["id"]: item for item in contract["parts"]}
    instance_parts = {item["id"]: sources[item["part_id"]]["source"] for item in contract["instances"]}
    parent_ids = {}
    identity = "1 0 0 0 1 0 0 0 1 0 0 0"
    first_id = max(item["resource_id"] for item in contract["parts"]) + 1
    for index, (instance, item) in enumerate(zip(contract["instances"], source_model.find(tag("build")))):
        parent_id, resource_id = str(first_id + index), str(instance["resource_id"])
        parent_ids[instance["id"]] = parent_id
        parent = ET.SubElement(resources, tag("object"), id=parent_id, type="model",
                               **{f"{{{PRODUCTION}}}UUID": str(uuid.uuid5(
                                   uuid.NAMESPACE_URL, contract["plan_sha256"] + ":" + instance["id"]))})
        components = ET.SubElement(parent, tag("components"))
        ET.SubElement(components, tag("component"), objectid=resource_id, transform=identity,
                      **{f"{{{PRODUCTION}}}path": "/" + physical_path,
                         f"{{{PRODUCTION}}}UUID": str(uuid.uuid5(
                             uuid.NAMESPACE_URL, contract["plan_sha256"] + ":part:" + instance["id"]))})
        ET.SubElement(build, tag("item"), objectid=parent_id, transform=item.get("transform"),
                      partnumber=instance["id"])
        record = ET.SubElement(config, "object", id=parent_id)
        for key, value in (("name", instance["id"]), ("extruder", str(assignments[instance["id"]]))):
            ET.SubElement(record, "metadata", key=key, value=value)
        part = ET.SubElement(record, "part", id=resource_id, subtype="normal_part")
        for key, value in (("name", sources[instance["part_id"]]["source"]["name"]),
                           ("extruder", str(assignments[instance["id"]])),
                           ("matrix", "1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1")):
            ET.SubElement(part, "metadata", key=key, value=value)
        mesh = physical_resources.find(f"{tag('object')}[@id='{resource_id}']/{tag('mesh')}")
        ET.SubElement(part, "mesh_stat", face_count=str(len(mesh.find(tag("triangles")))),
                      edges_fixed="0", degenerate_facets="0", facets_removed="0",
                      facets_reversed="0", backwards_edges="0")
        plate_instance = ET.SubElement(plate, "model_instance")
        for key, value in (("object_id", parent_id), ("instance_id", "0"), ("identify_id", str(index + 1))):
            ET.SubElement(plate_instance, "metadata", key=key, value=value)
    config.append(plate)
    relationships = ET.Element(f"{{{REL}}}Relationships")
    ET.SubElement(relationships, f"{{{REL}}}Relationship", Id="parts",
                  Type=MODEL_REL, Target="/" + physical_path)
    root_relationships = ET.Element(f"{{{REL}}}Relationships")
    ET.SubElement(root_relationships, f"{{{REL}}}Relationship", Id="model",
                  Type=MODEL_REL, Target="/3D/3dmodel.model")
    ET.SubElement(root_relationships, f"{{{REL}}}Relationship", Id="delivery",
                  Type="urn:cadkit:relationships:manufacturing", Target="/Metadata/delivery.json")
    types = ET.Element(f"{{{CONTENT}}}Types")
    for extension, content_type in (("rels", "application/vnd.openxmlformats-package.relationships+xml"),
                                    ("model", MODEL_TYPE), ("config", "application/octet-stream"),
                                    ("json", "application/json")):
        ET.SubElement(types, f"{{{CONTENT}}}Default", Extension=extension, ContentType=content_type)
    project_settings = {
        "name": "project_settings",
        "filament_colour": settings["filament_colours"],
        "filament_type": ["PLA"] * len(settings["filament_colours"]),
        "filament_vendor": ["Generic"] * len(settings["filament_colours"]),
        "filament_settings_id": ["Generic PLA"] * len(settings["filament_colours"]),
    }
    encoded = lambda value: json.dumps(value, indent=2, allow_nan=False).encode()
    core_namespace = f'<model xmlns="{CORE}" xmlns:p="{PRODUCTION}"/>'.encode()
    entries = {
        "[Content_Types].xml": serialize(types, f'<Types xmlns="{CONTENT}"/>'.encode()),
        "_rels/.rels": serialize(root_relationships, f'<Relationships xmlns="{REL}"/>'.encode()),
        MODEL: serialize(model, core_namespace),
        physical_path: serialize(physical_model, f'<model xmlns="{CORE}"/>'.encode()),
        RELATIONS: serialize(relationships, f'<Relationships xmlns="{REL}"/>'.encode()),
        SETTINGS: ET.tostring(config, encoding="utf-8", xml_declaration=True),
        PROJECT: encoded(project_settings),
        "Metadata/delivery.json": encoded(contract),
        "Metadata/bambu.json": encoded({
            "schema_version": 1, "generator": "cadkit.manufacturing",
            "format_application_marker": "BambuStudio-02.09.02.65",
            "source_print_sha256": digest(Path(standard)), "placeholder_filaments": True,
            "instance_object_ids": parent_ids, "limits": PROJECT_LIMITS}),
    }
    regions = []
    for region in settings["regions"]:
        require(region["name"] != instance_parts[region["instance_id"]]["name"],
                "Region name must differ from the physical part name")
        regions.append({"object_id": parent_ids[region["instance_id"]],
                        **{key: value for key, value in region.items() if key != "instance_id"}})
    if regions:
        seed = io.BytesIO()
        with zipfile.ZipFile(seed, "w", compression=zipfile.ZIP_DEFLATED) as package:
            for name, content in entries.items():
                package.writestr(name, content)
        with zipfile.ZipFile(seed) as package:
            entries.update(add_regions(package, model, config, regions, settings["filament_colours"]))
        entries[MODEL] = serialize(model, core_namespace)
        entries[SETTINGS] = ET.tostring(config, encoding="utf-8", xml_declaration=True)
    return entries


def write_companion(path, contract, standard):
    entries = companion_entries(contract, standard)
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as package:
        for name, content in entries.items():
            package.writestr(name, content)


def check_companion(path, contract, standard):
    expected = companion_entries(contract, standard)
    with zipfile.ZipFile(path) as package:
        require(package.namelist() == list(expected) and package.testzip() is None,
                "Bambu companion member inventory or CRC changed")
        for name, content in expected.items():
            require(package.read(name) == content, f"Bambu companion changed: {name}")
    return {"physical_instances_checked": len(contract["instances"]),
            "regions_checked": len(contract["plan"]["bambu_project"]["regions"]),
            "filament_slots_checked": len(contract["plan"]["bambu_project"]["filament_colours"]),
            "slicer_acceptance": "not_run"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--plan", type=Path, help="Explicit sourced opt-in; omit to preserve the project")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_bytes()) if args.plan else None
        print(json.dumps(edit_project(args.input, args.output, plan=plan)))
    except (OSError, ValueError, KeyError, ET.ParseError, zipfile.BadZipFile) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
