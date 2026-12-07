"""真实多维表格引擎专项测试。

重点验证三件事：
1. 值格式双向转换 —— 飞书的值结构复杂（毫秒/对象/数组），转错就是脏数据
2. 接口契约一致   —— 真实引擎与本地引擎必须同接口，否则机器人要感知差异
3. 错误可操作     —— 权限没开时要给出申请链接，不能只说「失败了」
"""
import json
import unittest

import bootstrap  # noqa: F401
from bots.feishu.bitable import BitableEngine, BitableError
from bots.feishu.openapi_bitable import (FEISHU_TO_LOCAL_TYPE,
                                         LOCAL_TO_FEISHU_TYPE,
                                         OpenApiBitableEngine, _date_to_ms,
                                         _from_feishu, _ms_to_date,
                                         _plain_text, _to_feishu)


class TestValueConversion(unittest.TestCase):
    """本地值 <-> 飞书值。这些转换错了会写出脏数据。"""

    def test_text_roundtrip(self):
        spec = {"key": "域名", "type": "text"}
        self.assertEqual(_to_feishu(spec, "example.com"), "example.com")

    def test_text_from_feishu_flat_string(self):
        spec = {"key": "域名", "type": "text"}
        self.assertEqual(_from_feishu(spec, "example.com"), "example.com")

    def test_text_from_feishu_segments(self):
        """飞书富文本返回的是片段数组，要压平。"""
        spec = {"key": "域名", "type": "text"}
        val = [{"text": "abc", "type": "text"}, {"text": "def", "type": "text"}]
        self.assertEqual(_from_feishu(spec, val), "abcdef")

    def test_number(self):
        spec = {"key": "金额", "type": "number"}
        self.assertEqual(_to_feishu(spec, "1234.5"), 1234.5)
        self.assertEqual(_from_feishu(spec, 1234.5), 1234.5)

    def test_number_invalid_raises(self):
        spec = {"key": "金额", "type": "number"}
        with self.assertRaises(BitableError):
            _to_feishu(spec, "不是数字")

    def test_date_to_ms(self):
        """飞书日期是毫秒时间戳，本地是 YYYY-MM-DD。"""
        spec = {"key": "到期", "type": "date"}
        ms = _to_feishu(spec, "2026-12-01")
        self.assertIsInstance(ms, int)
        self.assertGreater(ms, 0)

    def test_date_from_ms(self):
        spec = {"key": "到期", "type": "date"}
        ms = _date_to_ms("2026-12-01")
        self.assertEqual(_from_feishu(spec, ms), "2026-12-01")

    def test_date_roundtrip(self):
        """日期往返必须一致，差一天就是业务 bug。"""
        spec = {"key": "到期", "type": "date"}
        for d in ("2026-01-01", "2026-12-31", "2027-06-15"):
            self.assertEqual(_from_feishu(spec, _to_feishu(spec, d)), d)

    def test_checkbox(self):
        spec = {"key": "启用", "type": "checkbox"}
        self.assertIs(_to_feishu(spec, 1), True)
        self.assertIs(_from_feishu(spec, True), True)

    def test_select_from_object(self):
        """单选返回的是 {"text":..,"id":..}，要取 text。"""
        spec = {"key": "状态", "type": "select"}
        self.assertEqual(_from_feishu(spec, {"text": "正常", "id": "opt1"}), "正常")

    def test_select_from_plain(self):
        spec = {"key": "状态", "type": "select"}
        self.assertEqual(_from_feishu(spec, "正常"), "正常")

    def test_multiselect_from_objects(self):
        spec = {"key": "标签", "type": "multiSelect"}
        val = [{"text": "运维"}, {"text": "开发"}]
        self.assertEqual(_from_feishu(spec, val), ["运维", "开发"])

    def test_multiselect_from_comma_string(self):
        spec = {"key": "标签", "type": "multiSelect"}
        self.assertEqual(_to_feishu(spec, "a,b"), ["a", "b"])

    def test_url_from_object(self):
        """超链接返回 {"text":..,"link":..}，要取 link。"""
        spec = {"key": "首页", "type": "url"}
        val = {"text": "官网", "link": "https://example.com"}
        self.assertEqual(_from_feishu(spec, val), "https://example.com")

    def test_url_to_object(self):
        spec = {"key": "首页", "type": "url"}
        out = _to_feishu(spec, "https://example.com")
        self.assertEqual(out["link"], "https://example.com")

    def test_empty_values(self):
        self.assertEqual(_from_feishu({"type": "text"}, None), "")
        self.assertEqual(_from_feishu({"type": "multiSelect"}, None), [])

    def test_plain_text_variants(self):
        self.assertEqual(_plain_text("abc"), "abc")
        self.assertEqual(_plain_text({"text": "abc"}), "abc")
        self.assertEqual(_plain_text([{"text": "a"}, {"text": "b"}]), "ab")
        self.assertEqual(_plain_text(None), "")


