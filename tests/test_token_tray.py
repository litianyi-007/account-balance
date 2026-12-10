"""Windows tray app: totals, stale refresh, credential vault, and a UI smoke test."""

from __future__ import annotations

import os
import threading
import unittest
import uuid
from unittest import mock

from TokenTray.credentials import DEEPSEEK, VOLC_AK, VOLC_SK, ZHIPU, CredentialStore, MemoryCredentials, mask_key
from TokenTray.iconart import render_rgba, write_ico
from TokenTray.motion import anchored_capsule, ease_out_cubic, lerp_rect, mix_hex, snap_point
from TokenTray.present import card_view, format_token_amount, status_line, summary_rows, total_text
from TokenTray.store import (
    FAILED,
    LOADED,
    NOT_CONFIGURED,
    SAMPLE_DEEPSEEK,
    SAMPLE_VOLC,
    SAMPLE_ZHIPU,
    BalanceStore,
    LiveQueries,
    ProviderState,
    make_store,
)


class _Queries:
    def __init__(self, deepseek=None, volc=None, zhipu=None):
        self.deepseek_fn = deepseek
        self.volc_fn = volc
        self.zhipu_fn = zhipu
        self.deepseek_calls = []
        self.volc_calls = []

    def deepseek(self, key):
        self.deepseek_calls.append(key)
        if self.deepseek_fn:
            return self.deepseek_fn(key)
        return SAMPLE_DEEPSEEK

    def volc(self, access_key, secret_key):
        self.volc_calls.append((access_key, secret_key))
        if self.volc_fn:
            return self.volc_fn(access_key, secret_key)
        return SAMPLE_VOLC

    def zhipu(self, key):
        if self.zhipu_fn:
            return self.zhipu_fn(key)
        return SAMPLE_ZHIPU


def _configured_store(queries=None, environ=None) -> BalanceStore:
    creds = MemoryCredentials()
    creds.save(DEEPSEEK, "sk-stored-key-1234")
    creds.save(VOLC_AK, "AKLTexamplekey1234")
    creds.save(VOLC_SK, "secretkeyvalue5678")
    creds.save(ZHIPU, "zhipu-demo-key-9999")
    return BalanceStore(creds, queries or _Queries(), environ={} if environ is None else environ)


class MotionTests(unittest.TestCase):
    def test_ease_lerp_and_color(self):
        self.assertEqual(ease_out_cubic(0), 0)
        self.assertEqual(ease_out_cubic(1), 1)
        self.assertGreater(ease_out_cubic(0.4), 0.4)
        self.assertEqual(lerp_rect((0, 0, 10, 10), (10, 20, 40, 50), 0.5), (5, 10, 25, 30))
        self.assertEqual(mix_hex("#000000", "#ffffff", 0.5), "#808080")

    def test_snap_and_capsule_anchor_roundtrip(self):
        self.assertEqual(snap_point(10, 40, 100, 50, (0, 0, 800, 600)), (8, 40))
        self.assertEqual(snap_point(400, 400, 100, 50, (0, 0, 800, 600)), (400, 400))
        capsule = anchored_capsule((100, 80, 448, 500), 304, 56)
        self.assertEqual(capsule, (172, 80, 304, 56))
        restored_x = capsule[0] + capsule[2] // 2 - 448 // 2
        self.assertEqual(restored_x, 100)


class MaskTests(unittest.TestCase):
    def test_mask_keeps_ends_only(self):
        secret = "sk-a1b2cdef5678"
        masked = mask_key(secret)
        self.assertEqual(masked, "sk-a****5678")
        self.assertNotIn("b2cdef", masked)
        self.assertEqual(mask_key(""), "(未设置)")
        self.assertEqual(mask_key("short"), "*****")


