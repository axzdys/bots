"""共享底座测试：SQLite + FTS5（records / kv / audit）。"""
import json
import unittest

import bootstrap  # noqa: F401  sys.path + .env
from core.db import Database


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")

    def test_add_find_and_search_chinese(self):
        rid = self.db.add_record(
            "tg-omni-collector", "resource",
            {"title": "域名资产表设计", "tags": ["域名", "dns"]},
            raw_text="域名资产表设计与 FTS5 全文检索方案",
        )
        found = self.db.find_records(bot="tg-omni-collector", type="resource")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["data"]["title"], "域名资产表设计")
        self.assertEqual(found[0]["id"], rid)

        hits = self.db.search_records("tg-omni-collector", "全文检索")
        self.assertEqual(len(hits), 1)
        self.assertIn("全文检索", hits[0]["highlight"].replace("『", "").replace("』", ""))

    def test_fts_english_and_mixed(self):
        self.db.add_record("tg-deep-search", "note", {}, raw_text="deploy guide for sqlite FTS5 index")
        self.assertEqual(len(self.db.search_records("tg-deep-search", "sqlite")), 1)
        self.assertEqual(len(self.db.search_records("tg-deep-search", "deploy index")), 1)
        self.assertEqual(len(self.db.search_records("tg-deep-search", "不存在的词")), 0)

    def test_like_fallback_single_char(self):
        self.db.add_record("wx-social-crm", "friend", {"name": "张三"}, raw_text="张三 生日05-20 喜好咖啡")
        hits = self.db.search_records("wx-social-crm", "咖")
        self.assertEqual(len(hits), 1)

    def test_update_reindex_and_delete(self):
        rid = self.db.add_record("wx-quick-ledger", "expense", {"item": "午餐"}, raw_text="午餐 28元")
        self.assertEqual(len(self.db.search_records("wx-quick-ledger", "午餐")), 1)
        self.db.update_record(rid, {"item": "火锅聚餐"}, raw_text="火锅聚餐 128元")
        self.assertEqual(len(self.db.search_records("wx-quick-ledger", "火锅")), 1)
        self.assertEqual(len(self.db.search_records("wx-quick-ledger", "午餐")), 0)
        self.db.delete_record(rid)
        self.assertEqual(len(self.db.search_records("wx-quick-ledger", "火锅")), 0)
        self.assertIsNone(self.db.get_record(rid))

    def test_filters_with_json_extract(self):
        self.db.add_record("wx-work-copilot", "todo", {"text": "写周报", "priority": "P1"})
        self.db.add_record("wx-work-copilot", "todo", {"text": "摸鱼", "priority": "P2"})
        rows = self.db.find_records(bot="wx-work-copilot", type="todo", filters={"priority": "P1"})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["data"]["text"], "写周报")

    def test_kv_and_audit(self):
        self.db.set_kv("relay_paused", "1")
        self.assertEqual(self.db.get_kv("relay_paused"), "1")
        self.db.set_kv("relay_paused", "0")
        self.assertEqual(self.db.get_kv("relay_paused"), "0")
        self.assertIsNone(self.db.get_kv("missing", None))

        self.db.audit("tester", "wx-quick-ledger", "add_expense", "午餐 28")
        log = self.db.list_audit()
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["action"], "add_expense")

    def test_search_text_auto_from_data(self):
        rid = self.db.add_record("wx-social-crm", "friend", {"name": "李四", "likes": ["摄影", "骑行"]})
        hits = self.db.search_records("wx-social-crm", "摄影")
        self.assertEqual(len(hits), 1)

    def test_persistence_on_disk(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "t.db")
            db1 = Database(path)
            db1.add_record("b", "t", {"a": 1}, raw_text="持久化测试")
            db1.close()
            db2 = Database(path)
            self.assertEqual(len(db2.find_records(bot="b")), 1)
            self.assertEqual(len(db2.search_records("b", "持久化")), 1)
            db2.close()


if __name__ == "__main__":
    unittest.main()
