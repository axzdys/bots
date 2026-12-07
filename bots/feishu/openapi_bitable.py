"""飞书多维表格真实引擎（官方 SDK，对接 bitable.v1）。

与本地 `BitableEngine` **同接口**，可在运行时按 FEISHU_MODE 切换：

    simulate  -> BitableEngine          本地 SQLite 仿真
    openapi   -> OpenApiBitableEngine   真实多维表格

接口契约（两边必须一致，机器人代码不感知差异）：
    create_table / get_table / list_tables / field_keys / field_spec
    validate / add_record / update_record / delete_record / get_record
    list_records / find_records / count / parse_id

三个必须处理的差异
------------------
1. **record_id 类型**
   本地是自增整数（12），飞书是字符串（"recuGNwLxE2"）。
   `parse_id()` 对两种都兼容，机器人统一用它解析，避免 int() 直接炸。

2. **字段值格式**
   飞书的字段值不是朴素标量，而是带结构：
       日期     毫秒时间戳 1770000000000   （本地是 "2026-12-01"）
       单选     "餐饮" 或 {"text":"餐饮","id":"optxxx"}
       多选     ["运维","开发"] 或 [{"text":"运维"}]
       超链接   {"text":"官网","link":"https://..."}
       文本     "abc" 或 [{"text":"abc","type":"text"}]
   `_to_feishu` / `_from_feishu` 做双向转换，机器人只看到朴素值。

3. **表名 -> table_id**
   用户在飞书里看到的是表名（《域名资产表》），API 要的是 table_id（tblxxx）。
   优先读配置里的显式映射，没有再按表名查，查到后缓存。
"""
import json
import time

from core.utils import now_iso

from .bitable import BitableError

# ---------------------------------------------------------------- 字段类型
# 本地类型 -> 飞书字段类型编号
LOCAL_TO_FEISHU_TYPE = {
    "text": 1,        # 多行文本
    "number": 2,      # 数字
    "select": 3,      # 单选
    "multiSelect": 4,  # 多选
    "date": 5,        # 日期
    "checkbox": 7,    # 复选框
    "email": 1,       # 飞书无独立邮箱类型，用文本
    "url": 15,        # 超链接
    "secret": 1,      # 密文按文本存
}

# 飞书字段类型编号 -> 本地类型
FEISHU_TO_LOCAL_TYPE = {
    1: "text",
    2: "number",
    3: "select",
    4: "multiSelect",
    5: "date",
    7: "checkbox",
    15: "url",
    13: "text",   # 电话
    11: "text",   # 人员
    17: "text",   # 附件
    1001: "date",  # 创建时间
    1002: "date",  # 最后更新时间
}


def _ms_to_date(ms) -> str:
    """毫秒时间戳 -> YYYY-MM-DD。"""
    try:
        return time.strftime("%Y-%m-%d", time.localtime(int(ms) / 1000))
    except (TypeError, ValueError, OSError):
        return ""


def _date_to_ms(s: str) -> int:
    """YYYY-MM-DD -> 当天 00:00 的毫秒时间戳。"""
    try:
        t = time.strptime(str(s)[:10], "%Y-%m-%d")
        return int(time.mktime(t) * 1000)
    except (TypeError, ValueError):
        return 0


def _plain_text(v) -> str:
    """把飞书的各种富文本结构压平成字符串。

    飞书文本字段可能返回：
        "abc"                             普通字符串
        {"text": "abc"}                   对象
        [{"text": "abc", "type": "text"}] 富文本片段数组
    """
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return str(v.get("text") or v.get("link") or "")
    if isinstance(v, list):
        return "".join(_plain_text(x) for x in v)
    return str(v)