class PresentTests(unittest.TestCase):
    def test_sample_total_and_status_line(self):
        store = make_store(preview=True, credentials=MemoryCredentials(), environ={})
        self.assertEqual(total_text(store), "222.23")
        line = status_line(store)
        self.assertEqual(line, "DeepSeek 可调用 · 火山 正常 · 智谱 正常")
        self.assertNotIn("¥", line)
        self.assertNotIn("99", line)
        rows = {row.provider: row for row in summary_rows(store)}
        self.assertEqual(rows["deepseek"].amount, "¥59.17")
        self.assertEqual(rows["volc"].amount, "¥63.08")
        self.assertEqual(rows["zhipu"].amount, "¥99.98")
        self.assertEqual(rows["zhipu"].status, "现金余额")

    def test_failed_provider_is_left_out_of_the_total(self):
        store = make_store(preview=True, credentials=MemoryCredentials(), environ={})
        store.states["volc"] = ProviderState(FAILED, error="nope")
        self.assertEqual(total_text(store), "159.15")

    def test_token_amount_and_effective_packages(self):
        self.assertEqual(format_token_amount(125000000), "1.25亿")
        self.assertEqual(format_token_amount(50000), "5.00万")
        store = make_store(preview=True, credentials=MemoryCredentials(), environ={})
        card = card_view(store, "zhipu")
        labels = [label for label, _value in card.details]
        self.assertIn("GLM-4.6 资源包", labels)
        self.assertNotIn("旧包", labels)
        self.assertIn(("周配额", "已用 40.0%"), card.details)
        window = next(value for label, value in card.details if label == "5h Token 窗口")
        self.assertIn("2026-08-20 10:00", window)
        self.assertNotIn("+08", window)

    def test_arrears_status(self):
        store = make_store(preview=True, credentials=MemoryCredentials(), environ={})
        data = dict(SAMPLE_VOLC)
        data["ArrearsBalance"] = "12.00"
        store.states["volc"] = ProviderState(LOADED, data)
        row = {item.provider: item for item in summary_rows(store)}["volc"]
        self.assertEqual(row.status, "有欠费")
        self.assertEqual(row.color, "#ff453a")


class StoreTests(unittest.TestCase):
    def test_missing_credentials_do_not_query(self):
        queries = _Queries()
        store = BalanceStore(MemoryCredentials(), queries, environ={})
        store.refresh_all()
        self.assertEqual(store.get("deepseek").kind, NOT_CONFIGURED)
        self.assertEqual(store.get("volc").kind, NOT_CONFIGURED)
        self.assertEqual(store.get("zhipu").kind, NOT_CONFIGURED)
        self.assertEqual(queries.deepseek_calls, [])

    def test_environment_overrides_vault(self):
        queries = _Queries()
        store = _configured_store(queries, environ={"DEEPSEEK_API_KEY": "env-key-abcdef99"})
        store.refresh_provider("deepseek")
        self.assertEqual(queries.deepseek_calls, ["env-key-abcdef99"])
        self.assertEqual(store.cred("deepseek").source, "环境变量")
        self.assertNotIn("env-key-abcdef99", store.cred("deepseek").masked)

    def test_partial_volc_pair_is_not_configured(self):
        creds = MemoryCredentials()
        creds.save(VOLC_AK, "AKLTexamplekey1234")
        store = BalanceStore(creds, _Queries(), environ={})
        info, _secret = store.resolve("volc")
        self.assertFalse(info.configured)

    def test_failure_keeps_stale_data(self):
        def boom(_key):
            raise RuntimeError("network down")

        store = _configured_store(_Queries(deepseek=boom))
        store.states["deepseek"] = ProviderState(LOADED, SAMPLE_DEEPSEEK)
        store.refresh_provider("deepseek")
        self.assertEqual(store.get("deepseek").kind, LOADED)
        self.assertEqual(store.get("deepseek").data, SAMPLE_DEEPSEEK)
        self.assertEqual(store.last_refresh_failed, "刷新失败，当前显示上次数据")

    def test_first_failure_is_visible(self):
        def boom(_key):
            raise RuntimeError("network down")

        store = _configured_store(_Queries(deepseek=boom))
        store.refresh_provider("deepseek")
        self.assertEqual(store.get("deepseek").kind, FAILED)
        self.assertIn("network down", store.get("deepseek").error)
        self.assertIsNone(store.last_refresh_failed)

    def test_kick_reuses_the_running_refresh(self):
        started = threading.Event()
        release = threading.Event()

        def block(key):
            started.set()
            release.wait(3)
            return SAMPLE_DEEPSEEK

        store = _configured_store(_Queries(deepseek=block))
        store.kick_refresh()
        self.assertTrue(started.wait(2))
        store.kick_refresh()
        release.set()
        self.assertIsNotNone(store._worker)
        store._worker.join(3)
        self.assertEqual(len(store.queries.deepseek_calls), 1)
        self.assertEqual(store.get("zhipu").kind, LOADED)


