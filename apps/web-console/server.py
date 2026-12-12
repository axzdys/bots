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
import time
import traceback
import uuid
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
             "desc": "127.0.0.1 = 只有本机能访问（最安全）；填 0.0.0.0 可供服务器/内网访问，"
                     "但控制台没有登录鉴权，必须配合反向代理加密码，不要直接暴露公网。",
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

# 请求体上限：本控制台只接收表单/短消息，2MB 足够，避免超大 body 打爆内存
MAX_BODY_BYTES = 2 * 1024 * 1024
# 超限时最多丢弃这么多字节再响应；再多就直接断开（防止被慢速大包拖住）
MAX_DRAIN_BYTES = 16 * 1024 * 1024


class PayloadTooLarge(ValueError):
    """请求体超过上限（映射为 HTTP 413）。"""


# 每次进程启动生成一次：前端据此判断「重启是否真的完成」
# （若只探测端口是否可连，execv 失败时旧进程仍在，会被误判为重启成功）
BOOT_ID = uuid.uuid4().hex[:12]


# 记录「.env 曾经提供过」的键：只清当前文件里的键不够，用户删掉某项后旧值会残留
_ENV_KEYS_SEEN: set[str] = set()


def _read_env_keys(env_file: Path) -> set[str]:
    keys: set[str] = set()
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                keys.add(s.partition("=")[0].strip())
    return keys


def _drop_env_from_file(env_file: Path | None = None) -> list[str]:
    """把 .env 曾经提供的键从进程环境中移除。

    两个原因：
    1. bootstrap.load_env() 用 setdefault 语义、execv/重建会继承当前 environ，
       不清掉旧值就读不到 .env 的新值；
    2. 用户在 .env 里**删掉**某一项时，如果不按「历史键集合」清理，上一次灌进
       环境里的旧值会一直生效，表现为「删掉的配置改不掉」。
    """
    global _ENV_KEYS_SEEN
    env_file = env_file or (ROOT / ".env")
    current = _read_env_keys(env_file)
    dropped: list[str] = []
    for key in current | _ENV_KEYS_SEEN:
        if key and os.environ.pop(key, None) is not None:
            dropped.append(key)
    _ENV_KEYS_SEEN = current
    return dropped


def _exec_restart(server=None, env_file: Path | None = None, delay: float = 0.6) -> None:
    """（保留但不再使用）execv 原地重启。

    Windows 上 execv 派生出的新进程会继承宿主进程的 Job 对象，旧进程退出后宿主
    （终端/IDE/任务管理器）连带清理新进程，表现为「点了重启服务就挂了」。
    现在改用 serve_with_restart() 在同一进程内重建，见该函数说明。
    """
    time.sleep(delay)
    try:
        sys.stdout.flush()
        sys.stderr.flush()
        _drop_env_from_file(env_file)
        if server is not None:
            try:
                server.server_close()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.2)
        entry = sys.argv[0] if sys.argv else ""
        script = os.path.abspath(entry) if entry and os.path.exists(entry) else entry
        rest_args = [a for a in sys.argv[1:] if a != "--fresh"]
        os.execv(sys.executable, [sys.executable, script, *rest_args])
    except Exception:  # noqa: BLE001
        traceback.print_exc()


# 每次原地重建 +1：进程内重启 PID 与 BOOT_ID 都不变，前端靠它判断是否已完成
_GENERATION = 0
_RESTART_EVENT = threading.Event()


def _schedule_restart(server=None, delay: float = 0.25) -> None:
    """响应发出后停掉监听循环，交给 serve_with_restart 重建运行时。"""
    def _stop():
        time.sleep(delay)  # 先把 HTTP 响应写回浏览器
        _RESTART_EVENT.set()
        try:
            if server is not None:
                server.shutdown()
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=_stop, daemon=True).start()


