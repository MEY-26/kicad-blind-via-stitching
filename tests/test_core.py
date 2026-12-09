import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugins'))
import core  # noqa: E402
from shapely.geometry import LineString, Point, box  # noqa: E402

MM = core.NM


def params(**kw):
    base = dict(net='GND', start=0, end=1, diameter=core.mm(0.5), drill=core.mm(0.25),
                spacing_x=core.mm(2), spacing_y=core.mm(2), copper_clearance=core.mm(0.2),
                hole_clearance=core.mm(0.25), edge_clearance=core.mm(0.5))
    base.update(kw)
    return core.Params(**base)


def model(layers=4, copper=None):
    plane = box(0, 0, 20 * MM, 20 * MM)
    m = core.BoardModel(layer_count=layers)
    for i in range(layers):
        m.net_copper[i] = plane if copper is None else copper.get(i, plane)
    return m


def min_gap(points):
    return min(Point(a).distance(Point(b)) for i, a in enumerate(points) for b in points[i + 1:])


class ViaKindTests(unittest.TestCase):
    def test_kind_follows_span(self):
        self.assertEqual(core.via_kind(0, 3, 4), 'through')
        self.assertEqual(core.via_kind(0, 1, 4), 'blind')
        self.assertEqual(core.via_kind(3, 2, 4), 'blind')
        self.assertEqual(core.via_kind(1, 2, 4), 'buried')
        self.assertEqual(core.via_kind(0, 1, 4, micro=True), 'micro')


class ValidationTests(unittest.TestCase):
    def keys(self, **kw):
        return [k for k, _ in core.validate(params(**kw), 4)]

    def test_valid(self):
        self.assertEqual(self.keys(), [])

    def test_errors(self):
        self.assertIn('err_span_same', self.keys(end=0))
        self.assertIn('err_drill', self.keys(drill=core.mm(0.5)))
        self.assertIn('err_spacing_overlap', self.keys(spacing_x=core.mm(0.3)))
        self.assertIn('err_spacing_hole', self.keys(spacing_x=core.mm(0.52), spacing_y=core.mm(0.52), hole_clearance=core.mm(0.3)))
        self.assertIn('err_copper_none', self.keys(require='none'))
        self.assertIn('err_span_range', self.keys(end=7))


