"""Primitive helpers in millimetres, with explicit input checks."""

import math
from numbers import Real

import manifold3d as m
import numpy as np


def positive(value, name):
    if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return value


def _positive_real(value, name):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite positive real number")
    try:
        value = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} cannot be represented as a finite dimension") from error
    return positive(value, name)


def box(width, depth, height):
    """Local origin at the lower corner; X width, Y depth, Z height."""
    for name, value in (("width", width), ("depth", depth), ("height", height)):
        positive(value, name)
    return m.Manifold.cube((width, depth, height))


def cylinder(radius, height, segments=96):
    """Local Z-axis cylinder, centered in X/Y with its base at Z=0."""
    positive(radius, "radius")
    positive(height, "height")
    if type(segments) is not int or segments < 3:
        raise ValueError("segments must be an integer of at least 3")
    return m.Manifold.cylinder(height, radius, circular_segments=segments)


def rectangular_grid_positions(columns, rows, *, pitch_x, pitch_y):
    """Provisional centered rectangular XY layout in mm, not a solid.

    Pitches measure center-to-center spacing, not gaps between feature edges.
    Return immutable XY pairs, increasing X within each increasing-Y row.
    Counts must be integers >=1; both positive pitches remain explicit for a
    single row/column. Placement, feature shape and retained stock are separate.
    """
    for name, count in (("columns", columns), ("rows", rows)):
        if type(count) is not int or count < 1:
            raise ValueError(f"{name} must be an integer of at least 1")
    pitch_x, pitch_y = (_positive_real(value, name) for name, value in
                         (("pitch_x", pitch_x), ("pitch_y", pitch_y)))
    try:
        span_x, span_y = (columns - 1) * pitch_x, (rows - 1) * pitch_y
    except OverflowError as error:
        raise ValueError("Grid spans cannot be represented as finite dimensions") from error
    if not all(math.isfinite(value) for value in (span_x, span_y)):
        raise ValueError("Grid spans overflow at floating-point precision")
    if (columns > 1 and span_x / 2 <= 0) or (rows > 1 and span_y / 2 <= 0):
        raise ValueError("Grid spans collapse at floating-point precision")
    points = tuple((column * pitch_x - span_x / 2, row * pitch_y - span_y / 2)
                   for row in range(rows) for column in range(columns))
    if len(set(points)) != columns * rows:
        raise ValueError("Grid positions coincide at floating-point precision")
    return points


def bolt_circle_positions(diameter, count, *, start_angle_deg=0.0):
    """Provisional full-circle XY layout in mm, centered at (0, 0).

    Diameter passes through hole centers, not hole edges. Return immutable XY
    pairs in counterclockwise order viewed from +Z, starting from +X plus the
    explicit angle. No duplicate endpoint, hole sizing, feature rotation,
    clearance, surrounding stock or hardware standard is supplied.
    """
    diameter = _positive_real(diameter, "diameter")
    if type(count) is not int or count < 2:
        raise ValueError("count must be an integer of at least 2")
    if isinstance(start_angle_deg, bool) or not isinstance(start_angle_deg, Real):
        raise ValueError("start_angle_deg must be a finite real number")
    try:
        start_angle_deg = float(start_angle_deg)
    except OverflowError as error:
        raise ValueError("start_angle_deg cannot be represented as a finite angle") from error
    if not math.isfinite(start_angle_deg):
        raise ValueError("start_angle_deg must be a finite real number")
    radius = diameter / 2
    if radius <= 0:
        raise ValueError("Bolt circle radius collapses at floating-point precision")
    start = math.radians(start_angle_deg % 360)
    points = tuple((radius * math.cos(start + math.tau * (index / count)),
                    radius * math.sin(start + math.tau * (index / count))) for index in range(count))
    if len(set(points)) != count:
        raise ValueError("Bolt circle positions coincide at floating-point precision")
    return points


