"""飞书多维表格（Bitable）本地仿真存储引擎。

无真实 FEISHU_APP_ID 时在 SQLite 中完整模拟 Bitable 的表结构 / 字段类型
校验 / 记录 CRUD，接口与开放平台 `bitable.v1` 语义对齐，生产环境可无缝
替换为真实 OpenAPI 实现（同名方法）。

字段类型：text / select / multiSelect / date / number / checkbox / email / url / secret
"""
import json
import re

from core.utils import now_iso

FIELD_TYPES = ("text", "select", "multiSelect", "date", "number", "checkbox", "email", "url", "secret")

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
URL_RE = re.compile(r"^https?://\S+$", re.I)


class BitableError(ValueError):
    """字段校验 / 表不存在等业务错误（继承 ValueError 以便 HTTP 层映射 400）。"""


class BitableEngine:
    """本地 Bitable 仿真引擎（基于共享 SQLite）。"""

    def __init__(self, db):
        self.db = db

    # ------------------------------------------------------------ 表管理
    def create_table(self, name: str, fields: list[dict], force: bool = False) -> None:
        for f in fields:
            if f.get("type") not in FIELD_TYPES:
                raise BitableError(f"未知字段类型: {f.get('type')}（{f.get('key')}）")
            if not f.get("key"):
                raise BitableError("字段缺少 key")
        with self.db.lock:
            row = self.db.conn.execute("SELECT name FROM bitable_tables WHERE name=?", (name,)).fetchone()
            if row and not force:
                return  # 幂等
            if row:
                self.db.conn.execute("UPDATE bitable_tables SET fields=? WHERE name=?", (json.dumps(fields, ensure_ascii=False), name))
            else:
                self.db.conn.execute(
                    "INSERT INTO bitable_tables(name, fields, created_at) VALUES(?,?,?)",
                    (name, json.dumps(fields, ensure_ascii=False), now_iso()),
                )
            self.db.conn.commit()

    def get_table(self, name: str) -> dict | None:
        with self.db.lock:
            row = self.db.conn.execute("SELECT * FROM bitable_tables WHERE name=?", (name,)).fetchone()
        if not row:
            return None
        return {"name": row["name"], "fields": json.loads(row["fields"])}

    def list_tables(self) -> list[dict]:
        with self.db.lock:
            names = [r["name"] for r in self.db.conn.execute("SELECT name FROM bitable_tables").fetchall()]
        return [self.get_table(n) for n in names]

    def field_keys(self, name: str) -> list[str]:
        t = self.get_table(name)
        return [f["key"] for f in (t["fields"] if t else [])]

    def field_spec(self, name: str, key: str) -> dict | None:
        t = self.get_table(name)
        for f in (t["fields"] if t else []):
            if f["key"] == key:
                return f
        return None

    # ------------------------------------------------------------ 记录 CRUD
    def validate(self, name: str, fields_in: dict, partial: bool = False) -> dict:
        """校验并归一化字段值；返回清洗后的 dict；错误抛 BitableError。"""
        spec = self.get_table(name)
        if not spec:
            raise BitableError(f"表不存在: {name}")
        known = {f["key"]: f for f in spec["fields"]}
        cleaned = {}
        for key, val in (fields_in or {}).items():
            if key not in known:
                raise BitableError(f"未知字段「{key}」；合法字段：{', '.join(known)}")
            cleaned[key] = self._validate_value(known[key], val)
        if not partial:
            for f in spec["fields"]:
                if f.get("required") and f["key"] not in cleaned:
                    raise BitableError(f"缺少必填字段「{f['key']}」")
        return cleaned

    @staticmethod
    def _validate_value(field: dict, val) -> object:
        t = field["type"]
        key = field["key"]
        if t == "number":
            try:
                return float(val)
            except (TypeError, ValueError):
                raise BitableError(f"字段「{key}」需为数字，收到 {val!r}") from None
        if t == "checkbox":
            return bool(val)
        if t == "select":
            options = field.get("options") or []
            sval = str(val)
            if options and sval not in options:
                raise BitableError(f"字段「{key}」取值 {sval!r} 不在单选项 {options} 中")
            return sval
        if t == "multiSelect":
            options = field.get("options") or []
            vals = val if isinstance(val, list) else [x.strip() for x in str(val).split(",") if x.strip()]
            for v in vals:
                if options and v not in options:
                    raise BitableError(f"字段「{key}」取值 {v!r} 不在多选项 {options} 中")
            return vals
        if t == "date":
            sval = str(val)[:10]
            if not DATE_RE.match(sval):
                raise BitableError(f"字段「{key}」需为 YYYY-MM-DD 日期，收到 {val!r}")
            try:
                import datetime as _dt

                _dt.date.fromisoformat(sval)
            except ValueError:
                raise BitableError(f"字段「{key}」日期不存在: {sval}") from None
            return sval
        if t == "email":
            sval = str(val).strip()
            if sval and not EMAIL_RE.match(sval):
                raise BitableError(f"字段「{key}」邮箱格式不合法: {sval}")
            return sval
        if t == "url":
            sval = str(val).strip()
            if sval and not URL_RE.match(sval):
                raise BitableError(f"字段「{key}」需为 http(s):// 链接，收到 {sval!r}")
            return sval
        if t == "secret":
            return str(val)  # 加密由上层 bot 决定
        return str(val) if val is not None else ""  # text

    def add_record(self, name: str, fields: dict) -> int:
        cleaned = self.validate(name, fields)
        with self.db.lock:
            cur = self.db.conn.execute(
                "INSERT INTO bitable_records(table_name, fields, created_at, updated_at) VALUES(?,?,?,?)",
                (name, json.dumps(cleaned, ensure_ascii=False), now_iso(), now_iso()),
            )
            self.db.conn.commit()
            return cur.lastrowid

    def update_record(self, name: str, record_id: int, patch: dict) -> None:
        with self.db.lock:  # 读-合并-写需在同一把锁内，避免并发覆盖
            cleaned = self.validate(name, patch, partial=True)
            row = self.get_record(name, record_id)
            if not row:
                raise BitableError(f"记录不存在: #{record_id}")
            merged = {**row["fields"], **cleaned}
            self.db.conn.execute(
                "UPDATE bitable_records SET fields=?, updated_at=? WHERE id=? AND table_name=?",
                (json.dumps(merged, ensure_ascii=False), now_iso(), record_id, name),
            )
            self.db.conn.commit()

    def delete_record(self, name: str, record_id: int) -> bool:
        with self.db.lock:
            cur = self.db.conn.execute(
                "DELETE FROM bitable_records WHERE id=? AND table_name=?", (record_id, name)
            )
            self.db.conn.commit()
            return cur.rowcount > 0

    def get_record(self, name: str, record_id: int) -> dict | None:
        with self.db.lock:
            row = self.db.conn.execute(
                "SELECT * FROM bitable_records WHERE id=? AND table_name=?", (record_id, name)
            ).fetchone()
        if not row:
            return None
        return {"id": row["id"], "fields": json.loads(row["fields"]),
                "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def list_records(self, name: str, limit: int = 500) -> list[dict]:
        with self.db.lock:
            rows = self.db.conn.execute(
                "SELECT * FROM bitable_records WHERE table_name=? ORDER BY id LIMIT ?", (name, max(1, int(limit)))
            ).fetchall()
        return [{"id": r["id"], "fields": json.loads(r["fields"]),
                 "created_at": r["created_at"], "updated_at": r["updated_at"]} for r in rows]

    def find_records(self, name: str, keyword: str | None = None, field: str | None = None,
                     equals: str | None = None) -> list[dict]:
        """按整行模糊关键词或单字段精确匹配。"""
        rows = self.list_records(name, limit=2000)
        if field and equals is not None:
            return [r for r in rows if str(r["fields"].get(field, "")) == equals]
        if keyword:
            kw = keyword.lower()
            return [r for r in rows if kw in json.dumps(r["fields"], ensure_ascii=False).lower()]
        return rows

    def count(self, name: str) -> int:
        with self.db.lock:
            row = self.db.conn.execute(
                "SELECT COUNT(*) AS n FROM bitable_records WHERE table_name=?", (name,)
            ).fetchone()
        return int(row["n"])

    # ------------------------------------------------------------ ID 工具
    @staticmethod
    def parse_id(record_id) -> int | str:
        """统一解析 record_id。

        本地引擎用的是自增整数，飞书真实引擎返回的是 "recxxxxx" 字符串。
        机器人统一调用本方法解析，两种引擎下都能正确工作。

        本地模式下尽量转 int（配合 SQL 查询）；转不了就原样返回，
        避免因类型不符直接抛异常让按钮点了没反应。
        """
        if record_id is None:
            return ""
        if isinstance(record_id, int):
            return record_id
        s = str(record_id).strip()
        if s.isdigit():
            return int(s)
        return s