class PlanTests(unittest.TestCase):
    def test_grid_is_anchored_to_origin_and_inside_copper(self):
        plan = core.plan(model(), params())
        self.assertTrue(plan.points)
        inner = box(0.25 * MM, 0.25 * MM, 19.75 * MM, 19.75 * MM)
        for x, y in plan.points:
            self.assertEqual(x % (2 * MM), 0)
            self.assertEqual(y % (2 * MM), 0)
            self.assertTrue(inner.contains(Point(x, y)))
        self.assertEqual(plan.via_kind, 'blind')

    def test_ends_only_ignores_inner_layer_copper(self):
        m = model(copper={1: box(0, 0, 10 * MM, 20 * MM)})
        ends = core.plan(m, params(start=0, end=3, require='ends'))
        every = core.plan(m, params(start=0, end=3, require='all'))
        self.assertGreater(len(ends.points), len(every.points))
        self.assertTrue(all(x < 10 * MM for x, _ in every.points))

    def test_missing_copper_reports_layers(self):
        m = model()
        del m.net_copper[1]
        with self.assertRaises(core.StitchError) as ctx:
            core.plan(m, params())
        self.assertEqual(ctx.exception.key, 'err_no_copper')
        self.assertEqual(ctx.exception.values['layers'], [1])

    def test_other_net_track_only_blocks_inside_span(self):
        m = model()
        m.other_copper[3] = LineString([(0, 10 * MM), (20 * MM, 10 * MM)]).buffer(0.1 * MM)
        clear = core.plan(m, params(start=0, end=1))
        blocked = core.plan(m, params(start=0, end=3))
        self.assertTrue(any(y == 10 * MM for _, y in clear.points))
        self.assertFalse(any(abs(y - 10 * MM) < 0.55 * MM for _, y in blocked.points))

    def test_hole_clearance_respects_drill_span(self):
        m = model()
        m.holes.append(core.Hole(10 * MM, 10 * MM, int(0.15 * MM), 2, 3))  # buried 2-3
        shallow = core.plan(m, params(start=0, end=1))
        deep = core.plan(m, params(start=0, end=2))
        self.assertIn((10 * MM, 10 * MM), shallow.points)
        self.assertNotIn((10 * MM, 10 * MM), deep.points)

    def test_keepout_and_same_net_via(self):
        m = model()
        m.keepouts[0] = box(0, 0, 10 * MM, 20 * MM)
        m.same_net_vias.append((14 * MM, 14 * MM, int(0.3 * MM)))
        plan = core.plan(m, params())
        self.assertTrue(all(x > 10 * MM for x, _ in plan.points))
        self.assertNotIn((14 * MM, 14 * MM), plan.points)

    def test_hexagonal_rows_are_offset(self):
        plan = core.plan(model(), params(pattern='hexagonal'))
        rows = {}
        for x, y in plan.points:
            rows.setdefault(y, []).append(x)
        firsts = {min(v) % (2 * MM) for v in rows.values()}
        self.assertEqual(firsts, {0, 1 * MM})
        self.assertGreaterEqual(min_gap(plan.points), 2 * MM - 2)

    def test_perimeter_fence_follows_outline(self):
        sel = box(2 * MM, 2 * MM, 18 * MM, 18 * MM)
        plan = core.plan(model(), params(pattern='perimeter', area='selection'), sel)
        ring = sel.buffer(-0.25 * MM).exterior
        for p in plan.points:
            self.assertLess(ring.distance(Point(p)), 0.1 * MM)
        self.assertGreaterEqual(min_gap(plan.points), 0.5 * MM)
        self.assertGreaterEqual(len(plan.points), 28)

    def test_perimeter_grid_adds_inner_points_without_crowding(self):
        sel = box(2 * MM, 2 * MM, 18 * MM, 18 * MM)
        fence = core.plan(model(), params(pattern='perimeter', area='selection'), sel)
        both = core.plan(model(), params(pattern='perimeter_grid', area='selection'), sel)
        self.assertGreater(len(both.points), len(fence.points))
        self.assertGreaterEqual(min_gap(both.points), 0.5 * MM - 1)

    def test_selection_without_copper_requirement_and_board_edge(self):
        m = core.BoardModel(layer_count=4)
        m.board = box(0, 0, 10 * MM, 10 * MM)
        m.edges = m.board.exterior
        sel = box(-5 * MM, -5 * MM, 15 * MM, 15 * MM)
        plan = core.plan(m, params(area='selection', require='none', start=1, end=2), sel)
        self.assertEqual(plan.via_kind, 'buried')
        self.assertTrue(plan.points)
        for p in plan.points:
            self.assertGreaterEqual(m.board.exterior.distance(Point(p)), 0.75 * MM - 1)

    def test_board_outline_with_cutout(self):
        lines = [[(0, 0), (10 * MM, 0), (10 * MM, 10 * MM), (0, 10 * MM), (0, 0)],
                 [(4 * MM, 4 * MM), (6 * MM, 4 * MM), (6 * MM, 6 * MM), (4 * MM, 6 * MM), (4 * MM, 4 * MM)]]
        board = core.outline_from_edges(lines)
        self.assertAlmostEqual(board.area, 96 * MM * MM, delta=1)

    def test_arc_points_follow_mid(self):
        upper = core.arc_points((10, 0), (0, 10), (-10, 0), max_error=0.5)
        lower = core.arc_points((10, 0), (0, -10), (-10, 0), max_error=0.5)
        self.assertTrue(all(y >= -1e-6 for _, y in upper))
        self.assertTrue(all(y <= 1e-6 for _, y in lower))


