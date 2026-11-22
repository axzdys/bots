"""统一消息总线与本地仿真通道。

- BaseBot：所有机器人的抽象基类（handle / handle_callback / scheduled）
- Incoming / Outbound：统一收发模型（文本、交互卡片）
- MessageBus：注册 + 分发。本地仿真通道不依赖真实平台 Token，
  Web 控制台与测试通过 send_simulated() 驱动完整指令流转。
"""
import json
import re
from dataclasses import dataclass, field

# 审计日志脱敏：密码/凭证/令牌类参数永不落明文（安全规则）
_SENSITIVE_LOG_RE = re.compile(
    r"(密码|凭证|password|passwd|secret|token|api[_-]?key)(\s*[=:：]\s*)(\S+)", re.IGNORECASE
)
# 「凭证校验 <id> <内容>」位置参数形式
_SENSITIVE_VERIFY_RE = re.compile(r"(凭证校验\s+\d+\s+)(\S+)")


def sanitize_for_log(text: str) -> str:
    if not text:
        return ""
    text = _SENSITIVE_LOG_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}******", text)
    text = _SENSITIVE_VERIFY_RE.sub(lambda m: f"{m.group(1)}******", text)
    return text


def _flatten(replies) -> "list[Outbound]":
    out = []
    for r in replies or []:
        if isinstance(r, list):
            out.extend(_flatten(r))
        elif isinstance(r, Outbound):
            out.append(r)
    return out


@dataclass
class Incoming:
    """统一入站消息。"""

    platform: str
    chat_id: str
    user_id: str = "sim-user"
    user_name: str = "测试用户"
    text: str = ""
    attachments: list = field(default_factory=list)  # [{"kind":"file","path":...,"name":...}]
    raw: dict = field(default_factory=dict)


@dataclass
class Outbound:
    """统一出站消息：kind=text 纯文本；kind=card 交互卡片（含按钮）。"""

    kind: str = "text"
    text: str = ""
    card: dict | None = None
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "text": self.text, "card": self.card, "meta": self.meta}


class BaseBot:
    """机器人基类。"""

    bot_id = "base"
    name = "未命名机器人"
    platform = "simulate"
    description = ""
    help_text = ""

    def __init__(self, db, bus=None, cfg: dict | None = None):
        self.db = db
        self.bus = bus
        self.cfg = cfg or {}

    # -- 子类实现
    def handle(self, msg: Incoming) -> list[Outbound]:
        raise NotImplementedError

    def handle_callback(self, cb: dict, user_name: str = "用户") -> list[Outbound]:
        """交互卡片按钮回调（飞书卡片用）。cb 形如 {"action": "...", ...}。"""
        return []

    def scheduled(self, now=None) -> list[Outbound]:
        """定时任务钩子（早晚简报 / RSS 抓取 / 表格巡检等）。"""
        return []

    def scheduled_jobs(self) -> list[dict]:
        return []

    # -- 便捷回复
    def reply_text(self, text: str, meta: dict | None = None) -> Outbound:
        return Outbound(kind="text", text=text, meta=meta or {})

    def reply_card(self, card: dict, text: str = "", meta: dict | None = None) -> Outbound:
        return Outbound(kind="card", text=text, card=card, meta=meta or {})


class MessageBus:
    """消息总线：注册机器人，仿真收发。"""

    def __init__(self, db):
        self.db = db
        self.bots: dict[str, BaseBot] = {}

    def register(self, bot: BaseBot) -> BaseBot:
        self.bots[bot.bot_id] = bot
        return bot

    def get(self, bot_id: str) -> BaseBot | None:
        return self.bots.get(bot_id)

    def send_simulated(
        self,
        bot_id: str,
        text: str,
        user_name: str = "测试用户",
        chat_id: str = "sim-1",
        attachments: list | None = None,
    ) -> list[Outbound]:
        """本地仿真通道：模拟一条用户消息并返回机器人回复。"""
        bot = self.bots.get(bot_id)
        if not bot:
            raise KeyError(f"机器人未注册: {bot_id}")
        msg = Incoming(
            platform=bot.platform,
            chat_id=chat_id,
            user_id="sim-user",
            user_name=user_name,
            text=text or "",
            attachments=attachments or [],
        )
        self.db.audit(user_name, bot_id, "message_in", sanitize_for_log(text or "")[:300])
        replies = _flatten(bot.handle(msg))
        preview = json.dumps([r.to_dict() for r in replies], ensure_ascii=False)[:300]
        self.db.audit(bot_id, bot_id, "message_out", preview)
        return replies

    def card_callback(self, bot_id: str, cb: dict, user_name: str = "测试用户") -> list[Outbound]:
        """模拟一次交互卡片按钮点击回调。"""
        bot = self.bots.get(bot_id)
        if not bot:
            raise KeyError(f"机器人未注册: {bot_id}")
        self.db.audit(user_name, bot_id, "card_callback", json.dumps(cb, ensure_ascii=False)[:300])
        return _flatten(bot.handle_callback(cb, user_name=user_name))

    def run_scheduled(self, bot_id: str, now=None) -> list[Outbound]:
        """触发某机器人的定时任务。"""
        bot = self.bots.get(bot_id)
        if not bot:
            raise KeyError(f"机器人未注册: {bot_id}")
        self.db.audit("scheduler", bot_id, "scheduled_run", "")
        replies = bot.scheduled(now) or []
        self.db.audit(bot_id, bot_id, "scheduled_out", json.dumps([r.to_dict() for r in replies], ensure_ascii=False)[:300])
        return replies
