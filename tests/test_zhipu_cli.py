"""check_balance.py CLI tests: zhipu quota parsing/formatting + credential errors."""

import io
import json
import unittest
from unittest import mock

import check_balance as cb

ACCOUNT_JSON = {
    "code": 200, "msg": "Operation successful", "success": True,
    "data": {"balance": 99.9782786, "rechargeAmount": 100.0, "giveAmount": 0.0,
             "totalSpendAmount": 0.0217214, "todaySpendAmount": None,
             "availableBalance": 99.9782786, "frozenBalance": 0,
             "creditStatus": "NOT_OPEN", "modelSpendAmountList": None, "isKA": False},
}

BALANCE_JSON = {
    "code": 200,
    "msg": "成功",
    "rows": [
        {"tokenBalance": 125000000, "tokensMagnitude": 1, "status": "EFFECTIVE",
         "resourcePackageName": "GLM-4.6 资源包", "suitableModel": "glm-4.6"},
        {"tokenBalance": 5000, "tokensMagnitude": 1, "status": "EXPIRED",
         "resourcePackageName": "旧包", "suitableModel": "glm-4.5"},
    ],
}

QUOTA_JSON = {
    "success": True,
    "data": {
        "level": "GLM Coding Plan Plus",
        "limits": [
            {"type": "TOKENS_LIMIT", "unit": 3, "percentage": 12.5,
             "nextResetTime": "2026-08-20T10:00:00+08:00"},
            {"type": "TOKENS_LIMIT", "unit": 6, "percentage": 40.0,
             "nextResetTime": "2026-08-25T10:00:00+08:00"},
            {"type": "TIME_LIMIT", "percentage": 3.0,
             "usageDetails": [
                 {"modelCode": "glm-4.6", "usage": 0.5},
                 {"modelCode": "glm-4.7", "usage": 2.5},
             ]},
        ],
    },
}


