"""Changing properties of existing vias."""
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


def record(radius=300_000, drill=300_000):
    return core.ViaRecord('a', 0, 0, radius, 'GND', 0, 1, 'blind', False, drill)


class CheckChangesTests(unittest.TestCase):
    def test_nothing_to_change(self):
        self.assertEqual(core.check_changes(core.ViaChanges(), [record()]), 'err_no_changes')

    def test_drill_against_existing_and_new_diameter(self):
        rec = [record(radius=300_000, drill=300_000)]           # 0.6 / 0.3
        self.assertIsNone(core.check_changes(core.ViaChanges(drill=500_000), rec))
        self.assertEqual(core.check_changes(core.ViaChanges(drill=600_000), rec), 'err_drill')
        self.assertEqual(core.check_changes(core.ViaChanges(diameter=250_000), rec), 'err_drill')
        self.assertIsNone(core.check_changes(core.ViaChanges(diameter=450_000, drill=200_000), rec))

    def test_props_only(self):
        changes = core.ViaChanges(props=(('filling', 'yes'),))
        self.assertIsNone(core.check_changes(changes, [record()]))
        bad = core.ViaChanges(props=(('filling', 'maybe'),))
        self.assertEqual(core.check_changes(bad, [record()]), 'err_props')


class FakeBoard:
    def __init__(self, vias, keep=True):
        self.vias, self.keep, self.log = vias, keep, []

    def get_items_by_id(self, ids):
        return [Via(v.proto) for v in self.vias]

    @property
    def document(self):
        from kipy.proto.common.types.base_types_pb2 import DocumentSpecifier
        return DocumentSpecifier(board_filename='board.kicad_pcb')

    @property
    def client(self):
        board = self

        class Client:
            def send(self, command, response):
                from kipy.proto.common.commands.editor_commands_pb2 import CommitAction, EndCommit
                from kipy.proto.common.types.base_types_pb2 import KIID
                if isinstance(command, EndCommit):
                    board.log.append('push' if command.action == CommitAction.CMA_COMMIT else 'drop')
                    return None
                board.log.append('begin')
                from types import SimpleNamespace
                return SimpleNamespace(id=KIID(value='c'))
        return Client()

    def update_items(self, items):
        self.log.append('update')
        result = [Via(v.proto) for v in items]
        if not self.keep:  # simulate KiCad ignoring the filling field
            for v in result:
                v.proto.pad_stack.drill.filled = bt.VDFM_FROM_DESIGN_RULES
        return result


@unittest.skipIf(adapter is None, 'kicad-python not installed')
class UpdateViasTests(unittest.TestCase):
    def via(self):
        v = Via()
        v.diameter, v.drill_diameter = 600_000, 300_000
        v.proto.pad_stack.front_outer_layers.solder_mask_mode = bt.SMM_UNMASKED
        return v

    def make(self, board):
        a = adapter.KiCadAdapter.__new__(adapter.KiCadAdapter)
        a.board = board
        return a

    def test_only_changed_fields_are_written(self):
        v = self.via()
        board = FakeBoard([v])
        sent = []
        original = board.update_items
        board.update_items = lambda items: sent.extend(items) or original(items)
        changes = core.ViaChanges(drill=200_000, props=(('filling', 'yes'),), annular='remove')
        self.assertEqual(self.make(board).update_vias([v], changes), 1)
        ps = sent[0].proto.pad_stack
        self.assertEqual(ps.drill.filled, bt.VDFM_FILLED)
        self.assertEqual(ps.unconnected_layer_removal, bt.ULR_REMOVE)
        self.assertEqual(sent[0].drill_diameter, 200_000)
        self.assertEqual(sent[0].padstack.copper_layers[0].size.x, 600_000)    # diameter kept
        self.assertEqual(ps.front_outer_layers.solder_mask_mode, bt.SMM_UNMASKED)  # untouched
        self.assertEqual(board.log, ['begin', 'update', 'push'])

    def test_rollback_when_kicad_drops_a_value(self):
        v = self.via()
        board = FakeBoard([v], keep=False)
        with self.assertRaises(adapter.KiCadError):
            self.make(board).update_vias([v], core.ViaChanges(props=(('filling', 'yes'),)))
        self.assertEqual(board.log, ['begin', 'update', 'drop'])


if __name__ == '__main__':
    unittest.main()
