import unittest
from nd287_app import precheck


class T(unittest.TestCase):
    def test_changed_not_ok(self):
        out = precheck.checks(nd_ok=True, nd_dummy=False, missing=[], model="X", has_conditions="changed")
        txt = " ".join(o["text"] for o in out)
        self.assertNotIn("登録から入りました", txt)
        self.assertIn("手で変えてあります", txt)
