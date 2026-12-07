"""allbot 身份与模块归属管理。

allbot 架构的第一层：**身份**。每个平台一个 allbot 身份，对外只暴露一个
token / 账号；内部分成 30 个功能模块，每个模块通过开关决定归属。

归属规则（三选一，互斥）
------------------------
    开关开 + 无独立 token  →  并入平台 allbot，共用主 token
    开关关                  →  不接任何身份，仅控制台可单独测
    配了独立 token          →  独立身份，自动脱离 allbot

第三条为什么必须自动脱离：若某模块同时挂在 allbot 和自己的 token 上，
用户在同一个会话里会收到两个机器人的重复回复。所以配置了独立 token，
就以它为准，不再并入 allbot。

配置来源与优先级
----------------
    数据库（module_switches 表）  ←  运行时改这个，即时生效
        ↓ 该模块没有记录时
    .env 的 BOT_ENABLED_ / BOT_TOKEN_   ← 首次启动的默认值

数据库优先是为了让「控制台点一下就生效」；.env 保留为初始值来源，
这样部署时仍能用配置文件预置一批开关。

敏感信息
--------
独立 token 是凭证，**不以明文落库**：写入前用 CryptoBox 加密为 ENC:v1:密文，
读出时解密。数据库被拖库也拿不到可直接使用的 token。
"""
import os

from .config import env_str

# 三个平台的 allbot 身份（每平台一个）
PLATFORMS = ("telegram", "wechat", "feishu")

# 各平台的默认兜底模块（都不匹配时的去处）
DEFAULT_MODULE = {
    "telegram": "tg-omni-collector",   # TG 默认收集器：发链接即可入库
    "wechat": "wx-quick-ledger",       # 微信默认记账：口语化识别最宽容
    "feishu": "feishu-bitable-reporter",
}

# allbot 主身份的配置键
ALLBOT_TOKEN_KEYS = {
    "telegram": "TELEGRAM_ALLBOT_TOKEN",
    "wechat": "WEWORK_ALLBOT_CORP_ID",   # 企微：CorpID
    "feishu": "FEISHU_ALLBOT_APP_ID",
}
ALLBOT_SECRET_KEYS = {
    "telegram": "",                       # TG 用 token 即可
    "wechat": "WEWORK_ALLBOT_SECRET",
    "feishu": "FEISHU_ALLBOT_APP_SECRET",
}


def _norm_bot_id(bot_id: str) -> str:
    """bot_id -> 环境变量片段（wx-quick-ledger -> WX_QUICK_LEDGER）。"""
    return (bot_id or "").replace("-", "_").replace(".", "_").upper()


def _platform_of(bot_id: str) -> str:
    """从 bot_id 前缀推断平台（wx_/tg_/feishu_）。"""
    if bot_id.startswith("wx-"):
        return "wechat"
    if bot_id.startswith("tg-"):
        return "telegram"
    if bot_id.startswith("feishu-"):
        return "feishu"
    return "core"


