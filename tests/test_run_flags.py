import unittest
from nd287_app import experiment_ops as E


class C:
    def __init__(self, r):
        self.r = r

    def call(self, cmd, *a):
        assert cmd == "run_flags"
        if isinstance(self.r, Exception):
            raise self.r
        return self.r


class TestRunFlags(unittest.TestCase):
    def test_single_block_is_named(self):
        on, unk, _ = E.run_flags(C({"sbk": True, "dry": False, "mlk": False, "skip": False}))
        self.assertEqual(on, ["シングルブロック"])
        self.assertFalse(unk)

    def test_unreadable_is_unknown_not_on(self):
        on, unk, _ = E.run_flags(C(RuntimeError("x")))
        self.assertEqual(on, [])
        self.assertTrue(unk)

    def test_text_shows_all(self):
        t = E.flags_text({"sbk": True, "dry": False, "mlk": None, "skip": False})
        self.assertIn("シングルブロック=入", t)
        self.assertIn("機械ロック=不明", t)


if __name__ == "__main__":
    unittest.main()
