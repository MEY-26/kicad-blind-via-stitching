"""KiCad 10 IPC transport: reads the board into a core.BoardModel and places vias."""
from __future__ import annotations

from dataclasses import dataclass
import time
from uuid import uuid4

from kipy import KiCad
from kipy.errors import ApiError
from kipy.proto.common import ApiStatusCode
from kipy.board_types import (ArcTrack, BoardArc, BoardCircle, BoardPolygon, BoardRectangle,
                              BoardSegment, Group, PadType, Via, Zone)
from kipy.geometry import PolygonWithHoles, Vector2
from kipy.common_types import Commit
from kipy.proto.common.commands.editor_commands_pb2 import (
    BeginCommit, BeginCommitResponse, CommitAction, CreateItems, CreateItemsResponse,
    EndCommit, EndCommitResponse, ItemStatusCode,
)
from kipy.proto.common.types.base_types_pb2 import KIID, ItemHeader
from kipy.proto.board import board_types_pb2 as bt
from kipy.proto.board.board_types_pb2 import BoardLayer, PadStackShape, ViaType
from kipy.util import pack_any
from shapely.geometry import LineString, Point, box
from shapely.ops import polygonize, unary_union

import core
from i18n import tr

GROUP_PREFIX = 'Via Stitching'
KIND_TYPES = {
    'through': ViaType.VT_THROUGH,
    'blind': ViaType.VT_BLIND,
    'buried': ViaType.VT_BURIED,
    'micro': ViaType.VT_MICRO,
}


def _tri(prefix, yes, no):
    return {'rules': getattr(bt, prefix + 'FROM_DESIGN_RULES'),
            'yes': getattr(bt, prefix + yes), 'no': getattr(bt, prefix + no)}


TENTING = _tri('SMM_', 'MASKED', 'UNMASKED')
COVERING = _tri('VCM_', 'COVERED', 'UNCOVERED')
PLUGGING = _tri('VPM_', 'PLUGGED', 'UNPLUGGED')
CAPPING = _tri('VDCM_', 'CAPPED', 'UNCAPPED')
FILLING = _tri('VDFM_', 'FILLED', 'UNFILLED')
ANNULAR = {'keep': bt.ULR_KEEP, 'remove': bt.ULR_REMOVE,
           'remove_except_ends': bt.ULR_REMOVE_EXCEPT_START_AND_END,
           'ends_only': bt.ULR_START_END_ONLY}
# (property, (proto path), mapping) - one place for writing and verifying.
PROP_FIELDS = {
    'front_tenting': (('front_outer_layers', 'solder_mask_mode'), TENTING),
    'back_tenting': (('back_outer_layers', 'solder_mask_mode'), TENTING),
    'front_covering': (('front_outer_layers', 'covering_mode'), COVERING),
    'back_covering': (('back_outer_layers', 'covering_mode'), COVERING),
    'front_plugging': (('front_outer_layers', 'plugging_mode'), PLUGGING),
    'back_plugging': (('back_outer_layers', 'plugging_mode'), PLUGGING),
    'capping': (('drill', 'capped'), CAPPING),
    'filling': (('drill', 'filled'), FILLING),
}


def write_props(padstack_proto, values, annular=core.KEEP):
    """Write only the given {property: 'rules'|'yes'|'no'} values (and annular unless keep)."""
    for name, value in values.items():
        (group, field), mapping = PROP_FIELDS[name]
        setattr(getattr(padstack_proto, group), field, mapping[value])
    if annular != core.KEEP:
        padstack_proto.unconnected_layer_removal = ANNULAR[annular]


def wrong_props(padstack_proto, values, annular=core.KEEP):
    wrong = []
    for name, value in values.items():
        (group, field), mapping = PROP_FIELDS[name]
        actual = getattr(getattr(padstack_proto, group), field)
        # KiCad omits unset optional overrides when serializing the padstack.
        if value == 'rules' and actual == 0:
            continue
        if actual != mapping[value]:
            wrong.append(name)
    if annular != core.KEEP and padstack_proto.unconnected_layer_removal != ANNULAR[annular]:
        wrong.append('annular')
    return wrong


