import os, unittest
from nd287_app import settings as S


class TestBackgroundOff(unittest.TestCase):
    def test_default_on(self):
        os.environ.pop("ND287_NO_BACKGROUND", None)
        self.assertTrue(S.background_search_on({}))
        self.assertTrue(S.DEFAULTS["background_search"])

    def test_setting_off(self):
        os.environ.pop("ND287_NO_BACKGROUND", None)
        self.assertFalse(S.background_search_on({"background_search": False}))

    def test_env_off(self):
        os.environ["ND287_NO_BACKGROUND"] = "1"
        try:
            self.assertFalse(S.background_search_on({"background_search": True}))
        finally:
            os.environ.pop("ND287_NO_BACKGROUND", None)

    def test_warm_does_nothing_when_off(self):
        from nd287_app import product_search as PS
        os.environ["ND287_NO_BACKGROUND"] = "1"
        try:
            self.assertIsNone(PS.warm("x", "y"))
        finally:
            os.environ.pop("ND287_NO_BACKGROUND", None)


if __name__ == "__main__":
    unittest.main()


class TestJogWait(unittest.TestCase):
    def test_default_300(self):
        self.assertEqual(S.DEFAULTS["carto_jog_wait"], 300.0)
