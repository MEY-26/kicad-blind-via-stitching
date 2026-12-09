"""KiCad 'busy' answers are waited out instead of shown as errors."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugins'))
try:
    import adapter  # noqa: E402
    from kipy.errors import ApiError  # noqa: E402
    from kipy.proto.common import ApiStatusCode  # noqa: E402
except ImportError:  # kicad-python not installed
    adapter = None


def busy():
    return ApiError('KiCad is busy', code=ApiStatusCode.AS_BUSY)


@unittest.skipIf(adapter is None, 'kicad-python not installed')
class BusyTests(unittest.TestCase):
    def make(self, wait=1.0):
        a = adapter.KiCadAdapter.__new__(adapter.KiCadAdapter)
        a.BUSY_WAIT, a.BUSY_STEP = wait, 0.01
        return a

    def test_retries_until_kicad_answers(self):
        answers = [busy(), busy(), 'ok']

        def call():
            item = answers.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        self.assertEqual(self.make().call('act_read', call), 'ok')
        self.assertEqual(answers, [])

    def test_gives_clear_message_when_busy_too_long(self):
        def call():
            raise busy()
        with self.assertRaises(adapter.KiCadError) as ctx:
            self.make(wait=0.05).call('act_read', call)
        self.assertIn('Esc', str(ctx.exception))

    def test_other_errors_are_not_retried(self):
        calls = []

        def call():
            calls.append(1)
            raise ApiError('bad request', code=ApiStatusCode.AS_BAD_REQUEST)
        with self.assertRaises(adapter.KiCadError):
            self.make().call('act_read', call)
        self.assertEqual(len(calls), 1)


if __name__ == '__main__':
    unittest.main()
