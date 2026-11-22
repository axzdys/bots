"""转发队列状态机测试：状态流转 / 限流退避 / FLOOD_WAIT / 暂停恢复 / 断点续传。"""
import json
import os
import tempfile
import unittest

import bootstrap  # noqa: F401
from core.db import Database
from core.queue import FloodWait, RelayQueue


class FlakySender:
    """可控异常的模拟发送器。"""

    def __init__(self, fail_times=0, flood_times=0, flood_wait=0):
        self.calls = 0
        self.fail_times = fail_times
        self.flood_times = flood_times
        self.flood_wait = flood_wait
        self.sent_ids = []

    def __call__(self, job):
        self.calls += 1
        if self.flood_times > 0:
            self.flood_times -= 1
            raise FloodWait(self.flood_wait)
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("网络错误")
        self.sent_ids.append(job["id"])


class TestRelayQueue(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")

    def make_q(self, sender=None, **kw):
        kw.setdefault("interval_sec", 0)
        kw.setdefault("max_retries", 3)
        kw.setdefault("backoff_base", 0)
        return RelayQueue(self.db, sender=sender, **kw)

    def test_enqueue_and_status_transitions(self):
        sender = FlakySender()
        q = self.make_q(sender=sender)
        ids = q.enqueue([
            {"source": "export", "msg_id": 1, "text": "hello", "sort_key": 1},
            {"source": "export", "msg_id": 2, "text": "world", "sort_key": 2},
        ])
        self.assertEqual(q.stats()["pending"], 2)
        summary = q.run_batch(max_n=10)
        self.assertEqual(summary["sent"], 2)
        self.assertEqual(q.stats()["done"], 2)
        self.assertEqual(len(sender.sent_ids), 2)

    def test_fifo_order_by_sort_key(self):
        sender = FlakySender()
        q = self.make_q(sender=sender)
        q.enqueue([
            {"msg_id": 30, "sort_key": 30, "text": "c"},
            {"msg_id": 10, "sort_key": 10, "text": "a"},
            {"msg_id": 20, "sort_key": 20, "text": "b"},
        ])
        q.run_batch(10)
        self.assertEqual(sender.sent_ids, [2, 3, 1])  # 按 sort_key 排序后的 job id 顺序

    def test_missing_media_skipped(self):
        q = self.make_q(sender=FlakySender())
        q.enqueue([{"msg_id": 5, "text": "", "media_type": "video", "media_path": "files/gone.mp4", "media_exists": False}])
        summary = q.run_batch(10)
        self.assertEqual(summary["skipped"], 1)
        self.assertEqual(q.stats()["skipped"], 1)
        job = q.get_job(1)
        self.assertIn("媒体文件缺失", job["last_error"])

    def test_failure_retry_then_failed(self):
        sender = FlakySender(fail_times=10)
        q = self.make_q(sender=sender, max_retries=3, backoff_base=0)
        q.enqueue([{"msg_id": 1, "text": "x", "sort_key": 1}])
        # 第一次批量：attempt1 -> pending；attempt2 -> pending；attempt3 -> failed
        q.run_batch(1)
        self.assertEqual(q.stats()["pending"], 1)
        job = q.get_job(1)
        self.assertIn("重试 1/3", job["last_error"])
        q.run_batch(1)
        self.assertEqual(q.stats()["pending"], 1)
        q.run_batch(1)
        self.assertEqual(q.stats()["failed"], 1)

    def test_failure_recovers_within_retries(self):
        sender = FlakySender(fail_times=2)
        q = self.make_q(sender=sender, max_retries=3, backoff_base=0)
        q.enqueue([{"msg_id": 1, "text": "x", "sort_key": 1}])
        summary = q.run_batch(10)
        self.assertEqual(summary["sent"], 1)
        self.assertEqual(q.stats()["done"], 1)

    def test_flood_wait_backoff_then_retry(self):
        sender = FlakySender(flood_times=2, flood_wait=0)
        q = self.make_q(sender=sender)
        q.enqueue([{"msg_id": 1, "text": "x", "sort_key": 1}])
        summary = q.run_batch(10)
        self.assertEqual(summary["flood_waits"], 2)
        self.assertEqual(summary["sent"], 1)
        job = q.get_job(1)
        self.assertEqual(job["flood_count"], 2)
        self.assertEqual(job["status"], "done")  # 限流退避后最终发送成功

    def test_pause_resume(self):
        q = self.make_q(sender=FlakySender())
        q.enqueue([{"msg_id": 1, "text": "x", "sort_key": 1}])
        q.pause()
        summary = q.run_batch(10)
        self.assertTrue(summary["paused"])
        self.assertEqual(q.stats()["pending"], 1)
        q.resume()
        summary = q.run_batch(10)
        self.assertEqual(summary["sent"], 1)

    def test_retry_failed(self):
        sender = FlakySender(fail_times=10)
        q = self.make_q(sender=sender, max_retries=1, backoff_base=0)
        q.enqueue([{"msg_id": 1, "text": "x", "sort_key": 1}])
        q.run_batch(1)
        self.assertEqual(q.stats()["failed"], 1)
        n = q.retry_failed()
        self.assertEqual(n, 1)
        self.assertEqual(q.stats()["pending"], 1)
        # 恢复发送器后重试成功
        sender.fail_times = 0
        q.run_batch(1)
        self.assertEqual(q.stats()["done"], 1)

    def test_recover_processing_breakpoint(self):
        q = self.make_q(sender=FlakySender())
        q.enqueue([{"msg_id": 1, "text": "x", "sort_key": 1}, {"msg_id": 2, "text": "y", "sort_key": 2}])
        q.claim()  # 模拟中断：一条卡在 processing
        self.assertEqual(q.stats()["processing"], 1)
        recovered = q.recover()
        self.assertEqual(recovered, 1)
        self.assertEqual(q.stats()["pending"], 2)
        summary = q.run_batch(10)
        self.assertEqual(summary["sent"], 2)

    def test_persistence_across_restart(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "relay.db")
            db1 = Database(path)
            q1 = RelayQueue(db1, interval_sec=0, max_retries=3, backoff_base=0)
            q1.enqueue([
                {"source": "export", "msg_id": 101, "text": "a", "sort_key": 101},
                {"msg_id": 102, "text": "b", "sort_key": 102, "media_type": "photo", "media_path": "files/x.jpg", "media_exists": True},
            ])
            q1.claim()  # 第一条进入 processing（模拟中断）
            db1.close()

            db2 = Database(path)
            q2 = RelayQueue(db2, interval_sec=0, max_retries=3, backoff_base=0, sender=FlakySender())
            q2.recover()
            summary = q2.run_batch(10)
            self.assertEqual(summary["sent"], 2)
            self.assertEqual(q2.stats()["total"], 2)
            db2.close()


if __name__ == "__main__":
    unittest.main()