def blind_bore_tool(diameter, *, stock_thickness, bore_depth, overrun=1.0, segments=96):
    """Provisional flat-bottom top-face cutter, mm; axis X=Y=0.

    Stock is Z=0..stock_thickness; floor is stock_thickness minus bore_depth.
    Only the top is overrun. Diameter spans registered cylinder vertices, not
    flats. No drill-point shape, tap, hardware fit or placement is inferred.
    """
    diameter, stock_thickness, bore_depth, overrun = (
        _positive_real(value, name) for name, value in (
            ("diameter", diameter), ("stock_thickness", stock_thickness),
            ("bore_depth", bore_depth), ("overrun", overrun)))
    if bore_depth >= stock_thickness:
        raise ValueError("bore_depth must be less than stock_thickness")
    radius, floor = diameter / 2, stock_thickness - bore_depth
    top, cut_height = stock_thickness + overrun, bore_depth + overrun
    if (radius <= 0 or not all(math.isfinite(value) for value in (top, cut_height))
            or not 0 < floor < stock_thickness < top
            or not cut_height > max(bore_depth, overrun)
            or not math.isfinite(floor + cut_height) or not floor + cut_height > stock_thickness):
        raise ValueError("Blind bore dimensions collapse or overflow at floating-point precision")
    tool = cylinder(radius, cut_height, segments).translate((0, 0, floor))
    if tool.status() != m.Error.NoError or not math.isfinite(tool.volume()) or tool.volume() <= 0:
        raise ValueError(f"Blind bore cutter is invalid, empty or nonfinite: {tool.status()}")
    return tool


def drill_point_bore_tool(diameter, *, stock_thickness, cylindrical_depth,
                          included_angle_deg, overrun=1.0, segments=96):
    """Provisional blind cutter with an ideal conical point; mm, axis X=Y=0.

    Stock is Z=0..stock_thickness. Cylindrical depth excludes the additional
    point depth, radius/tan(full included angle/2). The tip must retain material
    above Z=0. Only the top is overrun; no drill standard or process is inferred.
    """
    diameter, stock_thickness, cylindrical_depth, included_angle_deg, overrun = (
        _positive_real(value, name) for name, value in (
            ("diameter", diameter), ("stock_thickness", stock_thickness),
            ("cylindrical_depth", cylindrical_depth),
            ("included_angle_deg", included_angle_deg), ("overrun", overrun)))
    if included_angle_deg >= 180:
        raise ValueError("included_angle_deg must be less than 180")
    slope = math.tan(math.radians(included_angle_deg / 2))
    if not math.isfinite(slope) or slope <= 0:
        raise ValueError("Drill point angle collapses at floating-point precision")
    radius = diameter / 2
    point_depth = radius / slope
    shoulder = stock_thickness - cylindrical_depth
    tip = shoulder - point_depth
    top, cut_height = stock_thickness + overrun, cylindrical_depth + overrun
    if (not all(math.isfinite(value) for value in (point_depth, tip, top, cut_height))
            or not radius > 0
            or not 0 < tip < shoulder < stock_thickness < top
            or not cut_height > max(cylindrical_depth, overrun)
            or not tip + point_depth > tip
            or not shoulder + cut_height > stock_thickness):
        raise ValueError("Drill point dimensions break through, collapse or overflow at floating-point precision")
    tool = (cylinder(radius, cut_height, segments).translate((0, 0, shoulder))
            + m.Manifold.cylinder(point_depth, 0, radius, circular_segments=segments).translate((0, 0, tip)))
    if tool.status() != m.Error.NoError or not math.isfinite(tool.volume()) or tool.volume() <= 0:
        raise ValueError(f"Drill point cutter is invalid, empty or nonfinite: {tool.status()}")
    return tool


def counterbore_tool(through_diameter, counterbore_diameter, *, stock_thickness,
                     counterbore_depth, overrun=1.0, segments=96):
    """Provisional top-face cutter in mm; axis X=Y=0, stock Z=0..thickness.

    Diameters span polygon vertices, with both profiles registered like cylinder().
    Overrun extends outside stock only; the shoulder is at thickness minus depth.
    No hardware standard, fit allowance or surrounding-wall check is supplied.
    """
    through_diameter, counterbore_diameter, stock_thickness, counterbore_depth, overrun = (
        _positive_real(value, name) for name, value in (
            ("through_diameter", through_diameter), ("counterbore_diameter", counterbore_diameter),
            ("stock_thickness", stock_thickness), ("counterbore_depth", counterbore_depth),
            ("overrun", overrun)))
    if counterbore_diameter <= through_diameter:
        raise ValueError("counterbore_diameter must exceed through_diameter")
    if counterbore_depth >= stock_thickness:
        raise ValueError("counterbore_depth must be less than stock_thickness")

    radius, recess_radius = through_diameter / 2, counterbore_diameter / 2
    shoulder = stock_thickness - counterbore_depth
    top = stock_thickness + overrun
    through_height = stock_thickness + 2 * overrun
    recess_height = counterbore_depth + overrun
    if (not all(math.isfinite(value) for value in (top, through_height, recess_height))
            or not 0 < radius < recess_radius
            or not 0 < shoulder < stock_thickness < top
            or not through_height - overrun > stock_thickness
            or not shoulder + recess_height > stock_thickness):
        raise ValueError("Counterbore dimensions collapse or overflow at floating-point precision")

    tool = (cylinder(radius, through_height, segments).translate((0, 0, -overrun))
            + cylinder(recess_radius, recess_height, segments).translate((0, 0, shoulder)))
    if tool.status() != m.Error.NoError or not math.isfinite(tool.volume()) or tool.volume() <= 0:
        raise ValueError(f"Counterbore cutter is invalid, empty or nonfinite: {tool.status()}")
    return tool