def serve_with_restart(app, server, factory):
    """可重启的 serve_forever：收到重启请求时重读 .env 并重建 app / server。

    为什么不 execv 换掉自己：Windows 上新进程会继承宿主的 Job 对象，旧进程退出后
    宿主会连带清理它。原地重建不改 PID，配置、机器人实例、数据库连接全部重来，
    对用户而言与重启进程等价，但不会脱管。

    factory(port) 接收「当前实际监听端口」，重建时沿用，避免端口漂移导致页面失联
    （改了 WEB_CONSOLE_PORT 需手动重启）。
    """
    global _GENERATION
    current = (app, server)
    while True:
        cur_app, cur_server = current
        try:
            cur_server.serve_forever()
        except KeyboardInterrupt:
            return current
        except OSError:
            pass  # 重启时监听 socket 被主动关闭
        if not _RESTART_EVENT.is_set():
            return current
        _RESTART_EVENT.clear()
        _GENERATION += 1
        try:
            cur_server.server_close()
        except Exception:  # noqa: BLE001
            pass
        try:
            cur_app.rt.db.close()
        except Exception:  # noqa: BLE001
            pass
        # bootstrap.load_env 是 setdefault 语义：先摘掉旧值，才能读到 .env 的新值
        env_path = Path(cur_app.ENV_FILE)
        _drop_env_from_file(env_path)
        bootstrap.load_env(env_path)
        current = factory(cur_app.port)
        new_app, _ = current
        print(f"[重启] 配置已重新加载，服务地址 {access_url(new_app)}", flush=True)
        if is_exposed(new_app):
            print(f"[重启] 注意：当前监听 {new_app.host}，控制台无登录态，请勿直接暴露公网", flush=True)


def _path_int(parts: list[str], idx: int, name: str = "记录 ID") -> int:
    """安全解析路径中的整数段，缺失/非数字时给出可读的 400 而非 500。"""
    if len(parts) <= idx:
        raise ValueError(f"缺少{name}")
    try:
        return int(parts[idx])
    except (TypeError, ValueError):
        raise ValueError(f"{name}必须是数字") from None