def _all_props(params):
    return {name: params.prop(name) for name in PROP_FIELDS}


def apply_props(padstack_proto, params):
    write_props(padstack_proto, _all_props(params), params.annular)


def prop_mismatches(padstack_proto, params):
    return wrong_props(padstack_proto, _all_props(params), params.annular)


class KiCadError(Exception):
    pass


# --- commits that name their document -----------------------------------------
# KiCad 10.0.7 added `ItemHeader header` to BeginCommit (field 1) and EndCommit
# (field 4) and rejects header-less commits while several editors are open
# ("BeginCommit without a document specified is not allowed..."). kicad-python
# 0.7.1 predates these fields, so they are appended as raw protobuf fields; the
# message keeps them as unknown fields and serialises them unchanged. Older
# servers ignore an unknown field.

def _varint(value):
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def header_field(number, document):
    header = ItemHeader()
    header.document.CopyFrom(document)
    data = header.SerializeToString()
    return _varint((number << 3) | 2) + _varint(len(data)) + data


def begin_commit_command(document):
    command = BeginCommit()
    command.ParseFromString(header_field(1, document))
    return command


def end_commit_command(commit_id, action, message, document):
    command = EndCommit()
    command.id.CopyFrom(commit_id)
    command.action = action
    command.message = message
    command.ParseFromString(command.SerializeToString() + header_field(4, document))
    return command


def _xy(v):
    return (v.x, v.y)


def polyline_coords(polyline):
    coords = []
    for node in polyline.nodes:
        if node.has_point:
            coords.append(_xy(node.point))
        elif node.has_arc:
            arc = node.arc
            pts = core.arc_points(_xy(arc.start), _xy(arc.mid), _xy(arc.end))
            if coords and coords[-1] == pts[0]:
                pts = pts[1:]
            coords.extend(pts)
    return coords


def polygon_with_holes(pwh):
    return core.polygon_from_rings(polyline_coords(pwh.outline),
                                   [polyline_coords(h) for h in pwh.holes])


