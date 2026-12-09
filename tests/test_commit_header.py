"""Commits name their PCB document (needed when several KiCad editors are open)."""
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugins'))
try:
    import adapter  # noqa: E402
    from google.protobuf.internal.decoder import _DecodeVarint  # noqa: E402
    from kipy.proto.common.commands.editor_commands_pb2 import CommitAction  # noqa: E402
    from kipy.proto.common.types.base_types_pb2 import (DocumentSpecifier, DocumentType,  # noqa: E402
                                                        ItemHeader, KIID)
except ImportError:  # kicad-python not installed
    adapter = None


def fields(data):
    """{field number: [raw length-delimited bytes]} of a serialised message."""
    out, pos = {}, 0
    while pos < len(data):
        key, pos = _DecodeVarint(data, pos)
        number, wire = key >> 3, key & 7
        if wire == 2:
            size, pos = _DecodeVarint(data, pos)
            out.setdefault(number, []).append(data[pos:pos + size])
            pos += size
        elif wire == 0:
            value, pos = _DecodeVarint(data, pos)
            out.setdefault(number, []).append(value)
        else:
            raise AssertionError(f'unexpected wire type {wire}')
    return out


@unittest.skipIf(adapter is None, 'kicad-python not installed')
class CommitHeaderTests(unittest.TestCase):
    def setUp(self):
        self.doc = DocumentSpecifier(type=DocumentType.DOCTYPE_PCB, board_filename='board.kicad_pcb')

    def header_document(self, raw):
        header = ItemHeader.FromString(raw)
        return header.document

    def test_begin_commit_carries_header_field_1(self):
        data = adapter.begin_commit_command(self.doc).SerializeToString()
        parsed = fields(data)
        self.assertEqual(list(parsed), [1])
        self.assertEqual(self.header_document(parsed[1][0]), self.doc)

    def test_end_commit_keeps_fields_and_adds_header_field_4(self):
        cid = KIID(value='1234')
        data = adapter.end_commit_command(cid, CommitAction.CMA_COMMIT, 'msg', self.doc).SerializeToString()
        parsed = fields(data)
        self.assertEqual(KIID.FromString(parsed[1][0]).value, '1234')
        self.assertEqual(parsed[2], [CommitAction.CMA_COMMIT])
        self.assertEqual(parsed[3], [b'msg'])
        self.assertEqual(self.header_document(parsed[4][0]), self.doc)

    def test_adapter_sends_header_commits(self):
        sent = []

        class Client:
            def send(self, command, response):
                sent.append(command)
                return SimpleNamespace(id=KIID(value='c1'))
        a = adapter.KiCadAdapter.__new__(adapter.KiCadAdapter)
        a.board = SimpleNamespace(document=self.doc, client=Client())
        commit = a.begin_commit()
        a.push_commit(commit, 'done')
        a.drop_commit(commit)
        self.assertEqual([4 in fields(c.SerializeToString()) or 1 in fields(c.SerializeToString())
                          for c in sent], [True, True, True])
        self.assertEqual(fields(sent[1].SerializeToString())[2], [CommitAction.CMA_COMMIT])
        self.assertEqual(fields(sent[2].SerializeToString())[2], [CommitAction.CMA_DROP])


@unittest.skipIf(adapter is None, 'kicad-python not installed')
class StaleCommitTests(unittest.TestCase):
    def test_left_open_commit_is_dropped_then_begun_again(self):
        from kipy.errors import ApiError
        sent = []

        class Client:
            def __init__(self):
                self.open = True   # an earlier crashed run left a commit open

            def send(self, command, response):
                sent.append(type(command).__name__ + ':' + str(getattr(command, 'action', '')))
                if type(command).__name__ == 'BeginCommit':
                    if self.open:
                        raise ApiError('the client blind-via-stitching already has a commit in progress')
                    return SimpleNamespace(id=KIID(value='new'))
                self.open = False
                return None
        a = adapter.KiCadAdapter.__new__(adapter.KiCadAdapter)
        a.board = SimpleNamespace(document=DocumentSpecifier(board_filename='b.kicad_pcb'), client=Client())
        commit = a.begin_commit()
        self.assertEqual(commit.id.value, 'new')
        self.assertEqual(sent, ['BeginCommit:', f'EndCommit:{CommitAction.CMA_DROP}', 'BeginCommit:'])


if __name__ == '__main__':
    unittest.main()
