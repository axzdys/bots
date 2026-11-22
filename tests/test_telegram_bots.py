"""Telegram 机器人集成测试：转发器全流程 + 收集/检索/RSS/哨兵。"""
import os
import tempfile
import unittest
from datetime import datetime, timedelta

import bootstrap  # noqa: F401
from core.bus import MessageBus
from core.db import Database
from samples.make_sample_export import ensure_sample_package

from bots.telegram.tg_deep_search import TgDeepSearch
from bots.telegram.tg_infra_watch import TgInfraWatch
from bots.telegram.tg_omni_collector import TgOmniCollector
from bots.telegram.tg_restricted_relay import TgRestrictedRelay
from bots.telegram.tg_rss_monitor import TgRssMonitor

MOCK_FEED = """<rss version="2.0"><channel><title>测试源</title>
<item><guid>g1</guid><title>v2.0 新版本发布</title><link>https://example.com/release/2</link>
<description>包含安全更新与性能优化</description><pubDate>Wed, 18 Nov 2026 10:00:00 GMT</pubDate></item>
<item><guid>g2</guid><title>本周例行周报</title><link>https://example.com/weekly</link>
<description>常规内容汇总</description></item>
</channel></rss>"""


class BotWorld:
    """统一装配所有机器人。"""

    def __init__(self, export_dir=None):
        self.db = Database(":memory:")
        self.bus = MessageBus(self.db)
        self.relay = self.bus.register(TgRestrictedRelay(self.db, self.bus, {
            "export_dir": export_dir or ensure_sample_package(),
            "interval_sec": 0, "max_retries": 3, "backoff_base": 0,
        }))
        self.collector = self.bus.register(TgOmniCollector(self.db, self.bus))
        self.searcher = self.bus.register(TgDeepSearch(self.db, self.bus))
        self.rss = self.bus.register(TgRssMonitor(self.db, self.bus))
        self.infra = self.bus.register(TgInfraWatch(self.db, self.bus, {"stale_min": 15}))

    def send(self, bot_id, text, user="测试用户", attachments=None):
        return self.bus.send_simulated(bot_id, text, user_name=user, attachments=attachments)


