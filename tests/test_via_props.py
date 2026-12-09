"""Via protection / annular-ring properties are written to the via padstack."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugins'))
import core  # noqa: E402

try:
    import adapter  # noqa: E402
    from kipy.board_types import Via  # noqa: E402
    from kipy.proto.board import board_types_pb2 as bt  # noqa: E402
except ImportError:  # kicad-python not installed
    adapter = None


def params(**kw):
    base = dict(net='GND', start=0, end=1, diameter=450_000, drill=200_000,
                spacing_x=1_500_000, spacing_y=1_500_000)
    base.update(kw)
    return core.Params(**base)


class PropParamTests(unittest.TestCase):
    def test_defaults_follow_board_stackup(self):
        p = params()
        self.assertEqual({n: p.prop(n) for n in core.VIA_PROPS}, {n: 'rules' for n in core.VIA_PROPS})
        self.assertEqual(p.annular, 'keep')

    def test_invalid_values_rejected(self):
        keys = [k for k, _ in core.validate(params(props=(('capping', 'maybe'),)), 4)]
        self.assertIn('err_props', keys)
        keys = [k for k, _ in core.validate(params(annular='some'), 4)]
        self.assertIn('err_props', keys)


@unittest.skipIf(adapter is None, 'kicad-python not installed')
class PadstackWriteTests(unittest.TestCase):
    def test_every_property_reaches_the_proto(self):
        p = params(props=(('front_tenting', 'yes'), ('back_tenting', 'no'), ('front_covering', 'yes'),
                          ('back_covering', 'no'), ('front_plugging', 'yes'), ('back_plugging', 'no'),
                          ('capping', 'yes'), ('filling', 'no')), annular='remove_except_ends')
        via = Via()
        adapter.apply_props(via.proto.pad_stack, p)
        ps = via.proto.pad_stack
        self.assertEqual(ps.front_outer_layers.solder_mask_mode, bt.SMM_MASKED)
        self.assertEqual(ps.back_outer_layers.solder_mask_mode, bt.SMM_UNMASKED)
        self.assertEqual(ps.front_outer_layers.covering_mode, bt.VCM_COVERED)
        self.assertEqual(ps.back_outer_layers.covering_mode, bt.VCM_UNCOVERED)
        self.assertEqual(ps.front_outer_layers.plugging_mode, bt.VPM_PLUGGED)
        self.assertEqual(ps.back_outer_layers.plugging_mode, bt.VPM_UNPLUGGED)
        self.assertEqual(ps.drill.capped, bt.VDCM_CAPPED)
        self.assertEqual(ps.drill.filled, bt.VDFM_UNFILLED)
        self.assertEqual(ps.unconnected_layer_removal, bt.ULR_REMOVE_EXCEPT_START_AND_END)
        self.assertEqual(adapter.prop_mismatches(ps, p), [])

    def test_rules_written_explicitly_and_mismatch_detected(self):
        via = Via()
        adapter.apply_props(via.proto.pad_stack, params())
        ps = via.proto.pad_stack
        self.assertEqual(ps.drill.filled, bt.VDFM_FROM_DESIGN_RULES)
        self.assertEqual(ps.front_outer_layers.solder_mask_mode, bt.SMM_FROM_DESIGN_RULES)
        ps.drill.capped = bt.VDCM_CAPPED  # as if KiCad changed it
        self.assertEqual(adapter.prop_mismatches(ps, params()), ['capping'])

    def test_unset_ipc_overrides_follow_rules_but_do_not_match_explicit_values(self):
        ps = Via().proto.pad_stack
        self.assertEqual(adapter.prop_mismatches(ps, params()), [])
        self.assertEqual(
            adapter.prop_mismatches(ps, params(props=(('front_tenting', 'yes'), ('filling', 'no')))),
            ['front_tenting', 'filling'],
        )


if __name__ == '__main__':
    unittest.main()
