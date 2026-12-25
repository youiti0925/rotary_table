# -*- coding: utf-8 -*-
"""手順の編集画面（段1）。offscreen で開いて、直す→下書き→出す→履歴を通す。"""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtGui, QtWidgets

from nd287_app import easy_edit_ui as U
from nd287_app import easy_step_numbers as N
from nd287_app import easy_steps_store as S

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestEditDialog(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.dlg = U.EditDialog({"admin_password": "pw"}, self.d, start_step="start1")

    def test_view_only_until_admin(self):
        self.assertFalse(self.dlg.ed_title.isEnabled())
        self.assertFalse(self.dlg.b_pub.isEnabled())
        self.dlg.who = "清水"
        self.dlg._load_panel()
        self.assertTrue(self.dlg.ed_title.isEnabled())

    def test_edit_draft_publish_and_other_route_shares_it(self):
        dlg = self.dlg
        dlg.who = "清水"
        dlg._load_panel()
        dlg.ed_title.setText("緑のボタンを押す")
        dlg._save_draft()
        n = N.number("start1")
        self.assertIn(n, S.load(dlg.draft_file))
        self.assertFalse(dlg.shared_file.exists())                    # 下書きはまだ共有に行かない
        dlg._publish()
        self.assertEqual(S.load(dlg.shared_file)[n]["題"], "緑のボタンを押す")
        # 別の道の箱でも同じ手順（同じ番号）が開く＝直した文が全部の道に効く
        dlg2 = U.EditDialog({"admin_password": "pw"}, self.d, start_step="start1")
        for r in ("connect", "manual", "drive"):
            self.assertEqual(dlg2._view("start1")["title"], "緑のボタンを押す")
        self.assertIn("緑のボタンを押す", dlg2.boxes["start1"].text())

    def test_unpublishable_text_blocks_publish(self):
        dlg = self.dlg
        dlg.who = "清水"
        dlg._load_panel()
        dlg.ed_lines.setPlainText("FOCAS で読みます")
        dlg._check()
        self.assertFalse(dlg.b_pub.isEnabled())

    def test_switching_box_keeps_pending_edit(self):
        dlg = self.dlg
        dlg.who = "清水"
        dlg._load_panel()
        dlg.ed_title.setText("X題")
        dlg._open("fields")
        self.assertIn("start1", dlg.pending)
        dlg._open("start1")
        self.assertEqual(dlg.ed_title.text(), "X題")

    def test_every_chapter_renders_for_every_flow(self):
        for k, _ in U.FLOW_NAMES:
            dlg = U.EditDialog({}, self.d)
            dlg.cmb_flow.setCurrentIndex([x for x, _ in U.FLOW_NAMES].index(k))
            for ch in range(len(U.R.chapter_names(k))):
                dlg._pick_chapter(ch)

    def test_add_photo_never_overwrites_and_shrinks(self):
        img = QtGui.QImage(3200, 2000, QtGui.QImage.Format_RGB32)
        img.fill(0x336699)
        src = self.d / "a.png"
        img.save(str(src))
        n1 = U.add_photo(src, self.d / "ph", 36, "PC1")
        n2 = U.add_photo(src, self.d / "ph", 36, "PC1")
        self.assertNotEqual(n1, n2)
        out = QtGui.QImage(str(self.d / "ph" / n1))
        self.assertEqual(max(out.width(), out.height()), 1600)


if __name__ == "__main__":
    unittest.main()


class TestAddStep(unittest.TestCase):
    def tearDown(self):
        from nd287_app import easy_flow
        easy_flow.set_added_steps([])

    def test_add_step_via_dialog_publish_and_remove(self):
        from nd287_app import easy_flow as F
        d = Path(tempfile.mkdtemp())
        dlg = U.EditDialog({"admin_password": "pw"}, d, start_step="start1")
        dlg.who = "清水"
        dlg._load_panel()
        # 画面の窓は出さず、足す処理そのものを通す（_add_step の中身）
        n = S.next_added_number(dlg._all_rows())
        self.assertEqual(n, 501)
        row = S.make_row("add501", {"題": "エアーの元栓を開ける", "なぜ": "エアーが無いと動かないため", "足した手順の種類": "やりました",
                                    "場所": S.format_place(N.number("start1"), "前"), "出す条件": "傾斜を測るとき"}, "清水", "PC", "t")
        self.assertEqual(S.validate_added(row, dlg._all_rows()), [])
        dlg.drafts = S.save_draft(dlg.draft_file, dlg.shared_file, {n: row})
        dlg._sync_added()
        self.assertIn("add501", F.INDEX)
        dlg._refresh_flow()
        dlg.cur = "add501"
        dlg._load_panel()
        self.assertTrue(dlg.grp_added.isVisibleTo(dlg))
        self.assertTrue(dlg.chk_dest[("測るもの", "傾斜")].isChecked())              # 足した手順の出し先も同じ枠で選ぶ
        self.assertFalse(dlg.chk_dest[("測るもの", "横置き回転")].isChecked())
        self.assertEqual(dlg.b_base.text(), "この手順を消す")
        dlg._publish()
        self.assertIn(501, S.load(dlg.shared_file))
        dlg._to_base()                                               # 足した手順を消す
        self.assertNotIn("add501", F.INDEX)
        self.assertNotIn(501, S.load(dlg.shared_file))


class TestPages(unittest.TestCase):
    def tearDown(self):
        from nd287_app import easy_flow
        easy_flow.set_added_steps([])

    def test_page_box_edits_and_machine_in_panel_uses_it(self):
        d = Path(tempfile.mkdtemp())
        dlg = U.EditDialog({"admin_password": "pw"}, d, start_step="machine_in")
        dlg._refresh_flow()
        self.assertIn("page:order", dlg.boxes)                          # 中の頁の箱が出る
        dlg.who = "清水"
        dlg._open("page:order")
        self.assertEqual(dlg.lb_head.text(), "No.301  受注伝票番号を入れてください")
        self.assertIn("つなぐ", dlg.lb_routes.text())
        dlg.ed_title.setText("受注の伝票番号を入れます")
        dlg._save_draft()
        dlg._publish()
        self.assertEqual(S.load(dlg.shared_file)[301]["題"], "受注の伝票番号を入れます")
        self.assertEqual(S.view("page:order", S.load(dlg.shared_file)[301])["title"], "受注の伝票番号を入れます")


class TestCards(unittest.TestCase):
    def tearDown(self):
        from nd287_app import easy_flow, easy_words
        easy_flow.set_added_steps([])
        easy_words.set_overrides({})

    def test_every_card_has_a_number(self):
        from nd287_app import easy_words
        self.assertEqual(sorted("card:" + k for k in easy_words.CARDS), sorted(N.CARD_NUMBERS))

    def test_edit_card_shows_on_real_words(self):
        from nd287_app import easy_words
        d = Path(tempfile.mkdtemp())
        dlg = U.EditDialog({"admin_password": "pw"}, d)
        dlg.cmb_flow.setCurrentIndex([k for k, _ in U.FLOW_NAMES].index("cards"))
        self.assertIn("card:graph", dlg.boxes)
        dlg.who = "清水"
        dlg._open("card:graph")
        self.assertFalse(dlg.ed_why.isEnabled() and not dlg.ed_why.isReadOnly())
        dlg.ed_title.setText("グラフを読むコツ")
        dlg._save_draft()
        dlg._publish()
        from nd287_app import easy_steps_store
        easy_steps_store.load_for_run({}, d)
        self.assertEqual(easy_words.card("graph")["title"], "グラフを読むコツ")
        self.assertEqual(easy_words.CARDS["graph"]["title"], "グラフの見方")         # 元の文はコードに残る
        self.assertEqual(easy_words.card("graph")["art"], easy_words.CARDS["graph"]["art"])


class TestPhotoMarks(unittest.TestCase):
    def tearDown(self):
        from nd287_app import easy_flow
        easy_flow.set_added_steps([])

    def test_marks_roundtrip_and_burn_only_on_copy(self):
        from nd287_app import easy_photo_marks as PM
        txt = "o:0.500,0.400,0.100;a:0.200,0.300,0.600,0.700;n:1,0.400,0.200"
        self.assertEqual(S.format_marks(S.parse_marks(txt)), txt)
        self.assertEqual(S.parse_marks("o:2,2,1;z:1"), [])               # 範囲の外・知らない種類は捨てる
        d = Path(tempfile.mkdtemp())
        img = QtGui.QImage(400, 300, QtGui.QImage.Format_RGB32)
        img.fill(0xFFFFFF)
        src = d / "a.png"
        img.save(str(src))
        out = PM.marked_path(src, S.parse_marks(txt))
        self.assertNotEqual(out, src)
        self.assertEqual(QtGui.QImage(str(src)).pixel(200, 120), 0xFFFFFFFF)           # 元の写真は変わらない
        self.assertNotEqual(QtGui.QImage(str(out)).pixel(240, 120), 0xFFFFFFFF)        # 丸の線（x=0.5・y=0.4 から半径 0.1×400=40 だけ右）に橙が乗る
        self.assertEqual(PM.marked_path(src, []), src)

    def test_edit_marks_publish_and_show_in_run(self):
        from nd287_app import easy_flow as F
        d = Path(tempfile.mkdtemp())
        img = QtGui.QImage(400, 300, QtGui.QImage.Format_RGB32)
        img.fill(0xFFFFFF)
        (d / "はじめて写真").mkdir()
        img.save(str(d / "はじめて写真" / "p.jpg"))
        dlg = U.EditDialog({"admin_password": "pw"}, d, start_step="dial_mem")
        dlg.who = "清水"
        dlg._load_panel()
        dlg.lw_photos.addItem("p.jpg")
        dlg._pmarks = ["o:0.500,0.400,0.100"]
        dlg._save_draft()
        dlg._publish()
        row = S.load(dlg.shared_file)[N.number("dial_mem")]
        self.assertEqual(row["写真の印1"], "o:0.500,0.400,0.100")
        v = S.view("dial_mem", row)
        self.assertEqual(v["photo_marks"][0][0]["t"], "o")
        ov = S.overrides("dial_mem", row)
        self.assertEqual(ov["photo_marks"], v["photo_marks"])

    def test_mark_canvas_tools(self):
        img = QtGui.QImage(200, 100, QtGui.QImage.Format_RGB32)
        img.fill(0xFFFFFF)
        c = U.MarkCanvas(img, [])
        c.marks.append(c._build((0.5, 0.5), (0.6, 0.5)))                  # 丸
        c.tool = "a"
        c.marks.append(c._build((0.1, 0.1), (0.5, 0.5)))
        c.tool = "n"
        c.marks.append(c._build((0.9, 0.9), (0.9, 0.9)))
        self.assertEqual([m["t"] for m in c.marks], ["o", "a", "n"])
        c.undo()
        self.assertEqual(len(c.marks), 2)


class TestRequestsUi(unittest.TestCase):
    def test_non_admin_can_ask_and_admin_sees_mark(self):
        import tempfile
        from pathlib import Path
        from nd287_app import easy_steps_store as S, easy_edit_ui as U
        with tempfile.TemporaryDirectory() as d:
            st = {"admin_password": "pw"}
            dlg = U.EditDialog(st, Path(d))
            self.assertFalse(dlg.who)
            n = dlg.cur and __import__("nd287_app.easy_step_numbers", fromlist=["x"]).number(dlg.cur)
            S.add_request(dlg.req_file, n, "ここが分かりにくい", "A", "PC", "t")
            dlg.reqs = S.open_requests(dlg.req_file)
            dlg._refresh_req_buttons()
            self.assertIn("ここが分かりにくい", dlg.lb_req.text())
            self.assertTrue(dlg.b_req.isEnabled())
            self.assertFalse(dlg.b_req_done.isVisibleTo(dlg))
            self.assertIn("頼み1件", "".join(dlg._marks(dlg.cur)))
            dlg.who = "管理"
            dlg._request_done()
            self.assertEqual(dlg.reqs, {})


class TestDestPanel(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from nd287_app import easy_edit_ui as U
        self.td = tempfile.TemporaryDirectory()
        self.dlg = U.EditDialog({"admin_password": "pw"}, Path(self.td.name), start_step="ws_tools")
        self.dlg.who = "管理"
        self.dlg._load_panel()

    def tearDown(self):
        from nd287_app import easy_flow as F
        F.set_assignments({})
        self.td.cleanup()

    def test_panel_only_for_roster(self):
        self.assertFalse(self.dlg.grp_dest.isHidden())
        self.assertTrue(self.dlg.chk_dest[("測るもの", "傾斜")].isChecked())
        self.assertTrue(self.dlg.chk_dest[("測るもの", "縦置き回転")].isChecked())      # 元の出し先: 傾斜と縦置き回転（2026-12-26）
        self.assertFalse(self.dlg.chk_dest[("測るもの", "横置き回転")].isChecked())
        self.dlg._open("start1")
        self.assertTrue(self.dlg.grp_dest.isHidden())

    def test_checking_horizontal_changes_diagram_and_row(self):
        from nd287_app import easy_routes as R, easy_flow as F
        self.dlg.cmb_kind.setCurrentIndex(0)                        # 回転（横置き）
        self.assertEqual(self.dlg.kind_opt, "")
        self.assertNotIn("ws_tools", [r["id"] for r in self.dlg._diagram()["rows"]])
        self.dlg.chk_dest[("測るもの", "横置き回転")].setChecked(True)
        self.assertIn("ws_tools", [r["id"] for r in self.dlg._diagram()["rows"]])
        self.assertEqual(self.dlg._dest_text(), "いつも")
        row = self.dlg._current_row()
        self.assertEqual(row["出す条件"], "いつも")
        self.assertIn("いつも", R.label_of("ws_tools"))

    def test_never_and_original(self):
        self.dlg.chk_never.setChecked(True)
        self.assertEqual(self.dlg._current_row()["出す条件"], "出さない")
        self.assertFalse(any(c.isChecked() for c in self.dlg.chk_dest.values()))     # 他のチェックは外れて見える
        self.dlg.chk_never.setChecked(False)
        self.assertEqual(self.dlg._current_row()["出す条件"], "")        # 元と同じ→空


class TestCopyAndPick(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from nd287_app import easy_edit_ui as U
        self.td = tempfile.TemporaryDirectory()
        self.dlg = U.EditDialog({"admin_password": "pw"}, Path(self.td.name), start_step="ws_tools")
        self.dlg.who = "管理"
        self.dlg._load_panel()

    def tearDown(self):
        from nd287_app import easy_flow as F
        F.set_assignments({})
        F.set_added_steps([])
        self.td.cleanup()

    def test_builtin_photo_is_found_by_name_and_users_listed(self):
        from nd287_app import easy_steps_store as S
        nm = S.builtin_photos()[0]
        self.assertIsNotNone(S.photo_file(self.dlg.photo_dir, nm))
        self.assertIsNone(S.photo_file(self.dlg.photo_dir, "../x.jpg"))
        users = S.photo_users({})
        self.assertIn(20, users["ws_tilt_01_tools.jpg"])            # ws_tools（No.020）が元から使っている

    def test_copy_step_keeps_text_photo_and_dest(self):
        from nd287_app import easy_flow as F
        self.dlg.chk_dest[("測るもの", "縦置き回転")].setChecked(True)
        self.dlg._copy_step()
        self.assertEqual(self.dlg.cur, "add501")
        row = self.dlg._row_of("add501")
        self.assertEqual(row["場所"], "No.020 の後")
        self.assertEqual(row["出す条件"], "測るもの=傾斜+縦置き回転")
        self.assertTrue(row["題"])
        self.assertTrue(row["なぜ"])
        self.assertTrue(self.dlg.chk_dest[("測るもの", "縦置き回転")].isChecked())
        self.assertIn("add501", F.INDEX)

    def test_pick_dialog_lists_builtin(self):
        from nd287_app import easy_edit_ui as U, easy_steps_store as S
        d = U.PhotoPickDialog(self.dlg.photo_dir, S.photo_users({}), None)
        self.assertGreaterEqual(d.lw.count(), 7)


class TestVariantUi(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from nd287_app import easy_edit_ui as U
        self.td = tempfile.TemporaryDirectory()
        self.dlg = U.EditDialog({"admin_password": "pw"}, Path(self.td.name), start_step="override")
        self.dlg.who = "管理"
        self.dlg._load_panel()

    def tearDown(self):
        from nd287_app import easy_flow as F, easy_steps_store as S
        F.set_assignments({})
        S._VARIANTS = {}
        S.set_model("")
        self.td.cleanup()

    def test_add_variant_edit_and_switch_back(self):
        from PySide6 import QtWidgets
        from nd287_app import easy_steps_store as S
        QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: ("RTV-231, twa-160", True))
        self.dlg._add_variant()
        self.assertEqual(self.dlg.cur, "override@1001")
        self.assertEqual(self.dlg.ed_vmodels.text(), "RTV-231, TWA-160")
        self.assertFalse(self.dlg.ed_vmodels.isHidden())
        self.dlg.ed_lines.setPlainText("RTV用の文")
        row = self.dlg._current_row()
        self.assertEqual(row["出す条件"], "型式=RTV-231+TWA-160")
        self.assertEqual(row["文1"], "RTV用の文")
        self.dlg._save_draft(quiet=True)
        self.assertIn(1001, S.load(self.dlg.draft_file))
        self.dlg._open("override")
        self.assertEqual(self.dlg.cmb_var.count(), 2)            # 標準 + 型式の版
        self.assertIn("型式別の版 1", "".join(self.dlg._marks("override")))
        self.dlg.cmb_var.setCurrentIndex(1)
        self.assertEqual(self.dlg.cur, "override@1001")
        self.dlg._to_base()                                       # 版を消す
        self.assertNotIn(1001, S.load(self.dlg.draft_file))

    def test_diagram_follows_model(self):
        from nd287_app import easy_flow as F, easy_dest as D
        F.set_assignments({"ws_tools": D.parse("型式=TWA")})
        self.dlg.cmb_kind.setCurrentIndex(1)
        ids = lambda: [r["id"] for r in self.dlg._diagram()["rows"]]
        self.assertNotIn("ws_tools", ids())
        self.dlg.ed_view_model.setText("TWA-160")
        self.assertIn("ws_tools", ids())
