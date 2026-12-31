import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "static"


class TestWebPage(unittest.TestCase):
    """The script and the page must agree on element ids"""

    def test_script_ids_exist_in_page(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        script = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
        page_ids = set(re.findall(r'id="([^"]+)"', html))
        used_ids = set(re.findall(r"getElementById\('([^']+)'\)", script))
        self.assertTrue(used_ids)
        self.assertEqual(used_ids - page_ids, set())


if __name__ == '__main__':
    unittest.main()