def countersink_tool(through_diameter, countersink_diameter, *, stock_thickness,
                     included_angle_deg, overrun=1.0, segments=96):
    """Provisional top-face cutter in mm; full cone angle in degrees, not half-angle.

    Axis X=Y=0; stock Z=0..thickness, opening diameter at the stock's top face.
    Diameters span registered polygon vertices, not flats. Depth is derived from
    the diameters and included angle; the smaller through passage must remain.
    Overrun extends outside stock only. No fastener standard or fit is inferred.
    """
    through_diameter, countersink_diameter, stock_thickness, included_angle_deg, overrun = (
        _positive_real(value, name) for name, value in (
            ("through_diameter", through_diameter), ("countersink_diameter", countersink_diameter),
            ("stock_thickness", stock_thickness), ("included_angle_deg", included_angle_deg),
            ("overrun", overrun)))
    if countersink_diameter <= through_diameter:
        raise ValueError("countersink_diameter must exceed through_diameter")
    if included_angle_deg >= 180:
        raise ValueError("included_angle_deg must be less than 180")
    slope = math.tan(math.radians(included_angle_deg / 2))
    if not math.isfinite(slope) or slope <= 0:
        raise ValueError("Countersink angle collapses at floating-point precision")
    radius, recess_radius = through_diameter / 2, countersink_diameter / 2
    recess_depth = (recess_radius - radius) / slope
    if recess_depth >= stock_thickness:
        raise ValueError("Derived countersink depth must be less than stock_thickness")
    shoulder = stock_thickness - recess_depth
    top = stock_thickness + overrun
    through_height = stock_thickness + 2 * overrun
    recess_height = recess_depth + overrun
    top_radius = recess_radius + overrun * slope
    if (not all(math.isfinite(value) for value in (top, through_height, recess_height, top_radius))
            or not 0 < radius < recess_radius < top_radius
            or not 0 < shoulder < stock_thickness < top
            or not through_height - overrun > stock_thickness
            or not shoulder + recess_height > stock_thickness):
        raise ValueError("Countersink dimensions collapse or overflow at floating-point precision")
    tool = (cylinder(radius, through_height, segments).translate((0, 0, -overrun))
            + m.Manifold.cylinder(recess_height, radius, top_radius,
                                  circular_segments=segments).translate((0, 0, shoulder)))
    if tool.status() != m.Error.NoError or not math.isfinite(tool.volume()) or tool.volume() <= 0:
        raise ValueError(f"Countersink cutter is invalid, empty or nonfinite: {tool.status()}")
    return tool


def slot_tool(length, width, *, stock_thickness, overrun=1.0, segments=96):
    """Provisional straight through-slot cutter in mm, centered in X/Y.

    Length is end-to-end along +X, width is the round-end diameter along Y.
    Stock spans Z=0..thickness. Rotate/translate explicitly for placement.
    Segments counts a full circle and must be a multiple of four, at least four,
    retaining cardinal vertices and exact nominal length/width on the faceted ends.
    """
    length, width, stock_thickness, overrun = (
        _positive_real(value, name) for name, value in (
            ("length", length), ("width", width), ("stock_thickness", stock_thickness),
            ("overrun", overrun)))
    if length <= width:
        raise ValueError("Slot length must exceed width; use cylinder for a circular hole")
    if type(segments) is not int or segments < 4 or segments % 4:
        raise ValueError("Slot segments must be an integer multiple of four, at least four")
    radius, offset = width / 2, (length - width) / 2
    top = stock_thickness + overrun
    height = stock_thickness + 2 * overrun
    if (not all(math.isfinite(value) for value in (top, height))
            or not 0 < radius < length / 2
            or not 0 < offset < length / 2
            or not offset + radius > max(offset, radius)
            or not stock_thickness < top
            or not height - overrun > stock_thickness):
        raise ValueError("Slot dimensions collapse or overflow at floating-point precision")
    end = cylinder(radius, height, segments)
    tool = m.Manifold.batch_hull([
        end.translate((-offset, 0, -overrun)), end.translate((offset, 0, -overrun))])
    if tool.status() != m.Error.NoError or not math.isfinite(tool.volume()) or tool.volume() <= 0:
        raise ValueError(f"Slot cutter is invalid, empty or nonfinite: {tool.status()}")
    return tool