def _to_feishu(field: dict, val):
    """本地值 -> 飞书写入格式。"""
    t = field.get("type", "text")
    if t == "number":
        try:
            return float(val)
        except (TypeError, ValueError):
            raise BitableError(f"字段「{field['key']}」需为数字，收到 {val!r}") from None
    if t == "checkbox":
        return bool(val)
    if t == "date":
        return _date_to_ms(val)
    if t == "multiSelect":
        vals = val if isinstance(val, list) else [x.strip() for x in str(val).split(",") if x.strip()]
        return list(vals)
    if t == "url":
        s = str(val).strip()
        return {"text": s, "link": s} if s else None
    # text / select / email / secret
    return str(val) if val is not None else ""


def _from_feishu(field: dict, val):
    """飞书返回值 -> 本地朴素值。"""
    t = field.get("type", "text")
    if val is None:
        return "" if t != "multiSelect" else []
    if t == "number":
        try:
            return float(val)
        except (TypeError, ValueError):
            return 0.0
    if t == "checkbox":
        return bool(val)
    if t == "date":
        # 飞书返回毫秒时间戳；若已是字符串则原样返回
        if isinstance(val, (int, float)):
            return _ms_to_date(val)
        return str(val)[:10]
    if t == "multiSelect":
        if isinstance(val, list):
            return [_plain_text(x) for x in val if _plain_text(x)]
        return [x.strip() for x in str(val).split(",") if x.strip()]
    if t == "url":
        if isinstance(val, dict):
            return str(val.get("link") or val.get("text") or "")
        return _plain_text(val)
    # text / select / email / secret
    return _plain_text(val)


