import re
import string
import sys
import tempfile
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'plugins'
sys.path.insert(0, str(ROOT))
import core  # noqa: E402
import i18n  # noqa: E402


def fields(text):
    return {f for _, f, _, _ in string.Formatter().parse(text) if f}


class I18nTests(unittest.TestCase):
    def test_both_languages_share_placeholders(self):
        for key, (en, tr) in i18n.MESSAGES.items():
            self.assertTrue(en and tr, key)
            self.assertEqual(fields(en), fields(tr), key)

    def test_every_used_key_exists(self):
        used = set()
        for name in ('gui.py', 'adapter.py', 'core.py', 'main.py'):
            text = (ROOT / name).read_text(encoding='utf-8')
            used |= set(re.findall(r"tr\('([a-z_]+)'\s*[,)]", text))
            used |= set(re.findall(r"StitchError\('([a-z_]+)'", text))
            used |= set(re.findall(r"\('((?:err|warn)_[a-z_]+)', \{", text))
        used |= {'pat_' + v for v in core.PATTERNS}
        used |= {'area_' + v for v in core.AREAS}
        used |= {'req_' + v for v in core.REQUIRE}
        used |= {'kind_' + v for v in core.KINDS} | {'scope_' + v for v in core.SCOPES}
        used |= {'prop_' + v for v in core.VIA_PROPS} | {'val_' + v for v in core.PROP_VALUES}
        used |= {'ann_' + v for v in core.ANNULAR} | {'prop_annular'}
        used |= {'prop_' + v for v in ('tenting', 'covering', 'plugging', 'capping', 'filling')}
        self.assertEqual(sorted(used - set(i18n.MESSAGES)), [])

    def test_language_switch(self):
        self.assertEqual(i18n.tr('place', 'en'), 'Place vias')
        self.assertEqual(i18n.tr('place', 'tr'), 'Viaları yerleştir')
        self.assertIn('5', i18n.tr('selection_count', 'tr', n=5))

    def test_preferences_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'p.json'
            i18n.write_preferences({'language': 'tr'}, path)
            self.assertEqual(i18n.read_preferences(path)['language'], 'tr')
            path.write_text('{bad', encoding='utf-8')
            self.assertEqual(i18n.read_preferences(path), {})


if __name__ == '__main__':
    unittest.main()