class OtherNetZoneTests(unittest.TestCase):
    def test_end_layer_zone_of_other_net_is_always_avoided(self):
        m = model(layers=6)
        pour = box(8 * MM, 8 * MM, 12 * MM, 12 * MM)                 # 12V pour on B.Cu
        m.other_zone_areas = core.other_zone_areas({5: [(16, False, pour)]})
        m.board = box(0, 0, 20 * MM, 20 * MM)
        plan = core.plan(m, params(start=5, end=4, area='board', require='none',
                                   avoid_other_zones=False),)
        self.assertFalse(any(pour.buffer(0.45 * MM).contains(Point(p)) for p in plan.points))

    def test_inner_layer_planes_optional(self):
        m = model(layers=6)
        plane = box(0, 0, 20 * MM, 10 * MM)                          # other-net plane on In2
        m.other_zone_areas = core.other_zone_areas({2: [(0, False, plane)]})
        through_planes = core.plan(m, params(start=0, end=3, avoid_other_zones=False))
        avoided = core.plan(m, params(start=0, end=3, avoid_other_zones=True))
        self.assertTrue(any(y < 10 * MM for _, y in through_planes.points))
        self.assertFalse(any(y < 10.4 * MM for _, y in avoided.points))

    def test_higher_priority_own_zone_wins(self):
        other = box(0, 0, 20 * MM, 20 * MM)
        own = box(0, 0, 10 * MM, 20 * MM)
        low = core.other_zone_areas({5: [(1, False, other), (5, True, own)]})[5]
        high = core.other_zone_areas({5: [(9, False, other), (5, True, own)]})[5]
        self.assertAlmostEqual(low.area, 200 * MM * MM, delta=1)
        self.assertAlmostEqual(high.area, 400 * MM * MM, delta=1)


class StackedBlindViaTests(unittest.TestCase):
    def test_same_net_vias_only_block_overlapping_spans(self):
        m = model(layers=6)
        # existing GND blind via F.Cu-In1.Cu with its drill, at a grid point
        m.same_net_vias.append((10 * MM, 10 * MM, int(0.225 * MM), 0, 1))
        m.holes.append(core.Hole(10 * MM, 10 * MM, int(0.1 * MM), 0, 1))
        back = core.plan(m, params(start=5, end=4))      # In4.Cu-B.Cu
        front = core.plan(m, params(start=0, end=1))     # same span: blocked
        overlap = core.plan(m, params(start=1, end=2))   # shares In1.Cu: blocked
        self.assertIn((10 * MM, 10 * MM), back.points)
        self.assertNotIn((10 * MM, 10 * MM), front.points)
        self.assertNotIn((10 * MM, 10 * MM), overlap.points)

    def test_old_three_field_entries_still_block(self):
        m = model(layers=6)
        m.same_net_vias.append((10 * MM, 10 * MM, int(0.225 * MM)))
        self.assertNotIn((10 * MM, 10 * MM), core.plan(m, params(start=5, end=4)).points)


class ExistingViaTests(unittest.TestCase):
    def setUp(self):
        R = core.ViaRecord
        self.records = [
            R('a', 1 * MM, 1 * MM, 200_000, 'GND', 0, 1, 'blind', False),      # GND F-In1 blind
            R('b', 5 * MM, 5 * MM, 200_000, 'GND', 0, 1, 'blind', True),       # locked
            R('c', 9 * MM, 9 * MM, 200_000, 'GND', 0, 3, 'through', False),
            R('d', 2 * MM, 2 * MM, 200_000, 'VCC', 0, 1, 'blind', False),
            R('e', 3 * MM, 3 * MM, 200_000, 'GND', 1, 2, 'buried', False),
            R('f', 4 * MM, 4 * MM, 200_000, 'GND', 0, 1, 'micro', False),
        ]

    def ids(self, flt, **kw):
        return [r.id for r in core.match_vias(self.records, flt, **kw)]

    def test_net_and_exact_span(self):
        self.assertEqual(self.ids(core.ViaFilter('GND', 0, 1)), ['a', 'f'])
        self.assertEqual(self.ids(core.ViaFilter('GND', 1, 0)), ['a', 'f'])  # order-insensitive

    def test_kind_and_locked(self):
        self.assertEqual(self.ids(core.ViaFilter('GND', 0, 1, 'blind')), ['a'])
        self.assertEqual(self.ids(core.ViaFilter('GND', 0, 1, 'blind', True)), ['a', 'b'])

    def test_any_net_any_span(self):
        self.assertEqual(self.ids(core.ViaFilter('', -1, -1)), ['a', 'c', 'd', 'e', 'f'])

    def test_area_and_selection(self):
        area = box(0, 0, 3.5 * MM, 3.5 * MM)
        self.assertEqual(self.ids(core.ViaFilter('', -1, -1), area=area), ['a', 'd', 'e'])
        self.assertEqual(self.ids(core.ViaFilter('GND', -1, -1), selected_ids={'c', 'd'}), ['c'])


if __name__ == '__main__':
    unittest.main()