class ConsoleApp:
    """应用上下文 + 路由处理（与 HTTP 层解耦，便于测试）。"""

    def __init__(self, db_path: str | None = None, fresh: bool = False, env_file: str | Path | None = None):
        global _ENV_KEYS_SEEN
        if fresh and db_path and Path(db_path).exists():
            Path(db_path).unlink()
        # 允许注入 .env 路径：测试用临时文件，避免读写用户真实配置
        if env_file is not None:
            self.ENV_FILE = Path(env_file)
        # 记住启动时的 .env 键集合，供重启时清理「已被删掉」的旧值
        _ENV_KEYS_SEEN |= _read_env_keys(Path(self.ENV_FILE))
        # 记录「本进程启动时」的接入配置，用于区分「已生效」与「重启后才生效」
        self._boot_signature = self._access_signature()
        self.rt = build_runtime(db_path=db_path)
        seed_demo(self.rt)

    @staticmethod
    def _access_signature() -> tuple:
        """三大平台的接入方式与凭证是否齐全（用于判断配置是否已经在本进程生效）。"""
        sig = []
        for p in ("wechat", "telegram", "feishu"):
            mode = env_str(f"{p.upper()}_MODE", "simulate").lower()
            if p == "telegram":
                ready = bool(os.environ.get("TELEGRAM_BOT_TOKEN"))
            elif p == "feishu":
                ready = bool(os.environ.get("FEISHU_APP_ID") and os.environ.get("FEISHU_APP_SECRET"))
            else:
                ready = bool(os.environ.get("WEWORK_CORP_ID") or os.environ.get("WECHATY_TOKEN"))
            sig.append((p, mode, ready))
        return tuple(sig)

    # ------------------------------------------------ 机器人
    def api_telegram_connection(self):
        """Telegram 通道状态。

        和飞书诊断同样的思路：把「为什么连不上」说清楚，别只回一句失败。
        状态区分：
        - simulate        本地模拟模式，没接真实 TG
        - no_token        开了 botapi 但没填 token
        - network_blocked 连不上 api.telegram.org（国内最常见）
        - conflict        409，token 被别处占用（多开或残留 webhook）
        - connected       正常轮询中
        """
        state = self.rt.telegram_state
        mode = env_str("TELEGRAM_MODE", "simulate").lower()
        token = env_str("TELEGRAM_ALLBOT_TOKEN") or env_str("TELEGRAM_BOT_TOKEN")
        api_base = env_str("TELEGRAM_API_BASE") or ""

        info = {
            "mode": mode,
            "token_set": bool(token),
            "api_base": api_base or "https://api.telegram.org（默认）",
            "started": bool(state and state.started),
            "connected": bool(state and state.connected),
            "polling": bool(state and state.polling),
            "error": (state.error if state else ""),
            "received": state.received if state else 0,
            "sent": state.sent if state else 0,
            "bot_name": state.bot_name if state else "",
            "bot_username": state.bot_username if state else "",
            "offset": state.offset if state else 0,
            "last_event_at": state.last_event_at if state else None,
            "log": state.log if state else [],
            "level": "ok",
            "text": "",
        }

        if mode != "botapi":
            info["level"] = "warn"
            info["text"] = ("当前是本地模拟模式，没有连接 Telegram。"
                            "要接真实 TG 请把「接入方式」改成 botapi 并重启。")
        elif not token:
            info["level"] = "error"
            info["text"] = "没填 bot token。请在 .env 填 TELEGRAM_ALLBOT_TOKEN（或 TELEGRAM_BOT_TOKEN）"
        elif info["connected"] and info["polling"]:
            info["level"] = "ok"
            info["text"] = f"长轮询运行中，机器人 @{info['bot_username']} 在线"
        elif "409" in info["error"]:
            info["level"] = "error"
            info["text"] = ("409 冲突：该 token 已被另一个消费者占用。"
                            "检查是否重复启动，或在 BotFather/接口里取消 webhook。")
        elif not info["started"]:
            info["level"] = "error"
            info["text"] = f"通道未启动：{info['error'] or '未知原因'}"
        else:
            info["level"] = "warn"
            info["text"] = f"连接异常：{info['error'] or '等待 Telegram 响应'}"
        return info

    def api_telegram_test(self):
        """真实调一次 getMe 验证 token 与网络。

        这个接口能区分两件用户最容易混淆的事：
        网络不通（连不上 api.telegram.org）和 token 无效（401）。
        """
        from bots.telegram.tg_channel import check_network, check_token

        token = env_str("TELEGRAM_ALLBOT_TOKEN") or env_str("TELEGRAM_BOT_TOKEN")
        api_base = env_str("TELEGRAM_API_BASE") or None

        net = check_network(api_base)
        result = check_token(token, api_base=api_base)
        result["network_ok"] = net["ok"]
        result["network_text"] = net["text"]
        if not net["ok"]:
            result["level"] = "error"
            result["text"] = f"{net['text']}（token 尚未验证）"
        return result

    def api_feishu_connection(self):
        """飞书通道连接状态。

        区分几种状态，避免用户只看到一句「连接失败」却不知道原因：
        - sdk_missing   没装官方 SDK lark-oapi
        - not_configured  App ID / Secret 没填
        - disconnected  长连接没起来（飞书后台会显示连接失败）
        - connected     一切正常
        """
        from bots.feishu.feishu_channel import SDK_AVAILABLE, SDK_ERROR

        state = self.rt.feishu_state
        mode = env_str("FEISHU_MODE", "simulate").lower()
        app_id = env_str("FEISHU_APP_ID")
        app_secret = env_str("FEISHU_APP_SECRET")

        info = {
            "mode": mode,
            "sdk_available": SDK_AVAILABLE,
            "sdk_error": SDK_ERROR,
            "app_id_set": bool(app_id),
            "app_secret_set": bool(app_secret),
            "started": bool(state and state.started),
            "connected": bool(state and state.connected),
            "error": (state.error if state else ""),
            "received": state.received if state else 0,
            "sent": state.sent if state else 0,
            "bot_name": state.bot_name if state else "",
            "last_event_at": state.last_event_at if state else None,
            "log": state.log if state else [],
            "level": "ok",
            "text": "",
        }

        if mode != "openapi":
            info["level"] = "warn"
            info["text"] = "当前是本地模拟模式，没有连接飞书。要接真实飞书请把「接入方式」改成 openapi 并重启。"
        elif not SDK_AVAILABLE:
            info["level"] = "error"
            info["text"] = f"未安装官方 SDK lark-oapi：{SDK_ERROR}（安装：pip install lark-oapi）"
        elif not (app_id and app_secret):
            info["level"] = "error"
            info["text"] = "App ID 或 App Secret 没填，请到设置页补全后重启"
        elif info["connected"]:
            info["level"] = "ok"
            info["text"] = "飞书长连接已建立，机器人在线"
        elif info["started"]:
            info["level"] = "warn"
            info["text"] = f"长连接正在建立或重连中：{info['error'] or '等待飞书接入'}"
        else:
            info["level"] = "error"
            info["text"] = f"长连接未启动：{info['error'] or '未知原因'}"
        return info

    def api_feishu_bitable(self):
        """多维表格连接诊断。

        区分：本地仿真 / 未配 app_token / 权限未开通 / 表不存在 / 正常。
        错误信息里带飞书给的权限申请链接，用户点一下就能去开。
        """
        from bots.feishu.bitable import BitableEngine
        from bots.feishu.openapi_bitable import OpenApiBitableEngine

        mode = env_str("FEISHU_MODE", "simulate").lower()
        engine = self.rt.bitable
        is_real = isinstance(engine, OpenApiBitableEngine)

        info = {
            "mode": mode,
            "engine": "openapi" if is_real else "local",
            "app_token_set": bool(env_str("FEISHU_BITABLE_APP_TOKEN")),
            "init_error": self.rt.bitable_error or "",
            "tables": [],
            "level": "ok",
            "text": "",
        }

        if not is_real:
            info["level"] = "warn"
            if self.rt.bitable_error:
                info["text"] = self.rt.bitable_error
            else:
                info["text"] = "当前使用本地仿真表格（数据存在本地 SQLite，不写飞书多维表格）"
            # 本地表也列出来，便于对照建表（结构与真实模式保持一致）
            try:
                info["tables"] = [
                    {"name": t["name"], "ok": True, "fields": len(t["fields"]), "error": ""}
                    for t in engine.list_tables()
                ]
            except Exception:  # noqa: BLE001
                pass
            return info

        # 真实模式：逐表探测
        names = ["域名资产表", "账号资产表", "合同台账", "设备台账"]
        ok_count = 0
        for name in names:
            entry = {"name": name, "ok": False, "fields": 0, "error": ""}
            try:
                t = engine.get_table(name)
                if t:
                    entry["ok"] = True
                    entry["fields"] = len(t["fields"])
                    ok_count += 1
                else:
                    entry["error"] = "表不存在或无权访问"
            except Exception as e:  # noqa: BLE001
                entry["error"] = str(e)[:200]
            info["tables"].append(entry)

        if ok_count:
            info["level"] = "ok"
            info["text"] = f"已连接真实多维表格，{ok_count}/{len(names)} 张表可访问"
        else:
            info["level"] = "error"
            first_err = next((t["error"] for t in info["tables"] if t["error"]), "")
            if engine.last_error_code == 99991672 or "权限" in first_err:
                info["text"] = ("应用未开通多维表格权限。请到飞书后台「权限管理」"
                                "添加 bitable:app 后重新发布应用")
            else:
                info["text"] = first_err or "无法访问多维表格，请核对 app_token 与 table_id"
            info["apply_url"] = self._extract_url(engine.last_error)
        return info

    @staticmethod
    def _extract_url(text: str) -> str:
        """从飞书错误信息里抠出权限申请链接。"""
        s = str(text or "")
        if "https://" not in s:
            return ""
        return s[s.index("https://"):].split()[0].rstrip("，。,.")

    def api_feishu_test(self):
        """实际调一次飞书 API 验证凭证（不是猜测，是真的连一下）。"""
        from bots.feishu.feishu_channel import check_credentials

        res = check_credentials(env_str("FEISHU_APP_ID"), env_str("FEISHU_APP_SECRET"))
        self.rt.db.audit("console", "feishu", "connection_test", res.get("text", "")[:200])
        return res

    def api_bots(self):
        from bots.actions import actions_for

        bots = []
        for b in self.rt.bus.bots.values():
            bots.append({"bot_id": b.bot_id, "name": b.name, "platform": b.platform,
                         "description": b.description, "help_text": b.help_text,
                         # 按钮面板的动作定义（与未来 TG/飞书 按钮共用同一份）
                         "actions": actions_for(b.bot_id),
                         # allbot 归属信息：是否启用、是否独立身份
                         "enabled": self.rt.registry.is_enabled(b.bot_id),
                         "standalone": self.rt.registry.is_standalone(b.bot_id),
                         "in_allbot": self.rt.registry.in_allbot(b.bot_id)})
        return {"bots": bots}

    # ------------------------------------------------ allbot 统一入口
    def api_allbots(self):
        """各平台的 allbot 入口信息。"""
        out = []
        for platform, ab in self.rt.allbots.items():
            st = next((s for s in self.rt.registry.status() if s["platform"] == platform), {})
            out.append({
                "bot_id": ab.bot_id,
                "name": ab.name,
                "platform": platform,
                "description": ab.description,
                "help_text": ab.help_text(),
                "token_set": st.get("token_set", False),
                "member_count": len(self.rt.registry.allbot_members(platform)),
                "standalone_count": len(self.rt.registry.standalone_members(platform)),
            })
        return {"allbots": out}

    def api_allbot_message(self, body):
        """通过 allbot 入口发一条消息（走完整路由链路）。"""
        platform = body.get("platform", "telegram")
        text = body.get("text", "")
        user = body.get("user_name", "测试用户") or "测试用户"
        ab = self.rt.allbots.get(platform)
        if not ab:
            raise ValueError(f"平台不存在: {platform}")
        replies = ab.handle(text, user_name=user, chat_id=body.get("chat_id", "allbot"))
        return {"replies": [r.to_dict() for r in replies]}

    def api_allbot_route(self, body):
        """只做路由匹配，不执行——用于调试「这句话会交给谁」。"""
        platform = body.get("platform", "telegram")
        text = body.get("text", "")
        result = self.rt.dispatcher.route(platform, text)
        return {
            "bot_ids": result.bot_ids,
            "mode": result.mode,
            "matched": result.matched,
            "normalized": result.text,
            "names": [self.rt.bus.bots[b].name for b in result.bot_ids if b in self.rt.bus.bots],
        }

    def api_module_switches(self):
        """模块开关状态一览。"""
        out = []
        for bot_id, bot in self.rt.bots.items():
            out.append({
                "bot_id": bot_id,
                "name": bot.name,
                "platform": bot.platform,
                "description": bot.description,
                "enabled": self.rt.registry.is_enabled(bot_id),
                "standalone": self.rt.registry.is_standalone(bot_id),
                "in_allbot": self.rt.registry.in_allbot(bot_id),
                "has_own_token": bool(self.rt.registry.own_token(bot_id)),
            })
        return {"modules": out, "status": self.rt.registry.status()}

    def api_module_save(self, body):
        """保存模块开关与独立 token（立即生效，无需重启）。"""
        bot_id = body.get("bot_id", "")
        if not bot_id:
            raise ValueError("缺少 bot_id")
        if "enabled" not in body and "own_token" not in body:
            raise ValueError("没有要保存的内容")
        enabled = body.get("enabled")
        if enabled is None:
            enabled = self.rt.registry.is_enabled(bot_id)
        # own_token 缺省表示不改动；传空串表示清除（脱离 allbot）
        own_token = body.get("own_token") if "own_token" in body else None
        result = self.rt.registry.save(bot_id, bool(enabled), own_token)
        # 附带最新的 allbot 概览，前端可立即刷新
        result["status"] = self.rt.registry.status()
        return result

    def api_module_reset(self, body):
        """恢复模块为 .env 里的默认值。"""
        bot_id = body.get("bot_id", "")
        if not bot_id:
            raise ValueError("缺少 bot_id")
        result = self.rt.registry.reset(bot_id)
        result["status"] = self.rt.registry.status()
        return result

    def api_telegram_commands(self):
        """Telegram 命令菜单（setMyCommands 的 payload）。

        真实通道接入时，把这个结果直接 POST 给
        https://api.telegram.org/bot<TOKEN>/setMyCommands 即可，
        用户输入 `/` 就能看到命令列表。
        """
        out = []
        for b in self.rt.bus.bots.values():
            if b.platform != "telegram":
                continue
            setter = getattr(b, "set_my_commands", None)
            if not callable(setter):
                continue
            cmds = setter()
            if cmds:
                out.append({"bot_id": b.bot_id, "name": b.name, "commands": cmds})
        return {"bots": out, "total": sum(len(x["commands"]) for x in out)}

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
        # Telegram 内联键盘：value = {"action": "tg_callback", "data": "action:args"}
        if isinstance(value, dict) and value.get("action") == "tg_callback":
            replies = self.rt.bus.telegram_callback(bot_id, value.get("data", ""), user_name=user)
            return {"replies": [r.to_dict() for r in replies]}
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
            # 限流等待最多 20 秒，超出部分留给下一批，避免 HTTP 请求长时间挂起
            return {"summary": q.run_batch(max_n=n, max_wait_sec=20)}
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
        if action == "clear_finished":
            return {"cleared": q.clear_finished()}
        if action == "enqueue":
            from bots.telegram.export_parser import ExportPackage, apply_filter, filter_from_expr, to_queue_items

            pkg = ExportPackage(self.rt.bots["tg-restricted-relay"].export_dir)
            selected, stats = apply_filter(pkg.parse(), filter_from_expr(body.get("expr", "")))
            ids = q.enqueue(to_queue_items(selected, source=str(pkg.root)))
            # 按 (source, msg_id) 去重，重复点击「入队」不会造成重复转发
            return {"enqueued": len(ids), "duplicates": max(0, len(selected) - len(ids))}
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
        rows = engine.find_records(table, keyword=q) if q else engine.list_records(table)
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
    def _read_env_dict(self) -> dict:
        env = {}
        if self.ENV_FILE.exists():
            for line in self.ENV_FILE.read_text(encoding="utf-8").splitlines():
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
            total = len(self.rt.bus.bots)
            level, text = "ok", f"当前为本地模拟模式：不需要任何真实 Token，{total} 个机器人全部功能可直接体验。"
        elif missing:
            level, text = "warn", f"已选择真实接入：{'、'.join(label[p] for p in real)}，但还缺 {'、'.join(missing)} 的 Token/密钥；补全并重启生效，或先切回“本地模拟”继续体验。"
        else:
            # 关键：同样的配置，本进程启动时就有 = 已生效；本次会话刚改的 = 还没生效
            changed = [p for p in real if (p, modes[p], tokens[p]) not in self._boot_signature]
            names = "、".join(label[p] for p in real)
            if changed:
                level, text = "warn", f"已配置真实通道：{names}（重启控制台后生效）。"
            else:
                level, text = "ok", f"已接入真实通道：{names}。"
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

    # ------------------------------------------------ 密钥回显 / 进程重启
    def api_config_reveal(self, key: str) -> dict:
        """按需回显已保存的密钥明文。

        普通表单接口永远不回传敏感值（避免随手抓包/日志泄漏），只有用户显式点击
        「显示」时才走这里；仅限 CONFIG_SCHEMA 中标记 sensitive 的键，并记一条审计。
        """
        field = next((f for g in CONFIG_SCHEMA for f in g["fields"] if f["key"] == key), None)
        if not field:
            raise ValueError(f"未知配置项: {key}")
        if not (field.get("sensitive") or field.get("type") == "password"):
            raise ValueError("该配置项不是密钥类，无需单独回显")
        value = os.environ.get(key, "")
        self.rt.db.audit("console", "config", "config_reveal", f"查看密钥明文：{key}")
        return {"ok": True, "key": key, "value": value, "is_set": bool(value)}

    def api_ping(self) -> dict:
        """轻量心跳：前端靠 generation（进程内重启）/ boot_id（换进程）判断重启完成。"""
        return {"ok": True, "boot_id": BOOT_ID, "generation": _GENERATION, "ts": now_iso()}

    def api_system_restart(self) -> dict:
        """重启控制台运行时：重读 .env，重建机器人与数据库连接，监听端口不变。"""
        self.rt.db.audit("console", "system", "restart", "用户从设置页触发重启")
        _schedule_restart(getattr(self, "server", None))
        return {"ok": True, "restarting": True, "boot_id": BOOT_ID, "generation": _GENERATION}

    # ------------------------------------------------ 总览统计
    def api_overview_stats(self) -> dict:
        bots = []
        for b in self.rt.bus.bots.values():
            bots.append({
                "bot_id": b.bot_id, "name": b.name, "platform": b.platform,
                "description": b.description, "records": self.rt.db.count_records(b.bot_id),
            })
        return {
            "bots": bots,
            "queue": self.rt.relay_queue.stats(),
            "tables": {t: self.rt.bitable.count(t) for t in ("域名资产表", "账号资产表")},
            "audit_total": self.rt.db.count_audit(),
            "recent_audit": self.rt.db.list_audit(limit=6),
            "mode": self._mode_status(),
            "resources": self.rt.db.count_records("tg-omni-collector", "resource"),
        }

    def api_scheduler_run(self, body: dict):
        job_id = body.get("job_id", "")
        outs = self.rt.scheduler.run(job_id)
        return {"replies": [o.to_dict() for o in outs]}

    # ------------------------------------------------ 路由表
    def route(self, method: str, path: str, query: dict, body: dict) -> dict:
        if method == "GET":
            if path == "/api/ping":
                return self.api_ping()
            if path == "/api/bots":
                return self.api_bots()
            if path == "/api/allbots":
                return self.api_allbots()
            if path == "/api/telegram/connection":
                return self.api_telegram_connection()
            if path == "/api/telegram/test":
                return self.api_telegram_test()
            if path == "/api/feishu/connection":
                return self.api_feishu_connection()
            if path == "/api/feishu/bitable":
                return self.api_feishu_bitable()
            if path == "/api/feishu/test":
                return self.api_feishu_test()
            if path == "/api/module/switches":
                return self.api_module_switches()
            if path == "/api/telegram/commands":                return self.api_telegram_commands()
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
            if path == "/api/config/reveal":
                return self.api_config_reveal(query.get("key", ""))
            if path == "/api/overview/stats":
                return self.api_overview_stats()
            raise LookupError(path)
        if method == "POST":
            if path == "/api/message":
                return self.api_message(body)
            if path == "/api/allbot/message":
                return self.api_allbot_message(body)
            if path == "/api/allbot/route":
                return self.api_allbot_route(body)
            if path == "/api/module/save":
                return self.api_module_save(body)
            if path == "/api/module/reset":
                return self.api_module_reset(body)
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
            if path == "/api/system/restart":
                return self.api_system_restart()
            if path.startswith("/api/table/"):
                parts = path.split("/")
                if len(parts) >= 6 and parts[4] == "records":  # /api/table/<t>/records/<id> (delete)
                    return self.api_table_delete(parts[3], _path_int(parts, 5))
                if len(parts) < 4 or not parts[3]:
                    raise ValueError("缺少表名")
                return self.api_table_add(parts[3], body)
            raise LookupError(path)
        if method == "PUT" and path.startswith("/api/table/"):
            parts = path.split("/")
            # /api/table/<table>/records/<id>
            if len(parts) < 6 or parts[4] != "records":
                raise ValueError("请求路径应为 /api/table/<表名>/records/<记录ID>")
            return self.api_table_update(parts[3], _path_int(parts, 5), body)
        if method == "DELETE" and path.startswith("/api/table/"):
            parts = path.split("/")
            if len(parts) < 6 or parts[4] != "records":
                raise ValueError("请求路径应为 /api/table/<表名>/records/<记录ID>")
            return self.api_table_delete(parts[3], _path_int(parts, 5))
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
            if isinstance(e, PayloadTooLarge):
                code = 413
            elif isinstance(e, LookupError):
                code = 404
            else:
                code = 400
            msg = str(e)
            # 通俗化：去掉异常类名前缀，只留中文说明
            m = re.match(r"^\w+(?:Error|Exception):\s*(.*)$", msg)
            if m and m.group(1):
                msg = m.group(1)
            self._send_json({"error": msg or "请求失败，请稍后再试", "detail": f"{type(e).__name__}"}, code)

        def _drain_body(self, length: int) -> None:
            """丢弃未读请求体。若不读就响应并关闭连接，客户端可能收到 RST（WinError 10053）。"""
            remaining = min(length, MAX_DRAIN_BYTES)
            while remaining > 0:
                chunk = self.rfile.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)

        def _read_body(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise ValueError("Content-Length 不合法") from None
            if length <= 0:
                return {}
            if length > MAX_BODY_BYTES:
                self._drain_body(length)
                raise PayloadTooLarge(f"请求体过大（上限 {MAX_BODY_BYTES // 1024 // 1024} MB）")
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return {}
            return data if isinstance(data, dict) else {}

        def _dispatch(self, method):
            parsed = urlparse(self.path)
            path = unquote(parsed.path)  # 浏览器会对中文路径 percent-encode
            if path.startswith("/api/"):
                query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
                try:
                    body = self._read_body() if method in ("POST", "PUT", "DELETE") else {}
                    result = app.route(method, path, query, body)
                    self._send_json(result)
                except LookupError as e:
                    self._api_error(e)
                except (ValueError, KeyError, FileNotFoundError) as e:
                    self._api_error(e)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass  # 客户端提前断开（刷新/切页），不是服务端错误
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
                    # 不把异常类名/堆栈暴露给前端，细节只留在控制台日志
                    self._send_json({"error": "服务器内部错误，请查看控制台日志"}, 500)
                return
            if method != "GET":
                self._send_json({"error": "method not allowed"}, 405)
                return
            self._serve_static(path)

        def _serve_static(self, path: str):
            if path in ("", "/", "/index.html"):
                path = "/index.html"
            root = STATIC_DIR.resolve()
            try:
                file = (root / path.lstrip("/")).resolve()
            except (OSError, ValueError):
                file = None
            # is_relative_to 才能正确拒绝 "static_evil/" 这类同前缀目录
            if file is None or not file.is_relative_to(root) or not file.is_file():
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
            # 本地工具：改了前端文件后刷新就应生效，不要吃浏览器缓存
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        def _safe(self, method: str):
            try:
                self._dispatch(method)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def do_GET(self):
            self._safe("GET")

        def do_POST(self):
            self._safe("POST")

        def do_PUT(self):
            self._safe("PUT")

        def do_DELETE(self):
            self._safe("DELETE")

    return Handler


def access_url(app) -> str:
    """对外展示的访问地址。

    绑 0.0.0.0 / :: 时显示 127.0.0.1——让用户拿着这个地址就能打开，
    否则会误以为要去访问 0.0.0.0。
    """
    host = getattr(app, "host", "127.0.0.1") or "127.0.0.1"
    shown = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    return f"http://{shown}:{app.port}"


def is_exposed(app) -> bool:
    """是否监听在回环之外（0.0.0.0 / 具体网卡地址）。"""
    host = getattr(app, "host", "127.0.0.1")
    return host not in ("127.0.0.1", "localhost", "::1")


def create_server(db_path: str | None = None, fresh: bool = False, port: int | None = None,
                  env_file: str | Path | None = None):
    """创建 HTTP 服务器（供 start.py 与测试复用）。

    env_file：可指定配置读写位置；测试传临时文件，避免动到用户真实 .env。
    WEB_CONSOLE_HOST 决定绑定地址：默认 127.0.0.1（仅本机），
    部署到服务器/内网访问时改成 0.0.0.0（务必配合反向代理与认证）。
    """
    app = ConsoleApp(db_path=db_path, fresh=fresh, env_file=env_file)
    # 兼容托管平台（KataBump / Railway / Render 等）注入的 PORT 约定
    platform_port = env_int("PORT", 0)
    port = port if port is not None else env_int("WEB_CONSOLE_PORT", platform_port or 8765)
    # 未显式指定监听地址时：有 PORT（说明跑在托管平台）就绑 0.0.0.0，否则仅回环
    host_default = "0.0.0.0" if platform_port else "127.0.0.1"
    host = (env_str("WEB_CONSOLE_HOST", "") or host_default).strip() or host_default
    server = ThreadingHTTPServer((host, port), make_handler(app))
    app.port = server.server_address[1]
    app.host = host
    app.server = server  # 重启时需要先 server_close() 释放端口
    return app, server


def main():
    parser = argparse.ArgumentParser(description="统一机器人套件 · 本地联调控制台")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--fresh", action="store_true", help="重建数据库（清空后重新灌入演示数据）")
    args = parser.parse_args()

    env_file = Path(ConsoleApp.ENV_FILE)

    def factory(port):
        return create_server(fresh=False, port=port, env_file=env_file)

    app, server = create_server(fresh=args.fresh, port=args.port, env_file=env_file)
    url = access_url(app)
    print("=" * 56)
    print("  统一机器人套件 · 本地联调控制台（仿真模式）")
    print(f"  地址：{url}")
    if is_exposed(app):
        print(f"  ⚠ 已监听 {app.host}：控制台没有登录鉴权，请勿直接暴露公网")
    print(f"  数据库：{app.rt.db.path}")
    print("  按 Ctrl+C 停止")
    print("=" * 56)
    try:
        serve_with_restart(app, server, factory)
    except KeyboardInterrupt:
        print("\n控制台已停止。")
    except OSError:
        # 重启时监听 socket 被主动关闭，属预期流程
        pass


if __name__ == "__main__":
    main()
