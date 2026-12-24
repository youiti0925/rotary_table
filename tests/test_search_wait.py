# -*- coding: utf-8 -*-
from nd287_app import search_wait as W


def test_no_basis_shows_elapsed_only():
    t = W.build_text("探している場所: X", 0, 0, 3, None)
    assert t.startswith("検索中なのでお待ちください")
    assert "経過 3秒" in t and "あと" not in t and "前回" not in t


def test_eta_from_progress():
    t = W.build_text("読んでいます", 100, 400, 10, None)
    assert "100 / 400 件目" in t and "あと約30秒" in t


def test_few_done_no_eta():
    assert "あと" not in W.build_text("x", 5, 400, 10, None)


def test_eta_from_last_run():
    t = W.build_text("x", 0, 0, 4, 20)
    assert "あと約16秒" in t and "前回は約20秒" in t


def test_over_last():
    t = W.build_text("x", 0, 0, 30, 20)
    assert "もう少しかかっています" in t and "あと約" not in t


def test_store_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "_store_path", lambda: tmp_path / "s.json")
    assert W.load_last("k") is None
    W.save_last("k", 12.34)
    assert W.load_last("k") == 12.3
