"""统一持久化：SQLite（WAL）+ FTS5 全文检索 + KV + 审计日志。

表结构（共享底座）：
- records        业务记录（bot/type/data JSON/raw_text/search_text）通用存储
- records_fts    FTS5 索引（search_text 为 CJK 双字切分后的 token 流）
- relay_jobs     受限转发队列（状态机，供 core.queue 使用）
- bitable_tables / bitable_records  飞书多维表格本地镜像/仿真
- kv             机器人状态键值（暂停标志、RSS 游标等）
- audit_log      审计日志
"""
import json
import sqlite3
import threading
from pathlib import Path

from .utils import now_iso, seg_for_index

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bot TEXT NOT NULL,
    type TEXT NOT NULL,
    data TEXT NOT NULL,
    raw_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_records_bot ON records(bot, type);

CREATE VIRTUAL TABLE IF NOT EXISTS records_fts USING fts5(
    search_text, bot, type
);

CREATE TABLE IF NOT EXISTS relay_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL DEFAULT '',
    msg_id TEXT DEFAULT '',
    sort_key INTEGER NOT NULL DEFAULT 0,
    text TEXT NOT NULL DEFAULT '',
    media_type TEXT,
    media_path TEXT,
    media_exists INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    flood_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    next_retry_at REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sent_at TEXT,
    meta TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_relay_status ON relay_jobs(status, next_retry_at, sort_key);

CREATE TABLE IF NOT EXISTS bitable_tables (
    name TEXT PRIMARY KEY,
    fields TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bitable_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    table_name TEXT NOT NULL,
    fields TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bitable_records ON bitable_records(table_name);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    bot TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
"""


class Database:
    """线程安全的 SQLite 封装（Web 控制台多线程访问）。"""

    def __init__(self, path: str = ":memory:"):
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL" if path != ":memory:" else "PRAGMA journal_mode=MEMORY")
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    # ------------------------------------------------ 通用业务记录 records
    def add_record(self, bot: str, type: str, data: dict, raw_text: str = "", now: str | None = None) -> int:
        now = now or now_iso()
        raw = raw_text or _json_flat_text(data)
        search = seg_for_index(raw)
        with self.lock:
            cur = self.conn.execute(
                "INSERT INTO records(bot, type, data, raw_text, created_at, updated_at) VALUES(?,?,?,?,?,?)",
                (bot, type, json.dumps(data, ensure_ascii=False), raw, now, now),
            )
            rid = cur.lastrowid
            self.conn.execute(
                "INSERT INTO records_fts(rowid, search_text, bot, type) VALUES(?,?,?,?)",
                (rid, search, bot, type),
            )
            self.conn.commit()
            return rid

    def update_record(self, record_id: int, patch: dict, raw_text: str | None = None, append_text: str | None = None) -> None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM records WHERE id=?", (record_id,)).fetchone()
            if not row:
                raise KeyError(f"记录不存在: {record_id}")
            data = json.loads(row["data"])
            data.update(patch)
            raw = row["raw_text"]
            if raw_text is not None:
                raw = raw_text
            elif append_text:
                raw = (raw + "\n" + append_text).strip()
            self.conn.execute(
                "UPDATE records SET data=?, raw_text=?, updated_at=? WHERE id=?",
                (json.dumps(data, ensure_ascii=False), raw, now_iso(), record_id),
            )
            self.conn.execute(
                "UPDATE records_fts SET search_text=? WHERE rowid=?",
                (seg_for_index(raw), record_id),
            )
            self.conn.commit()

    def delete_record(self, record_id: int) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM records WHERE id=?", (record_id,))
            self.conn.execute("DELETE FROM records_fts WHERE rowid=?", (record_id,))
            self.conn.commit()

    def get_record(self, record_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM records WHERE id=?", (record_id,)).fetchone()
        return _record_row_to_dict(row) if row else None

    def find_records(
        self,
        bot: str | None = None,
        type: str | None = None,
        filters: dict | None = None,   # {"data.xxx": value} 精确匹配
        order: str = "id DESC",
        limit: int = 100,
    ) -> list[dict]:
        sql = "SELECT * FROM records WHERE 1=1"
        args: list = []
        if bot:
            sql += " AND bot=?"
            args.append(bot)
        if type:
            sql += " AND type=?"
            args.append(type)
        for key, val in (filters or {}).items():
            col = key[5:] if key.startswith("data.") else key
            sql += f" AND json_extract(data, '$.{col}')=?"
            args.append(json.dumps(val, ensure_ascii=False) if isinstance(val, (dict, list)) else val)
        sql += f" ORDER BY {order} LIMIT ?"
        args.append(limit)
        return [_record_row_to_dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def search_records(self, bot: str | None, q: str, type: str | None = None, limit: int = 20) -> list[dict]:
        """FTS5 全文检索 + 单字/空结果 LIKE 兜底。返回带 highlight 片段的记录。"""
        from .utils import fts_match_query, highlight

        q = (q or "").strip()
        if not q:
            return []
        match_expr, needs_like = fts_match_query(q)
        rows: list[dict] = []

        if match_expr and not needs_like:
            sql = (
                "SELECT r.* FROM records_fts f JOIN records r ON r.id=f.rowid "
                "WHERE records_fts MATCH ?"
            )
            args: list = [match_expr]
            if bot:
                sql += " AND f.bot=?"
                args.append(bot)
            if type:
                sql += " AND f.type=?"
                args.append(type)
            sql += " ORDER BY rank LIMIT ?"
            args.append(limit)
            rows = [_record_row_to_dict(r) for r in self.conn.execute(sql, args).fetchall()]

        if not rows:
            # LIKE 兜底（单字 CJK / 短词 / FTS 无结果）
            sql = "SELECT * FROM records WHERE raw_text LIKE ?"
            args = [f"%{q}%"]
            if bot:
                sql += " AND bot=?"
                args.append(bot)
            if type:
                sql += " AND type=?"
                args.append(type)
            sql += " ORDER BY id DESC LIMIT ?"
            args.append(limit)
            rows = [_record_row_to_dict(r) for r in self.conn.execute(sql, args).fetchall()]

        for r in rows:
            r["highlight"] = highlight(r.get("raw_text", ""), q)
        return rows

    def rebuild_fts(self) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM records_fts")
            for row in self.conn.execute("SELECT id, bot, type, raw_text FROM records").fetchall():
                self.conn.execute(
                    "INSERT INTO records_fts(rowid, search_text, bot, type) VALUES(?,?,?,?)",
                    (row["id"], seg_for_index(row["raw_text"]), row["bot"], row["type"]),
                )
            self.conn.commit()

    # ------------------------------------------------ KV
    def get_kv(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_kv(self, key: str, value: str) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO kv(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )
            self.conn.commit()

    # ------------------------------------------------ 审计
    def audit(self, actor: str, bot: str, action: str, detail: str = "") -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO audit_log(ts, actor, bot, action, detail) VALUES(?,?,?,?,?)",
                (now_iso(), actor, bot, action, str(detail)[:2000]),
            )
            self.conn.commit()

    def list_audit(self, limit: int = 100) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def count_audit(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()
        return row["n"]

    def close(self) -> None:
        with self.lock:
            self.conn.close()


def _json_flat_text(data: dict) -> str:
    """把 JSON data 的字符串值拼接为可检索原文。"""
    parts = []
    for v in (data or {}).values():
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, (list, tuple)):
            parts.extend(str(x) for x in v)
        elif v is not None:
            parts.append(str(v))
    return "\n".join(parts)


def _record_row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["data"] = json.loads(d["data"])
    return d