class TestTgRestrictedRelay(unittest.TestCase):
    def setUp(self):
        self.w = BotWorld()

    def _reply_text(self, replies):
        return "\n".join(r.text for r in replies)

    def test_full_pipeline_preview_enqueue_run(self):
        preview = self._reply_text(self.w.send("tg-restricted-relay", "预览"))
        self.assertIn("解析完成", preview)
        self.assertIn("13 条消息", preview)
        self.assertIn("缺失媒体文件 3 个", preview)
        self.assertIn("video_2@2025-09-20.mp4", preview)

        enq = self._reply_text(self.w.send("tg-restricted-relay", "入队"))
        self.assertIn("已入队 13 条", enq)
        self.assertEqual(self.w.relay.queue.stats()["pending"], 13)

        run = self._reply_text(self.w.send("tg-restricted-relay", "处理 20"))
        self.assertIn("发送成功 10", run)   # 13 - 3 缺失跳过
        self.assertIn("跳过 3", run)
        stats = self.w.relay.queue.stats()
        self.assertEqual(stats["done"], 10)
        self.assertEqual(stats["skipped"], 3)
        self.assertEqual(stats["pending"], 0)

    def test_filter_enqueue(self):
        out = self._reply_text(self.w.send("tg-restricted-relay", "入队 type=视频 id=105-106"))
        self.assertIn("已入队 2 条", out)
        jobs = self.w.relay.queue.list_jobs()
        self.assertEqual([j["msg_id"] for j in jobs], ["105", "106"])

    def test_pause_resume_and_status(self):
        self.w.send("tg-restricted-relay", "入队 type=photo")
        self._reply_text(self.w.send("tg-restricted-relay", "/pause"))
        st = self._reply_text(self.w.send("tg-restricted-relay", "/status"))
        self.assertIn("已暂停", st)
        run = self._reply_text(self.w.send("tg-restricted-relay", "处理 10"))
        self.assertIn("暂停", run)
        self._reply_text(self.w.send("tg-restricted-relay", "/resume"))
        run2 = self._reply_text(self.w.send("tg-restricted-relay", "处理 10"))
        self.assertIn("发送成功", run2)

    def test_retry_failed(self):
        # 注入 100% 模拟失败
        self.w.db.set_kv("relay_sim_fail_rate", "100")
        self.w.relay.queue.max_retries = 1
        self.w.send("tg-restricted-relay", "入队 type=photo")
        self.w.send("tg-restricted-relay", "处理 10")
        self.assertEqual(self.w.relay.queue.stats()["failed"], 3)
        self.w.db.set_kv("relay_sim_fail_rate", "0")
        out = self._reply_text(self.w.send("tg-restricted-relay", "/retry_failed"))
        self.assertIn("重新入队", out)
        out2 = self._reply_text(self.w.send("tg-restricted-relay", "处理 10"))
        self.assertIn("发送成功 3", out2)

    def test_breakpoint_recover(self):
        self.w.send("tg-restricted-relay", "入队 type=photo")
        self.w.relay.queue.claim()  # 模拟中断
        out = self._reply_text(self.w.send("tg-restricted-relay", "断点恢复"))
        self.assertIn("复位 1 条", out)
        self.assertEqual(self.w.relay.queue.stats()["pending"], 3)

    def test_local_dir_enqueue(self):
        with tempfile.TemporaryDirectory() as td:
            for name, content in [
                ("a.jpg", b"\xff\xd8fake"), ("b.mp4", b"\x00\x00fake"), ("c.pdf", b"%PDF-"), ("ignore.xyz", b"unmapped"),
            ]:
                with open(os.path.join(td, name), "wb") as f:
                    f.write(content)
            out = self._reply_text(self.w.send("tg-restricted-relay", f"本地入队 {td}"))
            self.assertIn("扫描到 3 个媒体文件", out)
            stats = self.w.relay.queue.stats()
            self.assertEqual(stats["pending"], 3)

    def test_download_bridge_dry_run(self):
        self.w.relay.bridge.cmd_template = 'yt-dlp -o "{out_dir}/%(title)s.%(ext)s" {url}'
        out = self._reply_text(self.w.send("tg-restricted-relay", "下载 https://youtu.be/abc123"))
        self.assertIn("yt-dlp", out)
        self.assertIn("dry-run", out)
        self.assertIn("youtu.be/abc123", out)

    def test_flood_wait_simulated(self):
        self.w.db.set_kv("relay_sim_flood_rate", "100")
        self.w.send("tg-restricted-relay", "入队 type=photo")
        out = self._reply_text(self.w.send("tg-restricted-relay", "处理 10"))
        self.assertIn("限流", out)
        st = self.w.relay.queue.stats()
        self.assertEqual(st["pending"], 3)  # 全部退避回 pending
        self.w.db.set_kv("relay_sim_flood_rate", "0")
        out2 = self._reply_text(self.w.send("tg-restricted-relay", "处理 10"))
        self.assertIn("发送成功 3", out2)


class TestTgOmniCollectorAndSearch(unittest.TestCase):
    def setUp(self):
        self.w = BotWorld()

    def test_collect_url_note_and_file(self):
        r1 = self.w.send("tg-omni-collector", "收藏 https://github.com/user/cool-repo 好用的部署脚本合集")
        self.assertIn("已收藏 #1", r1[0].text)
        self.assertIn("代码", r1[0].text)  # github → 代码标签

        r2 = self.w.send("tg-omni-collector", "域名预警方案笔记\n使用 FTS5 做全文检索，30 天临期预警，7 天紧急")
        self.assertIn("已收藏 #2", r2[0].text)

        r3 = self.w.send("tg-omni-collector", "服务器巡检截图，注意第 3 台磁盘告警",
                         attachments=[{"kind": "file", "name": "inspect.png", "path": "/tmp/inspect.png"}])
        self.assertIn("文件已收藏 #3", r3[0].text)

        stats = self.w.send("tg-omni-collector", "/stats")[0].text
        self.assertIn("共 3 条", stats)
        lst = self.w.send("tg-omni-collector", "/list")[0].text
        self.assertIn("cool-repo", lst)

    def test_deep_search_chinese_and_tag(self):
        self.w.send("tg-omni-collector", "收藏 https://github.com/a/b 域名监控脚本")
        self.w.send("tg-omni-collector", "全文检索引擎选型笔记\nFTS5 支持中文双字切分")
        out = self.w.send("tg-deep-search", "/s 全文检索")[0].text
        self.assertIn("《全文检索引擎选型笔记", out)
        self.assertIn("↳", out)  # 高亮片段
        out2 = self.w.send("tg-deep-search", "域名监控")[0].text
        self.assertIn("域名监控", out2)
        tags = self.w.send("tg-deep-search", "/tags")[0].text
        self.assertIn("高频标签", tags)

    def test_search_no_result(self):
        out = self.w.send("tg-deep-search", "/s 完全不存在的词条xyz")[0].text
        self.assertIn("未找到", out)