def rounded_rect_pocket_tool(width, depth, *, corner_radius, stock_thickness,
                             pocket_depth, overrun=1.0, segments=96):
    """Provisional top-face blind rounded-rectangle cutter; mm, XY-centered.

    Width is along X, depth along Y; pocket_depth measures downward from the
    stock top. Four equal corner radii must retain four straight sides.
    Only the top is overrun. Segments counts a full circle, a multiple of four
    at least four. No general edge fillet, tooling or component fit is inferred.
    """
    width, depth, corner_radius, stock_thickness, pocket_depth, overrun = (
        _positive_real(value, name) for name, value in (
            ("width", width), ("depth", depth), ("corner_radius", corner_radius),
            ("stock_thickness", stock_thickness), ("pocket_depth", pocket_depth),
            ("overrun", overrun)))
    if corner_radius >= min(width, depth) / 2:
        raise ValueError("corner_radius must be less than half both opening dimensions")
    if pocket_depth >= stock_thickness:
        raise ValueError("pocket_depth must be less than stock_thickness")
    if type(segments) is not int or segments < 4 or segments % 4:
        raise ValueError("Pocket segments must be an integer multiple of four, at least four")
    x, y = width / 2 - corner_radius, depth / 2 - corner_radius
    floor = stock_thickness - pocket_depth
    top, height = stock_thickness + overrun, pocket_depth + overrun
    if (not all(math.isfinite(value) for value in (top, height))
            or not 0 < x < width / 2 or not 0 < y < depth / 2
            or not x + corner_radius > max(x, corner_radius)
            or not y + corner_radius > max(y, corner_radius)
            or not 0 < floor < stock_thickness < top
            or not height > max(pocket_depth, overrun)
            or not floor + height > stock_thickness):
        raise ValueError("Rounded pocket dimensions collapse or overflow at floating-point precision")
    corner = cylinder(corner_radius, height, segments)
    tool = m.Manifold.batch_hull([
        corner.translate((dx, dy, floor)) for dx, dy in ((x, y), (-x, y), (-x, -y), (x, -y))])
    if tool.status() != m.Error.NoError or not math.isfinite(tool.volume()) or tool.volume() <= 0:
        raise ValueError(f"Rounded pocket cutter is invalid, empty or nonfinite: {tool.status()}")
    return tool


def hex_nut_pocket_tool(across_flats, *, stock_thickness, pocket_depth, overrun=1.0):
    """Provisional top-face blind hex pocket in mm; center X=Y=0.

    Across-flats size is not across-corners. A flat faces +X (vertices at
    30 + 60*k degrees), matching the mechanical-idiom hexagon examples.
    Stock spans Z=0..thickness; overrun extends above its top, never below the
    pocket floor. Screw passage, placement and any fit allowance are separate.
    """
    across_flats, stock_thickness, pocket_depth, overrun = (
        _positive_real(value, name) for name, value in (
            ("across_flats", across_flats), ("stock_thickness", stock_thickness),
            ("pocket_depth", pocket_depth), ("overrun", overrun)))
    if pocket_depth >= stock_thickness:
        raise ValueError("pocket_depth must be less than stock_thickness")
    radius = across_flats / math.sqrt(3)
    floor = stock_thickness - pocket_depth
    top = stock_thickness + overrun
    height = pocket_depth + overrun
    if (not all(math.isfinite(value) for value in (2 * radius, top, height))
            or not across_flats / 2 > 0
            or not 0 < floor < stock_thickness < top
            or not floor + height > stock_thickness):
        raise ValueError("Hex pocket dimensions collapse or overflow at floating-point precision")
    tool = cylinder(radius, height, segments=6).rotate((0, 0, 30)).translate((0, 0, floor))
    if tool.status() != m.Error.NoError or not math.isfinite(tool.volume()) or tool.volume() <= 0:
        raise ValueError(f"Hex pocket cutter is invalid, empty or nonfinite: {tool.status()}")
    return tool


