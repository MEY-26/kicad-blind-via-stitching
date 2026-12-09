"""Pad presence filtering: back-side SMD pads must not block front blind vias."""
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugins'))
try:
    import adapter  # noqa: E402
    from kipy.board_types import PadType  # noqa: E402
    from kipy.proto.board.board_types_pb2 import BoardLayer  # noqa: E402
except ImportError:  # kicad-python not installed
    adapter = None

F, IN1, B = (BoardLayer.BL_F_Cu, BoardLayer.BL_In1_Cu, BoardLayer.BL_B_Cu) if adapter else (0, 0, 0)


def pad(key, kind, layers):
    return SimpleNamespace(id=SimpleNamespace(value=key), pad_type=kind,
                           padstack=SimpleNamespace(layers=layers))


@unittest.skipIf(adapter is None, 'kicad-python not installed')
class PadPresenceTests(unittest.TestCase):
    def make(self, board):
        a = adapter.KiCadAdapter.__new__(adapter.KiCadAdapter)
        a.board = board
        return a

    def test_uses_kicad_presence(self):
        back = pad('b', PadType.PT_SMD, [B])
        front = pad('f', PadType.PT_SMD, [F])
        board = SimpleNamespace(check_padstack_presence_on_layers=lambda items, layers: {
            back: {F: False, IN1: False}, front: {F: True, IN1: False}})
        result = self.make(board).pad_presence([back, front], [F, IN1])
        self.assertEqual(result, {'b': set(), 'f': {F}})

    def test_fallback_without_presence_api(self):
        def broken(*_):
            raise RuntimeError('old server')
        back = pad('b', PadType.PT_SMD, [B])
        front = pad('f', PadType.PT_SMD, [F])
        tht = pad('t', PadType.PT_PTH, [])
        board = SimpleNamespace(check_padstack_presence_on_layers=broken)
        result = self.make(board).pad_presence([back, front, tht], [F, IN1])
        self.assertEqual(result, {'b': set(), 'f': {F}, 't': {F, IN1}})


if __name__ == '__main__':
    unittest.main()
