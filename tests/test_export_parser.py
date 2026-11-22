"""导出包解析 / 筛选 / 缺失文件检测测试。"""
import unittest

import bootstrap  # noqa: F401
from samples.make_sample_export import ensure_sample_package
from bots.telegram.export_parser import (
    ExportFilter,
    ExportPackage,
    apply_filter,
    extract_text,
    filter_from_expr,
    to_queue_items,
)


class TestExportParser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pkg_dir = ensure_sample_package()
        cls.pkg = ExportPackage(cls.pkg_dir)
        cls.msgs = cls.pkg.parse()

    def test_parse_count_and_meta(self):
        meta = self.pkg.meta()
        self.assertEqual(meta["name"], "受限资源频道")
        # 14 条原始消息，1 条 service 被跳过
        self.assertEqual(len(self.msgs), 13)

    def test_media_type_detection(self):
        types = {m.msg_id: m.media_type for m in self.msgs}
        self.assertEqual(types[102], "text")
        self.assertEqual(types[103], "photo")
        self.assertEqual(types[105], "video")
        self.assertEqual(types[106], "video")
        self.assertEqual(types[107], "document")
        self.assertEqual(types[109], "voice")
        self.assertEqual(types[110], "animation")
        self.assertEqual(types[111], "sticker")
        self.assertEqual(types[112], "audio")
        self.assertEqual(types[113], "photo")

    def test_text_array_extraction(self):
        m103 = next(m for m in self.msgs if m.msg_id == 103)
        self.assertEqual(m103.text, "本期精选文章合集 https://example.com/articles/2025-09")

    def test_missing_files_detected(self):
        missing = [m for m in self.msgs if m.media_path and not m.media_exists]
        paths = {m.media_path for m in missing}
        self.assertEqual(len(missing), 3)
        self.assertIn("files/video_2@2025-09-20.mp4", paths)
        self.assertIn("files/backup.zip", paths)
        self.assertIn("files/sticker_party.webp", paths)

    def test_filter_by_media_type(self):
        sel, stats = apply_filter(self.msgs, ExportFilter(media_types={"photo"}))
        self.assertEqual(len(sel), 3)
        self.assertEqual(stats["by_type"], {"photo": 3})

    def test_filter_by_id_range(self):
        sel, stats = apply_filter(self.msgs, ExportFilter(id_min=104, id_max=106))
        self.assertEqual([m.msg_id for m in sel], [104, 105, 106])

    def test_filter_by_date_range(self):
        sel, _ = apply_filter(self.msgs, ExportFilter(date_from="2025-10-01", date_to="2025-10-31"))
        self.assertEqual([m.msg_id for m in sel], [107, 108, 109, 110, 111])

    def test_filter_by_keyword(self):
        sel, _ = apply_filter(self.msgs, ExportFilter(keyword="教程"))
        self.assertEqual(len(sel), 1)
        self.assertEqual(sel[0].msg_id, 102)

    def test_filter_combined(self):
        sel, stats = apply_filter(self.msgs, ExportFilter(media_types={"photo", "video"}, id_min=105))
        self.assertEqual([m.msg_id for m in sel], [105, 106, 113])
        self.assertEqual(stats["missing_count"], 1)  # video_2 缺失

    def test_stats_preview_and_missing(self):
        _, stats = apply_filter(self.msgs, ExportFilter())
        self.assertEqual(stats["parsed"], 13)
        self.assertEqual(stats["selected"], 13)
        self.assertEqual(stats["missing_count"], 3)
        self.assertTrue(stats["preview"])

    def test_filter_from_expr(self):
        f = filter_from_expr("type=图片,视频 id=100-200 from=2025-09-01 to=2025-10-31 kw=教程")
        self.assertEqual(f.media_types, {"photo", "video"})
        self.assertEqual(f.id_min, 100)
        self.assertEqual(f.id_max, 200)
        self.assertEqual(f.date_from, "2025-09-01")
        self.assertEqual(f.date_to, "2025-10-31")
        self.assertEqual(f.keyword, "教程")
        f2 = filter_from_expr("id=105-")
        self.assertEqual(f2.id_min, 105)
        self.assertIsNone(f2.id_max)

    def test_extract_text_variants(self):
        self.assertEqual(extract_text("plain"), "plain")
        self.assertEqual(extract_text([{"type": "link", "text": "http://a"}, " 后缀"]), "http://a 后缀")
        self.assertEqual(extract_text(None), "")
        self.assertEqual(extract_text(42), "42")

    def test_to_queue_items(self):
        sel, _ = apply_filter(self.msgs, ExportFilter(id_min=105, id_max=106))
        items = to_queue_items(sel, source="测试包")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["msg_id"], 105)
        self.assertEqual(items[0]["media_type"], "video")
        self.assertTrue(items[0]["media_exists"])
        self.assertFalse(items[1]["media_exists"])
        self.assertEqual(items[0]["meta"]["sender"], "资源 bot")

    def test_missing_result_json(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                ExportPackage(td)


if __name__ == "__main__":
    unittest.main()