def annular_groove_tool(inner_diameter, outer_diameter, *, stock_thickness,
                        groove_depth, overrun=1.0, segments=96):
    """Provisional flat-bottom top-face ring cutter; mm, axis X=Y=0.

    Stock is Z=0..stock_thickness; floor is thickness minus groove_depth.
    Inner and outer profiles share registered cylinder vertices. Only the top
    is overrun. This is not a radial shaft groove or a qualified seal gland.
    """
    inner_diameter, outer_diameter, stock_thickness, groove_depth, overrun = (
        _positive_real(value, name) for name, value in (
            ("inner_diameter", inner_diameter), ("outer_diameter", outer_diameter),
            ("stock_thickness", stock_thickness), ("groove_depth", groove_depth),
            ("overrun", overrun)))
    if inner_diameter >= outer_diameter:
        raise ValueError("inner_diameter must be less than outer_diameter")
    if groove_depth >= stock_thickness:
        raise ValueError("groove_depth must be less than stock_thickness")
    inner_radius, outer_radius = inner_diameter / 2, outer_diameter / 2
    floor = stock_thickness - groove_depth
    top, height = stock_thickness + overrun, groove_depth + overrun
    if (not all(math.isfinite(value) for value in (top, height))
            or not 0 < inner_radius < outer_radius
            or not 0 < floor < stock_thickness < top
            or not height > max(groove_depth, overrun)
            or not floor + height > stock_thickness):
        raise ValueError("Annular groove dimensions collapse or overflow at floating-point precision")
    tool = (cylinder(outer_radius, height, segments)
            - cylinder(inner_radius, height, segments)).translate((0, 0, floor))
    if tool.status() != m.Error.NoError or not math.isfinite(tool.volume()) or tool.volume() <= 0:
        raise ValueError(f"Annular groove cutter is invalid, empty or nonfinite: {tool.status()}")
    return tool


def mounting_boss(outer_diameter, bore_diameter, *, height, base_overlap, segments=96):
    """Provisional annular solid, not a cutter; mm, centered in X/Y.

    The attachment plane is Z=0; visible height ends at +height and the root
    extends to -base_overlap for explicit union with a supporting base.
    Diameters span registered polygon vertices, like cylinder(). The bore does
    not drill the base; its passage/floor and the joint must be checked separately.
    """
    outer_diameter, bore_diameter, height, base_overlap = (
        _positive_real(value, name) for name, value in (
            ("outer_diameter", outer_diameter), ("bore_diameter", bore_diameter),
            ("height", height), ("base_overlap", base_overlap)))
    if bore_diameter >= outer_diameter:
        raise ValueError("bore_diameter must be less than outer_diameter")
    outer_radius, bore_radius = outer_diameter / 2, bore_diameter / 2
    total_height = height + base_overlap
    if (not math.isfinite(total_height)
            or not 0 < bore_radius < outer_radius
            or not total_height > max(height, base_overlap)
            or not total_height - base_overlap > 0):
        raise ValueError("Boss dimensions collapse or overflow at floating-point precision")
    boss = (cylinder(outer_radius, total_height, segments)
            - cylinder(bore_radius, total_height, segments)).translate((0, 0, -base_overlap))
    if boss.status() != m.Error.NoError or not math.isfinite(boss.volume()) or boss.volume() <= 0:
        raise ValueError(f"Mounting boss is invalid, empty or nonfinite: {boss.status()}")
    return boss


