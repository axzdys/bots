"""本地可视化联调控制台（纯标准库 HTTP 服务）。

- 托管 apps/web-console/static 前端
- REST API：机器人仿真收发 / 卡片回调 / 导出包预览 / 转发队列控制 /
  多维表格 CRUD / 巡检与调度器触发 / 审计日志

运行：python apps/web-console/server.py [--port 8765] [--fresh]
"""
import argparse
import json
import os
import re
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

import bootstrap  # noqa: E402,F401
from core.config import env_int, env_str  # noqa: E402
from core.utils import now_iso  # noqa: E402

from runtime_context import build_runtime  # noqa: E402
from seed import seed_demo  # noqa: E402

STATIC_DIR = Path(__file__).resolve().parent / "static"

# ============================================================
# 可视化配置中心 Schema（零代码表单的唯一事实来源）
# type: text/password/number/select/url
# advanced: 收进"高级设置"（默认折叠）; restart: 需重启控制台生效
# ============================================================
CONFIG_SCHEMA = [
    {
        "id": "basic", "icon": "🛡️", "title": "基础与安全",
        "desc": "加密主钥匙与数据存放位置，保持默认即可正常体验。",
        "fields": [
            {"key": "ENCRYPTION_MASTER_KEY", "label": "加密主密钥", "type": "password", "sensitive": True,
             "restart": True, "action": "random",
             "desc": "给《账号资产表》里的密码加密用的“主钥匙”，像家门钥匙一样要保管好。",
             "example": "一长串随机字符，拿不准就点后面的 🎲 帮你生成"},
            {"key": "DB_PATH", "label": "数据库文件位置", "type": "text", "advanced": True, "restart": True,
             "desc": "所有机器人共享的数据账本存在哪里，一般不用动。",
             "example": "./data/botsuite.db"},
        ],
    },
    {
        "id": "console", "icon": "🖥️", "title": "控制台",
        "desc": "本网页的访问地址与端口。",
        "fields": [
            {"key": "WEB_CONSOLE_PORT", "label": "控制台端口", "type": "number", "advanced": True,
             "restart": True, "min": 1024, "max": 65535,
             "desc": "浏览器访问本控制台用的端口号，被占用时换一个。",
             "example": "8765"},
            {"key": "WEB_CONSOLE_HOST", "label": "监听地址", "type": "text", "advanced": True,
             "restart": True,
             "desc": "127.0.0.1 表示只有本机能访问，更安全。",
             "example": "127.0.0.1"},
        ],
    },
    {
        "id": "wechat", "icon": "💬", "title": "微信接入",
        "desc": "6 个微信机器人的运行方式。",
        "fields": [
            {"key": "WECHAT_MODE", "label": "接入方式", "type": "select", "restart": True,
             "options": [{"v": "simulate", "label": "本地模拟（推荐起步，无需任何配置）"},
                         {"v": "wework", "label": "企业微信应用（合规）"},
                         {"v": "wechaty", "label": "wechaty 协议（个人 experimentation）"}],
             "desc": "选“本地模拟”就能立刻体验全部微信机器人功能。",
             "example": "simulate"},
            {"key": "WEWORK_CORP_ID", "label": "企业微信 CorpID", "type": "text", "advanced": True,
             "restart": True, "sensitive": True,
             "desc": "企业微信管理后台 → 我的企业 → 企业信息里能看到。",
             "example": "ww1234567890abcdef"},
            {"key": "WEWORK_AGENT_ID", "label": "企业微信应用 AgentId", "type": "text", "advanced": True,
             "restart": True, "desc": "企业微信后台 → 应用管理 → 自建应用页面上。",
             "example": "1000002"},
            {"key": "WEWORK_SECRET", "label": "企业微信应用 Secret", "type": "password", "advanced": True,
             "restart": True, "sensitive": True,
             "desc": "自建应用详情页里的 Secret，点“查看”后复制。",
             "example": "（一长串字母数字）"},
            {"key": "WECHATY_TOKEN", "label": "Wechaty Puppet Token", "type": "password", "advanced": True,
             "restart": True, "sensitive": True,
             "desc": "只有选 wechaty 接入方式才需要，从 token 服务商购买。",
             "example": "puppet_padlocal_xxx"},
        ],
    },
    {
        "id": "telegram", "icon": "✈️", "title": "Telegram 接入与转发控制",
        "desc": "5 个 Telegram 机器人 + 受限频道转发的节奏控制。",
        "fields": [
            {"key": "TELEGRAM_MODE", "label": "接入方式", "type": "select", "restart": True,
             "options": [{"v": "simulate", "label": "本地模拟（推荐起步）"},
                         {"v": "botapi", "label": "真实 Bot API"}],
             "desc": "选“本地模拟”无需 Token 即可体验。",
             "example": "simulate"},
            {"key": "TELEGRAM_BOT_TOKEN", "label": "Bot Token", "type": "password", "restart": True,
             "sensitive": True,
             "desc": "在 Telegram 里找 @BotFather 发送 /newbot，它会把 Token 发给你。",
             "example": "123456789:AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"},
            {"key": "TELEGRAM_ALLOWED_IDS", "label": "允许使用的 ID 白名单", "type": "text", "advanced": True,
             "restart": True,
             "desc": "只让指定用户/群聊使用机器人，逗号分隔；留空=谁都能用。",
             "example": "12345678, 87654321"},
            {"key": "TG_FORWARD_INTERVAL_SEC", "label": "转发间隔（秒/条）", "type": "number",
             "min": 0.1, "max": 60, "step": 0.1,
             "desc": "每转发一条消息歇多久。太快容易被 Telegram 限流，建议 2 秒以上。",
             "example": "2.0"},
            {"key": "TG_FORWARD_MAX_RETRIES", "label": "失败重试次数", "type": "number",
             "min": 1, "max": 10,
             "desc": "一条消息发送失败后最多再试几次，超过就标记失败等你手动重试。",
             "example": "3"},
            {"key": "TG_FORWARD_BACKOFF_BASE_SEC", "label": "重试退避基数（秒）", "type": "number",
             "advanced": True, "min": 0, "max": 600,
             "desc": "失败后第一次等这么久，之后每次翻倍（30 → 60 → 120…）。",
             "example": "30"},
            {"key": "TG_FORWARD_CHUNK", "label": "单条消息长度上限", "type": "number",
             "advanced": True, "min": 500, "max": 4096,
             "desc": "Telegram 单条消息最多 4096 个字符，超长会被拆分。",
             "example": "4000"},
            {"key": "TG_DOWNLOAD_CMD", "label": "外部下载器命令", "type": "text", "advanced": True,
             "desc": "想先把频道里的视频下载回来再转发时才用；留空=不启用下载。",
             "example": 'yt-dlp -o "{out_dir}/%(title)s.%(ext)s" {url}', "presets": [
                 {"label": "不启用", "value": ""},
                 {"label": "yt-dlp 模板", "value": 'yt-dlp -o "{out_dir}/%(title)s.%(ext)s" {url}'},
                 {"label": "aria2c 模板", "value": 'aria2c -d {out_dir} -o "%(title)s" {url}'},
             ]},
            {"key": "TG_DOWNLOAD_OUT_DIR", "label": "下载输出目录", "type": "text", "advanced": True,
             "desc": "下载器把文件存到哪个文件夹。", "example": "./downloads"},
            {"key": "TG_DOWNLOAD_TIMEOUT_SEC", "label": "下载超时（秒）", "type": "number",
             "advanced": True, "min": 10, "max": 86400,
             "desc": "大文件下载给足时间，超时会中断。", "example": "1800"},
        ],
    },
    {
        "id": "feishu", "icon": "🐦", "title": "飞书接入与多维表格",
        "desc": "3 个飞书机器人 + 两张资产表的预警规则。",
        "fields": [
            {"key": "FEISHU_MODE", "label": "接入方式", "type": "select", "restart": True,
             "options": [{"v": "simulate", "label": "本地模拟（推荐起步，内置表格仿真引擎）"},
                         {"v": "openapi", "label": "飞书开放平台（真实多维表格）"}],
             "desc": "本地模拟自带一张“假的”多维表格，功能完整可体验。",
             "example": "simulate"},
            {"key": "FEISHU_APP_ID", "label": "应用 App ID", "type": "text", "restart": True,
             "desc": "飞书开放平台 → 开发者后台 → 凭证与基础信息里。",
             "example": "cli_a1b2c3d4e5f6"},
            {"key": "FEISHU_APP_SECRET", "label": "应用 App Secret", "type": "password", "restart": True,
             "sensitive": True,
             "desc": "和 App ID 在同一个页面，默认隐藏要点“显示”。", "example": "（一长串）"},
            {"key": "FEISHU_BITABLE_APP_TOKEN", "label": "多维表格 App Token", "type": "text",
             "advanced": True, "restart": True,
             "desc": "打开你的多维表格，浏览器地址栏里 app_token= 后面那串。",
             "example": "xxxxxxxxbittokenxxxxxxxx"},
            {"key": "FEISHU_DOMAIN_TABLE_ID", "label": "《域名资产表》ID", "type": "text",
             "advanced": True, "restart": True,
             "desc": "表格网址里 table= 后面那串（tbl 开头）。", "example": "tblxxxxxxxx"},
            {"key": "FEISHU_VAULT_TABLE_ID", "label": "《账号资产表》ID", "type": "text",
             "advanced": True, "restart": True,
             "desc": "同上，是账号资产表自己的 ID。", "example": "tblyyyyyyyy"},
            {"key": "FEISHU_DOMAIN_WARN_DAYS", "label": "临期提醒阈值（天）", "type": "number",
             "min": 1, "max": 90,
             "desc": "域名还剩这么多天到期时，开始挂“临期”黄灯。", "example": "30"},
            {"key": "FEISHU_DOMAIN_URGENT_DAYS", "label": "紧急提醒阈值（天）", "type": "number",
             "min": 1, "max": 30,
             "desc": "剩余天数低于它就升级成红色“紧急”，必须 ≤ 临期阈值。", "example": "7"},
            {"key": "FEISHU_DOMAIN_RENEW_MONTHS", "label": "续费顺延周期（月）", "type": "number",
             "min": 1, "max": 36,
             "desc": "点了卡片上的“标记已续费”，到期日期自动往后顺延几个月。", "example": "12"},
        ],
    },
    {
        "id": "sources", "icon": "📡", "title": "信息源与巡检",
        "desc": "RSS 抓取节奏、心跳超龄判定等巡检参数。",
        "fields": [
            {"key": "RSS_FETCH_INTERVAL_MIN", "label": "RSS 抓取周期（分钟）", "type": "number",
             "min": 1, "max": 1440,
             "desc": "每隔多久去抓一次订阅的信息源，太频繁也没必要。", "example": "30"},
            {"key": "INFRA_STALE_HEARTBEAT_MIN", "label": "心跳超龄判定（分钟）", "type": "number",
             "min": 1, "max": 720,
             "desc": "服务器超过这么久没报心跳，就视为失联并告警。", "example": "15"},
            {"key": "INFRA_ALERT_SILENCE_DEFAULT_MIN", "label": "告警默认静默（分钟）", "type": "number",
             "min": 1, "max": 1440,
             "desc": "点“静默”但没填时长时，默认安静这么久。", "example": "60"},
            {"key": "SAMPLE_EXPORT_DIR", "label": "导出包目录", "type": "text", "advanced": True,
             "desc": "转发器读取 Telegram 导出包（含 result.json）的文件夹。",
             "example": "samples/export_package"},
            {"key": "LOG_LEVEL", "label": "日志详细程度", "type": "select", "advanced": True,
             "options": [{"v": "DEBUG", "label": "DEBUG（最详细）"}, {"v": "INFO", "label": "INFO（推荐）"},
                         {"v": "WARNING", "label": "WARNING"}, {"v": "ERROR", "label": "ERROR（只记错误）"}],
             "desc": "日志越详细越容易排查问题，但也更占空间。", "example": "INFO"},
        ],
    },
]
# 需要重启才能生效的键（Schema 中 restart=True）
RESTART_KEYS = {f["key"] for g in CONFIG_SCHEMA for f in g["fields"] if f.get("restart")}
# 保存后可即时生效的键 → 运行时对象属性
LIVE_APPLY_MAP = {
    "TG_FORWARD_INTERVAL_SEC": ("relay_interval", float),
    "TG_FORWARD_MAX_RETRIES": ("relay_max_retries", int),
    "TG_FORWARD_BACKOFF_BASE_SEC": ("relay_backoff", float),
    "FEISHU_DOMAIN_WARN_DAYS": ("guard_warn_days", int),
    "FEISHU_DOMAIN_URGENT_DAYS": ("guard_urgent_days", int),
    "FEISHU_DOMAIN_RENEW_MONTHS": ("guard_renew_months", int),
    "RSS_FETCH_INTERVAL_MIN": ("rss_interval", int),
    "INFRA_STALE_HEARTBEAT_MIN": ("infra_stale", int),
    "INFRA_ALERT_SILENCE_DEFAULT_MIN": ("infra_silence", int),
}

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