class ModuleRegistry:
    """模块归属登记表。

    记录每个模块的三个状态：是否启用、是否脱离 allbot、是否独立配了 token。

    数据来源：数据库优先（控制台可改），.env 作为该模块没有数据库记录时的默认值。
    改动立即反映到 is_enabled() / in_allbot()，因此路由层无需重启即可生效。
    """

    def __init__(self, all_bot_ids: list[str] | None = None, db=None, crypto=None):
        self._all = list(all_bot_ids or [])
        self.db = db
        self.crypto = crypto
        self._enabled: dict[str, bool] = {}
        self._own_token: dict[str, str] = {}   # 存明文（内存中），落库前加密
        self._defaults: dict[str, bool] = {}   # .env 里的默认值
        self._defaults_token: dict[str, str] = {}
        self._load_defaults()
        self._load_from_db()

    # ---------------------------------------------------------------- 加载
    def _load_defaults(self) -> None:
        """从环境变量读默认值。"""
        for bot_id in self._all:
            key = _norm_bot_id(bot_id)
            raw = os.environ.get(f"BOT_ENABLED_{key}")
            enabled = True if raw is None else raw.strip().lower() in ("1", "true", "yes", "on")
            self._defaults[bot_id] = enabled
            self._defaults_token[bot_id] = (os.environ.get(f"BOT_TOKEN_{key}") or "").strip()

    def _load_from_db(self) -> None:
        """先铺默认值，再用数据库记录覆盖。"""
        self._enabled = dict(self._defaults)
        self._own_token = dict(self._defaults_token)
        if not self.db:
            return
        try:
            rows = self.db.get_module_switches()
        except Exception:  # noqa: BLE001 - 表不存在时退回默认值
            return
        for bot_id, row in rows.items():
            self._enabled[bot_id] = bool(row.get("enabled", True))
            token = row.get("own_token") or ""
            # 数据库里存的是密文
            if token and self.crypto:
                try:
                    token = self.crypto.decrypt(token)
                except Exception:  # noqa: BLE001 - 主密钥变了导致解不开，按未设置处理
                    token = ""
            self._own_token[bot_id] = token

    # ---------------------------------------------------------------- 查询
    def is_enabled(self, bot_id: str) -> bool:
        """模块是否启用（关掉的模块不参与 allbot 路由）。"""
        return self._enabled.get(bot_id, True)

    def own_token(self, bot_id: str) -> str:
        """模块的独立 token（空串表示没有，走平台主身份）。"""
        return self._own_token.get(bot_id, "")

    def is_standalone(self, bot_id: str) -> bool:
        """是否独立身份（配了自己的 token，须脱离 allbot）。"""
        return bool(self.own_token(bot_id))

    def in_allbot(self, bot_id: str) -> bool:
        """是否并入平台 allbot。

        条件：启用 且 没有独立 token。
        """
        return self.is_enabled(bot_id) and not self.is_standalone(bot_id)

    def allbot_members(self, platform: str) -> list[str]:
        """某平台下并入 allbot 的模块。"""
        return [b for b in self._all if self.in_allbot(b) and _platform_of(b) == platform]

    def standalone_members(self, platform: str) -> list[str]:
        """某平台下独立身份的模块。"""
        return [b for b in self._all if self.is_standalone(b) and _platform_of(b) == platform]

    # ---------------------------------------------------------------- 写入
    def save(self, bot_id: str, enabled: bool, own_token: str | None = None) -> dict:
        """保存单个模块的开关与独立 token，并立即生效。

        own_token 为 None 表示不改动 token；传空串表示清除 token（脱离 allbot）。
        返回保存后的状态。
        """
        if bot_id not in self._all:
            raise ValueError(f"未知模块: {bot_id}")

        # 先更新内存状态（立即生效），再落库
        self._enabled[bot_id] = bool(enabled)
        if own_token is not None:
            self._own_token[bot_id] = (own_token or "").strip()

        if self.db:
            token_for_db = ""
            raw = self._own_token.get(bot_id, "")
            if raw:
                if self.crypto:
                    token_for_db = self.crypto.encrypt(raw)
                else:
                    # 没有加密器时不能明文落库，宁可不存 token
                    token_for_db = ""
                    self._own_token[bot_id] = ""
            self.db.set_module_switch(bot_id, bool(enabled), token_for_db)
            self.db.audit("console", "module_switch", "save",
                          f"{bot_id} enabled={enabled} token={'有' if raw else '无'}")
        return {
            "bot_id": bot_id,
            "enabled": self.is_enabled(bot_id),
            "standalone": self.is_standalone(bot_id),
            "in_allbot": self.in_allbot(bot_id),
            "has_own_token": bool(self.own_token(bot_id)),
        }

    def reset(self, bot_id: str) -> dict:
        """恢复为 .env 里的默认值。"""
        if bot_id not in self._all:
            raise ValueError(f"未知模块: {bot_id}")
        self._enabled[bot_id] = self._defaults.get(bot_id, True)
        self._own_token[bot_id] = self._defaults_token.get(bot_id, "")
        if self.db:
            self.db.delete_module_switch(bot_id)
            self.db.audit("console", "module_switch", "reset", bot_id)
        return {
            "bot_id": bot_id,
            "enabled": self.is_enabled(bot_id),
            "standalone": self.is_standalone(bot_id),
            "in_allbot": self.in_allbot(bot_id),
            "has_own_token": bool(self.own_token(bot_id)),
        }

    # ---------------------------------------------------------------- 身份
    def allbot_token(self, platform: str) -> str:
        """平台 allbot 的主凭证。"""
        key = ALLBOT_TOKEN_KEYS.get(platform)
        if not key:
            return ""
        # 兼容原有配置：没配 allbot 专用凭证时回落到平台原有凭证
        val = env_str(key)
        if val:
            return val
        legacy = {
            "telegram": "TELEGRAM_BOT_TOKEN",
            "wechat": "WEWORK_CORP_ID",
            "feishu": "FEISHU_APP_ID",
        }.get(platform, "")
        return env_str(legacy) if legacy else ""

    def allbot_secret(self, platform: str) -> str:
        """平台 allbot 的密钥。"""
        key = ALLBOT_SECRET_KEYS.get(platform)
        if not key:
            return ""
        val = env_str(key)
        if val:
            return val
        legacy = {
            "telegram": "",
            "wechat": "WEWORK_SECRET",
            "feishu": "FEISHU_APP_SECRET",
        }.get(platform, "")
        return env_str(legacy) if legacy else ""

    def status(self) -> list[dict]:
        """各平台的 allbot 状态（供控制台展示）。"""
        out = []
        for p in PLATFORMS:
            members = self.allbot_members(p)
            standalone = self.standalone_members(p)
            out.append({
                "platform": p,
                "token_set": bool(self.allbot_token(p)),
                "secret_set": bool(self.allbot_secret(p)),
                "members": members,
                "member_count": len(members),
                "standalone": standalone,
                "standalone_count": len(standalone),
            })
        return out

    def list_modules(self) -> list[dict]:
        """全部模块的开关状态（供控制台渲染列表）。"""
        return [
            {
                "bot_id": b,
                "enabled": self.is_enabled(b),
                "standalone": self.is_standalone(b),
                "in_allbot": self.in_allbot(b),
                "has_own_token": bool(self.own_token(b)),
                "default_enabled": self._defaults.get(b, True),
            }
            for b in self._all
        ]