class LiveQueryTests(unittest.TestCase):
    def test_zhipu_addons_are_optional(self):
        import check_balance as cb

        with mock.patch.object(cb, "query_zhipu_account", return_value={"balance": 1, "availableBalance": 1.5}):
            with mock.patch.object(cb, "query_zhipu_balance", side_effect=RuntimeError("no rows")):
                with mock.patch.object(cb, "query_zhipu", side_effect=RuntimeError("no quota")):
                    data = LiveQueries().zhipu("k")
        self.assertEqual(data["account"]["availableBalance"], 1.5)
        self.assertIsNone(data["rows"])
        self.assertIsNone(data["quota"])

    def test_zhipu_account_failure_propagates(self):
        import check_balance as cb

        with mock.patch.object(cb, "query_zhipu_account", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                LiveQueries().zhipu("k")


class IconTests(unittest.TestCase):
    def test_tile_is_rounded(self):
        raw = render_rgba(32)
        self.assertEqual(raw[3], 0)
        center = (16 * 32 + 16) * 4
        self.assertGreater(raw[center + 3], 200)
        stem = (9 * 32 + 16) * 4
        self.assertGreater(raw[stem], 240)
        self.assertGreater(raw[stem + 1], 240)
        self.assertGreater(raw[stem + 2], 240)

    def test_ico_header(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Token.ico"
            write_ico(path, sizes=(16, 32))
            blob = path.read_bytes()
        self.assertEqual(blob[:4], b"\x00\x00\x01\x00")
        self.assertGreater(len(blob), 1000)


@unittest.skipUnless(os.name == "nt", "windows credential manager")
class CredentialVaultTests(unittest.TestCase):
    def test_roundtrip_does_not_touch_the_app_vault(self):
        store = CredentialStore(prefix=f"TokenTray.Test.{uuid.uuid4().hex}")
        secret = "sk-test-value-9876"
        try:
            self.assertIsNone(store.load(DEEPSEEK))
            self.assertFalse(store.save(DEEPSEEK, ""))
            self.assertTrue(store.save(DEEPSEEK, secret))
            self.assertEqual(store.load(DEEPSEEK), secret)
            self.assertTrue(store.save(ZHIPU, "密钥-测试-1234"))
            self.assertEqual(store.load(ZHIPU), "密钥-测试-1234")
            self.assertTrue(store.delete(DEEPSEEK))
            self.assertIsNone(store.load(DEEPSEEK))
        finally:
            store.delete(DEEPSEEK)
            store.delete(ZHIPU)
            store.delete(VOLC_AK)
            store.delete(VOLC_SK)


class UsageTests(unittest.TestCase):
    def test_volc_keeps_the_last_24_hours_and_inference_prices(self):
        from datetime import datetime, timedelta, timezone
        from TokenTray.usage import volc_prices, volc_report

        now = datetime(2026, 12, 10, 20, 0, tzinfo=timezone(timedelta(hours=8)))
        usage = {
            "Fields": [
                {"Name": "AccountID"}, {"Name": "Day"}, {"Name": "Hour"},
                {"Name": "InputTokens"}, {"Name": "CacheTokensHit"},
                {"Name": "OutputTokens"}, {"Name": "TotalTokens"}, {"Name": "ReqCnt"},
            ],
            "Data": [
                ["2100", "2026-12-09", "19", "9", "0", "1", "10", "1"],
                ["2100", "2026-12-09", "21", "12000", "800", "3400", "16200", "128"],
                ["2100", "2026-12-10", "18", "10", "0", "4", "14", "2"],
            ],
        }
        report = volc_report(usage, [{
            "FoundationModelName": "doubao-seed-1-6",
            "ChargeItems": [
                {"Type": "LoraFinetune", "Price": 9, "UnitCode": "千tokens"},
                {"Type": "InferencePrompt", "Price": 0.0008, "OriginalPrice": 0.001, "UnitCode": "千tokens"},
                {"Type": "InferenceCompletion", "Price": 0.002, "UnitCode": "千tokens"},
            ],
        }], now)
        self.assertEqual([row.when for row in report.records], ["12-10 18:00", "12-09 21:00"])
        self.assertEqual(report.summary[0], ("请求", "130"))
        self.assertEqual(report.prices[0].model, "doubao-seed-1-6")
        self.assertEqual(report.prices[0].lines[0][0], "输入")
        self.assertIn("标价", report.prices[0].lines[0][1])
        self.assertNotIn("Lora", " ".join(line for _label, line in report.prices[0].lines))
        joined = " ".join(row.detail for row in report.records)
        self.assertNotIn("2100", joined)

    def test_zhipu_bill_hides_the_key_and_old_days(self):
        from datetime import datetime, timedelta, timezone
        from TokenTray.usage import zhipu_report

        now = datetime(2026, 12, 10, 20, 0, tzinfo=timezone(timedelta(hours=8)))
        report = zhipu_report([
            {
                "billingDate": "2026-12-10",
                "modelCode": "glm-4.6",
                "tokenType": "输入",
                "usageCount": 10000,
                "apiUsage": 12,
                "settlementAmount": 0.08,
                "apiKey": "sk-secret-should-not-appear",
            },
            {"billingDate": "2026-12-08", "modelCode": "glm-old", "usageCount": 1, "settlementAmount": 1},
        ], 0.02, now)
        self.assertEqual(len(report.records), 1)
        self.assertEqual(report.records[0].title, "glm-4.6 · 输入")
        self.assertIn("约 ¥8", report.records[0].amount)
        self.assertEqual(report.summary[0], ("今日消费", "¥0.02"))
        blob = report.records[0].title + report.records[0].detail + report.records[0].amount
        self.assertNotIn("sk-secret", blob)
        self.assertNotIn("glm-old", blob)

    def test_deepseek_explains_the_missing_ledger(self):
        from TokenTray.usage import deepseek_report

        report = deepseek_report()
        self.assertEqual(report.records, ())
        self.assertIn("登录态", report.note)
        self.assertEqual(report.prices[0].model, "deepseek-flash")
        self.assertIn("高峰", report.prices[0].lines[0][1])


@unittest.skipUnless(os.name == "nt", "windows ui")
class PanelSmokeTests(unittest.TestCase):
    def test_windows_stay_off_the_taskbar(self):
        from TokenTray.ui import TokenApp
        from TokenTray.winutil import window_exstyle

        tool = 0x80
        appwindow = 0x40000
        app = TokenApp(preview=True)
        try:
            app.root.update_idletasks()
            app.panel.present_capsule(refresh=False, center=True)
            app.root.update_idletasks()
            app.root.update()
            for widget in (app.root, app.panel.win):
                style = window_exstyle(widget.winfo_id())
                self.assertTrue(style & tool)
                self.assertFalse(style & appwindow)
            self.assertTrue(app.panel.win.winfo_viewable())

            app.open_settings(hide_panel=False)
            app.root.update_idletasks()
            app.root.update()
            style = window_exstyle(app.settings.win.winfo_id())
            self.assertTrue(style & tool)
            self.assertFalse(style & appwindow)
        finally:
            app.quit()

    def test_preview_panel_and_settings_render_without_secrets(self):
        from TokenTray.ui import TokenApp

        app = TokenApp(preview=True)
        try:
            app.panel.show(refresh=False)
            app.root.update_idletasks()
            app.root.update()
            panel_text = "\n".join(_widget_text(app.panel.win))
            self.assertIn("222.23", panel_text)
            self.assertIn("DeepSeek", panel_text)
            self.assertIn("火山引擎", panel_text)
            self.assertIn("智谱", panel_text)
            self.assertGreater(app.panel.win.winfo_height(), 280)
            self.assertNotIn("sk-a1b2cdef5678", panel_text)
            self.assertNotIn("secretkeyvalue5678", panel_text)

            app.panel._select("zhipu")
            app.root.update_idletasks()
            zhipu_text = "\n".join(_widget_text(app.panel.win))
            self.assertIn("现金余额", zhipu_text)
            self.assertIn("99.98", zhipu_text)
            self.assertNotIn("zhipu-demo-key-9999", zhipu_text)
            app.panel._toggle_details("zhipu")
            app.root.update_idletasks()
            detail_text = "\n".join(_widget_text(app.panel.win))
            self.assertIn("已用 40.0%", detail_text)
            self.assertIn("2026-08-20 10:00", detail_text)
            self.assertNotIn("+08:00", detail_text)

            app.open_settings(hide_panel=False)
            app.root.update_idletasks()
            app.root.update()
            settings_text = "\n".join(_widget_text(app.settings.win))
            self.assertIn("凭据管理器", settings_text)
            self.assertIn("已配置", settings_text)
            self.assertIn("sk-a****5678", settings_text)
            self.assertLess(app.settings.win.winfo_height(), 1400)
            self.assertGreater(app.settings.win.winfo_height(), 400)
            self.assertNotIn("sk-a1b2cdef5678", settings_text)
            self.assertNotIn("secretkeyvalue5678", settings_text)
            self.assertNotIn("zhipu-demo-key-9999", settings_text)
        finally:
            app.quit()

    def test_drag_and_capsule_roundtrip(self):
        from TokenTray.ui import TokenApp

        app = TokenApp(preview=True)
        try:
            app.panel.show(refresh=False)
            app.root.update_idletasks()
            app.root.update()
            origin_x = app.panel.win.winfo_rootx()
            origin_y = app.panel.win.winfo_rooty()
            self.assertGreater(app.panel.win.winfo_height(), 280)
            self.assertEqual(app.panel.mode, "expanded")

            self.assertTrue(app.panel._begin_drag(origin_x, origin_y))
            app.panel._update_drag(origin_x + 2, origin_y + 1)
            self.assertTrue(app.panel._end_drag())
            self.assertEqual(app.panel.win.winfo_rootx(), origin_x)

            self.assertTrue(app.panel._begin_drag(0, 0))
            app.panel._update_drag(70, 36)
            app.root.update_idletasks()
            self.assertGreaterEqual(app.panel.win.winfo_rootx(), origin_x + 40)
            self.assertGreaterEqual(app.panel.win.winfo_rooty(), origin_y + 20)
            self.assertFalse(app.panel._end_drag())

            app.panel.collapse()
            app.root.update_idletasks()
            self.assertEqual(app.panel.mode, "capsule")
            self.assertLess(app.panel.win.winfo_height(), 80)
            self.assertGreater(app.panel.win.winfo_width(), 240)
            capsule_text = "\n".join(_widget_text(app.panel.win))
            self.assertIn("222.23", capsule_text)
            self.assertIn("Token", capsule_text)
            self.assertNotIn("sk-a1b2cdef5678", capsule_text)

            app.panel.expand()
            app.root.update_idletasks()
            self.assertEqual(app.panel.mode, "expanded")
            self.assertGreater(app.panel.win.winfo_height(), 280)
            self.assertFalse(app.panel.capsule.winfo_ismapped())

            app.panel._open_usage("volc")
            app.root.update_idletasks()
            usage_text = "\n".join(_widget_text(app.panel.win))
            self.assertIn("近 24 小时", usage_text)
            self.assertIn("128 次", usage_text)
            self.assertIn("¥0.0008", usage_text)
            self.assertNotIn("可用余额", usage_text)
            app.panel._open_usage("deepseek")
            app.root.update_idletasks()
            deepseek_text = "\n".join(_widget_text(app.panel.win))
            self.assertIn("deepseek-flash", deepseek_text)
            self.assertIn("登录态", deepseek_text)
            app.panel._close_usage()
            app.root.update_idletasks()
            self.assertIn("222.23", "\n".join(_widget_text(app.panel.win)))
        finally:
            app.quit()

    def test_capsule_dims_until_hover(self):
        from TokenTray.ui import TokenApp

        app = TokenApp(preview=True)
        try:
            panel = app.panel
            panel.present_capsule(refresh=False, center=True)
            app.root.update_idletasks()
            panel._stop_capsule_dim()
            panel._capsule_focused = lambda: False
            panel._capsule_hot = False
            panel._drag_active = False
            panel._alpha_target = None
            panel._apply_capsule_opacity(animate=False)
            self.assertAlmostEqual(float(panel.win.attributes("-alpha")), 0.2, places=2)

            panel._capsule_enter()
            self.assertTrue(panel._capsule_hot)
            self.assertAlmostEqual(float(panel.win.attributes("-alpha")), 1.0, places=2)

            if not panel._pointer_inside(panel.capsule):
                panel._capsule_leave()
                self.assertFalse(panel._capsule_hot)
                self.assertAlmostEqual(float(panel.win.attributes("-alpha")), 0.2, places=2)
            else:
                panel._capsule_hot = False
                panel._alpha_target = None
                panel._apply_capsule_opacity(animate=False)
                self.assertAlmostEqual(float(panel.win.attributes("-alpha")), 0.2, places=2)

            panel._capsule_focused = lambda: True
            panel._alpha_target = None
            panel._apply_capsule_opacity(animate=False)
            self.assertAlmostEqual(float(panel.win.attributes("-alpha")), 1.0, places=2)

            panel._capsule_focused = lambda: False
            panel._capsule_hot = False
            panel._alpha_target = None
            panel._apply_capsule_opacity(animate=False)
            panel.expand()
            app.root.update_idletasks()
            self.assertEqual(panel.mode, "expanded")
            self.assertAlmostEqual(float(panel.win.attributes("-alpha")), 1.0, places=2)
        finally:
            app.quit()

    def test_launch_shows_capsule_and_morph_keeps_both_layouts(self):
        from TokenTray.ui import CAPSULE_H, TokenApp

        app = TokenApp(preview=True)
        try:
            panel = app.panel
            panel.present_capsule(refresh=False, center=True)
            app.root.update_idletasks()
            app.root.update()
            self.assertEqual(panel.mode, "capsule")
            self.assertLess(panel.win.winfo_height(), 80)
            self.assertGreater(panel.win.winfo_width(), 240)
            self.assertTrue(panel.capsule.winfo_ismapped())
            self.assertIn("222.23", "\n".join(_widget_text(panel.win)))

            panel._motion = True
            panel.expand()
            app.root.update_idletasks()
            self.assertEqual(panel.mode, "expanded")
            self.assertTrue(panel._mode_anim)
            self.assertTrue(panel._shell_frozen)
            self.assertTrue(panel.capsule.winfo_ismapped())
            self.assertEqual(panel.capsule.winfo_height(), CAPSULE_H)
            self.assertGreater(panel.shell.winfo_height(), 280)
            self.assertGreater(panel.win.winfo_height(), 280)

            panel.motion.cancel()
            panel._motion = False
            panel.mode = "capsule"
            panel._mode_anim = False
            panel.expand()
            app.root.update_idletasks()
            self.assertGreater(panel.win.winfo_height(), 280)
            self.assertFalse(panel.capsule.winfo_ismapped())
            self.assertFalse(panel._shell_frozen)
        finally:
            app.quit()


def _widget_text(widget) -> list[str]:
    found = []
    try:
        if widget.winfo_class() in {"Label", "Button", "TLabel"}:
            text = widget.cget("text")
            if text:
                found.append(str(text))
    except Exception:
        return found
    for child in widget.winfo_children():
        found.extend(_widget_text(child))
    return found


if __name__ == "__main__":
    unittest.main()
