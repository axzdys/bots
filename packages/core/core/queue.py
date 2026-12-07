"""断点续传转发队列（tg-restricted-relay 核心）。

状态机（SQLite 持久化，中断后可恢复）：
    pending -> processing -> done
                          |-> pending（FLOOD_WAIT / 失败重试，带退避 next_retry_at）
                          |-> failed（超过最大重试次数，终态）
    skipped：媒体缺失等无需重试，终态

防限流：
- 单条发送最小间隔 interval_sec（令牌间隔）
- 捕获 FloodWait(wait_sec)（模拟 FLOOD_WAIT / HTTP 429）自动退避等待
- 指数退避 backoff_base * 2^(attempts-1) 处理普通失败
- pause()/resume() 持久化暂停标志；recover() 把遗留 processing 复位为
  pending，实现断点续传。
"""
import json
import time

from .utils import now_iso

STATUSES = ("pending", "processing", "done", "failed", "skipped")
MAX_FLOOD_RETRIES = 10


class FloodWait(Exception):
    """模拟 Telegram FLOOD_WAIT / HTTP 429 限流。"""

    def __init__(self, wait_sec: int = 0):
        self.wait_sec = int(wait_sec)
        super().__init__(f"FLOOD_WAIT {self.wait_sec}")


class RelayQueue:
    def __init__(
        self,
        db,
        sender=None,
        interval_sec: float = 2.0,
        max_retries: int = 3,
        backoff_base: float = 30.0,
        kv_prefix: str = "relay",
    ):
        self.db = db
        self.sender = sender  # callable(job) -> None，可抛 FloodWait/其他异常
        self.interval_sec = float(interval_sec)
        self.max_retries = int(max_retries)
        self.backoff_base = float(backoff_base)
        self.kv_prefix = kv_prefix
        self._last_send = 0.0

    # ------------------------------------------------ 入队
    def enqueue(self, items: list[dict], dedupe: bool = True) -> list[int]:
        """批量入队。dedupe=True 时按 (source, msg_id) 跳过已在队列中的同一条消息
        （failed / done / skipped 均视为已处理，避免重复转发），msg_id 为空的条目不参与去重。"""
        now = now_iso()
        ids: list[int] = []
        with self.db.lock:
            try:
                for it in items:
                    source = it.get("source", "") or ""
                    msg_id = str(it.get("msg_id", "") or "")
                    if dedupe and msg_id:
                        dup = self.db.conn.execute(
                            "SELECT 1 FROM relay_jobs WHERE source=? AND msg_id=? LIMIT 1",
                            (source, msg_id),
                        ).fetchone()
                        if dup:
                            continue
                    cur = self.db.conn.execute(
                        "INSERT INTO relay_jobs(source, msg_id, sort_key, text, media_type, media_path,"
                        " media_exists, status, attempts, flood_count, created_at, updated_at, meta)"
                        " VALUES(?,?,?,?,?,?,?,?,0,0,?,?,?)",
                        (
                            source,
                            msg_id,
                            int(it.get("sort_key", 0)),
                            it.get("text", "") or "",
                            it.get("media_type"),
                            it.get("media_path"),
                            1 if it.get("media_exists", True) else 0,
                            "pending",
                            now,
                            now,
                            json.dumps(it.get("meta", {}), ensure_ascii=False),
                        ),
                    )
                    ids.append(cur.lastrowid)
                self.db.conn.commit()
            except Exception:
                self.db.conn.rollback()
                raise
        return ids

    # ------------------------------------------------ 状态迁移
    def claim(self, now_ts: float | None = None) -> dict | None:
        now_ts = time.time() if now_ts is None else now_ts
        with self.db.lock:
            row = self.db.conn.execute(
                "SELECT * FROM relay_jobs WHERE status='pending' AND (next_retry_at IS NULL OR next_retry_at<=?)"
                " ORDER BY sort_key, id LIMIT 1",
                (now_ts,),
            ).fetchone()
            if not row:
                return None
            self.db.conn.execute(
                "UPDATE relay_jobs SET status='processing', updated_at=? WHERE id=?",
                (now_iso(), row["id"]),
            )
            self.db.conn.commit()
            return dict(self.db.conn.execute("SELECT * FROM relay_jobs WHERE id=?", (row["id"],)).fetchone())

    def _update(self, job_id: int, **fields) -> None:
        fields["updated_at"] = now_iso()
        cols = ", ".join(f"{k}=?" for k in fields)
        with self.db.lock:
            self.db.conn.execute(f"UPDATE relay_jobs SET {cols} WHERE id=?", (*fields.values(), job_id))
            self.db.conn.commit()

    def _release(self, job_id: int) -> None:
        """把已领取但未处理的任务放回 pending（不污染 last_error）。"""
        self._update(job_id, status="pending")

    def mark_done(self, job_id: int) -> None:
        self._update(job_id, status="done", sent_at=now_iso(), last_error=None)

    def mark_failed(self, job_id: int, error: str) -> None:
        self._update(job_id, status="failed", last_error=error)

    def mark_skipped(self, job_id: int, error: str) -> None:
        self._update(job_id, status="skipped", last_error=error)

    def defer(self, job_id: int, error: str, wait_sec: float, attempts: int | None = None) -> None:
        fields = {"status": "pending", "last_error": error, "next_retry_at": time.time() + max(wait_sec, 0)}
        if attempts is not None:
            fields["attempts"] = attempts
        self._update(job_id, **fields)

    # ------------------------------------------------ 执行
    def run_batch(self, max_n: int = 50, max_wait_sec: float | None = None) -> dict:
        """处理最多 max_n 条任务，返回执行摘要。

        单条之间严格等待 interval_sec（防限流）；max_wait_sec 限制单次调用累计等待
        时长，超出后把未处理任务放回 pending 并结束本批（避免 HTTP 请求长时间挂起）。
        """
        summary = {"paused": False, "processed": 0, "sent": 0, "failed": 0, "retried": 0, "skipped": 0, "flood_waits": 0}
        if self.is_paused():
            summary["paused"] = True
            return summary
        waited = 0.0
        for _ in range(max_n):
            job = self.claim()
            if not job:
                break

            # 限流：单条发送最小间隔（完整等待，不再截断）
            if self.interval_sec > 0:
                gap = self.interval_sec - (time.time() - self._last_send)
                if gap > 0:
                    if max_wait_sec is not None and waited + gap > max_wait_sec:
                        self._release(job["id"])
                        break
                    time.sleep(gap)
                    waited += gap
            self._last_send = time.time()
            summary["processed"] += 1

            # 媒体缺失 -> 直接跳过（入队前已有预览统计）
            if job.get("media_type") and not job.get("media_exists"):
                self.mark_skipped(job["id"], "媒体文件缺失，已跳过")
                summary["skipped"] += 1
                continue

            try:
                if self.sender:
                    self.sender(job)
                self.mark_done(job["id"])
                summary["sent"] += 1
            except FloodWait as e:
                meta = json.loads(job.get("meta") or "{}")
                flood_count = int(job.get("flood_count") or 0) + 1
                if flood_count > MAX_FLOOD_RETRIES:
                    self.mark_failed(job["id"], f"连续限流 {flood_count} 次，终止重试")
                    summary["failed"] += 1
                else:
                    self._update(
                        job["id"],
                        status="pending",
                        flood_count=flood_count,
                        last_error=f"FLOOD_WAIT {e.wait_sec}s，已退避等待",
                        next_retry_at=time.time() + e.wait_sec,
                        meta=json.dumps({**meta, "flood": True}, ensure_ascii=False),
                    )
                    summary["flood_waits"] += 1
                    summary["retried"] += 1
            except Exception as e:  # noqa: BLE001
                attempts = int(job["attempts"] or 0) + 1
                err = f"{type(e).__name__}: {e}"
                if attempts >= self.max_retries:
                    self.mark_failed(job["id"], err)
                    summary["failed"] += 1
                else:
                    self.defer(job["id"], f"{err}（重试 {attempts}/{self.max_retries}）", self.backoff_base * (2 ** (attempts - 1)), attempts=attempts)
                    summary["retried"] += 1
        return summary

    # ------------------------------------------------ 控制指令支撑
    def pause(self) -> None:
        self.db.set_kv(f"{self.kv_prefix}_paused", "1")

    def resume(self) -> None:
        self.db.set_kv(f"{self.kv_prefix}_paused", "0")

    def is_paused(self) -> bool:
        return self.db.get_kv(f"{self.kv_prefix}_paused", "0") == "1"

    def retry_failed(self) -> int:
        with self.db.lock:
            cur = self.db.conn.execute(
                "UPDATE relay_jobs SET status='pending', attempts=0, flood_count=0, next_retry_at=NULL,"
                " last_error='手动重试', updated_at=? WHERE status='failed'",
                (now_iso(),),
            )
            self.db.conn.commit()
            return cur.rowcount

    def recover(self) -> int:
        """断点续传恢复：把上次中断遗留的 processing 复位为 pending。"""
        with self.db.lock:
            cur = self.db.conn.execute(
                "UPDATE relay_jobs SET status='pending', updated_at=?, last_error='断点续传恢复' WHERE status='processing'",
                (now_iso(),),
            )
            self.db.conn.commit()
            return cur.rowcount

    def clear(self) -> int:
        with self.db.lock:
            cur = self.db.conn.execute("DELETE FROM relay_jobs")
            self.db.conn.commit()
            return cur.rowcount

    def clear_finished(self) -> int:
        """清理已完成/已跳过的终态任务，避免队列表无限增长。"""
        with self.db.lock:
            cur = self.db.conn.execute("DELETE FROM relay_jobs WHERE status IN ('done','skipped')")
            self.db.conn.commit()
            return cur.rowcount

    # ------------------------------------------------ 查询
    def stats(self) -> dict:
        with self.db.lock:
            rows = self.db.conn.execute("SELECT status, COUNT(*) AS n FROM relay_jobs GROUP BY status").fetchall()
            paused = self.db.get_kv(f"{self.kv_prefix}_paused", "0") == "1"
        counts = {s: 0 for s in STATUSES}
        counts.update({r["status"]: r["n"] for r in rows})
        counts["total"] = sum(v for k, v in counts.items() if k != "total")
        counts["paused"] = paused
        return counts

    def list_jobs(self, status: str | None = None, limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM relay_jobs"
        args: list = []
        if status:
            sql += " WHERE status=?"
            args.append(status)
        sql += " ORDER BY id LIMIT ?"
        args.append(max(1, int(limit)))
        with self.db.lock:
            rows = self.db.conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]

    def get_job(self, job_id: int) -> dict | None:
        with self.db.lock:
            row = self.db.conn.execute("SELECT * FROM relay_jobs WHERE id=?", (job_id,)).fetchone()
        return dict(row) if row else None