def enclosure_lip(outer_width, outer_depth, *, wall_thickness, height, base_overlap):
    """Provisional rectangular positive rim, mm; lower XY corner at (0, 0).

    The attachment plane is Z=0; visible height ends at +height and the root
    extends to -base_overlap. Wall thickness is an inward offset on each side,
    not uniform scaling. Union with a base closes the opening below its top.
    Placement, mating clearance, rounded corners and physical fit are separate.
    """
    outer_width, outer_depth, wall_thickness, height, base_overlap = (
        _positive_real(value, name) for name, value in (
            ("outer_width", outer_width), ("outer_depth", outer_depth),
            ("wall_thickness", wall_thickness), ("height", height),
            ("base_overlap", base_overlap)))
    inner_width = outer_width - 2 * wall_thickness
    inner_depth = outer_depth - 2 * wall_thickness
    total_height = height + base_overlap
    if (not 0 < inner_width < outer_width or not 0 < inner_depth < outer_depth
            or not math.isfinite(total_height)
            or not total_height > max(height, base_overlap)):
        raise ValueError("Lip dimensions close the opening, collapse or overflow at floating-point precision")
    lip = (box(outer_width, outer_depth, total_height)
           - box(inner_width, inner_depth, total_height).translate(
               (wall_thickness, wall_thickness, 0))).translate((0, 0, -base_overlap))
    if lip.status() != m.Error.NoError or not math.isfinite(lip.volume()) or lip.volume() <= 0:
        raise ValueError(f"Enclosure lip is invalid, empty or nonfinite: {lip.status()}")
    return lip


def enclosure_shell(outer_width, outer_depth, *, height, wall_thickness, floor_thickness, overrun=1.0):
    """Provisional open-top rectangular shell, mm; lower corner (0, 0, 0).

    Height is the total outside height, including the retained floor. Walls
    offset all four inner edges inward, not by scaling. The cavity starts at
    +floor_thickness and overruns the top. No lid, mating clearance, rounded
    corners, general offset solver or manufacturing acceptance is supplied.
    """
    outer_width, outer_depth, height, wall_thickness, floor_thickness, overrun = (
        _positive_real(value, name) for name, value in (
            ("outer_width", outer_width), ("outer_depth", outer_depth), ("height", height),
            ("wall_thickness", wall_thickness), ("floor_thickness", floor_thickness),
            ("overrun", overrun)))
    inner_width, inner_depth = outer_width - 2 * wall_thickness, outer_depth - 2 * wall_thickness
    clear_height = height - floor_thickness
    cavity_height = clear_height + overrun
    if (not 0 < inner_width < outer_width or not 0 < inner_depth < outer_depth
            or not 0 < floor_thickness < height or not 0 < clear_height < height
            or not math.isfinite(cavity_height)
            or not cavity_height > max(clear_height, overrun)
            or not math.isfinite(floor_thickness + cavity_height)
            or not floor_thickness + cavity_height > height):
        raise ValueError("Shell dimensions close the cavity, collapse or overflow at floating-point precision")
    shell = box(outer_width, outer_depth, height) - box(
        inner_width, inner_depth, cavity_height).translate(
            (wall_thickness, wall_thickness, floor_thickness))
    if shell.status() != m.Error.NoError or not math.isfinite(shell.volume()) or shell.volume() <= 0:
        raise ValueError(f"Enclosure shell is invalid, empty or nonfinite: {shell.status()}")
    return shell


def gusset_rib(length, height, thickness, *, base_overlap, wall_overlap):
    """Provisional right-triangular positive rib, mm; centered across Y.

    Base attachment is Z=0, wall attachment X=0. Visible legs extend to +length
    in X and +height in Z; roots extend below Z=0 and behind X=0. The sloped
    face joins (length, 0) to (0, height) in XZ. Union with both actual supports
    is explicit; fillets, draft, stress and load acceptance are not supplied.
    """
    length, height, thickness, base_overlap, wall_overlap = (
        _positive_real(value, name) for name, value in (
            ("length", length), ("height", height), ("thickness", thickness),
            ("base_overlap", base_overlap), ("wall_overlap", wall_overlap)))
    total_length, total_height = length + wall_overlap, height + base_overlap
    diagonal = math.hypot(length, height)
    if (not math.isfinite(total_length) or not math.isfinite(total_height)
            or not math.isfinite(diagonal)
            or not total_length > max(length, wall_overlap)
            or not total_height > max(height, base_overlap) or thickness / 2 <= 0):
        raise ValueError("Rib dimensions collapse or overflow at floating-point precision")
    nx, nz = height / diagonal, length / diagonal
    offset = length * nx
    if min(nx, nz, offset) <= 0 or not math.isfinite(offset):
        raise ValueError("Rib dimensions cannot resolve its sloped face")
    rib = box(total_length, thickness, total_height).translate(
        (-wall_overlap, -thickness / 2, -base_overlap)).trim_by_plane((-nx, 0, -nz), -offset)
    if rib.status() != m.Error.NoError or not math.isfinite(rib.volume()) or rib.volume() <= 0:
        raise ValueError(f"Gusset rib is invalid, empty or nonfinite: {rib.status()}")
    return rib


