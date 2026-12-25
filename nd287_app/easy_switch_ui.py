# -*- coding: utf-8 -*-
"""「機械に入れる」のフル⇔セミの切替（MachineInPanel に足す mixin。2026-12-18）。

値の記録と書く一覧は easy_switch（Qt なし）。書く・読み戻す・送るは、今までの write / power / prog の頁をそのまま使う。
機械に書くのは、今までどおり write の頁の「書けるか確かめる」「書く」と、prog の頁の「送る」を人が押したときだけ。
  switch … 控えを取って、機械が用意したとおりか確かめる（読むだけ）。駄目なら何も書かず、今までの画面で進める
"""
from __future__ import annotations

import time

from . import easy_art, easy_flow, easy_switch as ES, fanuc_param, focas_find, focas_ops, wizard_probe
from . import experiment_ops, focas_client, switchbot
from . import easy_machine_in as M
from . import easy_machine_pages as MP

RED = "background:#FBE9E7; color:#B02A20; border:2px solid #D43A2F; border-radius:10px; padding:8px 12px; font-size:15px; font-weight:bold;"
AMBER = "background:#FFF3CF; color:#7A5200; border-radius:10px; padding:8px 12px; font-size:14px; font-weight:bold;"
GREY = "color:#5A6876; font-size:12px;"
GREENB = "background:#E3F4EA; color:#16864C; border-radius:10px; padding:8px 12px; font-size:15px; font-weight:bold;"