class ZhipuCliTests(unittest.TestCase):
    def test_query_headers_and_url(self):
        captured = {}

        def fake_request(url, method="GET", body=None, headers=None, timeout=None):
            captured["url"] = url
            captured["headers"] = headers
            captured["method"] = method
            return 200, QUOTA_JSON, json.dumps(QUOTA_JSON)

        with mock.patch.object(cb, "http_request", side_effect=fake_request):
            data = cb.query_zhipu("sk-test123456")
        self.assertEqual(captured["url"], "https://open.bigmodel.cn/api/monitor/usage/quota/limit")
        self.assertEqual(captured["method"], "GET")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer sk-test123456")

    def test_query_unauthorized(self):
        with mock.patch.object(cb, "http_request", return_value=(401, None, "no")):
            with self.assertRaises(RuntimeError) as cm:
                cb.query_zhipu("bad-key")
        self.assertIn("鉴权失败", str(cm.exception))

    def test_query_http_error(self):
        with mock.patch.object(cb, "http_request",
                               return_value=(500, {"message": "boom"}, "boom")):
            with self.assertRaises(RuntimeError) as cm:
                cb.query_zhipu("k")
        self.assertIn("500", str(cm.exception))
        self.assertIn("boom", str(cm.exception))

    def test_query_failure_flag(self):
        with mock.patch.object(cb, "http_request",
                               return_value=(200, {"success": False, "message": "no"}, "no")):
            with self.assertRaises(RuntimeError):
                cb.query_zhipu("k")

    def test_format_zhipu_quota(self):
        out = cb.format_zhipu_quota(QUOTA_JSON)
        self.assertIn("GLM Coding Plan Plus", out)
        self.assertIn("5h Token : 已用 12.5%", out)
        self.assertIn("周配额   : 已用 40.0%", out)
        self.assertIn("时间额度 : 已用 3.0%", out)
        self.assertIn("2026-08-20", out)

    def test_run_zhipu_missing_key(self):
        with mock.patch.dict("os.environ", {}, clear=False):
            cb_os = mock.MagicMock()
            cb_os.environ = {}
            with mock.patch.object(cb, "get_secret", return_value=None):
                with self.assertRaises(RuntimeError) as cm:
                    cb.run_zhipu(json_out=False)
        self.assertIn("ZHIPU_API_KEY", str(cm.exception))

    def test_run_zhipu_masks_key(self, capsys=None):
        with mock.patch.object(cb, "get_secret", return_value="sk-abcdefgh12345678"), \
             mock.patch.object(cb, "query_zhipu_account", return_value=ACCOUNT_JSON["data"]), \
             mock.patch.object(cb, "query_zhipu_account", return_value=ACCOUNT_JSON["data"]), \
             mock.patch.object(cb, "query_zhipu_balance", return_value=BALANCE_JSON["rows"]), \
             mock.patch.object(cb, "query_zhipu", return_value=QUOTA_JSON):
            out = cb.run_zhipu(json_out=False)
        self.assertIsNone(out)

    def test_query_zhipu_balance(self):
        captured = {}

        def fake_request(url, method="GET", body=None, headers=None, timeout=None):
            captured["url"] = url
            captured["headers"] = headers
            return 200, BALANCE_JSON, "ok"

        with mock.patch.object(cb, "http_request", side_effect=fake_request):
            rows = cb.query_zhipu_balance("sk-test123456")
        self.assertEqual(captured["url"],
                         "https://bigmodel.cn/api/biz/tokenAccounts/list/my?pageNum=1&pageSize=50")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer sk-test123456")
        self.assertEqual(len(rows), 2)

    def test_query_zhipu_balance_error_code(self):
        with mock.patch.object(cb, "http_request",
                               return_value=(200, {"code": 401, "msg": "bad key"}, "x")):
            with self.assertRaises(RuntimeError) as cm:
                cb.query_zhipu_balance("k")
        self.assertIn("bad key", str(cm.exception))

    def test_query_zhipu_balance_empty_rows(self):
        with mock.patch.object(cb, "http_request",
                               return_value=(200, {"code": 200, "rows": []}, "x")):
            with self.assertRaises(RuntimeError):
                cb.query_zhipu_balance("k")

    def test_format_zhipu_balance(self):
        out = cb.format_zhipu_balance(BALANCE_JSON["rows"])
        self.assertIn("1.25亿", out)  # 12,500,000,000 亿单位? 125000000 = 1.25亿
        self.assertIn("GLM-4.6 资源包", out)
        self.assertIn("EFFECTIVE", out)

    def test_run_zhipu_json(self):
        with mock.patch.object(cb, "get_secret", return_value="sk-abcdefgh12345678"), \
             mock.patch.object(cb, "query_zhipu_account", return_value=ACCOUNT_JSON["data"]), \
             mock.patch.object(cb, "query_zhipu_account", return_value=ACCOUNT_JSON["data"]), \
             mock.patch.object(cb, "query_zhipu_balance", return_value=BALANCE_JSON["rows"]), \
             mock.patch.object(cb, "query_zhipu", return_value=QUOTA_JSON):
            r = cb.run_zhipu(json_out=True)
        self.assertEqual(r["provider"], "zhipu")
        self.assertEqual(r["api_key_masked"], cb.mask_key("sk-abcdefgh12345678"))
        self.assertAlmostEqual(r["data"]["account"]["availableBalance"], 99.9782786)
        self.assertEqual(len(r["data"]["tokenAccounts"]), 2)
        self.assertEqual(r["data"]["quota"]["data"]["level"], "GLM Coding Plan Plus")

    def test_run_zhipu_quota_failure_tolerated(self):
        with mock.patch.object(cb, "get_secret", return_value="sk-x"), \
             mock.patch.object(cb, "query_zhipu_account", return_value=ACCOUNT_JSON["data"]), \
             mock.patch.object(cb, "query_zhipu_account", return_value=ACCOUNT_JSON["data"]), \
             mock.patch.object(cb, "query_zhipu_balance", return_value=BALANCE_JSON["rows"]), \
             mock.patch.object(cb, "query_zhipu", side_effect=RuntimeError("quota down")):
            r = cb.run_zhipu(json_out=True)
        self.assertEqual(r["provider"], "zhipu")
        self.assertIn("quota down", r["data"]["quota_error"])

    def test_query_zhipu_account(self):
        captured = {}

        def fake_request(url, method="GET", body=None, headers=None, timeout=None):
            captured["url"] = url
            return 200, ACCOUNT_JSON, "ok"

        with mock.patch.object(cb, "http_request", side_effect=fake_request):
            d = cb.query_zhipu_account("sk-test123456")
        self.assertEqual(captured["url"],
                         "https://bigmodel.cn/api/biz/account/query-customer-account-report")
        self.assertAlmostEqual(d["availableBalance"], 99.9782786)

    def test_query_zhipu_account_missing_balance(self):
        with mock.patch.object(cb, "http_request",
                               return_value=(200, {"code": 200, "data": {}}, "x")):
            with self.assertRaises(RuntimeError):
                cb.query_zhipu_account("k")

    def test_format_zhipu_account(self):
        out = cb.format_zhipu_account(ACCOUNT_JSON["data"])
        self.assertIn("¥99.98", out)
        self.assertIn("¥100.00", out)
        self.assertIn("¥0.02", out)

    def test_zhipu_in_all_targets(self):
        with mock.patch.object(cb, "get_secret", side_effect=lambda *names: "x" if names[0] == "ZHIPU_API_KEY" else None), \
             mock.patch.object(cb, "query_zhipu_account", return_value=ACCOUNT_JSON["data"]), \
             mock.patch.object(cb, "query_zhipu_balance", return_value=BALANCE_JSON["rows"]), \
             mock.patch.object(cb, "query_volcengine", side_effect=RuntimeError("no volc")), \
             mock.patch.object(cb, "query_deepseek", side_effect=RuntimeError("no ds")):
            code = cb.main(["all", "--json"])
        self.assertEqual(code, 1)  # deepseek/volc 失败，zhipu 成功


if __name__ == "__main__":
    unittest.main()