def plate_with_holes(width, depth, thickness, holes):
    """Each hole is (x, y, diameter), wholly within the rectangular plate."""
    solid = box(width, depth, thickness)
    for x, y, diameter in holes:
        positive(diameter, "hole diameter")
        radius = diameter/2
        if not (math.isfinite(x) and math.isfinite(y)
                and radius < x < width-radius and radius < y < depth-radius):
            raise ValueError("Hole must fit strictly inside the plate")
        solid -= cylinder(radius, thickness+2).translate((x, y, -1))
    return solid


def internal_thread_tool(major_diameter, pitch, height, *, radial_clearance=0.0,
                         steps_per_turn=144):
    """Single-start right-hand 60-degree bore cutter; full threads over Z=0..height.

    Millimetres; simplified internal profile, not a certified thread class.
    The tool overruns both faces. Lead-ins and the surrounding wall are the
    caller's responsibility. Clearance is added to radii, not diameters.
    Requested steps are a floor; angular sampling adapts to thread depth.
    """
    for name, value in (("major_diameter", major_diameter), ("pitch", pitch), ("height", height)):
        positive(value, name)
    if (isinstance(radial_clearance, bool) or not math.isfinite(radial_clearance)
            or radial_clearance < 0):
        raise ValueError("radial_clearance must be finite and nonnegative")
    if type(steps_per_turn) is not int or steps_per_turn < 12:
        raise ValueError("steps_per_turn must be an integer of at least 12")
    if major_diameter <= 1.08253 * pitch:
        raise ValueError("major_diameter must exceed the internal thread profile depth")

    root = major_diameter / 2.0 + radial_clearance
    crest = (major_diameter - 1.08253 * pitch) / 2.0 + radial_clearance
    # Keep a facet's radial sag small relative to the thread depth, not just its diameter.
    chord_error = min(.01, (root - crest) * .02)
    if not math.isfinite(root) or chord_error <= 0:
        raise ValueError("Internal thread dimensions cannot resolve a finite thread depth")
    half_angle = math.asin(math.sqrt((chord_error / root) / 2))
    if half_angle == 0:
        raise ValueError("Internal thread dimensions cannot resolve angular sampling")
    required_steps = math.ceil(math.pi / (2 * half_angle))
    steps_per_turn = 4 * math.ceil(max(steps_per_turn, required_steps) / 4)
    core_segments = 4 * math.ceil(max(96, required_steps) / 4)
    inner = crest - min(0.25, crest / 2.0)
    crest_half_width = pitch / 16.0
    inner_half_width = crest_half_width + (root - inner) * math.tan(math.radians(30.0))
    profile = ((inner, -inner_half_width), (root, -crest_half_width),
               (root, crest_half_width), (inner, inner_half_width))
    turns = math.ceil((height + 2.0 * pitch) / pitch)
    steps = turns * steps_per_turn
    start = -pitch
    end = start + turns * pitch
    vertices, faces = [], []
    for step in range(steps + 1):
        angle = 2.0 * math.pi * step / steps_per_turn
        z = start + pitch * step / steps_per_turn
        cosine, sine = math.cos(angle), math.sin(angle)
        vertices.extend((radius * cosine, radius * sine, z + offset)
                        for radius, offset in profile)
    for step in range(steps):
        ring, following_ring = 4 * step, 4 * (step + 1)
        for index in range(4):
            following = (index + 1) % 4
            faces.extend(((ring + index, following_ring + index, following_ring + following),
                          (ring + index, following_ring + following, ring + following)))
    faces.extend(((0, 1, 2), (0, 2, 3)))
    last = 4 * steps
    faces.extend(((last, last + 2, last + 1), (last, last + 3, last + 2)))
    # Float32 rounding here can create intersections that collapse on STL reload.
    ribbon = m.Manifold(m.Mesh64(
        vert_properties=np.asarray(vertices, dtype=np.float64),
        tri_verts=np.asarray(faces, dtype=np.uint64),
    ))
    if ribbon.status() != m.Error.NoError:
        raise ValueError(f"Internal thread ribbon is invalid: {ribbon.status()}")
    core = m.Manifold.cylinder(end - start + 2.0 * pitch, crest, circular_segments=core_segments)
    tool = core.translate((0, 0, start - pitch)) + ribbon
    if tool.status() != m.Error.NoError:
        raise ValueError(f"Internal thread boolean failed: {tool.status()}")
    return tool
