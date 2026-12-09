"""Pure geometry for layer-span via stitching (no KiCad or wx imports).

All coordinates and lengths are integer-compatible nanometres, as in KiCad.
Copper layers are addressed by their index in the physical stack
(0 = F.Cu ... n-1 = B.Cu), which keeps span logic independent of enum values.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math

from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union
from shapely.prepared import prep

VERSION = '0.1.0'
NM = 1_000_000  # nanometres per millimetre

PATTERNS = ('square', 'staggered', 'hexagonal', 'perimeter', 'perimeter_grid')
AREAS = ('copper', 'selection', 'board')
REQUIRE = ('ends', 'all', 'none')
# Via properties shown in KiCad's via dialog (IPC-4761 protection + annular rings).
VIA_PROPS = ('front_tenting', 'back_tenting', 'front_covering', 'back_covering',
             'front_plugging', 'back_plugging', 'capping', 'filling')
PROP_VALUES = ('rules', 'yes', 'no')   # rules = "From board stackup"
ANNULAR = ('keep', 'remove_except_ends', 'remove', 'ends_only')
EDGE_EPS = 20_000  # 0.02 mm, absorbs polygon rounding against fill outlines
MAX_VIAS = 20_000


class StitchError(Exception):
    """User-facing planning error. ``key`` is an i18n key, ``args`` its values."""

    def __init__(self, key, **values):
        super().__init__(key)
        self.key = key
        self.values = values


def mm(value):
    return int(round(float(value) * NM))


@dataclass(frozen=True)
class Params:
    net: str
    start: int                 # stack index of first copper layer
    end: int                   # stack index of last copper layer
    diameter: int
    drill: int
    spacing_x: int
    spacing_y: int
    pattern: str = 'square'
    area: str = 'copper'
    require: str = 'ends'
    copper_clearance: int = 200_000
    hole_clearance: int = 250_000
    edge_clearance: int = 500_000
    edge_offset: int = 0       # extra inset from the area outline
    fence_rows: int = 1
    micro: bool = False
    avoid_same_net_pads: bool = True
    avoid_other_zones: bool = True
    origin: tuple = (0, 0)
    props: tuple = ()          # ((name, 'rules'|'yes'|'no'), ...) for VIA_PROPS
    annular: str = 'keep'

    def prop(self, name):
        return dict(self.props).get(name, 'rules')


@dataclass
class Hole:
    x: int
    y: int
    radius: int
    start: int
    end: int


@dataclass
class BoardModel:
    """Everything the planner needs, already reduced to shapely geometry."""
    layer_count: int
    net_copper: dict = field(default_factory=dict)      # index -> geometry
    other_copper: dict = field(default_factory=dict)    # index -> tracks/pads/vias
    other_zones: dict = field(default_factory=dict)     # index -> other-net fills
    other_zone_areas: dict = field(default_factory=dict)  # index -> other-net zone outlines
                                                          # not covered by a higher-priority
                                                          # zone of the stitched net
    same_net_pads: dict = field(default_factory=dict)   # index -> geometry
    same_net_vias: list = field(default_factory=list)   # [(x, y, radius, start, end)]
    keepouts: dict = field(default_factory=dict)        # index -> no-via areas
    holes: list = field(default_factory=list)           # [Hole]
    board: object = None                                # outline polygon or None
    edges: object = None                                # Edge.Cuts linework or None


@dataclass
class Plan:
    points: list
    area: object
    allowed: object
    via_kind: str
    candidates: int
    warnings: list


def via_kind(start, end, layer_count, micro=False):
    lo, hi = sorted((start, end))
    if micro:
        return 'micro'
    if lo == 0 and hi == layer_count - 1:
        return 'through'
    if lo == 0 or hi == layer_count - 1:
        return 'blind'
    return 'buried'


def validate(params, layer_count):
    errors = []
    if layer_count < 2:
        errors.append(('err_layers', {}))
    if not params.net:
        errors.append(('err_net', {}))
    if not (0 <= params.start < layer_count and 0 <= params.end < layer_count):
        errors.append(('err_span_range', {}))
    elif params.start == params.end:
        errors.append(('err_span_same', {}))
    if params.diameter <= 0 or params.drill <= 0:
        errors.append(('err_size', {}))
    elif params.drill >= params.diameter:
        errors.append(('err_drill', {}))
    if params.spacing_x <= 0 or params.spacing_y <= 0:
        errors.append(('err_spacing', {}))
    else:
        pitch = min(params.spacing_x, params.spacing_y)
        if params.pattern == 'hexagonal':
            pitch = params.spacing_x
        if pitch < params.diameter:
            errors.append(('err_spacing_overlap', {}))
        elif pitch - params.drill < params.hole_clearance:
            errors.append(('err_spacing_hole', {}))
    for name in ('copper_clearance', 'hole_clearance', 'edge_clearance', 'edge_offset'):
        if getattr(params, name) < 0:
            errors.append(('err_negative', {}))
            break
    if params.pattern not in PATTERNS:
        errors.append(('err_pattern', {}))
    if params.area not in AREAS or params.require not in REQUIRE:
        errors.append(('err_area', {}))
    elif params.area == 'copper' and params.require == 'none':
        errors.append(('err_copper_none', {}))
    if params.fence_rows < 1:
        errors.append(('err_rows', {}))
    if (any(n not in VIA_PROPS or v not in PROP_VALUES for n, v in params.props)
            or params.annular not in ANNULAR):
        errors.append(('err_props', {}))
    return errors


def span_layers(params):
    lo, hi = sorted((params.start, params.end))
    return list(range(lo, hi + 1))


def required_layers(params):
    lo, hi = sorted((params.start, params.end))
    if params.require == 'all':
        return list(range(lo, hi + 1))
    if params.require == 'ends':
        return [lo, hi]
    return []


def _union(geoms):
    geoms = [g for g in geoms if g is not None and not g.is_empty]
    return unary_union(geoms) if geoms else None


def _polygons(geom):
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    return [g for g in getattr(geom, 'geoms', []) if isinstance(g, Polygon)]


def grid_points(bounds, params):
    """Grid anchored on ``params.origin`` so repeated runs stay aligned."""
    minx, miny, maxx, maxy = bounds
    ox, oy = params.origin
    sx = params.spacing_x
    if params.pattern == 'hexagonal':
        sy = sx * math.sqrt(3) / 2
    else:
        sy = params.spacing_y
    offset_rows = params.pattern in ('staggered', 'hexagonal')
    first_row = math.floor((miny - oy) / sy) - 1
    last_row = math.ceil((maxy - oy) / sy) + 1
    points = []
    for row in range(first_row, last_row + 1):
        y = oy + row * sy
        shift = sx / 2 if offset_rows and row % 2 else 0
        first_col = math.floor((minx - ox - shift) / sx) - 1
        last_col = math.ceil((maxx - ox - shift) / sx) + 1
        for col in range(first_col, last_col + 1):
            x = ox + shift + col * sx
            if minx <= x <= maxx and miny <= y <= maxy:
                points.append((int(round(x)), int(round(y))))
    return points


def ring_points(ring, pitch):
    """Evenly spaced points on a closed ring, never wider than ``pitch``."""
    length = ring.length
    if length <= 0:
        return []
    count = max(1, math.ceil(length / pitch - 1e-9))
    if count < 3 and length < pitch * 3:
        count = max(1, round(length / pitch))
    step = length / count
    points = []
    for i in range(count):
        p = ring.interpolate(i * step)
        points.append((int(round(p.x)), int(round(p.y))))
    return points


def fence_points(area, params):
    """Rows of vias following the outer boundary of every area polygon."""
    points = []
    for row in range(params.fence_rows):
        inset = EDGE_EPS + params.edge_offset + row * params.spacing_y
        for polygon in _polygons(area.buffer(-inset, join_style='mitre')):
            points.extend(ring_points(polygon.exterior, params.spacing_x))
    return points


def drop_close(points, fixed, minimum):
    """Remove points closer than ``minimum`` to any fixed point."""
    if not fixed:
        return points
    from shapely.strtree import STRtree
    tree = STRtree([Point(p) for p in fixed])
    kept = []
    for p in points:
        if not len(tree.query(Point(p).buffer(minimum), predicate='intersects')):
            kept.append(p)
    return kept


def thin(points, minimum):
    """Greedy removal so no two new vias are closer than ``minimum``."""
    if not points:
        return points
    kept = []
    occupied = {}
    cell = max(1, int(minimum))
    for p in points:
        cx, cy = p[0] // cell, p[1] // cell
        ok = True
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for q in occupied.get((cx + dx, cy + dy), ()):
                    if math.hypot(p[0] - q[0], p[1] - q[1]) < minimum - 1:
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                break
        if ok:
            kept.append(p)
            occupied.setdefault((cx, cy), []).append(p)
    return kept


def build_area(model, params, selection=None):
    """Area where via centres may go before obstacles are removed."""
    radius = params.diameter // 2
    required = required_layers(params)
    copper = None
    if required:
        missing = [i for i in required if model.net_copper.get(i) is None
                   or model.net_copper[i].is_empty]
        if missing:
            raise StitchError('err_no_copper', layers=missing)
        copper = model.net_copper[required[0]]
        for index in required[1:]:
            copper = copper.intersection(model.net_copper[index])
        copper = copper.buffer(-(radius + EDGE_EPS))
        if copper.is_empty:
            raise StitchError('err_no_overlap')

    if params.area == 'copper':
        area = copper
    elif params.area == 'selection':
        if selection is None or selection.is_empty:
            raise StitchError('err_no_selection')
        area = selection.buffer(-(radius + EDGE_EPS))
        if copper is not None:
            area = area.intersection(copper)
    else:
        if model.board is None or model.board.is_empty:
            raise StitchError('err_no_board')
        area = model.board
        if copper is not None:
            area = area.intersection(copper)

    if model.board is not None and not model.board.is_empty:
        area = area.intersection(model.board.buffer(-(radius + params.edge_clearance)))
    if params.edge_offset and params.pattern not in ('perimeter', 'perimeter_grid'):
        area = area.buffer(-params.edge_offset)
    if area is None or area.is_empty:
        raise StitchError('err_empty_area')
    return area


def build_blocked(model, params):
    """Union of every region a new via centre must avoid."""
    radius = params.diameter // 2
    drill_r = params.drill // 2
    span = span_layers(params)
    lo, hi = span[0], span[-1]
    blocked = []

    copper = _union(model.other_copper.get(i) for i in span)
    if copper is not None:
        blocked.append(copper.buffer(radius + params.copper_clearance, quad_segs=8))
    # Another net's zone is never pierced on the start/end layers: the via pad would
    # sit inside that net's pour. Inner span layers are optional (plane punch-through).
    zone_layers = span if params.avoid_other_zones else sorted({lo, hi})
    zones = _union([model.other_zones.get(i) for i in zone_layers]
                   + [model.other_zone_areas.get(i) for i in zone_layers])
    if zones is not None:
        blocked.append(zones.buffer(radius + params.copper_clearance, quad_segs=8))
    if params.avoid_same_net_pads:
        pads = _union(model.same_net_pads.get(i) for i in span)
        if pads is not None:
            blocked.append(pads.buffer(radius + params.copper_clearance, quad_segs=8))
    keepouts = _union(model.keepouts.get(i) for i in span)
    if keepouts is not None:
        blocked.append(keepouts.buffer(radius, quad_segs=8))
    for via in model.same_net_vias:
        x, y, r = via[:3]
        a, b = via[3:5] if len(via) >= 5 else (0, model.layer_count - 1)
        if b < lo or a > hi:
            continue  # e.g. F.Cu-In1.Cu vias never meet a new In4.Cu-B.Cu via
        blocked.append(Point(x, y).buffer(radius + r, quad_segs=8))
    for hole in model.holes:
        if hole.end < lo or hole.start > hi:
            continue  # drills that never meet in the stack
        blocked.append(Point(hole.x, hole.y).buffer(
            drill_r + hole.radius + params.hole_clearance, quad_segs=8))
    if model.edges is not None and not model.edges.is_empty:
        blocked.append(model.edges.buffer(radius + params.edge_clearance, quad_segs=8))
    return _union(blocked)


def plan(model, params, selection=None):
    errors = validate(params, model.layer_count)
    if errors:
        key, values = errors[0]
        raise StitchError(key, **values)
    warnings = []
    kind = via_kind(params.start, params.end, model.layer_count, params.micro)
    if params.micro and abs(params.end - params.start) > 1:
        warnings.append(('warn_micro_span', {}))
    area = build_area(model, params, selection)
    blocked = build_blocked(model, params)
    allowed = area if blocked is None else area.difference(blocked)

    pitch = params.spacing_x if params.pattern == 'hexagonal' else min(params.spacing_x, params.spacing_y)
    if params.pattern in ('perimeter', 'perimeter_grid'):
        fence = fence_points(area, params)
        candidates = list(fence)
        if params.pattern == 'perimeter_grid':
            inner = area.buffer(-(params.edge_offset + params.fence_rows * params.spacing_y))
            if not inner.is_empty:
                inner_prepared = prep(inner)
                grid = [p for p in grid_points(inner.bounds, params)
                        if inner_prepared.contains(Point(p))]
                candidates.extend(drop_close(grid, fence, pitch * 0.75))
        minimum = max(params.diameter, params.drill + params.hole_clearance)
        candidates = thin(candidates, minimum)
    else:
        candidates = grid_points(area.bounds, params)
        area_prepared = prep(area)
        candidates = [p for p in candidates if area_prepared.contains(Point(p))]

    if allowed.is_empty:
        points = []
    else:
        allowed_prepared = prep(allowed)
        points = [p for p in candidates if allowed_prepared.contains(Point(p))]
    if not candidates:
        raise StitchError('err_no_candidates')
    if not points:
        raise StitchError('err_all_blocked', count=len(candidates))
    if len(points) > MAX_VIAS:
        raise StitchError('err_too_many', count=len(points), limit=MAX_VIAS)
    return Plan(points, area, allowed, kind, len(candidates), warnings)


# --- helpers used by the KiCad adapter, kept here so they are unit tested ---

def arc_points(start, mid, end, max_error=5_000):
    """Approximate a three-point arc by a polyline (start..end inclusive)."""
    (x1, y1), (x2, y2), (x3, y3) = start, mid, end
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-9:
        return [start, end]
    ux = ((x1**2 + y1**2) * (y2 - y3) + (x2**2 + y2**2) * (y3 - y1) + (x3**2 + y3**2) * (y1 - y2)) / d
    uy = ((x1**2 + y1**2) * (x3 - x2) + (x2**2 + y2**2) * (x1 - x3) + (x3**2 + y3**2) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)
    a1 = math.atan2(y1 - uy, x1 - ux)
    a2 = math.atan2(y2 - uy, x2 - ux)
    a3 = math.atan2(y3 - uy, x3 - ux)

    def ccw(a, b):
        return (b - a) % (2 * math.pi)
    sweep = ccw(a1, a3)
    if ccw(a1, a2) > sweep:  # mid not on the ccw path: go clockwise
        sweep -= 2 * math.pi
    step = 2 * math.acos(max(-1.0, min(1.0, 1 - max_error / r))) if r > max_error else math.pi / 4
    count = max(2, int(math.ceil(abs(sweep) / max(step, 1e-3))))
    count = min(count, 256)
    return [(ux + r * math.cos(a1 + sweep * i / count), uy + r * math.sin(a1 + sweep * i / count))
            for i in range(count + 1)]


def polygon_from_rings(outline, holes=()):
    if len(outline) < 3:
        return None
    rings = [h for h in holes if len(h) >= 3]
    polygon = Polygon(outline, rings)
    if not polygon.is_valid:
        polygon = polygon.buffer(0)
    return None if polygon.is_empty else polygon


def segment_geometry(points, width):
    """A stroked polyline (track, arc or graphic line) as a polygon."""
    if len(points) == 1 or (len(points) == 2 and points[0] == points[1]):
        return Point(points[0]).buffer(max(width, 1) / 2, quad_segs=8)
    return LineString(points).buffer(max(width, 1) / 2, quad_segs=8)


def outline_from_edges(lines):
    """Board polygon from Edge.Cuts linework; None when it does not close."""
    from shapely.ops import polygonize
    merged = unary_union([LineString(p) for p in lines if len(p) >= 2])
    faces = list(polygonize(merged))
    if not faces:
        return None
    # The largest face is the outline; faces inside it are cut-outs.
    faces.sort(key=lambda f: f.area, reverse=True)
    board = faces[0]
    for face in faces[1:]:
        if board.contains(face.representative_point()) and board.exterior.distance(face) > 0:
            board = board.difference(face)
    return board


# --- existing vias ------------------------------------------------------------

KINDS = ('any', 'through', 'blind', 'buried', 'micro')
SCOPES = ('board', 'area', 'selected')


@dataclass(frozen=True)
class ViaRecord:
    """An existing via reduced to what the filter needs (stack indices, nm)."""
    id: str
    x: int
    y: int
    radius: int
    net: str
    start: int
    end: int
    kind: str
    locked: bool
    drill: int = 0


@dataclass(frozen=True)
class ViaFilter:
    net: str = ''             # '' = any net
    start: int = -1           # -1 = any span
    end: int = -1
    kind: str = 'any'
    include_locked: bool = False


def match_vias(records, flt, area=None, selected_ids=None):
    """Existing vias matching the filter; ``area`` and ``selected_ids`` narrow it."""
    lo, hi = sorted((flt.start, flt.end))
    prepared = prep(area) if area is not None and not area.is_empty else None
    found = []
    for r in records:
        if flt.net and r.net != flt.net:
            continue
        if lo >= 0 and (r.start, r.end) != (lo, hi):
            continue
        if flt.kind != 'any' and r.kind != flt.kind:
            continue
        if r.locked and not flt.include_locked:
            continue
        if selected_ids is not None and r.id not in selected_ids:
            continue
        if area is not None and (prepared is None or not prepared.contains(Point(r.x, r.y))):
            continue
        found.append(r)
    return found


# --- changing existing vias ------------------------------------------------------

KEEP = 'keep'


@dataclass(frozen=True)
class ViaChanges:
    """Property changes for existing vias; None / 'keep' leaves a value unchanged."""
    diameter: object = None
    drill: object = None
    props: tuple = ()         # ((name, 'rules'|'yes'|'no'), ...) only for changed fields
    annular: str = KEEP

    @property
    def empty(self):
        return self.diameter is None and self.drill is None and not self.props and self.annular == KEEP


def check_changes(changes, records):
    """Error key for changes that would make any via invalid, else None."""
    if changes.empty:
        return 'err_no_changes'
    if (changes.diameter is not None and changes.diameter <= 0) or \
            (changes.drill is not None and changes.drill <= 0):
        return 'err_size'
    if any(n not in VIA_PROPS or v not in PROP_VALUES for n, v in changes.props) or \
            (changes.annular != KEEP and changes.annular not in ANNULAR):
        return 'err_props'
    for r in records:
        diameter = changes.diameter if changes.diameter is not None else 2 * r.radius
        drill = changes.drill if changes.drill is not None else r.drill
        if drill >= diameter:
            return 'err_drill'
    return None


def other_zone_areas(zones_by_layer):
    """{index: area owned by other nets' zones}.

    ``zones_by_layer`` maps a stack index to ``[(priority, is_stitched_net, outline)]``.
    An other-net zone loses the parts covered by a higher-priority zone of the
    stitched net, because KiCad fills those parts with the stitched net.
    """
    result = {}
    for index, zones in zones_by_layer.items():
        own = [(p, g) for p, mine, g in zones if mine]
        parts = []
        for priority, mine, outline in zones:
            if mine:
                continue
            above = _union(g for p, g in own if p > priority)
            parts.append(outline if above is None else outline.difference(above))
        area = _union(parts)
        if area is not None and not area.is_empty:
            result[index] = area
    return result