class AllBot:
    """allbot 入口：对外只暴露一个身份，内部按路由表分发。

    每个平台一个实例。它不是 BaseBot（不注册进 bus 的 bots 字典），
    因为它不是一个功能模块，而是一个「入口」。
    """

    def __init__(self, bus, platform: str, registry: ModuleRegistry, dispatcher=None):
        self.bus = bus
        self.platform = platform
        self.registry = registry
        if dispatcher is None:
            from .dispatcher import Dispatcher

            dispatcher = Dispatcher(
                bus,
                enabled_getter=registry.in_allbot,
                default_per_platform={platform: DEFAULT_MODULE.get(platform)},
            )
        self.dispatcher = dispatcher

    # ---------------------------------------------------------------- 身份
    @property
    def bot_id(self) -> str:
        return f"{self.platform}-allbot"

    @property
    def name(self) -> str:
        return f"{label_of(self.platform)} 全能助手"

    @property
    def description(self) -> str:
        n = len(self.registry.allbot_members(self.platform))
        return f"{label_of(self.platform)}上的统一入口，整合 {n} 个功能模块"

    # ---------------------------------------------------------------- 收发
    def handle(self, text: str, user_name: str = "用户", chat_id: str = "allbot",
               attachments: list | None = None):
        """接收一条消息并分发。"""
        return self.dispatcher.dispatch(
            self.platform, text, user_name=user_name, chat_id=chat_id,
            attachments=attachments,
        )

    def help_text(self) -> str:
        """allbot 的总帮助：列出本平台所有已启用的模块。"""
        members = self.registry.allbot_members(self.platform)
        lines = [f"{self.name} —— 发送一条消息，我会自动判断该交给谁处理。", ""]
        if not members:
            lines.append("当前没有启用的功能模块。可在「模块管理」页打开模块开关。")
            return "\n".join(lines)
        lines.append("可用的功能：")
        for bot_id in members:
            bot = self.bus.bots.get(bot_id)
            if not bot:
                continue
            lines.append(f"· {bot.name}：{bot.description}")
        return "\n".join(lines)


def label_of(platform: str) -> str:
    return {"telegram": "Telegram", "wechat": "微信", "feishu": "飞书"}.get(platform, platform)