class TestTgRssMonitor(unittest.TestCase):
    def setUp(self):
        self.w = BotWorld()
        self.w.rss.register_mock_feed("https://example.com/feed.xml", MOCK_FEED)

    def test_subscribe_fetch_dedupe_keyword_push(self):
        sub = self.w.send("tg-rss-monitor", "订阅 https://example.com/feed.xml 发布,安全")[0].text
        self.assertIn("已订阅", sub)
        lst = self.w.send("tg-rss-monitor", "订阅列表")[0].text
        self.assertIn("发布、安全", lst)

        first = self.w.send("tg-rss-monitor", "抓取")[0].text
        self.assertIn("新增 2 条", first)
        self.assertIn("高优", first)          # 命中关键词 => 高优
        self.assertIn("新版本发布", first)
        self.assertIn("例行周报", first)

        second = self.w.send("tg-rss-monitor", "抓取")[0].text
        self.assertIn("无新条目", second)      # 去重

        out = self.w.rss.scheduled()
        self.assertIn("无新条目", out[0].text)

    def test_unsubscribe(self):
        self.w.send("tg-rss-monitor", "订阅 https://example.com/feed.xml")
        out = self.w.send("tg-rss-monitor", "退订 1")[0].text
        self.assertIn("已退订", out)
        self.assertEqual(len(self.w.rss._feeds()), 0)


class TestTgInfraWatch(unittest.TestCase):
    def setUp(self):
        self.w = BotWorld()

    def test_heartbeat_alert_and_silence(self):
        self.w.send("tg-infra-watch", "心跳 web-01")
        st = self.w.send("tg-infra-watch", "/status")[0].text
        self.assertIn("web-01: 🟢 心跳正常", st)

        alert = self.w.send("tg-infra-watch", "告警 web-01 磁盘使用率 95% critical")[0].text
        self.assertIn("🚨", alert)
        self.assertIn("磁盘使用率 95%", alert)

        sil = self.w.send("tg-infra-watch", "静默 web-01 30")[0].text
        self.assertIn("已静默 web-01 30 分钟", sil)
        alert2 = self.w.send("tg-infra-watch", "告警 web-01 再次告警测试")[0].text
        self.assertIn("静默期", alert2)
        st2 = self.w.send("tg-infra-watch", "/status")[0].text
        self.assertIn("🔇静默中", st2)

    def test_stale_scheduled_check(self):
        self.w.send("tg-infra-watch", "心跳 db-01")
        # 把心跳回拨 40 分钟（超过 stale_min=15）
        old = (datetime.now() - timedelta(minutes=40)).isoformat()
        recs = self.w.db.find_records(bot="tg-infra-watch", type="heartbeat")
        self.w.db.conn.execute("UPDATE records SET created_at=?, updated_at=? WHERE id=?", (old, old, recs[0]["id"]))
        self.w.db.conn.commit()
        outs = self.w.infra.scheduled()
        self.assertIn("疑似失联", outs[0].text)
        # 再次巡检不重复推送
        outs2 = self.w.infra.scheduled()
        self.assertIn("全部主机心跳正常", outs2[0].text)


if __name__ == "__main__":
    unittest.main()