class ConsoleApp:
    """应用上下文 + 路由处理（与 HTTP 层解耦，便于测试）。"""

    def __init__(self, db_path: str | None = None, fresh: bool = False):
        if fresh and db_path and Path(db_path).exists():
            Path(db_path).unlink()
        self.rt = build_runtime(db_path=db_path)
        seed_demo(self.rt)

    # ------------------------------------------------ 机器人
    def api_bots(self):
        bots = []
        for b in self.rt.bus.bots.values():
            bots.append({"bot_id": b.bot_id, "name": b.name, "platform": b.platform,
                         "description": b.description, "help_text": b.help_text})
        return {"bots": bots}

    def api_message(self, body):
        bot_id = body.get("bot_id", "")
        text = body.get("text", "")
        user = body.get("user_name", "测试用户") or "测试用户"
        if bot_id not in self.rt.bus.bots:
            raise ValueError(f"机器人不存在: {bot_id}")
        replies = self.rt.bus.send_simulated(bot_id, text, user_name=user)
        return {"replies": [r.to_dict() for r in replies]}

    def api_card_callback(self, body):
        bot_id = body.get("bot_id", "")
        value = body.get("value", {})
        user = body.get("user_name", "测试用户")
        if bot_id not in self.rt.bus.bots:
            raise ValueError(f"机器人不存在: {bot_id}")
        replies = self.rt.bus.card_callback(bot_id, value, user_name=user)
        return {"replies": [r.to_dict() for r in replies]}

    # ------------------------------------------------ 导出包 / 队列
    def api_export_preview(self, expr: str = ""):
        from bots.telegram.export_parser import ExportPackage, apply_filter, filter_from_expr

        pkg = ExportPackage(self.rt.bots["tg-restricted-relay"].export_dir)
        msgs = pkg.parse()
        selected, stats = apply_filter(msgs, filter_from_expr(expr))
        stats["meta"] = pkg.meta()
        stats["messages"] = [m.to_dict() for m in msgs]
        stats["selected_ids"] = [m.msg_id for m in selected]
        return stats

    def api_queue(self, status: str | None = None):
        q = self.rt.relay_queue
        return {"stats": q.stats(), "jobs": q.list_jobs(status=status, limit=300)}

    def api_queue_action(self, action: str, body: dict):
        q = self.rt.relay_queue
        if action == "run":
            n = int(body.get("n", 10))
            return {"summary": q.run_batch(max_n=n)}
        if action == "pause":
            q.pause()
            return {"ok": True}
        if action == "resume":
            q.resume()
            return {"ok": True}
        if action == "retry_failed":
            return {"recovered": q.retry_failed()}
        if action == "recover":
            return {"recovered": q.recover()}
        if action == "clear":
            return {"cleared": q.clear()}
        if action == "enqueue":
            from bots.telegram.export_parser import ExportPackage, apply_filter, filter_from_expr, to_queue_items

            pkg = ExportPackage(self.rt.bots["tg-restricted-relay"].export_dir)
            selected, stats = apply_filter(pkg.parse(), filter_from_expr(body.get("expr", "")))
            ids = q.enqueue(to_queue_items(selected, source=str(pkg.root)))
            return {"enqueued": len(ids)}
        if action == "enqueue_local":
            result = self.rt.bots["tg-restricted-relay"].bridge.enqueue_local_dir(q, body.get("dir", "./downloads"))
            return {"enqueued": result["enqueued"], "found": result["found"]}
        if action == "set_interval":
            q.interval_sec = float(body.get("interval", q.interval_sec))
            return {"interval_sec": q.interval_sec}
        if action == "set_sim":
            for key in ("relay_sim_fail_rate", "relay_sim_flood_rate"):
                if key in body:
                    self.rt.db.set_kv(key, str(int(body[key])))
            return {"ok": True}
        raise ValueError(f"未知队列操作: {action}")

    # ------------------------------------------------ 多维表格
    _TABLE_BOTS = {"域名资产表": "feishu-domain-guard", "账号资产表": "feishu-vault-sync"}

    def api_table_records(self, table: str, q: str | None = None):
        engine = self.rt.bitable
        if table not in {t["name"] for t in engine.list_tables()}:
            raise ValueError(f"表不存在: {table}")
        rows = engine.list_records(table)
        if q:
            rows = engine.find_records(table, keyword=q)
        fields = engine.get_table(table)["fields"]
        # 账号资产表：凭证一律脱敏展示
        masked = []
        vault = self.rt.bots.get("feishu-vault-sync")
        for r in rows:
            view = dict(r)
            if table == "账号资产表" and vault:
                view["fields"] = vault.masked_record_view(r)
                view["secret_is_encrypted"] = True
            masked.append(view)
        return {"table": table, "fields": fields, "records": masked, "count": len(rows)}

    def api_table_add(self, table: str, body: dict):
        fields = body.get("fields", {})
        # 账号表录入走机器人通道：密码自动加密、安全状态自动判定
        if table == "账号资产表":
            vault = self.rt.bots["feishu-vault-sync"]
            pairs = []
            alias = {"平台/服务名称": "平台", "账号/用户名": "账号", "绑定邮箱": "邮箱",
                     "分类标签": "分类", "登录地址": "地址", "2FA/验证方式": "2FA",
                     "加密凭证/密码提示": "密码", "备注": "备注", "安全状态": "安全状态"}
            for k, v in fields.items():
                if v in (None, ""):
                    continue
                pairs.append(f"{alias.get(k, k)}={v}")
            reply = self.rt.bus.send_simulated("feishu-vault-sync", "录入账号 " + " ".join(pairs))
            count = self.rt.bitable.count(table)
            return {"ok": True, "reply": reply[0].to_dict(), "count": count}
        rid = self.rt.bitable.add_record(table, fields)
        if table == "域名资产表":
            self.rt.bots["feishu-domain-guard"]._inspect_record(rid)
        return {"ok": True, "id": rid}

    def api_table_update(self, table: str, record_id: int, body: dict):
        patch = body.get("fields", {})
        if table == "账号资产表":
            vault = self.rt.bots["feishu-vault-sync"]
            if "加密凭证/密码提示" in patch and patch["加密凭证/密码提示"]:
                # 控制台编辑密码 -> 加密写入（通过总线通道保证不落日志明文）
                plain = patch.pop("加密凭证/密码提示")
                vault.bitable.update_record(table, record_id, {
                    "加密凭证/密码提示": vault.crypto.encrypt(plain),
                    "最近修改时间": now_iso()[:10],
                })
            if patch:
                vault.bitable.update_record(table, record_id, patch)
            return {"ok": True}
        self.rt.bitable.update_record(table, record_id, patch)
        if table == "域名资产表" and ("到期日期" in patch or "续费价格" in patch):
            self.rt.bots["feishu-domain-guard"]._inspect_record(record_id)
        return {"ok": True}

    def api_table_delete(self, table: str, record_id: int):
        return {"ok": self.rt.bitable.delete_record(table, record_id)}

    def api_domain_inspect(self):
        outs = self.rt.bus.run_scheduled("feishu-domain-guard")
        return {"replies": [o.to_dict() for o in outs]}

    # ------------------------------------------------ 记录 / 审计 / 调度
    def api_records(self, bot: str | None, q: str | None, type_: str | None):
        if q:
            rows = self.rt.db.search_records(bot, q, type=type_, limit=50)
        else:
            rows = self.rt.db.find_records(bot, type_, limit=50)
        return {"records": rows}

    def api_audit(self, limit: int = 120):
        return {"audit": self.rt.db.list_audit(limit=limit)}

    def api_scheduler(self):
        return {"jobs": self.rt.scheduler.list()}

    # ------------------------------------------------ 配置模板
    ENV_FILE = ROOT / ".env"
    ENV_EXAMPLE = ROOT / ".env.example"
    _SENSITIVE_HINTS = ("KEY", "SECRET", "TOKEN", "PASSWORD", "PASSWD")

    @classmethod
    def parse_env_template(cls, text: str) -> list[dict]:
        """把 .env.example 解析为 [{title, items:[{key,value,desc}]}]。"""
        sections: list[dict] = []
        cur: dict | None = None
        pending: list[str] = []
        started = False
        sec_re = re.compile(r"^#\s*[=-]{3,}\s*(.*?)\s*[=-]{3,}\s*$")
        for line in text.splitlines():
            s = line.strip()
            m = sec_re.match(s)
            if m:
                title = m.group(1).strip()
                if title:
                    cur = {"title": title, "items": []}
                    sections.append(cur)
                    started = True
                pending = []
                continue
            if not s:
                pending = []
                continue
            if s.startswith("#"):
                if started and "=" not in s:
                    pending.append(s.lstrip("# ").strip())
                continue
            if "=" in s:
                key, _, val = s.partition("=")
                if cur is None:
                    cur = {"title": "通用", "items": []}
                    sections.append(cur)
                cur["items"].append({"key": key.strip(), "value": val.strip(), "desc": "；".join(pending)})
                pending = []
        return sections

    @classmethod
    def _mask_sensitive(cls, key: str, val: str) -> str:
        up = key.upper()
        if any(h in up for h in cls._SENSITIVE_HINTS) and val:
            return (val[:3] + "****") if len(val) > 3 else "******"
        return val

    def api_config_template(self) -> dict:
        text = self.ENV_EXAMPLE.read_text(encoding="utf-8") if self.ENV_EXAMPLE.exists() else ""
        return {"sections": self.parse_env_template(text), "raw": text,
                "env_file_exists": self.ENV_FILE.exists()}

    def api_config_effective(self) -> dict:
        """当前生效配置：环境变量已设置则显示（敏感键遮蔽），否则视为未设置（走代码默认）。"""
        items = []
        text = self.ENV_EXAMPLE.read_text(encoding="utf-8") if self.ENV_EXAMPLE.exists() else ""
        seen = set()
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            key, _, val = s.partition("=")
            key, default = key.strip(), val.strip()
            seen.add(key)
            cur = os.environ.get(key)
            items.append({
                "key": key,
                "default": default,
                "effective": self._mask_sensitive(key, cur) if cur is not None else None,
                "set": cur is not None,
            })
        # .env 里可能存在模板之外的额外变量
        extra = []
        if self.ENV_FILE.exists():
            for line in self.ENV_FILE.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                key, _, val = s.partition("=")
                key = key.strip()
                if key not in seen and os.environ.get(key) is not None:
                    extra.append({"key": key, "default": "",
                                  "effective": self._mask_sensitive(key, os.environ.get(key, "")), "set": True})
        return {"items": items, "extra": extra, "env_file_exists": self.ENV_FILE.exists()}

    # ------------------------------------------------ 可视化配置中心
    @staticmethod
    def _read_env_dict() -> dict:
        env = {}
        if ConsoleApp.ENV_FILE.exists():
            for line in ConsoleApp.ENV_FILE.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, _, v = s.partition("=")
                env[k.strip()] = v.strip()
        return env

    def _mode_status(self) -> dict:
        """三大平台接入状态汇总（大白话）。"""
        modes = {p: env_str(f"{p.upper()}_MODE", "simulate").lower() for p in ("wechat", "telegram", "feishu")}
        tokens = {
            "telegram": bool(os.environ.get("TELEGRAM_BOT_TOKEN")),
            "feishu": bool(os.environ.get("FEISHU_APP_ID") and os.environ.get("FEISHU_APP_SECRET")),
            "wechat": bool(os.environ.get("WEWORK_CORP_ID") or os.environ.get("WECHATY_TOKEN")),
        }
        label = {"wechat": "微信", "telegram": "Telegram", "feishu": "飞书"}
        real = [p for p, m in modes.items() if m not in ("simulate", "")]
        missing = [label[p] for p in real if not tokens[p]]
        if not real:
            level, text = "ok", "当前为本地模拟模式：不需要任何真实 Token，14 个机器人全部功能可直接体验。"
        elif missing:
            level, text = "warn", f"已选择真实接入：{'、'.join(label[p] for p in real)}，但还缺 {'、'.join(missing)} 的 Token/密钥；补全并重启生效，或先切回“本地模拟”继续体验。"
        else:
            level, text = "ok", f"已配置真实通道：{'、'.join(label[p] for p in real)}（重启控制台后生效）。"
        return {"modes": modes, "tokens": tokens, "level": level, "text": text}

    def api_config_form(self) -> dict:
        """配置表单：Schema + 当前值（敏感键只回传是否已设置）。"""
        env_now = {k: os.environ.get(k, "") for k in os.environ}
        groups = []
        for g in CONFIG_SCHEMA:
            fields = []
            for f in g["fields"]:
                item = {k: v for k, v in f.items() if k != "options"}
                raw = os.environ.get(f["key"], "")
                item["is_set"] = bool(raw)
                if f.get("sensitive") or f.get("type") == "password":
                    item["current"] = ""
                    item["masked_current"] = self._mask_sensitive(f["key"], raw) if raw else ""
                else:
                    item["current"] = raw
                if "options" in f:
                    item["options"] = f["options"]
                fields.append(item)
            groups.append({"id": g["id"], "icon": g["icon"], "title": g["title"], "desc": g["desc"], "fields": fields})
        return {"groups": groups, "mode": self._mode_status(),
                "env_file_exists": self.ENV_FILE.exists(),
                "env_values": self._read_env_dict()}

    def api_config_save(self, body: dict) -> dict:
        """校验并保存表单值到 .env；可即时生效的键同步到运行中对象。"""
        values = body.get("values") or {}
        field_map = {f["key"]: f for g in CONFIG_SCHEMA for f in g["fields"]}
        errors: list[str] = []
        clean: dict[str, str] = {}
        for key, val in (values or {}).items():
            f = field_map.get(key)
            if not f:
                errors.append(f"未知配置项：{key}")
                continue
            v = str(val).strip()
            t = f["type"]
            if v == "":
                clean[key] = ""  # 清空 = 恢复默认（从 .env 移除）
                continue
            if t == "number":
                try:
                    n = float(v)
                except ValueError:
                    errors.append(f"「{f['label']}」需要填写数字，比如 {f.get('example', '10')}")
                    continue
                if "min" in f and n < f["min"]:
                    errors.append(f"「{f['label']}」不能小于 {f['min']}")
                    continue
                if "max" in f and n > f["max"]:
                    errors.append(f"「{f['label']}」不能大于 {f['max']}")
                    continue
            elif t == "select":
                opts = [o["v"] for o in f.get("options", [])]
                if opts and v not in opts:
                    errors.append(f"「{f['label']}」只能选择：{' / '.join(opts)}")
                    continue
            elif t == "url" and not re.match(r"^https?://", v):
                errors.append(f"「{f['label']}」要以 http:// 或 https:// 开头")
                continue
            clean[key] = v
        if errors:
            return {"ok": False, "errors": errors}

        # 修改过的 restart 键需要重启生效
        before = self._read_env_dict()
        before_env = {k: os.environ.get(k, "") for k in before}
        need_restart = []
        for k, v in clean.items():
            if k in RESTART_KEYS and (before.get(k, os.environ.get(k, "")) != v):
                need_restart.append(k)

        # 写 .env（保留原有行顺序与注释，仅替换/删除/追加对应键）
        lines = self.ENV_FILE.read_text(encoding="utf-8").splitlines() if self.ENV_FILE.exists() else [
            "# 统一机器人套件配置（由 Web 控制台可视化配置中心保存）",
            "",
        ]
        out_lines = []
        handled = set()
        for line in lines:
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                k = s.partition("=")[0].strip()
                if k in clean:
                    handled.add(k)
                    if clean[k] == "":
                        continue  # 清空 = 删除该行
                    out_lines.append(f"{k}={clean[k]}")
                    continue
            out_lines.append(line)
        appended = []
        for k, v in clean.items():
            if k not in handled and v != "":
                appended.append(f"{k}={v}")
        if appended:
            out_lines += ["", "# 控制台追加配置"] + appended
        self.ENV_FILE.write_text("\n".join(out_lines).rstrip("\n") + "\n", encoding="utf-8")

        # 立即同步本进程环境变量 + 可即时生效的运行参数
        applied_live = []
        for k, v in clean.items():
            if v == "":
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for k, v in clean.items():
            if k in LIVE_APPLY_MAP and v != "":
                self._live_apply(k, v)
                applied_live.append(k)
        return {"ok": True, "saved": list(clean.keys()), "need_restart": need_restart,
                "applied_live": applied_live, "mode": self._mode_status()}

    def _live_apply(self, key: str, val: str) -> None:
        target, conv = LIVE_APPLY_MAP[key]
        n = conv(val)
        if target == "relay_interval":
            self.rt.relay_queue.interval_sec = n
        elif target == "relay_max_retries":
            self.rt.relay_queue.max_retries = n
        elif target == "relay_backoff":
            self.rt.relay_queue.backoff_base = n
        elif target == "guard_warn_days":
            self.rt.bots["feishu-domain-guard"].warn_days = n
        elif target == "guard_urgent_days":
            self.rt.bots["feishu-domain-guard"].urgent_days = n
        elif target == "guard_renew_months":
            self.rt.bots["feishu-domain-guard"].renew_months = n
        elif target == "rss_interval":
            self.rt.bots["tg-rss-monitor"].fetch_interval_min = n
        elif target == "infra_stale":
            self.rt.bots["tg-infra-watch"].stale_min = n
        elif target == "infra_silence":
            self.rt.bots["tg-infra-watch"].silence_default_min = n

    # ------------------------------------------------ 总览统计
    def api_overview_stats(self) -> dict:
        bots = []
        for b in self.rt.bus.bots.values():
            bots.append({
                "bot_id": b.bot_id, "name": b.name, "platform": b.platform,
                "description": b.description, "records": len(self.rt.db.find_records(b.bot_id, limit=1000)),
            })
        return {
            "bots": bots,
            "queue": self.rt.relay_queue.stats(),
            "tables": {t: self.rt.bitable.count(t) for t in ("域名资产表", "账号资产表")},
            "audit_total": self.rt.db.count_audit(),
            "recent_audit": self.rt.db.list_audit(limit=6),
            "mode": self._mode_status(),
            "resources": len(self.rt.db.find_records("tg-omni-collector", "resource", limit=1000)),
        }

    def api_scheduler_run(self, body: dict):
        job_id = body.get("job_id", "")
        outs = self.rt.scheduler.run(job_id)
        return {"replies": [o.to_dict() for o in outs]}

    # ------------------------------------------------ 路由表
    def route(self, method: str, path: str, query: dict, body: dict) -> dict:
        if method == "GET":
            if path == "/api/bots":
                return self.api_bots()
            if path == "/api/queue":
                return self.api_queue(query.get("status"))
            if path == "/api/export/preview":
                return self.api_export_preview(query.get("expr", ""))
            if path.startswith("/api/table/") and path.endswith("/records"):
                table = path[len("/api/table/"):-len("/records")]
                return self.api_table_records(table, query.get("q"))
            if path == "/api/records":
                return self.api_records(query.get("bot"), query.get("q"), query.get("type"))
            if path == "/api/audit":
                return self.api_audit(int(query.get("limit", 120)))
            if path == "/api/scheduler":
                return self.api_scheduler()
            if path == "/api/config/template":
                return self.api_config_template()
            if path == "/api/config/effective":
                return self.api_config_effective()
            if path == "/api/config/form":
                return self.api_config_form()
            if path == "/api/overview/stats":
                return self.api_overview_stats()
            raise LookupError(path)
        if method == "POST":
            if path == "/api/message":
                return self.api_message(body)
            if path == "/api/card/callback":
                return self.api_card_callback(body)
            if path.startswith("/api/queue/"):
                return self.api_queue_action(path[len("/api/queue/"):], body)
            if path == "/api/export/preview":
                return self.api_export_preview(body.get("expr", ""))
            if path == "/api/domain/inspect":
                return self.api_domain_inspect()
            if path == "/api/scheduler/run":
                return self.api_scheduler_run(body)
            if path == "/api/config/save":
                return self.api_config_save(body)
            if path.startswith("/api/table/"):
                parts = path.split("/")
                if len(parts) >= 6 and parts[4] == "records":  # /api/table/<t>/records/<id> (delete)
                    return self.api_table_delete(parts[3], int(parts[5]))
                return self.api_table_add(parts[3], body)
            raise LookupError(path)
        if method == "PUT" and path.startswith("/api/table/"):
            parts = path.split("/")
            # /api/table/<table>/records/<id>
            table, record_id = parts[3], int(parts[5])
            return self.api_table_update(table, record_id, body)
        if method == "DELETE" and path.startswith("/api/table/"):
            parts = path.split("/")
            table, record_id = parts[3], int(parts[5])
            return self.api_table_delete(table, record_id)
        raise LookupError(path)