def shape_lines(shape):
    """Edge-style linework of a graphic shape as point lists."""
    if isinstance(shape, BoardSegment):
        return [[_xy(shape.start), _xy(shape.end)]]
    if isinstance(shape, BoardArc):
        return [core.arc_points(_xy(shape.start), _xy(shape.mid), _xy(shape.end))]
    if isinstance(shape, BoardCircle):
        ring = Point(_xy(shape.center)).buffer(shape.radius(), quad_segs=32).exterior
        return [list(ring.coords)]
    if isinstance(shape, BoardRectangle):
        (x1, y1), (x2, y2) = _xy(shape.top_left), _xy(shape.bottom_right)
        return [[(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]]
    if isinstance(shape, BoardPolygon):
        lines = []
        for pwh in shape.polygons:
            for ring in [pwh.outline, *pwh.holes]:
                coords = polyline_coords(ring)
                if len(coords) >= 2:
                    lines.append(coords + [coords[0]])
        return lines
    return []


def shape_area(shape):
    """Filled area of a closed graphic shape, or None for open linework."""
    if isinstance(shape, BoardCircle):
        return Point(_xy(shape.center)).buffer(shape.radius(), quad_segs=32)
    if isinstance(shape, BoardRectangle):
        (x1, y1), (x2, y2) = _xy(shape.top_left), _xy(shape.bottom_right)
        return box(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    if isinstance(shape, BoardPolygon):
        return unary_union([p for p in (polygon_with_holes(w) for w in shape.polygons) if p])
    return None


def zone_outline(zone):
    polys = [polygon_with_holes(PolygonWithHoles(proto_ref=p)) for p in zone.proto.outline.polygons]
    return unary_union([p for p in polys if p is not None])


def _stroke(shape):
    try:
        return shape.attributes.stroke.width
    except AttributeError:
        return 0


@dataclass
class BoardInfo:
    layers: list          # BoardLayer values in stack order
    names: list           # display names, same order
    nets: list            # sorted net names
    origin: tuple


class KiCadAdapter:
    TIMEOUT_MS = 30000
    CLIENT_NAME = 'blind-via-stitching'

    def __init__(self, kicad=None):
        # A fixed client name lets a later run recover a commit a crashed run left open.
        self.kicad = kicad or KiCad(client_name=self.CLIENT_NAME, timeout_ms=self.TIMEOUT_MS)
        self.board = self.kicad.get_board()
        self.info = None

    BUSY_WAIT = 30.0     # seconds to wait while KiCad answers "busy"
    BUSY_STEP = 0.25

    @staticmethod
    def is_busy(error):
        return isinstance(error, ApiError) and getattr(error, 'code', None) == ApiStatusCode.AS_BUSY

    def retry(self, func, *args, **kwargs):
        """Run an API call, waiting while KiCad is busy (zone fill, open dialog, active tool)."""
        deadline = time.monotonic() + self.BUSY_WAIT
        while True:
            try:
                return func(*args, **kwargs)
            except ApiError as error:
                if not self.is_busy(error) or time.monotonic() >= deadline:
                    raise
                time.sleep(self.BUSY_STEP)

    def begin_commit(self):
        command = begin_commit_command(self.board.document)
        try:
            return Commit(self.board.client.send(command, BeginCommitResponse).id)
        except ApiError as error:
            if 'already has a commit in progress' not in str(error):
                raise
        # A crashed earlier run of this plugin (same client name) left a commit open.
        # KiCad does not check the id when dropping, so discard it and start again.
        self.drop_commit(Commit(KIID(value='')))
        return Commit(self.board.client.send(command, BeginCommitResponse).id)

    def push_commit(self, commit, message=''):
        command = end_commit_command(commit.id, CommitAction.CMA_COMMIT, message, self.board.document)
        self.board.client.send(command, EndCommitResponse)

    def drop_commit(self, commit):
        command = end_commit_command(commit.id, CommitAction.CMA_DROP, '', self.board.document)
        self.board.client.send(command, EndCommitResponse)

    def call(self, action, func, *args, **kwargs):
        try:
            return self.retry(func, *args, **kwargs)
        except ApiError as error:
            key = 'err_busy' if self.is_busy(error) else 'err_api'
            raise KiCadError(tr(key, action=tr(action), error=error)) from error

    # --- board information -------------------------------------------------
    def read_info(self):
        enabled = self.call('act_read', self.board.get_enabled_layers)
        copper = [l for l in enabled if l == BoardLayer.BL_F_Cu or l == BoardLayer.BL_B_Cu
                  or BoardLayer.Name(l).startswith('BL_In')]
        copper.sort(key=lambda l: (0 if l == BoardLayer.BL_F_Cu else 2 if l == BoardLayer.BL_B_Cu else 1, l))
        names = []
        for layer in copper:
            try:
                names.append(self.board.get_layer_name(layer))
            except Exception:
                names.append(BoardLayer.Name(layer)[3:].replace('_', '.'))
        nets = sorted({n.name for n in self.call('act_read', self.board.get_nets) if n.name})
        try:
            from kipy.proto.board.board_commands_pb2 import BoardOriginType
            o = self.board.get_origin(BoardOriginType.BOT_GRID)
            origin = (o.x, o.y)
        except Exception:
            origin = (0, 0)
        self.info = BoardInfo(copper, names, nets, origin)
        return self.info

    def netclass_defaults(self, net_name):
        """(diameter, drill, micro_diameter, micro_drill, clearance) in nm; None if unknown."""
        net = self._net(net_name)
        classes = self.call('act_read', self.board.get_netclass_for_nets, [net])
        netclass = next(iter(classes.values()), None)
        if netclass is None:
            return None
        proto = netclass.proto.board

        def stack(field):
            if not proto.HasField(field):
                return None, None
            s = getattr(proto, field)
            size = s.copper_layers[0].size.x_nm if len(s.copper_layers) else 0
            return size or None, s.drill.diameter.x_nm or None
        d, dr = stack('via_stack')
        md, mdr = stack('microvia_stack')
        clearance = netclass.clearance
        return d, dr, md, mdr, clearance

    def _net(self, name):
        net = next((n for n in self.call('act_read', self.board.get_nets) if n.name == name), None)
        if net is None:
            raise core.StitchError('err_net_missing', net=name)
        return net

    def index_of(self, layer):
        try:
            return self.info.layers.index(layer)
        except ValueError:
            return None

    # --- selection ----------------------------------------------------------
    def selection_area(self):
        items = self.call('act_selection', self.board.get_selection)
        areas, lines, count = [], [], 0
        for item in items:
            if isinstance(item, Zone):
                poly = zone_outline(item)
                if not poly.is_empty:
                    areas.append(poly)
                    count += 1
                continue
            area = shape_area(item)
            if area is not None and not area.is_empty:
                areas.append(area)
                count += 1
            elif isinstance(item, (BoardSegment, BoardArc)):
                lines.extend(shape_lines(item))
        if lines:
            merged = unary_union([LineString(l) for l in lines if len(l) >= 2])
            faces = list(polygonize(merged))
            if faces:
                areas.append(unary_union(faces))
                count += 1
        area = unary_union(areas) if areas else None
        return area, count

    # --- model --------------------------------------------------------------
    def build_model(self, params, refill=False, replace=False):
        """``replace``: ignore vias of the earlier run that placing will remove."""
        if refill:
            self.refill_zones()
        replaced = set()
        if replace:
            self.info = self.info or self.read_info()
            replaced = {v.id.value for v in self._previous(self.group_name(params))[1]}
        info = self.info or self.read_info()
        n = len(info.layers)
        net_name = params.net
        self._net(net_name)
        span = core.span_layers(params)
        span_layers = [info.layers[i] for i in span]
        model = core.BoardModel(layer_count=n)

        def add(target, index, geom):
            if geom is None or geom.is_empty:
                return
            target.setdefault(index, []).append(geom)

        net_copper, other_copper, other_zones, same_pads, keepouts = {}, {}, {}, {}, {}
        zone_areas = {}   # index -> [(priority, is_stitched_net, outline)]

        for zone in self.call('act_read', self.board.get_zones):
            if zone.is_rule_area():
                settings = zone.proto.rule_area_settings
                if not settings.keepout_vias:
                    continue
                outline = zone_outline(zone)
                for layer in zone.layers:
                    index = self.index_of(layer)
                    if index is not None:
                        add(keepouts, index, outline)
                continue
            zone_net = zone.net.name if zone.net is not None else ''
            outline = zone_outline(zone)
            for layer in zone.layers:
                index = self.index_of(layer)
                if index is not None and not outline.is_empty:
                    zone_areas.setdefault(index, []).append((zone.priority, zone_net == net_name, outline))
            for layer, shapes in zone.filled_polygons.items():
                index = self.index_of(layer)
                if index is None:
                    continue
                for pwh in shapes:
                    poly = polygon_with_holes(pwh)
                    add(net_copper if zone_net == net_name else other_zones, index, poly)

        for track in self.call('act_read', self.board.get_tracks):
            if track.net.name == net_name:
                continue
            index = self.index_of(track.layer)
            if index is None or index not in span:
                continue
            if isinstance(track, ArcTrack):
                pts = core.arc_points(_xy(track.start), _xy(track.mid), _xy(track.end))
            else:
                pts = [_xy(track.start), _xy(track.end)]
            add(other_copper, index, core.segment_geometry(pts, track.width))

        for via in self.call('act_read', self.board.get_vias):
            if via.id.value in replaced:
                continue
            drill = via.padstack.drill
            a, b = self.index_of(drill.start_layer), self.index_of(drill.end_layer)
            if via.type == ViaType.VT_THROUGH or a is None or b is None:
                a, b = 0, n - 1
            a, b = sorted((a, b))
            sizes = [l.size.x for l in via.padstack.copper_layers] or [via.drill_diameter]
            radius = max(sizes) // 2
            model.holes.append(core.Hole(via.position.x, via.position.y, via.drill_diameter // 2, a, b))
            if via.net.name == net_name:
                model.same_net_vias.append((via.position.x, via.position.y, radius, a, b))
            else:
                disk = Point(_xy(via.position)).buffer(radius, quad_segs=8)
                for index in range(max(a, span[0]), min(b, span[-1]) + 1):
                    add(other_copper, index, disk)

        pads = self.call('act_read', self.board.get_pads)
        for pad in pads:
            if pad.pad_type in (PadType.PT_PTH, PadType.PT_NPTH):
                size = pad.padstack.drill.diameter
                r = max(size.x, size.y) // 2
                if r > 0:
                    model.holes.append(core.Hole(pad.position.x, pad.position.y, r, 0, n - 1))
        # get_pad_shapes_as_polygons returns a shape for every pad on any layer asked,
        # even where the pad has no copper (e.g. back-side SMD pads on F.Cu), so keep
        # only pads really present on each layer of the span.
        present = self.pad_presence(pads, span_layers)
        for index, layer in zip(span, span_layers):
            on_layer = [p for p in pads if layer in present.get(p.id.value, ())]
            same = [p for p in on_layer if p.net.name == net_name]
            other = [p for p in on_layer if p.net.name != net_name]
            for group, target in ((other, other_copper), (same, same_pads)):
                if not group:
                    continue
                polys = self.call('act_read', self.board.get_pad_shapes_as_polygons, group, layer)
                for pwh in polys:
                    add(target, index, polygon_with_holes(pwh))

        edge_lines = []
        for shape in self.call('act_read', self.board.get_shapes):
            if shape.layer == BoardLayer.BL_Edge_Cuts:
                edge_lines.extend(shape_lines(shape))
                continue
            index = self.index_of(shape.layer)
            if index is None or index not in span:
                continue
            if shape.net is not None and shape.net.name == net_name:
                continue
            width = _stroke(shape)
            area = shape_area(shape)
            if area is not None:
                add(other_copper, index, area.buffer(width / 2) if width else area)
            for line in shape_lines(shape):
                add(other_copper, index, core.segment_geometry(line, width))

        def merge(d):
            return {k: unary_union(v) for k, v in d.items()}
        model.net_copper = merge(net_copper)
        model.other_copper = merge(other_copper)
        model.other_zones = merge(other_zones)
        model.other_zone_areas = core.other_zone_areas(zone_areas)
        model.same_net_pads = merge(same_pads)
        model.keepouts = merge(keepouts)
        if edge_lines:
            model.edges = unary_union([LineString(l) for l in edge_lines if len(l) >= 2])
            model.board = core.outline_from_edges(edge_lines)
        return model

    def pad_presence(self, pads, layers):
        """{pad id: set(copper layers where the pad has copper)} for ``layers``."""
        if not pads or not layers:
            return {}
        try:
            result = self.retry(self.board.check_padstack_presence_on_layers, pads, layers)
            return {item.id.value: {l for l, here in found.items() if here}
                    for item, found in result.items()}
        except Exception:
            # Older servers: SMD pads use their padstack layers, drilled pads every layer.
            presence = {}
            for pad in pads:
                if pad.pad_type in (PadType.PT_PTH, PadType.PT_NPTH):
                    presence[pad.id.value] = set(layers)
                else:
                    presence[pad.id.value] = set(pad.padstack.layers) & set(layers)
            return presence

    # --- zone fill -----------------------------------------------------------
    def refill_zones(self, timeout=180.0):
        # kipy's blocking poll never advances its counter, so poll here instead.
        # Ping can be answered while the board is still filling, so poll a real
        # board request until it stops returning "busy".
        self.call('act_refill', self.board.refill_zones, block=False)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(0.4)
            try:
                self.board.get_copper_layer_count()
                return
            except ApiError as error:
                if not self.is_busy(error):
                    raise KiCadError(tr('err_api', action=tr('act_refill'), error=error)) from error
            except IOError:
                continue
        raise KiCadError(tr('err_busy', action=tr('act_refill'), error='timeout'))

    # --- placement ------------------------------------------------------------
    def group_name(self, params):
        lo, hi = sorted((params.start, params.end))
        return f'{GROUP_PREFIX} {params.net} {self.info.names[lo]}-{self.info.names[hi]}'

    def _previous(self, name):
        try:
            groups = self.retry(self.board.get_groups)
        except Exception:
            return [], []
        found, ids = [], []
        for group in groups:
            if group.name == name:
                found.append(group)
                ids.extend(group.proto.items)
        if not ids:
            return found, []
        vias = [i for i in self.retry(self.board.get_items_by_id, list(ids)) if isinstance(i, Via)]
        return found, vias

    def make_via(self, x, y, params, kind, net):
        lo, hi = sorted((params.start, params.end))
        via = Via()
        via.type = KIND_TYPES[kind]
        if kind != 'through':
            via.padstack.drill.start_layer = self.info.layers[lo]
            via.padstack.drill.end_layer = self.info.layers[hi]
        via.diameter = params.diameter
        via.drill_diameter = params.drill
        via.padstack.copper_layers[0].shape = PadStackShape.PSS_CIRCLE
        via.position = Vector2.from_xy(int(x), int(y))
        via.net = net
        apply_props(via.proto.pad_stack, params)
        return via

    def place(self, params, plan, replace=True):
        net = self._net(params.net)
        name = self.group_name(params)
        vias = [self.make_via(x, y, params, plan.via_kind, net) for x, y in plan.points]
        commit = self.call('act_place', self.begin_commit)
        removed = 0
        try:
            if replace:
                groups, old = self._previous(name)
                if old:
                    self.retry(self.board.remove_items, old)
                    removed = len(old)
                if groups:
                    self.retry(self.board.remove_items, groups)
            created = self.retry(self.board.create_items, vias)
            if len(created) != len(vias):
                raise KiCadError(tr('err_created', got=len(created), want=len(vias)))
            self._check(created[0], params, plan.via_kind)
            grouped, group_error = self._make_group(name, created)
            self.retry(self.push_commit, commit, tr('undo_message', n=len(created), net=params.net))
        except Exception as error:
            try:
                self.retry(self.drop_commit, commit)
            except Exception:
                pass
            if isinstance(error, (KiCadError, core.StitchError)):
                raise
            raise KiCadError(tr('err_api', action=tr('act_place'), error=error)) from error
        if not grouped:
            # Some KiCad builds refuse a group of items created in the same commit;
            # grouping after the commit costs one extra undo step but keeps "replace" working.
            grouped, group_error = self._make_group(name, created)
            return len(created), removed, name if grouped else '', group_error, grouped
        return len(created), removed, name, group_error, False

    def _make_group(self, name, items):
        group = Group()
        group.proto.id.value = str(uuid4())
        group.proto.name = name
        group.items = items
        command = CreateItems()
        command.header.document.CopyFrom(self.board.document)
        command.items.append(pack_any(group.proto))
        try:
            # kicad-python unwraps the echoed item even if KiCad rejected it.
            response = self.retry(self.board.client.send, command, CreateItemsResponse)
        except ApiError as error:
            return False, str(error)
        if not response.created_items:
            return False, 'no group returned'
        status = response.created_items[0].status
        return status.code == ItemStatusCode.ISC_OK, status.error_message

    def _check(self, via, params, kind):
        lo, hi = sorted((params.start, params.end))
        want = (self.info.layers[0], self.info.layers[-1]) if kind == 'through' else \
            (self.info.layers[lo], self.info.layers[hi])
        drill = via.padstack.drill
        got = tuple(sorted((drill.start_layer, drill.end_layer), key=self.index_of_safe))
        if got != want:
            detail = f'{BoardLayer.Name(got[0])}-{BoardLayer.Name(got[1])}'
            raise KiCadError(tr('err_via_layers', detail=detail))
        wrong = prop_mismatches(via.proto.pad_stack, params)
        if wrong:
            raise KiCadError(tr('err_via_props', detail=', '.join(tr('prop_' + w) for w in wrong)))

    def index_of_safe(self, layer):
        index = self.index_of(layer)
        return -1 if index is None else index

    # --- existing vias ------------------------------------------------------
    def via_kind_of(self, via, a, b):
        kind = {ViaType.VT_THROUGH: 'through', ViaType.VT_BLIND: 'blind',
                ViaType.VT_BURIED: 'buried', ViaType.VT_MICRO: 'micro'}.get(via.type)
        return kind or core.via_kind(a, b, len(self.info.layers))

    def read_vias(self):
        """(records, {id: Via}) for every via on the board."""
        info = self.info or self.read_info()
        n = len(info.layers)
        records, objects = [], {}
        for via in self.call('act_read', self.board.get_vias):
            drill = via.padstack.drill
            a, b = self.index_of(drill.start_layer), self.index_of(drill.end_layer)
            if via.type == ViaType.VT_THROUGH or a is None or b is None:
                a, b = 0, n - 1
            a, b = sorted((a, b))
            sizes = [l.size.x for l in via.padstack.copper_layers] or [via.drill_diameter]
            key = via.id.value
            objects[key] = via
            records.append(core.ViaRecord(key, via.position.x, via.position.y, max(sizes) // 2,
                                          via.net.name, a, b, self.via_kind_of(via, a, b), via.locked,
                                          via.drill_diameter))
        return records, objects

    def board_outline(self):
        lines = []
        for shape in self.call('act_read', self.board.get_shapes):
            if shape.layer == BoardLayer.BL_Edge_Cuts:
                lines.extend(shape_lines(shape))
        return core.outline_from_edges(lines) if lines else None

    def selected_via_ids(self):
        items = self.call('act_selection', self.board.get_selection)
        return {i.id.value for i in items if isinstance(i, Via)}

    def select_vias(self, vias):
        self.call('act_selection', self.board.clear_selection)
        if vias:
            self.call('act_selection', self.board.add_to_selection, list(vias))

    def update_vias(self, vias, changes):
        """Apply core.ViaChanges to existing vias in one undo step; verify what KiCad kept."""
        ids = [v.id for v in vias]
        alive = [i for i in self.call('act_read', self.board.get_items_by_id, ids) if isinstance(i, Via)]
        if not alive:
            return 0
        values = dict(changes.props)
        for via in alive:
            if changes.diameter is not None:
                via.diameter = changes.diameter   # also makes the padstack "normal"
            if changes.drill is not None:
                via.drill_diameter = changes.drill
            write_props(via.proto.pad_stack, values, changes.annular)
        commit = self.call('act_update', self.begin_commit)
        try:
            updated = self.retry(self.board.update_items, alive)
            if len(updated) != len(alive):
                raise KiCadError(tr('err_created', got=len(updated), want=len(alive)))
            for via in updated:
                wrong = wrong_props(via.proto.pad_stack, values, changes.annular)
                if changes.diameter is not None and via.padstack.copper_layers[0].size.x != changes.diameter:
                    wrong.append('diameter')
                if changes.drill is not None and via.drill_diameter != changes.drill:
                    wrong.append('drill')
                if wrong:
                    raise KiCadError(tr('err_via_props', detail=', '.join(
                        tr(w if w in ('diameter', 'drill') else 'prop_' + w) for w in wrong)))
            self.retry(self.push_commit, commit, tr('undo_update', n=len(updated)))
        except Exception as error:
            try:
                self.retry(self.drop_commit, commit)
            except Exception:
                pass
            if isinstance(error, KiCadError):
                raise
            raise KiCadError(tr('err_api', action=tr('act_update'), error=error)) from error
        return len(updated)

    def delete_vias(self, vias):
        """Remove vias (and stitching groups left empty) in one undo step."""
        ids = [v.id for v in vias]
        alive = [i for i in self.call('act_read', self.board.get_items_by_id, ids) if isinstance(i, Via)]
        if not alive:
            return 0
        gone = {v.id.value for v in alive}
        empty_groups = []
        try:
            for group in self.retry(self.board.get_groups):
                members = {k.value for k in group.proto.items}
                if group.name.startswith(GROUP_PREFIX) and members and members <= gone:
                    empty_groups.append(group)
        except Exception:
            pass  # unrelated broken groups must not block deletion
        commit = self.call('act_delete', self.begin_commit)
        try:
            self.retry(self.board.remove_items, alive)
            if empty_groups:
                try:
                    self.retry(self.board.remove_items, empty_groups)
                except ApiError:
                    pass
            self.retry(self.push_commit, commit, tr('undo_delete', n=len(alive)))
        except Exception as error:
            try:
                self.retry(self.drop_commit, commit)
            except Exception:
                pass
            raise KiCadError(tr('err_api', action=tr('act_delete'), error=error)) from error
        return len(alive)