class SwitchMixin:
    # ---------------------------------------------------------------- 状態
    def _sw_init(self):
        self.switch = None               # 切替の道で進んでいるとき {"to","paths"}
        self.switch_done = False
        self._sw_rec, self._sw_path = None, None
        self._sw_error = ""
        self._sw_ds0300 = False          # いま出ている DS0300 は自分の切替のもの（設定の写しで許す）
        self._sw_origin = ""             # "" / "redo"（原点を決め直す案内を出している）
        self._sw_normal_prog = False     # 用意した CARTO のプログラムではなく、今までの測定プログラムを送る
        self._sw_partial = False
        self._sw_ready_note = ""
        self._sw_ready_warn = ""         # 次の切替を用意しなかった理由（食い違いなど）
        self._sw_wrote = False           # この切替を、このアプリが書いた（DS0300 を自分のものと言える）

    def _sw_note_alarms(self, cnc_id, alarms):
        """機械のアラームを読めて DS0300 が出ていなければ、「自分の切替の DS0300」の印をすべて下ろす。"""
        if alarms is None or not cnc_id or ES.has_ds0300(alarms):
            return
        ES.clear_ds0300(self._sw_root(), cnc_id)
        if self._sw_rec is not None and self._sw_rec.get("cnc_id") == cnc_id:
            self._sw_rec["ds0300_own"] = False
        self._sw_ds0300 = False

    def _sw_keep_block(self, alarms):
        """「決め直さないで進む」を通せない理由。通せるときは ""。"""
        if not ES.has_ds0300(alarms):
            return ""
        rec = self._sw_rec
        if not self._sw_wrote:
            return "DS0300 が出ていますが、この切替をこのアプリが書いた記録がありません。決め直さないでは進めません。"
        now = ES.ds0300_print(alarms)
        if not ES.ds0300_is_own(dict(rec, ds0300_own=True, ds0300_print=now), rec.get("cnc_id"), alarms, int(rec["axis_no"])):
            return f"DS0300 が {rec.get('axis')}軸のほかの軸にも出ています。決め直さないでは進めません。その軸の原点を確かめてください。"
        if rec.get("ds0300_seen") and now != [list(x) for x in rec["ds0300_seen"]]:
            return "書いた直後とは別のアラームになっています。決め直さないでは進めません。原点を確かめてください。"
        return ""

    def _sw_save(self):
        if self._sw_rec is None or not self._sw_path:
            return
        try:
            ES.save(self._sw_path, self._sw_rec)
        except OSError as e:
            self._sw_ready_note = f"切替の記録を残せませんでした: {e}"

    def _sw_root(self):
        return ES.root_of(self.settings, self.env.get("switch_root") or self.env.get("backup_root"))

    def _msettings(self):
        """書込・送信に渡す設定。自分の切替で出た DS0300 がある時だけ、写しに「無視」を足す（本物は変えない）。"""
        return ES.settings_with_ds0300(self.settings, self.unit) if (self.switch and self._sw_ds0300) else self.settings

    def _sw_save_verified(self, st):
        """書き試しで確かめた型は、本物の設定に残す（写しに DS0300 を足したまま保存しない）。"""
        if st is not self.settings:
            self.settings["focas_verified_kinds"] = st.get("focas_verified_kinds")
        cb = self.env.get("save_settings")
        if cb:
            cb()

    # ---------------------------------------------------------------- 入口
    def _sw_start(self):
        """env["switch"] の記録で、切替の頁から始める。記録が読めなければ False（今までの道）。"""
        sw = dict(self.env.get("switch") or {})
        to = sw.get("to")
        for p in sw.get("paths") or []:
            rec = ES.load(p)
            if rec and to in ES.STAGES and ES.ready(rec, to):
                self.switch = sw
                self._sw_apply_rec(rec, p)
                self._go(MP.first(False, switch=True))
                return True
        return False

    def _sw_apply_rec(self, rec, path):
        """記録の製品・軸を、あとの頁（書く・プログラム）が読む所へ入れる。"""
        self._sw_rec, self._sw_path = rec, path
        kind, axis = str(rec.get("kind") or ""), str(rec.get("axis") or "")
        model = str(rec.get("model") or "")
        self.unit = str(rec.get("unit") or "")
        self.seiban = str(rec.get("seiban") or "")
        self.products = [{"kind": kind, "cap": "", "voltage": "", "motor_id": "", "model": model, "motor": "",
                          "name": "", "values": {}, "gear": "", "path": ""}]
        self.products_all = list(self.products)
        self.rows = [{"kind": kind, "axis": axis, "alternatives": [axis], "why": "",
                      "motor": "temp" if rec.get("motor_temp") else "product", "motor_id": ""}]
        self.semi, self.semi_opts, self.semi_report = [False], [], []
        self.connect_both, self.measure_tilt, self._filtered = False, None, False
        self.meas = {k: tuple(v) for k, v in (rec.get("meas") or {}).items() if v}
        if model:
            self.env["model"] = model

    def _sw_fallback(self):
        """［今までの画面で進む］: 切替の道をやめて、ふつうの最初から（機械には何も書いていない）。"""
        if self._busy or self._writing:
            return self._busy_say()
        self.env.pop("switch", None)
        self._sw_init()
        self.products, self.products_all, self.rows, self.job, self.seiban, self.unit = [], [], [], None, "", ""
        self.semi, self.semi_opts, self.semi_report, self.meas = [], [], [], {}
        self._bk, self._bk_key, self.rd, self._rd_unit = None, None, None, ""
        self.trial_ok, self._outcome, self._checked = False, {}, None
        self.prog_plan, self.prog_rd, self.prog_results, self.prog_sent = None, None, {}, False
        self.env.pop("model", None)
        self.start()

    # ---------------------------------------------------------------- 切替の頁
    def _page_switch(self):
        rec, to = self._sw_rec, self.switch["to"]
        self._set_bands([])
        self.lbl_title.setText(f"{ES.STAGE_JA[ES.other(to)]} → {ES.STAGE_JA[to]} に切り替えます")
        self.lbl_text.setText(f"{self.unit}号機の非常停止を押して、下のボタンを押します。控えを取って、用意したとおりの機械か"
                              "確かめます（読むだけです。まだ何も書きません）。")
        self.art.set_svg(easy_art.estop_press(False))
        t = ES.targets(rec, to)
        self._lab(f"{rec.get('kind') or ''}・{rec.get('axis')}軸（型式 {rec.get('model') or '-'}・伝票番号 {rec.get('seiban') or '-'}）"
                  f"　前もって用意した {len(t)} 件",
                  "color:#17212B; font-size:15px; font-weight:bold;")
        self._lab("\n".join(f"N{no:05d}　{v['from']} → {v['to']}" for no, v in t.items()), "font-size:13px;")
        for no in rec.get("review") or []:
            if int(no) in t:
                self._lab(f"要確認: N{int(no):05d}" + (" の #4（セミクロは 0 にする傾向。確かめてください）" if int(no) == 2000 else ""), AMBER)
        if self._sw_error:
            self._lab(self._sw_error + "\n機械には何も書いていません。", RED)
        if self._busy:
            self._wait_box("機械の今の中身を控えています（読むだけです）")
        self._btn("今までの画面で進む", self._sw_fallback, "fallback")
        self.b_main.setText("控えを取って確かめる")
        self.b_main.setEnabled(not self._busy)

    def _do_switch_backup(self):
        """控えを取る → 機械ごとの番号 → 今の値が記録と合うか → 書く一覧。機械には何も書かない。"""
        if self._busy:
            return self._busy_say()
        rec0, to, paths = self._sw_rec, self.switch["to"], list(self.switch.get("paths") or [])
        self._busy, self._sw_error = True, ""
        self._render()

        def work():
            port_open = self.port_open or focas_find.port_open
            try:
                port = int(self.settings.get("focas_port", focas_find.DEFAULT_PORT))
            except (TypeError, ValueError):
                port = focas_find.DEFAULT_PORT
            hosts = [rec0.get("host")] + list(wizard_probe.candidate_hosts(self.settings, focas_find.registry_path(self.settings)))
            host = next((h for h in hosts if h and port_open(h, port, timeout=0.3)), "")
            if not host:
                raise M.EasyError("機械が見つかりません（電源と LAN ケーブルを確かめてください）")
            client = self.factory(self.settings)
            try:
                bk = M.backup_step(client, self.settings, unit=rec0.get("unit") or "", host=host, port=port,
                                   controllers_list=self.planner.controllers(),
                                   progress=lambda d, t, n: self.progress_sig.emit(f"元の値の控え {d}/{t}: {n}"),
                                   root=self.env.get("backup_root"))
                alarms = list(client.call("alarms").get("alarms") or [])
                return {"bk": bk, "alarms": alarms, "host": host, "port": port}
            finally:
                try:
                    client.close()
                except Exception:
                    pass

        def done(res):
            self._busy = False
            try:
                if not isinstance(res, dict) or "__error__" in res:
                    raise M.EasyError("控えを取れませんでした: " + str((res or {}).get("__error__") or ""))
                self._sw_checked(res, to, paths)
                return
            except Exception as e:
                self._sw_error = str(e)
            self._render()
        self._spawn(work, done)

    def _sw_checked(self, res, to, paths):
        bk, alarms = res["bk"], res["alarms"]
        cnc = bk["ident"].get("cnc_id")
        self._sw_note_alarms(cnc, alarms)
        model = str(self._sw_rec.get("model") or "")
        picked = None
        for p in paths:
            r = ES.load(p)
            if r and r.get("cnc_id") == cnc and str(r.get("model") or "") == model and ES.ready(r, to):
                picked = (r, p)
                break
        if picked is None:
            raise M.EasyError("この機械（機械ごとの番号（CNC ID））の、用意した記録がありません")
        rec, path = picked
        self._sw_apply_rec(rec, path)
        n = int(rec["axis_no"])
        checked = ES.check_from(bk, rec, to)
        step = ES.next_step(checked)
        if step == "stop":
            raise M.EasyError("／".join(checked[:4]))
        loop_now = ES.loop_of(fanuc_param.value_on_axis(bk["raw"], ES.LOOP_NO, n))
        has = ES.has_ds0300(alarms)
        if not has:
            rec["ds0300_own"] = False
        own = has and ES.ds0300_is_own(rec, cnc, alarms, n, loop_now, to)
        if has and not own and rec.get("ds0300_own"):
            why = ("別のアラーム（DS0300）が出ています。前の切替の直後に読んだものと一致しません。" if rec.get("ds0300_print")
                   else "DS0300 が前の切替で出たものか、確かめられません（直後に読んだ控えがありません）。")
            raise M.EasyError(why + "原点を決め直すか、今までの画面で確かめてください")
        if own and not self._sw_ask(
                f"DS0300（原点を決め直して）が出ています。{rec.get('ds0300_at') or rec.get('when') or '前'} の切替で出したものですか？\n\n"
                "そのあとに、原点復帰・電池の交換・モータや検出器の付け外しをしていたら「いいえ」を押してください。\n"
                "（機械のアラームからは、同じ軸の別の原因と見分けられません）"):
            raise M.EasyError("別のアラーム（DS0300）かもしれないので、書きません。原点を決め直すか、今までの画面で確かめてください")
        if has and not own and step == "write":
            raise M.EasyError("DS0300（原点を決め直して）が出ています。この切替で出たという記録が無いので、書きません。"
                              "原点を決め直すか、今までの画面で確かめてください")
        t = ES.targets_now(bk, rec, to, off=(self._origin_now()[0] == "off"))
        job = ES.build_job(bk, t, self.settings, axis_no=n, seiban=self.seiban, unit=self.unit, axis=rec["axis"],
                           host=res["host"], port=res["port"], to_stage=to, already=(step == "readback"))
        wrote = rec.get("write_state") in ("writing", "stopped", "done") and rec.get("to_stage") == to
        self._sw_ds0300 = bool(own)
        self._sw_wrote = bool(wrote or own)
        self._sw_partial = checked == ["partial"]
        self.job, self.job_full, self._bk, self._bk_key = job, job, bk, None
        self.trial_ok, self._outcome, self._checked = False, {}, None
        needs = M.write_needs(job["items"])
        self.power_needed, self.ref_axes = needs["power_cycle"], []
        rec.pop("ds0300_seen", None)
        rec.update(to_stage=to, host=res["host"], port=res["port"], step=step,
                   write_state=("done" if wrote else "") if step == "readback" else
                   (rec.get("write_state") if self._sw_partial and wrote else ""))
        if checked == [] and ES.other(to) == "full":
            rec["full_backup"] = str(bk["folder"])          # フル→セミを書く前の控え（戻すときの元）
        self._sw_save()
        self._sw_program(rec)
        if step == "readback":
            self._outcome = {"state": "done"}
            self._go(self._after_write())
        else:
            self._go(MP.after("switch"))

    def _sw_program(self, rec):
        """CARTO を使っているとき: 切り替える段のプログラムを、記録の隣に用意しておく。"""
        fn = self.env.get("carto_program")
        to = self.switch["to"] if self.switch else ""
        if not fn or not to:
            return
        self._sw_put_program(rec, self._sw_path, to)
        self._sw_save()

    def _sw_put_program(self, rec, path, stage):
        fn = self.env.get("carto_program")
        if not fn:
            return
        try:
            tilt = str(rec.get("kind") or "") == "傾斜"
            got = fn(ES.STAGE_JA[stage], tilt, str(rec.get("axis") or ""))
            if got:
                number, data = got
                rec.setdefault("programs", {})[stage] = ES.save_program(path, stage, number, data, tilt)
        except Exception as e:
            self._sw_ready_note = f"CARTO のプログラムを用意できませんでした: {e}"

    # ---------------------------------------------------------------- 書く・読み戻し・原点
    def _sw_write_started(self):
        if self.switch and self._sw_rec is not None:
            self._sw_before = str(self._sw_rec.get("write_state") or "")   # 1件も書かなかったときは、ここへ戻す
            self._sw_rec.update(write_state="writing", to_stage=self.switch["to"], step="write", origin="")
            self._sw_save()

    def _sw_write_ended(self, state):
        if self.switch and self._sw_rec is not None:
            self._sw_wrote = self._sw_wrote or state in ("done", "stopped")
            self._sw_rec["write_state"] = {"done": "done", "stopped": "stopped"}.get(state, getattr(self, "_sw_before", ""))
            self._sw_rec["step"] = "power" if state == "done" else "write"
            self._sw_save()

    def _sw_checked_ok(self, rows):
        """読み戻しが全部合った: 記録の段を進め、CARTO の条件を合わせる。"""
        rec, to = self._sw_rec, self.switch["to"]
        rec["stage"] = to
        rec.setdefault("verified", {})[to] = dict((rec.get("values") or {}).get(to) or {})
        for r in rows:
            k = str(r["no"])
            if k in rec["verified"][to]:
                rec["verified"][to][k] = str(r["want"])
        rec.update(to_stage=to, write_state="done", step="origin")
        self.switch_done = True
        self._sw_put_program(rec, self._sw_path, ES.other(to))       # 戻すときの分も用意しておく
        self._sw_save()
        fn = self.env.get("carto_stage")
        if fn:
            try:
                fn(ES.STAGE_JA[to], str(rec.get("kind") or "") == "傾斜")
            except Exception:
                pass

    def _sw_restart_extra(self):
        """電源ボットが「入」「切」とも登録してあれば、アプリで入れ直すボタンを出す（手で入れ直す道はそのまま）。"""
        if all(switchbot.role_configured(self.settings, r) for r in ("cnc_off", "cnc_on")):
            self._btn("ボットで電源を入れ直す", self._sw_restart)

    def _sw_ask(self, text):
        return QtWidgets.QMessageBox.question(self, "実行の確認", text) == QtWidgets.QMessageBox.Yes

    def _sw_restart(self):
        """人が確かめたあと restart_and_check（切→消えるのを待つ→入→つながり・アラーム）。つながったら読み戻す。"""
        if self._busy:
            return self._busy_say()
        job = self.job
        unit = str(self.unit or job.get("host") or "")
        if not self._sw_ask(f"ボットで制御装置の電源を切って、入れ直します（{unit}）。\n\n"
                            "ボットが付いているのはこの機械で、電源を切っても安全ですか？"):
            return
        settings = dict(self.settings, focas_host=job["host"], focas_port=job["port"])

        def connected():
            client = self.factory(settings)
            try:
                client.call("connect", {"host": job["host"], "port": job["port"],
                                        "timeout": focas_client.connect_timeout(settings),
                                        "families": dict(settings.get("focas_families") or {})})
                if client.call("identify").get("cnc_id") != job["cnc_id"]:
                    raise M.EasyError("別の機械につながっています")
            except Exception:
                client.close()
                raise
            return client

        def done(res):
            self._busy = False
            if not isinstance(res, tuple):
                self._render()
                self._msg("ボットで入れ直せませんでした: " + str((res or {}).get("__error__")), RED)
                return
            ok, log, _todo = res
            # つながった後のアラーム（DS0300 など）は、このあとの読み戻しの画面で扱う
            if ok or any(line.startswith("OK FOCASでつながる") for line in log):
                self._do_check()
                return
            self._render()
            self._msg("ボットで入れ直せませんでした。手で入れ直してください\n" + "\n".join(log), RED)

        self._busy = True
        self._msg("ボットで電源を入れ直しています。数分かかります。機械の電源にはさわらないでください…", AMBER)
        press = self.env.get("bot_press")
        self._spawn(lambda: experiment_ops.restart_check(settings, connected, press=press), done)

    def _sw_power_extra(self, ck):
        """読み戻しが合ったあと: 原点を決め直すかの選び（既定は決め直さない）。"""
        has = ES.has_ds0300(ck.get("alarms"))
        self.b_main.setText("決め直さないで進む ▶")
        if has and self._sw_wrote and not self._sw_rec.get("ds0300_seen"):
            self._sw_rec["ds0300_seen"] = ES.ds0300_print(ck.get("alarms"))   # 書いて読み戻した直後の控え
            self._sw_save()
        block = self._sw_keep_block(ck.get("alarms"))
        if block:
            self.b_main.setEnabled(False)
            self._lab(block, RED)
        elif has:
            self._lab("DS0300（原点を決め直して）が出ています。自分の切替で出たものなので、決め直さないで進むときは、"
                      "このアプリの次の書込・送信では止めません。", AMBER)
        axis = str(self._sw_rec.get("axis") or "")
        if self._sw_origin != "redo":
            self._lab("原点は、決め直さないのが基本です。決め直すときだけ、下のボタンを押します。", GREY)
            self._btn("原点を決め直す…", self._sw_origin_redo, "back")
            return
        kind = str(self._sw_rec.get("kind") or "")
        title, lines = easy_flow.origin_lines([(kind, axis)], [axis])
        self.art.set_svg(easy_art.jog(False, 0.0, axis))
        self._lab("非常停止をもどして、操作盤のつまみを「原点復帰」に合わせます。", AMBER)
        self._lab(title + "\n" + "\n".join(lines), AMBER)
        self._btn("決め直しました（機械を読んで確かめる）", self._sw_origin_check)

    def _sw_origin_redo(self):
        self._sw_origin = "redo"
        self._render()

    def _sw_origin_check(self):
        """原点を決め直したあと: DS0300 が消えたか読む（読むだけ）。"""
        if self._busy:
            return self._busy_say()
        self._busy = True
        job = self.job

        def done(res):
            self._busy = False
            if not isinstance(res, dict) or "__error__" in res or not res.get("ok"):
                self._render()
                self._msg("機械を読めませんでした。もう一度押してください", RED)
                return
            if ES.has_ds0300(res.get("alarms")):
                self._render()
                self._msg("まだ DS0300 が出ています。原点復帰が終わってから、もう一度押してください", RED)
                return
            self._sw_note_alarms(job.get("cnc_id"), res.get("alarms") or [])
            self._sw_rec.update(origin="redo", ds0300_own=False, step="prog")
            self._sw_save()
            self._enter_prog()
        self._spawn(lambda: M.check_step(self.settings, self.factory, job), done)

    def _sw_origin_keep(self):
        alarms = (self._checked or {}).get("alarms") or []
        block = self._sw_keep_block(alarms)
        if block:
            self._render()
            self._msg(block, RED)
            return
        self._sw_ds0300 = ES.has_ds0300(alarms)
        self._sw_rec.update(origin="keep", ds0300_own=self._sw_ds0300, write_state="done", step="prog",
                            ds0300_print=ES.ds0300_print(alarms), ds0300_at=time.strftime("%Y-%m-%d %H:%M"))
        self.ref_axes = []
        self._sw_save()
        self._enter_prog()

    def _sw_prog_plan(self):
        """用意した CARTO のプログラムがあれば、その plan。無ければ None（今までの作り方）。"""
        if not self.switch or self._sw_normal_prog or self._sw_rec is None:
            return None
        return ES.program_plan(self._sw_path, self._sw_rec, self.switch["to"])

    def _sw_use_normal_prog(self):
        self._sw_normal_prog = True
        self._prog_reset()
        self._prog_make_plan()
        self._render()

    # ---------------------------------------------------------------- 次の切替の用意（今までの道で書いて、読み戻しが合ったあと）
    def _prepare_switch(self):
        """次の切替の値を記録に用意する（機械には触らない）。用意できないときは何も書かない（今までの道のまま）。"""
        self._sw_ready_note, self._sw_ready_warn = "", ""
        try:
            job = self.job
            if self.switch or job is None or self.params_skipped or len(self.rows) != 1 or not self.rows[0].get("axis"):
                return
            if getattr(self, "connect_both", False) or not any(o.get("full") for o in self.semi_opts or []):
                return
            cur = "semi" if any(self.semi_on(i) for i in range(len(self.products))) else "full"
            want = ES.other(cur)
            axis = self.rows[0]["axis"]
            n = M.AXES.index(axis) + 1
            raw = job["newtext"]                                # 書いて読み戻しが合った＝機械の今の姿
            if ES.loop_of(fanuc_param.value_on_axis(raw, ES.LOOP_NO, n)) != cur:
                return
            model = self._model()
            path = ES.record_path(self._sw_root(), job["cnc_id"], model, n)
            old = ES.load(path)
            if old and str(old.get("seiban") or "") != str(self.seiban):
                old = None
            known = ES.ints(((old or {}).get("verified") or {}).get(want))
            ctx = {"job": job, "bk": self._bk, "rows": [dict(r) for r in self.rows], "cur": cur, "want": want, "axis": axis,
                   "n": n, "raw": raw, "model": model, "path": path, "old": old, "seiban": self.seiban, "unit": self.unit,
                   "report": list(self.semi_report)}
            if cur == "semi":                                   # 戻すフルの値は、いつも今回の製品データから作る
                ctx["known"] = known
                self._sw_from_semi(ctx)
            elif known:
                self._sw_store(ctx, known, list((old or {}).get("review") or []))
            else:
                self._sw_from_full(ctx)
        except Exception:
            pass                                                # 近道なし

    def _sw_items(self, ctx, semi):
        """製品データから作った値（今の機械の姿との違い）。戻り値 (items, 変換の結果)。"""
        plan_fn = self.planner.build(ctx["seiban"], ctx["unit"], ctx["rows"], semi=[semi], soft="skip", origin=self._origin_now()[0])
        report = list(self.planner.last_semi)
        kw = {"keep_motor": True} if any(r["motor"] == "temp" for r in ctx["rows"]) else {}
        plan = plan_fn(ctx["raw"], zero_scope="product", axis=None, **kw)
        family = ctx["job"].get("family") or ""
        wplan = focas_ops.plan_writes(ctx["raw"], plan, ctx["bk"]["types"],
                                      verified=focas_ops.verified_list(self.settings, family))
        return wplan["items"], report

    def _sw_from_semi(self, ctx):
        """いまセミ → フル: 値は今回の製品データ（フル）から作ったもの。前の控えや前に確かめた値が食い違えば、用意しない。"""
        entry = next((e for e in ctx["report"] if e.get("applied")), None)
        nums = list((entry or {}).get("nums") or [])
        review = list((entry or {}).get("review") or [])
        if not nums:
            return
        n, cnc = ctx["n"], ctx["job"]["cnc_id"]
        vals, missing = {}, []
        try:
            plan_fn = self.planner.build(ctx["seiban"], ctx["unit"], ctx["rows"], semi=[False], soft="skip", origin=self._origin_now()[0])
            kw = {"keep_motor": True} if any(r["motor"] == "temp" for r in ctx["rows"]) else {}
            text = plan_fn(ctx["raw"], zero_scope="product", axis=None, **kw)["newtext"]
            for no in nums:
                v = fanuc_param.value_on_axis(text, no, n)
                if v is None or not (entry.get("full") or {}).get(no):
                    missing.append(no)
                else:
                    vals[no] = str(v)
        except Exception as e:
            self._sw_refuse(ctx, f"今回の製品データからフルクロの値を作れません（{e}）")
            return
        if missing or ES.loop_of(vals.get(ES.LOOP_NO)) != "full":
            self._sw_refuse(ctx, "今回の製品データからフルクロの値を作れません（"
                            + "・".join(f"N{no:05d}" for no in missing or [ES.LOOP_NO]) + "）")
            return
        # 見比べる元: 今回セミを書く前の控え（フルのとき）・前の控え・前に書いて確かめた値
        bk = ctx["bk"] or {}
        sources, folder = [], ""
        if bk.get("folder") and ES.loop_of(fanuc_param.value_on_axis(bk["raw"], ES.LOOP_NO, n)) == "full":
            sources.append(("書く前の控え", str(bk["folder"])))
        if (ctx["old"] or {}).get("full_backup"):
            sources.append(("前の控え", str(ctx["old"]["full_backup"])))
        found = []
        for label, f in sources:
            try:
                got = ES.targets_from_backup(f, nums, n, cnc)
            except M.EasyError:
                continue                                        # 読めない控えは使わない
            found.append((label, got))
            folder = folder or f
        if ctx.get("known"):
            found.append(("前に確かめた値", ctx["known"]))
        diffs = [f"N{no:05d}　{label} {got[no]}／製品 {vals[no]}"
                 for label, got in found for no in nums if no in got and not ES.same(no, got[no], vals[no])]
        if diffs:
            self._sw_refuse(ctx, "フルクロの値が、今回の製品データと食い違います:\n" + "\n".join(diffs[:10]))
            return
        ctx["full_backup"] = folder
        self._sw_store(ctx, vals, review)

    def _sw_refuse(self, ctx, why):
        """用意しない: 理由を画面に出し、同じ場所の前の記録も使わないようにする。"""
        self._sw_ready_warn = why + "\nフルクロへの切り替えは用意していません（今までの画面で書いてください）。"
        try:
            ctx["path"].unlink()
        except OSError:
            pass

    def _sw_from_full(self, ctx):
        """いまフル → セミ: かんたん作成と同じ変換（同じ型式の組を探してから）。"""
        def done(hit):
            try:
                if isinstance(hit, dict) and "__error__" not in hit:
                    self.planner.set_pairs(0, hit)
                items, report = self._sw_items(ctx, True)
                entry = report[0] if report else None
                if not entry or not entry.get("applied"):
                    return
                t = ES.targets_from_job(items, entry.get("nums"), f"A{ctx['n']}")
                self._sw_store(ctx, {no: v["to"] for no, v in t.items()}, list(entry.get("review") or []))
                if self.page == "power":
                    self._render()
            except Exception:
                pass
        self._spawn(lambda: self.planner.find_pairs(0), done)

    def _sw_store(self, ctx, to_vals, review):
        cur, want, n, old, job = ctx["cur"], ctx["want"], ctx["n"], ctx["old"] or {}, ctx["job"]
        if not to_vals:
            return
        cur_vals = ES.values_of(ctx["raw"], to_vals, n)
        verified = dict(old.get("verified") or {})
        verified[cur] = {str(k): v for k, v in cur_vals.items()}
        rows = ctx["rows"]
        rec = {"cnc_id": job["cnc_id"], "model": ctx["model"], "kind": rows[0]["kind"], "axis": ctx["axis"], "axis_no": n,
               "unit": ctx["unit"], "seiban": ctx["seiban"], "motor_temp": rows[0].get("motor") == "temp",
               "meas": {k: list(v) for k, v in (self.meas or {}).items()}, "host": job["host"], "port": job["port"],
               "values": {cur: verified[cur], want: {str(k): v for k, v in to_vals.items()}}, "verified": verified,
               "stage": cur, "review": [int(x) for x in review],
               "full_backup": ctx.get("full_backup", old.get("full_backup") or ""),
               "write_state": "", "origin": old.get("origin") or "",
               "ds0300_own": bool(old.get("ds0300_own")) and ES.has_ds0300((self._checked or {}).get("alarms")),
               "ds0300_print": old.get("ds0300_print") or [], "ds0300_at": old.get("ds0300_at") or "",
               "to_stage": want, "step": "ready", "programs": dict(old.get("programs") or {}), "v": ES.VERSION}
        if not ES.ready(rec, want):
            return
        self._sw_put_program(rec, ctx["path"], want)
        ES.save(ctx["path"], rec)
        self._sw_ready_note = (f"{ES.STAGE_JA[want]}への切り替えも用意しました。切り替えるときは、非常停止を押して、"
                               "確認ボタンを押すだけです。")