def make_handler(app: ConsoleApp):
    class Handler(BaseHTTPRequestHandler):
        server_version = "BotSuiteConsole/1.0"

        def log_message(self, fmt, *args):  # 静默访问日志，避免控制台噪音
            pass

        def _send_json(self, obj, code=200):
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _api_error(self, e: Exception):
            code = 404 if isinstance(e, LookupError) else 400
            msg = str(e)
            # 通俗化：去掉异常类名前缀，只留中文说明
            m = re.match(r"^\w+(?:Error|Exception):\s*(.*)$", msg)
            if m and m.group(1):
                msg = m.group(1)
            self._send_json({"error": msg or "请求失败，请稍后再试", "detail": f"{type(e).__name__}"}, code)

        def _read_body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return {}

        def _dispatch(self, method):
            parsed = urlparse(self.path)
            path = unquote(parsed.path)  # 浏览器会对中文路径 percent-encode
            if path.startswith("/api/"):
                query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
                body = self._read_body() if method in ("POST", "PUT", "DELETE") else {}
                try:
                    result = app.route(method, path, query, body)
                    self._send_json(result)
                except LookupError as e:
                    self._api_error(e)
                except (ValueError, KeyError, FileNotFoundError) as e:
                    self._api_error(e)
                except Exception as e:  # noqa: BLE001
                    traceback.print_exc()
                    self._send_json({"error": f"{type(e).__name__}: {e}"}, 500)
                return
            if method != "GET":
                self._send_json({"error": "method not allowed"}, 405)
                return
            self._serve_static(path)

        def _serve_static(self, path: str):
            if path in ("/", "/index.html"):
                path = "/index.html"
            file = (STATIC_DIR / path.lstrip("/")).resolve()
            if not str(file).startswith(str(STATIC_DIR.resolve())) or not file.is_file():
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                body = "404 Not Found".encode("utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            data = file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", MIME.get(file.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_DELETE(self):
            self._dispatch("DELETE")

    return Handler


def create_server(db_path: str | None = None, fresh: bool = False, port: int | None = None):
    """创建 HTTP 服务器（供 start.py 与测试复用）。"""
    app = ConsoleApp(db_path=db_path, fresh=fresh)
    port = port if port is not None else env_int("WEB_CONSOLE_PORT", 8765)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    app.port = server.server_address[1]
    return app, server


def main():
    parser = argparse.ArgumentParser(description="统一机器人套件 · 本地联调控制台")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--fresh", action="store_true", help="重建数据库（清空后重新灌入演示数据）")
    args = parser.parse_args()

    app, server = create_server(fresh=args.fresh, port=args.port)
    url = f"http://127.0.0.1:{app.port}"
    print("=" * 56)
    print("  统一机器人套件 · 本地联调控制台（仿真模式）")
    print(f"  地址：{url}")
    print(f"  数据库：{app.rt.db.path}")
    print("  按 Ctrl+C 停止")
    print("=" * 56)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n控制台已停止。")


if __name__ == "__main__":
    main()