class OpenApiBitableEngine:
    """飞书多维表格真实引擎。

    client       lark_oapi.Client（已配置 app_id/secret）
    app_token    多维表格的 app_token（bascnxxxx）
    table_map    {表名: table_id} 显式映射，优先使用
    """

    def __init__(self, client, app_token: str, table_map: dict | None = None):
        if not app_token:
            raise BitableError("缺少 FEISHU_BITABLE_APP_TOKEN，无法连接多维表格")
        self.client = client
        self.app_token = app_token
        self._table_map: dict[str, str] = dict(table_map or {})
        self._table_id_cache: dict[str, str] = {}
        self._field_cache: dict[str, list[dict]] = {}
        # 记录最近一次失败的原始原因，供诊断接口展示
        self.last_error: str = ""
        self.last_error_code: int | None = None

    # ------------------------------------------------------------ 底层调用
    def _rec(self):
        return self.client.bitable.v1.app_table_record

    def _fail(self, what: str, code, msg: str) -> BitableError:
        """把飞书错误码翻译成可操作的中文，并记下原始原因。"""
        self.last_error = str(msg or "")
        self.last_error_code = code
        return BitableError(f"{what}失败 {self._explain(code, msg)}")

    @staticmethod
    def _explain(code, msg: str) -> str:
        """飞书错误码 -> 用户能照着做的说明。

        99991672 是多维表格接入最常见的坑：应用没开 bitable 权限。
        飞书会在 msg 里直接给出申请链接，务必原样带出来。
        """
        text = str(msg or "")
        if code == 99991672 or "Access denied" in text or "scopes is required" in text:
            # 从 msg 里把飞书给的申请链接抠出来
            link = ""
            if "https://" in text:
                link = text[text.index("https://"):].split()[0].rstrip("，。,.")
            return ("：应用未开通多维表格权限。"
                    "请到飞书后台「权限管理」添加 bitable:app 或 bitable:app:readonly 后重新发布"
                    + (f"；申请链接：{link}" if link else ""))
        if code == 99991663:
            return "：App ID 无效，请核对飞书后台「凭证与基础信息」"
        if code in (99991664, 99991668):
            return "：App Secret 无效，请核对飞书后台"
        if code == 1254005 or "not found" in text.lower():
            return f"：找不到该多维表格或表，请核对 app_token 与 table_id（{text[:120]}）"
        return f" [{code}]：{text[:200] or '无错误描述'}"

    def _resolve_table_id(self, name: str) -> str:
        """表名 -> table_id。显式映射优先，其次按名查并缓存。"""
        if name in self._table_map and self._table_map[name]:
            return self._table_map[name]
        if name in self._table_id_cache:
            return self._table_id_cache[name]

        from lark_oapi.api.bitable.v1 import ListAppTableRequest

        req = ListAppTableRequest.builder().app_token(self.app_token).page_size(100).build()
        resp = self.client.bitable.v1.app_table.list(req)
        code = getattr(resp, "code", None)
        if code != 0:
            raise self._fail("获取表格列表", code, getattr(resp, "msg", ""))

        items = []
        try:
            items = resp.data.items or []
        except AttributeError:
            payload = json.loads((getattr(getattr(resp, "raw", None), "content", b"{}") or b"{}").decode("utf-8"))
            items = ((payload.get("data") or {}).get("items") or [])

        for it in items:
            tid = getattr(it, "table_id", "")
            tname = getattr(it, "name", "")
            if tid and tname:
                self._table_id_cache[tname] = tid
        if name not in self._table_id_cache:
            raise BitableError(
                f"多维表格里找不到名为「{name}」的表。"
                f"现有表：{', '.join(self._table_id_cache) or '（空）'}。"
                f"请在 .env 里配置对应的 TABLE_ID。"
            )
        return self._table_id_cache[name]

    def _load_fields(self, name: str) -> list[dict]:
        """读取表的字段定义，转成本地 fields spec（带缓存）。"""
        if name in self._field_cache:
            return self._field_cache[name]

        from lark_oapi.api.bitable.v1 import ListAppTableFieldRequest

        table_id = self._resolve_table_id(name)
        req = ListAppTableFieldRequest.builder() \
            .app_token(self.app_token) \
            .table_id(table_id) \
            .page_size(100) \
            .build()
        resp = self.client.bitable.v1.app_table_field.list(req)
        code = getattr(resp, "code", None)
        if code != 0:
            raise self._fail("获取字段定义", code, getattr(resp, "msg", ""))

        items = []
        try:
            items = resp.data.items or []
        except AttributeError:
            payload = json.loads((getattr(getattr(resp, "raw", None), "content", b"{}") or b"{}").decode("utf-8"))
            items = ((payload.get("data") or {}).get("items") or [])

        specs: list[dict] = []
        for it in items:
            fname = getattr(it, "field_name", "") or ""
            ftype = getattr(it, "type", 1) or 1
            local_type = FEISHU_TO_LOCAL_TYPE.get(ftype, "text")
            spec: dict = {"key": fname, "type": local_type, "required": False}
            # 单选/多选要把选项带出来，供 validate 校验
            if local_type in ("select", "multiSelect"):
                prop = getattr(it, "property", None)
                options = []
                if prop is not None:
                    for opt in (getattr(prop, "options", None) or []):
                        oname = getattr(opt, "name", "")
                        if oname:
                            options.append(oname)
                if options:
                    spec["options"] = options
            specs.append(spec)

        self._field_cache[name] = specs
        return specs

    # ------------------------------------------------------------ 表管理
    def create_table(self, name: str, fields: list[dict], force: bool = False) -> None:
        """真实模式下不建表——表结构由用户在飞书里维护。

        这里只做「表是否存在」的校验，避免机器人启动时静默失败。
        """
        table_id = self._resolve_table_id(name)
        self._table_map[name] = table_id
        # 顺便加载字段定义，字段缺失能尽早暴露
        self._load_fields(name)

    def get_table(self, name: str) -> dict | None:
        try:
            return {"name": name, "fields": self._load_fields(name)}
        except BitableError:
            return None

    def list_tables(self) -> list[dict]:
        out = []
        for name in list(self._table_map):
            t = self.get_table(name)
            if t:
                out.append(t)
        return out

    def field_keys(self, name: str) -> list[str]:
        return [f["key"] for f in self._load_fields(name)]

    def field_spec(self, name: str, key: str) -> dict | None:
        for f in self._load_fields(name):
            if f["key"] == key:
                return f
        return None

    # ------------------------------------------------------------ 校验
    def validate(self, name: str, fields_in: dict, partial: bool = False) -> dict:
        """校验字段（复用本地引擎的校验逻辑，保证两边行为一致）。"""
        from .bitable import BitableEngine

        spec = self.get_table(name)
        if not spec:
            raise BitableError(f"表不存在或无权访问: {name}")
        known = {f["key"]: f for f in spec["fields"]}
        cleaned = {}
        for key, val in (fields_in or {}).items():
            if key not in known:
                raise BitableError(f"未知字段「{key}」；合法字段：{', '.join(known)}")
            cleaned[key] = BitableEngine._validate_value(known[key], val)
        if not partial:
            for f in spec["fields"]:
                if f.get("required") and f["key"] not in cleaned:
                    raise BitableError(f"缺少必填字段「{f['key']}」")
        return cleaned

    # ------------------------------------------------------------ 记录 CRUD
    def add_record(self, name: str, fields: dict):
        """新增记录，返回飞书 record_id（字符串）。"""
        from lark_oapi.api.bitable.v1 import (AppTableRecord,
                                              CreateAppTableRecordRequest)

        cleaned = self.validate(name, fields)
        table_id = self._resolve_table_id(name)
        specs = {f["key"]: f for f in self._load_fields(name)}
        payload = {k: _to_feishu(specs[k], v) for k, v in cleaned.items()}

        req = CreateAppTableRecordRequest.builder() \
            .app_token(self.app_token) \
            .table_id(table_id) \
            .request_body(AppTableRecord.builder().fields(payload).build()) \
            .build()
        resp = self._rec().create(req)
        code = getattr(resp, "code", None)
        if code != 0:
            raise self._fail("新增记录", code, getattr(resp, "msg", ""))
        try:
            return resp.data.record.record_id
        except AttributeError:
            payload_raw = json.loads((getattr(getattr(resp, "raw", None), "content", b"{}") or b"{}").decode("utf-8"))
            return ((payload_raw.get("data") or {}).get("record") or {}).get("record_id", "")

    def update_record(self, name: str, record_id, patch: dict) -> None:
        from lark_oapi.api.bitable.v1 import (AppTableRecord,
                                              UpdateAppTableRecordRequest)

        cleaned = self.validate(name, patch, partial=True)
        table_id = self._resolve_table_id(name)
        specs = {f["key"]: f for f in self._load_fields(name)}
        payload = {k: _to_feishu(specs[k], v) for k, v in cleaned.items()}

        req = UpdateAppTableRecordRequest.builder() \
            .app_token(self.app_token) \
            .table_id(table_id) \
            .record_id(str(record_id)) \
            .request_body(AppTableRecord.builder().fields(payload).build()) \
            .build()
        resp = self._rec().update(req)
        code = getattr(resp, "code", None)
        if code != 0:
            raise self._fail("更新记录", code, getattr(resp, "msg", ""))

    def delete_record(self, name: str, record_id) -> bool:
        from lark_oapi.api.bitable.v1 import DeleteAppTableRecordRequest

        table_id = self._resolve_table_id(name)
        req = DeleteAppTableRecordRequest.builder() \
            .app_token(self.app_token) \
            .table_id(table_id) \
            .record_id(str(record_id)) \
            .build()
        resp = self._rec().delete(req)
        code = getattr(resp, "code", None)
        if code != 0:
            raise self._fail("删除记录", code, getattr(resp, "msg", ""))
        return True

    def get_record(self, name: str, record_id) -> dict | None:
        from lark_oapi.api.bitable.v1 import GetAppTableRecordRequest

        table_id = self._resolve_table_id(name)
        req = GetAppTableRecordRequest.builder() \
            .app_token(self.app_token) \
            .table_id(table_id) \
            .record_id(str(record_id)) \
            .build()
        resp = self._rec().get(req)
        code = getattr(resp, "code", None)
        if code != 0:
            return None
        try:
            rec = resp.data.record
        except AttributeError:
            payload = json.loads((getattr(getattr(resp, "raw", None), "content", b"{}") or b"{}").decode("utf-8"))
            rec = (payload.get("data") or {}).get("record")
            if not rec:
                return None
            return self._normalize_record(rec, name)
        return self._normalize_record(rec, name)

    def list_records(self, name: str, limit: int = 500) -> list[dict]:
        """列出记录（自动翻页直到 limit 或取完）。"""
        from lark_oapi.api.bitable.v1 import ListAppTableRecordRequest

        table_id = self._resolve_table_id(name)
        out: list[dict] = []
        page_token = ""
        while len(out) < limit:
            builder = ListAppTableRecordRequest.builder() \
                .app_token(self.app_token) \
                .table_id(table_id) \
                .page_size(min(500, max(1, limit - len(out))))
            if page_token:
                builder = builder.page_token(page_token)
            resp = self._rec().list(builder.build())
            code = getattr(resp, "code", None)
            if code != 0:
                raise self._fail("读取记录", code, getattr(resp, "msg", ""))
            try:
                items = resp.data.items or []
                has_more = bool(getattr(resp.data, "has_more", False))
                page_token = getattr(resp.data, "page_token", "") or ""
            except AttributeError:
                payload = json.loads((getattr(getattr(resp, "raw", None), "content", b"{}") or b"{}").decode("utf-8"))
                data = payload.get("data") or {}
                items = data.get("items") or []
                has_more = bool(data.get("has_more"))
                page_token = data.get("page_token") or ""

            for it in items:
                out.append(self._normalize_record(it, name))
            if not has_more or not page_token:
                break
        return out[:limit]

    def _normalize_record(self, rec, name: str) -> dict:
        """飞书记录 -> 本地记录结构（字段值转成朴素类型）。"""
        specs = {f["key"]: f for f in self._load_fields(name)}
        raw_fields = getattr(rec, "fields", None)
        if raw_fields is None and isinstance(rec, dict):
            raw_fields = rec.get("fields") or {}
        raw_fields = raw_fields or {}

        fields = {}
        for k, v in raw_fields.items():
            spec = specs.get(k) or {"key": k, "type": "text"}
            fields[k] = _from_feishu(spec, v)

        rid = getattr(rec, "record_id", None) if not isinstance(rec, dict) else rec.get("record_id")
        created = getattr(rec, "created_time", None) if not isinstance(rec, dict) else rec.get("created_time")
        modified = getattr(rec, "last_modified_time", None) if not isinstance(rec, dict) else rec.get("last_modified_time")

        return {
            "id": rid or "",
            "fields": fields,
            "created_at": _ms_to_date(created) if created else "",
            "updated_at": _ms_to_date(modified) if modified else "",
        }

    # ------------------------------------------------------------ 查询
    def find_records(self, name: str, keyword: str | None = None, field: str | None = None,
                     equals: str | None = None) -> list[dict]:
        rows = self.list_records(name, limit=2000)
        if field and equals is not None:
            return [r for r in rows if str(r["fields"].get(field, "")) == equals]
        if keyword:
            kw = keyword.lower()
            return [r for r in rows if kw in json.dumps(r["fields"], ensure_ascii=False).lower()]
        return rows

    def count(self, name: str) -> int:
        try:
            return len(self.list_records(name, limit=5000))
        except BitableError:
            return 0

    # ------------------------------------------------------------ ID 工具
    @staticmethod
    def parse_id(record_id) -> str:
        """统一解析 record_id。

        本地引擎返回 int，飞书返回 "recxxxxx"。真实模式下原样返回字符串，
        这样卡片按钮里的 ID 在重启后依然有效。
        """
        if record_id is None:
            return ""
        return str(record_id).strip()