class TestTypeMapping(unittest.TestCase):
    def test_local_to_feishu_covers_all_types(self):
        from bots.feishu.bitable import FIELD_TYPES

        for t in FIELD_TYPES:
            self.assertIn(t, LOCAL_TO_FEISHU_TYPE, f"类型 {t} 没有飞书映射")

    def test_feishu_to_local_is_valid(self):
        from bots.feishu.bitable import FIELD_TYPES

        for num, t in FEISHU_TO_LOCAL_TYPE.items():
            self.assertIn(t, FIELD_TYPES, f"飞书类型 {num} 映射到了未知本地类型 {t}")


class TestParseId(unittest.TestCase):
    """record_id 两种引擎的兼容——这是卡片按钮能点的前提。"""

    def test_local_engine_parses_digit_string(self):
        self.assertEqual(BitableEngine.parse_id("12"), 12)
        self.assertEqual(BitableEngine.parse_id(12), 12)

    def test_local_engine_keeps_feishu_id(self):
        """本地引擎遇到飞书 ID 要原样返回，不能崩。"""
        self.assertEqual(BitableEngine.parse_id("recuGNwLxE2"), "recuGNwLxE2")

    def test_real_engine_returns_string(self):
        self.assertEqual(OpenApiBitableEngine.parse_id(12), "12")
        self.assertEqual(OpenApiBitableEngine.parse_id("recuGNwLxE2"), "recuGNwLxE2")

    def test_none_becomes_empty(self):
        self.assertEqual(BitableEngine.parse_id(None), "")
        self.assertEqual(OpenApiBitableEngine.parse_id(None), "")


class TestEngineInterface(unittest.TestCase):
    """两个引擎必须同接口，否则机器人要感知差异。"""

    REQUIRED = ("create_table", "get_table", "list_tables", "field_keys",
                "field_spec", "validate", "add_record", "update_record",
                "delete_record", "get_record", "list_records", "find_records",
                "count", "parse_id")

    def test_both_engines_have_same_methods(self):
        for name in self.REQUIRED:
            self.assertTrue(hasattr(BitableEngine, name), f"本地引擎缺 {name}")
            self.assertTrue(hasattr(OpenApiBitableEngine, name), f"真实引擎缺 {name}")

    def test_real_engine_requires_app_token(self):
        with self.assertRaises(BitableError):
            OpenApiBitableEngine(client=None, app_token="")

    def test_real_engine_accepts_table_map(self):
        eng = OpenApiBitableEngine(client=None, app_token="bascnX",
                                   table_map={"域名资产表": "tblABC"})
        self.assertEqual(eng._table_map["域名资产表"], "tblABC")


class TestErrorExplain(unittest.TestCase):
    """错误要能照着做，不能只说「失败了」。"""

    def test_permission_error_mentions_scope_and_link(self):
        msg = ("Access denied. One of the following scopes is required: [bitable:app]. "
               "点击链接申请：https://open.feishu.cn/app/cli_x/auth?q=bitable:app")
        out = OpenApiBitableEngine._explain(99991672, msg)
        self.assertIn("权限", out)
        self.assertIn("bitable:app", out)
        self.assertIn("https://", out)

    def test_app_id_error(self):
        out = OpenApiBitableEngine._explain(99991663, "")
        self.assertIn("App ID", out)

    def test_secret_error(self):
        out = OpenApiBitableEngine._explain(99991668, "")
        self.assertIn("Secret", out)

    def test_not_found_error(self):
        out = OpenApiBitableEngine._explain(1254005, "table not found")
        self.assertIn("app_token", out)

    def test_unknown_error_keeps_code(self):
        out = OpenApiBitableEngine._explain(12345, "weird")
        self.assertIn("12345", out)


class TestLocalEngineStillWorks(unittest.TestCase):
    """改造不能破坏本地引擎。"""

    def setUp(self):
        from core.db import Database

        self.db = Database(":memory:")
        self.eng = BitableEngine(self.db)
        self.eng.create_table("测试表", [
            {"key": "名称", "type": "text", "required": True},
            {"key": "金额", "type": "number"},
            {"key": "到期", "type": "date"},
        ])

    def tearDown(self):
        self.db.close()

    def test_crud(self):
        rid = self.eng.add_record("测试表", {"名称": "a", "金额": 10, "到期": "2026-12-01"})
        self.assertIsInstance(rid, int)
        rec = self.eng.get_record("测试表", rid)
        self.assertEqual(rec["fields"]["名称"], "a")
        self.eng.update_record("测试表", rid, {"金额": 20})
        self.assertEqual(self.eng.get_record("测试表", rid)["fields"]["金额"], 20)
        self.assertTrue(self.eng.delete_record("测试表", rid))
        self.assertIsNone(self.eng.get_record("测试表", rid))

    def test_validation_still_applies(self):
        with self.assertRaises(BitableError):
            self.eng.add_record("测试表", {"金额": 10})   # 缺必填
        with self.assertRaises(BitableError):
            self.eng.add_record("测试表", {"名称": "a", "不存在": 1})

    def test_parse_id_used_in_callback_path(self):
        rid = self.eng.add_record("测试表", {"名称": "a"})
        # 模拟卡片回调传来的字符串 ID
        self.assertEqual(self.eng.parse_id(str(rid)), rid)


if __name__ == "__main__":
    unittest.main()
